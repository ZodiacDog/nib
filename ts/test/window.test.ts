// SPDX-License-Identifier: MIT
// The adjustable context window: 300 words, 1,000 words (default) or Open.
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { test } from "node:test";
import { Api } from "../src/api.ts";
import { Session } from "../src/engine.ts";
import { Journal } from "../src/journal.ts";
import { FileStore } from "../src/node/store.ts";
import * as P from "../src/policy.ts";
import * as R from "../src/report.ts";
import { ContextView } from "../src/window.ts";
import { lib, repoPath, tempHome } from "./helpers.ts";

const WORDS = ["barn", "fence", "orchard", "winter", "research", "daughters", "engine", "music"];

function bruteView(wcs: number[], cons: string[][], span: number): Record<string, number[]> {
  const out: Record<string, number[]> = {};
  for (let j = 0; j < wcs.length; j++) {
    if (wcs.slice(j + 1).reduce((a, b) => a + b, 0) < span) for (const c of cons[j]) (out[c] ??= []).push(j);
  }
  return out;
}

test("incremental view equals the from-scratch definition (300 and 1,000 words)", () => {
  for (const span of ["300", "1000"]) {
    const v = new ContextView(span);
    const wcs: number[] = [];
    const cons: string[][] = [];
    let x = 12345;
    for (let i = 0; i < 400; i++) {
      x = (Math.imul(x, 1103515245) + 12345) >>> 0;
      const wc = [0, 1, 3, 12, 40, 150, 400][(x >>> 8) % 7];
      const cs = WORDS.filter((_, k) => ((x >>> (k + 3)) & 3) === 0).sort();
      v.add(cs, wc);
      wcs.push(wc);
      cons.push(cs);
      const snap = v.snapshot();
      const want = bruteView(wcs, cons, Number(span));
      assert.deepStrictEqual(Object.fromEntries(Object.keys(snap).sort().map((k) => [k, snap[k]])), Object.fromEntries(Object.keys(want).sort().map((k) => [k, want[k]])));
    }
  }
  assert.throws(() => new ContextView("50"), /unknown context window/);
});

test("the window limits what the engine sees, never the journal", () => {
  const s = new Session(lib, 5, "mirror", undefined, "300");
  s.turn("The orchard and the barn need work before winter.");
  for (let i = 0; i < 40; i++) s.turn("I keep writing about music and the lab and my daughters every evening after supper.");
  assert.equal(s.view.inView("orchard"), false);
  assert.ok(s.graph.has("orchard"));
  assert.ok(R.reflectionMap(s).top_concepts.every((c) => c.concept !== "orchard"));
  assert.match(R.markdown(s, "x", "y"), /orchard/);
});

test("Open: recent words count double, and an old thread comes back only when recent text touches it", () => {
  const s = new Session(lib, 9, "mirror", undefined, "open");
  const eligible = (c: string): boolean => {
    const [count, , , last] = s.view.stats(s.graph, c);
    return P.threadGate(P.cap(count), P.cap(s.turns.length - last), s.view.inView(c) ? 1 : 0, s.bridged.has(c) ? 1 : 0, 0) === 1;
  };
  s.turn("The fence by the creek keeps falling down.");
  s.turn("The fence again, always the fence.");
  s.turn("Supper was quiet tonight.");
  assert.ok(eligible("fence"));
  const filler = "Tonight I mostly think about music, supper, the lab and what the daughters said at school today. ".repeat(3);
  for (let i = 0; i < 40; i++) s.turn(filler);
  assert.equal(eligible("fence"), false);
  s.turn("Back to the fence for a moment.");
  s.turn("The harvest went fine.");
  assert.ok(eligible("fence"));
  assert.deepStrictEqual(s.view.stats(s.graph, "fence").slice(0, 2), [3, 4]);
});

test("journal: /window is saved as an event, replayed on open, and kept as the default for new sessions", () => {
  const home = tempHome();
  const store = new FileStore(home);
  const j = new Journal(lib, store, "inkwell-ts");
  assert.equal(j.session.window, "1000");
  for (let i = 0; i < 30; i++) j.turn("Entry " + i + ": the barn, the fence and the orchard all need attention before the first frost.");
  j.setWindow("300");
  j.turn("The orchard again, and the barn.");
  assert.equal(store.loadWindow(), "300");
  const data = JSON.parse(readFileSync(join(home, "sessions", j.id + ".json"), "utf8"));
  assert.equal(data.start_window, "1000");
  assert.equal(data.window, "300");
  const k = new Journal(lib, store, "inkwell-ts");
  assert.equal(k.session.window, "300");
  k.open(j.id);
  assert.deepStrictEqual(k.session.turns.map((t) => t.reply), j.session.turns.map((t) => t.reply));
  assert.match(R.markdown(k.session, k.id, k.created), /\*Context window: 300 words\.\*/);
  const api = new Api(k);
  assert.deepStrictEqual(api.post("/api/window", { window: "open" }), { window: "open" });
  assert.throws(() => api.post("/api/window", { window: "9" }), /unknown context window/);
  assert.match(JSON.stringify(api.get("/api/state")), /How far back Inkwell looks/);
});

test("CLI: /window and settings context_window", () => {
  const home = tempHome();
  const cli = repoPath("ts/src/node/cli.ts");
  const run = (args: string[], input = "") => spawnSync(process.execPath, [cli, ...args], { input, encoding: "utf8", cwd: home, env: { ...process.env, INKWELL_HOME: home } });
  const r = run([], "A first line about the creek.\n/window\n/window 300\n/settings\n/quit\n");
  assert.match(r.stdout, /Usage: \/window 300\|1000\|open/);
  assert.match(r.stdout, /Inkwell now looks at 300 words\./);
  assert.match(r.stdout, /\[ 300\] context_window/);
  assert.match(run(["settings", "context_window", "open"]).stdout, /\[open\] context_window/);
  assert.equal(run(["settings", "context_window", "12"]).status, 2);
  const id = readdirSync(join(home, "sessions"))[0];
  assert.ok(JSON.parse(readFileSync(join(home, "sessions", id), "utf8")).events.some((e: { type: string }) => e.type === "window"));
});
