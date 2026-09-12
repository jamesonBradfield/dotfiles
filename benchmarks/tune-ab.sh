#!/bin/bash
# Tuning A/B on dual-GPU Q4_K_M 27B (baseline ~10.7 t/s)
M=/mnt/newvolume/models/Qwen3.8-27B-UD-Q4_K_M.gguf
OUT=/home/jamesontb/benchmarks
bench() {
  local tag="$1"; shift   # remaining args = llama-bench flags
  echo "===== $tag"
  llama-bench -m $M -ngl 99 -dev Vulkan0,Vulkan1 -sm layer -p 32 -n 64 -r 5 -o json "$@" > $OUT/tune-$tag.json 2>$OUT/tune-$tag.err
  python3 -c "
import json
try:
    d=json.load(open('$OUT/tune-$tag.json'))
    tg=[o['avg_ts'] for o in d if o.get('n_gen')==64]
    print('  %-12s tg %.2f t/s  (min %.2f max %.2f n=%d)' % ('$tag', sum(tg)/len(tg), min(tg), max(tg), len(tg)))
except Exception as e:
    print('  $tag FAILED:', open('$OUT/tune-$tag.err').read().strip().splitlines()[-1][:120])
"
  sleep 3
}
gtt() { RADV_PERFTEST=nogttspill "$@"; }

bench base-fa      -fa on
bench ts74         -fa on -ts 7,4
bench ts32         -fa on -ts 3,2
bench nofa
bench ts74-nofa    -ts 7,4
echo "===== gtt"
RADV_PERFTEST=nogttspill llama-bench -m $M -ngl 99 -dev Vulkan0,Vulkan1 -sm layer -p 32 -n 64 -r 5 -fa on -o json > $OUT/tune-gtt.json 2>$OUT/tune-gtt.err
python3 -c "
import json
try:
    d=json.load(open('$OUT/tune-gtt.json'))
    tg=[o['avg_ts'] for o in d if o.get('n_gen')==64]
    print('  %-12s tg %.2f t/s  (min %.2f max %.2f n=%d)' % ('gtt', sum(tg)/len(tg), min(tg), max(tg), len(tg)))
except Exception as e:
    print('  gtt FAILED:', open('$OUT/tune-gtt.err').read().strip().splitlines()[-1][:120])
"
echo "ALL DONE"
