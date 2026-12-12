# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Prompt Amplifier: https://github.com/ZodiacDog/Prompt-Amplifier · contributor: Korg (AI assistant)
"""The optional AI hook against a real local OpenAI-compatible mock server (no network)."""

import json
import os
import subprocess
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from prompt_amplifier.ai_hook import AIHookError, ai_rewrite, build_request
from prompt_amplifier.analyzer import analyze

from .helpers import ROOT, require_rust


class MockLLM(BaseHTTPRequestHandler):
    seen: list = []
    status = 200
    reply: object = {"choices": [{"message": {"role": "assistant", "content": "  Rewritten: clear prompt.  "}}]}

    def log_message(self, *args):
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        MockLLM.seen.append({"path": self.path, "auth": self.headers.get("Authorization"), "body": json.loads(body)})
        data = json.dumps(MockLLM.reply).encode()
        self.send_response(MockLLM.status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class AIHookTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), MockLLM)
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.endpoint = f"http://127.0.0.1:{cls.port}/v1"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        MockLLM.seen = []
        MockLLM.status = 200
        MockLLM.reply = {"choices": [{"message": {"role": "assistant", "content": "  Rewritten: clear prompt.  "}}]}

    def test_rewrite_round_trip(self):
        a = analyze("Make it better")
        out = ai_rewrite("Make it better", a, self.endpoint, "llama3.1", api_key="sk-test")
        self.assertEqual(out, "Rewritten: clear prompt.")
        req = MockLLM.seen[0]
        self.assertEqual(req["path"], "/v1/chat/completions")
        self.assertEqual(req["auth"], "Bearer sk-test")
        self.assertEqual(req["body"]["model"], "llama3.1")
        self.assertEqual(req["body"]["temperature"], 0)
        self.assertIn("MISSING_GOAL", req["body"]["messages"][1]["content"])
        self.assertIn("Do not add new requirements", req["body"]["messages"][0]["content"])

    def test_errors_are_clean(self):
        a = analyze("x")
        MockLLM.status = 500
        with self.assertRaisesRegex(AIHookError, "HTTP 500"):
            ai_rewrite("x", a, self.endpoint, "m", api_key="")
        MockLLM.status = 200
        MockLLM.reply = {"nope": 1}
        with self.assertRaisesRegex(AIHookError, "choices"):
            ai_rewrite("x", a, self.endpoint, "m", api_key="")
        with self.assertRaisesRegex(AIHookError, "http"):
            ai_rewrite("x", a, "ftp://x", "m")
        with self.assertRaisesRegex(AIHookError, "could not reach"):
            ai_rewrite("x", a, "http://127.0.0.1:9/v1", "m", timeout=2)

    def test_build_request_is_off_the_shelf_openai_shape(self):
        body = build_request("p", analyze("p"), "m")
        self.assertEqual(set(body), {"model", "temperature", "stream", "messages"})

    def test_cli_ai_rewrite_python_and_rust(self):
        engines = [[sys.executable, "-m", "prompt_amplifier"]]
        try:
            engines.append([require_rust(self)])
        except unittest.SkipTest:
            pass
        for eng in engines:
            r = subprocess.run(eng + ["amplify", "Make it better", "--ai-rewrite", "--ai-endpoint", self.endpoint,
                                      "--ai-model", "tiny"], capture_output=True, text=True, cwd=ROOT,
                               env={**os.environ, "PROMPT_AMPLIFIER_AI_KEY": ""}, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout.strip(), "Rewritten: clear prompt.")
        self.assertEqual(len(MockLLM.seen), len(engines))
        self.assertEqual(MockLLM.seen[0]["body"], MockLLM.seen[-1]["body"])


if __name__ == "__main__":
    unittest.main()
