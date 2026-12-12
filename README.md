# Prompt Amplifier

**Say exactly what you mean, to any AI.**

Prompt Amplifier is a free, offline pre-write workbench for anyone who works with AI: Grok, Claude,
ChatGPT, Gemini, or a model running on your own machine. You draft your prompt calmly, it points out
the few things that would actually change the answer (a missing goal, no audience, two instructions
that contradict each other), and you copy or drag the finished prompt into whatever AI you use.

- **Stays quiet when your prompt is already clear.** Clear prompts pass straight through, unchanged.
- **Flags real gaps, not style.** Seven concrete gap types, each with a one-line "why it matters"
  and a one-click fix.
- **Never invents requirements.** Anything only you can decide is left as a `[bracketed]` blank,
  or filled in from your answer to a quick question.
- **No bloat.** No "act as a world-class expert" filler. In plain mode a changed prompt grows by
  about 28 words on average (measured below).
- **Your prompts, saved and sorted.** A local library with folders, tags, favorites, use counts,
  drag-to-reorder, `{{fill-in}}` templates, search, and lossless JSON and Markdown export.
- **Private by default.** Runs on your computer with no accounts and no internet. An AI rewrite
  through your own endpoint is optional and off unless you turn it on.

![The Prompt Amplifier workbench: library on the left, draft and building blocks in the middle, clarity score and coaching on the right](docs/workbench-preview.png)

*The workbench, served by the Python engine (`docs/workbench-preview.png`, captured from a real run).*

Built three ways, all checked against each other: **Python** (standard library only), **Rust** (no
external crates), and **SCRAWL** (the scoring and coaching policy as SCRAWL v1.4 programs, run on
the real `rosetta` 1.4.0 VM).

---

## Quick start

```bash
git clone https://github.com/ZodiacDog/Prompt-Amplifier
cd Prompt-Amplifier
python3 -m pip install .            # Python 3.10+, no dependencies
prompt-amp serve                     # open http://127.0.0.1:8765/
```

Or the single-file Rust binary (the web workbench is built into it):

```bash
cd rust && cargo build --release
./target/release/prompt-amp-rs serve # same workbench, same API, same library file
```

From the terminal:

```text
$ prompt-amp analyze "Write a blog post about remote work productivity tips"
Clarity 70/100 · LIGHT POLISH · task: writing
  [low] MISSING_OUTPUT_FORMAT: Naming the shape and length up front saves a rewrite round-trip.
         fix: Output: [format and length, e.g. 5 bullet points, a table, or about 300 words]
  [low] MISSING_CONSTRAINTS: Limits and things to avoid keep the model from wandering into answers you'll throw away.
         fix: Constraints: [limits and things to avoid, e.g. no jargon, standard library only, under $500]
  [low] MISSING_AUDIENCE_OR_CONTEXT: The same content written for an expert and for a beginner looks completely different.
         fix: Audience/context: [who it is for and what they already know]
Questions:
  1. What format and length should the answer be in?

Amplified (plain):
Write a blog post about remote work productivity tips

Output: [format and length, e.g. 5 bullet points, a table, or about 300 words]

$ prompt-amp analyze "What is the capital of France?"
Clarity 100/100 · PASS THROUGH · task: question

Prompt is clear; passed through unchanged:
What is the capital of France?
```

## The workbench

| Pane | What it does |
|------|--------------|
| **Prompt Library** (left) | Search; sort by Custom Order, Recent, Most Used, A–Z or Folder; folder pills; favorites; drag-and-drop reordering; duplicate and delete; New Prompt; JSON and Markdown export and import. |
| **Pre-Write Workbench** (center) | Title, folder and tags; a calm draft box (Enter never sends anything) with live word, character and estimated-token counts; building-block chips you can click to add or drag into the draft; automatic inputs for `{{variables}}`; Plain, Markdown, XML or SCRAWL output; Save, Save Copy, Clear; your unsaved draft survives a page reload. |
| **Amplifier & Fluency Coach** (right) | Live clarity gauge and a Pass-Through / Light Polish / Amplify badge; gap cards with a short "why" and an **Apply fix** button; up to three quick questions whose answers update the prompt as you type; a Before/After diff; **Copy prompt** with confirmation; and a **draggable output card** you can drop straight into any AI chat box. |

## What it checks

| Code | Severity | Weight | Flagged when |
|------|----------|-------:|--------------|
| `MISSING_GOAL` | high | 35 | No request or question, or nothing specific to act on ("Make it better", "Write a blog post") |
| `CONFLICTING_INSTRUCTIONS` | high | 25 | Both sides of a contradiction: brief vs exhaustive, "no code" vs "write a script", formal vs casual |
| `VAGUE_VERBS_OR_QUANTIFIERS` | medium | 15 | "better", "improve", "optimize", "stuff"… with no measurable target anywhere in the prompt |
| `MISSING_VERIFICATION` | medium | 10 | A code or analysis task with no tests, checks, criteria or sources |
| `MISSING_OUTPUT_FORMAT` | low | 10 | A longer task with no format, structure or length |
| `MISSING_CONSTRAINTS` | low | 10 | A longer task with no limits, numbers or things to avoid |
| `MISSING_AUDIENCE_OR_CONTEXT` | low | 10 | Writing, explaining or planning with no audience or context |

**Clarity score** = 100 − the weights of the gaps found (never below 0).
**Action:** 90+ → `pass_through` (nothing shown, nothing asked), 70–89 → `light_polish`
(1 question, 2 if a high-severity gap is present), below 70 → `amplify` (up to 3 questions).
Direct questions ("Why is the sky blue?") are not held to the task rules.

The word lists live in one file, [`prompt_amplifier/data/lexicon.json`](prompt_amplifier/data/lexicon.json),
which both engines read, so a change there changes Python and Rust together.

### Output formats

`plain` (default) keeps your words and adds only the missing lines. `markdown` gives
`## Goal` plus one section per gap (Context, Constraints, Output, Verification…). `xml` gives
`<prompt><goal>…</goal>…</prompt>`. `scrawl` gives a SCRAWL intent frame: the prompt and its
sections as `#` comment lines plus a short program that `rosetta` compiles and runs to yield
`[score, action, gap count]` (the test suite runs every such frame on the real VM).

## CLI

Both `prompt-amp` (Python) and `prompt-amp-rs` (Rust) take the same commands:

```text
analyze  [TEXT | -f FILE | stdin] [--format plain|markdown|xml|scrawl] [--answer CODE=TEXT]... [--fail-under N] [--json]
amplify  [TEXT | -f FILE | stdin] [--format F] [--answer CODE=TEXT]... [--ai-rewrite --ai-endpoint URL --ai-model M] [--json]
coach    [TEXT | -f FILE]          interactive: answer the questions, get the final prompt
library  list|add|show|delete|export|import   (--sort, --folder, --tag, -q, --favorites, --var NAME=VALUE, --mode merge|replace)
chips    list the building blocks
serve    [--host 127.0.0.1] [--port 8765]
batch    JSON Lines in, one analysis per line out
bench    time the analyzer over the eval suite
```

`--store PATH` (or `PROMPT_AMPLIFIER_STORE`) picks the library file; the default is
`~/.prompt-amplifier/library.json`. Both engines read and write the same file.
`--fail-under` makes `analyze` usable as a gate in scripts and CI.

### Optional AI rewrite

Off by default. Point it at any OpenAI-compatible endpoint, for example a local Ollama:

```bash
prompt-amp amplify "Make it better" --ai-rewrite --ai-endpoint http://localhost:11434/v1 --ai-model llama3.1
```

The deterministic analysis always runs first; the model is told to keep your intent and placeholders
and not to add requirements. A key, if needed, comes from `--ai-key` or `PROMPT_AMPLIFIER_AI_KEY`.
The Rust engine supports `http://` endpoints (local and LAN models); its standard library has no TLS,
so use the Python engine for `https://` APIs.

## HTTP API

`GET /api/health` · `POST /api/analyze` `{prompt, format?, answers?}` · `GET /api/chips` ·
`GET|POST /api/library` · `GET|PUT|PATCH|DELETE /api/library/<id>` ·
`POST /api/library/<id>/duplicate` · `POST /api/library/<id>/use` · `POST /api/library/reorder` `{ids}` ·
`GET /api/export?format=json|markdown` · `POST /api/import` `{content, format, mode}`

The server binds `127.0.0.1` by default. On a loopback address it answers only loopback `Host`
headers (DNS-rebinding guard), every write must be `Content-Type: application/json` (a
cross-site form cannot send that), bodies are capped at 2 MB, and pages are served with a strict
Content-Security-Policy. Details in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Verified results

Everything below was measured on this build (Saturday, Dec 12, 2026; Intel Xeon, 8 vCPU;
Python 3.13.5; rustc 1.85.1). Raw numbers: [`benchmarks/results.json`](benchmarks/results.json).

**Tests**

| Suite | Count | Result |
|-------|------:|--------|
| Python (`python -m unittest discover -s tests -t .`) | 85 | all pass, 0 skipped |
| Rust (`cargo test`) | 24 | all pass |
| `cargo clippy --all-targets -- -D warnings` | – | 0 warnings |
| SCRAWL VM tables (`scrawl/check_scrawl.py --rust`) | 371 input combinations × 4 programs | SCRAWL VM = Python = Rust on all 371 |
| Python vs Rust analyzer | 1,552 corpus prompts (all formats, with answers) + 208 eval cases | identical JSON on every one |

The 85 Python tests include the HTTP API contract run against **both** servers, CLI tests run against
**both** CLIs, the shared library file written by one engine and read by the other, the AI hook
against a local mock endpoint, and SCRAWL-format output compiled and run on `rosetta`.

**Accuracy on the eval suite** ([`benchmarks/eval_suite.json`](benchmarks/eval_suite.json): 52
hand-labeled prompts: 20 clear, 20 underspecified, 12 contradictory)

| Metric | Result |
|--------|--------|
| Pass-through vs intervene (the zero-nag decision) | **44 / 52 (84.6%)** |
| Exact action (pass_through / light_polish / amplify) | 35 / 52 (67.3%) |
| Clear prompts left alone | 18 / 20 (2 false nags) |
| Underspecified or contradictory prompts that got help | 26 / 32 (6 missed) |
| Gap codes: precision / recall / F1 | 0.623 / 0.828 / 0.711 |
| Plain mode: words added to changed prompts | mean +27.9, max +60 |

Honest notes: the labels are ours, written from human judgment before measuring. The analyzer was
developed alongside these prompts, so read this as a regression baseline, not an independent
benchmark. After the first run, one ambiguity fix was made (the word "class" no longer marks a
prompt as a coding task, so "for my history class" is not treated as code); action accuracy was
35/52 before and after, gap F1 went from 0.706 to 0.711. The misses are listed in
`results.json` under `disagreements`: mostly broad asks with a specific-looking noun
("Tell me about AI"), contradictions phrased outside the word lists ("short story, at least 5000
words"), and contradictory prompts we labeled light_polish that also lack a format and so score
as amplify. Whether amplified prompts get better answers from a given model is not measured here.

**Speed** (same suite, 200 iterations, each engine's own `bench` command)

| Engine | Analyses / second | Per analysis |
|--------|------------------:|-------------:|
| Python | 23,700 | 42.2 µs |
| Rust | 98,893 | 10.1 µs |

Rust is 4.2× faster here; both are far below what a person can notice while typing.

Reproduce everything:

```bash
python -m unittest discover -s tests -t .                      # needs rust/target/release/prompt-amp-rs and rosetta for the parity tests
(cd rust && cargo test && cargo clippy --all-targets -- -D warnings && cargo build --release)
python scrawl/check_scrawl.py --rust rust/target/release/prompt-amp-rs
python benchmarks/run_bench.py --rust rust/target/release/prompt-amp-rs
```

`rosetta` 1.4.0: `cargo install --git https://github.com/ZodiacDog/SCRAWL-v1.1 --tag v1.4.0 --bin rosetta`.

## Repository layout

```text
prompt_amplifier/     Python engine (stdlib only)
  analyzer.py         intent analyzer, scoring, 4 output formats, line diff
  policy.py           score / action / coach / format policy (twin of the SCRAWL programs)
  library.py          JSON prompt library, templates, JSON + Markdown export/import
  ai_hook.py          optional OpenAI-compatible rewrite (urllib)
  server.py           ThreadingHTTPServer: web UI + JSON API
  cli.py              prompt-amp
  data/               lexicon.json (shared word lists), chips.json, starters.json
  web/                index.html, style.css, app.js, favicon.svg (no CDN, no build step)
rust/                 Rust engine (no external crates): prompt-amp-rs
  src/                main.rs, analyzer.rs, policy.rs, library.rs, server.rs, json.rs, ai.rs
scrawl/               SCRAWL v1.4 programs + check_scrawl.py (rosetta compile, round trip, VM tables)
tests/                unit, API, CLI, library interop, Python-vs-Rust and SCRAWL parity tests
benchmarks/           eval_suite.json, run_bench.py, results.json
docs/                 ARCHITECTURE.md, workbench-preview.png
```

## License and credits

Apache-2.0. Created by **Michael L. McKnight (ML), ML Innovations Research Lab**, Pheba, Mississippi
(ml.innovations.research.lab@gmail.com). Contributor: **Korg** (AI assistant, Grok Bot).
SCRAWL and ROSETTA are by M. L. McKnight / ML Innovations Research Lab.
