---
name: aztec-artifact
description: Publish an Artifact under the user's aztec-labs.com account instead of their personal one, so Aztec teammates can open it. Use when the user asks for an artifact "under aztec", on their work account, or to share with teammates, or asks for another skill's output (an explainer, a teach-me page, a PR guide) that way.
---

# Aztec artifact

Claude Code publishes each Artifact under the account it is logged in to. The user's own sessions log in to a personal account. The `aztec-artifact` command keeps a second Claude Code profile, logged in to the aztec-labs.com account. A background session of that profile publishes the page and prints its link. The caller's login and sub-battery stay as they are.

## Publish a page

1. Build the page as you would any Artifact, in your scratchpad. Load `artifact-design`, and follow its page contract.
   - The result is one `.html` file, or a folder with `index.html` and its supporting files. Refer to supporting files by relative paths, such as `narration.mp3`.
   - For another skill's output, such as an explainer, run that skill. Replace its Artifact publish step with step 2.
   - Put each Excalidraw diagram inline in the page, as excalidraw-skill's `page_diagram.py embed` does. Do not ship a diagram as an `.svg` file shown with `<img>`. Its embedded font is too large for the publisher to read, and an `<img>` SVG cannot load a shared font file.
   - The publisher sends no `capabilities` and no `type_url`. Build a plain page. A typed Artifact, such as a Slides deck or a Claude Docs document, cannot go through this path. Tell the user so.
2. Publish:

   ```bash
   aztec-artifact publish <file-or-folder> --description "<one sentence>" --icon <one generic word>
   ```

   - To update an Artifact that this command published, add `--url <its link>`. The link stays the same. Find the link in this conversation, or run `aztec-artifact list`.
   - Run it in the foreground with a 600000 ms Bash timeout. A publish takes 15 to 60 seconds. The command waits up to 540 seconds by default.
   - In Codex, the command needs network access and the `claude` CLI. Request approval to run it outside the sandbox.
3. Read the result:
   - Exit 0 prints the link on its own line.
   - "not logged in" or "not an @aztec-labs.com account": stop. Ask the user to run `aztec-artifact login` in a terminal and sign in with their aztec-labs.com account. Then run step 2 again.
   - "embeds a font" or "line ... has ... characters": the publisher could not read the page. Change the page as the message says, and run step 2 again.
   - "publish failed": the message gives the error and the publisher's last output. Fix the page or the arguments if the error names them, and run step 2 once more. If it fails again, give the user the message.
4. Reply with the link. Say that the Artifact is private until the user shares it from its Share menu. When the user asks for it in their Notes, post the link there.

The page is done when the command exits 0 and the reply gives the link.

## Other commands

- `aztec-artifact status` prints the profile's account and exits 1 if it cannot publish.
- `aztec-artifact claude <args>` runs `claude` under the aztec profile. For example, `aztec-artifact claude` opens an interactive session that publishes as the aztec account.
- `aztec-artifact --help` lists the flags.

## Setup

Do these steps once per host.

1. Run `./install.sh` in `~/projects/agent-config`. It links the skill and `~/.local/bin/aztec-artifact`.
2. The user runs `aztec-artifact login` in a terminal and signs in with the aztec-labs.com account. The login also trusts the folder the publisher runs in.

## How it works

- The profile lives in `~/.local/share/aztec-artifact/claude`, as its own `CLAUDE_CONFIG_DIR`. It has its own login, separate from `~/.claude`. Its model calls go to Anthropic directly, not through sub-battery.
- `publish` copies the page into a job folder under `~/.local/share/aztec-artifact/jobs/`.
- The publisher reads each text file in full before it publishes, and one Read returns at most 25k tokens. So `publish` changes the copy:
  - It moves each base64 font in an HTML or CSS file into one shared file, `fonts/<hash>.<ext>`. The publisher uploads binary files without reading them.
  - It splits each long inline `<svg>` at its tag boundaries, so the publisher can read it in parts. Whitespace inside `<text>` stays as it is.
  - It stops before it starts the publisher when an `.svg` file embeds a font, or when a line is longer than 20,000 characters.
- `publish` starts `claude --bg` in the job folder, in `dontAsk` mode, with only `Read` and `Artifact` allowed.
- The command reads the Artifact result from the session's transcript. Then it stops and removes the session, deletes the job folder, and adds the link to `~/.local/share/aztec-artifact/published.jsonl`.
- `publish` refuses to start when the profile's email is not an @aztec-labs.com address. `AZTEC_ARTIFACT_DOMAIN` changes the domain.
