# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Inkwell · contributor: Korg (AI assistant)
"""The local web journal: a stdlib HTTP server bound to 127.0.0.1 only.

No external requests, fonts or CDNs. POSTs must carry the X-Inkwell header and a localhost Host,
so other web pages open in the same browser cannot drive the journal.
"""

from __future__ import annotations

import json
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from . import report, storage
from .app import Journal
from .library import Library

MAX_BODY = 1_000_000
STATIC = {"/ui.js": ("ui.js", "text/javascript; charset=utf-8"),
          "/style.css": ("style.css", "text/css; charset=utf-8")}


def web_dir() -> Path:
    here = Path(__file__).resolve().parent
    for cand in (here / "web", here.parent.parent / "web"):
        if (cand / "index.html").is_file():
            return cand
    raise FileNotFoundError("Inkwell web files (web/index.html) not found")


class Api:
    """Request handling without HTTP, so it can be tested directly."""

    def __init__(self, journal: Journal) -> None:
        self.j = journal
        self.lock = threading.Lock()

    def get(self, path: str, query: dict[str, list[str]]) -> dict[str, Any]:
        with self.lock:
            if path == "/api/state":
                return self.j.state()
            if path == "/api/map":
                return report.reflection_map(self.j.session)
            if path == "/api/analytics":
                if not self.j.settings.get("analytics_mode"):
                    raise PermissionError("Session insights are off. Turn them on in Settings.")
                return report.analytics(self.j.session)
            if path == "/api/sessions":
                return {"sessions": storage.list_sessions()}
            if path == "/api/export":
                fmt = (query.get("format") or ["md"])[0]
                if fmt == "md":
                    return {"name": f"inkwell-{self.j.id}.md", "mime": "text/markdown",
                            "text": report.markdown(self.j.session, self.j.id, self.j.created) + "\n"}
                if fmt == "json":
                    return {"name": f"inkwell-{self.j.id}.json", "mime": "application/json",
                            "text": json.dumps(self.j.to_dict(), indent=2, ensure_ascii=False) + "\n"}
                if fmt == "csv":
                    if not self.j.settings.get("analytics_mode"):
                        raise PermissionError("Session insights are off. Turn them on in Settings.")
                    fams = report.analytics(self.j.session)["families"]
                    return {"name": f"inkwell-{self.j.id}-insights.csv", "mime": "text/csv",
                            "text": report.families_csv(fams)}
                raise ValueError("format must be md, json or csv")
        raise LookupError(path)

    def post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            if path == "/api/turn":
                text = str(body.get("text", "")).strip()
                if not text:
                    raise ValueError("empty entry")
                sig = body.get("signals")
                turn = self.j.turn(text, sig if isinstance(sig, dict) else None)
                return {"reply": turn.reply, "badge": self.j.badge(turn)}
            if path == "/api/mode":
                return {"opener": self.j.set_mode(str(body.get("mode", "")))}
            if path == "/api/window":
                self.j.set_window(str(body.get("window", "")))
                return {"window": self.j.session.window}
            if path == "/api/settings":
                self.j.set_setting(str(body.get("key", "")), bool(body.get("value")))
                return {"settings": self.j.settings}
            if path == "/api/save":
                if not self.j.session.events:
                    return {"message": "Nothing to save yet - write something first."}
                paths = self.j.save()
                return {"message": "Saved. Keep writing whenever you like.", "paths": paths}
            if path == "/api/new":
                if self.j.session.events:
                    self.j.close(save=self.j.settings.get("auto_save_journal", True) or self.j.unsaved())
                return {"opener": self.j.new(str(body.get("mode", "mirror")))}
            if path == "/api/open":
                if self.j.session.events and self.j.settings.get("auto_save_journal"):
                    self.j.close(save=True)
                self.j.open(str(body.get("id", "")))
                return {"ok": True}
        raise LookupError(path)


def make_handler(api: Api, port: int, root: Path) -> type[BaseHTTPRequestHandler]:
    allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    class Handler(BaseHTTPRequestHandler):
        server_version = "Inkwell"

        def log_message(self, format: str, *args: Any) -> None:  # keep the terminal quiet
            return

        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
                             "connect-src 'self'; img-src 'self' blob:; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, obj: Any) -> None:
            self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def _host_ok(self) -> bool:
            return self.headers.get("Host", "") in allowed_hosts

        def _run(self, fn: Any, *args: Any) -> None:
            try:
                self._json(200, fn(*args))
            except (ValueError, KeyError, TypeError) as exc:
                self._json(400, {"error": str(exc)})
            except LookupError:
                self._json(404, {"error": "not found"})
            except PermissionError as exc:
                self._json(403, {"error": str(exc)})

        def do_GET(self) -> None:  # noqa: N802
            if not self._host_ok():
                self._json(403, {"error": "Inkwell only answers on localhost"})
                return
            url = urlparse(self.path)
            if url.path in ("/", "/index.html"):
                self._send(200, (root / "index.html").read_bytes(), "text/html; charset=utf-8")
            elif url.path in STATIC:
                name, ctype = STATIC[url.path]
                self._send(200, (root / name).read_bytes(), ctype)
            elif url.path.startswith("/api/"):
                self._run(api.get, url.path, parse_qs(url.query))
            else:
                self._json(404, {"error": "not found"})

        def do_POST(self) -> None:  # noqa: N802
            if not self._host_ok() or self.headers.get("X-Inkwell") != "1":
                self._json(403, {"error": "forbidden"})
                return
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                self._json(413, {"error": "entry too large"})
                return
            try:
                body = json.loads(self.rfile.read(length) or b"{}")
            except ValueError:
                self._json(400, {"error": "bad JSON"})
                return
            if not isinstance(body, dict):
                self._json(400, {"error": "bad JSON"})
                return
            self._run(api.post, urlparse(self.path).path, body)

    return Handler


def make_server(lib: Library, port: int, journal: Journal | None = None) -> tuple[ThreadingHTTPServer, Api]:
    api = Api(journal or Journal(lib))
    root = web_dir()
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(api, port, root))
    bound = int(server.server_address[1])
    if bound != port:  # port 0 picks a free port; allow that port in the Host check
        server.RequestHandlerClass = make_handler(api, bound, root)
    return server, api


def serve(lib: Library, port: int, open_browser: bool = True) -> int:
    server, api = make_server(lib, port)
    url = f"http://127.0.0.1:{port}/"
    print(f"Inkwell is open at {url}  (only on this computer). Press Ctrl+C to stop.")
    if open_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        if api.j.session.events:
            api.j.close(save=bool(api.j.settings.get("auto_save_journal")) or api.j.unsaved())
        print("\nInkwell stopped. Your journal is saved.")
    return 0
