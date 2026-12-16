// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
// Inkwell · contributor: Korg (AI assistant)
//! Stage 5: Reflection Map, analytics and exports (docs/SPEC.md section 7).

use crate::engine::Session;
use crate::json::Json;
use crate::library::mode_name;
use crate::policy as p;
use crate::text::{clauses, scan};

const MAX_CLAIM: usize = 200;

fn clip(text: &str) -> String {
    if text.chars().count() <= MAX_CLAIM {
        text.to_string()
    } else {
        text.chars().take(MAX_CLAIM - 3).collect::<String>() + "..."
    }
}

/// Threads in view that were raised in 2+ entries and not touched in the last two: (concept, count, first, last).
pub fn unresolved(s: &Session) -> Vec<(String, i64, i64, i64)> {
    let last = s.turns.len() as i64 - 1;
    s.ranked()
        .into_iter()
        .filter(|r| r.1 >= 2 && r.3 <= last - 2)
        .collect()
}

pub struct MapView {
    pub top: Vec<(String, i64)>,
    pub open: Vec<(String, i64, i64)>,
    pub hedged: Vec<String>,
    pub absolute: Vec<String>,
    pub questions: Vec<String>,
}

pub fn map_view(s: &Session) -> MapView {
    let lex = &s.lib.lexicon;
    let (mut hedged, mut absolute, mut questions) = (Vec::new(), Vec::new(), Vec::new());
    for t in &s.turns[s.view.map_start()..] {
        for cl in clauses(&t.text) {
            let text = clip(&cl.text);
            if !scan(&cl.tokens, &lex.hedge_toks).is_empty()
                && !hedged.contains(&text)
                && hedged.len() < 6
            {
                hedged.push(text.clone());
            }
            if !scan(&cl.tokens, &lex.absolute_toks).is_empty()
                && !absolute.contains(&text)
                && absolute.len() < 6
            {
                absolute.push(text.clone());
            }
            if cl.question && !questions.contains(&text) && questions.len() < 6 {
                questions.push(text);
            }
        }
    }
    MapView {
        top: s.ranked().into_iter().take(8).map(|r| (r.0, r.1)).collect(),
        open: unresolved(s)
            .into_iter()
            .take(5)
            .map(|r| (r.0, r.1, r.3))
            .collect(),
        hedged,
        absolute,
        questions,
    }
}

pub fn reflection_map(s: &Session) -> Json {
    let m = map_view(s);
    let strs = |v: &[String]| Json::Arr(v.iter().map(|x| Json::s(x)).collect());
    Json::obj(vec![
        ("turns", Json::Int(s.turns.len() as i64)),
        ("window", Json::s(&s.window)),
        (
            "top_concepts",
            Json::Arr(
                m.top
                    .iter()
                    .map(|(c, n)| {
                        Json::obj(vec![("concept", Json::s(c)), ("turns", Json::Int(*n))])
                    })
                    .collect(),
            ),
        ),
        (
            "unresolved_threads",
            Json::Arr(
                m.open
                    .iter()
                    .map(|(c, n, l)| {
                        Json::obj(vec![
                            ("concept", Json::s(c)),
                            ("turns", Json::Int(*n)),
                            ("last_turn", Json::Int(*l)),
                        ])
                    })
                    .collect(),
            ),
        ),
        ("hedged_claims", strs(&m.hedged)),
        ("absolute_claims", strs(&m.absolute)),
        ("questions_you_asked", strs(&m.questions)),
    ])
}

fn div(a: i64, b: i64) -> i64 {
    if b == 0 {
        0
    } else {
        a / b
    }
}

pub struct FamilyStats {
    pub key: String,
    pub uses: i64,
    pub followed: i64,
    pub sum_words: i64,
    pub sum_new: i64,
    pub stalls: i64,
    pub flows: i64,
}

pub fn family_stats(s: &Session) -> Vec<FamilyStats> {
    let mut out = Vec::new();
    for fam in &s.lib.families {
        let uses: Vec<usize> = s
            .turns
            .iter()
            .enumerate()
            .filter(|(_, t)| t.family == fam.id)
            .map(|(i, _)| i)
            .collect();
        if uses.is_empty() {
            continue;
        }
        let nxt: Vec<_> = uses.iter().filter_map(|i| s.turns.get(i + 1)).collect();
        out.push(FamilyStats {
            key: fam.key.clone(),
            uses: uses.len() as i64,
            followed: nxt.len() as i64,
            sum_words: nxt.iter().map(|t| t.analysis.word_count as i64).sum(),
            sum_new: nxt.iter().map(|t| t.new_concepts.len() as i64).sum(),
            stalls: nxt.iter().filter(|t| t.analysis.word_count <= 3).count() as i64,
            flows: nxt.iter().filter(|t| t.cadence == p::FLOW).count() as i64,
        });
    }
    out
}

pub fn family_json(f: &FamilyStats, totals: bool) -> Json {
    let n = f.followed;
    let mut v = vec![
        ("family", Json::s(&f.key)),
        ("uses", Json::Int(f.uses)),
        ("followed", Json::Int(n)),
        ("avg_next_words", Json::Int(div(f.sum_words, n))),
        ("avg_next_new_concepts", Json::Int(div(f.sum_new, n))),
        ("stall_rate_pct", Json::Int(div(f.stalls * 100, n))),
        ("flow_rate_pct", Json::Int(div(f.flows * 100, n))),
    ];
    if totals {
        v.push(("sum_next_words", Json::Int(f.sum_words)));
        v.push(("sum_next_new_concepts", Json::Int(f.sum_new)));
        v.push(("stalls", Json::Int(f.stalls)));
        v.push(("flows", Json::Int(f.flows)));
    }
    Json::obj(v)
}

pub fn analytics(s: &Session) -> Json {
    let rows: Vec<[i64; 5]> = s
        .turns
        .iter()
        .map(|t| {
            [
                t.analysis.word_count as i64,
                t.new_concepts.len() as i64,
                t.revisits.len() as i64,
                t.analysis.hedge_count as i64,
                t.analysis.absolute_count as i64,
            ]
        })
        .collect();
    let sum = |part: &[[i64; 5]], k: usize| part.iter().map(|r| r[k]).sum::<i64>();
    let words = sum(&rows, 0);
    let (new, rev) = (sum(&rows, 1), sum(&rows, 2));
    let half = rows.len() / 2;
    let (first, second) = rows.split_at(half);
    let rate = |part: &[[i64; 5]], k: usize| div(sum(part, k) * 100, sum(part, 0));
    let mut counts = [0i64; 5];
    for t in &s.turns {
        counts[t.cadence as usize] += 1;
    }
    let turn_rows = s
        .turns
        .iter()
        .zip(rows.iter())
        .map(|(t, r)| {
            Json::obj(vec![
                ("index", Json::Int(t.index as i64)),
                ("words", Json::Int(r[0])),
                ("new_concepts", Json::Int(r[1])),
                ("revisits", Json::Int(r[2])),
                ("hedges", Json::Int(r[3])),
                ("absolutes", Json::Int(r[4])),
                ("cadence", Json::s(p::CADENCE_NAMES[t.cadence as usize])),
                ("family", Json::s(&s.lib.families[t.family].key)),
            ])
        })
        .collect();
    Json::obj(vec![
        (
            "summary",
            Json::obj(vec![
                ("turns", Json::Int(rows.len() as i64)),
                ("words", Json::Int(words)),
                ("avg_words", Json::Int(div(words, rows.len() as i64))),
                ("unique_concepts", Json::Int(s.graph.len() as i64)),
                ("revisit_rate_pct", Json::Int(div(rev * 100, new + rev))),
                ("hedges", Json::Int(sum(&rows, 3))),
                ("absolutes", Json::Int(sum(&rows, 4))),
                ("hedges_per_100_words_first_half", Json::Int(rate(first, 3))),
                (
                    "hedges_per_100_words_second_half",
                    Json::Int(rate(second, 3)),
                ),
                (
                    "absolutes_per_100_words_first_half",
                    Json::Int(rate(first, 4)),
                ),
                (
                    "absolutes_per_100_words_second_half",
                    Json::Int(rate(second, 4)),
                ),
                ("open_threads", Json::Int(unresolved(s).len() as i64)),
                (
                    "cadence_counts",
                    Json::Obj(
                        p::CADENCE_NAMES
                            .iter()
                            .zip(counts.iter())
                            .map(|(k, v)| (k.to_string(), Json::Int(*v)))
                            .collect(),
                    ),
                ),
            ]),
        ),
        ("turns", Json::Arr(turn_rows)),
        (
            "families",
            Json::Arr(
                family_stats(s)
                    .iter()
                    .map(|f| family_json(f, true))
                    .collect(),
            ),
        ),
    ])
}

pub fn families_csv(fams: &[Json]) -> String {
    let cols = [
        "family",
        "uses",
        "followed",
        "avg_next_words",
        "avg_next_new_concepts",
        "stall_rate_pct",
        "flow_rate_pct",
    ];
    let mut out = cols.join(",") + "\n";
    for f in fams {
        let row: Vec<String> = cols
            .iter()
            .map(|c| match f.get(c) {
                Some(Json::Str(s)) => s.clone(),
                Some(v) => v.to_compact(),
                None => String::new(),
            })
            .collect();
        out += &(row.join(",") + "\n");
    }
    out
}

pub fn markdown(s: &Session, id: &str, created: &str) -> String {
    let mut out = vec![
        format!("# Inkwell journal - {id}"),
        String::new(),
        format!("Started: {created}"),
        String::new(),
        format!("> **Inkwell:** {}", s.opener),
        String::new(),
    ];
    let mut ti = 0;
    for e in &s.events {
        if e.get("type").and_then(Json::as_str) == Some("mode") {
            out.push(format!(
                "*Switched to {} mode.*",
                mode_name(e.get("mode").and_then(Json::as_str).unwrap_or(""))
            ));
            out.push(String::new());
            continue;
        }
        if e.get("type").and_then(Json::as_str) == Some("window") {
            out.push(format!(
                "*Context window: {}.*",
                crate::window::window_label(e.get("window").and_then(Json::as_str).unwrap_or(""))
            ));
            out.push(String::new());
            continue;
        }
        let t = &s.turns[ti];
        ti += 1;
        out.extend([
            format!("**You:** {}", t.text),
            String::new(),
            format!("> **Inkwell:** {}", t.reply),
            String::new(),
        ]);
    }
    let m = map_view(s);
    out.extend([
        "---".into(),
        String::new(),
        "## Reflection Map".into(),
        String::new(),
        "Drawn only from what you wrote.".into(),
        String::new(),
    ]);
    let mut section = |title: &str, items: Vec<String>| {
        out.push(format!("**{title}**"));
        out.push(String::new());
        if items.is_empty() {
            out.push("- (none yet)".into());
        } else {
            out.extend(items.into_iter().map(|x| format!("- {x}")));
        }
        out.push(String::new());
    };
    section(
        "What you kept coming back to",
        m.top
            .iter()
            .map(|(c, n)| format!("{c} ({n} turns)"))
            .collect(),
    );
    section(
        "Threads you left open",
        m.open.iter().map(|(c, _, _)| c.clone()).collect(),
    );
    section("Where you hedged", m.hedged.clone());
    section("Where you spoke in absolutes", m.absolute.clone());
    section("Questions you asked yourself", m.questions.clone());
    out.join("\n")
}
