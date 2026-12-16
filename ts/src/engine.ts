// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
// Inkwell · contributor: Korg (AI assistant)
// The deterministic Inkwell engine: analyzer -> cadence -> policy -> library -> journal state (SPEC 2-7).
// No wall clock and no randomness enter a decision. Resume = replaying the saved events.

import * as P from "./policy.ts";
import type { Library, Template } from "./library.ts";
import { type Analysis, analyze, cpCompare } from "./text.ts";
import { checkWindow, ContextView, DEFAULT_WINDOW, type Window } from "./window.ts";

export const SIGNAL_KEYS = ["pause_before_start_ms", "typing_wpm", "edit_ratio_pct", "burst_pause_count"] as const;
export type Signals = Record<(typeof SIGNAL_KEYS)[number], number>;
export type Event =
  | { type: "mode"; mode: P.Mode }
  | { type: "window"; window: Window }
  | { type: "turn"; mode: P.Mode; text: string; signals?: Signals; reply: string; family: string; template: string; cadence: string };

/** Same as Python's int(): whole numbers, integer strings and booleans; anything else is 0. */
function toInt(v: unknown): number {
  if (typeof v === "boolean") return v ? 1 : 0;
  if (typeof v === "number") return Number.isFinite(v) ? Math.trunc(v) : 0;
  if (typeof v === "string" && /^\s*[+-]?[0-9]+(_[0-9]+)*\s*$/.test(v)) return Number.parseInt(v.replaceAll("_", ""), 10);
  return 0;
}

/** Keep only the four aggregate numbers, as non-negative integers. Anything else is dropped. */
export function cleanSignals(raw: unknown): Signals | null {
  if (raw === null || raw === undefined || typeof raw !== "object") return null;
  const r = raw as Record<string, unknown>;
  const out = {} as Signals;
  for (const k of SIGNAL_KEYS) out[k] = Math.max(0, Math.min(toInt(r[k] ?? 0), 10_000_000));
  return out;
}

/** Slot text is lowercase; write the pronoun I as a capital (i -> I, i'm -> I'm). */
export function polish(value: string): string {
  return value.split(" ").map((w) => (w === "i" || w.startsWith("i'") ? "I" + w.slice(1) : w)).join(" ");
}

/** Capitalize the first letter when it is a-z (after one opening quote, if there is one). */
export function capitalizeFirst(reply: string): string {
  const i = reply.startsWith('"') ? 1 : 0;
  if (i < reply.length && reply[i] >= "a" && reply[i] <= "z") return reply.slice(0, i) + reply[i].toUpperCase() + reply.slice(i + 1);
  return reply;
}

export interface Turn {
  index: number;
  mode: P.Mode;
  text: string;
  signals: Signals | null;
  analysis: Analysis;
  newConcepts: string[];
  revisits: string[];
  concept: string;
  thread: string;
  lengthPct: number;
  medianPrev: number;
  cadence: number;
  wrap: number;
  family: number;
  template: Template;
  reply: string;
  scrawl: { cadence: number[]; guard: number[]; policy: number[]; pick: number[]; pick_index: number[] };
}

type Slots = Record<"concept" | "reflected" | "question" | "thread" | "hedge" | "absolute" | "tension" | "cause", string>;

export class Session {
  lib: Library;
  decide: P.Decider;
  seed: number;
  startMode: P.Mode;
  mode: P.Mode;
  graph = new Map<string, [number, number, number]>(); // whole session: concept -> [turn count, first turn, last turn]
  startWindow: Window;
  window: Window;
  view: ContextView;
  bridged = new Set<string>();
  used: Set<number>[] = Array.from({ length: 12 }, () => new Set<number>());
  lastFamily = P.NO_FAMILY;
  lastWrap = -1;
  wordCounts: number[] = [];
  turns: Turn[] = [];
  events: Event[] = [];
  opener: string;

  constructor(lib: Library, seed: number, mode: string = "mirror", decider?: P.Decider, window: string = DEFAULT_WINDOW) {
    if (!P.isMode(mode)) throw new RangeError(`unknown mode '${mode}'; choose mirror, feynman or flesh_out`);
    this.startWindow = checkWindow(window);
    this.window = this.startWindow;
    this.view = new ContextView(window);
    this.lib = lib;
    this.decide = decider ?? P.nativeDecider;
    this.seed = Number(BigInt.asUintN(32, BigInt(Math.trunc(seed))));
    this.startMode = mode;
    this.mode = mode;
    this.opener = this.openerFor(mode);
  }

  openerFor(mode: P.Mode): string {
    const options = this.lib.openers[mode];
    return options[P.fnv1a32(`${this.seed}:opener:${mode}:${this.turns.length}`) % options.length];
  }

  setMode(mode: string): string {
    if (!P.isMode(mode)) throw new RangeError(`unknown mode '${mode}'; choose mirror, feynman or flesh_out`);
    if (mode !== this.mode) {
      this.mode = mode;
      this.events.push({ type: "mode", mode });
    }
    return this.openerFor(mode);
  }

  /** Change how far back the engine looks. The view is rebuilt once from the turns; nothing is deleted. */
  setWindow(window: string): void {
    const w = checkWindow(window);
    if (w === this.window) return;
    this.window = w;
    this.view = new ContextView(w);
    for (const turn of this.turns) this.view.add(turn.analysis.concepts, turn.analysis.wordCount);
    this.events.push({ type: "window", window: w });
  }

  /** Concepts in view as [concept, count, first, last], strongest first. */
  ranked(): Array<[string, number, number, number]> {
    const rows = this.view.pool(this.graph).map((c) => [c, ...this.view.stats(this.graph, c)] as [string, number, number, number, number]);
    rows.sort((x, y) => y[2] - x[2] || x[3] - y[3] || cpCompare(x[0], y[0]));
    return rows.map(([c, n, , first, last]) => [c, n, first, last]);
  }

  droppedThread(current: string[], t: number): string {
    const here = new Set(current);
    let best: [number, number, string] | null = null;
    for (const c of this.view.pool(this.graph)) {
      const [count, score, first, last] = this.view.stats(this.graph, c);
      const gate = [P.cap(count), P.cap(t - last), this.view.inView(c) ? 1 : 0, this.bridged.has(c) ? 1 : 0, here.has(c) ? 1 : 0];
      if (!this.decide.threadGate(gate)) continue;
      const cand: [number, number, string] = [-score, first, c];
      if (best === null || cand[0] < best[0] || (cand[0] === best[0] && (cand[1] < best[1] || (cand[1] === best[1] && cpCompare(cand[2], best[2]) < 0)))) best = cand;
    }
    return best ? best[2] : "";
  }

  turn(text: string, signals?: unknown): Turn {
    const t = this.turns.length;
    const sig = cleanSignals(signals);
    const a = analyze(text, this.lib.lexicon);
    const prev = [...this.wordCounts].sort((x, y) => x - y);
    const median = prev.length ? prev[Math.floor((prev.length - 1) / 2)] : 0;
    const lengthPct = median ? P.cap(Math.floor((a.wordCount * 100) / median)) : 100;
    const fresh: string[] = [];
    const revisit: string[] = [];
    for (const c of a.concepts) {
      const g = this.graph.get(c);
      if (g === undefined) {
        this.graph.set(c, [1, t, t]);
        fresh.push(c);
      } else {
        g[0] += 1;
        g[2] = t;
        revisit.push(c);
        if (this.view.open) this.bridged.delete(c); // Open: a bridged thread may come back once recent text touches it again
      }
    }
    this.view.add(a.concepts, a.wordCount);
    let concept = "";
    let best = -1;
    for (const c of a.concepts) {
      const n = this.view.stats(this.graph, c)[1];
      if (n > best) [best, concept] = [n, c];
    }
    const thread = this.droppedThread(a.concepts, t);

    const cadIn = [sig === null ? 0 : 1];
    if (sig === null) cadIn.push(0, 0, 0, 0);
    else cadIn.push(P.cap(Math.floor(sig.pause_before_start_ms / 1000)), P.cap(sig.typing_wpm), P.cap(sig.edit_ratio_pct, 100), P.cap(sig.burst_pause_count));
    cadIn.push(lengthPct, P.cap(a.wordCount), P.cap(median));
    const cadence = this.decide.cadence(cadIn);
    const sinceWrap = this.lastWrap >= 0 ? P.cap(t - this.lastWrap) : P.CAP;
    const guardIn = [P.cap(t), P.cap(median), lengthPct, sinceWrap, cadence === P.FATIGUE ? 1 : 0];
    const wrap = this.decide.guard(guardIn);
    const b = (x: unknown): number => (x ? 1 : 0);
    const polIn = [P.MODES.indexOf(this.mode), cadence, P.wordBucket(a.wordCount), b(a.hedge), b(a.absolute), b(a.tension), b(a.cause),
      b(thread), b(a.question), b(a.reflected || a.questionText), b(concept), wrap, this.lastFamily];
    const family = this.decide.policy(polIn);

    const slots: Slots = { concept, reflected: a.reflected, question: a.questionText, thread, hedge: a.hedge,
      absolute: a.absolute, tension: a.tension, cause: a.cause };
    let eligible = this.lib.families[family].templates.filter((tp) => tp.slots.every((s) => slots[s] !== ""));
    if (family === P.REFLECT_PHRASE) { // a question is always reflected as a question
      const asked = a.questionText !== "";
      eligible = eligible.filter((tp) => tp.slots.includes("question") === asked);
    }
    if (eligible.length === 0) throw new Error(`no template in ${this.lib.families[family].key} fits this turn`);
    let unused = eligible.filter((tp) => !this.used[family].has(tp.index));
    if (unused.length === 0) { // every template that fits was used: those become available again
      for (const tp of eligible) this.used[family].delete(tp.index);
      unused = eligible;
    }
    const r = P.fnv1a32(`${this.seed}:${t}:${family}`) & 0xff;
    const idx = this.decide.pick(r, unused.length);
    const tp = unused[idx];
    let reply = tp.text;
    for (const k of tp.slots) { const v = polish(slots[k]); reply = reply.replaceAll("{" + k + "}", () => v); }
    reply = capitalizeFirst(reply);

    this.used[family].add(tp.index);
    this.lastFamily = family;
    if (family === P.OFFER_WRAP_UP) this.lastWrap = t;
    if (family === P.BRIDGE_THREAD) this.bridged.add(thread);
    this.wordCounts.push(a.wordCount);
    const turn: Turn = { index: t, mode: this.mode, text, signals: sig, analysis: a, newConcepts: fresh, revisits: revisit, concept,
      thread, lengthPct, medianPrev: median, cadence, wrap, family, template: tp, reply,
      scrawl: { cadence: cadIn, guard: guardIn, policy: polIn, pick: [r, unused.length], pick_index: [idx] } };
    this.turns.push(turn);
    const event: Event = { type: "turn", mode: this.mode, text, reply, family: this.lib.families[family].key, template: tp.id,
      cadence: P.CADENCE_NAMES[cadence] };
    if (sig !== null) event.signals = sig;
    this.events.push(event);
    return turn;
  }

  static replay(lib: Library, seed: number, startMode: string, events: unknown[], decider?: P.Decider, startWindow: string = DEFAULT_WINDOW): Session {
    const s = new Session(lib, seed, startMode, decider, startWindow);
    for (const raw of events) {
      const e = (raw ?? {}) as Record<string, unknown>;
      if (e.type === "mode") s.setMode(String(e.mode));
      else if (e.type === "window") s.setWindow(String(e.window));
      else if (e.type === "turn") {
        if (e.mode && e.mode !== s.mode) s.setMode(String(e.mode));
        s.turn(String(e.text ?? ""), e.signals);
      }
    }
    return s;
  }
}
