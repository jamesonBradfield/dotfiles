#!/usr/bin/env python3
"""Injecting reverse proxy: puts the shared nav on all services and acts as the single Tailscale gateway.

Routes all services under port 8893:
  /             -> 302 redirect to http://100.111.129.0:9120/runbook
  /runbook      -> 302 redirect to http://100.111.129.0:9120/runbook
  /journal      -> http://100.111.129.0:8891/
  /bench        -> http://100.111.129.0:8890/
  /dashboard    -> http://100.111.129.0:8848/
  /prep         -> http://127.0.0.1:8787/
  /board        -> https://cachyos.tail48cc99.ts.net:7871/
  /systems      -> http://127.0.0.1:8790/
  /kanban       -> http://100.111.129.0:9120/
  /h1           -> http://100.111.129.0:9119/
  /healthz      -> JSON health check

Also forwards sub-paths and aliases (/doc, /save, /api) and preserves auth token.
"""
from __future__ import annotations

import argparse
import html
import http.cookies
import os
import re
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import nav  # noqa: E402

UPSTREAMS = {
    # The Hermes Dashboard ships no runbook surface in this install
    # (plugins/runbook/dashboard is empty and hermes_cli has no /runbook route),
    # so the standalone viewer is authoritative again.
    "runbook": ("http://100.111.129.0:8892/", "made today"),
    "journal": ("http://100.111.129.0:8891/", "made today"),
    "bench": ("http://100.111.129.0:8890/", "made today"),
    "dashboard": ("http://100.111.129.0:8848/", "itil-prep"),
    "prep": ("http://127.0.0.1:8787/", "itil-prep"),
    "board": ("https://cachyos.tail48cc99.ts.net:7871/", "system"),
    "systems": ("http://127.0.0.1:8790/", "system"),
    "kanban": ("http://100.111.129.0:9120/", "system"),
    "h1": ("http://100.111.129.0:9119/", "system"),
}

ALIASES = {
    "save": ("journal", "save"),
    "api": ("prep", "api"),
}

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36"
MAX = 8_000_000

# SSL context for self-signed or local tailscale mesh certs
SSL_CTX = ssl.create_default_context()
SSL_CTX.check_hostname = False
SSL_CTX.verify_mode = ssl.CERT_NONE


def load_default_token() -> str | None:
    env_file = Path.home() / ".config/journal-viewer/env"
    if env_file.is_file():
        try:
            for line in env_file.read_text().splitlines():
                if line.startswith("RUNBOOK_TOKEN="):
                    return line.split("=", 1)[1].strip()
                if line.startswith("JOURNAL_TOKEN="):
                    return line.split("=", 1)[1].strip()
        except OSError:
            pass
    return os.environ.get("RUNBOOK_TOKEN") or os.environ.get("JOURNAL_TOKEN")


DEFAULT_TOKEN = load_default_token()


PROXY_PREFIXES = (
    "/doc",
    "/runbook",
    "/journal",
    "/bench",
    "/dashboard",
    "/prep",
    "/board",
    "/systems",
    "/kanban",
    "/h1",
    "/healthz",
    "/static",
    "/save",
    "/api",
    "/diff",
)


def absolutise(doc: str, base: str, prefix: str = "") -> str:
    """Make root-relative and relative asset/link URLs absolute or prefix-routed.

    Without this, /style.css resolves against the proxy origin and 404s.
    Only href/src/action are rewritten; we do not touch inline content.
    """
    root = base.rstrip("/")

    # For systems documentation wiki, keep links routed through /systems/...
    if prefix == "systems":
        def fix_sys(m: re.Match) -> str:
            attr, val = m.group(1), m.group(2)
            if val.startswith(("http://", "https://", "data:", "#", "mailto:", "//")):
                return m.group(0)
            if val.startswith("/"):
                return f'{attr}="/systems{val}"'
            return f'{attr}="/systems/{val}"'
        return re.sub(r'\b(href|src|action)="([^"]+)"', fix_sys, doc)

    def fix(m: re.Match) -> str:
        attr, val = m.group(1), m.group(2)
        if val.startswith(("http://", "https://", "data:", "#", "mailto:", "//")):
            return m.group(0)
        # Root index links on runbook/doc: rewrite to /runbook or /runbook?...
        if val == "/" or val.startswith("/?"):
            if prefix in ("runbook", "doc"):
                return f'{attr}="/runbook{val[1:]}"'
            return f'{attr}="{val}"'
        # Do not absolutise routes handled directly by the proxy gateway (:8893)
        if any(val == p or val.startswith(p + "/") or val.startswith(p + "?") for p in PROXY_PREFIXES):
            return m.group(0)
        if val.startswith("/"):
            return f'{attr}="{root}{val}"'
        return f'{attr}="{root}/{val}"'

    return re.sub(r'\b(href|src|action)="([^"]+)"', fix, doc)


def inject(doc: str, base: str, key: str, group: str, token: str | None = None) -> str:
    # If document already contains the nav bar (e.g. runbook, journal, bench), do not duplicate
    if '<div class="nav">' in doc or '<div id="navtop">' in doc:
        return doc

    block = nav.nav_block(current=key, token=token)
    base_href = f"/{key}/" if key == "systems" else base
    head_extra = (f'<base href="{base_href}">' if "<base " not in doc else "")
    vp_extra = ('<meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover">\n'
                if '<meta name="viewport"' not in doc.lower() else "")

    m = re.search(r"(?is)</head>", doc)
    if m:
        return doc[:m.start()] + vp_extra + head_extra + "\n" + block + "\n" + doc[m.start():]

    m = re.search(r"(?is)<body[^>]*>", doc)
    if m:
        return doc[: m.end()] + "\n" + block + "\n" + doc[m.end():]
    return block + doc


class Handler(BaseHTTPRequestHandler):
    def _get_token(self, q: dict) -> tuple[str | None, bool]:
        """Extract auth token from query, cookie, or header. Return (token, should_set_cookie)."""
        got_query = q.get("token", [None])[0]
        if got_query:
            return got_query, True

        raw_cookie = self.headers.get("Cookie", "")
        if raw_cookie:
            try:
                cookie = http.cookies.SimpleCookie(raw_cookie)
                if "runbook_token" in cookie:
                    return cookie["runbook_token"].value, False
            except Exception:
                pass

        got_hdr = self.headers.get("X-Runbook-Token") or self.headers.get("X-Journal-Token")
        if got_hdr:
            return got_hdr, False

        if DEFAULT_TOKEN:
            return DEFAULT_TOKEN, True

        return None, False

    def do_GET(self):  # noqa: N802
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path.strip("/")
        q = urllib.parse.parse_qs(parsed.query)
        token, set_cookie = self._get_token(q)

        if path == "healthz":
            return self._send(200, b'{"status":"ok"}', "application/json")

        # Root redirect: / -> runbook index on this gateway
        if not path:
            return self._redirect(f"http://{nav.TAIL}:8893/runbook")

        parts = path.split("/", 1)
        prefix = parts[0]
        rest = parts[1] if len(parts) > 1 else ""

        # /doc maps onto the runbook viewer's own document handler on :8892.
        if prefix == "doc":
            prefix, rest = "runbook", ("doc/" + rest if rest else "doc")

        if prefix in ALIASES:
            target_key, alias_path = ALIASES[prefix]
            base, group = UPSTREAMS[target_key]
            subpath = alias_path + ("/" + rest if rest else "")
            key = target_key
        elif prefix in UPSTREAMS:
            base, group = UPSTREAMS[prefix]
            subpath = rest
            key = prefix
        else:
            available = " ".join("/" + k for k in UPSTREAMS)
            return self._send(404, f"unknown upstream; try {available}".encode(),
                              "text/plain; charset=utf-8")

        # Build upstream target URL
        target_url = urllib.parse.urljoin(base, subpath) if subpath else base
        query_dict = dict(q)
        if token and key in ("runbook", "journal") and "token" not in query_dict:
            query_dict["token"] = [token]
        if query_dict:
            target_url = target_url.rstrip("?") + "?" + urllib.parse.urlencode(query_dict, doseq=True)

        headers = {
            "User-Agent": UA,
            "Accept": self.headers.get("Accept", "*/*"),
        }
        if token:
            headers["X-Runbook-Token"] = token
            headers["X-Journal-Token"] = token

        try:
            req = urllib.request.Request(target_url, headers=headers)
            ctx = SSL_CTX if target_url.startswith("https://") else None
            with urllib.request.urlopen(req, timeout=20, context=ctx) as r:
                raw = r.read(MAX)
                ctype = r.headers.get("Content-Type", "text/html; charset=utf-8")
                status = r.status
        except urllib.error.HTTPError as e:
            return self._send(e.code, f"upstream {target_url} returned {e.code}".encode(),
                              "text/plain; charset=utf-8")
        except Exception as e:
            return self._send(502, f"upstream {target_url}: {type(e).__name__}: {e}".encode(),
                              "text/plain; charset=utf-8")

        extra_headers = {}
        if token and set_cookie:
            extra_headers["Set-Cookie"] = f"runbook_token={token}; Path=/; SameSite=Lax; Max-Age=2592000"

        if "html" not in ctype.lower():
            return self._send(status, raw, ctype, extra_headers)

        doc = raw.decode("utf-8", errors="replace")
        out = inject(absolutise(doc, base, prefix=key), base, key, group, token=token).encode("utf-8")
        self._send(status, out, "text/html; charset=utf-8", extra_headers)

    def do_HEAD(self):  # noqa: N802
        self.do_GET()

    def do_POST(self):  # noqa: N802
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path.strip("/")
        q = urllib.parse.parse_qs(parsed.query)
        token, set_cookie = self._get_token(q)

        parts = path.split("/", 1)
        prefix = parts[0]
        rest = parts[1] if len(parts) > 1 else ""

        if prefix in ALIASES:
            target_key, alias_path = ALIASES[prefix]
            base, group = UPSTREAMS[target_key]
            subpath = alias_path + ("/" + rest if rest else "")
            key = target_key
        elif prefix in UPSTREAMS:
            base, group = UPSTREAMS[prefix]
            subpath = rest
            key = prefix
        else:
            return self._send(404, b"unknown upstream", "text/plain; charset=utf-8")

        target_url = urllib.parse.urljoin(base, subpath) if subpath else base
        query_dict = dict(q)
        if token and key in ("runbook", "journal") and "token" not in query_dict:
            query_dict["token"] = [token]
        if query_dict:
            target_url = target_url.rstrip("?") + "?" + urllib.parse.urlencode(query_dict, doseq=True)

        length = int(self.headers.get("Content-Length", 0))
        data = self.rfile.read(length) if length > 0 else None

        headers = {
            "User-Agent": UA,
            "Content-Type": self.headers.get("Content-Type", "application/x-www-form-urlencoded"),
            "Accept": self.headers.get("Accept", "*/*"),
        }
        if token:
            headers["X-Runbook-Token"] = token
            headers["X-Journal-Token"] = token

        loc = None
        try:
            req = urllib.request.Request(target_url, data=data, headers=headers, method="POST")
            ctx = SSL_CTX if target_url.startswith("https://") else None

            class NoRedirectHandler(urllib.request.HTTPRedirectHandler):
                def redirect_request(self, req, fp, code, msg, headers, newurl):
                    return None

            opener = urllib.request.build_opener(NoRedirectHandler)
            with opener.open(req, timeout=120) as r:
                ctype = r.headers.get("Content-Type", "text/html; charset=utf-8")
                status = r.status
                loc = r.headers.get("Location")

                if "event-stream" in ctype:
                    self.send_response(status)
                    self.send_header("Content-Type", ctype)
                    self.send_header("Cache-Control", "no-cache")
                    self.send_header("Connection", "keep-alive")
                    self.end_headers()
                    while True:
                        chunk = r.read(256)
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        self.wfile.flush()
                    return

                raw = r.read(MAX)
        except urllib.error.HTTPError as e:
            if e.code in (301, 302, 303, 307):
                loc = e.headers.get("Location", "")
                if loc.startswith("/"):
                    loc = f"/{key}{loc}"
                return self._redirect(loc)
            return self._send(e.code, f"upstream {target_url} returned {e.code}".encode(),
                              "text/plain; charset=utf-8")
        except Exception as e:
            return self._send(502, f"upstream {target_url}: {type(e).__name__}: {e}".encode(),
                              "text/plain; charset=utf-8")

        if loc:
            if loc.startswith("/"):
                loc = f"/{key}{loc}"
            return self._redirect(loc)

        self._send(status, raw, ctype)

    def _redirect(self, location: str, extra_headers: dict | None = None) -> None:
        self.send_response(302)
        self.send_header("Location", location)
        self.send_header("Cache-Control", "no-store")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()

    def _send(self, code: int, body: bytes, ctype: str, extra_headers: dict | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def log_message(self, *a):
        pass


def main() -> int:
    ap = argparse.ArgumentParser(prog="nav-proxy")
    ap.add_argument("--port", type=int, default=8893)
    ap.add_argument("--once", action="store_true")
    args = ap.parse_args()
    if args.once:
        for k, (u, _) in UPSTREAMS.items():
            print(f"  /{k:10s} -> {u}")
        return 0
    srv = ThreadingHTTPServer((nav.TAIL, args.port), Handler)
    print(f"nav proxy on http://{nav.TAIL}:{args.port}/ "
          f"({', '.join('/'+k for k in UPSTREAMS)})", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())