"""R-15: run-to-run noise estimate + population-wide ORPO vs SFT test."""
import json, statistics, math

ROOT = "/mnt/newvolume/AI/eagle4-diag/results"
def load(p):
    return {r["i"]: r for r in (json.loads(l) for l in open(f"{ROOT}/{p}") if l.strip())}

o130 = load("term_orpo_gen08/orpo.jsonl")
o413 = load("samecard_orpo_413/orpo.jsonl")
base = load("term_v4/base.jsonl")
sft = load("term_v4/sft.jsonl")

ids = sorted(i for i in o130 if i in o413)
dis = [(i, o130[i]["hit_budget"], o413[i]["hit_budget"]) for i in ids if o130[i]["hit_budget"] != o413[i]["hit_budget"]]
print(f"same adapter, same 130 ids, two runs: disagreements = {len(dis)} -> {dis}")
print(f"run-to-run noise on cap@2048 over 130 ids = {100*len(dis)/len(ids):.1f}% ({len(dis)} ids)")
ng = [(o130[i]["n_gen"], o413[i]["n_gen"]) for i in ids]
print(f"n_gen identical across runs: {sum(1 for a,b in ng if a==b)}/{len(ng)}; "
      f"mean |diff| = {statistics.mean(abs(a-b) for a,b in ng):.1f}")

def mcnemar(d1, d2, key="hit_budget"):
    ids = sorted(i for i in d1 if i in d2)
    n10 = sum(1 for i in ids if d1[i][key] and not d2[i][key])
    n01 = sum(1 for i in ids if not d1[i][key] and d2[i][key])
    n = n10 + n01
    p = 1.0 if n == 0 else min(1.0, sum(math.comb(n,k) for k in range(0, min(n10,n01)+1))*2/2**n)
    return len(ids), n10, n01, p

print("\n--- 413-id population: ORPO vs its SFT parent ---")
n, n10, n01, p = mcnemar(o413, sft)
cap_o = sum(1 for i in o413 if o413[i]["hit_budget"])/len(o413)
cap_s = sum(1 for i in sft if sft[i]["hit_budget"])/len(sft)
print(f"ORPO cap={cap_o:.2%}  SFT cap={cap_s:.2%}  delta={100*(cap_o-cap_s):+.2f}pp")
print(f"McNemar n={n} ORPO-only-capped={n10} SFT-only-capped={n01} exact p={p:.3g}")
mo = statistics.median([r["n_gen"] for r in o413.values()]); ms = statistics.median([r["n_gen"] for r in sft.values()])
print(f"median n_gen: ORPO={mo:.0f} SFT={ms:.0f}")

print("\n--- answer_tokens (does brevity survive?) ---")
for name, d in (("base", base), ("sft", sft), ("orpo413", o413)):
    print(f"  {name}: mean answer_tokens={statistics.mean([r['answer_tokens'] for r in d.values()]):.0f} "
          f"median={statistics.median([r['answer_tokens'] for r in d.values()]):.0f}")
