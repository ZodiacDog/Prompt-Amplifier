# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Prompt Amplifier: https://github.com/ZodiacDog/Prompt-Amplifier · contributor: Korg (AI assistant)
"""Deterministic policy core shared with the SCRAWL programs in scrawl/.

Every function here has an exact twin in rust/src/policy.rs and in a SCRAWL v1.4 program:

  score / action_for       scrawl/intent_scorer.scrawl
  classify                 scrawl/gap_classifier.scrawl
  coach                    scrawl/coach_policy.scrawl
  select_format            scrawl/format_selector.scrawl

tests/test_scrawl_parity.py runs every input combination of each program on the rosetta 1.4.0
VM and checks it against these functions and against the Rust binary.
"""

from __future__ import annotations

# Gap ids are in priority order (1 = most important). Weights and severities match lexicon.json.
# Id 8 (BROAD_REQUEST, added in 1.1) is medium severity but last in priority: it only fires on short
# prompts, where the other gaps' questions (audience, vague wording) usually narrow the ask anyway.
WEIGHTS = (35, 25, 15, 10, 10, 10, 10, 15)
SEVERITY = (3, 3, 2, 2, 1, 1, 1, 2)  # 3 = high, 2 = medium, 1 = low
GAP_COUNT = len(WEIGHTS)
PASS_THROUGH, LIGHT_POLISH, AMPLIFY = 1, 2, 3
ACTION_NAMES = {PASS_THROUGH: "pass_through", LIGHT_POLISH: "light_polish", AMPLIFY: "amplify"}
FORMAT_IDS = {"plain": 1, "markdown": 2, "xml": 3, "scrawl": 4}
FORMAT_NAMES = {v: k for k, v in FORMAT_IDS.items()}
SEVERITY_NAMES = {0: "none", 1: "low", 2: "medium", 3: "high"}
PASS_MIN, LIGHT_MIN = 90, 70


def score(flags: tuple[bool, ...] | list[bool]) -> int:
    """Clarity score: 100 minus the weight of every present gap, floored at 0."""
    total = 100
    for present, weight in zip(flags, WEIGHTS):
        if present:
            total = max(0, total - weight)
    return total


def action_for(clarity: int) -> int:
    """Action gate: >= 90 pass-through, >= 70 light polish, else amplify."""
    if clarity >= PASS_MIN:
        return PASS_THROUGH
    if clarity >= LIGHT_MIN:
        return LIGHT_POLISH
    return AMPLIFY


def classify(flags: tuple[bool, ...] | list[bool]) -> tuple[list[int], int]:
    """Present gap ids in priority order, and the highest severity (0 when there are none)."""
    ordered = [i + 1 for i, present in enumerate(flags) if present]
    top = max((SEVERITY[i - 1] for i in ordered), default=0)
    return ordered, top


def coach(action: int, gap_count: int, high_present: bool) -> tuple[int, int]:
    """Clarifying-question budget and whether gap cards are shown (zero-nag rule).

    pass-through: ask nothing, show nothing. light polish: one question (two when a
    high-severity gap is present). amplify: up to three. Never more than the gap count.
    """
    if action == AMPLIFY:
        cap = 3
    elif action == LIGHT_POLISH:
        cap = 2 if high_present else 1
    else:
        return 0, 0
    return min(gap_count, cap), 1


def select_format(format_id: int, action: int) -> tuple[int, int]:
    """Output format (unknown ids fall back to plain) and amplification mode.

    mode 0 = return the prompt unchanged, 1 = append the top gap fixes, 2 = all shown gap fixes.
    Structured formats (markdown, xml, scrawl) always restructure (mode 2).
    """
    fmt = format_id if format_id in (1, 2, 3, 4) else 1
    if fmt != 1:
        return fmt, 2
    return fmt, {PASS_THROUGH: 0, LIGHT_POLISH: 1}.get(action, 2)
