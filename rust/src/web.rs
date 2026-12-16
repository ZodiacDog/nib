// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
// Inkwell · contributor: Korg (AI assistant)
//! The local web journal: a tiny HTTP/1.1 server bound to 127.0.0.1 only, serving the shared page
//! in web/ (built into the binary). POSTs need the X-Inkwell header and a localhost Host.

use crate::app::Journal;
use crate::engine::clean_signals;
use crate::json::Json;
use crate::{report, storage};
use std::io::{BufRead, BufReader, Read, Write};
use std::net::{TcpListener, TcpStream};
use std::time::Duration;

const INDEX: &str = include_str!("../../web/index.html");
const UI_JS: &str = include_str!("../../web/ui.js");
const STYLE: &str = include_str!("../../web/style.css");
const MAX_BODY: usize = 1_000_000;

pub struct Response {
    pub code: u16,
    pub ctype: &'static str,
    pub body: String,
}

fn json(code: u16, v: Json) -> Response {
    Response {
        code,
        ctype: "application/json; charset=utf-8",
        body: v.to_compact(),
    }
}
fn error(code: u16, msg: &str) -> Response {
    json(code, Json::obj(vec![("error", Json::s(msg))]))
}

fn query_param(query: &str, key: &str) -> Option<String> {
    query
        .split('&')
        .find_map(|kv| kv.strip_prefix(&format!("{key}=")).map(str::to_string))
}

/// Route one request (no sockets involved, so it can be tested directly).
pub fn route(
    j: &mut Journal,
    method: &str,
    target: &str,
    host: &str,
    port: u16,
    xink: Option<&str>,
    body: &str,
) -> Response {
    let allowed = [format!("127.0.0.1:{port}"), format!("localhost:{port}")];
    if !allowed.iter().any(|h| h == host) {
        return error(403, "Inkwell only answers on localhost");
    }
    let (path, query) = target.split_once('?').unwrap_or((target, ""));
    if method == "GET" {
        return match path {
            "/" | "/index.html" => Response {
                code: 200,
                ctype: "text/html; charset=utf-8",
                body: INDEX.to_string(),
            },
            "/ui.js" => Response {
                code: 200,
                ctype: "text/javascript; charset=utf-8",
                body: UI_JS.to_string(),
            },
            "/style.css" => Response {
                code: 200,
                ctype: "text/css; charset=utf-8",
                body: STYLE.to_string(),
            },
            "/api/state" => json(200, j.state()),
            "/api/map" => json(200, report::reflection_map(&j.session)),
            "/api/sessions" => json(
                200,
                Json::obj(vec![(
                    "sessions",
                    Json::Arr(
                        storage::list_sessions()
                            .iter()
                            .map(storage::SessionInfo::to_json)
                            .collect(),
                    ),
                )]),
            ),
            "/api/analytics" if !j.settings.get("analytics_mode") => {
                error(403, "Session insights are off. Turn them on in Settings.")
            }
            "/api/analytics" => json(200, report::analytics(&j.session)),
            "/api/export" => {
                let fmt = query_param(query, "format").unwrap_or_else(|| "md".into());
                let (name, mime, text) = match fmt.as_str() {
                    "md" => (
                        format!("inkwell-{}.md", j.id),
                        "text/markdown",
                        report::markdown(&j.session, &j.id, &j.created) + "\n",
                    ),
                    "json" => (
                        format!("inkwell-{}.json", j.id),
                        "application/json",
                        j.to_json().to_pretty() + "\n",
                    ),
                    "csv" if !j.settings.get("analytics_mode") => {
                        return error(403, "Session insights are off. Turn them on in Settings.")
                    }
                    "csv" => {
                        let a = report::analytics(&j.session);
                        let fams = a
                            .get("families")
                            .and_then(Json::as_array)
                            .cloned()
                            .unwrap_or_default();
                        (
                            format!("inkwell-{}-insights.csv", j.id),
                            "text/csv",
                            report::families_csv(&fams),
                        )
                    }
                    _ => return error(400, "format must be md, json or csv"),
                };
                json(
                    200,
                    Json::obj(vec![
                        ("name", Json::s(&name)),
                        ("mime", Json::s(mime)),
                        ("text", Json::s(&text)),
                    ]),
                )
            }
            _ => error(404, "not found"),
        };
    }
    if method != "POST" {
        return error(405, "method not allowed");
    }
    if xink != Some("1") {
        return error(403, "forbidden");
    }
    let data = match Json::parse(if body.is_empty() { "{}" } else { body }) {
        Ok(d @ Json::Obj(_)) => d,
        _ => return error(400, "bad JSON"),
    };
    let s = |k: &str| data.get(k).and_then(Json::as_str).unwrap_or("").to_string();
    let result: Result<Json, String> = match path {
        "/api/turn" => {
            let text = s("text").trim().to_string();
            if text.is_empty() {
                Err("empty entry".into())
            } else {
                j.turn(&text, clean_signals(data.get("signals")))
                    .map(|t| Json::obj(vec![("reply", Json::s(&t.reply)), ("badge", j.badge(&t))]))
            }
        }
        "/api/mode" => j
            .set_mode(&s("mode"))
            .map(|o| Json::obj(vec![("opener", Json::s(&o))])),
        "/api/window" => j
            .set_window(&s("window"))
            .map(|_| Json::obj(vec![("window", Json::s(&j.session.window))])),
        "/api/settings" => {
            let v = data.get("value").and_then(Json::as_bool).unwrap_or(false);
            j.set_setting(&s("key"), v)
                .map(|_| Json::obj(vec![("settings", j.settings.to_json())]))
        }
        "/api/save" if j.session.events.is_empty() => Ok(Json::obj(vec![(
            "message",
            Json::s("Nothing to save yet - write something first."),
        )])),
        "/api/save" => j.save().map(|p| {
            Json::obj(vec![
                ("message", Json::s("Saved. Keep writing whenever you like.")),
                (
                    "paths",
                    Json::Obj(
                        p.into_iter()
                            .map(|(k, v)| (k.to_string(), Json::s(&v)))
                            .collect(),
                    ),
                ),
            ])
        }),
        "/api/new" => {
            let keep = if j.session.events.is_empty() {
                Ok(None)
            } else {
                let save = j.settings.get("auto_save_journal") || j.unsaved();
                j.close(save)
            };
            let mode = if s("mode").is_empty() {
                "mirror".to_string()
            } else {
                s("mode")
            };
            keep.and_then(|_| j.start(&mode, None))
                .map(|o| Json::obj(vec![("opener", Json::s(&o))]))
        }
        "/api/open" => {
            let keep = if !j.session.events.is_empty() && j.settings.get("auto_save_journal") {
                j.close(true).map(|_| ())
            } else {
                Ok(())
            };
            keep.and_then(|_| j.open(&s("id")))
                .map(|_| Json::obj(vec![("ok", Json::Bool(true))]))
        }
        _ => return error(404, "not found"),
    };
    match result {
        Ok(v) => json(200, v),
        Err(e) => error(400, &e),
    }
}

fn reason(code: u16) -> &'static str {
    match code {
        200 => "OK",
        400 => "Bad Request",
        403 => "Forbidden",
        404 => "Not Found",
        405 => "Method Not Allowed",
        413 => "Payload Too Large",
        _ => "Error",
    }
}

fn handle(stream: &mut TcpStream, j: &mut Journal, port: u16) -> std::io::Result<()> {
    stream.set_read_timeout(Some(Duration::from_secs(10)))?;
    let mut reader = BufReader::new(stream.try_clone()?);
    let mut line = String::new();
    reader.read_line(&mut line)?;
    let mut parts = line.split_whitespace();
    let (method, target) = (
        parts.next().unwrap_or("").to_string(),
        parts.next().unwrap_or("/").to_string(),
    );
    let (mut host, mut xink, mut length) = (String::new(), None, 0usize);
    loop {
        let mut h = String::new();
        if reader.read_line(&mut h)? == 0 || h == "\r\n" || h == "\n" {
            break;
        }
        if let Some((k, v)) = h.split_once(':') {
            let v = v.trim().to_string();
            match k.trim().to_ascii_lowercase().as_str() {
                "host" => host = v,
                "x-inkwell" => xink = Some(v),
                "content-length" => length = v.parse().unwrap_or(usize::MAX),
                _ => {}
            }
        }
    }
    let resp = if length > MAX_BODY {
        error(413, "entry too large")
    } else {
        let mut body = vec![0u8; length];
        reader.read_exact(&mut body)?;
        route(
            j,
            &method,
            &target,
            &host,
            port,
            xink.as_deref(),
            &String::from_utf8_lossy(&body),
        )
    };
    let head = format!(
        "HTTP/1.1 {} {}\r\nContent-Type: {}\r\nContent-Length: {}\r\nCache-Control: no-store\r\nX-Content-Type-Options: nosniff\r\nContent-Security-Policy: default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' blob:; frame-ancestors 'none'\r\nConnection: close\r\n\r\n",
        resp.code,
        reason(resp.code),
        resp.ctype,
        resp.body.len()
    );
    stream.write_all(head.as_bytes())?;
    stream.write_all(resp.body.as_bytes())?;
    stream.flush()
}

pub fn serve(j: &mut Journal, port: u16, max_requests: Option<usize>) -> std::io::Result<()> {
    let listener = TcpListener::bind(("127.0.0.1", port))?;
    let port = listener.local_addr()?.port();
    println!("Inkwell is open at http://127.0.0.1:{port}/  (only on this computer). Press Ctrl+C to stop.");
    for (served, stream) in listener.incoming().enumerate() {
        if let Ok(mut s) = stream {
            let _ = handle(&mut s, j, port);
        }
        if max_requests.is_some_and(|m| served + 1 >= m) {
            break;
        }
    }
    Ok(())
}
