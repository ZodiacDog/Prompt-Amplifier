# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Prompt Amplifier: https://github.com/ZodiacDog/Prompt-Amplifier · contributor: Korg (AI assistant)
"""Deterministic, offline intent analyzer and fluency coach.

The rules are plain word lists in data/lexicon.json, shared byte-for-byte with the Rust engine
(rust/src/analyzer.rs embeds the same file). Text is tokenized as maximal runs of ASCII letters
and digits after ASCII lower-casing, so both engines see exactly the same tokens.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any

from . import policy

VERSION = "1.1.1"
_DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
FORMATS = ("plain", "markdown", "xml", "scrawl")
_WS = " \t\n\r\x0b\x0c"


def _load(name: str) -> Any:
    with open(os.path.join(_DATA, name), encoding="utf-8") as handle:
        return json.load(handle)


LEX = _load("lexicon.json")
GAPS = {g["code"]: g for g in LEX["gaps"]}
GAP_BY_ID = {g["id"]: g for g in LEX["gaps"]}
_SETS = {key: frozenset(LEX[key]) for key in (
    "question_starters", "action_verbs", "stopwords", "generic_nouns", "format_markers",
    "code_format_markers", "constraint_tokens", "audience_tokens", "verification_tokens",
    "vague_tokens", "measure_tokens", "weak_verbs", "deictic_tokens")}
_CONTENT_EXCLUDE = _SETS["stopwords"] | _SETS["action_verbs"] | _SETS["generic_nouns"] | _SETS["vague_tokens"]
_CATEGORIES = [(c["name"], frozenset(c["tokens"])) for c in LEX["categories"]]
_STRONG_VERBS = _SETS["action_verbs"] - _SETS["weak_verbs"]
GAP_COUNT = len(LEX["gaps"])


def tokenize(text: str) -> list[str]:
    """Maximal runs of ASCII letters/digits, lower-cased; every other character separates."""
    tokens: list[str] = []
    current: list[str] = []
    for ch in text:
        code = ord(ch)
        if 65 <= code <= 90:
            current.append(chr(code + 32))
        elif 97 <= code <= 122 or 48 <= code <= 57:
            current.append(ch)
        elif current:
            tokens.append("".join(current))
            current = []
    if current:
        tokens.append("".join(current))
    return tokens


def ascii_trim(text: str) -> str:
    """Strip ASCII whitespace only (identical in Python and Rust)."""
    return text.strip(_WS)


def normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def count_words(text: str) -> int:
    """Runs of characters that are not ASCII whitespace."""
    count, inside = 0, False
    for ch in text:
        if ch in _WS:
            inside = False
        elif not inside:
            inside, count = True, count + 1
    return count


def _display(phrase: str) -> str:
    return phrase.replace("n t ", "n't ")


# A number not glued to a preceding ASCII letter/digit, with optional thousands commas, then optional
# spaces/hyphens and an ASCII word. rust/src/analyzer.rs implements the same scan by hand.
_DIGIT_RE = re.compile(r"[0-9]")
_NUMBER_RE = re.compile(r"(?<![A-Za-z0-9])([0-9](?:[0-9]|,(?=[0-9]))*)[ \-]*([A-Za-z]*)")


def numbers_with_units(text: str) -> list[tuple[str, int, str]]:
    """Every number written in the text (digits, optional thousands commas) with the ASCII word
    right after it, lower-cased: "at least 3,000 words" -> ("3,000", 3000, "words"), "10-page" ->
    ("10", 10, "page"). Numbers glued to a preceding letter or digit ("R2", "x86") are skipped."""
    out: list[tuple[str, int, str]] = []
    for m in _NUMBER_RE.finditer(text):
        raw = m.group(1)
        digits = raw.replace(",", "")
        out.append((raw, int(digits) if len(digits) <= 9 else 1_000_000_000, m.group(2).lower()))
    return out


def _negated(tokens: list[str], spec: dict[str, Any]) -> str | None:
    """A target word (e.g. "code") with a negator up to "window" tokens before it ("without writing
    any code", "don't use code"), unless the target is followed by a word that turns it into a
    modifier ("no code comments" is about comments, not about code)."""
    negators, targets, blockers, window = spec["negators"], spec["targets"], spec["not_followed_by"], spec["window"]
    for j, tok in enumerate(tokens):
        if tok not in targets or (j + 1 < len(tokens) and tokens[j + 1] in blockers):
            continue
        for i in range(max(0, j - window), j):
            if tokens[i] in negators:
                start = i - 1 if tokens[i] == "t" and i > 0 else i
                return _display(" ".join(tokens[start: j + 1]))
    return None


def _compile_side(rule: dict[str, Any], side: str) -> dict[str, Any]:
    spec = rule.get(f"{side}_negated")
    return {
        "tokens": rule.get(f"{side}_tokens", []),
        "phrases": [(f" {p} ", _display(p)) for p in rule.get(f"{side}_phrases", [])],
        "negated": None if spec is None else {
            "negators": frozenset(spec["negators"]), "targets": frozenset(spec["targets"]),
            "not_followed_by": frozenset(spec["not_followed_by"]), "window": spec["window"]},
        "lengths": [(unit, minimum) for unit, minimum in rule.get(f"{side}_lengths", [])],
    }


_CONFLICTS = [(_compile_side(r, "a"), _compile_side(r, "b")) for r in LEX["conflicts"]]


def _first_match(f: "Features", side: dict[str, Any]) -> str | None:
    """The first thing in the prompt that matches one side of a conflict rule, for display."""
    for word in side["tokens"]:
        if word in f.set:
            return word
    for padded, shown in side["phrases"]:
        if padded in f.joined:
            return shown
    if side["negated"]:
        hit = _negated(f.tokens, side["negated"])
        if hit:
            return hit
    for raw, value, unit in f.numbers if side["lengths"] else []:
        for want, minimum in side["lengths"]:
            if unit == want and value >= minimum:
                return f"{raw} {unit}"
    return None


class Features:
    """Everything the gap rules look at, computed once per prompt."""

    def __init__(self, text: str) -> None:
        self.tokens = tokenize(text)
        self.numbers = numbers_with_units(text)
        # Every ASCII digit belongs to some token, so "a token contains a digit" == "the text has one".
        self._has_digit = _DIGIT_RE.search(text) is not None
        self.set = set(self.tokens)
        self.joined = " " + " ".join(self.tokens) + " "
        toks = self.tokens
        polite = any(toks[: len(p)] == p for p in LEX["polite_openers"])
        ends_q = ascii_trim(text).endswith("?")
        self.is_question = bool(toks) and not polite and (ends_q or toks[0] in _SETS["question_starters"])
        self.has_action = bool(self.set & _SETS["action_verbs"])
        self.content = sum(1 for t in toks if t not in _CONTENT_EXCLUDE)
        self.task = "question" if self.is_question else "general"
        if not self.is_question:
            for name, words in _CATEGORIES:
                if self.set & words:
                    self.task = name
                    break

    def has_phrase(self, phrases: list[str]) -> bool:
        return any(f" {p} " in self.joined for p in phrases)

    def has_digit_token(self) -> bool:
        """Any token containing a digit ("5", "72f", "200ms"); computed once per prompt."""
        return self._has_digit


def _detect(text: str) -> tuple[Features, dict[str, dict[str, str]]]:
    """Return the features and {gap_code: substitutions} for every gap present."""
    f = Features(text)
    found: dict[str, dict[str, str]] = {}
    n = len(f.tokens)
    task = f.task
    # A topic-only ask ("Tell me about AI", "Help me with my presentation") names a subject but no
    # result: only weak verbs, and nothing else (format, number) that says what to produce.
    topic_only = f.has_phrase(LEX["topic_only_phrases"]) and not (f.set & _STRONG_VERBS)         and not (f.set & _SETS["format_markers"]) and not f.has_digit_token()
    if n == 0 or not (f.is_question or f.has_action) or f.content == 0 or topic_only:
        found["MISSING_GOAL"] = {}
    pairs = []
    for side_a, side_b in _CONFLICTS:
        a = _first_match(f, side_a)
        b = _first_match(f, side_b)
        if a and b:
            pairs.append((a, b))
    if pairs:
        found["CONFLICTING_INSTRUCTIONS"] = {
            "pairs": "; ".join(f'pick "{a}" or "{b}"' for a, b in pairs),
            "both": "; ".join(f'"{a}" and "{b}"' for a, b in pairs),
        }
    # "good" in a greeting ("good morning") is part of the text, not vague wording, when the
    # prompt translates, converts, or proofreads that text (task "transform").
    # A transform instruction stays a transform here even if the supplied text ends in "?".
    greeting_transform = task == "transform"
    if task == "question" and f.tokens[0] in LEX["transform_commands"]:
        greeting_transform = next(
            (name for name, words in _CATEGORIES if f.set & words), "general"
        ) == "transform"
    vague = None
    for i, t in enumerate(f.tokens):
        if t in _SETS["vague_tokens"] and not (
                t == "good" and greeting_transform and i + 1 < len(f.tokens)
                and f.tokens[i + 1] in LEX["greeting_followers"]):
            vague = t
            break
    if vague and not f.has_digit_token() and not (f.set & _SETS["measure_tokens"]):
        found["VAGUE_VERBS_OR_QUANTIFIERS"] = {"word": vague}
    if task != "question":
        if task in ("code", "analysis") and not (f.set & _SETS["verification_tokens"]) \
                and not f.has_phrase(LEX["verification_phrases"]):
            found["MISSING_VERIFICATION"] = {}
        # Format and limits shape a result; with no result named yet they are noise.
        # Transformations (translate, convert, proofread) take their shape and length from the input.
        if n >= LEX["complex_min_tokens"] and "MISSING_GOAL" not in found and task != "transform":
            fmt_words = _SETS["format_markers"] | (_SETS["code_format_markers"] if task == "code" else frozenset())
            if not (f.set & fmt_words):
                found["MISSING_OUTPUT_FORMAT"] = {}
            if not (f.set & _SETS["constraint_tokens"]) and not f.has_digit_token() \
                    and not f.has_phrase(LEX["constraint_phrases"]):
                found["MISSING_CONSTRAINTS"] = {}
        if task in ("writing", "explain", "planning") and not (f.set & _SETS["audience_tokens"]) \
                and not f.has_phrase(LEX["audience_phrases"]):
            found["MISSING_AUDIENCE_OR_CONTEXT"] = {}
        # A short open-ended request with nothing that narrows it ("Explain quantum computing",
        # "Give me a workout plan"): no number, format, limit, audience or reference to given text.
        # Unbounded asks such as "Tell me everything about history" are broad whatever the task.
        unbounded = f.has_phrase(LEX["unbounded_ask_phrases"])
        if (task in LEX["broad_tasks"] or unbounded) and "MISSING_GOAL" not in found and n < LEX["complex_min_tokens"]                 and not f.has_digit_token() and not (f.set & _SETS["format_markers"])                 and not (f.set & _SETS["constraint_tokens"]) and not f.has_phrase(LEX["constraint_phrases"])                 and not (f.set & _SETS["audience_tokens"]) and not f.has_phrase(LEX["audience_phrases"])                 and not (f.set & _SETS["deictic_tokens"]):
            topic = " ".join(t for t in f.tokens if t not in _CONTENT_EXCLUDE)
            if topic:
                found["BROAD_REQUEST"] = {"topic": topic}
    return f, found


def _fill(template: str, subs: dict[str, str]) -> str:
    for key, value in subs.items():
        template = template.replace("{" + key + "}", value)
    return template


def line_diff(before: str, after: str) -> list[dict[str, str]]:
    """Line-level LCS diff: ops ' ' (same), '-' (removed), '+' (added)."""
    a, b = before.split("\n"), after.split("\n")
    n, m = len(a), len(b)
    lcs = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            lcs[i][j] = lcs[i + 1][j + 1] + 1 if a[i] == b[j] else max(lcs[i + 1][j], lcs[i][j + 1])
    out: list[dict[str, str]] = []
    i = j = 0
    while i < n and j < m:
        if a[i] == b[j]:
            out.append({"op": " ", "text": a[i]})
            i, j = i + 1, j + 1
        elif lcs[i + 1][j] >= lcs[i][j + 1]:
            out.append({"op": "-", "text": a[i]})
            i += 1
        else:
            out.append({"op": "+", "text": b[j]})
            j += 1
    out.extend({"op": "-", "text": x} for x in a[i:])
    out.extend({"op": "+", "text": x} for x in b[j:])
    return out


def _xml_escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def render(base: str, sections: list[tuple[dict[str, Any], str]], fmt: str, meta: dict[str, int]) -> str:
    """Render the prompt plus (gap, value) sections in one of the four output formats."""
    if fmt == "markdown":
        parts = ["## Goal\n" + base] + [f"## {g['markdown_heading']}\n{v}" for g, v in sections]
        return "\n\n".join(parts)
    if fmt == "xml":
        lines = ["<prompt>", f"  <goal>{_xml_escape(base)}</goal>"]
        lines += [f"  <{g['xml_tag']}>{_xml_escape(v)}</{g['xml_tag']}>" for g, v in sections]
        return "\n".join(lines + ["</prompt>"])
    if fmt == "scrawl":
        lines = [f"# @intent prompt-amplifier/{VERSION}"]
        for label, value in [("goal", base)] + [(g["xml_tag"], v) for g, v in sections]:
            for k, row in enumerate(value.split("\n")):
                lines.append((f"# {label}: " if k == 0 else "#   ") + row)
        lines.append(f"# @clarity score={meta['score']} action={policy.ACTION_NAMES[meta['action']]} gaps={meta['gaps']}")
        for reg, key in (("R1", "score"), ("R2", "action"), ("R3", "gaps")):
            lines.append(f"R9 = state.compare_and_swap({reg}, expected=0, new={meta[key]})")
        return "\n".join(lines + ["yield R1", "yield R2", "yield R3", "halt"])
    if not sections:
        return base
    return base + "\n\n" + "\n".join(f"{g['plain_label']}: {v}" for g, v in sections)


def analyze(prompt: str, fmt: str = "plain", answers: dict[str, str] | None = None) -> dict[str, Any]:
    """Analyze one prompt and return the full, JSON-ready coaching report."""
    text = normalize_newlines(prompt if isinstance(prompt, str) else str(prompt))
    answers = {k: ascii_trim(v) for k, v in (answers or {}).items() if isinstance(k, str) and isinstance(v, str)}
    features, found = _detect(text)
    flags = [GAP_BY_ID[i]["code"] in found for i in range(1, GAP_COUNT + 1)]
    clarity = policy.score(flags)
    action = policy.action_for(clarity)
    ordered, top_sev = policy.classify(flags)
    budget, show = policy.coach(action, len(ordered), top_sev == 3)
    fmt_id, mode = policy.select_format(policy.FORMAT_IDS.get(fmt, 0), action)
    fmt_name = policy.FORMAT_NAMES[fmt_id]

    gaps = []
    for gid in ordered:
        g = GAP_BY_ID[gid]
        subs = found[g["code"]]
        fix_value = _fill(g["placeholder"], subs)
        gaps.append({
            "code": g["code"], "id": gid, "severity": g["severity"], "weight": g["weight"],
            "title": g["title"], "why": _fill(g["why"], subs), "question": _fill(g["question"], subs),
            "fix": f"{g['plain_label']}: {fix_value}", "placeholder": fix_value,
            "evidence": subs.get("word") or subs.get("pairs") or subs.get("topic") or "",
        })
    shown = gaps if show else []
    questions = [{"code": g["code"], "question": g["question"], "answer": answers.get(g["code"], "")}
                 for g in shown[:budget]]
    if mode == 0:
        selected: list[dict[str, Any]] = []
    elif mode == 1:
        selected = shown[: max(1, budget)]
    else:
        selected = shown
    chosen = {g["code"]: g for g in selected}
    sections = [(GAPS[code], answers.get(code) or chosen[code]["placeholder"])
                for code in LEX["section_order"] if code in chosen]
    base = ascii_trim(text)
    meta = {"score": clarity, "action": action, "gaps": len(gaps)}
    amplified = text if (mode == 0 and fmt_name == "plain") else render(base, sections, fmt_name, meta)
    chars = len(text)
    return {
        "engine_version": VERSION,
        "prompt": text,
        "stats": {"chars": chars, "words": count_words(text), "tokens_est": (chars + 3) // 4},
        "task": features.task,
        "clarity_score": clarity,
        "action": policy.ACTION_NAMES[action],
        "severity": policy.SEVERITY_NAMES[top_sev],
        "gaps": shown,
        "suppressed_gaps": [g["code"] for g in gaps] if not show else [],
        "questions": questions,
        "format": fmt_name,
        "mode": mode,
        "amplified": amplified,
        "changed": amplified != text,
        "diff": line_diff(text, amplified),
    }
