# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Inkwell · contributor: Korg (AI assistant)
"""The deterministic Inkwell engine: analyzer -> cadence -> policy -> library -> journal state.

No wall clock and no randomness enter a decision: the only inputs are the session seed, the
user's text, the mode, and (when the user opted in) four aggregate cadence numbers per turn.
A saved session is rebuilt by replaying its events, so resume restores concept and thread memory.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from . import policy as P
from .library import Library, Template
from .text import Analysis, analyze

SIGNAL_KEYS = ("pause_before_start_ms", "typing_wpm", "edit_ratio_pct", "burst_pause_count")


def clean_signals(raw: dict[str, Any] | None) -> dict[str, int] | None:
    """Keep only the four aggregate numbers, as non-negative integers. Anything else is dropped."""
    if raw is None:
        return None
    out: dict[str, int] = {}
    for key in SIGNAL_KEYS:
        val = raw.get(key, 0)
        try:
            num = int(val)
        except (TypeError, ValueError):
            num = 0
        out[key] = max(0, min(num, 10_000_000))
    return out


def polish(value: str) -> str:
    """Slot text is lowercase; write the pronoun I as a capital (i -> I, i'm -> I'm)."""
    return " ".join("I" + w[1:] if w == "i" or w.startswith("i'") else w for w in value.split(" "))


def capitalize_first(reply: str) -> str:
    """Capitalize the first letter when it is a-z (after one opening quote, if there is one)."""
    i = 1 if reply.startswith('"') else 0
    if i < len(reply) and "a" <= reply[i] <= "z":
        return reply[:i] + chr(ord(reply[i]) - 32) + reply[i + 1:]
    return reply


@dataclass
class Turn:
    index: int
    mode: str
    text: str
    signals: dict[str, int] | None
    analysis: Analysis
    new_concepts: list[str]
    revisits: list[str]
    concept: str
    thread: str
    length_pct: int
    median_prev: int
    cadence: int
    wrap: int
    family: int
    template: Template
    reply: str
    scrawl: dict[str, list[int]] = field(default_factory=dict)

    def features(self) -> dict[str, int]:
        keys = ("mode", "cadence", "wc_bucket", "hedge", "absolute", "contrast", "cause", "thread",
                "question", "reflect", "concept", "wrap", "last_family")
        return dict(zip(keys, self.scrawl["policy"], strict=True))


class Session:
    def __init__(self, library: Library, seed: int, mode: str = "mirror", decider: P.Decider | None = None) -> None:
        if mode not in P.MODES:
            raise ValueError(f"unknown mode {mode!r}; choose mirror, feynman or flesh_out")
        self.lib = library
        self.decide = decider or P.Decider()
        self.seed = seed & 0xFFFFFFFF
        self.start_mode = mode
        self.mode = mode
        self.graph: dict[str, list[int]] = {}  # concept -> [turn count, first turn, last turn]
        self.bridged: set[str] = set()
        self.used: list[set[int]] = [set() for _ in range(12)]
        self.last_family = P.NO_FAMILY
        self.last_wrap = -1
        self.word_counts: list[int] = []
        self.turns: list[Turn] = []
        self.events: list[dict[str, Any]] = []
        self.opener = self.opener_for(mode)

    def opener_for(self, mode: str) -> str:
        options = self.lib.openers[mode]
        return options[P.fnv1a32(f"{self.seed}:opener:{mode}:{len(self.turns)}") % len(options)]

    def set_mode(self, mode: str) -> str:
        if mode not in P.MODES:
            raise ValueError(f"unknown mode {mode!r}; choose mirror, feynman or flesh_out")
        if mode != self.mode:
            self.mode = mode
            self.events.append({"type": "mode", "mode": mode})
        return self.opener_for(mode)

    def dropped_thread(self, current: list[str], t: int) -> str:
        cands = [(-g[0], g[1], c) for c, g in self.graph.items()
                 if c not in current and g[0] >= 2 and g[2] <= t - 2 and c not in self.bridged]
        return min(cands)[2] if cands else ""

    def turn(self, text: str, signals: dict[str, Any] | None = None) -> Turn:
        t = len(self.turns)
        sig = clean_signals(signals)
        a = analyze(text, self.lib.lexicon)
        prev = sorted(self.word_counts)
        median = prev[(len(prev) - 1) // 2] if prev else 0
        length_pct = P.cap(a.word_count * 100 // median) if median else 100
        new: list[str] = []
        revisit: list[str] = []
        for c in a.concepts:
            g = self.graph.get(c)
            if g is None:
                self.graph[c] = [1, t, t]
                new.append(c)
            else:
                g[0] += 1
                g[2] = t
                revisit.append(c)
        concept, best = "", -1
        for c in a.concepts:
            if self.graph[c][0] > best:
                best, concept = self.graph[c][0], c
        thread = self.dropped_thread(a.concepts, t)

        cad_in = [int(sig is not None)]
        if sig is None:
            cad_in += [0, 0, 0, 0]
        else:
            cad_in += [P.cap(sig["pause_before_start_ms"] // 1000), P.cap(sig["typing_wpm"]),
                       P.cap(sig["edit_ratio_pct"], 100), P.cap(sig["burst_pause_count"])]
        cad_in += [length_pct, P.cap(a.word_count), P.cap(median)]
        cadence = self.decide.cadence(cad_in)
        since_wrap = P.cap(t - self.last_wrap) if self.last_wrap >= 0 else P.CAP
        guard_in = [P.cap(t), P.cap(median), length_pct, since_wrap, int(cadence == P.FATIGUE)]
        wrap = self.decide.guard(guard_in)
        pol_in = [P.MODES.index(self.mode), cadence, P.word_bucket(a.word_count), int(bool(a.hedge)),
                  int(bool(a.absolute)), int(bool(a.tension)), int(bool(a.cause)), int(bool(thread)),
                  int(a.question), int(bool(a.reflected or a.question_text)), int(bool(concept)), wrap, self.last_family]
        family = self.decide.policy(pol_in)

        slots = {"concept": concept, "reflected": a.reflected, "question": a.question_text, "thread": thread, "hedge": a.hedge,
                 "absolute": a.absolute, "tension": a.tension, "cause": a.cause}
        avail = {k for k, v in slots.items() if v}
        eligible = [tp for tp in self.lib.families[family].templates if tp.slots <= avail]
        if family == P.REFLECT_PHRASE:  # a question is always reflected as a question
            asked = bool(a.question_text)
            eligible = [tp for tp in eligible if ("question" in tp.slots) == asked]
        if not eligible:
            raise RuntimeError(f"no template in {self.lib.families[family].key} fits this turn")
        fresh = [tp for tp in eligible if tp.index not in self.used[family]]
        if not fresh:  # every template that fits was used: those become available again
            self.used[family] -= {tp.index for tp in eligible}
            fresh = eligible
        r = P.fnv1a32(f"{self.seed}:{t}:{family}") & 0xFF
        idx = self.decide.pick(r, len(fresh))
        tp = fresh[idx]
        reply = tp.text
        for k in tp.slots:
            reply = reply.replace("{" + k + "}", polish(slots[k]))
        reply = capitalize_first(reply)

        self.used[family].add(tp.index)
        self.last_family = family
        if family == P.OFFER_WRAP_UP:
            self.last_wrap = t
        if family == P.BRIDGE_THREAD:
            self.bridged.add(thread)
        self.word_counts.append(a.word_count)
        turn = Turn(t, self.mode, text, sig, a, new, revisit, concept, thread, length_pct, median,
                    cadence, wrap, family, tp, reply,
                    {"cadence": cad_in, "guard": guard_in, "policy": pol_in, "pick": [r, len(fresh)],
                     "pick_index": [idx]})
        self.turns.append(turn)
        event: dict[str, Any] = {"type": "turn", "mode": self.mode, "text": text}
        if sig is not None:
            event["signals"] = sig
        event.update({"reply": reply, "family": self.lib.families[family].key, "template": tp.id,
                      "cadence": P.CADENCE_NAMES[cadence]})
        self.events.append(event)
        return turn

    @classmethod
    def replay(cls, library: Library, seed: int, start_mode: str, events: list[dict[str, Any]],
               decider: P.Decider | None = None) -> Session:
        s = cls(library, seed, start_mode, decider)
        for e in events:
            if e.get("type") == "mode":
                s.set_mode(str(e["mode"]))
            elif e.get("type") == "turn":
                if e.get("mode") and e["mode"] != s.mode:
                    s.set_mode(str(e["mode"]))
                s.turn(str(e.get("text", "")), e.get("signals"))
        return s
