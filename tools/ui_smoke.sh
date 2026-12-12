#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Prompt Amplifier UI smoke test: start one engine's server on a throwaway library, add three
# prompts, then drive the workbench in headless Chrome with tools/ui_smoke.mjs.
#
#   tools/ui_smoke.sh python|rust|static|static-file [screenshot.png]
# "static" serves docs/ (the zero-install demo) under /Prompt-Amplifier/ the way GitHub Pages does;
# "static-file" opens docs/index.html straight from disk (file://). Neither starts an engine server.
# Needs Node 22+, Chrome/Chromium (CHROME=/path), curl and python3. The Rust engine is taken from
# $PROMPT_AMP_RS or rust/target/release/prompt-amp-rs.
set -u
cd "$(dirname "$0")/.."
ENGINE="python"; [ $# -ge 1 ] && ENGINE="$1"
SHOT=""; [ $# -ge 2 ] && SHOT="$2"
if [ "$ENGINE" = static-file ]; then
  exec node tools/ui_smoke.mjs --static --page "file://$PWD/docs/index.html"
fi
if [ "$ENGINE" = static ]; then
  TMP="$(mktemp -d)"
  ln -s "$PWD/docs" "$TMP/Prompt-Amplifier"
  python3 -m http.server 18793 --bind 127.0.0.1 --directory "$TMP" >"$TMP/server.log" 2>&1 &
  SP=$!
  trap 'kill $SP 2>/dev/null; wait $SP 2>/dev/null; rm -rf "$TMP"' EXIT
  for _ in $(seq 100); do curl -s -o /dev/null "http://127.0.0.1:18793/Prompt-Amplifier/" && break; sleep 0.1; done
  if [ -n "$SHOT" ]; then
    node tools/ui_smoke.mjs --static --page "http://127.0.0.1:18793/Prompt-Amplifier/" --screenshot "$SHOT"
  else
    node tools/ui_smoke.mjs --static --page "http://127.0.0.1:18793/Prompt-Amplifier/"
  fi
  exit $?
fi
RUST_BIN="rust/target/release/prompt-amp-rs"; [ -n "$(printenv PROMPT_AMP_RS)" ] && RUST_BIN="$(printenv PROMPT_AMP_RS)"
PORT=18791; [ "$ENGINE" = rust ] && PORT=18792
TMP="$(mktemp -d)"
STORE="$TMP/library.json"
if [ "$ENGINE" = rust ]; then
  "$RUST_BIN" serve --port "$PORT" --store "$STORE" >"$TMP/server.log" 2>&1 &
else
  python3 -m prompt_amplifier serve --port "$PORT" --store "$STORE" >"$TMP/server.log" 2>&1 &
fi
SP=$!
trap 'kill $SP 2>/dev/null; wait $SP 2>/dev/null; rm -rf "$TMP"' EXIT
for _ in $(seq 100); do curl -s -o /dev/null "http://127.0.0.1:$PORT/api/health" && break; sleep 0.1; done
post() { curl -s -X POST -H 'Content-Type: application/json' -d "$1" "http://127.0.0.1:$PORT/api/library"; }
DEMO=$(post '{"title":"Remote work blog post","folder":"Blog","tags":["writing","draft","blog"],"body":"Write a blog post about remote work for my team. Keep it brief but comprehensive, and make it more engaging."}' \
  | python3 -c "import json,sys; print(json.load(sys.stdin)['id'])") || { cat "$TMP/server.log"; exit 2; }
post '{"title":"Weekly status update","folder":"Work","tags":["team"],"favorite":true,"body":"Summarize these notes into a weekly status update for my manager as 5 bullet points: {{notes}}"}' >/dev/null
post '{"title":"Bug triage","folder":"Work","tags":["code"],"body":"Read the stack trace below and list the 3 most likely causes, each with a check I can run to confirm it.\n\n{{trace}}"}' >/dev/null
if [ -n "$SHOT" ]; then
  node tools/ui_smoke.mjs --url "http://127.0.0.1:$PORT" --open "$DEMO" --screenshot "$SHOT"
else
  node tools/ui_smoke.mjs --url "http://127.0.0.1:$PORT" --open "$DEMO"
fi
