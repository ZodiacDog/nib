// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
// Inkwell · contributor: Korg (AI assistant)
// Stage 5: the Reflection Map, opt-in analytics, and Markdown / CSV exports. Integer arithmetic only.

import { windowLabel } from "./window.ts";
import * as P from "./policy.ts";
import { MODE_NAMES } from "./library.ts";
import type { Session, Turn } from "./engine.ts";
import { clauses, cpCompare, cpLength, scan } from "./text.ts";

const MAX_CLAIM = 200;
const div = (a: number, b: number): number => Math.floor(a / b);

function clip(text: string): string {
  return cpLength(text) <= MAX_CLAIM ? text : Array.from(text).slice(0, MAX_CLAIM - 3).join("") + "...";
}

/** Threads in view that were raised in 2+ entries and not touched in the last two: [concept, count, first, last]. */
export function unresolved(s: Session): Array<[string, number, number, number]> {
  const last = s.turns.length - 1;
  return s.ranked().filter((r) => r[1] >= 2 && r[3] <= last - 2);
}

export interface ReflectionMap {
  turns: number;
  window: string;
  top_concepts: Array<{ concept: string; turns: number }>;
  unresolved_threads: Array<{ concept: string; turns: number; last_turn: number }>;
  hedged_claims: string[];
  absolute_claims: string[];
  questions_you_asked: string[];
}

export function reflectionMap(s: Session): ReflectionMap {
  const lex = s.lib.lexicon;
  const hedged: string[] = [];
  const absolute: string[] = [];
  const questions: string[] = [];
  for (const turn of s.turns.slice(s.view.mapStart())) {
    for (const cl of clauses(turn.text)) {
      const text = clip(cl.text);
      if (scan(cl.tokens, lex.hedgeToks).length && !hedged.includes(text) && hedged.length < 6) hedged.push(text);
      if (scan(cl.tokens, lex.absoluteToks).length && !absolute.includes(text) && absolute.length < 6) absolute.push(text);
      if (cl.question && !questions.includes(text) && questions.length < 6) questions.push(text);
    }
  }
  return {
    turns: s.turns.length,
    window: s.window,
    top_concepts: s.ranked().slice(0, 8).map(([c, n]) => ({ concept: c, turns: n })),
    unresolved_threads: unresolved(s).slice(0, 5).map(([c, n, , last]) => ({ concept: c, turns: n, last_turn: last })),
    hedged_claims: hedged, absolute_claims: absolute, questions_you_asked: questions,
  };
}

export interface FamilyRow {
  family: string; uses: number; followed: number; avg_next_words: number; avg_next_new_concepts: number;
  stall_rate_pct: number; flow_rate_pct: number; sum_next_words: number; sum_next_new_concepts: number; stalls: number; flows: number;
}
interface TurnRow { index: number; words: number; new_concepts: number; revisits: number; hedges: number; absolutes: number; cadence: string; family: string }
export interface Analytics { summary: Record<string, unknown>; turns: TurnRow[]; families: FamilyRow[] }

export function analytics(s: Session): Analytics {
  const turns = s.turns;
  const rows: TurnRow[] = turns.map((t) => ({ index: t.index, words: t.analysis.wordCount, new_concepts: t.newConcepts.length,
    revisits: t.revisits.length, hedges: t.analysis.hedgeCount, absolutes: t.analysis.absoluteCount,
    cadence: P.CADENCE_NAMES[t.cadence], family: s.lib.families[t.family].key }));
  const sum = (part: TurnRow[], k: "words" | "new_concepts" | "revisits" | "hedges" | "absolutes"): number => part.reduce((n, r) => n + r[k], 0);
  const words = sum(rows, "words");
  const fresh = sum(rows, "new_concepts");
  const rev = sum(rows, "revisits");
  const half = div(rows.length, 2);
  const first = rows.slice(0, half);
  const second = rows.slice(half);
  const rate = (part: TurnRow[], k: "hedges" | "absolutes"): number => { const w = sum(part, "words"); return w ? div(sum(part, k) * 100, w) : 0; };
  const cadenceCounts: Record<string, number> = {};
  for (const n of P.CADENCE_NAMES) cadenceCounts[n] = 0;
  for (const r of rows) cadenceCounts[r.cadence] += 1;
  const fams: FamilyRow[] = [];
  for (const fam of s.lib.families) {
    const uses = turns.flatMap((t, i) => (t.family === fam.id ? [i] : []));
    if (!uses.length) continue;
    const nxt: Turn[] = uses.filter((i) => i + 1 < turns.length).map((i) => turns[i + 1]);
    const n = nxt.length;
    const sw = nxt.reduce((a, t) => a + t.analysis.wordCount, 0);
    const sc = nxt.reduce((a, t) => a + t.newConcepts.length, 0);
    const stalls = nxt.filter((t) => t.analysis.wordCount <= 3).length;
    const flows = nxt.filter((t) => t.cadence === P.FLOW).length;
    fams.push({ family: fam.key, uses: uses.length, followed: n, avg_next_words: n ? div(sw, n) : 0,
      avg_next_new_concepts: n ? div(sc, n) : 0, stall_rate_pct: n ? div(stalls * 100, n) : 0,
      flow_rate_pct: n ? div(flows * 100, n) : 0, sum_next_words: sw, sum_next_new_concepts: sc, stalls, flows });
  }
  return {
    summary: {
      turns: rows.length, words, avg_words: rows.length ? div(words, rows.length) : 0, unique_concepts: s.graph.size,
      revisit_rate_pct: fresh + rev ? div(rev * 100, fresh + rev) : 0,
      hedges: sum(rows, "hedges"), absolutes: sum(rows, "absolutes"),
      hedges_per_100_words_first_half: rate(first, "hedges"), hedges_per_100_words_second_half: rate(second, "hedges"),
      absolutes_per_100_words_first_half: rate(first, "absolutes"), absolutes_per_100_words_second_half: rate(second, "absolutes"),
      open_threads: unresolved(s).length, cadence_counts: cadenceCounts,
    },
    turns: rows, families: fams,
  };
}

export const CSV_COLUMNS = ["family", "uses", "followed", "avg_next_words", "avg_next_new_concepts", "stall_rate_pct", "flow_rate_pct"] as const;

export function familiesCsv(fams: Array<Record<string, unknown>>): string {
  return [CSV_COLUMNS.join(","), ...fams.map((f) => CSV_COLUMNS.map((c) => String(f[c])).join(","))].join("\n") + "\n";
}

export function markdown(s: Session, sessionId: string, created: string): string {
  const out = [`# Inkwell journal - ${sessionId}`, "", `Started: ${created}`, "", `> **Inkwell:** ${s.opener}`, ""];
  let ti = 0;
  for (const e of s.events) {
    if (e.type === "mode") {
      out.push(`*Switched to ${MODE_NAMES[e.mode]} mode.*`, "");
      continue;
    }
    if (e.type === "window") {
      out.push("*Context window: " + windowLabel(e.window) + ".*", "");
      continue;
    }
    const turn = s.turns[ti++];
    out.push(`**You:** ${turn.text}`, "", `> **Inkwell:** ${turn.reply}`, "");
  }
  const m = reflectionMap(s);
  out.push("---", "", "## Reflection Map", "", "Drawn only from what you wrote.", "");
  const section = (title: string, items: string[]): void => {
    out.push(`**${title}**`, "");
    if (items.length) out.push(...items.map((x) => `- ${x}`));
    else out.push("- (none yet)");
    out.push("");
  };
  section("What you kept coming back to", m.top_concepts.map((c) => `${c.concept} (${c.turns} turns)`));
  section("Threads you left open", m.unresolved_threads.map((c) => c.concept));
  section("Where you hedged", m.hedged_claims);
  section("Where you spoke in absolutes", m.absolute_claims);
  section("Questions you asked yourself", m.questions_you_asked);
  return out.join("\n");
}
