# SCRAWL policy programs

The scoring and coaching *policy* of Prompt Amplifier is written in SCRAWL (ROSETTA v1.4.0) as
well as in Python (`prompt_amplifier/policy.py`) and Rust (`rust/src/policy.rs`). The text
analysis (tokenizing and the word lists) stays in Python and Rust; the decisions made from the
detected gaps run here.

| Program | Inputs | Yields | Input combinations checked |
|---------|--------|--------|---------------------------:|
| `intent_scorer.scrawl` | R1..R8 = gap present (0/1) | clarity score, action | 256 |
| `gap_classifier.scrawl` | R1..R8 = gap present (0/1) | present gap ids in priority order, top severity | 256 |
| `coach_policy.scrawl` | action, gap count (0-8), high-severity flag | question budget, show gap cards | 90 |
| `format_selector.scrawl` | requested format, action | format id, amplification mode | 35 |

SCRAWL has no immediate load or subtract, so inputs are set with compare-and-swap lines between
`# @inputs-begin` and `# @inputs-end`, and subtraction and threshold tests are countdown
`loop`s. Each file runs as shipped with a sample input documented in its header.

```bash
export ROSETTA=/path/to/rosetta          # 1.4.0: cargo install --git https://github.com/ZodiacDog/SCRAWL-v1.1 --tag v1.4.0 --bin rosetta
python3 scrawl/check_scrawl.py --rust rust/target/release/prompt-amp-rs
```

The checker runs `rosetta check` (no notes allowed), compiles each program to `frames/<name>.syn`,
decompiles and recompiles it (bytes must match), then runs all 637 input combinations on the VM
and compares the yields with Python and with `prompt-amp-rs policy-table`. On this release (1.1.0)
all 637 agree. Gap 8 (BROAD_REQUEST) was added in 1.1.0: weight 15, medium severity, last in
priority.

The analyzer's `--format scrawl` output is also a SCRAWL program (an intent frame that yields
`[score, action, gap count]`); `tests/test_analyzer.py` compiles and runs those on rosetta too.
