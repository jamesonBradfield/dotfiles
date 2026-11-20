import json, statistics

path = "/mnt/newvolume/AI/eagle4-diag/data/pool_v2.jsonl"
rows = []
with open(path) as f:
    for line in f:
        line = line.strip()
        if line:
            rows.append(json.loads(line))

toks = [r.get("prompt_tokens") for r in rows]
have = [t for t in toks if isinstance(t, int)]
print("rows=", len(rows), "with prompt_tokens=", len(have))
print("sum_prompt_tokens=", sum(have))
print("mean=", round(statistics.mean(have), 1), "median=", statistics.median(have))
print("min=", min(have), "max=", max(have))
qs = statistics.quantiles(have, n=10)
print("deciles=", [round(q,1) for q in qs])
for ctx in (512, 2048, 4096):
    print(f"chunks_at_ctx{ctx}_by_sum=", sum(have)//ctx)

# field inventory + src distribution + distinct system prompts
keys = {}
src = {}
sys_set = set()
for r in rows:
    for k in r: keys[k] = keys.get(k,0)+1
    src[r.get("src","?")] = src.get(r.get("src","?"),0)+1
    sys_set.add(r.get("system",""))
print("fields=", keys)
print("src=", src)
print("distinct_system_prompts=", len(sys_set))
sl = [len(s) for s in sys_set]
print("system_chars min/median/max=", min(sl), statistics.median(sl), max(sl))
ua = [len(r.get("user","")) for r in rows]
print("user_chars mean=", round(statistics.mean(ua),1), "median=", statistics.median(ua))
# duplicate user prompts
from collections import Counter
c = Counter(r.get("user","") for r in rows)
print("distinct_user_prompts=", len(c), "top dup counts=", c.most_common(3))
