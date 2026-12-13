# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Inkwell · contributor: Korg (AI assistant)
from __future__ import annotations

import http.client
import json
import threading
from collections.abc import Iterator
from typing import Any

import pytest
from inkwell.app import Journal
from inkwell.library import Library
from inkwell.web import Api, make_server


@pytest.fixture()
def server(lib: Library) -> Iterator[tuple[int, Api]]:
    srv, api = make_server(lib, 0)
    port = int(srv.server_address[1])
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield port, api
    srv.shutdown()
    srv.server_close()


def req(port: int, method: str, path: str, body: Any = None, headers: dict[str, str] | None = None,
        host: str | None = None) -> tuple[int, Any]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    h = {"Host": host or f"127.0.0.1:{port}"}
    if body is not None:
        h.update({"Content-Type": "application/json", "X-Inkwell": "1"})
    h.update(headers or {})
    conn.request(method, path, body=json.dumps(body) if body is not None else None, headers=h)
    r = conn.getresponse()
    raw = r.read()
    ctype = r.getheader("Content-Type") or ""
    return r.status, json.loads(raw) if "json" in ctype else raw.decode("utf-8")


def test_pages_and_flow(server: tuple[int, Api]) -> None:
    port, api = server
    code, page = req(port, "GET", "/")
    assert code == 200 and "Inkwell" in page and "avatar" not in page.lower()
    assert req(port, "GET", "/ui.js")[0] == 200 and req(port, "GET", "/style.css")[0] == 200
    assert req(port, "GET", "/nope")[0] == 404
    code, st = req(port, "GET", "/api/state")
    assert code == 200 and st["settings"]["cadence_sensing"] is False and st["session"]["entries"] == []
    assert req(port, "POST", "/api/save", {})[1]["message"].startswith("Nothing to save")
    code, r = req(port, "POST", "/api/turn", {"text": "I think the creek always floods in March.",
                                              "signals": {"pause_before_start_ms": 1, "typing_wpm": 2}})
    assert code == 200 and r["reply"] and r["badge"] is None
    assert api.j.session.turns[0].signals is None
    assert req(port, "POST", "/api/turn", {"text": "   "})[0] == 400
    assert req(port, "POST", "/api/mode", {"mode": "feynman"})[1]["opener"]
    assert req(port, "POST", "/api/mode", {"mode": "x"})[0] == 400
    assert req(port, "POST", "/api/save", {})[1]["message"].startswith("Saved")
    assert req(port, "GET", "/api/map")[1]["turns"] == 1
    assert req(port, "GET", "/api/analytics")[0] == 403
    assert req(port, "GET", "/api/export?format=csv")[0] == 403
    assert req(port, "POST", "/api/settings", {"key": "analytics_mode", "value": True})[0] == 200
    assert req(port, "GET", "/api/analytics")[1]["summary"]["turns"] == 1
    assert req(port, "GET", "/api/export?format=csv")[1]["text"].startswith("family")
    assert "Reflection Map" in req(port, "GET", "/api/export?format=md")[1]["text"]
    assert json.loads(req(port, "GET", "/api/export?format=json")[1]["text"])["events"]
    assert req(port, "GET", "/api/export?format=pdf")[0] == 400
    assert req(port, "POST", "/api/settings", {"key": "bogus", "value": True})[0] == 400
    sid = api.j.id
    assert req(port, "POST", "/api/new", {"mode": "flesh_out"})[1]["opener"]
    assert len(req(port, "GET", "/api/sessions")[1]["sessions"]) == 1
    assert req(port, "POST", "/api/open", {"id": sid})[1]["ok"] is True
    assert api.j.id == sid and len(api.j.session.turns) == 1
    assert req(port, "POST", "/api/nope", {})[0] == 404
    assert req(port, "GET", "/api/nope")[0] == 404


def test_guards(server: tuple[int, Api]) -> None:
    port, _ = server
    assert req(port, "GET", "/", host="evil.example")[0] == 403
    assert req(port, "POST", "/api/turn", {"text": "x"}, host="evil.example:80")[0] == 403
    assert req(port, "POST", "/api/turn", {"text": "x"}, headers={"X-Inkwell": "0"})[0] == 403
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    conn.request("POST", "/api/turn", body="{bad", headers={"Host": f"127.0.0.1:{port}", "X-Inkwell": "1"})
    assert conn.getresponse().status == 400
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    conn.request("POST", "/api/turn", body="[1]", headers={"Host": f"127.0.0.1:{port}", "X-Inkwell": "1"})
    assert conn.getresponse().status == 400
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    conn.request("POST", "/api/turn", body="", headers={"Host": f"127.0.0.1:{port}", "X-Inkwell": "1",
                                                        "Content-Length": "2000000"})
    assert conn.getresponse().status == 413


def test_badge_when_opted_in(lib: Library) -> None:
    j = Journal(lib)
    api = Api(j)
    api.post("/api/settings", {"key": "cadence_sensing", "value": True})
    api.post("/api/settings", {"key": "show_cadence_badge", "value": True})
    r = api.post("/api/turn", {"text": "One two three four five six seven eight nine ten eleven twelve.",
                               "signals": {"pause_before_start_ms": 500, "typing_wpm": 60,
                                           "edit_ratio_pct": 2, "burst_pause_count": 0}})
    assert r["badge"]["state"] == "FLOW"
