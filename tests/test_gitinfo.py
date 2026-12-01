"""0.18.0: the Git branch in the bar and the banner, the idle refresh, /effort, and the bar's width.

Network-free. Git is not run: the branch is read from ``.git`` files these tests write by hand.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from scootcli import gitinfo
from scootcli.config import Config
from scootcli.panel import SEPARATOR, build_status_text, status_segments

SHA = "0986640aa1b2c3d4e5f60718293a4b5c6d7e8f90"


def _repo(root: Path, head: str = "ref: refs/heads/main\n") -> Path:
    (root / ".git").mkdir(parents=True)
    (root / ".git" / "HEAD").write_text(head)
    return root


# ── reading .git ────────────────────────────────────────────────────────────────
def test_branch_from_head_and_from_a_subdirectory(tmp_path):
    root = _repo(tmp_path / "repo")
    (root / "src" / "pkg").mkdir(parents=True)
    assert gitinfo.branch(root) == "main"
    assert gitinfo.branch(root / "src" / "pkg") == "main"       # .git is found walking up
    assert gitinfo.label(root) == " (main)"


def test_branch_with_slashes_and_a_checkout_made_elsewhere(tmp_path):
    root = _repo(tmp_path / "repo", "ref: refs/heads/feature/login-form\n")
    assert gitinfo.branch(root) == "feature/login-form"
    (root / ".git" / "HEAD").write_text("ref: refs/heads/dev\n")    # `git checkout dev` in another shell
    assert gitinfo.branch(root) == "dev"                           # nothing is cached


def test_detached_head_shows_a_short_sha(tmp_path):
    root = _repo(tmp_path / "repo", SHA + "\n")
    assert gitinfo.branch(root) == "@0986640"


def test_outside_git_and_broken_git_give_nothing(tmp_path):
    assert gitinfo.branch(tmp_path) == "" and gitinfo.label(tmp_path) == ""
    root = _repo(tmp_path / "odd", "garbage\n")
    assert gitinfo.branch(root) == ""
    stub = _repo(tmp_path / "reftable", "ref: refs/heads/.invalid\n")
    assert gitinfo.branch(stub) == ""
    (tmp_path / "file-git").mkdir()
    (tmp_path / "file-git" / ".git").write_text("not a gitdir line\n")
    assert gitinfo.branch(tmp_path / "file-git") == ""


def test_linked_worktree_follows_the_gitdir_file(tmp_path):
    main = _repo(tmp_path / "repo")
    real = main / ".git" / "worktrees" / "wt"
    real.mkdir(parents=True)
    (real / "HEAD").write_text("ref: refs/heads/scoot/work-1\n")
    wt = tmp_path / "wt"
    wt.mkdir()
    (wt / ".git").write_text(f"gitdir: {real}\n")
    assert gitinfo.branch(wt) == "scoot/work-1"
    rel = tmp_path / "repo" / "nested"
    rel.mkdir()
    (rel / ".git").write_text("gitdir: ../.git/worktrees/wt\n")     # a relative gitdir
    assert gitinfo.branch(rel) == "scoot/work-1"


def test_long_names_are_cut_in_the_middle():
    name = "feature/a-very-long-branch-name-that-goes-on"
    cut = gitinfo.middle(name, 24)
    assert len(cut) == 24 and cut.startswith("feature/a-ve") and cut.endswith("goes-on") and "…" in cut
    assert gitinfo.middle("main", 24) == "main"
    assert gitinfo.middle("abcdef", 2) == "ab"


# ── the bar ─────────────────────────────────────────────────────────────────────
class _Session:
    def __init__(self, root, active="openai/gpt-5.3-codex", effort="medium", **extra):
        self.config = Config().override(root=str(root), effort=effort, logo=False)
        self.id = "20261130-120000-ab12"
        self.model = active
        self.active_model = active
        self.approval_mode = "always"
        self.total_prompt = 900
        self.total_completion = 300
        self.worktree = None
        for key, value in extra.items():
            setattr(self, key, value)

    def resolved_model(self):
        return self.active_model


def test_bar_shows_the_branch_beside_the_folder(tmp_path):
    root = _repo(tmp_path / "widgets", "ref: refs/heads/dev\n")
    assert "⌂ widgets (dev)·ab12" in build_status_text(_Session(root))
    (root / ".git" / "HEAD").write_text(SHA)
    assert "⌂ widgets (@0986640)·ab12" in build_status_text(_Session(root))
    plain = tmp_path / "plain"
    plain.mkdir()
    assert "⌂ plain·ab12" in build_status_text(_Session(plain))      # omitted outside Git


def test_bar_does_not_repeat_the_branch_for_a_worktree(tmp_path):
    root = _repo(tmp_path / "widgets", "ref: refs/heads/scoot/work-1\n")
    wt = SimpleNamespace(branch="scoot/work-1")
    text = build_status_text(_Session(root, worktree=wt))
    assert text.count("scoot/work-1") == 1 and "⑂ worktree" in text


def test_bar_marks_the_effort_only_for_models_that_take_one(tmp_path):
    assert "⚙ openai/gpt-5.3-codex·m" in build_status_text(_Session(tmp_path))
    assert "⚙ openai/gpt-5.3-codex·x" in build_status_text(_Session(tmp_path, effort="xhigh"))
    assert "⚙ anthropic/claude-opus-5-5·h" in build_status_text(
        _Session(tmp_path, active="anthropic/claude-opus-5-5", effort="high"))
    # 4.6 models cap at high: the mark is what is sent, not what was asked for.
    assert "claude-sonnet-4-6·h" in build_status_text(
        _Session(tmp_path, active="anthropic/claude-sonnet-4-6", effort="xhigh"))
    for model in ("ollama/llama3.2", "anthropic/claude-haiku-4-5", "openai/gpt-4.1"):
        assert f"⚙ {model}  " in build_status_text(_Session(tmp_path, active=model)) + "  "
    assert "codex·" not in build_status_text(_Session(tmp_path, effort="off"))


def test_bar_drops_whole_segments_to_fit_and_keeps_the_essentials(tmp_path):
    root = _repo(tmp_path / "widgets", "ref: refs/heads/feature/a-very-long-branch-name-that-goes-on\n")
    session = _Session(root, messages=[{"role": "user", "content": "hi"}] * 4, turn_tool_calls=3,
                       last_error="timeout", update_available="9.9.9",
                       plan=[{"step": "a", "status": "completed"}, {"step": "b", "status": "pending"}])
    full = build_status_text(session, user="openai")
    for part in ("⏻ openai", "✉ 4", "⚒ 3", "◇ 1/2", "⚠ timeout", "⬆ 9.9.9", "Σ 1.2k tok"):
        assert part in full
    assert build_status_text(session, user="openai", width=len(full)) == full
    essentials = len("⌂ widgets·ab12") + len("⚙ openai/gpt-5.3-codex·m") + len("◈ always") \
        + len("▤ ctx 2 (0%)") + 3 * len(SEPARATOR)
    for width in range(len(full) - 1, 20, -7):
        text = build_status_text(session, user="openai", width=width)
        pieces = text.split(SEPARATOR)
        # Never half a segment: every piece is one the full bar has, or the folder with a shorter branch.
        assert all(p in full or p.startswith(("⌂ widgets", "▤ ctx", "△ ctx")) for p in pieces), (width, text)
        if width >= essentials:
            assert len(text) <= width, (width, text)
        assert "⌂ widgets" in text and "⚙ openai/gpt-5.3-codex·m" in text and "◈ always" in text
    wide = build_status_text(session, user="openai", width=150)
    assert "⬆" not in wide and "✉" not in wide and "⏻" not in wide           # the first to go
    assert "⚠ timeout" in wide and "(feature/a-ve…hat-goes-on)" in wide
    mid = build_status_text(session, user="openai", width=115)
    assert "⚠ timeout" in mid and "(featur…es-on)" in mid                    # the branch shrinks before the error goes
    assert build_status_text(session, user="openai", width=essentials).split(SEPARATOR)[0] == "⌂ widgets·ab12"


def test_status_segments_are_keyed_in_display_order(tmp_path):
    keys = [k for k, _ in status_segments(_Session(tmp_path), user="x")]
    assert keys == ["user", "folder", "model", "approval", "context", "spent"]


# ── /effort ─────────────────────────────────────────────────────────────────────
def _repl_session(tmp_path, monkeypatch, **env):
    from scootcli import commands
    from scootcli.providers import ProviderPool
    from scootcli.repl import ReplSession

    monkeypatch.setenv("SCOOT_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-not-real-000000000000")
    monkeypatch.delenv("SCOOT_EFFORT", raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    cfg = Config.load().override(root=str(tmp_path), model="openai/gpt-5.3-codex")
    session = ReplSession(cfg, ProviderPool(cfg))
    commands.load_builtins()
    return session, commands.get("effort").handler


def test_effort_command_changes_the_live_config_and_the_adapters(tmp_path, monkeypatch, capsys):
    session, effort = _repl_session(tmp_path, monkeypatch)
    adapter = session.provider.provider("openai")           # built before the change
    assert session.config.effort == "medium" and session.config.effort_source == "default"
    effort(session, "high")
    assert session.config.effort == "high" and session.config.effort_source == "saved"
    assert adapter.config.effort == "high" and session.provider.config.effort == "high"
    assert "·h" in build_status_text(session)
    out = capsys.readouterr().out
    assert "effort high" in out and "saved" in out
    assert Config.load().effort == "high" and Config.load().effort_source == "saved"   # the next launch


def test_effort_off_sends_nothing_and_is_remembered(tmp_path, monkeypatch, capsys):
    session, effort = _repl_session(tmp_path, monkeypatch)
    effort(session, "off")
    assert session.config.effort == "" and "codex·" not in build_status_text(session)
    assert Config.load().effort == ""
    effort(session, "")
    assert "effort: off" in capsys.readouterr().out


def test_effort_rejects_an_unknown_level_and_changes_nothing(tmp_path, monkeypatch, capsys):
    session, effort = _repl_session(tmp_path, monkeypatch)
    effort(session, "ludicrous")
    assert "unknown effort" in capsys.readouterr().err
    assert session.config.effort == "medium" and Config.load().effort_source == "default"


def test_an_explicit_variable_or_flag_wins_over_the_saved_effort(tmp_path, monkeypatch, capsys):
    session, effort = _repl_session(tmp_path, monkeypatch)
    effort(session, "low")
    monkeypatch.setenv("SCOOT_EFFORT", "xhigh")
    cfg = Config.load()
    assert cfg.effort == "xhigh" and cfg.effort_source == "env"
    assert cfg.override(effort="high").effort_source == "flag"
    capsys.readouterr()
    effort(session, "medium")                                  # live change still works, with a note
    assert session.config.effort == "medium"
    assert "SCOOT_EFFORT is set" in capsys.readouterr().out


def test_effort_says_when_the_model_takes_none(tmp_path, monkeypatch, capsys):
    session, effort = _repl_session(tmp_path, monkeypatch)
    session.active_model = "ollama/llama3.2"
    effort(session, "high")
    assert "takes no effort setting" in capsys.readouterr().out


def test_status_shows_effort_origin_and_branch(tmp_path, monkeypatch, capsys):
    from scootcli import commands

    session, effort = _repl_session(tmp_path, monkeypatch)
    _repo(tmp_path / "r", "ref: refs/heads/dev\n")
    session.config = session.config.override(root=str(tmp_path / "r"), effort="high", effort_source="saved")
    commands.get("status").handler(session, "")
    out = capsys.readouterr().out
    assert "saved with /effort" in out and "dev" in out


# ── the idle refresh ────────────────────────────────────────────────────────────
def test_idle_redraws_the_bar_only_when_the_check_says_it_is_stale(capsys):
    from scootcli.lineeditor import EditorState, LineEditor

    calls = []
    answers = [False, True, False]
    ed = LineEditor(enabled=False, on_idle=lambda: answers.pop(0), on_reflow=lambda: calls.append("reflow"),
                    idle_seconds=10)
    ed._render = lambda prompt, state: calls.append("render")
    state = EditorState(buffer="half typed", cursor=4)
    ed._idle("› ", state)
    assert calls == []                              # same branch: not a byte written
    ed._idle("› ", state)
    assert calls == ["reflow", "render"]            # bar redrawn, then the caret put back
    ed._idle("› ", state)
    assert calls == ["reflow", "render"]
    assert state.buffer == "half typed" and state.cursor == 4
    assert capsys.readouterr().out == ""


def test_idle_check_that_raises_is_ignored():
    from scootcli.lineeditor import EditorState, LineEditor

    def boom():
        raise OSError("gone")

    ed = LineEditor(enabled=False, on_idle=boom, on_reflow=lambda: 1 / 0, idle_seconds=10)
    ed._idle("› ", EditorState())                   # no exception


def test_read_key_returns_idle_after_a_quiet_timeout(monkeypatch):
    import os

    from scootcli import lineeditor
    from scootcli.lineeditor import LineEditor

    r, w = os.pipe()
    try:
        monkeypatch.setattr(lineeditor.sys, "stdin", SimpleNamespace(fileno=lambda: r, isatty=lambda: False))
        ed = LineEditor(enabled=False, on_idle=lambda: False, idle_seconds=0.05)
        assert ed._read_key() == lineeditor._IDLE
        os.write(w, b"x")
        assert ed._read_key() == "x"
        off = LineEditor(enabled=False, on_idle=lambda: False, idle_seconds=0)
        os.write(w, b"y")
        assert off._read_key() == "y"               # 0 turns the wake-up off: a plain blocking read
    finally:
        os.close(r)
        os.close(w)


def test_branch_refresh_setting(monkeypatch):
    monkeypatch.delenv("SCOOT_BRANCH_REFRESH", raising=False)
    assert Config.load().branch_refresh == 10
    monkeypatch.setenv("SCOOT_BRANCH_REFRESH", "0")
    assert Config.load().branch_refresh == 0


def test_repl_branch_check_reports_a_change_once(tmp_path):
    from scootcli.repl import Repl

    root = _repo(tmp_path / "r", "ref: refs/heads/main\n")
    fake = SimpleNamespace(session=SimpleNamespace(config=SimpleNamespace(root=root)), _bar_branch="main")
    assert Repl._branch_changed(fake) is False
    (root / ".git" / "HEAD").write_text("ref: refs/heads/dev\n")
    assert Repl._branch_changed(fake) is True
    assert Repl._branch_changed(fake) is False


def test_banner_names_the_branch(tmp_path):
    from scootcli.repl import Repl

    root = _repo(tmp_path / "r", "ref: refs/heads/dev\n")
    session = SimpleNamespace(config=SimpleNamespace(root=root), active_model="openai/gpt-5.3-codex",
                              provider_ready=True, resumed=False, id="x", messages=[])
    fake = SimpleNamespace(session=session, _resume_hint=lambda: "")
    assert Repl._banner_lines(fake)[0].endswith("r (dev)")
