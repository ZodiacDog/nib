# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Inkwell · contributor: Korg (AI assistant)
#!/usr/bin/env python3
"""Compile, round-trip and run Inkwell's SCRAWL programs on the real rosetta 1.4.0 VM.

  python3 scrawl/check_scrawl.py [--rust rust/target/release/inkwell-rs] [--ts ts/src/node/cli.ts] [--write-frames] [--json]

1. Every program: 'rosetta check' (no notes), compile to frames/<name>.syn, decompile and recompile
   (bytes must be identical), the committed frame must match, and the sample input in the file must
   give its documented yields.
2. Every case in each program's domain (boundaries plus seeded random cases) is run on the VM and
   compared with python/inkwell/policy.py and, with --rust / --ts, with 'inkwell-rs policy-table' and
   'node ts/src/node/cli.ts policy-table'.
Exits 1 on any mismatch, 2 if rosetta is missing.
"""

from __future__ import annotations

import argparse
import itertools
import json
import os
import random
import subprocess
import sys
import tempfile
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "python"))
sys.path.insert(0, str(HERE))

from inkwell import policy as P  # noqa: E402
from scrawl_vm import PROGRAMS, VM, RosettaMissingError, run, yielded  # noqa: E402

SAMPLES = {"cadence_classifier.scrawl": [1], "fatigue_guard.scrawl": [1], "move_policy.scrawl": [2],
           "template_pick.scrawl": [26], "thread_gate.scrawl": [1]}
KEYS = {"cadence_classifier.scrawl": "cadence", "fatigue_guard.scrawl": "guard",
        "move_policy.scrawl": "policy", "template_pick.scrawl": "pick", "thread_gate.scrawl": "gate"}


def dedupe(cases: list[tuple[int, ...]]) -> list[tuple[int, ...]]:
    seen: set[tuple[int, ...]] = set()
    return [c for c in cases if not (c in seen or seen.add(c))]  # type: ignore[func-returns-value]


def cadence_domain() -> list[tuple[int, ...]]:
    rng = random.Random(1966)
    pools = [[0, 1], [0, 7, 8, 9, 19, 20, 21, 255], [0, 29, 30, 31, 255], [0, 11, 12, 24, 25, 26, 100],
             [0, 1, 2, 3, 4, 255], [0, 35, 39, 40, 41, 100, 255], [0, 10, 11, 12, 13, 255], [0, 7, 8, 9, 255]]
    cases = [tuple(rng.choice(p) for p in pools) for _ in range(900)]
    cases += [tuple(rng.randint(0, 255) if i else 1 for i in range(8)) for _ in range(150)]
    return dedupe(cases)


def guard_domain() -> list[tuple[int, ...]]:
    return dedupe(list(itertools.product([0, 3, 4, 5, 29, 30, 31, 255], [0, 9, 10, 11, 255],
                                         [0, 35, 36, 100, 255], [0, 7, 8, 9, 255], [0, 1])))


def policy_domain() -> list[tuple[int, ...]]:
    rng = random.Random(1213)
    cases: list[tuple[int, ...]] = []
    for mode, cad, last in itertools.product(range(3), range(5), range(13)):
        cases.append((mode, cad, 2, 0, 0, 0, 0, 0, 0, 1, 1, 0, last))
    for _ in range(1500):
        cases.append((rng.randrange(3), rng.randrange(5), rng.randrange(4),
                      *[rng.randrange(2) for _ in range(9)], rng.randrange(13)))
    return dedupe(cases)


def pick_domain() -> list[tuple[int, ...]]:
    return [(r, n) for n in range(1, 30) for r in range(256)]


def gate_domain() -> list[tuple[int, ...]]:
    return list(itertools.product([0, 1, 2, 3, 4, 254, 255], [0, 1, 2, 3, 254, 255], [0, 1], [0, 1], [0, 1]))


DOMAINS: dict[str, Callable[[], list[tuple[int, ...]]]] = {
    "cadence_classifier.scrawl": cadence_domain, "fatigue_guard.scrawl": guard_domain,
    "move_policy.scrawl": policy_domain, "template_pick.scrawl": pick_domain, "thread_gate.scrawl": gate_domain}
PYTHON: dict[str, Callable[[tuple[int, ...]], int]] = {
    "cadence_classifier.scrawl": lambda c: P.classify_cadence(*c),
    "fatigue_guard.scrawl": lambda c: P.fatigue_guard(*c),
    "move_policy.scrawl": lambda c: P.move_policy(*c),
    "template_pick.scrawl": lambda c: P.pick_index(*c),
    "thread_gate.scrawl": lambda c: P.thread_gate(*c)}


def check_program(rosetta: str, name: str, write: bool) -> dict[str, Any]:
    path = HERE / name
    frame_path = HERE / "frames" / name.replace(".scrawl", ".syn")
    check = run(rosetta, "check", str(path))
    original = run(rosetta, "compile", str(path)).stdout.split()
    frame = bytes.fromhex("".join(original)) if original else b""
    if write:
        frame_path.parent.mkdir(exist_ok=True)
        frame_path.write_bytes(frame)
    committed = frame_path.read_bytes() if frame_path.is_file() else b""
    decompiled = run(rosetta, "decompile", str(frame_path)).stdout if committed else ""
    with tempfile.NamedTemporaryFile("w", suffix=".scrawl", delete=False, encoding="utf-8") as tmp:
        tmp.write(decompiled)
    again = run(rosetta, "compile", tmp.name).stdout.split()
    os.unlink(tmp.name)
    round_trip = bool(original) and again == original and committed == frame
    sample = run(rosetta, "run", str(path))
    ok = (check.returncode == 0 and not check.stderr.strip() and round_trip and sample.returncode == 0
          and yielded(sample.stdout) == SAMPLES[name])
    return {"program": name, "ok": ok, "check": check.stdout.strip().replace(str(HERE) + os.sep, ""),
            "notes": check.stderr.strip(), "frame_bytes": len(frame), "round_trip": round_trip,
            "sample_yields": yielded(sample.stdout)}


def rust_table(binary: str | list[str], domains: dict[str, list[tuple[int, ...]]]) -> dict[str, list[int]]:
    payload = json.dumps({KEYS[n]: [list(c) for c in cases] for n, cases in domains.items()})
    cmd = [binary] if isinstance(binary, str) else binary
    out = subprocess.run([*cmd, "policy-table"], input=payload, capture_output=True, text=True, timeout=120, check=True)
    data: dict[str, list[int]] = json.loads(out.stdout)
    return data


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rust", help="inkwell-rs binary for the three-way table check")
    ap.add_argument("--ts", help="ts/src/node/cli.ts (run with node) for the four-way table check")
    ap.add_argument("--write-frames", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    try:
        vm = VM()
    except RosettaMissingError as exc:
        print(exc, file=sys.stderr)
        return 2
    programs = [check_program(vm.rosetta, n, args.write_frames) for n in PROGRAMS]
    domains = {n: DOMAINS[n]() for n in PROGRAMS}
    rust = rust_table(args.rust, domains) if args.rust else None
    ts = rust_table(["node", args.ts], domains) if args.ts else None
    tables: dict[str, Any] = {}
    for name, cases in domains.items():
        with ThreadPoolExecutor(max_workers=8) as pool:
            got = list(pool.map(lambda c, n=name: vm.call(n, c), cases))
        py_ok = sum(1 for c, g in zip(cases, got, strict=True) if g == [PYTHON[name](c)])
        rs_ok = sum(1 for i, g in enumerate(got) if g == [rust[KEYS[name]][i]]) if rust else None
        ts_ok = sum(1 for i, g in enumerate(got) if g == [ts[KEYS[name]][i]]) if ts else None
        fails = [{"inputs": list(c), "scrawl": g, "python": PYTHON[name](c)}
                 for c, g in zip(cases, got, strict=True) if g != [PYTHON[name](c)]][:5]
        tables[name] = {"cases": len(cases), "python_agree": py_ok, "rust_agree": rs_ok, "ts_agree": ts_ok,
                        "failures": fails}
    ok = all(p["ok"] for p in programs) and all(
        t["python_agree"] == t["cases"] and (t["rust_agree"] is None or t["rust_agree"] == t["cases"])
        and (t["ts_agree"] is None or t["ts_agree"] == t["cases"])
        for t in tables.values())
    report = {"ok": ok, "rosetta": run(vm.rosetta, "--version").stdout.strip(), "programs": programs,
              "tables": tables, "vm_runs": vm.runs}
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(report["rosetta"])
        for p in programs:
            print(f"  {'ok ' if p['ok'] else 'BAD'} {p['check']}; round trip {p['round_trip']}; sample {p['sample_yields']}"
                  + (f"; notes: {p['notes']}" if p["notes"] else ""))
        total = sum(t["cases"] for t in tables.values())
        for name, t in tables.items():
            rs = f", Rust {t['rust_agree']}/{t['cases']}" if t["rust_agree"] is not None else ""
            rs += f", TypeScript {t['ts_agree']}/{t['cases']}" if t["ts_agree"] is not None else ""
            print(f"  {name:<26} {t['cases']:>5} cases: Python {t['python_agree']}/{t['cases']}{rs}")
            for f in t["failures"]:
                print(f"      MISMATCH {f}")
        print(f"{'PASS' if ok else 'FAIL'}: {total} table cases on the VM ({vm.runs} VM runs)")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
