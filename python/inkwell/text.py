# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Inkwell · contributor: Korg (AI assistant)
"""Stage 1: the text and discourse analyzer.

Every rule here is written so the Rust, TypeScript and SCRAWL-host builds can follow it exactly:
ASCII-only lowercasing, a fixed list of word characters, and marker lists matched token by token.
See docs/SPEC.md.
"""

from __future__ import annotations

from dataclasses import dataclass, field

CLAUSE_END = ".!?;\n"
WS = " \t\r\n"
# Code points from U+00C0 up count as letters, except these punctuation and symbol blocks.
_EXCLUDED = ((0xD7, 0xD7), (0xF7, 0xF7), (0x2000, 0x2BFF), (0x3000, 0x303F),
             (0xFE30, 0xFE4F), (0xFF00, 0xFF0F), (0x1F000, 0x1FAFF))
MAX_REFLECT = 12
MAX_TAIL = 10


def normalize(text: str) -> str:
    """Curly apostrophes become straight ones."""
    return text.replace("\u2019", "'").replace("\u2018", "'")


def lower_ascii(text: str) -> str:
    return "".join(chr(ord(c) + 32) if "A" <= c <= "Z" else c for c in text)


def is_word_char(ch: str) -> bool:
    if "a" <= ch <= "z" or "0" <= ch <= "9" or ch == "'":
        return True
    cp = ord(ch)
    if cp < 0xC0:
        return False
    return not any(lo <= cp <= hi for lo, hi in _EXCLUDED)


def tokenize(text: str) -> list[str]:
    out: list[str] = []
    cur: list[str] = []
    for ch in lower_ascii(normalize(text)) + " ":
        if is_word_char(ch):
            cur.append(ch)
            continue
        if cur:
            tok = "".join(cur).strip("'")
            if tok:
                out.append(tok)
            cur = []
    return out


@dataclass
class Clause:
    text: str
    question: bool
    tokens: list[str]


def clauses(text: str) -> list[Clause]:
    out: list[Clause] = []
    cur: list[str] = []
    for ch in normalize(text) + "\n":
        if ch in CLAUSE_END:
            raw = "".join(cur).strip(WS)
            cur = []
            if raw:
                out.append(Clause(raw, ch == "?", tokenize(raw)))
        else:
            cur.append(ch)
    return out


def scan(tokens: list[str], markers: list[list[str]]) -> list[tuple[int, int]]:
    """Non-overlapping marker hits, left to right: (start, marker index). First listed marker wins."""
    hits: list[tuple[int, int]] = []
    i = 0
    while i < len(tokens):
        for m, phrase in enumerate(markers):
            if phrase and tokens[i:i + len(phrase)] == phrase:
                hits.append((i, m))
                i += len(phrase)
                break
        else:
            i += 1
    return hits


@dataclass
class Lexicon:
    stopwords: frozenset[str]
    hedges: list[str]
    absolutes: list[str]
    contrasts: list[str]
    causes: list[str]
    fillers: frozenset[str]
    reflections: dict[str, str]
    hedge_toks: list[list[str]] = field(default_factory=list)
    absolute_toks: list[list[str]] = field(default_factory=list)
    contrast_toks: list[list[str]] = field(default_factory=list)
    cause_toks: list[list[str]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.hedge_toks = [tokenize(p) for p in self.hedges]
        self.absolute_toks = [tokenize(p) for p in self.absolutes]
        self.contrast_toks = [tokenize(p) for p in self.contrasts]
        self.cause_toks = [tokenize(p) for p in self.causes]


def reflect_tokens(tokens: list[str], lex: Lexicon) -> list[str]:
    mapped = [lex.reflections.get(t, t) for t in tokens]
    i = 0
    while i < len(mapped) and mapped[i] in lex.fillers:
        i += 1
    return mapped[i:]


def reflect(tokens: list[str], lex: Lexicon, limit: int) -> str:
    return " ".join(reflect_tokens(tokens, lex)[:limit])


def concepts_of(tokens: list[str], lex: Lexicon) -> list[str]:
    out: list[str] = []
    for tok in tokens:
        if tok in lex.stopwords:
            continue
        if tok.endswith("'s"):
            tok = tok[:-2]
        if len(tok) < 3 or tok in lex.stopwords or all("0" <= c <= "9" for c in tok):
            continue
        if tok not in out:
            out.append(tok)
    return out


def _tail(cls: list[Clause], markers: list[list[str]], lex: Lexicon) -> str:
    for clause in cls:
        for start, m in scan(clause.tokens, markers):
            rest = clause.tokens[start + len(markers[m]):]
            if len(rest) >= 2:
                return reflect(rest, lex, MAX_TAIL)
    return ""


@dataclass
class Analysis:
    tokens: list[str]
    clauses: list[Clause]
    word_count: int
    hedge: str
    hedge_count: int
    absolute: str
    absolute_count: int
    tension: str
    cause: str
    question: bool
    reflected: str
    question_text: str
    concepts: list[str]


def analyze(text: str, lex: Lexicon) -> Analysis:
    cls = clauses(text)
    tokens = [t for c in cls for t in c.tokens]
    hedges = scan(tokens, lex.hedge_toks)
    absolutes = scan(tokens, lex.absolute_toks)
    reflected = ""
    question_text = ""
    for clause in reversed(cls):
        if len(reflect_tokens(clause.tokens, lex)) < 3:
            continue
        if clause.question and not question_text:
            question_text = reflect(clause.tokens, lex, MAX_REFLECT)
        if not clause.question and not reflected:
            reflected = reflect(clause.tokens, lex, MAX_REFLECT)
    return Analysis(
        tokens=tokens,
        clauses=cls,
        word_count=len(tokens),
        hedge=lex.hedges[hedges[0][1]] if hedges else "",
        hedge_count=len(hedges),
        absolute=lex.absolutes[absolutes[0][1]] if absolutes else "",
        absolute_count=len(absolutes),
        tension=_tail(cls, lex.contrast_toks, lex),
        cause=_tail(cls, lex.cause_toks, lex),
        question=any(c.question for c in cls),
        reflected=reflected,
        question_text=question_text,
        concepts=concepts_of(tokens, lex),
    )
