# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Prompt Amplifier: https://github.com/ZodiacDog/Prompt-Amplifier · contributor: Korg (AI assistant)
import unittest

from prompt_amplifier.analyzer import analyze


def codes(a):
    return [g["code"] for g in a["gaps"]]


class AnalyzerQuirkTests(unittest.TestCase):
    def test_unbounded_asks_are_broad(self):
        for prompt in (
            "Tell me everything about history.",
            "Tell me all about astronomy",
            "Give me everything about volcanoes",
        ):
            with self.subTest(prompt=prompt):
                a = analyze(prompt)
                self.assertIn("BROAD_REQUEST", codes(a))
                self.assertNotEqual(a["action"], "pass_through")
        a = analyze("Tell me everything about history.")
        self.assertEqual(a["clarity_score"], 85)
        gap = next(g for g in a["gaps"] if g["code"] == "BROAD_REQUEST")
        self.assertEqual(gap["evidence"], "everything history")

    def test_narrowed_unbounded_asks_are_not_broad(self):
        for prompt in (
            "Tell me everything about history in 5 sentences.",
            "Tell me everything about history as a table.",
            "Tell me everything about this history.",
            "Tell me everything about history for beginners.",
            "What is the capital of France?",
        ):
            with self.subTest(prompt=prompt):
                a = analyze(prompt)
                self.assertNotIn("BROAD_REQUEST", codes(a) + a["suppressed_gaps"])

    def test_transformed_greetings_are_not_vague(self):
        prompts = []
        for greeting in ("morning", "afternoon", "evening", "night", "day"):
            prompts.append(f"Translate 'Good {greeting}' into French.")
        prompts += [
            "Translate 'Good morning, how are you?' into Spanish.",
            "Convert good morning to uppercase.",
            "Proofread Good night",
        ]
        for prompt in prompts:
            with self.subTest(prompt=prompt):
                a = analyze(prompt)
                self.assertNotIn("VAGUE_VERBS_OR_QUANTIFIERS", codes(a) + a["suppressed_gaps"])
                self.assertEqual(a["action"], "pass_through")

    def test_greeting_translation_passes_through(self):
        prompt = "Translate 'Good morning, how are you?' into Spanish."
        a = analyze(prompt)
        self.assertEqual(a["clarity_score"], 100)
        self.assertEqual(a["action"], "pass_through")
        self.assertEqual(a["amplified"], prompt)

    def test_other_vague_words_are_still_flagged(self):
        cases = {
            "Write a good story": "good",
            "Write a good morning": "good",
            "Translate good advice into French.": "good",
            "Translate good morning and make it interesting into French.": "interesting",
        }
        for prompt, word in cases.items():
            with self.subTest(prompt=prompt):
                a = analyze(prompt)
                gap = next(g for g in a["gaps"] if g["code"] == "VAGUE_VERBS_OR_QUANTIFIERS")
                self.assertEqual(gap["evidence"], word)
