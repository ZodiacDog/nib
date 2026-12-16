# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Inkwell · contributor: Korg (AI assistant)
#!/usr/bin/env python3
"""Inkwell, SCRAWL edition: every decision is made by SCRAWL programs on the rosetta 1.4.0 VM.

  python3 scrawl/inkwell_scrawl.py                 # an interactive journal (same commands as 'inkwell')
  python3 scrawl/inkwell_scrawl.py replay SCRIPT   # the parity replay format, decided by SCRAWL

SCRAWL is a register machine with no strings, so the Python host reads the text, keeps the journal
and fills the templates; it also keeps the context-window index (300 / 1,000 words or Open), because
counting words needs text. The five integer decisions that steer the conversation - the cadence state,
the wrap-up guard, the next move, which template, and whether a concept may come back as a dropped
thread - are computed by cadence_classifier.scrawl, fatigue_guard.scrawl, move_policy.scrawl,
template_pick.scrawl and thread_gate.scrawl.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "python"))
sys.path.insert(0, str(HERE))

from inkwell import policy as P  # noqa: E402
from inkwell.app import Journal  # noqa: E402
from inkwell.cli import interactive, replay_script, resume_answer  # noqa: E402
from inkwell.library import Library  # noqa: E402
from scrawl_vm import VM, RosettaMissingError  # noqa: E402


class ScrawlDecider(P.Decider):
    def __init__(self, vm: VM) -> None:
        self.vm = vm

    def cadence(self, inputs: list[int]) -> int:
        return self.vm.call("cadence_classifier.scrawl", inputs)[0]

    def guard(self, inputs: list[int]) -> int:
        return self.vm.call("fatigue_guard.scrawl", inputs)[0]

    def policy(self, inputs: list[int]) -> int:
        return self.vm.call("move_policy.scrawl", inputs)[0]

    def pick(self, r: int, n: int) -> int:
        return self.vm.call("template_pick.scrawl", [r, n])[0]

    def thread_gate(self, inputs: list[int]) -> int:
        return self.vm.call("thread_gate.scrawl", inputs)[0]


def main(argv: list[str]) -> int:
    try:
        vm = VM()
    except RosettaMissingError as exc:
        print(exc, file=sys.stderr)
        return 2
    lib = Library.load(HERE.parent / "library" / "prompts.json")
    decider = ScrawlDecider(vm)
    if argv[:1] == ["replay"] and len(argv) == 2:
        script = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
        print(json.dumps(replay_script(lib, script, decider), ensure_ascii=False, sort_keys=True))
        return 0
    if argv:
        print(__doc__)
        return 2
    journal = Journal(lib, decider=decider)
    print("(SCRAWL edition: every move is decided on the rosetta VM)")
    opener = journal.session.opener
    first_line = None
    pending = journal.unfinished()
    if pending and sys.stdin.isatty():  # same resume offer as 'inkwell'
        last = pending[0]
        try:
            ans = input(f"You have an unfinished entry from {last['updated'][:16].replace('T', ' ')} "
                        f"({last['turns']} entries). Continue it? [Y/n] ")
        except (EOFError, KeyboardInterrupt):
            ans = "n"
            print()
        carry_on, first_line = resume_answer(ans)
        if carry_on:
            journal.open(last["id"])
            opener = "Welcome back. Pick up wherever you like."
    return interactive(journal, opener, first_line)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
