# Inkwell — Complete Design Blueprint (v1.0)

**Creator:** Michael L. McKnight (ML) / ML Innovations Research Lab  
**Contributor:** Korg (AI Assistant)  
**Date:** December 13, 2026  
**Status:** Signed off December 13, 2026 (BUILD_LOG Entry 4); amended December 16, 2026 (Section 11, context window; Section 8, Phases 4–5)

---

## 1. Vision & Core Principle

**Inkwell** is a local, offline, zero-LLM, ELIZA-inspired **journal that asks back**.

Most modern AI chats immediately try to solve, summarize, lecture, or steer the user toward the model's own conclusions. Classic 1966 ELIZA did the opposite—reflecting the user's words without steering—but had zero memory across turns, fell into repetitive stock loops, and couldn't follow a real train of thought.

**Inkwell** bridges that gap:
- **Never steers, never lectures, never invents answers.** Every question and reflection is grounded strictly in what the user actually wrote.
- **100% local, offline, deterministic, and zero-API-cost.** Runs anywhere with zero external AI calls and zero cloud telemetry.
- **Attentive across turns and sessions.** Tracks concepts, claims, hedging vs. conviction language, contradictions, and dropped threads.
- **Opt-in engagement cadence & analytics.** Optionally reads *how* the user is engaging (flow, hesitation, editing friction, fatigue) using aggregate-only local signals—never raw keystroke logs—and offers an opt-in Analytics mode so users (and ML) can inspect engagement patterns and tune the conversational library.
- **Full multi-language parity:** Built completely in **Python**, **Rust**, and **SCRAWL v1.4.0 (`rosetta`)**, with both an **interactive CLI** and a **local zero-dependency Web UI** so users choose how they want to engage.

---

## 2. User-Selectable Interfaces

Users choose their preferred interface at launch; both share the exact same engine, session format, settings, and analytics store:

1. **Interactive CLI (`inkwell` / `inkwell-rs`):**
   - Clean terminal journaling loop with slash commands (`/mode`, `/settings`, `/analytics`, `/map`, `/export`, `/save`, `/help`, `/quit`).
   - Optional raw-TTY cadence measurement (opt-in only) with graceful fallback to latency-only on pipes or unsupported terminals.
   - Scriptable / batch JSON-lines mode (`--json`) for automated testing and cross-language parity verification.
2. **Local Web UI (`inkwell serve` / `inkwell-rs serve`):**
   - Served on `127.0.0.1` (localhost-only, zero external CDNs, zero external fonts, zero network requests).
   - Clean distraction-free journal view, mode switcher, Settings drawer (with explicit opt-in toggles for Cadence Sensing and Analytics Mode), live optional "What Inkwell Sees" transparency badge, Reflection Map panel, and Analytics Dashboard view.

---

## 3. Listening Modes (User-Selectable Anytime)

| Mode | Purpose | Behavioral Style |
|---|---|---|
| **Mirror** *(default)* | Non-directive journaling & emotional/cognitive unpacking | Reflects key phrases, highlights tensions, asks open low-pressure questions |
| **Feynman** | Self-testing depth of understanding on a subject | Probes definitions, edge cases, causal links, and plain-language restatements without lecturing |
| **Flesh-Out** | Developing an idea, design, story, or thesis organically | Explores missing pieces, unstated assumptions, tradeoffs, and unexplored branches |
| **Analytics** *(opt-in view/mode)* | Reviewing engagement & prompt-effectiveness metrics | Displays per-turn, per-session, and cross-session data points, flow/friction curves, and library effectiveness |

---

## 4. Core Architecture

```
                         ┌───────────────────────────┐
                         │  User Input + Opt-In      │
                         │  Aggregate Cadence Signals│
                         └─────────────┬─────────────┘
                                       ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 1. TEXT & DISCOURSE ANALYZER (Python + Rust, 100% deterministic)        │
│    • Tokenizer, stopword filter, noun/phrase & entity extraction        │
│    • Pronoun reflection rules (I/me/my -> you/your, etc.)               │
│    • Discourse markers: hedging ("maybe", "I guess"), absolutes         │
│      ("always", "never"), causality ("because", "so"), contrast         │
│      ("but", "however"), questions, self-contradiction cues             │
│    • Concept & Thread Graph: recurring terms, novelty score, dropped    │
│      threads (mentioned >=2 turns ago, not revisited)                   │
└──────────────────────────────────────┬──────────────────────────────────┘
                                       ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 2. OPT-IN CADENCE CLASSIFIER (Default OFF; Aggregate-Only, Local-Only)  │
│    Inputs (per turn, computed in memory, raw keys discarded immediately)│
│    • pause_before_start_ms  (time from prompt to first keystroke)       │
│    • typing_wpm             (effective words per minute)                │
│    • edit_ratio             (backspaces+deletes / total keystrokes)     │
│    • burst_pause_count      (mid-thought pauses > 2.5s)                 │
│    • length_delta           (word count vs. rolling session median)     │
│    Output: CadenceState ∈ { NEUTRAL, FLOW, FRICTION, HESITATION,        │
│                             FATIGUE }                                   │
└──────────────────────────────────────┬──────────────────────────────────┘
                                       ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 3. DIALOGUE MOVE POLICY ENGINE (Python + Rust + SCRAWL v1.4.0 Parity)   │
│    Deterministic policy taking integer feature vector:                  │
│    (mode_id, cadence_state, word_count_bucket, has_hedging,             │
│     has_absolute, has_contrast, has_dropped_thread, has_question,       │
│     turn_index, last_move_id, repeat_guard_mask)                        │
│    Outputs exact MoveFamily + Intensity:                                │
│    • LIGHT_CONTINUATION  ("Keep going.", "Say more about that.")        │
│    • REFLECT_PHRASE      (ELIZA-style pronoun-reflected mirror)         │
│    • PROBE_ASSUMPTION    (hedging / absolute / unstated premise)        │
│    • BRIDGE_THREAD       (connects current thought to a dropped thread) │
│    • FEYNMAN_CLARIFY     (explain X simply / without jargon / example)  │
│    • FLESH_OUT_EDGE      (tradeoffs, boundaries, failure cases)         │
│    • EASE_FRICTION       (low-pressure invitation when edit_ratio high) │
│    • OFFER_PAUSE_MAP     (gentle wrap-up / Reflection Map on fatigue)   │
└──────────────────────────────────────┬──────────────────────────────────┘
                                       ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 4. EXTENSIVE CONVERSATIONAL LIBRARY & ANTI-REPETITION ENGINE            │
│    • 12+ structured Move Families × 15–25 handcrafted templates each    │
│      (200+ distinct, natural, non-robotic prompts—zero filler/cliché)   │
│    • Slot filling with extracted concepts, reflected spans, and         │
│      dropped thread anchors                                             │
│    • Cooldown ring buffer: never repeats a template within a session    │
│      and avoids back-to-back identical move families                    │
│    • Deterministic tie-breaking via session seed + turn index so        │
│      Python and Rust emit byte-identical responses for identical input  │
└──────────────────────────────────────┬──────────────────────────────────┘
                                       ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 5. JOURNAL STORAGE, REFLECTION MAP & OPT-IN ANALYTICS STORE             │
│    • Local Markdown (.md) + canonical JSON (.json) session exports      │
│    • End-of-session Reflection Map (extracted strictly from user text): │
│      top recurring concepts, unresolved threads, hedged claims,         │
│      absolute claims, and questions the user asked themselves           │
│    • Opt-in Analytics Engine (default OFF): per-turn metrics, session   │
│      trends, and Move-Family Effectiveness table (which prompt types    │
│      generated the deepest/highest-flow follow-up responses)            │
└─────────────────────────────────────────────────────────────────────────┘
```

---

## 5. Extensive Conversational Library Specification

The library is stored as a clean, inspectable, user-extensible data file (`library/prompts.json`) loaded identically by Python and Rust—so ML (or any user) can inspect, edit, or expand prompts without recompiling.

### Planned Move Families (Target: 220+ curated templates)
1. **Light Continuations** (for Flow state — stay out of the user's way)
2. **Phrase Reflections** (modernized pronoun-reflected ELIZA mirrors without stiff 1966 phrasing)
3. **Assumption & Hedging Probes** (triggered by *"maybe"*, *"I think"*, *"probably"*, *"sort of"*)
4. **Absolute & Boundary Probes** (triggered by *"always"*, *"never"*, *"everyone"*, *"impossible"*)
5. **Contrast & Tension Mirrors** (triggered by *"but"*, *"however"*, *"on the other hand"*, *"yet"*)
6. **Dropped-Thread Bridges** (reconnects an earlier concept the user moved past)
7. **Causal & Mechanism Probes** (triggered by *"because"*, *"therefore"*, *"leads to"*)
8. **Feynman Plain-Language Probes** (teach-back, analogy, concrete example, edge-case checks)
9. **Idea Flesh-Out Probes** (scope, tradeoffs, first step, failure modes, missing pieces)
10. **Friction-Easing Prompts** (triggered when opt-in `edit_ratio` is high — invites the rough, unedited thought)
11. **Hesitation Openers** (triggered when opt-in `pause_before_start_ms` is long — lowers the bar to reply)
12. **Fatigue / Natural Wrap-Up Prompts** (triggered when replies shrink sharply or session runs long)

---

## 6. Privacy-First Opt-In Settings & Analytics Specification

### Settings (stored locally in `~/.inkwell/config.json` or project-local path)
| Setting | Default | Behavior |
|---|---|---|
| `cadence_sensing` | **OFF** | When ON, computes 5 aggregate numeric signals per turn in memory (`pause_before_start_ms`, `typing_wpm`, `edit_ratio`, `burst_pause_count`, `length_delta`). Raw keystrokes are **never** stored, logged, or transmitted. |
| `show_cadence_badge` | **OFF** | When ON (with `cadence_sensing`), displays a live transparency readout of the exact numbers Inkwell sees on each turn. |
| `analytics_mode` | **OFF** | When ON, records per-turn and per-session aggregate metrics locally so users can inspect engagement quality and prompt effectiveness. |
| `auto_save_journal` | **ON** | Saves session transcripts locally as Markdown + JSON. |
| `context_window` | **1000** | How far back Inkwell looks: `300` words, `1000` words, or `open` (this whole session). Limits only what the engine looks at, never the saved journal. See Section 11. |

### Opt-In Analytics Metrics (What Users & ML Can Inspect)
1. **User Engagement Quality (self-reflection):**
   - Session depth score (rolling word count, concept density, thread revisit rate)
   - Flow vs. Friction timeline across turns (when cadence sensing is ON)
   - Hedging-to-conviction ratio over the session (did the thought get clearer as they talked it out?)
   - Open threads vs. resolved threads
2. **Prompt / Library Effectiveness (for tuning Inkwell):**
   - For each Move Family: average next-turn word count, average next-turn concept novelty, next-turn flow vs. friction rate, and stall rate (short or aborted replies).
   - Enables ML to see *objectively* which prompt families draw out rich thinking and which ones need rewriting!
3. **Exports:** Clean JSON, Markdown report, and CSV export of aggregate analytics (no raw keystroke data ever exists to export).

---

## 7. Multi-Language Parity & Quality Plan

Following ML's standing rules (real, functional code; no fantasy junk code; full Python + Rust + SCRAWL v1.4.0 parity; Code Cleaner audited):

- **Python (`python/inkwell/`):**
  - Pure Python 3.10+ stdlib-only core (zero third-party runtime dependencies), CLI (`inkwell`), local HTTP Web UI server (`http.server` on `127.0.0.1`), full test suite (`pytest`, coverage, `ruff`, `mypy --strict`).
- **Rust (`rust/`):**
  - Zero-dependency Rust crate (`lib` + `inkwell-rs` CLI + local HTTP Web UI server), passing `cargo test`, `cargo clippy --all-targets -- -D warnings`, and `cargo build --release`.
- **SCRAWL v1.4.0 (`scrawl/`):**
  - Deterministic dialogue-move policy engine (`move_policy.scrawl`, `cadence_classifier.scrawl`, `fatigue_guard.scrawl`) compiled to `.syn` frames and verified via `rosetta` v1.4.0.
- **TypeScript (`ts/`):** (added Dec 13, 2026; ML chose it for user ease)
  - The same engine, a Node CLI and server, and a no-install browser page (`ts/standalone/inkwell.html`), checked with `tsc --strict` and `node --test`.
- **Cross-Language Parity (`scripts/parity.py`):**
  - Verifies 100% identical outputs across Python, Rust, and SCRAWL v1.4.0 on full multi-turn simulated conversations (all 3 listening modes + all 5 cadence states + anti-repetition + analytics calculations).
- **Code Cleaner Audit:**
  - Verified clean with **0 proven bugs** via Code Cleaner v2.0.
- **Build Log (`BUILD_LOG.md`):**
  - Living chronological record documenting the entire build from ML's initial `[t304u]` message through design decisions, trade-offs, implementation milestones, parity verification, and final release.
- **Git Authoring:**
  - All commits authored cleanly as `Michael L. McKnight <99559959+ZodiacDog@users.noreply.github.com>`.

---

## 8. Phased Build Plan (Resumable Across Usage Windows)

If weekly usage is reached mid-build, each phase ends on a clean, tested, committed checkpoint:
- **Phase 1:** Core shared `library/prompts.json` (220+ curated templates), `BUILD_LOG.md`, and complete Python core engine + CLI + local Web UI + opt-in Cadence & Analytics + unit tests.
- **Phase 2:** Zero-dependency Rust crate (`inkwell-rs` CLI + Web UI + full tests + clippy clean).
- **Phase 3:** SCRAWL v1.4.0 policy programs + compiled `.syn` frames + 100% Python/Rust/SCRAWL parity test harness.
- **Phase 4:** TypeScript engine, Node CLI and server, and a no-install browser page (added Dec 16, 2026; BUILD_LOG Entry 9).
- **Phase 5:** Cross-language parity suite (`scripts/parity.py`, all four languages), Code Cleaner audit, honest README/docs, CI workflow, and final verification before ML reviews for GitHub publishing (BUILD_LOG Entry 11).

---

## 9. User-Friendliness & Save-Anytime Guarantees (ML sign-off, Dec 13, 2026)

- **Save at any point:** `/save` in the CLI, a Save button and `Ctrl+S` in the Web UI. Saving never ends the session.
- **Crash-safe autosave:** every turn is appended to a local draft file immediately (atomic write), so closing the window, losing power, or `Ctrl+C` never loses an entry. On next launch Inkwell offers to resume the unfinished session.
- **Resume any past session:** `inkwell open <session>` / "Continue" in the Web UI picks up with its concept and thread memory intact.
- **Plain, friendly defaults:** zero setup to start journaling, no accounts, no jargon in prompts or menus, short in-app help, and every opt-in setting explained in one plain sentence beside its toggle.
- **The Web UI stays a plain text journal page:** no avatar, face, character, or animated persona. Inkwell is a listener on the page, not a being on screen.

## 10. Roadmap & Scope Boundaries

- **v1 (now): text only.** Optimize the conversational library, thread tracking, opt-in cadence sensing, and opt-in analytics until they feel natural.
- **v2 (later): audio.** Speak your thoughts and optionally hear Inkwell's questions, kept local and offline (local speech-to-text and text-to-speech), with spoken-pace and pause signals feeding the same opt-in cadence layer.
- **Not planned: video or a visual persona.** A face or video presence turns reflection into conversation with another being and invites tangents about the system itself (ML's example: "wait, did your shirt just change?"). Inkwell's job is to keep attention on the user's own thoughts.


## 11. Adjustable Context Window (ML's idea, Dec 16, 2026)

Users choose how much of their recent writing Inkwell looks at:

| Option | What the engine looks at |
|---|---|
| **300 words** | the last 300 words |
| **1,000 words** *(default)* | the last 1,000 words |
| **Open** | the whole current session, never earlier sessions. The last 1,000 words count double. |

- **Only what the engine looks at.** The window limits concept and thread tracking (which idea is "salient"), callbacks to dropped threads, and the Reflection Map. The saved journal (session file, Markdown export, analytics record) always keeps every word.
- **Open means this session only.** It never reaches into past entries or other sessions. Recent text is weighted more heavily: a concept's score is its mentions in the session plus its mentions in the last 1,000 words. An older thread comes back only when the user's recent text touches it again. A thread already brought back can be brought back again after the user mentions it again.
- **Counted the same everywhere.** A word is one token from the shared analyzer (`docs/SPEC.md` section 1), so Python, Rust, TypeScript and the SCRAWL edition count identically. An entry is in view when any of its words falls inside the last N words.
- **No performance hit.** The view is indexed incrementally. Each entry is added once and evicted once, so a turn costs time in proportion to its own ideas. Changing the window rebuilds the view once.
- **Setting with a plain explanation:** "Inkwell follows your ideas and brings back dropped threads using only your last 300 or 1,000 words, or everything in this session when set to Open; your saved journal always keeps every word."
  - Where to change it: the Settings drawer in the web UIs, `/window 300|1000|open` in every CLI, and `inkwell settings context_window …`.
  - Changing it mid-session is recorded in the session file, so resume replays it exactly.
- **SCRAWL:** `thread_gate.scrawl` decides on the rosetta VM whether each concept may come back as a thread. Counting words needs text, so the SCRAWL edition's host keeps the window index.
