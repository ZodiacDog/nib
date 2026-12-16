// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
// Nib · contributor: Korg (AI assistant)
// Files on disk for the Node CLI: the same ~/.nib layout (or $NIB_HOME) as the Python and Rust builds.

import { closeSync, cpSync, existsSync, fsyncSync, mkdirSync, openSync, readdirSync, readFileSync, statSync, renameSync, rmSync, writeSync } from "node:fs";
import { homedir } from "node:os";
import { basename, dirname, join } from "node:path";
import { type AnalyticsStore, isAnalyticsFormat, checkId, cleanSettings, DEFAULT_SETTINGS, parseSessionFile, type Settings, type Store } from "../journal.ts";
import { checkWindow, DEFAULT_WINDOW, isWindow, type Window } from "../window.ts";

/**
 * $NIB_HOME, else $INKWELL_HOME (the old name), else ~/.nib.
 * If ~/.nib does not exist yet but the old ~/.inkwell does, ~/.inkwell is copied to ~/.nib once,
 * so every saved journal, setting and insight carries over. The old folder is left as it was.
 */
export function home(): string {
  const env = process.env.NIB_HOME || process.env.INKWELL_HOME;
  if (env) return env;
  const base = homedir();
  const neu = join(base, ".nib");
  const old = join(base, ".inkwell");
  if (!existsSync(neu) && existsSync(old) && statSync(old).isDirectory()) {
    const tmp = join(base, ".nib.migrating-" + process.pid);
    try {
      cpSync(old, tmp, { recursive: true });
      renameSync(tmp, neu);
    } catch {
      rmSync(tmp, { recursive: true, force: true });
      if (!existsSync(neu)) return old; // copy failed: keep using the old folder rather than lose sight of it
    }
  }
  return neu;
}

/** Temp file in the same folder, fsync, rename: a crash leaves the old file or the new one, never half. */
export function atomicWrite(path: string, text: string): void {
  mkdirSync(dirname(path), { recursive: true });
  const tmp = join(dirname(path), "." + basename(path) + "." + process.pid + "." + Date.now() + ".tmp");
  try {
    const fd = openSync(tmp, "w", 0o600);
    try {
      writeSync(fd, text);
      fsyncSync(fd);
    } finally {
      closeSync(fd);
    }
    renameSync(tmp, path);
  } catch (err) {
    if (existsSync(tmp)) rmSync(tmp);
    throw err;
  }
}

export class FileStore implements Store {
  root: string;
  constructor(root: string = home()) {
    this.root = root;
  }
  get sessionsDir(): string { return join(this.root, "sessions"); }
  get journalDir(): string { return join(this.root, "journal"); }
  get analyticsPath(): string { return join(this.root, "analytics.json"); }

  private config(): Record<string, unknown> {
    try {
      const d = JSON.parse(readFileSync(join(this.root, "config.json"), "utf8"));
      return d && typeof d === "object" ? d : {};
    } catch {
      return {};
    }
  }
  private writeConfig(s: Settings, w: Window): void {
    atomicWrite(join(this.root, "config.json"), JSON.stringify({ ...cleanSettings(s), context_window: w }, null, 2) + "\n");
  }
  loadSettings(): Settings {
    return existsSync(join(this.root, "config.json")) ? cleanSettings(this.config()) : { ...DEFAULT_SETTINGS };
  }
  saveSettings(s: Settings): void {
    this.writeConfig(s, this.loadWindow());
  }
  loadWindow(): Window {
    const w = this.config().context_window;
    return isWindow(w) ? w : DEFAULT_WINDOW;
  }
  saveWindow(w: Window): void {
    this.writeConfig(this.loadSettings(), checkWindow(w));
  }
  writeSession(id: string, text: string): string {
    const p = join(this.sessionsDir, checkId(id) + ".json");
    atomicWrite(p, text);
    return p;
  }
  writeJournal(id: string, text: string): string {
    const p = join(this.journalDir, checkId(id) + ".md");
    atomicWrite(p, text);
    return p;
  }
  readSession(ref: string): unknown {
    const p = ref.endsWith(".json") ? ref : join(this.sessionsDir, checkId(ref) + ".json");
    return parseSessionFile(JSON.parse(readFileSync(p, "utf8")));
  }
  sessionTexts(): string[] {
    if (!existsSync(this.sessionsDir)) return [];
    const out: string[] = [];
    for (const f of readdirSync(this.sessionsDir)) {
      if (!f.endsWith(".json") || f.startsWith(".")) continue;
      try {
        out.push(readFileSync(join(this.sessionsDir, f), "utf8"));
      } catch {
        // unreadable files are skipped, like the other builds
      }
    }
    return out;
  }
  loadAnalytics(): AnalyticsStore {
    try {
      const d = JSON.parse(readFileSync(this.analyticsPath, "utf8"));
      if (d && isAnalyticsFormat(d.format) && d.sessions && typeof d.sessions === "object") return d as AnalyticsStore;
    } catch {
      // missing or damaged: start empty
    }
    return { format: "nib-analytics/1", sessions: {} };
  }
  saveAnalytics(store: AnalyticsStore): void {
    atomicWrite(this.analyticsPath, JSON.stringify(store, null, 2) + "\n");
  }
}
