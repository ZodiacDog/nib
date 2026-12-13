# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Inkwell · contributor: Korg (AI assistant)
"""The SCRAWL edition on the real rosetta VM (skipped when rosetta is not installed)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scrawl"))

from inkwell import policy as P  # noqa: E402
from inkwell.cli import replay_script  # noqa: E402
from inkwell.library import Library  # noqa: E402
from scrawl_vm import VM, RosettaMissingError, render_inputs  # noqa: E402


@pytest.fixture(scope="module")
def vm() -> VM:
    try:
        return VM()
    except RosettaMissingError:
        pytest.skip("rosetta is not installed")


def test_render_inputs() -> None:
    src = "a\n# @inputs-begin\nold\n# @inputs-end\nb"
    assert render_inputs(src, ["R1", "R2"], (0, 7)) == (
        "a\n# @inputs-begin\nR9 = state.compare_and_swap(R2, expected=0, new=7)\n# @inputs-end\nb")


def test_programs_match_python_on_samples(vm: VM) -> None:
    for inputs in ([1, 1, 48, 4, 0, 120, 21, 14], [1, 25, 10, 30, 0, 100, 5, 0], [0, 99, 99, 99, 9, 0, 9, 99]):
        assert vm.call("cadence_classifier.scrawl", inputs) == [P.classify_cadence(*inputs)]
    for inputs in ([6, 14, 21, 255, 0], [3, 14, 21, 255, 0], [40, 0, 100, 7, 0], [0, 0, 100, 8, 1]):
        assert vm.call("fatigue_guard.scrawl", inputs) == [P.fatigue_guard(*inputs)]
    for last in range(13):
        v = [1, 0, 2, 1, 1, 1, 1, 1, 1, 1, 1, 0, last]
        assert vm.call("move_policy.scrawl", v) == [P.move_policy(*v)]
    assert vm.call("template_pick.scrawl", [255, 1]) == [0]
    assert vm.call("template_pick.scrawl", [3, 29]) == [3]


def test_scrawl_edition_replays_a_session_identically(vm: VM, lib: Library) -> None:
    from inkwell_scrawl import ScrawlDecider

    script = json.loads((ROOT / "parity" / "sessions" / "cadence_states.json").read_text(encoding="utf-8"))
    got = json.loads(json.dumps(replay_script(lib, script, ScrawlDecider(vm)), ensure_ascii=False))
    assert got == json.loads((ROOT / "parity" / "golden" / "cadence_states.json").read_text(encoding="utf-8"))
