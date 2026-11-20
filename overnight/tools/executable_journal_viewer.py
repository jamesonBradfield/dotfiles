#!/usr/bin/env python3
"""Journal thread: the daily entry, the nudge state, and the two clouds.

Separate process/port from the benchmark viewer so this stays its own
thread -- it is a writing exercise, not telemetry.

Usage:
    journal-viewer [--dir DIR] [--port N] [--once]
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import os
import re
import subprocess
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import journal_analytics as ja  # noqa: E402
import nav  # noqa: E402

TAILSCALE_IP = "100.111.129.0"
DEFAULT_DIR = Path.home() / "journal"
PROMPT_TOOL = Path(__file__).parent / "journal_prompt.py"
NUDGE_TOOL = Path(__file__).parent / "journal_nudge.sh"


def entry_state(p: Path) -> tuple[bool, str]:
    """(filled, blank_count) for one entry."""
    if not p.is_file():
        return False, 3
    try:
        body = re.sub(r"<!--.*?-->", "", p.read_text(errors="replace"), flags=re.S)
    except OSError:
        return False, 3
    parsed = ja.parse_entry(p)
    blanks = sum(0 if parsed.get(k) else 1 for k in ("wants", "but", "should"))
    return blanks == 0, blanks


def nudge_state(today: Path) -> str:
    now = dt.datetime.now()
    filled, _ = entry_state(today)
    if not today.is_file():
        return "no entry yet today — created at 08:00"
    if filled:
        return "filled in — no more nudges today"
    due = {"nudge 1 (09:30)": dt.time(9, 30), "nudge 2 (11:30)": dt.time(11, 30),
           "nudge 3 (14:30)": dt.time(14, 30)}
    for label, t in due.items():
        if now.time() >= t:
            return f"still blank after {label} — next: " + (
                "nothing, last nudge sent" if t == dt.time(14, 30)
                else ("nudge 2 (11:30)" if t == dt.time(9, 30) else "nudge 3 (14:30)"))
    return "still blank — first nudge at 09:30"


def render(root: Path, query: dict | None = None) -> str:
    today = root / f"{dt.date.today().isoformat()}.md"
    rows = ja.collect(root)
    filled = [r for r in rows if r["filled"]]
    b = ja.buckets(rows)
    cloud_are = ja.svg_cloud(b["are"], height=320, title="where priorities ARE  (wants + what blocks you)")
    cloud_should = ja.svg_cloud(b["should"], height=320, title="where they SHOULD be  (so they should ___)",
                                color="#3fb950")
    ov = ja.overlap(b["are"], b["should"])

    def chip(items, cls):
        if not items:
            return '<span class="chip none">none yet</span>'
        return "".join(f'<span class="chip {cls}">{html.escape(w)}</span>' for w in items)

    entry_html = "no entry yet today"
    if today.is_file():
        entry_html = f"<pre>{html.escape(today.read_text(errors='replace'))}</pre>"

    # Editable form. Prefilled with today's frame if the file is missing so
    # the lowest-effort path is: type three lines, hit save.
    tok = (query or {}).get("token", [""])[0]
    tok_field = (f'<input type="hidden" name="token" value="{html.escape(tok)}">'
                 if tok else "")
    if today.is_file():
        form_body = today.read_text(errors="replace")
    else:
        first = "Jameson"
        form_body = (
            f"# {dt.date.today():%A %d %B %Y}\n\n"
            f"**{first}** wants ____________\n"
            f"but ____________ is stopping them,\n"
            f"so they should ____________\n\n"
            "## Notes\n")
    saved_banner = ('<p style="color:#3fb950;margin:0 0 10px">saved</p>'
                    if (query or {}).get("saved") else "")
    form_html = f"""<form method="post" action="/save{tok and f'?token={html.escape(tok)}' or ''}">
{tok_field}
<textarea name="body" rows="14" spellcheck="false"
 style="width:100%;background:#0d1117;color:#c9d1d9;border:1px solid #30363d;border-radius:5px;
        padding:12px;font:13px/1.6 ui-monospace,Menlo,monospace;resize:vertical">{html.escape(form_body)}</textarea>
<p style="margin:10px 0 0"><button type="submit" style="background:#238636;border-color:#2ea043">
 save &amp; stop the nagging</button></p>
</form>"""

    streak = len(filled)
    body = f"""<style>
 :root {{ color-scheme: dark; }}
 body {{ background:#0d1117; color:#c9d1d9; font:14px/1.6 ui-monospace,Menlo,monospace;
         margin:0; padding:24px; max-width:1240px; }}
 h1 {{ color:#58a6ff; font-size:19px; margin:0 0 2px; }}
 h2 {{ color:#c9d1d9; font-size:14px; margin:26px 0 10px; }}
 .sub {{ color:#8b949e; font-size:12px; margin-bottom:18px; }}
 .panel {{ background:#161b22; border:1px solid #21262d; border-radius:6px; padding:14px 16px; }}
 .clouds {{ display:flex; gap:16px; flex-wrap:wrap; }}
 .clouds > div {{ flex:1 1 520px; }}
 .stat {{ display:inline-block; margin-right:26px; }}
 .stat b {{ color:#58a6ff; font-size:20px; display:block; }}
 .stat span {{ color:#8b949e; font-size:11px; text-transform:uppercase; }}
 .chip {{ display:inline-block; padding:2px 9px; margin:3px 4px 3px 0; border-radius:11px;
          font-size:12px; border:1px solid #30363d; }}
 .chip.aligned {{ color:#3fb950; border-color:#238636; }}
 .chip.are {{ color:#d29922; border-color:#9e6a03; }}
 .chip.should {{ color:#58a6ff; border-color:#1f6feb; }}
 .chip.none {{ color:#6e7681; }}
 .warn {{ color:#d29922; }} .ok {{ color:#3fb950; }}
 pre {{ white-space:pre-wrap; margin:0; font-size:13px; }}
 button {{ background:#21262d; color:#c9d1d9; border:1px solid #30363d; border-radius:5px;
           padding:5px 11px; cursor:pointer; font:inherit; font-size:12px; }}
 button:hover {{ background:#30363d; }}
</style>
<h1>journal — Solomon's paradox</h1>
<div class="sub">{html.escape(str(root))} · {dt.datetime.now():%Y-%m-%d %H:%M} · auto-refresh 60s</div>

<div class="panel">
  <div class="stat"><b>{len(rows)}</b><span>entries</span></div>
  <div class="stat"><b>{streak}</b><span>filled</span></div>
  <div class="stat"><b>{len(ov['aligned'])}</b><span>aligned words</span></div>
  <div class="stat"><b>{'OK' if entry_state(today)[0] else '—'}</b><span>today</span></div>
</div>

<h2>today's entry</h2>
<div class="panel">
  <p style="margin:0 0 10px">
    <span class="{'ok' if entry_state(today)[0] else 'warn'}">{html.escape(nudge_state(today))}</span>
    &nbsp;&nbsp;
    <button onclick="location.href='/poke'">nudge me now</button>
    <button onclick="location.href='/create'">create if missing</button>
  </p>
  {saved_banner}
  {form_html}
  <details style="margin-top:14px"><summary style="cursor:pointer;color:#8b949e;font-size:12px">
    view raw file</summary>
    <pre style="margin-top:8px">{entry_html}</pre></details>
</div>

<h2>introspection — priorities: actual vs intended</h2>
<div class="clouds">
  <div>{cloud_are}</div>
  <div>{cloud_should}</div>
</div>

<h2>read</h2>
<div class="panel">
  <p style="margin:0 0 8px;color:#8b949e">Words in <b>both</b> clouds are priorities that are already
  live. Words only in the right cloud are intentions with no corresponding current effort.</p>
  <div style="margin-top:10px">
    <div style="color:#3fb950;font-size:12px;margin-bottom:4px">ALIGNED — already both wanted and intended</div>
    {chip(ov['aligned'],'aligned')}
    <div style="color:#d29922;font-size:12px;margin:12px 0 4px">ONLY WHERE THEY ARE — current effort, not intended</div>
    {chip(ov['only_are'],'are')}
    <div style="color:#58a6ff;font-size:12px;margin:12px 0 4px">ONLY WHERE THEY SHOULD BE — intended, no current effort</div>
    {chip(ov['only_should'],'should')}
  </div>
</div>

{"<h2>recent entries</h2><div class='panel'><pre>" + html.escape(
    "\n\n".join(f"{r['date']}\n  wants:  {r.get('wants','-')}\n  but:    {r.get('but','-')}\n  should: {r.get('should','-')}"
                for r in filled[-7:])) + "</pre></div>" if filled else
  "<h2>recent entries</h2><div class='panel' style='color:#6e7681'>nothing filled in yet</div>"}"""

    return body


class Handler(BaseHTTPRequestHandler):
    root: Path = DEFAULT_DIR
    token: str | None = None

    # --- auth -------------------------------------------------------------
    def _authed(self, query: dict) -> bool:
        """Tailnet-reachable write endpoint, so require a shared secret.

        Accepts it either as ?token= on the URL (so a bookmarked form works)
        or an X-Journal-Token header. Constant-time compare.
        """
        if not self.token:
            return True  # auth disabled
        import hmac
        supplied = query.get("token", [""])[0] or self.headers.get("X-Journal-Token", "")
        return hmac.compare_digest(supplied, self.token)

    # --- write ------------------------------------------------------------
    def do_POST(self):  # noqa: N802
        query = urllib.parse.parse_qs(self.path.split("?", 1)[1] if "?" in self.path else "")
        path = self.path.split("?")[0]

        if path != "/save":
            self.send_error(404)
            return
        # /healthz bypasses auth: it returns only {"status":"ok"}, and a
        # health endpoint that needs a credential cannot be polled by the
        # standard without carrying the secret around.
        if path == "/healthz":
            body, ctype = nav.HEALTH_BODY, "application/json"
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if not self._authed(query):
            self.send_error(401, "bad or missing token")
            return

        try:
            n = int(self.headers.get("Content-Length", "0"))
            if n > 64 * 1024:
                self.send_error(413, "entry too large")
                return
            raw = self.rfile.read(n).decode("utf-8", "replace")
        except (ValueError, OSError):
            self.send_error(400)
            return

        form = urllib.parse.parse_qs(raw)
        body = (form.get("body") or [""])[0]
        if not body.strip():
            self.send_error(400, "empty entry")
            return

        self.root.mkdir(parents=True, exist_ok=True)
        dest = self.root / f"{dt.date.today().isoformat()}.md"
        # Atomic write so a dropped connection cannot truncate the day's entry.
        tmp = dest.with_suffix(".md.tmp")
        tmp.write_text(body)
        tmp.replace(dest)

        # Saving a real entry should immediately stop the nagging nudges.
        try:
            parsed = ja.parse_entry(dest)
            if parsed.get("filled"):
                (self.root / f"{dt.date.today().isoformat()}.done").write_text("saved via web\n")
        except Exception:
            pass

        # Preserve the token across the redirect. Dropping it sends the browser
        # straight to a 401 right after a successful save, which reads as
        # "the token broke" rather than "the redirect was wrong".
        params = {"saved": "1"}
        supplied = query.get("token", [""])[0] or self.headers.get("X-Journal-Token", "")
        if supplied:
            params["token"] = supplied
        loc = "/?" + urllib.parse.urlencode(params)
        self.send_response(302)
        self.send_header("Location", loc)
        self.end_headers()

    def do_GET(self):  # noqa: N802
        raw_q = self.path.split("?", 1)[1] if "?" in self.path else ""
        query = urllib.parse.parse_qs(raw_q)
        path = self.path.split("?")[0]

        # /healthz bypasses auth: it returns only {"status":"ok"}, and a
        # health endpoint that needs a credential cannot be polled by the
        # service standard without carrying the secret into every probe.
        if path == "/healthz":
            body = nav.HEALTH_BODY
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if not self._authed(query):
            self.send_error(401, "bad or missing token")
            return

        if path in ("/poke", "/create"):
            tool = NUDGE_TOOL if path == "/poke" else PROMPT_TOOL
            cmd = ([str(tool), "2"] if path == "/poke"
                   else [sys.executable, str(tool)])
            try:
                subprocess.run(cmd, capture_output=True, timeout=120)
            except Exception:
                pass
            self.send_response(302)
            self.send_header("Location", "/")
            self.end_headers()
            return

        if path.endswith(".md") and "/" not in path[1:]:
            f = self.root / path[1:]
            if not f.is_file():
                self.send_error(404)
                return
            body, ctype = f.read_bytes(), "text/plain; charset=utf-8"
        elif path in ("/", "/index.html"):
            body = nav.page_shell("journal", render(self.root, query),
                                  "", current="journal",
                                  token=query.get("token", [None])[0], refresh=60)
            ctype = "text/html; charset=utf-8"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def main() -> int:
    ap = argparse.ArgumentParser(prog="journal-viewer")
    ap.add_argument("--dir", default=str(DEFAULT_DIR))
    ap.add_argument("--port", type=int, default=8891)
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--token", default=os.environ.get("JOURNAL_TOKEN"),
                    help="shared secret required for read+write; unset = no auth")
    args = ap.parse_args()

    root = Path(args.dir).expanduser()
    root.mkdir(parents=True, exist_ok=True)

    if args.once:
        print(render(root))
        return 0

    Handler.root = root
    Handler.token = args.token
    srv = ThreadingHTTPServer((TAILSCALE_IP, args.port), Handler)
    print(f"serving {root} on http://{TAILSCALE_IP}:{args.port}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())