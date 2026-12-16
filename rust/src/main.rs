// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
// Inkwell · contributor: Korg (AI assistant)
//! inkwell-rs: the Inkwell command line (interactive journal, serve, open, list, replay, export).

use inkwell::app::Journal;
use inkwell::engine::Signals;
use inkwell::json::Json;
use inkwell::library::{mode_name, Library};
use inkwell::{policy as p, report, storage, web};
use std::io::{BufRead, IsTerminal, Write};
use std::time::Instant;

const HELP: &str = "Just write, and press Enter. Inkwell asks back. Commands:
  /save            save now (your session keeps going)
  /mode NAME       switch listening mode: mirror, feynman or flesh_out
  /map             your Reflection Map: what you kept coming back to
  /settings        see settings;  /set NAME on|off  to change one
  /window 300|1000|open   how far back Inkwell looks (your journal keeps everything)
  /analytics       session insights (when 'Keep session insights' is on)
  /export md|json  write this session to a file in the current folder
  /new             start a fresh session
  /help            this help;  /quit  save and leave";

const USAGE: &str = "usage: inkwell-rs [--library PATH] [new [--mode M] | open SESSION | list | serve [--port N] [--max-requests N] |
                   replay SCRIPT | policy-table | export SESSION [--format md|json] | analytics [--csv] | settings [NAME on|off | context_window 300|1000|open] | library]";

/// Ctrl+C sets a flag instead of killing the process, so the journal can leave the way /quit does.
/// Uses the C library's sigaction (already linked on Unix); other platforms keep the default behaviour.
#[cfg(unix)]
mod interrupt {
    use std::sync::atomic::{AtomicBool, Ordering};

    static HIT: AtomicBool = AtomicBool::new(false);

    #[repr(C)]
    struct PollFd {
        fd: i32,
        events: i16,
        revents: i16,
    }

    extern "C" {
        fn signal(sig: i32, handler: extern "C" fn(i32)) -> usize;
        fn poll(fds: *mut PollFd, nfds: u64, timeout: i32) -> i32;
        fn read(fd: i32, buf: *mut u8, count: usize) -> isize;
    }

    /// One line from the terminal (without its newline), or None at end of input or after Ctrl+C.
    /// Raw reads, because Rust's stdin retries automatically when a signal interrupts it.
    pub fn read_line() -> Option<String> {
        let mut bytes: Vec<u8> = Vec::new();
        loop {
            if hit() {
                return None;
            }
            let mut pfd = PollFd {
                fd: 0,
                events: 1,
                revents: 0,
            }; // POLLIN
               // SAFETY: pfd is one valid pollfd.
            let ready = unsafe { poll(&mut pfd, 1, -1) };
            if ready < 0 {
                continue; // interrupted by a signal (checked at the top) or a transient error
            }
            let mut b = [0u8; 1];
            // SAFETY: b is one writable byte.
            let n = unsafe { read(0, b.as_mut_ptr(), 1) };
            if n < 0 {
                continue;
            }
            if n == 0 {
                return if bytes.is_empty() {
                    None
                } else {
                    Some(String::from_utf8_lossy(&bytes).into_owned())
                };
            }
            if b[0] == b'\n' {
                if bytes.last() == Some(&b'\r') {
                    bytes.pop();
                }
                return Some(String::from_utf8_lossy(&bytes).into_owned());
            }
            bytes.push(b[0]);
        }
    }

    extern "C" fn on_sigint(_: i32) {
        HIT.store(true, Ordering::SeqCst);
    }

    /// Call once, from the interactive loop only (servers keep the default Ctrl+C).
    pub fn install() {
        // The C library's signal(): on Linux its handler does not restart poll(), so a waiting
        // poll returns with EINTR and the reader sees the flag. Avoids depending on the
        // platform-specific layout of struct sigaction.
        // SAFETY: on_sigint only stores to an atomic, which is async-signal-safe.
        unsafe {
            signal(2, on_sigint);
        }
    }

    pub fn hit() -> bool {
        HIT.load(Ordering::SeqCst)
    }
}

#[cfg(not(unix))]
mod interrupt {
    pub fn install() {}
    pub fn hit() -> bool {
        false
    }
    pub fn read_line() -> Option<String> {
        crate::read_line(&mut std::io::stdin().lock())
    }
}

fn read_line(input: &mut impl BufRead) -> Option<String> {
    let mut s = String::new();
    match input.read_line(&mut s) {
        Ok(0) | Err(_) => None,
        Ok(_) => Some(s.trim_end_matches(['\n', '\r']).to_string()),
    }
}

fn print_map(j: &Journal) {
    let m = report::map_view(&j.session);
    let join = |v: Vec<String>| {
        if v.is_empty() {
            "-".to_string()
        } else {
            v.join(", ")
        }
    };
    println!("\nReflection Map (drawn only from what you wrote)");
    println!(
        "  You kept coming back to: {}",
        join(m.top.iter().map(|(c, n)| format!("{c} ({n})")).collect())
    );
    println!(
        "  Threads left open:       {}",
        join(m.open.iter().map(|(c, _, _)| c.clone()).collect())
    );
    for (title, items) in [
        ("Where you hedged", &m.hedged),
        ("Where you spoke in absolutes", &m.absolute),
        ("Questions you asked", &m.questions),
    ] {
        println!("  {title}:");
        if items.is_empty() {
            println!("    - -");
        }
        for i in items {
            println!("    - {i}");
        }
    }
    println!();
}

fn int(v: &Json, k: &str) -> i64 {
    v.get(k).and_then(Json::as_i64).unwrap_or(0)
}

fn print_analytics(j: &Journal) {
    if !j.settings.get("analytics_mode") {
        println!("Session insights are off. Turn them on with: /set analytics_mode on");
        return;
    }
    let a = report::analytics(&j.session);
    let s = a.get("summary").cloned().unwrap_or(Json::Null);
    println!(
        "\nThis session: {} entries, {} words, {} ideas, {}% of mentions returned to an earlier idea, {} open threads.",
        int(&s, "turns"),
        int(&s, "words"),
        int(&s, "unique_concepts"),
        int(&s, "revisit_rate_pct"),
        int(&s, "open_threads")
    );
    println!(
        "Hedging per 100 words: {} early -> {} later.",
        int(&s, "hedges_per_100_words_first_half"),
        int(&s, "hedges_per_100_words_second_half")
    );
    println!("Which kinds of questions drew you out (average words in your next entry):");
    for f in a
        .get("families")
        .and_then(Json::as_array)
        .into_iter()
        .flatten()
    {
        println!(
            "  {:<20} used {:>2}  next-entry words {:>3}  stalls {}%",
            f.get("family").and_then(Json::as_str).unwrap_or(""),
            int(f, "uses"),
            int(f, "avg_next_words"),
            int(f, "stall_rate_pct")
        );
    }
    println!();
}

fn print_settings(settings: &storage::Settings, window: &str) {
    for (i, k) in storage::SETTING_KEYS.iter().enumerate() {
        println!(
            "  [{}] {:<19} {}: {}",
            if settings.0[i] { "on " } else { "off" },
            k,
            storage::SETTING_LABELS[i],
            storage::SETTING_HELP[i]
        );
    }
    println!(
        "  [{:>4}] context_window      {}: {}",
        window,
        storage::WINDOW_LABEL,
        storage::WINDOW_HELP
    );
}

fn badge_line(j: &Journal, t: &inkwell::engine::Turn) {
    let b = j.badge(t);
    if b != Json::Null {
        println!(
            "  (what Inkwell noticed: {}s before you finished, {} long pauses, length {}% of usual -> {}; this terminal build measures latency only)",
            int(&b, "pause_before_start_ms") / 1000,
            int(&b, "burst_pause_count"),
            int(&b, "length_vs_usual_pct"),
            b.get("state").and_then(Json::as_str).unwrap_or("").to_lowercase()
        );
    }
}

/// Read the answer to "Continue it? [Y/n]": (continue the unfinished session, first entry or None).
/// Only "n"/"no" starts fresh. Any other answer that is not yes/no is kept as the first entry of the
/// resumed session, so a sentence typed at the question is never lost.
fn resume_answer(answer: &str) -> (bool, Option<String>) {
    let a = answer.trim().to_lowercase();
    if a == "n" || a == "no" {
        return (false, None);
    }
    if a.is_empty() || a == "y" || a == "yes" {
        return (true, None);
    }
    (true, Some(answer.trim().to_string()))
}

fn interactive(j: &mut Journal, opener: &str, first_line: Option<String>) -> Result<(), String> {
    let mut first_line = first_line;
    let saved = if j.settings.get("auto_save_journal") {
        "autosaved after every reply"
    } else {
        "saved when you type /save"
    };
    println!(
        "Inkwell {} - {} mode. Your entry is {saved}. /help for commands.\n",
        inkwell::VERSION,
        mode_name(&j.session.mode)
    );
    println!("Inkwell: {opener}\n");
    interrupt::install();
    loop {
        let started = Instant::now();
        let line = if let Some(first) = first_line.take() {
            println!("> {first}");
            first
        } else {
            print!("> ");
            let _ = std::io::stdout().flush();
            match interrupt::read_line() {
                Some(l) => l,
                // end of input, or Ctrl+C: leave like /quit
                None => "/quit".into(),
            }
        };
        // Latency only: a line-mode terminal cannot see individual keys.
        let signals: Option<Signals> = j
            .settings
            .get("cadence_sensing")
            .then(|| [started.elapsed().as_millis() as i64, 0, 0, 0]);
        let text = line.trim();
        if text.is_empty() {
            continue;
        }
        if let Some(cmd_line) = text.strip_prefix('/') {
            let parts: Vec<&str> = cmd_line.split_whitespace().collect();
            let cmd = parts.first().map(|c| c.to_lowercase()).unwrap_or_default();
            let args = &parts[parts.len().min(1)..];
            match cmd.as_str() {
                "quit" | "exit" | "q" => {
                    let paths = if j.unsaved() && !j.settings.get("auto_save_journal") {
                        print!("Save before leaving? [Y/n] ");
                        let _ = std::io::stdout().flush();
                        let ans = interrupt::read_line().unwrap_or_else(|| "y".into());
                        j.close(ans.trim().to_lowercase() != "n")?
                    } else {
                        let save = !j.session.events.is_empty();
                        j.close(save)?
                    };
                    if let Some(p) = paths {
                        println!("Saved. Journal: {}", p["markdown"]);
                    }
                    println!("Take care.");
                    return Ok(());
                }
                "save" => {
                    let p = j.save()?;
                    println!("Saved (still writing). Journal: {}\n", p["markdown"]);
                }
                "help" => println!("{HELP}\n"),
                "mode" => {
                    let m = args
                        .first()
                        .map(|a| a.to_lowercase().replace('-', "_"))
                        .unwrap_or_default();
                    if !p::MODES.contains(&m.as_str()) {
                        println!("Modes: mirror (reflects back), feynman (test your understanding), flesh_out (develop an idea). Example: /mode feynman\n");
                        continue;
                    }
                    let o = j.set_mode(&m)?;
                    println!("{} mode.\nInkwell: {o}\n", mode_name(&m));
                }
                "map" => print_map(j),
                "settings" => {
                    println!();
                    print_settings(&j.settings, &j.session.window);
                    println!("\nChange one with: /set NAME on|off   or   /window 300|1000|open\n");
                }
                "set" => {
                    if args.len() != 2
                        || !storage::SETTING_KEYS.contains(&args[0])
                        || !["on", "off"].contains(&args[1])
                    {
                        println!("Usage: /set NAME on|off   (see /settings)\n");
                        continue;
                    }
                    j.set_setting(args[0], args[1] == "on")?;
                    println!("{} is now {}.\n", args[0], args[1]);
                }
                "window" => {
                    let w = args.first().map(|a| a.to_lowercase()).unwrap_or_default();
                    if !inkwell::window::WINDOWS.contains(&w.as_str()) {
                        println!(
                            "Context window is {}. {}\nUsage: /window 300|1000|open\n",
                            j.session.window,
                            storage::WINDOW_HELP
                        );
                        continue;
                    }
                    j.set_window(&w)?;
                    println!(
                        "Inkwell now looks at {}. Your journal still keeps every word.\n",
                        inkwell::window::window_label(&j.session.window)
                    );
                }
                "analytics" => print_analytics(j),
                "export" => {
                    let fmt = args.first().copied().unwrap_or("md");
                    let (name, body) = if fmt == "md" {
                        (
                            format!("inkwell-{}.md", j.id),
                            report::markdown(&j.session, &j.id, &j.created),
                        )
                    } else {
                        (format!("inkwell-{}.json", j.id), j.to_json().to_pretty())
                    };
                    std::fs::write(&name, body + "\n").map_err(|e| e.to_string())?; // code-cleaner: ignore[RS-TAINT-PATH] reviewed: j.id is checked against [0-9a-z-] in Journal::open / new
                    println!("Wrote {name}\n");
                }
                "new" => {
                    if !j.session.events.is_empty() {
                        j.close(true)?;
                    }
                    let mode = j.session.mode.clone();
                    println!("Inkwell: {}\n", j.start(&mode, None)?);
                }
                _ => println!("Unknown command. /help lists them.\n"),
            }
            continue;
        }
        let t = j.turn(text, signals)?;
        badge_line(j, &t);
        println!("Inkwell: {}\n", t.reply);
    }
}

fn run(args: Vec<String>) -> Result<i32, String> {
    let mut library: Option<String> = None;
    let mut rest = Vec::new();
    let mut it = args.into_iter();
    while let Some(a) = it.next() {
        match a.as_str() {
            "--library" => library = Some(it.next().ok_or("--library needs a path")?),
            "--version" | "-V" => {
                println!("inkwell-rs {}", inkwell::VERSION);
                return Ok(0);
            }
            "--help" | "-h" => {
                println!("Inkwell: a journal that asks back.\n{USAGE}");
                return Ok(0);
            }
            _ => rest.push(a),
        }
    }
    let lib = Library::load(library.as_deref())?;
    let cmd = rest.first().cloned().unwrap_or_default();
    let opt = |name: &str| {
        rest.iter()
            .position(|a| a == name)
            .and_then(|i| rest.get(i + 1))
            .cloned()
    };
    match cmd.as_str() {
        "replay" => {
            let path = rest.get(1).ok_or("replay needs a script path")?;
            let script =
                Json::parse(&std::fs::read_to_string(path).map_err(|e| format!("{path}: {e}"))?)?;
            println!("{}", inkwell::replay_script(&lib, &script)?.to_compact());
            Ok(0)
        }
        "policy-table" => {
            // stdin: {"cadence": [[8 ints]], "guard": [[5]], "policy": [[13]], "pick": [[r, n]], "gate": [[5]]}
            // stdout: the same keys with one result per row (used by scrawl/check_scrawl.py)
            let mut input = String::new();
            std::io::Read::read_to_string(&mut std::io::stdin(), &mut input)
                .map_err(|e| e.to_string())?;
            let data = Json::parse(&input)?;
            let rows = |k: &str| -> Vec<Vec<i64>> {
                data.get(k)
                    .and_then(Json::as_array)
                    .map(|a| {
                        a.iter()
                            .map(|r| {
                                r.as_array()
                                    .map(|x| x.iter().filter_map(Json::as_i64).collect())
                                    .unwrap_or_default()
                            })
                            .collect()
                    })
                    .unwrap_or_default()
            };
            let mut out = Vec::new();
            out.push((
                "cadence",
                Json::ints(
                    &rows("cadence")
                        .iter()
                        .filter(|r| r.len() == 8)
                        .map(|r| {
                            p::classify_cadence(r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7])
                        })
                        .collect::<Vec<_>>(),
                ),
            ));
            out.push((
                "guard",
                Json::ints(
                    &rows("guard")
                        .iter()
                        .filter(|r| r.len() == 5)
                        .map(|r| p::fatigue_guard(r[0], r[1], r[2], r[3], r[4]))
                        .collect::<Vec<_>>(),
                ),
            ));
            out.push((
                "policy",
                Json::ints(
                    &rows("policy")
                        .iter()
                        .filter(|r| r.len() == 13)
                        .map(|r| {
                            let mut v = [0i64; 12];
                            v.copy_from_slice(&r[..12]);
                            p::move_policy(&v, r[12])
                        })
                        .collect::<Vec<_>>(),
                ),
            ));
            out.push((
                "gate",
                Json::ints(
                    &rows("gate")
                        .iter()
                        .filter(|r| r.len() == 5)
                        .map(|r| p::thread_gate(r[0], r[1], r[2], r[3], r[4]))
                        .collect::<Vec<_>>(),
                ),
            ));
            out.push((
                "pick",
                Json::ints(
                    &rows("pick")
                        .iter()
                        .filter(|r| r.len() == 2 && r[1] > 0)
                        .map(|r| p::pick_index(r[0], r[1]))
                        .collect::<Vec<_>>(),
                ),
            ));
            println!("{}", Json::obj(out).to_compact());
            Ok(0)
        }
        "library" => {
            println!(
                "{} move families, {} templates",
                lib.families.len(),
                lib.template_count()
            );
            for f in &lib.families {
                println!(
                    "  {:>2} {:<20} {:>3}  {}",
                    f.id,
                    f.key,
                    f.templates.len(),
                    f.purpose
                );
            }
            Ok(0)
        }
        "list" => {
            let s = storage::list_sessions();
            if s.is_empty() {
                println!("No saved sessions yet.");
            }
            for i in s {
                println!(
                    "{}  {:<6} {:>3} entries  {:<9} {}",
                    i.id, i.status, i.turns, i.mode, i.preview
                );
            }
            Ok(0)
        }
        "export" => {
            let id = rest.get(1).ok_or("export needs a session id")?;
            let mut j = Journal::new(lib, storage::load_settings());
            j.open(id)?;
            if opt("--format").as_deref() == Some("json") {
                println!("{}", j.to_json().to_pretty());
            } else {
                println!("{}", report::markdown(&j.session, &j.id, &j.created));
            }
            Ok(0)
        }
        "analytics" => {
            let store = storage::load_analytics_store();
            let fams = storage::aggregate_families(&store);
            if rest.iter().any(|a| a == "--csv") {
                print!("{}", report::families_csv(&fams));
            } else {
                let n = match store.get("sessions") {
                    Some(Json::Obj(o)) => o.len(),
                    _ => 0,
                };
                println!("{n} session(s) in {}", storage::analytics_path().display());
                for f in &fams {
                    println!(
                        "  {:<20} used {:>3}  next-entry words {:>3}  stalls {}%  flow {}%",
                        f.get("family").and_then(Json::as_str).unwrap_or(""),
                        int(f, "uses"),
                        int(f, "avg_next_words"),
                        int(f, "stall_rate_pct"),
                        int(f, "flow_rate_pct")
                    );
                }
            }
            Ok(0)
        }
        "settings" => {
            let mut s = storage::load_settings();
            if let Some(name) = rest.get(1) {
                let value = rest.get(2).map(String::as_str);
                if name == "context_window" {
                    match value {
                        Some(w) if inkwell::window::WINDOWS.contains(&w) => {
                            storage::save_window(w)?
                        }
                        _ => {
                            println!("Usage: inkwell-rs settings context_window 300|1000|open");
                            return Ok(2);
                        }
                    }
                } else {
                    if !storage::SETTING_KEYS.contains(&name.as_str())
                        || !matches!(value, Some("on") | Some("off"))
                    {
                        println!("Usage: inkwell-rs settings NAME on|off   or   inkwell-rs settings context_window 300|1000|open");
                        return Ok(2);
                    }
                    s.set(name, value == Some("on"))?;
                    storage::save_settings(&s).map_err(|e| e.to_string())?;
                }
            }
            print_settings(&s, &storage::load_window());
            Ok(0)
        }
        "serve" => {
            let port: u16 = opt("--port")
                .map(|p| p.parse().map_err(|_| "bad --port"))
                .transpose()?
                .unwrap_or(8766);
            let max = opt("--max-requests").and_then(|m| m.parse().ok());
            let mut j = Journal::new(lib, storage::load_settings());
            web::serve(&mut j, port, max).map_err(|e| e.to_string())?;
            if !j.session.events.is_empty() {
                let save = j.settings.get("auto_save_journal") || j.unsaved();
                j.close(save)?;
            }
            Ok(0)
        }
        "" | "new" | "open" => {
            let mut j = Journal::new(lib, storage::load_settings());
            let mut opener = j.session.opener.clone();
            if cmd == "open" {
                j.open(rest.get(1).ok_or("open needs a session id or path")?)?;
                opener = "Welcome back. Pick up wherever you like.".into();
            } else if cmd == "new" {
                opener = j.start(&opt("--mode").unwrap_or_else(|| "mirror".into()), None)?;
            } else {
                let mut first_line = None;
                if std::io::stdin().is_terminal() {
                    if let Some(last) = j.unfinished().first().cloned() {
                        print!("You have an unfinished entry from {} ({} entries). Continue it? [Y/n] ", last.updated.get(..16).unwrap_or("").replace('T', " "), last.turns);
                        let _ = std::io::stdout().flush();
                        let ans =
                            read_line(&mut std::io::stdin().lock()).unwrap_or_else(|| "n".into());
                        let (carry_on, first) = resume_answer(&ans);
                        first_line = first;
                        if carry_on {
                            j.open(&last.id)?;
                            opener = "Welcome back. Pick up wherever you like.".into();
                        }
                    }
                }
                interactive(&mut j, &opener, first_line)?;
                return Ok(0);
            }
            interactive(&mut j, &opener, None)?;
            Ok(0)
        }
        other => Err(format!("unknown command '{other}'\n{USAGE}")),
    }
}

fn main() {
    match run(std::env::args().skip(1).collect()) {
        Ok(code) => std::process::exit(code),
        Err(e) => {
            eprintln!("inkwell-rs: {e}");
            std::process::exit(1);
        }
    }
}
