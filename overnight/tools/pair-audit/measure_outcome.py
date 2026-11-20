"""R-15: measure the actual ORPO outcome on the 130 capped@2048 ids, paired by id,
then test whether an empty veto set can explain any of it."""
import json, statistics, collections

ROOT = "/mnt/newvolume/AI/eagle4-diag"

def load(p):
    return {r["i"]: r for r in (json.loads(l) for l in open(p) if l.strip())}

base = load(f"{ROOT}/results/term_v4/base.jsonl")
orpo = load(f"{ROOT}/results/term_orpo_gen08/orpo.jsonl")
cap_ids = [i for i, r in base.items() if r.get("hit_budget")]
print(f"base={len(base)} orpo={len(orpo)} capped ids={len(cap_ids)}")
print(f"orpo covers capped ids: {sum(1 for i in cap_ids if i in orpo)}/{len(cap_ids)}")

def rate(d, ids, key="hit_budget"):
    return sum(1 for i in ids if d.get(i, {}).get(key)) / len(ids)

for label, ids in (("capped-130", cap_ids), ("all-base-413", sorted(base))):
    b = rate(base, ids); o = rate(orpo, ids)
    print(f"\n{label}: cap@2048 base={b:.1%} orpo={o:.1%} delta={100*(o-b):+.1f}pp")

# paired flip table on the 130
tab = collections.Counter()
for i in cap_ids:
    tab[(bool(base[i].get("hit_budget")), bool(orpo.get(i, {}).get("hit_budget")))] += 1
print("\npaired 130 (base_capped, orpo_capped):", dict(tab))
flip_out = tab[(True, False)]; flip_in = tab[(False, True)]
print(f"flipped out of the wall: {flip_out}  flipped into it: {flip_in}  net {flip_out-flip_in}")

# median n_gen on the same ids
def med(d, ids):
    xs = [d[i].get("n_gen", 0) for i in ids if i in d]
    return statistics.median(xs), statistics.mean(xs)
for label, ids in (("capped-130", cap_ids), ("all-base-413", sorted(base))):
    mb, ab = med(base, ids); mo, ao = med(orpo, ids)
    print(f"{label}: n_gen base median={mb:.0f} mean={ab:.0f} | orpo median={mo:.0f} mean={ao:.0f}")

# does the ORPO arm terminate (EOS) rather than just run out?
for label, ids in (("capped-130", cap_ids),):
    for name, d in (("base", base), ("orpo", orpo)):
        fin = sum(1 for i in ids if d.get(i, {}).get("finish") == "stop")
        print(f"{label} {name}: finish=='stop' {fin}/{len(ids)}")

# holdout80 coverage anywhere
hold = set(json.load(open(f"{ROOT}/data/gen08/holdout80.json"))["ids"])
print(f"\nholdout80 ids={len(hold)}; covered by base={len(hold & set(base))} orpo={len(hold & set(orpo))}")
