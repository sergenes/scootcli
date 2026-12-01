"""/effort: show or change the reasoning effort for models that take one.

The choice applies from the next model call and is saved (``~/.config/scoot/preferences.json``), so
the next launch starts with it. ``SCOOT_EFFORT`` and ``--effort`` still decide at launch when they
are set. ``off`` sends no effort, which leaves the model on its own default.
"""

from __future__ import annotations

import os

from .. import preferences
from ..config import EFFORTS, normalize_effort
from ..rendering import color, eprint
from . import register
from .base import SlashCommand

_USAGE = "/effort " + "|".join(EFFORTS) + "|off"


def _sent(session, effort: str) -> str:
    try:
        from ..providers.registry import effective_effort

        return effective_effort(session.config, session.active_model, effort)
    except Exception:
        return effort


def _describe(session, effort: str) -> str:
    """What the active model does with ``effort``, as a short clause."""
    if not effort:
        return "no effort is sent; the model uses its own default"
    sent = _sent(session, effort)
    if not sent:
        return f"{session.active_model} takes no effort setting"
    if sent != effort:
        return f"{session.active_model} is asked for {sent}, the most it takes"
    return f"{session.active_model} is asked for {sent}"


def _run(session, args: str):
    cfg = session.config
    want = (args or "").strip().lower()
    if not want:
        current = getattr(cfg, "effort", "medium")
        print(color("effort: ", "bold") + (current or "off") + color(f"  ({_describe(session, current)})", "gray"))
        print(color(f"  usage: {_USAGE}   (also --effort, SCOOT_EFFORT)", "gray"))
        return
    effort = normalize_effort(want)
    if effort is None:
        eprint(color(f"unknown effort '{want}'. use: {_USAGE}", "yellow"))
        return
    session.config = cfg.override(effort=effort or "off", effort_source="saved")
    pool = getattr(session, "provider", None)
    if hasattr(pool, "reconfigure"):
        pool.reconfigure(session.config)  # adapters read the effort from their own config copy
    preferences.set_effort(effort)
    print(color(f"effort {effort or 'off'}: {_describe(session, effort)} (saved).", "gray"))
    if (os.environ.get("SCOOT_EFFORT") or "").strip():
        print(color("  SCOOT_EFFORT is set, so it decides again at the next launch.", "gray"))


register(SlashCommand("effort", "reasoning effort for models that take one", _run,
                      usage="[" + "|".join(EFFORTS) + "|off]"))
