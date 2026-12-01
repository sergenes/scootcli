"""0.18.0: the compaction threshold follows the active model's context window.

Network-free: providers are given a recording transport with canned replies.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from scootcli import contextwindow as cw
from scootcli.config import Config
from scootcli.errors import ConfigError
from scootcli.providers import ChatResult, registry


class _Transport:
    """Answers by URL suffix; records every request."""

    def __init__(self, replies):
        self.replies, self.calls = replies, []

    def request(self, method, url, auth_token, auth_scheme="Bearer", body=None, extra_headers=None, cancel_event=None):
        self.calls.append((method, url, body))
        for suffix, (status, payload) in self.replies.items():
            if url.endswith(suffix):
                return status, json.dumps(payload)
        return 404, json.dumps({"error": {"message": "not found"}})


def _isolate(monkeypatch, tmp_path):
    monkeypatch.setenv("SCOOT_CONFIG_DIR", str(tmp_path / "cfg"))
    for key in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "SCOOT_COMPACT_AT", "SCOOT_PROVIDER"):
        monkeypatch.delenv(key, raising=False)


def _session(provider, model, compact_at=0, **extra):
    cfg = Config().override(compact_at=compact_at) if compact_at else Config()
    return SimpleNamespace(provider=provider, active_model=model, config=cfg, last_usage={}, messages=[], **extra)


# ── choosing a threshold ────────────────────────────────────────────────────────
def test_threshold_is_a_share_of_the_budget_under_a_ceiling():
    assert cw.choose(168_000).tokens == 134_400                 # 80% of a 200K model's input budget
    assert cw.choose(12_288).tokens == 9_830                    # a local model compacts early enough
    big = cw.choose(968_000)
    assert big.tokens == 200_000 and "ceiling" in big.reason    # a 1M window is not carried by default
    assert cw.choose(272_000).tokens == 200_000


def test_unknown_window_keeps_the_old_default():
    found = cw.choose(None)
    assert found.tokens == 100_000 and "not known" in found.reason


def test_price_step_holds_the_default_under_it():
    found = cw.choose(968_000, price_step=100_000)
    assert found.tokens == 100_000 and "costs more" in found.reason
    assert cw.choose(12_288, price_step=100_000).tokens == 9_830   # a smaller window still wins


def test_explicit_setting_wins_but_cannot_overflow_the_model():
    assert cw.choose(968_000, explicit=500_000).tokens == 500_000           # past the ceiling, on request
    assert cw.choose(968_000, explicit=500_000, price_step=100_000).tokens == 500_000
    assert cw.choose(None, explicit=50).tokens == 50
    fitted = cw.choose(12_288, explicit=100_000)
    assert fitted.tokens == int(12_288 * 0.95) and "more than this model" in fitted.reason


def test_setting_parses_auto_and_rejects_nonsense(monkeypatch):
    for raw, want in ((None, 0), ("", 0), ("0", 0), ("auto", 0), ("150000", 150_000)):
        if raw is None:
            monkeypatch.delenv("SCOOT_COMPACT_AT", raising=False)
        else:
            monkeypatch.setenv("SCOOT_COMPACT_AT", raw)
        assert Config.load().compact_at == want
    for bad in ("lots", "999"):
        monkeypatch.setenv("SCOOT_COMPACT_AT", bad)
        with pytest.raises(ConfigError):
            Config.load()


def test_max_steps_default_is_one_hundred(monkeypatch):
    monkeypatch.delenv("SCOOT_MAX_STEPS", raising=False)
    assert Config.load().max_steps == 100


# ── where the budget comes from ─────────────────────────────────────────────────
def test_table_covers_providers_that_report_no_window():
    assert cw.table_budget("openai", "gpt-5.3-codex") == 272_000
    assert cw.table_budget("openai", "gpt-4o-mini") == 111_000
    assert cw.table_budget("anthropic", "claude-haiku-4-5") == 168_000
    assert cw.table_budget("openai", "some-future-model") is None
    assert cw.table_budget("ollama", "gpt-5") is None             # rows are per provider


def test_records_state_a_window_under_several_names():
    assert cw.budget_from_record({"max_input_tokens": 300_000}) == 300_000
    assert cw.budget_from_record({"context_window": 131_072}) == 131_072 - 32_000
    assert cw.budget_from_record({"context_length": 8_192}) == 8_192 - 2_048   # a quarter of a small window
    assert cw.budget_from_record({"id": "x"}) is None and cw.budget_from_record(None) is None
    assert cw.budget_from_record({"context_window": True}) is None


def test_anthropic_asks_for_the_model_record_once(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-000000000000")
    t = _Transport({"/models/claude-haiku-4-5": (200, {"id": "claude-haiku-4-5", "max_input_tokens": 200_000}),
                    "/models/claude-opus-5-5": (200, {"id": "claude-opus-5-5", "max_input_tokens": 1_000_000})})
    p = registry.make_provider("anthropic", Config(), transport=t)
    assert p.input_budget("anthropic/claude-haiku-4-5") == 168_000        # the reply's 32,000 taken off
    assert p.input_budget("claude-haiku-4-5") == 168_000
    assert len(t.calls) == 1                                               # remembered
    assert p.input_budget("claude-opus-5-5", lookup=False) == 968_000      # the table, no request
    assert len(t.calls) == 1
    assert p.input_budget("claude-opus-5-5") == 968_000 and len(t.calls) == 2


def test_anthropic_falls_back_to_the_table_when_the_request_fails(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-000000000000")
    t = _Transport({})
    p = registry.make_provider("anthropic", Config(), transport=t)
    assert p.input_budget("claude-haiku-4-5") == 168_000
    assert p.input_budget("claude-brand-new") is None
    p.input_budget("claude-haiku-4-5")
    assert len(t.calls) == 2                                               # a failure is not asked again


def test_a_model_listing_fills_in_budgets(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    monkeypatch.setenv("GROQ_API_KEY", "gsk-test-000000000000")
    t = _Transport({"/models": (200, {"data": [{"id": "llama-3.3-70b-versatile", "context_window": 131_072}]})})
    p = registry.make_provider("groq", Config(), transport=t)
    assert p.input_budget("llama-3.3-70b-versatile") is None
    p.list_models()
    assert p.input_budget("llama-3.3-70b-versatile") == 131_072 - 32_000


def test_ollama_uses_the_window_the_loaded_model_runs_with(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    loaded = {"models": [{"name": "llama3.2:latest", "model": "llama3.2:latest", "context_length": 16_384}]}
    t = _Transport({"/api/ps": (200, {"models": []}), "/api/show": (200, {"parameters": 'stop "<|eot_id|>"'})})
    p = registry.make_provider("ollama", Config(), transport=t)
    assert p.input_budget("ollama/llama3.2") is None              # not loaded, and the model sets no num_ctx
    assert [url.split("11434")[1] for _m, url, _b in t.calls] == ["/api/ps", "/api/show"]   # the native API, not /v1
    t.replies["/api/ps"] = (200, loaded)
    assert p.input_budget("ollama/llama3.2") == 16_384 - 4_096    # asked again once it is loaded
    calls = len(t.calls)
    assert p.input_budget("ollama/llama3.2") == 12_288 and len(t.calls) == calls   # then remembered


def test_ollama_reads_num_ctx_from_the_model_before_it_is_loaded(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    t = _Transport({"/api/ps": (200, {"models": []}),
                    "/api/show": (200, {"parameters": 'num_ctx                        32768\nstop "x"'})})
    p = registry.make_provider("ollama", Config(), transport=t)
    assert p.input_budget("qwen3") == 32_768 - 4_096


def test_ollama_ps_matches_tags():
    payload = {"models": [{"name": "qwen3:8b", "context_length": 8_192}, {"name": "llama3.2:latest", "context_length": 4_096}]}
    assert cw.split_ollama_models(payload, "qwen3:8b") == 8_192
    assert cw.split_ollama_models(payload, "llama3.2") == 4_096
    assert cw.split_ollama_models(payload, "qwen3") is None       # a different tag is a different model
    assert cw.split_ollama_models(None, "x") is None


# ── the session's threshold ─────────────────────────────────────────────────────
class _Fixed:
    def __init__(self, budgets):
        self.budgets, self.lookups = budgets, []

    def input_budget(self, model, lookup=True, cancel_event=None):
        self.lookups.append(lookup)
        return self.budgets.get(model)


def test_session_threshold_follows_the_active_model():
    provider = _Fixed({"anthropic/claude-haiku-4-5": 168_000, "ollama/llama3.2": 12_288,
                       "anthropic/claude-haiku-5-5": 968_000, "anthropic/claude-opus-5-5": 968_000})
    session = _session(provider, "anthropic/claude-haiku-4-5")
    assert cw.compact_at(session) == 134_400
    session.active_model = "ollama/llama3.2"                       # /model, or auto routing
    assert cw.compact_at(session) == 9_830
    session.active_model = "anthropic/claude-opus-5-5"
    assert cw.compact_at(session) == 200_000
    session.active_model = "anthropic/claude-haiku-5-5"            # stays under its price step
    assert cw.compact_at(session) == 100_000
    session.active_model = "openai/who-knows"
    assert cw.compact_at(session) == 100_000
    assert cw.compact_at(_session(provider, "ollama/llama3.2", compact_at=50_000)) == int(12_288 * 0.95)
    assert cw.compact_at(_session(provider, "anthropic/claude-haiku-5-5", compact_at=400_000)) == 400_000


def test_a_provider_without_the_method_or_one_that_fails_is_unknown():
    assert cw.compact_at(_session(object(), "m")) == 100_000

    class _Broken:
        def input_budget(self, model, lookup=True, cancel_event=None):
            raise OSError("down")

    assert cw.compact_at(_session(_Broken(), "m")) == 100_000


def test_the_bar_never_makes_a_request_for_the_threshold(tmp_path):
    from scootcli.panel import build_status_text

    provider = _Fixed({"ollama/llama3.2": 12_288})
    session = _session(provider, "ollama/llama3.2", id="20261201-000000-ab12",
                       approval_mode="always", total_prompt=0, total_completion=0, worktree=None,
                       resolved_model=lambda: "ollama/llama3.2")
    session.model = "ollama/llama3.2"
    session.config = Config().override(root=str(tmp_path), logo=False)
    session.last_usage = {"prompt_tokens": 4_915}
    text = build_status_text(session)
    assert "ctx 4.9k (50%)" in text                                # half of 9,830, not 5% of 100,000
    assert provider.lookups == [False]


def test_a_small_window_compacts_before_it_overflows(tmp_path):
    """The case that was broken: a 16K local model never reached the fixed 100,000 threshold."""
    from scootcli.agent import Agent, HeadlessUI
    from scootcli.repl import ReplSession

    class _Client:
        def __init__(self):
            self.replies = [ChatResult(content="SUMMARY", model="m", usage={"prompt_tokens": 9, "completion_tokens": 3}),
                            ChatResult(content="ok\nDONE", model="m", usage={"prompt_tokens": 5, "completion_tokens": 2})]
            self.sent = []

        def chat(self, messages, **kwargs):
            self.sent.append(messages)
            return self.replies.pop(0)

        def input_budget(self, model, lookup=True, cancel_event=None):
            return 12_288

    cfg = Config().override(root=str(tmp_path), workspace_context=False, stream=False)
    client = _Client()
    agent = Agent(cfg, client)
    session = ReplSession(cfg, None)
    session.provider = agent.provider
    session.messages = [{"role": "user", "content": "x" * 60_000}, {"role": "assistant", "content": "y" * 60_000},
                        {"role": "user", "content": "now this"}]          # ~30,000 tokens: over 9,830, under 100,000
    outcome = agent.run_turn(session, HeadlessUI())
    assert outcome.status == "done"
    assert session.messages[0]["content"].startswith("Summary of earlier conversation")
    summary_request = client.sent[0][1]["content"]
    assert len(summary_request) <= 9_830 * 3                              # the summary call fits the window too


def test_status_says_where_the_threshold_comes_from(tmp_path, monkeypatch, capsys):
    from scootcli import commands
    from scootcli.repl import ReplSession

    _isolate(monkeypatch, tmp_path)
    cfg = Config.load().override(root=str(tmp_path))
    session = ReplSession(cfg, _Fixed({}))
    session.provider.default_name = "openai"
    session.provider.spec = SimpleNamespace(key_required=False, name="openai", key_env=())
    session.active_model = "openai/gpt-5.3-codex"
    session.provider.budgets["openai/gpt-5.3-codex"] = 272_000
    commands.load_builtins()
    commands.get("status").handler(session, "")
    out = capsys.readouterr().out
    assert "200,000 tokens" in out and "ceiling" in out
