# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Prompt Amplifier: https://github.com/ZodiacDog/Prompt-Amplifier · contributor: Korg (AI assistant)
"""Local web workbench and JSON API on the standard library's ThreadingHTTPServer.

Endpoints (all JSON unless noted):
  GET  /api/health                      engine, version
  POST /api/analyze                     {prompt, format?, answers?}
  GET  /api/chips                       building-block chips
  GET  /api/library?q=&folder=&tag=&sort=&favorites=1
  POST /api/library                     create
  GET|PUT|PATCH|DELETE /api/library/<id>
  POST /api/library/<id>/duplicate      copy a prompt
  POST /api/library/<id>/use            count one use
  POST /api/library/reorder             {ids: [...]}
  GET  /api/export?format=json|markdown (file download)
  POST /api/import                      {content, format: json|markdown, mode: merge|replace}

Safety: binds 127.0.0.1 by default; when bound to a loopback address it only answers requests
whose Host header is a loopback name (blocks DNS rebinding); every POST/PUT/PATCH must be
Content-Type: application/json (a cross-site form cannot send that without a CORS preflight,
which this server never grants); request bodies are capped at 2 MB.
"""

from __future__ import annotations

import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from . import analyzer
from .library import CHIPS, Library, LibraryError, public

WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
MAX_BODY = 2 * 1024 * 1024
LOOPBACK = {"127.0.0.1", "localhost", "::1"}
CONTENT_TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
                 ".js": "text/javascript; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png",
                 ".ico": "image/x-icon", ".json": "application/json"}
CSP = "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; connect-src 'self'"


class ApiError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


def host_allowed(host_header: str | None, bound_host: str) -> bool:
    """On a loopback bind, accept only loopback Host names (with any port)."""
    if bound_host not in LOOPBACK:
        return True
    if not host_header:
        return False
    host = host_header.strip()
    if host.startswith("["):
        name = host[1:host.find("]")] if "]" in host else host
    else:
        name = host.rsplit(":", 1)[0] if host.count(":") == 1 else host
    return name.lower() in LOOPBACK


def make_handler(store: str, lock: threading.Lock, bound_host: str) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "PromptAmplifier/" + analyzer.VERSION
        sys_version = ""

        def log_message(self, fmt: str, *args: Any) -> None:  # quiet by default
            if os.environ.get("PROMPT_AMPLIFIER_LOG"):
                super().log_message(fmt, *args)

        # ── plumbing ──
        def _send(self, status: int, body: bytes, ctype: str, extra: dict[str, str] | None = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", CSP)
            self.send_header("Referrer-Policy", "no-referrer")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _json(self, status: int, payload: Any) -> None:
            self._send(status, json.dumps(payload, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def _body(self) -> Any:
            ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if ctype != "application/json":
                raise ApiError(415, "Content-Type must be application/json")
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                raise ApiError(400, "bad Content-Length") from None
            if length > MAX_BODY:
                raise ApiError(413, "request body too large")
            raw = self.rfile.read(length) if length else b""
            if not raw:
                return {}
            try:
                return json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                raise ApiError(400, "body is not valid JSON") from None

        def _dispatch(self) -> None:
            if not host_allowed(self.headers.get("Host"), bound_host):
                self._json(403, {"error": "Host header not allowed"})
                return
            try:
                url = urlparse(self.path)
                if url.path.startswith("/api/"):
                    self._api(url.path, parse_qs(url.query))
                elif self.command in ("GET", "HEAD"):
                    self._static(url.path)
                else:
                    raise ApiError(405, "method not allowed")
            except ApiError as exc:
                self._json(exc.status, {"error": str(exc)})
            except LibraryError as exc:
                status = 404 if str(exc).startswith("no prompt with id") else 400
                self._json(status, {"error": str(exc)})

        do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = _dispatch

        def _static(self, path: str) -> None:
            name = "index.html" if path in ("/", "") else unquote(path).lstrip("/")
            full = os.path.realpath(os.path.join(WEB_DIR, name))
            if not full.startswith(os.path.realpath(WEB_DIR) + os.sep) or not os.path.isfile(full):
                raise ApiError(404, "not found")
            with open(full, "rb") as handle:
                data = handle.read()
            self._send(200, data, CONTENT_TYPES.get(os.path.splitext(full)[1], "application/octet-stream"))

        # ── API ──
        def _api(self, path: str, query: dict[str, list[str]]) -> None:
            method = self.command
            q = {k: v[0] for k, v in query.items()}
            parts = [unquote(p) for p in path.split("/")[2:] if p]
            if parts == ["health"] and method in ("GET", "HEAD"):
                self._json(200, {"status": "ok", "engine": "python", "version": analyzer.VERSION})
            elif parts == ["analyze"] and method == "POST":
                body = self._body()
                prompt = body.get("prompt", "") if isinstance(body, dict) else None
                if not isinstance(prompt, str):
                    raise ApiError(400, "prompt must be a string")
                answers = body.get("answers") or {}
                if not isinstance(answers, dict):
                    raise ApiError(400, "answers must be an object")
                fmt = body.get("format", "plain")
                if fmt not in analyzer.FORMATS:
                    raise ApiError(400, "format must be plain, markdown, xml or scrawl")
                self._json(200, analyzer.analyze(prompt, fmt, answers))
            elif parts == ["chips"] and method == "GET":
                self._json(200, {"chips": CHIPS})
            elif parts == ["export"] and method == "GET":
                fmt = q.get("format", "json")
                with lock:
                    lib = Library(store)
                if fmt == "json":
                    data, ctype, name = lib.export_json(), "application/json; charset=utf-8", "prompt-library.json"
                elif fmt in ("markdown", "md"):
                    data, ctype, name = lib.export_markdown(), "text/markdown; charset=utf-8", "prompt-library.md"
                else:
                    raise ApiError(400, "format must be json or markdown")
                self._send(200, data.encode("utf-8"), ctype, {"Content-Disposition": f'attachment; filename="{name}"'})
            elif parts == ["import"] and method == "POST":
                body = self._body()
                if not isinstance(body, dict) or not isinstance(body.get("content"), str):
                    raise ApiError(400, "content must be a string")
                with lock:
                    result = Library(store).import_data(body["content"], body.get("format", "json"),
                                                        body.get("mode", "merge"))
                self._json(200, result)
            elif parts and parts[0] == "library":
                self._library(method, parts[1:], q)
            else:
                raise ApiError(404, "unknown endpoint")

        def _library(self, method: str, rest: list[str], q: dict[str, str]) -> None:
            with lock:
                lib = Library(store)
                if not rest and method == "GET":
                    items = lib.list(q.get("q", ""), q.get("folder", ""), q.get("tag", ""), q.get("sort", "custom"),
                                     q.get("favorites", "") in ("1", "true"))
                    self._json(200, {"prompts": [public(p) for p in items], "folders": lib.folders(),
                                     "tags": lib.tags(), "total": len(lib.prompts), "store": lib.path})
                elif not rest and method == "POST":
                    body = self._body()
                    if not isinstance(body, dict):
                        raise ApiError(400, "body must be an object")
                    self._json(201, public(lib.add(body)))
                elif rest == ["reorder"] and method == "POST":
                    body = self._body()
                    ids = body.get("ids") if isinstance(body, dict) else None
                    self._json(200, {"prompts": [public(p) for p in lib.reorder(ids)]})
                elif len(rest) == 1 and method == "GET":
                    self._json(200, public(lib.get(rest[0])))
                elif len(rest) == 1 and method in ("PUT", "PATCH"):
                    body = self._body()
                    if not isinstance(body, dict):
                        raise ApiError(400, "body must be an object")
                    self._json(200, public(lib.update(rest[0], body)))
                elif len(rest) == 1 and method == "DELETE":
                    lib.delete(rest[0])
                    self._json(200, {"deleted": rest[0]})
                elif len(rest) == 2 and rest[1] == "duplicate" and method == "POST":
                    self._body()
                    self._json(201, public(lib.duplicate(rest[0])))
                elif len(rest) == 2 and rest[1] == "use" and method == "POST":
                    self._body()
                    self._json(200, public(lib.record_use(rest[0])))
                else:
                    raise ApiError(404 if method in ("GET", "POST") else 405, "unknown library endpoint")

    return Handler


def make_server(host: str = "127.0.0.1", port: int = 8765, store: str | None = None) -> ThreadingHTTPServer:
    lib_path = Library(store).path  # creates/seeds the store and fails fast on a bad file
    server = ThreadingHTTPServer((host, port), make_handler(lib_path, threading.Lock(), host))
    server.daemon_threads = True
    return server


def serve(host: str = "127.0.0.1", port: int = 8765, store: str | None = None, open_browser: bool = False) -> None:
    server = make_server(host, port, store)
    url = f"http://{'127.0.0.1' if host in ('0.0.0.0', '') else host}:{server.server_address[1]}/"
    print(f"Prompt Amplifier workbench (Python engine) on {url}  (Ctrl+C to stop)", flush=True)
    if open_browser:
        import webbrowser
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
