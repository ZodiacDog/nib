// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
// Inkwell · contributor: Korg (AI assistant)
// 'inkwell-ts serve': the shared web journal on 127.0.0.1 only, with the same guards as the other builds
// (localhost Host header, X-Inkwell on every POST, 1 MB body limit, no external requests).

import { readFileSync } from "node:fs";
import { createServer, type IncomingMessage, type Server, type ServerResponse } from "node:http";
import { join } from "node:path";
import { Api, HttpError } from "../api.ts";

export const MAX_BODY = 1_000_000;
const CSP = "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; " +
  "connect-src 'self'; img-src 'self' blob:; frame-ancestors 'none'";
const STATIC: Record<string, [string, string]> = {
  "/": ["index.html", "text/html; charset=utf-8"],
  "/index.html": ["index.html", "text/html; charset=utf-8"],
  "/ui.js": ["ui.js", "text/javascript; charset=utf-8"],
  "/style.css": ["style.css", "text/css; charset=utf-8"],
};

function send(res: ServerResponse, code: number, body: string | Buffer, ctype: string): void {
  const buf = typeof body === "string" ? Buffer.from(body, "utf8") : body;
  res.writeHead(code, { "Content-Type": ctype, "Content-Length": buf.length, "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff", "Content-Security-Policy": CSP });
  res.end(buf);
}

const json = (res: ServerResponse, code: number, obj: unknown): void => send(res, code, JSON.stringify(obj), "application/json; charset=utf-8");

export function makeServer(api: Api, webRoot: string): Server {
  const server = createServer((req: IncomingMessage, res: ServerResponse) => {
    const addr = server.address();
    const port = addr && typeof addr === "object" ? addr.port : 0;
    const host = req.headers.host ?? "";
    if (host !== "127.0.0.1:" + port && host !== "localhost:" + port) {
      json(res, 403, { error: "Inkwell only answers on localhost" });
      return;
    }
    const url = new URL(req.url ?? "/", "http://127.0.0.1");
    const run = (fn: () => unknown): void => {
      try {
        json(res, 200, fn());
      } catch (e) {
        json(res, e instanceof HttpError ? e.status : 500, { error: (e as Error).message });
      }
    };
    if (req.method === "GET") {
      const st = STATIC[url.pathname];
      if (st) send(res, 200, readFileSync(join(webRoot, st[0])), st[1]);
      else if (url.pathname.startsWith("/api/")) run(() => api.get(url.pathname, url.searchParams));
      else json(res, 404, { error: "not found" });
      return;
    }
    if (req.method !== "POST" || req.headers["x-inkwell"] !== "1") {
      json(res, 403, { error: "forbidden" });
      return;
    }
    if (Number(req.headers["content-length"] ?? 0) > MAX_BODY) {
      json(res, 413, { error: "entry too large" });
      req.destroy();
      return;
    }
    const chunks: Buffer[] = [];
    let size = 0;
    req.on("data", (c: Buffer) => {
      size += c.length;
      if (size > MAX_BODY) {
        json(res, 413, { error: "entry too large" });
        req.destroy();
      } else chunks.push(c);
    });
    req.on("end", () => {
      if (size > MAX_BODY) return;
      let body: unknown;
      try {
        body = chunks.length ? JSON.parse(Buffer.concat(chunks).toString("utf8")) : {};
      } catch {
        json(res, 400, { error: "bad JSON" });
        return;
      }
      if (!body || typeof body !== "object" || Array.isArray(body)) {
        json(res, 400, { error: "bad JSON" });
        return;
      }
      run(() => api.post(url.pathname, body as Record<string, unknown>));
    });
  });
  return server;
}
