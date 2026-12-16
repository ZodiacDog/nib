// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
// Inkwell · contributor: Korg (AI assistant)
// Stages 2 and 3: cadence classifier, fatigue guard, move policy and template pick (SPEC 3-6).
// The same rules run as SCRAWL programs on the rosetta VM.

export const NEUTRAL = 0, FLOW = 1, FRICTION = 2, HESITATION = 3, FATIGUE = 4;
export const CADENCE_NAMES = ["NEUTRAL", "FLOW", "FRICTION", "HESITATION", "FATIGUE"] as const;
export const LIGHT_CONTINUATION = 0, REFLECT_PHRASE = 1, PROBE_HEDGE = 2, PROBE_ABSOLUTE = 3, MIRROR_CONTRAST = 4,
  BRIDGE_THREAD = 5, PROBE_CAUSE = 6, FEYNMAN_CLARIFY = 7, FLESH_OUT_EDGE = 8, EASE_FRICTION = 9,
  OPEN_HESITATION = 10, OFFER_WRAP_UP = 11, NO_FAMILY = 12;
export const MODES = ["mirror", "feynman", "flesh_out"] as const;
export type Mode = (typeof MODES)[number];
export const CAP = 255;

export function isMode(m: string): m is Mode {
  return (MODES as readonly string[]).includes(m);
}

export function cap(v: number, limit: number = CAP): number {
  return Math.max(0, Math.min(Math.trunc(v), limit));
}

export function classifyCadence(enabled: number, pause: number, wpm: number, edit: number, bursts: number,
  lengthPct: number, wc: number, median: number): number {
  if (!enabled) return NEUTRAL;
  if (median >= 8 && lengthPct <= 40) return FATIGUE;
  if (edit >= 25) return FRICTION;
  if (pause >= 20 || bursts >= 3) return HESITATION;
  if (wpm >= 30 && edit <= 11 && bursts <= 1 && pause <= 8 && wc >= 12) return FLOW;
  return NEUTRAL;
}

export function fatigueGuard(turn: number, median: number, lengthPct: number, sinceWrap: number, cadFatigue: number): number {
  const shrink = turn >= 4 && median >= 10 && lengthPct <= 35;
  const long = turn >= 30;
  return (shrink || long || cadFatigue !== 0) && sinceWrap >= 8 ? 1 : 0;
}

export function wordBucket(wc: number): number {
  return wc <= 3 ? 0 : wc <= 11 ? 1 : wc <= 39 ? 2 : 3;
}

/** v = [mode, cadence, wcBucket, hedge, absolute, contrast, cause, thread, question, reflect, concept, wrap] */
export function candidates(v: number[]): number[] {
  const [mode, cadence, wcb, hedge, absolute, contrast, cause, thread, question, reflect, concept, wrap] = v;
  const out: number[] = [];
  if (wrap) out.push(OFFER_WRAP_UP);
  if (cadence === FRICTION) out.push(EASE_FRICTION);
  else if (cadence === HESITATION) out.push(OPEN_HESITATION);
  else if (cadence === FLOW) out.push(LIGHT_CONTINUATION);
  if (wcb === 0) {
    if (reflect) out.push(REFLECT_PHRASE);
    out.push(LIGHT_CONTINUATION);
  }
  let rules: Array<[number, number]>;
  if (mode === 0) {
    if (question && reflect) out.push(REFLECT_PHRASE);
    rules = [[absolute, PROBE_ABSOLUTE], [hedge, PROBE_HEDGE], [contrast, MIRROR_CONTRAST], [thread, BRIDGE_THREAD],
      [cause, PROBE_CAUSE], [reflect, REFLECT_PHRASE]];
  } else if (mode === 1) {
    rules = [[absolute, PROBE_ABSOLUTE], [concept, FEYNMAN_CLARIFY], [cause, PROBE_CAUSE], [hedge, PROBE_HEDGE],
      [contrast, MIRROR_CONTRAST], [thread, BRIDGE_THREAD], [1, FEYNMAN_CLARIFY], [reflect, REFLECT_PHRASE]];
  } else {
    rules = [[concept, FLESH_OUT_EDGE], [contrast, MIRROR_CONTRAST], [cause, PROBE_CAUSE], [absolute, PROBE_ABSOLUTE],
      [hedge, PROBE_HEDGE], [thread, BRIDGE_THREAD], [1, FLESH_OUT_EDGE], [reflect, REFLECT_PHRASE]];
  }
  for (const [flag, fam] of rules) if (flag) out.push(fam);
  out.push(LIGHT_CONTINUATION);
  return out;
}

export function movePolicy(v: number[], lastFamily: number): number {
  return candidates(v).find((f) => f !== lastFamily) ?? LIGHT_CONTINUATION;
}

const encoder = new TextEncoder();

export function fnv1a32(text: string): number {
  let h = 0x811c9dc5;
  for (const b of encoder.encode(text)) {
    h ^= b;
    h = Math.imul(h, 16777619) >>> 0;
  }
  return h >>> 0;
}

export function pickIndex(r: number, n: number): number {
  return r % n;
}

/** 1 when a concept may come back as a dropped thread: seen in >= 2 entries, last seen >= 2 entries ago, inside the
 * context window (or, in Open mode, touched by recent text), not bridged already, not in this entry. */
export function threadGate(count: number, age: number, inView: number, bridged: number, inCurrent: number): number {
  return count >= 2 && age >= 2 && inView === 1 && bridged === 0 && inCurrent === 0 ? 1 : 0;
}

export interface Decider {
  cadence(inputs: number[]): number;
  guard(inputs: number[]): number;
  policy(inputs: number[]): number;
  pick(r: number, n: number): number;
  threadGate(inputs: number[]): number;
}

export const nativeDecider: Decider = {
  cadence: (i) => classifyCadence(i[0], i[1], i[2], i[3], i[4], i[5], i[6], i[7]),
  guard: (i) => fatigueGuard(i[0], i[1], i[2], i[3], i[4]),
  policy: (i) => movePolicy(i.slice(0, 12), i[12]),
  pick: (r, n) => pickIndex(r, n),
  threadGate: (i) => threadGate(i[0], i[1], i[2], i[3], i[4]),
};
