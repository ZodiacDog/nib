// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
// Inkwell · contributor: Korg (AI assistant)
//! Stages 2 and 3: cadence classifier, fatigue guard, move policy and template pick
//! (docs/SPEC.md sections 3-6). The same rules run as SCRAWL programs on the rosetta VM.

pub const NEUTRAL: i64 = 0;
pub const FLOW: i64 = 1;
pub const FRICTION: i64 = 2;
pub const HESITATION: i64 = 3;
pub const FATIGUE: i64 = 4;
pub const CADENCE_NAMES: [&str; 5] = ["NEUTRAL", "FLOW", "FRICTION", "HESITATION", "FATIGUE"];

pub const LIGHT_CONTINUATION: i64 = 0;
pub const REFLECT_PHRASE: i64 = 1;
pub const PROBE_HEDGE: i64 = 2;
pub const PROBE_ABSOLUTE: i64 = 3;
pub const MIRROR_CONTRAST: i64 = 4;
pub const BRIDGE_THREAD: i64 = 5;
pub const PROBE_CAUSE: i64 = 6;
pub const FEYNMAN_CLARIFY: i64 = 7;
pub const FLESH_OUT_EDGE: i64 = 8;
pub const EASE_FRICTION: i64 = 9;
pub const OPEN_HESITATION: i64 = 10;
pub const OFFER_WRAP_UP: i64 = 11;
pub const NO_FAMILY: i64 = 12;

pub const MODES: [&str; 3] = ["mirror", "feynman", "flesh_out"];
pub const CAP: i64 = 255;

pub fn cap(v: i64, limit: i64) -> i64 {
    v.clamp(0, limit)
}

#[allow(clippy::too_many_arguments)]
pub fn classify_cadence(
    enabled: i64,
    pause_s: i64,
    wpm: i64,
    edit: i64,
    bursts: i64,
    length_pct: i64,
    wc: i64,
    median: i64,
) -> i64 {
    if enabled == 0 {
        NEUTRAL
    } else if median >= 8 && length_pct <= 40 {
        FATIGUE
    } else if edit >= 25 {
        FRICTION
    } else if pause_s >= 20 || bursts >= 3 {
        HESITATION
    } else if wpm >= 30 && edit <= 11 && bursts <= 1 && pause_s <= 8 && wc >= 12 {
        FLOW
    } else {
        NEUTRAL
    }
}

pub fn fatigue_guard(
    turn: i64,
    median: i64,
    length_pct: i64,
    since_wrap: i64,
    cadence_fatigue: i64,
) -> i64 {
    let shrink = turn >= 4 && median >= 10 && length_pct <= 35;
    let long = turn >= 30;
    i64::from((shrink || long || cadence_fatigue != 0) && since_wrap >= 8)
}

pub fn word_bucket(wc: i64) -> i64 {
    match wc {
        i64::MIN..=3 => 0,
        4..=11 => 1,
        12..=39 => 2,
        _ => 3,
    }
}

/// Policy inputs, in the order of SPEC section 5 (the SCRAWL program's registers R1-R13).
pub fn candidates(v: &[i64; 12]) -> Vec<i64> {
    let [mode, cadence, wcb, hedge, absolute, contrast, cause, thread, question, reflect, concept, wrap] =
        *v;
    let mut out = Vec::new();
    if wrap != 0 {
        out.push(OFFER_WRAP_UP);
    }
    match cadence {
        FRICTION => out.push(EASE_FRICTION),
        HESITATION => out.push(OPEN_HESITATION),
        FLOW => out.push(LIGHT_CONTINUATION),
        _ => {}
    }
    if wcb == 0 {
        if reflect != 0 {
            out.push(REFLECT_PHRASE);
        }
        out.push(LIGHT_CONTINUATION);
    }
    let rules: Vec<(i64, i64)> = match mode {
        0 => {
            if question != 0 && reflect != 0 {
                out.push(REFLECT_PHRASE);
            }
            vec![
                (absolute, PROBE_ABSOLUTE),
                (hedge, PROBE_HEDGE),
                (contrast, MIRROR_CONTRAST),
                (thread, BRIDGE_THREAD),
                (cause, PROBE_CAUSE),
                (reflect, REFLECT_PHRASE),
            ]
        }
        1 => vec![
            (absolute, PROBE_ABSOLUTE),
            (concept, FEYNMAN_CLARIFY),
            (cause, PROBE_CAUSE),
            (hedge, PROBE_HEDGE),
            (contrast, MIRROR_CONTRAST),
            (thread, BRIDGE_THREAD),
            (1, FEYNMAN_CLARIFY),
            (reflect, REFLECT_PHRASE),
        ],
        _ => vec![
            (concept, FLESH_OUT_EDGE),
            (contrast, MIRROR_CONTRAST),
            (cause, PROBE_CAUSE),
            (absolute, PROBE_ABSOLUTE),
            (hedge, PROBE_HEDGE),
            (thread, BRIDGE_THREAD),
            (1, FLESH_OUT_EDGE),
            (reflect, REFLECT_PHRASE),
        ],
    };
    out.extend(
        rules
            .into_iter()
            .filter(|(flag, _)| *flag != 0)
            .map(|(_, fam)| fam),
    );
    out.push(LIGHT_CONTINUATION);
    out
}

pub fn move_policy(v: &[i64; 12], last_family: i64) -> i64 {
    candidates(v)
        .into_iter()
        .find(|f| *f != last_family)
        .unwrap_or(LIGHT_CONTINUATION)
}

pub fn fnv1a32(text: &str) -> u32 {
    let mut h: u32 = 2_166_136_261;
    for b in text.as_bytes() {
        h ^= u32::from(*b);
        h = h.wrapping_mul(16_777_619);
    }
    h
}

pub fn pick_index(r: i64, n: i64) -> i64 {
    r % n
}

/// 1 when a concept may come back as a dropped thread: seen in >= 2 entries, last seen >= 2 entries ago,
/// inside the context window (or, in Open mode, touched by recent text), not bridged already, not in this entry.
pub fn thread_gate(count: i64, age: i64, in_view: i64, bridged: i64, in_current: i64) -> i64 {
    i64::from(count >= 2 && age >= 2 && in_view == 1 && bridged == 0 && in_current == 0)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rules() {
        assert_eq!(classify_cadence(0, 99, 99, 99, 99, 0, 99, 99), NEUTRAL);
        assert_eq!(classify_cadence(1, 0, 50, 0, 0, 40, 20, 8), FATIGUE);
        assert_eq!(classify_cadence(1, 8, 30, 11, 1, 100, 12, 0), FLOW);
        assert_eq!(classify_cadence(1, 0, 50, 25, 0, 100, 20, 0), FRICTION);
        assert_eq!(classify_cadence(1, 20, 50, 0, 0, 100, 20, 0), HESITATION);
        assert_eq!(fatigue_guard(4, 10, 35, 255, 0), 1);
        assert_eq!(fatigue_guard(3, 10, 35, 255, 0), 0);
        assert_eq!(fatigue_guard(30, 0, 100, 7, 0), 0);
        assert_eq!(
            [0, 3, 4, 11, 12, 39, 40].map(word_bucket),
            [0, 0, 1, 1, 2, 2, 3]
        );
        assert_eq!(fnv1a32(""), 2_166_136_261);
        assert_eq!(fnv1a32("a"), 0xE40C_292C);
        assert_eq!(fnv1a32("foobar"), 0xBF9C_F968);
        assert_eq!(
            move_policy(&[0, 0, 2, 1, 1, 0, 0, 0, 0, 1, 1, 0], 12),
            PROBE_ABSOLUTE
        );
        assert_eq!(
            move_policy(&[0, 0, 2, 1, 1, 0, 0, 0, 0, 1, 1, 0], PROBE_ABSOLUTE),
            PROBE_HEDGE
        );
        assert_eq!(move_policy(&[0; 12], 0), LIGHT_CONTINUATION);
    }

    #[test]
    fn never_back_to_back_unless_forced() {
        let mut state: u32 = 7;
        for _ in 0..20000 {
            let mut v = [0i64; 12];
            for (i, slot) in v.iter_mut().enumerate() {
                state = fnv1a32(&format!("{state}:{i}"));
                let m = match i {
                    0 => 3,
                    1 => 5,
                    2 => 4,
                    _ => 2,
                };
                *slot = i64::from(state % m);
            }
            let last = i64::from(state % 13);
            let fam = move_policy(&v, last);
            let c = candidates(&v);
            assert!(c.contains(&fam));
            if c.iter().any(|x| *x != last) {
                assert_ne!(fam, last);
            }
        }
    }
}
