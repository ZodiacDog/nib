// SPDX-License-Identifier: MIT
import assert from "node:assert/strict";
import { test } from "node:test";
import { Session } from "../src/engine.ts";
import * as P from "../src/policy.ts";
import { analyze, scan, tokenize } from "../src/text.ts";
import { lib, plain } from "./helpers.ts";

test("tokenizer follows the spec: ASCII-only lowercase, curly apostrophes, word table", () => {
  assert.deepStrictEqual(tokenize("I\u2019m ÉCOLE naïve\u2014ok 42 'quoted'"), ["i'm", "École", "naïve", "ok", "42", "quoted"]);
  assert.deepStrictEqual(tokenize("emoji \u{1F642} splits"), ["emoji", "splits"]);
});

test("marker scan: first listed phrase wins, jumps past hits, and an empty phrase never matches", () => {
  const toks = tokenize("I think maybe I think");
  assert.deepStrictEqual(scan(toks, [tokenize("i think"), tokenize("maybe"), tokenize("think")]), [[0, 0], [2, 1], [3, 0]]);
  assert.deepStrictEqual(scan(toks, [[], tokenize("maybe")]), [[2, 1]]);
});

test("analysis finds hedges, absolutes, tension and the reflected question", () => {
  const a = analyze("I always rush, but maybe the farm needs a slower pace. Why do I keep doing this?", lib.lexicon);
  assert.equal(a.absolute, "always");
  assert.equal(a.hedge, "maybe");
  assert.equal(a.tension, "maybe the farm needs a slower pace");
  assert.ok(a.question);
  assert.equal(a.questionText, "why do you keep doing this");
});

test("anti-repetition: within a family no template repeats before the fitting ones run out", () => {
  const s = new Session(lib, 7, "mirror");
  for (let i = 0; i < 80; i++) s.turn(i % 3 ? "ok" : "fine then");
  const byFamily = new Map<number, string[]>();
  for (const t of s.turns) byFamily.set(t.family, [...(byFamily.get(t.family) ?? []), t.template.id]);
  for (const ids of byFamily.values()) {
    const distinct = new Set(ids).size;
    assert.equal(new Set(ids.slice(0, distinct)).size, distinct);
  }
  const fams = s.turns.map((t) => t.family);
  for (let i = 1; i < fams.length; i++) if (fams[i] === fams[i - 1]) assert.equal(fams[i], P.LIGHT_CONTINUATION);
});

test("resume: replaying the saved events rebuilds the same memory and replies", () => {
  const s = new Session(lib, 99, "feynman");
  for (const line of ["Entropy counts the ways a system can be arranged.", "Heat flows because arrangements multiply.", "/", "Entropy again, and heat."]) {
    if (line === "/") s.setMode("mirror");
    else s.turn(line);
  }
  const r = Session.replay(lib, 99, "feynman", plain(s.events) as unknown[]);
  assert.deepStrictEqual(r.turns.map((t) => t.reply), s.turns.map((t) => t.reply));
  assert.deepStrictEqual(plain([...r.graph.entries()]), plain([...s.graph.entries()]));
});

test("privacy: signals are cleaned to exactly four non-negative integers", () => {
  const s = new Session(lib, 1, "mirror");
  const t = s.turn("hello there friend", { pause_before_start_ms: -5, typing_wpm: "40", edit_ratio_pct: 3, burst_pause_count: 1, keys: "secret" });
  assert.deepStrictEqual(t.signals, { pause_before_start_ms: 0, typing_wpm: 40, edit_ratio_pct: 3, burst_pause_count: 1 });
});

test("open rejects a session id that is not a plain name", async () => {
  const { Journal } = await import("../src/journal.ts");
  const { FileStore } = await import("../src/node/store.ts");
  const { tempHome } = await import("./helpers.ts");
  const j = new Journal(lib, new FileStore(tempHome()), "inkwell-ts");
  assert.throws(() => j.load({ format: "inkwell-session/1", id: "../../evil", seed: 1, events: [] }), /not a session id/);
});
