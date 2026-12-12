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
                         │ = (all 371 input combinations)  │
                    ┌────┴──────────────────────────────────┴───┐
                    │ scrawl/*.scrawl on the rosetta 1.4.0 VM   │
                    └───────────────────────────────────────────┘
```

## Analysis pipeline

1. **Tokenize.** ASCII letters and digits, lowercased, split on everything else. Non-ASCII text is
   ignored by design so both engines see exactly the same tokens.
2. **Features.** Task type (question, code, analysis, writing, explain, planning or general) from
   the lexicon's category lists; whether there is a request verb or a question; the count of
   content words; digits; and the token set for the marker lists.
3. **Gap detection** (`_detect` in `analyzer.py`, `detect` in `analyzer.rs`):
   - `MISSING_GOAL`: empty prompt, no request verb and not a question, or no content word to act on.
   - `CONFLICTING_INSTRUCTIONS`: both sides of a lexicon conflict rule match (token or phrase).
   - `VAGUE_VERBS_OR_QUANTIFIERS`: a vague word with no number and no measurable target word.
   - For everything except questions:
     `MISSING_VERIFICATION` (code and analysis tasks only),
     `MISSING_OUTPUT_FORMAT` and `MISSING_CONSTRAINTS` (only when there are at least
     `complex_min_tokens` = 6 tokens), and `MISSING_AUDIENCE_OR_CONTEXT` (writing, explaining,
     planning).
4. **Policy** (`policy.py` / `policy.rs` / SCRAWL):
   - `score`: start at 100 and subtract each present gap's weight, floored at 0.
   - `action_for`: 90+ is pass_through, 70+ is light_polish, otherwise amplify.
   - `classify`: present gaps in priority order and the highest severity.
   - `coach`: question budget (0, 1 or 2, or up to 3) and whether gap cards are shown.
   - `select_format`: unknown formats fall back to plain; plain uses mode 0, 1 or 2 by action;
     structured formats always use mode 2.
5. **Amplify.** Each gap has a placeholder line (`[bracketed]`, never an invented requirement).
   An answer to that gap's question replaces the placeholder. Mode 1 adds the top fixes, mode 2
   adds every shown fix, in the fixed section order
   (goal, conflict, vague, audience, constraints, output, verification), and the result is
   rendered as plain, Markdown, XML or a SCRAWL intent frame.
6. **Diff.** A line-level LCS diff between the original and the amplified prompt.

The analyzer is deterministic: no randomness, no clock and no network. That is what makes exact
Python/Rust parity testable.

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
(debounced), keeps the unsaved draft in `localStorage`, and supports `?open=<id>` deep links and
Ctrl+S to save.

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
| Unit tests for analyzer, policy, library, CLI, server and AI hook | `tests/` (85), `rust/src/*` (24) |
| Python = Rust on 1,552 seeded prompts × formats × answers, the eval suite and policy tables | `tests/test_parity.py` |
| One HTTP contract run against both servers | `tests/test_server.py` |
| SCRAWL compile, lossless round trip, 371 VM runs = Python = Rust | `scrawl/check_scrawl.py`, `tests/test_scrawl_parity.py` |
| Accuracy and speed | `benchmarks/run_bench.py` → `benchmarks/results.json` |
| All of the above on every push | `.github/workflows/ci.yml` |
