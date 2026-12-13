# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Inkwell · contributor: Korg (AI assistant)
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "python"))

from inkwell.library import Library  # noqa: E402


@pytest.fixture(scope="session")
def lib() -> Library:
    return Library.load(ROOT / "library" / "prompts.json")


@pytest.fixture(autouse=True)
def inkwell_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "home"
    monkeypatch.setenv("INKWELL_HOME", str(home))
    return home
