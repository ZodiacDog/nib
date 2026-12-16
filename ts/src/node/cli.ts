#!/usr/bin/env node
// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
// Inkwell · contributor: Korg (AI assistant)
// The Inkwell command line (Node 22.18+, no build step): an interactive journal, plus
// new / open / list / serve / export / analytics / settings / library / replay - the same as the other builds.

import { readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { createInterface, emitKeypressEvents, type Interface } from "node:readline";
import { fileURLToPath } from "node:url";
import { Api } from "../api.ts";
import { aggregateFamilies, DEFAULT_SETTINGS, isSettingKey, Journal, listSessions, replayScript, SETTING_HELP, SETTING_LABELS, VERSION } from "../journal.ts";
import { type Library, libraryFromData, MODE_NAMES, templateCount } from "../library.ts";
import * as P from "../policy.ts";
import * as R from "../report.ts";
import { tokenize } from "../text.ts";
import { makeServer } from "./server.ts";
import { FileStore } from "./store.ts";
import { isWindow, WINDOW_HELP, WINDOW_LABEL, windowLabel } from "../window.ts";

const HERE = dirname(fileURLToPath(import.meta.url));
export const REPO = join(HERE, "..", "..", "..");
export const WEB_ROOT = join(REPO, "web");
const BURST_PAUSE_MS = 2500;

export const HELP = `Just write, and press Enter. Inkwell asks back. Commands:
  /save            save now (your session keeps going)
  /mode NAME       switch listening mode: mirror, feynman or flesh_out
  /map             your Reflection Map: what you kept coming back to
  /settings        see settings;  /set NAME on|off  to change one
  /window 300|1000|open   how far back Inkwell looks (your journal keeps everything)
  /analytics       session insights (when 'Keep session insights' is on)
  /export md|json  write this session to a file in the current folder
  /new             start a fresh session
  /help            this help;  /quit  save and leave`;

export function loadLibrary(path?: string): Library {
  const p = path || process.env.INKWELL_LIBRARY || join(REPO, "library", "prompts.json");
  return libraryFromData(JSON.parse(readFileSync(p, "utf8")));
}

/** Key timing only: when a key was pressed and whether it was a correction. Never which key. */
export class CadenceMeter {
  prompt: number; first = -1; last = -1; keys = 0; deletes = 0; bursts = 0;
  constructor(promptMs: number) { this.prompt = promptMs; }
  key(t: number, correction = false): void {
    if (this.first < 0) this.first = t;
    else if (t - this.last > BURST_PAUSE_MS) this.bursts++;
    this.last = t;
    this.keys++;
    if (correction) this.deletes++;
  }
  finish(t: number, words: number): Record<string, number> {
    if (this.first < 0) return { pause_before_start_ms: Math.max(0, t - this.prompt), typing_wpm: 0, edit_ratio_pct: 0, burst_pause_count: 0 };
    const span = Math.max(1, t - this.first);
    return { pause_before_start_ms: Math.max(0, this.first - this.prompt), typing_wpm: Math.floor((words * 60000) / span),
      edit_ratio_pct: this.keys ? Math.floor((this.deletes * 100) / this.keys) : 0, burst_pause_count: this.bursts };
  }
}

const nowMs = (): number => Math.floor(performance.now());
type Out = (s: string) => void;

export function printMap(j: Journal, out: Out): void {
  const m = R.reflectionMap(j.session);
  out("\nReflection Map (drawn only from what you wrote)");
  out("  You kept coming back to: " + (m.top_concepts.map((c) => c.concept + " (" + c.turns + ")").join(", ") || "-"));
  out("  Threads left open:       " + (m.unresolved_threads.map((c) => c.concept).join(", ") || "-"));
  for (const [title, items] of [["Where you hedged", m.hedged_claims], ["Where you spoke in absolutes", m.absolute_claims],
    ["Questions you asked", m.questions_you_asked]] as const) {
    out("  " + title + ":");
    for (const item of items.length ? items : ["-"]) out("    - " + item);
  }
  out("");
}

export function printAnalytics(j: Journal, out: Out): void {
  if (!j.settings.analytics_mode) {
    out("Session insights are off. Turn them on with: /set analytics_mode on");
    return;
  }
  const a = R.analytics(j.session);
  const s = a.summary as Record<string, number> & { cadence_counts: Record<string, number> };
  out("\nThis session: " + s.turns + " entries, " + s.words + " words, " + s.unique_concepts + " ideas, " + s.revisit_rate_pct +
    "% of mentions returned to an earlier idea, " + s.open_threads + " open threads.");
  out("Hedging per 100 words: " + s.hedges_per_100_words_first_half + " early -> " + s.hedges_per_100_words_second_half + " later.");
  if (j.settings.cadence_sensing) {
    out("Rhythm: " + Object.entries(s.cadence_counts).filter(([, v]) => v).map(([k, v]) => k.toLowerCase() + " " + v).join(", "));
  }
  out("Which kinds of questions drew you out (average words in your next entry):");
  for (const f of a.families) {
    out("  " + f.family.padEnd(20) + " used " + String(f.uses).padStart(2) + "  next-entry words " + String(f.avg_next_words).padStart(3) +
      "  stalls " + f.stall_rate_pct + "%");
  }
  const store = j.store.loadAnalytics();
  const n = Object.keys(store.sessions).length;
  if (n) out("Saved insights cover " + n + " session(s); export with: inkwell-ts analytics --csv");
  out("");
}

export function printSettings(j: Journal, out: Out): void {
  out("");
  for (const k of Object.keys(SETTING_LABELS) as Array<keyof typeof SETTING_LABELS>) {
    out("  [" + (j.settings[k] ? "on " : "off") + "] " + k.padEnd(19) + " " + SETTING_LABELS[k] + ": " + SETTING_HELP[k]);
  }
  out("  [" + j.session.window.padStart(4) + "] context_window      " + WINDOW_LABEL + ": " + WINDOW_HELP);
  out("\nChange one with: /set NAME on|off   or   /window 300|1000|open\n");
}

function badgeLine(j: Journal, turn: ReturnType<Journal["turn"]>): string | null {
  const b = j.badge(turn);
  if (!b) return null;
  return "  (what Inkwell noticed: " + Math.floor(b.pause_before_start_ms / 1000) + "s before you started, " + b.typing_wpm + " wpm, " +
    b.edit_ratio_pct + "% corrections, " + b.burst_pause_count + " long pauses, length " + b.length_vs_usual_pct + "% of usual -> " +
    b.state.toLowerCase() + ")";
}

/** Handle one line of input. Returns false when the user leaves. Shared by the TTY loop and the tests. */
export async function handleLine(j: Journal, text: string, signals: Record<string, number> | null, out: Out,
  ask: (q: string) => Promise<string>): Promise<boolean> {
  if (!text) return true;
  if (text.startsWith("/")) {
    const parts = text.split(/\s+/);
    const cmd = parts[0].toLowerCase();
    const args = parts.slice(1);
    if (cmd === "/quit" || cmd === "/exit" || cmd === "/q") {
      let paths;
      if (j.unsaved() && !j.settings.auto_save_journal) {
        const ans = (await ask("Save before leaving? [Y/n] ")).trim().toLowerCase();
        paths = j.close(ans !== "n");
      } else paths = j.close(j.session.events.length > 0);
      if (paths) out("Saved. Journal: " + paths.markdown);
      out("Take care.");
      return false;
    }
    if (cmd === "/save") {
      if (!j.session.events.length) out("Nothing to save yet - write something first.\n");
      else out("Saved (still writing). Journal: " + j.save().markdown + "\n");
    } else if (cmd === "/help") out(HELP + "\n");
    else if (cmd === "/mode") {
      const mode = (args[0] ?? "").toLowerCase().replace("-", "_");
      if (!P.isMode(mode)) {
        out("Modes: mirror (reflects back), feynman (test your understanding), flesh_out (develop an idea). Example: /mode feynman\n");
        return true;
      }
      const opener = j.setMode(mode);
      out(MODE_NAMES[mode] + " mode.\nInkwell: " + opener + "\n");
    } else if (cmd === "/map") printMap(j, out);
    else if (cmd === "/settings") printSettings(j, out);
    else if (cmd === "/set") {
      if (args.length !== 2 || !isSettingKey(args[0]) || (args[1] !== "on" && args[1] !== "off")) {
        out("Usage: /set NAME on|off   (see /settings)\n");
        return true;
      }
      j.setSetting(args[0], args[1] === "on");
      out(args[0] + " is now " + args[1] + ".\n");
    } else if (cmd === "/window") {
      const w = (args[0] ?? "").toLowerCase();
      if (!isWindow(w)) {
        out("Context window is " + j.session.window + ". " + WINDOW_HELP + "\nUsage: /window 300|1000|open\n");
        return true;
      }
      j.setWindow(w);
      out("Inkwell now looks at " + windowLabel(j.session.window) + ". Your journal still keeps every word.\n");
    } else if (cmd === "/analytics") printAnalytics(j, out);
    else if (cmd === "/export") {
      const fmt = args[0] === "json" ? "json" : "md";
      const f = j.exportFile(fmt);
      writeFileSync(f.name, f.text, "utf8");
      out("Wrote " + f.name + "\n");
    } else if (cmd === "/new") {
      if (j.session.events.length) j.close(true);
      out("Inkwell: " + j.newSession(j.session.mode) + "\n");
    } else out("Unknown command. /help lists them.\n");
    return true;
  }
  const turn = j.turn(text, signals);
  const b = badgeLine(j, turn);
  if (b) out(b);
  out("Inkwell: " + turn.reply + "\n");
  return true;
}

/** Lines from readline, queued so piped input is never dropped between prompts. */
export class LineQueue {
  lines: string[] = [];
  waiters: Array<(l: string | null) => void> = [];
  closed = false;
  constructor(rl: Interface) {
    rl.on("line", (l) => { const w = this.waiters.shift(); if (w) w(l); else this.lines.push(l); });
    rl.on("close", () => { this.closed = true; for (const w of this.waiters.splice(0)) w(null); });
  }
  next(): Promise<string | null> {
    if (this.lines.length) return Promise.resolve(this.lines.shift()!);
    if (this.closed) return Promise.resolve(null);
    return new Promise((resolve) => this.waiters.push(resolve));
  }
}

async function question(rl: Interface, q: LineQueue, prompt: string): Promise<string | null> {
  rl.setPrompt(prompt);
  rl.prompt();
  return q.next();
}

/**
 * Read the answer to "Continue it? [Y/n]": [continue the unfinished session, first entry or null].
 * Only "n"/"no" starts fresh. Any other answer that is not yes/no is kept as the first entry of the
 * resumed session, so a sentence typed at the question is never lost.
 */
export function resumeAnswer(answer: string): [boolean, string | null] {
  const a = answer.trim().toLowerCase();
  if (a === "n" || a === "no") return [false, null];
  if (a === "" || a === "y" || a === "yes") return [true, null];
  return [true, answer.trim()];
}

export async function interactive(j: Journal, opener: string, firstLine: string | null = null): Promise<number> {
  const out: Out = (s) => process.stdout.write(s + "\n");
  const tty = Boolean(process.stdin.isTTY);
  const rl = createInterface({ input: process.stdin, output: process.stdout, terminal: tty });
  let meter: CadenceMeter | null = null;
  if (tty) {
    emitKeypressEvents(process.stdin, rl);
    // readline does the editing; this listener only notes when a key came and whether it was a correction
    process.stdin.on("keypress", (_s: string | undefined, key: { name?: string; ctrl?: boolean; meta?: boolean; sequence?: string } | undefined) => {
      if (!meter || !key || key.ctrl || key.meta || key.name === "return" || key.name === "enter") return;
      if (key.name === "backspace" || key.name === "delete") meter.key(nowMs(), true);
      else if (key.sequence && key.sequence.length === 1 && key.sequence >= " ") meter.key(nowMs());
    });
  }
  const where = j.settings.auto_save_journal ? "autosaved after every reply" : "saved when you type /save";
  out("Inkwell " + VERSION + " (TypeScript) - " + MODE_NAMES[j.session.mode] + " mode. Your entry is " + where + ". /help for commands.\n");
  out("Inkwell: " + opener + "\n");
  const lq = new LineQueue(rl);
  // Ctrl+C leaves the journal the same way /quit does (saving, or asking to save when autosave is off)
  let interrupted = false;
  rl.on("SIGINT", () => {
    interrupted = true;
    const w = lq.waiters.shift();
    if (w) w(null);
  });
  // after Ctrl+C the question "Save before leaving?" gets its default answer, yes
  const ask = async (q: string): Promise<string> => (interrupted ? "y" : (await question(rl, lq, q)) ?? "y");
  for (;;) {
    meter = j.settings.cadence_sensing ? new CadenceMeter(nowMs()) : null;
    let line: string | null;
    if (firstLine !== null) {
      line = firstLine;
      firstLine = null;
      out("> " + line);
    } else line = interrupted ? null : await question(rl, lq, "> ");
    const text = line === null ? "/quit" : line.trim();
    let signals: Record<string, number> | null = null;
    if (meter && !text.startsWith("/")) signals = meter.finish(nowMs(), tokenize(text).length); // latency only on pipes
    meter = null;
    if (!(await handleLine(j, text, signals, out, ask))) break;
  }
  rl.close();
  return 0;
}

function usage(): string {
  return `usage: inkwell-ts [--library PATH] [COMMAND]
  (no command)            the interactive journal (offers to resume an unfinished session)
  new [--mode MODE]       start a fresh session (mirror, feynman, flesh_out)
  open SESSION            continue a saved session (id or path to .json)
  list                    list saved sessions
  serve [--port N] [--no-browser]   the web journal on 127.0.0.1
  export SESSION [--format md|json]
  analytics [--csv]       saved session insights
  settings [NAME on|off]  show or change settings (context_window 300|1000|open too)
  library                 library statistics
  replay SCRIPT           replay a scripted session and print every decision as JSON
  policy-table            decision tables on stdin -> results (for the SCRAWL four-way check)`;
}

export async function main(argv: string[]): Promise<number> {
  const args = [...argv];
  let libPath: string | undefined;
  const li = args.indexOf("--library");
  if (li >= 0) {
    libPath = args[li + 1];
    args.splice(li, 2);
  }
  if (args[0] === "--version") {
    console.log("inkwell-ts " + VERSION);
    return 0;
  }
  if (args[0] === "--help" || args[0] === "-h") {
    console.log(usage());
    return 0;
  }
  const lib = loadLibrary(libPath);
  const cmd = args[0];
  const opt = (name: string): string | undefined => {
    const i = args.indexOf(name);
    return i >= 0 ? args[i + 1] : undefined;
  };
  if (cmd === "replay") {
    if (!args[1]) { console.error(usage()); return 2; }
    const script = JSON.parse(readFileSync(args[1], "utf8"));
    process.stdout.write(JSON.stringify(sortKeys(replayScript(lib, script))) + "\n");
    return 0;
  }
  if (cmd === "policy-table") {
    // stdin: {"cadence": [[8 ints]], "guard": [[5]], "policy": [[13]], "pick": [[r, n]], "gate": [[5]]}
    // stdout: the same keys with one result per row (scrawl/check_scrawl.py --ts compares them with the VM)
    const data = JSON.parse(readFileSync(0, "utf8")) as Record<string, number[][]>;
    const rows = (k: string, n: number): number[][] => (Array.isArray(data[k]) ? data[k] : []).filter((r) => Array.isArray(r) && r.length === n);
    const out = {
      cadence: rows("cadence", 8).map((r) => P.classifyCadence(r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7])),
      guard: rows("guard", 5).map((r) => P.fatigueGuard(r[0], r[1], r[2], r[3], r[4])),
      policy: rows("policy", 13).map((r) => P.movePolicy(r.slice(0, 12), r[12])),
      pick: rows("pick", 2).filter((r) => r[1] > 0).map((r) => P.pickIndex(r[0], r[1])),
      gate: rows("gate", 5).map((r) => P.threadGate(r[0], r[1], r[2], r[3], r[4])),
    };
    process.stdout.write(JSON.stringify(out) + "\n");
    return 0;
  }
  if (cmd === "library") {
    console.log(lib.families.length + " move families, " + templateCount(lib) + " templates");
    for (const f of lib.families) console.log("  " + String(f.id).padStart(2) + " " + f.key.padEnd(20) + " " + String(f.templates.length).padStart(3) + "  " + f.purpose);
    return 0;
  }
  const store = new FileStore();
  if (cmd === "list") {
    const all = listSessions(store);
    if (!all.length) console.log("No saved sessions yet.");
    for (const s of all) console.log(s.id + "  " + s.status.padEnd(6) + " " + String(s.turns).padStart(3) + " entries  " + s.mode.padEnd(9) + " " + s.preview);
    return 0;
  }
  if (cmd === "export") {
    if (!args[1]) { console.error(usage()); return 2; }
    const j = new Journal(lib, store, "inkwell-ts");
    j.open(args[1]);
    const fmt = opt("--format") ?? "md";
    if (fmt !== "md" && fmt !== "json") { console.error("--format must be md or json"); return 2; }
    process.stdout.write(fmt === "md" ? j.markdown() : JSON.stringify(j.toFile(), null, 2) + "\n");
    return 0;
  }
  if (cmd === "analytics") {
    const st = store.loadAnalytics();
    const fams = aggregateFamilies(st);
    if (args.includes("--csv")) process.stdout.write(R.familiesCsv(fams));
    else {
      console.log(Object.keys(st.sessions).length + " session(s) in " + store.analyticsPath);
      for (const f of fams) console.log("  " + String(f.family).padEnd(20) + " used " + String(f.uses).padStart(3) + "  next-entry words " +
        String(f.avg_next_words).padStart(3) + "  stalls " + f.stall_rate_pct + "%  flow " + f.flow_rate_pct + "%");
    }
    return 0;
  }
  if (cmd === "settings") {
    const s = store.loadSettings();
    if (args[1] === "context_window") {
      if (!isWindow(args[2])) { console.log("Usage: inkwell-ts settings context_window 300|1000|open"); return 2; }
      store.saveWindow(args[2]);
    } else if (args[1]) {
      if (!isSettingKey(args[1]) || (args[2] !== "on" && args[2] !== "off")) {
        console.log("Usage: inkwell-ts settings NAME on|off   or   inkwell-ts settings context_window 300|1000|open");
        return 2;
      }
      s[args[1]] = args[2] === "on";
      store.saveSettings(s);
    }
    for (const k of Object.keys(DEFAULT_SETTINGS) as Array<keyof typeof DEFAULT_SETTINGS>) {
      console.log("[" + (s[k] ? "on " : "off") + "] " + k.padEnd(19) + " " + SETTING_LABELS[k] + ": " + SETTING_HELP[k]);
    }
    console.log("[" + store.loadWindow().padStart(4) + "] context_window      " + WINDOW_LABEL + ": " + WINDOW_HELP);
    return 0;
  }
  if (cmd === "serve") {
    const port = Number(opt("--port") ?? 8765);
    const j = new Journal(lib, store, "inkwell-ts");
    const server = makeServer(new Api(j), WEB_ROOT);
    await new Promise<void>((resolve) => server.listen(port, "127.0.0.1", resolve));
    const addr = server.address();
    const url = "http://127.0.0.1:" + (addr && typeof addr === "object" ? addr.port : port) + "/";
    console.log("Inkwell is open at " + url + "  (only on this computer). Press Ctrl+C to stop.");
    if (!args.includes("--no-browser")) {
      const { spawn } = await import("node:child_process");
      const opener = process.platform === "darwin" ? "open" : process.platform === "win32" ? "explorer" : "xdg-open";
      try { spawn(opener, [url], { stdio: "ignore", detached: true }).on("error", () => undefined).unref(); } catch { /* no browser launcher */ }
    }
    await new Promise<void>((resolve) => process.once("SIGINT", () => resolve()));
    server.close();
    if (j.session.events.length) j.close(j.settings.auto_save_journal || j.unsaved());
    console.log("\nInkwell stopped. Your journal is saved.");
    return 0;
  }
  const j = new Journal(lib, store, "inkwell-ts");
  let opener = j.session.opener;
  if (cmd === "open") {
    if (!args[1]) { console.error(usage()); return 2; }
    j.open(args[1]);
    opener = "Welcome back. Pick up wherever you like.";
  } else if (cmd === "new") {
    const mode = opt("--mode") ?? "mirror";
    if (!P.isMode(mode)) { console.error("--mode must be mirror, feynman or flesh_out"); return 2; }
    opener = j.newSession(mode);
  } else if (cmd !== undefined) {
    console.error(usage());
    return 2;
  } else {
    const pending = j.unfinished();
    if (pending.length && process.stdin.isTTY) {
      const last = pending[0];
      const rl = createInterface({ input: process.stdin, output: process.stdout });
      const ans = (await question(rl, new LineQueue(rl), "You have an unfinished entry from " + last.updated.slice(0, 16).replace("T", " ") + " (" + last.turns +
        " entries). Continue it? [Y/n] ")) ?? "n";
      rl.close();
      const [carryOn, first] = resumeAnswer(ans);
      if (carryOn) {
        j.open(last.id);
        opener = "Welcome back. Pick up wherever you like.";
      }
      return interactive(j, opener, first);
    }
  }
  return interactive(j, opener);
}

/** JSON with object keys sorted, like Python's json.dumps(sort_keys=True), for byte-comparable replay output. */
export function sortKeys(v: unknown): unknown {
  if (Array.isArray(v)) return v.map(sortKeys);
  if (v && typeof v === "object") {
    const o: Record<string, unknown> = {};
    for (const k of Object.keys(v).sort()) o[k] = sortKeys((v as Record<string, unknown>)[k]);
    return o;
  }
  return v;
}

if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) {
  // exit only after stdout drains: a piped write over 64 KiB is asynchronous and process.exit would cut it
  main(process.argv.slice(2)).then((code) => process.stdout.write("", () => process.exit(code)), (err: Error) => {
    console.error("inkwell-ts: " + err.message);
    process.exit(1);
  });
}
