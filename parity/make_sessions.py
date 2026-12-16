#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Inkwell · contributor: Korg (AI assistant)
"""Writes the scripted sessions in parity/sessions/. Deterministic (seeded); rerun to regenerate."""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

OUT = Path(__file__).resolve().parent / "sessions"

MIRROR = [
    "I think my farm work always gets in the way of my research, but winter gives me time.",
    "Maybe the research matters more because it could help people.",
    "I never finish anything on time.",
    "ok",
    "The lab needs better tools. I'm not sure where to start with the tools though.",
    "Why do I keep putting it off?",
    "Winter is short and the farm comes back in spring.",
    "Research research research. What do I actually want from it?",
    "My daughters ask what I do all day and I never have a simple answer.",
    "I guess the simple answer is that I build things that help people think.",
    "Everyone says to focus on one project, however I like having many going at once.",
    "That's probably enough for tonight.",
]
FEYNMAN = [
    "Entropy is a measure of disorder in a system.",
    "It always increases because of probability.",
    "Well, there are more disordered arrangements than ordered ones, so a system drifts toward them.",
    "I think a cold cup of coffee warming to room temperature is an example.",
    "Hmm, actually the coffee cools down. Heat flows from hot to cold.",
    "The microstates are the different ways the molecules can be arranged.",
    "I'm not sure how temperature fits in exactly.",
    "Temperature is how much entropy changes when you add a little energy, I believe.",
    "So entropy and energy are linked through temperature.",
    "Can entropy ever decrease?",
]
FLESH = [
    "I want to build a seed library for our county so farmers can swap heirloom seeds.",
    "It would live at the public library because people already go there.",
    "The hard part is keeping seeds viable, they need cool dry storage.",
    "Maybe volunteers could test germination every spring.",
    "Nobody would pay for it, but grants exist for this kind of thing.",
    "A first step is a survey of which farmers save seeds already.",
    "The catalog could be a simple spreadsheet at first.",
    "Failure would look like a shelf of dead seeds no one checks out.",
    "Seed library, seed library. I keep coming back to who runs it.",
    "Probably me, at least at the start.",
]
UNICODE = [
    "I\u2019m not sure why I\u2019m nervous \u2014 it\u2019s just a caf\u00e9 meeting.",
    "Na\u00efve plans always fail? \U0001F605 Maybe not.",
    "\u3053\u3093\u306b\u3061\u306f is how my friend greets me, because she lived in Japan.",
    "...",
    "   ",
    "\u00c9COLE \u00e9cole \u00c9cole. Stra\u00dfe!",
    "I said \"I can't\" but I meant I won't; however, that's changing.",
    "tabs\tand\nnewlines\nall\tover; the PLACE is LOUD",
    ("I keep writing this sentence over and over because I want to see what happens when the entry is long. " * 6).strip(),
    "Why? Why not? Who decides?",
]
FRAGMENTS = [
    "I think", "maybe", "always", "never", "but", "because", "however", "everyone", "probably",
    "the garden", "my brother", "the deadline", "this project", "our budget", "the old truck", "music",
    "feels heavy", "is getting easier", "keeps coming up", "makes me tired", "seems unfair", "is exciting",
    "I don't know", "what if", "why do I", "so that", "on the other hand", "sort of", "nobody", "impossible",
    "writing", "sleep", "church on sunday", "the harvest", "Polymarket odds", "sumo practice", "Rust code",
    "my daughters", "the lab", "winter", "a new idea", "kind of", "I guess", "even though", "since", "yet",
]


def signals(rng: random.Random) -> dict[str, int]:
    return {"pause_before_start_ms": rng.choice([0, 800, 3000, 9000, 19999, 20000, 45000]),
            "typing_wpm": rng.choice([0, 12, 29, 30, 55, 90]),
            "edit_ratio_pct": rng.choice([0, 5, 11, 12, 24, 25, 60]),
            "burst_pause_count": rng.choice([0, 1, 2, 3, 7])}


def fuzz(seed: int, turns: int, with_signals: bool) -> dict[str, object]:
    rng = random.Random(seed)
    steps: list[dict[str, object]] = []
    for _ in range(turns):
        if rng.random() < 0.08:
            steps.append({"mode": rng.choice(["mirror", "feynman", "flesh_out"])})
        n = rng.choice([1, 2, 3, 5, 8, 12, 20])
        words = [rng.choice(FRAGMENTS) for _ in range(n)]
        text = " ".join(words)
        if rng.random() < 0.3:
            text += "?"
        elif rng.random() < 0.5:
            text += ". " + " ".join(rng.choice(FRAGMENTS) for _ in range(rng.choice([2, 4, 6]))) + "."
        step: dict[str, object] = {"text": text}
        if with_signals and rng.random() < 0.8:
            step["signals"] = signals(rng)
        steps.append(step)
    return {"seed": seed, "mode": rng.choice(["mirror", "feynman", "flesh_out"]), "steps": steps}


def main() -> None:
    OUT.mkdir(exist_ok=True)
    sessions: dict[str, dict[str, Any]] = {
        "mirror_journal": {"seed": 1966, "mode": "mirror", "steps": [{"text": t} for t in MIRROR]},
        "feynman_entropy": {"seed": 13, "mode": "feynman", "steps": [{"text": t} for t in FEYNMAN]},
        "flesh_out_seed_library": {"seed": 20261213, "mode": "flesh_out", "steps": [{"text": t} for t in FLESH]},
        "unicode_edges": {"seed": 4294967295, "mode": "mirror", "steps": [{"text": t} for t in UNICODE]},
    }
    cad = [
        ("Just starting to write about the week and how it went overall for everyone here.", None),
        ("The week went well and I got a lot done on the barn roof and the fence line by the creek bed.",
         {"pause_before_start_ms": 1200, "typing_wpm": 48, "edit_ratio_pct": 4, "burst_pause_count": 0}),
        ("It is hard to say what I mean about the fence.",
         {"pause_before_start_ms": 4000, "typing_wpm": 20, "edit_ratio_pct": 40, "burst_pause_count": 1}),
        ("I waited a long time before writing this one because the topic is my dad.",
         {"pause_before_start_ms": 61000, "typing_wpm": 25, "edit_ratio_pct": 10, "burst_pause_count": 4}),
        ("He taught me how to fix engines and how to be patient with machines and people alike over many years.",
         {"pause_before_start_ms": 2000, "typing_wpm": 35, "edit_ratio_pct": 8, "burst_pause_count": 0}),
        ("tired now",
         {"pause_before_start_ms": 5000, "typing_wpm": 15, "edit_ratio_pct": 0, "burst_pause_count": 0}),
        ("one more thought about engines and patience before bed tonight.",
         {"pause_before_start_ms": 0, "typing_wpm": 0, "edit_ratio_pct": 0, "burst_pause_count": 0}),
    ]
    sessions["cadence_states"] = {"seed": 7, "mode": "mirror", "steps": [
        {"text": t} if s is None else {"text": t, "signals": s} for t, s in cad]}
    switch = [{"text": MIRROR[0]}, {"mode": "feynman"}, {"text": FEYNMAN[0]}, {"text": FEYNMAN[2]},
              {"mode": "flesh_out"}, {"text": FLESH[0]}, {"text": FLESH[4]}, {"mode": "mirror"},
              {"text": MIRROR[5]}, {"mode": "mirror"}, {"text": MIRROR[9]}]
    sessions["mode_switching"] = {"seed": 99, "mode": "mirror", "steps": switch}
    pool = MIRROR + FEYNMAN + FLESH
    sessions["long_cycle"] = {"seed": 31337, "mode": "mirror",
                              "steps": [{"text": pool[(i * 7) % len(pool)]} for i in range(90)]}
    for i, seed in enumerate((101, 202, 303, 404, 505, 606)):
        sessions[f"fuzz_{i + 1}"] = fuzz(seed, 45, with_signals=i % 2 == 0)
    # context window (300 / 1,000 / open): long sessions where the window actually slides
    for name, seed, turns, window in (("window_300", 707, 120, "300"), ("window_1000_long", 808, 160, "1000"),
                                      ("window_open", 909, 140, "open")):
        data = fuzz(seed, turns, with_signals=False)
        data["window"] = window
        sessions[name] = data
    steps: list[dict[str, Any]] = []
    for i in range(110):
        if i in (25, 50, 80):
            steps.append({"window": {25: "open", 50: "1000", 80: "300"}[i]})
        steps.append({"text": pool[(i * 11) % len(pool)]})
    sessions["window_switching"] = {"seed": 2026, "mode": "mirror", "window": "300", "steps": steps}
    for name, data in sessions.items():
        (OUT / f"{name}.json").write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {len(sessions)} sessions, {sum(sum(1 for s in d['steps'] if 'text' in s) for d in sessions.values())} turns")


if __name__ == "__main__":
    main()
