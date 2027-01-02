# Prompt Amplifier

Website: [ML Innovations Research Lab](https://mlinnovationsllc.com) | [This project on the lab website](https://mlinnovationsllc.com/tools/prompt-amplifier/)

**Say exactly what you mean, to any AI.**

[![CI](https://github.com/ZodiacDog/Prompt-Amplifier/actions/workflows/ci.yml/badge.svg)](https://github.com/ZodiacDog/Prompt-Amplifier/actions/workflows/ci.yml)

**[▶ Live interactive demo](https://zodiacdog.github.io/Prompt-Amplifier/)**: the full workbench in your
browser, nothing to install · **[Quick CLI demo](#quick-cli-demo)**: `python3 demo/run_demo.py`

[![The Prompt Amplifier workbench: library on the left, draft and building blocks in the middle, clarity score, amplified prompt with Copy and Drag out, and coaching on the right](docs/workbench-preview.png)](https://zodiacdog.github.io/Prompt-Amplifier/)

*The workbench at 1600×1000 (Python server), captured by the headless-Chrome smoke test. Click it to open the live
demo.*

Prompt Amplifier is a free, offline pre-write workbench for anyone who works with AI: Grok, Claude,
ChatGPT, Gemini, or a model running on your own machine. You draft your prompt calmly, it points out
the few things that would actually change the answer (a missing goal, a request too broad to answer
well, two instructions that contradict each other), and you copy or drag the finished prompt into
whatever AI you use.

- **Stays quiet when your prompt is already clear.** Clear prompts pass straight through, unchanged.
- **Flags real gaps, not style.** Eight concrete gap types, each with a one-line "why it matters"
  and a one-click fix.
- **Never invents requirements.** Anything only you can decide is left as a `[bracketed]` blank,
  or filled in from your answer to a quick question.
- **No bloat.** No "act as a world-class expert" filler. In plain mode a changed prompt grows by
  about 25 words on average (measured below).
- **Your prompts, saved and sorted.** A local library with folders, tags, favorites, use counts,
  drag-to-reorder, `{{fill-in}}` templates, search, and lossless JSON and Markdown export.
- **Private by default.** Runs on your computer with no accounts and no internet. An AI rewrite
  through your own endpoint is optional and off unless you turn it on.

Built three ways, all checked against each other: **Python** (standard library only), **Rust** (no
external crates), and **SCRAWL** (the scoring and coaching policy as SCRAWL v1.4 programs, run on
the real `rosetta` 1.4.0 VM).

---

## Try it

### Live interactive demo

**https://zodiacdog.github.io/Prompt-Amplifier/** runs the same three-pane workbench entirely in your
browser: no install, no server, no account. Write or pick a prompt, click or drag building blocks
into it, watch a clear prompt pass straight through while a vague one gets amplified, answer the
quick questions, flip Before/After, switch between Plain, Markdown, XML and SCRAWL, then copy or drag
the result into any AI chat.

How it works: the page uses the real workbench files (`app.js`, `style.css`, `index.html` copied by
`tools/build_demo.py`) and a JavaScript port of the analyzer and policy (`docs/engine.js`) that reads
the same `lexicon.json`, `chips.json` and `starters.json`. The tests require the browser engine to
give **exactly the same analysis as Python and Rust** on 1,610 inputs (the full parity corpus plus
every starter in every format). Your saved prompts stay in that browser's `localStorage`; nothing is
sent anywhere. Use Export to keep a copy. You can also open `docs/index.html` straight from a clone.

### Quick CLI demo

```bash
git clone https://github.com/ZodiacDog/Prompt-Amplifier && cd Prompt-Amplifier
python3 demo/run_demo.py        # Python 3.10+, nothing to install
demo/demo.sh                    # same tour; builds the Rust engine first if cargo is available
```

Six short steps, each printing the exact command it runs so you can copy it: a clear prompt that
passes through untouched, an underspecified one that gets amplified with three clarifying questions
(then answered), a broad ask and a topic-only ask, a contradiction caught ("short" vs "at least 5000
words"), one prompt in all four output formats, and Python vs Rust analyzing both benchmark suites
side by side (outputs compared, speed measured live on your machine). It ends with how to start the
local workbench; `python3 demo/run_demo.py --serve` starts it for you.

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
$ prompt-amp analyze "Explain quantum computing"
Clarity 75/100 · LIGHT POLISH · task: explain
  [low] MISSING_AUDIENCE_OR_CONTEXT: The same content written for an expert and for a beginner looks completely different.
         fix: Audience/context: [who it is for and what they already know]
  [medium] BROAD_REQUEST: "quantum computing" could fill a book; with no focus the model picks one for you, usually a generic overview.
         fix: Focus: [which part of quantum computing, how deep, and what it is for]
Questions:
  1. Who is this for, and what do they already know?

Amplified (plain):
Explain quantum computing

Audience/context: [who it is for and what they already know]

$ prompt-amp analyze "Write a short story, at least 5000 words, about a lighthouse keeper."
Clarity 65/100 · AMPLIFY · task: writing
  [high] CONFLICTING_INSTRUCTIONS: Contradictory instructions force the model to silently pick one, and it may pick the wrong one.
         fix: Resolve: [pick "short" or "5000 words"]
  ...

$ prompt-amp analyze "What is the capital of France?"
Clarity 100/100 · PASS THROUGH · task: question

Prompt is clear; passed through unchanged:
What is the capital of France?
```

## The workbench

| Pane | What it does |
|------|--------------|
| **Prompt Library** (left) | Search; sort by Custom Order, Recent, Most Used, A–Z or Folder; folder pills; favorites; drag-and-drop reordering; duplicate and delete. The list scrolls on its own, so **Export JSON / Export Markdown / Import** stay pinned at the bottom of the pane. |
| **Pre-Write Workbench** (center) | Title, folder and tags; a calm draft box (Enter never sends anything) with live word, character and estimated-token counts; building-block chips you can click to add or drag into the draft; automatic inputs for `{{variables}}`; Plain, Markdown, XML or SCRAWL output; Save, Save Copy, Clear; your unsaved draft survives a page reload. |
| **Amplifier & Fluency Coach** (right) | Clarity gauge and a Pass-Through / Light Polish / Amplify badge, then the **amplified prompt right under the score**, with a pinned bar holding **Copy prompt** and **⠿ Drag out** (the card itself can be dragged too) that stays on screen while the pane scrolls. Below it: up to three quick questions whose answers update the prompt as you type, a Before/After diff, and "What to fix" gap cards with an **Apply fix** button. |

Keyboard: **Ctrl/⌘ + S** saves, **Ctrl/⌘ + Shift + C** copies the amplified prompt. Copy waits
for an analysis of the current draft, so text typed a moment ago is never left out; pressing on a
drag source starts the same refresh. Some browsers keep Ctrl+Shift+C for their developer tools; the
Copy button always works.

## What it checks

| Code | Severity | Weight | Flagged when |
|------|----------|-------:|--------------|
| `MISSING_GOAL` | high | 35 | No request or question, nothing specific to act on ("Make it better", "Write a blog post"), or a topic-only ask with no result named ("Tell me about AI", "Help me with marketing") |
| `CONFLICTING_INSTRUCTIONS` | high | 25 | Both sides of a contradiction: brief vs exhaustive or "in detail", brevity vs a long length ("short story, at least 5000 words", "brief summary, 10 pages", "one-sentence … in 2000 words"), no code vs code ("without writing any code … implement"; "no code comments" is *not* a no-code request), formal vs casual |
| `VAGUE_VERBS_OR_QUANTIFIERS` | medium | 15 | "better", "improve", "optimize", "stuff"… with no measurable target anywhere in the prompt |
| `MISSING_VERIFICATION` | medium | 10 | A code or analysis task with no tests, checks, criteria or sources |
| `MISSING_OUTPUT_FORMAT` | low | 10 | A longer task with no format, structure or length |
| `MISSING_CONSTRAINTS` | low | 10 | A longer task with no limits, numbers, tone or length words, or things to avoid |
| `MISSING_AUDIENCE_OR_CONTEXT` | low | 10 | Writing, explaining or planning with no audience or context |
| `BROAD_REQUEST` (new in 1.1) | medium | 15 | A short open-ended request with nothing that narrows it ("Explain quantum computing", "Give me a workout plan"): no number, format, limit, audience, or reference to text you supplied |

**Clarity score** = 100 − the weights of the gaps found (never below 0).
**Action:** 90+ → `pass_through` (nothing shown, nothing asked), 70–89 → `light_polish`
(1 question, 2 if a high-severity gap is present), below 70 → `amplify` (up to 3 questions).
Direct questions ("Why is the sky blue?") are not held to the task rules, and transformations
(translate, convert, proofread) take their format and length from the input, so short factual asks
like "Convert 72F to Celsius" pass straight through.

The word lists live in one file, [`prompt_amplifier/data/lexicon.json`](prompt_amplifier/data/lexicon.json),
which both engines read, so a change there changes Python and Rust together.

### Output formats

`plain` (default) keeps your words and adds only the missing lines. `markdown` gives
`## Goal` plus one section per gap (Context, Focus, Constraints, Output, Verification…). `xml` gives
`<prompt><goal>…</goal>…</prompt>`. `scrawl` gives a SCRAWL intent frame: the prompt and its
sections as `#` comment lines plus a short program that `rosetta` compiles and runs to yield
`[score, action, gap count]` (the test suite runs such frames on the real VM).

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

Measured on this build on Saturday, Dec 12, 2026 (Intel Xeon, 8 vCPU; Python 3.13.5; rustc 1.85.1).
Raw numbers: [`benchmarks/results.json`](benchmarks/results.json).

**Tests**

| Suite | Count | Result |
|-------|------:|--------|
| Python (`python -m unittest discover -s tests -t .`) | 99 | all pass, 0 skipped |
| Rust (`cargo test`) | 27 | all pass |
| `cargo clippy --all-targets -- -D warnings` | – | 0 warnings |
| SCRAWL VM tables (`scrawl/check_scrawl.py --rust`) | 637 input combinations across 4 programs | SCRAWL VM = Python = Rust on all 637 |
| Python vs Rust analyzer | 1,590 corpus prompts (all formats, with answers) + 288 suite × format outputs | identical JSON on every one |
| Browser demo engine (`docs/engine.js`) vs Python and Rust | 1,610 inputs (parity corpus + 5 starters × 4 formats) | identical JSON on every one |
| Web workbench in headless Chrome (`tools/ui_smoke.sh python|rust`) | 24 checks per server | all pass on both servers, 0 JS console errors |
| Browser demo in headless Chrome (`tools/ui_smoke.sh static|static-file`) | 27 checks, served like GitHub Pages and opened from file:// | all pass both ways, 0 JS console errors |

The 99 Python tests include the HTTP API contract run against **both** servers, CLI tests run against
**both** CLIs, the shared library file written by one engine and read by the other, the AI hook
against a local mock endpoint, and SCRAWL-format output compiled and run on `rosetta`. The UI
check drives real Chrome: Copy, Drag out and Export/Import visible without scrolling at 1600×1000,
Copy pinned while the coach pane scrolls, Ctrl/⌘+S and Ctrl/⌘+Shift+C, chip click and chip
drag-and-drop into the draft, drag-out carrying the current amplified prompt, Apply fix, live
question answers, a clear question passing through with no coaching shown, the Before/After diff,
and library card drag-to-reorder. On the static demo it also checks that the library survives a
reload and that a Markdown export imports back losslessly.

**Accuracy.** Two labeled suites, reported separately:

- [`benchmarks/eval_suite.json`](benchmarks/eval_suite.json): 52 hand-labeled prompts (20 clear,
  20 underspecified, 12 contradictory). The rules were developed against these, so this is a
  **regression baseline**, not an independent benchmark.
- [`benchmarks/heldout_suite.json`](benchmarks/heldout_suite.json): 20 fresh edge cases (9 clear,
  7 underspecified, 4 contradictory) written and labeled **before** the 1.1 changes and never tuned
  against. Its SHA-256 (`517e5f77…`) is recorded in `results.json`.

| Metric | 52-case baseline, 1.0 → **1.1** | 20 held-out, 1.0 → **1.1** |
|--------|-------------------------------|----------------------------|
| Pass-through vs intervene (the zero-nag decision) | 44 (84.6%) → **51 (98.1%)** | 12 (60%) → **17 (85%)** |
| Exact action (pass_through / light_polish / amplify) | 35 (67.3%) → **40 (76.9%)** | 10 (50%) → **13 (65%)** |
| Clear prompts nagged | 2 of 20 → **0 of 20** | 2 of 9 → **2 of 9** |
| Prompts that needed help but passed through | 6 of 32 → **1 of 32** | 6 of 11 → **1 of 11** |
| Gap codes: precision / recall / F1 | 0.623 / 0.828 / 0.711 → **0.733 / 0.948 / 0.827** | 0.292 / 0.368 / 0.326 → **0.481 / 0.684 / 0.565** |
| Exact gap sets | 29 → **33** of 52 | 5 → **8** of 20 |
| Plain mode, words added to changed prompts | mean +27.9 → **+25.3**, max +60 | mean +18.4, max +40 (1.1) |

The 1.0 numbers come from re-running the 1.0.0 commit (`a291b96`) on the same machine. 1.0
could not report `BROAD_REQUEST`, which is 2 of the 19 expected held-out gaps.

Honest notes:
- **Contradictory prompts, exact action got worse on the baseline (4/12 → 2/12)** even though the
  contradiction itself is now found in all 11 that have one (was 8, plus a false alarm on "no code
  comments", which is gone). A contradiction (−25) plus
  any second gap (−10) scores 65, which is Amplify, while those labels say Light Polish. We did not
  change weights to fit the labels. On the held-out set 0 of 4 contradictory prompts get the exact
  labeled action, and 2 of the 4 contradictions are missed entirely.
- **Held-out misses** (all listed in `results.json` under `disagreements`): contradictions
  outside the word lists ("Reply in English only, but write the whole thing in Spanish"; "Don't use
  any code, but show me the exact Python" — "Python" alone is not read as a code request); "Write a
  speech" is flagged as too broad instead of missing its goal; "good" in "good morning" counts as
  vague wording; and two clear prompts still get a light-polish nag.
- The labels are ours, and the person who wrote the held-out set also wrote the fixes and knew
  which weaknesses were being targeted. Read the held-out numbers as a cleaner check than the
  baseline, not as an independent benchmark. Whether amplified prompts get better answers from a
  given model is not measured here.

**Speed** (52-case suite, 200 iterations, each engine's own `bench` command)

| Engine | Analyses / second | Per analysis |
|--------|------------------:|-------------:|
| Python | 19,866 | 50.3 µs |
| Rust | 92,091 | 10.9 µs |

Rust is 4.6× faster here. The 1.1 rules cost some speed: re-running 1.0.0 on the same machine gave
about 41.5 µs (Python) and 10.3 µs (Rust). Both are far below what a person can notice while typing.

Reproduce everything:

```bash
(cd rust && cargo test && cargo clippy --all-targets -- -D warnings && cargo build --release)
python -m unittest discover -s tests -t .                      # parity tests use rust/target/release/prompt-amp-rs and rosetta
python scrawl/check_scrawl.py --rust rust/target/release/prompt-amp-rs
python benchmarks/run_bench.py --rust rust/target/release/prompt-amp-rs
tools/ui_smoke.sh python && tools/ui_smoke.sh rust             # Node 22+ and Chrome/Chromium
tools/ui_smoke.sh static && tools/ui_smoke.sh static-file      # the browser demo in docs/
python3 demo/run_demo.py                                       # the CLI tour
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
tests/                unit, API, CLI, library interop, Python-vs-Rust, JS demo and SCRAWL parity tests
tools/                ui_smoke.sh + ui_smoke.mjs (headless Chrome), build_demo.py, js_batch.mjs
benchmarks/           eval_suite.json, heldout_suite.json, run_bench.py, results.json
demo/                 run_demo.py + demo.sh: the CLI tour
docs/                 GitHub Pages demo: index.html, engine.js (JS engine), data.js, app.js, style.css
                      (generated by tools/build_demo.py except engine.js); ARCHITECTURE.md,
                      workbench-preview.png
```

## License and credits

Apache-2.0. Created by **Michael L. McKnight (ML), ML Innovations Research Lab**
(ml.innovations.research.lab@gmail.com). Contributor: **Korg** (AI assistant, Grok Bot).
SCRAWL and ROSETTA are by M. L. McKnight / ML Innovations Research Lab.
