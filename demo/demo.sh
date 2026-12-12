#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Prompt Amplifier CLI demo. Builds the Rust engine first when cargo is available and it is not built
# yet (pass --no-build first to skip that), then runs demo/run_demo.py with the other arguments.
#   demo/demo.sh [--no-build] [--pause] [--serve]
set -eu
cd "$(dirname "$0")/.."
BUILD=1
if [ "$#" -ge 1 ] && [ "$1" = "--no-build" ]; then BUILD=0; shift; fi
if [ "$BUILD" = 1 ] && [ ! -x rust/target/release/prompt-amp-rs ] && command -v cargo >/dev/null 2>&1; then
  echo "Building the Rust engine (one time, about a minute)..."
  cargo build --release --quiet --manifest-path rust/Cargo.toml
fi
exec python3 demo/run_demo.py "$@"
