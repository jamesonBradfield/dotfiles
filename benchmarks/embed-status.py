#!/usr/bin/env python3
"""Embedding-tier status: realistic batch latency against :8096 + the run's chunk rate."""
import json, re, subprocess, time, urllib.request

BASE = 'http://127.0.0.1:8096'
LOG = '/home/jamesontb/benchmarks/nvim-resume-server.log'
RUN_START = '06:50'

# 1. realistic batch: LightRAG sends EMBEDDING_BATCH_NUM=4 chunks of up to ~1,200 tokens
chunk = ('The quick brown fox jumps over the lazy dog while documenting a Neovim option. ' * 25)
print(f'  payload: 4 strings x {len(chunk)} chars (~{len(chunk)//4} tokens each)')
payload = json.dumps({'input': [chunk] * 4}).encode()
t = time.time()
r = urllib.request.urlopen(urllib.request.Request(
    BASE + '/v1/embeddings', data=payload, headers={'Content-Type': 'application/json'}), timeout=300)
d = json.loads(r.read())
print(f'  -> {time.time() - t:.2f}s for {len(d["data"])} vectors of {len(d["data"][0]["embedding"])} dims')

# 2. single-request latency (what a production query needs)
t = time.time()
urllib.request.urlopen(urllib.request.Request(
    BASE + '/v1/embeddings', data=json.dumps({'input': 'how do i connect a signal'}).encode(),
    headers={'Content-Type': 'application/json'}), timeout=60).read()
print(f'  single query embed: {time.time() - t:.3f}s')

# 3. chunk completion rate for the resumed ingestion
txt = open(LOG, errors='ignore').read()
done = len(re.findall(r'Ent \+ \d+ Rel', txt))
now = time.time()
start = time.mktime(time.strptime(f'{time.strftime("%Y-%m-%d")} {RUN_START}', '%Y-%m-%d %H:%M'))
mins = (now - start) / 60
rate = done / mins
total = 1084
left = (total - done) / rate / 60
print(f'  chunks: {done} done in {mins:.0f} min = {rate:.2f}/min | ~{total} total -> {left:.1f} h left, done ~{time.strftime("%H:%M", time.localtime(now + left * 3600))}')
