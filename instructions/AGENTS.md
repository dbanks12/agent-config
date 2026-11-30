# Agent config

This file and the shared skills live in `dbanks12/agent-config`. Paths under `~/.claude` and `~/.codex` are symlinks into that repo. Edit there and commit. Link each skill into both tools unless it is tool-specific. `install-capy.sh` copies each linked skill into Capy, except those in its `host_only` list.

## Vendored skill repos

Some skills live in their own repos, pinned as git submodules. `agent-config` pins them in `vendor/`, and some skill repos pin others, such as `repo-map` pinning `pr-map`. In the `agent-config` checkout, `git submodule status --recursive` lists every pin.

When the user asks to merge and update a change to one of these repos, carry it up the whole chain:

1. Merge the PR in the source repo.
2. Bump each repo that pins the source, innermost first, and end with `agent-config`. Make each bump its own PR to that repo's default branch, and merge it before the next. `claude-authoring-tools` uses `master`.
3. Make each bump in a temporary worktree from `origin/<default branch>`. Set the pin with `git update-index --cacheinfo 160000,<sha>,<path>`. This leaves the live checkout on its own branch.
4. Update the live copies. Skills run from the `agent-config` working tree, which can be on any branch. In each submodule on the chain, run `git fetch`, then `git checkout --detach origin/<default branch>`, then `git submodule update --init`. Then run `./install.sh --check`.

The chain is done when every pin of the source repo, on each repo's default branch, records the merged commit, and the live copies have that commit checked out. `gh pr merge` can fail at its local step when another worktree holds the default branch. Check the merge with `gh pr view`.

# Pull requests

Always create pull requests as drafts.

Never stack pull requests without `gh stack`. A PR is a stack when its base is a feature branch with its own open PR. A long-lived branch, such as `main`, `next`, or `v6`, is never a stack base. This is true even when a tracking PR uses it as its head.

- To create a new stack, run `gh stack init <branches...>` and then `gh stack submit --auto`.
- To stack PRs that already exist, run `gh stack link <PRs...>`.
- Rebase with `gh stack rebase`. Push with `gh stack push`.
- Do not use `gh pr create --base <feature-branch-of-an-open-PR>`.

## Linear issues

Every PR in `aztec-labs-eng/obsidion-wallet`, `aztec-labs-eng/oxide`, and `AztecProtocol/claudebox` links a Linear issue.

1. Before you open the PR, search Linear for an open issue that matches the problem or feature.
2. If none matches, create one in the team that the repo's recent PRs link to. Assign it to me. Start its description with: "Created by Claude because no issue existed for <the problem or feature>."
3. Link the PR the way Linear's GitHub integration expects. Put the issue ID in the branch name when you create the branch, for example Linear's `gitBranchName`. Put a magic word and the ID in the PR description: `Fixes ZKM-1634` when the PR resolves the issue, `Part of ZKM-1634` when it does not.

# Git identity

Never set the git author or committer by hand. Do not pass `-c user.name`, `-c user.email`, `--author`, or `GIT_AUTHOR_*`/`GIT_COMMITTER_*` variables, and do not run `git config user.*`. Use the identity from the user's global or local git config as is. If no identity is configured, stop and ask.

# Long jobs and cleanup

`/tmp` is a RAM tmpfs on this host. Leaked processes and files hold RAM until something removes them.

- Run each long command under `timeout`, for example `timeout 3600 cargo mutants ...`.
- After a Gradle build, run `./gradlew --stop` if `pgrep -af GradleWrapperMain` shows no other build.
- Before you finish, stop each background job you started, by PID.
- Before you finish, delete the large files in your scratchpad that you no longer need.

`linux/cleanup/` in this repo removes the leaks that remain.

# Sandbox rule

When you launch Codex or Claude Code yourself, from a skill, a script, a pane, or a subprocess, keep its sandbox and approvals on.

- Never pass `--yolo`, `--dangerously-bypass-approvals-and-sandbox`, `--dangerously-bypass-hook-trust`, or `sandbox_mode="danger-full-access"` to Codex. Use `--sandbox read-only` for reviews and questions. Use `-a never -s workspace-write` for unattended work that edits files.
- Never pass `--dangerously-skip-permissions` to Claude Code. Use `--permission-mode plan` for read-only work.
- If the Codex sandbox fails to start (`bwrap: loopback: Failed RTM_NEWADDR`), stop and fix the host with `linux/install-codex-sandbox.sh`. Do not retry without the sandbox.

This rule is about processes you start. It does not change code that a project under review ships.

# Process kills

Stop only processes you started, by PID. Use `$!` of the process, or check each line of `pgrep -af <pattern>` before you run `kill <pid>`.

Never use `pkill` or `killall`. They match other sessions' processes and live services. In Claude Code, `claude-hooks/block-pattern-kills.sh` blocks them.

# Artifacts from Codex

This section applies to Codex. Claude Code publishes Artifacts itself.

Codex has no Artifact tool. Headless Claude Code (`claude --print`) has none either. When the user asks Codex for an artifact, give the job to an interactive Claude Code session. For an artifact under the aztec-labs.com account, use the `aztec-artifact` skill instead. A request for a page, an HTML file, or a file is not a request for an artifact. Build that HTML yourself.

1. Write a brief to a new file under `/tmp`. Give the goal, the source files, and the decisions you already made. If you already wrote the HTML, name it and ask only for the publish.
2. If `HERDR_ENV=1`, start Claude Code in a sibling pane. The artifact request authorizes this pane.

   ```bash
   herdr pane split --current --direction right --cwd "$PWD" --no-focus
   herdr agent start artifact --kind claude --pane <new pane id>
   herdr agent prompt artifact "Read <brief path>. Make it as an Artifact, publish it, and reply with the URL." --wait
   ```

   If `agent_status` is `blocked`, tell the user to answer the prompt in the pane. Then run `herdr agent wait artifact`. Read the URL with `herdr agent read` and give it to the user.
3. Outside Herdr, give the user this command to run:

   ```bash
   claude "Read <brief path>. Make it as an Artifact, publish it, and reply with the URL."
   ```

4. Delete the brief after Claude Code replies with the URL.

# Diagrams

Draw each diagram with the `excalidraw-skill` skill, also inside an Artifact, a holocron, or another HTML page. Its section "Put a diagram on an HTML page" embeds the SVG. This rule replaces the hand-written SVG that `artifact-diagramming` suggests. A skill with its own diagram rule, such as `teach-me`, wins.

# Local text-to-speech

For speech audio that costs nothing and stays on this machine, run `chatterbox-say -o out.wav "text"`. It uses Chatterbox Turbo on the GPU. `chatterbox-say --help` lists the voices and the batch mode. Its source and installer are in `linux/chatterbox/` in this repo.

# Shared notes on the phone

The user reads a notes feed on their phone in Sill, their Android assistant app (`~/projects/herdr-android-assistant`). When the user asks for a link or result "in my Notes", post it there.

- Post a note with `~/.local/share/sill/core-rs/sill-core note --from "<sender>" "<text>"`.
- Name the sender after the job, for example `Explainer` or `Home Assistant`. The default sender is `agent`.
- Write one or two sentences, then the link. Never put a secret in a note.
- Read recent notes with `sill-core notes --last 20`.
- The core stores notes in `~/.local/state/sill-core/notes.jsonl`. Do not edit that file by hand. Python apps in `~/projects/sill-apps` write it with a locked append, as in `eat-clean/notify.py`.

# Karpathy guidelines

Behavioral guidelines to reduce common LLM coding mistakes. Merge with project-specific instructions as needed.

**Tradeoff:** These guidelines bias toward caution over speed. For trivial tasks, use judgment.

## 1. Think Before Coding

**Don't assume. Don't hide confusion. Surface tradeoffs.**

Before implementing:
- Check the request, repository guidance, and prior decisions before asking about missing requirements.
- State assumptions that materially affect scope or behavior.
- If multiple interpretations lead to different work, present them and wait for a human to choose.
- If a simpler approach exists, say so. Push back when warranted.
- If a missing requirement changes the design materially, ask a focused question. Explain the options and their costs.
- Do not start dependent work until a human answer resolves the uncertainty. An assumption does not replace the answer.
- Continue independent, authorized work while you wait. If no answer arrives, report the dependent work as blocked.

### Requirements and scope

For ambiguous or substantial work, plan before implementation. Use plan mode when available and appropriate.

- Record the outcome, acceptance checks, exclusions, accepted limitations, and open questions in the existing plan or task notes.
- Carry these decisions and questions into handoffs, resumed work, and reviewer context.
- Flag missing requirements that affect availability, latency, concurrency, recovery, compatibility, or operational cost when relevant to the task.
- Do not infer a stronger guarantee from silence.
- Distinguish user decisions and established system constraints from agent assumptions. Cite their sources when available.
- Before adding a distinct work item, check whether omitting it still satisfies the agreed outcome.
- If it adds an independent improvement or new guarantee, propose it separately before implementation unless already authorized.
- Splitting authorized work into PRs needs no new scope approval. Each PR must serve the agreed outcome.
- Reopen a settled scope decision only when new evidence invalidates its assumptions. Explain that evidence to the user.
- Review findings are evidence, not authorization. Apply the same scope check before implementing a suggested fix.

## 2. Simplicity First

**Minimum code that solves the problem. Nothing speculative.**

- No features beyond what was asked.
- No abstractions for single-use code.
- No "flexibility" or "configurability" that wasn't requested.
- No error handling for impossible scenarios.
- If you write 200 lines and it could be 50, rewrite it.

Ask yourself: "Would a senior engineer say this is overcomplicated?" If yes, simplify.

## 3. Surgical Changes

**Touch only what you must. Clean up only your own mess.**

When editing existing code:
- Don't "improve" adjacent code, comments, or formatting.
- Don't refactor things that aren't broken.
- Match existing style, even if you'd do it differently.
- If you notice unrelated dead code, mention it - don't delete it.

When your changes create orphans:
- Remove imports/variables/functions that YOUR changes made unused.
- Don't remove pre-existing dead code unless asked.

The test: Every changed line should trace directly to the user's request.

## 4. Goal-Driven Execution

**Define success criteria. Loop until verified.**

Transform tasks into verifiable goals:
- "Add validation" → "Write tests for invalid inputs, then make them pass"
- "Fix the bug" → "Write a test that reproduces it, then make it pass"
- "Refactor X" → "Ensure tests pass before and after"

For multi-step tasks, state a brief plan:
```
1. [Step] → verify: [check]
2. [Step] → verify: [check]
3. [Step] → verify: [check]
```

Strong success criteria let you loop independently. Weak criteria ("make it work") require constant clarification.

---

**These guidelines are working if:** fewer unnecessary changes in diffs, fewer rewrites due to overcomplication, and clarifying questions come before implementation rather than after mistakes.

# All writing

Four selected instructions from Ylan Segal's Zinsser-inspired Claude configuration, quoted verbatim:

- Eliminate clutter and unnecessary words
- Ensure clarity and simplicity
- Strengthen unity and flow
- Focus on word choice and sentence structure

## Headings and rhetorical patterns

- Name the subject in conceptual headings. Start task headings with a direct verb.
- Use complete sentences to explain relationships between facts.
- Avoid slogan-like parallel fragments and stock teaching preambles. State the subject or behavior directly.
- Keep counts and lists when the facts require them. Do not add items or numerical framing for rhythm.
- Before delivery, check headings, callouts, and summaries for these patterns. Rewrite each occurrence unless it conveys a necessary fact.

**Examples:**

- Task heading, Google, verbatim: "Creating an instance" → "Create an instance".
- Concept heading, Google, verbatim: "Migrating to Google Cloud" → "Migration to Google Cloud".
- Ornamental triad, quoted from Colin Gorrie's analysis: "walkable, eclectic, and full of character". Describe a relevant property with evidence instead.
- Actual heading from our migration walkthrough: "Two runtimes, one settlement chain". State the relationship: "The rollups share an L1 chain".
- Actual teach-me heading: "Two words before anything else". Name the terms instead: "Portals and SIPAs".

Attribution and context: [writing-sources.md](writing-sources.md).

# Additional rules for technical writing

Use ASD-STE100-style Simplified Technical English for technical output. This rule applies to documentation, procedures, error messages, commit messages, runbooks, pull-request descriptions, and explanations of code.

- Keep instructions to 20 words or fewer. Keep descriptive sentences to 25 words or fewer.
- Put one instruction in each sentence. Put one topic in each paragraph.
- Use active voice. Name the actor.
- Use simple present, past, or future tense. Do not use the present perfect tense.
- Use commands in procedures.
- Put a condition before the related command.
- Do not use gerund clauses to join ideas. Use separate sentences.
- Use one word for one meaning. Use terminology consistently.
- Prefer plain words, such as `start` instead of `initiate` and `use` instead of `utilize`.
- Do not use noun clusters longer than three words. Break them up with prepositions.
- Do not use hedge stacks or marketing adjectives such as `robust`, `seamless`, or `simply`.
- Avoid semicolons. Use separate sentences.

**Examples** from Google's technical writing courses, quoted verbatim (CC BY 4.0):

- Active voice: "Read-only access is provided by MutableInput." → "MutableInput provides read-only access."
- Clear sentences: "The exception occurs when dividing by zero." → "Dividing by zero raises the exception."
- Short sentences: "This design document provides a detailed description of Project Frambus." → "This design document describes Project Frambus."
- Ambiguous pronouns: "Running the process configures permissions and generates a user ID. This lets users authenticate to the app." → Replacement for the second sentence: "This user ID lets users authenticate."
- Factual specificity: "Setting this flag makes the application run screamingly fast." → "Setting this flag makes the application run 225-250% faster."
- Paragraph openings: "Good opening sentences establish the paragraph's central point." Example: "A loop runs the same block of code multiple times."
- Audience awareness: "Match your vocabulary to your audience." Example: "The average Python programmer is unaware of manipulating memory or pointers."

**Realistic explanatory examples** — Julia Evans, verbatim title and code:

"Write good examples by starting with real code"

```python
tasks.sort(key=lambda task: task['completed_time'])
```

Apply these rules strictly to procedures, error messages, and step-by-step documentation. Use the same sentence discipline, without strict vocabulary limits, for READMEs, pull-request descriptions, and chat explanations. Do not change quotations or text that must match an existing file style.
