"""Schema probe for the ORPO pair set and the term_v4 base population."""
import json

PAIRS = "/mnt/newvolume/AI/eagle4-diag/data/orpo_pairs_gen08_clean.jsonl"
BASE = "/mnt/newvolume/AI/eagle4-diag/results/term_v4/base.jsonl"

rows = [json.loads(l) for l in open(PAIRS) if l.strip()]
print("PAIRS rows:", len(rows))
print("PAIRS keys:", sorted(rows[0].keys()))
for k, v in rows[0].items():
    s = str(v).replace("\n", "\\n")
    print(f"  {k}: {type(v).__name__} len={len(str(v))} :: {s[:200]}")

print()
b = [json.loads(l) for l in open(BASE) if l.strip()]
print("BASE rows:", len(b))
print("BASE keys:", sorted(b[0].keys()))
for k, v in b[0].items():
    s = str(v).replace("\n", "\\n")
    print(f"  {k}: {type(v).__name__} len={len(str(v))} :: {s[:200]}")
