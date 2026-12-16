// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
// Nib · contributor: Korg (AI assistant)
//! Integration tests: golden parity with the Python build, save-anytime and resume, privacy defaults,
//! the web routes over a real socket, and the CLI binary.

use nib::app::Journal;
use nib::engine::{capitalize_first, clean_signals, polish, Session};
use nib::json::Json;
use nib::library::Library;
use nib::{replay_script, report, storage, web};
use std::io::{Read, Write};
use std::path::PathBuf;
use std::process::{Command, Stdio};
use std::sync::Mutex;

static ENV: Mutex<()> = Mutex::new(());

fn root() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .parent()
        .unwrap()
        .to_path_buf()
}

fn lib() -> Library {
    Library::load(None).unwrap()
}

fn temp_home(name: &str) -> PathBuf {
    let dir = std::env::temp_dir().join(format!("nib-rs-test-{}-{name}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    std::env::set_var("NIB_HOME", &dir);
    dir
}

fn script(name: &str) -> Json {
    Json::parse(&std::fs::read_to_string(root().join("parity/sessions").join(name)).unwrap())
        .unwrap()
}

#[test]
fn library_shape() {
    let l = lib();
    assert_eq!(l.families.len(), 12);
    assert!(l.template_count() >= 220);
    let bundled =
        Library::parse(&std::fs::read_to_string(root().join("library/prompts.json")).unwrap())
            .unwrap();
    assert_eq!(bundled.template_count(), l.template_count());
    assert!(Library::parse("{\"format\": \"x\"}").is_err());
    assert!(Library::parse("not json").is_err());
}

#[test]
fn every_golden_session_matches_python() {
    let l = lib();
    let mut n = 0;
    for entry in std::fs::read_dir(root().join("parity/sessions")).unwrap() {
        let path = entry.unwrap().path();
        let name = path.file_name().unwrap().to_str().unwrap().to_string();
        let got = replay_script(&l, &script(&name)).unwrap();
        let want = Json::parse(
            &std::fs::read_to_string(root().join("parity/golden").join(&name)).unwrap(),
        )
        .unwrap();
        assert!(got == want, "{name} differs from the Python golden file");
        n += 1;
    }
    assert!(n >= 13);
}

#[test]
fn determinism_and_anti_repetition() {
    let l = lib();
    let s = script("mirror_journal.json");
    assert!(replay_script(&l, &s).unwrap() == replay_script(&l, &s).unwrap());
    let mut sess = Session::new(l.clone(), 2026, "mirror").unwrap();
    let mut picks = Vec::new();
    for _ in 0..84 {
        let t = sess.turn("I always lose at chess.", None);
        if l.families[t.family].key == "PROBE_ABSOLUTE" {
            picks.push(t.template.id.clone());
        }
    }
    let first: std::collections::HashSet<_> = picks[..20].iter().collect();
    assert_eq!(first.len(), 20);
    let fams: Vec<usize> = sess.turns.iter().map(|t| t.family).collect();
    assert!(fams.windows(2).all(|w| w[0] != w[1] || w[0] == 0));
    assert!(Session::new(l.clone(), 1, "loud").is_err());
    assert!(sess.set_mode("loud").is_err());
}

#[test]
fn resume_rebuilds_memory() {
    let l = lib();
    let mut s = Session::new(l.clone(), 77, "mirror").unwrap();
    for t in [
        "The garden needs water but the well is low.",
        "Maybe the garden can wait.",
        "Garden garden. I always think about the well.",
    ] {
        s.turn(t, None);
    }
    s.set_mode("feynman").unwrap();
    s.turn("Water pressure depends on height.", Some([1000, 40, 0, 0]));
    let mut r = Session::replay(l, 77, "mirror", &s.events).unwrap();
    assert_eq!(r.graph, s.graph);
    assert_eq!(r.mode, "feynman");
    assert!(report::reflection_map(&r) == report::reflection_map(&s));
    let a = s.turn("And the well?", None).reply.clone();
    assert_eq!(r.turn("And the well?", None).reply, a);
}

#[test]
fn signals_are_aggregate_only() {
    let raw = Json::parse(r#"{"pause_before_start_ms": "1200", "typing_wpm": 40.7, "edit_ratio_pct": -5, "keys": "secret"}"#).unwrap();
    assert_eq!(clean_signals(Some(&raw)), Some([1200, 40, 0, 0]));
    assert_eq!(clean_signals(None), None);
    assert_eq!(clean_signals(Some(&Json::Int(3))), None);
    assert_eq!(polish("i guess i'm fine"), "I guess I'm fine");
    assert_eq!(capitalize_first("\"always\" x"), "\"Always\" x");
    assert_eq!(capitalize_first(""), "");
}

#[test]
fn journal_save_anytime_autosave_privacy() {
    let _g = ENV.lock().unwrap();
    let home = temp_home("journal");
    let mut j = Journal::new(lib(), storage::load_settings());
    assert_eq!(j.settings, storage::Settings::default());
    let t = j
        .turn("I always type fast when I'm excited.", Some([1, 2, 3, 4]))
        .unwrap();
    assert!(
        t.signals.is_none(),
        "cadence is off by default: signals dropped"
    );
    let path = storage::session_path(&j.id).unwrap();
    let saved = Json::parse(&std::fs::read_to_string(&path).unwrap()).unwrap();
    assert!(saved.get("events").unwrap().as_array().unwrap()[0]
        .get("signals")
        .is_none());
    assert_eq!(j.unfinished().len(), 0);

    j.set_setting("auto_save_journal", false).unwrap();
    j.turn("A second thought, not yet saved.", None).unwrap();
    assert!(j.unsaved());
    let p = j.save().unwrap();
    assert!(PathBuf::from(&p["markdown"]).is_file());
    assert!(!j.unsaved());
    j.turn("Still writing after saving.", None).unwrap();
    assert_eq!(j.status, "open");

    j.set_setting("cadence_sensing", true).unwrap();
    j.set_setting("show_cadence_badge", true).unwrap();
    j.set_setting("analytics_mode", true).unwrap();
    let t = j
        .turn(
            "Twelve words in a quick and easy entry written about the lake today.",
            Some([500, 60, 2, 0]),
        )
        .unwrap();
    assert_eq!(t.signals, Some([500, 60, 2, 0]));
    assert_eq!(
        j.badge(&t).get("state").and_then(Json::as_str),
        Some("FLOW")
    );
    j.save().unwrap();
    j.save().unwrap();
    let store = std::fs::read_to_string(home.join("analytics.json")).unwrap();
    assert!(!store.contains("lake"), "analytics hold numbers, not words");
    let fams = storage::aggregate_families(&storage::load_analytics_store());
    assert_eq!(
        fams.iter()
            .map(|f| f.get("uses").and_then(Json::as_i64).unwrap())
            .sum::<i64>(),
        4
    );

    let id = j.id.clone();
    let mut k = Journal::new(lib(), storage::load_settings());
    assert_eq!(k.unfinished().len(), 1);
    k.open(&id).unwrap();
    assert_eq!(k.session.graph, j.session.graph);
    j.close(true).unwrap();
    assert_eq!(storage::list_sessions()[0].status, "closed");
    assert!(j.set_setting("nope", true).is_err());
    assert!(k.open("../../etc/passwd").is_err());
}

#[test]
fn sessions_round_trip_through_files() {
    let _g = ENV.lock().unwrap();
    temp_home("cross");
    let mut j = Journal::new(lib(), storage::Settings::default());
    j.start("flesh_out", Some(4242)).unwrap();
    j.turn("A seed library at the county library.", None)
        .unwrap();
    j.set_mode("mirror").unwrap();
    j.turn("Maybe nobody comes.", None).unwrap();
    let data = j.to_json();
    let mut k = Journal::new(lib(), storage::Settings::default());
    k.open(&storage::session_path(&j.id).unwrap().display().to_string())
        .unwrap();
    assert!(k.to_json().get("events") == data.get("events"));
}

fn http(port: u16, req: &str) -> String {
    let mut s = std::net::TcpStream::connect(("127.0.0.1", port)).unwrap();
    s.write_all(req.as_bytes()).unwrap();
    let mut out = String::new();
    s.read_to_string(&mut out).unwrap();
    out
}

#[test]
fn web_routes_and_socket() {
    let _g = ENV.lock().unwrap();
    temp_home("web");
    let mut j = Journal::new(lib(), storage::Settings::default());
    let h = "127.0.0.1:9";
    let r = |j: &mut Journal, m: &str, t: &str, b: &str| web::route(j, m, t, h, 9, Some("1"), b);
    assert_eq!(
        web::route(&mut j, "GET", "/", "evil.example", 9, None, "").code,
        403
    );
    assert_eq!(
        web::route(&mut j, "POST", "/api/turn", h, 9, None, "{}").code,
        403
    );
    assert!(r(&mut j, "GET", "/", "").body.contains("Nib"));
    assert_eq!(r(&mut j, "GET", "/ui.js", "").code, 200);
    assert_eq!(r(&mut j, "GET", "/style.css", "").code, 200);
    assert_eq!(r(&mut j, "GET", "/nope", "").code, 404);
    assert_eq!(r(&mut j, "PUT", "/", "").code, 405);
    assert!(r(&mut j, "POST", "/api/save", "{}")
        .body
        .contains("Nothing to save"));
    assert_eq!(
        r(&mut j, "POST", "/api/turn", "{\"text\": \"  \"}").code,
        400
    );
    assert_eq!(r(&mut j, "POST", "/api/turn", "[1]").code, 400);
    let t = r(
        &mut j,
        "POST",
        "/api/turn",
        r#"{"text": "I think the creek always floods.", "signals": {"typing_wpm": 9}}"#,
    );
    assert_eq!(t.code, 200);
    assert!(j.session.turns[0].signals.is_none());
    assert_eq!(
        r(&mut j, "POST", "/api/mode", r#"{"mode": "feynman"}"#).code,
        200
    );
    assert_eq!(r(&mut j, "POST", "/api/mode", r#"{"mode": "x"}"#).code, 400);
    assert!(r(&mut j, "POST", "/api/save", "{}").body.contains("Saved."));
    assert_eq!(r(&mut j, "GET", "/api/analytics", "").code, 403);
    assert_eq!(r(&mut j, "GET", "/api/export?format=csv", "").code, 403);
    assert_eq!(
        r(
            &mut j,
            "POST",
            "/api/settings",
            r#"{"key": "analytics_mode", "value": true}"#
        )
        .code,
        200
    );
    assert_eq!(
        r(
            &mut j,
            "POST",
            "/api/settings",
            r#"{"key": "bogus", "value": true}"#
        )
        .code,
        400
    );
    assert!(r(&mut j, "GET", "/api/analytics", "")
        .body
        .contains("summary"));
    assert!(r(&mut j, "GET", "/api/export?format=csv", "")
        .body
        .contains("family,uses"));
    assert!(r(&mut j, "GET", "/api/export?format=md", "")
        .body
        .contains("Reflection Map"));
    assert!(r(&mut j, "GET", "/api/export?format=json", "")
        .body
        .contains("nib-session/1"));
    assert_eq!(r(&mut j, "GET", "/api/export?format=pdf", "").code, 400);
    assert!(r(&mut j, "GET", "/api/map", "")
        .body
        .contains("top_concepts"));
    assert!(r(&mut j, "GET", "/api/state", "")
        .body
        .contains("unfinished"));
    let id = j.id.clone();
    assert_eq!(
        r(&mut j, "POST", "/api/new", r#"{"mode": "flesh_out"}"#).code,
        200
    );
    assert!(r(&mut j, "GET", "/api/sessions", "").body.contains(&id));
    assert_eq!(
        r(
            &mut j,
            "POST",
            "/api/open",
            &format!("{{\"id\": \"{id}\"}}")
        )
        .code,
        200
    );
    assert_eq!(j.id, id);
    assert_eq!(r(&mut j, "POST", "/api/nope", "{}").code, 404);

    // a real socket: bind a free port, serve exactly three requests
    let port = std::net::TcpListener::bind("127.0.0.1:0")
        .unwrap()
        .local_addr()
        .unwrap()
        .port();
    let server = std::thread::spawn(move || {
        let mut j = Journal::new(lib(), storage::Settings::default());
        web::serve(&mut j, port, Some(3)).unwrap();
        j.session.turns.len()
    });
    std::thread::sleep(std::time::Duration::from_millis(300));
    let body = r#"{"text": "Hello from a real socket."}"#;
    let resp = http(port, &format!("POST /api/turn HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nX-Nib: 1\r\nContent-Length: {}\r\n\r\n{body}", body.len()));
    assert!(resp.starts_with("HTTP/1.1 200") && resp.contains("reply"));
    assert!(http(
        port,
        &format!("GET / HTTP/1.1\r\nHost: localhost:{port}\r\n\r\n")
    )
    .contains("<title>Nib</title>"));
    assert!(http(port, &format!("POST /api/turn HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nX-Nib: 1\r\nContent-Length: 9999999\r\n\r\n")).starts_with("HTTP/1.1 413"));
    assert_eq!(server.join().unwrap(), 1);
}

fn cli(home: &PathBuf, args: &[&str], input: &str) -> (i32, String) {
    let mut child = Command::new(env!("CARGO_BIN_EXE_nib-rs"))
        .args(args)
        .env("NIB_HOME", home)
        .current_dir(home)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .unwrap();
    child
        .stdin
        .take()
        .unwrap()
        .write_all(input.as_bytes())
        .unwrap();
    let out = child.wait_with_output().unwrap();
    (
        out.status.code().unwrap_or(-1),
        String::from_utf8_lossy(&out.stdout).to_string(),
    )
}

#[test]
fn cli_binary() {
    let _g = ENV.lock().unwrap();
    let home = temp_home("cli");
    let (code, out) = cli(&home, &["library"], "");
    assert_eq!(code, 0);
    assert!(out.contains("12 move families"));
    let (_, out) = cli(
        &home,
        &[
            "replay",
            root()
                .join("parity/sessions/cadence_states.json")
                .to_str()
                .unwrap(),
        ],
        "",
    );
    assert!(
        Json::parse(&out).unwrap()
            == Json::parse(
                &std::fs::read_to_string(root().join("parity/golden/cadence_states.json")).unwrap()
            )
            .unwrap()
    );
    let input = "I think the orchard always needs more work.\n\n/save\n/help\n/mode\n/mode feynman\nPruning lets light in.\n/map\n/settings\n/set analytics_mode on\n/set bad\n/analytics\n/export md\n/export json\n/bogus\n/new\nFresh start.\n/quit\n";
    let (code, out) = cli(&home, &["new"], input);
    assert_eq!(code, 0);
    for want in [
        "Saved (still writing)",
        "Feynman mode.",
        "Reflection Map",
        "analytics_mode is now on",
        "Usage: /set",
        "This session:",
        "Unknown command",
        "Take care.",
    ] {
        assert!(out.contains(want), "missing {want}");
    }
    assert_eq!(storage::list_sessions().len(), 2);
    let id = storage::list_sessions()[0].id.clone();
    let (_, out) = cli(&home, &["open", &id], "One more line.\n");
    assert!(out.contains("Welcome back"));
    let (_, out) = cli(&home, &["list"], "");
    assert!(out.contains(&id));
    let (_, out) = cli(&home, &["export", &id], "");
    assert!(out.contains("One more line."));
    let (_, out) = cli(&home, &["export", &id, "--format", "json"], "");
    assert!(Json::parse(&out).is_ok());
    let (_, out) = cli(&home, &["analytics", "--csv"], "");
    assert!(out.starts_with("family,uses"));
    let (_, out) = cli(&home, &["analytics"], "");
    assert!(out.contains("session(s)"));
    let (code, _) = cli(&home, &["settings", "nope", "on"], "");
    assert_eq!(code, 2);
    let (_, out) = cli(&home, &["settings", "cadence_sensing", "on"], "");
    assert!(out.contains("[on ] cadence_sensing"));
    cli(&home, &["settings", "show_cadence_badge", "on"], "");
    cli(&home, &["settings", "auto_save_journal", "off"], "");
    let (_, out) = cli(
        &home,
        &["new"],
        "Latency only in this terminal build.\n/quit\nn\n",
    );
    assert!(out.contains("what Nib noticed"));
    let (code, _) = cli(&home, &["bogus"], "");
    assert_eq!(code, 1);
    let (code, out) = cli(&home, &["--version"], "");
    assert_eq!(code, 0);
    assert!(out.starts_with("nib-rs 1."));
}

/// From scratch: turn j is in view when the words after it (through the last turn) are fewer than span.
fn brute_view(
    wcs: &[i64],
    cons: &[Vec<String>],
    span: i64,
) -> std::collections::BTreeMap<String, Vec<i64>> {
    let mut out = std::collections::BTreeMap::new();
    for j in 0..wcs.len() {
        if wcs[j + 1..].iter().sum::<i64>() < span {
            for c in &cons[j] {
                out.entry(c.clone()).or_insert_with(Vec::new).push(j as i64);
            }
        }
    }
    out
}

#[test]
fn context_window_incremental_view_matches_from_scratch() {
    use nib::window::ContextView;
    let words = [
        "barn",
        "fence",
        "orchard",
        "winter",
        "research",
        "daughters",
        "engine",
        "music",
    ];
    let sizes = [0i64, 1, 3, 12, 40, 150, 400];
    for span in ["300", "1000"] {
        let mut v = ContextView::new(span).unwrap();
        let (mut wcs, mut cons) = (Vec::new(), Vec::new());
        let mut x: u32 = 12345;
        for _ in 0..400 {
            x = x.wrapping_mul(1_103_515_245).wrapping_add(12345);
            let wc = sizes[(x >> 8) as usize % sizes.len()];
            let mut cs: Vec<String> = (0..words.len())
                .filter(|i| (x >> (i + 3)) & 3 == 0)
                .map(|i| words[i].to_string())
                .collect();
            cs.sort();
            v.add(&cs, wc);
            wcs.push(wc);
            cons.push(cs);
            let got: std::collections::BTreeMap<String, Vec<i64>> = v
                .recent
                .iter()
                .map(|(k, q)| (k.clone(), q.iter().copied().collect()))
                .collect();
            assert_eq!(got, brute_view(&wcs, &cons, span.parse().unwrap()));
        }
    }
    assert!(ContextView::new("50").is_err());
}

#[test]
fn context_window_limits_the_engine_not_the_journal() {
    let _g = ENV.lock().unwrap();
    temp_home("window");
    let mut s = Session::with_window(lib(), 5, "mirror", "300").unwrap();
    s.turn("The orchard and the barn need work before winter.", None);
    for _ in 0..40 {
        s.turn(
            "I keep writing about music and the lab and my daughters every evening after supper.",
            None,
        );
    }
    assert!(!s.view.recent.contains_key("orchard"));
    assert!(s.graph.contains_key("orchard"));
    assert!(report::markdown(&s, "x", "y").contains("orchard"));
    let mut j = Journal::new(lib(), storage::Settings::default());
    assert_eq!(j.session.window, "1000");
    for i in 0..30 {
        j.turn(&format!("Entry {i}: the barn, the fence and the orchard all need attention before the first frost."), None).unwrap();
    }
    j.set_window("open").unwrap();
    j.turn("The orchard again, and the barn.", None).unwrap();
    assert_eq!(storage::load_window(), "open");
    let data = storage::read_session(&j.id).unwrap();
    assert_eq!(
        data.get("start_window").and_then(Json::as_str),
        Some("1000")
    );
    assert_eq!(data.get("window").and_then(Json::as_str), Some("open"));
    let mut k = Journal::new(lib(), storage::Settings::default());
    k.open(&j.id).unwrap();
    let replies = |j: &Journal| {
        j.session
            .turns
            .iter()
            .map(|t| t.reply.clone())
            .collect::<Vec<_>>()
    };
    assert_eq!(replies(&k), replies(&j));
    assert_eq!(k.session.window, "open");
    assert!(report::markdown(&k.session, &k.id, &k.created)
        .contains("*Context window: this whole session.*"));
    assert!(j.set_window("50").is_err());
    let h = "127.0.0.1:9";
    assert_eq!(
        web::route(
            &mut j,
            "POST",
            "/api/window",
            h,
            9,
            Some("1"),
            r#"{"window": "300"}"#
        )
        .code,
        200
    );
    assert_eq!(
        web::route(
            &mut j,
            "POST",
            "/api/window",
            h,
            9,
            Some("1"),
            r#"{"window": "9"}"#
        )
        .code,
        400
    );
    assert!(web::route(&mut j, "GET", "/api/state", h, 9, None, "")
        .body
        .contains("How far back Nib looks"));
    let home = temp_home("window-cli");
    let (code, out) = cli(
        &home,
        &["new"],
        "A first line about the creek.\n/window\n/window 300\n/settings\n/quit\n",
    );
    assert_eq!(code, 0);
    assert!(out.contains("Usage: /window 300|1000|open"));
    assert!(out.contains("Nib now looks at 300 words."));
    assert!(out.contains("[ 300] context_window"));
    let (_, out) = cli(&home, &["settings", "context_window", "open"], "");
    assert!(out.contains("[open] context_window"));
    let (code, _) = cli(&home, &["settings", "context_window", "12"], "");
    assert_eq!(code, 2);
}

#[test]
fn open_rejects_a_session_id_that_is_not_a_plain_name() {
    let _g = ENV.lock().unwrap();
    let home = temp_home("crafted");
    let bad = home.join("crafted.json");
    std::fs::write(
        &bad,
        r#"{"format": "nib-session/1", "id": "../../evil", "seed": 1, "events": []}"#,
    )
    .unwrap();
    let mut j = Journal::new(lib(), storage::Settings::default());
    assert!(j.open(bad.to_str().unwrap()).is_err());
}

fn copy_tree(from: &PathBuf, to: &PathBuf) {
    std::fs::create_dir_all(to).unwrap();
    for e in std::fs::read_dir(from).unwrap() {
        let e = e.unwrap();
        if e.file_type().unwrap().is_dir() {
            copy_tree(&e.path(), &to.join(e.file_name()));
        } else {
            std::fs::copy(e.path(), to.join(e.file_name())).unwrap();
        }
    }
}

fn cli_env(user: &PathBuf, args: &[&str], input: &str) -> (i32, String) {
    let mut child = Command::new(env!("CARGO_BIN_EXE_nib-rs"))
        .args(args)
        .env("HOME", user)
        .env_remove("NIB_HOME")
        .env_remove("INKWELL_HOME")
        .current_dir(user)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .unwrap();
    child
        .stdin
        .take()
        .unwrap()
        .write_all(input.as_bytes())
        .unwrap();
    let out = child.wait_with_output().unwrap();
    (
        out.status.code().unwrap_or(-1),
        String::from_utf8_lossy(&out.stdout).to_string(),
    )
}

#[test]
fn old_inkwell_saves_carry_over_after_the_rename() {
    let _g = ENV.lock().unwrap();
    let scratch = temp_home("migrate-src");
    let (code, _) = cli(&scratch, &[], "A paper boat floats down the stream.\nThe stream is quiet today.\n/set analytics_mode on\n/quit\n");
    assert_eq!(code, 0);
    let mut stack = vec![scratch.clone()];
    while let Some(d) = stack.pop() {
        for e in std::fs::read_dir(&d).unwrap() {
            let p = e.unwrap().path();
            if p.is_dir() {
                stack.push(p);
            } else if p.extension().map(|x| x == "json").unwrap_or(false) {
                let t = std::fs::read_to_string(&p).unwrap();
                let t = t
                    .replace("\"nib-session/1\"", "\"inkwell-session/1\"")
                    .replace("\"nib-analytics/1\"", "\"inkwell-analytics/1\"")
                    .replace("nib-rust", "inkwell-rust");
                std::fs::write(&p, t).unwrap();
            }
        }
    }
    let id = std::fs::read_dir(scratch.join("sessions"))
        .unwrap()
        .next()
        .unwrap()
        .unwrap()
        .file_name()
        .to_string_lossy()
        .trim_end_matches(".json")
        .to_string();
    let user =
        std::env::temp_dir().join(format!("nib-rs-test-{}-migrate-user", std::process::id()));
    let _ = std::fs::remove_dir_all(&user);
    copy_tree(&scratch, &user.join(".inkwell"));
    assert!(std::fs::read_to_string(
        user.join(".inkwell")
            .join("sessions")
            .join(format!("{id}.json"))
    )
    .unwrap()
    .contains("inkwell-session/1"));

    let (code, out) = cli_env(&user, &["list"], "");
    assert_eq!(code, 0);
    assert!(out.contains(&id), "{out}");
    assert!(
        user.join(".nib")
            .join("sessions")
            .join(format!("{id}.json"))
            .is_file(),
        "copied to ~/.nib"
    );
    assert!(
        user.join(".inkwell")
            .join("sessions")
            .join(format!("{id}.json"))
            .is_file(),
        "old folder left as it was"
    );

    let (code, out) = cli_env(
        &user,
        &["open", &id],
        "The boat drifts past the old willow tree.\n/quit\n",
    );
    assert_eq!(code, 0);
    assert!(out.contains("Welcome back"), "{out}");
    let saved = std::fs::read_to_string(
        user.join(".nib")
            .join("sessions")
            .join(format!("{id}.json")),
    )
    .unwrap();
    assert!(saved.contains("nib-session/1"));
    assert_eq!(
        saved.matches("\"type\": \"turn\"").count() + saved.matches("\"type\":\"turn\"").count(),
        3,
        "{saved}"
    );

    // an existing ~/.nib is never overwritten
    let user2 =
        std::env::temp_dir().join(format!("nib-rs-test-{}-migrate-user2", std::process::id()));
    let _ = std::fs::remove_dir_all(&user2);
    copy_tree(&scratch, &user2.join(".inkwell"));
    std::fs::create_dir_all(user2.join(".nib")).unwrap();
    std::fs::write(user2.join(".nib").join("marker"), "keep").unwrap();
    cli_env(&user2, &["list"], "");
    assert_eq!(
        std::fs::read_to_string(user2.join(".nib").join("marker")).unwrap(),
        "keep"
    );
    assert!(!user2.join(".nib").join("sessions").exists());
}
