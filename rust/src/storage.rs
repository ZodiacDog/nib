// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
// Nib · contributor: Korg (AI assistant)
//! Local storage under ~/.nib (or $NIB_HOME): settings, crash-safe session files,
//! journal exports and the opt-in analytics store. Same formats as the Python build.

use crate::json::Json;
use std::fs;
use std::io::Write;
use std::path::{Path, PathBuf};

pub const SETTING_KEYS: [&str; 4] = [
    "cadence_sensing",
    "show_cadence_badge",
    "analytics_mode",
    "auto_save_journal",
];
pub const DEFAULTS: [bool; 4] = [false, false, false, true];
pub const SETTING_LABELS: [&str; 4] = [
    "Notice my typing rhythm",
    "Show me what Nib noticed",
    "Keep session insights",
    "Autosave after every reply",
];
pub const SETTING_HELP: [&str; 4] = [
    "Lets Nib notice how you type (pauses, speed, corrections) as four summary numbers per entry, to time its questions; your keystrokes are never saved.",
    "Shows you the exact numbers Nib noticed after each entry.",
    "Keeps a private summary of your sessions on this computer so you can see patterns over time.",
    "Saves your journal after every reply, so nothing is lost if the window closes.",
];

pub const WINDOW_LABEL: &str = "How far back Nib looks";
pub const WINDOW_HELP: &str = "Nib follows your ideas and brings back dropped threads using only your last 300 or 1,000 words, or everything in this session when set to Open; your saved journal always keeps every word.";
pub const WINDOW_CHOICES: [(&str, &str); 3] = [
    ("300", "Last 300 words"),
    ("1000", "Last 1,000 words (default)"),
    ("open", "Open: this whole session"),
];

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Settings(pub [bool; 4]);

impl Default for Settings {
    fn default() -> Self {
        Settings(DEFAULTS)
    }
}

impl Settings {
    pub fn get(&self, key: &str) -> bool {
        SETTING_KEYS
            .iter()
            .position(|k| *k == key)
            .map(|i| self.0[i])
            .unwrap_or(false)
    }
    pub fn set(&mut self, key: &str, value: bool) -> Result<(), String> {
        let i = SETTING_KEYS
            .iter()
            .position(|k| *k == key)
            .ok_or_else(|| format!("unknown setting '{key}'"))?;
        self.0[i] = value;
        Ok(())
    }
    pub fn to_json(&self) -> Json {
        Json::Obj(
            SETTING_KEYS
                .iter()
                .zip(self.0.iter())
                .map(|(k, v)| (k.to_string(), Json::Bool(*v)))
                .collect(),
        )
    }
}

/// Session and analytics format tags: the current ones, then the ones written before the app was renamed
/// from Inkwell on 2026-12-16. Old files stay readable.
pub fn is_session_format(f: Option<&str>) -> bool {
    matches!(f, Some("nib-session/1") | Some("inkwell-session/1"))
}

pub fn is_analytics_format(f: Option<&str>) -> bool {
    matches!(f, Some("nib-analytics/1") | Some("inkwell-analytics/1"))
}

fn env_path(name: &str) -> Option<PathBuf> {
    std::env::var(name)
        .ok()
        .filter(|s| !s.is_empty())
        .map(PathBuf::from)
}

fn copy_dir(from: &Path, to: &Path) -> std::io::Result<()> {
    fs::create_dir_all(to)?;
    for entry in fs::read_dir(from)? {
        let entry = entry?;
        let target = to.join(entry.file_name());
        if entry.file_type()?.is_dir() {
            copy_dir(&entry.path(), &target)?;
        } else {
            fs::copy(entry.path(), &target)?;
        }
    }
    Ok(())
}

/// $NIB_HOME, else $INKWELL_HOME (the old name), else ~/.nib.
///
/// If ~/.nib does not exist yet but the old ~/.inkwell does, ~/.inkwell is copied to ~/.nib once,
/// so every saved journal, setting and insight carries over. The old folder is left as it was.
pub fn home() -> PathBuf {
    if let Some(h) = env_path("NIB_HOME").or_else(|| env_path("INKWELL_HOME")) {
        return h;
    }
    let base = std::env::var("HOME")
        .or_else(|_| std::env::var("USERPROFILE"))
        .unwrap_or_else(|_| ".".into());
    let new = PathBuf::from(&base).join(".nib");
    let old = PathBuf::from(&base).join(".inkwell");
    if !new.exists() && old.is_dir() {
        let tmp = PathBuf::from(&base).join(format!(".nib.migrating-{}", std::process::id()));
        let copied = copy_dir(&old, &tmp).and_then(|_| fs::rename(&tmp, &new));
        if copied.is_err() {
            let _ = fs::remove_dir_all(&tmp);
            if !new.exists() {
                return old; // copy failed: keep using the old folder rather than lose sight of it
            }
        }
    }
    new
}

pub fn sessions_dir() -> PathBuf {
    home().join("sessions")
}
pub fn journal_dir() -> PathBuf {
    home().join("journal")
}
pub fn analytics_path() -> PathBuf {
    home().join("analytics.json")
}

/// Write to a temp file in the same folder, fsync, then rename over the target.
pub fn atomic_write(path: &Path, text: &str) -> std::io::Result<()> {
    let dir = path.parent().unwrap_or(Path::new("."));
    fs::create_dir_all(dir)?;
    let name = path.file_name().and_then(|n| n.to_str()).unwrap_or("file");
    let tmp = dir.join(format!(".{name}.{}.tmp", std::process::id()));
    let result = (|| {
        let mut f = fs::File::create(&tmp)?;
        f.write_all(text.as_bytes())?;
        f.sync_all()?;
        fs::rename(&tmp, path)
    })();
    if result.is_err() {
        let _ = fs::remove_file(&tmp);
    }
    result
}

pub fn load_settings() -> Settings {
    let mut s = Settings::default();
    if let Ok(text) = fs::read_to_string(home().join("config.json")) {
        if let Ok(data) = Json::parse(&text) {
            for (i, k) in SETTING_KEYS.iter().enumerate() {
                if let Some(b) = data.get(k).and_then(Json::as_bool) {
                    s.0[i] = b;
                }
            }
        }
    }
    s
}

fn write_config(s: &Settings, window: &str) -> std::io::Result<()> {
    let mut obj = match s.to_json() {
        Json::Obj(items) => items,
        _ => vec![],
    };
    let w = if crate::window::WINDOWS.contains(&window) {
        window
    } else {
        crate::window::DEFAULT_WINDOW
    };
    obj.push(("context_window".into(), Json::s(w)));
    atomic_write(
        &home().join("config.json"),
        &(Json::Obj(obj).to_pretty() + "\n"),
    )
}

pub fn save_settings(s: &Settings) -> std::io::Result<()> {
    write_config(s, &load_window())
}

/// The context window new sessions start with: "300", "1000" (default) or "open".
pub fn load_window() -> String {
    fs::read_to_string(home().join("config.json"))
        .ok()
        .and_then(|t| Json::parse(&t).ok())
        .and_then(|d| {
            d.get("context_window")
                .and_then(Json::as_str)
                .map(str::to_string)
        })
        .filter(|w| crate::window::WINDOWS.contains(&w.as_str()))
        .unwrap_or_else(|| crate::window::DEFAULT_WINDOW.to_string())
}

pub fn save_window(window: &str) -> Result<(), String> {
    crate::window::check_window(window)?;
    write_config(&load_settings(), window).map_err(|e| e.to_string())
}

pub fn session_path(id: &str) -> Result<PathBuf, String> {
    if id.is_empty()
        || !id
            .chars()
            .all(|c| c.is_ascii_digit() || c.is_ascii_lowercase() || c == '-')
    {
        return Err(format!("not a session id: '{id}'"));
    }
    Ok(sessions_dir().join(format!("{id}.json")))
}

pub fn read_session(reference: &str) -> Result<Json, String> {
    let path = if reference.ends_with(".json") {
        PathBuf::from(reference)
    } else {
        session_path(reference)?
    };
    let text = fs::read_to_string(&path).map_err(|e| format!("{}: {e}", path.display()))?; // code-cleaner: ignore[RS-TAINT-PATH] reviewed: a .json path is the user opening their own file; an id goes through session_path
    let data = Json::parse(&text)?;
    if !is_session_format(data.get("format").and_then(Json::as_str)) {
        return Err(format!("{} is not a Nib session file", path.display()));
    }
    Ok(data)
}

#[derive(Debug, Clone)]
pub struct SessionInfo {
    pub id: String,
    pub status: String,
    pub updated: String,
    pub created: String,
    pub mode: String,
    pub turns: usize,
    pub preview: String,
}

impl SessionInfo {
    pub fn to_json(&self) -> Json {
        Json::obj(vec![
            ("id", Json::s(&self.id)),
            ("status", Json::s(&self.status)),
            ("updated", Json::s(&self.updated)),
            ("created", Json::s(&self.created)),
            ("mode", Json::s(&self.mode)),
            ("turns", Json::Int(self.turns as i64)),
            ("preview", Json::s(&self.preview)),
        ])
    }
}

pub fn list_sessions() -> Vec<SessionInfo> {
    let mut out = Vec::new();
    let Ok(entries) = fs::read_dir(sessions_dir()) else {
        return out;
    };
    for entry in entries.flatten() {
        let path = entry.path();
        if path.extension().and_then(|e| e.to_str()) != Some("json") {
            continue;
        }
        let Ok(text) = fs::read_to_string(&path) else {
            continue;
        };
        let Ok(data) = Json::parse(&text) else {
            continue;
        };
        if !is_session_format(data.get("format").and_then(Json::as_str)) {
            continue;
        }
        let turns: Vec<&Json> = data
            .get("events")
            .and_then(Json::as_array)
            .map(|a| {
                a.iter()
                    .filter(|e| e.get("type").and_then(Json::as_str) == Some("turn"))
                    .collect()
            })
            .unwrap_or_default();
        let preview = turns
            .first()
            .and_then(|t| t.get("text"))
            .and_then(Json::as_str)
            .map(|s| s.chars().take(60).collect())
            .unwrap_or_default();
        let field = |k: &str, d: &str| data.get(k).and_then(Json::as_str).unwrap_or(d).to_string();
        out.push(SessionInfo {
            id: field(
                "id",
                path.file_stem().and_then(|s| s.to_str()).unwrap_or(""),
            ),
            status: field("status", "open"),
            updated: field("updated", ""),
            created: field("created", ""),
            mode: field("mode", "mirror"),
            turns: turns.len(),
            preview,
        });
    }
    out.sort_by(|a, b| (&b.updated, &b.id).cmp(&(&a.updated, &a.id)));
    out
}

pub fn load_analytics_store() -> Json {
    if let Ok(text) = fs::read_to_string(analytics_path()) {
        if let Ok(data) = Json::parse(&text) {
            if is_analytics_format(data.get("format").and_then(Json::as_str))
                && matches!(data.get("sessions"), Some(Json::Obj(_)))
            {
                return data;
            }
        }
    }
    Json::obj(vec![
        ("format", Json::s("nib-analytics/1")),
        ("sessions", Json::Obj(vec![])),
    ])
}

/// Store one session's aggregate numbers, replacing any earlier copy of the same session.
pub fn record_analytics(id: &str, report: &Json) -> std::io::Result<()> {
    let store = load_analytics_store();
    let mut sessions = match store.get("sessions") {
        Some(Json::Obj(items)) => items.clone(),
        _ => vec![],
    };
    sessions.retain(|(k, _)| k != id);
    sessions.push((
        id.to_string(),
        Json::obj(vec![
            (
                "summary",
                report.get("summary").cloned().unwrap_or(Json::Null),
            ),
            (
                "families",
                report.get("families").cloned().unwrap_or(Json::Arr(vec![])),
            ),
        ]),
    ));
    let out = Json::obj(vec![
        ("format", Json::s("nib-analytics/1")),
        ("sessions", Json::Obj(sessions)),
    ]);
    atomic_write(&analytics_path(), &(out.to_pretty() + "\n"))
}

pub fn aggregate_families(store: &Json) -> Vec<Json> {
    let keys = [
        "uses",
        "followed",
        "sum_next_words",
        "sum_next_new_concepts",
        "stalls",
        "flows",
    ];
    let mut totals: Vec<(String, [i64; 6])> = Vec::new();
    if let Some(Json::Obj(sessions)) = store.get("sessions") {
        for (_, sess) in sessions {
            for fam in sess
                .get("families")
                .and_then(Json::as_array)
                .into_iter()
                .flatten()
            {
                let Some(key) = fam.get("family").and_then(Json::as_str) else {
                    continue;
                };
                let pos = match totals.iter().position(|(k, _)| k == key) {
                    Some(p) => p,
                    None => {
                        totals.push((key.to_string(), [0; 6]));
                        totals.len() - 1
                    }
                };
                for (i, k) in keys.iter().enumerate() {
                    totals[pos].1[i] += fam.get(k).and_then(Json::as_i64).unwrap_or(0);
                }
            }
        }
    }
    totals.sort_by(|a, b| a.0.cmp(&b.0));
    totals
        .into_iter()
        .map(|(key, t)| {
            crate::report::family_json(
                &crate::report::FamilyStats {
                    key,
                    uses: t[0],
                    followed: t[1],
                    sum_words: t[2],
                    sum_new: t[3],
                    stalls: t[4],
                    flows: t[5],
                },
                false,
            )
        })
        .collect()
}

/// UTC timestamp, e.g. 2026-12-13T19:05:00+0000 (std has no local time zone support).
pub fn now_iso() -> String {
    let secs = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_secs() as i64)
        .unwrap_or(0);
    let (y, m, d) = civil_from_days(secs.div_euclid(86_400));
    let r = secs.rem_euclid(86_400);
    format!(
        "{y:04}-{m:02}-{d:02}T{:02}:{:02}:{:02}+0000",
        r / 3600,
        (r % 3600) / 60,
        r % 60
    )
}

/// Howard Hinnant's days-to-civil algorithm.
pub fn civil_from_days(z: i64) -> (i64, i64, i64) {
    let z = z + 719_468;
    let era = z.div_euclid(146_097);
    let doe = z.rem_euclid(146_097);
    let yoe = (doe - doe / 1460 + doe / 36_524 - doe / 146_096) / 365;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    (yoe + era * 400 + i64::from(m <= 2), m, d)
}

/// A fresh, non-cryptographic 32-bit value for session seeds and ids (not used in any decision).
pub fn fresh_u32(salt: &str) -> u32 {
    let nanos = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_nanos())
        .unwrap_or(0);
    crate::policy::fnv1a32(&format!("{nanos}:{}:{salt}", std::process::id()))
}

pub fn new_id() -> String {
    let t = now_iso();
    format!(
        "{}-{}{}{}-{:04x}",
        &t[0..10],
        &t[11..13],
        &t[14..16],
        &t[17..19],
        fresh_u32("id") & 0xFFFF
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn dates() {
        assert_eq!(civil_from_days(0), (1970, 1, 1));
        assert_eq!(civil_from_days(20_800), (2026, 12, 13));
        assert_eq!(civil_from_days(-1), (1969, 12, 31));
        assert_eq!(new_id().len(), 22);
        assert!(session_path("../x").is_err());
        assert!(session_path("").is_err());
    }
}
