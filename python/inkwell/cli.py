# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Inkwell · contributor: Korg (AI assistant)
"""The Inkwell command line: an interactive journal, plus serve / open / list / replay / export."""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections.abc import Callable
from typing import Any

from . import __version__, report, storage
from . import policy as P
from .app import Journal
from .cadence import CadenceMeter, latency_only
from .engine import Session
from .library import MODE_NAMES, Library
from .text import tokenize

HELP = """Just write, and press Enter. Inkwell asks back. Commands:
  /save            save now (your session keeps going)
  /mode NAME       switch listening mode: mirror, feynman or flesh_out
  /map             your Reflection Map: what you kept coming back to
  /settings        see settings;  /set NAME on|off  to change one
  /window 300|1000|open   how far back Inkwell looks (your journal keeps everything)
  /analytics       session insights (when 'Keep session insights' is on)
  /export md|json  write this session to a file in the current folder
  /new             start a fresh session
  /help            this help;  /quit  save and leave"""


def now_ms() -> int:
    return time.monotonic_ns() // 1_000_000


def read_line_raw(prompt: str) -> tuple[str, dict[str, int]]:
    """Read one line with the terminal in non-canonical mode, measuring only key timing."""
    import termios
    import tty

    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    sys.stdout.write(prompt)
    sys.stdout.flush()
    meter = CadenceMeter(now_ms())
    buf: list[str] = []
    raw = b""
    try:
        tty.setcbreak(fd)
        new = termios.tcgetattr(fd)
        new[3] &= ~termios.ECHO
        termios.tcsetattr(fd, termios.TCSANOW, new)
        while True:
            import os
            raw += os.read(fd, 1)
            try:
                ch = raw.decode("utf-8")
            except UnicodeDecodeError:
                if len(raw) < 4:
                    continue
                ch = "?"
            raw = b""
            if ch in ("\r", "\n"):
                break
            if ch == "\x04" and not buf:
                raise EOFError
            if ch == "\x03":
                raise KeyboardInterrupt
            if ch in ("\x7f", "\x08"):
                meter.key(now_ms(), correction=True)
                if buf:
                    buf.pop()
                    sys.stdout.write("\b \b")
            elif ch == "\x1b":  # arrow keys and other escape sequences are ignored
                os.read(fd, 2)
            elif ch >= " ":
                meter.key(now_ms())
                buf.append(ch)
                sys.stdout.write(ch)
            sys.stdout.flush()
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)
        sys.stdout.write("\n")
    text = "".join(buf)
    return text, meter.finish(now_ms(), len(tokenize(text)))


def make_reader(journal: Journal) -> Callable[[str], tuple[str, dict[str, int] | None]]:
    def read(prompt: str) -> tuple[str, dict[str, int] | None]:
        if not journal.settings.get("cadence_sensing"):
            return input(prompt), None
        if sys.stdin.isatty():
            try:
                return read_line_raw(prompt)
            except ImportError:  # no termios (Windows): fall back to latency only
                pass
        start = now_ms()
        line = input(prompt)
        return line, latency_only(start, now_ms())
    return read


def print_map(journal: Journal) -> None:
    m = report.reflection_map(journal.session)
    print("\nReflection Map (drawn only from what you wrote)")
    print("  You kept coming back to: " + (", ".join(f"{c['concept']} ({c['turns']})" for c in m["top_concepts"]) or "-"))
    print("  Threads left open:       " + (", ".join(c["concept"] for c in m["unresolved_threads"]) or "-"))
    for title, key in (("Where you hedged", "hedged_claims"), ("Where you spoke in absolutes", "absolute_claims"),
                       ("Questions you asked", "questions_you_asked")):
        print(f"  {title}:")
        for item in m[key] or ["-"]:
            print(f"    - {item}")
    print()


def print_analytics(journal: Journal) -> None:
    if not journal.settings.get("analytics_mode"):
        print("Session insights are off. Turn them on with: /set analytics_mode on")
        return
    a = report.analytics(journal.session)
    s = a["summary"]
    print(f"\nThis session: {s['turns']} entries, {s['words']} words, {s['unique_concepts']} ideas, "
          f"{s['revisit_rate_pct']}% of mentions returned to an earlier idea, {s['open_threads']} open threads.")
    print(f"Hedging per 100 words: {s['hedges_per_100_words_first_half']} early -> "
          f"{s['hedges_per_100_words_second_half']} later.")
    if journal.settings.get("cadence_sensing"):
        print("Rhythm: " + ", ".join(f"{k.lower()} {v}" for k, v in s["cadence_counts"].items() if v))
    print("Which kinds of questions drew you out (average words in your next entry):")
    for f in a["families"]:
        print(f"  {f['family']:<20} used {f['uses']:>2}  next-entry words {f['avg_next_words']:>3}  "
              f"stalls {f['stall_rate_pct']}%")
    store = storage.load_analytics_store()
    if store["sessions"]:
        print(f"Saved insights cover {len(store['sessions'])} session(s); export with: inkwell analytics --csv")
    print()


def print_settings(journal: Journal) -> None:
    print()
    for key, label in storage.SETTING_LABELS.items():
        state = "on " if journal.settings.get(key) else "off"
        print(f"  [{state}] {key:<19} {label}: {storage.SETTING_HELP[key]}")
    w = journal.session.window
    print(f"  [{w:>4}] context_window      {storage.WINDOW_LABEL}: {storage.WINDOW_HELP}")
    print("\nChange one with: /set NAME on|off   or   /window 300|1000|open\n")


def show_badge(journal: Journal, turn: Any) -> None:
    b = journal.badge(turn)
    if b:
        print(f"  (what Inkwell noticed: {b['pause_before_start_ms'] // 1000}s before you started, "
              f"{b['typing_wpm']} wpm, {b['edit_ratio_pct']}% corrections, {b['burst_pause_count']} long pauses, "
              f"length {b['length_vs_usual_pct']}% of usual -> {b['state'].lower()})")


YES_NO = ("", "y", "yes", "n", "no")


def resume_answer(answer: str) -> tuple[bool, str | None]:
    """Read the answer to "Continue it? [Y/n]".

    Returns (continue the unfinished session, a line to use as the first entry or None).
    Only "n"/"no" starts fresh. Anything that is not a yes/no answer is kept as the first
    entry of the resumed session, so a sentence typed at the question is never lost.
    """
    a = answer.strip().lower()
    if a in ("n", "no"):
        return False, None
    return True, None if a in YES_NO else answer.strip()


def interactive(journal: Journal, opener: str, first_line: str | None = None) -> int:
    read = make_reader(journal)
    where = "autosaved after every reply" if journal.settings.get("auto_save_journal") else "saved when you type /save"
    print(f"Inkwell {__version__} - {MODE_NAMES[journal.session.mode]} mode. Your entry is {where}. /help for commands.\n")
    print(f"Inkwell: {opener}\n")
    while True:
        try:
            if first_line is not None:
                line, signals, first_line = first_line, None, None
                print(f"> {line}")
            else:
                line, signals = read("> ")
        except EOFError:
            line, signals = "/quit", None
        except KeyboardInterrupt:
            print()
            line, signals = "/quit", None
        text = line.strip()
        if not text:
            continue
        if text.startswith("/"):
            parts = text.split()
            cmd, args = parts[0].lower(), parts[1:]
            if cmd in ("/quit", "/exit", "/q"):
                if journal.unsaved() and not journal.settings.get("auto_save_journal"):
                    try:
                        ans = input("Save before leaving? [Y/n] ").strip().lower()
                    except (EOFError, KeyboardInterrupt):
                        ans = "y"
                    paths = journal.close(save=ans != "n")
                else:
                    paths = journal.close(save=bool(journal.session.events))
                if paths:
                    print(f"Saved. Journal: {paths['markdown']}")
                print("Take care.")
                return 0
            if cmd == "/save":
                paths = journal.save()
                print(f"Saved (still writing). Journal: {paths['markdown']}\n")
            elif cmd == "/help":
                print(HELP + "\n")
            elif cmd == "/mode":
                if not args or args[0].lower().replace("-", "_") not in P.MODES:
                    print("Modes: mirror (reflects back), feynman (test your understanding), "
                          "flesh_out (develop an idea). Example: /mode feynman\n")
                    continue
                mode = args[0].lower().replace("-", "_")
                opener = journal.set_mode(mode)
                print(f"{MODE_NAMES[mode]} mode.\nInkwell: {opener}\n")
            elif cmd == "/map":
                print_map(journal)
            elif cmd == "/settings":
                print_settings(journal)
            elif cmd == "/set":
                if len(args) != 2 or args[0] not in storage.DEFAULT_SETTINGS or args[1] not in ("on", "off"):
                    print("Usage: /set NAME on|off   (see /settings)\n")
                    continue
                journal.set_setting(args[0], args[1] == "on")
                read = make_reader(journal)
                print(f"{args[0]} is now {args[1]}.\n")
            elif cmd == "/window":
                if not args or args[0].lower() not in storage.WINDOW_OPTIONS:
                    print(f"Context window is {journal.session.window}. {storage.WINDOW_HELP}\n"
                          "Usage: /window 300|1000|open\n")
                    continue
                journal.set_window(args[0].lower())
                print(f"Inkwell now looks at {report.window_label(journal.session.window)}. "
                      "Your journal still keeps every word.\n")
            elif cmd == "/analytics":
                print_analytics(journal)
            elif cmd == "/export":
                fmt = args[0] if args else "md"
                name = f"inkwell-{journal.id}.{'md' if fmt == 'md' else 'json'}"
                body = (report.markdown(journal.session, journal.id, journal.created) if fmt == "md"
                        else json.dumps(journal.to_dict(), indent=2, ensure_ascii=False))
                with open(name, "w", encoding="utf-8") as handle:
                    handle.write(body + "\n")
                print(f"Wrote {name}\n")
            elif cmd == "/new":
                if journal.session.events:
                    journal.close(save=True)
                print(f"Inkwell: {journal.new(journal.session.mode)}\n")
            else:
                print("Unknown command. /help lists them.\n")
            continue
        turn = journal.turn(text, signals)
        show_badge(journal, turn)
        print(f"Inkwell: {turn.reply}\n")


def replay_script(lib: Library, script: dict[str, Any], decider: P.Decider | None = None) -> dict[str, Any]:
    """Run a scripted session and return every decision (used by the cross-language parity suite)."""
    s = Session(lib, int(script["seed"]), str(script.get("mode", "mirror")), decider,
                str(script.get("window", storage.DEFAULT_WINDOW)))
    out_turns: list[dict[str, Any]] = []
    for step in script["steps"]:
        if "mode" in step:
            s.set_mode(str(step["mode"]))
            continue
        if "window" in step:
            s.set_window(str(step["window"]))
            continue
        t = s.turn(str(step["text"]), step.get("signals"))
        out_turns.append({"index": t.index, "mode": t.mode, "cadence": P.CADENCE_NAMES[t.cadence],
                          "family": lib.families[t.family].key, "template": t.template.id,
                          "reply": t.reply, "concept": t.concept, "thread": t.thread,
                          "scrawl": t.scrawl})
    return {"opener": s.opener, "turns": out_turns, "map": report.reflection_map(s),
            "analytics": report.analytics(s)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="inkwell", description="Inkwell: a journal that asks back.")
    ap.add_argument("--version", action="version", version=f"inkwell {__version__}")
    ap.add_argument("--library", help="path to prompts.json (default: the bundled library)")
    sub = ap.add_subparsers(dest="cmd")
    p_new = sub.add_parser("new", help="start a fresh session")
    p_new.add_argument("--mode", default="mirror", choices=P.MODES)
    p_open = sub.add_parser("open", help="continue a saved session (id or path)")
    p_open.add_argument("session")
    sub.add_parser("list", help="list saved sessions")
    p_serve = sub.add_parser("serve", help="open the local web journal on 127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8765)
    p_serve.add_argument("--no-browser", action="store_true")
    p_rep = sub.add_parser("replay", help="replay a scripted session and print every decision as JSON")
    p_rep.add_argument("script")
    p_exp = sub.add_parser("export", help="export a saved session")
    p_exp.add_argument("session")
    p_exp.add_argument("--format", choices=("md", "json"), default="md")
    p_an = sub.add_parser("analytics", help="show or export saved session insights")
    p_an.add_argument("--csv", action="store_true")
    p_set = sub.add_parser("settings", help="show or change settings")
    p_set.add_argument("name", nargs="?")
    p_set.add_argument("value", nargs="?", choices=("on", "off", *storage.WINDOW_OPTIONS))
    sub.add_parser("library", help="library statistics")
    args = ap.parse_args(argv)
    lib = Library.load(args.library)

    if args.cmd == "replay":
        with open(args.script, encoding="utf-8") as handle:
            script = json.load(handle)
        print(json.dumps(replay_script(lib, script), ensure_ascii=False, sort_keys=True))
        return 0
    if args.cmd == "library":
        print(f"{len(lib.families)} move families, {lib.template_count()} templates")
        for fam in lib.families:
            print(f"  {fam.id:>2} {fam.key:<20} {len(fam.templates):>3}  {fam.purpose}")
        return 0
    if args.cmd == "list":
        sessions = storage.list_sessions()
        if not sessions:
            print("No saved sessions yet.")
        for s in sessions:
            print(f"{s['id']}  {s['status']:<6} {s['turns']:>3} entries  {s['mode']:<9} {s['preview']}")
        return 0
    if args.cmd == "export":
        j = Journal(lib)
        j.open(args.session)
        if args.format == "md":
            print(report.markdown(j.session, j.id, j.created))
        else:
            print(json.dumps(j.to_dict(), indent=2, ensure_ascii=False))
        return 0
    if args.cmd == "analytics":
        store = storage.load_analytics_store()
        fams = storage.aggregate_families(store)
        if args.csv:
            sys.stdout.write(report.families_csv(fams))
        else:
            print(f"{len(store['sessions'])} session(s) in {storage.analytics_path()}")
            for f in fams:
                print(f"  {f['family']:<20} used {f['uses']:>3}  next-entry words {f['avg_next_words']:>3}  "
                      f"stalls {f['stall_rate_pct']}%  flow {f['flow_rate_pct']}%")
        return 0
    if args.cmd == "settings":
        settings = storage.load_settings()
        if args.name == "context_window":
            if args.value not in storage.WINDOW_OPTIONS:
                print("Usage: inkwell settings context_window 300|1000|open")
                return 2
            storage.save_window(args.value)
        elif args.name:
            if args.name not in storage.DEFAULT_SETTINGS or args.value not in ("on", "off"):
                print("Usage: inkwell settings NAME on|off   or   inkwell settings context_window 300|1000|open")
                return 2
            settings[args.name] = args.value == "on"
            storage.save_settings(settings)
        for key, label in storage.SETTING_LABELS.items():
            print(f"[{'on ' if settings[key] else 'off'}] {key:<19} {label}: {storage.SETTING_HELP[key]}")
        print(f"[{storage.load_window():>4}] context_window      {storage.WINDOW_LABEL}: {storage.WINDOW_HELP}")
        return 0
    if args.cmd == "serve":
        from .web import serve
        return serve(lib, args.port, open_browser=not args.no_browser)

    journal = Journal(lib)
    if args.cmd == "open":
        journal.open(args.session)
        opener = "Welcome back. Pick up wherever you like."
    elif args.cmd == "new":
        opener = journal.new(args.mode)
    else:
        opener = journal.session.opener
        pending = journal.unfinished()
        if pending and sys.stdin.isatty():
            last = pending[0]
            ans = input(f"You have an unfinished entry from {last['updated'][:16].replace('T', ' ')} "
                        f"({last['turns']} entries). Continue it? [Y/n] ")
            carry_on, first_line = resume_answer(ans)
            if carry_on:
                journal.open(last["id"])
                opener = "Welcome back. Pick up wherever you like."
            return interactive(journal, opener, first_line)
    return interactive(journal, opener)


if __name__ == "__main__":
    raise SystemExit(main())
