# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Inkwell · contributor: Korg (AI assistant)
from __future__ import annotations

from inkwell.library import Library
from inkwell.text import analyze, clauses, is_word_char, lower_ascii, scan, tokenize


def test_tokenize_ascii_rules() -> None:
    assert tokenize("Hello, WORLD! It’s 2026.") == ["hello", "world", "it's", "2026"]
    assert tokenize("'quoted' -- dashes—here") == ["quoted", "dashes", "here"]
    assert tokenize("café ÉCOLE") == ["café", "École"]  # only A-Z is lowercased
    assert tokenize("emoji \U0001F605 gone") == ["emoji", "gone"]
    assert tokenize("") == []


def test_word_chars() -> None:
    assert is_word_char("a") and is_word_char("'") and is_word_char("é")
    assert not is_word_char("×") and not is_word_char("—") and not is_word_char("、")
    assert lower_ascii("ABCÉ") == "abcÉ"


def test_clauses_and_questions() -> None:
    cl = clauses("First thing. Is it? last one\nnew line;")
    assert [c.text for c in cl] == ["First thing", "Is it", "last one", "new line"]
    assert [c.question for c in cl] == [False, True, False, False]


def test_scan_prefers_listed_order_and_does_not_overlap() -> None:
    toks = tokenize("I think maybe I think")
    hits = scan(toks, [["i", "think"], ["maybe"], ["think"]])
    assert hits == [(0, 0), (2, 1), (3, 0)]


def test_analyze_markers(lib: Library) -> None:
    a = analyze("I think my work always wins, but winter gives me time because it is slow.", lib.lexicon)
    assert a.hedge == "i think" and a.hedge_count == 1
    assert a.absolute == "always" and a.absolute_count == 1
    assert a.tension == "winter gives you time because it is slow"
    assert a.cause == "it is slow"
    assert a.reflected.startswith("you think your work always wins")
    assert "winter" in a.concepts and "work" in a.concepts
    assert not a.question


def test_reflected_skips_fillers_and_questions(lib: Library) -> None:
    a = analyze("And so I am tired. Why am I tired?", lib.lexicon)
    assert a.reflected == "you are tired"
    assert a.question_text == "why are you tired"
    assert a.question


def test_concepts_filter(lib: Library) -> None:
    a = analyze("The farmer's 2026 tractor tractor and the farm", lib.lexicon)
    assert a.concepts == ["farmer", "tractor", "farm"]


def test_tail_needs_two_tokens(lib: Library) -> None:
    assert analyze("I tried but", lib.lexicon).tension == ""
    assert analyze("I tried but failed", lib.lexicon).tension == ""
    assert analyze("I tried but it failed", lib.lexicon).tension == "it failed"


def test_scan_skips_empty_phrase() -> None:
    toks = tokenize("I think maybe I think")
    assert scan(toks, [[], tokenize("maybe")]) == [(2, 1)]
