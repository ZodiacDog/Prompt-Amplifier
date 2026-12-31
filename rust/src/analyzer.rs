// SPDX-License-Identifier: Apache-2.0
// Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
// Prompt Amplifier: https://github.com/ZodiacDog/Prompt-Amplifier · contributor: Korg (AI assistant)
//! Deterministic, offline intent analyzer and fluency coach: the exact twin of
//! prompt_amplifier/analyzer.py. The word lists are the same lexicon.json, embedded at build time.

use crate::json::{self, n, obj, s, Json};
use crate::policy;
use std::collections::HashSet;
use std::sync::OnceLock;

pub const VERSION: &str = "1.1.1";
pub const FORMATS: [&str; 4] = ["plain", "markdown", "xml", "scrawl"];
const LEXICON_JSON: &str = include_str!("../../prompt_amplifier/data/lexicon.json");

pub struct Gap {
    pub id: i64,
    pub code: String,
    pub severity: String,
    pub weight: i64,
    pub title: String,
    pub why: String,
    pub plain_label: String,
    pub markdown_heading: String,
    pub xml_tag: String,
    pub placeholder: String,
    pub question: String,
}

/// "without writing any code": a target word with a negator up to "window" tokens before it,
/// unless the target is followed by a modifier word ("no code comments").
pub struct Negated {
    negators: HashSet<String>,
    targets: HashSet<String>,
    not_followed_by: HashSet<String>,
    window: usize,
}

/// One side of a conflict rule.
pub struct Side {
    tokens: Vec<String>,
    phrases: Vec<String>,
    negated: Option<Negated>,
    /// (unit, minimum): "5000 words" matches ("words", 1000).
    lengths: Vec<(String, i64)>,
}

pub struct Conflict {
    a: Side,
    b: Side,
}

pub struct Lexicon {
    question_starters: HashSet<String>,
    polite_openers: Vec<Vec<String>>,
    action_verbs: HashSet<String>,
    strong_verbs: HashSet<String>,
    topic_only_phrases: Vec<String>,
    deictic_tokens: HashSet<String>,
    broad_tasks: Vec<String>,
    unbounded_ask_phrases: Vec<String>,
    greeting_followers: HashSet<String>,
    transform_commands: HashSet<String>,
    content_exclude: HashSet<String>,
    categories: Vec<(String, HashSet<String>)>,
    format_markers: HashSet<String>,
    code_format_markers: HashSet<String>,
    constraint_tokens: HashSet<String>,
    constraint_phrases: Vec<String>,
    audience_tokens: HashSet<String>,
    audience_phrases: Vec<String>,
    verification_tokens: HashSet<String>,
    verification_phrases: Vec<String>,
    vague_tokens: HashSet<String>,
    measure_tokens: HashSet<String>,
    conflicts: Vec<Conflict>,
    complex_min_tokens: usize,
    pub gaps: Vec<Gap>,
    section_order: Vec<String>,
}

fn set_of(v: &Json, key: &str) -> HashSet<String> {
    v.get(key)
        .map(Json::str_list)
        .unwrap_or_default()
        .into_iter()
        .collect()
}
fn list_of(v: &Json, key: &str) -> Vec<String> {
    v.get(key).map(Json::str_list).unwrap_or_default()
}
/// Phrase lists are stored padded (" at least ") so matching needs no allocation per prompt.
fn padded_of(v: &Json, key: &str) -> Vec<String> {
    list_of(v, key)
        .into_iter()
        .map(|p| format!(" {} ", p))
        .collect()
}

fn text_of(v: &Json, key: &str) -> String {
    v.get(key).and_then(Json::as_str).unwrap_or("").to_string()
}

fn side_of(rule: &Json, side: &str) -> Side {
    let negated = rule.get(&format!("{}_negated", side)).map(|spec| Negated {
        negators: set_of(spec, "negators"),
        targets: set_of(spec, "targets"),
        not_followed_by: set_of(spec, "not_followed_by"),
        window: spec.get("window").and_then(Json::as_i64).unwrap_or(0) as usize,
    });
    let lengths = rule
        .get(&format!("{}_lengths", side))
        .and_then(Json::as_arr)
        .map(|rows| {
            rows.iter()
                .filter_map(|row| {
                    let pair = row.as_arr()?;
                    Some((pair.first()?.as_str()?.to_string(), pair.get(1)?.as_i64()?))
                })
                .collect()
        })
        .unwrap_or_default();
    Side {
        tokens: list_of(rule, &format!("{}_tokens", side)),
        phrases: padded_of(rule, &format!("{}_phrases", side)),
        negated,
        lengths,
    }
}

pub fn lexicon() -> &'static Lexicon {
    static LEX: OnceLock<Lexicon> = OnceLock::new();
    LEX.get_or_init(|| {
        let v = json::parse(LEXICON_JSON).expect("embedded lexicon.json is valid JSON");
        let mut exclude = set_of(&v, "stopwords");
        for key in ["action_verbs", "generic_nouns", "vague_tokens"] {
            exclude.extend(set_of(&v, key));
        }
        let categories = v
            .get("categories")
            .and_then(Json::as_arr)
            .map(|cats| {
                cats.iter()
                    .map(|c| (text_of(c, "name"), set_of(c, "tokens")))
                    .collect()
            })
            .unwrap_or_default();
        let conflicts = v
            .get("conflicts")
            .and_then(Json::as_arr)
            .map(|rules| {
                rules
                    .iter()
                    .map(|r| Conflict {
                        a: side_of(r, "a"),
                        b: side_of(r, "b"),
                    })
                    .collect()
            })
            .unwrap_or_default();
        let gaps = v
            .get("gaps")
            .and_then(Json::as_arr)
            .map(|gs| {
                gs.iter()
                    .map(|g| Gap {
                        id: g.get("id").and_then(Json::as_i64).unwrap_or(0),
                        code: text_of(g, "code"),
                        severity: text_of(g, "severity"),
                        weight: g.get("weight").and_then(Json::as_i64).unwrap_or(0),
                        title: text_of(g, "title"),
                        why: text_of(g, "why"),
                        plain_label: text_of(g, "plain_label"),
                        markdown_heading: text_of(g, "markdown_heading"),
                        xml_tag: text_of(g, "xml_tag"),
                        placeholder: text_of(g, "placeholder"),
                        question: text_of(g, "question"),
                    })
                    .collect()
            })
            .unwrap_or_default();
        let action_verbs = set_of(&v, "action_verbs");
        let weak = set_of(&v, "weak_verbs");
        let strong_verbs = action_verbs.difference(&weak).cloned().collect();
        Lexicon {
            question_starters: set_of(&v, "question_starters"),
            polite_openers: v
                .get("polite_openers")
                .and_then(Json::as_arr)
                .map(|a| a.iter().map(Json::str_list).collect())
                .unwrap_or_default(),
            action_verbs,
            strong_verbs,
            topic_only_phrases: padded_of(&v, "topic_only_phrases"),
            deictic_tokens: set_of(&v, "deictic_tokens"),
            broad_tasks: list_of(&v, "broad_tasks"),
            unbounded_ask_phrases: padded_of(&v, "unbounded_ask_phrases"),
            greeting_followers: set_of(&v, "greeting_followers"),
            transform_commands: set_of(&v, "transform_commands"),
            content_exclude: exclude,
            categories,
            format_markers: set_of(&v, "format_markers"),
            code_format_markers: set_of(&v, "code_format_markers"),
            constraint_tokens: set_of(&v, "constraint_tokens"),
            constraint_phrases: padded_of(&v, "constraint_phrases"),
            audience_tokens: set_of(&v, "audience_tokens"),
            audience_phrases: padded_of(&v, "audience_phrases"),
            verification_tokens: set_of(&v, "verification_tokens"),
            verification_phrases: padded_of(&v, "verification_phrases"),
            vague_tokens: set_of(&v, "vague_tokens"),
            measure_tokens: set_of(&v, "measure_tokens"),
            conflicts,
            complex_min_tokens: v
                .get("complex_min_tokens")
                .and_then(Json::as_i64)
                .unwrap_or(6) as usize,
            gaps,
            section_order: list_of(&v, "section_order"),
        }
    })
}

/// Maximal runs of ASCII letters/digits, lower-cased; every other character separates.
pub fn tokenize(text: &str) -> Vec<String> {
    let mut tokens = Vec::new();
    let mut cur = String::new();
    for ch in text.chars() {
        if ch.is_ascii_alphanumeric() {
            cur.push(ch.to_ascii_lowercase());
        } else if !cur.is_empty() {
            tokens.push(std::mem::take(&mut cur));
        }
    }
    if !cur.is_empty() {
        tokens.push(cur);
    }
    tokens
}

const WS: [char; 6] = [' ', '\t', '\n', '\r', '\u{b}', '\u{c}'];

pub fn ascii_trim(text: &str) -> &str {
    text.trim_matches(&WS[..])
}

pub fn normalize_newlines(text: &str) -> String {
    text.replace("\r\n", "\n").replace('\r', "\n")
}

pub fn count_words(text: &str) -> usize {
    let (mut count, mut inside) = (0, false);
    for ch in text.chars() {
        if WS.contains(&ch) {
            inside = false;
        } else if !inside {
            inside = true;
            count += 1;
        }
    }
    count
}

fn display(phrase: &str) -> String {
    phrase.replace("n t ", "n't ")
}

/// Every number written in the text (digits, optional thousands commas) with the ASCII word right
/// after it, lower-cased: "at least 3,000 words" -> ("3,000", 3000, "words"), "10-page" -> ("10",
/// 10, "page"). Numbers glued to a preceding letter or digit ("R2", "x86") are skipped.
pub fn numbers_with_units(text: &str) -> Vec<(String, i64, String)> {
    // Every byte this scan cares about is ASCII; bytes of multi-byte UTF-8 characters are >= 0x80,
    // so they never look like digits, letters, spaces, hyphens or commas.
    let c = text.as_bytes();
    let n = c.len();
    let mut out = Vec::new();
    let mut i = 0;
    while i < n {
        if c[i].is_ascii_digit() && (i == 0 || !c[i - 1].is_ascii_alphanumeric()) {
            let mut j = i;
            while j < n
                && (c[j].is_ascii_digit()
                    || (c[j] == b',' && j + 1 < n && c[j + 1].is_ascii_digit()))
            {
                j += 1;
            }
            let raw = text[i..j].to_string();
            let mut k = j;
            while k < n && (c[k] == b' ' || c[k] == b'-') {
                k += 1;
            }
            let mut m = k;
            while m < n && c[m].is_ascii_alphabetic() {
                m += 1;
            }
            let digits: String = raw.chars().filter(|ch| *ch != ',').collect();
            let value = if digits.len() <= 9 {
                digits.parse().unwrap_or(0)
            } else {
                1_000_000_000
            };
            let unit = text[k..m].to_ascii_lowercase();
            out.push((raw, value, unit));
            i = j;
        } else {
            i += 1;
        }
    }
    out
}

fn negated_match(tokens: &[String], spec: &Negated) -> Option<String> {
    for (j, tok) in tokens.iter().enumerate() {
        if !spec.targets.contains(tok)
            || (j + 1 < tokens.len() && spec.not_followed_by.contains(&tokens[j + 1]))
        {
            continue;
        }
        for i in j.saturating_sub(spec.window)..j {
            if spec.negators.contains(&tokens[i]) {
                let start = if tokens[i] == "t" && i > 0 { i - 1 } else { i };
                return Some(display(&tokens[start..=j].join(" ")));
            }
        }
    }
    None
}

struct Features {
    tokens: Vec<String>,
    set: HashSet<String>,
    joined: String,
    numbers: Vec<(String, i64, String)>,
    has_digit: bool,
    is_question: bool,
    has_action: bool,
    content: usize,
    task: String,
}

impl Features {
    fn new(text: &str, lex: &Lexicon) -> Self {
        let tokens = tokenize(text);
        let set: HashSet<String> = tokens.iter().cloned().collect();
        let joined = format!(" {} ", tokens.join(" "));
        let polite = lex
            .polite_openers
            .iter()
            .any(|p| tokens.len() >= p.len() && tokens[..p.len()] == p[..]);
        let ends_q = ascii_trim(text).ends_with('?');
        let is_question =
            !tokens.is_empty() && !polite && (ends_q || lex.question_starters.contains(&tokens[0]));
        let has_action = tokens.iter().any(|t| lex.action_verbs.contains(t));
        let content = tokens
            .iter()
            .filter(|t| !lex.content_exclude.contains(*t))
            .count();
        let mut task = if is_question { "question" } else { "general" }.to_string();
        if !is_question {
            if let Some((name, _)) = lex
                .categories
                .iter()
                .find(|(_, words)| tokens.iter().any(|t| words.contains(t)))
            {
                task = name.clone();
            }
        }
        let numbers = numbers_with_units(text);
        // Every ASCII digit belongs to some token, so "a token contains a digit" == "the text has one".
        let has_digit = text.bytes().any(|b| b.is_ascii_digit());
        Features {
            tokens,
            set,
            joined,
            numbers,
            has_digit,
            is_question,
            has_action,
            content,
            task,
        }
    }
    fn any_in(&self, words: &HashSet<String>) -> bool {
        self.tokens.iter().any(|t| words.contains(t))
    }
    /// phrases are pre-padded with one space on each side.
    fn has_phrase(&self, phrases: &[String]) -> bool {
        phrases.iter().any(|p| self.joined.contains(p.as_str()))
    }
    /// Any token containing a digit ("5", "72f", "200ms"); computed once per prompt.
    fn has_digit_token(&self) -> bool {
        self.has_digit
    }
    /// The first thing in the prompt that matches one side of a conflict rule, for display.
    fn first_match(&self, side: &Side) -> Option<String> {
        if let Some(w) = side.tokens.iter().find(|w| self.set.contains(*w)) {
            return Some(w.clone());
        }
        if let Some(p) = side
            .phrases
            .iter()
            .find(|p| self.joined.contains(p.as_str()))
        {
            return Some(display(&p[1..p.len() - 1]));
        }
        if let Some(hit) = side
            .negated
            .as_ref()
            .and_then(|spec| negated_match(&self.tokens, spec))
        {
            return Some(hit);
        }
        for (raw, value, unit) in &self.numbers {
            if side
                .lengths
                .iter()
                .any(|(want, min)| unit == want && value >= min)
            {
                return Some(format!("{} {}", raw, unit));
            }
        }
        None
    }
}

type Found = Vec<(String, Vec<(String, String)>)>;

fn detect(text: &str, lex: &Lexicon) -> (Features, Found) {
    let f = Features::new(text, lex);
    let mut found: Found = Vec::new();
    let count = f.tokens.len();
    // A topic-only ask ("Tell me about AI", "Help me with my presentation") names a subject but no
    // result: only weak verbs, and nothing else (format, number) that says what to produce.
    let topic_only = f.has_phrase(&lex.topic_only_phrases)
        && !f.any_in(&lex.strong_verbs)
        && !f.any_in(&lex.format_markers)
        && !f.has_digit_token();
    if count == 0 || !(f.is_question || f.has_action) || f.content == 0 || topic_only {
        found.push(("MISSING_GOAL".into(), vec![]));
    }
    let goal_missing = !found.is_empty();
    let mut pairs = Vec::new();
    for rule in &lex.conflicts {
        if let (Some(a), Some(b)) = (f.first_match(&rule.a), f.first_match(&rule.b)) {
            pairs.push((a, b));
        }
    }
    if !pairs.is_empty() {
        let p: Vec<String> = pairs
            .iter()
            .map(|(a, b)| format!("pick \"{}\" or \"{}\"", a, b))
            .collect();
        let both: Vec<String> = pairs
            .iter()
            .map(|(a, b)| format!("\"{}\" and \"{}\"", a, b))
            .collect();
        found.push((
            "CONFLICTING_INSTRUCTIONS".into(),
            vec![
                ("pairs".into(), p.join("; ")),
                ("both".into(), both.join("; ")),
            ],
        ));
    }
    // "good" in a greeting is part of the text being transformed, not vague wording.
    // A transform instruction stays a transform here even if the supplied text ends in "?".
    let greeting_transform = f.task == "transform"
        || (f.task == "question"
            && f.tokens
                .first()
                .map(|t| lex.transform_commands.contains(t))
                .unwrap_or(false)
            && lex
                .categories
                .iter()
                .find(|(_, words)| f.any_in(words))
                .map(|(name, _)| name == "transform")
                .unwrap_or(false));
    let vague = f.tokens.iter().enumerate().find(|(i, t)| {
        let greeting = t.as_str() == "good"
            && greeting_transform
            && f.tokens
                .get(i + 1)
                .map(|next| lex.greeting_followers.contains(next))
                .unwrap_or(false);
        lex.vague_tokens.contains(*t) && !greeting
    });
    if let Some((_, word)) = vague {
        if !f.has_digit_token() && !f.any_in(&lex.measure_tokens) {
            found.push((
                "VAGUE_VERBS_OR_QUANTIFIERS".into(),
                vec![("word".into(), word.clone())],
            ));
        }
    }
    if f.task != "question" {
        let task = f.task.as_str();
        if (task == "code" || task == "analysis")
            && !f.any_in(&lex.verification_tokens)
            && !f.has_phrase(&lex.verification_phrases)
        {
            found.push(("MISSING_VERIFICATION".into(), vec![]));
        }
        // Format and limits shape a result: skipped when no result is named yet, and for
        // transformations (translate, convert, proofread), which take both from the input.
        if count >= lex.complex_min_tokens && !goal_missing && task != "transform" {
            let has_format = f.any_in(&lex.format_markers)
                || (task == "code" && f.any_in(&lex.code_format_markers));
            if !has_format {
                found.push(("MISSING_OUTPUT_FORMAT".into(), vec![]));
            }
            if !f.any_in(&lex.constraint_tokens)
                && !f.has_digit_token()
                && !f.has_phrase(&lex.constraint_phrases)
            {
                found.push(("MISSING_CONSTRAINTS".into(), vec![]));
            }
        }
        if (task == "writing" || task == "explain" || task == "planning")
            && !f.any_in(&lex.audience_tokens)
            && !f.has_phrase(&lex.audience_phrases)
        {
            found.push(("MISSING_AUDIENCE_OR_CONTEXT".into(), vec![]));
        }
        // A short open-ended request with nothing that narrows it ("Explain quantum computing",
        // "Give me a workout plan"): no number, format, limit, audience or reference to given text.
        // Unbounded asks such as "Tell me everything about history" are broad whatever the task.
        let unbounded = f.has_phrase(&lex.unbounded_ask_phrases);
        if (lex.broad_tasks.iter().any(|t| t == task) || unbounded)
            && !goal_missing
            && count < lex.complex_min_tokens
            && !f.has_digit_token()
            && !f.any_in(&lex.format_markers)
            && !f.any_in(&lex.constraint_tokens)
            && !f.has_phrase(&lex.constraint_phrases)
            && !f.any_in(&lex.audience_tokens)
            && !f.has_phrase(&lex.audience_phrases)
            && !f.any_in(&lex.deictic_tokens)
        {
            let topic: Vec<&str> = f
                .tokens
                .iter()
                .filter(|t| !lex.content_exclude.contains(*t))
                .map(String::as_str)
                .collect();
            if !topic.is_empty() {
                found.push((
                    "BROAD_REQUEST".into(),
                    vec![("topic".into(), topic.join(" "))],
                ));
            }
        }
    }
    (f, found)
}

fn fill(template: &str, subs: &[(String, String)]) -> String {
    let mut out = template.to_string();
    for (k, v) in subs {
        out = out.replace(&format!("{{{}}}", k), v);
    }
    out
}

/// Line-level LCS diff: ops ' ' (same), '-' (removed), '+' (added).
pub fn line_diff(before: &str, after: &str) -> Vec<(char, String)> {
    let a: Vec<&str> = before.split('\n').collect();
    let b: Vec<&str> = after.split('\n').collect();
    let (la, lb) = (a.len(), b.len());
    let mut lcs = vec![vec![0usize; lb + 1]; la + 1];
    for i in (0..la).rev() {
        for j in (0..lb).rev() {
            lcs[i][j] = if a[i] == b[j] {
                lcs[i + 1][j + 1] + 1
            } else {
                lcs[i + 1][j].max(lcs[i][j + 1])
            };
        }
    }
    let mut out = Vec::new();
    let (mut i, mut j) = (0, 0);
    while i < la && j < lb {
        if a[i] == b[j] {
            out.push((' ', a[i].to_string()));
            i += 1;
            j += 1;
        } else if lcs[i + 1][j] >= lcs[i][j + 1] {
            out.push(('-', a[i].to_string()));
            i += 1;
        } else {
            out.push(('+', b[j].to_string()));
            j += 1;
        }
    }
    out.extend(a[i..].iter().map(|x| ('-', x.to_string())));
    out.extend(b[j..].iter().map(|x| ('+', x.to_string())));
    out
}

fn xml_escape(t: &str) -> String {
    t.replace('&', "&amp;")
        .replace('<', "&lt;")
        .replace('>', "&gt;")
}

fn render(base: &str, sections: &[(&Gap, String)], fmt: &str, meta: (i64, i64, usize)) -> String {
    match fmt {
        "markdown" => {
            let mut parts = vec![format!("## Goal\n{}", base)];
            parts.extend(
                sections
                    .iter()
                    .map(|(g, v)| format!("## {}\n{}", g.markdown_heading, v)),
            );
            parts.join("\n\n")
        }
        "xml" => {
            let mut lines = vec![
                "<prompt>".to_string(),
                format!("  <goal>{}</goal>", xml_escape(base)),
            ];
            lines.extend(
                sections
                    .iter()
                    .map(|(g, v)| format!("  <{0}>{1}</{0}>", g.xml_tag, xml_escape(v))),
            );
            lines.push("</prompt>".into());
            lines.join("\n")
        }
        "scrawl" => {
            let mut lines = vec![format!("# @intent prompt-amplifier/{}", VERSION)];
            let mut fields: Vec<(&str, &str)> = vec![("goal", base)];
            fields.extend(
                sections
                    .iter()
                    .map(|(g, v)| (g.xml_tag.as_str(), v.as_str())),
            );
            for (label, value) in fields {
                for (k, row) in value.split('\n').enumerate() {
                    lines.push(if k == 0 {
                        format!("# {}: {}", label, row)
                    } else {
                        format!("#   {}", row)
                    });
                }
            }
            let (sc, action, gaps) = meta;
            lines.push(format!(
                "# @clarity score={} action={} gaps={}",
                sc,
                policy::action_name(action),
                gaps
            ));
            for (reg, val) in [("R1", sc), ("R2", action), ("R3", gaps as i64)] {
                lines.push(format!(
                    "R9 = state.compare_and_swap({}, expected=0, new={})",
                    reg, val
                ));
            }
            lines.extend(
                ["yield R1", "yield R2", "yield R3", "halt"]
                    .iter()
                    .map(|x| x.to_string()),
            );
            lines.join("\n")
        }
        _ => {
            if sections.is_empty() {
                return base.to_string();
            }
            let rows: Vec<String> = sections
                .iter()
                .map(|(g, v)| format!("{}: {}", g.plain_label, v))
                .collect();
            format!("{}\n\n{}", base, rows.join("\n"))
        }
    }
}

/// Analyze one prompt; returns the same JSON report as the Python engine.
pub fn analyze(prompt: &str, fmt: &str, answers: &[(String, String)]) -> Json {
    let lex = lexicon();
    let text = normalize_newlines(prompt);
    let answer = |code: &str| -> String {
        answers
            .iter()
            .rev()
            .find(|(k, _)| k == code)
            .map(|(_, v)| ascii_trim(v).to_string())
            .unwrap_or_default()
    };
    let (features, found) = detect(&text, lex);
    let by_id = |id: i64| {
        lex.gaps
            .iter()
            .find(|g| g.id == id)
            .expect("gap ids 1-8 in lexicon")
    };
    let mut flags = [false; policy::GAP_COUNT];
    for (i, slot) in flags.iter_mut().enumerate() {
        let code = &by_id(i as i64 + 1).code;
        *slot = found.iter().any(|(c, _)| c == code);
    }
    let clarity = policy::score(&flags);
    let action = policy::action_for(clarity);
    let (ordered, top_sev) = policy::classify(&flags);
    let (budget, show) = policy::coach(action, ordered.len() as i64, top_sev == 3);
    let (fmt_id, mode) = policy::select_format(policy::format_id(fmt), action);
    let fmt_name = policy::format_name(fmt_id);

    struct Built<'a> {
        gap: &'a Gap,
        why: String,
        question: String,
        placeholder: String,
        evidence: String,
    }
    let mut built: Vec<Built> = Vec::new();
    for id in &ordered {
        let g = by_id(*id);
        let subs = &found.iter().find(|(c, _)| *c == g.code).expect("found").1;
        let get = |k: &str| {
            subs.iter()
                .find(|(key, _)| key == k)
                .map(|(_, v)| v.clone())
        };
        built.push(Built {
            gap: g,
            why: fill(&g.why, subs),
            question: fill(&g.question, subs),
            placeholder: fill(&g.placeholder, subs),
            evidence: get("word")
                .or_else(|| get("pairs"))
                .or_else(|| get("topic"))
                .unwrap_or_default(),
        });
    }
    let shown: Vec<&Built> = if show == 1 {
        built.iter().collect()
    } else {
        Vec::new()
    };
    let gap_json: Vec<Json> = shown
        .iter()
        .map(|b| {
            obj(vec![
                ("code", s(&b.gap.code)),
                ("id", n(b.gap.id)),
                ("severity", s(&b.gap.severity)),
                ("weight", n(b.gap.weight)),
                ("title", s(&b.gap.title)),
                ("why", s(&b.why)),
                ("question", s(&b.question)),
                (
                    "fix",
                    Json::Str(format!("{}: {}", b.gap.plain_label, b.placeholder)),
                ),
                ("placeholder", s(&b.placeholder)),
                ("evidence", s(&b.evidence)),
            ])
        })
        .collect();
    let questions: Vec<Json> = shown
        .iter()
        .take(budget as usize)
        .map(|b| {
            obj(vec![
                ("code", s(&b.gap.code)),
                ("question", s(&b.question)),
                ("answer", Json::Str(answer(&b.gap.code))),
            ])
        })
        .collect();
    let selected: Vec<&&Built> = match mode {
        0 => Vec::new(),
        1 => shown.iter().take(budget.max(1) as usize).collect(),
        _ => shown.iter().collect(),
    };
    let mut sections: Vec<(&Gap, String)> = Vec::new();
    for code in &lex.section_order {
        if let Some(b) = selected.iter().find(|b| &b.gap.code == code) {
            let a = answer(code);
            sections.push((
                b.gap,
                if a.is_empty() {
                    b.placeholder.clone()
                } else {
                    a
                },
            ));
        }
    }
    let base = ascii_trim(&text);
    let amplified = if mode == 0 && fmt_name == "plain" {
        text.clone()
    } else {
        render(base, &sections, fmt_name, (clarity, action, built.len()))
    };
    let chars = text.chars().count() as i64;
    let diff: Vec<Json> = line_diff(&text, &amplified)
        .into_iter()
        .map(|(op, t)| {
            obj(vec![
                ("op", Json::Str(op.to_string())),
                ("text", Json::Str(t)),
            ])
        })
        .collect();
    let suppressed: Vec<Json> = if show == 1 {
        vec![]
    } else {
        built.iter().map(|b| s(&b.gap.code)).collect()
    };
    obj(vec![
        ("engine_version", s(VERSION)),
        ("prompt", Json::Str(text.clone())),
        (
            "stats",
            obj(vec![
                ("chars", n(chars)),
                ("words", n(count_words(&text) as i64)),
                ("tokens_est", n((chars + 3) / 4)),
            ]),
        ),
        ("task", Json::Str(features.task.clone())),
        ("clarity_score", n(clarity)),
        ("action", s(policy::action_name(action))),
        ("severity", s(policy::severity_name(top_sev))),
        ("gaps", Json::Arr(gap_json)),
        ("suppressed_gaps", Json::Arr(suppressed)),
        ("questions", Json::Arr(questions)),
        ("format", s(fmt_name)),
        ("mode", n(mode)),
        ("changed", Json::Bool(amplified != text)),
        ("amplified", Json::Str(amplified)),
        ("diff", Json::Arr(diff)),
    ])
}

/// Answers from a JSON object {CODE: "text"}; non-string values are ignored (as in Python).
pub fn answers_from(v: Option<&Json>) -> Vec<(String, String)> {
    match v {
        Some(Json::Obj(items)) => items
            .iter()
            .filter_map(|(k, v)| v.as_str().map(|t| (k.clone(), t.to_string())))
            .collect(),
        _ => Vec::new(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn codes(a: &Json) -> Vec<String> {
        a.get("gaps")
            .and_then(Json::as_arr)
            .unwrap()
            .iter()
            .map(|g| g.get("code").unwrap().as_str().unwrap().to_string())
            .collect()
    }

    #[test]
    fn tokenizes_ascii_only() {
        assert_eq!(
            tokenize("Don't  STOP-now 42x"),
            vec!["don", "t", "stop", "now", "42x"]
        );
    }

    #[test]
    fn clear_question_passes_through_unchanged() {
        let a = analyze("What is the capital of France?", "plain", &[]);
        assert_eq!(a.get("action").unwrap().as_str(), Some("pass_through"));
        assert_eq!(
            a.get("amplified").unwrap().as_str(),
            Some("What is the capital of France?")
        );
        assert_eq!(a.get("changed"), Some(&Json::Bool(false)));
    }

    #[test]
    fn vague_fragment_is_amplified() {
        let a = analyze("Make it better", "plain", &[]);
        assert_eq!(a.get("clarity_score").unwrap().as_i64(), Some(50));
        assert_eq!(
            codes(&a),
            vec!["MISSING_GOAL", "VAGUE_VERBS_OR_QUANTIFIERS"]
        );
    }

    fn all_codes(a: &Json) -> Vec<String> {
        let mut result = codes(a);
        if let Some(suppressed) = a.get("suppressed_gaps").and_then(Json::as_arr) {
            result.extend(
                suppressed
                    .iter()
                    .filter_map(Json::as_str)
                    .map(str::to_string),
            );
        }
        result
    }

    #[test]
    fn unbounded_asks_are_broad() {
        for prompt in [
            "Tell me everything about history.",
            "Tell me all about astronomy",
            "Give me everything about volcanoes",
        ] {
            let a = analyze(prompt, "plain", &[]);
            assert!(codes(&a).contains(&"BROAD_REQUEST".to_string()), "{prompt}");
            assert_ne!(
                a.get("action").unwrap().as_str(),
                Some("pass_through"),
                "{prompt}"
            );
        }
        let a = analyze("Tell me everything about history.", "plain", &[]);
        assert_eq!(a.get("clarity_score").unwrap().as_i64(), Some(85));
        assert_eq!(
            evidence(&a, "BROAD_REQUEST").as_deref(),
            Some("everything history")
        );
    }

    #[test]
    fn narrowed_unbounded_asks_are_not_broad() {
        for prompt in [
            "Tell me everything about history in 5 sentences.",
            "Tell me everything about history as a table.",
            "Tell me everything about this history.",
            "Tell me everything about history for beginners.",
            "What is the capital of France?",
        ] {
            let a = analyze(prompt, "plain", &[]);
            assert!(
                !all_codes(&a).contains(&"BROAD_REQUEST".to_string()),
                "{prompt}"
            );
        }
    }

    #[test]
    fn translated_greetings_are_not_vague() {
        let mut prompts: Vec<String> = ["morning", "afternoon", "evening", "night", "day"]
            .iter()
            .map(|greeting| format!("Translate 'Good {greeting}' into French."))
            .collect();
        prompts.extend([
            "Translate 'Good morning, how are you?' into Spanish.".to_string(),
            "Convert good morning to uppercase.".to_string(),
            "Proofread Good night".to_string(),
        ]);
        for prompt in prompts {
            let a = analyze(&prompt, "plain", &[]);
            assert!(
                !all_codes(&a).contains(&"VAGUE_VERBS_OR_QUANTIFIERS".to_string()),
                "{prompt}"
            );
            assert_eq!(
                a.get("action").unwrap().as_str(),
                Some("pass_through"),
                "{prompt}"
            );
        }
    }

    #[test]
    fn transformed_greetings_ending_in_question_mark_are_not_vague() {
        let mut prompts =
            vec!["Translate into French: Good morning, where is the train station?".to_string()];
        for command in [
            "Translate",
            "Convert",
            "Transcribe",
            "Transliterate",
            "Proofread",
            "Spellcheck",
        ] {
            for greeting in ["morning", "afternoon", "evening", "night", "day"] {
                prompts.push(format!(
                    "{command}: Good {greeting}, where is the train station?"
                ));
            }
        }
        for prompt in prompts {
            let a = analyze(&prompt, "plain", &[]);
            assert_eq!(
                a.get("task").unwrap().as_str(),
                Some("question"),
                "{prompt}"
            );
            assert!(
                !all_codes(&a).contains(&"VAGUE_VERBS_OR_QUANTIFIERS".to_string()),
                "{prompt}"
            );
            assert_eq!(
                a.get("clarity_score").unwrap().as_i64(),
                Some(100),
                "{prompt}"
            );
            assert_eq!(
                a.get("action").unwrap().as_str(),
                Some("pass_through"),
                "{prompt}"
            );
        }
    }

    #[test]
    fn other_vague_words_before_question_mark_are_still_flagged() {
        for (prompt, word) in [
            ("What does translate mean, good morning?", "good"),
            ("Is it polite to say good morning?", "good"),
            ("Write a good morning message?", "good"),
            ("Good morning, where is the train station?", "good"),
            ("Translate good advice into French?", "good"),
            (
                "Translate into French: Good morning, where is the interesting station?",
                "interesting",
            ),
            (
                "Translate Python code: Good morning, where is the station?",
                "good",
            ),
        ] {
            let a = analyze(prompt, "plain", &[]);
            assert_eq!(
                evidence(&a, "VAGUE_VERBS_OR_QUANTIFIERS").as_deref(),
                Some(word),
                "{prompt}"
            );
        }
        for prompt in ["", "?"] {
            assert!(!all_codes(&analyze(prompt, "plain", &[]))
                .contains(&"VAGUE_VERBS_OR_QUANTIFIERS".to_string()));
        }
    }

    #[test]
    fn other_vague_words_are_still_flagged() {
        for (prompt, word) in [
            ("Write a good story", "good"),
            ("Write a good morning", "good"),
            ("Translate good advice into French.", "good"),
            (
                "Translate good morning and make it interesting into French.",
                "interesting",
            ),
        ] {
            let a = analyze(prompt, "plain", &[]);
            assert_eq!(
                evidence(&a, "VAGUE_VERBS_OR_QUANTIFIERS").as_deref(),
                Some(word),
                "{prompt}"
            );
        }
    }

    #[test]
    fn conflicts_are_detected() {
        let a = analyze(
            "Give me a brief but exhaustive overview of quantum computing for beginners.",
            "plain",
            &[],
        );
        assert!(codes(&a).contains(&"CONFLICTING_INSTRUCTIONS".to_string()));
    }

    #[test]
    fn answers_replace_placeholders() {
        let ans = vec![("MISSING_OUTPUT_FORMAT".to_string(), " a table ".to_string())];
        let a = analyze(
            "Write a blog post about remote work productivity tips",
            "plain",
            &ans,
        );
        assert!(a
            .get("amplified")
            .unwrap()
            .as_str()
            .unwrap()
            .ends_with("Output: a table"));
    }

    fn evidence(a: &Json, code: &str) -> Option<String> {
        a.get("gaps")?
            .as_arr()?
            .iter()
            .find(|g| g.get("code").and_then(Json::as_str) == Some(code))?
            .get("evidence")?
            .as_str()
            .map(str::to_string)
    }

    #[test]
    fn numbers_with_units_reads_commas_hyphens_and_skips_glued_digits() {
        let got = numbers_with_units("at least 3,000 words, a 10-page memo, R2 x86 72F");
        let want: Vec<(String, i64, String)> = vec![
            ("3,000".into(), 3000, "words".into()),
            ("10".into(), 10, "page".into()),
            ("72".into(), 72, "f".into()),
        ];
        assert_eq!(got, want);
    }

    #[test]
    fn topic_only_and_broad_asks() {
        let a = analyze("Tell me about AI", "plain", &[]);
        assert_eq!(codes(&a), vec!["MISSING_GOAL"]);
        let b = analyze("Give me a workout plan", "plain", &[]);
        assert_eq!(b.get("action").unwrap().as_str(), Some("light_polish"));
        assert_eq!(evidence(&b, "BROAD_REQUEST").as_deref(), Some("workout"));
        let c = analyze("Convert 72F to Celsius", "plain", &[]);
        assert_eq!(c.get("action").unwrap().as_str(), Some("pass_through"));
    }

    #[test]
    fn boundary_aware_and_numeric_conflicts() {
        let a = analyze(
            "Write a function in Python that parses ISO dates, with no code comments",
            "plain",
            &[],
        );
        assert!(!codes(&a).contains(&"CONFLICTING_INSTRUCTIONS".to_string()));
        let b = analyze(
            "Without writing any code, implement a binary search in Rust.",
            "plain",
            &[],
        );
        assert!(evidence(&b, "CONFLICTING_INSTRUCTIONS")
            .unwrap()
            .contains("without writing any code"));
        let c = analyze(
            "Write a short story, at least 5000 words, about a lighthouse keeper.",
            "plain",
            &[],
        );
        assert!(evidence(&c, "CONFLICTING_INSTRUCTIONS")
            .unwrap()
            .contains("5000 words"));
        let d = analyze(
            "Write a short 500-word story about a fox for kids.",
            "plain",
            &[],
        );
        assert!(!codes(&d).contains(&"CONFLICTING_INSTRUCTIONS".to_string()));
    }

    #[test]
    fn diff_marks_added_lines() {
        let d = line_diff("a\nb", "a\nb\n\nc");
        assert_eq!(
            d,
            vec![
                (' ', "a".into()),
                (' ', "b".into()),
                ('+', "".into()),
                ('+', "c".into())
            ]
        );
    }
}
