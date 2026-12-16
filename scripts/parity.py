# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Inkwell · contributor: Korg (AI assistant)
#!/usr/bin/env python3
"""The cross-language parity suite: Python, Rust, TypeScript and the SCRAWL edition must agree.

  python3 scripts/parity.py [--rust rust/target/release/inkwell-rs] [--skip-scrawl] [--json]

Three checks, each across every build that is available:
  1. replay  - every script in parity/sessions is replayed by each build and must equal parity/golden
               byte for byte after JSON parsing (every move, template, thread, map, window and analytics).
  2. tables  - scrawl/check_scrawl.py runs the five SCRAWL programs on the rosetta VM over their full
               test domains and compares each answer with Python, Rust and TypeScript (needs ROSETTA).
  3. interop - a session written by each build's interactive CLI (with /window and /mode changes) is
               exported to Markdown and JSON by every build; all exports of one file must be identical (the
               JSON "app" and "updated" stamps excepted: they record which build exported it and when).
Exit status 0 only when every check that ran passed; missing builds are reported, never silently passed.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
PY = [sys.executable, "-m", "inkwell"]
TS = ["node", str(ROOT / "ts" / "src" / "node" / "cli.ts")]
SCRAWL = [sys.executable, str(ROOT / "scrawl" / "inkwell_scrawl.py")]
LINES = [
    "I keep starting the garden plan and then stalling on the fence line.",
    "/window 300",
    "The fence matters because the goats got into the beans last spring.",
    "/mode feynman",
    "Explain it simply: posts every eight feet, wire tight, gate on the south side.",
    "/window open",
    "The south gate is where the water line runs, so the fence and the water belong together.",
    "/save",
    "/quit",
]
STAMPS = ("app", "updated")


def env(home: Path | None = None) -> dict[str, str]:
    e = dict(os.environ)
    e["PYTHONPATH"] = str(ROOT / "python") + os.pathsep + e.get("PYTHONPATH", "")
    if home is not None:
        e["INKWELL_HOME"] = str(home)
    return e


def run(cmd: list[str], *, home: Path | None = None, stdin: str | None = None) -> str:
    out = subprocess.run(cmd, input=stdin, capture_output=True, text=True, encoding="utf-8",
                         env=env(home), cwd=ROOT, timeout=900, check=False)
    if out.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd[:3])} exited {out.returncode}: {out.stderr.strip()[-400:]}")
    return out.stdout


def check_replay(builds: dict[str, list[str]]) -> dict[str, Any]:
    scripts = sorted((ROOT / "parity" / "sessions").glob("*.json"))
    res: dict[str, Any] = {}
    for name, cmd in builds.items():
        t0 = time.perf_counter()
        ok, bad = 0, []
        for s in scripts:
            want = json.loads((ROOT / "parity" / "golden" / s.name).read_text(encoding="utf-8"))
            got = json.loads(run([*cmd, "replay", str(s)]))
            if got == want:
                ok += 1
            else:
                bad.append(s.stem)
        turns = sum(len(json.loads((ROOT / "parity" / "golden" / s.name).read_text(encoding="utf-8"))["turns"])
                    for s in scripts)
        res[name] = {"sessions": len(scripts), "match": ok, "turns": turns, "mismatches": bad,
                     "seconds": round(time.perf_counter() - t0, 2)}
    return res


def check_tables(rust: str | None) -> dict[str, Any]:
    cmd = [sys.executable, str(ROOT / "scrawl" / "check_scrawl.py"), "--json", "--ts", TS[1]]
    if rust:
        cmd += ["--rust", rust]
    data: dict[str, Any] = json.loads(run(cmd))
    return data


def check_interop(builds: dict[str, list[str]]) -> dict[str, Any]:
    res: dict[str, Any] = {}
    stdin = "\n".join(LINES) + "\n"
    for writer, wcmd in builds.items():
        home = Path(tempfile.mkdtemp(prefix=f"inkwell-parity-{writer}-"))
        try:
            run([*wcmd, "new"], home=home, stdin=stdin)
            files = sorted((home / "sessions").glob("*.json"))
            if len(files) != 1:
                res[writer] = {"ok": False, "error": f"expected one saved session, found {len(files)}"}
                continue
            session = json.loads(files[0].read_text(encoding="utf-8"))
            exports: dict[str, dict[str, str]] = {}
            for reader, rcmd in builds.items():
                exports[reader] = {f: run([*rcmd, "export", str(files[0]), "--format", f], home=home)
                                   for f in ("md", "json")}
            md_same = len({e["md"] for e in exports.values()}) == 1
            # "app" and "updated" name the build that wrote the export and when; everything else must match
            js_same = len({json.dumps({k: v for k, v in json.loads(e["json"]).items() if k not in STAMPS},
                                      sort_keys=True) for e in exports.values()}) == 1
            windows = [e.get("window") for e in session.get("events", []) if e.get("type") == "window"]
            res[writer] = {"ok": md_same and js_same and windows == ["300", "open"] and len(session["events"]) >= 6,
                           "entries": sum(1 for e in session.get("events", []) if e.get("type") == "turn"),
                           "window_events": windows, "markdown_identical": md_same, "json_identical": js_same,
                           "readers": list(exports)}
        finally:
            shutil.rmtree(home, ignore_errors=True)
    return res


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rust", default=str(ROOT / "rust" / "target" / "release" / "inkwell-rs"))
    ap.add_argument("--skip-scrawl", action="store_true", help="skip the SCRAWL replay and VM tables")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    rust = args.rust if Path(args.rust).is_file() else None
    have_vm = bool(os.environ.get("ROSETTA") or shutil.which("rosetta")) and not args.skip_scrawl
    clis: dict[str, list[str]] = {"python": PY, "typescript": TS}
    if rust:
        clis["rust"] = [rust]
    replayers = dict(clis)
    if have_vm:
        replayers["scrawl"] = SCRAWL
    report: dict[str, Any] = {"missing": [n for n, ok in (("rust", rust), ("scrawl", have_vm)) if not ok]}
    report["replay"] = check_replay(replayers)
    report["tables"] = check_tables(rust) if have_vm else None
    report["interop"] = check_interop(clis)

    ok = all(r["match"] == r["sessions"] for r in report["replay"].values())
    ok = ok and (report["tables"] is None or bool(report["tables"].get("ok")))
    ok = ok and all(r["ok"] for r in report["interop"].values())
    report["pass"] = ok
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for name, r in report["replay"].items():
            print(f"replay   {name:<11} {r['match']}/{r['sessions']} sessions ({r['turns']} turns) "
                  f"match golden in {r['seconds']} s" + (f"  MISMATCH {r['mismatches']}" if r["mismatches"] else ""))
        if report["tables"] is not None:
            for name, t in report["tables"]["tables"].items():
                print(f"tables   {name:<26} {t['cases']:>5} cases on the VM: Python {t['python_agree']}, "
                      f"Rust {t['rust_agree']}, TypeScript {t['ts_agree']}")
        for name, r in report["interop"].items():
            print(f"interop  written by {name:<11} {'ok' if r['ok'] else 'FAIL'}  {r}")
        if report["missing"]:
            print(f"not run: {', '.join(report['missing'])} (build Rust / set ROSETTA to include them)")
        print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
