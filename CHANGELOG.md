# Changelog

All notable changes to Nib. Creator: Michael L. McKnight (ML), ML Innovations Research Lab.
Contributor: Korg (AI assistant).

## 1.0.0 - December 16, 2026

### Renamed
- **Formerly Inkwell.** The name changed to **Nib** on December 16, 2026, because of the INKWELL AI
  trademark application and the crowding of that name. Commands are now `nib`, `nib-rs`, `nib-ts` and
  `scrawl/nib_scrawl.py`; packages and the Rust crate are `nib-journal`; data lives in `~/.nib`
  (or `$NIB_HOME`).
- Old saves carry over: if `~/.nib` does not exist and `~/.inkwell` does, the old folder is copied to
  `~/.nib` (never overwriting an existing `~/.nib`). `$INKWELL_HOME` and `$INKWELL_LIBRARY` still work
  when the new variables are unset. Session, analytics and library files written with the old
  `inkwell-.../1` format tags are still read, and the browser page copies localStorage entries saved
  under the old `inkwell:` prefix to `nib:`.

First complete release, in four versions that give identical results: Python, Rust, TypeScript
(including a browser page that needs nothing installed) and SCRAWL.

### Added
- Journal engine with three listening modes (Mirror, Feynman, Flesh Out), a shared library of 249
  templates in 12 families, and the Reflection Map.
- Terminal journal, local web journal on 127.0.0.1, save anytime, autosave, resume of unfinished
  sessions, Markdown and JSON export.
- Opt-in cadence sensing and Analytics, both off by default and kept on this computer only.
- Context window (ML's idea): 300 words, 1,000 words (default) or Open. It limits only what Nib
  looks at; the saved journal always keeps every word.
- `scripts/parity.py`: replays 17 scripted sessions (946 turns) in all four versions, checks the five
  SCRAWL decision programs on the rosetta VM against Python, Rust and TypeScript (12,503 cases), and
  checks that sessions saved by one version export identically from the others.
- GitHub Actions workflow, README, Code Cleaner audit (`docs/CODE_CLEANER.md`).

### Fixed during the release-readiness pass
- Resume question: a sentence typed at "Continue it? [Y/n]" was thrown away (Python, Rust,
  TypeScript). It is now kept as the next entry of the resumed session.
- The SCRAWL edition never offered to resume an unfinished session. It now asks, like the others.
- Ctrl+C in the TypeScript terminal version printed "readline was closed" and, with autosave off,
  lost what was written since the last save. Ctrl+C in the Rust terminal version ended it at once
  with the same loss. Both now leave the way `/quit` does, saving or asking to save.
- Session ids read from a file are now checked in Python and Rust, so a crafted file cannot make an
  export write outside the journal folder (fixed in Phase 5).
- The TypeScript command line cut off piped output longer than 64 KiB (fixed in Phase 5).
