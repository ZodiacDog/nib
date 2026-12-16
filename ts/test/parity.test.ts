// SPDX-License-Identifier: MIT
// Golden parity: every scripted session must give exactly the Python decisions, replies, map and analytics.
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { test } from "node:test";
import { replayScript } from "../src/journal.ts";
import { lib, plain, repoPath } from "./helpers.ts";

const names = readdirSync(repoPath("parity/sessions/")).filter((f) => f.endsWith(".json")).sort();

test("there are golden sessions to check", () => assert.ok(names.length >= 13));
for (const name of names) {
  test("golden parity: " + name, () => {
    const script = JSON.parse(readFileSync(repoPath("parity/sessions/" + name), "utf8"));
    const gold = JSON.parse(readFileSync(repoPath("parity/golden/" + name), "utf8"));
    assert.deepStrictEqual(plain(replayScript(lib, script)), gold);
  });
}
