// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
// Nib · contributor: Korg (AI assistant)
// The no-install browser journal: the whole engine runs in the page. Sessions are kept in this
// browser's localStorage (autosave after every reply, resume on the next visit), and Save also
// downloads the session file, which "Open a saved file" (or any other build) can load again.
// Nothing is sent anywhere; the page makes no network requests.

import libraryData from "../../../library/prompts.json" with { type: "json" };
import { Api, HttpError } from "../api.ts";
import { type AnalyticsStore, isAnalyticsFormat, checkId, cleanSettings, DEFAULT_SETTINGS, Journal, parseSessionFile, type Settings, type Store } from "../journal.ts";
import { libraryFromData } from "../library.ts";
import { checkWindow, DEFAULT_WINDOW, isWindow, type Window } from "../window.ts";

const PREFIX = "nib:";
const LEGACY_PREFIX = "inkwell:"; // the prefix used before the rename

/** A Storage-like map, so the page still works (for this visit) where localStorage is blocked. */
class MemoryStorage {
  m = new Map<string, string>();
  get length(): number { return this.m.size; }
  key(i: number): string | null { return [...this.m.keys()][i] ?? null; }
  getItem(k: string): string | null { return this.m.get(k) ?? null; }
  setItem(k: string, v: string): void { this.m.set(k, v); }
  removeItem(k: string): void { this.m.delete(k); }
}
type KV = Pick<Storage, "length" | "key" | "getItem" | "setItem" | "removeItem">;

/**
 * Copy anything saved under the old "inkwell:" prefix to "nib:" (the app was renamed on 2026-12-16),
 * unless a "nib:" value is already there. The old entries are left in place.
 */
export function migrateLegacyStorage(kv: KV): number {
  const old = LEGACY_PREFIX;
  const keys: string[] = [];
  for (let i = 0; i < kv.length; i++) { const k = kv.key(i); if (k !== null && k.startsWith(old)) keys.push(k); }
  let copied = 0;
  for (const k of keys) {
    const target = PREFIX + k.slice(old.length);
    const v = kv.getItem(k);
    if (v !== null && kv.getItem(target) === null) { kv.setItem(target, v); copied++; }
  }
  return copied;
}

export function pickStorage(): { kv: KV; persistent: boolean } {
  try {
    const ls = globalThis.localStorage;
    const probe = PREFIX + "probe";
    ls.setItem(probe, "1");
    ls.removeItem(probe);
    migrateLegacyStorage(ls);
    return { kv: ls, persistent: true };
  } catch {
    return { kv: new MemoryStorage(), persistent: false };
  }
}

export class LocalStore implements Store {
  kv: KV;
  constructor(kv: KV) { this.kv = kv; }
  private put(key: string, text: string): void {
    try {
      this.kv.setItem(PREFIX + key, text);
    } catch {
      throw new Error("this browser's storage is full - use Sessions > Download as JSON to keep a copy");
    }
  }
  loadSettings(): Settings {
    const raw = this.kv.getItem(PREFIX + "settings");
    if (!raw) return { ...DEFAULT_SETTINGS };
    try { return cleanSettings(JSON.parse(raw)); } catch { return { ...DEFAULT_SETTINGS }; }
  }
  saveSettings(s: Settings): void { this.put("settings", JSON.stringify(cleanSettings(s))); }
  loadWindow(): Window {
    const w = this.kv.getItem(PREFIX + "context_window");
    return isWindow(w) ? w : DEFAULT_WINDOW;
  }
  saveWindow(w: Window): void { this.put("context_window", checkWindow(w)); }
  writeSession(id: string, text: string): string { this.put("session:" + checkId(id), text); return "this browser"; }
  writeJournal(id: string, text: string): string { this.put("journal:" + checkId(id), text); return "this browser"; }
  readSession(ref: string): unknown {
    const raw = this.kv.getItem(PREFIX + "session:" + checkId(ref));
    if (raw === null) throw new Error("no saved session '" + ref + "' in this browser");
    return parseSessionFile(JSON.parse(raw));
  }
  sessionTexts(): string[] {
    const out: string[] = [];
    for (let i = 0; i < this.kv.length; i++) {
      const k = this.kv.key(i);
      if (k && k.startsWith(PREFIX + "session:")) out.push(this.kv.getItem(k) ?? "");
    }
    return out;
  }
  loadAnalytics(): AnalyticsStore {
    try {
      const d = JSON.parse(this.kv.getItem(PREFIX + "analytics") ?? "");
      if (d && isAnalyticsFormat(d.format) && d.sessions) return d as AnalyticsStore;
    } catch { /* empty */ }
    return { format: "nib-analytics/1", sessions: {} };
  }
  saveAnalytics(store: AnalyticsStore): void { this.put("analytics", JSON.stringify(store)); }
}

/** The backend object ui.js expects (the same calls the HTTP builds answer), answered in the page. */
export function makeBackend(kv: KV, persistent: boolean): Record<string, unknown> {
  const lib = libraryFromData(libraryData);
  const store = new LocalStore(kv);
  const journal = new Journal(lib, store, "nib-ts-browser");
  const api = new Api(journal);
  const wrap = <T>(fn: () => T): Promise<T> => {
    try { return Promise.resolve(fn()); } catch (e) { return Promise.reject(e instanceof HttpError ? e : new Error((e as Error).message)); }
  };
  const post = (path: string, body: Record<string, unknown>): Promise<unknown> => wrap(() => api.post(path, body));
  if (typeof window !== "undefined") {
    window.addEventListener("beforeunload", (ev) => {
      if (journal.unsaved()) { ev.preventDefault(); ev.returnValue = ""; }
    });
  }
  return {
    persistent,
    state: () => wrap(() => api.get("/api/state")),
    turn: (text: string, signals: unknown) => post("/api/turn", { text, signals }),
    setMode: (m: string) => post("/api/mode", { mode: m }),
    setSetting: (k: string, v: boolean) => post("/api/settings", { key: k, value: v }),
    setWindow: (w: string) => post("/api/window", { window: w }),
    save: () => wrap(() => {
      const r = api.post("/api/save", {}) as { message: string; paths?: unknown };
      if (!r.paths) return r;
      const f = journal.exportFile("json");
      return { message: (persistent ? "Saved in this browser and downloaded " : "Downloaded ") + f.name + ". Keep writing whenever you like.", download: f };
    }),
    newSession: (m: string) => post("/api/new", { mode: m }),
    openSession: (id: string) => post("/api/open", { id }),
    sessions: () => wrap(() => api.get("/api/sessions")),
    map: () => wrap(() => api.get("/api/map")),
    analytics: () => wrap(() => api.get("/api/analytics")),
    exportFile: (fmt: string) => wrap(() => api.get("/api/export", new URLSearchParams({ format: fmt }))),
    importFile: (text: string) => wrap(() => {
      const data = parseSessionFile(JSON.parse(text));
      if (journal.session.events.length) journal.close(true);
      journal.load(data);
      journal.writeSession();
      return { ok: true };
    }),
  };
}

export function start(): Record<string, unknown> {
  const { kv, persistent } = pickStorage();
  return makeBackend(kv, persistent);
}
