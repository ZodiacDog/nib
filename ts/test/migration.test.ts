// SPDX-License-Identifier: MIT
// Old Inkwell saves carry over after the rename to Nib (2026-12-16): ~/.inkwell, old format tags, localStorage "inkwell:".
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { cpSync, existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { migrateLegacyStorage } from "../src/browser/main.ts";
import { repoPath, tempHome } from "./helpers.ts";

const CLI = repoPath("ts/src/node/cli.ts");

function oldSave(): { dir: string; id: string } {
  const dir = tempHome();
  const r = spawnSync(process.execPath, [CLI], { input: "A paper boat floats down the stream.\nThe stream is quiet today.\n/set analytics_mode on\n/quit\n",
    encoding: "utf8", env: { ...process.env, NIB_HOME: dir } });
  assert.equal(r.status, 0, r.stderr);
  const files: string[] = [];
  const walk = (d: string) => { for (const e of readdirSync(d, { withFileTypes: true })) e.isDirectory() ? walk(join(d, e.name)) : files.push(join(d, e.name)); };
  walk(dir);
  for (const f of files.filter((f) => f.endsWith(".json"))) {
    writeFileSync(f, readFileSync(f, "utf8").replaceAll('"nib-session/1"', '"inkwell-session/1"')
      .replaceAll('"nib-analytics/1"', '"inkwell-analytics/1"').replaceAll("nib-ts", "inkwell-ts"));
  }
  return { dir, id: readdirSync(join(dir, "sessions"))[0].replace(".json", "") };
}

const cleanEnv = (extra: Record<string, string>) => {
  const env: Record<string, string | undefined> = { ...process.env };
  delete env.NIB_HOME;
  delete env.INKWELL_HOME;
  Object.assign(env, extra);
  return env;
  const unused = 0;
  delete env.NIB_HOME;
  delete env.INKWELL_HOME;
  return env;
};

test("CLI: ~/.inkwell is copied to ~/.nib, listed, and resumed from the old format", () => {
  const { dir, id } = oldSave();
  const user = mkdtempSync(join(tmpdir(), "nib-user-"));
  cpSync(dir, join(user, ".inkwell"), { recursive: true });
  assert.match(readFileSync(join(user, ".inkwell", "sessions", id + ".json"), "utf8"), /inkwell-session\/1/);
  const env = cleanEnv({ HOME: user });
  const list = spawnSync(process.execPath, [CLI, "list"], { encoding: "utf8", env });
  assert.equal(list.status, 0, list.stderr);
  assert.match(list.stdout, new RegExp(id));
  assert.ok(existsSync(join(user, ".nib", "sessions", id + ".json")), "copied to ~/.nib");
  assert.ok(existsSync(join(user, ".inkwell", "sessions", id + ".json")), "old folder left as it was");
  const r = spawnSync(process.execPath, [CLI, "open", id], { input: "The boat drifts past the old willow tree.\n/quit\n", encoding: "utf8", env });
  assert.equal(r.status, 0, r.stderr);
  assert.match(r.stdout, /Welcome back/);
  const data = JSON.parse(readFileSync(join(user, ".nib", "sessions", id + ".json"), "utf8"));
  assert.equal(data.format, "nib-session/1");
  assert.equal(data.events.filter((e: { type: string }) => e.type === "turn").length, 3);
  // an existing ~/.nib is never overwritten
  const user2 = mkdtempSync(join(tmpdir(), "nib-user-"));
  cpSync(dir, join(user2, ".inkwell"), { recursive: true });
  mkdirSync(join(user2, ".nib"));
  writeFileSync(join(user2, ".nib", "marker"), "keep");
  spawnSync(process.execPath, [CLI, "list"], { encoding: "utf8", env: cleanEnv({ HOME: user2 }) });
  assert.equal(readFileSync(join(user2, ".nib", "marker"), "utf8"), "keep");
  assert.equal(existsSync(join(user2, ".nib", "sessions")), false);
});

test("CLI: $INKWELL_HOME still points at the data folder", () => {
  const { dir, id } = oldSave();
  const list = spawnSync(process.execPath, [CLI, "list"], { encoding: "utf8", env: cleanEnv({ INKWELL_HOME: dir }) });
  assert.match(list.stdout, new RegExp(id));
});

class Mem {
  m = new Map<string, string>();
  get length(): number { return this.m.size; }
  key(i: number): string | null { return [...this.m.keys()][i] ?? null; }
  getItem(k: string): string | null { return this.m.get(k) ?? null; }
  setItem(k: string, v: string): void { this.m.set(k, v); }
  removeItem(k: string): void { this.m.delete(k); }
}

test("browser: localStorage entries under inkwell: are copied to nib:, without overwriting newer ones", () => {
  const kv = new Mem();
  kv.setItem("inkwell:settings", "{\"a\":1}");
  kv.setItem("inkwell:session:x", "{}");
  kv.setItem("inkwell:context_window", "300");
  kv.setItem("nib:context_window", "open");
  kv.setItem("other", "untouched");
  assert.equal(migrateLegacyStorage(kv), 2);
  assert.equal(kv.getItem("nib:settings"), "{\"a\":1}");
  assert.equal(kv.getItem("nib:session:x"), "{}");
  assert.equal(kv.getItem("nib:context_window"), "open");
  assert.equal(kv.getItem("inkwell:settings"), "{\"a\":1}");
  assert.equal(migrateLegacyStorage(kv), 0);
});
