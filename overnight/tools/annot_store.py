#!/usr/bin/env python3
"""Annotation store for the runbook, shared by both surfaces.

Two surfaces read this: the standalone viewer (``runbook_viewer.py``, port
8892) and the Hermes dashboard plugin (``plugins/runbook``). They must not
keep separate copies of the format, so this module is the only writer.

Storage: one JSONL file per document under ``~/overnight/annotations/``, named
from the sha1 of the document's resolved path. The name comes from the full
path, not the stem, so two docs called ``README.md`` in different directories
never share notes.

Two record kinds share the file:

``text``  a highlight anchored to a quote, with prefix/suffix context and the
          sha256 of the source at capture time (for staleness reporting).
``ink``   a pen stroke in page space plus the text of the block it was drawn on
          (``block_key``, a hint the drawer and jump-to use; the coordinates do
          not depend on it) with points
          normalised to that block's box, so a scribble rides its paragraph
          when the text reflows.

Appends are serialised with ``flock`` on a shared lock file; deletes rewrite
through a tmp file and ``os.replace``. A reader never sees a partial record.
"""
from __future__ import annotations

import datetime as dt
import fcntl
import hashlib
import json
import math
import os
import re
import uuid
from pathlib import Path

ANN_DIR = Path.home() / "overnight" / "annotations"
MAX_EXACT = 4000
CTX = 40
COLORS = ("yellow", "green", "blue", "red")

_FIELDS = (
    "id", "kind", "color", "doc", "doc_path", "created",
    "exact", "prefix", "suffix", "heading", "note", "tags",
    "block_key", "region_key", "space", "points", "doc_sha256",
)


def _ensure_dir() -> None:
    ANN_DIR.mkdir(mode=0o755, parents=True, exist_ok=True)


def key_for(doc: str | Path) -> str:
    """Storage key for a document: short sha1 of its absolute path.

    A bare filename is hashed as given; callers resolve real paths first.
    """
    if not doc:
        raise ValueError("empty doc")
    s = str(doc).strip()
    if "/" in s:
        s = str(Path(s).expanduser().resolve())
    return hashlib.sha1(s.encode("utf-8")).hexdigest()[:16]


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


def _lock(fh) -> None:
    fcntl.flock(fh.fileno(), fcntl.LOCK_EX)


def _unlock(fh) -> None:
    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def _row(rec: dict) -> str:
    row = {}
    for k in _FIELDS:
        default = [] if k in ("tags", "points") else ""
        row[k] = rec.get(k, default)
    return json.dumps(row, ensure_ascii=False) + "\n"


def load(key: str) -> list[dict]:
    """Every record for a document. Unparseable lines are skipped."""
    p = jsonl_path(key)
    if not p.is_file():
        return []
    out: list[dict] = []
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


def _norm_text(payload: dict) -> dict:
    exact = (payload.get("exact") or "").strip()
    if not exact:
        raise ValueError("empty payload: send kind='text' with 'exact', "
                         "or kind='ink' with 'points'")
    return {
        "kind": "text",
        "exact": re.sub(r"\s+", " ", exact)[:MAX_EXACT],
        "prefix": (payload.get("prefix") or "")[-CTX:],
        "suffix": (payload.get("suffix") or "")[:CTX],
        "heading": (payload.get("heading") or "")[:200],
    }


def _norm_ink(payload: dict) -> dict:
    """A pen stroke in page space.

    Points are normalised to the document container's own box (0..1 of its
    width and height), NOT to a block. That is what lets a stroke land in a
    margin, run across three paragraphs, or survive the paragraph being
    re-wrapped: nothing about the stroke depends on a block's text.
    """
    points = payload.get("points") or []
    if not isinstance(points, list) or len(points) < 2:
        raise ValueError("ink needs at least 2 points")
    clean = []
    for pt in points:
        if not (isinstance(pt, (list, tuple)) and len(pt) >= 2):
            raise ValueError("bad point")
        try:
            x, y = float(pt[0]), float(pt[1])
            pr = float(pt[2]) if len(pt) > 2 else 0.5
        except (TypeError, ValueError):
            continue  # a null/NaN point (canvas had no box yet) is dropped, not fatal
        if not all(map(math.isfinite, (x, y, pr))):
            continue
        clean.append([round(min(1.0, max(0.0, x)), 5),
                      round(min(1.0, max(0.0, y)), 5),
                      round(min(1.0, max(0.0, pr)), 3)])
    if len(clean) < 2:
        raise ValueError(f"ink needs at least 2 usable points (got {len(clean)})")
    return {
        "kind": "ink",
        "space": "page",
        "block_key": (payload.get("block_key") or "").strip()[:200],
        "region_key": (payload.get("region_key") or "").strip()[:200],
        "points": clean,
    }


def add(key: str, doc_path: str, payload: dict) -> dict:
    """Append one annotation and return it."""
    kind = payload.get("kind") or "text"
    if kind not in ("text", "ink"):
        raise ValueError(f"unknown kind: {kind!r}")
    color = payload.get("color") or "yellow"
    if color not in COLORS:
        color = "yellow"

    _ensure_dir()
    rec = {
        "id": uuid.uuid4().hex,
        "color": color,
        "doc": key,
        "doc_path": doc_path or "",
        "created": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "note": (payload.get("note") or "")[:4000],
        "tags": [str(t)[:40] for t in (payload.get("tags") or [])][:8],
        "doc_sha256": sha256_of(doc_path) if doc_path else "",
    }
    rec.update(_norm_text(payload) if kind == "text" else _norm_ink(payload))

    lockp = ANN_DIR / ".lock"
    with open(lockp, "a+") as lk:
        _lock(lk)
        try:
            with open(jsonl_path(key), "a", encoding="utf-8") as fh:
                fh.write(_row(rec))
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
            tmp.write_text("".join(_row(r) for r in keep), encoding="utf-8")
            os.replace(tmp, p)
            return True
        finally:
            _unlock(lk)


def clear(key: str) -> bool:
    p = jsonl_path(key)
    if not p.is_file():
        return False
    p.unlink()
    return True


def is_stale(rec: dict) -> bool:
    """True when the source document changed since the mark was taken."""
    cur = sha256_of(rec.get("doc_path") or "")
    old = rec.get("doc_sha256") or ""
    return bool(cur and old and cur != old)


# ---------------------------------------------------------------- rendering

def _line(rec: dict) -> str:
    color = rec.get("color") or "yellow"
    note = (rec.get("note") or "").strip()
    tail = f" — {note}" if note else ""
    if rec.get("kind") == "ink":
        return f'- **ink/{color}** on "{rec.get("block_key", "")}"{tail}'
    exact = " ".join((rec.get("exact") or "").split())
    if len(exact) > 200:
        exact = exact[:197] + "..."
    return f'- **{color}** "{exact}"{tail}'


def as_markdown(doc_path: str, key: str | None = None) -> str:
    """Human-readable listing of one document's marks (no writes)."""
    recs = load(key or key_for(doc_path))
    if not recs:
        return ""
    head = f"## Annotations — {Path(doc_path).name}\n"
    return head + "\n".join(_line(r) for r in recs) + "\n"


def export_markdown(doc_path: str, journal_dir: Path | None = None,
                    when: dt.date | None = None) -> Path:
    """Append this document's marks to the day's journal. Append-only."""
    journal_dir = Path(journal_dir or (Path.home() / "journal"))
    when = when or dt.date.today()
    out = journal_dir / f"{when.isoformat()}.md"
    block = as_markdown(doc_path)
    if not block:
        return out
    journal_dir.mkdir(parents=True, exist_ok=True)
    prefix = "\n" if out.is_file() and out.stat().st_size else ""
    with out.open("a", encoding="utf-8") as fh:
        fh.write(prefix + block)
    return out


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="inspect a document's annotations")
    ap.add_argument("doc")
    a = ap.parse_args()
    print(json.dumps(load(key_for(a.doc)), indent=1))
