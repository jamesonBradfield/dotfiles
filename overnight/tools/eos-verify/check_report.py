#!/usr/bin/env python3
"""Parse the provenance table out of the report and verify each quoted span
against the fetched arXiv text. Fails loudly on any NOT-FOUND."""
import re, sys, os
sys.path.insert(0, '.')
from verify import load_text, norm

REPORT = os.path.expanduser("~/overnight/reports/58-eos-recipes.md")
rows = []
for line in open(REPORT, encoding="utf-8"):
    if not line.startswith("| "):
        continue
    cells = [c.strip() for c in line.strip().strip("|").split("|")]
    if len(cells) < 5 or not cells[0].isdigit():
        continue
    m = re.search(r"arxiv\.org/html/(\d{4}\.\d{4,5})", cells[2])
    if not m:
        continue
    rows.append((int(cells[0]), m.group(1), cells[4]))

print(f"provenance rows with arxiv URL: {len(rows)}")
ok = bad = 0
fails = []
for n, aid, raw in rows:
    q = raw.strip().strip('"').strip("“”").strip()
    if q.startswith("no occurrence"):
        print(f"[NEGATIVE ] row {n} {aid}: recorded as absent-term finding")
        continue
    txt = load_text(aid)
    if txt is None:
        fails.append((n, aid, q, "NO FETCH")); bad += 1; continue
    if norm(q) in norm(txt):
        ok += 1
    else:
        bad += 1
        fails.append((n, aid, q, "NOT FOUND"))

print(f"\n=== rows verified verbatim: {ok} / {ok+bad} ===")
for n, aid, q, why in fails:
    print(f"  FAIL row {n} ({aid}): {why}\n     {q[:160]}")
