#!/usr/bin/env python3
"""Publish a finished HTML page as a claude.ai Artifact owned by the user's aztec-labs.com account.

Claude Code publishes each Artifact under the account it is logged in to. This command keeps a
second Claude Code profile, logged in to the aztec account, and has a background session of that
profile publish the page. The caller's own login and sub-battery stay untouched.
"""
import argparse
import base64
import hashlib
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
# The publisher reads each text file in full before it publishes, and one Read returns at most 25k tokens.
# Base64 and SVG path data cost up to one token a character, so every line must stay below that.
TEXT = {".html", ".htm", ".css", ".svg", ".js", ".json", ".md", ".txt"}
MAX_LINE = 20000
FONT_URL = re.compile(r"""url\(\s*(["']?)data:([\w.+-]+/[\w.+-]+);base64,([A-Za-z0-9+/=\s]+)\1\s*\)""")
SVG = re.compile(r"<svg\b.*?</svg>", re.S)
# Whitespace counts inside these SVG parts, so reflow() leaves them on one line.
KEEP = re.compile(r"(<(text|style|script|foreignObject)\b.*?</\2>)", re.S)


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
    """Copy the page, and a folder's other files, into the job folder. Return (page, text files, binary files)."""
    source = source.resolve()
    root = job / "page"
    if source.is_dir():
        if not (source / "index.html").is_file():
            die(f"{source} has no index.html")
        shutil.copytree(source, root)
    elif source.is_file() and source.suffix.lower() in (".html", ".htm"):
        root.mkdir()
        shutil.copy2(source, root / "index.html")
    else:
        die(f"{source} is not an .html file or a folder with index.html")
    page = root / "index.html"
    for p in sorted(root.rglob("*")):
        if p.is_file() and p.suffix.lower() in TEXT:
            make_readable(p, root)
    files = sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file() and p != page)
    if len(files) > 250:
        die(f"{len(files)} supporting files; one publish takes at most 255")
    text = [f for f in files if Path(f).suffix.lower() in TEXT]
    return page, text, [f for f in files if f not in text]


def make_readable(p, root):
    """Change a staged text file so the publisher can read all of it, or exit with the fix.

    An embedded font is one base64 line of up to 250k tokens, and Excalidraw puts one in each SVG.
    Move each font out of HTML and CSS into one shared binary file, which the publisher uploads as is.
    Split inline SVGs at tag boundaries, so the publisher can read them in parts.
    """
    name = p.relative_to(root).as_posix()
    try:
        text = p.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return
    if p.suffix.lower() == ".svg":
        if any("font" in m.group(2) for m in FONT_URL.finditer(text)):
            die(f"{name} embeds a font. The publisher cannot read a base64 font, and an SVG shown with <img> "
                "cannot load a shared font file. Put the SVG inline in the page instead, as excalidraw-skill's "
                "`page_diagram.py embed` does, and remove the file. publish then moves the page's one font copy "
                "into a shared file.")
    else:
        def move(m):
            if "font" not in m.group(2):
                return m.group(0)
            data = base64.b64decode(re.sub(r"\s", "", m.group(3)))
            ext = next((e for e in ("woff2", "woff", "otf") if e in m.group(2)), "ttf")
            font = root / "fonts" / f"{hashlib.sha256(data).hexdigest()[:16]}.{ext}"
            font.parent.mkdir(exist_ok=True)
            font.write_bytes(data)
            return f'url("{Path(os.path.relpath(font, p.parent)).as_posix()}")'
        text = FONT_URL.sub(move, text)
    if any(len(line) > MAX_LINE for line in text.splitlines()):
        text = SVG.sub(reflow, text)
    for i, line in enumerate(text.splitlines(), 1):
        if len(line) > MAX_LINE:
            die(f"{name} line {i} has {len(line)} characters. The publisher reads at most about {MAX_LINE} "
                "characters of a line. Move large data, such as a base64 image, into its own file, "
                "or split the line.")
    p.write_text(text, encoding="utf-8")


def reflow(m):
    parts = KEEP.split(m.group(0))
    # split() returns [outside, kept part, tag name, outside, ...]
    return "".join(part.replace("><", ">\n<") if i % 3 == 0 else part
                   for i, part in enumerate(parts) if i % 3 != 2)


def brief(a, page, text, binary):
    publish = {"file_path": str(page)}
    files = text + binary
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
    read = [str(page)] + [str(page.parent / f) for f in text]
    steps = ["Read each of these text files in full:\n" + "\n".join(f"   - {f}" for f in read)
             + "\n   When Read says a file is too large, read it in parts with offset and limit until you reach its last line."
             + (f"\n   The other {len(binary)} file{'s are' if len(binary) > 1 else ' is'} binary." if binary else "")]
    if a.url:
        steps.append(f'Read the existing artifact: call Artifact with action "read" and url {a.url}.')
    steps.append("Call Artifact (action publish) with exactly these inputs:\n" + json.dumps(publish, indent=2))
    return (
        "You are a publisher. Another Claude Code session wrote a finished page. Publish it as an Artifact "
        "under this account, without changes.\n\n"
        "- Do not edit, redesign, or rewrite the page. Do not call quickstart. Do not load design skills.\n"
        "- Do not ask questions. Nobody watches this session.\n"
        "- Do not use any tool except Read and Artifact.\n\n"
        + "\n".join(f"{i}. {s}" for i, s in enumerate(steps, 1))
        + ("\n\nThe page is meant to replace the live version, so its differences from the live version are intended. "
        "If a publish is refused, do what the error says, such as reading the live version's saved source, "
        "then publish the same inputs again. Make at most four publish calls. Then stop."
        if a.url else
        "\n\nIf the publish fails, retry once if the error says how to fix the call. Then stop.")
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
        page, text, binary = stage(Path(a.path), job)
    except SystemExit:
        shutil.rmtree(job, ignore_errors=True)
        raise
    started = claude(
        "--bg", "-n", f"aztec-artifact-{job_id}", "--model", a.model,
        "--permission-mode", "dontAsk", "--allowedTools", "Artifact,Read",
        "--strict-mcp-config",
        brief(a, page, text, binary),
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
