# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Inkwell · contributor: Korg (AI assistant)
"""Opt-in cadence measurement: turns key timing into four aggregate numbers, keeping nothing else.

The meter sees only *when* a key was pressed and whether it was a correction. It never stores which
key. When the entry is submitted it returns four numbers and forgets the rest.
"""

from __future__ import annotations

BURST_PAUSE_MS = 2500


class CadenceMeter:
    def __init__(self, prompt_ms: int) -> None:
        self.prompt_ms = prompt_ms
        self.first_ms = -1
        self.last_ms = -1
        self.keys = 0
        self.deletes = 0
        self.bursts = 0

    def key(self, t_ms: int, correction: bool = False) -> None:
        if self.first_ms < 0:
            self.first_ms = t_ms
        elif t_ms - self.last_ms > BURST_PAUSE_MS:
            self.bursts += 1
        self.last_ms = t_ms
        self.keys += 1
        if correction:
            self.deletes += 1

    def finish(self, t_ms: int, word_count: int) -> dict[str, int]:
        if self.first_ms < 0:  # nothing typed (pasted or empty): latency only
            return {"pause_before_start_ms": max(0, t_ms - self.prompt_ms), "typing_wpm": 0,
                    "edit_ratio_pct": 0, "burst_pause_count": 0}
        span = max(1, t_ms - self.first_ms)
        return {"pause_before_start_ms": max(0, self.first_ms - self.prompt_ms),
                "typing_wpm": word_count * 60000 // span,
                "edit_ratio_pct": self.deletes * 100 // self.keys if self.keys else 0,
                "burst_pause_count": self.bursts}


def latency_only(prompt_ms: int, submit_ms: int) -> dict[str, int]:
    """Fallback for pipes and terminals without raw mode: only the total time is known."""
    return {"pause_before_start_ms": max(0, submit_ms - prompt_ms), "typing_wpm": 0,
            "edit_ratio_pct": 0, "burst_pause_count": 0}
