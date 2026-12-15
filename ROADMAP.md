# scoot roadmap

What is shipped is described in `SPEC.md`; this file is what comes next.
Dates are decisions, not promises.

## 0.1.0: first public release (released 2026-09-05)

Published on PyPI as `scootcli`, tagged `v0.1.0`, with `scoot.pyz` attached to the GitHub release.
Verified: a clean virtualenv installs it with no dependencies; tool-calling turns work on OpenAI (`gpt-5.3-codex`) and Ollama (`llama3.2`); the REPL renders in macOS Terminal and tmux.

Done since: CI and branch protection (0.1.0), image prompts and `--continue` verified live on both hosted providers (0.2.0), a real Linux install (0.4.0, which produced the first-run fixes and 0.5.0's scope).
Launch checklist closed 2026-09-06: bar, dock, paste, ESC, and `/c` copy verified by hand on a Linux terminal, and `/compact` on a real long session; both behaved as expected. iTerm2 itself has not had its own look yet.

## 0.2.0: Anthropic (released 2026-09-06)

The Anthropic Messages API adapter on the provider layer, live-verified on `claude-opus-5` (tool calling with thinking replay, streaming and non-streaming, images, resume) plus the `open_editor` tool, the non-interactive `run_shell`, and the spinner timer.

## 0.3.0: routing and a curl install (released 2026-09-06)

- ✅ **Install script** (2026-09-06). `install.sh` at the repo root, served raw from GitHub: checks for Python 3.9+, downloads the latest `scoot.pyz` from the GitHub release, installs it as `~/.local/bin/scoot`, prints a PATH hint. The README lists it as the second install option after `pipx`:
  `curl -fsSL https://raw.githubusercontent.com/sergenes/scootcli/main/install.sh | bash`
- ✅ **Routing** (2026-09-06). `providers/router.py`: `auto` is opt-in and routes once per turn from a classifier (optional), then `router.json` rules, then a default, then the built-in heuristic. Design note: routing is a model chooser at turn start rather than a provider wrapper, because a turn must stay on one model for reasoning and thinking replay to work; the pool still dispatches by prefix.
- ✅ Per-model spend in `/status`, `/route` explains decisions.

## 0.4.0: hooks and headless mode (released 2026-09-06)

The standard machine interfaces of a coding agent, so editors, automation, and remote-control tools can drive scoot without scraping its terminal.
Detailed plan: `docs/plans/0.4.0-hooks-and-headless.md`.

- **Hooks**: shell commands on lifecycle events (`SessionStart`, `UserPromptSubmit`, `PreToolUse`, `PostToolUse`, `Stop`, `Notification`, `SessionEnd`) with JSON payloads on stdin and decisions on stdout, configured in `~/.config/scoot/hooks.json` and `.scoot/hooks.json`. Payload shapes follow the de-facto standard set by Claude Code so existing hook scripts work with little change. `/hooks` lists them; `SCOOT_HOOKS=0` disables.
- **Headless mode**: `scoot --headless`, line-delimited JSON over stdin and stdout: prompts, notes, and approval answers in; streamed text, tool calls, approval requests, results, plan updates, usage, and errors out. Same sessions, tools, approvals, and hooks as the REPL. Versioned protocol.

## 0.5.0: scope (released 2026-09-06)

The workspace is the default, not a wall: a file tool that needs a path outside it asks once (this path, its directory, anywhere), with `--scope anywhere` / `/scope` to skip or manage; headless `scope_request`. Found on a real Linux run.

## Website: scootcli.org (parked)

The domain is bought and does nothing yet. The options weighed (a page, Firebase redirects, GoDaddy forwarding), the redirect config, and the GoDaddy steps are kept outside the repo in the maintainer's local `misc/` notes. Pick it up when there are users; until then the README keeps the raw GitHub install line.

## 0.7.0: hook compatibility (released 2026-09-06)

Hooks accept Claude Code's nested `hookSpecificOutput` decisions and match its tool names (`Bash`, `Write`, `Edit`, ...), so a `hooks.json` and its scripts written for Claude Code work with scoot unchanged; `tool_alias` in payloads; `cost` in headless `turn_end` and `--json` output.

## 0.8.0: remembered --model, resize repaint (released 2026-09-07)

`--model` on the REPL command line is saved like `/model`, so a plain `scoot` starts on it next time.
The dock repaints on `SIGWINCH`: the editor wakes at once, locates the transcript's end from the terminal's cursor report, scrolls it up if needed, and redraws region, bar, and input; a resize mid-turn is repaired the same way.

## 0.8.1: a model per folder (released 2026-09-07)

`/model X` and `--model X` are remembered for the workspace; `/model X everywhere` sets the fallback for every folder, `/model forget` drops the folder's choice, `/status` names the layer the model came from.

## 0.9.0: nothing gets lost (released 2026-09-07)

The first release driven by an outside review: worktree finish that never removes uncommitted work, atomic file writes with argument validation, failed-command output reaching the model, resume that keeps this run's approval mode, complete tool-result history after abort or interrupt, cut-off replies reported as incomplete, process-group cancellation for shell and hooks, socket shutdown on ESC, prompt SSE delivery, and a zipapp that exits with the real status.

## 0.10.0: trust boundaries (released 2026-09-08)

The remaining high-priority findings of the same review, the ones that change behaviour and documentation, all shipped:

- Project `.env` gets a narrow allowlist (R02): endpoint URLs, approval, scope, hooks, and config or state directories come only from flags or the user's own configuration.
- Project hooks require a one-time trust decision per repository, denies win over allows across project and global hooks, and provider key variables are stripped from hook environments (R01).
- The README security section says what is true: file tools are scoped, shell commands run with the user's normal access, the denylist is an accident guard (R03). The `yolo` default stays; `rm -r -f` and `git -C x push --force` join the denylist's normalisation.
- The stdlib search fallback and the workspace map skip symlinks and hidden or ignored files (R07); session redaction reaches tool arguments and replay items (R13); session ids are validated as basenames and malformed records are skipped on listing (R17).

## 0.11.0: clean edges (released 2026-09-09)

The review's medium findings, making the machine-facing and resource edges predictable and safe. Validated against the agents-at-work agent with no breakage. Closes the outside review across 0.9.0, 0.10.0, and 0.11.0.

- One-shot `--json` is exactly one JSON object on every exit path, diagnostics to stderr (R18).
- Untrusted terminal control characters stripped from diffs, tool output, transcript, and model text (R21).
- A fallback cycle that cannot alternate between two unavailable models (R16).
- "Allow this path" lasts one tool call, not the session; the `[A]` key and headless request ids shipped in 0.10.0 (R20).
- Bounded reads and captured output (R15): `read_file` refuses special files and reads the cap plus one byte, `run_shell`/ripgrep/hook output are drained into a 512 KB-per-stream buffer so a runaway command is killed at the timeout, and `AGENTS.md` is read with a cap.
- ripgrep errors told apart from "no matches", numeric config settings validated, and one shared atomic JSON writer for credentials, preferences, and sessions.

## 0.12.0: honest numbers (released 2026-09-10)

The review's remaining P2/P3 corrections. Shipped on `dev`:

- Whole-turn usage in `turn_end`, `--json`, and `--verbose`; per-model cost persisted across resume and cleared on `/reset`; vision and classifier calls accounted.
- Auto vision prefers the selected model's provider; image descriptions keep their original number; image-path detection no longer mangles the surrounding prompt.
- Test fixture clears all scoot/provider/proxy variables and cleans up its temp dir.

Deferred to a later release (both can affect the agents-at-work bridge, so they get their own careful commit):

- Proactive, shared compaction before large requests (a summarization round-trip and message rewrite now also in headless).
- One config-directory resolver across `.env`, hooks, keys, and preferences: must preserve the exact global `~/.config/scoot/hooks.json` path the bridge depends on.

## 0.13.0: keeping up (released 2026-09-11)

The review's last two corrections plus a status-bar polish. Verified safe for the agents-at-work bridge before release.

- One config-directory resolver (`SCOOT_CONFIG_DIR` → `XDG_CONFIG_HOME/scoot` → `~/.config/scoot`) for `.env`, hooks, keys, and preferences; the hooks path is unchanged for the common cases, and keys/prefs fall back to the legacy `~/.config/scoot` so no re-auth is needed.
- Proactive, shared compaction before each model request in the REPL, headless, and one-shot, keeping the most recent turn verbatim and bounding the summarized text.
- The status bar repaints live during a long turn and shows a per-turn `⚒ N` tool-call counter (interactive only).

## 0.14.2: no more stuck sessions (released 2026-09-25)

Outbound tool-call arguments are sanitized to valid JSON objects on the OpenAI and OpenAI-compatible wires, so a truncated (length-turn) or malformed tool call replayed to a validating provider can no longer get the session stuck; the call is kept so it still pairs with its result. The Anthropic wire already did this.

## 0.14.1: the model list fits (released 2026-09-23)

`/model` and `scoot models` cap the list per provider (active first, `… +N more`); `/model <provider>` and `scoot models --provider X` list one provider in full, so the picker no longer floods an unscrollable tmux pane.

## 0.14.0: on the clock (released 2026-09-19)

- xAI (Grok) and Groq as OpenAI Chat Completions `ProviderSpec` rows (`XAI_API_KEY`, `GROQ_API_KEY`).
- Date/time badges above each request and after each reply (with elapsed time); interactive only.
- `test` and `review` CLI presets; the "no provider ready" setup help now lists every hosted provider from the registry.

## Planned: 0.15.0 to 0.18.0

Planned 2026-11-18.
The items after 0.15.0 come from a review of ideas tried in mini_agent, scoot's predecessor, after scoot branched off at 0.0.19.
They are batched by the code they touch, so each module is opened once, and ordered by what a user can lose: work first, then what the agent can see, then comfort.
Every item starts with a failing test, and each release is checked against the agents-at-work bridge before it ships.

### 0.15.0: on the web

Released 2026-11-20.

- [x] **`web_search` (SearXNG).**
  Off unless `SCOOT_SEARCH_URL` is set, never auto-approved even in `yolo`, results marked untrusted, the endpoint not settable from a project `.env`.
  Design and threat model in [`docs/plans/web-search.md`](docs/plans/web-search.md).
  Live-tested 2026-11-20 against a real SearXNG.
- [x] **Two-key approval prompt.**
  `approve [a]` or `skip [s]` for every tool in the REPL; session-wide approval is the mode, not a key at the prompt.
- [x] **agents-at-work bridge:** updated and deployed for the shorter `options` on `web_search` (2026-11-20).
- [x] **Released:** merged to `main`, tagged `v0.15.0`, and uploaded to PyPI (2026-11-20).

### 0.16.0: picks up where it stopped

Reliability, in `agent.py`, `repl.py`, `headless.py`, `cli.py`, `sessions.py`, and `transport.py`.
The first two items hook the same turn-exit paths, so they are built and tested together.
Released 2026-11-20.

- [x] **Mid-turn session saves.**
  Today the session is saved once, at the end of a successful turn, so a crash or a killed terminal loses the whole turn, prompt included.
  Save the prompt before work, each proposed tool batch before execution, each completed tool result, and on every turn exit (errors and Ctrl-C too), in the REPL, headless, and one-shot.
  Resume already repairs missing tool results; partial failed model streams stay unpersisted.
- [x] **Persistent `/error` diagnostics.**
  The bar shows only a short `last_error` label.
  Keep the latest error per session outside model history so it survives compaction and restart: an atomic owner-only record through `store.py`, size-capped, with a metadata-only traceback (errno, status, stack locations; never exception text, locals, argv, credentials, or payloads).
  `/forget` removes it.
- [x] **Interrupt cancels a connection that is still being made.**
  ESC or a headless `interrupt` during the connect phase is honoured only after the 30 s connect timeout, because the watcher in `transport.py` can only shut down a socket that already exists.
  It applies to every provider request and to `web_search`; found in the 0.15.0 live pass with an unroutable host.
  Make the connect (direct and through the proxy, TLS handshake included) cancellable within the watcher's poll interval.
- [x] **List prices for the models in use.**
  `cost` is `null` for `anthropic/claude-haiku-5-5` and `openai/chat-latest`, so `/status` and the machine cost fields are blank for them.
  Review `pricing.py` against each provider's current list, and decide how an alias such as `chat-latest` is priced.
  Done: an alias is priced as the vendor lists it, newer versions get their own rows, and Claude Haiku 5.5's long-prompt tier is applied call by call.
- [x] **agents-at-work bridge:** checked against the mid-turn saves, the resume point after a kill, and the cost fields; no change needed (2026-11-20).
- [x] **PyPI page links:** the published description links to the repository files at the release tag instead of to pypi.org.
- [x] **Released:** merged to `main`, tagged `v0.16.0`, and uploaded to PyPI (2026-11-20).

### 0.17.0: sees the whole workspace

What the agent and the user can reach, in a new `pathpolicy.py`, `tools/search.py`, `workspace.py`, `project.py`, and `lineeditor.py`.
The path policy comes first: the search change and Tab completion both use it.

- [x] **Hidden files visible to the agent, behind one path policy.**
  `search` (ripgrep `--hidden` and the stdlib fallback) and the workspace map include dot-paths such as `.github/` and `.gitlab-ci.yml`.
  One shared `pathpolicy.py` excludes VCS internals, caches and venvs, `.scoot/` state, and secret-bearing files (`.env`, `.env.*` except examples, `*.pem`/`*.key`, SSH keys, `.netrc`, credential JSON); ripgrep results are re-filtered against it.
  It replaces the separate skip lists in `workspace.py`, `project.py`, and `tools/search.py`.
  A setting restores the old behaviour.
  Done: `SCOOT_HIDDEN_FILES=0` is the setting; `dist`, `build`, and `.vscode` stay searchable and are left out of the map and the `/init` scan only.
  This reverses part of R07 (0.10.0) on purpose, so the secret exclusions and the symlink rule get their own regression tests.
- [x] **`search` takes a `path`.**
  An optional base directory, inside or outside the workspace, so the agent can grep a sibling repo; today `read_file` and `list_dir` can leave the workspace through the scope prompt but `search` is fixed to the root.
  An outside path goes through the same scope prompt; both backends walk under the resolved base, with the symlink and path-policy exclusions kept.
- [x] **Read grants in `/status`.**
  Check that session directory grants from the scope prompt are listed in `/status`, and add them if not.
  Done: it showed a count only; each granted path is now listed.
- [x] **Tab completes file paths and lists matches.**
  An ambiguous `/command` prefix lists every match on the first Tab, then cycles.
  Any other word completes as a path relative to the workspace root (or absolute or `~`): a unique match is inserted (directories end in `/`), several extend to the common prefix, a second Tab lists them in columns.
  Dot-entries only when a `.` is typed; noise directories from the path policy never.
- [x] **CI runs both search backends:** the workflow installs ripgrep, so the ripgrep cases no longer skip there.
- [x] **Released:** merged to `main`, tagged `v0.17.0`, and uploaded to PyPI (2026-11-27).

### 0.18.0: knows where it is

The status bar and the model settings, in a new `gitinfo.py`, `panel.py`, `lineeditor.py`, `commands/effort.py`, and `config.py`.
Both bar segments change `build_status_text`, so the bar's width budget is settled once.

- [x] **Git branch in the status bar and banner.**
  `⌂ folder (branch)·id` and `root: … (branch)`.
  Read `.git/HEAD` directly (no subprocess, follow worktree `gitdir:` files), refresh on every bar repaint so shell checkouts and `/worktree` show up, `@<sha7>` when detached, omitted outside Git, long names middle-truncated.
- [x] **Idle branch refresh.**
  The line editor wakes on a `select` timeout (10 s by default, a setting, `0` turns it off) and repaints the bar only when the branch changed, without disturbing the caret or the input.
  Click-to-refresh through mouse reporting is not planned: it disables the terminal's native text selection.
- [x] **`/effort` command with a bar indicator.**
  `SCOOT_EFFORT` is environment-only today.
  A live `/effort low|medium|high|xhigh|off` updates the running config and is saved as a preference; an explicit `SCOOT_EFFORT` still wins.
  A short letter beside the model in the bar, hidden for models that take no effort.
  Done: the letter is the effort the model is really sent, and `off` is accepted by the variable and the flag too.
- [x] **Larger default budgets.**
  Decide whether to raise `SCOOT_MAX_STEPS` from 50 to 100 and `SCOOT_COMPACT_AT` from 100,000 to 200,000 context tokens, against the default models' windows.
  Done: steps are 100. The compaction threshold is no longer one number: it follows each model's context window (80% of it, 200,000 at most, under a price step), which also makes small local models compact in time.
- [x] **Bar width budget:** a narrow terminal drops whole segments, least important first, and shortens the branch before the error goes.
- [x] **Released:** merged to `main`, tagged `v0.18.0`, and uploaded to PyPI (2026-12-01).

### 0.18.1: current models

- [x] **OpenAI default model.**
  OpenAI shuts `gpt-5.3-codex` down on 2027-04-01 (notice of 2026-10-01) and names `gpt-6.2-sol` as the replacement.
  Done: `gpt-6.2-sol` is the default, checked live with a tool-calling turn at `high` effort; `gpt-5.3-codex` stays in the preferred list until it is gone.
- [x] **GPT-6 in the tables:** reasoning effort is sent to GPT-5 and every later generation; prices, input budgets, and the 272,000-token price step were re-checked against OpenAI's pages on 2026-12-09.
- [x] **Installer checksum:** `scripts/build.sh` writes `dist/scoot.pyz.sha256`, the release carries it next to `scoot.pyz`, and `install.sh` refuses a download that does not match.
- [x] **Released:** merged to `main`, tagged `v0.18.1`, and uploaded to PyPI (2026-12-09).

## Planned: 0.19.0 to 0.21.0

### 0.19.0: works in the IDE

The JetBrains terminal, inline editing, and `@` file references, in a new `termcaps.py` and `mentions.py`, and in `panel.py`, `lineeditor.py`, and `repl.py`.

- [x] **Terminal profiles.**
  `termcaps.py` reads `TERMINAL_EMULATOR` and `TERM_PROGRAM` into a profile that picks the bar: `region` (pinned, with the dock) or `inline`.
  `SCOOT_TERMINAL` and `SCOOT_BAR` override it, an unknown value is a configuration error, and `/status` shows the result.
- [x] **The JetBrains terminal.**
  JediTerm mishandles the scroll region and absolute cursor moves, so every keystroke redrew onto a new line.
  It gets the inline bar: the status line above each prompt, erased on submit so the transcript keeps no copies.
  Checked by hand in IntelliJ on 2026-12-14.
- [x] **Inline line editing.**
  Without the dock (the JetBrains terminal, `--no-dock`, `--no-panel`) the prompt was plain `input()`: ↑ printed `^[[A` and Tab did nothing.
  The editor now runs inline with carriage return, erase-below, and relative moves only: history, completion, and Ctrl-S work, and a long prompt wraps onto up to 12 rows.
  Tests replay the output on a screen model (`tests/vtscreen.py`) and check that no absolute move is sent.
- [x] **`@` file references:** `@path` attaches a workspace file to the prompt under the path policy (no secrets, binaries, symlinks, or paths outside the root), 100 KB per file and 300 KB per prompt; `@` and Tab complete it; REPL, one-shot, and headless alike.
- [x] **Case-insensitive completion:** exact case first, then case ignored, with the name on disk inserted (directories too).
- [x] **No made-up image descriptions:** a text-only chat model is no longer used as the image describer; an image that cannot be read is reported to the user.
- [x] **tmux keeps the pinned bar** even when its server was started from the JetBrains terminal.
- [x] **Released:** merged to `main`, tagged `v0.19.0`, and uploaded to PyPI (2026-12-14).

### 0.20.0: reads well

What the answer looks like and how you talk to a running turn.

- [ ] **Markdown rendering of answers.**
  Answers are printed as raw Markdown today.
  Render headings, emphasis, inline code, fenced code (verbatim, never wrapped), lists with hanging indents, quotes, tables (raw when too wide), links, and rules, in a stdlib-only `markdown.py`.
  Streaming renders line by line and holds back only the unfinished line.
  Sessions, `/copy`, and Ctrl-S keep the raw Markdown; piped output, `--json`, and `NO_COLOR` stay unrendered; one setting turns it off.
- [ ] **Clickable file links.**
  A workspace path in an answer (`src/scootcli/repl.py:120`) becomes an OSC 8 hyperlink, only when the file exists under the workspace root and never inside a code fence.
- [ ] **Type-ahead notes.**
  Ctrl-N asks for one line at the next model call.
  Typing while a turn runs should be enough: the draft shows beside the spinner, Enter queues it for the next model call, ESC still interrupts.
- [ ] **Escape sequences split across streamed chunks:** write the failing test first; fix only if it fails.
- [ ] **`max` effort:** GPT-6 and GPT-5.6 accept `max`; `/effort` stops at `xhigh`. Add it with a per-model cap, as Anthropic models already have.

### 0.21.0: reads the web

Web fetch (`fetch_url`), since `web_search` returns URLs the agent cannot read yet.
The design is in the backlog below and in `docs/plans/web-fetch.md`.

## Later, as configuration rows

- OpenRouter, LM Studio, vLLM: each is a `ProviderSpec` once its Responses or Chat Completions support is checked (xAI and Groq shipped in 0.14.0).
- Cursor has no public model API; nothing to add.

## Backlog

Verification done 2026-09-06, on Linux by hand: bar, dock, paste, ESC, `/c` copy, and `/compact` on a real long session, all as expected.
Still owed: the same look in iTerm2, and more Linux runs as the first users report (the first two each found a real problem, the third found none).

Small, released in 0.6.0 (2026-09-06): cost per model in `/status`, the opt-in update check, the Ctrl-N mid-turn note, classifier guidance, `install.sh --uninstall`.

Larger:
- Web fetch: a gated, opt-in `fetch_url` tool so the agent can read a page (docs, changelogs, error explanations). Off by default, never auto-approved even in `yolo`, SSRF-guarded, text-only, size-bounded, through the existing transport. Search is deferred. Design note and threat model in [`docs/plans/web-fetch.md`](docs/plans/web-fetch.md).
- Windows: the input dock and ESC handling use termios and raw mode, so scoot runs on Windows only under WSL today; a native path needs the `msvcrt` equivalents and a status bar that survives the console.
- Auto-attach specific open files beyond the injected repo map.
- Interactive editing of tool arguments with a real editor (the line-prompt version left with the two-choice approval prompt in 0.15.0).
- Wordmark banner (figlet) next to the mascot, if it can be made clean.
