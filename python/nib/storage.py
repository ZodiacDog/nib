# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Nib · contributor: Korg (AI assistant)
"""Local storage: settings, crash-safe session files, journal exports and the opt-in analytics store.

Everything lives under ~/.nib (or $NIB_HOME). Nothing is ever sent anywhere.
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any

DEFAULT_SETTINGS: dict[str, bool] = {
    "cadence_sensing": False,
    "show_cadence_badge": False,
    "analytics_mode": False,
    "auto_save_journal": True,
}
SETTING_HELP: dict[str, str] = {
    "cadence_sensing": "Lets Nib notice how you type (pauses, speed, corrections) as four summary "
                       "numbers per entry, to time its questions; your keystrokes are never saved.",
    "show_cadence_badge": "Shows you the exact numbers Nib noticed after each entry.",
    "analytics_mode": "Keeps a private summary of your sessions on this computer so you can see "
                      "patterns over time.",
    "auto_save_journal": "Saves your journal after every reply, so nothing is lost if the window closes.",
}
WINDOW_OPTIONS = ("300", "1000", "open")
DEFAULT_WINDOW = "1000"
WINDOW_LABEL = "How far back Nib looks"
WINDOW_HELP = ("Nib follows your ideas and brings back dropped threads using only your last 300 or 1,000 words, "
               "or everything in this session when set to Open; your saved journal always keeps every word.")
WINDOW_CHOICES = {"300": "Last 300 words", "1000": "Last 1,000 words (default)", "open": "Open: this whole session"}
SETTING_LABELS: dict[str, str] = {
    "cadence_sensing": "Notice my typing rhythm",
    "show_cadence_badge": "Show me what Nib noticed",
    "analytics_mode": "Keep session insights",
    "auto_save_journal": "Autosave after every reply",
}


SESSION_FORMATS = ("nib-session/1", "inkwell-session/1")  # the second is the name before 2026-12-16
ANALYTICS_FORMATS = ("nib-analytics/1", "inkwell-analytics/1")


def is_session(data: Any) -> bool:
    return isinstance(data, dict) and data.get("format") in SESSION_FORMATS


def home() -> Path:
    """$NIB_HOME, else $INKWELL_HOME (the old name), else ~/.nib.

    If ~/.nib does not exist yet but the old ~/.inkwell does, ~/.inkwell is copied to ~/.nib once,
    so every saved journal, setting and insight carries over. The old folder is left as it was.
    """
    env = os.environ.get("NIB_HOME") or os.environ.get("INKWELL_HOME")
    if env:
        return Path(env)
    new = Path.home() / ".nib"
    old = Path.home() / ".inkwell"
    if not new.exists() and old.is_dir():
        _migrate(old, new)
        if not new.exists():
            return old  # copy failed: keep using the old folder rather than lose sight of it
    return new


def _migrate(old: Path, new: Path) -> None:
    tmp = new.with_name(f".nib.migrating-{os.getpid()}")
    try:
        shutil.copytree(old, tmp)
        os.replace(tmp, new)
    except OSError:
        shutil.rmtree(tmp, ignore_errors=True)


def sessions_dir() -> Path:
    return home() / "sessions"


def journal_dir() -> Path:
    return home() / "journal"


def atomic_write(path: Path, text: str) -> None:
    """Write to a temp file in the same folder, fsync, then rename over the target.
    A crash leaves either the old file or the new one, never half of each."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="." + path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def load_settings() -> dict[str, bool]:
    settings = dict(DEFAULT_SETTINGS)
    path = home() / "config.json"
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        if isinstance(data, dict):
            for key in DEFAULT_SETTINGS:
                if isinstance(data.get(key), bool):
                    settings[key] = data[key]
    return settings


def _write_config(settings: dict[str, bool], window: str) -> None:
    clean: dict[str, bool | str] = {k: bool(settings.get(k, v)) for k, v in DEFAULT_SETTINGS.items()}
    clean["context_window"] = window if window in WINDOW_OPTIONS else DEFAULT_WINDOW
    atomic_write(home() / "config.json", json.dumps(clean, indent=2) + "\n")


def save_settings(settings: dict[str, bool]) -> None:
    _write_config(settings, load_window())


def load_window() -> str:
    """The context window new sessions start with: "300", "1000" (default) or "open"."""
    path = home() / "config.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except (OSError, ValueError):
        data = {}
    value = data.get("context_window") if isinstance(data, dict) else None
    return value if isinstance(value, str) and value in WINDOW_OPTIONS else DEFAULT_WINDOW


def save_window(window: str) -> None:
    if window not in WINDOW_OPTIONS:
        raise ValueError(f"unknown context window {window!r}; choose 300, 1000 or open")
    _write_config(load_settings(), window)


def session_path(session_id: str) -> Path:
    if not session_id or any(c not in "0123456789abcdefghijklmnopqrstuvwxyz-" for c in session_id):
        raise ValueError(f"not a session id: {session_id!r}")
    return sessions_dir() / f"{session_id}.json"


def read_session(ref: str) -> dict[str, Any]:
    path = Path(ref) if ref.endswith(".json") else session_path(ref)
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("format") not in SESSION_FORMATS:
        raise ValueError(f"{path} is not a Nib session file")
    return data


def list_sessions() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    folder = sessions_dir()
    if not folder.is_dir():
        return out
    for path in folder.glob("*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict) or data.get("format") not in SESSION_FORMATS:
            continue
        turns = [e for e in data.get("events", []) if e.get("type") == "turn"]
        preview = turns[0]["text"][:60] if turns else ""
        out.append({"id": data.get("id", path.stem), "status": data.get("status", "open"),
                    "updated": data.get("updated", ""), "created": data.get("created", ""),
                    "mode": data.get("mode", "mirror"), "turns": len(turns), "preview": preview})
    out.sort(key=lambda s: (s["updated"], s["id"]), reverse=True)
    return out


def analytics_path() -> Path:
    return home() / "analytics.json"


def load_analytics_store() -> dict[str, Any]:
    path = analytics_path()
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("format") in ANALYTICS_FORMATS:
                return data
        except (OSError, ValueError):
            pass
    return {"format": "nib-analytics/1", "sessions": {}}


def record_analytics(session_id: str, report: dict[str, Any]) -> None:
    """Store one session's aggregate numbers (replacing any earlier copy of the same session)."""
    store = load_analytics_store()
    store["sessions"][session_id] = {"summary": report["summary"], "families": report["families"]}
    atomic_write(analytics_path(), json.dumps(store, indent=2, ensure_ascii=False) + "\n")


def aggregate_families(store: dict[str, Any]) -> list[dict[str, Any]]:
    totals: dict[str, dict[str, int]] = {}
    for sess in store.get("sessions", {}).values():
        for fam in sess.get("families", []):
            t = totals.setdefault(fam["family"], {"uses": 0, "followed": 0, "sum_next_words": 0,
                                                  "sum_next_new_concepts": 0, "stalls": 0, "flows": 0})
            for k in t:
                t[k] += int(fam.get(k, 0))
    out = []
    for key, t in sorted(totals.items()):
        n = t["followed"]
        out.append({"family": key, "uses": t["uses"], "followed": n,
                    "avg_next_words": t["sum_next_words"] // n if n else 0,
                    "avg_next_new_concepts": t["sum_next_new_concepts"] // n if n else 0,
                    "stall_rate_pct": t["stalls"] * 100 // n if n else 0,
                    "flow_rate_pct": t["flows"] * 100 // n if n else 0})
    return out
