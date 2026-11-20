"""Verify the two ORPO runs are the same weights + same prompt rendering,
so the 16 disagreements are sampling noise and not a configuration difference."""
import json, hashlib

ROOT = "/mnt/newvolume/AI/eagle4-diag"
def load(p):
    return {r["i"]: r for r in (json.loads(l) for l in open(f"{ROOT}/results/{p}") if l.strip())}

o130 = load("term_orpo_gen08/orpo.jsonl")
o413 = load("samecard_orpo_413/orpo.jsonl")
r130 = json.load(open(f"{ROOT}/results/term_orpo_gen08/run_orpo.json"))
r413 = json.load(open(f"{ROOT}/results/samecard_orpo_413/run_orpo.json"))
print("model sha equal:", r130["model_sha256"] == r413["model_sha256"], r130["model_sha256"][:16])
for k in ("ctx", "n_predict", "temperature", "top_p", "top_k", "min_p", "chat_template_sha256", "device"):
    print(f"  {k}: {r130.get(k)} vs {r413.get(k)}  same={r130.get(k)==r413.get(k)}")

ids = sorted(i for i in o130 if i in o413)
np_mism = [i for i in ids if o130[i]["n_prompt"] != o413[i]["n_prompt"]]
print(f"\nn_prompt mismatches: {len(np_mism)} / {len(ids)}")
print(f"n_prompt sample: {[(i, o130[i]['n_prompt'], o413[i]['n_prompt']) for i in ids[:3]]}")

# text-prefix agreement on traces that DID agree in n_gen
same_ng = [i for i in ids if o130[i]["n_gen"] == o413[i]["n_gen"]]
pref = sum(1 for i in same_ng if o130[i]["text"][:200] == o413[i]["text"][:200])
print(f"identical n_gen traces: {len(same_ng)}; of those first-200-chars identical: {pref}")
