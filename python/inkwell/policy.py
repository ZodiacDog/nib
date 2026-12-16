# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Inkwell · contributor: Korg (AI assistant)
"""Stages 2 and 3: the cadence classifier, fatigue guard, move policy and template pick.

These are pure functions over small integers. The same rules are written in SCRAWL
(scrawl/*.scrawl) and replayed on the rosetta 1.4.0 VM by scripts/parity.py.
"""

from __future__ import annotations

NEUTRAL, FLOW, FRICTION, HESITATION, FATIGUE = range(5)
CADENCE_NAMES = ("NEUTRAL", "FLOW", "FRICTION", "HESITATION", "FATIGUE")

(LIGHT_CONTINUATION, REFLECT_PHRASE, PROBE_HEDGE, PROBE_ABSOLUTE, MIRROR_CONTRAST, BRIDGE_THREAD,
 PROBE_CAUSE, FEYNMAN_CLARIFY, FLESH_OUT_EDGE, EASE_FRICTION, OPEN_HESITATION, OFFER_WRAP_UP) = range(12)
NO_FAMILY = 12

MODES = ("mirror", "feynman", "flesh_out")
CAP = 255


def cap(value: int, limit: int = CAP) -> int:
    return max(0, min(int(value), limit))


def classify_cadence(enabled: int, pause_s: int, wpm: int, edit_pct: int, bursts: int,
                     length_pct: int, word_count: int, median_prev: int) -> int:
    """All inputs are 0-255 integers (see cap)."""
    if not enabled:
        return NEUTRAL
    if median_prev >= 8 and length_pct <= 40:
        return FATIGUE
    if edit_pct >= 25:
        return FRICTION
    if pause_s >= 20 or bursts >= 3:
        return HESITATION
    if wpm >= 30 and edit_pct <= 11 and bursts <= 1 and pause_s <= 8 and word_count >= 12:
        return FLOW
    return NEUTRAL


def fatigue_guard(turn: int, median_prev: int, length_pct: int, since_wrap: int, cadence_fatigue: int) -> int:
    """1 when a gentle wrap-up may be offered: replies shrank sharply, the session is long, or
    cadence reads fatigue, and no wrap-up was offered in the last 8 turns."""
    shrink = turn >= 4 and median_prev >= 10 and length_pct <= 35
    long_session = turn >= 30
    return int((shrink or long_session or bool(cadence_fatigue)) and since_wrap >= 8)


def word_bucket(word_count: int) -> int:
    if word_count <= 3:
        return 0
    if word_count <= 11:
        return 1
    if word_count <= 39:
        return 2
    return 3


def candidates(mode: int, cadence: int, wc_bucket: int, hedge: int, absolute: int, contrast: int,
               cause: int, thread: int, question: int, reflect: int, concept: int, wrap: int) -> list[int]:
    out: list[int] = []
    if wrap:
        out.append(OFFER_WRAP_UP)
    if cadence == FRICTION:
        out.append(EASE_FRICTION)
    elif cadence == HESITATION:
        out.append(OPEN_HESITATION)
    elif cadence == FLOW:
        out.append(LIGHT_CONTINUATION)
    if wc_bucket == 0:
        if reflect:
            out.append(REFLECT_PHRASE)
        out.append(LIGHT_CONTINUATION)
    if mode == 0:
        if question and reflect:
            out.append(REFLECT_PHRASE)
        rules = [(absolute, PROBE_ABSOLUTE), (hedge, PROBE_HEDGE), (contrast, MIRROR_CONTRAST),
                 (thread, BRIDGE_THREAD), (cause, PROBE_CAUSE), (reflect, REFLECT_PHRASE)]
    elif mode == 1:
        rules = [(absolute, PROBE_ABSOLUTE), (concept, FEYNMAN_CLARIFY), (cause, PROBE_CAUSE),
                 (hedge, PROBE_HEDGE), (contrast, MIRROR_CONTRAST), (thread, BRIDGE_THREAD),
                 (1, FEYNMAN_CLARIFY), (reflect, REFLECT_PHRASE)]
    else:
        rules = [(concept, FLESH_OUT_EDGE), (contrast, MIRROR_CONTRAST), (cause, PROBE_CAUSE),
                 (absolute, PROBE_ABSOLUTE), (hedge, PROBE_HEDGE), (thread, BRIDGE_THREAD),
                 (1, FLESH_OUT_EDGE), (reflect, REFLECT_PHRASE)]
    out.extend(fam for flag, fam in rules if flag)
    out.append(LIGHT_CONTINUATION)
    return out


def move_policy(mode: int, cadence: int, wc_bucket: int, hedge: int, absolute: int, contrast: int,
                cause: int, thread: int, question: int, reflect: int, concept: int, wrap: int,
                last_family: int) -> int:
    """The first candidate that differs from the previous move; never the same family twice in a
    row unless it is the only choice (only possible for LIGHT_CONTINUATION)."""
    for fam in candidates(mode, cadence, wc_bucket, hedge, absolute, contrast, cause, thread,
                          question, reflect, concept, wrap):
        if fam != last_family:
            return fam
    return LIGHT_CONTINUATION


def fnv1a32(text: str) -> int:
    h = 2166136261
    for byte in text.encode("utf-8"):
        h ^= byte
        h = (h * 16777619) & 0xFFFFFFFF
    return h


def pick_index(r: int, n: int) -> int:
    """Template choice among n eligible templates from an 8-bit draw r."""
    return r % n


def thread_gate(count: int, age: int, in_view: int, bridged: int, in_current: int) -> int:
    """1 when a concept may come back as a dropped thread: seen in >= 2 entries, last seen >= 2 entries ago,
    inside the context window (or, in Open mode, touched by recent text), not bridged already, not in this entry."""
    return int(count >= 2 and age >= 2 and in_view == 1 and bridged == 0 and in_current == 0)


class Decider:
    """The five integer decisions. The SCRAWL edition swaps in a decider that runs them on the VM."""

    def cadence(self, inputs: list[int]) -> int:
        return classify_cadence(*inputs)

    def guard(self, inputs: list[int]) -> int:
        return fatigue_guard(*inputs)

    def policy(self, inputs: list[int]) -> int:
        return move_policy(*inputs)

    def pick(self, r: int, n: int) -> int:
        return pick_index(r, n)

    def thread_gate(self, inputs: list[int]) -> int:
        return thread_gate(*inputs)
