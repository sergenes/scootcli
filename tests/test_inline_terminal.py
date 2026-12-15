"""The JetBrains terminal and --no-dock: terminal profiles, the inline bar, and the inline editor.

The editor tests run :meth:`LineEditor.readline` on a real pseudo-terminal, with keys typed into it,
and replay what scoot wrote on a small screen model (``vtscreen``), so they check what a user sees
and that nothing outside relative cursor moves was sent.
"""

from __future__ import annotations

import os
import re
import sys

import pytest

from scootcli import termcaps
from scootcli.config import Config
from scootcli.errors import ConfigError
from scootcli.lineeditor import INLINE_MAX_ROWS, LineEditor, inline_clear, inline_frame
from scootcli.panel import InlineBar, StatusBar, make_bar
from vtscreen import Screen

pty = pytest.importorskip("pty")

_ABSOLUTE = re.compile(r"\x1b\[\d*;\d*[Hfr]|\x1b\[r|\x1b[78]|\x1b\[6n")


# ── terminal profiles ──────────────────────────────────────────────────────────
@pytest.mark.parametrize("env, name, bar", [
    ({"TERMINAL_EMULATOR": "JetBrains-JediTerm"}, "jetbrains", "inline"),
    ({"TERM_PROGRAM": "iTerm.app"}, "iterm", "region"),
    ({"TERM_PROGRAM": "Apple_Terminal"}, "apple", "region"),
    ({"TERM_PROGRAM": "vscode"}, "vscode", "region"),
    ({"TERM_PROGRAM": "something-new"}, "default", "region"),
    ({}, "default", "region"),
])
def test_detect_reads_what_the_terminal_says_about_itself(env, name, bar):
    profile = termcaps.detect(env)
    assert (profile.name, profile.bar, profile.dock) == (name, bar, bar == "region")


@pytest.mark.parametrize("env", [
    {"TMUX": "/tmp/tmux-501/default,123,0", "TERMINAL_EMULATOR": "JetBrains-JediTerm"},
    {"TERM_PROGRAM": "tmux", "TERMINAL_EMULATOR": "JetBrains-JediTerm"},
])
def test_inside_tmux_the_screen_is_tmux_whatever_terminal_started_it(env):
    # A tmux server started from the JetBrains terminal hands TERMINAL_EMULATOR down to its panes,
    # but tmux draws the screen there and handles the scroll region.
    profile = termcaps.detect(env)
    assert (profile.name, profile.bar) == ("tmux", "region")
    assert termcaps.detect({**env, "SCOOT_BAR": "inline"}).bar == "inline"


def test_overrides_pick_a_profile_or_just_the_bar():
    jb = {"TERMINAL_EMULATOR": "JetBrains-JediTerm"}
    assert termcaps.detect({**jb, "SCOOT_BAR": "region"}).bar == "region"
    assert termcaps.detect({**jb, "SCOOT_BAR": "region"}).dock is True
    assert termcaps.detect({"SCOOT_TERMINAL": "jetbrains"}).bar == "inline"
    assert termcaps.detect({"SCOOT_BAR": "inline"}).dock is False


def test_config_carries_the_profile(monkeypatch):
    monkeypatch.setenv("TERMINAL_EMULATOR", "JetBrains-JediTerm")
    cfg = Config.load()
    assert (cfg.terminal, cfg.terminal_label, cfg.bar) == ("jetbrains", "JetBrains terminal", "inline")
    monkeypatch.delenv("TERMINAL_EMULATOR")
    assert Config.load().bar == "region"


@pytest.mark.parametrize("key, value", [("SCOOT_BAR", "pinned"), ("SCOOT_TERMINAL", "kitty-ish")])
def test_an_unknown_override_is_an_error(monkeypatch, key, value):
    monkeypatch.setenv(key, value)
    with pytest.raises(ConfigError) as err:
        Config.load()
    assert key in str(err.value)


# ── the inline bar ─────────────────────────────────────────────────────────────
def test_make_bar_follows_the_profile():
    assert isinstance(make_bar("inline"), InlineBar) and not make_bar("inline").pinned
    assert isinstance(make_bar("region"), StatusBar) and make_bar("region").pinned


def test_inline_bar_draws_nothing_itself_and_hands_out_its_line(monkeypatch, capsys):
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True, raising=False)
    monkeypatch.setenv("COLUMNS", "40")
    bar = InlineBar(True)
    bar.install()
    bar.render("⌂ widgets  │  ⚙ openai/gpt-6.2-sol·m  │  ◈ always")
    bar.reflow()
    bar.remove()
    assert capsys.readouterr().out == ""
    line = bar.line()
    shown = re.sub(r"\x1b\[[0-9;]*m", "", line)
    assert line.startswith("\x1b[7m") and line.endswith("\x1b[0m")
    assert len(shown) == 39 == bar.text_width() + 2   # one column short of the width
    assert bar.toggle() is False and bar.line() == ""


# ── the inline frame (pure) ────────────────────────────────────────────────────
def test_frame_of_a_short_line():
    out, up = inline_frame("› ", "hello", 5, 20, styled_prompt="› ")
    screen = Screen(5, 20).feed(out)
    assert screen.lines() == ["› hello"] and screen.cursor == (0, 7) and up == 0
    assert not screen.unsupported


def test_frame_wraps_and_redraws_in_place_with_a_header():
    screen = Screen(8, 12)
    screen.feed("earlier output\r\n")
    out, up = inline_frame("› ", "", 0, 12, header="[bar]")
    screen.feed(out)
    for typed in range(1, 26):
        out, up = inline_frame("› ", "x" * typed, typed, 12, up=up, header="[bar]")
        screen.feed(out)
    # Rows are 11 columns wide: "› " + 9, then 11, then 5; the caret sits after the last x.
    assert screen.lines() == ["earlier outp", "ut", "[bar]", "› xxxxxxxxx", "xxxxxxxxxxx", "xxxxx"]
    assert screen.cursor == (5, 5) and up == 3
    assert not screen.unsupported
    screen.feed(inline_clear(up))
    assert screen.lines() == ["earlier outp", "ut"] and screen.cursor == (2, 0)


def test_frame_moves_the_caret_back_into_an_earlier_row():
    out, up = inline_frame("› ", "abcdefghijklmnop", 3, 10)
    screen = Screen(5, 10).feed(out)
    assert screen.lines() == ["› abcdefg", "hijklmnop"] and screen.cursor == (0, 5) and up == 0


def test_frame_scrolls_a_very_long_line_within_max_rows():
    text = "y" * 200
    out, up = inline_frame("› ", text, len(text), 12, max_rows=3)
    screen = Screen(10, 12).feed(out)
    assert len(screen.lines()) == 3 and up == 2
    assert INLINE_MAX_ROWS == 12


# ── the inline editor on a real pseudo-terminal ────────────────────────────────
class _Captured:
    """sys.stdout stand-in: a TTY that records each flushed frame.

    The keys are typed on the first flush, once the editor has put the terminal in raw mode:
    switching modes discards input that is already waiting, as a real terminal does.
    """

    def __init__(self, master: int, keys: bytes):
        self.buf = ""
        self.frames = []
        self._master, self._keys = master, keys

    def write(self, s):
        self.buf += s
        return len(s)

    def flush(self):
        self.frames.append(self.buf)
        if self._keys:
            keys, self._keys = self._keys, b""
            os.write(self._master, keys)

    def isatty(self):
        return True

    def fileno(self):
        raise OSError("no fd")


def _read_inline(monkeypatch, keys: bytes, *, header=None, cols=30, rows=12, history=(), **kw):
    master, slave = pty.openpty()
    stdin = os.fdopen(slave, "r", closefd=True)
    out = _Captured(master, keys)
    monkeypatch.setattr(sys, "stdin", stdin)
    monkeypatch.setattr(sys, "stdout", out)
    monkeypatch.setenv("COLUMNS", str(cols))
    monkeypatch.setenv("LINES", str(rows))
    try:
        editor = LineEditor(enabled=True, inline=True, header=header, **kw)
        editor.history = list(history)
        assert editor.enabled
        try:
            result = editor.readline("› ")
        except (KeyboardInterrupt, EOFError) as exc:
            result = exc
    finally:
        monkeypatch.setattr(sys, "stdout", sys.__stdout__)
        stdin.close()
        os.close(master)
    return result, out


def _screen_at(out, frame, rows=12, cols=30, before="earlier output\r\n"):
    return Screen(rows, cols).feed(before + out.frames[frame])


def test_typing_editing_and_submit(monkeypatch):
    keys = b"fix the parser and add a test for it" + b"\x1b[D" * 3 + b"X" + b"\r"
    result, out = _read_inline(monkeypatch, keys, header=lambda: "[status bar]")
    assert result == "fix the parser and add a test forX it"
    assert not _ABSOLUTE.search(out.buf)
    drawn = _screen_at(out, -2)  # the last frame before submit
    assert drawn.lines() == ["earlier output", "[status bar]",
                             "› fix the parser and add a te", "st forX it"]
    assert drawn.cursor == (3, 7)
    assert not drawn.unsupported
    done = _screen_at(out, -1)  # submit erases the block and its header; the REPL echoes the prompt
    assert done.lines() == ["earlier output"] and done.cursor == (1, 0)


def test_history_and_tab_completion_work_inline(monkeypatch):
    commands = dict(completer=lambda: ["help", "hooks", "status"])
    line, _ = _read_inline(monkeypatch, b"\x1b[A\r", **commands)
    assert line == ""  # no history yet: up is a no-op
    line, _ = _read_inline(monkeypatch, b"\x1b[A\r", history=["earlier prompt"], **commands)
    assert line == "earlier prompt"
    line, out = _read_inline(monkeypatch, b"/h\t\t\r", header=lambda: "[bar]", **commands)
    assert line == "/help"
    first_tab = next(i for i, frame in enumerate(out.frames) if "/hooks" in frame)
    listed = _screen_at(out, first_tab)  # the first Tab lists both matches above a redrawn block
    assert listed.lines() == ["earlier output", "/help   /hooks", "[bar]", "› /h"]
    assert not _ABSOLUTE.search(out.buf)


def test_ctrl_s_prints_feedback_above_a_redrawn_block(monkeypatch):
    copies = []

    def on_copy():
        copies.append(1)
        print("✔ copied 12 characters")

    result, out = _read_inline(monkeypatch, b"draft\x13 more\r", header=lambda: "[bar]", on_copy=on_copy)
    assert result == "draft more" and copies == [1]
    drawn = _screen_at(out, -2)
    assert drawn.lines() == ["earlier output", "✔ copied 12 characters", "[bar]", "› draft more"]
    assert _screen_at(out, -1).lines() == ["earlier output", "✔ copied 12 characters"]


def test_ctrl_c_and_eof_still_raise_and_leave_the_screen_clean(monkeypatch):
    result, out = _read_inline(monkeypatch, b"half typed\x03", header=lambda: "[bar]")
    assert isinstance(result, KeyboardInterrupt)
    assert _screen_at(out, -1).lines() == ["earlier output"]
    result, _ = _read_inline(monkeypatch, b"\x04")
    assert isinstance(result, EOFError)


def test_a_failing_header_never_costs_the_prompt(monkeypatch):
    def broken():
        raise RuntimeError("bar")

    result, out = _read_inline(monkeypatch, b"still works\r", header=broken)
    assert result == "still works"
    assert _screen_at(out, -2).lines() == ["earlier output", "› still works"]


# ── the REPL picks the bar and the editor from the profile ─────────────────────
def _repl(monkeypatch, **overrides):
    from scootcli.repl import Repl

    for stream in (sys.stdin, sys.stdout):
        monkeypatch.setattr(stream, "isatty", lambda: True, raising=False)
    return Repl(Config.load().override(**overrides), None)


def test_jetbrains_gets_the_inline_bar_and_the_inline_editor(monkeypatch):
    monkeypatch.setenv("TERMINAL_EMULATOR", "JetBrains-JediTerm")
    repl = _repl(monkeypatch)
    assert isinstance(repl.bar, InlineBar) and repl.dock is False
    assert repl.editor.inline is True and repl.editor.header == repl.bar.line


def test_no_dock_keeps_the_pinned_bar_and_edits_inline(monkeypatch):
    repl = _repl(monkeypatch, dock=False)
    assert isinstance(repl.bar, StatusBar) and repl.dock is False
    assert repl.editor.inline is True and repl.editor.header is None


def test_a_normal_terminal_keeps_the_dock(monkeypatch):
    repl = _repl(monkeypatch)
    assert isinstance(repl.bar, StatusBar) and repl.dock is True and repl.editor.inline is False


def test_idle_refresh_under_no_dock_keeps_the_cursor_on_the_inline_input(monkeypatch):
    # The pinned bar is redrawn with absolute moves; with an inline editor it must save and restore
    # the cursor around them (the inline editor does not use that slot), or the next relative redraw
    # of the input lands wherever the bar left the cursor.
    repl = _repl(monkeypatch, dock=False)
    repl.bar.enabled = True
    out = _Captured(-1, b"")
    monkeypatch.setattr(sys, "stdout", out)
    monkeypatch.setattr(repl, "_branch_changed", lambda: True)
    repl.editor.on_reflow()
    drawn = out.buf
    monkeypatch.setattr(sys, "stdout", sys.__stdout__)
    assert drawn.startswith("\x1b7") and drawn.rstrip().endswith("\x1b8")
