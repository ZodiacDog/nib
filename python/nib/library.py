# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Nib · contributor: Korg (AI assistant)
"""Stage 4 data: the shared conversational library (library/prompts.json)."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .text import Lexicon

SLOTS = ("concept", "reflected", "question", "thread", "hedge", "absolute", "tension", "cause")
MODE_NAMES = {"mirror": "Mirror", "feynman": "Feynman", "flesh_out": "Flesh-Out"}


@dataclass(frozen=True)
class Template:
    family: int
    index: int
    text: str
    slots: frozenset[str]
    id: str


@dataclass
class Family:
    id: int
    key: str
    label: str
    purpose: str
    templates: list[Template]


class LibraryError(ValueError):
    pass


def default_library_path() -> Path:
    env = (os.environ.get("NIB_LIBRARY") or os.environ.get("INKWELL_LIBRARY"))
    if env:
        return Path(env)
    here = Path(__file__).resolve().parent
    for cand in (here / "data" / "prompts.json", here.parent.parent / "library" / "prompts.json"):
        if cand.is_file():
            return cand
    raise LibraryError("library/prompts.json not found; set NIB_LIBRARY to its path")


class Library:
    def __init__(self, data: dict[str, Any]) -> None:
        if data.get("format") not in ("nib-library/1", "inkwell-library/1"):
            raise LibraryError("not a nib-library/1 file")
        self.version: str = str(data.get("version", ""))
        self.families: list[Family] = []
        for pos, fam in enumerate(data["families"]):
            if fam["id"] != pos:
                raise LibraryError(f"family ids must be 0..11 in order (got {fam['id']} at {pos})")
            temps = [Template(pos, i, t, frozenset(s for s in SLOTS if "{" + s + "}" in t),
                              f"{fam['key']}/{i:02d}") for i, t in enumerate(fam["templates"])]
            if not temps:
                raise LibraryError(f"family {fam['key']} has no templates")
            self.families.append(Family(pos, fam["key"], fam["label"], fam["purpose"], temps))
        if len(self.families) != 12:
            raise LibraryError("the library must have exactly 12 move families")
        self.openers: dict[str, list[str]] = {m: list(data["openers"][m]) for m in MODE_NAMES}
        lex = data["lexicon"]
        self.lexicon = Lexicon(
            stopwords=frozenset(lex["stopwords"]), hedges=list(lex["hedges"]),
            absolutes=list(lex["absolutes"]), contrasts=list(lex["contrasts"]),
            causes=list(lex["causes"]), fillers=frozenset(lex["fillers"]),
            reflections=dict(lex["reflections"]))

    @classmethod
    def load(cls, path: str | Path | None = None) -> Library:
        p = Path(path) if path else default_library_path()
        with open(p, encoding="utf-8") as handle:
            return cls(json.load(handle))

    def template_count(self) -> int:
        return sum(len(f.templates) for f in self.families)
