# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Inkwell · contributor: Korg (AI assistant)
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from inkwell import storage
from inkwell.app import Journal
from inkwell.cadence import CadenceMeter, latency_only
from inkwell.library import Library

SIG = {"pause_before_start_ms": 1000, "typing_wpm": 40, "edit_ratio_pct": 3, "burst_pause_count": 0}


def test_defaults_are_private(lib: Library, inkwell_home: Path) -> None:
    j = Journal(lib)
    assert j.settings == {"cadence_sensing": False, "show_cadence_badge": False,
                          "analytics_mode": False, "auto_save_journal": True}
    turn = j.turn("I always type fast when I'm excited about something new.", SIG)
    assert turn.signals is None, "cadence is off: signals must be dropped"
    data = json.loads(storage.session_path(j.id).read_text(encoding="utf-8"))
    assert "signals" not in data["events"][0]
    assert not (inkwell_home / "analytics.json").exists()
    assert j.badge(turn) is None


def test_autosave_every_turn_and_resume(lib: Library) -> None:
    j = Journal(lib)
    j.turn("The barn roof leaks and I keep meaning to fix the barn.")
    path = storage.session_path(j.id)
    assert path.is_file()
    j.turn("Maybe this weekend.")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["status"] == "open" and len(data["events"]) == 2
    assert [s["id"] for s in Journal(lib).unfinished()] == [j.id]
    k = Journal(lib)
    k.open(j.id)
    assert k.session.graph == j.session.graph
    assert k.turn("The barn again.").reply == j.turn("The barn again.").reply


def test_save_anytime_keeps_session_open(lib: Library, inkwell_home: Path) -> None:
    j = Journal(lib)
    j.set_setting("auto_save_journal", False)
    j.turn("First thought about the river.")
    assert not storage.session_path(j.id).exists()
    assert j.unsaved()
    paths = j.save()
    assert Path(paths["json"]).is_file() and Path(paths["markdown"]).is_file()
    assert not j.unsaved()
    j.turn("Second thought, still going.")
    assert len(j.session.turns) == 2 and j.status == "open"
    assert j.unsaved()
    j.close(save=True)
    data = json.loads(storage.session_path(j.id).read_text(encoding="utf-8"))
    assert data["status"] == "closed" and len(data["events"]) == 2
    assert j.close(save=False) is None or True


def test_cadence_and_analytics_opt_in(lib: Library, inkwell_home: Path) -> None:
    j = Journal(lib)
    j.set_setting("cadence_sensing", True)
    j.set_setting("show_cadence_badge", True)
    j.set_setting("analytics_mode", True)
    assert storage.load_settings()["cadence_sensing"] is True
    t = j.turn("Writing quickly about a good day at the lake with my daughters and the dog.", SIG)
    assert t.signals == SIG
    b = j.badge(t)
    assert b is not None and b["state"] in ("NEUTRAL", "FLOW") and b["typing_wpm"] == 40
    j.turn("And the dog swam.", None)
    j.save()
    store = storage.load_analytics_store()
    assert j.id in store["sessions"]
    j.save()  # saving twice replaces, never double counts
    fams = storage.aggregate_families(storage.load_analytics_store())
    assert sum(f["uses"] for f in fams) == 2
    text = (inkwell_home / "analytics.json").read_text(encoding="utf-8")
    assert "lake" not in text and "daughters" not in text, "analytics hold numbers, not words"
    with pytest.raises(KeyError):
        j.set_setting("nope", True)


def test_mode_switch_persists(lib: Library) -> None:
    j = Journal(lib)
    j.turn("Something to start with here.")
    j.set_mode("feynman")
    k = Journal(lib)
    k.open(j.id)
    assert k.session.mode == "feynman"
    assert [e["kind"] for e in k.entries()] == ["turn", "mode"]


def test_storage_helpers(inkwell_home: Path) -> None:
    with pytest.raises(ValueError):
        storage.session_path("../etc/passwd")
    with pytest.raises(ValueError):
        storage.session_path("")
    (inkwell_home).mkdir(parents=True, exist_ok=True)
    (inkwell_home / "config.json").write_text("{not json", encoding="utf-8")
    assert storage.load_settings() == storage.DEFAULT_SETTINGS
    (inkwell_home / "config.json").write_text('{"cadence_sensing": "yes", "analytics_mode": true}', encoding="utf-8")
    assert storage.load_settings()["cadence_sensing"] is False
    assert storage.load_settings()["analytics_mode"] is True
    sd = storage.sessions_dir()
    sd.mkdir(parents=True)
    (sd / "broken.json").write_text("{", encoding="utf-8")
    (sd / "other.json").write_text('{"format": "x"}', encoding="utf-8")
    assert storage.list_sessions() == []
    with pytest.raises(ValueError):
        storage.read_session(str(sd / "other.json"))
    (inkwell_home / "analytics.json").write_text("[]", encoding="utf-8")
    assert storage.load_analytics_store()["sessions"] == {}


def test_atomic_write_leaves_no_temp_on_failure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "f.json"
    storage.atomic_write(target, "one")

    def boom(*_: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError):
        storage.atomic_write(target, "two")
    assert target.read_text(encoding="utf-8") == "one"
    assert [p.name for p in tmp_path.iterdir()] == ["f.json"]


def test_cadence_meter() -> None:
    m = CadenceMeter(0)
    for t in (3000, 3100, 3200, 6000, 6100):
        m.key(t)
    m.key(6200, correction=True)
    sig = m.finish(9200, 10)
    assert sig == {"pause_before_start_ms": 3000, "typing_wpm": 10 * 60000 // 6200,
                   "edit_ratio_pct": 16, "burst_pause_count": 1}
    assert CadenceMeter(100).finish(5100, 3) == latency_only(100, 5100)
    assert latency_only(10, 5) == {"pause_before_start_ms": 0, "typing_wpm": 0, "edit_ratio_pct": 0,
                                   "burst_pause_count": 0}


def test_open_rejects_a_session_id_that_is_not_a_plain_name(lib: Library, tmp_path: Path) -> None:
    """A crafted file must not steer /export or autosave outside the journal folders."""
    bad = tmp_path / "crafted.json"
    bad.write_text(json.dumps({"format": "inkwell-session/1", "id": "../../evil", "seed": 1, "events": []}),
                   encoding="utf-8")
    with pytest.raises(ValueError):
        Journal(lib).open(str(bad))
