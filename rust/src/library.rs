// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
// Nib · contributor: Korg (AI assistant)
//! The shared conversational library (library/prompts.json), embedded at build time.

use crate::json::Json;
use crate::text::Lexicon;
use std::collections::HashMap;

pub const SLOTS: [&str; 8] = [
    "concept",
    "reflected",
    "question",
    "thread",
    "hedge",
    "absolute",
    "tension",
    "cause",
];
pub const BUNDLED: &str = include_str!("../../library/prompts.json");

#[derive(Debug, Clone)]
pub struct Template {
    pub family: usize,
    pub index: usize,
    pub text: String,
    pub slots: Vec<&'static str>,
    pub id: String,
}

#[derive(Debug, Clone)]
pub struct Family {
    pub id: usize,
    pub key: String,
    pub label: String,
    pub purpose: String,
    pub templates: Vec<Template>,
}

#[derive(Debug, Clone)]
pub struct Library {
    pub version: String,
    pub families: Vec<Family>,
    pub openers: HashMap<String, Vec<String>>,
    pub lexicon: Lexicon,
}

pub fn mode_name(mode: &str) -> &'static str {
    match mode {
        "feynman" => "Feynman",
        "flesh_out" => "Flesh-Out",
        _ => "Mirror",
    }
}

impl Library {
    pub fn from_json(data: &Json) -> Result<Library, String> {
        let format = data.get("format").and_then(Json::as_str);
        if format != Some("nib-library/1") && format != Some("inkwell-library/1") {
            return Err("not a nib-library/1 file".into());
        }
        let fams = data
            .get("families")
            .and_then(Json::as_array)
            .ok_or("missing families")?;
        let mut families = Vec::new();
        for (pos, fam) in fams.iter().enumerate() {
            if fam.get("id").and_then(Json::as_i64) != Some(pos as i64) {
                return Err(format!(
                    "family ids must be 0..11 in order (bad id at {pos})"
                ));
            }
            let key = fam
                .get("key")
                .and_then(Json::as_str)
                .ok_or("family key")?
                .to_string();
            let templates: Vec<Template> = fam
                .get("templates")
                .map(Json::str_list)
                .unwrap_or_default()
                .into_iter()
                .enumerate()
                .map(|(i, t)| Template {
                    family: pos,
                    index: i,
                    slots: SLOTS
                        .iter()
                        .copied()
                        .filter(|s| t.contains(&format!("{{{s}}}")))
                        .collect(),
                    id: format!("{key}/{i:02}"),
                    text: t,
                })
                .collect();
            if templates.is_empty() {
                return Err(format!("family {key} has no templates"));
            }
            families.push(Family {
                id: pos,
                label: fam
                    .get("label")
                    .and_then(Json::as_str)
                    .unwrap_or("")
                    .to_string(),
                purpose: fam
                    .get("purpose")
                    .and_then(Json::as_str)
                    .unwrap_or("")
                    .to_string(),
                key,
                templates,
            });
        }
        if families.len() != 12 {
            return Err("the library must have exactly 12 move families".into());
        }
        let op = data.get("openers").ok_or("missing openers")?;
        let mut openers = HashMap::new();
        for m in crate::policy::MODES {
            let list = op.get(m).map(Json::str_list).unwrap_or_default();
            if list.is_empty() {
                return Err(format!("no openers for {m}"));
            }
            openers.insert(m.to_string(), list);
        }
        let lex = data.get("lexicon").ok_or("missing lexicon")?;
        let list = |k: &str| lex.get(k).map(Json::str_list).unwrap_or_default();
        let mut refl = HashMap::new();
        if let Some(Json::Obj(items)) = lex.get("reflections") {
            for (k, v) in items {
                if let Some(s) = v.as_str() {
                    refl.insert(k.clone(), s.to_string());
                }
            }
        }
        Ok(Library {
            version: data
                .get("version")
                .and_then(Json::as_str)
                .unwrap_or("")
                .to_string(),
            families,
            openers,
            lexicon: Lexicon::new(
                list("stopwords"),
                list("hedges"),
                list("absolutes"),
                list("contrasts"),
                list("causes"),
                list("fillers"),
                refl,
            ),
        })
    }

    pub fn parse(text: &str) -> Result<Library, String> {
        Library::from_json(&Json::parse(text)?)
    }

    /// --library PATH, then $NIB_LIBRARY, then the copy built into the binary.
    pub fn load(path: Option<&str>) -> Result<Library, String> {
        let p = path.map(str::to_string).or_else(|| {
            std::env::var("NIB_LIBRARY")
                .ok()
                .filter(|s| !s.is_empty())
                .or_else(|| {
                    std::env::var("INKWELL_LIBRARY")
                        .ok()
                        .filter(|s| !s.is_empty())
                })
        });
        match p {
            #[rustfmt::skip] // keeps the reviewed-finding comment on the line Code Cleaner checks
            Some(p) => Library::parse(&std::fs::read_to_string(&p).map_err(|e| format!("{p}: {e}"))?), // code-cleaner: ignore[RS-TAINT-PATH] reviewed: --library / NIB_LIBRARY is the user choosing their own prompts file
            None => Library::parse(BUNDLED),
        }
    }

    pub fn template_count(&self) -> usize {
        self.families.iter().map(|f| f.templates.len()).sum()
    }
}
