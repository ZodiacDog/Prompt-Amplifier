#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Prompt Amplifier: https://github.com/ZodiacDog/Prompt-Amplifier · contributor: Korg (AI assistant)
"""Five-minute command-line tour of Prompt Amplifier. Nothing to install: run it from a clone.

    python3 demo/run_demo.py            # the whole tour, no pauses
    python3 demo/run_demo.py --pause    # wait for Enter between steps
    python3 demo/run_demo.py --serve    # ...then start the local web workbench

Every step runs the real CLI (python3 -m prompt_amplifier, the same thing as "prompt-amp" once
installed) and prints the exact command, so you can copy any line and try your own prompt. The
Python vs Rust step uses rust/target/release/prompt-amp-rs (or $PROMPT_AMP_RS) when it is built,
and says how to build it when it is not. Speed numbers are measured live on your machine.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = [sys.executable, "-m", "prompt_amplifier"]
PAUSE = "--pause" in sys.argv[1:]
COLOR = sys.stdout.isatty() and not os.environ.get("NO_COLOR")


def style(text: str, code: str) -> str:
    return f"\033[{code}m{text}\033[0m" if COLOR else text


def step(n: int, title: str, why: str) -> None:
    if PAUSE and n > 1:
        input(style("\n  [Enter] next step ", "2"))
    print("\n" + style(f"━━ {n}. {title} ", "1;36") + style("━" * max(0, 70 - len(title)), "36"))
    print(style(why, "2"))


def run(args: list[str], binary: str | None = None, stdin: str | None = None, echo: bool = True) -> str:
    """Run the Python CLI (or the Rust binary), print the command and, for interactive steps, its output."""
    shown = os.path.relpath(binary, ROOT) if binary else "prompt-amp"
    print(style("$ " + shown + " " + " ".join(shlex.quote(a) for a in args), "1;33"))
    cmd = ([binary] if binary else PY) + args
    out = subprocess.run(cmd, cwd=ROOT, input=stdin, capture_output=True, text=True, timeout=300)
    if echo:
        print((out.stdout or out.stderr).rstrip())
    if out.returncode not in (0, 1):
        raise SystemExit(f"command failed ({out.returncode}): {out.stderr.strip()}")
    return out.stdout


def rust_binary() -> str | None:
    for c in (os.environ.get("PROMPT_AMP_RS"), os.path.join(ROOT, "rust", "target", "release", "prompt-amp-rs")):
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return None


def main() -> int:
    print(style("Prompt Amplifier · CLI demo", "1") + "  (offline and deterministic; nothing is sent to any AI service)")

    step(1, "A clear prompt passes straight through",
         "It already says what it wants, so the coach stays quiet: no questions, no rewrite.")
    run(["analyze", "What is the capital of France?"])

    step(2, "An underspecified prompt gets amplified, with clarifying questions",
         "Vague wording, no format, no limits: the score drops below 70 and the coach asks up to 3 questions.")
    run(["analyze", "Write something good about our product launch"])
    print(style("\nAnswer the questions and the answers go straight into the prompt:", "2"))
    run(["amplify", "Write something good about our product launch",
         "--answer", "VAGUE_VERBS_OR_QUANTIFIERS=a launch announcement customers want to share",
         "--answer", "MISSING_OUTPUT_FORMAT=3 short paragraphs, about 200 words",
         "--answer", "MISSING_CONSTRAINTS=no hype words, mention the free trial"])
    print(style("\nA broad ask is flagged, and a topic-only ask is asked to name a result:", "2"))
    run(["analyze", "Give me a workout plan"])
    run(["analyze", "Help me with marketing"])

    step(3, "A contradictory prompt is caught",
         "\"Short\" and \"at least 5000 words\" can't both win; a model would silently pick one.")
    run(["analyze", "Write a short story, at least 5000 words, about a lighthouse keeper."])

    step(4, "Four output formats from the same prompt",
         "Plain text for chat boxes, Markdown and XML for structured prompts, SCRAWL for the SCRAWL VM.")
    prompt = "Explain recursion to new programmers with one example"
    for fmt in ("plain", "markdown", "xml", "scrawl"):
        print(style(f"\n· {fmt}", "1"))
        run(["amplify", "--format", fmt, prompt])

    step(5, "Python and Rust: same answers, different speed",
         "Both engines read the same lexicon.json. They analyze both benchmark suites in all 4 formats, the outputs\n"
         "are compared, then each engine times itself on this machine.")
    cases = []
    for suite in ("eval_suite.json", "heldout_suite.json"):
        with open(os.path.join(ROOT, "benchmarks", suite), encoding="utf-8") as handle:
            cases += [c["prompt"] for c in json.load(handle)["cases"]]
    requests = "\n".join(json.dumps({"prompt": p, "format": f}) for p in cases for f in ("plain", "markdown", "xml", "scrawl"))
    py_out = run(["batch"], stdin=requests, echo=False).splitlines()
    print(f"  Python analyzed {len(py_out)} requests ({len(cases)} prompts × 4 formats)")
    py_bench = json.loads(run(["bench", "--json", "--iterations", "100"], echo=False))
    print(f"  Python: {py_bench['us_per_analysis']} µs per analysis ({py_bench['analyses_per_sec']:,.0f} per second)")
    rust = rust_binary()
    if rust:
        rs_out = run(["batch"], binary=rust, stdin=requests, echo=False).splitlines()
        same = sum(1 for a, b in zip(py_out, rs_out) if json.loads(a) == json.loads(b))
        print(f"  Rust analyzed {len(rs_out)} requests; identical to Python: {same}/{len(py_out)}")
        rs_bench = json.loads(run(["bench", "--json", "--iterations", "100"], binary=rust, echo=False))
        print(f"  Rust:   {rs_bench['us_per_analysis']} µs per analysis ({rs_bench['analyses_per_sec']:,.0f} per second)")
        print(f"  On this machine Rust is {py_bench['us_per_analysis'] / rs_bench['us_per_analysis']:.1f}× faster; "
              "both take well under a millisecond per prompt.")
        if same != len(py_out) or len(rs_out) != len(py_out):
            print(style("  PARITY MISMATCH: please open an issue with this output.", "1;31"))
            return 1
    else:
        print(style("  The Rust engine is not built, so this half is skipped. Build it with\n"
                    "    cargo build --release --manifest-path rust/Cargo.toml\n  and run the demo again.", "33"))

    step(6, "The live workbench",
         "The same engine with a 3-pane UI: saved prompt library, draft editor with drag-in building blocks,\n"
         "and the coach with Copy and Drag out. It listens on 127.0.0.1 only.")
    print(style("$ prompt-amp serve --open", "1;33") + "                   # Python server, http://127.0.0.1:8765")
    print(style("$ rust/target/release/prompt-amp-rs serve", "1;33") + "   # or the Rust server: same UI, same API")
    print("Nothing to install at all: https://zodiacdog.github.io/Prompt-Amplifier/ runs the same workbench in your browser.")
    if "--serve" in sys.argv[1:]:
        print(style("\nStarting the Python workbench (Ctrl+C to stop)...", "1"))
        try:
            subprocess.run(PY + ["serve", "--open"], cwd=ROOT)
        except KeyboardInterrupt:
            pass
    print("\n" + style("Done.", "1") + ' Try your own: python3 -m prompt_amplifier analyze "your prompt here"')
    return 0


if __name__ == "__main__":
    sys.exit(main())
