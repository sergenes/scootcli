"""How much context a model takes, and from that, when to compact.

The compaction threshold used to be one number for every model (100,000 tokens). That is far below
what a 1M-token model can hold and far above what a local model with a 16K window can, which then
overflowed without ever compacting. The threshold now follows the model in use:

1. the **input budget** of the model: what the provider reports for it (Anthropic's model record,
   the context length of a model Ollama has loaded, a ``context_window`` in a model listing), or a
   row of ``INPUT_BUDGETS`` for providers that do not report one, less the room kept for the reply;
2. compaction at ``SHARE`` of that budget;
3. never above ``CEILING``: every model call resends the context, so a 1M window is not a reason to
   carry 800,000 tokens through a session unasked;
4. never above a price step of the model (:data:`scootcli.pricing.LONG_PROMPT`).

``SCOOT_COMPACT_AT`` replaces steps 2 to 4 with a number of the user's own; it is still held under
the model's budget, so a large value cannot overflow a small model. An unknown model keeps the old
100,000.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Tuple

UPDATED = "2026-12-09"

DEFAULT_THRESHOLD = 100_000   # for a model whose window is not known
CEILING = 200_000             # the default never compacts later than this
SHARE = 0.8                   # of the input budget, when the threshold is chosen for the user
EXPLICIT_SHARE = 0.95         # how close to the budget an explicit SCOOT_COMPACT_AT may go
MIN_THRESHOLD = 1_000

# Input budgets (tokens of prompt a model accepts, the reply's room already taken off) for providers
# whose API does not report a window. ``(provider, model prefix, budget)``, the longest prefix wins.
INPUT_BUDGETS = [
    ("openai", "gpt-6", 922_000),       # 1,050,000 window, 128,000 of it reserved for output
    ("openai", "gpt-5.6", 922_000),
    ("openai", "gpt-5.5", 922_000),
    ("openai", "gpt-5.4", 922_000),
    ("openai", "gpt-5.4-mini", 272_000),
    ("openai", "gpt-5.4-nano", 272_000),
    ("openai", "gpt-5", 272_000),       # 400,000 window, 128,000 of it reserved for output
    ("openai", "codex", 272_000),
    ("openai", "gpt-4.1", 1_000_000),
    ("openai", "gpt-4o", 111_000),      # 128,000 window, 16,384 output
    ("openai", "o1", 100_000),          # 200,000 window, 100,000 output
    ("openai", "o3", 100_000),
    ("openai", "o4", 100_000),
    # Anthropic reports the window itself; these apply only when that request fails.
    ("anthropic", "claude-haiku-4-5", 168_000),
    ("anthropic", "claude-opus-5", 968_000),
    ("anthropic", "claude-sonnet-5", 968_000),
    ("anthropic", "claude-haiku-5", 968_000),
    ("anthropic", "claude-fable-5", 968_000),
    ("anthropic", "claude-mythos-5", 968_000),
]

# Field names under which a model record or listing row may carry its window.
_INPUT_FIELDS = ("max_input_tokens", "input_token_limit")          # prompt side only
_WINDOW_FIELDS = ("context_window", "context_length", "max_context_length")  # prompt and reply together


def table_budget(provider: str, model: str) -> Optional[int]:
    """The ``INPUT_BUDGETS`` row for ``provider``'s ``model`` (bare name), or ``None``."""
    name = (model or "").lower()
    best = None
    for prov, prefix, budget in INPUT_BUDGETS:
        if prov == provider and name.startswith(prefix) and (best is None or len(prefix) > len(best[0])):
            best = (prefix, budget)
    return best[1] if best else None


def reply_reserve(window: int, wanted: int = 32_000) -> int:
    """Room kept for the reply inside a window that prompt and reply share: ``wanted``, but never
    more than a quarter of a small window."""
    return max(0, min(int(wanted), int(window) // 4))


def budget_from_record(row, reserve: int = 32_000) -> Optional[int]:
    """The input budget a model record states, or ``None`` when it states none."""
    if not isinstance(row, dict):
        return None
    for key in _INPUT_FIELDS:
        value = row.get(key)
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            return value
    for key in _WINDOW_FIELDS:
        value = row.get(key)
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            return value - reply_reserve(value, reserve)
    return None


@dataclass(frozen=True)
class Threshold:
    """When to compact, and why: ``reason`` is a short phrase for ``/status``."""

    tokens: int
    reason: str
    budget: Optional[int] = None  # the model's input budget, when known


def choose(budget: Optional[int], explicit: int = 0, price_step: Optional[int] = None) -> Threshold:
    """The threshold for a model with ``budget`` input tokens (``None``: unknown).

    ``explicit`` is the user's ``SCOOT_COMPACT_AT`` (0: not set). ``price_step`` is a prompt size
    above which the model costs more per token.
    """
    if explicit and explicit > 0:
        if budget and explicit > int(budget * EXPLICIT_SHARE):
            fitted = max(MIN_THRESHOLD, int(budget * EXPLICIT_SHARE))
            return Threshold(fitted, f"SCOOT_COMPACT_AT={explicit:,} is more than this model's "
                                     f"{budget:,}-token input budget", budget)
        return Threshold(int(explicit), "SCOOT_COMPACT_AT", budget)
    if not budget:
        return Threshold(DEFAULT_THRESHOLD, "this model's window is not known", None)
    tokens, reason = int(budget * SHARE), f"{int(SHARE * 100)}% of this model's {budget:,}-token input budget"
    if tokens > CEILING:
        tokens, reason = CEILING, f"the default ceiling; this model's input budget is {budget:,}"
    if price_step and tokens > price_step:
        tokens, reason = int(price_step), f"this model costs more per token above {price_step:,}"
    return Threshold(max(MIN_THRESHOLD, tokens), reason, budget)


def _price_step(model: str) -> Optional[int]:
    try:
        from .pricing import long_prompt_limit

        return long_prompt_limit(model)
    except Exception:
        return None


def input_budget(session, lookup: bool = True, cancel_event=None) -> Optional[int]:
    """The active model's input budget through the session's provider; ``lookup=False`` answers
    from what is already known, without a request (the status bar paints with that)."""
    provider = getattr(session, "provider", None)
    ask = getattr(provider, "input_budget", None)
    if not callable(ask):
        return None
    try:
        value = ask(session.active_model, lookup=lookup, cancel_event=cancel_event)
    except Exception as exc:
        from .errors import Interrupted

        if isinstance(exc, Interrupted):
            raise
        return None
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def threshold(session, cfg=None, lookup: bool = True, cancel_event=None) -> Threshold:
    """When to compact this session, for the model it is using now."""
    cfg = cfg or getattr(session, "config", None)
    explicit = int(getattr(cfg, "compact_at", 0) or 0)
    budget = input_budget(session, lookup=lookup, cancel_event=cancel_event)
    model = getattr(session, "active_model", "") or ""
    return choose(budget, explicit, None if explicit else _price_step(model))


def compact_at(session, cfg=None, lookup: bool = True, cancel_event=None) -> int:
    """:func:`threshold` as a token count."""
    return threshold(session, cfg, lookup=lookup, cancel_event=cancel_event).tokens


def split_ollama_models(payload, model: str) -> Optional[int]:
    """The context length Ollama's ``/api/ps`` reports for ``model`` when it is loaded, else ``None``.

    This is the window the server is really running with, which is usually far smaller than the
    largest one the model was trained for.
    """
    wanted = (model or "").lower()
    rows = payload.get("models") if isinstance(payload, dict) else None
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        names = {str(row.get("name", "")).lower(), str(row.get("model", "")).lower()}
        if wanted in names or (":" not in wanted and f"{wanted}:latest" in names):
            value = row.get("context_length")
            if isinstance(value, int) and not isinstance(value, bool) and value > 0:
                return value
    return None


def num_ctx_parameter(payload) -> Optional[int]:
    """``num_ctx`` from the ``parameters`` text of Ollama's ``/api/show``, when the model sets one."""
    text = payload.get("parameters") if isinstance(payload, dict) else None
    for line in (text or "").splitlines() if isinstance(text, str) else ():
        parts = line.split()
        if len(parts) >= 2 and parts[0] == "num_ctx" and parts[1].isdigit():
            return int(parts[1])
    return None


def describe(found: Threshold) -> Tuple[str, str]:
    """``("200,000", "the default ceiling; …")`` for display."""
    return f"{found.tokens:,}", found.reason
