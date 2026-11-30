#!/usr/bin/env python3
"""Publish a finished HTML page as a claude.ai Artifact owned by the user's aztec-labs.com account.

Claude Code publishes each Artifact under the account it is logged in to. This command keeps a
second Claude Code profile, logged in to the aztec account, and has a background session of that
profile publish the page. The caller's own login and sub-battery stay untouched.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

HOME = Path(os.environ.get("AZTEC_ARTIFACT_HOME", Path.home() / ".local/share/aztec-artifact"))
# AZTEC_ARTIFACT_PROFILE="" uses the caller's own Claude Code profile. Tests use it.
PROFILE = os.environ.get("AZTEC_ARTIFACT_PROFILE", str(HOME / "claude"))
PROFILE = Path(PROFILE) if PROFILE else None
DOMAIN = os.environ.get("AZTEC_ARTIFACT_DOMAIN", "aztec-labs.com")
JOBS = (HOME / "jobs").resolve()  # every session runs here, so one trust entry covers them all
HISTORY = HOME / "published.jsonl"
# The caller's settings route model calls through sub-battery and name its own config dir.
# Drop those, so the profile talks to Anthropic directly with its own login.
DROP_ENV = re.compile(r"^(ANTHROPIC_|CLAUDE_CODE_|CLAUDECODE$|CLAUDE_CONFIG_DIR$)")


def env():
    e = {k: v for k, v in os.environ.items() if not DROP_ENV.match(k)}
    if PROFILE:
        e["CLAUDE_CONFIG_DIR"] = str(PROFILE)
    return e


def claude(*args, **kw):
    return subprocess.run(["claude", *args], env=env(), text=True, **kw)


def die(msg, code=1):
    print(f"aztec-artifact: {msg}", file=sys.stderr)
    sys.exit(code)


def account():
    """Return the profile's auth status, or exit with the fix when it is not the aztec account."""
    if PROFILE:
        PROFILE.mkdir(parents=True, exist_ok=True, mode=0o700)
    r = claude("auth", "status", capture_output=True, timeout=60)
    try:
        info = json.loads(r.stdout)
    except json.JSONDecodeError:
        info = {}
    if not info.get("loggedIn"):
        die("the aztec profile is not logged in. Run `aztec-artifact login` in a terminal.")
    if info.get("authMethod") != "claude.ai":
        die(f"the aztec profile uses {info.get('authMethod')}, not a claude.ai login. Run `aztec-artifact login`.")
    email = info.get("email") or ""
    if not email.lower().endswith("@" + DOMAIN):
        die(f"the aztec profile is logged in as {email or 'an unknown account'}, not an @{DOMAIN} account. "
            "Run `aztec-artifact login`.")
    return info


def cmd_login(a):
    if not PROFILE:
        die("AZTEC_ARTIFACT_PROFILE is empty, so there is no profile to log in")
    PROFILE.mkdir(parents=True, exist_ok=True, mode=0o700)
    login = ["auth", "login", "--claudeai"] + (["--email", a.email] if a.email else [])
    if claude(*login).returncode:
        die("login failed")
    info = account()
    # A background session waits on the folder trust dialog, so trust the jobs folder now.
    JOBS.mkdir(parents=True, exist_ok=True)
    trust(JOBS)
    print(f"logged in as {info['email']} ({info.get('orgName')})")


def trust(folder):
    """Mark folder as trusted in the profile, as the trust dialog would."""
    if not PROFILE:
        return
    path = PROFILE / ".claude.json"
    data = json.loads(path.read_text()) if path.exists() else {}
    project = data.setdefault("projects", {}).setdefault(str(folder), {})
    if project.get("hasTrustDialogAccepted"):
        return
    project["hasTrustDialogAccepted"] = True
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2))
    os.replace(tmp, path)


def cmd_status(a):
    info = account()
    print(f"{info['email']} · {info.get('orgName')} · {info.get('subscriptionType')} · login expires {info.get('loginExpiresAt')}")


def cmd_list(a):
    if HISTORY.exists():
        for line in HISTORY.read_text().splitlines():
            r = json.loads(line)
            print(f"{r['time']}  {r['url']}  {r.get('title') or r['source']}")


def stage(source, job):
    """Copy the page, and a folder's other files, into the job folder. Return (page, other files)."""
    source = source.resolve()
    if source.is_dir():
        if not (source / "index.html").is_file():
            die(f"{source} has no index.html")
        shutil.copytree(source, job / "page")
        page = job / "page/index.html"
        files = sorted(p.relative_to(job / "page").as_posix() for p in (job / "page").rglob("*")
                       if p.is_file() and p != page)
    elif source.is_file() and source.suffix.lower() in (".html", ".htm"):
        (job / "page").mkdir()
        page = job / "page/index.html"
        shutil.copy2(source, page)
        files = []
    else:
        die(f"{source} is not an .html file or a folder with index.html")
    if len(files) > 250:
        die(f"{len(files)} supporting files; one publish takes at most 255")
    return page, files


def brief(a, page, files):
    publish = {"file_path": str(page)}
    if files:
        publish["files"] = {f: str(page.parent / f) for f in files}
    if a.url:
        publish["url"] = a.url
    else:
        publish["icon"] = a.icon
    if a.title:
        publish["title"] = a.title
    if a.description:
        publish["description"] = a.description
    steps = [f"Read {page} in full, and read each supporting file that is text." if files else f"Read {page} in full."]
    if a.url:
        steps.append(f'Read the existing artifact: call Artifact with action "read" and url {a.url}.')
    steps.append("Call Artifact (action publish) once with exactly these inputs:\n" + json.dumps(publish, indent=2))
    return (
        "You are a publisher. Another Claude Code session wrote a finished page. Publish it as an Artifact "
        "under this account, without changes.\n\n"
        "- Do not edit, redesign, or rewrite the page. Do not call quickstart. Do not load design skills.\n"
        "- Do not ask questions. Nobody watches this session.\n"
        "- Do not use any tool except Read and Artifact.\n\n"
        + "\n".join(f"{i}. {s}" for i, s in enumerate(steps, 1))
        + "\n\nIf the publish fails, retry once if the error says how to fix the call. Then stop."
    )


def transcript(short):
    """Return (Artifact publish result, last publish error, whether the session ended its turn)."""
    base = PROFILE or Path.home() / ".claude"
    paths = list((base / "projects").glob(f"*/{short}-*.jsonl"))  # --bg names the session; its short id prefixes the full id
    published, error, ended = None, None, False
    if not paths:
        return published, error, ended
    for line in paths[0].read_text().splitlines():
        try:
            d = json.loads(line)
        except json.JSONDecodeError:
            continue  # the session is still writing this line
        result = d.get("toolUseResult")
        if isinstance(result, dict) and str(result.get("url", "")).startswith("https://claude.ai/") and {"artifact_id", "version"} <= result.keys():
            published = result
        message = d.get("message") or {}
        for block in message.get("content") if isinstance(message.get("content"), list) else []:
            if block.get("type") == "tool_result" and block.get("is_error"):
                error = json.dumps(block.get("content"))[:600]
        if d.get("type") == "assistant":
            ended = message.get("stop_reason") == "end_turn"
    return published, error, ended


def cmd_publish(a):
    if a.url and not re.match(r"^https://claude\.ai/(code/)?artifact/", a.url):
        die(f"{a.url} is not a claude.ai artifact link")
    info = account()
    JOBS.mkdir(parents=True, exist_ok=True)
    trust(JOBS)
    job_id = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
    job = JOBS / job_id
    job.mkdir()
    try:
        page, files = stage(Path(a.path), job)
    except SystemExit:
        shutil.rmtree(job, ignore_errors=True)
        raise
    started = claude(
        "--bg", "-n", f"aztec-artifact-{job_id}", "--model", a.model,
        "--permission-mode", "dontAsk", "--allowedTools", "Artifact,Read",
        "--strict-mcp-config",
        brief(a, page, files),
        cwd=JOBS, capture_output=True, timeout=120,
    )
    m = re.search(r"backgrounded · (\w+)", started.stdout + started.stderr)
    if started.returncode or not m:
        die(f"could not start the background session:\n{started.stdout}{started.stderr}")
    short = m.group(1)

    deadline = time.monotonic() + a.timeout
    while True:
        published, error, ended = transcript(short)
        # Publishing is the last step, so a result is final. An ended turn with none is a failure.
        if published or ended or time.monotonic() > deadline:
            break
        time.sleep(2)

    if published:
        claude("stop", short, capture_output=True, timeout=60)
        claude("rm", short, capture_output=True, timeout=60)
        url = published["url"]
        with HISTORY.open("a") as f:
            f.write(json.dumps({"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "url": url,
                                "title": published.get("title") or a.title, "source": str(Path(a.path).resolve()),
                                "account": info["email"]}) + "\n")
        shutil.rmtree(job, ignore_errors=True)
        print(url)
        return
    reason = error or ("timed out" if not ended else "the session ended without publishing")
    tail = claude("logs", short, capture_output=True, timeout=60).stdout
    tail = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", " ", tail)[-1500:]
    claude("stop", short, capture_output=True, timeout=60)
    die(f"publish failed: {reason}\nThe session is stopped. To open it, run "
        f"`cd {JOBS} && aztec-artifact claude --resume` and pick session {short}.\nlast output:\n{tail}")


def main():
    p = argparse.ArgumentParser(prog="aztec-artifact", description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    login = sub.add_parser("login", help="log the aztec profile in (once, in a terminal)")
    login.add_argument("--email", help="prefill the login page")
    sub.add_parser("status", help="show the aztec profile's account; exit 1 if it is not ready")
    sub.add_parser("list", help="list the artifacts this command published")
    pub = sub.add_parser("publish", help="publish an .html file, or a folder with index.html, and print its link")
    pub.add_argument("path")
    pub.add_argument("--url", help="update this existing artifact in place")
    pub.add_argument("--title", help="fallback title, used when the page has no <title>")
    pub.add_argument("--description", help="one sentence for the gallery card")
    pub.add_argument("--icon", default="page", help="one generic word for the tab icon (first publish only)")
    pub.add_argument("--model", default="sonnet")
    pub.add_argument("--timeout", type=int, default=540, help="seconds to wait (default 540)")
    sub.add_parser("claude", help="run claude under the aztec profile; extra arguments pass through", add_help=False)
    args, rest = p.parse_known_args()
    if args.cmd == "claude":
        os.execvpe("claude", ["claude", *rest], env())
    if rest:
        p.error(f"unrecognized arguments: {' '.join(rest)}")
    {"login": cmd_login, "status": cmd_status, "list": cmd_list, "publish": cmd_publish}[args.cmd](args)


if __name__ == "__main__":
    main()
