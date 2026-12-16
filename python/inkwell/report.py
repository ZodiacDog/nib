# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Inkwell · contributor: Korg (AI assistant)
"""Stage 5: the Reflection Map, opt-in analytics, and Markdown / CSV exports.

Everything here is computed from the user's own words and the aggregate turn numbers.
Integer arithmetic only, so every build reports the same numbers.
"""

from __future__ import annotations

from typing import Any

from . import policy as P
from .engine import Session
from .text import clauses, scan

MAX_CLAIM = 200


def _clip(text: str) -> str:
    return text if len(text) <= MAX_CLAIM else text[:MAX_CLAIM - 3] + "..."


def unresolved(session: Session) -> list[tuple[str, int, int, int]]:
    """Threads in view that were raised in 2+ entries and not touched in the last two."""
    last = len(session.turns) - 1
    return [r for r in session.ranked() if r[1] >= 2 and r[3] <= last - 2]


def reflection_map(session: Session) -> dict[str, Any]:
    lex = session.lib.lexicon
    hedged: list[str] = []
    absolute: list[str] = []
    questions: list[str] = []
    for turn in session.turns[session.view.map_start():]:
        for cl in clauses(turn.text):
            text = _clip(cl.text)
            if scan(cl.tokens, lex.hedge_toks) and text not in hedged and len(hedged) < 6:
                hedged.append(text)
            if scan(cl.tokens, lex.absolute_toks) and text not in absolute and len(absolute) < 6:
                absolute.append(text)
            if cl.question and text not in questions and len(questions) < 6:
                questions.append(text)
    return {
        "turns": len(session.turns),
        "window": session.window,
        "top_concepts": [{"concept": c, "turns": n} for c, n, _, _ in session.ranked()[:8]],
        "unresolved_threads": [{"concept": c, "turns": n, "last_turn": last}
                               for c, n, _, last in unresolved(session)[:5]],
        "hedged_claims": hedged,
        "absolute_claims": absolute,
        "questions_you_asked": questions,
    }


def _per100(count: int, words: int) -> int:
    return count * 100 // words if words else 0


def analytics(session: Session) -> dict[str, Any]:
    turns = session.turns
    rows: list[dict[str, Any]] = [{"index": t.index, "words": t.analysis.word_count, "new_concepts": len(t.new_concepts),
             "revisits": len(t.revisits), "hedges": t.analysis.hedge_count,
             "absolutes": t.analysis.absolute_count, "cadence": P.CADENCE_NAMES[t.cadence],
             "family": session.lib.families[t.family].key} for t in turns]
    words = sum(r["words"] for r in rows)
    new = sum(r["new_concepts"] for r in rows)
    rev = sum(r["revisits"] for r in rows)
    half = len(rows) // 2
    first, second = rows[:half], rows[half:]

    def rate(part: list[dict[str, Any]], key: str) -> int:
        return _per100(sum(r[key] for r in part), sum(r["words"] for r in part))

    cadence_counts = {name: 0 for name in P.CADENCE_NAMES}
    for r in rows:
        cadence_counts[r["cadence"]] += 1
    fams: list[dict[str, Any]] = []
    for fam in session.lib.families:
        uses = [i for i, t in enumerate(turns) if t.family == fam.id]
        if not uses:
            continue
        nxt = [turns[i + 1] for i in uses if i + 1 < len(turns)]
        n = len(nxt)
        fams.append({
            "family": fam.key, "uses": len(uses), "followed": n,
            "avg_next_words": sum(t.analysis.word_count for t in nxt) // n if n else 0,
            "avg_next_new_concepts": sum(len(t.new_concepts) for t in nxt) // n if n else 0,
            "stall_rate_pct": sum(1 for t in nxt if t.analysis.word_count <= 3) * 100 // n if n else 0,
            "flow_rate_pct": sum(1 for t in nxt if t.cadence == P.FLOW) * 100 // n if n else 0,
            "sum_next_words": sum(t.analysis.word_count for t in nxt),
            "sum_next_new_concepts": sum(len(t.new_concepts) for t in nxt),
            "stalls": sum(1 for t in nxt if t.analysis.word_count <= 3),
            "flows": sum(1 for t in nxt if t.cadence == P.FLOW),
        })
    return {
        "summary": {
            "turns": len(rows), "words": words, "avg_words": words // len(rows) if rows else 0,
            "unique_concepts": len(session.graph),
            "revisit_rate_pct": rev * 100 // (new + rev) if new + rev else 0,
            "hedges": sum(r["hedges"] for r in rows), "absolutes": sum(r["absolutes"] for r in rows),
            "hedges_per_100_words_first_half": rate(first, "hedges"),
            "hedges_per_100_words_second_half": rate(second, "hedges"),
            "absolutes_per_100_words_first_half": rate(first, "absolutes"),
            "absolutes_per_100_words_second_half": rate(second, "absolutes"),
            "open_threads": len(unresolved(session)),
            "cadence_counts": cadence_counts,
        },
        "turns": rows,
        "families": fams,
    }


def families_csv(fams: list[dict[str, Any]]) -> str:
    cols = ["family", "uses", "followed", "avg_next_words", "avg_next_new_concepts",
            "stall_rate_pct", "flow_rate_pct"]
    lines = [",".join(cols)] + [",".join(str(f[c]) for c in cols) for f in fams]
    return "\n".join(lines) + "\n"


def window_label(window: str) -> str:
    return "this whole session" if window == "open" else f"{int(window):,} words"


def markdown(session: Session, session_id: str, created: str) -> str:
    from .library import MODE_NAMES
    out = [f"# Inkwell journal - {session_id}", "", f"Started: {created}", "",
           f"> **Inkwell:** {session.opener}", ""]
    mode = session.start_mode
    ti = 0
    for e in session.events:
        if e["type"] == "mode":
            mode = e["mode"]
            out += [f"*Switched to {MODE_NAMES[mode]} mode.*", ""]
            continue
        if e["type"] == "window":
            out += [f"*Context window: {window_label(str(e['window']))}.*", ""]
            continue
        turn = session.turns[ti]
        ti += 1
        out += [f"**You:** {turn.text}", "", f"> **Inkwell:** {turn.reply}", ""]
    m = reflection_map(session)
    out += ["---", "", "## Reflection Map", "", "Drawn only from what you wrote.", ""]

    def section(title: str, items: list[str]) -> None:
        out.append(f"**{title}**")
        out.append("")
        out.extend(f"- {x}" for x in items) if items else out.append("- (none yet)")
        out.append("")

    section("What you kept coming back to", [f"{c['concept']} ({c['turns']} turns)" for c in m["top_concepts"]])
    section("Threads you left open", [f"{c['concept']}" for c in m["unresolved_threads"]])
    section("Where you hedged", m["hedged_claims"])
    section("Where you spoke in absolutes", m["absolute_claims"])
    section("Questions you asked yourself", m["questions_you_asked"])
    return "\n".join(out)
