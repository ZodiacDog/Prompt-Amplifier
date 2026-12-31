// SPDX-License-Identifier: Apache-2.0
// Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
// Prompt Amplifier: https://github.com/ZodiacDog/Prompt-Amplifier · contributor: Korg (AI assistant)
//! prompt-amp-rs: the Rust engine of Prompt Amplifier. Same analyzer, gap codes, scoring,
//! output formats, library file, CLI commands and web workbench as the Python engine.
//! Zero external crates.

mod ai;
mod analyzer;
mod json;
mod library;
mod policy;
mod server;

use json::Json;
use library::Library;
use std::io::{BufRead, IsTerminal, Read, Write};
use std::time::Instant;

const USAGE: &str = "prompt-amp-rs 1.1.1 (rust) - intent linter, fluency coach and prompt library for any AI/SI

usage:
  prompt-amp-rs analyze [TEXT...] [-f FILE] [--format plain|markdown|xml|scrawl] [--answer CODE=TEXT]... [--fail-under N] [--json]
  prompt-amp-rs amplify [TEXT...] [-f FILE] [--format F] [--answer CODE=TEXT]... [--ai-rewrite --ai-endpoint URL --ai-model M --ai-key K] [--json]
  prompt-amp-rs coach   [TEXT...] [-f FILE] [--format F] [--json]
  prompt-amp-rs library list [-q TEXT] [--folder F] [--tag T] [--sort custom|recent|most_used|title|folder] [--favorites] [--json]
  prompt-amp-rs library add --title T [--body B | --file F] [--folder F] [--tags a,b] [--favorite] [--format F] [--json]
  prompt-amp-rs library show ID [--var NAME=VALUE]... [--json]
  prompt-amp-rs library delete ID
  prompt-amp-rs library export [--format json|markdown] [-o FILE]
  prompt-amp-rs library import PATH [--format json|markdown] [--mode merge|replace] [--json]
  prompt-amp-rs chips [--json]
  prompt-amp-rs serve [--host 127.0.0.1] [--port 8765]
  prompt-amp-rs batch            (JSON Lines in, one analysis per line out)
  prompt-amp-rs bench [--suite benchmarks/eval_suite.json] [--iterations 200]
  prompt-amp-rs policy-table     (every SCRAWL policy input combination, for parity checks)
global: --store PATH (default $PROMPT_AMPLIFIER_STORE or ~/.prompt-amplifier/library.json), --version";

const VALUE_FLAGS: [&str; 18] = [
    "-f",
    "--file",
    "--format",
    "--answer",
    "--fail-under",
    "--ai-endpoint",
    "--ai-model",
    "--ai-key",
    "--store",
    "-q",
    "--query",
    "--folder",
    "--tag",
    "--sort",
    "--title",
    "--body",
    "--tags",
    "--var",
];
const MORE_VALUE_FLAGS: [&str; 7] = [
    "-o",
    "--output",
    "--mode",
    "--host",
    "--port",
    "--suite",
    "--iterations",
];

struct Args {
    pos: Vec<String>,
    flags: Vec<(String, String)>,
}

impl Args {
    fn parse(argv: &[String]) -> Result<Args, String> {
        let (mut pos, mut flags) = (Vec::new(), Vec::new());
        let mut i = 0;
        while i < argv.len() {
            let a = &argv[i];
            if let Some((k, v)) = a.split_once('=').filter(|(k, _)| k.starts_with("--")) {
                flags.push((k.to_string(), v.to_string()));
            } else if VALUE_FLAGS.contains(&a.as_str()) || MORE_VALUE_FLAGS.contains(&a.as_str()) {
                let v = argv
                    .get(i + 1)
                    .ok_or_else(|| format!("{} needs a value", a))?;
                flags.push((a.clone(), v.clone()));
                i += 1;
            } else if a.starts_with('-') && a.len() > 1 {
                flags.push((a.clone(), String::new()));
            } else {
                pos.push(a.clone());
            }
            i += 1;
        }
        Ok(Args { pos, flags })
    }
    fn get(&self, names: &[&str]) -> Option<String> {
        self.flags
            .iter()
            .rev()
            .find(|(k, _)| names.contains(&k.as_str()))
            .map(|(_, v)| v.clone())
    }
    fn all(&self, name: &str) -> Vec<String> {
        self.flags
            .iter()
            .filter(|(k, _)| k == name)
            .map(|(_, v)| v.clone())
            .collect()
    }
    fn has(&self, name: &str) -> bool {
        self.flags.iter().any(|(k, _)| k == name)
    }
}

fn print_json(v: &Json) {
    println!("{}", v.to_pretty());
}

fn read_prompt(a: &Args, skip: usize) -> Result<String, String> {
    if let Some(f) = a.get(&["-f", "--file"]) {
        return std::fs::read_to_string(&f).map_err(|e| format!("{}: {}", f, e));
    }
    if a.pos.len() > skip {
        return Ok(a.pos[skip..].join(" "));
    }
    if !std::io::stdin().is_terminal() {
        let mut t = String::new();
        std::io::stdin()
            .read_to_string(&mut t)
            .map_err(|e| e.to_string())?;
        return Ok(t);
    }
    Err("give the prompt as an argument, with -f FILE, or on stdin".into())
}

fn answers(a: &Args) -> Result<Vec<(String, String)>, String> {
    a.all("--answer")
        .into_iter()
        .map(|p| {
            p.split_once('=')
                .map(|(c, t)| (c.trim().to_ascii_uppercase(), t.to_string()))
                .ok_or(format!("--answer needs CODE=TEXT, got '{}'", p))
        })
        .collect()
}

fn fmt_arg(a: &Args) -> Result<String, String> {
    let f = a.get(&["--format"]).unwrap_or_else(|| "plain".into());
    if analyzer::FORMATS.contains(&f.as_str()) {
        Ok(f)
    } else {
        Err(format!(
            "--format must be one of {}",
            analyzer::FORMATS.join(", ")
        ))
    }
}

fn st(v: &Json, k: &str) -> String {
    v.get(k).and_then(Json::as_str).unwrap_or("").to_string()
}

fn report(a: &Json, show_amplified: bool) {
    println!(
        "Clarity {}/100 · {} · task: {}",
        a.get("clarity_score").and_then(Json::as_i64).unwrap_or(0),
        st(a, "action").replace('_', " ").to_uppercase(),
        st(a, "task")
    );
    let sup = a
        .get("suppressed_gaps")
        .map(Json::str_list)
        .unwrap_or_default();
    if !sup.is_empty() {
        println!(
            "  (zero-nag: {} minor note(s) suppressed: {})",
            sup.len(),
            sup.join(", ")
        );
    }
    for g in a.get("gaps").and_then(Json::as_arr).into_iter().flatten() {
        println!(
            "  [{}] {}: {}",
            st(g, "severity"),
            st(g, "code"),
            st(g, "why")
        );
        println!("         fix: {}", st(g, "fix"));
    }
    let qs = a
        .get("questions")
        .and_then(Json::as_arr)
        .cloned()
        .unwrap_or_default();
    if !qs.is_empty() {
        println!("Questions:");
        for (i, q) in qs.iter().enumerate() {
            let ans = st(q, "answer");
            println!(
                "  {}. {}{}",
                i + 1,
                st(q, "question"),
                if ans.is_empty() {
                    String::new()
                } else {
                    format!("  -> {}", ans)
                }
            );
        }
    }
    if show_amplified {
        if a.get("changed") == Some(&Json::Bool(true)) {
            println!("\nAmplified ({}):", st(a, "format"));
        } else {
            println!("\nPrompt is clear; passed through unchanged:");
        }
        println!("{}", st(a, "amplified"));
    }
}

fn run(argv: Vec<String>) -> Result<i32, String> {
    let a = Args::parse(&argv)?;
    if a.has("--version") || a.has("-V") {
        println!("prompt-amp-rs {} (rust)", analyzer::VERSION);
        return Ok(0);
    }
    if a.has("--help") || a.has("-h") || a.pos.is_empty() {
        println!("{}", USAGE);
        return Ok(if a.pos.is_empty() && !a.has("--help") && !a.has("-h") {
            2
        } else {
            0
        });
    }
    let store = a.get(&["--store"]);
    let json_out = a.has("--json");
    match a.pos[0].as_str() {
        "analyze" => {
            let r = analyzer::analyze(&read_prompt(&a, 1)?, &fmt_arg(&a)?, &answers(&a)?);
            if json_out {
                print_json(&r);
            } else {
                report(&r, true);
            }
            let fail = a
                .get(&["--fail-under"])
                .map(|x| x.parse::<i64>().map_err(|_| "--fail-under needs a number"))
                .transpose()?;
            Ok(i32::from(fail.is_some_and(|f| {
                r.get("clarity_score").and_then(Json::as_i64).unwrap_or(0) < f
            })))
        }
        "amplify" => {
            let prompt = read_prompt(&a, 1)?;
            let mut r = analyzer::analyze(&prompt, &fmt_arg(&a)?, &answers(&a)?);
            if a.has("--ai-rewrite") {
                let endpoint = a
                    .get(&["--ai-endpoint"])
                    .or_else(|| std::env::var("PROMPT_AMPLIFIER_AI_ENDPOINT").ok())
                    .ok_or("--ai-rewrite needs --ai-endpoint")?;
                let model = a
                    .get(&["--ai-model"])
                    .or_else(|| std::env::var("PROMPT_AMPLIFIER_AI_MODEL").ok())
                    .unwrap_or_else(|| "llama3.1".into());
                let key = a
                    .get(&["--ai-key"])
                    .or_else(|| std::env::var("PROMPT_AMPLIFIER_AI_KEY").ok())
                    .unwrap_or_default();
                match ai::ai_rewrite(&prompt, &r, &endpoint, &model, &key) {
                    Ok(t) => r.set("ai_rewrite", Json::Str(t)),
                    Err(e) => {
                        eprintln!("AI rewrite failed: {}", e);
                        return Ok(2);
                    }
                }
            }
            if json_out {
                print_json(&r);
            } else {
                let out = r
                    .get("ai_rewrite")
                    .and_then(Json::as_str)
                    .map(str::to_string)
                    .unwrap_or_else(|| st(&r, "amplified"));
                println!("{}", out);
            }
            Ok(0)
        }
        "coach" => {
            let from_arg = a.get(&["-f", "--file"]).is_some() || a.pos.len() > 1;
            let prompt = read_prompt(&a, 1)?;
            let fmt = fmt_arg(&a)?;
            let first = analyzer::analyze(&prompt, &fmt, &[]);
            report(&first, false);
            let qs = first
                .get("questions")
                .and_then(Json::as_arr)
                .cloned()
                .unwrap_or_default();
            let mut ans = Vec::new();
            let interactive = std::io::stdin().is_terminal();
            if !qs.is_empty() && (from_arg || interactive) {
                println!("\nAnswer each question (Enter to skip):");
                let stdin = std::io::stdin();
                let mut lines = stdin.lock().lines();
                for q in &qs {
                    if interactive {
                        print!("  {}\n  > ", st(q, "question"));
                        let _ = std::io::stdout().flush();
                    }
                    let reply = lines.next().and_then(Result::ok).unwrap_or_default();
                    if !interactive {
                        println!("  {}\n  > {}", st(q, "question"), reply);
                    }
                    if !reply.trim().is_empty() {
                        ans.push((st(q, "code"), reply));
                    }
                }
            }
            let fin = analyzer::analyze(&prompt, &fmt, &ans);
            if json_out {
                print_json(&fin);
            } else {
                if fin.get("changed") == Some(&Json::Bool(true)) {
                    println!("\nAmplified ({}):", st(&fin, "format"));
                } else {
                    println!("\nPrompt is clear; passed through unchanged:");
                }
                println!("{}", st(&fin, "amplified"));
            }
            Ok(0)
        }
        "library" => cmd_library(&a, store.as_deref(), json_out),
        "chips" => {
            let chips = json::parse(library::CHIPS_JSON).map_err(|e| e.to_string())?;
            if json_out {
                print_json(&chips);
            } else {
                for c in chips.as_arr().into_iter().flatten() {
                    println!(
                        "{:<16} {:<34} {}",
                        st(c, "id"),
                        st(c, "label"),
                        st(c, "text")
                    );
                }
            }
            Ok(0)
        }
        "serve" => {
            let host = a.get(&["--host"]).unwrap_or_else(|| "127.0.0.1".into());
            let port: u16 = a
                .get(&["--port"])
                .unwrap_or_else(|| "8765".into())
                .parse()
                .map_err(|_| "--port needs a number")?;
            server::serve(&host, port, store.as_deref())?;
            Ok(0)
        }
        "batch" => {
            let stdin = std::io::stdin();
            let mut out = std::io::BufWriter::new(std::io::stdout().lock());
            for line in stdin.lock().lines() {
                let line = line.map_err(|e| e.to_string())?;
                if line.trim().is_empty() {
                    continue;
                }
                let item = json::parse(&line)?;
                let (prompt, fmt, ans) = match &item {
                    Json::Str(p) => (p.clone(), "plain".to_string(), vec![]),
                    _ => (
                        item.get("prompt")
                            .and_then(Json::as_str)
                            .unwrap_or("")
                            .to_string(),
                        item.get("format")
                            .and_then(Json::as_str)
                            .unwrap_or("plain")
                            .to_string(),
                        analyzer::answers_from(item.get("answers")),
                    ),
                };
                writeln!(
                    out,
                    "{}",
                    analyzer::analyze(&prompt, &fmt, &ans).to_compact()
                )
                .map_err(|e| e.to_string())?;
            }
            Ok(0)
        }
        "bench" => {
            let suite_path = a
                .get(&["--suite"])
                .unwrap_or_else(|| "benchmarks/eval_suite.json".into());
            let iterations: usize = a
                .get(&["--iterations"])
                .unwrap_or_else(|| "200".into())
                .parse()
                .map_err(|_| "--iterations needs a number")?;
            let suite = json::parse(
                &std::fs::read_to_string(&suite_path)
                    .map_err(|e| format!("{}: {}", suite_path, e))?,
            )?;
            let prompts: Vec<String> = suite
                .get("cases")
                .and_then(Json::as_arr)
                .into_iter()
                .flatten()
                .map(|c| st(c, "prompt"))
                .collect();
            for p in &prompts {
                std::hint::black_box(analyzer::analyze(p, "plain", &[]));
            }
            let start = Instant::now();
            for _ in 0..iterations {
                for p in &prompts {
                    std::hint::black_box(analyzer::analyze(p, "plain", &[]));
                }
            }
            let secs = start.elapsed().as_secs_f64();
            let runs = (iterations * prompts.len()) as f64;
            let round = |x: f64, d: i32| (x * 10f64.powi(d)).round() / 10f64.powi(d);
            print_json(&json::obj(vec![
                ("engine", json::s("rust")),
                ("prompts", json::n(prompts.len() as i64)),
                ("iterations", json::n(iterations as i64)),
                ("analyses", Json::Num(runs)),
                ("seconds", Json::Num(round(secs, 6))),
                ("analyses_per_sec", Json::Num(round(runs / secs, 1))),
                ("us_per_analysis", Json::Num(round(secs / runs * 1e6, 2))),
            ]));
            Ok(0)
        }
        "policy-table" => {
            println!("{}", policy::tables().to_compact());
            Ok(0)
        }
        other => Err(format!("unknown command '{}'\n\n{}", other, USAGE)),
    }
}

fn cmd_library(a: &Args, store: Option<&str>, json_out: bool) -> Result<i32, String> {
    let op = a
        .pos
        .get(1)
        .map(String::as_str)
        .ok_or("library needs list, add, show, delete, export or import")?;
    let mut lib = Library::open(store)?;
    match op {
        "list" => {
            let sort = a.get(&["--sort"]).unwrap_or_else(|| "custom".into());
            let items = lib.list(
                &a.get(&["-q", "--query"]).unwrap_or_default(),
                &a.get(&["--folder"]).unwrap_or_default(),
                &a.get(&["--tag"]).unwrap_or_default(),
                &sort,
                a.has("--favorites"),
            )?;
            if json_out {
                print_json(&Json::Arr(items.iter().map(|p| p.public()).collect()));
            } else {
                for p in &items {
                    let tags = if p.tags.is_empty() {
                        String::new()
                    } else {
                        format!("  [{}]", p.tags.join(", "))
                    };
                    println!(
                        "{} {:<16} {:<12} {}  (used {}x){}",
                        if p.favorite { '*' } else { ' ' },
                        p.id,
                        p.folder,
                        p.title,
                        p.uses,
                        tags
                    );
                }
                println!(
                    "{} of {} prompt(s) · {}",
                    items.len(),
                    lib.prompts.len(),
                    lib.path.display()
                );
            }
        }
        "add" => {
            let title = a.get(&["--title"]).ok_or("--title is required")?;
            let body = if let Some(f) = a.get(&["--file"]) {
                std::fs::read_to_string(&f).map_err(|e| format!("{}: {}", f, e))?
            } else if let Some(b) = a.get(&["--body"]) {
                b
            } else if !std::io::stdin().is_terminal() {
                let mut t = String::new();
                std::io::stdin()
                    .read_to_string(&mut t)
                    .map_err(|e| e.to_string())?;
                t
            } else {
                return Err("give --body, --file, or the body on stdin".into());
            };
            let fields = json::obj(vec![
                ("title", Json::Str(title)),
                ("body", Json::Str(body)),
                (
                    "folder",
                    Json::Str(a.get(&["--folder"]).unwrap_or_else(|| "General".into())),
                ),
                ("tags", Json::Str(a.get(&["--tags"]).unwrap_or_default())),
                ("favorite", Json::Bool(a.has("--favorite"))),
                ("format", Json::Str(fmt_arg(a)?)),
            ]);
            let rec = lib.add(&fields)?;
            if json_out {
                print_json(&rec.public());
            } else {
                println!("added {}: {}", rec.id, rec.title);
            }
        }
        "show" => {
            let id = a.pos.get(2).ok_or("show needs an id")?;
            let rec = lib.get(id)?.clone();
            let vals: Vec<(String, String)> = a
                .all("--var")
                .iter()
                .map(|v| {
                    v.split_once('=')
                        .map(|(k, x)| (k.to_string(), x.to_string()))
                        .unwrap_or((v.clone(), String::new()))
                })
                .collect();
            let rendered = library::render_template(&rec.body, &vals);
            if json_out {
                let mut v = rec.public();
                v.set("rendered", Json::Str(rendered));
                print_json(&v);
            } else {
                println!(
                    "# {}  ({}; tags: {}; used {}x)",
                    rec.title,
                    rec.folder,
                    if rec.tags.is_empty() {
                        "-".into()
                    } else {
                        rec.tags.join(", ")
                    },
                    rec.uses
                );
                let vars = library::variables(&rec.body);
                if !vars.is_empty() {
                    println!("# variables: {}", vars.join(", "));
                }
                println!("{}", rendered);
            }
        }
        "delete" => {
            let id = a.pos.get(2).ok_or("delete needs an id")?;
            lib.delete(id)?;
            println!("deleted {}", id);
        }
        "export" => {
            let data = if a.get(&["--format"]).as_deref() == Some("markdown") {
                lib.export_markdown()
            } else {
                lib.export_json()
            };
            if let Some(out) = a.get(&["-o", "--output"]) {
                std::fs::write(&out, data).map_err(|e| format!("{}: {}", out, e))?;
                println!("exported {} prompt(s) to {}", lib.prompts.len(), out);
            } else {
                print!("{}", data);
            }
        }
        "import" => {
            let path = a.pos.get(2).ok_or("import needs a path")?;
            let content = std::fs::read_to_string(path).map_err(|e| format!("{}: {}", path, e))?;
            let lower = path.to_ascii_lowercase();
            let fmt = a.get(&["--format"]).unwrap_or_else(|| {
                if lower.ends_with(".md") || lower.ends_with(".markdown") {
                    "markdown".into()
                } else {
                    "json".into()
                }
            });
            let r = lib.import_data(
                &content,
                &fmt,
                &a.get(&["--mode"]).unwrap_or_else(|| "merge".into()),
            )?;
            if json_out {
                print_json(&r);
            } else {
                let g = |k: &str| r.get(k).and_then(Json::as_i64).unwrap_or(0);
                println!(
                    "imported {} ({} new, {} updated); {} total",
                    g("imported"),
                    g("added"),
                    g("updated"),
                    g("total")
                );
            }
        }
        other => return Err(format!("unknown library command '{}'", other)),
    }
    Ok(0)
}

fn main() {
    let argv: Vec<String> = std::env::args().skip(1).collect();
    match run(argv) {
        Ok(code) => std::process::exit(code),
        Err(e) => {
            eprintln!("error: {}", e);
            std::process::exit(2);
        }
    }
}
