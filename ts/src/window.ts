// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
// Inkwell · contributor: Korg (AI assistant)
// The adjustable context window (docs/SPEC.md section 2a): what the engine looks at.
// 300 or 1,000 words, or Open (the whole current session, with the last 1,000 words weighted double).
// Incremental: each turn is added once and evicted once. The saved journal is never touched.

export const WINDOWS = ["300", "1000", "open"] as const;
export type Window = (typeof WINDOWS)[number];
export const DEFAULT_WINDOW: Window = "1000";
/** Open mode: how far back counts as "recent" for weighting and resurfacing threads. */
export const RECENT_WORDS = 1000;
export const WINDOW_LABEL = "How far back Inkwell looks";
export const WINDOW_HELP = "Inkwell follows your ideas and brings back dropped threads using only your last 300 or 1,000 words, " +
  "or everything in this session when set to Open; your saved journal always keeps every word.";
export const WINDOW_CHOICES: Record<Window, string> = { "300": "Last 300 words", "1000": "Last 1,000 words (default)", open: "Open: this whole session" };

export function isWindow(w: unknown): w is Window {
  return typeof w === "string" && (WINDOWS as readonly string[]).includes(w);
}

export function checkWindow(w: string): Window {
  if (!isWindow(w)) throw new RangeError(`unknown context window '${w}'; choose 300, 1000 or open`);
  return w;
}

export function windowLabel(w: string): string {
  return w === "open" ? "this whole session" : w === "1000" ? "1,000 words" : w + " words";
}

/** A FIFO of turn indices with O(1) shift (a head pointer instead of Array.shift). */
class Queue {
  items: number[] = [];
  head = 0;
  get size(): number { return this.items.length - this.head; }
  push(x: number): void { this.items.push(x); }
  shift(): void {
    this.head++;
    if (this.head > 32 && this.head * 2 > this.items.length) {
      this.items = this.items.slice(this.head);
      this.head = 0;
    }
  }
  first(): number { return this.items[this.head]; }
  last(): number { return this.items[this.items.length - 1]; }
  toArray(): number[] { return this.items.slice(this.head); }
}

export type Graph = Map<string, [number, number, number]>;

export class ContextView {
  window: Window;
  open: boolean;
  span: number;
  lo = 0; // first turn in view
  words = 0; // words in turns lo..last
  turnWords: number[] = [];
  turnConcepts: string[][] = [];
  recent = new Map<string, Queue>(); // concept -> turns in view that mention it, oldest first

  constructor(window: string) {
    this.window = checkWindow(window);
    this.open = this.window === "open";
    this.span = this.open ? RECENT_WORDS : Number(this.window);
  }

  add(concepts: string[], words: number): void {
    const t = this.turnWords.length;
    this.turnWords.push(words);
    this.turnConcepts.push(concepts);
    for (const c of concepts) {
      let q = this.recent.get(c);
      if (!q) this.recent.set(c, (q = new Queue()));
      q.push(t);
    }
    this.words += words;
    while (this.lo < t && this.words - this.turnWords[this.lo] >= this.span) {
      for (const c of this.turnConcepts[this.lo]) {
        const q = this.recent.get(c)!;
        q.shift();
        if (q.size === 0) this.recent.delete(c);
      }
      this.words -= this.turnWords[this.lo];
      this.lo++;
    }
  }

  pool(graph: Graph): string[] {
    return this.open ? [...graph.keys()] : [...this.recent.keys()];
  }

  /** [count, score, first turn, last turn] as the engine sees them. */
  stats(graph: Graph, c: string): [number, number, number, number] {
    const q = this.recent.get(c);
    if (this.open) {
      const g = graph.get(c)!;
      return [g[0], g[0] + (q ? q.size : 0), g[1], g[2]];
    }
    return [q!.size, q!.size, q!.first(), q!.last()];
  }

  inView(c: string): boolean {
    return this.recent.has(c);
  }

  mapStart(): number {
    return this.open ? 0 : this.lo;
  }

  /** The view as plain data (for tests): concept -> turn indices in view. */
  snapshot(): Record<string, number[]> {
    const out: Record<string, number[]> = {};
    for (const [c, q] of this.recent) out[c] = q.toArray();
    return out;
  }
}
