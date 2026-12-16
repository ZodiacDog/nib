# Nib — Build Log

A transparent, end-to-end record of **Nib** from its very first spark to final release.

---

## Entry 1 — The Original Spark (December 13, 2026, 11:51 AM CST)

**ML's opening prompt:**
> *"Lets build an 'ELIZA-like' system for user engagement meant to help in fleshing out thoughts and ideas. Imagine the difference in thinking about something VS thinking about something aloud while you have an interested party asking you about it and engaging while not trying to steer the conversation. This would allow users to reflect on how well they know a certain subject or how much they can flesh out an idea/thought organically. Maybe a kind of Diary/Journal that asks back. I think it could be genuinely useful and we could include a section documenting the entire build from this message to the final project."*

### Initial Design Synthesis
- Identified the real gap between modern LLMs (which steer, lecture, and take over) and 1966 ELIZA (non-steering, but stateless and repetitive).
- Proposed a 100% local, offline, deterministic engine with concept/thread tracking, three listening modes (**Mirror**, **Feynman**, **Flesh-Out**), anti-repetition pacing, and an end-of-session **Reflection Map**.

---

## Entry 2 — Opt-In Cadence Sensing, Dual Interface & Naming (December 13, 2026, 12:00 PM CST)

**ML's additions:**
- **Interfaces:** Support **both** interactive CLI and local Web UI so users choose how they want to engage.
- **Opt-in Engagement & Cadence Sensing:** Analyze *how* the user engages (typing speed, edits/backspaces, pauses before responding) to fine-tune system responses—strictly opt-in via Settings, privacy-first, never spying or storing raw keystrokes.
- **Process:** Map the architecture out 100% first, save and review the blueprint, then build cleanly in resumable phases.

---

## Entry 3 — Name Locked ("Nib") & Opt-In Analytics Mode (December 13, 2026, 12:06 PM CST)

**ML's decisions:**
- **Name:** **Nib**.
- **Opt-in Analytics Mode:** Add a dedicated opt-in mode to inspect engagement data points and measures—both to help users improve the quality of their own reflection and to give ML concrete feedback on which conversational prompts work best when tuning Nib.
- **Milestone:** Complete blueprint saved at `DESIGN_BLUEPRINT.md` for final sign-off before Phase 1 implementation.

---

## Entry 4 — Blueprint Signed Off, Save-Anytime & Roadmap (December 13, 2026, 12:19 PM CST)

**ML's decisions:**
- Blueprint approved. Keep Nib user friendly and let users **save at any point**.
- **Text first, audio later.** Audio is the natural v2 step; v1 focuses on optimizing the text experience.
- **No video or visual persona.** ML's reasoning: video turns reflection into a conversation with another being and invites tangents. His example: *"...so when you think of- wait, did your shirt just change?"* — and an ELIZA-style system dutifully reflecting that back pulls the user away from their own thought.
- Added Sections 9 (User-Friendliness & Save-Anytime) and 10 (Roadmap & Scope Boundaries) to the blueprint.


---

## Entry 5 — Build Begins: Four Languages (December 13, 2026, 12:27 PM CST)

**ML's decisions (t308u–t310u):**
- Nib is to be **complete in Python, Rust and SCRAWL**, plus **one more language**. After a look at ELIZA's own language (MAD-SLIP, which today needs an emulated IBM 7094) and the most popular modern and classic languages, ML chose **TypeScript, for user ease**: the browser version can run with nothing to install.
- Build in resumable phases with a clean commit at the end of each: (1) library + Python, (2) Rust, (3) SCRAWL, (4) TypeScript, (5) parity suite, Code Cleaner, docs and CI. Nothing is pushed or published until ML approves.

---

## Entry 6 — Phase 1 Complete: Shared Library + Python (December 13, 2026, 12:54 PM CST)

**Shared library (`library/prompts.json`)**
- 12 move families, **249 hand-written templates** (20–29 per family), mode openers, and the full lexicon (stopwords, hedges, absolutes, contrasts, causes, fillers, pronoun reflections). Every build reads this one file.
- Prompts ask open questions using only the person's own words. None give advice or opinions.

**Engine contract (`docs/SPEC.md`)**
- Wrote the language-neutral specification first, so every port follows the same rules: ASCII-only lowercasing, a fixed word-character table, ordered marker scans, integer-only arithmetic, and FNV-1a seeded template choice. No clock or randomness touches a decision.
- Design choices made while building:
  - Questions are reflected as questions. If an entry asks something, Nib hands the question back ("What do you already suspect?") instead of mirroring it as a statement.
  - Anti-repetition: a template is never reused until every template that fits the moment has been used, and the same kind of move never comes twice in a row (except the plain "keep going" when nothing else applies).
  - The gentle wrap-up offer waits until at least turn 5 and then shows up at most once every 8 turns.
  - Slot text is lowercase, but "I" is always capitalized and replies start with a capital letter.

**Python (`python/nib/`, stdlib only)**
- The full 5-stage pipeline: analyzer (`text.py`), cadence classifier, fatigue guard and move policy (`policy.py`), library (`library.py`), engine (`engine.py`), and the Reflection Map, analytics and Markdown/CSV exports (`report.py`).
- Save anytime (`app.py`, `storage.py`): `/save` never ends a session. Autosave after every turn uses an atomic temp-file + fsync + rename. On launch Nib offers to resume an unfinished session. `nib open <id>` resumes any session by replaying its events, so concept and thread memory come back exactly.
- Privacy: cadence sensing, the badge and analytics all default **OFF**. When cadence sensing is off, signals are discarded before the engine sees them. Signals are cleaned to exactly four numbers. The analytics store holds numbers only, never words. The CLI's raw-terminal reader (`termios`) counts key timing and corrections but never keeps which key was pressed. On pipes or Windows it falls back to latency only.
- CLI: `nib` (offers resume), `new`, `open`, `list`, `serve`, `export`, `analytics [--csv]`, `settings`, `library`, `replay`. Slash commands: `/save /mode /map /settings /set /analytics /export /new /help /quit`.
- Web UI (`nib serve`): a stdlib server on 127.0.0.1 only, with a plain journal page (`web/`) shared by every build. It has a Save button and Ctrl+S, a mode menu, a Settings drawer with a one-sentence explanation beside every toggle, and Map, Insights, Sessions (Continue/New/Download) and Help panels. No avatar and no external requests. POSTs must carry `X-Nib: 1` and a localhost Host header, to block other sites and DNS rebinding.
- **Measured:** 58 pytest tests pass, including a real pseudo-terminal test of the raw reader and a real HTTP server test. Line+branch coverage is **94%**. `ruff` is clean, and `mypy --strict` is clean on 12 files.
- 13 scripted sessions (416 turns) are in `parity/sessions/`. Their Python decisions are committed as golden files in `parity/golden/` for the other builds to match.

---

## Entry 7 — Phase 2 Complete: Rust (December 13, 2026, 1:02 PM CST)

**Rust crate (`rust/`, zero dependencies, `nib-rs`)**
- A full port of the engine, following `docs/SPEC.md`:
  - `text.rs`: analyzer.
  - `policy.rs`: cadence classifier, fatigue guard, move policy and FNV-1a pick.
  - `library.rs`: the shared `prompts.json` is built into the binary, and `--library` or `NIB_LIBRARY` can override it.
  - `engine.rs`, `report.rs`: Reflection Map, analytics, Markdown and CSV.
  - `storage.rs`: atomic temp + fsync + rename writes, the same `~/.nib` layout, and the same session and analytics formats as Python.
  - `app.rs`: save-anytime, autosave and resume.
  - `web.rs`: a hand-written HTTP/1.1 server on 127.0.0.1 serving the same plain journal page, with the same Host and `X-Nib` guards and a 1 MB body limit.
  - `main.rs`: the same CLI commands and slash commands as Python.
- Because the crate has no dependencies, it includes its own small strict JSON reader and writer (`json.rs`), which handles surrogate pairs and compares objects order-free.
- **Parity on first build:** all 13 scripted sessions (416 turns) gave decisions, replies, Reflection Maps and analytics identical to the Python golden files.
- **Measured:** `cargo test` passes 16 tests (7 unit, 9 integration). The integration tests cover:
  - every golden session;
  - anti-repetition;
  - resume rebuilding memory;
  - privacy defaults (signals dropped when cadence is off, analytics hold no words);
  - save-anytime;
  - every web route plus a real socket;
  - the CLI binary end to end.
- `cargo clippy --all-targets -- -D warnings` is clean. The release binary is 1.1 MB.
- **Honest limits:**
  - The Rust CLI measures cadence as **latency only** (time from prompt to Enter), because a line-mode terminal cannot see individual keys without platform-specific raw-mode code. The Python CLI and the web page measure full key timing.
  - Rust timestamps and session ids are in UTC, because `std` has no local time zone.

---

## Entry 8 — Phase 3 Complete: SCRAWL v1.4.0 (`rosetta`) (December 13, 2026, 1:05 PM CST)

**What "Nib in SCRAWL" honestly means.** SCRAWL is a register machine. It has integers, labels, countdown loops and compare-and-swap, but no strings and no subtraction. So the parts of Nib that read and write text can't be expressed in it: tokenizing, filling templates and saving files. That follows the same split KEYSTONE13 used. Every integer decision that steers the conversation is written in SCRAWL and runs on the real rosetta 1.4.0 VM:

| Program | What it decides | Size |
|---|---|---|
| `scrawl/cadence_classifier.scrawl` | opt-in cadence state (NEUTRAL/FLOW/FRICTION/HESITATION/FATIGUE) | 117 instructions, 945-byte frame |
| `scrawl/fatigue_guard.scrawl` | whether to offer a gentle wrap-up | 58 instructions, 472-byte frame |
| `scrawl/move_policy.scrawl` | the next move family (all three modes and the no-repeat rule) | 133 instructions, 1,129-byte frame |
| `scrawl/template_pick.scrawl` | which template: r mod n by repeated subtraction | 13 instructions, 105-byte frame |

- Comparisons are countdown loops. The last move is decoded into flags by a chain of `loop` steps, and mode and cadence are decoded the same way. Compiled SYNAPSE frames are committed in `scrawl/frames/`.
- **Nib, SCRAWL edition** (`scrawl/nib_scrawl.py`): a working journal (the same interactive commands, or `replay`) where a thin Python host reads the text and keeps the journal, and **every decision is made by the four SCRAWL programs on the VM**.

**Measured on the real rosetta 1.4.0 VM:**
- `scrawl/check_scrawl.py --rust …`: all 4 programs pass `rosetta check` with no notes. Each compiles, decompiles and recompiles to identical bytes and matches its committed frame. Each one's sample input yields its documented result.
- **12,167 / 12,167 table cases agree three ways (SCRAWL = Python = Rust):**
  - cadence: 1,050
  - guard: 2,000, the full boundary product
  - policy: 1,693
  - pick: 7,424, every r 0–255 × n 1–29
- **SCRAWL edition replay: 13 of 13 scripted sessions (416 turns) are identical** to the Python golden files: every move, template, reply, Reflection Map and analytics number.
- Added `nib-rs policy-table` for the three-way check, and a pluggable `Decider` in the Python engine, so the SCRAWL edition reuses the host without forking it.
- Python suite: 61 tests, including 3 that run the VM. ruff and mypy --strict are clean.

---

## Entry 9 — Phase 4 Complete: TypeScript (December 16, 2026)

**TypeScript (`ts/`)** runs on Node 22.18+ with no build step, because Node runs the `.ts` files directly. At run time it has no dependencies. `typescript` and `esbuild` are dev-only.
- `src/text.ts`, `policy.ts`, `library.ts`, `engine.ts`, `report.ts`: the engine, following `docs/SPEC.md`.
- `src/journal.ts`: save-anytime, autosave and resume, with pluggable storage.
- `src/api.ts`: the web API without HTTP. It gives the same answers as the Python and Rust servers.
- **Node CLI** (`node ts/src/node/cli.ts`, `npm run cli`): the same commands and slash commands as the other builds. It uses the same `~/.nib` files, written with atomic temp + fsync + rename, so any build can open a session that this one saved. `serve` runs the shared web page on 127.0.0.1 with the same Host, `X-Nib` and 1 MB guards. On a terminal, opt-in cadence uses key timing from readline keypress events and never records which key. On a pipe it measures latency only.
- **No-install browser page** (`ts/standalone/nib.html`): one self-contained file with the page, styles, `web/ui.js`, the engine and the library. Open it from disk and start writing. It makes no network requests.
  - Autosave after every reply goes to the browser's localStorage.
  - **Save** and **Ctrl+S** save to localStorage and also download the session `.json`.
  - On the next visit the page offers to resume an unfinished session.
  - Sessions > **Open a saved file** loads a downloaded file, or one saved by another build.
  - If localStorage is blocked, the page keeps the session in memory for that visit, and Save still downloads the file.
  - `npm run build:web` rebuilds the file. `--check` fails if the committed copy is out of date.
- Kept two edits that were uncommitted from the paused session, after checking each:
  - `python/nib/text.py`: an empty lexicon phrase never matches. Before, it matched without advancing, so the scan looped forever. Rust already had this guard, and TypeScript now has it too.
  - `web/ui.js`: the "Open a saved file" button, shown only when the backend can import a file (the browser build). Save now also triggers a download when the backend returns one.
- **Measured:** 29 of 29 `node --test` tests pass:
  - 14 golden parity checks. All 13 scripted sessions (416 turns) are identical to the Python golden files.
  - The engine checks.
  - The CLI end to end through a real child process with piped input.
  - The server over real HTTP.
  - The browser backend.
  - A **real headless Chrome run of the standalone file**: write an entry, see the reply, confirm autosave to localStorage, press Ctrl+S and get the downloaded `.json`, reload, and resume.
- `tsc --strict` is clean. Python: 62 tests pass with the rosetta VM, and ruff and mypy --strict are clean.



---

## Entry 10 — Adjustable Context Window (December 16, 2026)

**ML's idea:** let the user choose how much of their recent writing Nib looks at. The options are **300 words**, **1,000 words** (the default) or **Open**. ML's rules:
- The window limits only what the engine *looks at*. The saved journal always stays complete.
- Open means the current session only, never past entries.
- In Open, recent text weighs more, and an older thread resurfaces only when the user's recent text touches it again.
- Index incrementally, so there is no performance hit.
- Count words identically in all four languages.

**How it works** (`docs/SPEC.md` §2a, `DESIGN_BLUEPRINT.md` §11):
- A word is one token from the shared analyzer. An entry is in view when any of its words falls inside the last N words.
- The view is a sliding index. Each entry is added once and evicted once, and each concept keeps a queue of the entries in view that mention it.
- In 300 and 1,000, ideas, callbacks and the Reflection Map see only the entries in view.
- In Open they see the whole session:
  - A concept's score is its mentions plus its mentions in the last 1,000 words, so recent words count double.
  - A callback candidate must have been touched by recent text.
  - A thread already brought back can come back again once the user mentions it again.
- The complete session record still feeds the journal, the exports and analytics. Analytics' `unique_concepts` counts the whole session, and `open_threads` counts what the window sees.
- Changing the window mid-session is saved as a `window` event, and the session file gains `start_window` and `window`. Resume therefore replays the change exactly, and files without these fields open with the 1,000-word default.
- Where to change it, each with the same one-sentence explanation:
  - the Settings drawer of every web UI (a select);
  - `/window 300|1000|open` in all three CLIs and the SCRAWL edition;
  - `nib settings context_window …`.
- **SCRAWL:** a new program, `scrawl/thread_gate.scrawl` (17 instructions, 142-byte frame), decides on the rosetta VM whether each concept may come back as a thread. Counting words needs text, so the SCRAWL edition's Python host keeps the window index.

**Measured:**
- All 13 earlier scripted sessions are under 1,000 words. With the new default, their decisions, replies and analytics are unchanged. Their golden files gained only the map's new `"window"` field.
- 4 new parity sessions: `window_300`, `window_1000_long`, `window_open`, and `window_switching`, which changes 300 → open → 1000 → 300 mid-session. That makes 530 more turns, and 17 sessions and 946 turns in total.
  - **Python, Rust, TypeScript and the SCRAWL edition give identical results on all 17**, the Rust and TypeScript ports on their first run.
- The window changes behavior. The same long scripts under different windows chose a different dropped thread on 27–121 turns and wrote a different reply on 0–20 turns, per pair of windows.
- SCRAWL table check: **12,503 / 12,503 cases agree three ways** (SCRAWL = Python = Rust). That includes the 336 `thread_gate` cases, and all 5 programs pass `rosetta check` and round-trip their frames.
- The incremental index equals the from-scratch definition at every step over 400 random entries for both 300 and 1,000. This is tested in Python, Rust and TypeScript.
- Speed, Python, 2,000-turn session (`parity/bench_window.py`, median of 3):

  | Engine | ms per turn |
  |---|---|
  | 300 | 0.253 |
  | 1,000 | 0.229 |
  | Open | 0.239 |
  | before the window existed | 0.217 |

  The window adds about 0.01–0.04 ms per turn, which is a fraction of a millisecond and does not grow with session length.
- Tests:
  - Python: 75 pass. ruff and mypy --strict are clean.
  - Rust: 18 pass. Clippy is clean with `-D warnings`.
  - TypeScript: 38 pass, including headless Chrome changing the window in Settings. `tsc --strict` is clean.


## Entry 11 — Phase 5 Complete: Cross-Language Parity Suite, Code Cleaner, README, CI (December 16, 2026)

**Built:**
- **`scripts/parity.py`, one command for all four languages.** It runs three checks:
  - *Replay:* every parity session through Python, Rust, TypeScript and the SCRAWL edition, compared against the golden records.
  - *Tables:* the five SCRAWL programs on the rosetta VM over their full test domains, compared with Python, Rust and TypeScript. TypeScript gained a `policy-table` command and `check_scrawl.py` gained `--ts`, so the table check is now four-way.
  - *Interop:* a session written by each CLI, with `/window` and `/mode` changes, is exported by all three.

  Any build that is missing is reported as not run, never counted as a pass.
- **Code Cleaner 2.0.0 pass.** Findings and decisions are in `docs/CODE_CLEANER.md`.
  - **Real bug fixed:** Python and Rust `Journal.open` trusted the session id inside a file. `/export` and autosave name files after that id, so a crafted file could write outside the journal folders. Both now reject any id that isn't `[0-9a-z-]`, as TypeScript already did, with a test in all three.
- **Bug found by the parity suite:** the TypeScript CLI exited before a piped stdout drained, so a replay over 64 KiB came out cut off. It now exits after the drain.
- `README.md`: what Nib is, how to run each version, how parity is proven, the layout, and the limitations.
- `.github/workflows/ci.yml` has four jobs:
  - Python on 3.10 and 3.13: pytest, ruff, mypy.
  - Rust: test, clippy -D warnings.
  - TypeScript: npm ci, tsc, standalone page check, tests including headless Chrome.
  - Parity: rosetta v1.4.0 release binary with a pinned SHA-256, then `scripts/parity.py`.
- mypy --strict now also covers `scripts/` and `parity/`. One existing type error in `bench_window.py` was fixed.

**Measured (`python3 scripts/parity.py`, with ROSETTA set):**
- Replay: **17/17 sessions (946 turns) match golden in Python, Rust, TypeScript and the SCRAWL edition.** Time per build:

  | Build | Time |
  |---|---|
  | Rust | 0.07 s |
  | Python | 1.1 s |
  | TypeScript | 2.4 s |
  | SCRAWL | 13.2 s |

- Tables: **12,503/12,503 VM cases agree four ways** (SCRAWL = Python = Rust = TypeScript):

  | Program | Cases |
  |---|---|
  | cadence | 1,050 |
  | guard | 2,000 |
  | policy | 1,693 |
  | pick | 7,424 |
  | thread gate | 336 |

- Interop: for sessions written by each of the three CLIs, **all three builds produce identical Markdown and JSON exports.** The JSON's `app` and `updated` stamps are the exception, because they record which build exported the file and when.
- Code Cleaner:
  - hunt went from 3 proven / 140 warnings to **0 proven** (3 reviewed path reads suppressed inline, with the reason on the line) / 142 warnings. The warnings are SCRAWL countdown-loop idioms covered by the VM tables, and command-dispatcher complexity.
  - analyze went from 628 to 593 issues (23 high, 54 medium, 516 low). Every high is triaged in `docs/CODE_CLEANER.md`.
- Tests:
  - Python: **76 pass** on 3.13 and on 3.10.22. ruff, and mypy --strict over 18 files, are clean.
  - Rust: **19 pass**, and clippy -D warnings is clean.
  - TypeScript: **39 pass**, and tsc --strict is clean. The standalone page is 96,198 bytes and up to date.
- The CI steps were replayed locally in a clean copy of the tree (fresh venv, `npm ci`, rosetta downloaded and checksum-verified), and all passed. The workflow has not run on GitHub, because nothing has been pushed.

## Entry 12 — Release-readiness pass (December 16, 2026)

**Checked:** a clean export of HEAD (`git archive`) built and tested from scratch; the cross-language parity
suite; manual smoke tests of the Python, Rust, TypeScript and SCRAWL terminal journals on a pseudo-terminal,
the three local web servers, and the standalone page in headless Chrome; rustfmt, clippy and Code Cleaner;
the README quickstarts as written; LICENSE, AUTHORS, CHANGELOG and CI.

**Fixed:**
- Resume question "Continue it? [Y/n]": a sentence typed there was discarded in Python, Rust and TypeScript.
  Only `n`/`no` now starts fresh; any other non-yes/no answer continues the session and is kept as the next entry.
- The SCRAWL edition never offered to resume an unfinished session. It now does, using the same rule.
- Ctrl+C: TypeScript printed `nib-ts: readline was closed` (exit 1) and, with autosave off, lost entries
  since the last `/save`. Rust died on SIGINT with the same loss when autosave was off. Both now leave like
  `/quit`. Rust installs a SIGINT flag through the C library `signal()` and reads the terminal with `poll()`
  and `read()`, because Rust's stdin retries interrupted reads.
- rustfmt: the Rust sources were not formatted (165 places). They are now formatted, `cargo fmt --check` is
  clean, and CI runs it. One reviewed Code Cleaner suppression moved onto its line with `#[rustfmt::skip]`.
- README: `pip install -e .` fails on this and other modern systems outside a virtual environment
  ("externally managed"), and one line used `|` between commands as if it were a list. The quickstart now
  creates a `.venv` and shows the no-install command.
- Added `CHANGELOG.md`.

**Measured after the fixes:**
- Python 77 tests pass (3.13 and 3.10); Rust 19 pass, clippy `-D warnings` and `cargo fmt --check` clean;
  TypeScript 40 pass, `tsc --strict` clean; ruff and mypy --strict clean.
- Parity: 17/17 sessions in all four versions; 12,503/12,503 SCRAWL VM cases agree four ways; interop exports identical.
- Code Cleaner hunt: 0 proven bugs, 145 static warnings (was 142; the new CLI code adds complexity/length warnings).
  analyze: 615 issues (26 high, 65 medium, 524 low), up from 593. The 3 new high findings are the `unsafe` blocks
  of the Rust Ctrl+C handler (C library calls); the rest are the previously triaged complexity, test-spawn and
  false-positive findings.

---

## Entry 13 — Renamed from Inkwell to Nib (December 16, 2026)

**ML's request:**
> *"Make Inkwell Nib and correct all files/ docements. Make a demo. Lets keep thinking about 'Recipe' names."*

**Formerly Inkwell.** The app was renamed **Nib** on December 16, 2026, because of the INKWELL AI
trademark application and the crowding of that name. ML chose Nib.

- Every code identifier, command (`nib`, `nib-rs`, `nib-ts`, `scrawl/nib_scrawl.py`), package and crate
  name (`nib-journal`, because plain `nib` is taken on the registries), data folder (`~/.nib`,
  `$NIB_HOME`), file name (`ts/standalone/nib.html`), page title, document, CI setting and test now says Nib.
- Saved journals are not lost: an old `~/.inkwell` folder is copied to `~/.nib` the first time Nib runs
  (an existing `~/.nib` is never overwritten, and the old folder stays), `$INKWELL_HOME` and
  `$INKWELL_LIBRARY` still work, files with the old `inkwell-session/1`, `inkwell-analytics/1` and
  `inkwell-library/1` tags are still read, and the browser page copies old `inkwell:` localStorage
  entries. Migration tests were added in Python, Rust and TypeScript.
- The name Inkwell now appears only in these history notes and in the code that reads old saves.
