"""R-15 supporting checks: overlap arithmetic, power, and whether an ORPO delta
on the 130 capped ids exists anywhere on disk."""
import json, os, glob, collections, statistics

ROOT = "/mnt/newvolume/AI/eagle4-diag"
base = [json.loads(l) for l in open(f"{ROOT}/results/term_v4/base.jsonl") if l.strip()]
pairs = [json.loads(l) for l in open(f"{ROOT}/data/orpo_pairs_gen08_clean.jsonl") if l.strip()]

capped = [r for r in base if r.get("hit_budget")]
unc = [r for r in base if not r.get("hit_budget")]
cap_ids = set(r["i"] for r in capped)

# known-good: are the 113 the UNCAPED ones that still deliberated long?
kg_all = [r for r in base if r.get("n_gen", 0) >= 1200 and len(r.get("text") or "") >= 6000]
kg_unc = [r for r in kg_all if not r.get("hit_budget")]
kg_cap = [r for r in kg_all if r.get("hit_budget")]
print(f"kg(n_gen>=1200,text>=6000): all={len(kg_all)} uncapped={len(kg_unc)} capped={len(kg_cap)}")
print(f"capped n_gen: median {statistics.median([r['n_gen'] for r in capped])} "
      f"min {min(r['n_gen'] for r in capped)} max {max(r['n_gen'] for r in capped)}")
print(f"uncapped n_gen: median {statistics.median([r['n_gen'] for r in unc])} "
      f"max {max(r['n_gen'] for r in unc)}")

# ---- exact overlap arithmetic ---------------------------------------
trace_to_pairs = collections.Counter(p["trace"] for p in pairs)
ptr = set(trace_to_pairs)
print(f"\npair traces={len(ptr)}  capped ids={len(cap_ids)}")
ov = sorted(ptr & cap_ids)
print(f"pair traces that are capped@2048: {ov} -> pairs {[trace_to_pairs[t] for t in ov]}")
print(f"pairs from capped traces = {sum(trace_to_pairs[t] for t in ov)} / {len(pairs)}")

# which 130 capped ids have NO pairs
print(f"capped ids with a pair: {len(ov)} / 130")
missing = sorted(cap_ids - ptr)
print(f"first 20 capped ids with no pair: {missing[:20]}")

# ---- power: how big a cap-rate delta is visible at n=130? -----------
# If both arms are measured on the same 130 ids, the informative quantity is the
# number of DISCORDANT ids (one capped, one not). A delta of d points over 130
# ids flips 130*d/100 ids.
print("\n--- power on 130 paired ids (cap rate) ---")
for d in (0.05, 0.10, 0.15, 0.20):
    print(f"  delta {d*100:4.0f}pp => {130*d:.1f} ids flip")

# ---- does any orpo-vs-base measurement on these ids exist? -----------
print("\n--- result dirs with content ---")
for d in sorted(glob.glob(f"{ROOT}/results/*")):
    if not os.path.isdir(d):
        continue
    files = [f for f in glob.glob(d + "/*") if os.path.isfile(f)]
    if not files:
        print(f"  EMPTY  {os.path.basename(d)}")
        continue
    arms = {}
    for f in files:
        if f.endswith(".jsonl"):
            n = sum(1 for l in open(f, errors="replace") if l.strip())
            arms[os.path.basename(f)] = n
    print(f"  {os.path.basename(d):22s} {arms}")
