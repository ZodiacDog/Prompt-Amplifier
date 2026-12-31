# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Prompt Amplifier: https://github.com/ZodiacDog/Prompt-Amplifier · contributor: Korg (AI assistant)
import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from prompt_amplifier import cli

from .helpers import require_rust, rust_binary
from .test_cli import run


class InputFileErrorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.store = str(self.dir / "library.json")
        missing = self.dir / "missing.txt"
        bad = self.dir / "bad.txt"
        bad.write_bytes(b"\xff\xfe\x80")
        folder = self.dir / "folder"
        folder.mkdir()
        dangling = self.dir / "dangling.txt"
        try:
            os.symlink(missing, dangling)
        except (OSError, NotImplementedError):
            dangling = None
        self.cases = [
            (str(missing), f"file not found: {missing}"),
            (str(bad), f"{bad} is not valid UTF-8 text"),
            (str(folder), f"{folder} is a folder, not a prompt file"),
        ]
        if dangling is not None:
            self.cases.append((str(dangling), f"file not found: {dangling}"))

    def engines(self):
        yield "python", None
        if rust_binary() is not None or os.environ.get("PROMPT_AMP_REQUIRE_RUST"):
            yield "rust", [require_rust(self)]

    def commands(self, path):
        for command in ("analyze", "amplify", "coach"):
            yield [command, "-f", path]
            yield [command, "--file", path, "--json"]
        yield ["library", "add", "--title", "T", "--file", path]
        yield ["library", "import", path]

    def check_error(self, r, name, path, message):
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertEqual(r.stdout, "")
        self.assertNotIn("Traceback", r.stderr)
        self.assertNotIn("panicked", r.stderr)
        self.assertTrue(r.stderr.startswith("error: "), r.stderr)
        self.assertEqual(len(r.stderr.splitlines()), 1, r.stderr)
        self.assertIn(path, r.stderr)
        if name == "python":
            self.assertEqual(r.stderr, f"error: {message}\n")

    def test_bad_input_files(self):
        for name, eng in self.engines():
            for path, message in self.cases:
                for args in self.commands(path):
                    with self.subTest(engine=name, path=path, args=args):
                        r = run(args, stdin="", engine=eng, store=self.store)
                        self.check_error(r, name, path, message)

    def test_other_read_errors(self):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("builtins.open", side_effect=PermissionError(13, "Permission denied")):
            with redirect_stdout(out), redirect_stderr(err):
                code = cli.main(["analyze", "-f", "unreadable.txt"])
        self.assertEqual(code, 2)
        self.assertEqual(out.getvalue(), "")
        self.assertEqual(err.getvalue(), "error: cannot read unreadable.txt: Permission denied\n")

    def test_valid_files_keep_existing_behavior(self):
        good = self.dir / "good.txt"
        good.write_bytes("What is DNS? Café\n".encode("utf-8"))
        link = self.dir / "link.txt"
        paths = [good]
        try:
            os.symlink(good, link)
            paths.append(link)
        except (OSError, NotImplementedError):
            pass
        for name, eng in self.engines():
            expected = run(["analyze", "--json"], stdin="What is DNS? Café\n", engine=eng)
            self.assertEqual(expected.returncode, 0, expected.stderr)
            for path in paths:
                with self.subTest(engine=name, path=path):
                    a = run(["analyze", "-f", str(path), "--json"], engine=eng)
                    self.assertEqual(a.returncode, 0, a.stderr)
                    self.assertEqual(a.stdout, expected.stdout)
            low = self.dir / "low.txt"
            low.write_text("Make it better", encoding="utf-8")
            r = run(["analyze", "-f", str(low), "--fail-under", "60"], engine=eng)
            self.assertEqual(r.returncode, 1, r.stderr)


if __name__ == "__main__":
    unittest.main()
