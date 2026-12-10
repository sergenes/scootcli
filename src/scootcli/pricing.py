"""Published list prices per million tokens, for the cost column in ``/status``.

This table goes stale; ``UPDATED`` says when it was last checked against the vendors' pricing pages.
Unknown models get no cost, never a guess. Local models cost nothing. Prices are USD.
"""

from __future__ import annotations

from typing import Optional, Tuple

from .providers.base import split_model_id

UPDATED = "2026-12-09"

# (model id prefix, input, cached input, output). Longest matching prefix wins.
# Anthropic: cache reads are 10% of input; cache writes (25% premium) are counted as plain input here.
PRICES = [
    # OpenAI (developers.openai.com/api/docs/pricing). ``chat-latest`` is a moving alias for the model
    # behind ChatGPT; it is priced as the alias is listed, and re-checked with the rest of the table.
    ("chat-latest", 5.00, 0.50, 30.00),
    ("gpt-6.2-astra", 8.00, 0.40, 40.00), ("gpt-6.2-sol", 2.00, 0.10, 10.00),
    ("gpt-6.1-sol", 2.00, 0.10, 10.00), ("gpt-6.1-terra", 1.00, 0.05, 5.00),
    ("gpt-6-astra", 10.00, 1.00, 50.00), ("gpt-6-sol", 2.00, 0.20, 10.00),
    ("gpt-6-luna", 0.10, 0.01, 0.50),
    ("gpt-5.6-sol", 5.00, 0.50, 30.00),
    ("gpt-5.6-terra", 2.00, 0.20, 12.00), ("gpt-5.6-luna", 0.20, 0.02, 1.20),
    ("gpt-5.5-pro", 30.00, 30.00, 180.00), ("gpt-5.5", 5.00, 0.50, 30.00),
    ("gpt-5.4-pro", 30.00, 30.00, 180.00), ("gpt-5.4-mini", 0.75, 0.075, 4.50),
    ("gpt-5.4-nano", 0.20, 0.02, 1.25), ("gpt-5.4", 2.50, 0.25, 15.00),
    ("gpt-5.3-codex", 1.75, 0.175, 14.00), ("gpt-5.2-pro", 21.00, 21.00, 168.00),
    ("gpt-5.2", 1.75, 0.175, 14.00), ("gpt-5.1", 1.25, 0.125, 10.00),
    ("gpt-5-pro", 15.00, 15.00, 120.00), ("gpt-5-mini", 0.25, 0.025, 2.00),
    ("gpt-5-nano", 0.05, 0.005, 0.40), ("gpt-5", 1.25, 0.125, 10.00),
    ("gpt-4.1-mini", 0.40, 0.10, 1.60), ("gpt-4.1", 2.00, 0.50, 8.00),
    ("gpt-4o-mini", 0.15, 0.075, 0.60), ("gpt-4o", 2.50, 1.25, 10.00),
    # Anthropic (first-party API rates)
    # A newer version is listed under its own, longer prefix, so it is never billed as the older one.
    ("claude-fable-5-2", 8.00, 0.20, 40.00), ("claude-mythos-5-2", 8.00, 0.20, 40.00),
    ("claude-fable-5-1", 10.00, 0.25, 50.00), ("claude-mythos-5-1", 10.00, 0.25, 50.00),
    ("claude-fable-5", 10.00, 1.00, 50.00), ("claude-mythos-5", 10.00, 1.00, 50.00),
    ("claude-opus-5-5", 4.00, 0.20, 20.00),
    ("claude-opus-5", 5.00, 0.50, 25.00), ("claude-opus-4-8", 5.00, 0.50, 25.00),
    ("claude-opus-4-7", 5.00, 0.50, 25.00), ("claude-opus-4-6", 5.00, 0.50, 25.00),
    ("claude-sonnet-5-5", 2.00, 0.10, 10.00),
    ("claude-sonnet-5", 2.00, 0.20, 10.00), ("claude-sonnet-4-6", 3.00, 0.30, 15.00),
    ("claude-haiku-5-5", 0.10, 0.01, 0.50), ("claude-haiku-4-5", 1.00, 0.10, 5.00),
]
# (price row, prompt tokens above which one call is billed at the rates that follow). The first field
# is a ``PRICES`` prefix, matched exactly: ``gpt-5.4`` has a step and ``gpt-5.4-mini`` has none.
LONG_PROMPT = [
    ("claude-haiku-5-5", 100_000, 0.50, 0.05, 2.50),
]
# OpenAI: a call with more than 272,000 input tokens is billed at 2x input (cached input too) and
# 1.5x output. Models with a 272,000-token input limit cannot reach the step and are not listed.
OPENAI_LONG_PROMPT = 272_000
_OPENAI_LONG_ROWS = (
    "gpt-6.2-astra", "gpt-6.2-sol", "gpt-6.1-sol", "gpt-6.1-terra", "gpt-6-astra", "gpt-6-sol", "gpt-6-luna",
    "gpt-5.6-sol", "gpt-5.6-terra", "gpt-5.6-luna", "gpt-5.5-pro", "gpt-5.5", "gpt-5.4-pro", "gpt-5.4",
)
LONG_PROMPT += [(prefix, OPENAI_LONG_PROMPT, inp * 2, cached * 2, out * 1.5)
                for prefix, inp, cached, out in PRICES if prefix in _OPENAI_LONG_ROWS]
_FREE_PROVIDERS = ("ollama",)


def _price_row(model: str) -> Optional[Tuple[str, float, float, float]]:
    """The ``PRICES`` row for ``model``: the longest prefix of its bare name that ends at a name
    boundary, so a dated snapshot (``gpt-5-2025-08-07``) takes its model's row and a version with no
    row of its own (``gpt-5.9``) takes none."""
    _provider, name = split_model_id(model)
    name = (name or model or "").lower()
    best = None
    for row in PRICES:
        prefix = row[0]
        if not name.startswith(prefix) or name[len(prefix):len(prefix) + 1] not in ("", "-", ":", "@"):
            continue
        if best is None or len(prefix) > len(best[0]):
            best = row
    return best


def price_for(model: str) -> Optional[Tuple[float, float, float]]:
    """``(input, cached_input, output)`` per million tokens, or ``None`` when unknown."""
    provider, _name = split_model_id(model)
    if provider in _FREE_PROVIDERS:
        return (0.0, 0.0, 0.0)
    row = _price_row(model)
    return (row[1], row[2], row[3]) if row else None


def cost(model: str, prompt: int, completion: int, cached: int = 0) -> Optional[float]:
    """USD for one or more calls; ``cached`` is the part of ``prompt`` served from cache."""
    p = price_for(model)
    if p is None:
        return None
    inp, cached_price, out = p
    cached = max(0, min(int(cached or 0), int(prompt or 0)))
    fresh = int(prompt or 0) - cached
    return (fresh * inp + cached * cached_price + int(completion or 0) * out) / 1_000_000


def _long_prompt_row(model: str) -> Optional[Tuple[str, int, float, float, float]]:
    row = _price_row(model)
    if row is None:
        return None
    for long_row in LONG_PROMPT:
        if long_row[0] == row[0]:
            return long_row
    return None


def _long_prompt_price(model: str, prompt: int) -> Optional[Tuple[float, float, float]]:
    row = _long_prompt_row(model)
    if row is not None and int(prompt or 0) > row[1]:
        return (row[2], row[3], row[4])
    return None


def long_prompt_limit(model: str) -> Optional[int]:
    """The prompt size above which ``model`` is billed at a higher rate, or ``None`` when it has no
    such step. Compaction stays under it (see :mod:`scootcli.contextwindow`)."""
    row = _long_prompt_row(model)
    return int(row[1]) if row is not None else None


def call_cost(model: str, prompt: int, completion: int, cached: int = 0) -> Optional[float]:
    """USD for one call, at the long-prompt rates when that call's prompt is over the model's limit."""
    p = _long_prompt_price(model, prompt)
    if p is None:
        return cost(model, prompt, completion, cached)
    inp, cached_price, out = p
    cached = max(0, min(int(cached or 0), int(prompt or 0)))
    return ((int(prompt or 0) - cached) * inp + cached * cached_price + int(completion or 0) * out) / 1_000_000


def surcharge(model: str, prompt: int, completion: int, cached: int = 0) -> float:
    """What one call costs above the base rates (zero unless it crossed a long-prompt limit).

    Usage is kept as per-model totals, and a tier depends on each call's own prompt size, so the
    accounting adds this per call next to the totals (see :func:`usage_cost`)."""
    base = cost(model, prompt, completion, cached)
    full = call_cost(model, prompt, completion, cached)
    return 0.0 if base is None or full is None else max(0.0, full - base)


def usage_cost(model: str, usage: dict) -> Optional[float]:
    """USD for a per-model usage slot (``prompt``/``completion``/``cached`` totals plus ``surcharge``)."""
    base = cost(model, usage.get("prompt", 0), usage.get("completion", 0), usage.get("cached", 0))
    return None if base is None else base + float(usage.get("surcharge", 0) or 0)


def cached_tokens(usage: dict) -> int:
    """Cached-input tokens from a normalized usage dict, whichever vendor shape it came in."""
    if not isinstance(usage, dict):
        return 0
    n = usage.get("cache_read_input_tokens")
    if n is None:
        details = usage.get("input_tokens_details") or usage.get("prompt_tokens_details") or {}
        n = details.get("cached_tokens") if isinstance(details, dict) else 0
    return int(n or 0)


def fmt(usd: Optional[float]) -> str:
    if usd is None:
        return "?"
    if usd == 0:
        return "$0"
    return f"${usd:.4f}" if usd < 0.01 else f"${usd:.2f}"
