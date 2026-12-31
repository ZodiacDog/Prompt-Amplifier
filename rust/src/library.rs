// SPDX-License-Identifier: Apache-2.0
// Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
// Prompt Amplifier: https://github.com/ZodiacDog/Prompt-Amplifier · contributor: Korg (AI assistant)
//! Persistent local JSON prompt library: same file format and behavior as
//! prompt_amplifier/library.py, so both engines can share one library file.

use crate::json::{self, n, obj, s, strs, Json};
use std::collections::hash_map::RandomState;
use std::hash::{BuildHasher, Hasher};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::{SystemTime, UNIX_EPOCH};

pub const SORTS: [&str; 5] = ["custom", "recent", "most_used", "title", "folder"];
const FORMATS: [&str; 4] = ["plain", "markdown", "xml", "scrawl"];
const MAX_BODY: usize = 200_000;
const MAX_TITLE: usize = 200;
const META_PREFIX: &str = "<!-- pa-meta: ";
pub const CHIPS_JSON: &str = include_str!("../../prompt_amplifier/data/chips.json");
const STARTERS_JSON: &str = include_str!("../../prompt_amplifier/data/starters.json");

#[derive(Debug, Clone, PartialEq)]
pub struct Prompt {
    pub id: String,
    pub title: String,
    pub body: String,
    pub folder: String,
    pub tags: Vec<String>,
    pub favorite: bool,
    pub uses: i64,
    pub order: i64,
    pub format: String,
    pub created_at: String,
    pub updated_at: String,
}

impl Prompt {
    pub fn to_json(&self) -> Json {
        obj(vec![
            ("id", s(&self.id)),
            ("title", s(&self.title)),
            ("body", s(&self.body)),
            ("folder", s(&self.folder)),
            ("tags", strs(&self.tags)),
            ("favorite", Json::Bool(self.favorite)),
            ("uses", n(self.uses)),
            ("order", n(self.order)),
            ("format", s(&self.format)),
            ("created_at", s(&self.created_at)),
            ("updated_at", s(&self.updated_at)),
        ])
    }
    /// The record plus its derived {{variables}}.
    pub fn public(&self) -> Json {
        let mut v = self.to_json();
        v.set("variables", strs(&variables(&self.body)));
        v
    }
}

pub fn now_iso() -> String {
    let d = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default();
    let secs = d.as_secs() as i64;
    let (days, rem) = (secs.div_euclid(86_400), secs.rem_euclid(86_400));
    // civil_from_days (Howard Hinnant)
    let z = days + 719_468;
    let era = z.div_euclid(146_097);
    let doe = z - era * 146_097;
    let yoe = (doe - doe / 1460 + doe / 36_524 - doe / 146_096) / 365;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let day = doy - (153 * mp + 2) / 5 + 1;
    let month = if mp < 10 { mp + 3 } else { mp - 9 };
    let year = yoe + era * 400 + i64::from(month <= 2);
    format!(
        "{:04}-{:02}-{:02}T{:02}:{:02}:{:02}.{:06}Z",
        year,
        month,
        day,
        rem / 3600,
        (rem % 3600) / 60,
        rem % 60,
        d.subsec_micros()
    )
}

pub fn new_id() -> String {
    static COUNTER: AtomicU64 = AtomicU64::new(0);
    let mut h = RandomState::new().build_hasher();
    h.write_u128(
        SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap_or_default()
            .as_nanos(),
    );
    h.write_u64(COUNTER.fetch_add(1, Ordering::Relaxed));
    h.write_u32(std::process::id());
    format!("{:016x}", h.finish())[..12].to_string()
}

pub fn ascii_lower(t: &str) -> String {
    t.to_ascii_lowercase()
}

fn is_ident_start(c: char) -> bool {
    c.is_ascii_alphabetic() || c == '_'
}
fn is_ident(c: char) -> bool {
    c.is_ascii_alphanumeric() || c == '_'
}

/// Find {{ name }} slots: (start byte, end byte, name).
fn slots(body: &str) -> Vec<(usize, usize, String)> {
    let mut out = Vec::new();
    let b = body.as_bytes();
    let mut i = 0;
    while i + 1 < b.len() {
        if b[i] == b'{' && b[i + 1] == b'{' {
            let mut j = i + 2;
            while j < b.len() && (b[j] as char).is_ascii_whitespace() {
                j += 1;
            }
            let name_start = j;
            if j < b.len() && is_ident_start(b[j] as char) {
                j += 1;
                while j < b.len() && is_ident(b[j] as char) {
                    j += 1;
                }
                let name_end = j;
                while j < b.len() && (b[j] as char).is_ascii_whitespace() {
                    j += 1;
                }
                if j + 1 < b.len() && b[j] == b'}' && b[j + 1] == b'}' {
                    out.push((i, j + 2, body[name_start..name_end].to_string()));
                    i = j + 2;
                    continue;
                }
            }
        }
        i += 1;
    }
    out
}

pub fn variables(body: &str) -> Vec<String> {
    let mut seen: Vec<String> = Vec::new();
    for (_, _, name) in slots(body) {
        if !seen.contains(&name) {
            seen.push(name);
        }
    }
    seen
}

pub fn render_template(body: &str, values: &[(String, String)]) -> String {
    let mut out = String::new();
    let mut last = 0;
    for (start, end, name) in slots(body) {
        out.push_str(&body[last..start]);
        match values
            .iter()
            .rev()
            .find(|(k, v)| *k == name && !v.is_empty())
        {
            Some((_, v)) => out.push_str(v),
            None => out.push_str(&body[start..end]),
        }
        last = end;
    }
    out.push_str(&body[last..]);
    out
}

fn squeeze(t: &str) -> String {
    t.split_whitespace().collect::<Vec<_>>().join(" ")
}

fn truncate(t: &str, max: usize) -> String {
    t.chars().take(max).collect()
}

fn valid_id(id: &str) -> bool {
    (1..=64).contains(&id.len())
        && id
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || c == '-' || c == '_')
}

/// Validate and normalize one prompt record (add and import), like library.sanitize in Python.
pub fn sanitize(raw: &Json, now: &str, order: i64) -> Result<Prompt, String> {
    if !matches!(raw, Json::Obj(_)) {
        return Err("a prompt must be a JSON object".into());
    }
    let body = match raw.get("body") {
        None => String::new(),
        Some(Json::Str(b)) => b.clone(),
        Some(_) => return Err("body must be a string".into()),
    };
    if body.chars().count() > MAX_BODY {
        return Err(format!("body is longer than {} characters", MAX_BODY));
    }
    let folder = match raw.get("folder") {
        Some(Json::Str(f)) if !f.is_empty() => f.clone(),
        Some(v) if v.truthy() => return Err("folder must be a string".into()),
        _ => "General".into(),
    };
    let format = match raw.get("format") {
        Some(Json::Str(f)) if !f.is_empty() => f.clone(),
        Some(v) if v.truthy() => return Err("format must be a string".into()),
        _ => "plain".into(),
    };
    if !FORMATS.contains(&format.as_str()) {
        return Err(format!("format must be one of {}", FORMATS.join(", ")));
    }
    let id = match raw.get("id") {
        Some(Json::Str(i)) if !i.is_empty() => i.clone(),
        Some(v) if v.truthy() => return Err("id must be 1-64 letters, digits, '-' or '_'".into()),
        _ => new_id(),
    };
    if !valid_id(&id) {
        return Err("id must be 1-64 letters, digits, '-' or '_'".into());
    }
    let title = match raw.get("title") {
        None => "Untitled".to_string(),
        Some(Json::Str(t)) => {
            let t = truncate(&squeeze(t), MAX_TITLE);
            if t.is_empty() {
                "Untitled".into()
            } else {
                t
            }
        }
        Some(_) => return Err("title must be a string".into()),
    };
    let mut tags: Vec<String> = Vec::new();
    let raw_tags: Vec<Json> = match raw.get("tags") {
        None => vec![],
        Some(Json::Str(t)) => t.split(',').map(|x| Json::Str(x.to_string())).collect(),
        Some(Json::Arr(a)) => a.clone(),
        Some(_) => return Err("tags must be a list of strings or a comma-separated string".into()),
    };
    for t in raw_tags {
        let t = t.as_str().ok_or("tags must be strings")?;
        let t = squeeze(t);
        if !t.is_empty() && !tags.contains(&t) {
            tags.push(truncate(&t, 50));
        }
    }
    let int_field = |k: &str| match raw.get(k) {
        Some(Json::Num(_)) => raw.get(k).and_then(Json::as_i64),
        _ => None,
    };
    let uses = int_field("uses").filter(|u| *u >= 0).unwrap_or(0);
    let stamp = |k: &str| {
        raw.get(k)
            .and_then(Json::as_str)
            .map(str::to_string)
            .unwrap_or_else(|| now.to_string())
    };
    let folder = truncate(&squeeze(&folder), 80);
    Ok(Prompt {
        id,
        title,
        body,
        folder: if folder.is_empty() {
            "General".into()
        } else {
            folder
        },
        tags,
        favorite: raw.get("favorite").map(Json::truthy).unwrap_or(false),
        uses,
        order: int_field("order").unwrap_or(order),
        format,
        created_at: stamp("created_at"),
        updated_at: stamp("updated_at"),
    })
}

pub fn default_store_path() -> PathBuf {
    if let Ok(p) = std::env::var("PROMPT_AMPLIFIER_STORE") {
        if !p.is_empty() {
            return PathBuf::from(p);
        }
    }
    let home = std::env::var("HOME")
        .or_else(|_| std::env::var("USERPROFILE"))
        .unwrap_or_else(|_| ".".into());
    Path::new(&home)
        .join(".prompt-amplifier")
        .join("library.json")
}

pub struct Library {
    pub path: PathBuf,
    pub prompts: Vec<Prompt>,
}

impl Library {
    pub fn open(path: Option<&str>) -> Result<Library, String> {
        let raw = path.map(PathBuf::from).unwrap_or_else(default_store_path);
        let path = if raw.is_absolute() {
            raw
        } else {
            std::env::current_dir()
                .map_err(|e| e.to_string())?
                .join(raw)
        };
        if path.exists() {
            let text =
                std::fs::read_to_string(&path).map_err(|e| format!("{}: {}", path.display(), e))?;
            let data = json::parse(&text).map_err(|e| format!("{}: {}", path.display(), e))?;
            let list = data
                .get("prompts")
                .and_then(Json::as_arr)
                .ok_or_else(|| format!("{} is not a Prompt Amplifier library", path.display()))?;
            let now = now_iso();
            let prompts = list
                .iter()
                .enumerate()
                .map(|(i, p)| sanitize(p, &now, i as i64))
                .collect::<Result<_, _>>()?;
            Ok(Library { path, prompts })
        } else {
            let starters = json::parse(STARTERS_JSON).expect("embedded starters.json");
            let now = now_iso();
            let mut prompts = Vec::new();
            for (i, st) in starters.as_arr().into_iter().flatten().enumerate() {
                let mut st = st.clone();
                st.set("order", n(i as i64));
                prompts.push(sanitize(&st, &now, i as i64)?);
            }
            let lib = Library { path, prompts };
            lib.save()?;
            Ok(lib)
        }
    }

    pub fn save(&self) -> Result<(), String> {
        let dir = self
            .path
            .parent()
            .map(Path::to_path_buf)
            .unwrap_or_else(|| PathBuf::from("."));
        std::fs::create_dir_all(&dir).map_err(|e| e.to_string())?;
        let doc = obj(vec![
            ("version", n(1)),
            (
                "prompts",
                Json::Arr(self.prompts.iter().map(Prompt::to_json).collect()),
            ),
        ]);
        let tmp = dir.join(format!(".library-{}.json", new_id()));
        std::fs::write(&tmp, doc.to_pretty() + "\n").map_err(|e| e.to_string())?;
        std::fs::rename(&tmp, &self.path).map_err(|e| {
            let _ = std::fs::remove_file(&tmp);
            e.to_string()
        })
    }

    fn index(&self, id: &str) -> Result<usize, String> {
        self.prompts
            .iter()
            .position(|p| p.id == id)
            .ok_or_else(|| format!("no prompt with id '{}'", id))
    }

    pub fn get(&self, id: &str) -> Result<&Prompt, String> {
        Ok(&self.prompts[self.index(id)?])
    }

    pub fn folders(&self) -> Vec<String> {
        let mut f: Vec<String> = Vec::new();
        for p in &self.prompts {
            if !f.contains(&p.folder) {
                f.push(p.folder.clone());
            }
        }
        f.sort_by(|a, b| (ascii_lower(a), a).cmp(&(ascii_lower(b), b)));
        f
    }

    pub fn tags(&self) -> Vec<String> {
        let mut t: Vec<String> = Vec::new();
        for p in &self.prompts {
            for tag in &p.tags {
                if !t.contains(tag) {
                    t.push(tag.clone());
                }
            }
        }
        t.sort_by(|a, b| (ascii_lower(a), a).cmp(&(ascii_lower(b), b)));
        t
    }

    pub fn list(
        &self,
        query: &str,
        folder: &str,
        tag: &str,
        sort: &str,
        favorites_only: bool,
    ) -> Result<Vec<Prompt>, String> {
        if !SORTS.contains(&sort) {
            return Err(format!("sort must be one of {}", SORTS.join(", ")));
        }
        let q = ascii_lower(query.trim());
        let tag_l = ascii_lower(tag.trim());
        let mut items: Vec<Prompt> = self
            .prompts
            .iter()
            .filter(|p| folder.is_empty() || p.folder == folder)
            .filter(|p| !favorites_only || p.favorite)
            .filter(|p| tag_l.is_empty() || p.tags.iter().any(|t| ascii_lower(t) == tag_l))
            .filter(|p| {
                q.is_empty()
                    || ascii_lower(&p.title).contains(&q)
                    || ascii_lower(&p.body).contains(&q)
                    || p.tags.iter().any(|t| ascii_lower(t).contains(&q))
            })
            .cloned()
            .collect();
        match sort {
            "custom" => items.sort_by(|a, b| {
                (a.order, &a.created_at, &a.id).cmp(&(b.order, &b.created_at, &b.id))
            }),
            "title" => items.sort_by(|a, b| {
                (ascii_lower(&a.title), &a.id).cmp(&(ascii_lower(&b.title), &b.id))
            }),
            "folder" => items.sort_by(|a, b| {
                (ascii_lower(&a.folder), a.order, &a.id).cmp(&(
                    ascii_lower(&b.folder),
                    b.order,
                    &b.id,
                ))
            }),
            "most_used" => items.sort_by(|a, b| {
                (std::cmp::Reverse(a.uses), ascii_lower(&a.title), &a.id).cmp(&(
                    std::cmp::Reverse(b.uses),
                    ascii_lower(&b.title),
                    &b.id,
                ))
            }),
            _ => items.sort_by(|a, b| b.updated_at.cmp(&a.updated_at).then(a.id.cmp(&b.id))),
        }
        Ok(items)
    }

    pub fn add(&mut self, fields: &Json) -> Result<Prompt, String> {
        let now = now_iso();
        let next = self.prompts.iter().map(|p| p.order).max().unwrap_or(-1) + 1;
        let raw = match fields {
            Json::Obj(items) => Json::Obj(
                items
                    .iter()
                    .filter(|(k, _)| {
                        !["id", "uses", "order", "created_at", "updated_at"].contains(&k.as_str())
                    })
                    .cloned()
                    .collect(),
            ),
            _ => return Err("body must be an object".into()),
        };
        let mut rec = sanitize(&raw, &now, next)?;
        while self.prompts.iter().any(|p| p.id == rec.id) {
            rec.id = new_id();
        }
        self.prompts.push(rec.clone());
        self.save()?;
        Ok(rec)
    }

    pub fn update(&mut self, id: &str, fields: &Json) -> Result<Prompt, String> {
        let i = self.index(id)?;
        let allowed = ["title", "body", "folder", "tags", "favorite", "format"];
        let ignored = [
            "id",
            "variables",
            "uses",
            "order",
            "created_at",
            "updated_at",
        ];
        let Json::Obj(items) = fields else {
            return Err("body must be an object".into());
        };
        let mut unknown: Vec<&str> = items
            .iter()
            .map(|(k, _)| k.as_str())
            .filter(|k| !allowed.contains(k) && !ignored.contains(k))
            .collect();
        if !unknown.is_empty() {
            unknown.sort();
            return Err(format!("unknown field(s): {}", unknown.join(", ")));
        }
        let mut merged = self.prompts[i].to_json();
        for (k, v) in items {
            if allowed.contains(&k.as_str()) {
                merged.set(k, v.clone());
            }
        }
        let mut rec = sanitize(&merged, &now_iso(), self.prompts[i].order)?;
        rec.updated_at = now_iso();
        self.prompts[i] = rec.clone();
        self.save()?;
        Ok(rec)
    }

    pub fn delete(&mut self, id: &str) -> Result<(), String> {
        let i = self.index(id)?;
        self.prompts.remove(i);
        self.save()
    }

    pub fn duplicate(&mut self, id: &str) -> Result<Prompt, String> {
        let mut src = self.get(id)?.to_json();
        let title = truncate(&format!("{} (copy)", self.get(id)?.title), MAX_TITLE);
        src.set("title", Json::Str(title));
        self.add(&src)
    }

    pub fn record_use(&mut self, id: &str) -> Result<Prompt, String> {
        let i = self.index(id)?;
        self.prompts[i].uses += 1;
        self.save()?;
        Ok(self.prompts[i].clone())
    }

    pub fn reorder(&mut self, ids: &[String]) -> Result<Vec<Prompt>, String> {
        let mut uniq = ids.to_vec();
        uniq.sort();
        uniq.dedup();
        if uniq.len() != ids.len() {
            return Err("ids must be a list of distinct prompt ids".into());
        }
        let missing: Vec<&str> = ids
            .iter()
            .filter(|x| self.index(x).is_err())
            .map(String::as_str)
            .collect();
        if !missing.is_empty() {
            return Err(format!("unknown id(s): {}", missing.join(", ")));
        }
        let mut rest: Vec<Prompt> = self
            .prompts
            .iter()
            .filter(|p| !ids.contains(&p.id))
            .cloned()
            .collect();
        rest.sort_by(|a, b| (a.order, &a.created_at, &a.id).cmp(&(b.order, &b.created_at, &b.id)));
        for p in self.prompts.iter_mut() {
            p.order = match ids.iter().position(|x| *x == p.id) {
                Some(k) => k as i64,
                None => (ids.len() + rest.iter().position(|r| r.id == p.id).unwrap_or(0)) as i64,
            };
        }
        self.save()?;
        self.list("", "", "", "custom", false)
    }

    pub fn export_json(&self) -> String {
        let prompts = self.list("", "", "", "custom", false).unwrap_or_default();
        let doc = obj(vec![
            ("format", s("prompt-amplifier-library")),
            ("version", n(1)),
            ("exported_at", Json::Str(now_iso())),
            (
                "prompts",
                Json::Arr(prompts.iter().map(Prompt::to_json).collect()),
            ),
        ]);
        doc.to_pretty() + "\n"
    }

    pub fn export_markdown(&self) -> String {
        let mut out: Vec<String> = vec![
            "# Prompt Amplifier Library".into(),
            "".into(),
            "<!-- prompt-amplifier:library v1 -->".into(),
            "".into(),
        ];
        for p in self.list("", "", "", "custom", false).unwrap_or_default() {
            let mut meta = p.to_json();
            if let Json::Obj(items) = &mut meta {
                items.retain(|(k, _)| k != "body");
            }
            let meta_json = compact_no_space(&meta).replace('>', "\\u003e");
            let mut longest = 0;
            let mut run = 0;
            for c in p.body.chars() {
                run = if c == '`' { run + 1 } else { 0 };
                longest = longest.max(run);
            }
            let fence = "`".repeat((longest + 1).max(3));
            let tags = p.tags.join(", ");
            out.push(format!("## {}", p.title));
            out.push(String::new());
            out.push(format!(
                "*Folder:* {}{}",
                p.folder,
                if tags.is_empty() {
                    String::new()
                } else {
                    format!(" · *Tags:* {}", tags)
                }
            ));
            out.push(String::new());
            out.push(format!("{}{} -->", META_PREFIX, meta_json));
            out.push(String::new());
            out.push(format!("{}text", fence));
            out.push(p.body.clone());
            out.push(fence);
            out.push(String::new());
        }
        out.join("\n")
    }

    pub fn import_data(&mut self, content: &str, format: &str, mode: &str) -> Result<Json, String> {
        if mode != "merge" && mode != "replace" {
            return Err("mode must be 'merge' or 'replace'".into());
        }
        let records = match format {
            "json" => parse_json_export(content)?,
            "markdown" | "md" => parse_markdown_export(content)?,
            _ => return Err("format must be 'json' or 'markdown'".into()),
        };
        let now = now_iso();
        let clean = records
            .iter()
            .enumerate()
            .map(|(i, r)| sanitize(r, &now, i as i64))
            .collect::<Result<Vec<_>, _>>()?;
        if mode == "replace" {
            self.prompts.clear();
        }
        let (mut added, mut updated) = (0, 0);
        for rec in clean.iter() {
            match self.index(&rec.id) {
                Ok(i) => {
                    self.prompts[i] = rec.clone();
                    updated += 1;
                }
                Err(_) => {
                    self.prompts.push(rec.clone());
                    added += 1;
                }
            }
        }
        self.save()?;
        Ok(obj(vec![
            ("imported", n(clean.len() as i64)),
            ("added", n(added)),
            ("updated", n(updated)),
            ("total", n(self.prompts.len() as i64)),
        ]))
    }
}

/// Compact JSON with no spaces (Python's separators=(",", ":")).
fn compact_no_space(v: &Json) -> String {
    match v {
        Json::Arr(items) => format!(
            "[{}]",
            items
                .iter()
                .map(compact_no_space)
                .collect::<Vec<_>>()
                .join(",")
        ),
        Json::Obj(items) => format!(
            "{{{}}}",
            items
                .iter()
                .map(|(k, x)| format!(
                    "{}:{}",
                    Json::Str(k.clone()).to_compact(),
                    compact_no_space(x)
                ))
                .collect::<Vec<_>>()
                .join(",")
        ),
        other => other.to_compact(),
    }
}

pub fn parse_json_export(content: &str) -> Result<Vec<Json>, String> {
    let data = json::parse(content).map_err(|e| format!("not valid JSON: {}", e))?;
    let list = match &data {
        Json::Obj(_) => data.get("prompts").cloned(),
        Json::Arr(_) => Some(data.clone()),
        _ => None,
    };
    match list {
        Some(Json::Arr(a)) => Ok(a),
        _ => Err("JSON import needs a list of prompts or an object with a 'prompts' list".into()),
    }
}

pub fn parse_markdown_export(content: &str) -> Result<Vec<Json>, String> {
    let norm = content.replace("\r\n", "\n");
    let lines: Vec<&str> = norm.split('\n').collect();
    let mut records = Vec::new();
    let mut i = 0;
    while i < lines.len() {
        let line = lines[i];
        if line.starts_with(META_PREFIX)
            && line.ends_with(" -->")
            && line.len() >= META_PREFIX.len() + 4
        {
            let mut meta = json::parse(&line[META_PREFIX.len()..line.len() - 4])
                .map_err(|e| format!("line {}: bad prompt metadata: {}", i + 1, e))?;
            let mut j = i + 1;
            while j < lines.len() && lines[j].is_empty() {
                j += 1;
            }
            let fence_line = lines.get(j).copied().unwrap_or("");
            let ticks = fence_line.chars().take_while(|c| *c == '`').count();
            if ticks < 3 || &fence_line[ticks..] != "text" {
                return Err(format!(
                    "line {}: expected a ```text fence after the metadata",
                    j + 1
                ));
            }
            let fence = &fence_line[..ticks];
            let mut k = j + 1;
            while k < lines.len() && lines[k] != fence {
                k += 1;
            }
            if k >= lines.len() {
                return Err(format!("line {}: unclosed fence", j + 1));
            }
            meta.set("body", Json::Str(lines[j + 1..k].join("\n")));
            records.push(meta);
            i = k + 1;
        } else {
            i += 1;
        }
    }
    Ok(records)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn temp_store(name: &str) -> String {
        let dir = std::env::temp_dir().join(format!("pa-rs-test-{}-{}", name, new_id()));
        dir.join("library.json").to_string_lossy().into_owned()
    }

    #[test]
    fn seeds_starters_and_crud_works() {
        let path = temp_store("crud");
        let mut lib = Library::open(Some(&path)).unwrap();
        assert_eq!(lib.prompts.len(), 5);
        let rec = lib
            .add(&json::parse(r#"{"title":"T","body":"Hi {{name}}","tags":"a, b ,a"}"#).unwrap())
            .unwrap();
        assert_eq!(rec.tags, vec!["a", "b"]);
        assert_eq!(rec.order, 5);
        let again = Library::open(Some(&path)).unwrap();
        assert_eq!(again.get(&rec.id).unwrap().body, "Hi {{name}}");
        let upd = lib
            .update(&rec.id, &json::parse(r#"{"favorite":true}"#).unwrap())
            .unwrap();
        assert!(upd.favorite);
        assert!(lib
            .update(&rec.id, &json::parse(r#"{"bogus":1}"#).unwrap())
            .is_err());
        lib.record_use(&rec.id).unwrap();
        assert_eq!(
            lib.list("", "", "", "most_used", false).unwrap()[0].id,
            rec.id
        );
        lib.delete(&rec.id).unwrap();
        assert!(lib.get(&rec.id).is_err());
    }

    #[test]
    fn templates_fill_and_keep_missing_slots() {
        assert_eq!(variables("{{a}} {{ b }} {{a}} {{9x}}"), vec!["a", "b"]);
        let vals = vec![("a".to_string(), "X".to_string())];
        assert_eq!(render_template("{{a}}-{{ b }}", &vals), "X-{{ b }}");
    }

    #[test]
    fn markdown_export_round_trips() {
        let path = temp_store("md");
        let mut lib = Library::open(Some(&path)).unwrap();
        lib.add(
            &json::parse(
                r#"{"title":"Fences --> here","body":"a\n````\ncode\n````\n","tags":["x"]}"#,
            )
            .unwrap(),
        )
        .unwrap();
        let md = lib.export_markdown();
        let mut other = Library::open(Some(&temp_store("md2"))).unwrap();
        other.import_data(&md, "markdown", "replace").unwrap();
        assert_eq!(
            other.prompts,
            lib.list("", "", "", "custom", false).unwrap()
        );
    }

    #[test]
    fn reorder_puts_listed_ids_first() {
        let mut lib = Library::open(Some(&temp_store("order"))).unwrap();
        let out = lib
            .reorder(&["starter-plan".to_string(), "starter-explain".to_string()])
            .unwrap();
        let ids: Vec<&str> = out.iter().map(|p| p.id.as_str()).collect();
        assert_eq!(
            ids[..3],
            ["starter-plan", "starter-explain", "starter-function"]
        );
        assert!(lib.reorder(&["nope".to_string()]).is_err());
    }

    #[test]
    fn iso_timestamps_look_right() {
        let t = now_iso();
        assert_eq!(t.len(), 27);
        assert!(t.ends_with('Z') && &t[4..5] == "-" && &t[10..11] == "T");
    }
}
