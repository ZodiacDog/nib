# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Inkwell · contributor: Korg (AI assistant)
"""The journal: one session plus settings, autosave, save-anytime and resume. Used by the CLI and web UI."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

from . import __version__, report, storage
from . import policy as P
from .engine import Session, Turn
from .library import Library


def new_id() -> str:
    return time.strftime("%Y-%m-%d-%H%M%S") + "-" + os.urandom(2).hex()


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


class Journal:
    def __init__(self, library: Library, settings: dict[str, bool] | None = None,
                 decider: P.Decider | None = None) -> None:
        self.lib = library
        self.decider = decider
        self.settings = settings if settings is not None else storage.load_settings()
        self.window = storage.load_window() if settings is None else storage.DEFAULT_WINDOW
        self.session = Session(library, 0, decider=decider)
        self.id = ""
        self.created = ""
        self.status = "open"
        self.saved_turns = -1
        self.new()

    # sessions -----------------------------------------------------------------------------
    def new(self, mode: str = "mirror", seed: int | None = None) -> str:
        s = seed if seed is not None else int.from_bytes(os.urandom(4), "big")
        self.session = Session(self.lib, s, mode, self.decider, self.window)
        self.id = new_id()
        self.created = now()
        self.status = "open"
        self.saved_turns = -1
        return self.session.opener

    def open(self, ref: str) -> None:
        data = storage.read_session(ref)
        storage.session_path(str(data.get("id", "")))  # the id names files (/export, autosave): reject anything else
        self.session = Session.replay(self.lib, int(data["seed"]), str(data.get("start_mode", "mirror")),
                                      list(data.get("events", [])), self.decider,
                                      str(data.get("start_window", storage.DEFAULT_WINDOW)))
        if data.get("opener"):
            self.session.opener = str(data["opener"])
        if data.get("mode") in P.MODES and data["mode"] != self.session.mode:
            self.session.set_mode(str(data["mode"]))
        self.id = str(data["id"])
        self.created = str(data.get("created", ""))
        self.status = "open"
        self.saved_turns = len(self.session.events)

    def unfinished(self) -> list[dict[str, Any]]:
        return [s for s in storage.list_sessions() if s["status"] == "open" and s["id"] != self.id]

    # writing ------------------------------------------------------------------------------
    def turn(self, text: str, signals: dict[str, Any] | None = None) -> Turn:
        used = signals if self.settings.get("cadence_sensing") else None
        result = self.session.turn(text, used)
        if self.settings.get("auto_save_journal"):
            self.write_session()
        return result

    def set_mode(self, mode: str) -> str:
        opener = self.session.set_mode(mode)
        if self.settings.get("auto_save_journal") and self.session.events:
            self.write_session()
        return opener

    def set_window(self, window: str) -> None:
        """Change how far back Inkwell looks, for this session and for new ones. The journal keeps everything."""
        self.session.set_window(window)
        self.window = window
        storage.save_window(window)
        if self.settings.get("auto_save_journal") and self.session.events:
            self.write_session()

    def set_setting(self, key: str, value: bool) -> None:
        if key not in storage.DEFAULT_SETTINGS:
            raise KeyError(key)
        self.settings[key] = bool(value)
        storage.save_settings(self.settings)

    # saving -------------------------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {"format": "inkwell-session/1", "app": f"inkwell-python {__version__}", "id": self.id,
                "seed": self.session.seed, "start_mode": self.session.start_mode,
                "mode": self.session.mode, "start_window": self.session.start_window,
                "window": self.session.window, "created": self.created, "updated": now(),
                "status": self.status, "opener": self.session.opener, "events": self.session.events}

    def write_session(self) -> Path:
        path = storage.session_path(self.id)
        storage.atomic_write(path, json.dumps(self.to_dict(), indent=2, ensure_ascii=False) + "\n")
        self.saved_turns = len(self.session.events)
        return path

    def save(self) -> dict[str, str]:
        """Save now (JSON + Markdown). The session keeps going."""
        paths = {"json": str(self.write_session())}
        md = storage.journal_dir() / f"{self.id}.md"
        storage.atomic_write(md, report.markdown(self.session, self.id, self.created) + "\n")
        paths["markdown"] = str(md)
        if self.settings.get("analytics_mode") and self.session.turns:
            storage.record_analytics(self.id, report.analytics(self.session))
        return paths

    def unsaved(self) -> bool:
        return len(self.session.events) != self.saved_turns and bool(self.session.events)

    def close(self, save: bool = True) -> dict[str, str] | None:
        self.status = "closed"
        if save and self.session.events:
            return self.save()
        return None

    # views --------------------------------------------------------------------------------
    def badge(self, turn: Turn) -> dict[str, Any] | None:
        if not (self.settings.get("cadence_sensing") and self.settings.get("show_cadence_badge")):
            return None
        if turn.signals is None:
            return None
        return {**turn.signals, "length_vs_usual_pct": turn.length_pct,
                "state": P.CADENCE_NAMES[turn.cadence]}

    def entries(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        ti = 0
        for e in self.session.events:
            if e["type"] == "mode":
                out.append({"kind": "mode", "mode": e["mode"]})
            elif e["type"] == "window":
                out.append({"kind": "window", "window": e["window"]})
            else:
                t = self.session.turns[ti]
                ti += 1
                out.append({"kind": "turn", "text": t.text, "reply": t.reply, "mode": t.mode,
                            "badge": self.badge(t)})
        return out

    def state(self) -> dict[str, Any]:
        return {"session": {"id": self.id, "mode": self.session.mode, "opener": self.session.opener,
                            "entries": self.entries(), "unsaved": self.unsaved()},
                "window": {"value": self.session.window, "default": self.window, "label": storage.WINDOW_LABEL,
                           "help": storage.WINDOW_HELP, "choices": storage.WINDOW_CHOICES},
                "settings": self.settings, "help": storage.SETTING_HELP, "labels": storage.SETTING_LABELS,
                "unfinished": self.unfinished()}
