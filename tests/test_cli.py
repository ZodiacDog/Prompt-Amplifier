# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Prompt Amplifier: https://github.com/ZodiacDog/Prompt-Amplifier · contributor: Korg (AI assistant)
import json
import os
import subprocess
import sys
import unittest

from .helpers import ROOT, require_rust, temp_store


def run(args, stdin=None, engine=None, store=None):
    cmd = (engine or [sys.executable, "-m", "prompt_amplifier"]) + args
    env = {**os.environ, "PROMPT_AMPLIFIER_STORE": store or temp_store()}
    return subprocess.run(cmd, input=stdin, capture_output=True, text=True, cwd=ROOT, env=env, timeout=60)


class CliTests(unittest.TestCase):
    """Run every CLI scenario against the Python CLI and, when built, the Rust CLI."""

    def engines(self):
        yield "python", None
        try:
            yield "rust", [require_rust(self)]
        except unittest.SkipTest:
            pass

    def test_analyze_json_and_text(self):
        for name, eng in self.engines():
            with self.subTest(engine=name):
                r = run(["analyze", "Make", "it", "better", "--json"], engine=eng)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(json.loads(r.stdout)["clarity_score"], 50)
                t = run(["analyze", "What is DNS?"], engine=eng)
                self.assertIn("Clarity 100/100 · PASS THROUGH", t.stdout)
                self.assertIn("passed through unchanged", t.stdout)

    def test_fail_under_exit_code(self):
        for name, eng in self.engines():
            with self.subTest(engine=name):
                self.assertEqual(run(["analyze", "Make it better", "--fail-under", "60"], engine=eng).returncode, 1)
                self.assertEqual(run(["analyze", "What is DNS?", "--fail-under", "60"], engine=eng).returncode, 0)

    def test_amplify_stdin_answers_and_formats(self):
        p = "Write a blog post about remote work productivity tips"
        outputs = []
        for name, eng in self.engines():
            with self.subTest(engine=name):
                r = run(["amplify", "--format", "markdown", "--answer", "missing_audience_or_context=new managers"],
                        stdin=p, engine=eng)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertIn("## Context\nnew managers", r.stdout)
                outputs.append(r.stdout)
        self.assertEqual(len(set(outputs)), 1)

    def test_coach_reads_answers(self):
        for name, eng in self.engines():
            with self.subTest(engine=name):
                r = run(["coach", "Write a blog post about remote work productivity tips"], stdin="A table\n", engine=eng)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertTrue(r.stdout.rstrip().endswith("Output: A table"), r.stdout)

    def test_library_commands(self):
        for name, eng in self.engines():
            with self.subTest(engine=name):
                store = temp_store()
                add = run(["library", "add", "--title", "T1", "--body", "Explain {{x}}", "--tags", "a,b", "--json"],
                          engine=eng, store=store)
                self.assertEqual(add.returncode, 0, add.stderr)
                pid = json.loads(add.stdout)["id"]
                show = run(["library", "show", pid, "--var", "x=DNS"], engine=eng, store=store)
                self.assertIn("Explain DNS", show.stdout)
                lst = run(["library", "list", "--sort", "title", "--json"], engine=eng, store=store)
                self.assertEqual(len(json.loads(lst.stdout)), 6)
                out = os.path.join(os.path.dirname(store), "exp.md")
                self.assertEqual(run(["library", "export", "--format", "markdown", "-o", out], engine=eng,
                                     store=store).returncode, 0)
                other = temp_store()
                imp = run(["library", "import", out, "--mode", "replace", "--json"], engine=eng, store=other)
                self.assertEqual(json.loads(imp.stdout)["imported"], 6)
                self.assertEqual(run(["library", "delete", pid], engine=eng, store=store).returncode, 0)
                missing = run(["library", "show", pid], engine=eng, store=store)
                self.assertEqual(missing.returncode, 2)
                self.assertIn("no prompt with id", missing.stderr)

    def test_chips_and_batch(self):
        chip_sets = []
        for name, eng in self.engines():
            with self.subTest(engine=name):
                chips = run(["chips", "--json"], engine=eng)
                chip_sets.append(json.loads(chips.stdout))
                batch = run(["batch"], stdin='"Make it better"\n{"prompt": "What is DNS?", "format": "xml"}\n', engine=eng)
                rows = [json.loads(x) for x in batch.stdout.splitlines()]
                self.assertEqual([r["action"] for r in rows], ["amplify", "pass_through"])
                self.assertEqual(rows[1]["format"], "xml")
        self.assertTrue(all(c == chip_sets[0] for c in chip_sets))

    def test_bench_runs(self):
        for name, eng in self.engines():
            with self.subTest(engine=name):
                r = run(["bench", "--iterations", "2"], engine=eng)
                self.assertEqual(json.loads(r.stdout)["analyses"], 104)

    def test_version(self):
        self.assertIn("prompt-amp 1.0.0", run(["--version"]).stdout)


if __name__ == "__main__":
    unittest.main()
