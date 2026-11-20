"""R-15 decisive test: the 96 ORPO wall-breaks vs pair-set membership.
If the breaks happen on traces with zero training pairs, the pair set (and any
veto applied to it) cannot be the mechanism behind the measured outcome."""
import json, collections

ROOT = "/mnt/newvolume/AI/eagle4-diag"
pairs = [json.loads(l) for l in open(f"{ROOT}/data/orpo_pairs_gen08_clean.jsonl") if l.strip()]
pt = collections.Counter(p["trace"] for p in pairs)
pair_traces = set(pt)

def load(p):
    return {r["i"]: r for r in (json.loads(l) for l in open(f"{ROOT}/results/{p}") if l.strip())}

base = load("term_v4/base.jsonl")
orpo = load("samecard_orpo_413/orpo.jsonl")   # 413-id ORPO arm

flips = [i for i in base if base[i]["hit_budget"] and i in orpo and not orpo[i]["hit_budget"]]
holds = [i for i in base if base[i]["hit_budget"] and i in orpo and orpo[i]["hit_budget"]]
print(f"capped-in-base ids measured by ORPO(413): {len(flips)+len(holds)}")
print(f"  flipped out of the wall: {len(flips)}")
print(f"  still capped:            {len(holds)}")

flips_with = [i for i in flips if i in pair_traces]
holds_with = [i for i in holds if i in pair_traces]
print(f"\nflipped traces that contributed >=1 training pair: {len(flips_with)} / {len(flips)}")
print(f"still-capped traces that contributed >=1 pair:     {len(holds_with)} / {len(holds)}")
print(f"  pair counts on those: flips={[pt[i] for i in flips_with]} holds={[pt[i] for i in holds_with]}")
print(f"\nflips attributable to a trace with pairs: {100*len(flips_with)/len(flips):.1f}%")

# pair traces present in the 413 population at all: what happened to them?
in_base = [t for t in pair_traces if t in base]
print(f"\npair traces present in 413: {len(in_base)}")
d = collections.Counter()
for t in in_base:
    b = base[t]["hit_budget"]; o = orpo.get(t, {}).get("hit_budget")
    d[(b, o)] += 1
print("  (base_capped, orpo_capped) among pair traces:", dict(d))

# leverage ceiling: a maximal veto restricted to the measurable population
cap_ids = set(i for i in base if base[i]["hit_budget"])
pairs_on_cap = sum(v for t, v in pt.items() if t in cap_ids)
print(f"\nmaximal veto over the 130-wall population removes {pairs_on_cap}/{len(pairs)} pairs "
      f"({100*pairs_on_cap/len(pairs):.2f}% of training data)")
print(f"pairs on still-capped traces: {sum(v for t, v in pt.items() if t in set(holds))}")
print(f"pairs on broken-wall traces:  {sum(v for t, v in pt.items() if t in set(flips))}")
