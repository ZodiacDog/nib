# Code Cleaner audit (Phase 5, December 16, 2026)

Tool: Code Cleaner 2.0.0. It ran over `python rust/src scrawl ts/src ts/test scripts parity tests web`.

```bash
code-cleaner hunt    python rust/src scrawl ts/src ts/test scripts parity tests web
code-cleaner analyze python rust/src scrawl ts/src ts/test scripts parity tests web --project-root . \
  --known-module inkwell --known-module make_sessions --known-module scrawl_vm \
  --known-module inkwell_scrawl --known-module check_scrawl
```

## Fixed

| Finding | What was wrong | Fix |
|---|---|---|
| RS-TAINT-PATH, `rust/src/main.rs` `/export` | `Journal::open` trusted the `id` inside a session file. `/export` and autosave build file names from that id, so a crafted file with `"id": "../../x"` could write outside the journal folders. Python had the same gap. TypeScript already checked. | Python `Journal.open` and Rust `Journal::open` now reject any id that isn't `[0-9a-z-]`. A test in each of the three languages covers it. |
| (found by the new parity suite) | The TypeScript CLI called `process.exit` straight after writing. When stdout was a pipe, output over 64 KiB was cut off, so a long `replay` printed broken JSON. | The CLI exits only after stdout drains. |
| mypy on `parity/bench_window.py` | One strict-mode type error in the benchmark script. | Fixed. mypy --strict now covers `python/inkwell`, `scrawl`, `parity` and `scripts`, and is clean. |

## Before and after

| | Before | After |
|---|---|---|
| hunt: files / functions | 45 / 395 | 46 / 403 |
| hunt: proven bugs | 3 | **0**. The three reviewed RS-TAINT-PATH lines below are suppressed inline, with the reason on the line. |
| hunt: static warnings | 140 | 142. The same kinds; the new parity script adds two. |
| analyze: issues | 628 | 593: 23 high, 54 medium, 516 low |

## Reviewed and left as they are

- **RS-TAINT-PATH (3, suppressed inline).**
  - `library.rs` and `storage.rs` read a path that you give on your own command line (`--library`, or `open some.json`). That is the feature.
  - `main.rs` `/export` writes `inkwell-<id>.md`, and the id is now checked as described above.
- **SC-SHADOWED-BRANCH / SC-UNREACHABLE / SC-CONFLICT-VERDICT (103, SCRAWL).** These come from how the
  programs are written, not from bugs.
  - SCRAWL compares numbers with countdown loops and reads inputs with compare-and-swap lines. The
    analyzer models every input as 0 or 1, so it sees "branches always taken" and "writes discarded" on those lines.
  - The programs are checked against their full input domains on the real VM instead: 12,503 cases, all agreeing with Python,
    Rust and TypeScript (`scrawl/check_scrawl.py`).
- **CLEAN-COMPLEXITY / CLEAN-LONG-FUNCTION (38), architecture/high-cyclomatic-complexity (15 high).** These are the
  command dispatchers (CLI `interactive`/`main`, web `route`), the engine's 5-stage `turn` and the UI wiring.
  Each is a flat `if/match` over commands that mirrors the other languages line for line. Splitting them would make
  cross-language review harder without removing any branches.
- **taint-command-injection (7 high).** These are in tests and in `check_scrawl.py`. They start this project's own binaries
  (`node`, `inkwell-rs`, Chrome) from paths in the test environment, with argument lists and never a shell.
- **syntax/unbalanced-braces (1, `ts/test/browser.test.ts`).** False positive: `tsc --strict` compiles the file and
  its tests pass. The flag comes from braces inside a string of page script that the test sends to Chrome.
- **PY-UNCHECKED-RETURN (1).** `os.replace` returns `None`; failures raise.
- **Low (516).** Mostly missing docstrings on small private helpers and test functions.

## Release-readiness pass (December 16, 2026)

After the fixes in BUILD_LOG Entry 12: hunt reports **0 proven bugs** and 145 static warnings; analyze reports
615 issues (26 high, 65 medium, 524 low). The three new high findings are `security/unsafe-block-detected` on the
Rust Ctrl+C handler in `rust/src/main.rs`. They are the `signal`, `poll` and `read` calls into the C library.
Each passes only a function pointer or pointers to local variables that live for the call, and the handler only
stores to an atomic. Reviewed and left as they are. rustfmt moved one reviewed suppression off its line; it was put
back with `#[rustfmt::skip]`.
