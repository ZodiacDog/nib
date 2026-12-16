# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Inkwell · contributor: Korg (AI assistant)
"""The adjustable context window: 300 words, 1,000 words (default) or Open."""

from __future__ import annotations

import json
import random
from pathlib import Path

import pytest
from inkwell import policy as P
from inkwell import report, storage
from inkwell.app import Journal
from inkwell.engine import ContextView, Session
from inkwell.library import Library

ROOT = Path(__file__).resolve().parents[1]
WORDS = ["barn", "fence", "orchard", "winter", "research", "daughters", "engine", "music", "harvest", "lab"]


def brute_view(word_counts: list[int], concepts: list[list[str]], span: int) -> dict[str, list[int]]:
    """From scratch: turn j is in view when the words after it (through the last turn) are fewer than span."""
    t = len(word_counts) - 1
    out: dict[str, list[int]] = {}
    for j in range(t + 1):
        if sum(word_counts[j + 1:]) < span:
            for c in concepts[j]:
                out.setdefault(c, []).append(j)
    return out


@pytest.mark.parametrize("span", ["300", "1000"])
def test_incremental_view_matches_from_scratch(span: str) -> None:
    rng = random.Random(int(span))
    view = ContextView(span)
    wcs: list[int] = []
    cons: list[list[str]] = []
    for _ in range(400):
        wc = rng.choice([0, 1, 3, 12, 40, 150, 400])
        cs = sorted(set(rng.sample(WORDS, rng.randint(0, 4))))
        wcs.append(wc)
        cons.append(cs)
        view.add(cs, wc)
        assert {c: list(q) for c, q in view.recent.items()} == brute_view(wcs, cons, int(span))


def test_window_limits_what_the_engine_sees_but_never_the_journal(lib: Library) -> None:
    s = Session(lib, 5, "mirror", window="300")
    s.turn("The orchard and the barn need work before winter.")
    for _ in range(40):
        s.turn("I keep writing about music and the lab and my daughters every evening after supper.")
    assert "orchard" not in s.view.recent  # left the 300-word window
    assert "orchard" in s.graph  # the session record keeps it
    assert all(c["concept"] != "orchard" for c in report.reflection_map(s)["top_concepts"])
    assert len([e for e in s.events if e["type"] == "turn"]) == 41
    assert "orchard" in report.markdown(s, "x", "y")  # the journal keeps every word


def eligible(s: Session, c: str) -> bool:
    """Would the engine accept c as a dropped thread on the next turn (not mentioned in it)?"""
    count, _, _, last = s.view.stats(s.graph, c)
    t = len(s.turns)
    return bool(P.thread_gate(P.cap(count), P.cap(t - last), int(c in s.view.recent), int(c in s.bridged), 0))


def test_open_weights_recent_text_and_resurfaces_only_when_touched(lib: Library) -> None:
    s = Session(lib, 9, "mirror", window="open")
    s.turn("The fence by the creek keeps falling down.")
    s.turn("The fence again, always the fence.")
    s.turn("Supper was quiet tonight.")
    assert eligible(s, "fence")  # recent, raised twice, dropped for a turn
    filler = "Tonight I mostly think about music, supper, the lab and what the daughters said at school today. " * 3
    for _ in range(40):  # far more than 1,000 words: the fence is no longer recent
        t = s.turn(filler)
        assert t.thread != "fence" or "fence" in s.view.recent
    assert "fence" not in s.view.recent
    assert not eligible(s, "fence")  # an old thread does not come back on its own
    assert s.graph["fence"][0] == 2  # but Open still sees the whole session
    s.turn("Back to the fence for a moment.")  # recent text touches it again
    s.turn("The harvest went fine.")
    assert eligible(s, "fence")
    count, score, _, _ = s.view.stats(s.graph, "fence")
    assert (count, score) == (3, 4)  # 3 mentions in the session, 1 of them recent: recent words count double
    recent_music = len(s.view.recent["music"])
    assert s.view.stats(s.graph, "music")[1] == s.graph["music"][0] + recent_music
    assert recent_music < s.graph["music"][0]  # older mentions still count, once


def test_open_never_reaches_past_sessions(lib: Library, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INKWELL_HOME", str(tmp_path))
    storage.save_window("open")
    j = Journal(lib)
    j.turn("The orchard is the thing I keep returning to, the orchard.")
    j.close()
    j.new()
    assert j.session.window == "open"
    assert j.session.graph == {}  # a new session starts empty: Open means this session only
    j.turn("Something else entirely.")
    assert "orchard" not in json.dumps(report.reflection_map(j.session))


def test_window_change_is_saved_replayed_and_persisted(lib: Library, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INKWELL_HOME", str(tmp_path))
    j = Journal(lib)
    assert j.session.window == "1000"
    for i in range(30):
        j.turn(f"Entry {i}: the barn, the fence and the orchard all need attention before the first frost comes.")
    j.set_window("300")
    for _ in range(5):
        j.turn("The orchard again, and the barn.")
    assert storage.load_window() == "300"
    data = json.loads(storage.session_path(j.id).read_text(encoding="utf-8"))
    assert data["start_window"] == "1000" and data["window"] == "300"
    assert {"type": "window", "window": "300"} in data["events"]
    k = Journal(lib)
    k.open(j.id)
    assert [t.reply for t in k.session.turns] == [t.reply for t in j.session.turns]
    assert k.session.window == "300"
    assert any(e["kind"] == "window" for e in k.entries())
    assert "*Context window: 300 words.*" in report.markdown(k.session, k.id, k.created)
    with pytest.raises(ValueError):
        j.set_window("50")


def test_word_count_is_the_spec_token_count(lib: Library) -> None:
    s = Session(lib, 1, window="300")
    s.turn("I\u2019m here \u2014 naïve, ÉCOLE; 42 words? 🙂")
    assert s.view.turn_words == [6]  # i'm here naïve école 42 words


def test_cli_window_command_and_setting(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
                                        tmp_path: Path) -> None:
    import builtins

    from inkwell import cli
    monkeypatch.chdir(tmp_path)
    lines = iter(["A first line about the creek.", "/window", "/window 300", "/settings", "/quit"])
    monkeypatch.setattr(builtins, "input", lambda prompt="": next(lines))
    assert cli.main(["new"]) == 0
    out = capsys.readouterr().out
    assert "Usage: /window 300|1000|open" in out
    assert "Inkwell now looks at 300 words." in out
    assert "[ 300] context_window" in out
    assert cli.main(["settings", "context_window", "open"]) == 0
    assert "[open] context_window" in capsys.readouterr().out
    assert storage.load_window() == "open"


def test_web_window_route(lib: Library) -> None:
    from inkwell.web import Api
    api = Api(Journal(lib))
    api.post("/api/turn", {"text": "The creek floods every spring."})
    assert api.post("/api/window", {"window": "open"}) == {"window": "open"}
    with pytest.raises(ValueError):
        api.post("/api/window", {"window": "9"})
    state = api.get("/api/state", {})
    assert state["window"]["value"] == "open" and "Open" in state["window"]["choices"]["open"]
    assert any(e["kind"] == "window" for e in state["session"]["entries"])
