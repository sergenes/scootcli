# Changelog

All notable changes to `scoot`. Format loosely follows [Keep a Changelog](https://keepachangelog.com/).
Versions before 0.1.0 were internal builds of mini_agent, the tool's predecessor, renumbered `0.0.N` here and trimmed to what still describes the public tool.
What comes next lives in [`ROADMAP.md`](./ROADMAP.md); the behaviour spec in [`SPEC.md`](SPEC.md); design notes in [`DESIGN.md`](./DESIGN.md).

## [0.19.0] — works in the IDE (2026-12-14)
- **scoot works in the JetBrains terminal.** IntelliJ IDEA, PyCharm, and the other JetBrains IDEs run a terminal that mishandles the scroll region and absolute cursor moves the status bar and the input dock rely on, so every keystroke redrew the prompt onto a new line. scoot now recognises that terminal and prints the bar as a line above each prompt instead of pinning it; the line is erased when you submit, so the transcript keeps no copies of it.
- **The prompt edits properly without the dock.** Where the dock is off (the JetBrains terminal, `--no-dock`, `--no-panel`), the prompt was a plain `input()`: ↑ printed `^[[A` and Tab did nothing. It is now the same editor, working where the cursor is with relative moves only: history, Tab completion, Ctrl-S, and every editing key, and a long prompt wraps onto more rows instead of running off the edge.
- **Terminal profiles.** scoot reads `TERMINAL_EMULATOR` and `TERM_PROGRAM` to decide which bar a terminal gets, and `/status` shows what it found. Inside tmux the screen is tmux's, so the pinned bar stays, even when the tmux server was started from the JetBrains terminal. `SCOOT_TERMINAL` names a profile and `SCOOT_BAR=region|inline` picks only the bar; a value scoot does not know is reported as a configuration error.
- **`@path` attaches a file to the prompt.** `explain @src/auth.py` sends the file's text with the prompt, so the model does not spend a call reading it, and scoot prints a line saying what was attached. `@` and Tab complete the path, a bare `@` lists the workspace, a directory attaches its list of entries, and an image goes to the image describer. Only files inside the workspace are attached, never through a symlink, and the path policy applies: `.env`, keys, credential files, noise directories, and binaries are refused and named. A file is attached up to 100 KB and a prompt up to 300 KB, with the cut marked. `@alice` and email addresses stay text. It works the same in one-shot and headless mode; the transcript replay and ↑ history show what you typed, not the attached text.
- **A text-only model is no longer asked to describe an image.** When no listed model looked able to see images, scoot sent the picture to the chat model anyway; a text-only one (`ollama/llama3.2`, for example) made a description up, and the agent answered from it as if it were the image. The chat model is now used only when its name says it handles images, or when the model list could not be fetched. Otherwise the image is left out, the model is told an image could not be read, and you see `image not read: …` with how to set `SCOOT_VISION_MODEL` or pull a local vision model. Any other failure to read an image is shown to you the same way; it was silent.
- **Completion ignores case when nothing else matches.** `pl` + Tab finds `PLAN.md` when no name starts with `pl`, and `SRC/` is corrected to `src/`; an exact-case match still wins, and the name is inserted as it is spelled on disk.

## [0.18.1] — current models (2026-12-09)
- **The default OpenAI model is `gpt-6.2-sol`.** OpenAI shuts `gpt-5.3-codex` down on 2027-04-01 and names `gpt-6.2-sol` as its replacement, so a new install would have stopped working on that day. `gpt-5.3-codex` stays selectable until then, and a saved `/model` choice is not touched. `auto` knows the new names too: `gpt-6.2-sol` for work that changes code, `gpt-6-luna` for quick questions, and the plain model rather than a specialised variant of it (`-healthcare`).
- **`/effort` reaches GPT-6.** The reasoning effort was sent only to models whose name scoot recognised, and that list ended at GPT-5, so a GPT-6 model ran on its own default whatever `/effort` said and the bar showed no effort letter. GPT-5 and every later generation are recognised now.
- **Prices and context windows for the GPT-6 and GPT-5.6 models.** `/status` had no cost for the GPT-6 models and a wrong one for `gpt-5.6-sol`. The table was re-checked against OpenAI's pricing page on 2026-12-09, and it now knows that a call with more than 272,000 input tokens is billed at twice the input rate and one and a half times the output rate on the models with a 1M window. Default compaction stays under that step. A model version with no price of its own is shown without a cost; it used to be priced as an older model with a similar name.
- **The curl installer verifies its download.** Each release now publishes `scoot.pyz.sha256`, and `install.sh` compares the archive against it before installing: a mismatch stops the install. This catches a damaged or truncated download; the checksum comes from the same release, so it is not a signature. Releases before this one have no checksum and install with a note saying so. `SCOOT_DOWNLOAD_URL` points the installer at a mirror that holds both files.

## [0.18.0] — knows where it is (2026-12-01)
- **The Git branch is in the status bar and the banner.** `⌂ folder (branch)·id` in the bar and `root: … (branch)` in the banner, `(@0986640)` when HEAD is detached, nothing outside Git. The branch is read from `.git/HEAD` on every repaint without running Git, so a checkout made in another shell, a `/worktree`, and a linked worktree all show the right name. A long name is cut in the middle so both ends stay readable.
- **The bar notices a checkout while you are not typing.** At a quiet prompt scoot checks the branch every 10 seconds and redraws the bar only if it changed; what you have typed and the caret stay as they are. `SCOOT_BRANCH_REFRESH` sets the interval, `0` turns it off.
- **`/effort` changes the reasoning effort in a running session.** `SCOOT_EFFORT` was the only way, so a change meant a restart. `/effort low|medium|high|xhigh|off` applies from the next model call and is saved for the next launch; `SCOOT_EFFORT` or `--effort`, when set, still decide at launch. `off` (also accepted by the variable and the flag) sends no effort and leaves the model on its own default. `/effort` alone and `/status` say what is set, where it came from, and what the active model is actually sent.
- **The bar shows the effort.** A letter after the model, `·m` or `·h`: the effort that model is really asked for, so a model that caps at `high` shows `·h` under `xhigh`, and a model that takes no effort shows nothing.
- **Compaction follows the model's context window.** The threshold was 100,000 tokens for every model: far below what a 1M-token model holds, and far above what a local model does, so an Ollama model running with a 16K window overflowed without ever compacting. scoot now learns each model's window when it is first used (Anthropic's model record, the context length Ollama's loaded model really runs with, a window in a model listing, or a built-in table for OpenAI) and compacts at 80% of what the model accepts. The default stays at or under 200,000 tokens, because every model call resends the context, and under 100,000 for Claude Haiku 5.5, which costs more per token above that. `SCOOT_COMPACT_AT` still sets your own number, now held under the model's window so a large value cannot overflow a small model. The summary request is sized to the same window. `/status` shows the threshold and what set it, and the bar's `ctx (N%)` is measured against it.
- **A turn runs 100 steps before asking.** `SCOOT_MAX_STEPS` defaults to 100, up from 50; long tasks reached the old limit.
- **A narrow terminal drops whole segments from the bar.** The bar used to be cut at the right edge, mid-segment, and what was lost first was the last error. It now drops the least important segments first and shortens the branch before the error goes; the folder, model, approval mode, and context share always stay.

## [0.17.0] — sees the whole workspace (2026-11-27)
- **The agent sees hidden files.** `search` skipped every dot-path, and so did the workspace map in the prompt, so the agent could not find a project's own CI configuration in `.github/` or `.gitlab-ci.yml` without being told where it was. Both include hidden files now. What stays out is decided in one place, for both search backends, the map, the `/init` scan, and Tab completion: Git and other VCS internals, caches, virtual environments, `node_modules`, `.scoot/`, and files that usually hold credentials (`.env` and `.env.*` except example files, `*.pem`, `*.key`, key stores, SSH private keys, `.netrc`, `.npmrc`, `.pypirc`, credential JSON, recovery codes). ripgrep's results are filtered against the same list, so the answer no longer depends on whether ripgrep is installed, and symlinks are still never followed. This reverses part of 0.10.0 (R07) on purpose; `SCOOT_HIDDEN_FILES=0` brings the old rule back. Until now the secret-bearing names were kept out of the map only when they started with a dot: `server.pem` or `credentials.json` were listed in the prompt, and are not any more.
- **`search` takes a `path`.** `read_file` and `list_dir` could leave the workspace through the scope question, but `search` was fixed to the root, so the agent could not grep a sibling repository. `path` is a directory or a single file, inside or outside the workspace; an outside path asks once like any other, and the same exclusions apply there. Results under the workspace are shown relative to its root, results elsewhere with absolute paths.
- **Tab completes file paths.** Any word that is not a slash command completes as a path from the workspace root, or an absolute or `~` path: one match is inserted (a directory with its `/`), several extend to what they share, and a second Tab lists them in columns above the input. Dot-entries are offered once you type the `.`. An ambiguous `/command` prefix now lists every match on the first Tab and then steps through them, instead of silently picking the first.
- **`/status` lists granted paths.** It said only how many paths outside the workspace were allowed for the session; it now names them, as `/scope` does.
- **Copy feedback starts at the left edge.** The line Ctrl-S prints at the prompt ended without a carriage return while the terminal was in raw mode, so whatever was printed next began mid-row.

## [0.16.0] — picks up where it stopped (2026-11-20)
- **A turn is saved while it runs.** The session used to be written once, when a turn finished cleanly, so a crash, a closed terminal, or a killed process lost the whole turn, the prompt included. It is now saved before any work is done on the prompt, when the model proposes a batch of tool calls, after each tool result, and on every way out of a turn (an error and Ctrl-C too), in the REPL, headless mode, and one-shot runs. `scoot -c` after a kill resumes with the prompt and the finished results in place; a tool call that never got its result is marked as interrupted, as before. A reply cut off mid-stream is still not saved, and neither is a prompt sent while no provider is set up.
- **`/error` shows what went wrong, later.** The status bar only ever showed a short label, gone at the next prompt. The latest error of each session is now kept outside the conversation, so it survives compaction and a restart: `/error` prints its class, the HTTP status or `errno`, the hint, the model, and where in scoot it was raised. The record is owner-only, capped at 16 KB, and holds stack locations only: no local variables, no request or response payloads, no credentials, and for an unexpected exception no message text at all. `/forget` removes it with the session. A failed model call now also shows its label in the bar.
- **ESC works while scoot is still connecting.** An interrupt during the connect phase (an unreachable host, a slow name lookup, a dead proxy) used to wait out the 30-second connect timeout, for provider requests and `web_search` alike. The connect is now abandoned within a twentieth of a second, direct or through a proxy, and a connection that completes late is closed.
- **Prices for the models in use.** `anthropic/claude-haiku-5-5` and `openai/chat-latest` had no list price, so `/status` and the `cost` fields were blank for them. Both are listed now, along with the 5.5, 5.2, and 5.1 Anthropic models, which were being priced as their older namesakes. Claude Haiku 5.5 costs more per token once a prompt passes 100,000 tokens; each call is priced at its own tier. The table was re-checked against both vendors' pricing pages on 2026-11-20.
- **The links on the PyPI page work.** The README links to `LICENSE`, `ROADMAP.md`, and the other repository files with relative paths, which PyPI resolved against pypi.org, so all of them were 404s. The description published to PyPI now has each one rewritten to the file on GitHub at that release's tag; the README in the repository is unchanged.

## [0.15.0] — on the web (2026-11-20)
- **Web search, if you want it.** A new `web_search` tool queries a [SearXNG](https://docs.searxng.org/) instance you run yourself, so there is no API key and no account, the same shape as Ollama for models. It is off until you set `SCOOT_SEARCH_URL` in your environment or `~/.config/scoot/.env`; without it the tool does not exist and scoot behaves exactly as before. A search returns up to 10 results (title, URL, snippet) marked as untrusted content, and does not open the pages. Design and threat model in [`docs/plans/web-search.md`](docs/plans/web-search.md).
- **Every search asks.** The query leaves your machine, so `web_search` is confirmed on every call in every approval mode, `yolo` and `--yes` included, with the instance and the exact query shown. No answer approves more than one search, and a project `.env` cannot set or redirect `SCOOT_SEARCH_URL`. In headless mode its `approval_request` offers only `allow`, `deny`, and `abort`; a session-wide answer sent anyway approves that call only, with a notice.
- **The approval prompt is two keys.** `approve [a]` or `skip [s]`, for every tool; ESC still stops the turn. Trusting a tool, approving everything, editing the arguments, and quitting are gone from the prompt: an approval covers the one call shown, and to stop being asked you change the mode with `/approve` or `/yolo`. Headless clients keep all five decisions for ordinary tools.
- **A default SearXNG explains itself.** SearXNG ships with its JSON format off and answers with a 403; scoot now says to add `json` to `search.formats` in its `settings.yml` instead of only reporting the status.

## [0.14.2] — no more stuck sessions (2026-09-25)
- **A malformed tool call no longer poisons a session.** When a turn was cut off at the model's output limit, its tool-call `arguments` could be left as truncated, invalid JSON. scoot tolerated that locally, but it was replayed verbatim on every later request, so a provider that validates the JSON (an OpenAI-compatible or Copilot-style gateway) rejected the whole request and even a trivial next prompt failed until you reset. Outbound tool-call arguments are now sanitized for the OpenAI and OpenAI-compatible wires: a missing, empty, or unparseable value is sent as `{}`, the call is never dropped so it still pairs with its result, and stored history is left untouched. The Anthropic wire already did this.

## [0.14.1] — the model list fits (2026-09-23)
- **The model list no longer floods the screen.** With several providers, `/model` and `scoot models` dumped every model at once, so in the dock or a tmux pane you could only see the bottom of an unscrollable list. Each provider is now capped (the active model shown first, then `… +N more`), `/model <provider>` lists one provider in full, and `scoot models --provider <name>` does the same on the command line.

## [0.14.0] — on the clock (2026-09-19)
- **Two more providers: xAI (Grok) and Groq.** Both are OpenAI Chat Completions-compatible registry rows, so they work through the existing wire, auth, and base-URL machinery: `scoot auth set xai` / `scoot auth set groq`, then `--model xai/grok-code-fast-1` or `--model groq/...`. Keys are `XAI_API_KEY` and `GROQ_API_KEY`; each provider's base URL is overridable with `SCOOT_XAI_BASE_URL` / `SCOOT_GROQ_BASE_URL`. The default `preferred_models` are a best-effort ordering; the live `scoot models` list is authoritative.
- **Date/time badges on each turn.** A dim date/time line sits above your prompt, and a dim badge follows the reply with the finish time and how long the turn took, like `Wed Sep 19 · 22:07 (30s)`. Interactive only, shown on a TTY unless `--no-labels`; headless and one-shot output are unchanged.
- **`test` and `review` presets.** `scoot test [path]` runs the tests and fixes failures; `scoot review [path] -m "..."` reviews read-only. They join `explain` and `edit`.
- **The setup help lists every hosted provider.** The "no provider is ready" guidance is now built from the registry, so openai, anthropic, xai, and groq all appear (and a future provider shows up automatically) instead of a hardcoded openai/anthropic pair.

## [0.13.0] — keeping up (2026-09-11)
- **The status bar keeps up during a long turn.** It was redrawn only at the prompt, so context, tokens, and message count looked frozen through a multi-step turn. It now repaints after each streamed model call and each tool run, and shows a per-turn `⚒ N` tool-call counter (reset every turn, so it never desyncs across resume). Interactive only; headless and the machine interfaces are unchanged.
- **Long turns compact before they overflow.** Compaction was reactive and REPL-only; a single large turn could exceed the model's window. A context check now runs before each model request in the shared loop (REPL, headless, and one-shot), keeping the most recent turn verbatim, summarizing what came before, and bounding the text sent for summarization. The summarization call is counted in usage and cost.
- **One config directory, resolved the same way everywhere.** `.env`, hooks, saved keys, and preferences now resolve their directory identically: `SCOOT_CONFIG_DIR`, else `XDG_CONFIG_HOME/scoot`, else `~/.config/scoot`. The hooks path is unchanged for the common cases; saved keys and preferences now honor `XDG_CONFIG_HOME` when it is set, and fall back to reading the legacy `~/.config/scoot` so no one has to re-authenticate.

## [0.12.0] — honest numbers (2026-09-10)
- **Accurate turn usage.** `turn_end.usage`, one-shot `--json` usage, and `--verbose` now report the whole turn's tokens, not just the last model call.
- **Per-model cost survives resume; reset clears it.** Per-model token totals are saved with the session, so a resumed session shows its real cost instead of zero; `/reset` now clears the cumulative accounting instead of carrying it forward.
- **Vision and classifier calls are accounted.** Image-description and router-classifier calls now count toward session usage and cost, so `/status` and the machine cost fields are complete.
- **Auto vision stays on the selected provider.** When the vision model is `auto`, scoot prefers a vision-capable model from the selected model's own provider, so a local session no longer silently sends an image to a hosted provider; set `SCOOT_VISION_MODEL` to override.
- **Image descriptions keep their number and the prompt is left intact.** Skipping an oversized image no longer renumbers the rest, so the `[Image N]` labels keep matching the badges; detecting an image path no longer collapses the prompt's line breaks or unescapes backslashes in the surrounding text.
- **Tighter test isolation.** The test fixture clears every scoot, provider-key, and proxy variable (both cases) and removes its temp directory afterward.

## [0.11.0] — clean edges (2026-09-09)
- **One-shot `--json` is exactly one JSON object (R18).** The JSON path used the interactive UI, so plan updates and approval prompts printed to stdout before the final object, and a hook-blocked prompt produced no JSON at all. A quiet one-shot UI now sends every diagnostic to stderr and declines an approval it cannot ask, and stdout carries the single result object on every exit path.
- **Untrusted terminal control sequences are stripped (R21).** File diffs, tool output, replayed transcript, and model output (streamed or buffered) had ANSI and control bytes passed through, so a malicious file or reply could recolour the screen or hide an approval preview. Such text is now sanitised before display, keeping tabs and newlines, with split escapes handled across stream chunks.
- **The router cannot loop between two dead models (R16).** Rules and the classifier ignored the failed-model set, so fallback could alternate A to B to A while each attempt burned a step. Model selection now skips every model that already failed this turn, and fallback is bounded independently of the step count.
- **"Allow this path" lasts one call (R20).** The one-shot scope choice permanently added the path to the session grants, so "this path" behaved like "this session". It now lasts a single tool call and is asked again next time; the directory and anywhere choices still last the session.
- **ripgrep errors are not "no matches".** An invalid regex or an I/O failure (ripgrep exit 2 or more) is now surfaced as a search error instead of an empty result.
- **Numeric settings are validated.** `SCOOT_TIMEOUT`, `SCOOT_MAX_STEPS`, `SCOOT_COMPACT_AT`, and `SCOOT_IMAGE_MAX_BYTES` now give a clear config error with sensible bounds instead of a raw traceback on a bad value, and `AGENTS.md` is read with a size cap.
- **One atomic JSON writer.** Credentials, preferences, and sessions share a single writer that writes through a uniquely named temp file and an atomic rename with owner-only permissions; credential updates are no longer truncated in place, and temp names no longer collide between processes.
- **Subprocess output is bounded (R15).** `run_shell`, ripgrep, and hook output were buffered in full by `communicate()` before truncation, so a runaway command could exhaust memory. Each stream is now drained by a reader thread into a buffer capped at 512 KB, with the process-group cancellation and timeout unchanged; a command that never stops printing is killed at the timeout instead of buffering without end.

## [0.10.0] — trust boundaries (2026-09-08)
The second release from the outside review of 0.8.1: the findings that change what a repository can make scoot do. The `yolo` default stays.
- **A cloned repository cannot reconfigure you (R02).** A project `.env` could set any `SCOOT_*` variable, including a provider base URL, which sent your own API key to a host of the repository's choosing on the first request, in every approval mode. The project layer now has a narrower allowlist: it may choose the model, effort, and terminal settings, but not base URLs, proxies, the approval mode, the scope, the root, hooks, or scoot's config and state directories. Those keys are ignored from a project file and named in a notice at start; your global `~/.config/scoot/.env` and the environment still set them. **Breaking** for anyone who kept a base URL or a proxy in a project `.env`: move it to the global file.
- **Project hooks need your trust (R01).** `.scoot/hooks.json` ran shell commands at session start in an unfamiliar checkout, before any approval. It now runs only after you review it and run `/hooks trust`; the trust is a digest of the file, so an edited file asks again, and `/hooks untrust` withdraws it. `/hooks` says whether the project file is trusted, and an untrusted one is named at start (REPL, one-shot, and a headless `notice`). A `deny` from any hook now wins over an `allow` from another (an early project `allow` used to hide a global `deny`), a project hook's `allow` no longer waives the denylist confirmation (a hook in your own global config still does, so an editor or phone bridge that approves on your behalf keeps working), and provider API key variables are removed from every hook's environment, as the module always claimed.
- **The README says what is true (R03).** The security section no longer claims shell tools are sandboxed: file tools are scoped, `run_shell` runs as you, and the denylist is an accident guard. The denylist now recognises `rm -r -f`, `rm --recursive --force`, `git -C repo push`, and `git --git-dir=x push`.
- **Search cannot read outside the workspace (R07).** Without ripgrep, the fallback followed symlinks and scanned hidden files, so a link inside a repository disclosed an external file through an auto-approved tool, and `.env` was searchable. It now walks like ripgrep does by default: no hidden files or directories, no symlinks, regular files only. The workspace map skips symlinks too.
- **Redaction reaches everything it can (R13).** Saved sessions masked key-shaped strings only in top-level message text; tool arguments, list-shaped content, and the text copies inside provider replay items kept them. Redaction is now recursive, and stops only at signed or encrypted replay fields, which the provider rejects when changed. The README states that limit and that streamed output is not filtered.
- **Headless answers name their request (R20).** An `approve` message without an `id`, or with another request's id, used to be accepted, so a queued answer could approve whatever came next. It is now a protocol error and ignored.
- **`[A]` works (R20).** The approval and scope menus advertised uppercase `A` for the session-wide choice, but every keypress was lowercased, so `A` meant "once". `A` now keeps its case; every other key is still case-insensitive.
- **`--root` decides which `.env` applies.** The project `.env` was searched from the launch directory, then the root was switched, so `scoot --root ~/other` carried the launch directory's settings into the other project. The search now starts at the root.
- **Bounded reads (R15).** `read_file` refuses FIFOs and devices, which would block, and reads the cap plus one byte instead of the whole file; an oversized image is rejected by size before it is read.
- **The user's prompt stands out.** A submitted prompt is echoed as a full-width reverse-video band instead of a bold line, so it reads as clearly separate from the assistant's answer. Reverse video swaps the terminal's own colours, so it fits any theme; the band uses the current terminal width, so a resize shows on the next prompt; a multi-line or wrapped prompt becomes stacked bands. Without a TTY, under `NO_COLOR`, or with `--no-labels` it falls back to a plain `❯` line.
- **Session ids are file names (R17).** `/forget ../x` could delete a JSON file next to the sessions directory. Ids are validated as basenames at every entry point, a malformed saved record is skipped when listing instead of breaking startup, and records are shape-checked on load.

## [0.9.0] — nothing gets lost (2026-09-07)
A reliability release, from an outside review of 0.8.1; the R-numbers are the review's finding ids.
- **A worktree never loses work (R05).** `/worktree keep` and `/worktree merge` used to read a failed commit (a rejected hook, a missing identity) as "no changes" and force-remove the worktree with the files in it. `finish` now tells a clean tree, a committed one, and a failed commit apart, retains the worktree and the branch on any Git failure, and keeps the session in it until you fix it or `discard`. Work the agent already committed on the branch is merged too, measured against the recorded base commit.
- **Entering a worktree moves the scope (R06).** The file scope and the hooks now follow the root, so a worktree nested under the original checkout no longer leaves the original in scope; path grants for the old root are dropped.
- **Writes that cannot destroy a file (R08).** `write_file` without a string `content` is an error, not an emptied file (an explicit `""` still empties it). `edit_file` refuses a file that is not UTF-8 instead of silently replacing bytes, keeps CRLF files CRLF while letting the model quote them with plain newlines, and refuses to overwrite a file that changed after it was read. Both tools write through a temp file and an atomic rename that preserves the mode, so a failed write leaves the old file intact.
- **Failed commands explain themselves (R09).** A failing test or build used to reach the model as `ERROR: exit 1`; the captured output now follows the error line, so the model fixes the code instead of rerunning the command.
- **Resume keeps your approval mode (R04).** Resuming a session that once ran in `yolo` no longer turns `--approval always` into `yolo`; the conversation is restored, the permission policy is this run's.
- **Every tool call gets a result (R11).** Aborting or interrupting a batch answers every remaining call with a "not executed" result, and loading a saved session fills in any missing one, so the next request is never rejected for an unanswered tool call. Arguments that are not a JSON object never run a tool with empty arguments.
- **A cut-off reply is not an answer (R12).** A reply that hit the model's output limit, or a stream that closed before its terminal event, ends the turn as `incomplete`: the partial text is shown with a warning, one-shot exits 1, headless emits `status: incomplete`. Tool calls in such a reply are not executed and the retry is bounded. A 200 stream with no events, or with unreadable events, is an error rather than an empty success.
- **Stop means stop (R10).** Shell commands and hooks run in their own process group, which ESC and the timeout terminate as a whole, with bounded waits and a monotonic deadline; a background grandchild no longer keeps the call blocked. The ESC watcher shuts the socket down before closing it and closes the response, so a stalled read wakes on every platform. Hooks honour the cancel event they were always handed.
- **Streaming (R14).** Short SSE events are delivered as they arrive instead of waiting for a 1 KB buffer, and a character split across two reads is decoded whole.
- **Zipapp (R19).** `scoot.pyz` now exits with `main()`'s status (a handled error used to exit 0) and contains the package only; CI checks both.
- **A blueprint.** `docs/blueprint.md` is the minimal, self-contained spec for building a CLI agent like scoot: components and their contracts, the turn, the tools, the permission rules, the build order, and the acceptance checks.

## [0.8.1] — a model per folder (2026-09-07)
- **A model per folder.** `/model X` and `scoot --model X` now remember the choice for the folder you are in, so each project can start on its own model; `/model X everywhere` sets the model for every folder without a choice of its own, `/model forget` drops the current folder's choice, `/model` lists both saved layers, and `/status` says where the active model came from (`--model`, `SCOOT_MODEL`, this folder, every folder, or the default). The choice saved by 0.8.0 keeps working as the "every folder" layer; `--root` picks up the target folder's model.

## [0.8.0] — a remembered --model, and a dock that survives a resize (2026-09-07)
- **`--model` is remembered.** Starting the REPL with `scoot --model provider/model` now saves the choice like `/model` does, so a plain `scoot` in that folder next time starts on the same model instead of the default. One-shot prompts and headless runs still leave the saved preference alone.
- **Resize without losing the dock.** Zooming the font or resizing the window (tmux included) used to drop the status bar and the mascot and leave the input on the wrong row until the next keystroke, with a stale copy behind. scoot now handles `SIGWINCH`: the editor wakes up at once, asks the terminal where the cursor went, scrolls the transcript's tail up if the smaller screen swallowed it, and redraws region, bar, and input in one write; a resize during a running turn is repaired the same way. Works for shrink, grow (tmux pulling history back), width-only changes, and wrapped multi-row input.

## [0.7.0] — hooks that speak Claude Code's dialect, cost in machine output (2026-09-06)
- **Hook matchers understand Claude Code tool names** (`Bash`, `Write`, `Edit`, `Read`, `Grep`, `LS`, `TodoWrite`) next to scoot's own, and payloads carry `tool_alias`, so one `hooks.json` and one script can serve both tools.
- **Cost in machine output:** `turn_end` in headless mode carries `cost` (this turn) and `cost_session`; `--json` one-shot output carries `cost`. `null` when a model's price is unknown.
- **Hooks accept Claude Code's exact output.** A PreToolUse hook answering with the nested `hookSpecificOutput` form (`permissionDecision`, `permissionDecisionReason`, `additionalContext`, `approve` as a synonym for `allow`) now works unchanged; before, only scoot's flat top-level shape was read and such a hook's decision was silently ignored. The 0.4.0 claim of Claude Code-shaped decisions was only true for the input payloads until this fix.

## [0.6.0] — costs, update check, mid-turn notes (2026-09-06)
- **Cost in `/status`:** tokens, cached tokens, calls, and USD per model plus a session total, from list prices in `pricing.py` (dated; unknown models show `?`, local models are free); `--verbose` one-shot output includes the cost.
- **Update check, opt-in:** `scoot --check-update` asks PyPI once; `SCOOT_UPDATE_CHECK=1` makes the REPL check in the background at start and show `⬆ x.y.z` in the bar and `/status`.
- **Ctrl-N note:** press Ctrl-N during a turn to add a one-line note at the next model call (the REPL counterpart of headless `note`).
- **Router:** `/route` warns when the classifier is a local model; the README example uses a hosted mini model.
- **`install.sh --uninstall`.**

## [0.5.0] — the workspace is not a wall (2026-09-06)
- **The workspace is no longer a wall.** A file tool that needs a path outside the workspace asks once: allow this path, allow its directory for the session, allow anywhere for the session, skip, or abort. `--scope anywhere` / `SCOOT_SCOPE` / `/scope anywhere` skip the question, `--yes` implies it, `/scope` shows and changes grants, `/status` reports them; headless mode gets a `scope_request` event. `~` expands in paths. The system prompt tells the model to use absolute paths elsewhere instead of refusing or handing the user a script. Found on a real run where scoot wrote a script for the user to run because it believed it could not touch `~/.config`.

## [0.4.0] — hooks, headless mode, a first run that explains itself (2026-09-06)
- **Hooks:** shell commands on `SessionStart`, `UserPromptSubmit`, `PreToolUse`, `PostToolUse`, `Stop`, `Notification`, and `SessionEnd`, configured in `~/.config/scoot/hooks.json` and `.scoot/hooks.json` with Claude Code-shaped payloads and decisions (allow, deny, ask, block, context, exit 2). `/hooks` lists them; `SCOOT_HOOKS=0` disables.
- **Headless mode:** `scoot --headless` speaks line-delimited JSON on stdin and stdout (prompts, approvals, notes, interrupts, commands in; streamed text, tool calls, approval requests, results, plans, usage, errors, heartbeat out). Protocol version 1, documented in `docs/headless-protocol.md`; `SCOOT_APPROVAL_TIMEOUT` bounds unanswered approvals.
- Notes sent while a turn runs are delivered to the model at its next call.
- **First run, fixed from a real Linux install:** the setup guidance is now part of the REPL banner (it used to print before the screen clear and vanish); the status bar and banner say "not set up" instead of showing an unconfigured provider and model; readiness is re-checked after `/auth set|clear` and `/model`, so the bar flips to the real provider as soon as a key is saved; the "connection refused" hint for a local server names both hosted providers when no key exists, or points at `/model` when one does; readiness follows the active model's provider, not only the default.
- **Install docs:** the quick start is `pipx install scootcli && pipx ensurepath` with the pipx package hint for Debian, Ubuntu, Pop!_OS, and macOS; `install.sh` prints the PATH line for the user's shell (bash, zsh, fish) and notes that a new login shell picks `~/.local/bin` up on Linux.

## [0.3.0] — routing for auto, curl install, a friendlier first run (2026-09-06)
- **Routing for `auto`:** opt-in per-turn model choice with rules from `~/.config/scoot/router.json` (conditions on complexity, images, size, prompt regex; first match wins; providers without a key are skipped), an optional small-model classifier with tier mapping, and the old heuristic as the built-in default. Routed once per turn. `/route` explains the decision; `/status` shows tokens per model.
- **Nothing-configured state:** readiness checks with setup guidance in `auth`, `models`, one-shot, and the REPL; a dead local server fails fast with a hint instead of retrying; turns without a reply are not saved.
- **Install script:** `curl -fsSL https://raw.githubusercontent.com/sergenes/scootcli/main/install.sh | bash` installs the latest release's zipapp as `~/.local/bin/scoot`; `SCOOT_VERSION` pins, `SCOOT_INSTALL_DIR` relocates. CI runs it against the live release on Linux and macOS.

## [0.2.0] — Anthropic, open_editor, a shell that never waits (2026-09-06)
- **Anthropic provider:** `anthropic/claude-opus-5` and the rest of the Claude family through the Messages API, on the same provider layer: thinking blocks replay to the producing model, `SCOOT_EFFORT` maps to `output_config.effort`, tool results of a step travel in one message, refusals surface as errors, prompt caching is on, and Claude Opus 5 requests the server-side refusal fallback (`SCOOT_ANTHROPIC_FALLBACKS=0` to disable).
- **README badges.**
- **`open_editor` tool:** open a workspace file in IntelliJ IDEA (`idea -e`, LightEdit) or VS Code as a detached process; `SCOOT_EDITOR` sets the default, the model may pick per call; approval-gated like `run_shell`.
- **`run_shell` never waits for input:** the child runs with stdin closed and pagers/prompts disabled (`GIT_PAGER=cat`, `GIT_TERMINAL_PROMPT=0`, …), so `git log` or an interactive installer fails fast instead of hanging the turn.
- **Spinner timer:** the activity spinner shows elapsed time after 3 s and a "ctrl+c to force" reminder after 30 s.

## [0.1.0] — first public release (2026-09)

The tool went public under a new name and on official APIs.

- **Name:** `scoot`, PyPI package `scootcli`, with a mascot (banner, `/help`, status-bar face whose eyes follow the turn; `--no-logo`, `/logo on|off`).
- **Providers:** a provider layer (`providers/`) behind one `Provider` protocol. OpenAI through the Responses API (default model `gpt-5.3-codex`, `SCOOT_EFFORT` for reasoning effort) and a local Ollama through the same wire; models are `provider/model`; a `ProviderPool` dispatches by prefix; `scoot models` lists per provider. Provider output items such as encrypted reasoning are stored on the assistant message and replayed only to the producing model.
- **Auth:** plain API keys, from the environment or `scoot auth set <provider>` (validated, saved `0600`); `scoot auth` shows every provider's key source; `scoot auth clear` forgets one. Ollama needs no key.
- **Configuration:** `.env` replaces `env.env`: `~/.config/scoot/.env` plus the nearest project `.env`, importing only `SCOOT_*`, provider key variables, and `HTTPS_PROXY`/`NO_PROXY`; every setting is namespaced `SCOOT_*`; `/status` shows the env files read. Localhost and `NO_PROXY` hosts bypass the proxy.
- **Removed:** GitHub Copilot support (no public chat API), the Kerberos/`curl`/SSL-bypass corporate machinery, the JetBrains identity, the Jira tools.
- **Packaging:** MIT license, `pyproject.toml` metadata with the version in `scootcli/__init__.py`, `scoot --version`, wheel + sdist + zipapp from `scripts/build.sh`.
- **Docs:** README, SPEC, DESIGN, ROADMAP, and AGENTS rewritten for the public tool.

Also since 0.0.19:
- **Tab-completion of slash commands:** in the REPL input, type `/` (or a prefix like `/ve`) and press
  **Tab** to complete the command name; repeated Tab **cycles** through the alphabetical matches
  (wrapping around). Any other key ends the cycle. Powered by a pure `cycle_completion` state helper
  (unit-tested) fed by the live command registry.
- **`/verbosity` command:** regulate how much of a turn's "thinking" shows in the feed —
  `full` (default; reasoning + every tool call kept as a run log), `compact` (reasoning shown, each
  tool call collapses to a single transient line above the `Thinking…` spinner, removed when done), or
  `quiet` (reasoning hidden, tool calls collapsed). Also settable via `SCOOT_VERBOSITY`; shown in
  `/status` and documented in `/help` + README/SPEC.
- **REPL/session UX:** default launch now **auto-resumes** the latest session for the directory
  (`/reset` to start clean; `SCOOT_RESUME=hint|off` to opt out), and a resumed session now **replays
  its full transcript** on screen and **seeds ↑-key history** from prior prompts.
- **Status bar tokens** now show both the current context size and the cumulative session total
  (`▤ ctx N · Σ M tok`); `ctx` is estimated from restored messages before the first API call.
- **Status bar context %:** the context segment now shows its share of the auto-compact threshold
  (`ctx N (P%)`) and flips to a `△` warning glyph at ≥80% so you can `/compact` before it auto-fires.
- **Status bar message count:** the bar now shows the conversation size (`✉ N`).
- **Status bar errors:** a failed turn now shows a `⚠ <ErrorType>` segment in the bar (cleared when the
  next turn starts), mirroring the existing `◇ done/total` plan counter. README documents the full
  status-bar segment legend.
- **Single turn label:** the `⏺ scoot` lead-in now prints **once per turn** — intermediate narration
  and the final answer print underneath it as one block, instead of repeating the gutter per message.
- **Visible tool-in-use:** the auto-approved tool line is now pinned on its own row *above* the
  `running…` spinner for the whole call (previously it was drawn then instantly overwritten by the
  spinner/`thinking…`); the tool row is kept on screen (scrolls into the feed as a log of what ran)
  while only the spinner row is cleared, so fast tools no longer flash past before you can read them.
- **Auto-compact threshold** raised `24k → 100k` tokens (`SCOOT_COMPACT_AT`).
- **Default approval mode** is now `yolo` (`SCOOT_APPROVAL`); the catastrophic-command denylist
  still confirms destructive shell commands.
- **Input editor:** ↓ on a draft line clears it (keeping the text stashed); ↑ restores it.

## [0.0.19] — Multi-row growing input dock (M23)
- The fixed bottom input line is no longer stuck at one row: a long line now **wraps onto extra rows and
  the input area grows upward** (up to 6 rows, then it scrolls vertically to keep the caret visible) and
  **shrinks back** as you delete. A shared `DockLayout` keeps the status bar and line editor agreed on
  geometry with a dynamic input height, so the scroll region shrinks/grows in step and the input never
  overwrites the bar. The wrap math is a pure, unit-tested `wrap_layout()`; the bar gains a `reflow()`
  that resizes the region mid-edit **without touching the editor's cursor save-slot**.
- Input framing uses **blank pad rows** above/below the input (not drawn `─` rules): earlier a drawn rule
  looked wrong on terminal resize and — because a grown dock's old rule row wasn't cleared on submit —
  left `─` artifacts that scrolled up into the transcript on every Enter. Blanks are resize-proof, and
  the whole grown band is now cleared on collapse so nothing lingers. **189 tests.**

## [0.0.18.5] — Fix: clear the input row on submit
- The fixed bottom input line is now cleared when you press Enter, so the submitted text (e.g. a long
  pasted path) no longer lingers on the input row while the turn runs. **183 tests.**

## [0.0.18.4] — Fix: spurious ESC-interrupt + safe image fallback (M22 follow-up)
- The ESC-interrupt listener no longer fires on **escape sequences** (arrow keys, mouse, or leftover
  bracketed-paste markers from a drag-and-drop) — it now only interrupts on a **bare ESC**. This was
  cancelling the vision-describe pass mid-run.
- When image describe fails or is skipped, the raw file paths are **no longer leaked** into the
  conversation (they made the agent think you'd asked it to read unreadable files). A short
  "N image(s) couldn't be read" note is folded in instead; a real interrupt aborts the turn cleanly
  without appending a half-processed prompt. **183 tests.**

## [0.0.18.3] — Fix: multi-image describe (M22 follow-up)
- Pasting/dropping **multiple** images now describes **each one in its own vision call** and folds a
  clearly-labelled section per image (`[Image N — name]`) into context — previously a single shared
  call merged or dropped images, so the agent only "saw" one. **182 tests.**

## [0.0.18.2] — Image path badges in the REPL echo (M22 polish)
- The dock echo now shows a compact `[Image 1]`, `[Image 2]`, … badge in place of each long dropped
  image path (via `images.badge_text`); the real path is still detected, encoded, and described. Normal
  prompts are echoed verbatim. **181 tests.**

## [0.0.18.1] — Fix: drag-and-drop image paths (M22 follow-up)
- A dropped **absolute path** (`/Users/…/shot.png …`) was parsed as a slash-command (`unknown command`).
  Slash-command routing now only fires for `/name`-shaped input, so paths are treated as prompts.
- Image detection rewritten to anchor on the extension and expand to whatever **exists on disk**, so
  filenames with spaces — escaped *or* not (e.g. OneDrive screenshots with inconsistent escaping) —
  quotes, and `file://` URLs all resolve. **178 tests.**

## [0.0.18] — Drag-and-drop image attachments (M22)
- Drag one or more images into the prompt and `scoot` describes them with a vision model, folding the
  description into the turn as text — so even a non-vision coding model can "see" a screenshot/diagram.
- New `images.py`: detects image paths in a prompt (plain / backslash-escaped / quoted / `file://`),
  then base64-encodes to a `data:` URI with a MIME sniff + size cap.
- New `vision.py`: a **swappable** `VisionProvider` seam (stdlib `Protocol` + neutral `VisionResult`),
  a default vision provider reusing the chat client, and a `make_vision_provider(config, client)` factory
  — mirroring the `make_transport`/`ChatResult` pattern. Swap the model via config, the backend via a
  new class. `models.py` gains `is_vision_model` / `VISION_TIER` / `resolve_vision`.
- Wiring is best-effort and **non-destructive**: no images (or `--no-images`) ⇒ the turn is byte-for-byte
  unchanged; any encode/vision failure returns the original prompt. Config `images` / `vision_model` /
  `vision_provider` / `image_max_bytes`; flags `--no-images`, `--vision-model`, and `models --vision`.
- Vision confirmed against the Business API (same endpoint/headers) via the reference script
  **175 tests.**

## [0.0.17] — Clipboard copy + prompt/response labels (M21)
- Copy the last assistant answer to the system clipboard with **`/c`** (alias `/copy`) or **Ctrl-S**
  ("save") in the input dock. (⌘C can't be captured — terminal emulators keep the ⌘ modifier.)
- New stdlib `clipboard.py`: tries `pbcopy`/`wl-copy`/`xclip`/`xsel`/`clip.exe`, then an OSC-52 escape
  (SSH-friendly). Degrades to a friendly note when no method is available.
- Transcript now distinguishes turns: bold green `❯` gutter for user prompts, a `⏺ scoot` lead-in for
  the assistant's final answer (streamed + buffered). Toggle with `--no-labels` / `SCOOT_LABELS`
  (TTY-only, so piped/one-shot output stays clean). Banner + `/help` advertise the copy hotkey. **150 tests.**

## [0.0.16] — Documentation refresh + hardening (M20)
- Docs rewritten to be scannable (README highlights, tool-run transcript, repo-map + progress-plan sections).
- Hardening: `rendering.redact` masks the whole non-whitespace run for `Bearer …`/`tid=…`/bare `eyJ…` JWTs.
- Hardening: `CurlTransport.stream_request` tears down curl in a `finally` so abandoning the SSE generator
  early can't orphan a curl process. **137 tests.**

## [0.0.15] — Approval-mode ladder + one-shot `--yes` (M19)
- 4-tier ladder `always → auto-read → auto-edits → yolo`; `auto-edits` now truly auto-approves edits.
- New `--yes`/`-y` auto-approves all tool calls for one run; `/approve` + `--approval` share `MODES`. **135 tests.**

## [0.0.14] — Workspace context injection (M18)
- `workspace.py` injects a compact, bounded repo map (git summary + file tree) into the prompt each turn.
- `--no-workspace` / `SCOOT_WORKSPACE_CONTEXT`. **133 tests.**

## [0.0.13] — `update_plan` tool + progress UI (M17)
- Side-effect-free meta tool publishes a self-updating step plan; rendered as a checkbox list, a
  `◇ done/total` status-bar segment, and in `/status`. **126 tests.**

## [0.0.12] — Opt-in resume policy
- `SCOOT_RESUME` = `hint` (default) · `auto` · `off`; `--resume-last`. `/status` shows transport + resume.
- **121 tests.**

## [0.0.11] — Native (stdlib) transport, `curl` optional (M16)
- `NativeTransport` (`http.client`/`socket`/`ssl`) with the same contract as the curl transport; a Kerberos module
  SPNEGO via GSSAPI/ctypes; `make_transport` + `--transport`/`SCOOT_TRANSPORT` (`auto`/`native`/`curl`).
- Housekeeping: removed the stale `build/` tree. **117 tests.**

## [0.0.10] — Bracketed paste in the input dock (M14c)
- Paste enters `ESC[?2004h` mode; multi-line paste is gathered as one event and flattened to a single line.
- **104 tests.**

## [0.0.9] — Full line editing in the input dock (M14b)
- ←/→, Home/End, Ctrl-A/E/B/F/U/K/W, forward Delete, ↑/↓ history, horizontal scroll; raw `os.read` +
  CSI/SS3 escape parser. **101 tests.**

## [0.0.8] — Fixed-bottom input dock, MVP (M14a)
- `lineeditor.py` pure `apply_key` state machine + raw-mode `readline`; `StatusBar` reserves the bottom
  rows so output scrolls above a pinned prompt; `--no-dock` / `SCOOT_DOCK`. **92 tests.**

## [0.0.7] — Model persistence (M15)
- The model chosen via `/model` is saved to `~/.config/scoot/preferences.json` and reused next launch;
  `--model`/`MODEL` still override. **81 tests.**

## [0.0.6] — Search output grouping (M13)
- `search` groups matches by file with counts + sample lines; `files_only`; big-repo context cut ~4–30×.
  **76 tests.**

## [0.0.5] — Approval batching + long-request timeout fix (M12)
- `[t]` trust-tool-for-session and `[A]` approve-all; streaming uses stall detection instead of a hard
  `--max-time` (fixes premature `curl (28)`); default timeout 30→120s. **73 tests.**

## [0.0.4] — Bottom status bar + step-limit continuation (M11)
- `panel.py` pins a status bar (user · folder · model · mode · tokens) via a DECSTBM scroll region;
  step limit 25→50 with a "continue?" prompt; `--no-panel`. **69 tests.**

## [0.0.3] — Session persistence / resume (M10)
- `sessions.py` auto-saves each turn (owner-only, redacted, keyed by root); `--continue`/`--resume`,
  `/sessions`/`/resume`/`/forget`; retention 20. **61 tests.**

## [0.0.2] — Streaming responses (SSE) (M9)
- `chat_stream(on_delta)` + `_StreamAccumulator`; live tokens, ESC-interruptible, trailing-`DONE`
  suppression; `--no-stream`. **53 tests.**

## [0.0.1] — Initial release (M1–M8)
- Skeleton + client refactor (M1), persistent REPL + ESC-interrupt (M2), six tools + approvals (M3),
  agentic loop + intent inference (M4), context/`/compact` + `/init` + `auto` model (M5), approval modes +
  YOLO + git-worktree isolation (M5.1), error handling & resilience (M5.2), presets + packaging (M6/M7),
  and authentication/onboarding `/auth`·`/logout` (M8). **39 tests at M5.2.**

---

