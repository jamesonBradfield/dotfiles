#!/usr/bin/env python3
"""Runbook: one browsable surface for every markdown doc this box produces.

Aggregates overnight run output, the journal, and hand-written docs into a
single index with frontmatter tags, autosorting, live markdown editing,
and an in-page AI Copilot drawer for context-injected editing.

Usage:
    runbook-viewer [--port N] [--once]
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

try:
    import yaml
except ImportError:
    yaml = None

sys.path.insert(0, str(Path(__file__).parent))
import md_render  # noqa: E402
import nav  # noqa: E402
import annot_store  # noqa: E402

TAILSCALE_IP = "100.111.129.0"
HOME = Path.home()

# (label, root glob, sort key). Globbed fresh on each request so new
# overnight reports appear without a restart.
SOURCES = [
    ("overnight run", HOME / "overnight/reports", "*.md"),
    ("runbook + queue", HOME / "overnight", "*.md"),
    ("journal", HOME / "journal", "????-??-??.md"),
    ("notes", HOME, "*.md"),
    ("atomic notes", HOME / "zettel", "*.md"),
    ("claims", HOME / "projects/theseus-ops/claims", "*.md"),
    ("lanes", HOME / "Documents/lanes", "*.md"),
    ("systems wiki", HOME / "Documents/systems", "*.md"),
    ("spark benchmarks", Path("/mnt/newvolume/AI/spark-v320-bench"), "*.md"),
]

SKIP_NAMES = {"tasks.md"}  # queue, not a report; linked separately

TOPIC_RULES = {
    "hardware": [r"\bv320\b", r"\b7700\s*xt\b", r"\bgpu\b", r"\bvram\b", r"\brocm\b", r"\bvulkan\b"],
    "benchmarks": [r"\bbenchmark\b", r"\bscorecard\b", r"\bt/s\b", r"\btok/s\b", r"\blatency\b"],
    "models": [r"\bllama\b", r"\bqwen\b", r"\bmellum\b", r"\blfm\b", r"\bmoe\b", r"\bgemma\b", r"\bmistral\b"],
    "hermes": [r"\bhermes\b", r"\bkanban\b", r"\bdecomposer\b", r"\bestop\b"],
    "ariadne": [r"\bariadne\b", r"\bsyntax gate\b", r"\bhfsm\b"],
    "systems": [r"\bsystemd\b", r"\btailscale\b", r"\bmesh\b", r"\bproxy\b", r"\bcachyos\b"],
    "zettel": [r"\bzk-", r"\bzettel\b", r"\bmoc\b"],
    "journal": [r"/journal/"],
}


def resolve_doc_path(path_str: str) -> Path:
    """Resolve a relative or bare filename (e.g. from a wikilink) to its actual file path."""
    if not path_str:
        return Path("")
    p = Path(path_str)
    if p.is_file():
        return p
    # Try under overnight/reports
    c = HOME / "overnight/reports" / path_str
    if c.is_file():
        return c
    c_md = HOME / "overnight/reports" / (path_str + ".md")
    if c_md.is_file():
        return c_md
    for _, root, _ in SOURCES:
        c = root / path_str
        if c.is_file():
            return c
        c_md = root / (path_str + ".md")
        if c_md.is_file():
            return c_md
    return p


def is_allowed_path(path: str) -> bool:
    if not path:
        return False
    try:
        p = resolve_doc_path(path).resolve()
        return any(str(root.resolve()) in str(p) for _, root, _ in SOURCES) or \
            str(p).startswith(str((HOME / "overnight").resolve()))
    except Exception:
        return False


def extract_tags(p: Path, text: str) -> list[str]:
    tags: set[str] = set()
    # 1. Frontmatter
    if text.startswith("---") and yaml:
        parts = text.split("---", 2)
        if len(parts) >= 3:
            try:
                data = yaml.safe_load(parts[1])
                if isinstance(data, dict):
                    t = data.get("tags") or data.get("tag") or data.get("category")
                    if isinstance(t, list):
                        tags.update(str(x).lower().lstrip("#").strip() for x in t if str(x).strip())
                    elif isinstance(t, str):
                        tags.update(x.lower().lstrip("#").strip() for x in t.split(",") if x.strip())
            except Exception:
                pass
    # 2. Inline hashtags (strip code blocks first)
    no_code = re.sub(r"```.*?```", "", text, flags=re.S)
    no_code = re.sub(r"`.*?`", "", no_code)
    SYNTAX_STOPWORDS = {
        "if", "else", "elif", "endif", "ifdef", "ifndef", "define", "include",
        "pragma", "error", "warning", "undef", "line", "the", "and", "or", "to",
        "in", "a", "of", "for", "is", "it", "at", "by", "from", "with", "as",
        "an", "on", "be", "this", "that", "not", "all", "do", "we", "my", "so",
        "you", "he", "she", "they", "but", "are", "was", "were", "been", "have",
        "has", "had", "will", "would", "can", "could", "should", "may", "might"
    }
    for h in re.findall(r"(?:^|\s)#([a-zA-Z][a-zA-Z0-9_-]{1,24})\b", no_code):
        hl = h.lower()
        if hl not in SYNTAX_STOPWORDS and len(hl) >= 3:
            tags.add(hl)
    # 3. Topic inference rules
    path_str = str(p).lower()
    sample = (path_str + " " + text[:4000]).lower()
    for topic, patterns in TOPIC_RULES.items():
        if any(re.search(pat, sample) for pat in patterns):
            tags.add(topic)
    return sorted(list(tags))


def _doc_title(text: str, fallback: str) -> str:
    """Frontmatter `title:` wins, then an H1, then the filename.

    A note whose only heading is `## Links` must not be listed as "Links", which
    is what a first-line-starting-with-# rule does.
    """
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) >= 3:
            m = re.search(r"^title:\s*(.+)$", parts[1], re.M)
            if m:
                t = m.group(1).strip().strip('"').strip("'").strip()
                if t:
                    return t
    for line in text.splitlines():
        if line.startswith("# "):
            return line[2:].strip() or fallback
    return fallback


def collect() -> list[dict]:
    rows: list[dict] = []
    for label, root, pattern in SOURCES:
        if not root.is_dir():
            continue
        for p in sorted(root.glob(pattern)):
            if not p.is_file() or p.name in SKIP_NAMES or p.name.endswith((".md.md", ".tmp", ".bak", ".old", ".backup.md")):
                continue
            if any(r["path"] == str(p) for r in rows):
                continue
            try:
                st = p.stat()
            except OSError:
                continue
            try:
                text = p.read_text(errors="replace")
                first = _doc_title(text, p.stem)
                tags = extract_tags(p, text)
            except OSError:
                first = p.stem
                tags = []
            rows.append({
                "path": str(p),
                "name": p.name,
                "source": label,
                "title": first,
                "tags": tags,
                "bytes": st.st_size,
                "mtime": st.st_mtime,
            })
    rows.sort(key=lambda r: -r["mtime"])
    return rows


CSS = """
:root{color-scheme:dark}
*,*::before,*::after{box-sizing:border-box}
body{background:#0d1117;color:#c9d1d9;font:15px/1.65 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;margin:0;-webkit-text-size-adjust:100%}
.shell{display:flex;min-height:100vh;align-items:flex-start;width:100%}
.side{width:330px;flex:0 0 330px;border-right:1px solid #21262d;padding:14px 0;
      position:sticky;top:0;height:100vh;overflow-y:auto;box-sizing:border-box;background:#0d1117}
main{flex:1;padding:26px 34px;max-width:920px;min-width:0;width:100%}
h1{color:#58a6ff;font-size:22px;margin:0 0 4px;line-height:1.3}
h2,h3,h4{color:#c9d1d9;margin:24px 0 8px}
.sub{color:#8b949e;font-size:12px;margin-bottom:14px;word-break:break-all}
.grp{color:#6e7681;font-size:10px;text-transform:uppercase;letter-spacing:.7px;padding:12px 16px 5px}

/* Sidebar Controls: Filter, Sort & Tag Bar */
.side-controls{padding:0 14px 10px;border-bottom:1px solid #21262d;margin-bottom:6px}
#side-search{width:100%;box-sizing:border-box;background:#161b22;border:1px solid #30363d;
             border-radius:6px;padding:6px 10px;color:#c9d1d9;font-size:12px;outline:none;
             margin-bottom:8px}
#side-search:focus{border-color:#58a6ff}
.sort-bar{display:flex;align-items:center;gap:4px;margin-bottom:8px;font-size:11px;color:#8b949e}
.sort-lbl{margin-right:2px}
.s-btn{background:#161b22;border:1px solid #30363d;color:#8b949e;border-radius:4px;
       padding:2px 7px;font-size:11px;cursor:pointer}
.s-btn:hover{color:#c9d1d9;border-color:#484f58}
.s-btn.active{background:#1f6feb;color:#fff;border-color:#1f6feb}
.tag-bar{display:flex;flex-wrap:wrap;gap:4px;max-height:85px;overflow-y:auto}
.t-chip{background:#161b22;border:1px solid #30363d;color:#8b949e;border-radius:12px;
        padding:2px 7px;font-size:10.5px;cursor:pointer;white-space:nowrap}
.t-chip:hover{color:#c9d1d9;border-color:#58a6ff}
.t-chip.active{background:#0d2740;color:#58a6ff;border-color:#1f6feb}
.t-cnt{color:#6e7681;font-size:9.5px;margin-left:2px}

/* Document Item in Sidebar */
a.item{display:block;padding:7px 16px;text-decoration:none;color:#c9d1d9;
       border-left:2px solid transparent;font-size:13px}
a.item:hover{background:#161b22;border-left-color:#58a6ff}
a.item .t{display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
a.item .m{color:#6e7681;font-size:11px}
a.item.cur{border-left-color:#3fb950;background:#161b22}
.t-badges{display:flex;gap:3px;flex-wrap:wrap;margin-top:2px}
.t-badges .tb{font-size:9.5px;background:#21262d;color:#8b949e;border-radius:3px;padding:0.5px 4px}

/* Document Main Area & Action Bar */
.doc-header-row{display:flex;justify-content:space-between;align-items:center;
                margin-bottom:12px;flex-wrap:wrap;gap:8px}
.doc-actions{display:flex;gap:6px;align-items:center}
.tool-btn{background:#161b22;border:1px solid #30363d;color:#c9d1d9;border-radius:6px;
          padding:6px 12px;font-size:12px;cursor:pointer;text-decoration:none;display:inline-flex;
          align-items:center;gap:5px;min-height:32px}
.tool-btn:hover{background:#21262d;border-color:#58a6ff}
.tool-btn.hilite{background:#0d2740;color:#58a6ff;border-color:#1f6feb}
.tool-btn.active{background:#1f6feb;color:#fff;border-color:#1f6feb}
.tool-btn.save-btn{background:#238636;color:#fff;border-color:#2ea043}
.tool-btn.save-btn:hover{background:#2ea043}
.doc-tags-row{margin:4px 0 16px;display:flex;gap:5px;flex-wrap:wrap}
.doc-tag-pill{font-size:11px;background:#161b22;border:1px solid #30363d;color:#58a6ff;
              border-radius:12px;padding:2px 8px}

/* Mobile Bar & Off-canvas Drawer */
.mobile-bar{display:none}
.side-backdrop{position:fixed;top:0;left:0;right:0;bottom:0;background:rgba(0,0,0,0.68);
               z-index:9997;display:none;-webkit-tap-highlight-color:transparent}

/* Live Markdown Editor */
.doc-editor-pane{margin-top:16px}
.editor-bar{display:flex;gap:10px;align-items:center;margin-bottom:12px;flex-wrap:wrap}
.editor-area{width:100%;height:72vh;background:#0d1117;color:#c9d1d9;border:1px solid #30363d;
             border-radius:6px;padding:14px;font-family:ui-monospace,Menlo,monospace;
             font-size:13px;line-height:1.55;box-sizing:border-box;resize:vertical}
.editor-area:focus{border-color:#58a6ff;outline:none}
.status-msg{font-size:12px;color:#8b949e}
.status-msg.ok{color:#3fb950}
.status-msg.bad{color:#f85149}
.status-msg.hilite{color:#58a6ff}

/* Slide-over Copilot Drawer */
#copilot-drawer{position:fixed;top:0;right:-470px;width:450px;height:100vh;background:#161b22;
                border-left:1px solid #30363d;box-shadow:-6px 0 24px rgba(0,0,0,0.55);
                z-index:9999;transition:right 0.25s ease-in-out;display:flex;flex-direction:column}
#copilot-drawer.open{right:0}
.cp-header{padding:14px 16px;border-bottom:1px solid #21262d;display:flex;align-items:center;
           justify-content:space-between;gap:8px}
.cp-title{font-weight:600;font-size:14px;color:#58a6ff}
.cp-select{background:#0d1117;border:1px solid #30363d;color:#c9d1d9;border-radius:4px;
           font-size:11px;padding:3px 6px;max-width:210px}
.cp-close{background:none;border:none;color:#8b949e;font-size:16px;cursor:pointer;padding:2px 6px}
.cp-close:hover{color:#fff}
.cp-context{padding:8px 16px;background:#0d1117;border-bottom:1px solid #21262d;font-size:11px;color:#8b949e}
.cp-quick{padding:10px 16px;display:flex;flex-wrap:wrap;gap:5px;border-bottom:1px solid #21262d}
.cp-quick button{background:#21262d;border:1px solid #30363d;color:#c9d1d9;border-radius:12px;
                 font-size:11px;padding:2px 8px;cursor:pointer}
.cp-quick button:hover{border-color:#58a6ff;color:#58a6ff}
.cp-messages{flex:1;overflow-y:auto;padding:16px;display:flex;flex-direction:column;gap:12px}
.cp-msg{padding:10px 13px;border-radius:8px;font-size:13px;line-height:1.55;max-width:92%;word-break:break-word}
.cp-msg.user{background:#1f6feb;color:#fff;align-self:flex-end}
.cp-msg.assistant{background:#0d1117;border:1px solid #30363d;color:#c9d1d9;align-self:flex-start;width:92%}
.cp-msg pre{background:#161b22;border:1px solid #30363d;border-radius:5px;padding:10px;
            overflow-x:auto;font-size:12px;position:relative;margin:8px 0}
.cp-actions{display:flex;gap:6px;margin-top:6px}
.cp-btn{background:#21262d;border:1px solid #30363d;color:#8b949e;border-radius:4px;
        font-size:10.5px;padding:2px 7px;cursor:pointer}
.cp-btn:hover{color:#c9d1d9;border-color:#58a6ff}
.cp-cursor{color:#58a6ff;font-style:italic}
.cp-input-area{padding:12px 16px;border-top:1px solid #21262d;background:#161b22;
               display:flex;gap:8px;align-items:flex-end}
#cp-input{flex:1;background:#0d1117;border:1px solid #30363d;color:#c9d1d9;border-radius:6px;
          padding:8px 10px;font-size:13px;resize:none;max-height:120px;font-family:inherit}
#cp-input:focus{border-color:#58a6ff;outline:none}
#cp-send{background:#1f6feb;border:none;color:#fff;border-radius:6px;width:36px;height:36px;
         font-size:14px;cursor:pointer;display:flex;align-items:center;justify-content:center}
#cp-send:hover{background:#388bfd}
#cp-send:disabled{background:#30363d;cursor:not-allowed}

/* Document Body Markdown Elements */
main{color:#c9d1d9}
main p,main li,main td,main th{color:#c9d1d9;line-height:1.6}
main strong,main b{color:#f0f6fc;font-weight:600}
main em,main i{color:#f0883e;font-style:normal}
main h1{font-size:24px;color:#58a6ff;margin-bottom:6px;word-break:break-word}
main h2{font-size:18px;color:#e6edf3;margin:24px 0 8px;border-bottom:1px solid #21262d;padding-bottom:4px}
main h3{font-size:16px;color:#e6edf3;margin:18px 0 6px}
main h4{font-size:14px;color:#e6edf3;margin:14px 0 4px}
main pre{background:#161b22;border:1px solid #30363d;border-radius:6px;padding:12px;
         overflow-x:auto;-webkit-overflow-scrolling:touch;font-size:13px;max-width:100%;color:#e6edf3 !important}
main code{background:#1f242c;border:1px solid #30363d;color:#79c0ff !important;
          padding:2px 6px;border-radius:4px;font-size:12.5px;font-family:ui-monospace,Menlo,monospace}
main pre code{background:none;border:none;padding:0;color:#e6edf3 !important;font-size:13px}

/* Tables & Wrappers */
.table-wrap{width:100%;overflow-x:auto;-webkit-overflow-scrolling:touch;margin:14px 0;border:1px solid #30363d;border-radius:6px;background:#0d1117}
.table-wrap table{margin:0;width:100%;min-width:540px;border-collapse:collapse;font-size:13px;color:#c9d1d9}
.table-wrap th,.table-wrap td{border:1px solid #30363d;padding:8px 10px;text-align:left;color:#c9d1d9}
.table-wrap th{background:#161b22;color:#f0f6fc;font-weight:600}
.table-wrap td code{color:#79c0ff !important;background:#161b22}
main table{border-collapse:collapse;margin:12px 0;font-size:13px;width:100%;color:#c9d1d9}
main th,main td{border:1px solid #30363d;padding:6px 10px;text-align:left;color:#c9d1d9}
main th{background:#161b22;color:#f0f6fc;font-weight:600}

/* Wikilinks */
a.wiki-link{color:#58a6ff;font-weight:500;text-decoration:none;border-bottom:1px dashed rgba(88,166,255,0.6);padding-bottom:1px}
a.wiki-link:hover{border-bottom-color:#79c0ff;color:#79c0ff;background:rgba(88,166,255,0.12)}

/* Mermaid */
pre.mermaid{background:#161b22;border:1px solid #30363d;border-radius:6px;padding:12px;
            overflow-x:auto;-webkit-overflow-scrolling:touch;max-width:100%;box-sizing:border-box;color:#e6edf3 !important}
pre.mermaid svg{max-width:100%;height:auto;display:block;margin:0 auto}
pre.mermaid svg text,pre.mermaid svg tspan,pre.mermaid svg span,
pre.mermaid .nodeLabel,pre.mermaid .edgeLabel,pre.mermaid .label,
pre.mermaid .cluster-label,pre.mermaid .axis text,pre.mermaid .titleText,
pre.mermaid .tick text,pre.mermaid text{fill:#e6edf3 !important;color:#e6edf3 !important}
pre.mermaid .edgePath .path{stroke:#58a6ff !important}
pre.mermaid .arrowheadPath{fill:#58a6ff !important}

main blockquote{border-left:3px solid #388bfd;margin:12px 0;padding:4px 14px;color:#c9d1d9;background:#161b22;border-radius:0 6px 6px 0}
main blockquote p{margin:4px 0;color:#c9d1d9}
main blockquote strong,main blockquote b{color:#f0f6fc}
main hr{border:0;border-top:1px solid #21262d;margin:22px 0}
main a{color:#58a6ff}
main a:hover{color:#79c0ff}
.del{color:#6e7681;padding:40px;text-align:center}
.back{color:#8b949e;font-size:12px;text-decoration:none}
.back:hover{color:#58a6ff}

/* Mobile & iPhone Responsive Rules */
@media(max-width:820px){
  .shell{display:block;width:100%;min-width:0}
  
  /* Off-canvas sidebar for document view */
  .doc-shell .side{position:fixed;top:0;left:-320px;width:300px;height:100vh;z-index:9998;
                   background:#161b22;box-shadow:4px 0 24px rgba(0,0,0,0.7);
                   transition:left 0.25s ease-in-out;display:block}
  .doc-shell .side.open{left:0}
  .side-backdrop.active{display:block}
  
  /* Mobile Header Bar */
  .mobile-bar{display:flex;align-items:center;justify-content:space-between;
              gap:6px;padding:8px 12px;background:#161b22;border-bottom:1px solid #21262d;
              margin:-14px -12px 14px;position:sticky;top:0;z-index:100}
  .mobile-bar .tool-btn{padding:6px 11px;font-size:12px;min-height:34px}

  /* Full-width content on mobile */
  main{padding:14px 12px;max-width:100%;width:100%;box-sizing:border-box}
  main h1{font-size:20px;line-height:1.35;word-break:break-word}
  
  /* Header rows & actions wrap cleanly */
  .doc-header-row{flex-direction:column;align-items:flex-start;gap:8px}
  .doc-actions{width:100%;justify-content:space-between;gap:6px}
  .tool-btn{padding:7px 11px;font-size:12.5px;min-height:36px;justify-content:center}
  
  /* Copilot Drawer takes full screen on mobile */
  #copilot-drawer{width:100vw;right:-100vw;border-left:none}
  
  /* Index view sidebar expands cleanly without pushing content off-screen */
  .index-shell .side{position:static;width:100%;max-height:300px;overflow-y:auto;
                     -webkit-overflow-scrolling:touch;flex:none;border-right:none;border-bottom:1px solid #21262d;
                     margin-bottom:12px}

  /* Tables on mobile */
  .table-wrap{margin:10px 0}
  .table-wrap table{font-size:12px}
  .table-wrap th,.table-wrap td{padding:6px 8px}

  /* Pre & code on mobile */
  main pre{padding:10px;font-size:12px;border-radius:4px}
  pre.mermaid{padding:8px}
}
@media(min-width:821px){
  .mobile-bar{display:none !important}
  .side-backdrop{display:none !important}
}
"""


def render_list(cur: str | None) -> str:
    rows = collect()
    tag_counts: dict[str, int] = {}
    for r in rows:
        for t in r["tags"]:
            tag_counts[t] = tag_counts.get(t, 0) + 1

    sorted_tags = sorted(tag_counts.items(), key=lambda x: -x[1])
    tq = "&token=" + urllib.parse.quote(Handler.token or "") if Handler.token else ""

    chips_html = [f'<button type="button" class="t-chip active" data-tag="all">all <span class="t-cnt">{len(rows)}</span></button>']
    for t, count in sorted_tags[:14]:
        chips_html.append(f'<button type="button" class="t-chip" data-tag="{html.escape(t)}">#{html.escape(t)} <span class="t-cnt">{count}</span></button>')

    out = [
        '<div class="side">',
        '<div class="side-controls">',
        '  <input type="text" id="side-search" placeholder="Filter docs & tags..." autocomplete="off">',
        '  <div class="sort-bar">',
        '    <span class="sort-lbl">Sort:</span>',
        '    <button type="button" class="s-btn active" data-sort="recency">Newest</button>',
        '    <button type="button" class="s-btn" data-sort="alpha">A-Z</button>',
        '    <button type="button" class="s-btn" data-sort="source">Source</button>',
        '  </div>',
        '  <div class="tag-bar">' + "".join(chips_html) + '</div>',
        '</div>',
        '<div id="doc-list">'
    ]

    for r in rows:
        cls = "item cur" if r["path"] == cur else "item"
        when = time.strftime("%m-%d %H:%M", time.localtime(r["mtime"]))
        tags_str = ",".join(r["tags"])
        badges = "".join(f'<span class="tb">#{html.escape(t)}</span>' for t in r["tags"][:3])

        out.append(
            f'<a class="{cls}" href="/doc?p={urllib.parse.quote(r["path"])}{tq}" '
            f'data-path="{html.escape(r["path"])}" '
            f'data-title="{html.escape(r["title"].lower())}" '
            f'data-name="{html.escape(r["name"].lower())}" '
            f'data-source="{html.escape(r["source"])}" '
            f'data-tags="{html.escape(tags_str)}" '
            f'data-mtime="{r["mtime"]}">'
            f'<span class="t">{html.escape(r["title"][:60])}</span>'
            f'<span class="m">{when} · {r["bytes"]//1024}K · {html.escape(r["name"])}</span>'
            f'<span class="t-badges">{badges}</span></a>'
        )

    out.append("</div></div>")
    return "".join(out)


def sidebar_filter_script() -> str:
    return """
    <script>
    (function initSidebar() {
      const search = document.getElementById('side-search');
      const tagBar = document.querySelector('.tag-bar');
      const sortBtns = document.querySelectorAll('.s-btn');
      const list = document.getElementById('doc-list');
      if (!list) return;

      let activeTag = 'all';
      let activeQuery = '';
      let activeSort = 'recency';

      function filterItems() {
        const items = list.querySelectorAll('.item');
        items.forEach(el => {
          const t = el.dataset.title || '';
          const n = el.dataset.name || '';
          const tags = (el.dataset.tags || '').split(',');
          const matchQ = !activeQuery || t.includes(activeQuery) || n.includes(activeQuery) || tags.some(x => x.includes(activeQuery));
          const matchTag = (activeTag === 'all') || tags.includes(activeTag);
          el.style.display = (matchQ && matchTag) ? 'block' : 'none';
        });
      }

      if (search) {
        search.addEventListener('input', e => {
          activeQuery = e.target.value.toLowerCase().trim();
          filterItems();
        });
      }

      if (tagBar) {
        tagBar.addEventListener('click', e => {
          const btn = e.target.closest('.t-chip');
          if (!btn) return;
          tagBar.querySelectorAll('.t-chip').forEach(b => b.classList.remove('active'));
          btn.classList.add('active');
          activeTag = btn.dataset.tag;
          filterItems();
        });
      }

      sortBtns.forEach(b => {
        b.addEventListener('click', () => {
          sortBtns.forEach(x => x.classList.remove('active'));
          b.classList.add('active');
          activeSort = b.dataset.sort;
          const items = Array.from(list.querySelectorAll('.item'));
          items.sort((a, b) => {
            if (activeSort === 'recency') return Number(b.dataset.mtime) - Number(a.dataset.mtime);
            if (activeSort === 'alpha') return a.dataset.title.localeCompare(b.dataset.title);
            if (activeSort === 'source') return a.dataset.source.localeCompare(b.dataset.source) || (Number(b.dataset.mtime) - Number(a.dataset.mtime));
            return 0;
          });
          items.forEach(it => list.appendChild(it));
        });
      });

      const cur = list.querySelector('.item.cur');
      if (cur) cur.scrollIntoView({ block: 'center' });
    })();
    </script>
    """


def page_doc(path: str, token: str | None) -> bytes:
    p = resolve_doc_path(path)
    allowed = is_allowed_path(str(p))
    if not p.is_file() or not allowed:
        body = '<div class="del">not found or outside the runbook roots</div>'
        title = "not found"
        raw_text = ""
        tags = []
    else:
        try:
            raw_text = p.read_text(errors="replace")
            body = md_render.render(raw_text, token=token)
            tags = extract_tags(p, raw_text)
        except OSError as e:
            raw_text, body, title, tags = "", f'<div class="del">{html.escape(str(e))}</div>', "error", []
        else:
            title = next((l.lstrip("# ").strip() for l in raw_text.splitlines()
                          if l.startswith("#")), p.stem)
            body = re.sub(r"^<h1>.*?</h1>", "", body, count=1, flags=re.S)

    tok = f"?token={urllib.parse.quote(token)}" if token else ""
    tq = f"&token={urllib.parse.quote(token)}" if token else ""
    doc_tags_html = "".join(f'<span class="doc-tag-pill">#{html.escape(t)}</span>' for t in tags)

    main_html = f"""
    <div id="side-backdrop" class="side-backdrop" onclick="closeMobileSidebar()"></div>
    <main>
      <div class="mobile-bar">
        <button type="button" class="tool-btn" onclick="toggleMobileSidebar()">📚 Docs</button>
        <a class="tool-btn" href="/runbook{tok}">🏠 Index</a>
        <button type="button" class="tool-btn hilite" onclick="toggleCopilot()">🤖 Copilot</button>
        <button type="button" class="tool-btn" onclick="toggleEditor()">✏️ Edit</button>
      </div>

      <div class="doc-header-row">
        <a class="back" href="/runbook{tok}">&larr; all documents</a>
        <div class="doc-actions">
          <button id="btn-anno" class="tool-btn" onclick="if(window.Anno){{Anno.toggle()}}">📝 Notes</button>
          <button id="btn-edit" class="tool-btn" onclick="toggleEditor()">✏️ Edit</button>
          <button id="btn-copilot" class="tool-btn hilite" onclick="toggleCopilot()">🤖 Copilot</button>
          <a class="tool-btn dim" href="/doc/raw?p={urllib.parse.quote(str(p))}{tq}" target="_blank">⬇️ Raw</a>
        </div>
      </div>
      <h1>{html.escape(title[:160])}</h1>
      <div class="sub">{html.escape(str(p))}</div>
      <div class="doc-tags-row">{doc_tags_html}</div>

      <!-- Live Editor Pane (hidden by default) -->
      <div id="edit-pane" class="doc-editor-pane" style="display:none;">
        <div class="editor-bar">
          <button id="btn-save" class="tool-btn save-btn" onclick="saveDocument()">💾 Save to Disk</button>
          <button class="tool-btn" onclick="toggleEditor()">Cancel</button>
          <span id="save-status" class="status-msg"></span>
        </div>
        <textarea id="doc-editor" class="editor-area" spellcheck="false">{html.escape(raw_text)}</textarea>
      </div>

      <!-- Rendered Document View -->
      <div id="view-pane" class="doc-rendered">
        {body}
      </div>
    </main>

    <!-- Slide-over Copilot Drawer -->
    <div id="copilot-drawer">
      <div class="cp-header">
        <div class="cp-title">🤖 Document Copilot</div>
        <select id="cp-model" class="cp-select" onchange="updateContextInfo()">
          <option value="Spark-RTN" selected>Spark-RTN (4B 7700XT · Fast 131k)</option>
          <option value="Mellum-2.1-12B-A2.5B">Mellum Surgeon (12B V320 · Thinking)</option>
          <option value="Qwen3.8-35B-A3B-APEX-MiniPlus">APEX MiniPlus (35B V320 · 32k Heavy)</option>
        </select>
        <button class="cp-close" onclick="toggleCopilot()">✕</button>
      </div>
      <div class="cp-context">
        📄 <b>{html.escape(p.name)}</b> · {len(raw_text)//1024} KB (~{len(raw_text)//4:,} tok) · <span id="cp-ctx-info" style="color:#58a6ff;">~{max(1, (len(raw_text)//4) * 100 // 131072)}% of Spark 131k ctx</span>
      </div>
      <div class="cp-quick">
        <button type="button" onclick="sendQuick('Summarize this document in 3 concise bullet points.')">Summarize</button>
        <button type="button" onclick="sendQuick('Identify key takeaways and recommended hardware settings.')">Takeaways</button>
        <button type="button" onclick="sendQuick('Suggest 3 concrete improvements or missing details.')">Improvements</button>
        <button type="button" onclick="sendQuick('Review this document for errors or inconsistencies.')">Review</button>
      </div>
      <div id="cp-messages" class="cp-messages">
        <div class="cp-msg assistant">
          Hello! I have loaded <b>{html.escape(p.name)}</b> into context. Ask me anything about this document, or ask me to draft revisions or additions.
        </div>
      </div>
      <div class="cp-input-area">
        <textarea id="cp-input" placeholder="Ask about this document or ask for edits..." rows="2"></textarea>
        <button id="cp-send" onclick="sendPrompt()">➤</button>
      </div>
    </div>
    """

    client_script = f"""
    <script>
    const DOC_PATH = {json.dumps(str(p))};
    const AUTH_TOKEN = {json.dumps(token or "")};
    const DOC_BYTES = {len(raw_text)};
    const DOC_TOKENS = Math.round(DOC_BYTES / 4);

    function updateContextInfo() {{
      const model = document.getElementById('cp-model').value;
      const infoEl = document.getElementById('cp-ctx-info');
      if (!infoEl) return;
      let limit = 131072;
      let label = "Spark 131k";
      if (model.includes("Mellum")) {{ limit = 65536; label = "Mellum 65k"; }}
      else if (model.includes("APEX")) {{ limit = 32768; label = "APEX 32k"; }}
      const pct = Math.max(1, Math.round(DOC_TOKENS / limit * 100));
      infoEl.textContent = `~${{pct}}% of ${{label}} ctx`;
      if (pct > 75) {{
        infoEl.style.color = '#f85149';
      }} else {{
        infoEl.style.color = '#58a6ff';
      }}
    }}

    function toggleEditor() {{
      const vp = document.getElementById('view-pane');
      const ep = document.getElementById('edit-pane');
      const btn = document.getElementById('btn-edit');
      if (!vp || !ep) return;
      if (ep.style.display === 'none') {{
        ep.style.display = 'block';
        vp.style.display = 'none';
        btn.classList.add('active');
      }} else {{
        ep.style.display = 'none';
        vp.style.display = 'block';
        btn.classList.remove('active');
      }}
    }}

    async function saveDocument() {{
      const st = document.getElementById('save-status');
      const btn = document.getElementById('btn-save');
      const content = document.getElementById('doc-editor').value;
      st.textContent = 'Saving...';
      st.className = 'status-msg';
      btn.disabled = true;

      try {{
        const url = '/doc/save' + (AUTH_TOKEN ? '?token=' + encodeURIComponent(AUTH_TOKEN) : '');
        const res = await fetch(url, {{
          method: 'POST',
          headers: {{
            'Content-Type': 'application/json',
            ...(AUTH_TOKEN ? {{ 'X-Runbook-Token': AUTH_TOKEN }} : {{}})
          }},
          body: JSON.stringify({{ path: DOC_PATH, content: content }})
        }});
        if (!res.ok) throw new Error('Save failed with status ' + res.status);
        const data = await res.json();
        st.textContent = 'Saved (' + data.bytes + ' bytes)! Reloading...';
        st.className = 'status-msg ok';
        setTimeout(() => window.location.reload(), 800);
      }} catch (err) {{
        st.textContent = 'Error: ' + err.message;
        st.className = 'status-msg bad';
        btn.disabled = false;
      }}
    }}

    function toggleCopilot() {{
      const d = document.getElementById('copilot-drawer');
      const b = document.getElementById('btn-copilot');
      if (!d) return;
      d.classList.toggle('open');
      if (b) b.classList.toggle('active', d.classList.contains('open'));
    }}

    function sendQuick(promptText) {{
      const d = document.getElementById('copilot-drawer');
      if (!d.classList.contains('open')) toggleCopilot();
      const input = document.getElementById('cp-input');
      input.value = promptText;
      sendPrompt();
    }}

    const chatHistory = [];

    async function sendPrompt() {{
      const input = document.getElementById('cp-input');
      const msgs = document.getElementById('cp-messages');
      const sendBtn = document.getElementById('cp-send');
      const model = document.getElementById('cp-model').value;
      const text = input.value.trim();
      if (!text) return;

      input.value = '';
      sendBtn.disabled = true;

      const uMsg = document.createElement('div');
      uMsg.className = 'cp-msg user';
      uMsg.textContent = text;
      msgs.appendChild(uMsg);
      chatHistory.push({{ role: 'user', content: text }});

      const aMsg = document.createElement('div');
      aMsg.className = 'cp-msg assistant';
      aMsg.innerHTML = '<span class="cp-cursor">● Thinking...</span>';
      msgs.appendChild(aMsg);
      msgs.scrollTop = msgs.scrollHeight;

      let accumulated = '';
      try {{
        const url = '/doc/chat' + (AUTH_TOKEN ? '?token=' + encodeURIComponent(AUTH_TOKEN) : '');
        const res = await fetch(url, {{
          method: 'POST',
          headers: {{
            'Content-Type': 'application/json',
            ...(AUTH_TOKEN ? {{ 'X-Runbook-Token': AUTH_TOKEN }} : {{}})
          }},
          body: JSON.stringify({{
            path: DOC_PATH,
            model: model,
            messages: chatHistory,
            stream: true
          }})
        }});

        if (!res.ok) throw new Error('Chat failed with status ' + res.status);

        const reader = res.body.getReader();
        const decoder = new TextDecoder();
        let buffer = '';

        while (true) {{
          const {{ done, value }} = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, {{ stream: true }});
          const lines = buffer.split('\\n');
          buffer = lines.pop();

          for (const line of lines) {{
            const trimmed = line.trim();
            if (!trimmed.startsWith('data: ')) continue;
            const payload = trimmed.slice(6);
            if (payload === '[DONE]') continue;
            try {{
              const data = JSON.parse(payload);
              if (data.error) {{
                accumulated += '\\n\\n⚠️ **Error from model server:** ' + data.error;
                aMsg.innerHTML = renderSimpleMarkdown(accumulated);
                continue;
              }}
              const choices = data.choices || [];
              if (choices.length > 0) {{
                const delta = choices[0].delta || {{}};
                const chunk = delta.content || delta.reasoning_content || '';
                if (chunk) {{
                  accumulated += chunk;
                  aMsg.innerHTML = renderSimpleMarkdown(accumulated);
                  msgs.scrollTop = msgs.scrollHeight;
                }}
              }}
            }} catch(e) {{}}
          }}
        }}

        if (!accumulated) {{
          aMsg.innerHTML = '<em>No response received.</em>';
        }} else {{
          chatHistory.push({{ role: 'assistant', content: accumulated }});
          attachCodeActions(aMsg);
        }}
      }} catch (err) {{
        aMsg.innerHTML = '<span class="status-msg bad">Error: ' + err.message + '</span>';
      }} finally {{
        sendBtn.disabled = false;
        msgs.scrollTop = msgs.scrollHeight;
      }}
    }}

    function renderSimpleMarkdown(md) {{
      let out = md.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
      out = out.replace(/```([a-z0-9_-]*)\\n([\\s\\S]*?)```/g, (m, lang, code) => {{
        return '<pre><code class="lang-' + lang + '">' + code + '</code></pre>';
      }});
      out = out.replace(/`([^`]+)`/g, '<code>$1</code>');
      out = out.replace(/\\*\\*([^\\*]+)\\*\\*/g, '<strong>$1</strong>');
      out = out.replace(/^\\s*-\\s+(.+)$/gm, '<li>$1</li>');
      out = out.replace(/\\n/g, '<br>');
      return out;
    }}

    function attachCodeActions(container) {{
      container.querySelectorAll('pre code').forEach(codeEl => {{
        const pre = codeEl.parentElement;
        if (pre.querySelector('.cp-actions')) return;
        const bar = document.createElement('div');
        bar.className = 'cp-actions';
        bar.innerHTML = `
          <button class="cp-btn" onclick="navigator.clipboard.writeText(this.closest('pre').querySelector('code').innerText)">📋 Copy</button>
          <button class="cp-btn" onclick="applyCodeToEditor(this.closest('pre').querySelector('code').innerText)">✏️ Apply to Editor</button>
        `;
        pre.appendChild(bar);
      }});
    }}

    function applyCodeToEditor(code) {{
      const ep = document.getElementById('edit-pane');
      const editor = document.getElementById('doc-editor');
      const st = document.getElementById('save-status');
      if (ep.style.display === 'none') {{
        toggleEditor();
      }}
      editor.value = code;
      st.textContent = 'Applied from Copilot! Click "Save to Disk" to persist.';
      st.className = 'status-msg hilite';
      editor.scrollTop = 0;
    }}
    function toggleMobileSidebar() {{
      const side = document.querySelector('.side');
      const bd = document.getElementById('side-backdrop');
      if (side) {{
        side.classList.toggle('open');
        if (bd) bd.classList.toggle('active', side.classList.contains('open'));
      }}
    }}
    function closeMobileSidebar() {{
      const side = document.querySelector('.side');
      const bd = document.getElementById('side-backdrop');
      if (side) side.classList.remove('open');
      if (bd) bd.classList.remove('active');
    }}
    </script>
    """

    body = f'<div class="shell doc-shell">{render_list(str(p))}{main_html}</div>{sidebar_filter_script()}{client_script}{annotation_assets(p) if allowed else ""}'
    return nav.page_shell(title[:80], body, CSS, current="runbook", token=token)


CHAT_URL = "http://127.0.0.1:8080/v1/chat/completions"

# Char budget of the document pasted into the Copilot system prompt, per lane.
# Sized from each model's context window with room left for the reply.
CHAT_DOC_CHARS = {
    "Spark-RTN": 120000,
    "Mellum-2.1-12B-A2.5B": 60000,
    "Qwen3.8-35B-A3B-APEX-MiniPlus": 35000,
}


def chat_request(doc_path: str, model: str, user_msgs: list[dict]) -> dict:
    """Build the upstream llama-swap request for the in-page Copilot.

    Shared by the standalone viewer and the Hermes dashboard plugin so the two
    Copilots cannot answer with different prompts or context budgets.
    """
    max_chars = CHAT_DOC_CHARS.get(model, 60000)
    doc_text = ""
    if doc_path and is_allowed_path(doc_path):
        try:
            raw = Path(doc_path).read_text(errors="replace")
            doc_text = raw[:max_chars]
            if len(raw) > max_chars:
                doc_text += (
                    f"\n\n[... Note: Context trimmed to first {max_chars // 1000}k "
                    f"chars for model context safety ...]"
                )
        except OSError:
            pass

    system_content = (
        "You are an expert AI editor and collaborator assisting with this system document.\n"
        f"DOCUMENT PATH: {doc_path}\n\n"
        "CURRENT DOCUMENT CONTENT:\n"
        f"```markdown\n{doc_text}\n```\n\n"
        "Help the user analyze, answer questions about, or draft revisions for this document. "
        "Always respond in concise English unless explicitly asked otherwise. "
        "When suggesting edits or new sections, provide complete, clean markdown blocks "
        "that can be directly applied."
    )
    messages = [{"role": "system", "content": system_content}]
    for m in user_msgs:
        if isinstance(m, dict) and m.get("role") in ("user", "assistant"):
            messages.append({"role": m["role"], "content": str(m.get("content", ""))})
    return {
        "model": model,
        "messages": messages,
        "stream": True,
        "temperature": 0.2,
    }


def _asset_version() -> str:
    """Cache-buster for the shared annotation client.

    The files are rewritten in place as the layer changes; without this the
    browser happily keeps the previous build and the fix "does not work". Both
    files are hashed: versioning on annot.js alone left a stale annot.css in
    cache every time only the stylesheet changed.
    """
    base = Path(__file__).with_name("static")
    newest = 0
    for name in ("annot.js", "annot.css"):
        try:
            newest = max(newest, int((base / name).stat().st_mtime))
        except OSError:
            continue
    return str(newest) or "0"


def annotation_assets(p: Path) -> str:
    """Script/CSS tags that turn a rendered doc into an annotatable surface.

    The same client file serves the Hermes dashboard plugin; only the endpoint
    differs, so the two surfaces cannot drift apart.
    """
    cfg = {
        "endpoint": "/annot/api",
        "doc": str(p),
        "token": "",
        "root": "#view-pane",
    }
    cfg_json = json.dumps(cfg).replace("<", "\\u003c")
    v = _asset_version()
    return (
        f'<link rel="stylesheet" href="/static/annot.css?v={v}">'
        f"<script>window.ANNO_CFG={cfg_json};</script>"
        f'<script src="/static/annot.js?v={v}" defer></script>'
        "<script>window.addEventListener('DOMContentLoaded',function(){"
        "if(window.Anno)Anno.mount();});</script>"
    )


def _annot_target(doc: str) -> tuple[str, str]:
    """Validate a client-supplied doc path; return (store key, absolute path).

    Every annotation request funnels through here, so a note can never be
    attached to a file outside the runbook roots.
    """
    if not doc or not is_allowed_path(doc):
        raise ValueError("path outside the runbook roots")
    p = resolve_doc_path(doc)
    if not p.is_file():
        raise ValueError(f"no such document: {doc}")
    return annot_store.key_for(p), str(p)


def _annot_state(doc: str) -> dict:
    key, src = _annot_target(doc)
    items = annot_store.load(key)
    return {
        "doc": src,
        "key": key,
        "items": items,
        "stale": {r["id"]: annot_store.is_stale(r) for r in items if r.get("id")},
    }


def annot_api_list(doc: str) -> dict:
    return _annot_state(doc)


_ANNO_FIELDS = (
    "kind", "exact", "points", "color", "note", "tags",
    "prefix", "suffix", "heading", "block_key", "space",
)


def _annot_payload(payload: dict | None, body: dict | None = None) -> dict:
    """Accept either the nested ``payload`` object or a flattened body.

    An older client posted ``{path, op, kind:'ink', points:[...]}`` with no
    ``payload`` wrapper. The handler then saw an empty payload, defaulted the
    kind to ``text`` and answered 400 "empty exact" — a save that looked like a
    server fault but was only a field layout. Both shapes resolve here.
    """
    p = dict(payload or {})
    if not p and body:
        p = {k: body[k] for k in _ANNO_FIELDS if body.get(k) is not None}
    if not p.get("kind"):
        p["kind"] = "ink" if p.get("points") else "text"
    return p


def annot_api_add(doc: str, payload: dict, body: dict | None = None) -> dict:
    key, src = _annot_target(doc)
    annot_store.add(key, src, _annot_payload(payload, body))
    return _annot_state(doc)


def annot_api_delete(doc: str, ident: str) -> dict:
    key, _ = _annot_target(doc)
    if ident:
        annot_store.delete(key, ident)
    return _annot_state(doc)


def annot_api_export(doc: str) -> dict:
    _, src = _annot_target(doc)
    out = annot_store.export_markdown(src, HOME / "journal", dt.date.today())
    return {"file": str(out)}


def page_annotations(token: str | None) -> bytes:
    """Every note across every doc, newest first. Review surface for a session."""
    data = annot_store.load_all()
    rows = []
    for key, recs in data.items():
        for r in recs:
            rows.append(r)
    rows.sort(key=lambda r: r.get("created", ""), reverse=True)
    tok = f"?token={urllib.parse.quote(token)}" if token else ""
    if not rows:
        inner = '<p class="del">No annotations yet. Select text in any doc to add one.</p>'
    else:
        parts = [f'<p class="anno-meta">{len(rows)} note(s) across {len(data)} doc(s)</p>']
        for r in rows:
            stale = annot_store.is_stale(r)
            badge = ' <span class="anno-stale">stale anchor</span>' if stale else ""
            tags = " ".join(f'<span class="doc-tag-pill">#{html.escape(t)}</span>'
                            for t in (r.get("tags") or []))
            link_tail = ("&" + tok[1:]) if tok else ""
            link = f'/doc?p={urllib.parse.quote(r.get("doc_path", ""))}{link_tail}'
            shown = " ".join((r.get("exact") or r.get("block_key") or "").split())
            label = f'{r.get("kind", "text")} · {Path(r.get("doc_path", "") or "?").name}'
            parts.append(
                '<div class="anno-row">'
                f'<div class="anno-row-hd"><a href="{link}">{html.escape(label)}</a>'
                f'<span class="anno-when">{html.escape(r.get("created", ""))}</span>{badge}</div>'
                f'<blockquote>{html.escape(shown[:400])}</blockquote>'
                f'<div class="anno-note-body">{html.escape(r.get("note", ""))}</div>'
                f'<div class="anno-tagrow">{tags}</div>'
                '</div>')
        inner = "".join(parts)
    body = (f'<div class="shell index-shell">{render_list(None)}<main>'
            '<link rel="stylesheet" href="/static/annot.css">'
            f'<h1>Annotations</h1>{inner}</main></div>')
    return nav.page_shell("annotations", body, CSS, current="runbook", token=token)


def page_index(token: str | None) -> bytes:
    rows = collect()
    tok = f"?token={urllib.parse.quote(token)}" if token else ""
    tq = "&token=" + urllib.parse.quote(token or "") if token else ""

    recent = "".join(
        f'<li><a href="/doc?p={urllib.parse.quote(r["path"])}{tq}">'
        f'{html.escape(r["title"][:70])}</a> '
        f'<span class="sub">— {r["source"]}, '
        f'{time.strftime("%H:%M", time.localtime(r["mtime"]))}</span></li>'
        for r in rows[:12])

    try:
        import svc_standard
        snap = svc_standard.gather(do_probe=False)
        base = None
        if svc_standard.STATE.is_file():
            base = json.loads(svc_standard.STATE.read_text())
        regs = svc_standard.flag_regressions(snap, base)
    except Exception as e:
        snap, regs = None, []

    svc_rows = ""
    if snap:
        for name, e in sorted(snap["services"].items()):
            ok = e.get("healthy")
            bits = []
            if e.get("http"):
                bits.append(f"http {e['http']['code']}")
            if e.get("result"):
                bits.append(f"result={e['result']}")
            u = e.get("url")
            if u:
                tq = "&token=" + urllib.parse.quote(token or "") if token else ""
                link_url = u + ("&" if "?" in u else "?") + tq[1:] if tq else u
                label = f'<a href="{html.escape(link_url)}" target="_blank" rel="noopener">{html.escape(name)}</a>'
            else:
                label = html.escape(name)
            svc_rows += (f'<tr><td>{label}</td>'
                         f'<td class="{"ok" if ok else "bad"}">{"OK" if ok else "FAIL"}</td>'
                         f'<td>{html.escape(e.get("active","?"))}</td>'
                         f'<td class="dim">{html.escape(" ".join(bits))}</td></tr>')
        tmr_rows = ""
        for name, e in sorted(snap["timers"].items()):
            nxt = e.get("next", "-")
            nxt = (time.strftime("%m-%d %H:%M", time.localtime(nxt))
                   if nxt[:10].isdigit() else nxt)
            ok = e.get("healthy")
            tmr_rows += (f'<tr><td>{html.escape(name)}</td>'
                         f'<td class="{"ok" if ok else "bad"}">{"OK" if ok else "FAIL"}</td>'
                         f'<td colspan="2" class="dim">next {html.escape(nxt)}</td></tr>')

    banner = ""
    if regs:
        banner = (f'<div class="alert"><b>{len(regs)} regression(s)</b><br>' +
                  "".join(f"• {html.escape(r)}<br>" for r in regs) + "</div>")

    extra_css = ('.ok{color:#3fb950} .bad{color:#f85149} .dim{color:#6e7681}'
                '.alert{background:#3d1518;border:1px solid #f85149;border-radius:6px;'
                'padding:10px 14px;margin:12px 0;color:#ffa198}'
                'table{border-collapse:collapse;width:100%;font-size:13px}'
                'td{border-bottom:1px solid #21262d;padding:5px 9px;text-align:left}')
    body = (f'<div class="shell index-shell">{render_list(None)}<main>'
            f'<h1>runbook</h1>'
            f'<div class="sub">{len(rows)} markdown documents · '
            f'auto-refresh 60s · {dt.datetime.now():%Y-%m-%d %H:%M}</div>'
            f'{banner}'
            f'<h2>services</h2><table>{svc_rows or "<tr><td colspan=4 class=dim>n/a</td></tr>"}</table>'
            f'<h2>watchers</h2><table>{tmr_rows or ""}</table>'
            f'<p class="sub" style="margin-top:8px">Registrations: '
            f'<code>overnight/tools/svc_standard.py</code>. Requirements: '
            f'<code>overnight/tools/reqcheck.py</code>. Both re-probe live on every load.</p>'
            f'<h2>most recent documents</h2><ul>{recent}</ul>'
            f'</main></div>{sidebar_filter_script()}')
    return nav.page_shell("runbook", body, CSS + extra_css,
                          current="runbook", token=token, refresh=60)


class Handler(BaseHTTPRequestHandler):
    token: str | None = None

    def _get_token(self, q: dict) -> tuple[str | None, bool]:
        """Extract auth token from query, cookie, or header. Return (token, should_set_cookie)."""
        got_query = q.get("token", [None])[0]
        if got_query:
            return got_query, True

        raw_cookie = self.headers.get("Cookie", "")
        if raw_cookie:
            try:
                import http.cookies
                cookie = http.cookies.SimpleCookie(raw_cookie)
                if "runbook_token" in cookie:
                    return cookie["runbook_token"].value, False
            except Exception:
                pass

        got_hdr = self.headers.get("X-Runbook-Token") or self.headers.get("X-Journal-Token")
        if got_hdr:
            return got_hdr, False

        return None, False

    def _authed(self, q: dict) -> tuple[bool, str | None, bool]:
        if not self.token:
            return True, None, False
        import hmac
        req_token, set_cookie = self._get_token(q)
        if req_token and hmac.compare_digest(req_token, self.token):
            return True, req_token, set_cookie
        return False, None, False

    def _send_json(self, code: int, obj) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        raw = self.path.split("?", 1)[1] if "?" in self.path else ""
        q = urllib.parse.parse_qs(raw)
        p = self.path.split("?")[0]
        if p == "/healthz":
            body = nav.HEALTH_BODY
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if p.startswith("/static/"):
            rel = p[len("/static/"):]
            static_file = (Path(__file__).parent / "static" / rel).resolve()
            static_root = (Path(__file__).parent / "static").resolve()
            if static_file.is_file() and str(static_file).startswith(str(static_root)):
                raw = static_file.read_bytes()
                ctype = "application/javascript" if rel.endswith(".js") else "text/css" if rel.endswith(".css") else "text/plain"
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Cache-Control", "public, max-age=86400")
                self.end_headers()
                self.wfile.write(raw)
                return
            self.send_error(404, "not found")
            return

        authed, eff_token, should_set_cookie = self._authed(q)
        if not authed:
            self.send_error(401, "bad or missing token")
            return

        if p == "/annot/api":
            try:
                self._send_json(200, annot_api_list(q.get("p", [""])[0]))
            except ValueError as e:
                self._send_json(400, {"error": str(e)})
            return

        if p == "/doc/raw":
            doc_path = q.get("p", [""])[0]
            if not is_allowed_path(doc_path) or not Path(doc_path).is_file():
                self.send_error(404, "not found or not allowed")
                return
            try:
                raw_body = Path(doc_path).read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(raw_body)))
                if should_set_cookie and self.token:
                    self.send_header("Set-Cookie", f"runbook_token={self.token}; Path=/; SameSite=Lax; Max-Age=2592000")
                self.end_headers()
                self.wfile.write(raw_body)
            except OSError as e:
                self.send_error(500, str(e))
            return

        tok_to_pass = eff_token or self.token
        if p == "/doc":
            body = page_doc(q.get("p", [""])[0], tok_to_pass)
        elif p == "/annot":
            body = page_annotations(tok_to_pass)
        else:
            body = page_index(tok_to_pass)

        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if should_set_cookie and self.token:
            self.send_header("Set-Cookie", f"runbook_token={self.token}; Path=/; SameSite=Lax; Max-Age=2592000")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):  # noqa: N802
        raw_q = self.path.split("?", 1)[1] if "?" in self.path else ""
        query = urllib.parse.parse_qs(raw_q)
        path = self.path.split("?")[0]

        authed, _, _ = self._authed(query)
        if not authed:
            self.send_error(401, "bad or missing token")
            return

        if path == "/annot/api":
            try:
                length = int(self.headers.get("Content-Length", 0))
                payload = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
                doc = str(payload.get("path", ""))
                op = str(payload.get("op", "add"))
                if op == "add":
                    state = annot_api_add(doc, payload.get("payload") or {}, payload)
                elif op == "delete":
                    state = annot_api_delete(doc, str(payload.get("id", "")))
                elif op == "clear":
                    annot_store.clear(_annot_target(doc)[0])
                    state = _annot_state(doc)
                else:
                    self._send_json(400, {"error": f"unknown op: {op}"})
                    return
            except ValueError as e:
                self._send_json(400, {"error": str(e)})
                return
            except Exception as e:  # noqa: BLE001 - surface write failures to the UI
                self._send_json(500, {"error": str(e)})
                return
            self._send_json(200, state)
            return

        if path == "/annot/api/export":
            try:
                length = int(self.headers.get("Content-Length", 0))
                payload = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
                self._send_json(200, annot_api_export(str(payload.get("path", ""))))
            except ValueError as e:
                self._send_json(400, {"error": str(e)})
            except Exception as e:  # noqa: BLE001
                self._send_json(500, {"error": str(e)})
            return

        if path == "/doc/save":
            try:
                length = int(self.headers.get("Content-Length", 0))
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
                doc_path = payload.get("path")
                content = payload.get("content")
                if not doc_path or content is None:
                    self.send_error(400, "missing path or content")
                    return
                if not is_allowed_path(doc_path):
                    self.send_error(403, "path not allowed")
                    return
                target = Path(doc_path)
                tmp = target.with_suffix(".md.tmp")
                tmp.write_text(content, encoding="utf-8")
                tmp.replace(target)
                body = json.dumps({"status": "ok", "bytes": len(content.encode("utf-8"))}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except Exception as e:
                self.send_error(500, f"save error: {e}")
            return

        if path == "/doc/chat":
            try:
                length = int(self.headers.get("Content-Length", 0))
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
                doc_path = payload.get("path", "")
                model = payload.get("model", "Spark-RTN")
                user_msgs = payload.get("messages", [])
                upstream_payload = chat_request(doc_path, model, user_msgs)

                req = urllib.request.Request(
                    CHAT_URL,
                    data=json.dumps(upstream_payload).encode("utf-8"),
                    headers={"Content-Type": "application/json"}
                )

                with urllib.request.urlopen(req, timeout=180) as r:
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                    self.send_header("Cache-Control", "no-cache")
                    self.send_header("Connection", "keep-alive")
                    self.end_headers()
                    while True:
                        line = r.readline()
                        if not line:
                            break
                        self.wfile.write(line)
                        self.wfile.flush()
            except urllib.error.HTTPError as e:
                err_body = ""
                try:
                    err_body = e.read().decode("utf-8")
                except Exception:
                    pass
                detail = f"HTTP {e.code}: {e.reason}"
                if e.code == 429:
                    detail += " (Model lane is busy running a task or swap. Try Spark-RTN on Card 0 or retry shortly.)"
                elif err_body:
                    try:
                        parsed = json.loads(err_body)
                        detail += f" - {parsed.get('error', {}).get('message', err_body[:100])}"
                    except Exception:
                        detail += f" - {err_body[:100]}"
                err_data = f"data: {json.dumps({'error': detail})}\n\n".encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.end_headers()
                self.wfile.write(err_data)
                self.wfile.flush()
            except Exception as e:
                err_data = f"data: {json.dumps({'error': str(e)})}\n\n".encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.end_headers()
                self.wfile.write(err_data)
                self.wfile.flush()
            return

        self.send_error(404)

    def do_DELETE(self):  # noqa: N802
        raw_q = self.path.split("?", 1)[1] if "?" in self.path else ""
        q = urllib.parse.parse_qs(raw_q)
        p = self.path.split("?")[0]
        authed, _, _ = self._authed(q)
        if not authed:
            self._send_json(401, {"error": "bad or missing token"})
            return
        if p != "/annot/api":
            self._send_json(404, {"error": "not found"})
            return
        try:
            state = annot_api_delete(q.get("p", [""])[0], q.get("id", [""])[0])
        except ValueError as e:
            self._send_json(400, {"error": str(e)})
            return
        except Exception as e:  # noqa: BLE001
            self._send_json(500, {"error": str(e)})
            return
        self._send_json(200, state)

    def log_message(self, *a):
        pass


def main() -> int:
    ap = argparse.ArgumentParser(prog="runbook-viewer")
    ap.add_argument("--port", type=int, default=8892)
    ap.add_argument("--token", default=os.environ.get("RUNBOOK_TOKEN"))
    ap.add_argument("--once", action="store_true")
    args = ap.parse_args()

    if args.once:
        print(page_index(args.token))
        return 0

    Handler.token = args.token
    srv = ThreadingHTTPServer((TAILSCALE_IP, args.port), Handler)
    print(f"runbook on http://{TAILSCALE_IP}:{args.port}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())