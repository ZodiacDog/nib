// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
// Inkwell · contributor: Korg (AI assistant)
//! Stage 1: the text and discourse analyzer (docs/SPEC.md section 1).

use std::collections::{HashMap, HashSet};

pub const MAX_REFLECT: usize = 12;
pub const MAX_TAIL: usize = 10;
const EXCLUDED: [(u32, u32); 7] = [
    (0xD7, 0xD7),
    (0xF7, 0xF7),
    (0x2000, 0x2BFF),
    (0x3000, 0x303F),
    (0xFE30, 0xFE4F),
    (0xFF00, 0xFF0F),
    (0x1F000, 0x1FAFF),
];

pub fn normalize(text: &str) -> String {
    text.replace(['\u{2019}', '\u{2018}'], "'")
}

pub fn lower_ascii(text: &str) -> String {
    text.chars()
        .map(|c| {
            if c.is_ascii_uppercase() {
                c.to_ascii_lowercase()
            } else {
                c
            }
        })
        .collect()
}

pub fn is_word_char(c: char) -> bool {
    if c.is_ascii_lowercase() || c.is_ascii_digit() || c == '\'' {
        return true;
    }
    let cp = c as u32;
    cp >= 0xC0 && !EXCLUDED.iter().any(|&(lo, hi)| lo <= cp && cp <= hi)
}

pub fn tokenize(text: &str) -> Vec<String> {
    let mut out = Vec::new();
    let mut cur = String::new();
    for c in lower_ascii(&normalize(text))
        .chars()
        .chain(std::iter::once(' '))
    {
        if is_word_char(c) {
            cur.push(c);
            continue;
        }
        if !cur.is_empty() {
            let tok = cur.trim_matches('\'');
            if !tok.is_empty() {
                out.push(tok.to_string());
            }
            cur.clear();
        }
    }
    out
}

#[derive(Debug, Clone)]
pub struct Clause {
    pub text: String,
    pub question: bool,
    pub tokens: Vec<String>,
}

pub fn clauses(text: &str) -> Vec<Clause> {
    let mut out = Vec::new();
    let mut cur = String::new();
    for c in normalize(text).chars().chain(std::iter::once('\n')) {
        if matches!(c, '.' | '!' | '?' | ';' | '\n') {
            let raw = cur.trim_matches(&[' ', '\t', '\r', '\n'][..]).to_string();
            cur.clear();
            if !raw.is_empty() {
                let tokens = tokenize(&raw);
                out.push(Clause {
                    text: raw,
                    question: c == '?',
                    tokens,
                });
            }
        } else {
            cur.push(c);
        }
    }
    out
}

/// Non-overlapping marker hits, left to right: (start, marker index). The first listed marker wins.
pub fn scan(tokens: &[String], markers: &[Vec<String>]) -> Vec<(usize, usize)> {
    let mut hits = Vec::new();
    let mut i = 0;
    while i < tokens.len() {
        let found = markers.iter().position(|p| {
            !p.is_empty() && tokens.len() >= i + p.len() && tokens[i..i + p.len()] == p[..]
        });
        match found {
            Some(m) => {
                hits.push((i, m));
                i += markers[m].len();
            }
            None => i += 1,
        }
    }
    hits
}

#[derive(Debug, Clone)]
pub struct Lexicon {
    pub stopwords: HashSet<String>,
    pub hedges: Vec<String>,
    pub absolutes: Vec<String>,
    pub contrasts: Vec<String>,
    pub causes: Vec<String>,
    pub fillers: HashSet<String>,
    pub reflections: HashMap<String, String>,
    pub hedge_toks: Vec<Vec<String>>,
    pub absolute_toks: Vec<Vec<String>>,
    pub contrast_toks: Vec<Vec<String>>,
    pub cause_toks: Vec<Vec<String>>,
}

impl Lexicon {
    pub fn new(
        stopwords: Vec<String>,
        hedges: Vec<String>,
        absolutes: Vec<String>,
        contrasts: Vec<String>,
        causes: Vec<String>,
        fillers: Vec<String>,
        reflections: HashMap<String, String>,
    ) -> Lexicon {
        let toks = |v: &[String]| v.iter().map(|p| tokenize(p)).collect::<Vec<_>>();
        Lexicon {
            hedge_toks: toks(&hedges),
            absolute_toks: toks(&absolutes),
            contrast_toks: toks(&contrasts),
            cause_toks: toks(&causes),
            stopwords: stopwords.into_iter().collect(),
            hedges,
            absolutes,
            contrasts,
            causes,
            fillers: fillers.into_iter().collect(),
            reflections,
        }
    }
}

pub fn reflect_tokens(tokens: &[String], lex: &Lexicon) -> Vec<String> {
    let mapped: Vec<String> = tokens
        .iter()
        .map(|t| lex.reflections.get(t).cloned().unwrap_or_else(|| t.clone()))
        .collect();
    let skip = mapped
        .iter()
        .take_while(|t| lex.fillers.contains(*t))
        .count();
    mapped[skip..].to_vec()
}

pub fn reflect(tokens: &[String], lex: &Lexicon, limit: usize) -> String {
    let r = reflect_tokens(tokens, lex);
    r[..r.len().min(limit)].join(" ")
}

pub fn concepts_of(tokens: &[String], lex: &Lexicon) -> Vec<String> {
    let mut out: Vec<String> = Vec::new();
    for tok in tokens {
        if lex.stopwords.contains(tok) {
            continue;
        }
        let t = tok.strip_suffix("'s").unwrap_or(tok);
        if t.chars().count() < 3
            || lex.stopwords.contains(t)
            || t.chars().all(|c| c.is_ascii_digit())
        {
            continue;
        }
        if !out.iter().any(|o| o == t) {
            out.push(t.to_string());
        }
    }
    out
}

fn tail(cls: &[Clause], markers: &[Vec<String>], lex: &Lexicon) -> String {
    for clause in cls {
        for (start, m) in scan(&clause.tokens, markers) {
            let rest = &clause.tokens[start + markers[m].len()..];
            if rest.len() >= 2 {
                return reflect(rest, lex, MAX_TAIL);
            }
        }
    }
    String::new()
}

#[derive(Debug, Clone)]
pub struct Analysis {
    pub tokens: Vec<String>,
    pub clauses: Vec<Clause>,
    pub word_count: usize,
    pub hedge: String,
    pub hedge_count: usize,
    pub absolute: String,
    pub absolute_count: usize,
    pub tension: String,
    pub cause: String,
    pub question: bool,
    pub reflected: String,
    pub question_text: String,
    pub concepts: Vec<String>,
}

pub fn analyze(text: &str, lex: &Lexicon) -> Analysis {
    let cls = clauses(text);
    let tokens: Vec<String> = cls.iter().flat_map(|c| c.tokens.iter().cloned()).collect();
    let hedges = scan(&tokens, &lex.hedge_toks);
    let absolutes = scan(&tokens, &lex.absolute_toks);
    let mut reflected = String::new();
    let mut question_text = String::new();
    for clause in cls.iter().rev() {
        if reflect_tokens(&clause.tokens, lex).len() < 3 {
            continue;
        }
        if clause.question && question_text.is_empty() {
            question_text = reflect(&clause.tokens, lex, MAX_REFLECT);
        }
        if !clause.question && reflected.is_empty() {
            reflected = reflect(&clause.tokens, lex, MAX_REFLECT);
        }
    }
    Analysis {
        word_count: tokens.len(),
        hedge: hedges
            .first()
            .map(|h| lex.hedges[h.1].clone())
            .unwrap_or_default(),
        hedge_count: hedges.len(),
        absolute: absolutes
            .first()
            .map(|h| lex.absolutes[h.1].clone())
            .unwrap_or_default(),
        absolute_count: absolutes.len(),
        tension: tail(&cls, &lex.contrast_toks, lex),
        cause: tail(&cls, &lex.cause_toks, lex),
        question: cls.iter().any(|c| c.question),
        reflected,
        question_text,
        concepts: concepts_of(&tokens, lex),
        tokens,
        clauses: cls,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn tokenizer_rules() {
        assert_eq!(
            tokenize("Hello, WORLD! It\u{2019}s 2026."),
            vec!["hello", "world", "it's", "2026"]
        );
        assert_eq!(
            tokenize("'quoted' -- dashes\u{2014}here"),
            vec!["quoted", "dashes", "here"]
        );
        assert_eq!(
            tokenize("caf\u{e9} \u{c9}COLE"),
            vec!["caf\u{e9}", "\u{c9}cole"]
        );
        assert_eq!(tokenize("emoji \u{1F605} gone"), vec!["emoji", "gone"]);
        assert!(tokenize("").is_empty());
        assert!(!is_word_char('\u{d7}') && is_word_char('\u{e9}'));
    }

    #[test]
    fn clause_split() {
        let cl = clauses("First thing. Is it? last one\nnew line;");
        let texts: Vec<&str> = cl.iter().map(|c| c.text.as_str()).collect();
        assert_eq!(texts, vec!["First thing", "Is it", "last one", "new line"]);
        assert!(cl[1].question && !cl[0].question);
    }

    #[test]
    fn scan_order() {
        let toks = tokenize("I think maybe I think");
        let m = vec![tokenize("i think"), tokenize("maybe"), tokenize("think")];
        assert_eq!(scan(&toks, &m), vec![(0, 0), (2, 1), (3, 0)]);
    }
}
