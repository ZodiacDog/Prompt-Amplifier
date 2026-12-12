# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Prompt Amplifier: https://github.com/ZodiacDog/Prompt-Amplifier · contributor: Korg (AI assistant)
"""SCRAWL layer: every program compiles with rosetta 1.4.0, round-trips byte for byte, and its VM
output agrees with Python (and Rust, when built) on every input combination."""

import os
import sys
import unittest

from .helpers import ROOT, require_rosetta, rust_binary

sys.path.insert(0, os.path.join(ROOT, "scrawl"))
import check_scrawl  # noqa: E402


class ScrawlTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rust_rows = None

    def test_programs_compile_and_round_trip(self):
        rosetta = require_rosetta(self)
        self.assertIn("1.4.0", check_scrawl.run(rosetta, "--version").stdout)
        for name in check_scrawl.PROGRAMS:
            with self.subTest(program=name):
                result = check_scrawl.check_program(rosetta, name)
                self.assertTrue(result["round_trip"], result)
                self.assertEqual(result["notes"], "", result)
                self.assertTrue(result["ok"], result)

    def test_exhaustive_vm_tables(self):
        rosetta = require_rosetta(self)
        rust = rust_binary()
        if rust is None and os.environ.get("PROMPT_AMP_REQUIRE_RUST"):
            self.fail("PROMPT_AMP_REQUIRE_RUST is set but prompt-amp-rs was not found")
        report = check_scrawl.check_tables(rosetta, check_scrawl.rust_tables(rust) if rust else None)
        total = 0
        for name, t in report.items():
            with self.subTest(program=name):
                self.assertEqual(t["failures"], [])
                self.assertEqual(t["python_agree"], t["cases"])
                if rust:
                    self.assertEqual(t["rust_agree"], t["cases"])
            total += t["cases"]
        self.assertEqual(total, 256 + 256 + 90 + 35)

    def test_input_rendering(self):
        src = "a\n# @inputs-begin\nold\n# @inputs-end\nb"
        self.assertEqual(check_scrawl.render_inputs(src, ["R1", "R2"], (0, 3)),
                         "a\n# @inputs-begin\nR9 = state.compare_and_swap(R2, expected=0, new=3)\n# @inputs-end\nb")


if __name__ == "__main__":
    unittest.main()
