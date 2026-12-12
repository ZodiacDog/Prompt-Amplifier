# Changelog

All notable changes to Prompt Amplifier are recorded here. Versions follow semantic versioning.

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
