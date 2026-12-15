"""``@path`` in a prompt attaches that workspace file, so the model does not spend a call reading it.

``explain @src/scootcli/agent.py`` sends the prompt with the file's text appended. The rules:

- Only a path that exists inside the workspace root is attached. ``@alice``, ``user@example.com``,
  and ``@decorator`` stay plain text, and so does a path outside the root or behind a symlink.
- The path policy (:mod:`scootcli.pathpolicy`) decides, as it does for ``search`` and the workspace
  map: a file that usually holds credentials, or one inside a noise directory, is never attached.
- Binary files are not attached. An image is left to the image pipeline, which describes it.
- A directory attaches the list of its entries, not their contents.
- A file is attached up to ``MAX_FILE_BYTES`` and a prompt up to ``MAX_PROMPT_BYTES``; what is cut
  is marked, so the model can ``read_file`` the rest.
- A path is matched without regard to case when only one entry fits (``@readme.md`` finds
  ``README.md``), and labelled with its real name.

The attachments follow the typed text after :data:`MARK`, so the transcript replay and the ↑ history
can show what was typed (:func:`typed_part`).
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple

from . import pathpolicy

MAX_FILE_BYTES = 100_000
MAX_PROMPT_BYTES = 300_000
MAX_DIR_ENTRIES = 200
MARK = "\n\n<attached-files>"
_END = "</attached-files>"

# An '@' at the start or after a space or an opening bracket or quote (so an email never matches),
# then a run of characters a path can hold.
_MENTION = re.compile(r"(?:(?<=^)|(?<=[\s(\[{\"']))@([^\s@`\"'<>|;,(){}\[\]]+)")
_TRAILING = ".,:;!?"


@dataclass
class Attached:
    rel: str             # the path as shown, relative to the root (a directory ends in "/")
    kind: str            # "file", "dir", "image", or "skipped"
    size: int = 0        # bytes attached (files), entries listed (dirs)
    truncated: bool = False
    note: str = ""       # why a mention was skipped
    body: str = field(default="", repr=False)


@dataclass
class Expansion:
    text: str                          # what to send: the prompt, then the attachments
    items: List[Attached] = field(default_factory=list)

    @property
    def report(self) -> str:
        """One line for the user, or ``""`` when nothing was mentioned."""
        shown = [_describe(a) for a in self.items if a.kind != "skipped"]
        skipped = [f"{a.rel} ({a.note})" for a in self.items if a.kind == "skipped"]
        parts = []
        if shown:
            parts.append("attached " + ", ".join(shown))
        if skipped:
            parts.append("not attached: " + ", ".join(skipped))
        return " · ".join(parts)


def _describe(a: Attached) -> str:
    if a.kind == "dir":
        return f"{a.rel} ({a.size} entries)"
    if a.kind == "image":
        return f"{a.rel} (image)"
    return f"{a.rel} ({_size(a.size)}{', cut' if a.truncated else ''})"


def _size(n: int) -> str:
    return f"{n / 1000:.1f} KB" if n >= 1000 else f"{n} B"


def find(text: str) -> List[str]:
    """The ``@`` tokens in ``text``, in order, each once."""
    out: List[str] = []
    for m in _MENTION.finditer(text or ""):
        if m.group(1) not in out:
            out.append(m.group(1))
    return out


def typed_part(content: str) -> str:
    """A user message without its attachments: what was typed."""
    cut = content.find(MARK)
    return content if cut < 0 else content[:cut]


def real_case(root: Path, rel: str) -> Optional[Path]:
    """``root / rel`` with each part matched to the name on disk: exactly when it is there, else
    ignoring case when exactly one entry fits. ``None`` when a part has no single match.

    Names are compared against the directory's listing, not looked up, because a case-insensitive
    file system (macOS, Windows) finds ``SRC`` for ``src`` and would keep the typed spelling.
    """
    cur = Path(root)
    for part in Path(rel).parts:
        if part in (".", ""):
            continue
        try:
            names = os.listdir(cur)
        except OSError:
            return None
        if part in names:
            cur = cur / part
            continue
        hits = [n for n in names if n.lower() == part.lower()]
        if len(hits) != 1:
            return None
        cur = cur / hits[0]
    return cur


def _resolve(root: Path, token: str) -> Tuple[Optional[Path], str]:
    """The path a token names inside ``root`` and the token as matched (sentence punctuation after
    a path is dropped when the path without it is the one that exists)."""
    candidates = [token]
    stripped = token
    while stripped and stripped[-1] in _TRAILING:
        stripped = stripped[:-1]
        candidates.append(stripped)
    for cand in candidates:
        if not cand or cand.startswith(("/", "~")) or ".." in Path(cand).parts:
            continue
        found = real_case(root, cand.rstrip("/") or ".")
        if found is not None and found != Path(root):
            return found, cand
    return None, token


def expand(text: str, root, hidden: bool = True) -> Expansion:
    """Attach every ``@path`` in ``text`` that names something in the workspace at ``root``."""
    from .images import IMAGE_EXTENSIONS

    root = Path(root).resolve()
    items: List[Attached] = []
    seen = set()
    budget = MAX_PROMPT_BYTES
    for token in find(text):
        path, matched = _resolve(root, token)
        if path is None:
            continue  # not a workspace path: plain text
        rel_parts = path.relative_to(root).parts
        rel = "/".join(rel_parts)
        if rel in seen:
            continue
        seen.add(rel)
        if any(os.path.islink(root.joinpath(*rel_parts[:i + 1])) for i in range(len(rel_parts))):
            items.append(Attached(rel, "skipped", note="a symlink"))
            continue
        if path.is_dir():
            if any(pathpolicy.skip_dir(p, hidden) for p in rel_parts):
                items.append(Attached(rel + "/", "skipped", note="excluded by the path policy"))
                continue
            items.append(_listing(path, rel, hidden))
            continue
        if not path.is_file():
            continue
        if pathpolicy.is_secret_file(path.name):
            items.append(Attached(rel, "skipped", note="may hold credentials"))
            continue
        if not pathpolicy.allows(rel_parts, hidden):
            items.append(Attached(rel, "skipped", note="excluded by the path policy"))
            continue
        if path.suffix.lower() in IMAGE_EXTENSIONS:
            # The image pipeline finds a bare path in the prompt and describes the picture.
            text = re.sub(r"(?:(?<=^)|(?<=[\s(\[{\"']))@" + re.escape(matched), rel, text)
            items.append(Attached(rel, "image"))
            continue
        if budget <= 0:
            items.append(Attached(rel, "skipped", note="over the prompt's attachment limit"))
            continue
        items.append(_read(path, rel, min(MAX_FILE_BYTES, budget)))
        budget -= items[-1].size
    blocks = [a.body for a in items if a.body]
    if blocks:
        text = text + MARK + "\n" + "\n".join(blocks) + "\n" + _END
    return Expansion(text, items)


def _read(path: Path, rel: str, limit: int) -> Attached:
    try:
        with open(path, "rb") as fh:
            raw = fh.read(limit + 1)
    except OSError as exc:
        return Attached(rel, "skipped", note=exc.strerror or "unreadable")
    if b"\0" in raw[:8192]:
        return Attached(rel, "skipped", note="binary")
    truncated = len(raw) > limit
    raw = raw[:limit]
    body = raw.decode("utf-8", "replace")
    if truncated:
        body += f"\n[cut at {limit // 1000} KB: read_file {rel} for the rest]"
    return Attached(rel, "file", size=len(raw), truncated=truncated,
                    body=f'<file path="{rel}">\n{body}\n</file>')


def _listing(path: Path, rel: str, hidden: bool) -> Attached:
    names = []
    try:
        with os.scandir(path) as it:
            for entry in it:
                if entry.is_symlink():
                    continue
                is_dir = entry.is_dir()
                if pathpolicy.skip_dir(entry.name, hidden) if is_dir else pathpolicy.skip_file(entry.name, hidden):
                    continue
                names.append(entry.name + ("/" if is_dir else ""))
    except OSError as exc:
        return Attached(rel + "/", "skipped", note=exc.strerror or "unreadable")
    names.sort()
    shown = names[:MAX_DIR_ENTRIES]
    if len(names) > len(shown):
        shown.append(f"… {len(names) - len(shown)} more")
    label = (rel + "/") if rel else "./"
    return Attached(label, "dir", size=len(names),
                    body=f'<directory path="{label}">\n' + "\n".join(shown) + "\n</directory>")


def attach(text: str, config) -> Expansion:
    """:func:`expand` for a session's config; never raises (a mention is a convenience)."""
    try:
        return expand(text, config.root, pathpolicy.hidden_enabled(config))
    except Exception:
        return Expansion(text)
