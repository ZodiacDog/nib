// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
// Inkwell · contributor: Korg (AI assistant)
//! Inkwell: a local, offline journal that asks back. Zero dependencies, zero network calls.

pub mod app;
pub mod engine;
pub mod json;
pub mod library;
pub mod policy;
pub mod report;
pub mod storage;
pub mod text;
pub mod web;
pub mod window;

pub const VERSION: &str = env!("CARGO_PKG_VERSION");

use json::Json;

/// Run a scripted session and return every decision (the cross-language parity format, SPEC section 9).
pub fn replay_script(lib: &library::Library, script: &Json) -> Result<Json, String> {
    let seed = script
        .get("seed")
        .and_then(Json::as_i64)
        .ok_or("script needs a seed")?;
    let mode = script
        .get("mode")
        .and_then(Json::as_str)
        .unwrap_or("mirror");
    let window = script
        .get("window")
        .and_then(Json::as_str)
        .unwrap_or(window::DEFAULT_WINDOW);
    let mut s =
        engine::Session::with_window(lib.clone(), (seed & 0xFFFF_FFFF) as u32, mode, window)?;
    let mut turns = Vec::new();
    for step in script
        .get("steps")
        .and_then(Json::as_array)
        .ok_or("script needs steps")?
    {
        if let Some(w) = step.get("window").and_then(Json::as_str) {
            s.set_window(w)?;
            continue;
        }
        if let Some(m) = step.get("mode").and_then(Json::as_str) {
            s.set_mode(m)?;
            continue;
        }
        let text = step
            .get("text")
            .and_then(Json::as_str)
            .unwrap_or("")
            .to_string();
        let t = s.turn(&text, engine::clean_signals(step.get("signals")));
        turns.push(Json::obj(vec![
            ("index", Json::Int(t.index as i64)),
            ("mode", Json::s(&t.mode)),
            (
                "cadence",
                Json::s(policy::CADENCE_NAMES[t.cadence as usize]),
            ),
            ("family", Json::s(&lib.families[t.family].key)),
            ("template", Json::s(&t.template.id)),
            ("reply", Json::s(&t.reply)),
            ("concept", Json::s(&t.concept)),
            ("thread", Json::s(&t.thread)),
            (
                "scrawl",
                Json::obj(vec![
                    ("cadence", Json::ints(&t.cad_in)),
                    ("guard", Json::ints(&t.guard_in)),
                    ("policy", Json::ints(&t.pol_in)),
                    ("pick", Json::ints(&t.pick)),
                    ("pick_index", Json::ints(&[t.pick_index])),
                ]),
            ),
        ]));
    }
    Ok(Json::obj(vec![
        ("opener", Json::s(&s.opener)),
        ("turns", Json::Arr(turns)),
        ("map", report::reflection_map(&s)),
        ("analytics", report::analytics(&s)),
    ]))
}
