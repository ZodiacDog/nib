// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
// Inkwell · contributor: Korg (AI assistant)
//! The deterministic engine (docs/SPEC.md sections 2-6).

use crate::json::Json;
use crate::library::{Library, Template};
use crate::policy as p;
use crate::text::{analyze, Analysis};
use crate::window::{check_window, ContextView, DEFAULT_WINDOW};
use std::collections::{HashMap, HashSet};

pub const SIGNAL_KEYS: [&str; 4] = [
    "pause_before_start_ms",
    "typing_wpm",
    "edit_ratio_pct",
    "burst_pause_count",
];

/// The four aggregate cadence numbers, in SIGNAL_KEYS order.
pub type Signals = [i64; 4];

pub fn clean_signals(raw: Option<&Json>) -> Option<Signals> {
    let raw = raw?;
    if !matches!(raw, Json::Obj(_)) {
        return None;
    }
    let mut out = [0i64; 4];
    for (i, k) in SIGNAL_KEYS.iter().enumerate() {
        let v = match raw.get(k) {
            Some(Json::Str(s)) => s.trim().parse::<i64>().unwrap_or(0),
            Some(v) => v.as_i64().unwrap_or(0),
            None => 0,
        };
        out[i] = v.clamp(0, 10_000_000);
    }
    Some(out)
}

pub fn signals_json(s: &Signals) -> Json {
    Json::Obj(
        SIGNAL_KEYS
            .iter()
            .zip(s.iter())
            .map(|(k, v)| (k.to_string(), Json::Int(*v)))
            .collect(),
    )
}

pub fn polish(value: &str) -> String {
    value
        .split(' ')
        .map(|w| {
            if w == "i" || w.starts_with("i'") {
                format!("I{}", &w[1..])
            } else {
                w.to_string()
            }
        })
        .collect::<Vec<_>>()
        .join(" ")
}

pub fn capitalize_first(reply: &str) -> String {
    let skip = usize::from(reply.starts_with('"'));
    let mut chars: Vec<char> = reply.chars().collect();
    if let Some(c) = chars.get_mut(skip) {
        if c.is_ascii_lowercase() {
            *c = c.to_ascii_uppercase();
        }
    }
    chars.into_iter().collect()
}

#[derive(Debug, Clone)]
pub struct Turn {
    pub index: usize,
    pub mode: String,
    pub text: String,
    pub signals: Option<Signals>,
    pub analysis: Analysis,
    pub new_concepts: Vec<String>,
    pub revisits: Vec<String>,
    pub concept: String,
    pub thread: String,
    pub length_pct: i64,
    pub median_prev: i64,
    pub cadence: i64,
    pub wrap: i64,
    pub family: usize,
    pub template: Template,
    pub reply: String,
    pub cad_in: [i64; 8],
    pub guard_in: [i64; 5],
    pub pol_in: [i64; 13],
    pub pick: [i64; 2],
    pub pick_index: i64,
}

#[derive(Debug, Clone)]
pub struct Session {
    pub lib: Library,
    pub seed: u32,
    pub start_mode: String,
    pub mode: String,
    /// whole session: concept -> [turns mentioned, first turn, last turn]
    pub graph: HashMap<String, [i64; 3]>,
    pub start_window: String,
    pub window: String,
    pub view: ContextView,
    pub bridged: HashSet<String>,
    pub used: Vec<HashSet<usize>>,
    pub last_family: i64,
    pub last_wrap: i64,
    pub word_counts: Vec<i64>,
    pub turns: Vec<Turn>,
    pub events: Vec<Json>,
    pub opener: String,
}

impl Session {
    pub fn new(lib: Library, seed: u32, mode: &str) -> Result<Session, String> {
        Session::with_window(lib, seed, mode, DEFAULT_WINDOW)
    }

    pub fn with_window(
        lib: Library,
        seed: u32,
        mode: &str,
        window: &str,
    ) -> Result<Session, String> {
        check_window(window)?;
        if !p::MODES.contains(&mode) {
            return Err(format!(
                "unknown mode '{mode}'; choose mirror, feynman or flesh_out"
            ));
        }
        let mut s = Session {
            lib,
            seed,
            start_mode: mode.to_string(),
            mode: mode.to_string(),
            graph: HashMap::new(),
            start_window: window.to_string(),
            window: window.to_string(),
            view: ContextView::new(window)?,
            bridged: HashSet::new(),
            used: vec![HashSet::new(); 12],
            last_family: p::NO_FAMILY,
            last_wrap: -1,
            word_counts: Vec::new(),
            turns: Vec::new(),
            events: Vec::new(),
            opener: String::new(),
        };
        s.opener = s.opener_for(mode);
        Ok(s)
    }

    pub fn opener_for(&self, mode: &str) -> String {
        let options = &self.lib.openers[mode];
        let h = p::fnv1a32(&format!(
            "{}:opener:{}:{}",
            self.seed,
            mode,
            self.turns.len()
        ));
        options[(h as usize) % options.len()].clone()
    }

    pub fn set_mode(&mut self, mode: &str) -> Result<String, String> {
        if !p::MODES.contains(&mode) {
            return Err(format!(
                "unknown mode '{mode}'; choose mirror, feynman or flesh_out"
            ));
        }
        if mode != self.mode {
            self.mode = mode.to_string();
            self.events.push(Json::obj(vec![
                ("type", Json::s("mode")),
                ("mode", Json::s(mode)),
            ]));
        }
        Ok(self.opener_for(mode))
    }

    /// Change how far back the engine looks. The view is rebuilt once from the turns; nothing is deleted.
    pub fn set_window(&mut self, window: &str) -> Result<(), String> {
        check_window(window)?;
        if window == self.window {
            return Ok(());
        }
        self.window = window.to_string();
        self.view = ContextView::new(window)?;
        for t in &self.turns {
            self.view
                .add(&t.analysis.concepts, t.analysis.word_count as i64);
        }
        self.events.push(Json::obj(vec![
            ("type", Json::s("window")),
            ("window", Json::s(window)),
        ]));
        Ok(())
    }

    /// Concepts in view as (concept, count, first, last), strongest first.
    pub fn ranked(&self) -> Vec<(String, i64, i64, i64)> {
        let mut rows: Vec<(i64, i64, String, i64, i64)> = self
            .view
            .pool(&self.graph)
            .into_iter()
            .map(|c| {
                let (n, score, first, last) = self.view.stats(&self.graph, &c);
                (-score, first, c, n, last)
            })
            .collect();
        rows.sort();
        rows.into_iter()
            .map(|(_, first, c, n, last)| (c, n, first, last))
            .collect()
    }

    fn dropped_thread(&self, current: &[String], t: i64) -> String {
        let mut best: Option<(i64, i64, String)> = None;
        for c in self.view.pool(&self.graph) {
            let (count, score, first, last) = self.view.stats(&self.graph, &c);
            let ok = p::thread_gate(
                p::cap(count, p::CAP),
                p::cap(t - last, p::CAP),
                i64::from(self.view.in_view(&c)),
                i64::from(self.bridged.contains(&c)),
                i64::from(current.contains(&c)),
            );
            if ok == 1 {
                let key = (-score, first, c);
                if best.as_ref().map_or(true, |b| key < *b) {
                    best = Some(key);
                }
            }
        }
        best.map(|b| b.2).unwrap_or_default()
    }

    pub fn turn(&mut self, text: &str, signals: Option<Signals>) -> &Turn {
        let t = self.turns.len() as i64;
        let a = analyze(text, &self.lib.lexicon);
        let mut prev = self.word_counts.clone();
        prev.sort_unstable();
        let median = if prev.is_empty() {
            0
        } else {
            prev[(prev.len() - 1) / 2]
        };
        let wc = a.word_count as i64;
        let length_pct = if median > 0 {
            p::cap(wc * 100 / median, p::CAP)
        } else {
            100
        };
        let mut new = Vec::new();
        let mut revisit = Vec::new();
        for c in &a.concepts {
            match self.graph.get_mut(c) {
                None => {
                    self.graph.insert(c.clone(), [1, t, t]);
                    new.push(c.clone());
                }
                Some(g) => {
                    g[0] += 1;
                    g[2] = t;
                    revisit.push(c.clone());
                    if self.view.open {
                        // Open: a bridged thread may come back once recent text touches it again
                        self.bridged.remove(c);
                    }
                }
            }
        }
        self.view.add(&a.concepts, wc);
        let mut concept = String::new();
        let mut best = -1;
        for c in &a.concepts {
            let score = self.view.stats(&self.graph, c).1;
            if score > best {
                best = score;
                concept = c.clone();
            }
        }
        let thread = self.dropped_thread(&a.concepts, t);

        let cad_in = match signals {
            None => [
                0,
                0,
                0,
                0,
                0,
                length_pct,
                p::cap(wc, p::CAP),
                p::cap(median, p::CAP),
            ],
            Some(s) => [
                1,
                p::cap(s[0] / 1000, p::CAP),
                p::cap(s[1], p::CAP),
                p::cap(s[2], 100),
                p::cap(s[3], p::CAP),
                length_pct,
                p::cap(wc, p::CAP),
                p::cap(median, p::CAP),
            ],
        };
        let cadence = p::classify_cadence(
            cad_in[0], cad_in[1], cad_in[2], cad_in[3], cad_in[4], cad_in[5], cad_in[6], cad_in[7],
        );
        let since_wrap = if self.last_wrap >= 0 {
            p::cap(t - self.last_wrap, p::CAP)
        } else {
            p::CAP
        };
        let guard_in = [
            p::cap(t, p::CAP),
            p::cap(median, p::CAP),
            length_pct,
            since_wrap,
            i64::from(cadence == p::FATIGUE),
        ];
        let wrap = p::fatigue_guard(
            guard_in[0],
            guard_in[1],
            guard_in[2],
            guard_in[3],
            guard_in[4],
        );
        let b = |x: bool| i64::from(x);
        let mode_id = p::MODES.iter().position(|m| *m == self.mode).unwrap_or(0) as i64;
        let v = [
            mode_id,
            cadence,
            p::word_bucket(wc),
            b(!a.hedge.is_empty()),
            b(!a.absolute.is_empty()),
            b(!a.tension.is_empty()),
            b(!a.cause.is_empty()),
            b(!thread.is_empty()),
            b(a.question),
            b(!a.reflected.is_empty() || !a.question_text.is_empty()),
            b(!concept.is_empty()),
            wrap,
        ];
        let family = p::move_policy(&v, self.last_family);
        let mut pol_in = [0i64; 13];
        pol_in[..12].copy_from_slice(&v);
        pol_in[12] = self.last_family;

        let slot_val = |name: &str| -> &str {
            match name {
                "concept" => &concept,
                "reflected" => &a.reflected,
                "question" => &a.question_text,
                "thread" => &thread,
                "hedge" => &a.hedge,
                "absolute" => &a.absolute,
                "tension" => &a.tension,
                _ => &a.cause,
            }
        };
        let fam = family as usize;
        let mut eligible: Vec<&Template> = self.lib.families[fam]
            .templates
            .iter()
            .filter(|tp| tp.slots.iter().all(|s| !slot_val(s).is_empty()))
            .collect();
        if family == p::REFLECT_PHRASE {
            let asked = !a.question_text.is_empty();
            eligible.retain(|tp| tp.slots.contains(&"question") == asked);
        }
        assert!(
            !eligible.is_empty(),
            "no template in {} fits this turn",
            self.lib.families[fam].key
        );
        let mut fresh: Vec<&Template> = eligible
            .iter()
            .copied()
            .filter(|tp| !self.used[fam].contains(&tp.index))
            .collect();
        if fresh.is_empty() {
            for tp in &eligible {
                self.used[fam].remove(&tp.index);
            }
            fresh = eligible;
        }
        let r = i64::from(p::fnv1a32(&format!("{}:{}:{}", self.seed, t, family)) & 0xFF);
        let idx = p::pick_index(r, fresh.len() as i64);
        let tp = fresh[idx as usize].clone();
        let mut reply = tp.text.clone();
        for s in &tp.slots {
            reply = reply.replace(&format!("{{{s}}}"), &polish(slot_val(s)));
        }
        let reply = capitalize_first(&reply);
        let pick = [r, fresh.len() as i64];

        self.used[fam].insert(tp.index);
        self.last_family = family;
        if family == p::OFFER_WRAP_UP {
            self.last_wrap = t;
        }
        if family == p::BRIDGE_THREAD {
            self.bridged.insert(thread.clone());
        }
        self.word_counts.push(wc);
        let mut ev = vec![
            ("type", Json::s("turn")),
            ("mode", Json::s(&self.mode)),
            ("text", Json::s(text)),
        ];
        if let Some(s) = &signals {
            ev.push(("signals", signals_json(s)));
        }
        ev.push(("reply", Json::s(&reply)));
        ev.push(("family", Json::s(&self.lib.families[fam].key)));
        ev.push(("template", Json::s(&tp.id)));
        ev.push(("cadence", Json::s(p::CADENCE_NAMES[cadence as usize])));
        self.events.push(Json::obj(ev));
        self.turns.push(Turn {
            index: t as usize,
            mode: self.mode.clone(),
            text: text.to_string(),
            signals,
            new_concepts: new,
            revisits: revisit,
            concept,
            thread,
            length_pct,
            median_prev: median,
            cadence,
            wrap,
            family: fam,
            template: tp,
            reply,
            cad_in,
            guard_in,
            pol_in,
            pick,
            pick_index: idx,
            analysis: a,
        });
        self.turns.last().expect("turn just pushed")
    }

    /// Rebuild a session from its saved events (resume keeps concept and thread memory).
    pub fn replay(
        lib: Library,
        seed: u32,
        start_mode: &str,
        events: &[Json],
    ) -> Result<Session, String> {
        Session::replay_with_window(lib, seed, start_mode, DEFAULT_WINDOW, events)
    }

    pub fn replay_with_window(
        lib: Library,
        seed: u32,
        start_mode: &str,
        start_window: &str,
        events: &[Json],
    ) -> Result<Session, String> {
        let mut s = Session::with_window(lib, seed, start_mode, start_window)?;
        for e in events {
            match e.get("type").and_then(Json::as_str) {
                Some("window") => {
                    s.set_window(e.get("window").and_then(Json::as_str).unwrap_or(""))?;
                }
                Some("mode") => {
                    s.set_mode(e.get("mode").and_then(Json::as_str).unwrap_or(""))?;
                }
                Some("turn") => {
                    if let Some(m) = e.get("mode").and_then(Json::as_str) {
                        if m != s.mode {
                            s.set_mode(m)?;
                        }
                    }
                    let text = e
                        .get("text")
                        .and_then(Json::as_str)
                        .unwrap_or("")
                        .to_string();
                    s.turn(&text, clean_signals(e.get("signals")));
                }
                _ => {}
            }
        }
        Ok(s)
    }
}
