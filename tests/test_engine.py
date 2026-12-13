# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Inkwell · contributor: Korg (AI assistant)
from __future__ import annotations

import json
from pathlib import Path

import pytest
from inkwell import policy as P
from inkwell import report
from inkwell.cli import replay_script
from inkwell.engine import Session, capitalize_first, clean_signals, polish
from inkwell.library import Library, LibraryError

ROOT = Path(__file__).resolve().parent.parent
SESSIONS = sorted((ROOT / "parity" / "sessions").glob("*.json"))


def test_library_shape(lib: Library) -> None:
    assert len(lib.families) == 12
    assert lib.template_count() >= 220
    texts = [t.text for f in lib.families for t in f.templates]
    assert len(texts) == len(set(texts)), "duplicate templates"
    for fam in lib.families:
        assert len(fam.templates) >= 15
    # every family can always produce something when the policy picks it
    for fam_id in (P.LIGHT_CONTINUATION, P.FEYNMAN_CLARIFY, P.FLESH_OUT_EDGE, P.EASE_FRICTION,
                   P.OPEN_HESITATION, P.OFFER_WRAP_UP, P.PROBE_HEDGE, P.PROBE_ABSOLUTE,
                   P.MIRROR_CONTRAST, P.PROBE_CAUSE):
        assert any(not t.slots for t in lib.families[fam_id].templates)


def test_library_errors(lib: Library) -> None:
    data = json.loads((ROOT / "library" / "prompts.json").read_text(encoding="utf-8"))
    with pytest.raises(LibraryError):
        Library({**data, "format": "x"})
    with pytest.raises(LibraryError):
        Library({**data, "families": data["families"][:11]})
    bad = json.loads(json.dumps(data))
    bad["families"][3]["id"] = 9
    with pytest.raises(LibraryError):
        Library(bad)
    empty = json.loads(json.dumps(data))
    empty["families"][0]["templates"] = []
    with pytest.raises(LibraryError):
        Library(empty)


def test_determinism_and_seed_sensitivity(lib: Library) -> None:
    script = json.loads(SESSIONS[0].read_text(encoding="utf-8"))
    a = replay_script(lib, script)
    b = replay_script(lib, script)
    assert a == b
    c = replay_script(lib, {**script, "seed": script["seed"] + 1})
    assert [t["reply"] for t in a["turns"]] != [t["reply"] for t in c["turns"]]


@pytest.mark.parametrize("path", SESSIONS, ids=[p.stem for p in SESSIONS])
def test_matches_golden(lib: Library, path: Path) -> None:
    golden = ROOT / "parity" / "golden" / path.name
    script = json.loads(path.read_text(encoding="utf-8"))
    got = json.loads(json.dumps(replay_script(lib, script), ensure_ascii=False))
    assert got == json.loads(golden.read_text(encoding="utf-8"))


def test_no_template_repeats_until_all_fitting_ones_are_used(lib: Library) -> None:
    for text, family, size in (("I always lose at chess.", "PROBE_ABSOLUTE", 20),
                               ("Why do I lose at chess so much?", "REFLECT_PHRASE", 8)):
        s = Session(lib, 2026)
        picks: list[str] = []
        for _ in range(4 * size + 4):
            t = s.turn(text)
            if lib.families[t.family].key == family:
                picks.append(t.template.id)
        assert len(picks) >= 2 * size
        assert len(set(picks[:size])) == size, picks[:size]
        assert len(set(picks[size:2 * size])) == size


def test_long_session_never_repeats_a_family_back_to_back(lib: Library) -> None:
    script = json.loads((ROOT / "parity" / "sessions" / "long_cycle.json").read_text(encoding="utf-8"))
    fams = [t["family"] for t in replay_script(lib, script)["turns"]]
    for x, y in zip(fams, fams[1:], strict=False):
        assert x != y or x == "LIGHT_CONTINUATION"


def test_replay_rebuilds_state(lib: Library) -> None:
    s = Session(lib, 77)
    texts = ["The garden needs water but the well is low.", "Maybe the garden can wait.",
             "Garden garden. I always think about the well."]
    for t in texts:
        s.turn(t)
    s.set_mode("feynman")
    s.turn("Water pressure depends on height.", {"pause_before_start_ms": 1000, "typing_wpm": 40,
                                                  "edit_ratio_pct": 0, "burst_pause_count": 0})
    r = Session.replay(lib, 77, "mirror", s.events)
    assert r.events == s.events
    assert r.graph == s.graph and r.mode == "feynman"
    assert report.reflection_map(r) == report.reflection_map(s)
    nxt_a, nxt_b = s.turn("And the well?"), r.turn("And the well?")
    assert nxt_a.reply == nxt_b.reply


def test_modes_and_errors(lib: Library) -> None:
    with pytest.raises(ValueError):
        Session(lib, 1, "nope")
    s = Session(lib, 1)
    with pytest.raises(ValueError):
        s.set_mode("loud")
    assert s.set_mode("mirror") in lib.openers["mirror"]
    assert s.events == []
    s.set_mode("flesh_out")
    assert s.events == [{"type": "mode", "mode": "flesh_out"}]


def test_signals_are_aggregate_only(lib: Library) -> None:
    raw = {"pause_before_start_ms": "1200", "typing_wpm": 40.7, "edit_ratio_pct": -5,
           "burst_pause_count": None, "keys": "secret text", "keystrokes": ["s", "e"]}
    clean = clean_signals(raw)
    assert clean == {"pause_before_start_ms": 1200, "typing_wpm": 40, "edit_ratio_pct": 0, "burst_pause_count": 0}
    s = Session(lib, 3)
    s.turn("hello there friend of mine", raw)
    assert set(s.events[0]["signals"]) == set(clean)
    assert clean_signals(None) is None


def test_polish_and_capitalize() -> None:
    assert polish("i guess i'm fine") == "I guess I'm fine"
    assert capitalize_first('"always" - x') == '"Always" - x'
    assert capitalize_first("research - x") == "Research - x"
    assert capitalize_first("été") == "été"
    assert capitalize_first("") == ""


def test_analytics_and_map(lib: Library) -> None:
    script = json.loads((ROOT / "parity" / "sessions" / "cadence_states.json").read_text(encoding="utf-8"))
    out = replay_script(lib, script)
    cads = [t["cadence"] for t in out["turns"]]
    assert set(cads) == set(P.CADENCE_NAMES)
    a = out["analytics"]
    assert a["summary"]["turns"] == len(out["turns"])
    assert sum(a["summary"]["cadence_counts"].values()) == len(out["turns"])
    assert all(0 <= f["stall_rate_pct"] <= 100 for f in a["families"])
    assert report.families_csv(a["families"]).startswith("family,uses,followed")
    empty = Session(lib, 1)
    assert report.analytics(empty)["summary"]["avg_words"] == 0
    assert report.reflection_map(empty)["top_concepts"] == []


def test_markdown(lib: Library) -> None:
    s = Session(lib, 5)
    s.turn("I think I always worry. Do I?")
    s.set_mode("feynman")
    s.turn("x" * 300 + ". Maybe not.")
    md = report.markdown(s, "2026-12-13-000000-abcd", "2026-12-13T12:00:00-0600")
    assert "# Inkwell journal" in md and "Switched to Feynman mode" in md and "## Reflection Map" in md
    assert "**You:** I think I always worry. Do I?" in md
    m = report.reflection_map(s)
    assert "Do I" in m["questions_you_asked"]
    s.turn("I always " + "y" * 400)
    clipped = report.reflection_map(s)["absolute_claims"][-1]
    assert len(clipped) == 200 and clipped.endswith("...")
