"""R-15 core: three-arm comparison on the identical 130 capped@2048 ids.
base = term_v4/base.jsonl, orpo = term_orpo_gen08/orpo.jsonl, sft = samecard_sft_130/sft.jsonl
Identical sampling params within the capped@2048 axis (same n_prompt per id confirms it).
"""
import json, statistics, collections, math

ROOT = "/mnt/newvolume/AI/eagle4-diag/results"

def load(p):
    return {r["i"]: r for r in (json.loads(l) for l in open(f"{ROOT}/{p}") if l.strip())}

base = load("term_v4/base.jsonl")
orpo = load("term_orpo_gen08/orpo.jsonl")
sft130 = load("samecard_sft_130/sft.jsonl")

cap_ids = sorted(i for i, r in base.items() if r.get("hit_budget"))
arms = {"base": base, "orpo": orpo, "sft": sft130}
print(f"capped ids = {len(cap_ids)}")
for name, d in arms.items():
    print(f"  {name}: rows={len(d)} covers_capped={sum(1 for i in cap_ids if i in d)}")

# sampling-parameter identity check: n_prompt must match per id across arms
mism = [(name, i) for name, d in arms.items() for i in cap_ids
        if i in d and i in base and d[i]["n_prompt"] != base[i]["n_prompt"]]
print(f"n_prompt mismatches across arms on the 130 ids: {len(mism)}")

print("\n--- arm performance on the SAME 130 capped@2048 ids ---")
print(f"{'arm':6s} {'cap@2048':>9s} {'closed':>7s} {'eos':>6s} {'n_gen med':>10s} {'n_gen mean':>11s}")
tab = {}
for name, d in arms.items():
    ids = [i for i in cap_ids if i in d]
    cap = sum(1 for i in ids if d[i]["hit_budget"]) / len(ids)
    clo = sum(1 for i in ids if d[i]["closed"]) / len(ids)
    eos = sum(1 for i in ids if d[i]["stopped_eos"]) / len(ids)
    ng = [d[i]["n_gen"] for i in ids]
    tab[name] = {i: d[i]["hit_budget"] for i in ids}
    print(f"{name:6s} {cap:8.1%} {clo:7.1%} {eos:6.1%} {statistics.median(ng):10.0f} {statistics.mean(ng):11.1f}")

def mcnemar(a, b):
    ids = [i for i in cap_ids if i in tab[a] and i in tab[b]]
    n01 = sum(1 for i in ids if not tab[a][i] and tab[b][i])
    n10 = sum(1 for i in ids if tab[a][i] and not tab[b][i])
    n = n01 + n10
    if n == 0:
        return ids, n10, n01, 1.0
    # exact binomial two-sided
    p = sum(math.comb(n, k) for k in range(0, min(n01, n10) + 1)) * 2 / 2**n
    return ids, n10, n01, min(1.0, p)

print("\n--- paired McNemar on cap@2048 (a->b flips) ---")
for a, b in (("base", "orpo"), ("base", "sft"), ("orpo", "sft")):
    ids, n10, n01, p = mcnemar(a, b)
    print(f"  {a} vs {b}: n={len(ids)} {a}-only-capped={n10} {b}-only-capped={n01} exact p={p:.3g}")

# 413-id arms as an out-of-population cross-check
b413 = load("term_v4/base.jsonl"); s413 = load("term_v4/sft.jsonl"); o413 = load("samecard_orpo_413/orpo.jsonl")
print("\n--- 413-id arms (cap rate over all 413) ---")
for name, d in (("base413", b413), ("sft413", s413), ("orpo413", o413)):
    ids = sorted(d)
    print(f"  {name}: cap={sum(1 for i in ids if d[i]['hit_budget'])/len(ids):.1%} "
          f"med_n_gen={statistics.median([d[i]['n_gen'] for i in ids]):.0f}")
