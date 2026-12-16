// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
// Inkwell · contributor: Korg (AI assistant)
// The web journal's API without HTTP: the Node server and the no-install browser page both use it,
// and it answers exactly like the Python and Rust servers (same paths, same JSON shapes).

import { type Journal, listSessions } from "./journal.ts";
import * as R from "./report.ts";

export class HttpError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

const insightsOff = (): HttpError => new HttpError(403, "Session insights are off. Turn them on in Settings.");

export class Api {
  j: Journal;
  constructor(journal: Journal) {
    this.j = journal;
  }

  get(path: string, query: URLSearchParams = new URLSearchParams()): unknown {
    const j = this.j;
    switch (path) {
      case "/api/state":
        return j.state();
      case "/api/map":
        return R.reflectionMap(j.session);
      case "/api/analytics":
        if (!j.settings.analytics_mode) throw insightsOff();
        return R.analytics(j.session);
      case "/api/sessions":
        return { sessions: listSessions(j.store) };
      case "/api/export": {
        const fmt = query.get("format") ?? "md";
        if (fmt === "csv" && !j.settings.analytics_mode) throw insightsOff();
        try {
          return j.exportFile(fmt);
        } catch (e) {
          throw new HttpError(400, (e as Error).message);
        }
      }
    }
    throw new HttpError(404, "not found");
  }

  post(path: string, body: Record<string, unknown>): unknown {
    const j = this.j;
    try {
      switch (path) {
        case "/api/turn": {
          const text = String(body.text ?? "").trim();
          if (!text) throw new HttpError(400, "empty entry");
          const sig = body.signals && typeof body.signals === "object" && !Array.isArray(body.signals) ? body.signals : null;
          const turn = j.turn(text, sig);
          return { reply: turn.reply, badge: j.badge(turn) };
        }
        case "/api/mode":
          return { opener: j.setMode(String(body.mode ?? "")) };
        case "/api/window":
          j.setWindow(String(body.window ?? ""));
          return { window: j.session.window };
        case "/api/settings":
          j.setSetting(String(body.key ?? ""), Boolean(body.value));
          return { settings: j.settings };
        case "/api/save": {
          if (!j.session.events.length) return { message: "Nothing to save yet - write something first." };
          const paths = j.save();
          return { message: "Saved. Keep writing whenever you like.", paths };
        }
        case "/api/new":
          if (j.session.events.length) j.close(j.settings.auto_save_journal || j.unsaved());
          return { opener: j.newSession(String(body.mode ?? "mirror")) };
        case "/api/open":
          if (j.session.events.length && j.settings.auto_save_journal) j.close(true);
          j.open(String(body.id ?? ""));
          return { ok: true };
      }
    } catch (e) {
      if (e instanceof HttpError) throw e;
      throw new HttpError(400, (e as Error).message);
    }
    throw new HttpError(404, "not found");
  }
}
