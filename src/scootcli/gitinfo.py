"""The checked-out Git branch, read from ``.git`` directly.

No subprocess: the status bar asks on every repaint and the prompt asks while idle, so the answer
has to cost two small file reads. A checkout made in another shell shows up at the next repaint.

``.git`` may be a directory, or (in a linked worktree or a submodule) a file that names the real Git
directory with a ``gitdir:`` line. ``HEAD`` there is either ``ref: refs/heads/<branch>`` or, when
detached, a commit id.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

_MAX_HEAD_BYTES = 1024
MAX_LABEL = 24


def _read(path: Path) -> str:
    try:
        with open(path, "rb") as fh:
            return fh.read(_MAX_HEAD_BYTES).decode("utf-8", "replace").strip()
    except OSError:
        return ""


def git_dir(root) -> Optional[Path]:
    """The Git directory of the checkout that contains ``root``, or ``None`` outside Git."""
    try:
        here = Path(root).resolve()
    except OSError:
        return None
    for folder in (here, *here.parents):
        dot = folder / ".git"
        if dot.is_dir():
            return dot
        if dot.is_file():
            text = _read(dot)
            if not text.startswith("gitdir:"):
                return None
            target = Path(text[len("gitdir:"):].strip())
            if not target.is_absolute():
                target = folder / target
            return target if target.is_dir() else None
    return None


def branch(root) -> str:
    """The branch name, ``@<sha7>`` when HEAD is detached, or ``""`` outside Git."""
    where = git_dir(root)
    if where is None:
        return ""
    head = _read(where / "HEAD")
    if head.startswith("ref:"):
        ref = head[len("ref:"):].strip()
        for prefix in ("refs/heads/", "refs/"):
            if ref.startswith(prefix):
                ref = ref[len(prefix):]
                break
        return "" if ref in ("", ".invalid") else ref  # ".invalid": a reftable repository's stub HEAD
    if len(head) >= 7 and all(c in "0123456789abcdefABCDEF" for c in head):
        return "@" + head[:7].lower()
    return ""


def middle(text: str, limit: int = MAX_LABEL) -> str:
    """``text`` cut in the middle to at most ``limit`` characters, so both ends stay readable."""
    if limit <= 0 or len(text) <= limit:
        return text
    if limit < 3:
        return text[:limit]
    keep = limit - 1
    front = (keep + 1) // 2
    return text[:front] + "…" + text[len(text) - (keep - front):]


def label(root, limit: int = MAX_LABEL) -> str:
    """The branch as shown in the bar and the banner: ``" (name)"``, or ``""`` outside Git."""
    name = branch(root)
    return f" ({middle(name, limit)})" if name else ""
