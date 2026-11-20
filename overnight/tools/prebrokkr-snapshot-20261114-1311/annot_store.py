#!/usr/bin/env python3
"""Annotation store for the runbook viewer.

One JSONL sidecar per document under ~/overnight/annotations/. Plain files, so
any agent can read the notes with `annctl.py` and no HTTP round trip.

Anchoring is by text quote (exact + up to 40 chars of prefix/suffix), not by
character offset: rendered HTML changes when a doc is edited, so offsets rot.
Each record also stores the sha256 of the markdown SOURCE at annotation time, so
a note can be flagged stale when the doc changes under it.
"""
from __future__ import annotations

import datetime as dt
import fcntl
import hashlib
import json
import os
import re
import uuid
from pathlib import Path

ANN_DIR = Path.home() / "overnight" / "annotations"
MAX_EXACT = 4000
CTX = 40

_FIELDS = ("id", "doc", "doc_path", "created", "exact", "prefix", "suffix",
           "note", "tags", "doc_sha256")


def _ensure_dir() -> None:
    ANN_DIR.mkdir(mode=0o755, parents=True, exist_ok=True)


def key_for(doc: str) -> str:
    """Accept a full path or a bare stem; return the storage key (stem)."""
    if not doc:
        raise ValueError("empty doc")
    d = doc.strip()
    if "/" in d or d.endswith(".md"):
        return Path(d).stem
    return re.sub(r"[^A-Za-z0-9._-]", "_", d)


def jsonl_path(key: str) -> Path:
    return ANN_DIR / f"{key}.jsonl"


def sha256_of(path: str | Path) -> str:
    try:
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return ""


def _lock(fh):
    fcntl.flock(fh.fileno(), fcntl.LOCK_EX)


def _unlock(fh):
    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def load(key: str) -> list[dict]:
    p = jsonl_path(key)
    if not p.is_file():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(rec, dict) and rec.get("id"):
            out.append(rec)
    return out


def load_all() -> dict[str, list[dict]]:
    _ensure_dir()
    out: dict[str, list[dict]] = {}
    for p in sorted(ANN_DIR.glob("*.jsonl")):
        recs = load(p.stem)
        if recs:
            out[p.stem] = recs
    return out


def append(key: str, doc_path: str, exact: str, prefix: str = "",
           suffix: str = "", note: str = "", tags: list[str] | None = None) -> dict:
    if not exact.strip():
        raise ValueError("empty exact")
    _ensure_dir()
    rec = {
        "id": uuid.uuid4().hex,
        "doc": key,
        "doc_path": doc_path,
        "created": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "exact": exact[:MAX_EXACT],
        "prefix": (prefix or "")[-CTX:],
        "suffix": (suffix or "")[:CTX],
        "note": note or "",
        "tags": list(tags or []),
        "doc_sha256": sha256_of(doc_path) if doc_path else "",
    }
    line = json.dumps({k: rec[k] for k in _FIELDS}, ensure_ascii=False) + "\n"
    lockp = ANN_DIR / ".lock"
    with open(lockp, "a+") as lk:
        _lock(lk)
        try:
            with open(jsonl_path(key), "a", encoding="utf-8") as fh:
                fh.write(line)
                fh.flush()
                os.fsync(fh.fileno())
        finally:
            _unlock(lk)
    return rec


def delete(key: str, ident: str) -> bool:
    p = jsonl_path(key)
    if not p.is_file():
        return False
    lockp = ANN_DIR / ".lock"
    with open(lockp, "a+") as lk:
        _lock(lk)
        try:
            recs = load(key)
            keep = [r for r in recs if r.get("id") != ident]
            if len(keep) == len(recs):
                return False
            tmp = p.with_suffix(".jsonl.tmp")
            tmp.write_text("".join(json.dumps({k: r.get(k, "" if k != "tags" else []) for k in _FIELDS},
                                              ensure_ascii=False) + "\n" for r in keep),
                           encoding="utf-8")
            os.replace(tmp, p)
            return True
        finally:
            _unlock(lk)


def is_stale(rec: dict) -> bool:
    """True when the source doc changed since the note was taken."""
    cur = sha256_of(rec.get("doc_path") or "")
    old = rec.get("doc_sha256") or ""
    return bool(cur and old and cur != old)


def context_of(text: str, start: int, end: int, n: int = CTX) -> tuple[str, str]:
    return text[max(0, start - n):start], text[end:end + n]
