# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Prompt Amplifier: https://github.com/ZodiacDog/Prompt-Amplifier · contributor: Korg (AI assistant)
import json
import os
import subprocess
import unittest

from prompt_amplifier.library import (CHIPS, STARTERS, Library, LibraryError, default_store_path, public,
                                      render_template, variables)

from .helpers import require_rust, temp_store


class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.path = temp_store()
        self.lib = Library(self.path)

    def test_seeds_starters_once(self):
        self.assertEqual([p["id"] for p in self.lib.list()], [s["id"] for s in STARTERS])
        self.assertTrue(os.path.exists(self.path))
        self.lib.delete("starter-plan")
        self.assertEqual(len(Library(self.path).prompts), len(STARTERS) - 1)

    def test_crud_and_persistence(self):
        rec = self.lib.add({"title": "  My   prompt ", "body": "Hi {{name}}", "folder": "Work", "tags": "a, b, a,",
                            "favorite": True, "id": "ignored", "uses": 99})
        self.assertEqual(rec["title"], "My prompt")
        self.assertEqual(rec["tags"], ["a", "b"])
        self.assertEqual(rec["uses"], 0)
        self.assertNotEqual(rec["id"], "ignored")
        self.assertEqual(rec["order"], len(STARTERS))
        again = Library(self.path)
        self.assertEqual(again.get(rec["id"]), rec)
        upd = again.update(rec["id"], {"title": "Renamed", "variables": ["x"]})
        self.assertEqual(upd["title"], "Renamed")
        self.assertGreaterEqual(upd["updated_at"], rec["updated_at"])
        with self.assertRaises(LibraryError):
            again.update(rec["id"], {"bogus": 1})
        with self.assertRaises(LibraryError):
            again.update(rec["id"], {"format": "yaml"})
        again.record_use(rec["id"])
        again.record_use(rec["id"])
        self.assertEqual(Library(self.path).get(rec["id"])["uses"], 2)
        dup = again.duplicate(rec["id"])
        self.assertEqual(dup["title"], "Renamed (copy)")
        again.delete(rec["id"])
        with self.assertRaises(LibraryError):
            Library(self.path).get(rec["id"])

    def test_validation(self):
        for bad in ({"body": 5}, {"tags": 3}, {"title": ["x"]}, {"format": "pdf"}):
            with self.assertRaises(LibraryError):
                self.lib.add(bad)
        self.assertEqual(self.lib.add({})["title"], "Untitled")

    def test_sorting_search_and_filters(self):
        a = self.lib.add({"title": "zeta", "body": "alpha beta", "folder": "B", "tags": ["Red"]})
        b = self.lib.add({"title": "Alpha", "body": "gamma", "folder": "A", "favorite": True})
        self.lib.record_use(a["id"])
        self.assertEqual(self.lib.list(sort="most_used")[0]["id"], a["id"])
        self.assertEqual(self.lib.list(sort="title")[0]["id"], b["id"])
        self.assertEqual(self.lib.list(sort="recent")[0]["id"], b["id"])  # most recently created/edited
        self.assertEqual(self.lib.list(sort="folder")[0]["folder"], "A")
        self.assertEqual([p["id"] for p in self.lib.list(query="ALPHA")], [a["id"], b["id"]])
        self.assertEqual([p["id"] for p in self.lib.list(tag="red")], [a["id"]])
        self.assertEqual([p["id"] for p in self.lib.list(folder="A")], [b["id"]])
        self.assertEqual([p["id"] for p in self.lib.list(favorites_only=True)], [b["id"]])
        self.assertIn("Starters", self.lib.folders())
        self.assertIn("Red", self.lib.tags())
        with self.assertRaises(LibraryError):
            self.lib.list(sort="random")

    def test_reorder(self):
        out = self.lib.reorder(["starter-review", "starter-explain"])
        self.assertEqual([p["id"] for p in out][:3], ["starter-review", "starter-explain", "starter-function"])
        self.assertEqual([p["order"] for p in Library(self.path).list()], list(range(len(STARTERS))))
        for bad in (["nope"], ["starter-plan", "starter-plan"], "starter-plan"):
            with self.assertRaises(LibraryError):
                self.lib.reorder(bad)

    def test_templates(self):
        self.assertEqual(variables("{{a}} {{ b }} {{a}} {{9x}} {{c d}}"), ["a", "b"])
        self.assertEqual(render_template("{{a}}-{{ b }}-{{c}}", {"a": "X", "b": ""}), "X-{{ b }}-{{c}}")

    def _tricky(self):
        return self.lib.add({"title": "Fences --> & <b>", "body": "line1\n````\ncode\n````\n\n-->\n",
                             "folder": "Ünïcode", "tags": ["x", "y z"], "favorite": True})

    def test_json_export_import_lossless(self):
        self._tricky()
        dump = self.lib.export_json()
        other = Library(temp_store())
        result = other.import_data(dump, "json", "replace")
        self.assertEqual(result["imported"], len(self.lib.prompts))
        self.assertEqual(other.list(), self.lib.list())

    def test_markdown_export_import_lossless(self):
        rec = self._tricky()
        self.lib.record_use(rec["id"])
        md = self.lib.export_markdown()
        self.assertIn("## Fences --> & <b>", md)
        other = Library(temp_store())
        other.import_data(md, "markdown", "replace")
        self.assertEqual(other.list(), self.lib.list())

    def test_merge_import_upserts(self):
        dump = json.dumps({"prompts": [{"id": "starter-plan", "title": "Changed"}, {"id": "brand-new", "body": "x"}]})
        r = self.lib.import_data(dump, "json", "merge")
        self.assertEqual((r["added"], r["updated"], r["total"]), (1, 1, len(STARTERS) + 1))
        self.assertEqual(self.lib.get("starter-plan")["title"], "Changed")

    def test_bad_imports(self):
        for content, fmt in (("{not json", "json"), ('{"prompts": 3}', "json"),
                             ("<!-- pa-meta: {} -->\nno fence", "markdown"), ("x", "yaml")):
            with self.assertRaises(LibraryError):
                self.lib.import_data(content, fmt)

    def test_corrupt_store_is_reported(self):
        with open(self.path, "w") as handle:
            handle.write('{"nope": 1}')
        with self.assertRaises(LibraryError):
            Library(self.path)

    def test_env_store_path(self):
        old = os.environ.get("PROMPT_AMPLIFIER_STORE")
        os.environ["PROMPT_AMPLIFIER_STORE"] = "/tmp/x/lib.json"
        try:
            self.assertEqual(default_store_path(), "/tmp/x/lib.json")
        finally:
            if old is None:
                del os.environ["PROMPT_AMPLIFIER_STORE"]
            else:
                os.environ["PROMPT_AMPLIFIER_STORE"] = old

    def test_chips(self):
        labels = [c["label"] for c in CHIPS]
        for want in ("No fluff", "Ask 3 clarifying questions first", "Cite sources only", "Return as a table",
                     "Mark assumptions in [brackets]", "Include verification steps", "Keep under 200 words",
                     "Step-by-step reasoning"):
            self.assertIn(want, labels)
        self.assertEqual(len({c["id"] for c in CHIPS}), len(CHIPS))


class InteropTests(unittest.TestCase):
    """Python and Rust share one library file."""

    def test_python_and_rust_read_and_write_the_same_store(self):
        rust = require_rust(self)
        path = temp_store()
        lib = Library(path)
        rec = lib.add({"title": "From Python", "body": "Hello {{who}} ``` -->", "tags": ["py"], "folder": "Mixed"})
        out = subprocess.run([rust, "library", "list", "--json", "--store", path], capture_output=True, text=True, check=True)
        rows = json.loads(out.stdout)
        self.assertEqual(rows, [public(p) for p in lib.list()])
        subprocess.run([rust, "library", "add", "--title", "From Rust", "--body", "Hi", "--tags", "rs", "--store", path],
                       capture_output=True, check=True)
        lib2 = Library(path)
        self.assertEqual([p["title"] for p in lib2.list()][-2:], ["From Python", "From Rust"])
        for fmt in ("json", "markdown"):
            py_export = lib2.export_markdown() if fmt == "markdown" else None
            rs = subprocess.run([rust, "library", "export", "--format", fmt, "--store", path], capture_output=True,
                                text=True, check=True).stdout
            if py_export is not None:
                self.assertEqual(rs, py_export)
            other = Library(temp_store())
            other.import_data(rs, fmt, "replace")
            self.assertEqual(other.list(), lib2.list())
        self.assertEqual(Library(path).get(rec["id"])["body"], rec["body"])


if __name__ == "__main__":
    unittest.main()
