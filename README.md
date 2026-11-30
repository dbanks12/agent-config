# agent-config

Shared instructions, skills, and hooks for Claude Code and Codex. You edit one repo, and both tools see each change at once. `install-capy.sh` also copies the skills and instructions into Capy.

## Dependencies

This repo pins four skill repos as submodules in `vendor/`. `install.sh` clones them.

- [dbanks12/excalidraw-skill](https://github.com/dbanks12/excalidraw-skill): `excalidraw-skill`.
- [dbanks12/claude-authoring-tools](https://github.com/dbanks12/claude-authoring-tools): `slide-deck`.
- [dbanks12/pr-map](https://github.com/dbanks12/pr-map): `pr-viz`.
- [dbanks12/repo-map](https://github.com/dbanks12/repo-map): `repo-viz`. It uses the map renderers, ask box and agent code of pr-map from its own pr-map submodule.

`install.sh` installs no tools. The core set is bash, git, Python 3.11 or later, `jq`, and `gh` with the `gh stack` extension. You also need the `claude` and `codex` CLIs. On macOS, install GNU coreutils for `timeout`.

| Skill | Also needs |
|---|---|
| `excalidraw-skill`, `slide-deck` | Node.js with `npx`. `slide-deck` also needs Pillow and Chrome for PDFs |
| `explainer`, `long-explainer` | Bun. Narration also needs `ffprobe` and an ElevenLabs key. `long-explainer` also needs `ffmpeg` |
| `pr-viz` | Node.js with `npx` for its browser checks, and `npm` for the first build of each style. Questions about the map need Claude Code and `vendor/pr-map/scripts/serve.py`, as do Neovim buttons from another machine. Diagrams about the map also use `excalidraw-skill` |
| `repo-viz` | Claude Code. Node.js with `npx` for its browser checks, and `npm` for the first build of each style. Go to definition needs the repo's language server, such as `rust-analyzer` or `pyright-langserver`. Diagrams about the map also use `excalidraw-skill` |
| `slack-read` | A Slack user token in `SLACK_TOKEN` |
| `hunk-review`, `hunk-extensions` | `npm i -g hunkdiff@0.22.0` |
| `herdr` | Herdr 0.9.0, run with `HERDR_ENV=1` |
| `holocron` | systemd user services. See its [setup](skills/holocron/SKILL.md#setup) |
| `aztec-artifact` | Claude Code, logged in once with `aztec-artifact login`. See its [setup](skills/aztec-artifact/SKILL.md#setup) |

On Ubuntu, Codex needs a Bubblewrap profile. See [Linux setup](linux/README.md). For `/tmp` cleanup, see [Linux cleanup](linux/cleanup/README.md).

## Install

![install.sh reads the links file and symlinks repo files into ~/.claude and ~/.codex](docs/install.png)

```sh
./install.sh          # link files into ~/.claude and ~/.codex
./install.sh --check  # report drift, change nothing
```

`install.sh` reads `links` and creates one symlink for each line. It backs up replaced files to `~/.local/state/agent-config/backups/`. It also runs `check.sh` and installs it as the pre-commit hook.

Your local `~/.claude/settings.json` and `~/.codex/config.toml` stay outside this repo. To enable the Claude Code hook, add it to `settings.json` with this repo's absolute path:

```json
"hooks": {
  "PreToolUse": [
    { "matcher": "Bash", "hooks": [
      { "type": "command", "command": "bash <repo>/claude-hooks/block-pattern-kills.sh", "timeout": 10 }
    ] }
  ]
}
```

### Capy

Capy reads skills from Capy Drive, not from `~/.claude` or `~/.codex`. In a Capy thread, run:

```sh
./install-capy.sh          # copy skills and instructions into your personal Capy Drive
./install-capy.sh --check  # report drift, change nothing
```

`install-capy.sh` copies each skill that `links` installs, except the skills in its `host_only` list. Those are the Herdr and Hunk skills, which drive this host's terminal, `slack-read`, because Capy has its own Slack tools, `holocron`, because its server runs on this host, and `aztec-artifact`, because its login lives on this host. The copies point `~/.claude/skills` paths at the drive. The script also writes the drive's `AGENTS.md`: `instructions/AGENTS.md`, then the Capy-only rules in `instructions/capy.md`. The copies do not follow the repo, so run the script again after each change.

Skills that need this host's tools, such as the cross-review scripts or the ElevenLabs key, work only in Capy threads on this host. On a Capy cloud machine, `call-claude` and `call-codex` run a Capy subagent when Capy has the model.

## Skills

| Area | Skills |
|---|---|
| Pull requests | `create-pr`, `finish-pr`, `review-standards-spec`, `tdd` |
| Cross-tool review | `call-claude`, `call-codex`, `review-with-claude`, `review-with-codex`, `review-by-council` |
| Thinking and planning | `grilling`, `grill-me`, `grill-me-html`, `to-questionnaire`, `wait-what`, `handoff`, `brief`, `expert-research`, `competitor-research`, `user-empathy-research` |
| Teaching and visuals | `teach-me`, `teach-me-many-topics`, `explainer`, `long-explainer`, `slide-deck`, `excalidraw-skill`, `pr-viz`, `repo-viz` |
| Writing for agents | `writing-for-agents` |
| Tools | `herdr`, `rdr`, `migrdr`, `hunk-review`, `hunk-extensions`, `slack-read`, `holocron`, `aztec-artifact` |

Each skill is a folder with a `SKILL.md`. Read it for triggers and steps. `instructions/AGENTS.md` is the global instruction file for both tools.

### Cross-tool review

The review skills let one tool ask the other for a second opinion. Each layer calls the one below it. Only `call-claude` and `call-codex` know CLI flags and model names.

![review-with skills and review-by-council call call-codex and call-claude, which run the CLIs](docs/review-layers.png)

`cross-review/` holds the runner scripts and the model list. To add a model name, run `cross-review/update-models.sh add <family> <name> [<cli-model>]`.

### finish-pr

`finish-pr` takes your open draft PR to a reviewable state. It runs a review with the other tool, trims comments and tests, and rewrites the description around one diagram. Arguments add the optional steps: `ready`, `ci`, and `merge`.

![finish-pr runs review, trim, and description steps, then optional ready, CI, and merge steps](docs/finish-pr.png)

### Trigger evals

`evals/triggers/` checks that each model-invoked skill fires on natural phrasing and stays quiet on its nearest neighbour's request. Each skill has a `<skill>--fires` and a `<skill>--quiet` case.

Run the suite after you change a description:

```sh
evals/run.sh -j 4                          # every case, 3 runs each
evals/run.sh --case 'teach-me*' --runs 1   # one skill, one quick run
```

`run.sh` builds a plugin from the skills that `links` installs into Claude Code, then runs `claude plugin eval`. Runs use your Claude plan, at about $0.15 each at list price. Results go to `evals/results/`. The suite tests Claude Code only, not Codex.

## Layout

- `instructions/`: `AGENTS.md`, linked as `~/.claude/CLAUDE.md` and `~/.codex/AGENTS.md`, and `capy.md`, which `install-capy.sh` adds for Capy.
- `skills/`: shared skills. A tool-specific skill is named `<purpose>-with-<tool>`.
- `vendor/`: skills from other repos, pinned as submodules. To update one, follow "Vendored skill repos" in `instructions/AGENTS.md`.
- `links`: every managed symlink, as `source target`.
- `claude-hooks/`, `hooks/`: the Claude Code hook and the git pre-commit hook.
- `cross-review/`, `statusline/`, `linux/`: review runners, the Claude status line, and Linux host setup.
- `docs/`: README diagrams, with `.excalidraw` sources.
- `evals/`: skill trigger evals and their runner.

## License

David Banks's own files use the [MIT license](LICENSE). Every skill in `skills/` uses it, except the skills that the list below names. `long-explainer` uses MIT, but it runs the `explainer` skill, which keeps the terms below.

These files come from other projects and keep their own terms:

- `grill-me`, `grilling`, `handoff`, `to-questionnaire`, `wait-what`, `writing-for-agents`, `tdd`, and `review-standards-spec` (renamed from `code-review`) come from [mattpocock/skills](https://github.com/mattpocock/skills). They use the MIT license, with a copy in each folder. `writing-for-agents` adds two local sections to `SKILL-MECHANICS.md`.
- `hunk-review` and `hunk-extensions` come from the [hunkdiff](https://github.com/modem-dev/hunk) npm package. They use the MIT license, with a copy in each folder.
- `explainer` is adapted from [alejoamiras/aa-skills](https://github.com/alejoamiras/aa-skills/tree/main/skills/explainer). Its author permits this copy, but upstream has no license, so MIT does not cover this skill yet. The upstream author is being asked to add an MIT license. MIT terms will cover the skill when upstream adds that license. See [`skills/explainer/NOTICE`](skills/explainer/NOTICE).
- `instructions/AGENTS.md` quotes short passages from Google's writing guides under CC BY 4.0, and from other authors. See [writing sources](instructions/writing-sources.md).
- Each submodule in `vendor/` has its own `LICENSE` file, and all four use the MIT license. The `excalidraw-skill` license also names its upstream authors. `pr-map` includes third-party files under their own terms, and its README lists them.
