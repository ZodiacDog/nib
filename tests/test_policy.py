# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Inkwell · contributor: Korg (AI assistant)
from __future__ import annotations

import itertools
import random

from inkwell import policy as P


def test_cadence_rules() -> None:
    assert P.classify_cadence(0, 99, 99, 99, 99, 0, 99, 99) == P.NEUTRAL
    assert P.classify_cadence(1, 0, 50, 0, 0, 40, 20, 8) == P.FATIGUE
    assert P.classify_cadence(1, 0, 50, 0, 0, 41, 20, 8) == P.FLOW
    assert P.classify_cadence(1, 0, 50, 25, 0, 100, 20, 0) == P.FRICTION
    assert P.classify_cadence(1, 20, 50, 0, 0, 100, 20, 0) == P.HESITATION
    assert P.classify_cadence(1, 0, 50, 0, 3, 100, 20, 0) == P.HESITATION
    assert P.classify_cadence(1, 8, 30, 11, 1, 100, 12, 0) == P.FLOW
    assert P.classify_cadence(1, 9, 30, 11, 1, 100, 12, 0) == P.NEUTRAL
    assert P.classify_cadence(1, 8, 30, 11, 1, 100, 11, 0) == P.NEUTRAL


def test_fatigue_guard() -> None:
    assert P.fatigue_guard(4, 10, 35, 255, 0) == 1
    assert P.fatigue_guard(3, 10, 35, 255, 0) == 0
    assert P.fatigue_guard(4, 9, 35, 255, 0) == 0
    assert P.fatigue_guard(4, 10, 36, 255, 0) == 0
    assert P.fatigue_guard(30, 0, 100, 8, 0) == 1
    assert P.fatigue_guard(30, 0, 100, 7, 0) == 0
    assert P.fatigue_guard(0, 0, 100, 255, 1) == 1


def test_word_bucket() -> None:
    assert [P.word_bucket(n) for n in (0, 3, 4, 11, 12, 39, 40)] == [0, 0, 1, 1, 2, 2, 3]


def test_policy_never_repeats_unless_forced() -> None:
    rng = random.Random(5)
    for _ in range(5000):
        args = [rng.randrange(3), rng.randrange(5), rng.randrange(4)] + [rng.randrange(2) for _ in range(9)]
        last = rng.randrange(13)
        fam = P.move_policy(*args, last)
        cands = P.candidates(*args)
        assert fam in cands
        if any(c != last for c in cands):
            assert fam != last
        else:
            assert fam == P.LIGHT_CONTINUATION == last


def test_policy_slot_preconditions() -> None:
    """A family that needs a slot is only chosen when its flag is set."""
    needs = {P.REFLECT_PHRASE: 9, P.PROBE_HEDGE: 3, P.PROBE_ABSOLUTE: 4, P.BRIDGE_THREAD: 7}
    for combo in itertools.product(range(3), range(5), range(4), *[range(2)] * 9):
        fam = P.move_policy(*combo, P.NO_FAMILY)
        if fam in needs:
            assert combo[needs[fam]] == 1


def test_policy_examples() -> None:
    # mode, cadence, wc_bucket, hedge, absolute, contrast, cause, thread, question, reflect, concept, wrap, last
    assert P.move_policy(0, 0, 2, 1, 1, 0, 0, 0, 0, 1, 1, 0, 12) == P.PROBE_ABSOLUTE
    assert P.move_policy(0, 0, 2, 1, 1, 0, 0, 0, 0, 1, 1, 0, P.PROBE_ABSOLUTE) == P.PROBE_HEDGE
    assert P.move_policy(1, 0, 2, 0, 0, 0, 0, 0, 0, 1, 1, 0, 12) == P.FEYNMAN_CLARIFY
    assert P.move_policy(2, 0, 2, 0, 0, 0, 0, 0, 0, 1, 1, 0, 12) == P.FLESH_OUT_EDGE
    assert P.move_policy(0, P.FRICTION, 2, 0, 0, 0, 0, 0, 0, 1, 1, 0, 12) == P.EASE_FRICTION
    assert P.move_policy(0, P.HESITATION, 2, 0, 0, 0, 0, 0, 0, 1, 1, 0, 12) == P.OPEN_HESITATION
    assert P.move_policy(0, P.FLOW, 2, 1, 0, 0, 0, 0, 0, 1, 1, 0, 12) == P.LIGHT_CONTINUATION
    assert P.move_policy(0, 0, 2, 1, 0, 0, 0, 0, 0, 1, 1, 1, 12) == P.OFFER_WRAP_UP
    assert P.move_policy(0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0) == P.LIGHT_CONTINUATION
    assert P.move_policy(0, 0, 2, 0, 0, 0, 0, 0, 1, 1, 0, 0, 12) == P.REFLECT_PHRASE


def test_fnv_and_pick() -> None:
    assert P.fnv1a32("") == 2166136261
    assert P.fnv1a32("a") == 0xE40C292C
    assert P.fnv1a32("foobar") == 0xBF9CF968
    assert P.pick_index(255, 20) == 15
    assert P.cap(-5) == 0 and P.cap(999) == 255 and P.cap(150, 100) == 100
