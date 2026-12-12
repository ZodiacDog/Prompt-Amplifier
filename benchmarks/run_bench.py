# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Prompt Amplifier: https://github.com/ZodiacDog/Prompt-Amplifier · contributor: Korg (AI assistant)
"""Measure Prompt Amplifier on its two labeled suites and write benchmarks/results.json.

  benchmarks/eval_suite.json     52 cases, the regression baseline the rules were developed against
  benchmarks/heldout_suite.json  20 cases written before the 1.1 changes and never tuned against
                                 (its SHA-256 is recorded so any later edit is visible)

  python3 benchmarks/run_bench.py [--rust rust/target/release/prompt-amp-rs] [--iterations 200]

Reports, with nothing estimated:
  * action accuracy (pass_through / light_polish / amplify) overall and per category
  * pass-vs-intervene accuracy (the zero-nag decision), false-nag and missed-gap counts
  * gap-code precision / recall / F1 and exact gap-set matches (shown + zero-nag-suppressed gaps)
  * plain-mode growth: words added to prompts that were changed
  * Python vs Rust: identical outputs on every case x every format, and analyses per second
    from each engine's own `bench` command (same suite, same iteration count, same machine)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from prompt_amplifier import analyzer  # noqa: E402
from prompt_amplifier.cli import main as cli_main  # noqa: E402,F401

SUITE = os.path.join(HERE, "eval_suite.json")
HELDOUT = os.path.join(HERE, "heldout_suite.json")


def evaluate(cases: list[dict]) -> dict:
    per_cat: dict[str, dict[str, int]] = {}
    tp = fp = fn = exact = action_ok = binary_ok = false_nag = missed = 0
    added_words: list[int] = []
    misses = []
    for case in cases:
        a = analyzer.analyze(case["prompt"])
        detected = {g["code"] for g in a["gaps"]} | set(a["suppressed_gaps"])
        expected = set(case["expect_gaps"])
        tp += len(detected & expected)
        fp += len(detected - expected)
        fn += len(expected - detected)
        exact += detected == expected
        ok = a["action"] == case["expect_action"]
        action_ok += ok
        want_pass = case["expect_action"] == "pass_through"
        got_pass = a["action"] == "pass_through"
        binary_ok += want_pass == got_pass
        false_nag += want_pass and not got_pass
        missed += (not want_pass) and got_pass
        cat = per_cat.setdefault(case["category"], {"cases": 0, "action_correct": 0, "pass_vs_intervene_correct": 0})
        cat["cases"] += 1
        cat["action_correct"] += ok
        cat["pass_vs_intervene_correct"] += want_pass == got_pass
        if a["changed"]:
            added_words.append(analyzer.count_words(a["amplified"]) - analyzer.count_words(a["prompt"]))
        if not ok or detected != expected:
            misses.append({"id": case["id"], "expected_action": case["expect_action"], "got_action": a["action"],
                           "score": a["clarity_score"], "missing": sorted(expected - detected),
                           "extra": sorted(detected - expected)})
    n = len(cases)
    precision = tp / (tp + fp) if tp + fp else 1.0
    recall = tp / (tp + fn) if tp + fn else 1.0
    return {
        "cases": n,
        "action_accuracy": round(action_ok / n, 4), "action_correct": action_ok,
        "pass_vs_intervene_accuracy": round(binary_ok / n, 4), "pass_vs_intervene_correct": binary_ok,
        "false_nags_on_clear_prompts": false_nag, "missed_interventions": missed,
        "gap_precision": round(precision, 4), "gap_recall": round(recall, 4),
        "gap_f1": round(2 * precision * recall / (precision + recall), 4) if precision + recall else 0.0,
        "gap_true_positives": tp, "gap_false_positives": fp, "gap_false_negatives": fn,
        "exact_gap_set_matches": exact,
        "per_category": per_cat,
        "plain_mode_changed_prompts": len(added_words),
        "plain_mode_mean_words_added": round(sum(added_words) / len(added_words), 1) if added_words else 0.0,
        "plain_mode_max_words_added": max(added_words) if added_words else 0,
        "disagreements": misses,
    }


def sha256(path: str) -> str:
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def print_accuracy(title: str, acc: dict) -> None:
    print(f"{title}: action accuracy {acc['action_correct']}/{acc['cases']} ({acc['action_accuracy']:.1%}), "
          f"pass-vs-intervene {acc['pass_vs_intervene_correct']}/{acc['cases']} ({acc['pass_vs_intervene_accuracy']:.1%})")
    print(f"  false nags on clear prompts {acc['false_nags_on_clear_prompts']}, missed interventions {acc['missed_interventions']}")
    print(f"  gap precision {acc['gap_precision']:.3f} recall {acc['gap_recall']:.3f} F1 {acc['gap_f1']:.3f}; "
          f"exact gap sets {acc['exact_gap_set_matches']}/{acc['cases']}")
    for cat, v in acc["per_category"].items():
        print(f"  {cat:<15} action {v['action_correct']}/{v['cases']}  pass-vs-intervene {v['pass_vs_intervene_correct']}/{v['cases']}")
    print(f"  plain mode: {acc['plain_mode_changed_prompts']} prompts changed, mean +{acc['plain_mode_mean_words_added']} words "
          f"(max +{acc['plain_mode_max_words_added']})")


def parity(rust: str, cases: list[dict]) -> dict:
    items = [{"prompt": c["prompt"], "format": f} for c in cases for f in analyzer.FORMATS]
    out = subprocess.run([rust, "batch"], input="\n".join(json.dumps(i) for i in items), capture_output=True,
                         text=True, check=True).stdout.split("\n")[:-1]
    same = sum(json.loads(line) == analyzer.analyze(i["prompt"], i["format"]) for i, line in zip(items, out))
    return {"compared": len(items), "identical": same if len(out) == len(items) else 0}


def throughput(rust: str | None, iterations: int) -> dict:
    py = subprocess.run([sys.executable, "-m", "prompt_amplifier", "bench", "--suite", SUITE, "--iterations",
                         str(iterations)], capture_output=True, text=True, check=True, cwd=ROOT)
    result = {"python": json.loads(py.stdout)}
    if rust:
        rs = subprocess.run([rust, "bench", "--suite", SUITE, "--iterations", str(iterations)], capture_output=True,
                            text=True, check=True)
        result["rust"] = json.loads(rs.stdout)
        result["rust_speedup"] = round(result["rust"]["analyses_per_sec"] / result["python"]["analyses_per_sec"], 1)
    return result


def cpu_model() -> str:
    try:
        with open("/proc/cpuinfo", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("model name"):
                    return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or "unknown"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--rust", help="prompt-amp-rs binary (release build) for parity and speed")
    parser.add_argument("--iterations", type=int, default=200)
    parser.add_argument("--out", default=os.path.join(HERE, "results.json"))
    args = parser.parse_args()
    with open(SUITE, encoding="utf-8") as handle:
        suite = json.load(handle)
    with open(HELDOUT, encoding="utf-8") as handle:
        heldout = json.load(handle)
    report = {
        "measured_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "engine_version": analyzer.VERSION,
        "environment": {"python": platform.python_version(), "platform": platform.platform(), "cpu": cpu_model(),
                        "cpu_count": os.cpu_count()},
        "suite": {"file": "benchmarks/eval_suite.json", "labeling": suite["labeling"]},
        "accuracy": evaluate(suite["cases"]),
        "heldout_suite": {"file": "benchmarks/heldout_suite.json", "sha256": sha256(HELDOUT),
                          "frozen": heldout["frozen"], "labeling": heldout["labeling"]},
        "heldout_accuracy": evaluate(heldout["cases"]),
    }
    if args.rust:
        report["environment"]["rustc"] = subprocess.run(["rustc", "--version"], capture_output=True, text=True).stdout.strip()
        report["python_rust_parity"] = parity(args.rust, suite["cases"] + heldout["cases"])
    report["throughput"] = throughput(args.rust, args.iterations)
    with open(args.out, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
        handle.write("\n")
    print_accuracy("regression baseline (52 cases)", report["accuracy"])
    print_accuracy(f"held-out edge cases ({report['heldout_accuracy']['cases']} cases, sha256 "
                   f"{report['heldout_suite']['sha256'][:12]})", report["heldout_accuracy"])
    if "python_rust_parity" in report:
        p = report["python_rust_parity"]
        print(f"Python vs Rust: {p['identical']}/{p['compared']} identical outputs")
    t = report["throughput"]
    print(f"Python {t['python']['analyses_per_sec']:,.0f} analyses/s ({t['python']['us_per_analysis']} us each)")
    if "rust" in t:
        print(f"Rust   {t['rust']['analyses_per_sec']:,.0f} analyses/s ({t['rust']['us_per_analysis']} us each), "
              f"{t['rust_speedup']}x Python")
    print(f"wrote {os.path.relpath(args.out, ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
