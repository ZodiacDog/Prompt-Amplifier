# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Prompt Amplifier: https://github.com/ZodiacDog/Prompt-Amplifier · contributor: Korg (AI assistant)
"""Python vs Rust: identical analyses on a large deterministic corpus, and identical API answers."""

import http.client
import json
import random
import subprocess
import threading
import unittest

from prompt_amplifier import analyzer
from prompt_amplifier.analyzer import LEX, analyze
from prompt_amplifier.server import make_server

from .helpers import ROOT, require_rust, start_rust_server, temp_store

FORMATS = list(analyzer.FORMATS) + ["unknown"]

# Hand-picked edge cases for the 1.1 rules (numbers, negation windows, topic-only asks, broad asks).
EDGE_PROMPTS = [
    "Translate into French: Good morning, where is the train station?", "Translate Python code: Good morning?",
    "What does translate mean, good morning?", "Proofread good night, are you sleeping?",
    "Tell me everything about history.", "Tell me all about astronomy", "Give me everything about volcanoes",
    "Translate 'Good morning, how are you?' into Spanish.", "Translate good morning and make it interesting into French.",
    "Tell me about AI", "Help me with marketing", "Give me a workout plan", "Explain quantum computing",
    "Convert 72F to Celsius", "Write a function in Python with no code comments",
    "Write a short story, at least 5000 words, about a lighthouse keeper.", "Brief summary, 10 pages.",
    "One-sentence explanation in 2,000 words", "Don't write any code; implement it in Rust",
    "can't use code but write a script", "no code", "code", "5000", "5,000,000,000,000 words short",
    "Tell me about AI in 3 bullet points", "Help me write a cover letter", "Do the thing we talked about",
]


def corpus(seed: int = 20261212, size: int = 1500) -> list[dict]:
    """Eval-suite prompts plus seeded random prompts built from every lexicon list and tricky characters."""
    prompts = []
    for suite in ("eval_suite.json", "heldout_suite.json"):
        with open(f"{ROOT}/benchmarks/{suite}", encoding="utf-8") as handle:
            prompts += [c["prompt"] for c in json.load(handle)["cases"]]
    prompts += EDGE_PROMPTS
    rng = random.Random(seed)
    pool = []
    for key, value in LEX.items():
        if isinstance(value, list) and value and isinstance(value[0], str):
            pool += value
    for rule in LEX["conflicts"]:
        for k in ("a_tokens", "a_phrases", "b_tokens", "b_phrases"):
            pool += rule.get(k, [])
        for side in ("a", "b"):
            spec = rule.get(f"{side}_negated")
            if spec:
                pool += spec["negators"] + spec["targets"] + spec["not_followed_by"]
            pool += [f"{n} {unit}" for unit, n in rule.get(f"{side}_lengths", [])]
    pool += LEX["topic_only_phrases"]
    pool += ["Ünïcode", "naïve", "🚀", "{{slot}}", "\t", "\r\n", "\n", "?", "...", "--", "<tag>", "&", "42",
             "don't", "can't", "5000", "x" * 30, '"quoted"', "\u00a0", "\u2028", "3,000", "10-page", "1,000,000",
             "12,34", "99999999999", "R2", "72F", "0", ",5", "-"]
    for _ in range(size):
        n = rng.randint(0, 25)
        words = [rng.choice(pool) for _ in range(n)]
        text = " ".join(words)
        if rng.random() < 0.3:
            text = text[:1].upper() + text[1:] + rng.choice(["?", ".", "", "!", "?  \n"])
        prompts.append(text)
    items = []
    codes = [g["code"] for g in LEX["gaps"]]
    for i, p in enumerate(prompts):
        item = {"prompt": p, "format": FORMATS[i % len(FORMATS)]}
        if i % 3 == 0:
            item["answers"] = {rng.choice(codes): rng.choice(["  a table ", "new hires\nwith no background", "", "x"])}
        items.append(item)
    return items


class EngineParityTests(unittest.TestCase):
    def test_every_corpus_prompt_matches_exactly(self):
        rust = require_rust(self)
        items = corpus()
        out = subprocess.run([rust, "batch"], input="\n".join(json.dumps(i) for i in items), capture_output=True,
                             text=True, check=True, timeout=300).stdout.split("\n")[:-1]
        self.assertEqual(len(out), len(items))
        mismatches = []
        for item, line in zip(items, out):
            py = analyze(item["prompt"], item["format"], item.get("answers"))
            if json.loads(line) != py:
                mismatches.append(item)
        self.assertEqual(mismatches[:3], [], f"{len(mismatches)} of {len(items)} differ")
        self.assertGreaterEqual(len(items), 1500)

    def test_policy_tables_match(self):
        rust = require_rust(self)
        import sys
        sys.path.insert(0, f"{ROOT}/scrawl")
        import check_scrawl
        tables = check_scrawl.rust_tables(rust)
        for name, spec in check_scrawl.PROGRAMS.items():
            rows = tables[name.replace(".scrawl", "")]
            self.assertEqual(len(rows), len(spec["domain"]))
            for values in spec["domain"]:
                self.assertEqual(rows[tuple(values)], spec["expected"](values), (name, values))


def post(port, path, body):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.request("POST", path, body=json.dumps(body), headers={"Content-Type": "application/json"})
    resp = conn.getresponse()
    data = json.loads(resp.read())
    conn.close()
    return data


def get(port, path):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.request("GET", path)
    resp = conn.getresponse()
    data = resp.read()
    conn.close()
    return data


class ServerParityTests(unittest.TestCase):
    def test_same_ui_and_same_api_answers(self):
        rust = require_rust(self)
        py_server = make_server("127.0.0.1", 0, temp_store())
        threading.Thread(target=py_server.serve_forever, daemon=True).start()
        proc, rport = start_rust_server(rust, temp_store())
        try:
            pport = py_server.server_address[1]
            for asset in ("/", "/app.js", "/style.css", "/favicon.svg"):
                self.assertEqual(get(pport, asset), get(rport, asset), asset)
            self.assertEqual(json.loads(get(pport, "/api/chips")), json.loads(get(rport, "/api/chips")))
            for item in corpus(size=150)[:200]:
                self.assertEqual(post(pport, "/api/analyze", item), post(rport, "/api/analyze", item), item)
            py_lib = json.loads(get(pport, "/api/library?sort=title"))
            rs_lib = json.loads(get(rport, "/api/library?sort=title"))
            strip = lambda d: [{k: v for k, v in p.items() if not k.endswith("_at")} for p in d["prompts"]]  # noqa: E731
            self.assertEqual(strip(py_lib), strip(rs_lib))
            self.assertEqual((py_lib["folders"], py_lib["tags"]), (rs_lib["folders"], rs_lib["tags"]))
        finally:
            proc.terminate()
            proc.wait(timeout=10)
            py_server.shutdown()
            py_server.server_close()


if __name__ == "__main__":
    unittest.main()
