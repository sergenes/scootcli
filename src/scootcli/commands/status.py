"""/status — show current model, token usage, root, and session info."""

from __future__ import annotations

from ..rendering import color
from . import register
from .base import SlashCommand


_ORIGINS = {"flag": "--model", "env": "SCOOT_MODEL", "folder": "saved for this folder",
            "everywhere": "saved for every folder", "default": "the default"}


def _model_origin(session) -> str:
    """``"  (from --model)"`` and the like: which layer chose the model this run started with."""
    src = getattr(getattr(session, "config", None), "model_source", "")
    return f"  (from {_ORIGINS[src]})" if src in _ORIGINS else ""


def _compacts_at(session) -> str:
    """The compaction threshold for the active model, and what set it."""
    try:
        from ..contextwindow import describe, threshold

        tokens, reason = describe(threshold(session))
    except Exception:
        return "?"
    return f"{tokens} tokens  ({reason})"


def _branch(root) -> str:
    from .. import gitinfo

    return gitinfo.branch(root) or "none (not a Git checkout)"


_EFFORT_ORIGINS = {"flag": "--effort", "env": "SCOOT_EFFORT", "saved": "saved with /effort", "default": "the default"}


def _effort_row(session) -> str:
    """The configured effort, where it came from, and what the active model does with it."""
    cfg = session.config
    wanted = getattr(cfg, "effort", "medium") or "off"
    src = _EFFORT_ORIGINS.get(getattr(cfg, "effort_source", ""), "")
    row = wanted + (f"  (from {src})" if src else "")
    if wanted == "off":
        return row
    try:
        from ..providers.registry import effective_effort

        sent = effective_effort(cfg, session.active_model)
    except Exception:
        return row
    if not sent:
        return row + "  · this model takes none"
    return row + (f"  · sent as {sent}" if sent != wanted else "")


def _run(session, args: str):
    cfg = session.config
    try:
        provider_row = session.provider.default_name
        from ..auth import key_source

        src = key_source(session.provider.spec)
        provider_row += f"  (key: {src})" if src else ("" if not session.provider.spec.key_required
                                                       else "  (no key)")
    except Exception:
        provider_row = getattr(cfg, "provider", "") or "?"
    rows = [
        ("provider", provider_row),
        ("model", session.active_model + ("  (auto)" if session.model.lower() == "auto" else "")
         + _model_origin(session)),
        ("effort", _effort_row(session)),
        ("env files", ", ".join(getattr(cfg, "env_files", ()) or ()) or "none"),
        ("update", (f"{session.update_available} available: pipx upgrade scootcli"
                    if getattr(session, "update_available", "") else "none known (scoot --check-update, or SCOOT_UPDATE_CHECK=1)")),
        ("root", str(cfg.root)),
        ("git branch", _branch(cfg.root)),
        ("approval", session.approval_mode),
        ("scope", getattr(session, "scope", None).describe() if getattr(session, "scope", None) else "workspace"),
        ("streaming", "on" if getattr(cfg, "stream", True) else "off"),
        ("panel", "on" if getattr(session, "status_bar", None) and session.status_bar.enabled
                  else "off"),
        ("terminal", f"{getattr(cfg, 'terminal_label', 'terminal')} · bar {getattr(cfg, 'bar', 'region')}"),
        ("input dock", "on" if getattr(session, "dock", False) else "off"),
        ("resume", getattr(cfg, "resume", "hint")),
        ("workspace context", "on" if getattr(cfg, "workspace_context", True) else "off"),
        ("feed verbosity", getattr(getattr(session, "ui", None), "verbosity",
                                   getattr(cfg, "verbosity", "full"))),
        ("max steps", str(cfg.max_steps)),
        ("compacts at", _compacts_at(session)),
        ("turns", str(len(session.messages))),
        ("tokens (session)", f"prompt={session.total_prompt} completion={session.total_completion}"),
        ("tokens (last)", f"prompt={session.last_usage.get('prompt_tokens', '?')} "
                          f"completion={session.last_usage.get('completion_tokens', '?')}"),
    ]
    print(color("status:", "bold"))
    for label, value in rows:
        print(f"  {color(label + ':', 'gray'):<28} {value}")
    by_model = getattr(session, "usage_by_model", None) or {}
    if by_model:
        from ..pricing import UPDATED, fmt, usage_cost

        print(f"  {color('tokens and cost by model:', 'gray')}")
        for name, u in sorted(by_model.items(), key=lambda kv: -(kv[1]['prompt'] + kv[1]['completion'])):
            c = usage_cost(name, u)
            cached = f" cached={u['cached']}" if u.get("cached") else ""
            print(f"    {color(name, 'cyan'):<40} prompt={u['prompt']}{cached} completion={u['completion']} calls={u['calls']}  {fmt(c)}")
        total = session.session_cost() if hasattr(session, "session_cost") else None
        print(f"  {color('cost (session):', 'gray'):<28} {fmt(total)}  {color(f'list prices as of {UPDATED}; unknown models show ?', 'gray')}")
    if session.model.lower() == "auto" and getattr(session, "route_reason", ""):
        print(f"  {color('routed by:', 'gray'):<28} {session.route_reason}")
    scope = getattr(session, "scope", None)
    granted = [] if scope is None or scope.everything else list(scope.granted)
    for i, path in enumerate(granted):  # directories and files allowed outside the workspace this session
        print(f"  {color('granted paths:' if i == 0 else '', 'gray'):<28} {path}")
    trusted = getattr(session, "trusted_tools", None)
    if trusted:
        print(f"  {color('trusted tools:', 'gray'):<28} {', '.join(sorted(trusted))}")
    if getattr(session, "worktree", None) is not None:
        print(f"  {color('worktree:', 'gray'):<28} {session.worktree.branch}")
    plan = getattr(session, "plan", None)
    if plan:
        done = sum(1 for s in plan if s.get("status") == "completed")
        current = next((s.get("step", "") for s in plan if s.get("status") == "in_progress"), "")
        detail = f"{done}/{len(plan)}" + (f" · now: {current}" if current else "")
        print(f"  {color('plan:', 'gray'):<28} {detail}")


register(SlashCommand("status", "show model + token usage", _run))

