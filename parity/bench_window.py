#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Inkwell · contributor: Korg (AI assistant)
"""Time a long scripted session per context window: python3 parity/bench_window.py [--python-path DIR] [TURNS]

Prints the median milliseconds per turn over 3 runs for each window (or for an older engine without the
window when --python-path points at one), so the incremental index can be compared with the old engine.
"""

from __future__ import annotations

import statistics
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
args = sys.argv[1:]
py = str(ROOT / "python")
if args[:1] == ["--python-path"]:
    py, args = args[1], args[2:]
sys.path.insert(0, py)
sys.path.insert(0, str(ROOT / "parity"))

from inkwell.engine import Session  # noqa: E402
from inkwell.library import Library  # noqa: E402
from make_sessions import fuzz  # noqa: E402

turns = int(args[0]) if args else 2000
script = fuzz(4242, turns, with_signals=True)
steps: list[dict[str, Any]] = script["steps"]  # type: ignore[assignment]
texts = [s for s in steps if "text" in s]
lib = Library.load(ROOT / "library" / "prompts.json")
has_window = "window" in Session.__init__.__code__.co_varnames
for window in (["300", "1000", "open"] if has_window else ["(no window)"]):
    times = []
    for _ in range(3):
        s = Session(lib, 4242, "mirror", None, window) if has_window else Session(lib, 4242, "mirror")
        t0 = time.perf_counter()
        for step in texts:
            s.turn(str(step["text"]), step.get("signals"))
        times.append((time.perf_counter() - t0) * 1000 / len(texts))
    print(f"{window:>12}: {statistics.median(times):.3f} ms per turn over {len(texts)} turns")
