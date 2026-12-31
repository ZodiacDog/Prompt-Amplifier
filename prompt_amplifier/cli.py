# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Prompt Amplifier: https://github.com/ZodiacDog/Prompt-Amplifier · contributor: Korg (AI assistant)
"""prompt-amp: command-line interface (the Rust binary prompt-amp-rs has the same commands)."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from typing import Any

from . import analyzer
from .ai_hook import AIHookError, ai_rewrite
from .library import CHIPS, SORTS, Library, LibraryError, public, render_template


class InputError(Exception):
    """An input file could not be read; reported as a one-line error with exit code 2."""


def _read_file(path: str) -> str:
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read()
    except IsADirectoryError:
        raise InputError(f"{path} is a folder, not a prompt file") from None
    except FileNotFoundError:
        raise InputError(f"file not found: {path}") from None
    except UnicodeDecodeError:
        raise InputError(f"{path} is not valid UTF-8 text") from None
    except OSError as exc:
        raise InputError(f"cannot read {path}: {exc.strerror or exc}") from None


def _read_prompt(args: argparse.Namespace) -> str:
    if getattr(args, "file", None):
        return _read_file(args.file)
    if args.text:
        return " ".join(args.text)
    if not sys.stdin.isatty():
        return sys.stdin.read()
    raise SystemExit("give the prompt as an argument, with -f FILE, or on stdin")


def _answers(pairs: list[str] | None) -> dict[str, str]:
    out: dict[str, str] = {}
    for pair in pairs or []:
        code, sep, text = pair.partition("=")
        if not sep:
            raise SystemExit(f"--answer needs CODE=TEXT, got {pair!r}")
        out[code.strip().upper()] = text
    return out


def _print_json(data: Any) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False))


def _report(a: dict[str, Any], show_amplified: bool = True) -> None:
    print(f"Clarity {a['clarity_score']}/100 · {a['action'].replace('_', ' ').upper()} · task: {a['task']}")
    if a["suppressed_gaps"]:
        print(f"  (zero-nag: {len(a['suppressed_gaps'])} minor note(s) suppressed: {', '.join(a['suppressed_gaps'])})")
    for g in a["gaps"]:
        print(f"  [{g['severity']}] {g['code']}: {g['why']}")
        print(f"         fix: {g['fix']}")
    if a["questions"]:
        print("Questions:")
        for n, q in enumerate(a["questions"], 1):
            print(f"  {n}. {q['question']}" + (f"  -> {q['answer']}" if q["answer"] else ""))
    if show_amplified:
        print(f"\nAmplified ({a['format']}):" if a["changed"] else "\nPrompt is clear; passed through unchanged:")
        print(a["amplified"])


def cmd_analyze(args: argparse.Namespace) -> int:
    a = analyzer.analyze(_read_prompt(args), args.format, _answers(args.answer))
    if args.json:
        _print_json(a)
    else:
        _report(a)
    return 1 if args.fail_under is not None and a["clarity_score"] < args.fail_under else 0


def cmd_amplify(args: argparse.Namespace) -> int:
    prompt = _read_prompt(args)
    a = analyzer.analyze(prompt, args.format, _answers(args.answer))
    if args.ai_rewrite:
        if not args.ai_endpoint:
            raise SystemExit("--ai-rewrite needs --ai-endpoint (or PROMPT_AMPLIFIER_AI_ENDPOINT)")
        try:
            a["ai_rewrite"] = ai_rewrite(prompt, a, args.ai_endpoint, args.ai_model, args.ai_key)
        except AIHookError as exc:
            print(f"AI rewrite failed: {exc}", file=sys.stderr)
            return 2
    if args.json:
        _print_json(a)
    else:
        print(a.get("ai_rewrite") or a["amplified"])
    return 0


def cmd_coach(args: argparse.Namespace) -> int:
    prompt = _read_prompt(args)
    a = analyzer.analyze(prompt, args.format)
    _report(a, show_amplified=False)
    answers: dict[str, str] = {}
    interactive = sys.stdin.isatty()
    if a["questions"] and not (args.text or args.file) and not interactive:
        pass  # prompt came from stdin; nothing left to read answers from
    elif a["questions"]:
        print("\nAnswer each question (Enter to skip):")
        for q in a["questions"]:
            if interactive:
                reply = input(f"  {q['question']}\n  > ")
            else:
                line = sys.stdin.readline()
                reply = line.rstrip("\n")
                print(f"  {q['question']}\n  > {reply}")
            if reply.strip():
                answers[q["code"]] = reply
    final = analyzer.analyze(prompt, args.format, answers)
    if args.json:
        _print_json(final)
    else:
        print("\nPrompt is clear; passed through unchanged:" if not final["changed"] else f"\nAmplified ({final['format']}):")
        print(final["amplified"])
    return 0


def cmd_library(args: argparse.Namespace) -> int:
    lib = Library(args.store)
    op = args.op
    if op == "list":
        items = lib.list(args.query or "", args.folder or "", args.tag or "", args.sort, args.favorites)
        if args.json:
            _print_json([public(p) for p in items])
        else:
            for p in items:
                star = "*" if p["favorite"] else " "
                tags = f"  [{', '.join(p['tags'])}]" if p["tags"] else ""
                print(f"{star} {p['id']:<16} {p['folder']:<12} {p['title']}  (used {p['uses']}x){tags}")
            print(f"{len(items)} of {len(lib.prompts)} prompt(s) · {lib.path}")
    elif op == "add":
        body = args.body
        if args.file:
            body = _read_file(args.file)
        if body is None:
            if sys.stdin.isatty():
                raise SystemExit("give --body, --file, or the body on stdin")
            body = sys.stdin.read()
        rec = lib.add({"title": args.title, "body": body, "folder": args.folder or "General",
                       "tags": args.tags or "", "favorite": args.favorite, "format": args.format})
        _print_json(public(rec)) if args.json else print(f"added {rec['id']}: {rec['title']}")
    elif op == "show":
        rec = lib.get(args.id)
        values = dict(v.partition("=")[::2] for v in (args.var or []))
        if args.json:
            _print_json({**public(rec), "rendered": render_template(rec["body"], values)})
        else:
            print(f"# {rec['title']}  ({rec['folder']}; tags: {', '.join(rec['tags']) or '-'}; used {rec['uses']}x)")
            if public(rec)["variables"]:
                print(f"# variables: {', '.join(public(rec)['variables'])}")
            print(render_template(rec["body"], values))
    elif op == "delete":
        lib.delete(args.id)
        print(f"deleted {args.id}")
    elif op == "export":
        data = lib.export_markdown() if args.format == "markdown" else lib.export_json()
        if args.output:
            with open(args.output, "w", encoding="utf-8") as handle:
                handle.write(data)
            print(f"exported {len(lib.prompts)} prompt(s) to {args.output}")
        else:
            sys.stdout.write(data)
    elif op == "import":
        content = _read_file(args.path)
        fmt = args.format or ("markdown" if args.path.lower().endswith((".md", ".markdown")) else "json")
        result = lib.import_data(content, fmt, args.mode)
        _print_json(result) if args.json else print(
            f"imported {result['imported']} ({result['added']} new, {result['updated']} updated); {result['total']} total")
    return 0


def cmd_chips(args: argparse.Namespace) -> int:
    if args.json:
        _print_json(CHIPS)
    else:
        for c in CHIPS:
            print(f"{c['id']:<16} {c['label']:<34} {c['text']}")
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    from .server import serve
    serve(args.host, args.port, args.store, args.open)
    return 0


def cmd_batch(args: argparse.Namespace) -> int:
    """JSON Lines in ({prompt, format?, answers?} or a bare string), one analysis per line out."""
    for line in sys.stdin:
        if not line.strip():
            continue
        item = json.loads(line)
        if isinstance(item, str):
            item = {"prompt": item}
        res = analyzer.analyze(item.get("prompt", ""), item.get("format", "plain"), item.get("answers"))
        sys.stdout.write(json.dumps(res, ensure_ascii=False) + "\n")
    return 0


def cmd_bench(args: argparse.Namespace) -> int:
    """Time the analyzer over the prompts of an eval suite (same procedure as prompt-amp-rs bench)."""
    with open(args.suite, encoding="utf-8") as handle:
        suite = json.load(handle)
    prompts = [c["prompt"] for c in suite["cases"]]
    for p in prompts:  # warm-up
        analyzer.analyze(p)
    start = time.perf_counter()
    for _ in range(args.iterations):
        for p in prompts:
            analyzer.analyze(p)
    seconds = time.perf_counter() - start
    runs = args.iterations * len(prompts)
    _print_json({"engine": "python", "prompts": len(prompts), "iterations": args.iterations, "analyses": runs,
                 "seconds": round(seconds, 6), "analyses_per_sec": round(runs / seconds, 1),
                 "us_per_analysis": round(seconds / runs * 1e6, 2)})
    return 0


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--store", default=None, help="library file (default $PROMPT_AMPLIFIER_STORE or "
                        "~/.prompt-amplifier/library.json)")
    common.add_argument("--json", action="store_true", help="machine-readable JSON output")
    prompt_args = argparse.ArgumentParser(add_help=False)
    prompt_args.add_argument("text", nargs="*", help="the prompt (or use -f FILE / stdin)")
    prompt_args.add_argument("-f", "--file", help="read the prompt from a file")
    prompt_args.add_argument("--format", choices=analyzer.FORMATS, default="plain")

    parser = argparse.ArgumentParser(prog="prompt-amp", description="Prompt Amplifier: intent linter, fluency "
                                     "coach and prompt library for any AI/SI.")
    parser.add_argument("--version", action="version", version=f"prompt-amp {analyzer.VERSION} (python)")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("analyze", parents=[common, prompt_args], help="score a prompt and list real gaps")
    p.add_argument("--answer", action="append", metavar="CODE=TEXT", help="answer a clarifying question")
    p.add_argument("--fail-under", type=int, metavar="SCORE", help="exit 1 when the clarity score is below SCORE")
    p.set_defaults(func=cmd_analyze)

    p = sub.add_parser("amplify", parents=[common, prompt_args], help="print only the amplified prompt")
    p.add_argument("--answer", action="append", metavar="CODE=TEXT")
    p.add_argument("--ai-rewrite", action="store_true", help="also rewrite with an OpenAI-compatible model (opt-in)")
    p.add_argument("--ai-endpoint", default=os.environ.get("PROMPT_AMPLIFIER_AI_ENDPOINT"),
                   help="e.g. http://localhost:11434/v1 for Ollama")
    p.add_argument("--ai-model", default=os.environ.get("PROMPT_AMPLIFIER_AI_MODEL", "llama3.1"))
    p.add_argument("--ai-key", default=None, help="API key (default $PROMPT_AMPLIFIER_AI_KEY)")
    p.set_defaults(func=cmd_amplify)

    p = sub.add_parser("coach", parents=[common, prompt_args], help="interactive: answer the clarifying questions")
    p.set_defaults(func=cmd_coach)

    p = sub.add_parser("library", parents=[common], help="saved prompt library")
    lsub = p.add_subparsers(dest="op", required=True)
    q = lsub.add_parser("list", parents=[common])
    q.add_argument("--query", "-q")
    q.add_argument("--folder")
    q.add_argument("--tag")
    q.add_argument("--sort", choices=SORTS, default="custom")
    q.add_argument("--favorites", action="store_true")
    q = lsub.add_parser("add", parents=[common])
    q.add_argument("--title", required=True)
    q.add_argument("--body")
    q.add_argument("--file")
    q.add_argument("--folder")
    q.add_argument("--tags", help="comma-separated")
    q.add_argument("--favorite", action="store_true")
    q.add_argument("--format", choices=analyzer.FORMATS, default="plain")
    q = lsub.add_parser("show", parents=[common])
    q.add_argument("id")
    q.add_argument("--var", action="append", metavar="NAME=VALUE", help="fill a {{variable}}")
    q = lsub.add_parser("delete", parents=[common])
    q.add_argument("id")
    q = lsub.add_parser("export", parents=[common])
    q.add_argument("--format", choices=("json", "markdown"), default="json")
    q.add_argument("-o", "--output")
    q = lsub.add_parser("import", parents=[common])
    q.add_argument("path")
    q.add_argument("--format", choices=("json", "markdown"))
    q.add_argument("--mode", choices=("merge", "replace"), default="merge")
    p.set_defaults(func=cmd_library)

    p = sub.add_parser("chips", parents=[common], help="list the building-block chips")
    p.set_defaults(func=cmd_chips)

    p = sub.add_parser("serve", parents=[common], help="run the local web workbench")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--open", action="store_true", help="open the workbench in a browser")
    p.set_defaults(func=cmd_serve)

    p = sub.add_parser("batch", parents=[common], help="JSON Lines in, one analysis per line out")
    p.set_defaults(func=cmd_batch)

    p = sub.add_parser("bench", parents=[common], help="time the analyzer over an eval suite")
    p.add_argument("--suite", default="benchmarks/eval_suite.json")
    p.add_argument("--iterations", type=int, default=200)
    p.set_defaults(func=cmd_bench)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (LibraryError, InputError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except BrokenPipeError:
        return 0


if __name__ == "__main__":
    sys.exit(main())
