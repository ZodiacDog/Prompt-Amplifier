# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Prompt Amplifier: https://github.com/ZodiacDog/Prompt-Amplifier · contributor: Korg (AI assistant)
"""Shared test helpers: locate the Rust binary and rosetta, temp stores, a local server."""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def rust_binary() -> str | None:
    env = os.environ.get("PROMPT_AMP_RS")
    candidates = [env] if env else []
    candidates += [os.path.join(ROOT, "rust", "target", kind, "prompt-amp-rs") for kind in ("release", "debug")]
    for c in candidates:
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return None


def rosetta_binary() -> str | None:
    env = os.environ.get("ROSETTA")
    if env and os.path.isfile(env):
        return env
    return shutil.which("rosetta")


def require_rust(test: unittest.TestCase) -> str:
    binary = rust_binary()
    if binary is None:
        if os.environ.get("PROMPT_AMP_REQUIRE_RUST"):
            test.fail("PROMPT_AMP_REQUIRE_RUST is set but prompt-amp-rs was not found")
        test.skipTest("prompt-amp-rs not built (cargo build --release in rust/)")
    return binary


def require_rosetta(test: unittest.TestCase) -> str:
    binary = rosetta_binary()
    if binary is None:
        if os.environ.get("PROMPT_AMP_REQUIRE_ROSETTA"):
            test.fail("PROMPT_AMP_REQUIRE_ROSETTA is set but rosetta was not found")
        test.skipTest("rosetta 1.4.0 not installed")
    return binary


def temp_store() -> str:
    return os.path.join(tempfile.mkdtemp(prefix="pa-test-"), "library.json")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_for_port(port: int, timeout: float = 10.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return
        except OSError:
            time.sleep(0.05)
    raise RuntimeError(f"server on port {port} did not start")


def start_rust_server(binary: str, store: str) -> tuple[subprocess.Popen, int]:
    port = free_port()
    proc = subprocess.Popen([binary, "serve", "--port", str(port), "--store", store],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    wait_for_port(port)
    return proc, port
