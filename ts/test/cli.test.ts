// SPDX-License-Identifier: MIT
// The Node CLI end to end (a real child process with piped input), and the local server over real HTTP.
import assert from "node:assert/strict";
import { execFileSync, spawnSync } from "node:child_process";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { request } from "node:http";
import { join } from "node:path";
import { test } from "node:test";
import { Api } from "../src/api.ts";
import { Journal } from "../src/journal.ts";
import { makeServer } from "../src/node/server.ts";
import { FileStore } from "../src/node/store.ts";
import { lib, repoPath, tempHome } from "./helpers.ts";

const CLI = repoPath("ts/src/node/cli.ts");
const run = (args: string[], input: string, home: string) =>
  spawnSync(process.execPath, [CLI, ...args], { input, encoding: "utf8", cwd: home, env: { ...process.env, INKWELL_HOME: home } });

test("CLI: write, save anytime, map, settings, export and quit; the session file and journal are written", () => {
  const home = tempHome();
  const r = run([], "I think maybe the garden matters because my daughters love it.\n/save\n/map\n/set analytics_mode on\n" +
    "The garden is always where I go, but the farm needs me.\n/analytics\n/mode feynman\n/export json\n/quit\n", home);
  assert.equal(r.status, 0, r.stderr);
  assert.match(r.stdout, /Saved \(still writing\)/);
  assert.match(r.stdout, /You kept coming back to: daughters \(1\), garden \(1\), love \(1\)/);
  assert.match(r.stdout, /Feynman mode\./);
  const files = readdirSync(join(home, "sessions"));
  assert.equal(files.length, 1);
  const data = JSON.parse(readFileSync(join(home, "sessions", files[0]), "utf8"));
  assert.equal(data.format, "inkwell-session/1");
  assert.equal(data.status, "closed");
  assert.equal(data.events.filter((e: { type: string }) => e.type === "turn").length, 2);
  assert.ok(existsSync(join(home, "journal", files[0].replace(".json", ".md"))));
  assert.ok(existsSync(join(home, "inkwell-" + files[0])));
  const store = JSON.parse(readFileSync(join(home, "analytics.json"), "utf8"));
  assert.equal(JSON.stringify(store).includes("garden"), false, "analytics hold numbers, never words");
});

test("CLI: open resumes a session and keeps its memory; list and export work", () => {
  const home = tempHome();
  run([], "Entropy counts the ways a system can be arranged.\nHeat spreads out.\n/quit\n", home);
  const id = readdirSync(join(home, "sessions"))[0].replace(".json", "");
  assert.match(execFileSync(process.execPath, [CLI, "list"], { encoding: "utf8", env: { ...process.env, INKWELL_HOME: home } }), new RegExp(id));
  const r = run(["open", id], "Something else entirely here.\n/quit\n", home);
  assert.match(r.stdout, /Welcome back/);
  const data = JSON.parse(readFileSync(join(home, "sessions", id + ".json"), "utf8"));
  assert.equal(data.events.length, 3);
  const md = execFileSync(process.execPath, [CLI, "export", id], { encoding: "utf8", env: { ...process.env, INKWELL_HOME: home } });
  assert.match(md, /Entropy counts the ways/);
});

test("CLI: without autosave, quitting asks before saving", () => {
  const home = tempHome();
  run(["settings", "auto_save_journal", "off"], "", home);
  const r = run([], "A thought I will not keep.\n/quit\nn\n", home);
  assert.match(r.stdout, /Save before leaving\?/);
  assert.equal(existsSync(join(home, "sessions")), false);
});

test("CLI: replay prints the parity JSON", () => {
  const out = execFileSync(process.execPath, [CLI, "replay", repoPath("parity/sessions/mirror_journal.json")], { encoding: "utf8" });
  const gold = JSON.parse(readFileSync(repoPath("parity/golden/mirror_journal.json"), "utf8"));
  assert.deepStrictEqual(JSON.parse(out), gold);
});

function http(port: number, method: string, path: string, body?: unknown, headers: Record<string, string> = {}): Promise<{ status: number; json: any }> {
  return new Promise((resolve, reject) => {
    const data = body === undefined ? undefined : JSON.stringify(body);
    const req = request({ host: "127.0.0.1", port, method, path, headers: { Host: "127.0.0.1:" + port, ...headers,
      ...(data ? { "Content-Type": "application/json", "Content-Length": Buffer.byteLength(data) } : {}) } }, (res) => {
      let buf = "";
      res.setEncoding("utf8");
      res.on("data", (c) => (buf += c));
      res.on("end", () => resolve({ status: res.statusCode ?? 0, json: buf.startsWith("{") ? JSON.parse(buf) : buf }));
    });
    req.on("error", reject);
    if (data) req.write(data);
    req.end();
  });
}

test("server: localhost only, X-Inkwell required on POST, turn/save/map/export over real HTTP", async () => {
  const home = tempHome();
  const j = new Journal(lib, new FileStore(home), "inkwell-ts");
  const server = makeServer(new Api(j), repoPath("web"));
  await new Promise<void>((r) => server.listen(0, "127.0.0.1", r));
  const port = (server.address() as { port: number }).port;
  try {
    assert.equal((await http(port, "GET", "/api/state", undefined, { Host: "evil.example:" + port })).status, 403);
    assert.equal((await http(port, "POST", "/api/turn", { text: "hi" })).status, 403);
    const h = { "X-Inkwell": "1" };
    const t = await http(port, "POST", "/api/turn", { text: "I keep thinking about the barn roof." }, h);
    assert.equal(t.status, 200);
    assert.ok(t.json.reply.length > 0);
    assert.equal((await http(port, "POST", "/api/turn", { text: "   " }, h)).status, 400);
    assert.equal((await http(port, "GET", "/api/analytics")).status, 403);
    const s = await http(port, "POST", "/api/save", {}, h);
    assert.match(s.json.message, /Saved/);
    assert.ok(existsSync(s.json.paths.json));
    assert.ok(Array.isArray((await http(port, "GET", "/api/map")).json.top_concepts));
    assert.match((await http(port, "GET", "/api/export?format=md")).json.text, /barn roof/);
    const page = await http(port, "GET", "/");
    assert.match(String(page.json), /<title>Inkwell<\/title>/);
    assert.equal((await http(port, "GET", "/../../etc/passwd")).status, 404);
  } finally {
    server.close();
  }
});

test("resume question: only n/no starts fresh, and a typed sentence is kept as the first entry", async () => {
  const { resumeAnswer } = await import("../src/node/cli.ts");
  assert.deepEqual(resumeAnswer(""), [true, null]);
  assert.deepEqual(resumeAnswer("Y"), [true, null]);
  assert.deepEqual(resumeAnswer("n"), [false, null]);
  assert.deepEqual(resumeAnswer(" No "), [false, null]);
  assert.deepEqual(resumeAnswer("And I keep putting off the repair."), [true, "And I keep putting off the repair."]);
});
