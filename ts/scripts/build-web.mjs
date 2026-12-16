// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
// Inkwell · contributor: Korg (AI assistant)
// Builds standalone/inkwell.html: one self-contained file (page, styles, ui.js, engine and library)
// that opens straight from disk in any modern browser. Nothing to install to use it.
//   node scripts/build-web.mjs [--check]   (--check fails if the committed file is out of date)

import { build } from "esbuild";
import { readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const TS = join(dirname(fileURLToPath(import.meta.url)), "..");
const WEB = join(TS, "..", "web");
const OUT = join(TS, "standalone", "inkwell.html");

const res = await build({
  entryPoints: [join(TS, "src", "browser", "main.ts")], bundle: true, write: false, format: "iife",
  globalName: "InkwellBrowser", target: "es2020", platform: "browser", legalComments: "none", charset: "utf8",
});
const engine = res.outputFiles[0].text;
const safe = (js) => js.replace(/<\/script/gi, "<\\/script").replace(/<!--/g, "<\\!--");
const html = readFileSync(join(WEB, "index.html"), "utf8");
const css = readFileSync(join(WEB, "style.css"), "utf8");
const ui = readFileSync(join(WEB, "ui.js"), "utf8");
const swap = (text, name, body) => {
  const re = new RegExp("<!--INKWELL:" + name + "-->[\\s\\S]*?<!--/INKWELL:" + name + "-->");
  if (!re.test(text)) throw new Error("marker INKWELL:" + name + " missing from web/index.html");
  return text.replace(re, () => body);
};
let out = swap(html, "STYLE", "<style>\n" + css + "</style>");
out = swap(out, "SCRIPTS", "<script>\n" + safe(ui) + "<\/script>\n<script>\n" + safe(engine) +
  "<\/script>\n<script>InkwellUI.start(InkwellBrowser.start());<\/script>");
out = out.replace("<!-- Inkwell ·", "<!-- Built by ts/scripts/build-web.mjs - do not edit by hand. Inkwell ·");

if (process.argv.includes("--check")) {
  const cur = readFileSync(OUT, "utf8");
  if (cur !== out) { console.error("standalone/inkwell.html is out of date: run npm run build:web"); process.exit(1); }
  console.log("standalone/inkwell.html is up to date (" + Buffer.byteLength(out) + " bytes)");
} else {
  mkdirSync(dirname(OUT), { recursive: true });
  writeFileSync(OUT, out);
  console.log("wrote " + OUT + " (" + Buffer.byteLength(out) + " bytes)");
}
