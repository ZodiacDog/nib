# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Nib · contributor: Korg (AI assistant)
"""Old Inkwell saves carry over after the rename to Nib (2026-12-16)."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from nib import storage
from nib.library import Library


def _old_save(home: Path) -> str:
    """Write a session with the real CLI, then make it look exactly like a save from before the rename."""
    env = {**os.environ, "NIB_HOME": str(home)}
    subprocess.run([sys.executable, "-m", "nib"], input="A paper boat floats down the stream.\nThe stream is quiet today.\n"
                   "/set analytics_mode on\n/quit\n", text=True, capture_output=True, env=env, check=True)
    files = sorted((home / "sessions").glob("*.json"))
    assert len(files) == 1
    for p in home.rglob("*.json"):
        text = p.read_text(encoding="utf-8")
        p.write_text(text.replace('"nib-session/1"', '"inkwell-session/1"').replace('"nib-analytics/1"', '"inkwell-analytics/1"')
                     .replace("nib-python", "inkwell-python"), encoding="utf-8")
    return files[0].stem


@pytest.fixture
def user_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    h = tmp_path / "user"
    h.mkdir()
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.setenv("USERPROFILE", str(h))
    monkeypatch.delenv("NIB_HOME", raising=False)
    monkeypatch.delenv("INKWELL_HOME", raising=False)
    return h


def test_old_inkwell_folder_is_copied_to_nib_and_resumes(user_home: Path, monkeypatch: pytest.MonkeyPatch,
                                                         capsys: None = None) -> None:
    old = user_home / ".inkwell"
    sid = _old_save(user_home / "scratch")
    shutil.copytree(user_home / "scratch", old)
    monkeypatch.delenv("NIB_HOME", raising=False)
    before = {p.relative_to(old): p.read_bytes() for p in old.rglob("*") if p.is_file()}
    assert "inkwell-session/1" in (old / "sessions" / f"{sid}.json").read_text(encoding="utf-8")

    assert storage.home() == user_home / ".nib"
    assert {p.relative_to(user_home / ".nib"): p.read_bytes() for p in (user_home / ".nib").rglob("*") if p.is_file()} == before
    assert {p.relative_to(old): p.read_bytes() for p in old.rglob("*") if p.is_file()} == before  # old folder untouched
    assert [s["id"] for s in storage.list_sessions()] == [sid]

    env = {k: v for k, v in os.environ.items() if k not in ("NIB_HOME", "INKWELL_HOME")}
    r = subprocess.run([sys.executable, "-m", "nib", "open", sid], input="The boat drifts past the old willow tree.\n/quit\n",
                       text=True, capture_output=True, env=env, check=True)
    out = r.stdout
    assert "Welcome back" in out
    data = json.loads((user_home / ".nib" / "sessions" / f"{sid}.json").read_text(encoding="utf-8"))
    assert data["format"] == "nib-session/1"  # saved again in the new format
    assert len([e for e in data["events"] if e["type"] == "turn"]) == 3


def test_existing_nib_folder_is_never_overwritten(user_home: Path) -> None:
    (user_home / ".inkwell").mkdir()
    (user_home / ".inkwell" / "settings.json").write_text("{}", encoding="utf-8")
    (user_home / ".nib").mkdir()
    (user_home / ".nib" / "marker").write_text("keep", encoding="utf-8")
    assert storage.home() == user_home / ".nib"
    assert (user_home / ".nib" / "marker").read_text(encoding="utf-8") == "keep"
    assert not (user_home / ".nib" / "settings.json").exists()


def test_old_env_var_still_points_at_the_data(user_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INKWELL_HOME", str(user_home / "elsewhere"))
    assert storage.home() == user_home / "elsewhere"
    monkeypatch.setenv("NIB_HOME", str(user_home / "newer"))
    assert storage.home() == user_home / "newer"


def test_no_old_folder_means_plain_nib_folder(user_home: Path) -> None:
    assert storage.home() == user_home / ".nib"
    assert not (user_home / ".nib").exists()


def test_old_library_format_and_env_are_accepted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    src = Path(__file__).resolve().parent.parent / "library" / "prompts.json"
    data = json.loads(src.read_text(encoding="utf-8"))
    data["format"] = "inkwell-library/1"
    old = tmp_path / "prompts.json"
    old.write_text(json.dumps(data), encoding="utf-8")
    assert len(Library.load(old).families) > 0
    monkeypatch.delenv("NIB_LIBRARY", raising=False)
    monkeypatch.setenv("INKWELL_LIBRARY", str(old))
    from nib import library
    assert library.default_library_path() == old
