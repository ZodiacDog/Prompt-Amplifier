# Changelog

All notable changes to Prompt Amplifier are recorded here. Versions follow semantic versioning.

## 1.1.1 (2026-12-30)

### Fixed
- Python CLI: a prompt file that is missing, is not valid UTF-8, is a folder, or cannot be read now
  gives a one-line error on stderr and exit code 2, instead of a traceback and exit code 1. This
  applies to analyze, amplify and coach with -f/--file, and to library add --file and library import.
  Rust already reported these errors with exit code 2.
- Short unbounded requests such as "Tell me everything about history." are flagged as too broad
  instead of scoring 100 and passing through.
- Transforming text that contains a greeting, such as translating "Good morning", no longer flags the
  greeting as vague. Other vague wording is still flagged. Both analyzer fixes apply to Python, Rust
  and the browser demo.
- Transforming text that ends in a question mark, such as translating "Good morning, where is the train
  station?", no longer flags the greeting as vague in Python, Rust or the browser demo.

### Privacy
- Removed personal location details from the notice, README, SCRAWL comments and a benchmark prompt.

## 1.1.0 (2026-12-12)

An engineering and UX once-over of 1.0.0. Created by Michael L. McKnight (ML), ML Innovations
Research Lab; contributor Korg (AI assistant).

### Analyzer (Python and Rust, identical output)
- New gap **BROAD_REQUEST** ("Too broad", medium, weight 15): a short explain / write / plan /
  analyze request with nothing that narrows it ("Explain quantum computing", "Give me a workout
  plan"). It names the topic and asks which part matters and what it is for.
- **Topic-only asks miss the goal**: "Tell me about AI", "Help me with marketing" (only weak verbs
  such as help/tell, a topic phrase, and no format or number) are now MISSING_GOAL.
- **Numeric length contradictions**: brevity words or "one sentence / one paragraph" against a long
  length ("at least 5000 words", "10 pages", "2,000 words"; thresholds in lexicon.json). Numbers are
  read with thousands commas and hyphenated units ("10-page").
- **Boundary-aware "no code"**: a negator up to 3 words before "code" ("without writing any code",
  "don't use any code") counts; "no code comments" / "no code style" no longer does.
- "in detail" / "in great detail" count as the exhaustive side of brief-vs-detailed.
- Transformations (translate, convert, proofread, transcribe) form their own task type and are not
  asked for a format or limits; any digit in the prompt counts as a number (so "72F" does), and
  "Convert 72F to Celsius" passes through.
- Format and limit gaps are skipped while the goal itself is missing (fix the goal first).
- Tone and length words (brief, detailed, formal, casual…) and fixed forms (haiku, sonnet, limerick)
  count as constraints; "fix" is no longer a vague word; "file(s)" no longer counts as an output
  format; "report" no longer makes a prompt an analysis task; "Do …" / "Have …" without a question
  mark are requests, not questions; "presentation" and "pitch" are writing deliverables.

### Policy and SCRAWL
- 8 gap flags instead of 7 in policy.py, policy.rs, intent_scorer.scrawl and gap_classifier.scrawl
  (BROAD_REQUEST is id 8: medium severity, last in priority). coach_policy covers 0-8 gaps.
- Exhaustive VM tables grow from 371 to 637 runs (256 + 256 + 90 + 35); all agree with Python and Rust.

### Web workbench
- The amplified prompt now sits right under the score, with a pinned bar (**Copy prompt**,
  **⠿ Drag out**) that stays visible while the coach pane scrolls. At 1600×1000 the Copy button was
  at the very bottom edge in 1.0.0; it is now about 235 px from the top of the window.
- Gap cards are tighter and come after the questions under "What to fix (n)".
- Library: the list scrolls on its own and **Export JSON / Export Markdown / Import** are pinned at
  the bottom of the pane; the open prompt is kept in view.
- **Ctrl/⌘+Shift+C** copies the amplified prompt (Ctrl/⌘+S still saves); shortcuts are shown under
  the output.
- Fixed: Copy right after typing could copy the analysis of the previous draft (typing is debounced);
  Copy now waits for a fresh analysis and pressing a drag source starts one.
- Fixed: a failed Duplicate raised an unhandled promise rejection; it now shows an error toast.
- New `tools/ui_smoke.sh` / `tools/ui_smoke.mjs`: headless Chrome over the DevTools protocol (Node 22+,
  no npm packages) checks layout, shortcuts, chip click and drag-and-drop, drag-out, Apply fix, live
  questions, the diff, card reordering and zero console errors against either server. New CI job.

### Demo
- **Zero-install browser demo** in `docs/` for GitHub Pages (also opens from file://): the real
  workbench files plus `docs/engine.js`, a JavaScript port of the analyzer, policy and library that
  reads the same lexicon, chips and starters. The library is kept in the browser's localStorage.
  The tests hold it identical to Python and Rust on 1,610 inputs; the headless-Chrome smoke test
  runs 27 checks on it, served like Pages and from file://.
- `app.js` calls `window.PromptAmplifierLocalApi` instead of `fetch` when the demo engine is present;
  nothing else in the workbench changed.
- **CLI tour**: `demo/run_demo.py` / `demo/demo.sh` (pass-through, amplify with questions and answers,
  broad and topic-only asks, a contradiction, all four formats, Python vs Rust parity and speed,
  how to start the workbench).
- UI smoke test: new check that a clear question passes through with no coaching shown (24 checks
  per server).

### Benchmarks
- New held-out suite `benchmarks/heldout_suite.json` (20 cases, written before these changes, never
  tuned against, SHA-256 recorded). `run_bench.py` reports it separately from the 52-case baseline.
- 52-case baseline: action 35 → 40/52, pass-vs-intervene 44 → 51/52, gap F1 0.711 → 0.827.
  Held-out: action 10 → 13/20, pass-vs-intervene 12 → 17/20, gap F1 0.326 → 0.565.
  Contradictory exact action fell from 4/12 to 2/12 on the baseline (see README). Python is slower
  (about 41.5 → 50 µs per analysis on the same machine); Rust about 10.3 → 10.9 µs.

### Tests
- Python 85 → 99 (4 of them for the demos), Rust 24 → 27; parity corpus 1,552 → 1,590 prompts (adds the held-out and edge cases).

## 1.0.0 (2026-12-12)

First release. Created by Michael L. McKnight (ML), ML Innovations Research Lab; contributor Korg (AI assistant).

### Added
- **Python engine** (`prompt_amplifier/`, standard library only): a rule-based intent analyzer with
  seven gap types, a clarity score, a pass-through / light-polish / amplify gate, up to three
  clarifying questions, answers folded back into the prompt, four output formats (plain, Markdown,
  XML, SCRAWL intent frame), and a line diff.
- **Prompt library**: one JSON file with atomic writes; folders, tags, favorites, use counts,
  custom order plus recent / most-used / title / folder sorts, search, `{{variable}}` templates,
  duplicate, and lossless JSON and Markdown export/import (merge or replace). Five starter prompts
  and twelve building-block chips.
- **Web workbench**: an offline three-pane UI (library, pre-write workbench, amplifier and coach)
  served by a local HTTP server, with drag-and-drop reordering, draggable chips, a draggable
  output card, live coaching, a Before/After diff, copy to clipboard and draft autosave.
- **Local server hardening**: loopback bind by default, loopback `Host` check, JSON-only writes,
  a 2 MB body cap, Content-Security-Policy and `nosniff` headers.
- **Optional AI rewrite** through any OpenAI-compatible `/chat/completions` endpoint; off by
  default (Rust engine: `http://` only).
- **CLI** `prompt-amp`: analyze, amplify, coach, library, chips, serve, batch, bench, with
  `--json` and `--fail-under` for scripting.
- **Rust engine** (`rust/`, no external crates): `prompt-amp-rs` with the same commands, the
  same API, the same embedded web UI and the same library file format, plus `policy-table`.
- **SCRAWL programs** (`scrawl/`): intent_scorer, gap_classifier, coach_policy and
  format_selector for ROSETTA v1.4.0, with `check_scrawl.py` (compile, lossless round trip,
  every input combination checked against Python and Rust).
- **Tests**: 85 Python tests (including Python-vs-Rust parity on a 1,552-prompt corpus, the API
  contract run against both servers, and SCRAWL VM parity), 24 Rust tests, clippy clean.
- **Benchmarks**: a 52-case hand-labeled eval suite, `run_bench.py` and measured
  `results.json`.
- CI for Python 3.10 to 3.13, Rust (test, clippy, release build), SCRAWL and cross-engine parity.

### Fixed before release
- "class" no longer marks a prompt as a coding task (e.g. "for my history class"). Found on the
  first benchmark run: gap F1 went from 0.706 to 0.711, and action accuracy stayed at 35/52.
