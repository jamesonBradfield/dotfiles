#!/bin/bash
# Tiel-Coder-35B-A3B IQ3_XXS bench: dual-GPU (primary Q) + MI25-solo + 7700XT attempt
OUT=/home/jamesontb/benchmarks
M=""
for cand in /home/jamesontb/Downloads/Tiel-Coder-35B-A3B-UD-IQ3_XXS.gguf \
           /home/jamesontb/.cache/huggingface/hub/*peculiar-ragdoll*/*IQ3_XXS.gguf \
           /mnt/newvolume/models/Tiel-Coder-35B-A3B-UD-IQ3_XXS.gguf; do
  [ -f "$cand" ] && M="$cand" && break
done
if [ -z "$M" ]; then
  echo "waiting for Tiel IQ3_XXS file..."
  for i in $(seq 1 180); do
    for cand in /home/jamesontb/Downloads/Tiel-Coder-35B-A3B-UD-IQ3_XXS.gguf \
               /mnt/newvolume/models/Tiel-Coder-35B-A3B-UD-IQ3_XXS.gguf; do
      [ -f "$cand" ] && M="$cand" && break 2
    done
    sleep 10
  done
fi
if [ -z "$M" ]; then echo "FILE NEVER APPEARED"; exit 1; fi
SIZE=$(stat -c%s "$M")
echo "=== Tiel IQ3_XXS found: $M ($((SIZE/1000000000)).${SIZE: -9:1}GB)"
b() {
  local tag="$1"; shift
  llama-bench -m "$M" -ngl 99 -p 32 -n 64 -r 5 -fa on -o json "$@" > $OUT/tiel-$tag.json 2>$OUT/tiel-$tag.err
  python3 -c "
import json
try:
    d=json.load(open('$OUT/tiel-$tag.json'))
    tg=[o['avg_ts'] for o in d if o.get('n_gen')==64]
    pp=[o['avg_ts'] for o in d if o.get('n_prompt')==32]
    if tg: print('  %-12s tg %6.2f (min %5.2f max %5.2f n=%d) | pp %.0f' % ('$tag', sum(tg)/len(tg), min(tg), max(tg), len(tg), sum(pp)/len(pp) if pp else 0))
    else: print('  $tag no data:', open('$OUT/tiel-$tag.err').read().strip().splitlines()[-1][:100])
except Exception:
    print('  $tag INCOMPLETE/FAILED')
"
  sleep 3
}
echo "=== Tiel benches"
b dual     -dev Vulkan0,Vulkan1 -sm layer
b mi25     -dev Vulkan1
b v0try    -dev Vulkan0
echo "ALL DONE"
