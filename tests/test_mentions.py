"""@path file references: what is attached, what is refused, and how completion helps type them."""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

from scootcli import mentions
from scootcli.lineeditor import EditorState, complete


@pytest.fixture
def ws(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("print('hi')\n")
    (tmp_path / "src" / "util.py").write_text("X = 1\n")
    (tmp_path / "PLAN.md").write_text("# plan\n")
    (tmp_path / ".env").write_text("OPENAI_API_KEY=sk-secret\n")
    (tmp_path / "server.pem").write_text("-----BEGIN-----\n")
    (tmp_path / "blob.bin").write_bytes(b"\x00\x01\x02" * 10)
    (tmp_path / "shot.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "x.js").write_text("x")
    (tmp_path / "big.txt").write_text("a" * (mentions.MAX_FILE_BYTES + 50))
    return tmp_path


def _attached(exp):
    return {a.rel: a for a in exp.items}


def test_finds_references_but_not_emails_or_decorators_in_words():
    assert mentions.find("look at @src/app.py and (@PLAN.md), mail me@example.com") == ["src/app.py", "PLAN.md"]
    assert mentions.find("@a @a") == ["a"]


def test_attaches_workspace_files_after_the_typed_text(ws):
    exp = mentions.expand("explain @src/app.py, then @PLAN.md.", ws)
    assert exp.text.startswith("explain @src/app.py, then @PLAN.md.")
    assert '<file path="src/app.py">\nprint(\'hi\')\n\n</file>' in exp.text
    assert '<file path="PLAN.md">' in exp.text  # the sentence's full stop is not part of the path
    assert mentions.typed_part(exp.text) == "explain @src/app.py, then @PLAN.md."
    assert exp.report == "attached src/app.py (12 B), PLAN.md (7 B)"


def test_plain_text_mentions_stay_plain(ws):
    exp = mentions.expand("thanks @alice, see @nowhere/file.py and @/etc/passwd and @../outside", ws)
    assert exp.items == [] and exp.report == "" and mentions.MARK not in exp.text


def test_secrets_binaries_and_noise_are_never_attached(ws):
    exp = mentions.expand("@.env @server.pem @blob.bin @node_modules/x.js", ws)
    found = _attached(exp)
    assert found[".env"].note == "may hold credentials" and found["server.pem"].note == "may hold credentials"
    assert found["blob.bin"].note == "binary"
    assert found["node_modules/x.js"].note == "excluded by the path policy"
    assert "sk-secret" not in exp.text and mentions.MARK not in exp.text
    assert exp.report.startswith("not attached: .env (may hold credentials)")


def test_a_symlink_never_leads_outside(ws, tmp_path_factory):
    outside = tmp_path_factory.mktemp("outside")
    (outside / "secret.txt").write_text("private")
    os.symlink(outside, ws / "link")
    os.symlink(outside / "secret.txt", ws / "note.txt")
    exp = mentions.expand("@link/secret.txt @note.txt", ws)
    assert "private" not in exp.text
    assert {a.note for a in exp.items} == {"a symlink"}


def test_a_directory_attaches_its_listing(ws):
    exp = mentions.expand("what is in @src/ and @.", ws)
    found = _attached(exp)
    assert found["src/"].kind == "dir" and '<directory path="src/">\napp.py\nutil.py\n</directory>' in exp.text
    assert "./" not in found  # @. is not a reference to the whole workspace


def test_case_is_matched_when_only_one_entry_fits(ws):
    exp = mentions.expand("read @plan.md and @SRC/App.py", ws)
    assert set(_attached(exp)) == {"PLAN.md", "src/app.py"}


def test_images_are_left_to_the_image_pipeline(ws):
    exp = mentions.expand("what is in @shot.png?", ws)
    assert exp.text == "what is in shot.png?" and _attached(exp)["shot.png"].kind == "image"


def test_large_files_are_cut_and_the_prompt_has_a_ceiling(ws, monkeypatch):
    exp = mentions.expand("@big.txt", ws)
    big = _attached(exp)["big.txt"]
    assert big.truncated and big.size == mentions.MAX_FILE_BYTES and "read_file big.txt for the rest" in exp.text
    monkeypatch.setattr(mentions, "MAX_PROMPT_BYTES", 10)
    found = _attached(mentions.expand("@PLAN.md @src/app.py @src/util.py", ws))
    assert (found["PLAN.md"].size, found["PLAN.md"].truncated) == (7, False)
    assert (found["src/app.py"].size, found["src/app.py"].truncated) == (3, True)   # what was left
    assert found["src/util.py"].note == "over the prompt's attachment limit"


def test_attach_uses_the_session_config_and_never_raises(ws):
    cfg = SimpleNamespace(root=ws, hidden_files=True)
    assert "print('hi')" in mentions.attach("@src/app.py", cfg).text
    assert mentions.attach("@x", SimpleNamespace(root=None)).text == "@x"


# ── completion ─────────────────────────────────────────────────────────────────
def _entries(tree):
    return lambda directory: tree.get(directory.lower().rstrip("/"), [])


_TREE = {"": [("src", True), ("PLAN.md", False), ("plugins", True), (".github", True)],
         "src": [("app.py", False), ("api.py", False)]}


def _tab(text, state=None, real_dir=None):
    state = state or EditorState(buffer=text, cursor=len(text))
    return complete(state, (), _entries(_TREE), real_dir)


def test_at_completes_a_path_and_keeps_the_at():
    state, listing = _tab("look at @sr")
    assert state.buffer == "look at @src/" and listing == ()
    state, _ = _tab("@src/app")
    assert state.buffer == "@src/app.py "


def test_bare_at_lists_the_workspace_at_once():
    state, listing = _tab("see @")
    assert listing == ("PLAN.md", "plugins/", "src/") and state.buffer == "see @"


def test_at_does_not_complete_outside_the_workspace():
    assert _tab("@/etc/pa")[0].buffer == "@/etc/pa"
    assert _tab("@~/do")[0].buffer == "@~/do"


def test_exact_case_wins_and_case_is_ignored_only_when_nothing_matches():
    assert _tab("pl")[0].buffer == "plugins/"          # exact case first
    assert _tab("PL")[0].buffer == "PLAN.md "          # exact case
    assert _tab("Pla")[0].buffer == "PLAN.md "         # only "PLAN.md" fits ignoring case
    state, _ = _tab("p")                               # "plugins": the only exact-case match
    assert state.buffer == "plugins/"


def test_ignoring_case_with_several_matches_never_guesses_the_case():
    tree = {"": [("Readme.md", False), ("README.txt", False)]}
    state = EditorState(buffer="read", cursor=4)
    state, listing = complete(state, (), _entries(tree))
    assert state.buffer == "read" and listing == ()
    state, listing = complete(state, (), _entries(tree))
    assert listing == ("README.txt", "Readme.md")


def test_the_directory_is_rewritten_to_its_spelling_on_disk(tmp_path):
    from scootcli.repl import real_dir

    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("")
    assert real_dir(tmp_path, "SRC/") == "src/" and real_dir(tmp_path, "nope/") == "nope/"
    assert real_dir(tmp_path, "/abs/") == "/abs/"
    state, _ = _tab("@SRC/ap", real_dir=lambda d: real_dir(tmp_path, d))
    assert state.buffer == "@src/ap"  # src/ has app.py and api.py: extended to what they share


def test_one_shot_sends_the_attachments(ws, monkeypatch, capsys):
    from scootcli import cli
    from scootcli.providers import ChatResult, registry

    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-000000000000")
    seen = []

    class _P:
        def chat(self, messages, **k):
            seen.append([dict(m) for m in messages])
            return ChatResult(content="done", model="openai/gpt-6.2-sol", usage={})

        def list_models(self, cancel_event=None):
            return []

    monkeypatch.setattr(registry, "make_provider", lambda name, config, transport=None: _P())
    rc = cli.main(["--root", str(ws), "--no-workspace", "--json", "--model", "openai/gpt-6.2-sol",
                   "explain @src/app.py"])
    assert rc == 0
    user = [m for m in seen[0] if m["role"] == "user"][-1]["content"]
    assert user.startswith("explain @src/app.py" + mentions.MARK) and "print('hi')" in user
    assert '"status": "done"' in capsys.readouterr().out  # --json output stays clean
