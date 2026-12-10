"""The OpenAI lineup after the gpt-5.3-codex deprecation notice: default, prices, windows, tiers."""

from __future__ import annotations

import pytest

from scootcli import contextwindow as cw
from scootcli import pricing
from scootcli.config import Config
from scootcli.models import resolve_auto, resolve_vision
from scootcli.providers import registry
from scootcli.providers.openai_responses import is_reasoning_model

_LIVE = ["openai/gpt-6.2-astra", "openai/gpt-6.2-sol", "openai/gpt-6.1-terra", "openai/gpt-6-luna",
         "openai/gpt-5.5", "openai/gpt-5.4-mini", "openai/gpt-5.3-codex"]


def test_default_openai_model_is_the_named_successor(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-000000000000")
    assert registry.fallback_model(Config()) == "openai/gpt-6.2-sol"
    assert Config().resolve_model() == "openai/gpt-6.2-sol"
    # Still listed, so a key that only has the older model keeps working until it shuts down.
    assert "gpt-5.3-codex" in registry.get("openai").preferred_models


@pytest.mark.parametrize("model", ["gpt-6.2-sol", "gpt-6.2-astra", "gpt-6-luna", "gpt-7", "gpt-5.3-codex", "o3"])
def test_gpt_six_takes_the_reasoning_parameter(model):
    assert is_reasoning_model(model)


@pytest.mark.parametrize("model", ["gpt-4.1", "gpt-4o", "llama3.2", "qwen3"])
def test_older_and_local_models_do_not(model):
    assert not is_reasoning_model(model)


def test_effort_reaches_the_new_default(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-000000000000")
    assert registry.effective_effort(Config().override(effort="high"), "openai/gpt-6.2-sol") == "high"


@pytest.mark.parametrize("model, expected", [
    ("openai/gpt-6.2-astra", (8.00, 0.40, 40.00)),
    ("openai/gpt-6.2-sol", (2.00, 0.10, 10.00)),
    ("openai/gpt-6.1-sol", (2.00, 0.10, 10.00)),
    ("openai/gpt-6.1-terra", (1.00, 0.05, 5.00)),
    ("openai/gpt-6-astra", (10.00, 1.00, 50.00)),
    ("openai/gpt-6-sol", (2.00, 0.20, 10.00)),
    ("openai/gpt-6-luna", (0.10, 0.01, 0.50)),
    ("openai/gpt-5.6-sol", (5.00, 0.50, 30.00)),
    ("openai/gpt-5.6-terra", (2.00, 0.20, 12.00)),
    ("openai/gpt-5.6-luna", (0.20, 0.02, 1.20)),
    ("openai/gpt-5.3-codex", (1.75, 0.175, 14.00)),
])
def test_openai_list_prices(model, expected):
    assert pricing.price_for(model) == expected


def test_a_model_with_no_published_page_has_no_price():
    assert pricing.price_for("openai/gpt-5.6-astra") is None
    # A version with no row of its own is never billed as an older one.
    assert pricing.price_for("openai/gpt-6.3-sol") is None
    assert pricing.price_for("openai/gpt-5.9") is None
    assert pricing.price_for("openai/gpt-5-2025-08-07") == (1.25, 0.125, 10.00)   # a snapshot is the same model


def test_long_context_step_at_272k():
    model = "openai/gpt-6.2-sol"
    assert pricing.long_prompt_limit(model) == 272_000
    assert abs(pricing.call_cost(model, 272_000, 0) - 0.544) < 1e-9          # at the limit: short rates
    assert abs(pricing.call_cost(model, 300_000, 100_000) - (1.2 + 1.5)) < 1e-9   # 2x input, 1.5x output
    assert abs(pricing.call_cost("openai/gpt-5.5", 1_000_000, 1_000_000) - 55.0) < 1e-9
    assert abs(pricing.call_cost("openai/gpt-5.4-pro", 1_000_000, 0) - 60.0) < 1e-9
    assert pricing.long_prompt_limit("openai/gpt-5.3-codex") is None
    assert pricing.long_prompt_limit("openai/gpt-5.4-mini") is None          # not the gpt-5.4 row


@pytest.mark.parametrize("model, budget", [
    ("gpt-6.2-sol", 922_000), ("gpt-6.2-astra", 922_000), ("gpt-6-luna", 922_000),
    ("gpt-5.6-sol", 922_000), ("gpt-5.5", 922_000), ("gpt-5.4", 922_000),
    ("gpt-5.4-mini", 272_000), ("gpt-5.4-nano", 272_000), ("gpt-5.3-codex", 272_000), ("gpt-5.2", 272_000),
])
def test_input_budgets(model, budget):
    assert cw.table_budget("openai", model) == budget


def test_default_compaction_stays_under_the_price_step():
    choice = cw.choose(922_000, 0, price_step=pricing.long_prompt_limit("openai/gpt-6.2-sol"))
    assert choice.tokens == cw.CEILING < 272_000


def test_auto_tiers_know_the_new_names():
    assert resolve_auto("refactor the parser and add tests", _LIVE) == "openai/gpt-6.2-sol"
    assert resolve_auto("what is a closure?", _LIVE) == "openai/gpt-6-luna"
    # The strong tier never lands on the small model, even when it is the only gpt-6 on offer.
    assert resolve_auto("refactor the parser", ["openai/gpt-6-luna", "openai/gpt-5.5"]) == "openai/gpt-5.5"
    assert resolve_vision(_LIVE) == "openai/gpt-6.2-sol"
    assert resolve_vision(["openai/gpt-6-luna", "ollama/llama3.2"]) == "openai/gpt-6-luna"


def test_a_specialised_variant_is_not_chosen_over_the_plain_model():
    live = ["openai/gpt-6.2-sol-healthcare", "openai/gpt-6.2-sol", "openai/gpt-6-luna-healthcare", "openai/gpt-6-luna"]
    assert resolve_auto("refactor the parser", live) == "openai/gpt-6.2-sol"
    assert resolve_auto("what is a closure?", live) == "openai/gpt-6-luna"
    assert resolve_vision(live) == "openai/gpt-6.2-sol"
