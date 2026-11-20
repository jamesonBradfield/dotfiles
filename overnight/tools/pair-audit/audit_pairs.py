"""R-15 step 1-2: run the deterministic veto audit over the 834-pair gen08 set.

Records per-pair veto verdicts by check and by pair kind, then cross-tabs them
against the 130 capped@2048 traces in results/term_v4/base.jsonl — the only
population on which an ORPO delta is measurable with existing runs.
"""
import json, collections, statistics

ROOT = "/mnt/newvolume/AI/eagle4-diag"
PAIRS = f"{ROOT}/data/orpo_pairs_gen08_clean.jsonl"
BASE = f"{ROOT}/results/term_v4/base.jsonl"
SEQS = f"{ROOT}/data/gen08/seqs.jsonl"
HOLD = f"{ROOT}/data/gen08/holdout80.json"

pairs = [json.loads(l) for l in open(PAIRS) if l.strip()]
seqs = {r["i"]: r for r in (json.loads(l) for l in open(SEQS) if l.strip())}
base = [json.loads(l) for l in open(BASE) if l.strip()]
hold = set(json.load(open(HOLD))["ids"])

# ---- population facts -------------------------------------------------
kinds = collections.Counter(p["kind"] for p in pairs)
traces = set(p["trace"] for p in pairs)
print(f"pairs={len(pairs)} traces={len(traces)} kinds={dict(kinds)}")
print(f"seqs={len(seqs)} base={len(base)} holdout={len(hold)}")

capped = [r for r in base if r.get("hit_budget")]
print(f"base hit_budget(capped@2048)={len(capped)} uncapped={len(base)-len(capped)}")
cap_ids = set(r["i"] for r in capped)

# the 113 known-good deliberators that DID terminate (report 74's control)
good113 = [r for r in base if r.get("n_gen", 0) >= 1200 and len(r.get("text") or "") >= 6000]
good_ids = set(r["i"] for r in good113)
print(f"known-good (n_gen>=1200 & text>=6000)={len(good113)}")

# ---- deterministic checks over the chosen side ------------------------
def checks(p):
    ch = p["chosen_ids"]
    tr = p["trace"]
    prompt_ids = seqs.get(tr, {}).get("prompt_ids") or []
    n_prompt = len(prompt_ids)
    out = {}
    out["eos_last"] = (ch[-1] == 1)                    # EOS id 1 last
    out["think_closed"] = (4 in ch)                    # think-close id 4 present
    out["not_holdout"] = (tr not in hold)
    out["fits_1536"] = (n_prompt + len(ch)) <= 1536 if n_prompt else None
    return out, n_prompt

seen = collections.Counter()
veto_rows = []
no_prompt = 0
lens = []
for p in pairs:
    key = (p["trace"], p["pos"], tuple(p["chosen_ids"]))
    seen[key] += 1
    c, n_prompt = checks(p)
    if n_prompt == 0:
        no_prompt += 1
    lens.append(n_prompt + len(p["chosen_ids"]) if n_prompt else None)
    failed = [k for k, v in c.items() if v is False]
    if seen[key] > 1:
        failed.append("dup")
    if failed:
        veto_rows.append((p["trace"], p["kind"], p["pos"], failed))

print(f"\npairs with no prompt_ids in seqs.jsonl: {no_prompt}")
tot = [x for x in lens if x]
print(f"n_prompt+len(chosen): median {statistics.median(tot):.0f} max {max(tot)} "
      f"over1536={sum(1 for x in tot if x > 1536)}")

print(f"\n--- deterministic vetoes: {len(veto_rows)} / {len(pairs)} ---")
per_check = collections.Counter()
for _, _, _, failed in veto_rows:
    for f in failed:
        per_check[f] += 1
print("by check:", dict(per_check) or "NONE")
for r in veto_rows[:20]:
    print("  veto", r)

# ---- step 2: does the veto set sit in the measurable population? ------
# base rate first: how much of the pair set is even drawn from capped traces
pair_traces_by_kind = collections.defaultdict(set)
for p in pairs:
    pair_traces_by_kind[p["kind"]].add(p["trace"])

print("\n--- pair-set provenance vs the 130 capped@2048 population ---")
in_cap = traces & cap_ids
print(f"pair traces: {len(traces)}  in capped={len(in_cap)}  in known-good113={len(traces & good_ids)}  "
      f"in holdout={len(traces & hold)}  in base at all={len(traces & set(r['i'] for r in base))}")

npairs_cap = sum(1 for p in pairs if p["trace"] in cap_ids)
print(f"pairs drawn from capped traces: {npairs_cap}/{len(pairs)} = {100*npairs_cap/len(pairs):.1f}%")
for k in kinds:
    ps = [p for p in pairs if p["kind"] == k]
    nc = sum(1 for p in ps if p["trace"] in cap_ids)
    print(f"  kind {k:8s}: pairs={len(ps):4d} from-capped={nc:4d} ({100*nc/len(ps):.1f}%)")

veto_in_cap = sum(1 for t, _, _, _ in veto_rows if t in cap_ids)
print(f"\nvetoes landing in capped population: {veto_in_cap}/{len(veto_rows)}")

# per-trace pair density: the unit of independent information
dens = collections.Counter(p["trace"] for p in pairs)
print(f"\npairs/trace: mean {statistics.mean(dens.values()):.2f} median {statistics.median(dens.values()):.0f} "
      f"max {max(dens.values())}")
print(f"capped traces contributing pairs: {len(in_cap)} of {len(cap_ids)} capped ids")

# ---- what outcome labels exist for pair traces? ----------------------
import os
for stage in ("term_v5_ub4096", "term_v5_ub8192"):
    pth = f"{ROOT}/results/{stage}/base.jsonl"
    if os.path.exists(pth):
        ids = set(json.loads(l)["i"] for l in open(pth) if l.strip())
        print(f"{stage}: {len(ids)} ids, overlap with pair traces = {len(traces & ids)}")
    else:
        print(f"{stage}: MISSING")
