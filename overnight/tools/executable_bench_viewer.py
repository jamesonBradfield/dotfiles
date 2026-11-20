#!/usr/bin/env python3
"""Serve overnight benchmark + report results over Tailscale.

Binds to the tailscale0 address only. Reads the reports dir and the
benchmark log dir, renders a single self-contained HTML index.

Usage:
    bench-viewer --root DIR [--port N] [--once]
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import nav  # noqa: E402

TAILSCALE_IP = "100.111.129.0"


def render_index(root: Path, token: str | None = None) -> str:
    reports = sorted(root.glob("*.md"))
    jsons = sorted(root.glob("*.json"))

    # Live status from the worker's stdout log + transcript.
    log_path = root.parent / "worker.log"
    transcript = root.parent / "transcript.jsonl"
    status_html = "<div class='empty'>no worker log yet</div>"
    recent: list[str] = []
    if transcript.is_file():
        try:
            lines = transcript.read_text(errors="replace").splitlines()[-14:]
            for line in lines:
                d = json.loads(line)
                ev = d.get("event", "")
                if ev == "exec":
                    recent.append(f"exec &nbsp;<b>{html.escape(d.get('tool',''))}</b> {html.escape(' '.join(d.get('args',[])))}")
                elif ev == "tool_result":
                    r = re.sub(r"\s+", " ", str(d.get("result", "")))[:110]
                    recent.append(f"{html.escape(d.get('fn',''))} &nbsp;<span class='dim'>{html.escape(r)}</span>")
                elif ev == "report":
                    recent.append(f"<span class='ok'>report written</span> {html.escape(d.get('slug',''))}")
                elif ev == "task_done":
                    recent.append(f"<span class='ok'>task done</span> {html.escape(d.get('slug',''))}")
                elif ev in ("empty_response", "loop_break", "done_without_report"):
                    recent.append(f"<span class='warn'>{html.escape(ev)}</span> {html.escape(d.get('slug',''))}")
        except (OSError, json.JSONDecodeError):
            pass
    if recent:
        status_html = "".join(f"<div class='line'>{r}</div>" for r in recent)

    rows = []
    for p in reports:
        try:
            text = p.read_text(errors="replace")
        except OSError:
            continue
        title = next(
            (l.lstrip("# ").strip() for l in text.splitlines() if l.startswith("#")), p.stem
        )
        rows.append(
            f"""<tr onclick="show('{html.escape(p.name)}')">
  <td class="name">{html.escape(p.name)}</td>
  <td>{html.escape(title)}</td>
  <td class="num">{len(text)}</td>
  <td class="num">{time.strftime('%H:%M', time.localtime(p.stat().st_mtime))}</td>
</tr>
<tr class="detail" id="d-{html.escape(p.name)}"><td colspan="4"><pre>{html.escape(text)}</pre></td></tr>"""
        )

    extra = []
    for p in jsons:
        try:
            data = json.loads(p.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        extra.append(f"<li><b>{html.escape(p.name)}</b> — <code>{html.escape(json.dumps(data)[:600])}</code></li>")

    body = f"""<div>
<style>
 :root {{ color-scheme: dark; }}
 body {{ background:#0d1117; color:#c9d1d9; font:14px/1.5 ui-monospace,SFMono-Regular,Menlo,monospace; margin:0; padding:24px; }}
 h1 {{ font-size:18px; color:#58a6ff; margin:0 0 4px; }}
 h2 {{ font-size:14px; color:#c9d1d9; margin:28px 0 8px; }}
 .sub {{ color:#8b949e; font-size:12px; margin-bottom:20px; }}
 .panel {{ background:#161b22; border:1px solid #21262d; border-radius:6px; padding:12px 14px; margin-bottom:8px; }}
 .line {{ font-size:12px; padding:2px 0; border-bottom:1px solid #1c2128; }}
 .line:last-child {{ border-bottom:0; }}
 .dim {{ color:#6e7681; }}
 .ok {{ color:#3fb950; }} .warn {{ color:#d29922; }}
 table {{ border-collapse:collapse; width:100%; margin-bottom:24px; }}
 td,th {{ border-bottom:1px solid #21262d; padding:7px 10px; text-align:left; vertical-align:top; }}
 th {{ color:#8b949e; font-weight:600; font-size:12px; text-transform:uppercase; }}
 tr.name {{ cursor:pointer; }} tr.name:hover {{ background:#161b22; }}
 td.num {{ text-align:right; color:#8b949e; white-space:nowrap; }}
 .detail {{ display:none; }} .detail.open {{ display:table-row; }}
 pre {{ white-space:pre-wrap; margin:0; padding:14px; background:#161b22;
        border-left:3px solid #58a6ff; font-size:12px; max-height:60vh; overflow:auto; }}
 .empty {{ color:#8b949e; font-style:italic; padding:14px; }}
 ul {{ padding-left:18px; }}
</style>
<h1>overnight results</h1>
<div class="sub">root={html.escape(str(root))} · auto-refresh 30s · {time.strftime('%Y-%m-%d %H:%M:%S')}</div>
<h2>live activity</h2>
<div class="panel">{status_html}</div>
<h2>reports ({len(reports)})</h2>
{"<table><tr><th>file</th><th>title</th><th>bytes</th><th>mtime</th></tr>" + "".join(rows) + "</table>" if rows else "<div class='empty'>no reports yet</div>"}
{f"<h2>json</h2><ul>{''.join(extra)}</ul>" if extra else ""}
<script>
function show(n){{
  var e=document.getElementById('d-'+n);
  if(!e)return;
  var was=e.classList.contains('open');
  document.querySelectorAll('.detail.open').forEach(function(x){{x.classList.remove('open')}});
  if(!was)e.classList.add('open');
}}
</script>
</div>"""
    # This page carries its own <style> block inside the body, so the shell
    # receives no extra CSS.
    return nav.page_shell("overnight results", body, "",
                          current="bench", token=token, refresh=30)


class Handler(BaseHTTPRequestHandler):
    root: Path = Path(".")

    def do_GET(self):  # noqa: N802
        raw = self.path.split("?", 1)[1] if "?" in self.path else ""
        q = urllib.parse.parse_qs(raw)
        token = q.get("token", [None])[0] or self.headers.get("X-Runbook-Token")
        path = self.path.split("?")[0]
        if path == "/healthz":
            # A service with no health endpoint cannot be probed, which means
            # its regressions cannot be detected automatically.
            body = b'{"status":"ok"}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if path in ("/", "/index.html"):
            body = render_index(self.root, token=token)
            ctype = "text/html; charset=utf-8"
        elif path.endswith(".md") and "/" not in path[1:]:
            f = self.root / path[1:]
            if not f.is_file():
                self.send_error(404)
                return
            body = f.read_bytes()
            ctype = "text/plain; charset=utf-8"
        elif path.endswith(".json") and "/" not in path[1:]:
            f = self.root / path[1:]
            if not f.is_file():
                self.send_error(404)
                return
            body = f.read_bytes()
            ctype = "application/json"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):  # silence per-request logging
        pass


def main() -> int:
    ap = argparse.ArgumentParser(prog="bench-viewer")
    ap.add_argument("--root", default="/home/jamesontb/overnight/reports")
    ap.add_argument("--port", type=int, default=8890)
    ap.add_argument("--once", action="store_true", help="render to stdout and exit")
    args = ap.parse_args()

    root = Path(args.root)
    root.mkdir(parents=True, exist_ok=True)

    if args.once:
        print(render_index(root))
        return 0

    Handler.root = root
    ip = TAILSCALE_IP
    srv = ThreadingHTTPServer((ip, args.port), Handler)
    print(f"serving {root} on http://{ip}:{args.port}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())