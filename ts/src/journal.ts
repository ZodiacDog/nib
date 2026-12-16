// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
// Nib · contributor: Korg (AI assistant)
// The journal: one session plus settings, autosave, save-anytime and resume.
// Storage is pluggable: files on disk for the Node CLI, localStorage in the browser.

import * as P from "./policy.ts";
import { type Event, Session, type Turn } from "./engine.ts";
import type { Library } from "./library.ts";
import * as R from "./report.ts";
import { DEFAULT_WINDOW, isWindow, type Window, WINDOW_CHOICES, WINDOW_HELP, WINDOW_LABEL } from "./window.ts";

export const VERSION = "1.0.0";
/** Format tags written before the app was renamed from Inkwell on 2026-12-16 are still read. */
export const isSessionFormat = (f: unknown): boolean => f === "nib-session/1" || f === "inkwell-session/1";
export const isAnalyticsFormat = (f: unknown): boolean => f === "nib-analytics/1" || f === "inkwell-analytics/1";
export type Settings = Record<"cadence_sensing" | "show_cadence_badge" | "analytics_mode" | "auto_save_journal", boolean>;
export const DEFAULT_SETTINGS: Settings = { cadence_sensing: false, show_cadence_badge: false, analytics_mode: false, auto_save_journal: true };
export const SETTING_HELP: Record<keyof Settings, string> = {
  cadence_sensing: "Lets Nib notice how you type (pauses, speed, corrections) as four summary numbers per entry, to time its questions; your keystrokes are never saved.",
  show_cadence_badge: "Shows you the exact numbers Nib noticed after each entry.",
  analytics_mode: "Keeps a private summary of your sessions on this computer so you can see patterns over time.",
  auto_save_journal: "Saves your journal after every reply, so nothing is lost if the window closes.",
};
export const SETTING_LABELS: Record<keyof Settings, string> = {
  cadence_sensing: "Notice my typing rhythm",
  show_cadence_badge: "Show me what Nib noticed",
  analytics_mode: "Keep session insights",
  auto_save_journal: "Autosave after every reply",
};

export function isSettingKey(k: string): k is keyof Settings {
  return Object.prototype.hasOwnProperty.call(DEFAULT_SETTINGS, k);
}

export function cleanSettings(raw: unknown): Settings {
  const out = { ...DEFAULT_SETTINGS };
  if (raw && typeof raw === "object") {
    for (const k of Object.keys(DEFAULT_SETTINGS) as Array<keyof Settings>) {
      const v = (raw as Record<string, unknown>)[k];
      if (typeof v === "boolean") out[k] = v;
    }
  }
  return out;
}

export interface SessionFile {
  format: "nib-session/1" | "inkwell-session/1"; app: string; id: string; seed: number; start_mode: string; mode: string; start_window?: string; window?: string;
  created: string; updated: string; status: string; opener: string; events: Event[];
}
export interface SessionSummary { id: string; status: string; updated: string; created: string; mode: string; turns: number; preview: string }
export interface AnalyticsStore { format: "nib-analytics/1"; sessions: Record<string, { summary: Record<string, unknown>; families: R.FamilyRow[] }> }

export interface Store {
  loadSettings(): Settings;
  saveSettings(s: Settings): void;
  /** The context window new sessions start with ("300", "1000" or "open"); kept with the settings. */
  loadWindow(): Window;
  saveWindow(w: Window): void;
  /** Write the session file; returns where it went. */
  writeSession(id: string, text: string): string;
  /** Write the Markdown journal; returns where it went. */
  writeJournal(id: string, text: string): string;
  readSession(ref: string): unknown;
  sessionTexts(): string[];
  loadAnalytics(): AnalyticsStore;
  saveAnalytics(store: AnalyticsStore): void;
}

const ID_CHARS = /^[0-9a-z-]+$/;
export function checkId(id: string): string {
  if (!id || !ID_CHARS.test(id)) throw new RangeError(`not a session id: '${id}'`);
  return id;
}

const pad = (n: number, w = 2): string => String(n).padStart(w, "0");

/** Local time as YYYY-MM-DDTHH:MM:SS+HHMM, like Python's %Y-%m-%dT%H:%M:%S%z. */
export function now(d: Date = new Date()): string {
  const off = -d.getTimezoneOffset();
  const sign = off >= 0 ? "+" : "-";
  const a = Math.abs(off);
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}${sign}${pad(Math.floor(a / 60))}${pad(a % 60)}`;
}

export function randomU32(): number {
  const b = new Uint32Array(1);
  globalThis.crypto.getRandomValues(b);
  return b[0];
}

export function newId(d: Date = new Date()): string {
  const rnd = new Uint8Array(2);
  globalThis.crypto.getRandomValues(rnd);
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}-${pad(d.getHours())}${pad(d.getMinutes())}${pad(d.getSeconds())}-` +
    Array.from(rnd, (x) => x.toString(16).padStart(2, "0")).join("");
}

export function parseSessionFile(data: unknown): SessionFile {
  if (!data || typeof data !== "object" || !isSessionFormat((data as { format?: unknown }).format)) {
    throw new TypeError("not a Nib session file");
  }
  return data as SessionFile;
}

export function summarize(text: string): SessionSummary | null {
  let data: unknown;
  try {
    data = JSON.parse(text);
  } catch {
    return null;
  }
  if (!data || typeof data !== "object" || !isSessionFormat((data as { format?: unknown }).format)) return null;
  const d = data as Partial<SessionFile>;
  const turns = (Array.isArray(d.events) ? d.events : []).filter((e) => e && e.type === "turn") as Array<{ text: string }>;
  return { id: String(d.id ?? ""), status: d.status ?? "open", updated: d.updated ?? "", created: d.created ?? "",
    mode: d.mode ?? "mirror", turns: turns.length, preview: turns.length ? Array.from(String(turns[0].text)).slice(0, 60).join("") : "" };
}

export function listSessions(store: Store): SessionSummary[] {
  const out = store.sessionTexts().map(summarize).filter((s): s is SessionSummary => s !== null);
  // newest first, like Python's sort(key=(updated, id), reverse=True)
  return out.sort((a, b) => (a.updated === b.updated ? (a.id < b.id ? 1 : a.id > b.id ? -1 : 0) : a.updated < b.updated ? 1 : -1));
}

export function aggregateFamilies(store: AnalyticsStore): Array<Record<string, string | number>> {
  const totals = new Map<string, Record<"uses" | "followed" | "sum_next_words" | "sum_next_new_concepts" | "stalls" | "flows", number>>();
  for (const sess of Object.values(store.sessions ?? {})) {
    for (const fam of sess.families ?? []) {
      let t = totals.get(fam.family);
      if (!t) totals.set(fam.family, (t = { uses: 0, followed: 0, sum_next_words: 0, sum_next_new_concepts: 0, stalls: 0, flows: 0 }));
      for (const k of Object.keys(t) as Array<keyof typeof t>) t[k] += Math.trunc(Number((fam as unknown as Record<string, unknown>)[k] ?? 0)) || 0;
    }
  }
  return [...totals.keys()].sort().map((key) => {
    const t = totals.get(key)!;
    const n = t.followed;
    const d = (x: number): number => (n ? Math.floor(x / n) : 0);
    return { family: key, uses: t.uses, followed: n, avg_next_words: d(t.sum_next_words), avg_next_new_concepts: d(t.sum_next_new_concepts),
      stall_rate_pct: d(t.stalls * 100), flow_rate_pct: d(t.flows * 100) };
  });
}

export interface Badge { pause_before_start_ms: number; typing_wpm: number; edit_ratio_pct: number; burst_pause_count: number; length_vs_usual_pct: number; state: string }

export class Journal {
  lib: Library;
  store: Store;
  app: string;
  decider?: P.Decider;
  settings: Settings;
  window: Window;
  session: Session;
  id = "";
  created = "";
  status = "open";
  savedTurns = -1;

  constructor(lib: Library, store: Store, app: string, settings?: Settings, decider?: P.Decider) {
    this.lib = lib;
    this.store = store;
    this.app = app;
    this.decider = decider;
    this.settings = settings ?? store.loadSettings();
    this.window = store.loadWindow();
    this.session = new Session(lib, 0, "mirror", decider);
    this.newSession();
  }

  newSession(mode: string = "mirror", seed?: number): string {
    this.session = new Session(this.lib, seed ?? randomU32(), mode, this.decider, this.window);
    this.id = newId();
    this.created = now();
    this.status = "open";
    this.savedTurns = -1;
    return this.session.opener;
  }

  load(raw: unknown): void {
    const data = parseSessionFile(raw);
    const id = checkId(String(data.id));
    const s = Session.replay(this.lib, Number(data.seed), String(data.start_mode ?? "mirror"), Array.isArray(data.events) ? data.events : [], this.decider,
      isWindow(data.start_window) ? data.start_window : DEFAULT_WINDOW);
    if (data.opener) s.opener = String(data.opener);
    if (P.isMode(String(data.mode)) && data.mode !== s.mode) s.setMode(String(data.mode));
    this.session = s;
    this.id = id;
    this.created = String(data.created ?? "");
    this.status = "open";
    this.savedTurns = s.events.length;
  }

  open(ref: string): void {
    this.load(this.store.readSession(ref));
  }

  unfinished(): SessionSummary[] {
    return listSessions(this.store).filter((s) => s.status === "open" && s.id !== this.id);
  }

  turn(text: string, signals?: unknown): Turn {
    const result = this.session.turn(text, this.settings.cadence_sensing ? signals : null);
    if (this.settings.auto_save_journal) this.writeSession();
    return result;
  }

  setMode(mode: string): string {
    const opener = this.session.setMode(mode);
    if (this.settings.auto_save_journal && this.session.events.length) this.writeSession();
    return opener;
  }

  /** Change how far back Nib looks, for this session and for new ones. The journal keeps everything. */
  setWindow(window: string): void {
    this.session.setWindow(window);
    this.window = this.session.window;
    this.store.saveWindow(this.window);
    if (this.settings.auto_save_journal && this.session.events.length) this.writeSession();
  }

  setSetting(key: string, value: boolean): void {
    if (!isSettingKey(key)) throw new RangeError(`unknown setting '${key}'`);
    this.settings[key] = Boolean(value);
    this.store.saveSettings(this.settings);
  }

  toFile(): SessionFile {
    return { format: "nib-session/1", app: this.app, id: this.id, seed: this.session.seed, start_mode: this.session.startMode,
      mode: this.session.mode, start_window: this.session.startWindow, window: this.session.window, created: this.created, updated: now(), status: this.status, opener: this.session.opener, events: this.session.events };
  }

  writeSession(): string {
    const where = this.store.writeSession(checkId(this.id), JSON.stringify(this.toFile(), null, 2) + "\n");
    this.savedTurns = this.session.events.length;
    return where;
  }

  markdown(): string {
    return R.markdown(this.session, this.id, this.created) + "\n";
  }

  /** Save now (JSON + Markdown). The session keeps going. */
  save(): { json: string; markdown: string } {
    const json = this.writeSession();
    const md = this.store.writeJournal(this.id, this.markdown());
    if (this.settings.analytics_mode && this.session.turns.length) {
      const rep = R.analytics(this.session);
      const st = this.store.loadAnalytics();
      st.sessions[this.id] = { summary: rep.summary, families: rep.families };
      this.store.saveAnalytics(st);
    }
    return { json, markdown: md };
  }

  unsaved(): boolean {
    return this.session.events.length !== this.savedTurns && this.session.events.length > 0;
  }

  close(save = true): { json: string; markdown: string } | null {
    this.status = "closed";
    return save && this.session.events.length ? this.save() : null;
  }

  badge(turn: Turn): Badge | null {
    if (!(this.settings.cadence_sensing && this.settings.show_cadence_badge) || turn.signals === null) return null;
    return { ...turn.signals, length_vs_usual_pct: turn.lengthPct, state: P.CADENCE_NAMES[turn.cadence] };
  }

  entries(): Array<Record<string, unknown>> {
    const out: Array<Record<string, unknown>> = [];
    let ti = 0;
    for (const e of this.session.events) {
      if (e.type === "mode") out.push({ kind: "mode", mode: e.mode });
      else if (e.type === "window") out.push({ kind: "window", window: e.window });
      else {
        const t = this.session.turns[ti++];
        out.push({ kind: "turn", text: t.text, reply: t.reply, mode: t.mode, badge: this.badge(t) });
      }
    }
    return out;
  }

  state(): Record<string, unknown> {
    return { session: { id: this.id, mode: this.session.mode, opener: this.session.opener, entries: this.entries(), unsaved: this.unsaved() },
      window: { value: this.session.window, default: this.window, label: WINDOW_LABEL, help: WINDOW_HELP, choices: WINDOW_CHOICES },
      settings: this.settings, help: SETTING_HELP, labels: SETTING_LABELS, unfinished: this.unfinished() };
  }

  exportFile(fmt: string): { name: string; mime: string; text: string } {
    if (fmt === "md") return { name: `nib-${this.id}.md`, mime: "text/markdown", text: this.markdown() };
    if (fmt === "json") return { name: `nib-${this.id}.json`, mime: "application/json", text: JSON.stringify(this.toFile(), null, 2) + "\n" };
    if (fmt === "csv") {
      if (!this.settings.analytics_mode) throw new Error("Session insights are off. Turn them on in Settings.");
      return { name: `nib-${this.id}-insights.csv`, mime: "text/csv", text: R.familiesCsv(R.analytics(this.session).families as unknown as Array<Record<string, unknown>>) };
    }
    throw new RangeError("format must be md, json or csv");
  }
}

export interface ReplayStep { mode?: string; window?: string; text?: string; signals?: unknown }

/** Run a scripted session and return every decision (the cross-language parity format). */
export function replayScript(lib: Library, script: { seed: number; mode?: string; window?: string; steps: ReplayStep[] }, decider?: P.Decider): Record<string, unknown> {
  const s = new Session(lib, Number(script.seed), String(script.mode ?? "mirror"), decider, String(script.window ?? DEFAULT_WINDOW));
  const turns: Array<Record<string, unknown>> = [];
  for (const step of script.steps) {
    if (step.window !== undefined) {
      s.setWindow(String(step.window));
      continue;
    }
    if (step.mode !== undefined) {
      s.setMode(String(step.mode));
      continue;
    }
    const t = s.turn(String(step.text), step.signals);
    turns.push({ index: t.index, mode: t.mode, cadence: P.CADENCE_NAMES[t.cadence], family: lib.families[t.family].key,
      template: t.template.id, reply: t.reply, concept: t.concept, thread: t.thread, scrawl: t.scrawl });
  }
  return { opener: s.opener, turns, map: R.reflectionMap(s), analytics: R.analytics(s) };
}
