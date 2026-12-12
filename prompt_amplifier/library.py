# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Prompt Amplifier: https://github.com/ZodiacDog/Prompt-Amplifier · contributor: Korg (AI assistant)
"""Persistent local JSON prompt library.

One JSON file (default ~/.prompt-amplifier/library.json, or $PROMPT_AMPLIFIER_STORE, or --store)
holds every saved prompt. The Rust engine (rust/src/library.rs) reads and writes the same file
format, so both CLIs and both servers can share one library.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import uuid
from datetime import datetime, timezone
from typing import Any

_DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
STORE_VERSION = 1
SORTS = ("custom", "recent", "most_used", "title", "folder")
FORMATS = ("plain", "markdown", "xml", "scrawl")
MAX_BODY = 200_000
MAX_TITLE = 200
_VAR = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")
META_PREFIX = "<!-- pa-meta: "


class LibraryError(ValueError):
    """A bad request to the library (unknown id, invalid field)."""


def _load_data(name: str) -> Any:
    with open(os.path.join(_DATA, name), encoding="utf-8") as handle:
        return json.load(handle)


CHIPS: list[dict[str, str]] = _load_data("chips.json")
STARTERS: list[dict[str, Any]] = _load_data("starters.json")


def default_store_path() -> str:
    env = os.environ.get("PROMPT_AMPLIFIER_STORE")
    if env:
        return env
    return os.path.join(os.path.expanduser("~"), ".prompt-amplifier", "library.json")


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def ascii_lower(text: str) -> str:
    return "".join(chr(ord(c) + 32) if "A" <= c <= "Z" else c for c in text)


def variables(body: str) -> list[str]:
    """{{slot}} names in order of first appearance."""
    seen: list[str] = []
    for match in _VAR.finditer(body):
        if match.group(1) not in seen:
            seen.append(match.group(1))
    return seen


def render_template(body: str, values: dict[str, str]) -> str:
    """Fill {{slot}}s; slots without a (non-empty) value are left as they are."""
    def sub(match: re.Match) -> str:
        value = values.get(match.group(1))
        return value if isinstance(value, str) and value != "" else match.group(0)
    return _VAR.sub(sub, body)


def _clean_tags(tags: Any) -> list[str]:
    if isinstance(tags, str):
        tags = tags.split(",")
    if not isinstance(tags, list):
        raise LibraryError("tags must be a list of strings or a comma-separated string")
    out: list[str] = []
    for tag in tags:
        if not isinstance(tag, str):
            raise LibraryError("tags must be strings")
        tag = " ".join(tag.split())
        if tag and tag not in out:
            out.append(tag[:50])
    return out


def _clean_title(title: Any) -> str:
    if not isinstance(title, str):
        raise LibraryError("title must be a string")
    title = " ".join(title.split())[:MAX_TITLE]
    return title or "Untitled"


def sanitize(raw: dict[str, Any], *, now: str, order: int) -> dict[str, Any]:
    """Validate and normalize one prompt record (used for add and import)."""
    if not isinstance(raw, dict):
        raise LibraryError("a prompt must be a JSON object")
    body = raw.get("body", "")
    if not isinstance(body, str):
        raise LibraryError("body must be a string")
    if len(body) > MAX_BODY:
        raise LibraryError(f"body is longer than {MAX_BODY} characters")
    folder = raw.get("folder") or "General"
    if not isinstance(folder, str):
        raise LibraryError("folder must be a string")
    fmt = raw.get("format") or "plain"
    if fmt not in FORMATS:
        raise LibraryError(f"format must be one of {', '.join(FORMATS)}")
    uses = raw.get("uses", 0)
    rid = raw.get("id") or new_id()
    if not isinstance(rid, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", rid):
        raise LibraryError("id must be 1-64 letters, digits, '-' or '_'")
    record_order = raw.get("order", order)
    return {
        "id": rid,
        "title": _clean_title(raw.get("title", "Untitled")),
        "body": body,
        "folder": " ".join(folder.split())[:80] or "General",
        "tags": _clean_tags(raw.get("tags", [])),
        "favorite": bool(raw.get("favorite", False)),
        "uses": uses if isinstance(uses, int) and not isinstance(uses, bool) and uses >= 0 else 0,
        "order": record_order if isinstance(record_order, int) and not isinstance(record_order, bool) else order,
        "format": fmt,
        "created_at": raw.get("created_at") if isinstance(raw.get("created_at"), str) else now,
        "updated_at": raw.get("updated_at") if isinstance(raw.get("updated_at"), str) else now,
    }


def public(record: dict[str, Any]) -> dict[str, Any]:
    """A record plus its derived {{variables}}."""
    return {**record, "variables": variables(record["body"])}


class Library:
    """A JSON-file prompt library. Each instance reads the file once; writes are atomic."""

    def __init__(self, path: str | None = None) -> None:
        self.path = os.path.abspath(path or default_store_path())
        self.prompts: list[dict[str, Any]] = []
        if os.path.exists(self.path):
            with open(self.path, encoding="utf-8") as handle:
                data = json.load(handle)
            if not isinstance(data, dict) or not isinstance(data.get("prompts"), list):
                raise LibraryError(f"{self.path} is not a Prompt Amplifier library")
            self.prompts = [sanitize(p, now=now_iso(), order=i) for i, p in enumerate(data["prompts"])]
        else:
            stamp = now_iso()
            self.prompts = [sanitize({**s, "order": i}, now=stamp, order=i) for i, s in enumerate(STARTERS)]
            self.save()

    # ── persistence ──
    def save(self) -> None:
        directory = os.path.dirname(self.path)
        os.makedirs(directory, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".library-", suffix=".json", dir=directory)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump({"version": STORE_VERSION, "prompts": self.prompts}, handle, indent=2, ensure_ascii=False)
                handle.write("\n")
            os.replace(tmp, self.path)
        except BaseException:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise

    # ── queries ──
    def _index(self, pid: str) -> int:
        for i, p in enumerate(self.prompts):
            if p["id"] == pid:
                return i
        raise LibraryError(f"no prompt with id {pid!r}")

    def get(self, pid: str) -> dict[str, Any]:
        return self.prompts[self._index(pid)]

    def folders(self) -> list[str]:
        return sorted({p["folder"] for p in self.prompts}, key=lambda f: (ascii_lower(f), f))

    def tags(self) -> list[str]:
        return sorted({t for p in self.prompts for t in p["tags"]}, key=lambda t: (ascii_lower(t), t))

    def list(self, query: str = "", folder: str = "", tag: str = "", sort: str = "custom",
             favorites_only: bool = False) -> list[dict[str, Any]]:
        if sort not in SORTS:
            raise LibraryError(f"sort must be one of {', '.join(SORTS)}")
        q = ascii_lower(query.strip())
        tag_l = ascii_lower(tag.strip())
        items = []
        for p in self.prompts:
            if folder and p["folder"] != folder:
                continue
            if favorites_only and not p["favorite"]:
                continue
            if tag_l and tag_l not in [ascii_lower(t) for t in p["tags"]]:
                continue
            if q and not (q in ascii_lower(p["title"]) or q in ascii_lower(p["body"])
                          or any(q in ascii_lower(t) for t in p["tags"])):
                continue
            items.append(p)
        keys = {
            "custom": lambda p: (p["order"], p["created_at"], p["id"]),
            "title": lambda p: (ascii_lower(p["title"]), p["id"]),
            "folder": lambda p: (ascii_lower(p["folder"]), p["order"], p["id"]),
            "most_used": lambda p: (-p["uses"], ascii_lower(p["title"]), p["id"]),
        }
        if sort == "recent":
            items.sort(key=lambda p: p["id"])
            items.sort(key=lambda p: p["updated_at"], reverse=True)
        else:
            items.sort(key=keys[sort])
        return items

    # ── changes ──
    def add(self, fields: dict[str, Any]) -> dict[str, Any]:
        stamp = now_iso()
        next_order = max((p["order"] for p in self.prompts), default=-1) + 1
        raw = {k: v for k, v in fields.items() if k not in ("id", "uses", "order", "created_at", "updated_at")}
        record = sanitize(raw, now=stamp, order=next_order)
        while any(p["id"] == record["id"] for p in self.prompts):
            record["id"] = new_id()
        self.prompts.append(record)
        self.save()
        return record

    def update(self, pid: str, fields: dict[str, Any]) -> dict[str, Any]:
        i = self._index(pid)
        allowed = {"title", "body", "folder", "tags", "favorite", "format"}
        unknown = set(fields) - allowed - {"id", "variables", "uses", "order", "created_at", "updated_at"}
        if unknown:
            raise LibraryError(f"unknown field(s): {', '.join(sorted(unknown))}")
        merged = {**self.prompts[i], **{k: v for k, v in fields.items() if k in allowed}}
        record = sanitize(merged, now=now_iso(), order=self.prompts[i]["order"])
        record["updated_at"] = now_iso()
        self.prompts[i] = record
        self.save()
        return record

    def delete(self, pid: str) -> None:
        del self.prompts[self._index(pid)]
        self.save()

    def duplicate(self, pid: str) -> dict[str, Any]:
        src = self.get(pid)
        return self.add({**src, "title": (src["title"] + " (copy)")[:MAX_TITLE]})

    def record_use(self, pid: str) -> dict[str, Any]:
        i = self._index(pid)
        self.prompts[i]["uses"] += 1
        self.save()
        return self.prompts[i]

    def reorder(self, ids: list[str]) -> list[dict[str, Any]]:
        """Give the listed ids orders 0..n-1 in that sequence; unlisted prompts follow, keeping their order."""
        if not isinstance(ids, list) or not all(isinstance(x, str) for x in ids) or len(set(ids)) != len(ids):
            raise LibraryError("ids must be a list of distinct prompt ids")
        known = {p["id"] for p in self.prompts}
        missing = [x for x in ids if x not in known]
        if missing:
            raise LibraryError(f"unknown id(s): {', '.join(missing)}")
        rank = {pid: n for n, pid in enumerate(ids)}
        rest = sorted((p for p in self.prompts if p["id"] not in rank), key=lambda p: (p["order"], p["created_at"], p["id"]))
        for n, p in enumerate(rest):
            rank[p["id"]] = len(ids) + n
        for p in self.prompts:
            p["order"] = rank[p["id"]]
        self.save()
        return self.list(sort="custom")

    # ── export / import ──
    def export_json(self) -> str:
        doc = {"format": "prompt-amplifier-library", "version": STORE_VERSION,
               "exported_at": now_iso(), "prompts": self.list(sort="custom")}
        return json.dumps(doc, indent=2, ensure_ascii=False) + "\n"

    def export_markdown(self) -> str:
        out = ["# Prompt Amplifier Library", "", "<!-- prompt-amplifier:library v1 -->", ""]
        for p in self.list(sort="custom"):
            meta = {k: p[k] for k in ("id", "title", "folder", "tags", "favorite", "uses", "order", "format",
                                      "created_at", "updated_at")}
            meta_json = json.dumps(meta, ensure_ascii=False, separators=(",", ":")).replace(">", "\\u003e")
            longest = max((len(m) for m in re.findall(r"`+", p["body"])), default=0)
            fence = "`" * max(3, longest + 1)
            tags = ", ".join(p["tags"])
            out += [f"## {p['title']}", "", f"*Folder:* {p['folder']}" + (f" · *Tags:* {tags}" if tags else ""), "",
                    META_PREFIX + meta_json + " -->", "", fence + "text", p["body"], fence, ""]
        return "\n".join(out)

    def import_data(self, content: str, fmt: str = "json", mode: str = "merge") -> dict[str, int]:
        if mode not in ("merge", "replace"):
            raise LibraryError("mode must be 'merge' or 'replace'")
        if fmt == "json":
            records = parse_json_export(content)
        elif fmt in ("markdown", "md"):
            records = parse_markdown_export(content)
        else:
            raise LibraryError("format must be 'json' or 'markdown'")
        stamp = now_iso()
        clean = [sanitize(r, now=stamp, order=i) for i, r in enumerate(records)]
        added = updated = 0
        if mode == "replace":
            self.prompts = []
        for rec in clean:
            try:
                i = self._index(rec["id"])
                self.prompts[i] = rec
                updated += 1
            except LibraryError:
                self.prompts.append(rec)
                added += 1
        self.save()
        return {"imported": len(clean), "added": added, "updated": updated, "total": len(self.prompts)}


def parse_json_export(content: str) -> list[dict[str, Any]]:
    try:
        data = json.loads(content)
    except json.JSONDecodeError as exc:
        raise LibraryError(f"not valid JSON: {exc}") from None
    if isinstance(data, dict):
        data = data.get("prompts")
    if not isinstance(data, list):
        raise LibraryError("JSON import needs a list of prompts or an object with a 'prompts' list")
    return data


def parse_markdown_export(content: str) -> list[dict[str, Any]]:
    """Parse the format written by export_markdown (meta comment + fenced body)."""
    lines = content.replace("\r\n", "\n").split("\n")
    records: list[dict[str, Any]] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith(META_PREFIX) and line.endswith(" -->"):
            try:
                meta = json.loads(line[len(META_PREFIX):-4])
            except json.JSONDecodeError as exc:
                raise LibraryError(f"line {i + 1}: bad prompt metadata: {exc}") from None
            j = i + 1
            while j < len(lines) and lines[j] == "":
                j += 1
            match = re.fullmatch(r"(`{3,})text", lines[j]) if j < len(lines) else None
            if not match:
                raise LibraryError(f"line {j + 1}: expected a ```text fence after the metadata")
            fence = match.group(1)
            k = j + 1
            while k < len(lines) and lines[k] != fence:
                k += 1
            if k >= len(lines):
                raise LibraryError(f"line {j + 1}: unclosed fence")
            records.append({**meta, "body": "\n".join(lines[j + 1:k])})
            i = k + 1
        else:
            i += 1
    return records
