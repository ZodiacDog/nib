// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
// Nib · contributor: Korg (AI assistant)
// The shared conversational library (library/prompts.json).

import { type Lexicon, makeLexicon } from "./text.ts";
import { MODES, type Mode } from "./policy.ts";

export const SLOTS = ["concept", "reflected", "question", "thread", "hedge", "absolute", "tension", "cause"] as const;
export type Slot = (typeof SLOTS)[number];
export const MODE_NAMES: Record<Mode, string> = { mirror: "Mirror", feynman: "Feynman", flesh_out: "Flesh-Out" };

export interface Template { family: number; index: number; text: string; slots: Slot[]; id: string }
export interface Family { id: number; key: string; label: string; purpose: string; templates: Template[] }
export interface Library { version: string; families: Family[]; openers: Record<Mode, string[]>; lexicon: Lexicon }

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export function libraryFromData(data: any): Library {
  if (!data || data.format !== "nib-library/1" && data.format !== "inkwell-library/1") throw new Error("not a nib-library/1 file");
  const families: Family[] = (data.families as Array<{ id: number; key: string; label: string; purpose: string; templates: string[] }>).map((f, pos) => {
    if (f.id !== pos) throw new Error(`family ids must be 0..11 in order (bad id at ${pos})`);
    if (!f.templates || f.templates.length === 0) throw new Error(`family ${f.key} has no templates`);
    return {
      id: pos, key: f.key, label: f.label, purpose: f.purpose,
      templates: f.templates.map((t, i) => ({
        family: pos, index: i, text: t, slots: SLOTS.filter((s) => t.includes("{" + s + "}")),
        id: `${f.key}/${String(i).padStart(2, "0")}`,
      })),
    };
  });
  if (families.length !== 12) throw new Error("the library must have exactly 12 move families");
  const openers = {} as Record<Mode, string[]>;
  for (const m of MODES) {
    const list = data.openers?.[m];
    if (!Array.isArray(list) || list.length === 0) throw new Error(`no openers for ${m}`);
    openers[m] = list;
  }
  return { version: String(data.version ?? ""), families, openers, lexicon: makeLexicon(data.lexicon) };
}

export function templateCount(lib: Library): number {
  return lib.families.reduce((n, f) => n + f.templates.length, 0);
}
