"""Runbook dashboard tab — backend API, mounted at ``/api/plugins/runbook/``.

Deliberately imports the SAME index, renderer, annotation store and Copilot
prompt builder as the standalone viewer (``~/projects/theseus-ops/tools/runbook_viewer.py``,
``md_render.py``, ``annot_store.py``) instead of re-implementing them here. Two
copies of that logic is exactly how a surface silently stops showing new
documents, or drops annotations the other surface still shows.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Iterator

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import PlainTextResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict

_TOOLS = Path.home() / "overnight" / "tools"
if str(_TOOLS) not in sys.path:
    sys.path.insert(0, str(_TOOLS))

import annot_store  # noqa: E402
import md_render  # noqa: E402
import runbook_viewer as rv  # noqa: E402

router = APIRouter()


def _tag_counts(rows: list[dict[str, Any]]) -> list[list[Any]]:
    counts: dict[str, int] = {}
    for row in rows:
        for tag in row.get("tags") or ():
            counts[tag] = counts.get(tag, 0) + 1
    return [[t, c] for t, c in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]


def _title_of(path: Path, text: str) -> str:
    """Same rule as the index, so the toolbar title matches the sidebar row."""
    try:
        return rv._doc_title(text, path.stem)
    except AttributeError:  # older viewer module without the helper
        for line in text.splitlines():
            if line.startswith("# "):
                return line[2:].strip() or path.stem
        return path.stem


def _resolve(p: str) -> Path:
    """Same path guard the standalone viewer applies: 403 outside the roots."""
    if not rv.is_allowed_path(p):
        raise HTTPException(status_code=403, detail="path outside the indexed roots")
    path = rv.resolve_doc_path(p)
    if not path.is_file():
        raise HTTPException(status_code=404, detail=f"no such document: {p}")
    return path


# --------------------------------------------------------- frontmatter + graph
# A claim or note carries its meaning in frontmatter (instrument, population,
# verdict / question, grounds) and in its links. md_render drops the frontmatter
# and renders [[links]] as plain text, so both are surfaced here instead: the tab
# shows a property strip and two edge rows, which is what makes the graph
# navigable at all.

_LINE_EDGE_RX = re.compile(r"(?:([A-Za-z][\w-]*)::)?\[\[([^\]]+)\]\]")
_MAX_EDGES = 40
_EDGE_CACHE: dict[str, Any] = {"t": 0.0, "idx": None}


def _frontmatter(text: str) -> dict[str, str]:
    """Top-level scalars only; list items are skipped (tags are already a facet)."""
    if not text.startswith("---\n"):
        return {}
    end = text.find("\n---", 4)
    if end < 0:
        return {}
    fm: dict[str, str] = {}
    for line in text[4:end].splitlines():
        if not line.strip() or line[:1] in (" ", "\t", "-") or line.lstrip().startswith("#"):
            continue
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        fm[k.strip()] = v.strip().strip('"').strip("'")
    return fm


def _edge_index(ttl: float = 15.0) -> dict[str, Any]:
    """stem -> {out: [...], in: [...]} over the whole index, cached briefly.

    One scan per cache miss, not per click: /docs already pays for a scan, and a
    reader opening ten notes in a row should not trigger ten corpus walks.
    """
    now = time.time()
    cached = _EDGE_CACHE.get("idx")
    if cached is not None and now - _EDGE_CACHE.get("t", 0.0) < ttl:
        return cached

    rows = rv.collect()
    stems = {Path(r["path"]).stem: r for r in rows}
    idx: dict[str, dict[str, list]] = {stem: {"out": [], "in": []} for stem in stems}

    for stem, row in stems.items():
        try:
            text = Path(row["path"]).read_text(errors="replace")
        except OSError:
            continue
        for line in text.splitlines():
            for m in _LINE_EDGE_RX.finditer(line):
                label, raw = (m.group(1) or ""), m.group(2).split("|")[0].strip()
                ns, _, slug = raw.partition(":")
                if slug and ns in ("claims", "docs"):
                    target_stem = slug.strip()
                    external = True
                else:
                    target_stem = raw
                    external = False
                hit = stems.get(target_stem)
                if len(idx[stem]["out"]) < _MAX_EDGES:
                    idx[stem]["out"].append({
                        "label": label,
                        "target": raw,
                        "title": hit["title"] if hit else "",
                        "path": hit["path"] if hit else "",
                        "external": external,
                    })
                if hit and len(idx[target_stem]["in"]) < _MAX_EDGES:
                    idx[target_stem]["in"].append({
                        "label": label,
                        "source": stem,
                        "title": row["title"],
                        "path": row["path"],
                    })

    _EDGE_CACHE["idx"], _EDGE_CACHE["t"] = idx, now
    return idx


def _edges_for(stem: str) -> dict[str, list]:
    try:
        return _edge_index().get(stem) or {"out": [], "in": []}
    except Exception:  # a graph failure must never block reading a document
        return {"out": [], "in": []}


def _stems(ttl: float = 15.0) -> dict[str, dict]:
    """stem -> row for the whole index, cached: collect() reads every file."""
    now = time.time()
    cached = _EDGE_CACHE.get("stems")
    if cached is not None and now - _EDGE_CACHE.get("t", 0.0) < ttl:
        return cached
    try:
        rows = rv.collect()
    except Exception:
        return {}
    stems = {Path(r["path"]).stem: r for r in rows}
    _EDGE_CACHE["stems"] = stems
    return stems


def _resolver():
    """resolve(target) -> absolute path or None, for md_render's wikilinks.

    Namespaced ids ([[claims:x]]) are cross-corpus: the index cannot resolve them,
    so they stay visible as plain text rather than a link to a missing file.
    """

    def resolve(target: str) -> str:
        ns, _, slug = target.partition(":")
        if slug and ns in ("claims", "docs"):
            target = slug.strip()
        row = _stems().get(target[:-3] if target.endswith(".md") else target)
        return row["path"] if row else ""

    return resolve


@router.get("/docs")
def list_docs() -> dict[str, Any]:
    """Every indexed document, newest first, plus tag and source facets."""
    rows = rv.collect()
    return {
        "docs": rows,
        "count": len(rows),
        "tags": _tag_counts(rows),
        "sources": sorted({r["source"] for r in rows}),
    }


@router.get("/doc")
def get_doc(p: str = Query(..., description="Absolute path, or a bare filename as used in wikilinks")) -> dict[str, Any]:
    """One document: raw markdown, rendered HTML, tags, and stat data."""
    path = _resolve(p)
    text = path.read_text(errors="replace")
    st = path.stat()
    return {
        "path": str(path),
        "name": path.name,
        "title": _title_of(path, text),
        "frontmatter": _frontmatter(text),
        "edges": _edges_for(path.stem),
        "tags": rv.extract_tags(path, text),
        "bytes": st.st_size,
        "mtime": st.st_mtime,
        "markdown": text,
        "html": md_render.render(text, resolve=_resolver()),
        "annotations": rv._annot_state(str(path)),
        "chat_models": list(rv.CHAT_DOC_CHARS),
    }


@router.get("/raw", response_class=PlainTextResponse)
def get_raw(p: str = Query(...)) -> str:
    """Unrendered markdown, the equivalent of the viewer's ``⬇️ Raw`` link."""
    return _resolve(p).read_text(errors="replace")


class SaveBody(BaseModel):
    path: str
    markdown: str


@router.post("/save")
def save_doc(body: SaveBody) -> dict[str, Any]:
    """Write through a sibling ``.tmp`` and ``os.replace`` so a reader never sees a half file."""
    path = _resolve(body.path)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(body.markdown, encoding="utf-8")
    os.replace(tmp, path)
    return {"ok": True, "path": str(path), "bytes": path.stat().st_size}


# --------------------------------------------------------------- annotations
# Same store, same record shape, same client as the standalone viewer. The only
# difference is the endpoint prefix, which the client reads from ANNO_CFG.


class AnnoBody(BaseModel):
    # extra="allow" keeps a flattened legacy body (kind/points/exact at the top
    # level) intact, so rv._annot_payload can lift it out instead of the record
    # being silently built from an empty payload.
    model_config = ConfigDict(extra="allow")

    path: str
    op: str = "add"
    payload: dict[str, Any] | None = None
    id: str | None = None


@router.get("/annot")
def annot_list(p: str = Query(...)) -> dict[str, Any]:
    try:
        return rv._annot_state(p)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/annot")
def annot_write(body: AnnoBody) -> dict[str, Any]:
    try:
        if body.op == "add":
            return rv.annot_api_add(body.path, body.payload or {}, body.model_dump())
        if body.op == "delete":
            return rv.annot_api_delete(body.path, body.id or "")
        if body.op == "clear":
            annot_store.clear(rv._annot_target(body.path)[0])
            return rv._annot_state(body.path)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    raise HTTPException(status_code=400, detail=f"unknown op: {body.op}")


@router.post("/annot/export")
def annot_export(body: AnnoBody) -> dict[str, Any]:
    try:
        return rv.annot_api_export(body.path)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.get("/annot.js", response_class=PlainTextResponse)
def annot_js() -> PlainTextResponse:
    """The shared client, served from the viewer's static dir so there is one copy."""
    body = (_TOOLS / "static" / "annot.js").read_text(encoding="utf-8")
    return PlainTextResponse(body, media_type="application/javascript; charset=utf-8")


@router.get("/annot.css", response_class=PlainTextResponse)
def annot_css() -> PlainTextResponse:
    body = (_TOOLS / "static" / "annot.css").read_text(encoding="utf-8")
    return PlainTextResponse(body, media_type="text/css; charset=utf-8")


# ------------------------------------------------------------------- copilot


class ChatBody(BaseModel):
    path: str
    model: str = "Spark-RTN"
    messages: list[dict[str, Any]] = []


@router.post("/chat")
def chat(body: ChatBody) -> StreamingResponse:
    """Copilot, proxied to llama-swap exactly as the standalone viewer does it."""
    upstream = rv.chat_request(body.path, body.model, body.messages)
    req = urllib.request.Request(
        rv.CHAT_URL,
        data=json.dumps(upstream).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )

    def relay() -> Iterator[bytes]:
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                for line in r:
                    yield line
        except urllib.error.HTTPError as e:
            if e.code == 429:
                msg = (
                    "Model lane is busy running a task or swap. "
                    "Try Spark-RTN on Card 0 or retry shortly."
                )
            else:
                msg = f"model error: HTTP {e.code}"
            payload = {"error": msg}
            yield f"data: {json.dumps(payload)}\n\n".encode("utf-8")
        except Exception as e:  # noqa: BLE001 - the drawer shows this text
            yield f"data: {json.dumps({'error': str(e)})}\n\n".encode("utf-8")
        yield b"data: [DONE]\n\n"

    return StreamingResponse(relay(), media_type="text/event-stream")
