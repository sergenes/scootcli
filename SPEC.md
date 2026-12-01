# scoot: behaviour specification

This document describes what `scoot` 0.1.0 does, as shipped.
It is the reference for what a change must preserve; what is planned lives in `ROADMAP.md`, and why things are built the way they are lives in `DESIGN.md`.
Each numbered statement is testable, and most have a network-free test.

## 1. Identity and constraints

1.1 The command is `scoot`; the PyPI distribution and the Python package are `scootcli`.
1.2 The implementation uses only the Python standard library and runs on Python 3.9 or newer on macOS and Linux.
1.3 The tool ships as a wheel, an sdist, and a single-file zipapp (`scoot.pyz`) that runs without installation.
1.3a `install.sh` at the repository root installs the zipapp from the latest GitHub release (or `SCOOT_VERSION`) as `SCOOT_INSTALL_DIR/scoot` (default `~/.local/bin`), after checking for Python 3.9+ and verifying the download runs; it prints the PATH line for the user's shell when needed; `install.sh --uninstall` removes the command and leaves config and sessions.
1.3b `scoot --check-update` asks PyPI once (2 s timeout) and prints the current and latest versions with the upgrade command, exit 1 when PyPI cannot be reached; with `SCOOT_UPDATE_CHECK=1` the REPL does the same check in the background at start and shows `⬆ x.y.z` in the status bar and in `/status`. Nothing contacts PyPI otherwise.
1.4 Nothing scoot does requires network access except calls to the configured model providers.

## 2. Providers and models

2.1 A model id is `provider/model` (`openai/gpt-5.3-codex`, `ollama/llama3.2`).
A bare model name is resolved against the default provider.
2.2 Built-in providers are `openai` (OpenAI Responses API, key `OPENAI_API_KEY`, required), `anthropic` (Anthropic Messages API, key `ANTHROPIC_API_KEY`, required, default model `claude-opus-5`), `xai` (Grok, Chat Completions API at `https://api.x.ai/v1`, key `XAI_API_KEY`, required), `groq` (Chat Completions API at `https://api.groq.com/openai/v1`, key `GROQ_API_KEY`, required), and `ollama` (local Responses API at `http://localhost:11434/v1`, no key).
2.3 The default provider is `SCOOT_PROVIDER` when set; otherwise the first registered provider that requires a key and has one; otherwise `ollama`.
2.4 The model preference is `default` unless set: the default provider's first preferred model (`gpt-5.3-codex` for OpenAI, `llama3.2` for Ollama).
2.5 The `auto` preference routes once per turn, at the first model call, and the turn stays on that model.
Order: a configured classifier (a small model asked "simple, coding, or hard?", mapped to a tier), then the rules in `~/.config/scoot/router.json` or `SCOOT_ROUTER` (first match wins; conditions `complex`, `has_images`, `needs_tools`, `est_tokens_over`, `prompt_matches`; a rule naming a provider without a key is skipped; an unknown condition never matches), then the file's `default`, then the built-in heuristic over the live model list: a strong coding model for multi-step or editing prompts, a cheaper one for short questions, never a dated snapshot id when a plain id exists, falling back to the `default` resolution when the list is empty.
An invalid rules file is reported by `/route` and the built-in heuristic applies.
2.5a `/route` shows the rule source, the rules, the classifier, and the last decision with its reason, and warns when the classifier is a local model; `/status` shows tokens, cached tokens, calls, and cost per model plus the session total.
2.5b Cost uses the list prices in `pricing.py` (per million tokens, with cached input at its own rate), stamped with the date they were last checked; a model without a known price shows `?` and makes the session total `?`; local models cost zero.
A version with its own price is listed under its own id prefix and the longest match wins; a moving alias (`chat-latest`) is priced as the vendor lists the alias.
A model priced by prompt length (Claude Haiku 5.5 above 100000 prompt tokens) is priced call by call, each at its own tier.
2.6 `scoot models` lists models from every configured provider with qualified ids, grouped by provider, marking the default, capped per provider (`--provider NAME` shows one in full); providers that fail to answer are reported, not fatal. In the REPL, `/model` shows the same capped grouping (active model first) and `/model <provider>` lists one provider in full.
`--provider NAME` restricts the list; `--json` returns `{"models": [...], "errors": {...}}`.
2.7 Each provider's base URL can be overridden with `SCOOT_<PROVIDER>_BASE_URL`.
2.8 Requests to `openai` carry `reasoning.effort` from `SCOOT_EFFORT` (`low` | `medium` | `high` | `xhigh`, default `medium`) for reasoning models, `store: false`, and no `temperature`; requests to `ollama` carry `temperature` when given and no `reasoning`.
2.8b `/effort low|medium|high|xhigh|off` changes the effort for the running session from the next model call and saves it in `preferences.json`; `off` sends no effort.
At launch the order is `--effort`, then `SCOOT_EFFORT`, then the saved choice, then `medium`; `/status` names which one applied and what the active model is sent.
2.8a Requests to `anthropic` carry `x-api-key` and `anthropic-version` headers, a required `max_tokens` (32000 unless the caller sets one), the system prompt as `system`, tools as `input_schema`, `tool_choice: auto`, top-level `cache_control: ephemeral`, `output_config.effort` from `SCOOT_EFFORT` (capped at `high` on 4.6 models, omitted on Haiku), `thinking: adaptive` only on models where omitting it would disable thinking (Opus 4.6/4.7/4.8, Sonnet 4.6), no sampling parameters, and on Claude Opus 5 and Fable `fallbacks: "default"` with its beta header unless `SCOOT_ANTHROPIC_FALLBACKS=0`.
2.8b All `tool` results of one step are sent to Anthropic in a single user message; a `stop_reason` of `refusal` becomes an error with a hint rather than an empty answer.
2.9 Output items a provider returns (for example encrypted reasoning) are stored on the assistant message, tagged with the producing model, and replayed verbatim only when the same model is called again; another model receives a rebuilt message without them.
2.10 A model call that fails with a transient error (network, timeout, 429, 5xx) is retried up to three times with capped, jittered backoff, never after streamed text has reached the screen; a 401 fails immediately with a hint naming the key variable and `scoot auth`.
2.10a A stream that ends with no events, or carries events that cannot be parsed, is an error; a stream that closes before the provider's terminal event (no `finish_reason` and no `[DONE]`, no `response.completed`, no `message_delta`) yields an incomplete reply (§5.11), never a completed one.
2.11 Usage is normalized to `prompt_tokens`, `completion_tokens`, and `total_tokens` whatever the provider calls them.

## 3. Authentication

3.1 API keys are looked up per provider in this order: the provider's environment variables, then `~/.config/scoot/credentials.json`.
3.2 `scoot auth` (and `/auth`) lists every provider with its key source (`env:NAME`, `saved`, `no key`, or `no key needed`), marks the default, and shows the base URL.
3.3 `scoot auth set <provider>` reads a key with hidden input, validates it by listing the provider's models, and only then saves it with directory mode `0700` and file mode `0600`.
3.4 `scoot auth clear <provider>` forgets the saved key and says so when a key from the environment still applies.
3.5 Keys are never printed; key-shaped strings (`sk-…`, GitHub tokens, Bearer values, JWTs) are redacted from all output, including error messages and saved sessions.
3.6 When no provider can take a request (no key for a hosted provider, or the local server does not answer a TCP probe), the REPL still opens: the banner's first line says "no provider set up yet", a setup block listing `scoot auth set openai`, `scoot auth set anthropic`, and `ollama pull llama3.2` prints under the banner, the status bar shows `not set up` and `none · run /auth`, and one-shot mode prints the same block and exits 1.
Readiness is checked for the provider of the active model, at start and again after `/auth set`, `/auth clear`, and `/model`; when a hosted key exists but the chosen local server is down, the message points at `/model` or `--provider` instead.

## 4. Configuration

4.1 Precedence, highest first: CLI flag, environment variable, project `.env`, global `~/.config/scoot/.env`, default.
4.2 The project `.env` is the nearest `.env` found walking up from the workspace root (`--root` when given, else the current directory); the global file lives in scoot's config directory.
4.2a scoot resolves its config directory one way everywhere (global `.env`, hooks, saved keys, preferences): `SCOOT_CONFIG_DIR` if set, else `XDG_CONFIG_HOME/scoot` if set, else `~/.config/scoot`; saved keys and preferences also read the legacy `~/.config/scoot` as a fallback so setting `XDG_CONFIG_HOME` does not orphan them.
4.3 Only keys named `SCOOT_*`, the providers' key variables, and `HTTPS_PROXY` / `NO_PROXY` are imported from a `.env` file; other keys are ignored.
4.3a The project `.env` gets a narrower allowlist than the global one: it may not set `SCOOT_<PROVIDER>_BASE_URL`, `HTTPS_PROXY` / `NO_PROXY`, `SCOOT_APPROVAL`, `SCOOT_SCOPE`, `SCOOT_ROOT`, `SCOOT_SEARCH_URL`, `SCOOT_HOOKS`, `SCOOT_CONFIG_DIR`, or `SCOOT_STATE_DIR`.
A project value for one of them is ignored and named in a notice at start (`Config.ignored_project_keys`), so a cloned repository cannot redirect an authenticated request, run code, widen what the tools may touch, or move scoot's files.
4.4 `.env` lines may carry an `export` prefix and single or double quotes; a variable already set in the environment is never overridden.
4.5 `/status` shows which `.env` files were read.
4.6 Settings and their variables: provider `SCOOT_PROVIDER`, model `SCOOT_MODEL`, effort `SCOOT_EFFORT`, approval `SCOOT_APPROVAL`, steps `SCOOT_MAX_STEPS`, compaction threshold `SCOOT_COMPACT_AT`, timeout `SCOOT_TIMEOUT`, root `SCOOT_ROOT`, streaming `SCOOT_STREAM`, panel `SCOOT_PANEL`, dock `SCOOT_DOCK`, resume policy `SCOOT_RESUME`, workspace map `SCOOT_WORKSPACE_CONTEXT`, hidden files `SCOOT_HIDDEN_FILES`, idle branch check `SCOOT_BRANCH_REFRESH`, labels `SCOOT_LABELS`, verbosity `SCOOT_VERBOSITY`, images `SCOOT_IMAGES`, vision model `SCOOT_VISION_MODEL`, image size cap `SCOOT_IMAGE_MAX_BYTES`, logo `SCOOT_LOGO`, emoji label `SCOOT_EMOJI`, state directory `SCOOT_STATE_DIR`, config directory `SCOOT_CONFIG_DIR`.
4.7 A model chosen with `/model` and the `/logo on|off` choice persist in `~/.config/scoot/preferences.json`; an explicit flag or variable overrides them for that run.

## 5. The agent loop

5.1 One user turn runs up to `SCOOT_MAX_STEPS` model calls (default 100).
Each call receives the system prompt, the conversation, and the schemas of all registered tools.
5.2 If the reply carries tool calls, each is approved (see §7) and executed, its result appended as a `tool` message, and the loop continues; a reply without tool calls ends the turn.
Every tool call in a reply gets a `tool` message, also when the batch is aborted, interrupted, or cut off (the message says the call was not executed); a saved session missing one is completed on load.
Arguments that are not a JSON object never run a tool; the model is told to call it again.
5.3 A trailing `DONE` sentinel in the final answer is stripped before display.
5.4 On reaching the step limit the REPL asks whether to continue for another batch; one-shot mode stops.
5.5 A context-length error triggers one automatic compaction (§9) and a retry; a model-unavailable error switches to another model and retries, never re-selecting a model that already failed this turn (rules, classifier, default, and heuristic all skip the failed set) and bounded so it cannot alternate between two unavailable models.
5.6 Streaming is on by default: tokens print as they arrive, the turn stays interruptible, and `--no-stream` or `--json` disables it.
5.7 A compact workspace map (git branch and dirty count, bounded file tree) is injected into the system prompt each turn unless `--no-workspace`.
The tree follows the path policy (6.3a), also leaves out build output (`dist`, `build`) and editor settings, and lists dot-names after the others.
5.8 An `AGENTS.md` at the workspace root is injected into the system prompt when present; `/init` generates one.
5.9 Pressing ESC during a turn cancels the in-flight request or tool at once, prints an interruption notice, and keeps the conversation.
5.9a The interrupt is honoured while a connection is still being made (name lookup, TCP connect, proxy `CONNECT`, TLS handshake), within the same poll interval as an open connection, and does not wait for the 30-second connect timeout; a connection that completes after the interrupt is closed.
5.10 Pressing Ctrl-N during a turn asks for a one-line note at the next model call (the spinner's hint says `^n note`); the note is delivered to the model as a user message before that call, the same path headless mode's `note` uses.
5.11 A reply the model could not finish, because it reached its output limit or the stream closed early, ends the turn as `incomplete`: the partial text is shown with a warning, one-shot mode exits 1, headless mode reports `status: incomplete`.
Tool calls in such a reply are not executed; the model is asked once to retry, then the turn ends as `incomplete`.

## 6. Tools

6.1 Built-in tools: `read_file`, `list_dir`, `search`, `write_file`, `edit_file`, `run_shell`, `open_editor`, `update_plan`, and the opt-in `web_search` (6.5a).
6.2 Paths are resolved against the workspace root with `~` expanded; the workspace is always allowed.
A path outside it is not rejected: before the tool runs, the user is asked, with the choices allow this path (for this call only), allow its directory for the session, allow anywhere for the session, skip, or abort; the directory and anywhere grants live on the session while allow-this-path lasts one call and is asked again next time (`/scope` shows and changes the session grants, `/status` reports them).
`SCOOT_SCOPE=anywhere`, `--scope anywhere`, `/scope anywhere`, and `--yes` skip the question; `/scope workspace` revokes.
A declined access is fed back to the model as `user declined access outside the workspace: <path>`.
The system prompt tells the model that the workspace is its home, not a wall, so it uses absolute paths elsewhere instead of refusing or handing the user a script.
6.3 `search` groups matches per file with bounded output, with ripgrep when it is installed and a stdlib walk otherwise; `edit_file` applies an exact replacement and reports a diff; `write_file` reports the diff against any existing content.
6.3a One path policy decides what `search`, the workspace map (5.7), the `/init` scan, and Tab completion (8.2) may show.
Hidden names are visible, so `.github/` and `.gitlab-ci.yml` are found.
Excluded are VCS internals, caches, virtual environments, dependency trees, `.scoot/`, and files and directories that usually hold credentials: `.env` and `.env.*` (except example files), `*.pem`, `*.key`, key stores, SSH private keys, `.netrc`, `.npmrc`, `.pypirc`, credential JSON, `.ssh/`, `.aws/`, and the like.
Symlinks are never followed or read and only regular files are opened, so a link inside the workspace cannot read a file outside it.
ripgrep's results are filtered against the same policy, so both backends return the same files.
`SCOOT_HIDDEN_FILES=0` excludes every dot-name as well, the rule before 0.17.0.
The policy does not apply to `read_file`, where the model names the path and the approval mode decides.
6.3b `search` takes an optional `path`, a directory or a single file, inside or outside the workspace; an outside path is asked about like any other (6.2), results under the workspace are shown relative to its root and results elsewhere with absolute paths, and a file that the policy treats as credentials is refused.
`write_file` requires `content`: an explicit empty string writes an empty file, a missing one is an error, never an emptied file.
`edit_file` refuses a file that is not UTF-8 text rather than replace bytes it cannot represent, matches on LF-normalised text so a CRLF file can be quoted with plain newlines, and writes the file's own line endings back.
Both write through a temporary sibling file and an atomic rename that preserves the file's mode, so a failed or interrupted write leaves the old file intact; an edit is refused when the file changed after it was read.
6.3a `read_file` reads regular files only (a FIFO or device is refused) and reads at most the cap plus one byte, never the whole file; an image over `SCOOT_IMAGE_MAX_BYTES` is rejected by size before it is read.
6.4 `run_shell` executes with a timeout and captures bounded output; its child runs in its own process group, which ESC and the timeout terminate as a whole with bounded waits, with stdin closed and pagers and interactive prompts disabled (`GIT_PAGER=cat`, `GIT_TERMINAL_PROMPT=0`, and similar), so a command that would wait for input fails fast instead of hanging; commands matching the denylist (recursive deletes of root paths, force pushes, piping downloads to a shell, disk formatting, and similar) require confirmation in every approval mode.
6.4a `open_editor` opens a workspace file in an external editor, `idea -e` (IntelliJ LightEdit) by default or VS Code, as a detached process; the editor comes from the call, else `SCOOT_EDITOR`; it is approval-gated like `run_shell` and fails with an install hint when the launcher is missing.
6.5 `update_plan` records a step checklist that the UI renders and the status bar counts; it never prompts.
6.5a `web_search` queries the user's SearXNG instance (`SCOOT_SEARCH_URL` + `/search?q=...&format=json&safesearch=1`) through the stdlib transport and returns at most 10 results (default 5) as title, URL, and a snippet capped at 300 characters, prefixed as untrusted content; it does not fetch result pages.
It is registered only when `SCOOT_SEARCH_URL` is set, so by default it is absent from the tool schemas and the system prompt.
It always asks for approval (7.3a).
A 403 from the instance is reported with the instruction to enable its JSON format; other failures are reported as `search failed: ...` and the turn continues.
6.6 A tool is a drop-in module in `tools/` that calls `register`; the registry feeds both the API tool schemas and the tool list in the system prompt.

## 7. Approvals

7.1 Modes: `always` prompts for every call; `auto-read` auto-approves read-only tools; `auto-edits` also auto-approves file writes and edits; `yolo` auto-approves everything.
The default is `yolo`.
7.2 At a prompt the choices are approve this call (`a`) or skip it (`s`); ESC aborts the turn, as does a closed or blank piped input, and any other key asks again.
An approval covers one call; session-wide approval is the mode (`/approve`, `/yolo`), not a key at the prompt.
Headless clients keep the wider decisions (trust this tool, approve everything this session) through `approval_request.options` (14.2).
7.3 Denylisted shell commands are confirmed regardless of mode or trust, and regardless of a project hook's `allow` (a hook in the user's global config may waive it; see 13.4); the patterns cover the ordinary spellings (`rm -r -f`, `--recursive --force`, `git -C repo push`, `git --git-dir=x push`).
The denylist is an accident guard, not a sandbox: an approved command runs with the user's normal access to files, network, and programs.
7.3a A tool marked `always_confirm` (`web_search`) is confirmed on every call regardless of mode, trust, or `--yes`: its request carries data off the machine.
No answer approves it for more than one call; headless offers it only `allow`, `deny`, `abort` (14.2); one-shot `--json` declines it, and a one-shot run whose input is closed ends the turn as aborted.
7.4 `--yes` / `-y` runs a one-shot turn with everything auto-approved.
7.4a The scope question (6.2) is asked in every approval mode, including `yolo`, unless the scope is `anywhere`; hooks receive a `Notification` of kind `scope` when it is asked.
7.5 `/worktree start` creates a throwaway git worktree on a `scoot/<timestamp>` branch and moves the root, the file scope, and the hooks there, so the original checkout is outside the scope; `/worktree merge` brings the result back, `/worktree keep` leaves the branch for review, `/worktree discard` drops it.
Work the agent already committed on the branch is merged like uncommitted work.
A commit or merge that fails keeps the worktree, the branch, and the session in it and says why; only `discard` removes work by force.

## 8. The REPL

8.1 The banner shows the mascot with the version, active model, workspace root with its Git branch, a resume hint or the resumed session, and key hints; `--no-logo` shows a plain box.
8.2 Input is a fixed bottom dock with full line editing, history recall, bracketed paste, growth up to six rows for long lines, and Tab completion; without a TTY, a plain prompt is used.
8.2b Tab on a lone `/word` completes a slash command: one match is inserted, several are extended to their common prefix and listed above the input, and each further Tab inserts the next one.
Tab on any other word completes a path relative to the workspace root, or an absolute or `~` path: one match is inserted (a directory with a trailing `/`), several are extended to their common prefix and a second Tab lists them, in columns, at most eight rows.
Dot-entries are offered only once a `.` is typed, and noise directories from the path policy never.
8.2a The spinner shows the elapsed time after three seconds and, after thirty, a reminder that Ctrl-C forces a stop.
8.3 The bottom status bar shows the mascot face (eyes: `o o` idle, `> >` thinking, `- -` stopped), the provider serving the active model (or `not set up`), folder with its Git branch and session id, model with an effort letter (or `none · run /auth`), approval mode, context size and its share of the compaction threshold, cumulative tokens, message count, a per-turn executed-tool count, worktree branch, plan progress, and the last error; it repaints during a turn (after each streamed model call and tool run), not only at the prompt.
8.3a The branch is read from `.git/HEAD` on every repaint, without running Git: `(name)` after the folder, `(@<sha7>)` when detached, nothing outside Git; a linked worktree's `gitdir:` file is followed, and a name over 24 characters is cut in the middle.
At a quiet prompt the branch is checked every `SCOOT_BRANCH_REFRESH` seconds (10 by default, `0` never) and the bar is redrawn only when it changed, leaving the input and the caret as they were.
8.3b The effort letter (`·l`, `·m`, `·h`, `·x`) is the effort the active model is really sent, and is absent when the model takes none or effort is off.
8.3c When the terminal is narrower than the bar, whole segments are dropped, never cut: first the update notice, message count, provider, cumulative tokens, and tool count, then the branch is shortened to 12 characters, then plan, worktree marker, and error go, then the branch is shortened further and removed.
The face, folder, model, approval mode, and context share always stay.
8.4 Turns are labelled `❯` for the user and `🛴 scoot` for the assistant (`⏺ scoot` with `--no-emoji`); the assistant label prints once per turn.
The user's prompt is echoed as a full-width reverse-video band (one band per line), so it reads as distinct from the answer; reverse video adapts to any terminal theme, the band uses the current width so a resize is reflected on the next prompt, and it degrades to a plain `❯`-guttered line without a TTY, under `NO_COLOR`, or with `--no-labels`.
8.5 `/verbosity full|compact|quiet` controls whether reasoning narration and tool lines stay in the feed.
8.6 `/c` or Ctrl-S copies the last answer to the clipboard through `pbcopy`, `wl-copy`, `xclip`, `xsel`, or an OSC-52 escape.
8.7 Slash commands: `/help`, `/exit`, `/reset`, `/save`, `/status`, `/model`, `/init`, `/compact`, `/approve`, `/yolo`, `/worktree`, `/auth`, `/sessions`, `/resume`, `/forget`, `/panel`, `/verbosity`, `/c`, `/logo`, `/error`, `/effort`.
Each is a drop-in module in `commands/`.

## 9. Context and sessions

9.1 When the context estimate passes the compaction threshold (9.1a), the conversation is compacted before the next model request in every mode (REPL, headless, one-shot): the most recent user turn is kept verbatim, everything before it is summarized by the model (the summarized text is bounded), and the summary replaces it; `/compact` compacts on demand.
9.1a The compaction threshold follows the model in use and is worked out again whenever the model changes.
The model's input budget is its context window less the room kept for the reply: Anthropic's model record is asked once per model, Ollama is asked for the context length the loaded model really runs with (or a `num_ctx` the model sets), a window stated in a model listing is used, and a built-in table covers providers that report none (OpenAI).
The threshold is 80% of that budget, at most 200000 tokens, and at most the prompt size above which the model costs more per token (Claude Haiku 5.5: 100000).
A model whose window is not known compacts at 100000.
`SCOOT_COMPACT_AT=<tokens>` replaces that with a number of the user's own, still held to 95% of the model's budget so it cannot overflow a small model; unset, `0`, or `auto` follows the model.
The text sent to be summarized is bounded by the threshold, so the summary request fits the same window.
`/status` shows the threshold and what set it; the status bar's context share is measured against it and never makes a request.
An Ollama model that has not been loaded yet reports no window, so a long resumed session can overflow on its first call there; from the second call on the window is known.
9.2 The session is saved to `~/.local/state/scoot/sessions/<id>.json` (mode `0600`), keyed by workspace root, with secrets redacted; the 20 most recent sessions are kept.
It is saved at the start of a turn (the prompt, before any work), after each model reply (and so before a proposed tool batch runs), after each tool result, and on every exit from a turn, including an error and Ctrl-C, in the REPL, headless mode, and one-shot runs.
A reply that failed mid-stream is not saved; a prompt sent while no provider is set up is not saved until something answers.
Redaction masks key-shaped strings in message text (string or parts), tool-call arguments, and the text and tool-input copies inside provider replay items; signed or encrypted replay fields (`signature`, `encrypted_content`, `thinking`, `summary`, `data`) are stored as received because the provider rejects a changed byte.
9.2a A session id is a file basename (letters, digits, `-`, `_`); save, load, list, and delete reject anything else, and a malformed record is skipped when listing without preventing the others from loading.
9.3 `scoot --continue` resumes the latest session for the directory, `scoot --resume <id>` a specific one; `SCOOT_RESUME` is `auto` (reload the latest on launch, the default), `hint` (show it in the banner), or `off`.
Resuming restores the conversation and, when this run set no model explicitly, the model; it never restores the approval mode, so `--approval always` stays in force over a session that once ran in `yolo`.
9.4 `/sessions` lists, `/resume [id]` loads, `/forget <id>|all` deletes.
9.5 The latest error of a session is kept in `~/.local/state/scoot/errors/<id>.json` (mode `0600`, at most 16 KB), outside the conversation, so compaction and a restart do not lose it; a newer error replaces it and deleting the session deletes it.
The record holds the error class, HTTP status, provider error code, `errno`, the classes of its causes, the model, the scoot version, and the file, line, and function of each stack frame (package-relative for scoot's code, the bare file name otherwise).
It holds the message and hint only for scoot's own typed errors, redacted and capped; for any other exception no message text is stored.
It never holds local variables, argv, credentials, or request or response payloads.
`/error` prints it.

## 10. Images

10.1 A file path to an image in the prompt (plain, quoted, escaped, or `file://`) is detected, base64-encoded (up to `SCOOT_IMAGE_MAX_BYTES`, default 4 MiB), and shown as an `[Image N]` badge in the echo.
10.2 Each image is described in its own call by `SCOOT_VISION_MODEL`, or, when `auto`, by the best vision-capable model among those the providers list, falling back to the session's model.
10.3 The descriptions are folded into the user's turn as labelled text; on failure a short note replaces the paths, and a user interrupt aborts the turn.

## 11. Errors

11.1 Every failure is a typed error with an optional one-line hint; the REPL prints `⚠ message` plus the hint and stays alive with the prompt preserved.
11.2 HTTP status mapping: 401 authentication, 402/403 quota or permission, 429 rate limit (retried), 5xx server (retried), context-length and model-unavailable detected from the error body, anything else an API error carrying the provider's message.
11.3 Transport errors distinguish DNS failure, connection failure, timeout, TLS failure, and proxy refusal, each with a hint.
11.4 `HTTPS_PROXY` (with optional Basic credentials) is honoured for hosted providers; localhost and `NO_PROXY` hosts always connect directly.

## 12. Output and exit codes

12.1 One-shot mode prints the final answer and exits 0 on success, 1 on error or on an incomplete reply (the partial text is still printed); `--json` prints `{status, model, steps, content, error, usage, cost}` (`cost` is null when a model's price is unknown).
12.1a In `--json` mode stdout carries exactly that one object on every exit path, including a readiness or hook-blocked failure; all diagnostics go to stderr, and an approval or scope request that cannot be answered non-interactively is declined rather than prompted.
12.2 `--verbose` adds the model, step count, and token usage on stderr.
12.3 Ctrl-C quits with exit code 130.
12.4 Text that originates outside scoot's own UI (file diffs, tool output, replayed transcript, and model output, streamed or buffered) has terminal control sequences and C0 control bytes removed before display, keeping tabs and newlines, so it cannot recolour the screen, move the cursor, or hide an approval preview.

## 13. Hooks

13.1 Hooks are shell commands run at lifecycle events with a JSON payload on stdin: `SessionStart` (`source`: startup, resume, reset), `UserPromptSubmit` (`prompt`), `PreToolUse` (`tool_name`, `tool_input`, `tool_kind`), `PostToolUse` (plus `tool_response`: `ok`, `summary`, `error`, bounded `content`), `Stop` (`last_assistant_message`, `steps`, `usage`), `Notification` (`kind`: approval, max_steps, error; `message`), `SessionEnd` (`reason`).
Common fields: `session_id`, `cwd`, `hook_event_name`, `model`, `transcript_path`.
13.1a Hooks run through the same subprocess runner as the tools: their own process group, a bounded timeout, and cancellation by ESC.
13.2 Configuration is `hooks.json` in the config directory (global) merged with `.scoot/hooks.json` under the workspace (project first, and only after `/hooks trust`; see 13.2a), in the shape `{"Event": [{"matcher": "regex", "hooks": [{"type": "command", "command": "...", "timeout": 60}]}]}`; a top-level `hooks` key wrapping that object is accepted.
`matcher` applies to `tool_name` for `PreToolUse` and `PostToolUse`, and also to the tool's Claude Code alias (`run_shell` is `Bash`, `write_file` is `Write`, `edit_file` is `Edit`, `read_file` is `Read`, `search` is `Grep`, `list_dir` is `LS`, `update_plan` is `TodoWrite`), so a matcher written for Claude Code fires for scoot's tools; the payload carries the alias as `tool_alias`.
13.2a A project's hooks file runs only after the user trusted it with `/hooks trust`; the trust is recorded in `preferences.json` as a digest of the file, so an edited file is untrusted again until re-trusted (`/hooks untrust` withdraws it); an untrusted file is named in a notice at start and in `/hooks`.
13.2b When several hooks answer, a `deny` or `block` wins over an `ask`, and an `ask` over an `allow`; the first answer at the winning level supplies the reason.
13.2c A hook's environment is the process environment without the providers' API key variables, plus `SCOOT_SESSION_ID` and `SCOOT_HOOK_EVENT`.
13.3 A hook decides with its exit code or JSON on stdout: exit 0 with empty stdout is no decision; exit 0 with `{"permissionDecision": "allow" | "deny" | "ask"}` (PreToolUse) or `{"decision": "block", "reason": ...}` (UserPromptSubmit, Stop) is that decision; exit 2 blocks or denies with stderr as the reason; plain stdout text is context; any other exit or a timeout is logged and ignored.
Claude Code's nested form is accepted unchanged: `{"hookSpecificOutput": {"permissionDecision": ..., "permissionDecisionReason": ..., "additionalContext": ...}}`, with `approve` read as `allow`.
Hooks run sequentially and the first blocking decision wins.
13.4 Effects: a denied `PreToolUse` skips the tool and feeds `user declined via hook: <reason>` back to the model; `allow` skips scoot's own approval prompt, and also the denylist confirmation (7.3) only when the hook is in the user's global config, not a project file (so an editor or phone bridge approving on the user's behalf is not blocked, while a repo's hook still cannot silently auto-run a catastrophic command); `ask` forces it even in `yolo`; a blocked `UserPromptSubmit` drops the prompt with the reason shown; context from `UserPromptSubmit` is appended to the prompt; a blocking `Stop` makes the agent continue with the reason as a user message, at most three times per turn.
13.5 Hooks run with the workspace as working directory and `SCOOT_SESSION_ID` and `SCOOT_HOOK_EVENT` in the environment; they never receive API keys.
`SCOOT_HOOKS=0` disables all hooks; `/hooks` lists the configuration and recent results, `/hooks reload` re-reads the files.
13.6 The REPL, one-shot mode, and headless mode fire the same events.

## 14. Headless mode

14.1 `scoot --headless` reads one JSON object per line on stdin and writes one JSON object per line on stdout, nothing else on stdout; diagnostics go to stderr; the protocol is versioned (`ready.protocol`, currently 1) and only grows within a major version.
14.2 Input types: `prompt` (`text`, optional `images`), `approve` (`id`, `decision` among allow, allow_tool, allow_session, deny, abort; optional `args`; a tool that always asks, such as `web_search`, offers and honours only allow, deny, abort), `note` (`text`, delivered as a user message at the next model call), `interrupt`, `command` (`name`, `args`), `shutdown`; closing stdin is a shutdown.
14.3 Output types: `ready`, `turn_start`, `activity`, `text_delta`, `assistant` (`final`), `tool_call`, `approval_request` (`id`, `name`, `args`, `kind`, `preview`, `options`, `timeout_s`), `scope_request` (`id`, `name`, `path`, `options` allow_once, allow_dir, allow_all, deny, abort; answered with `approve`), `tool_result`, `plan`, `turn_end` (`status` among done, incomplete, interrupted, aborted, max_steps, error, blocked; `steps`, `model`, `usage`, `content`, `error`), `notice`, `command_output`, `error` (`kind` among protocol, turn, command, setup), `heartbeat` every 10 seconds, `bye`.
14.4 Approvals follow the REPL's decision path; an unanswered request is denied after `SCOOT_APPROVAL_TIMEOUT` seconds (default 120).
An answer must carry the exact `id` of the request it answers; one without an id, or with another request's id, is reported as a protocol error and ignored, so a queued answer can never approve a later request.
14.5 With no provider ready, headless mode emits one `error` of kind `setup` and exits 1; a bad input line is reported as a `protocol` error and skipped; a slash command's printed output is returned in `command_output`.
14.6 Sessions, compaction, routing, tools, and hooks behave as in the REPL; the status bar, dock, and mascot are off.
