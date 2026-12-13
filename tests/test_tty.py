# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Inkwell · contributor: Korg (AI assistant)
"""The raw-terminal reader, driven through a real pseudo-terminal."""

from __future__ import annotations

import io
import os
import sys
import threading

import pytest

pty = pytest.importorskip("pty")

from inkwell import cli  # noqa: E402


class FakeStdin(io.StringIO):
    def __init__(self, fd: int) -> None:
        super().__init__()
        self.fd = fd

    def fileno(self) -> int:
        return self.fd

    def isatty(self) -> bool:
        return True


def run_reader(monkeypatch: pytest.MonkeyPatch, data: bytes) -> tuple[str, dict[str, int]]:
    master, slave = pty.openpty()
    try:
        monkeypatch.setattr(sys, "stdin", FakeStdin(slave))
        # type after the reader has switched the terminal out of line mode, as a person would
        timer = threading.Timer(0.3, os.write, (master, data))
        timer.start()
        try:
            return cli.read_line_raw("> ")
        finally:
            timer.join()
    finally:
        os.close(master)
        os.close(slave)


def test_raw_reader_counts_corrections_but_keeps_no_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    text, sig = run_reader(monkeypatch, "helo\x7flo w\u00f6rld\x1b[D\r".encode())
    assert text == "hello w\u00f6rld"
    assert set(sig) == {"pause_before_start_ms", "typing_wpm", "edit_ratio_pct", "burst_pause_count"}
    assert sig["edit_ratio_pct"] == 1 * 100 // 14


def test_raw_reader_ctrl_d(monkeypatch: pytest.MonkeyPatch) -> None:
    # (Ctrl+C is turned into SIGINT by the terminal itself, so it is not replayed here.)
    with pytest.raises(EOFError):
        run_reader(monkeypatch, b"\x04")
