# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Prompt Amplifier: https://github.com/ZodiacDog/Prompt-Amplifier · contributor: Korg (AI assistant)
import unittest

from prompt_amplifier import analyzer, policy
from prompt_amplifier.analyzer import analyze, line_diff, tokenize

from .helpers import require_rosetta


def codes(a):
    return [g["code"] for g in a["gaps"]]


class TokenizerTests(unittest.TestCase):
    def test_ascii_runs_lowercased(self):
        self.assertEqual(tokenize("Don't  STOP-now 42x café"), ["don", "t", "stop", "now", "42x", "caf"])

    def test_stats(self):
        a = analyze("one two\tthree\n")
        self.assertEqual(a["stats"], {"chars": 14, "words": 3, "tokens_est": 4})

    def test_newlines_normalized(self):
        self.assertEqual(analyze("a\r\nb\rc")["prompt"], "a\nb\nc")


class PassThroughTests(unittest.TestCase):
    CLEAR = [
        "What is the capital of France?",
        "Who wrote the novel Beloved?",
        "Write a Python function that returns the nth Fibonacci number using iteration. Include type hints and "
        "3 pytest tests. Do not use recursion.",
        "Explain recursion to a 10 year old using one analogy, in under 150 words.",
    ]

    def test_clear_prompts_pass_through_unchanged(self):
        for p in self.CLEAR:
            a = analyze(p)
            self.assertEqual(a["action"], "pass_through", p)
            self.assertEqual(a["amplified"], p)
            self.assertFalse(a["changed"])
            self.assertEqual(a["questions"], [])
            self.assertEqual(a["gaps"], [])
            self.assertTrue(all(d["op"] == " " for d in a["diff"]))

    def test_zero_nag_suppresses_minor_gap(self):
        a = analyze("Write a haiku about rain")
        self.assertEqual(a["clarity_score"], 90)
        self.assertEqual(a["action"], "pass_through")
        self.assertEqual(a["gaps"], [])
        self.assertEqual(a["suppressed_gaps"], ["MISSING_AUDIENCE_OR_CONTEXT"])


class GapDetectionTests(unittest.TestCase):
    def test_missing_goal_and_vague(self):
        a = analyze("Make it better")
        self.assertEqual(codes(a), ["MISSING_GOAL", "VAGUE_VERBS_OR_QUANTIFIERS"])
        self.assertEqual(a["clarity_score"], 50)
        self.assertEqual(a["action"], "amplify")
        self.assertIn('"better"', a["gaps"][1]["why"])
        self.assertEqual(a["gaps"][1]["evidence"], "better")

    def test_vague_word_with_measurable_target_is_fine(self):
        self.assertNotIn("VAGUE_VERBS_OR_QUANTIFIERS", codes(analyze("Optimize this query to run under 200 ms")))

    def test_missing_verification_for_code(self):
        self.assertIn("MISSING_VERIFICATION", codes(analyze("Write a script that renames my photos by date")))

    def test_missing_format_and_constraints_for_complex_ask(self):
        a = analyze("Write a blog post about remote work productivity tips")
        self.assertEqual(codes(a), ["MISSING_OUTPUT_FORMAT", "MISSING_CONSTRAINTS", "MISSING_AUDIENCE_OR_CONTEXT"])
        self.assertEqual(a["action"], "light_polish")
        self.assertEqual(len(a["questions"]), 1)

    def test_missing_audience(self):
        self.assertIn("MISSING_AUDIENCE_OR_CONTEXT", codes(analyze("Write a blog post about remote work")))
        self.assertNotIn("MISSING_AUDIENCE_OR_CONTEXT", codes(analyze("Write a blog post about remote work for new managers")))

    def test_conflicts(self):
        cases = {
            "Give me a brief but exhaustive overview of quantum computing for beginners.": ('"brief"', '"exhaustive"'),
            "No code please, just write a script that renames files": ('"no code"', '"script"'),
            "Write a formal but casual email to my boss asking for Friday off.": ('"formal"', '"casual"'),
            "Don't include code, but implement the parser": ("\"don't include code\"", '"implement"'),
        }
        for prompt, (a_word, b_word) in cases.items():
            a = analyze(prompt)
            gap = next(g for g in a["gaps"] if g["code"] == "CONFLICTING_INSTRUCTIONS")
            self.assertIn(a_word, gap["fix"], prompt)
            self.assertIn(b_word, gap["question"], prompt)
            self.assertEqual(gap["severity"], "high")

    def test_school_class_is_not_code(self):
        a = analyze("Keep it concise, but cover everything about the French Revolution in depth for my history class.")
        self.assertNotEqual(a["task"], "code")

    def test_questions_are_not_held_to_task_rules(self):
        a = analyze("How do I write a cover letter?")
        self.assertEqual(a["task"], "question")
        self.assertEqual(a["action"], "pass_through")

    def test_polite_request_is_a_task(self):
        self.assertEqual(analyze("Can you write me a poem about rain?")["task"], "writing")

    def test_empty_prompt(self):
        a = analyze("")
        self.assertEqual(codes(a), ["MISSING_GOAL"])
        self.assertEqual(a["stats"]["chars"], 0)

    def test_deterministic(self):
        p = "Write a formal but casual email to my boss asking for Friday off."
        self.assertEqual(analyze(p, "xml"), analyze(p, "xml"))

    def test_score_matches_policy(self):
        for p in ["Make it better", "Improve my code", "Write a blog post", "marketing stuff", "Fix this bug"]:
            a = analyze(p)
            flags = [g["code"] in {x["code"] for x in a["gaps"]} | set(a["suppressed_gaps"])
                     for g in sorted(analyzer.LEX["gaps"], key=lambda g: g["id"])]
            self.assertEqual(a["clarity_score"], policy.score(flags))


class EdgeCaseTests(unittest.TestCase):
    """The 1.1 rules: topic-only and broad asks, boundary-aware and numeric conflicts."""

    def test_topic_only_asks_miss_the_goal(self):
        for p in ("Tell me about AI", "Help me with marketing", "Can you help me with my taxes?"):
            a = analyze(p)
            self.assertIn("MISSING_GOAL", codes(a), p)
            self.assertEqual(a["action"], "amplify", p)

    def test_topic_phrase_with_a_real_deliverable_is_fine(self):
        self.assertNotIn("MISSING_GOAL", codes(analyze("Help me write a cover letter for a nursing job")))
        self.assertNotIn("MISSING_GOAL", codes(analyze("Tell me about AI in 3 bullet points for a CEO")))

    def test_broad_request(self):
        a = analyze("Give me a workout plan")
        self.assertEqual(a["action"], "light_polish")
        broad = [g for g in a["gaps"] if g["code"] == "BROAD_REQUEST"]
        self.assertEqual(len(broad), 1)
        self.assertEqual(broad[0]["evidence"], "workout")
        self.assertIn("workout", broad[0]["question"])
        self.assertEqual(analyze("Explain quantum computing")["clarity_score"], 75)

    def test_scoped_or_factual_short_asks_are_not_broad(self):
        for p in ("What is the capital of France?", "Convert 72F to Celsius", "Summarize this",
                  "Explain recursion to a beginner", "Write a haiku about rain", "Translate hello into Spanish"):
            self.assertNotIn("BROAD_REQUEST", codes(analyze(p)) + analyze(p)["suppressed_gaps"], p)
        self.assertEqual(analyze("Convert 72F to Celsius")["action"], "pass_through")

    def test_no_code_comments_is_not_a_no_code_request(self):
        a = analyze("Write a function in Python that parses ISO dates, with no code comments")
        self.assertNotIn("CONFLICTING_INSTRUCTIONS", codes(a) + a["suppressed_gaps"])

    def test_negation_window(self):
        for p, hit in (("Without writing any code, implement a binary search in Rust.", "without writing any code"),
                       ("Don't use any code, but write a script that renames files.", "don't use any code")):
            a = analyze(p)
            gap = [g for g in a["gaps"] if g["code"] == "CONFLICTING_INSTRUCTIONS"]
            self.assertEqual(len(gap), 1, p)
            self.assertIn(hit, gap[0]["evidence"])

    def test_numeric_length_conflicts(self):
        for p, pair in (("Write a short story, at least 5000 words, about a lighthouse keeper.", '"short" or "5000 words"'),
                        ("Write a brief summary, 10 pages, for our board.", '"brief" or "10 pages"'),
                        ("Give a one-sentence explanation of TCP in 2,000 words.", '"one sentence" or "2,000 words"')):
            gap = [g for g in analyze(p)["gaps"] if g["code"] == "CONFLICTING_INSTRUCTIONS"]
            self.assertEqual(len(gap), 1, p)
            self.assertIn(pair, gap[0]["evidence"])

    def test_reasonable_lengths_do_not_conflict(self):
        for p in ("Write a short 500-word story about a fox for kids.", "Give a brief 2-page summary for my boss.",
                  "Write a 5000 word essay on trade policy for economists."):
            self.assertNotIn("CONFLICTING_INSTRUCTIONS", codes(analyze(p)), p)

    def test_numbers_with_units(self):
        self.assertEqual(analyzer.numbers_with_units("at least 3,000 words, a 10-page memo, R2 x86 72F"),
                         [("3,000", 3000, "words"), ("10", 10, "page"), ("72", 72, "f")])
        self.assertEqual(analyzer.numbers_with_units("99999999999 words"), [("99999999999", 1_000_000_000, "words")])

    def test_transformations_need_no_format(self):
        a = analyze("Translate 'the meeting moved to Thursday afternoon' into Spanish.")
        self.assertEqual(a["task"], "transform")
        self.assertEqual(a["action"], "pass_through")


class AmplifyTests(unittest.TestCase):
    P = "Write a blog post about remote work productivity tips"

    def test_plain_light_polish_appends_top_fix_only(self):
        a = analyze(self.P)
        self.assertEqual(a["mode"], 1)
        self.assertEqual(a["amplified"], self.P + "\n\nOutput: [format and length, e.g. 5 bullet points, a table, "
                                                  "or about 300 words]")
        self.assertEqual([d["op"] for d in a["diff"]], [" ", "+", "+"])

    def test_answers_replace_placeholders(self):
        a = analyze(self.P, answers={"MISSING_OUTPUT_FORMAT": "  5 bullet points  "})
        self.assertTrue(a["amplified"].endswith("Output: 5 bullet points"))
        self.assertEqual(a["questions"][0]["answer"], "5 bullet points")

    def test_non_string_answers_ignored(self):
        self.assertEqual(analyze(self.P, answers={"MISSING_OUTPUT_FORMAT": 5}), analyze(self.P))

    def test_amplify_plain_has_all_sections_in_order(self):
        a = analyze("Make it better")
        self.assertEqual(a["amplified"].split("\n")[2:], [
            "Result: [the specific thing you want at the end, e.g. a 5-step plan or a working script]",
            'Measurable target: [what "better" means here, e.g. under 200 ms, 30% shorter, or readable by beginners]'])

    def test_markdown(self):
        a = analyze(self.P, "markdown")
        self.assertTrue(a["amplified"].startswith("## Goal\n" + self.P + "\n\n## Context\n"))
        self.assertEqual([ln for ln in a["amplified"].split("\n") if ln.startswith("## ")],
                         ["## Goal", "## Context", "## Constraints", "## Output"])

    def test_xml_escapes(self):
        a = analyze("Explain <b> & </b> tags to beginners in 3 bullet points", "xml")
        self.assertIn("<goal>Explain &lt;b&gt; &amp; &lt;/b&gt; tags", a["amplified"])
        self.assertTrue(a["amplified"].startswith("<prompt>") and a["amplified"].endswith("</prompt>"))

    def test_structured_formats_restructure_even_clear_prompts(self):
        a = analyze("What is the capital of France?", "markdown")
        self.assertEqual(a["amplified"], "## Goal\nWhat is the capital of France?")
        self.assertEqual(a["mode"], 2)

    def test_never_adds_bloat_persona(self):
        for fmt in analyzer.FORMATS:
            text = analyze("Make it better", fmt)["amplified"].lower()
            self.assertNotIn("act as", text)
            self.assertNotIn("world-class", text)

    def test_unknown_format_falls_back_to_plain(self):
        self.assertEqual(analyze("Make it better", "bogus")["format"], "plain")


class DiffTests(unittest.TestCase):
    def test_line_diff(self):
        self.assertEqual(line_diff("a\nb\nc", "a\nx\nc"),
                         [{"op": " ", "text": "a"}, {"op": "-", "text": "b"}, {"op": "+", "text": "x"},
                          {"op": " ", "text": "c"}])
        self.assertEqual(line_diff("", ""), [{"op": " ", "text": ""}])


class ScrawlFrameTests(unittest.TestCase):
    def test_scrawl_output_compiles_and_runs_on_rosetta(self):
        import os
        import subprocess
        import tempfile
        rosetta = require_rosetta(self)
        for prompt in ["Make it better", "What is DNS?", "Give me a brief but exhaustive overview\nfor beginners",
                       "", "Write a blog post about remote work productivity tips"]:
            a = analyze(prompt, "scrawl", answers={"MISSING_OUTPUT_FORMAT": "a table\nwith two rows"})
            with tempfile.NamedTemporaryFile("w", suffix=".scrawl", delete=False) as tmp:
                tmp.write(a["amplified"])
            try:
                out = subprocess.run([rosetta, "run", tmp.name], capture_output=True, text=True, check=False)
            finally:
                os.unlink(tmp.name)
            self.assertEqual(out.returncode, 0, out.stderr)
            action = {"pass_through": 1, "light_polish": 2, "amplify": 3}[a["action"]]
            gaps = len(a["gaps"]) + len(a["suppressed_gaps"])
            self.assertIn(f"yielded: [{a['clarity_score']}, {action}, {gaps}]", out.stdout)


if __name__ == "__main__":
    unittest.main()
