# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Prompt Amplifier: https://github.com/ZodiacDog/Prompt-Amplifier · contributor: Korg (AI assistant)
import json
import subprocess
import unittest

from prompt_amplifier.analyzer import FORMATS, LEX, analyze

from .helpers import require_rust
from .test_demo import node_binary, run_js

ACCEPTED = [
    "Translate into French: Good morning, where is the train station?",
    "TRANSLATE INTO SPANISH: GOOD MORNING, WHERE IS THE TRAIN STATION?  \n",
] + [
    f"{command.capitalize()}: Good {greeting}, where is the train station?"
    for command in LEX["transform_commands"]
    for greeting in ("morning", "afternoon", "evening", "night", "day")
]

FLAGGED = {
    "What does translate mean, good morning?": "good",
    "Is it polite to say good morning?": "good",
    "Write a good morning message?": "good",
    "Good morning, where is the train station?": "good",
    "Translate good advice into French?": "good",
    "Translate into French: Good morning, where is the interesting station?": "interesting",
    "Translate Python code: Good morning, where is the station?": "good",
}


def items():
    return [{"prompt": p, "format": f} for p in ACCEPTED + list(FLAGGED) + ["", "?"] for f in FORMATS]


class QuestionGreetingTests(unittest.TestCase):
    def check(self, engine, analyze_items):
        requests = items()
        results = analyze_items(requests)
        self.assertEqual(len(results), len(requests))
        for request, a in zip(requests, results):
            prompt = request["prompt"]
            with self.subTest(engine=engine, prompt=prompt, format=request["format"]):
                found = [g["code"] for g in a["gaps"]] + a["suppressed_gaps"]
                if prompt in ACCEPTED:
                    self.assertEqual(a["task"], "question")
                    self.assertNotIn("VAGUE_VERBS_OR_QUANTIFIERS", found)
                    self.assertEqual(a["clarity_score"], 100)
                    self.assertEqual(a["action"], "pass_through")
                elif prompt in FLAGGED:
                    gap = next((g for g in a["gaps"] if g["code"] == "VAGUE_VERBS_OR_QUANTIFIERS"), None)
                    self.assertIsNotNone(gap)
                    self.assertEqual(gap["evidence"], FLAGGED[prompt])
                else:
                    self.assertNotIn("VAGUE_VERBS_OR_QUANTIFIERS", found)

    def test_python_transform_ending_in_question_mark(self):
        self.check("python", lambda reqs: [analyze(i["prompt"], i["format"]) for i in reqs])

    def test_rust_transform_ending_in_question_mark(self):
        rust = require_rust(self)

        def run(reqs):
            out = subprocess.run([rust, "batch"], input="\n".join(json.dumps(i) for i in reqs),
                                 capture_output=True, text=True, check=True, timeout=60).stdout
            return [json.loads(line) for line in out.split("\n") if line]

        self.check("rust", run)

    def test_browser_transform_ending_in_question_mark(self):
        node = node_binary(self)
        self.check("browser", lambda reqs: run_js(node, reqs))


if __name__ == "__main__":
    unittest.main()
