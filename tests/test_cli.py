# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Inkwell · contributor: Korg (AI assistant)
from __future__ import annotations

import builtins
import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from inkwell import cli, storage

ROOT = Path(__file__).resolve().parent.parent


def feed(monkeypatch: pytest.MonkeyPatch, lines: list[str]) -> None:
    it: Iterator[str] = iter(lines)

    def fake_input(prompt: str = "") -> str:
        try:
            return next(it)
        except StopIteration:
            raise EOFError from None

    monkeypatch.setattr(builtins, "input", fake_input)


def test_library_and_replay(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["library"]) == 0
    assert "12 move families" in capsys.readouterr().out
    assert cli.main(["replay", str(ROOT / "parity" / "sessions" / "mirror_journal.json")]) == 0
    out = json.loads(capsys.readouterr().out)
    assert len(out["turns"]) == 12


def test_interactive_session(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
                             inkwell_home: Path, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    feed(monkeypatch, ["I think the orchard always needs more work than I plan.", "", "/save", "/help",
                       "/mode", "/mode feynman", "Pruning means cutting branches so light gets in.", "/map",
                       "/settings", "/set analytics_mode on", "/set bad", "/analytics", "/export md",
                       "/export json", "/bogus", "/new", "Fresh start here.", "/quit"])
    assert cli.main(["new"]) == 0
    out = capsys.readouterr().out
    assert "Saved (still writing)" in out and "Feynman mode." in out and "Reflection Map" in out
    assert "analytics_mode is now on" in out and "Usage: /set" in out and "This session:" in out
    assert "Unknown command" in out and "Take care." in out
    assert len(list(tmp_path.glob("inkwell-*.md"))) == 1 and len(list(tmp_path.glob("inkwell-*.json"))) == 1
    sessions = storage.list_sessions()
    assert len(sessions) == 2 and all(s["status"] == "closed" for s in sessions)


def test_resume_prompt_and_open(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    feed(monkeypatch, ["The fence by the creek.", "/set auto_save_journal on"])
    cli.main(["new"])  # EOF ends it: saved and closed
    sid = storage.list_sessions()[0]["id"]
    feed(monkeypatch, ["More about the fence.", "/quit"])
    assert cli.main(["open", sid]) == 0
    assert "Welcome back" in capsys.readouterr().out
    assert storage.list_sessions()[0]["turns"] == 2
    assert cli.main(["list"]) == 0
    assert sid in capsys.readouterr().out
    assert cli.main(["export", sid]) == 0
    assert "More about the fence." in capsys.readouterr().out
    assert cli.main(["export", sid, "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["id"] == sid


def test_quit_without_autosave_asks(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    cli.main(["settings", "auto_save_journal", "off"])
    feed(monkeypatch, ["Unsaved words here.", "/quit", "n"])
    cli.main(["new"])
    assert storage.list_sessions() == []
    feed(monkeypatch, ["Saved words here.", "/quit", "y"])
    cli.main(["new"])
    assert len(storage.list_sessions()) == 1


def test_settings_and_analytics_commands(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["settings"]) == 0
    assert "[off] cadence_sensing" in capsys.readouterr().out
    assert cli.main(["settings", "cadence_sensing", "on"]) == 0
    assert "[on ] cadence_sensing" in capsys.readouterr().out
    assert cli.main(["settings", "nope", "on"]) == 2
    assert cli.main(["analytics"]) == 0
    assert "0 session(s)" in capsys.readouterr().out
    assert cli.main(["analytics", "--csv"]) == 0
    assert capsys.readouterr().out.startswith("family,uses")


def test_cadence_latency_fallback(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    cli.main(["settings", "cadence_sensing", "on"])
    cli.main(["settings", "show_cadence_badge", "on"])
    capsys.readouterr()
    feed(monkeypatch, ["Typing through a pipe, not a terminal, so only latency is known.", "/quit"])
    cli.main(["new"])
    assert "what Inkwell noticed" in capsys.readouterr().out


def test_resume_answer_keeps_a_sentence_typed_at_the_question() -> None:
    from inkwell.cli import resume_answer
    assert resume_answer("") == (True, None)
    assert resume_answer("Y") == (True, None)
    assert resume_answer("yes") == (True, None)
    assert resume_answer("n") == (False, None)
    assert resume_answer(" No ") == (False, None)
    assert resume_answer("And I keep putting off the repair.\n") == (True, "And I keep putting off the repair.")
