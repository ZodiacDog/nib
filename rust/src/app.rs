// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
// Inkwell · contributor: Korg (AI assistant)
//! The journal: one session plus settings, autosave, save-anytime and resume.

use crate::engine::{Session, Signals, Turn};
use crate::json::Json;
use crate::library::Library;
use crate::policy as p;
use crate::{report, storage};
use std::collections::HashMap;

pub struct Journal {
    pub lib: Library,
    pub settings: Settings,
    /// the context window new sessions start with
    pub window: String,
    pub session: Session,
    pub id: String,
    pub created: String,
    pub status: String,
    pub saved_events: Option<usize>,
}

pub use crate::storage::Settings;

impl Journal {
    pub fn new(lib: Library, settings: Settings) -> Journal {
        let window = storage::load_window();
        let session =
            Session::with_window(lib.clone(), storage::fresh_u32("seed"), "mirror", &window)
                .expect("mirror is a mode");
        Journal {
            lib,
            settings,
            window,
            session,
            id: storage::new_id(),
            created: storage::now_iso(),
            status: "open".into(),
            saved_events: None,
        }
    }

    pub fn start(&mut self, mode: &str, seed: Option<u32>) -> Result<String, String> {
        self.session = Session::with_window(
            self.lib.clone(),
            seed.unwrap_or_else(|| storage::fresh_u32("seed")),
            mode,
            &self.window,
        )?;
        self.id = storage::new_id();
        self.created = storage::now_iso();
        self.status = "open".into();
        self.saved_events = None;
        Ok(self.session.opener.clone())
    }

    pub fn open(&mut self, reference: &str) -> Result<(), String> {
        let data = storage::read_session(reference)?;
        // the id names files (/export, autosave): reject anything but [0-9a-z-]
        storage::session_path(data.get("id").and_then(Json::as_str).unwrap_or(""))?;
        let seed = data
            .get("seed")
            .and_then(Json::as_i64)
            .ok_or("session has no seed")?;
        let start_mode = data
            .get("start_mode")
            .and_then(Json::as_str)
            .unwrap_or("mirror");
        let events = data
            .get("events")
            .and_then(Json::as_array)
            .cloned()
            .unwrap_or_default();
        let start_window = data
            .get("start_window")
            .and_then(Json::as_str)
            .unwrap_or(crate::window::DEFAULT_WINDOW);
        let mut s = Session::replay_with_window(
            self.lib.clone(),
            (seed & 0xFFFF_FFFF) as u32,
            start_mode,
            start_window,
            &events,
        )?;
        if let Some(o) = data.get("opener").and_then(Json::as_str) {
            s.opener = o.to_string();
        }
        if let Some(m) = data.get("mode").and_then(Json::as_str) {
            if p::MODES.contains(&m) && m != s.mode {
                s.set_mode(m)?;
            }
        }
        self.session = s;
        self.id = data
            .get("id")
            .and_then(Json::as_str)
            .unwrap_or("")
            .to_string();
        self.created = data
            .get("created")
            .and_then(Json::as_str)
            .unwrap_or("")
            .to_string();
        self.status = "open".into();
        self.saved_events = Some(self.session.events.len());
        Ok(())
    }

    pub fn unfinished(&self) -> Vec<storage::SessionInfo> {
        storage::list_sessions()
            .into_iter()
            .filter(|s| s.status == "open" && s.id != self.id)
            .collect()
    }

    pub fn turn(&mut self, text: &str, signals: Option<Signals>) -> Result<Turn, String> {
        let used = if self.settings.get("cadence_sensing") {
            signals
        } else {
            None
        };
        let t = self.session.turn(text, used).clone();
        if self.settings.get("auto_save_journal") {
            self.write_session()?;
        }
        Ok(t)
    }

    pub fn set_mode(&mut self, mode: &str) -> Result<String, String> {
        let opener = self.session.set_mode(mode)?;
        if self.settings.get("auto_save_journal") && !self.session.events.is_empty() {
            self.write_session()?;
        }
        Ok(opener)
    }

    /// Change how far back Inkwell looks, for this session and for new ones. The journal keeps everything.
    pub fn set_window(&mut self, window: &str) -> Result<(), String> {
        self.session.set_window(window)?;
        self.window = window.to_string();
        storage::save_window(window)?;
        if self.settings.get("auto_save_journal") && !self.session.events.is_empty() {
            self.write_session()?;
        }
        Ok(())
    }

    pub fn set_setting(&mut self, key: &str, value: bool) -> Result<(), String> {
        self.settings.set(key, value)?;
        storage::save_settings(&self.settings).map_err(|e| e.to_string())
    }

    pub fn to_json(&self) -> Json {
        Json::obj(vec![
            ("format", Json::s("inkwell-session/1")),
            ("app", Json::s(&format!("inkwell-rust {}", crate::VERSION))),
            ("id", Json::s(&self.id)),
            ("seed", Json::Int(i64::from(self.session.seed))),
            ("start_mode", Json::s(&self.session.start_mode)),
            ("mode", Json::s(&self.session.mode)),
            ("start_window", Json::s(&self.session.start_window)),
            ("window", Json::s(&self.session.window)),
            ("created", Json::s(&self.created)),
            ("updated", Json::s(&storage::now_iso())),
            ("status", Json::s(&self.status)),
            ("opener", Json::s(&self.session.opener)),
            ("events", Json::Arr(self.session.events.clone())),
        ])
    }

    pub fn write_session(&mut self) -> Result<String, String> {
        let path = storage::session_path(&self.id)?;
        storage::atomic_write(&path, &(self.to_json().to_pretty() + "\n"))
            .map_err(|e| e.to_string())?;
        self.saved_events = Some(self.session.events.len());
        Ok(path.display().to_string())
    }

    /// Save now (JSON + Markdown). The session keeps going.
    pub fn save(&mut self) -> Result<HashMap<&'static str, String>, String> {
        let mut paths = HashMap::new();
        paths.insert("json", self.write_session()?);
        let md = storage::journal_dir().join(format!("{}.md", self.id));
        storage::atomic_write(
            &md,
            &(report::markdown(&self.session, &self.id, &self.created) + "\n"),
        )
        .map_err(|e| e.to_string())?;
        paths.insert("markdown", md.display().to_string());
        if self.settings.get("analytics_mode") && !self.session.turns.is_empty() {
            storage::record_analytics(&self.id, &report::analytics(&self.session))
                .map_err(|e| e.to_string())?;
        }
        Ok(paths)
    }

    pub fn unsaved(&self) -> bool {
        !self.session.events.is_empty() && self.saved_events != Some(self.session.events.len())
    }

    pub fn close(&mut self, save: bool) -> Result<Option<HashMap<&'static str, String>>, String> {
        self.status = "closed".into();
        if save && !self.session.events.is_empty() {
            return self.save().map(Some);
        }
        Ok(None)
    }

    pub fn badge(&self, t: &Turn) -> Json {
        if !(self.settings.get("cadence_sensing") && self.settings.get("show_cadence_badge")) {
            return Json::Null;
        }
        let Some(s) = t.signals else {
            return Json::Null;
        };
        let mut b = match crate::engine::signals_json(&s) {
            Json::Obj(items) => items,
            _ => vec![],
        };
        b.push(("length_vs_usual_pct".into(), Json::Int(t.length_pct)));
        b.push((
            "state".into(),
            Json::s(p::CADENCE_NAMES[t.cadence as usize]),
        ));
        Json::Obj(b)
    }

    pub fn state(&self) -> Json {
        let mut entries = Vec::new();
        let mut ti = 0;
        for e in &self.session.events {
            if e.get("type").and_then(Json::as_str) == Some("mode") {
                entries.push(Json::obj(vec![
                    ("kind", Json::s("mode")),
                    ("mode", e.get("mode").cloned().unwrap_or(Json::Null)),
                ]));
            } else if e.get("type").and_then(Json::as_str) == Some("window") {
                entries.push(Json::obj(vec![
                    ("kind", Json::s("window")),
                    ("window", e.get("window").cloned().unwrap_or(Json::Null)),
                ]));
            } else {
                let t = &self.session.turns[ti];
                ti += 1;
                entries.push(Json::obj(vec![
                    ("kind", Json::s("turn")),
                    ("text", Json::s(&t.text)),
                    ("reply", Json::s(&t.reply)),
                    ("mode", Json::s(&t.mode)),
                    ("badge", self.badge(t)),
                ]));
            }
        }
        let help = Json::Obj(
            storage::SETTING_KEYS
                .iter()
                .zip(storage::SETTING_HELP.iter())
                .map(|(k, v)| (k.to_string(), Json::s(v)))
                .collect(),
        );
        let labels = Json::Obj(
            storage::SETTING_KEYS
                .iter()
                .zip(storage::SETTING_LABELS.iter())
                .map(|(k, v)| (k.to_string(), Json::s(v)))
                .collect(),
        );
        Json::obj(vec![
            (
                "session",
                Json::obj(vec![
                    ("id", Json::s(&self.id)),
                    ("mode", Json::s(&self.session.mode)),
                    ("opener", Json::s(&self.session.opener)),
                    ("entries", Json::Arr(entries)),
                    ("unsaved", Json::Bool(self.unsaved())),
                ]),
            ),
            (
                "window",
                Json::obj(vec![
                    ("value", Json::s(&self.session.window)),
                    ("default", Json::s(&self.window)),
                    ("label", Json::s(storage::WINDOW_LABEL)),
                    ("help", Json::s(storage::WINDOW_HELP)),
                    (
                        "choices",
                        Json::Obj(
                            storage::WINDOW_CHOICES
                                .iter()
                                .map(|(k, v)| (k.to_string(), Json::s(v)))
                                .collect(),
                        ),
                    ),
                ]),
            ),
            ("settings", self.settings.to_json()),
            ("help", help),
            ("labels", labels),
            (
                "unfinished",
                Json::Arr(
                    self.unfinished()
                        .iter()
                        .map(storage::SessionInfo::to_json)
                        .collect(),
                ),
            ),
        ])
    }
}
