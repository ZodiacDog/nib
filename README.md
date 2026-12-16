# Nib

**A journal that asks back.** You write; Nib answers with one short, thoughtful question or reflection,
in the spirit of ELIZA, and helps you notice the threads you keep coming back to. It runs entirely on
your own computer: no account, no internet, no AI calls. Every reply comes from a hand-written library
of 249 templates and a deterministic engine, so the same entries always get the same answers.

Created by **Michael L. McKnight (ML)**, ML Innovations Research Lab. Built with Korg (AI assistant) as
contributor. MIT licensed.

> **Formerly Inkwell.** This app was built under the name Inkwell. It was renamed **Nib** on
> December 16, 2026, because of the INKWELL AI trademark application and the crowding of that name.
> Journals saved under the old name are kept: the first time Nib runs, an old `~/.inkwell` folder is
> copied to `~/.nib`, and the browser page copies what it saved under the old name. The old folder is
> left as it was.

Nib is written four times, and the four versions behave identically: **Python**, **Rust**,
**TypeScript** (including a browser page that needs nothing installed) and **SCRAWL**, where every decision is
made by SCRAWL programs on the rosetta VM. Pick whichever suits you.

![Nib terminal demo: it asks back, a mode switch, the context window, save and resume](docs/demo/nib-demo.gif)

See it in action: [docs/DEMO.md](docs/DEMO.md), with screenshots of the browser page.

## What it does

- **Three listening modes**, switchable at any time: *Mirror* (reflects you back), *Feynman* (asks you to
  explain it simply) and *Flesh Out* (helps grow an idea).
- **Reflection Map.** The concepts you keep returning to, the threads you dropped, and what connects them.
- **Context window.** Choose how much recent writing Nib pays attention to: about **300 words**, about
  **1,000 words** (the default), or **Open** (everything in this session). Your saved journal always keeps
  every word; the window changes only what Nib looks at when it chooses a question.
- **Save anytime.** Saving is crash-safe, there is an optional autosave after every reply, and an unfinished
  session is offered for resuming next time. Export to Markdown or JSON.
- **Private, opt-in extras (all off by default).** *Cadence sensing* notices how you type (pauses, speed and
  corrections) and can gently change pace. *Analytics* keeps a summary of your sessions on this computer only.

## Run it

Your journal lives in `~/.nib` (set `NIB_HOME` to use another folder). The Python, Rust and
TypeScript command-line versions share that folder and file format. A session started in one can be continued
or exported in another.

### Python (3.10+)

Open a terminal in the Nib folder. Nothing needs installing if you use the second line:

```bash
python3 -m venv .venv && . .venv/bin/activate && pip install -e .   # optional: adds the "nib" command
PYTHONPATH=python python3 -m nib                                # no install: start the journal
```

Once installed, the commands are:

```bash
nib                        # the journal in your terminal (offers to resume an unfinished session)
nib serve                  # the web journal on 127.0.0.1, opens your browser
nib new --mode feynman     # modes: mirror, feynman, flesh_out
nib list                   # saved sessions (then: nib open ID, nib export ID --format md)
nib analytics --csv        # saved session insights, if you turned Analytics on
nib settings context_window open      # 300, 1000 or open
```

On macOS and Linux, `python3` is the command; on Windows use `py` instead, and `set PYTHONPATH=python`.
Modern Linux and macOS Pythons refuse `pip install` outside a virtual environment, which is why the
install line creates `.venv` first.

### Rust (1.70+, zero dependencies)

```bash
cd rust && cargo build --release
./target/release/nib-rs                 # terminal journal
./target/release/nib-rs serve           # web journal on 127.0.0.1
./target/release/nib-rs settings context_window 300
```

### TypeScript (Node 22.18+)

```bash
cd ts && npm ci
node src/node/cli.ts                        # terminal journal
node src/node/cli.ts serve                  # web journal on 127.0.0.1
```

**No install at all:** open `ts/standalone/nib.html` in any modern browser. It is one self-contained file,
makes no network requests, and keeps your journal in the browser's own storage. It autosaves after every
reply and offers to resume on your next visit. **Save** (or Ctrl+S / Cmd+S) also downloads the session as a
file, and **Open a saved file** loads one back.

### SCRAWL edition

Needs the SCRAWL v1.4.0 `rosetta` VM
([release](https://github.com/ZodiacDog/SCRAWL-v1.1/releases/tag/v1.4.0)) on your PATH or in `ROSETTA`.

```bash
ROSETTA=/path/to/rosetta python3 scrawl/nib_scrawl.py           # terminal journal, decided on the VM
python3 scrawl/check_scrawl.py --rust rust/target/release/nib-rs --ts ts/src/node/cli.ts
```

### Commands inside the journal

Type normally to write. In any terminal version, `/help` lists the commands: `/save`, `/mode NAME`,
`/window 300|1000|open`, `/map`, `/settings`, `/set NAME on|off`, `/analytics`, `/export md|json`,
`/new` and `/quit`. The web versions have the same controls as buttons and a Settings drawer.

When you come back to an unfinished session, Nib asks "Continue it? [Y/n]". Enter or `y` continues,
`n` starts fresh. If you type your next sentence there instead, Nib continues the session and keeps
that sentence as your next entry. Ctrl+C leaves the same way `/quit` does, in all four terminal versions.

## How we know the four versions agree

```bash
python3 scripts/parity.py        # set ROSETTA to include the SCRAWL edition
```

This runs three checks. All of them pass as of December 16, 2026:

1. **Replay.** 17 scripted sessions (946 turns, including mode and window changes, Unicode edge cases and
   fuzzed sessions) are replayed by Python, Rust, TypeScript and the SCRAWL edition. Each must equal the golden
   record in `parity/golden`. **17/17 in all four.**
2. **Decision tables.** The five SCRAWL programs run on the rosetta VM over 12,503 test inputs, and each answer
   is compared with Python, Rust and TypeScript. **12,503/12,503 agree four ways.**
3. **Interop.** A session written by each terminal version (with window and mode changes) is exported by all
   three. **The Markdown and JSON exports are identical** (except the JSON's "exported by" and time stamps).

Each version also has its own tests: Python 76 (also run on Python 3.10), Rust 19 and TypeScript 39. The
TypeScript tests drive the standalone page in headless Chrome. ruff, mypy --strict, clippy -D warnings and
tsc --strict are all clean. GitHub Actions (`.github/workflows/ci.yml`) runs all of it.

## Layout

| Path | What |
|---|---|
| `library/prompts.json` | the shared template library (12 families, 249 templates) |
| `docs/SPEC.md` | the engine spec that all four versions implement |
| `python/nib`, `tests/` | Python engine, CLI, web server, tests |
| `rust/` | Rust crate (`nib-rs`) |
| `ts/` | TypeScript engine, Node CLI and server, browser page (`ts/standalone/nib.html`) |
| `web/` | the web UI shared by every server and the standalone page |
| `scrawl/` | the SCRAWL programs, compiled `.syn` frames, the SCRAWL edition and its VM checks |
| `parity/`, `scripts/parity.py` | parity sessions, golden records and the cross-language suite |
| `DESIGN_BLUEPRINT.md`, `BUILD_LOG.md` | the design and the build history with measured results |
| `docs/CODE_CLEANER.md` | the Code Cleaner audit and how each finding was handled |

## Limitations

- **Rust:** the terminal version measures typing cadence from reply time only, because Rust's standard
  library can't read single keypresses. It also writes session times in UTC rather than local time, because
  it has no time-zone database. Python and TypeScript read keypresses and use local time.
- **SCRAWL:** SCRAWL has no strings, so the SCRAWL edition's Python host reads the text, keeps the journal and
  the context-window index, and fills the templates. The SCRAWL programs make all five decisions: cadence
  state, wrap-up guard, next move, template choice and thread gate. Replaying the 946 parity turns takes 13.3 s,
  against 1.1 s for Python. That is about 12 times slower, and still instant for a person typing.
- **Browser page:** your journal lives in that browser's storage, on that computer. Clearing site data erases it,
  so use Save to keep a file. Private windows may not keep anything between visits.
- **Not an AI and not therapy.** Nib matches patterns and asks questions. It doesn't understand what you
  write, and it isn't a substitute for professional help.
- **Rust and Ctrl+C:** the Rust terminal version catches Ctrl+C on Unix (Linux, macOS) so it can save before
  leaving. On Windows it keeps the default behaviour, and Ctrl+C ends it at once; with autosave on (the
  default) everything up to the last reply is already saved.
- **SCRAWL edition commands:** it runs the interactive journal and `replay`. Commands such as `list`,
  `export` and `settings` are run with the Python version, which shares the same journal folder.
- The CI workflow has been checked locally step by step but has not yet run on GitHub, because the repository
  hasn't been published.
