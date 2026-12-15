"""A tiny terminal screen for tests: applies what scoot writes and shows what a user would see.

It understands the subset the inline editor is allowed to use (text, CR, LF, cursor up and forward,
erase below and erase line, SGR and private modes ignored) and records anything else in
``unsupported``, so a test can assert that no absolute addressing or scroll region was sent.
Autowrap follows xterm: writing the last column leaves the cursor there with a pending wrap, and the
next printable character wraps first.
"""

from __future__ import annotations

import re

_CSI = re.compile(r"\x1b\[([?0-9;]*)([A-Za-z@])")


class Screen:
    def __init__(self, rows: int = 24, cols: int = 80):
        self.rows, self.cols = rows, cols
        self.grid = [[" "] * cols for _ in range(rows)]
        self.row = self.col = 0
        self.pending_wrap = False
        self.unsupported = []
        self.scrolled = 0  # lines pushed off the top (into scrollback)

    # ── output ───────────────────────────────────────────────────────────────────
    def feed(self, data: str) -> "Screen":
        i = 0
        while i < len(data):
            ch = data[i]
            if ch == "\x1b":
                m = _CSI.match(data, i)
                if m:
                    self._csi(m.group(1), m.group(2))
                    i = m.end()
                    continue
                self.unsupported.append(repr(data[i:i + 2]))  # ESC 7 / ESC 8 and the like
                i += 2
                continue
            if ch == "\r":
                self.col, self.pending_wrap = 0, False
            elif ch == "\n":
                self._linefeed()
                self.pending_wrap = False
            elif ch >= " ":
                self._put(ch)
            i += 1
        return self

    def _put(self, ch: str) -> None:
        if self.pending_wrap:
            self.col = 0
            self._linefeed()
            self.pending_wrap = False
        self.grid[self.row][self.col] = ch
        if self.col == self.cols - 1:
            self.pending_wrap = True
        else:
            self.col += 1

    def _linefeed(self) -> None:
        if self.row == self.rows - 1:
            self.grid.pop(0)
            self.grid.append([" "] * self.cols)
            self.scrolled += 1
        else:
            self.row += 1

    def _csi(self, params: str, final: str) -> None:
        if params.startswith("?") or final == "m":
            return  # private modes (bracketed paste) and colours change nothing on the grid
        n = int(params) if params.isdigit() else 0
        if final == "A":
            self.row = max(0, self.row - max(1, n))
        elif final == "C":
            self.col = min(self.cols - 1, self.col + max(1, n))
        elif final == "J" and n == 0:
            self.grid[self.row][self.col:] = [" "] * (self.cols - self.col)
            for r in range(self.row + 1, self.rows):
                self.grid[r] = [" "] * self.cols
        elif final == "K" and n == 0:
            self.grid[self.row][self.col:] = [" "] * (self.cols - self.col)
        else:
            self.unsupported.append(f"ESC[{params}{final}")
            return
        self.pending_wrap = False

    # ── reading ──────────────────────────────────────────────────────────────────
    def lines(self):
        """The screen's rows with trailing blanks removed, and trailing empty rows dropped."""
        out = ["".join(r).rstrip() for r in self.grid]
        while out and not out[-1]:
            out.pop()
        return out

    @property
    def cursor(self):
        return self.row, self.col
