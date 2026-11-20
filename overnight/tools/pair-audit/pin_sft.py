"""Pin the SFT arm to term_v4/sft (the ORPO adapter's own parent) restricted to the 130 ids."""
import json, statistics, math, os

ROOT = "/mnt/newvolume/AI/eagle4-diag/results"
def load(p):
    return {r["i"]: r for r in (json.loads(l) for l in open(f"{ROOT}/{p}") if l.strip())}

base = load("term_v4/base.jsonl")
sft413 = load("term_v4/sft.jsonl")
sft130 = load("samecard_sft_130/sft.jsonl")
orpo130 = load("term_orpo_gen08/orpo.jsonl")
cap_ids = sorted(i for i in base if base[i]["hit_budget"])

for name, d in (("sft413", sft413), ("sft130", sft130)):
    ids = [i for i in cap_ids if i in d]
    print(f"{name}: covers {len(ids)}/130 cap={sum(1 for i in ids if d[i]['hit_budget'])/len(ids):.1%} "
          f"med_n_gen={statistics.median([d[i]['n_gen'] for i in ids]):.0f}")

# agree on the same ids?
both = [i for i in cap_ids if i in sft413 and i in sft130]
dis = [i for i in both if sft413[i]["hit_budget"] != sft130[i]["hit_budget"]]
print(f"sft413 vs sft130 on shared {len(both)} ids: cap disagreements {len(dis)}")

rj = json.load(open(f"{ROOT}/samecard_sft_130/run_sft.json")) if os.path.exists(f"{ROOT}/samecard_sft_130/run_sft.json") else None
print("samecard_sft_130 run model:", rj and rj.get("model"), rj and rj.get("model_sha256","")[:16])

def mcnemar(d1, d2, ids):
    n10 = sum(1 for i in ids if d1[i]["hit_budget"] and not d2[i]["hit_budget"])
    n01 = sum(1 for i in ids if not d1[i]["hit_budget"] and d2[i]["hit_budget"])
    n = n10+n01
    p = 1.0 if n==0 else min(1.0, sum(math.comb(n,k) for k in range(0,min(n10,n01)+1))*2/2**n)
    return n10, n01, p

print("\n--- base vs SFT(parent) vs ORPO on the 130, using term_v4/sft as SFT ---")
for a, b, da, db in (("base","sft",base,sft413), ("base","orpo",base,orpo130), ("sft","orpo",sft413,orpo130)):
    ids = [i for i in cap_ids if i in da and i in db]
    n10, n01, p = mcnemar(da, db, ids)
    print(f"  {a} vs {b}: n={len(ids)} {a}-only-capped={n10} {b}-only-capped={n01} p={p:.3g}")

# SFT on 413 for the population-wide delta
print(f"\n413: sft cap={sum(1 for i in sft413 if sft413[i]['hit_budget'])/len(sft413):.2%}")
