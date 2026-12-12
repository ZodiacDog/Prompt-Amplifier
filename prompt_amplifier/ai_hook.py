# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Prompt Amplifier: https://github.com/ZodiacDog/Prompt-Amplifier · contributor: Korg (AI assistant)
"""Optional, opt-in AI rewrite through any OpenAI-compatible chat endpoint.

Off by default. Works with Ollama (http://localhost:11434/v1), LM Studio, vLLM, llama.cpp
server, or a hosted OpenAI-compatible API. Uses only urllib from the standard library.
The deterministic analysis is always computed first; the model is asked to rewrite the
amplified prompt without adding requirements the user did not state.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

SYSTEM_PROMPT = (
    "You rewrite prompts so an AI model understands them exactly. Keep the user's intent, facts, "
    "voice and every requirement they stated. Do not add new requirements, personas or filler such "
    "as 'act as an expert'. Keep any [bracketed] placeholder that still needs the user's input. "
    "Return only the rewritten prompt, with no commentary."
)


class AIHookError(RuntimeError):
    """The endpoint could not be reached or returned something unusable."""


def build_request(prompt: str, analysis: dict[str, Any], model: str) -> dict[str, Any]:
    gaps = "; ".join(f"{g['code']}: {g['why']}" for g in analysis.get("gaps", [])) or "none"
    user = (f"Original prompt:\n{prompt}\n\nDeterministic analysis found these gaps: {gaps}\n\n"
            f"Amplified draft:\n{analysis.get('amplified', prompt)}\n\nRewrite the amplified draft.")
    return {"model": model, "temperature": 0, "stream": False,
            "messages": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}]}


def ai_rewrite(prompt: str, analysis: dict[str, Any], endpoint: str, model: str,
               api_key: str | None = None, timeout: float = 60.0) -> str:
    """POST to <endpoint>/chat/completions and return the rewritten prompt text."""
    if not endpoint.startswith(("http://", "https://")):
        raise AIHookError("endpoint must start with http:// or https://")
    url = endpoint.rstrip("/") + "/chat/completions"
    key = api_key if api_key is not None else os.environ.get("PROMPT_AMPLIFIER_AI_KEY", "")
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    data = json.dumps(build_request(prompt, analysis, model)).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - scheme checked above
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise AIHookError(f"endpoint returned HTTP {exc.code}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise AIHookError(f"could not reach {url}: {exc}") from None
    except json.JSONDecodeError:
        raise AIHookError("endpoint did not return JSON") from None
    try:
        text = body["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        raise AIHookError("response has no choices[0].message.content") from None
    if not isinstance(text, str) or not text.strip():
        raise AIHookError("endpoint returned an empty rewrite")
    return text.strip()
