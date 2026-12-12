// SPDX-License-Identifier: Apache-2.0
// Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
// Prompt Amplifier: https://github.com/ZodiacDog/Prompt-Amplifier · contributor: Korg (AI assistant)
//! Deterministic, offline intent analyzer and fluency coach: the exact twin of
//! prompt_amplifier/analyzer.py. The word lists are the same lexicon.json, embedded at build time.

use crate::json::{self, n, obj, s, Json};
use crate::policy;
use std::collections::HashSet;
use std::sync::OnceLock;

pub const VERSION: &str = "1.0.0";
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

pub struct Conflict {
    a_tokens: Vec<String>,
    a_phrases: Vec<String>,
    b_tokens: Vec<String>,
    b_phrases: Vec<String>,
}

pub struct Lexicon {
    question_starters: HashSet<String>,
    polite_openers: Vec<Vec<String>>,
    action_verbs: HashSet<String>,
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
    v.get(key).map(Json::str_list).unwrap_or_default().into_iter().collect()
}
fn list_of(v: &Json, key: &str) -> Vec<String> {
    v.get(key).map(Json::str_list).unwrap_or_default()
}
fn text_of(v: &Json, key: &str) -> String {
    v.get(key).and_then(Json::as_str).unwrap_or("").to_string()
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
            .map(|cats| cats.iter().map(|c| (text_of(c, "name"), set_of(c, "tokens"))).collect())
            .unwrap_or_default();
        let conflicts = v
            .get("conflicts")
            .and_then(Json::as_arr)
            .map(|rules| {
                rules
                    .iter()
                    .map(|r| Conflict {
                        a_tokens: list_of(r, "a_tokens"),
                        a_phrases: list_of(r, "a_phrases"),
                        b_tokens: list_of(r, "b_tokens"),
                        b_phrases: list_of(r, "b_phrases"),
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
        Lexicon {
            question_starters: set_of(&v, "question_starters"),
            polite_openers: v
                .get("polite_openers")
                .and_then(Json::as_arr)
                .map(|a| a.iter().map(Json::str_list).collect())
                .unwrap_or_default(),
            action_verbs: set_of(&v, "action_verbs"),
            content_exclude: exclude,
            categories,
            format_markers: set_of(&v, "format_markers"),
            code_format_markers: set_of(&v, "code_format_markers"),
            constraint_tokens: set_of(&v, "constraint_tokens"),
            constraint_phrases: list_of(&v, "constraint_phrases"),
            audience_tokens: set_of(&v, "audience_tokens"),
            audience_phrases: list_of(&v, "audience_phrases"),
            verification_tokens: set_of(&v, "verification_tokens"),
            verification_phrases: list_of(&v, "verification_phrases"),
            vague_tokens: set_of(&v, "vague_tokens"),
            measure_tokens: set_of(&v, "measure_tokens"),
            conflicts,
            complex_min_tokens: v.get("complex_min_tokens").and_then(Json::as_i64).unwrap_or(6) as usize,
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

struct Features {
    tokens: Vec<String>,
    set: HashSet<String>,
    joined: String,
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
        let content = tokens.iter().filter(|t| !lex.content_exclude.contains(*t)).count();
        let mut task = if is_question { "question" } else { "general" }.to_string();
        if !is_question {
            if let Some((name, _)) = lex.categories.iter().find(|(_, words)| tokens.iter().any(|t| words.contains(t))) {
                task = name.clone();
            }
        }
        Features { tokens, set, joined, is_question, has_action, content, task }
    }
    fn any_in(&self, words: &HashSet<String>) -> bool {
        self.tokens.iter().any(|t| words.contains(t))
    }
    fn has_phrase(&self, phrases: &[String]) -> bool {
        phrases.iter().any(|p| self.joined.contains(&format!(" {} ", p)))
    }
    fn has_digit_token(&self) -> bool {
        self.tokens.iter().any(|t| t.chars().all(|c| c.is_ascii_digit()))
    }
    fn first_match(&self, words: &[String], phrases: &[String]) -> Option<String> {
        if let Some(w) = words.iter().find(|w| self.set.contains(*w)) {
            return Some(w.clone());
        }
        phrases.iter().find(|p| self.joined.contains(&format!(" {} ", p))).map(|p| display(p))
    }
}

type Found = Vec<(String, Vec<(String, String)>)>;

fn detect(text: &str, lex: &Lexicon) -> (Features, Found) {
    let f = Features::new(text, lex);
    let mut found: Found = Vec::new();
    let count = f.tokens.len();
    if count == 0 || !(f.is_question || f.has_action) || f.content == 0 {
        found.push(("MISSING_GOAL".into(), vec![]));
    }
    let mut pairs = Vec::new();
    for rule in &lex.conflicts {
        if let (Some(a), Some(b)) =
            (f.first_match(&rule.a_tokens, &rule.a_phrases), f.first_match(&rule.b_tokens, &rule.b_phrases))
        {
            pairs.push((a, b));
        }
    }
    if !pairs.is_empty() {
        let p: Vec<String> = pairs.iter().map(|(a, b)| format!("pick \"{}\" or \"{}\"", a, b)).collect();
        let both: Vec<String> = pairs.iter().map(|(a, b)| format!("\"{}\" and \"{}\"", a, b)).collect();
        found.push((
            "CONFLICTING_INSTRUCTIONS".into(),
            vec![("pairs".into(), p.join("; ")), ("both".into(), both.join("; "))],
        ));
    }
    if let Some(word) = f.tokens.iter().find(|t| lex.vague_tokens.contains(*t)) {
        if !f.has_digit_token() && !f.any_in(&lex.measure_tokens) {
            found.push(("VAGUE_VERBS_OR_QUANTIFIERS".into(), vec![("word".into(), word.clone())]));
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
        if count >= lex.complex_min_tokens {
            let has_format = f.any_in(&lex.format_markers) || (task == "code" && f.any_in(&lex.code_format_markers));
            if !has_format {
                found.push(("MISSING_OUTPUT_FORMAT".into(), vec![]));
            }
            if !f.any_in(&lex.constraint_tokens) && !f.has_digit_token() && !f.has_phrase(&lex.constraint_phrases) {
                found.push(("MISSING_CONSTRAINTS".into(), vec![]));
            }
        }
        if (task == "writing" || task == "explain" || task == "planning")
            && !f.any_in(&lex.audience_tokens)
            && !f.has_phrase(&lex.audience_phrases)
        {
            found.push(("MISSING_AUDIENCE_OR_CONTEXT".into(), vec![]));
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
            lcs[i][j] = if a[i] == b[j] { lcs[i + 1][j + 1] + 1 } else { lcs[i + 1][j].max(lcs[i][j + 1]) };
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
    t.replace('&', "&amp;").replace('<', "&lt;").replace('>', "&gt;")
}

fn render(base: &str, sections: &[(&Gap, String)], fmt: &str, meta: (i64, i64, usize)) -> String {
    match fmt {
        "markdown" => {
            let mut parts = vec![format!("## Goal\n{}", base)];
            parts.extend(sections.iter().map(|(g, v)| format!("## {}\n{}", g.markdown_heading, v)));
            parts.join("\n\n")
        }
        "xml" => {
            let mut lines = vec!["<prompt>".to_string(), format!("  <goal>{}</goal>", xml_escape(base))];
            lines.extend(sections.iter().map(|(g, v)| format!("  <{0}>{1}</{0}>", g.xml_tag, xml_escape(v))));
            lines.push("</prompt>".into());
            lines.join("\n")
        }
        "scrawl" => {
            let mut lines = vec![format!("# @intent prompt-amplifier/{}", VERSION)];
            let mut fields: Vec<(&str, &str)> = vec![("goal", base)];
            fields.extend(sections.iter().map(|(g, v)| (g.xml_tag.as_str(), v.as_str())));
            for (label, value) in fields {
                for (k, row) in value.split('\n').enumerate() {
                    lines.push(if k == 0 { format!("# {}: {}", label, row) } else { format!("#   {}", row) });
                }
            }
            let (sc, action, gaps) = meta;
            lines.push(format!("# @clarity score={} action={} gaps={}", sc, policy::action_name(action), gaps));
            for (reg, val) in [("R1", sc), ("R2", action), ("R3", gaps as i64)] {
                lines.push(format!("R9 = state.compare_and_swap({}, expected=0, new={})", reg, val));
            }
            lines.extend(["yield R1", "yield R2", "yield R3", "halt"].iter().map(|x| x.to_string()));
            lines.join("\n")
        }
        _ => {
            if sections.is_empty() {
                return base.to_string();
            }
            let rows: Vec<String> = sections.iter().map(|(g, v)| format!("{}: {}", g.plain_label, v)).collect();
            format!("{}\n\n{}", base, rows.join("\n"))
        }
    }
}

/// Analyze one prompt; returns the same JSON report as the Python engine.
pub fn analyze(prompt: &str, fmt: &str, answers: &[(String, String)]) -> Json {
    let lex = lexicon();
    let text = normalize_newlines(prompt);
    let answer = |code: &str| -> String {
        answers.iter().rev().find(|(k, _)| k == code).map(|(_, v)| ascii_trim(v).to_string()).unwrap_or_default()
    };
    let (features, found) = detect(&text, lex);
    let by_id = |id: i64| lex.gaps.iter().find(|g| g.id == id).expect("gap ids 1-7 in lexicon");
    let mut flags = [false; 7];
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
        let get = |k: &str| subs.iter().find(|(key, _)| key == k).map(|(_, v)| v.clone());
        built.push(Built {
            gap: g,
            why: fill(&g.why, subs),
            question: fill(&g.question, subs),
            placeholder: fill(&g.placeholder, subs),
            evidence: get("word").or_else(|| get("pairs")).unwrap_or_default(),
        });
    }
    let shown: Vec<&Built> = if show == 1 { built.iter().collect() } else { Vec::new() };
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
                ("fix", Json::Str(format!("{}: {}", b.gap.plain_label, b.placeholder))),
                ("placeholder", s(&b.placeholder)),
                ("evidence", s(&b.evidence)),
            ])
        })
        .collect();
    let questions: Vec<Json> = shown
        .iter()
        .take(budget as usize)
        .map(|b| obj(vec![("code", s(&b.gap.code)), ("question", s(&b.question)), ("answer", Json::Str(answer(&b.gap.code)))]))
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
            sections.push((b.gap, if a.is_empty() { b.placeholder.clone() } else { a }));
        }
    }
    let base = ascii_trim(&text);
    let amplified = if mode == 0 && fmt_name == "plain" {
        text.clone()
    } else {
        render(base, &sections, fmt_name, (clarity, action, built.len()))
    };
    let chars = text.chars().count() as i64;
    let diff: Vec<Json> =
        line_diff(&text, &amplified).into_iter().map(|(op, t)| obj(vec![("op", Json::Str(op.to_string())), ("text", Json::Str(t))])).collect();
    let suppressed: Vec<Json> = if show == 1 { vec![] } else { built.iter().map(|b| s(&b.gap.code)).collect() };
    obj(vec![
        ("engine_version", s(VERSION)),
        ("prompt", Json::Str(text.clone())),
        ("stats", obj(vec![("chars", n(chars)), ("words", n(count_words(&text) as i64)), ("tokens_est", n((chars + 3) / 4))])),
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
        Some(Json::Obj(items)) => {
            items.iter().filter_map(|(k, v)| v.as_str().map(|t| (k.clone(), t.to_string()))).collect()
        }
        _ => Vec::new(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn codes(a: &Json) -> Vec<String> {
        a.get("gaps").and_then(Json::as_arr).unwrap().iter().map(|g| g.get("code").unwrap().as_str().unwrap().to_string()).collect()
    }

    #[test]
    fn tokenizes_ascii_only() {
        assert_eq!(tokenize("Don't  STOP-now 42x"), vec!["don", "t", "stop", "now", "42x"]);
    }

    #[test]
    fn clear_question_passes_through_unchanged() {
        let a = analyze("What is the capital of France?", "plain", &[]);
        assert_eq!(a.get("action").unwrap().as_str(), Some("pass_through"));
        assert_eq!(a.get("amplified").unwrap().as_str(), Some("What is the capital of France?"));
        assert_eq!(a.get("changed"), Some(&Json::Bool(false)));
    }

    #[test]
    fn vague_fragment_is_amplified() {
        let a = analyze("Make it better", "plain", &[]);
        assert_eq!(a.get("clarity_score").unwrap().as_i64(), Some(50));
        assert_eq!(codes(&a), vec!["MISSING_GOAL", "VAGUE_VERBS_OR_QUANTIFIERS"]);
    }

    #[test]
    fn conflicts_are_detected() {
        let a = analyze("Give me a brief but exhaustive overview of quantum computing for beginners.", "plain", &[]);
        assert!(codes(&a).contains(&"CONFLICTING_INSTRUCTIONS".to_string()));
    }

    #[test]
    fn answers_replace_placeholders() {
        let ans = vec![("MISSING_OUTPUT_FORMAT".to_string(), " a table ".to_string())];
        let a = analyze("Write a blog post about remote work productivity tips", "plain", &ans);
        assert!(a.get("amplified").unwrap().as_str().unwrap().ends_with("Output: a table"));
    }

    #[test]
    fn diff_marks_added_lines() {
        let d = line_diff("a\nb", "a\nb\n\nc");
        assert_eq!(d, vec![(' ', "a".into()), (' ', "b".into()), ('+', "".into()), ('+', "c".into())]);
    }
}
