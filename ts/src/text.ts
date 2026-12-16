// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
// Inkwell · contributor: Korg (AI assistant)
// Stage 1: the text and discourse analyzer (docs/SPEC.md section 1).

const CLAUSE_END = new Set([".", "!", "?", ";", "\n"]);
const WS = new Set([" ", "\t", "\r", "\n"]);
const EXCLUDED: ReadonlyArray<readonly [number, number]> = [
  [0xd7, 0xd7], [0xf7, 0xf7], [0x2000, 0x2bff], [0x3000, 0x303f], [0xfe30, 0xfe4f], [0xff00, 0xff0f], [0x1f000, 0x1faff],
];
export const MAX_REFLECT = 12;
export const MAX_TAIL = 10;

export function normalize(text: string): string {
  return text.replaceAll("\u2019", "'").replaceAll("\u2018", "'");
}

export function lowerAscii(text: string): string {
  let out = "";
  for (const c of text) out += c >= "A" && c <= "Z" ? String.fromCharCode(c.charCodeAt(0) + 32) : c;
  return out;
}

export function isWordChar(ch: string): boolean {
  if ((ch >= "a" && ch <= "z") || (ch >= "0" && ch <= "9") || ch === "'") return true;
  const cp = ch.codePointAt(0) ?? 0;
  if (cp < 0xc0) return false;
  return !EXCLUDED.some(([lo, hi]) => lo <= cp && cp <= hi);
}

function stripChars(s: string, chars: Set<string>): string {
  const cps = Array.from(s);
  let a = 0;
  let b = cps.length;
  while (a < b && chars.has(cps[a])) a++;
  while (b > a && chars.has(cps[b - 1])) b--;
  return cps.slice(a, b).join("");
}

export function cpLength(s: string): number {
  return Array.from(s).length;
}

/** Compare strings by Unicode code point (JS's own < compares UTF-16 units). */
export function cpCompare(a: string, b: string): number {
  const A = Array.from(a);
  const B = Array.from(b);
  for (let i = 0; i < Math.min(A.length, B.length); i++) {
    const d = (A[i].codePointAt(0) ?? 0) - (B[i].codePointAt(0) ?? 0);
    if (d !== 0) return d;
  }
  return A.length - B.length;
}

export function tokenize(text: string): string[] {
  const out: string[] = [];
  let cur = "";
  for (const ch of lowerAscii(normalize(text)) + " ") {
    if (isWordChar(ch)) {
      cur += ch;
      continue;
    }
    if (cur) {
      const tok = stripChars(cur, new Set(["'"]));
      if (tok) out.push(tok);
      cur = "";
    }
  }
  return out;
}

export interface Clause {
  text: string;
  question: boolean;
  tokens: string[];
}

export function clauses(text: string): Clause[] {
  const out: Clause[] = [];
  let cur = "";
  for (const ch of normalize(text) + "\n") {
    if (CLAUSE_END.has(ch)) {
      const raw = stripChars(cur, WS);
      cur = "";
      if (raw) out.push({ text: raw, question: ch === "?", tokens: tokenize(raw) });
    } else {
      cur += ch;
    }
  }
  return out;
}

function startsWith(tokens: string[], i: number, phrase: string[]): boolean {
  if (phrase.length === 0 || i + phrase.length > tokens.length) return false;
  for (let k = 0; k < phrase.length; k++) if (tokens[i + k] !== phrase[k]) return false;
  return true;
}

/** Non-overlapping marker hits, left to right: [start, marker index]. The first listed marker wins. */
export function scan(tokens: string[], markers: string[][]): Array<[number, number]> {
  const hits: Array<[number, number]> = [];
  let i = 0;
  while (i < tokens.length) {
    const m = markers.findIndex((p) => p.length > 0 && startsWith(tokens, i, p));
    if (m >= 0) {
      hits.push([i, m]);
      i += markers[m].length;
    } else {
      i += 1;
    }
  }
  return hits;
}

export interface Lexicon {
  stopwords: Set<string>;
  hedges: string[];
  absolutes: string[];
  contrasts: string[];
  causes: string[];
  fillers: Set<string>;
  reflections: Map<string, string>;
  hedgeToks: string[][];
  absoluteToks: string[][];
  contrastToks: string[][];
  causeToks: string[][];
}

export function makeLexicon(raw: {
  stopwords: string[]; hedges: string[]; absolutes: string[]; contrasts: string[]; causes: string[];
  fillers: string[]; reflections: Record<string, string>;
}): Lexicon {
  return {
    stopwords: new Set(raw.stopwords), hedges: raw.hedges, absolutes: raw.absolutes, contrasts: raw.contrasts,
    causes: raw.causes, fillers: new Set(raw.fillers), reflections: new Map(Object.entries(raw.reflections)),
    hedgeToks: raw.hedges.map(tokenize), absoluteToks: raw.absolutes.map(tokenize),
    contrastToks: raw.contrasts.map(tokenize), causeToks: raw.causes.map(tokenize),
  };
}

export function reflectTokens(tokens: string[], lex: Lexicon): string[] {
  const mapped = tokens.map((t) => lex.reflections.get(t) ?? t);
  let i = 0;
  while (i < mapped.length && lex.fillers.has(mapped[i])) i++;
  return mapped.slice(i);
}

export function reflect(tokens: string[], lex: Lexicon, limit: number): string {
  return reflectTokens(tokens, lex).slice(0, limit).join(" ");
}

export function conceptsOf(tokens: string[], lex: Lexicon): string[] {
  const out: string[] = [];
  for (let tok of tokens) {
    if (lex.stopwords.has(tok)) continue;
    if (tok.endsWith("'s")) tok = tok.slice(0, -2);
    if (cpLength(tok) < 3 || lex.stopwords.has(tok) || /^[0-9]+$/.test(tok)) continue;
    if (!out.includes(tok)) out.push(tok);
  }
  return out;
}

function tail(cls: Clause[], markers: string[][], lex: Lexicon): string {
  for (const clause of cls) {
    for (const [start, m] of scan(clause.tokens, markers)) {
      const rest = clause.tokens.slice(start + markers[m].length);
      if (rest.length >= 2) return reflect(rest, lex, MAX_TAIL);
    }
  }
  return "";
}

export interface Analysis {
  tokens: string[];
  clauses: Clause[];
  wordCount: number;
  hedge: string;
  hedgeCount: number;
  absolute: string;
  absoluteCount: number;
  tension: string;
  cause: string;
  question: boolean;
  reflected: string;
  questionText: string;
  concepts: string[];
}

export function analyze(text: string, lex: Lexicon): Analysis {
  const cls = clauses(text);
  const tokens = cls.flatMap((c) => c.tokens);
  const hedges = scan(tokens, lex.hedgeToks);
  const absolutes = scan(tokens, lex.absoluteToks);
  let reflected = "";
  let questionText = "";
  for (let i = cls.length - 1; i >= 0; i--) {
    const c = cls[i];
    if (reflectTokens(c.tokens, lex).length < 3) continue;
    if (c.question && !questionText) questionText = reflect(c.tokens, lex, MAX_REFLECT);
    if (!c.question && !reflected) reflected = reflect(c.tokens, lex, MAX_REFLECT);
  }
  return {
    tokens, clauses: cls, wordCount: tokens.length,
    hedge: hedges.length ? lex.hedges[hedges[0][1]] : "", hedgeCount: hedges.length,
    absolute: absolutes.length ? lex.absolutes[absolutes[0][1]] : "", absoluteCount: absolutes.length,
    tension: tail(cls, lex.contrastToks, lex), cause: tail(cls, lex.causeToks, lex),
    question: cls.some((c) => c.question), reflected, questionText, concepts: conceptsOf(tokens, lex),
  };
}
