// SPDX-License-Identifier: MIT
// The browser backend (localStorage store, Save with download, resume, open a saved file), run in Node
// against an in-memory Storage, plus a real headless-Chrome run of standalone/inkwell.html when Chrome exists.
import assert from "node:assert/strict";
import { spawn, spawnSync } from "node:child_process";
import { existsSync, mkdtempSync, readdirSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { makeBackend } from "../src/browser/main.ts";
import { repoPath } from "./helpers.ts";

class Mem {
  m = new Map<string, string>();
  get length(): number { return this.m.size; }
  key(i: number): string | null { return [...this.m.keys()][i] ?? null; }
  getItem(k: string): string | null { return this.m.get(k) ?? null; }
  setItem(k: string, v: string): void { this.m.set(k, v); }
  removeItem(k: string): void { this.m.delete(k); }
}
type B = Record<string, (...a: any[]) => Promise<any>>;

test("browser backend: autosave to localStorage, Save downloads the file, resume on the next visit", async () => {
  const kv = new Mem();
  const b = makeBackend(kv, true) as unknown as B;
  const r = await b.turn("I think the orchard needs a new fence.", null);
  assert.ok(r.reply.length > 0);
  const keys = [...kv.m.keys()];
  assert.ok(keys.some((k) => k.startsWith("inkwell:session:")), "autosaved after the reply");
  const saved = await b.save();
  assert.match(saved.message, /Saved in this browser and downloaded inkwell-.*\.json/);
  assert.equal(JSON.parse(saved.download.text).format, "inkwell-session/1");
  assert.ok(keys.length <= kv.m.size && [...kv.m.keys()].some((k) => k.startsWith("inkwell:journal:")));
  const again = makeBackend(kv, true) as unknown as B;
  const st = await again.state();
  assert.equal(st.unfinished.length, 1);
  await again.openSession(st.unfinished[0].id);
  const st2 = await again.state();
  assert.equal(st2.session.entries.length, 1);
  assert.equal(st2.session.entries[0].text, "I think the orchard needs a new fence.");
});

test("browser backend: open a downloaded file, settings persist, insights stay off until turned on", async () => {
  const a = makeBackend(new Mem(), true) as unknown as B;
  await a.turn("Fences, gates, and the old barn.", null);
  const file = (await a.save()).download.text;
  const kv = new Mem();
  const b = makeBackend(kv, true) as unknown as B;
  await b.importFile(file);
  assert.equal((await b.state()).session.entries[0].text, "Fences, gates, and the old barn.");
  await assert.rejects(b.analytics(), /insights are off/);
  await b.setSetting("analytics_mode", true);
  assert.deepStrictEqual(await b.setWindow("300"), { window: "300" });
  assert.equal(kv.getItem("inkwell:context_window"), "300");
  await assert.rejects(b.setWindow("5"), /unknown context window/);
  assert.equal(JSON.parse(kv.getItem("inkwell:settings")!).analytics_mode, true);
  assert.equal((await b.analytics()).summary.turns, 1);
  await assert.rejects(b.importFile("{\"format\": \"nope\"}"), /not an Inkwell session file/);
});

test("standalone page is up to date with web/ and the engine", () => {
  const r = spawnSync(process.execPath, [repoPath("ts/scripts/build-web.mjs"), "--check"], { encoding: "utf8" });
  assert.equal(r.status, 0, r.stderr);
  const html = readFileSync(repoPath("ts/standalone/inkwell.html"), "utf8");
  assert.equal(/<script[^>]+src=|<link[^>]+href=|https?:\/\//i.test(html), false, "no external files or requests");
});

const CHROME = ["/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser", process.env.CHROME ?? ""].find((p) => p && existsSync(p));

test("standalone page in headless Chrome: write, Ctrl+S saves and downloads, reload offers resume", { skip: CHROME ? false : "no Chrome found" }, async () => {
  const profile = mkdtempSync(join(tmpdir(), "inkwell-chrome-"));
  const downloads = mkdtempSync(join(tmpdir(), "inkwell-dl-"));
  const chrome = spawn(CHROME!, ["--headless=new", "--no-sandbox", "--disable-gpu", "--remote-debugging-port=0", "--user-data-dir=" + profile,
    "--no-first-run", "about:blank"], { stdio: "ignore" });
  try {
    let port = "";
    for (let i = 0; i < 100 && !port; i++) {
      await new Promise((r) => setTimeout(r, 100));
      const f = join(profile, "DevToolsActivePort");
      if (existsSync(f)) port = readFileSync(f, "utf8").split("\n")[0];
    }
    assert.ok(port, "Chrome started");
    const targets = await (await fetch("http://127.0.0.1:" + port + "/json")).json() as Array<{ type: string; webSocketDebuggerUrl: string }>;
    const ws = new WebSocket(targets.find((t) => t.type === "page")!.webSocketDebuggerUrl);
    await new Promise((r) => ws.addEventListener("open", r, { once: true }));
    let id = 0;
    const pending = new Map<number, (v: any) => void>();
    ws.addEventListener("message", (ev) => {
      const m = JSON.parse(String(ev.data));
      if (m.id && pending.has(m.id)) { pending.get(m.id)!(m); pending.delete(m.id); }
    });
    const send = (method: string, params: object = {}): Promise<any> => new Promise((r) => { const i = ++id; pending.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
    const evaluate = async (expr: string): Promise<any> => {
      const r = await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true });
      if (r.result.exceptionDetails) throw new Error(JSON.stringify(r.result.exceptionDetails));
      return r.result.result.value;
    };
    const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
    await send("Browser.setDownloadBehavior", { behavior: "allow", downloadPath: downloads });
    await send("Page.enable");
    await send("Page.navigate", { url: "file://" + repoPath("ts/standalone/inkwell.html") });
    await sleep(800);
    assert.ok((await evaluate("document.querySelector('#journal .ink').textContent")).length > 0, "opener shown");
    await evaluate("(() => { const e = document.getElementById('entry'); e.value = 'I keep circling back to the old barn and the orchard.'; " +
      "e.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true })); })()");
    await sleep(300);
    const replies = await evaluate("document.querySelectorAll('#journal .ink').length");
    assert.equal(replies, 2, "a reply was written");
    assert.ok(await evaluate("Object.keys(localStorage).some(k => k.startsWith('inkwell:session:'))"), "autosaved to localStorage");
    await evaluate("document.getElementById('entry').dispatchEvent(new KeyboardEvent('keydown', { key: 's', ctrlKey: true, bubbles: true }))");
    let files: string[] = [];
    for (let i = 0; i < 50 && !files.some((f) => f.endsWith(".json")); i++) { await sleep(100); files = readdirSync(downloads); }
    assert.ok(files.some((f) => /^inkwell-.*\.json$/.test(f)), "Ctrl+S downloaded the session file");
    assert.match(await evaluate("document.getElementById('status').textContent"), /Saved in this browser/);
    await send("Page.reload");
    await sleep(800);
    assert.match(await evaluate("document.getElementById('resume').textContent"), /unfinished entry/);
    await evaluate("document.querySelector('#resume button').click()");
    await sleep(300);
    assert.match(await evaluate("document.getElementById('journal').textContent"), /old barn and the orchard/);
    // Settings: the context window select changes how far back Inkwell looks and is remembered by the browser
    await evaluate("document.querySelector('[data-panel=settings]').click()");
    await sleep(200);
    assert.match(await evaluate("document.getElementById('panelBody').textContent"), /How far back Inkwell looks/);
    await evaluate("(() => { const s = document.querySelector('#panelBody select'); s.value = 'open'; s.dispatchEvent(new Event('change')); })()");
    await sleep(200);
    assert.match(await evaluate("document.getElementById('status').textContent"), /this whole session/);
    assert.equal(await evaluate("localStorage.getItem('inkwell:context_window')"), "open");
    ws.close();
  } finally {
    chrome.kill();
    await new Promise((r) => setTimeout(r, 300));
    rmSync(profile, { recursive: true, force: true });
    rmSync(downloads, { recursive: true, force: true });
  }
});
