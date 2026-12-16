# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Inkwell · contributor: Korg (AI assistant)
"""Run Inkwell's SCRAWL decision programs on the real rosetta 1.4.0 VM.

The host renders the program's '# @inputs-begin' block with compare-and-swap lines (SCRAWL has
no immediate load), runs 'rosetta run', and reads the 'yielded: [...]' line.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent

# program -> (input registers, number of yields)
PROGRAMS: dict[str, list[str]] = {
    "cadence_classifier.scrawl": ["R1", "R2", "R3", "R4", "R5", "R6", "R7", "R8"],
    "fatigue_guard.scrawl": ["R1", "R2", "R3", "R4", "R5"],
    "move_policy.scrawl": ["R1", "R2", "R3", "R4", "R5", "R6", "R7", "R8", "R11", "R12", "R13", "R14", "R15"],
    "template_pick.scrawl": ["R1", "R2"],
    "thread_gate.scrawl": ["R1", "R2", "R3", "R4", "R5"],
}


class RosettaMissingError(RuntimeError):
    pass


def find_rosetta() -> str:
    env = os.environ.get("ROSETTA")
    if env and os.path.isfile(env):
        return env
    found = shutil.which("rosetta")
    if not found:
        raise RosettaMissingError("rosetta 1.4.0 not found: install it with\n  cargo install --git "
                             "https://github.com/ZodiacDog/SCRAWL-v1.1 --tag v1.4.0 --bin rosetta\n"
                             "or set ROSETTA to its path")
    return found


def run(rosetta: str, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([rosetta, *args], capture_output=True, text=True, timeout=60, check=False)


def yielded(output: str) -> list[int]:
    match = re.search(r"yielded: \[(.*?)\]", output)
    return [int(x) for x in match.group(1).split(",") if x.strip()] if match else []


def render_inputs(source: str, registers: list[str], values: list[int] | tuple[int, ...]) -> str:
    lines = source.split("\n")
    start, end = lines.index("# @inputs-begin"), lines.index("# @inputs-end")
    sets = [f"R9 = state.compare_and_swap({reg}, expected=0, new={val})"
            for reg, val in zip(registers, values, strict=True) if val]
    return "\n".join(lines[: start + 1] + sets + lines[end:])


class VM:
    """Runs the five programs with a cache (the same inputs always give the same yields)."""

    def __init__(self, rosetta: str | None = None) -> None:
        self.rosetta = rosetta or find_rosetta()
        self.sources = {name: (HERE / name).read_text(encoding="utf-8") for name in PROGRAMS}
        self.cache: dict[tuple[str, tuple[int, ...]], list[int]] = {}
        self.runs = 0

    def call(self, program: str, values: list[int] | tuple[int, ...]) -> list[int]:
        key = (program, tuple(values))
        if key in self.cache:
            return self.cache[key]
        src = render_inputs(self.sources[program], PROGRAMS[program], tuple(values))
        with tempfile.NamedTemporaryFile("w", suffix=".scrawl", delete=False, encoding="utf-8") as tmp:
            tmp.write(src)
        try:
            result = run(self.rosetta, "run", tmp.name)
        finally:
            os.unlink(tmp.name)
        self.runs += 1
        if result.returncode != 0 or "halted: true" not in result.stdout:
            raise RuntimeError(f"{program} {values} did not halt cleanly: {result.stdout} {result.stderr}")
        out = yielded(result.stdout)
        self.cache[key] = out
        return out
