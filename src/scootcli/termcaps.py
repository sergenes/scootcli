"""Which terminal scoot runs in, and what its screen can do.

The pinned status bar and the input dock need a DECSTBM scroll region and absolute cursor moves.
Most terminals handle both; the JetBrains IDE terminal (JediTerm) does not, and every keystroke there
redrew onto a new line. A profile says, per terminal, which bar to use:

- ``region``: the bar pinned to the bottom row, with the input dock above it;
- ``inline``: the bar printed as an ordinary line above each prompt, and the input edited where it
  is, with relative cursor moves only.

Adding a terminal is one row in ``PROFILES``. ``SCOOT_TERMINAL`` picks a profile by name and
``SCOOT_BAR`` picks just the bar; ``/status`` shows what was chosen.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Mapping, Optional

BARS = ("region", "inline")


@dataclass(frozen=True)
class TermProfile:
    name: str    # the profile id, as SCOOT_TERMINAL takes it
    label: str   # the terminal's name for /status
    bar: str     # "region" (pinned bar and dock) or "inline" (a bar line above each prompt)

    @property
    def dock(self) -> bool:
        """The input dock lives in the rows the pinned bar reserves, so only ``region`` has one."""
        return self.bar == "region"


PROFILES = {
    "default": TermProfile("default", "terminal", "region"),
    "iterm": TermProfile("iterm", "iTerm2", "region"),
    "apple": TermProfile("apple", "Terminal.app", "region"),
    "wezterm": TermProfile("wezterm", "WezTerm", "region"),
    "ghostty": TermProfile("ghostty", "Ghostty", "region"),
    "vscode": TermProfile("vscode", "VS Code terminal", "region"),
    "tmux": TermProfile("tmux", "tmux", "region"),
    "jetbrains": TermProfile("jetbrains", "JetBrains terminal", "inline"),
}

# TERM_PROGRAM values the terminals set for themselves.
_TERM_PROGRAM = {
    "iTerm.app": "iterm",
    "Apple_Terminal": "apple",
    "WezTerm": "wezterm",
    "ghostty": "ghostty",
    "vscode": "vscode",
}


def detect(env: Optional[Mapping[str, str]] = None) -> TermProfile:
    """The profile for this terminal, with ``SCOOT_TERMINAL`` and ``SCOOT_BAR`` applied."""
    env = os.environ if env is None else env
    forced = (env.get("SCOOT_TERMINAL") or "").strip().lower()
    if forced in PROFILES:
        profile = PROFILES[forced]
    elif env.get("TMUX") or env.get("TERM_PROGRAM") == "tmux":
        # tmux draws the screen, whatever terminal shows it, and a server started from the JetBrains
        # terminal passes TERMINAL_EMULATOR down to every pane: it says nothing about this screen.
        profile = PROFILES["tmux"]
    elif "jetbrains" in (env.get("TERMINAL_EMULATOR") or "").lower():
        profile = PROFILES["jetbrains"]
    else:
        profile = PROFILES[_TERM_PROGRAM.get(env.get("TERM_PROGRAM") or "", "default")]
    bar = (env.get("SCOOT_BAR") or "").strip().lower()
    if bar in BARS and bar != profile.bar:
        profile = TermProfile(profile.name, profile.label, bar)
    return profile
