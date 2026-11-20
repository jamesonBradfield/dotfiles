import json, glob, os
ROOT = "/mnt/newvolume/AI/eagle4-diag/results"
files = ["term_v4/base.jsonl", "term_orpo_gen08/orpo.jsonl",
         "overthink/base-f16.jsonl", "overthink/orpo-gen08-f16.jsonl",
         "overthink/sft-gen08-f16.jsonl", "samecard_sft_130/sft.jsonl",
         "samecard_base_413/base.jsonl", "samecard_orpo_413/orpo.jsonl",
         "term_v4/sft.jsonl"]
for f in files:
    p = os.path.join(ROOT, f)
    if not os.path.exists(p):
        print(f"--- {f}: MISSING"); continue
    r = json.loads(open(p).readline())
    print(f"--- {f}")
    print("    keys:", sorted(r.keys()))
    dd = {k: (str(v)[:70]) for k, v in r.items() if k not in ("text", "ids", "chosen_ids")}
    print("    vals:", dd)
