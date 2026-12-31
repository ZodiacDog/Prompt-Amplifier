// SPDX-License-Identifier: Apache-2.0
// Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
// Prompt Amplifier: https://github.com/ZodiacDog/Prompt-Amplifier · contributor: Korg (AI assistant)
//
// The in-browser engine for the zero-install demo (docs/). A line-for-line JavaScript port of
// prompt_amplifier/analyzer.py, policy.py and library.py, driven by the same lexicon.json,
// chips.json and starters.json (embedded in docs/data.js by tools/build_demo.py). The prompt
// library lives in this browser's localStorage. tests/test_demo.py runs this file under Node on
// the full parity corpus and requires output identical to the Python engine (which the parity
// tests already hold identical to Rust).
"use strict";
(function (root) {
  const VERSION_FALLBACK = "1.1.1";
  const WS = " \t\n\r\x0b\x0c";
  const FORMATS = ["plain", "markdown", "xml", "scrawl"];

  // ── policy (policy.py / policy.rs / scrawl/*.scrawl) ──────────────────
  const WEIGHTS = [35, 25, 15, 10, 10, 10, 10, 15];
  const SEVERITY = [3, 3, 2, 2, 1, 1, 1, 2];
  const GAP_COUNT = WEIGHTS.length;
  const PASS_THROUGH = 1, LIGHT_POLISH = 2, AMPLIFY = 3;
  const ACTION_NAMES = { 1: "pass_through", 2: "light_polish", 3: "amplify" };
  const FORMAT_IDS = { plain: 1, markdown: 2, xml: 3, scrawl: 4 };
  const FORMAT_NAMES = { 1: "plain", 2: "markdown", 3: "xml", 4: "scrawl" };
  const SEVERITY_NAMES = { 0: "none", 1: "low", 2: "medium", 3: "high" };
  const PASS_MIN = 90, LIGHT_MIN = 70;
  const has = (obj, key) => Object.prototype.hasOwnProperty.call(obj, key);

  const policy = {
    score(flags) {
      let total = 100;
      for (let i = 0; i < Math.min(flags.length, WEIGHTS.length); i++) if (flags[i]) total = Math.max(0, total - WEIGHTS[i]);
      return total;
    },
    actionFor(clarity) {
      if (clarity >= PASS_MIN) return PASS_THROUGH;
      if (clarity >= LIGHT_MIN) return LIGHT_POLISH;
      return AMPLIFY;
    },
    classify(flags) {
      const ordered = [];
      flags.forEach((present, i) => { if (present) ordered.push(i + 1); });
      let top = 0;
      for (const id of ordered) top = Math.max(top, SEVERITY[id - 1]);
      return [ordered, top];
    },
    coach(action, gapCount, highPresent) {
      let cap;
      if (action === AMPLIFY) cap = 3;
      else if (action === LIGHT_POLISH) cap = highPresent ? 2 : 1;
      else return [0, 0];
      return [Math.min(gapCount, cap), 1];
    },
    selectFormat(formatId, action) {
      const fmt = [1, 2, 3, 4].includes(formatId) ? formatId : 1;
      if (fmt !== 1) return [fmt, 2];
      return [fmt, action === PASS_THROUGH ? 0 : action === LIGHT_POLISH ? 1 : 2];
    },
  };

  // ── text helpers (identical rules in Python and Rust) ────────────────
  function tokenize(text) {
    const tokens = [];
    let cur = "";
    for (let i = 0; i < text.length; i++) {
      const c = text.charCodeAt(i);
      if (c >= 65 && c <= 90) cur += String.fromCharCode(c + 32);
      else if ((c >= 97 && c <= 122) || (c >= 48 && c <= 57)) cur += text[i];
      else if (cur) { tokens.push(cur); cur = ""; }
    }
    if (cur) tokens.push(cur);
    return tokens;
  }
  function asciiTrim(text) {
    let a = 0, b = text.length;
    while (a < b && WS.includes(text[a])) a++;
    while (b > a && WS.includes(text[b - 1])) b--;
    return text.slice(a, b);
  }
  const normalizeNewlines = (text) => text.replace(/\r\n/g, "\n").replace(/\r/g, "\n");
  function countWords(text) {
    let count = 0, inside = false;
    for (let i = 0; i < text.length; i++) {
      if (WS.includes(text[i])) inside = false;
      else if (!inside) { inside = true; count++; }
    }
    return count;
  }
  function codePoints(text) { let n = 0; for (const _ of text) n++; return n; }
  const display = (phrase) => phrase.split("n t ").join("n't ");
  const NUMBER_RE = /(?<![A-Za-z0-9])([0-9](?:[0-9]|,(?=[0-9]))*)[ \-]*([A-Za-z]*)/g;
  function numbersWithUnits(text) {
    const out = [];
    for (const m of text.matchAll(NUMBER_RE)) {
      const digits = m[1].split(",").join("");
      out.push([m[1], digits.length <= 9 ? parseInt(digits, 10) : 1000000000, m[2].toLowerCase()]);
    }
    return out;
  }
  function lineDiff(before, after) {
    const a = before.split("\n"), b = after.split("\n");
    const n = a.length, m = b.length;
    const lcs = [];
    for (let i = 0; i <= n; i++) lcs.push(new Int32Array(m + 1));
    for (let i = n - 1; i >= 0; i--) {
      for (let j = m - 1; j >= 0; j--) {
        lcs[i][j] = a[i] === b[j] ? lcs[i + 1][j + 1] + 1 : Math.max(lcs[i + 1][j], lcs[i][j + 1]);
      }
    }
    const out = [];
    let i = 0, j = 0;
    while (i < n && j < m) {
      if (a[i] === b[j]) { out.push({ op: " ", text: a[i] }); i++; j++; }
      else if (lcs[i + 1][j] >= lcs[i][j + 1]) { out.push({ op: "-", text: a[i] }); i++; }
      else { out.push({ op: "+", text: b[j] }); j++; }
    }
    for (; i < n; i++) out.push({ op: "-", text: a[i] });
    for (; j < m; j++) out.push({ op: "+", text: b[j] });
    return out;
  }
  const xmlEscape = (t) => t.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  function fill(template, subs) {
    for (const [k, v] of Object.entries(subs)) template = template.split("{" + k + "}").join(v);
    return template;
  }

  // ── analyzer (analyzer.py / analyzer.rs) ──────────────────────────────
  function createAnalyzer(LEX, VERSION) {
    const GAPS = {}, GAP_BY_ID = {};
    for (const g of LEX.gaps) { GAPS[g.code] = g; GAP_BY_ID[g.id] = g; }
    const S = {};
    for (const key of ["question_starters", "action_verbs", "stopwords", "generic_nouns", "format_markers",
      "code_format_markers", "constraint_tokens", "audience_tokens", "verification_tokens", "vague_tokens",
      "measure_tokens", "weak_verbs", "deictic_tokens"]) S[key] = new Set(LEX[key]);
    const EXCLUDE = new Set([...S.stopwords, ...S.action_verbs, ...S.generic_nouns, ...S.vague_tokens]);
    const CATEGORIES = LEX.categories.map((c) => [c.name, new Set(c.tokens)]);
    const STRONG = new Set([...S.action_verbs].filter((w) => !S.weak_verbs.has(w)));
    const gapCount = LEX.gaps.length;
    const intersects = (set, words) => { for (const w of words) if (set.has(w)) return true; return false; };

    function compileSide(rule, side) {
      const spec = rule[side + "_negated"];
      return {
        tokens: rule[side + "_tokens"] || [],
        phrases: (rule[side + "_phrases"] || []).map((p) => [" " + p + " ", display(p)]),
        negated: spec ? { negators: new Set(spec.negators), targets: new Set(spec.targets),
          blockers: new Set(spec.not_followed_by), window: spec.window } : null,
        lengths: rule[side + "_lengths"] || [],
      };
    }
    const CONFLICTS = LEX.conflicts.map((r) => [compileSide(r, "a"), compileSide(r, "b")]);

    function negated(tokens, spec) {
      for (let j = 0; j < tokens.length; j++) {
        if (!spec.targets.has(tokens[j]) || (j + 1 < tokens.length && spec.blockers.has(tokens[j + 1]))) continue;
        for (let i = Math.max(0, j - spec.window); i < j; i++) {
          if (spec.negators.has(tokens[i])) {
            const start = tokens[i] === "t" && i > 0 ? i - 1 : i;
            return display(tokens.slice(start, j + 1).join(" "));
          }
        }
      }
      return null;
    }

    function features(text) {
      const tokens = tokenize(text);
      const set = new Set(tokens);
      const f = { tokens, set, numbers: numbersWithUnits(text), hasDigit: /[0-9]/.test(text),
        joined: " " + tokens.join(" ") + " " };
      const polite = LEX.polite_openers.some((p) => p.length <= tokens.length && p.every((w, i) => tokens[i] === w));
      const endsQ = asciiTrim(text).endsWith("?");
      f.isQuestion = tokens.length > 0 && !polite && (endsQ || S.question_starters.has(tokens[0]));
      f.hasAction = intersects(set, S.action_verbs);
      f.content = tokens.filter((t) => !EXCLUDE.has(t)).length;
      f.task = f.isQuestion ? "question" : "general";
      if (!f.isQuestion) {
        for (const [name, words] of CATEGORIES) if (intersects(set, words)) { f.task = name; break; }
      }
      f.hasPhrase = (phrases) => phrases.some((p) => f.joined.includes(" " + p + " "));
      return f;
    }

    function firstMatch(f, side) {
      for (const w of side.tokens) if (f.set.has(w)) return w;
      for (const [padded, shown] of side.phrases) if (f.joined.includes(padded)) return shown;
      if (side.negated) { const hit = negated(f.tokens, side.negated); if (hit) return hit; }
      if (side.lengths.length) {
        for (const [raw, value, unit] of f.numbers) {
          for (const [want, minimum] of side.lengths) if (unit === want && value >= minimum) return raw + " " + unit;
        }
      }
      return null;
    }

    function detect(text) {
      const f = features(text);
      const found = {};
      const n = f.tokens.length, task = f.task;
      const topicOnly = f.hasPhrase(LEX.topic_only_phrases) && !intersects(f.set, STRONG)
        && !intersects(f.set, S.format_markers) && !f.hasDigit;
      if (n === 0 || !(f.isQuestion || f.hasAction) || f.content === 0 || topicOnly) found.MISSING_GOAL = {};
      const pairs = [];
      for (const [sa, sb] of CONFLICTS) {
        const a = firstMatch(f, sa), b = firstMatch(f, sb);
        if (a && b) pairs.push([a, b]);
      }
      if (pairs.length) {
        found.CONFLICTING_INSTRUCTIONS = {
          pairs: pairs.map(([a, b]) => 'pick "' + a + '" or "' + b + '"').join("; "),
          both: pairs.map(([a, b]) => '"' + a + '" and "' + b + '"').join("; "),
        };
      }
      // A transform instruction stays a transform here even if the supplied text ends in "?".
      let greetingTransform = task === "transform";
      if (task === "question" && LEX.transform_commands.includes(f.tokens[0])) {
        const category = CATEGORIES.find(([, words]) => intersects(f.set, words));
        greetingTransform = Boolean(category) && category[0] === "transform";
      }
      const vague = f.tokens.find((t, i) => S.vague_tokens.has(t) && !(t === "good" && greetingTransform
        && i + 1 < f.tokens.length && LEX.greeting_followers.includes(f.tokens[i + 1])));
      if (vague && !f.hasDigit && !intersects(f.set, S.measure_tokens)) found.VAGUE_VERBS_OR_QUANTIFIERS = { word: vague };
      if (task !== "question") {
        if ((task === "code" || task === "analysis") && !intersects(f.set, S.verification_tokens)
          && !f.hasPhrase(LEX.verification_phrases)) found.MISSING_VERIFICATION = {};
        if (n >= LEX.complex_min_tokens && !has(found, "MISSING_GOAL") && task !== "transform") {
          const fmtHit = intersects(f.set, S.format_markers) || (task === "code" && intersects(f.set, S.code_format_markers));
          if (!fmtHit) found.MISSING_OUTPUT_FORMAT = {};
          if (!intersects(f.set, S.constraint_tokens) && !f.hasDigit && !f.hasPhrase(LEX.constraint_phrases)) {
            found.MISSING_CONSTRAINTS = {};
          }
        }
        if ((task === "writing" || task === "explain" || task === "planning") && !intersects(f.set, S.audience_tokens)
          && !f.hasPhrase(LEX.audience_phrases)) found.MISSING_AUDIENCE_OR_CONTEXT = {};
        if ((LEX.broad_tasks.includes(task) || f.hasPhrase(LEX.unbounded_ask_phrases)) && !has(found, "MISSING_GOAL") && n < LEX.complex_min_tokens
          && !f.hasDigit && !intersects(f.set, S.format_markers)
          && !intersects(f.set, S.constraint_tokens) && !f.hasPhrase(LEX.constraint_phrases)
          && !intersects(f.set, S.audience_tokens) && !f.hasPhrase(LEX.audience_phrases)
          && !intersects(f.set, S.deictic_tokens)) {
          const topic = f.tokens.filter((t) => !EXCLUDE.has(t)).join(" ");
          if (topic) found.BROAD_REQUEST = { topic };
        }
      }
      return [f, found];
    }

    function render(base, sections, fmt, meta) {
      if (fmt === "markdown") {
        return ["## Goal\n" + base].concat(sections.map(([g, v]) => "## " + g.markdown_heading + "\n" + v)).join("\n\n");
      }
      if (fmt === "xml") {
        const lines = ["<prompt>", "  <goal>" + xmlEscape(base) + "</goal>"];
        for (const [g, v] of sections) lines.push("  <" + g.xml_tag + ">" + xmlEscape(v) + "</" + g.xml_tag + ">");
        return lines.concat(["</prompt>"]).join("\n");
      }
      if (fmt === "scrawl") {
        const lines = ["# @intent prompt-amplifier/" + VERSION];
        for (const [label, value] of [["goal", base]].concat(sections.map(([g, v]) => [g.xml_tag, v]))) {
          value.split("\n").forEach((row, k) => lines.push((k === 0 ? "# " + label + ": " : "#   ") + row));
        }
        lines.push("# @clarity score=" + meta.score + " action=" + ACTION_NAMES[meta.action] + " gaps=" + meta.gaps);
        for (const [reg, key] of [["R1", "score"], ["R2", "action"], ["R3", "gaps"]]) {
          lines.push("R9 = state.compare_and_swap(" + reg + ", expected=0, new=" + meta[key] + ")");
        }
        return lines.concat(["yield R1", "yield R2", "yield R3", "halt"]).join("\n");
      }
      if (!sections.length) return base;
      return base + "\n\n" + sections.map(([g, v]) => g.plain_label + ": " + v).join("\n");
    }

    function analyze(prompt, fmt = "plain", answersIn = null) {
      const text = normalizeNewlines(typeof prompt === "string" ? prompt : String(prompt));
      const answers = new Map();
      if (answersIn && typeof answersIn === "object") {
        for (const [k, v] of Object.entries(answersIn)) if (typeof v === "string") answers.set(k, asciiTrim(v));
      }
      const [f, found] = detect(text);
      const flags = [];
      for (let i = 1; i <= gapCount; i++) flags.push(has(found, GAP_BY_ID[i].code));
      const clarity = policy.score(flags);
      const action = policy.actionFor(clarity);
      const [ordered, topSev] = policy.classify(flags);
      const [budget, show] = policy.coach(action, ordered.length, topSev === 3);
      const [fmtId, mode] = policy.selectFormat(typeof fmt === "string" && has(FORMAT_IDS, fmt) ? FORMAT_IDS[fmt] : 0, action);
      const fmtName = FORMAT_NAMES[fmtId];
      const gaps = ordered.map((gid) => {
        const g = GAP_BY_ID[gid], subs = found[g.code];
        const fixValue = fill(g.placeholder, subs);
        return { code: g.code, id: gid, severity: g.severity, weight: g.weight, title: g.title,
          why: fill(g.why, subs), question: fill(g.question, subs), fix: g.plain_label + ": " + fixValue,
          placeholder: fixValue, evidence: subs.word || subs.pairs || subs.topic || "" };
      });
      const shown = show ? gaps : [];
      const questions = shown.slice(0, budget).map((g) => ({ code: g.code, question: g.question,
        answer: answers.has(g.code) ? answers.get(g.code) : "" }));
      const selected = mode === 0 ? [] : mode === 1 ? shown.slice(0, Math.max(1, budget)) : shown;
      const chosen = new Map(selected.map((g) => [g.code, g]));
      const sections = LEX.section_order.filter((c) => chosen.has(c))
        .map((c) => [GAPS[c], answers.get(c) || chosen.get(c).placeholder]);
      const base = asciiTrim(text);
      const meta = { score: clarity, action, gaps: gaps.length };
      const amplified = mode === 0 && fmtName === "plain" ? text : render(base, sections, fmtName, meta);
      const chars = codePoints(text);
      return {
        engine_version: VERSION, prompt: text,
        stats: { chars, words: countWords(text), tokens_est: Math.floor((chars + 3) / 4) },
        task: f.task, clarity_score: clarity, action: ACTION_NAMES[action], severity: SEVERITY_NAMES[topSev],
        gaps: shown, suppressed_gaps: show ? [] : gaps.map((g) => g.code), questions, format: fmtName, mode,
        amplified, changed: amplified !== text, diff: lineDiff(text, amplified),
      };
    }
    return { analyze, tokenize, numbersWithUnits };
  }

  // ── library (library.py) on a key-value store (localStorage) ──────────
  class LibraryError extends Error {}
  const SORTS = ["custom", "recent", "most_used", "title", "folder"];
  const MAX_BODY = 200000, MAX_TITLE = 200, STORE_VERSION = 1;
  const META_PREFIX = "<!-- pa-meta: ";
  const VAR_RE = /\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}/g;
  const asciiLower = (t) => t.replace(/[A-Z]/g, (c) => String.fromCharCode(c.charCodeAt(0) + 32));
  const squash = (t) => t.split(/\s+/).filter(Boolean).join(" ");
  const isInt = (v) => typeof v === "number" && Number.isInteger(v);
  function nowIso() { return new Date().toISOString().replace(/Z$/, "000Z"); }
  function newId() {
    const bytes = new Uint8Array(6);
    (root.crypto || globalThis.crypto).getRandomValues(bytes);
    return [...bytes].map((b) => b.toString(16).padStart(2, "0")).join("");
  }
  function variables(body) {
    const seen = [];
    for (const m of body.matchAll(VAR_RE)) if (!seen.includes(m[1])) seen.push(m[1]);
    return seen;
  }
  function cmp(a, b) {
    for (let i = 0; i < a.length; i++) { if (a[i] < b[i]) return -1; if (a[i] > b[i]) return 1; }
    return 0;
  }
  function cleanTags(tags) {
    if (typeof tags === "string") tags = tags.split(",");
    if (!Array.isArray(tags)) throw new LibraryError("tags must be a list of strings or a comma-separated string");
    const out = [];
    for (let tag of tags) {
      if (typeof tag !== "string") throw new LibraryError("tags must be strings");
      tag = squash(tag);
      if (tag && !out.includes(tag)) out.push(tag.slice(0, 50));
    }
    return out;
  }
  function sanitize(raw, now, order) {
    if (!raw || typeof raw !== "object" || Array.isArray(raw)) throw new LibraryError("a prompt must be a JSON object");
    const body = has(raw, "body") ? raw.body : "";
    if (typeof body !== "string") throw new LibraryError("body must be a string");
    if (codePoints(body) > MAX_BODY) throw new LibraryError("body is longer than " + MAX_BODY + " characters");
    const folder = raw.folder || "General";
    if (typeof folder !== "string") throw new LibraryError("folder must be a string");
    const fmt = raw.format || "plain";
    if (!FORMATS.includes(fmt)) throw new LibraryError("format must be one of " + FORMATS.join(", "));
    const id = raw.id || newId();
    if (typeof id !== "string" || !/^[A-Za-z0-9_-]{1,64}$/.test(id)) throw new LibraryError("id must be 1-64 letters, digits, '-' or '_'");
    const title = has(raw, "title") ? raw.title : "Untitled";
    if (typeof title !== "string") throw new LibraryError("title must be a string");
    const uses = has(raw, "uses") ? raw.uses : 0;
    const recOrder = has(raw, "order") ? raw.order : order;
    return {
      id, title: squash(title).slice(0, MAX_TITLE) || "Untitled", body,
      folder: squash(folder).slice(0, 80) || "General", tags: cleanTags(has(raw, "tags") ? raw.tags : []),
      favorite: Boolean(raw.favorite), uses: isInt(uses) && uses >= 0 ? uses : 0,
      order: isInt(recOrder) ? recOrder : order, format: fmt,
      created_at: typeof raw.created_at === "string" ? raw.created_at : now,
      updated_at: typeof raw.updated_at === "string" ? raw.updated_at : now,
    };
  }
  const pub = (r) => Object.assign({}, r, { variables: variables(r.body) });

  function createLibrary(storage, starters, key = "prompt-amplifier:library") {
    let prompts;
    const saveAll = () => storage.setItem(key, JSON.stringify({ version: STORE_VERSION, prompts }));
    const rawSaved = storage.getItem(key);
    if (rawSaved !== null) {
      try {
        const data = JSON.parse(rawSaved);
        if (!data || !Array.isArray(data.prompts)) throw new LibraryError("not a Prompt Amplifier library");
        prompts = data.prompts.map((p, i) => sanitize(p, nowIso(), i));
      } catch (e) {
        // Never lose data silently: keep the unreadable copy under another key, then start fresh.
        storage.setItem(key + ":unreadable-" + Date.now(), rawSaved);
        if (root.console) root.console.warn("Prompt Amplifier: saved library was unreadable (" + e.message + "); kept a copy and started fresh.");
        prompts = null;
      }
    }
    if (!prompts) {
      const stamp = nowIso();
      prompts = starters.map((s, i) => sanitize(Object.assign({}, s, { order: i }), stamp, i));
      saveAll();
    }
    const index = (id) => {
      const i = prompts.findIndex((p) => p.id === id);
      if (i < 0) throw new LibraryError("no prompt with id '" + id + "'");
      return i;
    };
    const lib = {
      get prompts() { return prompts; },
      get: (id) => prompts[index(id)],
      folders: () => [...new Set(prompts.map((p) => p.folder))].sort((a, b) => cmp([asciiLower(a), a], [asciiLower(b), b])),
      tags: () => [...new Set(prompts.flatMap((p) => p.tags))].sort((a, b) => cmp([asciiLower(a), a], [asciiLower(b), b])),
      list(query = "", folder = "", tag = "", sort = "custom", favoritesOnly = false) {
        if (!SORTS.includes(sort)) throw new LibraryError("sort must be one of " + SORTS.join(", "));
        const q = asciiLower(query.trim()), tagL = asciiLower(tag.trim());
        const items = prompts.filter((p) => {
          if (folder && p.folder !== folder) return false;
          if (favoritesOnly && !p.favorite) return false;
          if (tagL && !p.tags.map(asciiLower).includes(tagL)) return false;
          if (q && !(asciiLower(p.title).includes(q) || asciiLower(p.body).includes(q) || p.tags.some((t) => asciiLower(t).includes(q)))) return false;
          return true;
        });
        const keys = {
          custom: (p) => [p.order, p.created_at, p.id],
          title: (p) => [asciiLower(p.title), p.id],
          folder: (p) => [asciiLower(p.folder), p.order, p.id],
          most_used: (p) => [-p.uses, asciiLower(p.title), p.id],
        };
        if (sort === "recent") items.sort((a, b) => cmp([b.updated_at, a.id], [a.updated_at, b.id]));
        else items.sort((a, b) => cmp(keys[sort](a), keys[sort](b)));
        return items;
      },
      add(fields) {
        const stamp = nowIso();
        const next = prompts.reduce((m, p) => Math.max(m, p.order), -1) + 1;
        const raw = {};
        for (const [k, v] of Object.entries(fields)) if (!["id", "uses", "order", "created_at", "updated_at"].includes(k)) raw[k] = v;
        const rec = sanitize(raw, stamp, next);
        while (prompts.some((p) => p.id === rec.id)) rec.id = newId();
        prompts.push(rec);
        saveAll();
        return rec;
      },
      update(id, fields) {
        const i = index(id);
        const allowed = ["title", "body", "folder", "tags", "favorite", "format"];
        const ignored = ["id", "variables", "uses", "order", "created_at", "updated_at"];
        const unknown = Object.keys(fields).filter((k) => !allowed.includes(k) && !ignored.includes(k)).sort();
        if (unknown.length) throw new LibraryError("unknown field(s): " + unknown.join(", "));
        const merged = Object.assign({}, prompts[i]);
        for (const k of allowed) if (has(fields, k)) merged[k] = fields[k];
        const rec = sanitize(merged, nowIso(), prompts[i].order);
        rec.updated_at = nowIso();
        prompts[i] = rec;
        saveAll();
        return rec;
      },
      remove(id) { prompts.splice(index(id), 1); saveAll(); },
      duplicate(id) { const src = lib.get(id); return lib.add(Object.assign({}, src, { title: (src.title + " (copy)").slice(0, MAX_TITLE) })); },
      recordUse(id) { const i = index(id); prompts[i].uses += 1; saveAll(); return prompts[i]; },
      reorder(ids) {
        if (!Array.isArray(ids) || !ids.every((x) => typeof x === "string") || new Set(ids).size !== ids.length) {
          throw new LibraryError("ids must be a list of distinct prompt ids");
        }
        const known = new Set(prompts.map((p) => p.id));
        const missing = ids.filter((x) => !known.has(x));
        if (missing.length) throw new LibraryError("unknown id(s): " + missing.join(", "));
        const rank = new Map(ids.map((id, n) => [id, n]));
        const rest = prompts.filter((p) => !rank.has(p.id)).sort((a, b) => cmp([a.order, a.created_at, a.id], [b.order, b.created_at, b.id]));
        rest.forEach((p, n) => rank.set(p.id, ids.length + n));
        for (const p of prompts) p.order = rank.get(p.id);
        saveAll();
        return lib.list();
      },
      exportJson() {
        return JSON.stringify({ format: "prompt-amplifier-library", version: STORE_VERSION, exported_at: nowIso(),
          prompts: lib.list() }, null, 2) + "\n";
      },
      exportMarkdown() {
        const out = ["# Prompt Amplifier Library", "", "<!-- prompt-amplifier:library v1 -->", ""];
        for (const p of lib.list()) {
          const meta = {};
          for (const k of ["id", "title", "folder", "tags", "favorite", "uses", "order", "format", "created_at", "updated_at"]) meta[k] = p[k];
          const metaJson = JSON.stringify(meta).replace(/>/g, "\\u003e");
          const longest = (p.body.match(/`+/g) || []).reduce((m, s) => Math.max(m, s.length), 0);
          const fence = "`".repeat(Math.max(3, longest + 1));
          const tags = p.tags.join(", ");
          out.push("## " + p.title, "", "*Folder:* " + p.folder + (tags ? " · *Tags:* " + tags : ""), "",
            META_PREFIX + metaJson + " -->", "", fence + "text", p.body, fence, "");
        }
        return out.join("\n");
      },
      importData(content, fmt = "json", mode = "merge") {
        if (!["merge", "replace"].includes(mode)) throw new LibraryError("mode must be 'merge' or 'replace'");
        let records;
        if (fmt === "json") records = parseJsonExport(content);
        else if (fmt === "markdown" || fmt === "md") records = parseMarkdownExport(content);
        else throw new LibraryError("format must be 'json' or 'markdown'");
        const stamp = nowIso();
        const clean = records.map((r, i) => sanitize(r, stamp, i));
        let added = 0, updated = 0;
        if (mode === "replace") prompts = [];
        for (const rec of clean) {
          const i = prompts.findIndex((p) => p.id === rec.id);
          if (i >= 0) { prompts[i] = rec; updated++; } else { prompts.push(rec); added++; }
        }
        saveAll();
        return { imported: clean.length, added, updated, total: prompts.length };
      },
    };
    return lib;
  }
  function parseJsonExport(content) {
    let data;
    try { data = JSON.parse(content); } catch (e) { throw new LibraryError("not valid JSON: " + e.message); }
    if (data && typeof data === "object" && !Array.isArray(data)) data = data.prompts;
    if (!Array.isArray(data)) throw new LibraryError("JSON import needs a list of prompts or an object with a 'prompts' list");
    return data;
  }
  function parseMarkdownExport(content) {
    const lines = content.replace(/\r\n/g, "\n").split("\n");
    const records = [];
    let i = 0;
    while (i < lines.length) {
      const line = lines[i];
      if (line.startsWith(META_PREFIX) && line.endsWith(" -->")) {
        let meta;
        try { meta = JSON.parse(line.slice(META_PREFIX.length, -4)); } catch (e) { throw new LibraryError("line " + (i + 1) + ": bad prompt metadata: " + e.message); }
        let j = i + 1;
        while (j < lines.length && lines[j] === "") j++;
        const m = j < lines.length ? /^(`{3,})text$/.exec(lines[j]) : null;
        if (!m) throw new LibraryError("line " + (j + 1) + ": expected a ```text fence after the metadata");
        let k = j + 1;
        while (k < lines.length && lines[k] !== m[1]) k++;
        if (k >= lines.length) throw new LibraryError("line " + (j + 1) + ": unclosed fence");
        records.push(Object.assign({}, meta, { body: lines.slice(j + 1, k).join("\n") }));
        i = k + 1;
      } else i++;
    }
    return records;
  }

  // ── the /api/* endpoints of server.py, answered in the page ───────────
  function createLocalApi(data, storage) {
    const VERSION = data.version || VERSION_FALLBACK;
    const engine = createAnalyzer(data.lexicon, VERSION);
    let lib = null;
    const library = () => (lib = lib || createLibrary(storage, data.starters));
    const json = (status, payload) => new Response(JSON.stringify(payload), { status, headers: { "Content-Type": "application/json; charset=utf-8" } });
    async function handle(path, init) {
      const url = new URL(path, "http://demo.local/");
      const method = (init.method || "GET").toUpperCase();
      const q = Object.fromEntries(url.searchParams.entries());
      const parts = url.pathname.split("/").slice(2).filter(Boolean).map(decodeURIComponent);
      const body = () => {
        if (!init.body) return {};
        try { return JSON.parse(init.body); } catch (_) { throw Object.assign(new Error("body is not valid JSON"), { status: 400 }); }
      };
      if (parts[0] === "health") return json(200, { status: "ok", engine: "in-browser JS", version: VERSION });
      if (parts[0] === "analyze" && method === "POST") {
        const b = body();
        if (typeof b.prompt !== "string" && b.prompt !== undefined) return json(400, { error: "prompt must be a string" });
        const fmt = b.format === undefined ? "plain" : b.format;
        if (!FORMATS.includes(fmt)) return json(400, { error: "format must be plain, markdown, xml or scrawl" });
        return json(200, engine.analyze(b.prompt || "", fmt, b.answers || {}));
      }
      if (parts[0] === "chips") return json(200, { chips: data.chips });
      if (parts[0] === "export") {
        const fmt = q.format || "json";
        if (fmt === "json") return new Response(library().exportJson(), { status: 200 });
        if (fmt === "markdown" || fmt === "md") return new Response(library().exportMarkdown(), { status: 200 });
        return json(400, { error: "format must be json or markdown" });
      }
      if (parts[0] === "import" && method === "POST") {
        const b = body();
        if (typeof b.content !== "string") return json(400, { error: "content must be a string" });
        return json(200, library().importData(b.content, b.format || "json", b.mode || "merge"));
      }
      if (parts[0] === "library") {
        const L = library(), rest = parts.slice(1);
        if (!rest.length && method === "GET") {
          const items = L.list(q.q || "", q.folder || "", q.tag || "", q.sort || "custom", ["1", "true"].includes(q.favorites || ""));
          return json(200, { prompts: items.map(pub), folders: L.folders(), tags: L.tags(), total: L.prompts.length, store: "this browser (localStorage)" });
        }
        if (!rest.length && method === "POST") return json(201, pub(L.add(body())));
        if (rest[0] === "reorder" && rest.length === 1 && method === "POST") return json(200, { prompts: L.reorder(body().ids).map(pub) });
        if (rest.length === 1 && method === "GET") return json(200, pub(L.get(rest[0])));
        if (rest.length === 1 && (method === "PUT" || method === "PATCH")) return json(200, pub(L.update(rest[0], body())));
        if (rest.length === 1 && method === "DELETE") { L.remove(rest[0]); return json(200, { deleted: rest[0] }); }
        if (rest.length === 2 && rest[1] === "duplicate" && method === "POST") return json(201, pub(L.duplicate(rest[0])));
        if (rest.length === 2 && rest[1] === "use" && method === "POST") return json(200, pub(L.recordUse(rest[0])));
        return json(404, { error: "unknown library endpoint" });
      }
      return json(404, { error: "unknown endpoint" });
    }
    return async function localFetch(path, init = {}) {
      try { return await handle(path, init); } catch (e) {
        if (e instanceof LibraryError) return json(e.message.startsWith("no prompt with id") ? 404 : 400, { error: e.message });
        return json(e.status || 500, { error: e.message });
      }
    };
  }

  root.PromptAmplifierEngine = { createAnalyzer, createLibrary, createLocalApi, policy, tokenize, numbersWithUnits, LibraryError };
  // In the demo page: answer the workbench's /api/* calls here instead of a server (see app.js api()).
  if (root.PA_DATA && typeof root.document !== "undefined" && root.localStorage) {
    root.PromptAmplifierLocalApi = createLocalApi(root.PA_DATA, root.localStorage);
  }
})(typeof window !== "undefined" ? window : globalThis);
