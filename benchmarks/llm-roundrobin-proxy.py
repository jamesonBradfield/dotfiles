#!/usr/bin/env python3
"""Tiny round-robin reverse proxy for llama-server endpoints.

Why: with a single 20GB model split across both GPUs, every token needs both cards (layer split),
so they take turns. Pointing LightRAG at this proxy instead lets it spread requests over ONE
MODEL PER CARD running independently -> both GPUs extract simultaneously (~2x throughput).

Usage: llm-roundrobin-proxy.py :8095 http://127.0.0.1:8098 http://127.0.0.1:8099
"""
import sys, itertools, json, urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LISTEN = sys.argv[1] if len(sys.argv) > 1 else ':8095'
BACKENDS = sys.argv[2:] or ['http://127.0.0.1:8098', 'http://127.0.0.1:8099']
_cycle = itertools.cycle(range(len(BACKENDS)))
_pass_headers = ('content-type', 'authorization', 'accept')

class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *a):
        pass

    def _proxy(self, method):
        i = next(_cycle)
        target = BACKENDS[i] + self.path
        length = int(self.headers.get('Content-Length') or 0)
        body = self.rfile.read(length) if length else None
        req = urllib.request.Request(target, data=body, method=method)
        for h in _pass_headers:
            v = self.headers.get(h)
            if v:
                req.add_header(h, v)
        try:
            with urllib.request.urlopen(req, timeout=900) as r:
                data = r.read()
                self.send_response(r.status)
                ct = r.headers.get('Content-Type', 'application/json')
                self.send_header('Content-Type', ct)
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)
        except urllib.error.HTTPError as e:
            data = e.read()
            self.send_response(e.code)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except Exception as e:
            msg = json.dumps({'error': {'message': f'proxy: {type(e).__name__}: {e}', 'backend': BACKENDS[i]}}).encode()
            self.send_response(502)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(msg)))
            self.end_headers()
            self.wfile.write(msg)

    def do_POST(self):
        self._proxy('POST')

    def do_GET(self):
        # health checks should reflect the first backend
        self._proxy('GET')

if __name__ == '__main__':
    host, _, port = LISTEN.rpartition(':')
    srv = ThreadingHTTPServer((host or '127.0.0.1', int(port)), Handler)
    print(f'round-robin proxy on {LISTEN} -> {BACKENDS}', flush=True)
    srv.serve_forever()
