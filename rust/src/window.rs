// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
// Inkwell · contributor: Korg (AI assistant)
//! The adjustable context window (docs/SPEC.md section 2a): what the engine looks at.
//! 300 or 1,000 words, or Open (the whole current session, with the last 1,000 words weighted double).
//! Incremental: each turn is added once and evicted once. The saved journal is never touched.

use std::collections::{HashMap, VecDeque};

pub const WINDOWS: [&str; 3] = ["300", "1000", "open"];
pub const DEFAULT_WINDOW: &str = "1000";
/// Open mode: how far back counts as "recent" for weighting and resurfacing threads.
pub const RECENT_WORDS: i64 = 1000;

pub fn check_window(window: &str) -> Result<(), String> {
    if WINDOWS.contains(&window) {
        Ok(())
    } else {
        Err(format!(
            "unknown context window '{window}'; choose 300, 1000 or open"
        ))
    }
}

pub fn window_label(window: &str) -> String {
    match window {
        "open" => "this whole session".to_string(),
        "1000" => "1,000 words".to_string(),
        w => format!("{w} words"),
    }
}

#[derive(Debug, Clone)]
pub struct ContextView {
    pub window: String,
    pub open: bool,
    pub span: i64,
    /// first turn in view
    pub lo: usize,
    /// words in turns lo..last
    pub words: i64,
    pub turn_words: Vec<i64>,
    pub turn_concepts: Vec<Vec<String>>,
    /// concept -> turns in view that mention it, oldest first
    pub recent: HashMap<String, VecDeque<i64>>,
}

impl ContextView {
    pub fn new(window: &str) -> Result<ContextView, String> {
        check_window(window)?;
        let open = window == "open";
        Ok(ContextView {
            window: window.to_string(),
            open,
            span: if open {
                RECENT_WORDS
            } else {
                window.parse().map_err(|_| "bad window".to_string())?
            },
            lo: 0,
            words: 0,
            turn_words: Vec::new(),
            turn_concepts: Vec::new(),
            recent: HashMap::new(),
        })
    }

    pub fn add(&mut self, concepts: &[String], words: i64) {
        let t = self.turn_words.len();
        self.turn_words.push(words);
        self.turn_concepts.push(concepts.to_vec());
        for c in concepts {
            self.recent
                .entry(c.clone())
                .or_default()
                .push_back(t as i64);
        }
        self.words += words;
        while self.lo < t && self.words - self.turn_words[self.lo] >= self.span {
            for c in &self.turn_concepts[self.lo] {
                let empty = match self.recent.get_mut(c) {
                    Some(q) => {
                        q.pop_front();
                        q.is_empty()
                    }
                    None => false,
                };
                if empty {
                    self.recent.remove(c);
                }
            }
            self.words -= self.turn_words[self.lo];
            self.lo += 1;
        }
    }

    pub fn pool(&self, graph: &HashMap<String, [i64; 3]>) -> Vec<String> {
        if self.open {
            graph.keys().cloned().collect()
        } else {
            self.recent.keys().cloned().collect()
        }
    }

    /// (count, score, first turn, last turn) as the engine sees them.
    pub fn stats(&self, graph: &HashMap<String, [i64; 3]>, c: &str) -> (i64, i64, i64, i64) {
        let q = self.recent.get(c);
        if self.open {
            let g = graph[c];
            (g[0], g[0] + q.map_or(0, |q| q.len() as i64), g[1], g[2])
        } else {
            let q = q.expect("concept in view");
            let n = q.len() as i64;
            (n, n, q[0], q[q.len() - 1])
        }
    }

    pub fn in_view(&self, c: &str) -> bool {
        self.recent.contains_key(c)
    }

    pub fn map_start(&self) -> usize {
        if self.open {
            0
        } else {
            self.lo
        }
    }
}
