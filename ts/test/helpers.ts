// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
// Inkwell · contributor: Korg (AI assistant)
import { mkdtempSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { libraryFromData } from "../src/library.ts";

export const REPO = new URL("../../", import.meta.url);
export const repoPath = (p: string): string => new URL(p, REPO).pathname;
export const lib = libraryFromData(JSON.parse(readFileSync(repoPath("library/prompts.json"), "utf8")));
export const tempHome = (): string => mkdtempSync(join(tmpdir(), "inkwell-ts-"));
export const plain = (v: unknown): unknown => JSON.parse(JSON.stringify(v));
