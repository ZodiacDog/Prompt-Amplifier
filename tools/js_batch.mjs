// SPDX-License-Identifier: Apache-2.0
// Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
// Prompt Amplifier: https://github.com/ZodiacDog/Prompt-Amplifier · contributor: Korg (AI assistant)
//
// Run the browser demo's engine (docs/engine.js + docs/data.js) under Node, like "prompt-amp-rs batch":
// one JSON request per stdin line ({"prompt", "format"?, "answers"?}), one analysis per stdout line.
//   node tools/js_batch.mjs < requests.jsonl > analyses.jsonl
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import vm from "node:vm";

const docs = join(dirname(fileURLToPath(import.meta.url)), "..", "docs");
const sandbox = { console, URL, Response, crypto: globalThis.crypto };
sandbox.window = sandbox;
vm.createContext(sandbox);
for (const f of ["data.js", "engine.js"]) vm.runInContext(readFileSync(join(docs, f), "utf8"), sandbox, { filename: f });
const P = sandbox.PA_DATA;
const engine = sandbox.PromptAmplifierEngine.createAnalyzer(P.lexicon, P.version);

const input = readFileSync(0, "utf8");
const out = [];
for (const line of input.split("\n")) {
  if (!line.trim()) continue;
  const req = JSON.parse(line);
  out.push(JSON.stringify(engine.analyze(req.prompt ?? "", req.format ?? "plain", req.answers ?? null)));
}
process.stdout.write(out.join("\n") + (out.length ? "\n" : ""));
