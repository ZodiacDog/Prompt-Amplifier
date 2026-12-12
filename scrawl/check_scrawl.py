# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Prompt Amplifier: https://github.com/ZodiacDog/Prompt-Amplifier · contributor: Korg (AI assistant)
"""Compile, round-trip and exhaustively run the SCRAWL policy programs.

  python3 scrawl/check_scrawl.py [--rust path/to/prompt-amp-rs] [--json]

1. Every .scrawl file here: `rosetta check` (no notes or warnings), `rosetta compile` to
   frames/<name>.syn, `rosetta decompile` and recompile - the bytes must be identical.
2. Every input combination of every program is rendered into its '# @inputs-begin' block, run
   on the rosetta 1.4.0 VM, and the yields are compared with prompt_amplifier/policy.py and,
   with --rust, with the Rust engine's policy tables (`prompt-amp-rs policy-table`).
rosetta is found via $ROSETTA or PATH. Exits 1 on any mismatch.
"""

from __future__ import annotations

import argparse
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from prompt_amplifier import policy  # noqa: E402


def _flags_expected_scorer(inputs: tuple[int, ...]) -> list[int]:
    s = policy.score([bool(x) for x in inputs])
    return [s, policy.action_for(s)]


def _flags_expected_classifier(inputs: tuple[int, ...]) -> list[int]:
    ordered, sev = policy.classify([bool(x) for x in inputs])
    return ordered + [sev]


PROGRAMS = {
    "intent_scorer.scrawl": {
        "registers": [f"R{i}" for i in range(1, policy.GAP_COUNT + 1)],
        "domain": list(itertools.product((0, 1), repeat=policy.GAP_COUNT)),
        "expected": _flags_expected_scorer,
        "sample": [75, 2],
    },
    "gap_classifier.scrawl": {
        "registers": [f"R{i}" for i in range(1, policy.GAP_COUNT + 1)],
        "domain": list(itertools.product((0, 1), repeat=policy.GAP_COUNT)),
        "expected": _flags_expected_classifier,
        "sample": [2, 4, 7, 3],
    },
    "coach_policy.scrawl": {
        "registers": ["R1", "R2", "R3"],
        "domain": list(itertools.product(range(0, 5), range(0, policy.GAP_COUNT + 1), (0, 1))),
        "expected": lambda i: list(policy.coach(i[0], i[1], bool(i[2]))),
        "sample": [2, 1],
    },
    "format_selector.scrawl": {
        "registers": ["R1", "R2"],
        "domain": list(itertools.product(range(0, 7), range(0, 5))),
        "expected": lambda i: list(policy.select_format(i[0], i[1])),
        "sample": [1, 1],
    },
}


def find_rosetta() -> str | None:
    env = os.environ.get("ROSETTA")
    if env and os.path.isfile(env):
        return env
    return shutil.which("rosetta")


def run(rosetta: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([rosetta, *args], capture_output=True, text=True, timeout=60, check=False)


def yielded(output: str) -> list[int]:
    match = re.search(r"yielded: \[(.*?)\]", output)
    return [int(x) for x in match.group(1).split(",") if x.strip()] if match else []


def render_inputs(source: str, registers: list[str], values: tuple[int, ...]) -> str:
    """Replace the '# @inputs-begin' .. '# @inputs-end' block with one CAS line per non-zero input."""
    lines = source.split("\n")
    start, end = lines.index("# @inputs-begin"), lines.index("# @inputs-end")
    sets = [f"R9 = state.compare_and_swap({reg}, expected=0, new={val})"
            for reg, val in zip(registers, values) if val]
    return "\n".join(lines[: start + 1] + sets + lines[end:])


def run_source(rosetta: str, source: str) -> tuple[int, list[int], str]:
    with tempfile.NamedTemporaryFile("w", suffix=".scrawl", delete=False, encoding="utf-8") as tmp:
        tmp.write(source)
    try:
        result = run(rosetta, "run", tmp.name)
    finally:
        os.unlink(tmp.name)
    return result.returncode, yielded(result.stdout), result.stderr


def check_program(rosetta: str, name: str) -> dict:
    """check, compile to frames/, decompile + recompile, run the shipped copy."""
    path = os.path.join(HERE, name)
    frames = os.path.join(HERE, "frames")
    os.makedirs(frames, exist_ok=True)
    frame_path = os.path.join(frames, name.replace(".scrawl", ".syn"))
    check = run(rosetta, "check", path)
    comp = run(rosetta, "compile", path, "-o", frame_path)
    original = run(rosetta, "compile", path).stdout.split()
    decompiled = run(rosetta, "decompile", frame_path).stdout
    with tempfile.NamedTemporaryFile("w", suffix=".scrawl", delete=False) as tmp:
        tmp.write(decompiled)
    again = run(rosetta, "compile", tmp.name).stdout.split()
    os.unlink(tmp.name)
    with open(frame_path, "rb") as handle:
        frame = handle.read()
    round_trip = bool(original) and again == original and bytes.fromhex("".join(original)) == frame
    sample = run(rosetta, "run", path)
    ok = (check.returncode == 0 and comp.returncode == 0 and not check.stderr.strip() and round_trip
          and sample.returncode == 0 and yielded(sample.stdout) == PROGRAMS[name]["sample"])
    return {"program": name, "ok": ok, "check": check.stdout.strip(), "notes": check.stderr.strip(),
            "frame_bytes": len(frame), "round_trip": round_trip, "sample_yields": yielded(sample.stdout)}


def rust_tables(binary: str) -> dict:
    out = subprocess.run([binary, "policy-table"], capture_output=True, text=True, timeout=60, check=True)
    tables = json.loads(out.stdout)
    return {prog: {tuple(row["inputs"]): row["yields"] for row in rows} for prog, rows in tables.items()}


def check_tables(rosetta: str, rust: dict | None) -> dict:
    """Run every input combination; compare SCRAWL VM vs Python (and Rust)."""
    report = {}
    for name, spec in PROGRAMS.items():
        with open(os.path.join(HERE, name), encoding="utf-8") as handle:
            source = handle.read()
        cases = agree_py = agree_rust = 0
        failures = []
        rust_rows = rust.get(name.replace(".scrawl", "")) if rust is not None else None
        for values in spec["domain"]:
            code, got, err = run_source(rosetta, render_inputs(source, spec["registers"], values))
            want = spec["expected"](values)
            cases += 1
            py_ok = code == 0 and got == want
            agree_py += py_ok
            rust_ok = True
            if rust_rows is not None:
                rust_ok = rust_rows.get(tuple(values)) == got and code == 0
                agree_rust += rust_ok
            if not (py_ok and rust_ok):
                failures.append({"inputs": list(values), "scrawl": got, "python": want,
                                 "rust": rust_rows.get(tuple(values)) if rust_rows else None, "stderr": err})
        report[name] = {"cases": cases, "python_agree": agree_py,
                        "rust_agree": agree_rust if rust_rows is not None else None, "failures": failures[:5]}
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--rust", help="path to the prompt-amp-rs binary for three-way parity")
    parser.add_argument("--json", action="store_true", help="print the full report as JSON")
    args = parser.parse_args(argv)
    rosetta = find_rosetta()
    if not rosetta:
        print("rosetta 1.4 not found; install with: cargo install --git "
              "https://github.com/ZodiacDog/SCRAWL-v1.1 --tag v1.4.0 --bin rosetta", file=sys.stderr)
        return 2
    version = run(rosetta, "--version").stdout.strip()
    programs = [check_program(rosetta, name) for name in PROGRAMS]
    tables = check_tables(rosetta, rust_tables(args.rust) if args.rust else None)
    failures = sum(not p["ok"] for p in programs) + sum(len(t["failures"]) > 0 for t in tables.values())
    report = {"rosetta": version, "programs": programs, "tables": tables, "ok": failures == 0}
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(version)
        print("\n[1] check, compile, decompile/recompile round-trip, shipped sample")
        for p in programs:
            print(f"  {'PASS' if p['ok'] else 'FAIL'} {p['program']}: {p['check']}; "
                  f"round-trip {'identical' if p['round_trip'] else 'DIFFERENT'}; sample yields {p['sample_yields']}")
        print("\n[2] exhaustive VM tables (SCRAWL VM vs Python" + (" vs Rust)" if args.rust else ")"))
        total = 0
        for name, t in tables.items():
            total += t["cases"]
            rust_part = f", Rust {t['rust_agree']}/{t['cases']}" if t["rust_agree"] is not None else ""
            print(f"  {'PASS' if not t['failures'] else 'FAIL'} {name}: Python {t['python_agree']}/{t['cases']}{rust_part}")
            for f in t["failures"]:
                print(f"      {f}")
        print(f"\n{total} VM runs; {'ALL PASS' if failures == 0 else f'{failures} FAILURE(S)'}")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
