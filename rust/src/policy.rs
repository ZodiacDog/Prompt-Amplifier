// SPDX-License-Identifier: Apache-2.0
// Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
// Prompt Amplifier: https://github.com/ZodiacDog/Prompt-Amplifier · contributor: Korg (AI assistant)
//! Deterministic policy core: exact twin of prompt_amplifier/policy.py and of the SCRAWL
//! programs scrawl/intent_scorer, gap_classifier, coach_policy and format_selector.

use crate::json::{n, obj, Json};

/// Gap ids 1-8 in priority order. Id 8 (BROAD_REQUEST, added in 1.1) is medium severity but last
/// in priority: it only fires on short prompts.
pub const GAP_COUNT: usize = 8;
pub const WEIGHTS: [i64; GAP_COUNT] = [35, 25, 15, 10, 10, 10, 10, 15];
pub const SEVERITY: [i64; GAP_COUNT] = [3, 3, 2, 2, 1, 1, 1, 2];
pub const PASS_THROUGH: i64 = 1;
pub const LIGHT_POLISH: i64 = 2;
pub const AMPLIFY: i64 = 3;
pub const PASS_MIN: i64 = 90;
pub const LIGHT_MIN: i64 = 70;

pub fn action_name(action: i64) -> &'static str {
    match action {
        PASS_THROUGH => "pass_through",
        LIGHT_POLISH => "light_polish",
        _ => "amplify",
    }
}

pub fn severity_name(sev: i64) -> &'static str {
    match sev {
        3 => "high",
        2 => "medium",
        1 => "low",
        _ => "none",
    }
}

pub fn format_id(name: &str) -> i64 {
    match name {
        "plain" => 1,
        "markdown" => 2,
        "xml" => 3,
        "scrawl" => 4,
        _ => 0,
    }
}

pub fn format_name(id: i64) -> &'static str {
    match id {
        2 => "markdown",
        3 => "xml",
        4 => "scrawl",
        _ => "plain",
    }
}

/// 100 minus the weight of every present gap, floored at 0.
pub fn score(flags: &[bool; GAP_COUNT]) -> i64 {
    let mut total = 100;
    for (present, weight) in flags.iter().zip(WEIGHTS) {
        if *present {
            total = (total - weight).max(0);
        }
    }
    total
}

pub fn action_for(clarity: i64) -> i64 {
    if clarity >= PASS_MIN {
        PASS_THROUGH
    } else if clarity >= LIGHT_MIN {
        LIGHT_POLISH
    } else {
        AMPLIFY
    }
}

/// Present gap ids in priority order, and the highest severity present (0 when none).
pub fn classify(flags: &[bool; GAP_COUNT]) -> (Vec<i64>, i64) {
    let ordered: Vec<i64> = (0..GAP_COUNT)
        .filter(|&i| flags[i])
        .map(|i| i as i64 + 1)
        .collect();
    let top = ordered
        .iter()
        .map(|&id| SEVERITY[(id - 1) as usize])
        .max()
        .unwrap_or(0);
    (ordered, top)
}

/// (question budget, show gap cards): the zero-nag rule.
pub fn coach(action: i64, gap_count: i64, high_present: bool) -> (i64, i64) {
    let cap = match action {
        AMPLIFY => 3,
        LIGHT_POLISH => {
            if high_present {
                2
            } else {
                1
            }
        }
        _ => return (0, 0),
    };
    (gap_count.min(cap), 1)
}

/// (format id, mode): unknown formats fall back to plain; structured formats always use mode 2.
pub fn select_format(format: i64, action: i64) -> (i64, i64) {
    let fmt = if (1..=4).contains(&format) { format } else { 1 };
    if fmt != 1 {
        return (fmt, 2);
    }
    let mode = match action {
        PASS_THROUGH => 0,
        LIGHT_POLISH => 1,
        _ => 2,
    };
    (fmt, mode)
}

fn row(inputs: Vec<i64>, yields: Vec<i64>) -> Json {
    obj(vec![
        ("inputs", Json::Arr(inputs.into_iter().map(n).collect())),
        ("yields", Json::Arr(yields.into_iter().map(n).collect())),
    ])
}

fn flags_of(mask: u32) -> ([bool; GAP_COUNT], Vec<i64>) {
    // The highest bit is R1 so rows come out in the same order as Python's itertools.product.
    let mut flags = [false; GAP_COUNT];
    let mut inputs = Vec::new();
    for (i, slot) in flags.iter_mut().enumerate() {
        *slot = mask & (1 << (GAP_COUNT - 1 - i)) != 0;
        inputs.push(i64::from(*slot));
    }
    (flags, inputs)
}

/// Every input combination the SCRAWL checker runs, with this engine's yields.
pub fn tables() -> Json {
    let mut scorer = Vec::new();
    let mut classifier = Vec::new();
    for mask in 0..(1u32 << GAP_COUNT) {
        let (flags, inputs) = flags_of(mask);
        let sc = score(&flags);
        scorer.push(row(inputs.clone(), vec![sc, action_for(sc)]));
        let (mut ordered, sev) = classify(&flags);
        ordered.push(sev);
        classifier.push(row(inputs, ordered));
    }
    let mut coach_rows = Vec::new();
    for a in 0..5 {
        for g in 0..=GAP_COUNT as i64 {
            for h in 0..2 {
                let (b, sh) = coach(a, g, h == 1);
                coach_rows.push(row(vec![a, g, h], vec![b, sh]));
            }
        }
    }
    let mut fmt_rows = Vec::new();
    for f in 0..7 {
        for a in 0..5 {
            let (ff, m) = select_format(f, a);
            fmt_rows.push(row(vec![f, a], vec![ff, m]));
        }
    }
    obj(vec![
        ("intent_scorer", Json::Arr(scorer)),
        ("gap_classifier", Json::Arr(classifier)),
        ("coach_policy", Json::Arr(coach_rows)),
        ("format_selector", Json::Arr(fmt_rows)),
    ])
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn score_floors_at_zero_and_gates_actions() {
        assert_eq!(score(&[false; GAP_COUNT]), 100);
        assert_eq!(score(&[true; GAP_COUNT]), 0);
        assert_eq!(
            score(&[false, false, true, false, true, false, false, false]),
            75
        );
        assert_eq!(
            score(&[false, false, false, false, false, false, true, true]),
            75
        );
        assert_eq!(action_for(90), PASS_THROUGH);
        assert_eq!(action_for(89), LIGHT_POLISH);
        assert_eq!(action_for(70), LIGHT_POLISH);
        assert_eq!(action_for(69), AMPLIFY);
    }

    #[test]
    fn classify_orders_by_priority() {
        let flags = [false, true, false, true, false, false, true, false];
        assert_eq!(classify(&flags), (vec![2, 4, 7], 3));
        let broad = [false, false, false, false, false, false, true, true];
        assert_eq!(classify(&broad), (vec![7, 8], 2));
        assert_eq!(classify(&[false; GAP_COUNT]), (vec![], 0));
    }

    #[test]
    fn coach_is_silent_on_pass_through() {
        assert_eq!(coach(PASS_THROUGH, 3, true), (0, 0));
        assert_eq!(coach(LIGHT_POLISH, 3, false), (1, 1));
        assert_eq!(coach(LIGHT_POLISH, 3, true), (2, 1));
        assert_eq!(coach(AMPLIFY, 2, false), (2, 1));
        assert_eq!(coach(AMPLIFY, 7, false), (3, 1));
    }

    #[test]
    fn format_selection() {
        assert_eq!(select_format(1, PASS_THROUGH), (1, 0));
        assert_eq!(select_format(1, LIGHT_POLISH), (1, 1));
        assert_eq!(select_format(9, AMPLIFY), (1, 2));
        assert_eq!(select_format(3, PASS_THROUGH), (3, 2));
    }

    #[test]
    fn tables_cover_every_combination() {
        let t = tables();
        let len = |k: &str| t.get(k).and_then(Json::as_arr).map(Vec::len);
        assert_eq!(len("intent_scorer"), Some(256));
        assert_eq!(len("gap_classifier"), Some(256));
        assert_eq!(len("coach_policy"), Some(90));
        assert_eq!(len("format_selector"), Some(35));
    }
}
