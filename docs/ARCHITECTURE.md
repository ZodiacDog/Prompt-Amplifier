# Prompt Amplifier architecture

Prompt Amplifier is one design built three times: a Python engine, a Rust engine and the decision
policy in SCRAWL. One shared data file and one test suite keep them in step.

```text
                   prompt_amplifier/data/lexicon.json   (word lists, conflicts, weights,
                   chips.json · starters.json            thresholds, gap texts, section order)
                         │                    │ include_str! at build time
              ┌──────────┴─────────┐   ┌──────┴──────────────┐
              │ Python engine      │   │ Rust engine         │
              │ analyzer.py        │ = │ analyzer.rs         │   identical JSON for every prompt
              │ policy.py ─────────┼─=─┼─ policy.rs          │   (tests/test_parity.py)
              │ library.py         │ = │ library.rs          │   same library file format
              │ server.py + web/   │ = │ server.rs + web/    │   same API, same UI files
              │ ai_hook.py         │   │ ai.rs (http only)   │
              │ cli.py             │   │ main.rs             │
              └──────────┬─────────┘   └──────┬──────────────┘
                         │ = (all 637 input combinations)  │
                    ┌────┴──────────────────────────────────┴───┐
                    │ scrawl/*.scrawl on the rosetta 1.4.0 VM   │
                    └───────────────────────────────────────────┘
```

## Analysis pipeline

1. **Tokenize.** ASCII letters and digits, lowercased, split on everything else. Non-ASCII text is
   ignored by design so both engines see exactly the same tokens.
2. **Features.** Task type (question, code, transform, analysis, planning, writing, explain or
   general) from the lexicon's category lists; whether there is a request verb or a question (a
   question ends with "?" or starts with a wh-word or an auxiliary such as "is"/"can"); the count of
   content words; whether any digit appears; every number with the word after it
   (`numbers_with_units`: "at least 3,000 words" -> 3000 "words", "10-page" -> 10 "page"); and the
   token set for the marker lists.
3. **Gap detection** (`_detect` in `analyzer.py`, `detect` in `analyzer.rs`):
   - `MISSING_GOAL`: empty prompt, no request verb and not a question, no content word to act on,
     or a topic-only ask (a phrase such as "tell me about" / "help me with", only weak verbs, and
     no format word or number).
   - `CONFLICTING_INSTRUCTIONS`: both sides of a lexicon conflict rule match. A side can match
     a token, a phrase, a negation window (a negator such as "no"/"without"/"don't" up to 3 tokens
     before a target such as "code", unless the target is followed by a modifier such as
     "comments"), or a long length (a number of at least N words/pages/paragraphs/sentences).
   - `VAGUE_VERBS_OR_QUANTIFIERS`: a vague word with no number and no measurable target word. Greetings such as "good morning"
     in text being translated, converted or proofread are not vague.
   - For everything except questions:
     `MISSING_VERIFICATION` (code and analysis tasks only),
     `MISSING_OUTPUT_FORMAT` and `MISSING_CONSTRAINTS` (only when there are at least
     `complex_min_tokens` = 6 tokens, the goal is not missing, and the task is not a
     transformation), `MISSING_AUDIENCE_OR_CONTEXT` (writing, explaining, planning), and
     `BROAD_REQUEST` (an explain/writing/planning/analysis request, or an unbounded ask such as
     "Tell me everything about history", under 6 tokens with a goal but no
     digit, format, constraint, audience or deictic word such as "this"/"my"; the leftover content
     words are shown as the topic).
4. **Policy** (`policy.py` / `policy.rs` / SCRAWL):
   - `score`: start at 100 and subtract each present gap's weight, floored at 0.
   - `action_for`: 90+ is pass_through, 70+ is light_polish, otherwise amplify.
   - `classify`: present gaps in priority order (ids 1-8; BROAD_REQUEST is id 8) and the highest
     severity.
   - `coach`: question budget (0, 1 or 2, or up to 3) and whether gap cards are shown.
   - `select_format`: unknown formats fall back to plain; plain uses mode 0, 1 or 2 by action;
     structured formats always use mode 2.
5. **Amplify.** Each gap has a placeholder line (`[bracketed]`, never an invented requirement).
   An answer to that gap's question replaces the placeholder. Mode 1 adds the top fixes, mode 2
   adds every shown fix, in the fixed section order
   (goal, conflict, vague, focus, audience, constraints, output, verification), and the result is
   rendered as plain, Markdown, XML or a SCRAWL intent frame.
6. **Diff.** A line-level LCS diff between the original and the amplified prompt.

The analyzer is deterministic: no randomness, no clock and no network. That is what makes exact
Python/Rust parity testable.

Python finds numbers with one precompiled regular expression; Rust scans the UTF-8 bytes by
hand. Both implement the same rule, and the parity corpus includes numbers with commas, hyphens,
glued letters and overflow, so any drift shows up as a test failure.

## Library

One JSON document `{"version": 1, "prompts": [...]}`, written atomically (temp file, then
rename). Each prompt has an id, title, body, folder, tags, favorite flag, format, `order` (custom
order), `uses` (use count), and `created_at`/`updated_at` timestamps. Markdown export stores each prompt's
metadata as JSON in an `<!-- pa-meta: ... -->` comment (with `>` escaped) and the body in a
backtick fence longer than any backtick run inside it, so export and import is lossless. Both
engines read and write the same file, which `tests/test_library.py` checks in both directions.

## Web workbench

`web/index.html`, `style.css`, `app.js` and `favicon.svg`: no framework, no CDN and no build
step. The Python server serves them from the package; the Rust binary embeds them with
`include_str!`, so both serve byte-identical files. The UI calls `/api/analyze` on every edit
(debounced), keeps the unsaved draft in `localStorage`, and supports `?open=<id>` deep links.

Layout: library on the left (its list scrolls; Export JSON / Export Markdown / Import stay pinned at
the bottom), editor in the middle, coach on the right. In the coach pane the score comes first,
then a sticky bar with **Copy prompt** and **⠿ Drag out**, the amplified prompt, the Before/After
toggle, the questions, and the gap cards. Copy (button or Ctrl/⌘+Shift+C) waits until the analysis
matches the current draft text, format and answers; pressing a drag source starts that refresh.
Ctrl/⌘+S saves.

`tools/ui_smoke.sh python|rust` starts a server on a spare port with a temporary library, seeds three
prompts, and runs `tools/ui_smoke.mjs`, which drives headless Chrome over the DevTools protocol
(Node 22+ built-ins only): 23 checks covering layout at 1600×1000, both shortcuts, chip click and
drag-and-drop, drag-out from the handle and from the card, Apply fix, live question answers, the
diff, card reordering, and zero console errors. `--screenshot` writes the README image.

## Browser demo (docs/)

GitHub Pages serves `docs/` as a static site. `tools/build_demo.py` copies `app.js`, `style.css` and
`favicon.svg` unchanged from `prompt_amplifier/web/`, writes `index.html` with three small changes
(demo label, repo link, two extra scripts), and embeds the three data files in `data.js` so the page
also works from file://. `docs/engine.js` is a hand-written JavaScript port of `analyzer.py`,
`policy.py` and `library.py`; it sets `window.PromptAmplifierLocalApi`, which `app.js` calls instead
of `fetch` and which answers the same `/api/*` routes as `server.py`, with the library in
`localStorage`. `tests/test_demo.py` checks that docs/ is current and runs the engine under Node
(`tools/js_batch.mjs`) on the parity corpus and the starters, requiring output identical to Python
and to Rust. `tools/ui_smoke.sh static|static-file` runs the browser checks on it.

## Server security model

The server is a single-user local tool. It binds `127.0.0.1` by default. When bound to loopback it
rejects any request whose `Host` header is not a loopback name (403), which stops DNS-rebinding
pages from reaching the API. Every POST, PUT and PATCH must be `application/json` (415 otherwise),
which a cross-site HTML form cannot send. Bodies over 2 MB are rejected (413). Responses carry
`Content-Security-Policy: default-src 'self'`, `X-Content-Type-Options: nosniff` and
`Cache-Control: no-store`. There is no authentication; binding to a non-loopback address exposes
the library to anyone on that network, so only do that on a network you trust.

## Optional AI rewrite

`ai_hook.py` / `ai.rs` send the deterministic analysis result plus a fixed system prompt (keep
the user's intent and placeholders, add no requirements, return only the prompt) to an
OpenAI-compatible `/chat/completions` endpoint. It is never called unless `--ai-rewrite` and an
endpoint are given. Python uses urllib (http and https); Rust uses a plain `TcpStream` and so
supports http only.

## Verification

| Check | Where |
|-------|-------|
| Unit tests for analyzer, policy, library, CLI, server, AI hook and demos | `tests/` (99), `rust/src/*` (27) |
| Browser demo engine = Python = Rust on 1,610 inputs | `tests/test_demo.py` |
| Python = Rust on 1,590 seeded prompts × formats × answers, both benchmark suites and policy tables | `tests/test_parity.py` |
| One HTTP contract run against both servers | `tests/test_server.py` |
| SCRAWL compile, lossless round trip, 637 VM runs = Python = Rust | `scrawl/check_scrawl.py`, `tests/test_scrawl_parity.py` |
| Accuracy (52-case suite and frozen 20-case held-out suite) and speed | `benchmarks/run_bench.py` → `benchmarks/results.json` |
| The web workbench in a real browser, against both servers and as the static demo | `tools/ui_smoke.sh` |
| All of the above on every push | `.github/workflows/ci.yml` |
