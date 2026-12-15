# AGENTS.md

## Overview
`scoot` is a tiny terminal coding agent in plain Python: a prompt-first REPL with an agentic loop (native tool calling, a live progress plan, a `DONE` stop condition), a workspace-aware prompt (auto-injected repo map), live streaming, session persistence and resume, a bottom status bar with a fixed input dock, approval-gated tools with per-session trust, approval modes (`always`/`auto-read`/`auto-edits`/`yolo`), optional git-worktree isolation, and **zero third-party dependencies** (Python 3.9+ stdlib only).
It talks to official model APIs through a provider layer: OpenAI (Responses API), Anthropic (Messages API), and a local Ollama.
Models are addressed as `provider/model`.

## Layout
- `src/scootcli/`: application code.
  - `cli.py`: entry point; dispatches the REPL, one-shot prompts, presets, `models`, and `auth`.
  - `repl.py`: persistent REPL loop, `ReplUI`, `ReplSession` (conversation, accounting, mascot state).
  - `agent.py`: agentic loop, tool routing, `DONE` handling, model fallback, opaque provider items on assistant messages.
  - `providers/`: the provider layer.
    `base.py` (protocol, `ChatRequest`/`ChatResult`, `ProviderSpec`, retries, error mapping), `openai_responses.py` (Responses wire), `openai_chat.py` (Chat Completions wire, for compatible endpoints), `registry.py` (built-in rows, `make_provider`, `ProviderPool`).
  - `transport.py`: stdlib HTTP/1.1 client with SSE streaming, ESC cancellation (the connect phase included), `HTTPS_PROXY` (localhost never proxied).
  - `auth.py` / `credentials.py`: API-key lookup (env, then saved) and `0600` storage.
  - `config.py` / `models.py`: `.env` loading with the key allowlist, precedence, the `auto` model heuristic.
  - `prompts.py`: system prompt assembly (root, model, tools, workspace map, `AGENTS.md`).
  - `approvals.py`: approval prompts, modes, shell denylist.
  - `logo.py`: the mascot (banner, `/help`, status-bar face, labels).
  - `keys.py` / `status.py` / `activity.py` / `rendering.py`: raw-mode ESC handling, spinner, ANSI, diffs, redaction.
  - `lineeditor.py` / `panel.py` / `resize.py`: the input dock and the inline editor (relative cursor moves only), the pinned and inline status bars, and SIGWINCH handling (wake-up pipe, cursor reports, re-anchor geometry).
  - `termcaps.py`: which terminal this is (`TERMINAL_EMULATOR`, `TERM_PROGRAM`) and which bar it gets; add a terminal as one row there.
  - `mentions.py`: `@path` file references, attached to the prompt under the path policy.
  - `images.py` / `vision.py`: image path detection, encoding, and description through the provider layer.
  - `sessions.py` / `context.py` / `project.py` / `worktree.py` / `workspace.py` / `clipboard.py`: persistence, compaction, `/init`, worktrees, repo map, clipboard.
  - `diagnostics.py`: the latest error per session, metadata only, behind `/error`.
  - `contextwindow.py`: each model's input budget and the compaction threshold that follows from it; providers report windows through `input_budget`.
  - `gitinfo.py`: the Git branch read from `.git/HEAD` (no subprocess), for the bar and the banner.
  - `pathpolicy.py`: the one list of what `search`, the workspace map, `/init`, and Tab completion skip (noise, secret-bearing files, symlinks); add a name there, never in a caller.
  - `commands/`: slash commands (drop-in registry).
  - `tools/`: `read_file`, `list_dir`, `search`, `write_file`, `edit_file`, `run_shell`, `update_plan`, and the opt-in `web_search` (SearXNG, only when `SCOOT_SEARCH_URL` is set) (drop-in registry, path-sandboxed).
  - `presets.py`: `explain` and `edit` presets that seed the same agent.
- `tests/`: network-free pytest suite (`conftest.py` restores the environment around each test); the ripgrep cases skip when `rg` is not installed, and CI installs it. `vtscreen.py` replays terminal output on a small screen model, for tests of what a user would see.
- `scripts/build.sh`: builds `dist/scoot.pyz`, its checksum `dist/scoot.pyz.sha256` (attach both to the GitHub release: `install.sh` verifies one against the other), the wheel, and the sdist.
- `pyproject.toml`: packaging; the version lives in `scootcli/__init__.py`.
- `setup.py`: only the PyPI description, the README with its relative links rewritten to GitHub at the release tag, so push the `vX.Y.Z` tag before uploading to PyPI.
- `.env.example`: every setting, commented.

## Build & Test
```bash
pip install -e .
python -m pytest -q
./scripts/build.sh
```
Run without installing: `PYTHONPATH=src python3 -m scootcli`.

## Conventions
- Python 3.9+, stdlib only. No third-party imports anywhere in `src/`.
- Tools, slash commands, and providers self-register through drop-in registries; add a file, do not edit the core.
- Consumers depend on the `Provider` protocol only; provider-specific shapes stay inside `providers/`.
- Every fix starts with a failing test; the suite must stay green and free of order dependence.
- Markdown docs: one sentence per line in long files.

## Notes
- Keys: `OPENAI_API_KEY` in the environment or `~/.config/scoot/.env`, or `scoot auth set openai`. Ollama needs none.
- Only `SCOOT_*`, provider key variables, and `HTTPS_PROXY`/`NO_PROXY` are imported from `.env` files.
- Sessions auto-save to `~/.local/state/scoot/sessions/` (owner-only, redacted) through each turn, not only at its end; `SCOOT_STATE_DIR` overrides the location.
- Compaction follows the active model's context window (80% of it, 200,000 tokens at most); `SCOOT_COMPACT_AT` overrides.
- Default model is the default provider's preferred one (`gpt-6.2-sol` on OpenAI); `SCOOT_MODEL=auto` opts into the per-turn heuristic.
