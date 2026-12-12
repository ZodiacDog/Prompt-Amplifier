# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Prompt Amplifier: https://github.com/ZodiacDog/Prompt-Amplifier · contributor: Korg (AI assistant)
"""HTTP API integration tests, run against the Python server and (when built) the Rust server."""

import http.client
import json
import socket
import threading
import unittest

from prompt_amplifier.server import host_allowed, make_server

from .helpers import require_rust, start_rust_server, temp_store


class Client:
    def __init__(self, port):
        self.port = port

    def call(self, method, path, body=None, ctype="application/json", host=None, raw=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {}
        data = raw
        if body is not None:
            data = json.dumps(body).encode()
        if data is not None:
            headers["Content-Type"] = ctype
        if host:
            conn.putrequest(method, path, skip_host=True)
            conn.putheader("Host", host)
            for k, v in headers.items():
                conn.putheader(k, v)
            conn.putheader("Content-Length", str(len(data or b"")))
            conn.endheaders(data)
        else:
            conn.request(method, path, body=data, headers=headers)
        resp = conn.getresponse()
        payload = resp.read()
        conn.close()
        ctype_out = resp.getheader("Content-Type") or ""
        parsed = json.loads(payload) if "json" in ctype_out and payload else payload.decode("utf-8", "replace")
        return resp.status, parsed, dict(resp.getheaders())


class ApiContract:
    """Mixed into one TestCase per engine; self.client and self.engine are set in setUpClass."""

    def test_health(self):
        status, body, headers = self.client.call("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(body, {"status": "ok", "engine": self.engine, "version": "1.1.0"})
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        self.assertIn("default-src 'self'", headers["Content-Security-Policy"])

    def test_static_workbench(self):
        status, html, headers = self.client.call("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("Pre-Write Workbench", html)
        for asset, kind in (("/app.js", "javascript"), ("/style.css", "css"), ("/favicon.svg", "svg")):
            s, _, h = self.client.call("GET", asset)
            self.assertEqual(s, 200)
            self.assertIn(kind, h["Content-Type"])
        self.assertEqual(self.client.call("GET", "/../../etc/passwd")[0], 404)
        self.assertEqual(self.client.call("GET", "/%2e%2e/server.py")[0], 404)

    def test_analyze(self):
        status, a, _ = self.client.call("POST", "/api/analyze", {"prompt": "Make it better", "format": "markdown",
                                                                  "answers": {"MISSING_GOAL": "a 3-line summary"}})
        self.assertEqual(status, 200)
        self.assertEqual(a["action"], "amplify")
        self.assertIn("## Specific result\na 3-line summary", a["amplified"])
        self.assertEqual(self.client.call("POST", "/api/analyze", {"prompt": 5})[0], 400)
        self.assertEqual(self.client.call("POST", "/api/analyze", {"prompt": "x", "format": "pdf"})[0], 400)
        self.assertEqual(self.client.call("POST", "/api/analyze", {"prompt": "x", "answers": [1]})[0], 400)
        self.assertEqual(self.client.call("POST", "/api/analyze", raw=b"{bad")[0], 400)

    def test_csrf_and_rebinding_guards(self):
        self.assertEqual(self.client.call("POST", "/api/analyze", {"prompt": "x"}, ctype="text/plain")[0], 415)
        self.assertEqual(self.client.call("POST", "/api/library", {"title": "x"}, ctype="application/x-www-form-urlencoded")[0], 415)
        self.assertEqual(self.client.call("GET", "/api/health", host="attacker.example:8765")[0], 403)
        self.assertEqual(self.client.call("GET", "/api/health", host="localhost:1234")[0], 200)

    def test_body_limit(self):
        # Announce a 3 MB body; the server must refuse before reading it.
        with socket.create_connection(("127.0.0.1", self.client.port), timeout=10) as sock:
            sock.sendall(b"POST /api/analyze HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\n"
                         b"Content-Length: 3000000\r\n\r\n")
            reply = sock.recv(4096).decode("latin-1")
        self.assertTrue(reply.startswith("HTTP/1.") and " 413 " in reply.split("\r\n")[0], reply[:80])

    def test_chips(self):
        status, body, _ = self.client.call("GET", "/api/chips")
        self.assertEqual(status, 200)
        self.assertGreaterEqual(len(body["chips"]), 8)

    def test_library_lifecycle(self):
        status, listing, _ = self.client.call("GET", "/api/library")
        self.assertEqual(status, 200)
        self.assertEqual(listing["total"], 5)
        self.assertIn("Starters", listing["folders"])
        status, rec, _ = self.client.call("POST", "/api/library", {"title": "API", "body": "Explain {{topic}}",
                                                                    "folder": "Work", "tags": ["x"]})
        self.assertEqual(status, 201)
        self.assertEqual(rec["variables"], ["topic"])
        pid = rec["id"]
        self.assertEqual(self.client.call("GET", f"/api/library/{pid}")[1]["title"], "API")
        s, upd, _ = self.client.call("PATCH", f"/api/library/{pid}", {"favorite": True})
        self.assertTrue(upd["favorite"])
        s, upd, _ = self.client.call("PUT", f"/api/library/{pid}", {"title": "API 2"})
        self.assertEqual(upd["title"], "API 2")
        self.assertEqual(self.client.call("PUT", f"/api/library/{pid}", {"nope": 1})[0], 400)
        self.assertEqual(self.client.call("POST", f"/api/library/{pid}/use", {})[1]["uses"], 1)
        s, dup, _ = self.client.call("POST", f"/api/library/{pid}/duplicate", {})
        self.assertEqual((s, dup["title"]), (201, "API 2 (copy)"))
        s, found, _ = self.client.call("GET", "/api/library?q=api&sort=title&favorites=1")
        self.assertEqual([p["id"] for p in found["prompts"]], [pid, dup["id"]])  # the copy keeps the star
        s, found, _ = self.client.call("GET", "/api/library?folder=Work&sort=most_used")
        self.assertEqual([p["id"] for p in found["prompts"]], [pid, dup["id"]])
        s, order, _ = self.client.call("POST", "/api/library/reorder", {"ids": [dup["id"], pid]})
        self.assertEqual([p["id"] for p in order["prompts"]][:2], [dup["id"], pid])
        self.assertEqual(self.client.call("POST", "/api/library/reorder", {"ids": ["ghost"]})[0], 400)
        self.assertEqual(self.client.call("GET", "/api/library?sort=random")[0], 400)
        self.assertEqual(self.client.call("DELETE", f"/api/library/{pid}")[1], {"deleted": pid})
        self.assertEqual(self.client.call("GET", f"/api/library/{pid}")[0], 404)
        self.assertEqual(self.client.call("DELETE", f"/api/library/{pid}")[0], 404)

    def test_export_import(self):
        s, md, headers = self.client.call("GET", "/api/export?format=markdown")
        self.assertEqual(s, 200)
        self.assertIn("attachment", headers["Content-Disposition"])
        s, js, _ = self.client.call("GET", "/api/export?format=json")
        self.assertEqual(js["format"], "prompt-amplifier-library")
        s, result, _ = self.client.call("POST", "/api/import", {"content": md, "format": "markdown", "mode": "replace"})
        self.assertEqual((s, result["imported"]), (200, len(js["prompts"])))
        self.assertEqual(self.client.call("POST", "/api/import", {"content": "{", "format": "json"})[0], 400)
        self.assertEqual(self.client.call("GET", "/api/export?format=pdf")[0], 400)

    def test_unknown_routes(self):
        self.assertEqual(self.client.call("GET", "/api/nope")[0], 404)
        self.assertEqual(self.client.call("DELETE", "/")[0], 405)


class PythonServerTests(ApiContract, unittest.TestCase):
    engine = "python"

    @classmethod
    def setUpClass(cls):
        cls.server = make_server("127.0.0.1", 0, temp_store())
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.client = Client(cls.server.server_address[1])

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def test_host_allowed_helper(self):
        self.assertTrue(host_allowed("127.0.0.1:8765", "127.0.0.1"))
        self.assertTrue(host_allowed("[::1]:8765", "127.0.0.1"))
        self.assertFalse(host_allowed("evil.test", "127.0.0.1"))
        self.assertFalse(host_allowed(None, "127.0.0.1"))
        self.assertTrue(host_allowed("anything", "0.0.0.0"))


class RustServerTests(ApiContract, unittest.TestCase):
    engine = "rust"

    @classmethod
    def setUpClass(cls):
        cls.proc = None

    def setUp(self):
        if RustServerTests.proc is None:
            binary = require_rust(self)
            RustServerTests.proc, port = start_rust_server(binary, temp_store())
            RustServerTests.client = Client(port)

    @classmethod
    def tearDownClass(cls):
        if cls.proc is not None:
            cls.proc.terminate()
            cls.proc.wait(timeout=10)


if __name__ == "__main__":
    unittest.main()
