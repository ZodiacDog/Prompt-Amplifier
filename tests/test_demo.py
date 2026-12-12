# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Prompt Amplifier: https://github.com/ZodiacDog/Prompt-Amplifier · contributor: Korg (AI assistant)
"""The zero-install browser demo (docs/) and the CLI demo (demo/run_demo.py).

The browser demo's JavaScript engine must give exactly the same analysis as the Python engine on the
full parity corpus (which tests/test_parity.py already holds identical to Rust), plus every starter
prompt in every format. Node runs docs/engine.js through tools/js_batch.mjs. Set
PROMPT_AMP_REQUIRE_NODE=1 to fail instead of skipping when node is missing.
"""

import json
import os
import shutil
import subprocess
import sys
import unittest

from prompt_amplifier.analyzer import FORMATS, analyze

from .helpers import ROOT, rust_binary
from .test_parity import corpus


def node_binary(test: unittest.TestCase) -> str:
    node = shutil.which("node")
    if node is None:
        if os.environ.get("PROMPT_AMP_REQUIRE_NODE"):
            test.fail("PROMPT_AMP_REQUIRE_NODE is set but node was not found")
        test.skipTest("node not found")
    return node


def demo_items() -> list[dict]:
    with open(os.path.join(ROOT, "prompt_amplifier", "data", "starters.json"), encoding="utf-8") as handle:
        starters = [s["body"] for s in json.load(handle)]
    extra = [{"prompt": p, "format": f} for p in starters for f in FORMATS]
    return corpus() + extra


def run_js(node: str, items: list[dict]) -> list[dict]:
    out = subprocess.run([node, os.path.join(ROOT, "tools", "js_batch.mjs")], input="\n".join(json.dumps(i) for i in items),
                         capture_output=True, text=True, check=True, timeout=300).stdout.split("\n")[:-1]
    return [json.loads(line) for line in out]


class BrowserDemoTests(unittest.TestCase):
    def test_docs_demo_is_built_from_the_current_sources(self):
        out = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "build_demo.py"), "--check"],
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        for name in ("app.js", "style.css", "favicon.svg"):
            with open(os.path.join(ROOT, "docs", name), "rb") as a, \
                    open(os.path.join(ROOT, "prompt_amplifier", "web", name), "rb") as b:
                self.assertEqual(a.read(), b.read(), name)

    def test_js_engine_matches_python_on_the_parity_corpus(self):
        node = node_binary(self)
        items = demo_items()
        js = run_js(node, items)
        self.assertEqual(len(js), len(items))
        mismatches = [i for i, out in zip(items, js) if out != analyze(i["prompt"], i["format"], i.get("answers"))]
        self.assertEqual(mismatches[:3], [], f"{len(mismatches)} of {len(items)} differ")
        self.assertGreaterEqual(len(items), 1500)

    def test_js_engine_matches_rust_directly(self):
        node = node_binary(self)
        rust = rust_binary()
        if rust is None:
            self.skipTest("prompt-amp-rs not built")
        items = demo_items()
        rs = subprocess.run([rust, "batch"], input="\n".join(json.dumps(i) for i in items), capture_output=True,
                            text=True, check=True, timeout=300).stdout.split("\n")[:-1]
        self.assertEqual(run_js(node, items), [json.loads(line) for line in rs])


class CliDemoTests(unittest.TestCase):
    def test_cli_demo_runs_every_step(self):
        out = subprocess.run([sys.executable, os.path.join(ROOT, "demo", "run_demo.py")], capture_output=True,
                             text=True, timeout=600, env={**os.environ, "NO_COLOR": "1"})
        self.assertEqual(out.returncode, 0, out.stdout[-2000:] + out.stderr[-2000:])
        text = out.stdout
        for needle in ("PASS THROUGH", "AMPLIFY", "Questions:", "BROAD_REQUEST", "CONFLICTING_INSTRUCTIONS",
                       'pick "short" or "5000 words"', "## Goal", "<prompt>", "# @intent prompt-amplifier/",
                       "Python analyzed 288 requests", "prompt-amp serve"):
            self.assertIn(needle, text)
        if rust_binary():
            self.assertIn("identical to Python: 288/288", text)


if __name__ == "__main__":
    unittest.main()
