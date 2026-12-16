# Inkwell engine specification (v1.0)

This is the contract every build follows (Python, Rust, TypeScript, and the SCRAWL decision programs).
The parity suite (`scripts/parity.py`) checks that all of them make the same decision and write the
same reply, character for character, for the same scripted session.

Creator: Michael L. McKnight (ML), ML Innovations Research Lab. Contributor: Korg (AI assistant).

## 0. Determinism

A decision depends only on: the session seed (a 32-bit integer stored in the session file), the
user's text, the current mode, the session's earlier turns, and, if the user opted in, four aggregate
cadence numbers for the turn. No clock, no randomness, no floating point. All arithmetic is integer;
`//` is floor division on non-negative numbers.

## 1. Text analyzer (stage 1)

* **Normalize:** U+2019 and U+2018 become `'`.
* **Lowercase:** only ASCII `A`-`Z` are lowercased. Other characters are left alone.
* **Word characters:** `a`-`z`, `0`-`9`, `'`, and any code point >= U+00C0 except U+00D7, U+00F7,
  U+2000-U+2BFF, U+3000-U+303F, U+FE30-U+FE4F, U+FF00-U+FF0F, U+1F000-U+1FAFF.
* **Tokens:** maximal runs of word characters (after lowercasing), with leading/trailing `'` stripped;
  empty results are dropped.
* **Clauses:** the normalized (not lowercased) text is split at `. ! ? ;` and newline. Each piece is
  trimmed of space, tab, CR and LF; empty pieces are dropped. A clause ended by `?` is a question.
  The turn's tokens are the clauses' tokens in order.
* **Marker scan** (hedges, absolutes, contrasts, causes from the library lexicon, each phrase tokenized
  the same way): walk positions left to right; at each position try the phrases in list order; the first
  that matches is a hit and the scan jumps past it; otherwise move one token on.
  * An empty phrase never matches.
  * `hedge` = the first hedge hit's phrase (as written in the lexicon); `hedge_count` = number of hits.
  * `absolute`, `absolute_count`: the same with absolutes.
  * `tension`: scanning clause by clause with the contrast markers, the first hit followed by at least
    2 tokens in the same clause; its value is `reflect(rest, 10)`. `cause`: the same with cause markers.
* **reflect(tokens, n):** map each token through `lexicon.reflections` (i -> you, my -> your, am -> are,
  ...), drop leading tokens that are in `lexicon.fillers`, keep the first n, join with single spaces.
* **reflected:** walking clauses from the last to the first, the first non-question clause whose
  reflected token list (before truncation) has >= 3 tokens; value `reflect(tokens, 12)`.
  **question_text:** the same for question clauses.
* **Concepts:** tokens in order, skipping stopwords; strip a trailing `'s`; keep if length (code points)
  >= 3, not a stopword, not all ASCII digits; de-duplicate keeping first occurrence.

## 2. Session state

* `graph[concept] = [turns mentioned, first turn, last turn]`, updated with the turn's concepts *before*
  decisions are made (new concepts get `[1, t, t]`).
* `median_prev` = lower median of earlier turns' word counts (`sorted[(n-1)//2]`, 0 when none).
  `length_pct = min(255, wc*100 // median_prev)`, or 100 when `median_prev` is 0.
* **Salient concept:** among this turn's concepts, the one with the highest `graph` count (earliest wins ties).
* **Dropped thread:** concepts not in this turn with count >= 2, last turn <= t-2, not bridged before;
  the smallest by (-count, first turn, concept by code point).
* Turn index `t` starts at 0. `last_family` starts at 12 (none). `since_wrap` = `min(255, t - last_wrap_turn)`,
  255 if no wrap-up has been offered.

## 2a. Context window (what the engine looks at)

* Setting values: `"300"`, `"1000"` (default) or `"open"`. The span N is 300, 1000, or for open the recent
  span 1000. Word count = the turn's token count (section 1).
* **View:** after turn t is analyzed, append it (its concepts and word count). Let `lo` be the first turn in view
  and S the words in turns lo..t. While `lo < t` and `S - words[lo] >= N`, evict lo (S -= words[lo]; lo += 1).
  So turn j is in view iff the words in turns j+1..t total < N, and the current turn is always in view.
  `recent[c]` = turns in view that mention c, oldest first; a concept with none is not in view.
* **Stats** for concept c as (count, score, first, last):
  * 300 / 1000: (len(recent[c]), the same, recent[c][0], recent[c][-1]). The pool is the concepts in view.
  * open: (graph count, graph count + len(recent[c]), graph first, graph last). The pool is every concept in the session.
* The session-wide `graph` (section 2) is still kept for analytics (new concepts, revisits, unique_concepts).
* **Salient concept:** the one with the highest score (earliest in the turn wins ties).
* **Dropped thread:** the candidates are the concepts in the pool for which
  `thread_gate(cap(count), cap(t - last), in_view, bridged, in_this_turn)` = 1. The gate is 1 iff count >= 2, age >= 2,
  in_view = 1, bridged = 0 and in_this_turn = 0. Pick the smallest by (-score, first, concept by code point).
  In open mode, a concept mentioned again is removed from the bridged set.
* **Reflection Map:**
  * top_concepts and unresolved_threads use the same stats, ranked by (-score, first, concept), with `turns` = count.
  * The claim and question lists read only the turns in view (open: all turns).
  * The map carries `"window"`.
* **Changing the window** appends `{"type": "window", "window": W}` to the events and rebuilds the view from all turns.
  The session file stores `start_window` and `window`. A missing `start_window` means `"1000"`. A replay script may set
  `"window"` at the top and `{"window": W}` as a step.

## 3. Cadence classifier (stage 2, opt-in)

Inputs (all capped to 0-255; edit to 0-100): `enabled` (1 only if the user opted in and the turn has
signals), `pause_s = pause_before_start_ms // 1000`, `wpm`, `edit_pct`, `bursts`, `length_pct`,
`wc`, `median_prev`. In order: not enabled -> NEUTRAL(0); median >= 8 and length_pct <= 40 -> FATIGUE(4);
edit >= 25 -> FRICTION(2); pause_s >= 20 or bursts >= 3 -> HESITATION(3); wpm >= 30 and edit <= 11 and
bursts <= 1 and pause_s <= 8 and wc >= 12 -> FLOW(1); else NEUTRAL.

Signals are cleaned to exactly four non-negative integers (`pause_before_start_ms`, `typing_wpm`,
`edit_ratio_pct`, `burst_pause_count`); any other field is dropped. When cadence sensing is off, the
signals are discarded before the engine sees them.

## 4. Fatigue guard

`wrap = (shrink or long or cadence == FATIGUE) and since_wrap >= 8`, where
`shrink = t >= 4 and median_prev >= 10 and length_pct <= 35` and `long = t >= 30`.

## 5. Move policy (stage 3)

Inputs: mode (0 mirror, 1 feynman, 2 flesh_out), cadence, word bucket (0: 0-3 words, 1: 4-11, 2: 12-39,
3: 40+), flags hedge, absolute, contrast (tension non-empty), cause, thread, question, reflect (reflected
or question_text non-empty), concept, wrap, and last_family. The candidate list is built in order:

1. wrap -> OFFER_WRAP_UP(11)
2. cadence FRICTION -> EASE_FRICTION(9); HESITATION -> OPEN_HESITATION(10); FLOW -> LIGHT_CONTINUATION(0)
3. word bucket 0 -> REFLECT_PHRASE(1) if reflect, then LIGHT_CONTINUATION(0)
4. mode rules (each family added only if its flag is set):
   * mirror: REFLECT_PHRASE if question and reflect; PROBE_ABSOLUTE(3) absolute; PROBE_HEDGE(2) hedge;
     MIRROR_CONTRAST(4) contrast; BRIDGE_THREAD(5) thread; PROBE_CAUSE(6) cause; REFLECT_PHRASE reflect
   * feynman: PROBE_ABSOLUTE absolute; FEYNMAN_CLARIFY(7) concept; PROBE_CAUSE cause; PROBE_HEDGE hedge;
     MIRROR_CONTRAST contrast; BRIDGE_THREAD thread; FEYNMAN_CLARIFY always; REFLECT_PHRASE reflect
   * flesh_out: FLESH_OUT_EDGE(8) concept; MIRROR_CONTRAST contrast; PROBE_CAUSE cause; PROBE_ABSOLUTE absolute;
     PROBE_HEDGE hedge; BRIDGE_THREAD thread; FLESH_OUT_EDGE always; REFLECT_PHRASE reflect
5. LIGHT_CONTINUATION

The move is the first candidate different from `last_family`; if there is none (only possible when every
candidate is LIGHT_CONTINUATION and so was the last move) it is LIGHT_CONTINUATION.

## 6. Template choice (stage 4)

* Slots: concept (salient concept), reflected, question (question_text), thread, hedge, absolute,
  tension, cause. A template fits when every `{slot}` it uses is non-empty.
* REFLECT_PHRASE only: when question_text is non-empty, only templates using `{question}` fit; otherwise
  only templates without it.
* `fresh` = fitting templates not yet used in this session's cycle for the family (library order).
  If none, the fitting templates are removed from the used set and `fresh` = all fitting templates.
* `r = fnv1a32("{seed}:{t}:{family}") & 255` (FNV-1a 32-bit over the UTF-8 bytes; seed and numbers in
  decimal). The template is `fresh[r % len(fresh)]`; it is marked used.
* Filling: each slot value has the words `i` / `i'...` written as `I` / `I'...`; then `{slot}` is replaced.
  If the reply starts with `a`-`z` (or `"` followed by `a`-`z`) that letter is uppercased.
* After the move: OFFER_WRAP_UP records the wrap turn; BRIDGE_THREAD marks the thread as bridged.
* Opener: `openers[mode][fnv1a32("{seed}:opener:{mode}:{turns so far}") % len]`.

## 7. Reflection Map and analytics (stage 5)

* top_concepts: up to 8 concepts sorted by (-count, first turn, concept). unresolved_threads: up to 5 in
  the same order with count >= 2 and last turn <= last turn index - 2.
* hedged_claims / absolute_claims / questions_you_asked: clauses (original text) with a hedge hit / an
  absolute hit / a question mark, de-duplicated, up to 6 each, clipped to 200 code points (197 + `...`).
* Analytics: per turn words, new concepts, revisits, hedges, absolutes, cadence, family; summary with
  integer averages and `*_per_100_words` for the first half (`turns[: n//2]`) and the second half; per
  family: uses, followed (has a next turn), averages of the next turn's words and new concepts, stall
  rate (next turn <= 3 words) and flow rate, all with floor division.

## 8. Session file (`inkwell-session/1`)

`{format, app, id, seed, start_mode, mode, created, updated, status: "open"|"closed", opener, events}`.
Events are `{"type": "turn", "mode", "text", "signals"?, "reply", "family", "template", "cadence"}` and
`{"type": "mode", "mode"}`. Loading replays the events through the engine, so concept and thread memory
come back exactly. Any build can open a session saved by any other build.

## 9. Parity replay output

`replay <script>` takes `{"seed", "mode", "steps": [{"text", "signals"?} | {"mode"}]}` and prints
`{"opener", "turns": [{"index", "mode", "cadence", "family", "template", "reply", "concept", "thread",
"scrawl": {"cadence": [8 ints], "guard": [5], "policy": [13], "pick": [r, n], "pick_index": [i]}}],
"map", "analytics"}`. A script may also carry `"window"` (section 2a); the map then reports it. The `scrawl` vectors are the exact inputs and outputs replayed on the rosetta VM.
