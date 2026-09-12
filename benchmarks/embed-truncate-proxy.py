#!/usr/bin/env python3
"""Truncating proxy in front of the embedding server.

Why: LightRAG truncates embed inputs at max_token_size = 8192 (its provider default), but the
local embedder's window is 2,048 tokens and llama.cpp REJECTS oversized input instead of cutting
it (HTTP 500/400). One merged entity description over that limit halts the whole pipeline.
This proxy trims each input to a safe size and forwards everything else untouched.

Run:  python3 embed-truncate-proxy.py <listen_port> <upstream_base_url> [max_chars]
Env:  TRUNC_LOG (default /home/jamesontb/benchmarks/embed-truncate.log)
"""
import json, os, sys, time, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LISTEN = sys.argv[1] if len(sys.argv) > 1 else ':8097'
UPSTREAM = (sys.argv[2] if len(sys.argv) > 2 else 'http://127.0.0.1:8096').rstrip('/')
# nomic-embed-text-v1.5 window = 2048 tokens. nvim help/markdown text runs ~4 chars/token,
# so 6000 chars ~= 1500 tokens: comfortably inside the window, still far above normal chunks (~1200 tok).
MAX_CHARS = int(sys.argv[3]) if len(sys.argv) > 3 else 6000
LOG = os.environ.get('TRUNC_LOG', '/home/jamesontb/benchmarks/embed-truncate.log')


def note(msg):
    line = f'[{time.strftime("%H:%M:%S")}] {msg}'
    print(line, flush=True)
    try:
        open(LOG, 'a').write(line + '\n')
    except Exception:
        pass


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype='application/json'):
        b = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        try:
            with urllib.request.urlopen(UPSTREAM + self.path, timeout=30) as r:
                self._send(r.status, r.read())
        except urllib.error.HTTPError as e:
            self._send(e.code, e.read())
        except Exception as e:
            self._send(502, {'error': {'message': f'proxy: {e}'}})

    def do_POST(self):
        n = int(self.headers.get('Content-Length') or 0)
        raw = self.rfile.read(n)
        try:
            payload = json.loads(raw) if raw else {}
        except Exception:
            payload = None

        if payload is not None and 'embeddings' in self.path and 'input' in payload:
            inp = payload['input']
            single = isinstance(inp, str)
            items = [inp] if single else list(inp)
            cut = 0
            out = []
            for it in items:
                if isinstance(it, str) and len(it) > MAX_CHARS:
                    note(f'TRUNCATED {len(it)} -> {MAX_CHARS} chars (~{len(it)//4} -> ~{MAX_CHARS//4} tok)')
                    out.append(it[:MAX_CHARS])
                    cut += 1
                else:
                    out.append(it)
            payload['input'] = out[0] if single else out
            raw = json.dumps(payload).encode()

        req = urllib.request.Request(UPSTREAM + self.path, data=raw, method='POST',
                                     headers={'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=900) as r:
                self._send(r.status, r.read())
        except urllib.error.HTTPError as e:
            body = e.read()
            note(f'UPSTREAM {e.code}: {body[:120]!r}')
            self._send(e.code, body)
        except Exception as e:
            note(f'UPSTREAM error: {e}')
            self._send(502, {'error': {'message': f'proxy: {e}'}})


if __name__ == '__main__':
    host, _, port = LISTEN.partition(':')
    srv = ThreadingHTTPServer((host or '127.0.0.1', int(port)), Handler)
    note(f'truncating embed proxy on {LISTEN} -> {UPSTREAM} (max {MAX_CHARS} chars)')
    srv.serve_forever()
