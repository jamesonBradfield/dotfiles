#!/bin/bash
# DFL brain cold/warm load test after the NVMe move.
# Verifies: (1) load time off NVMe vs the 216 s USB-HDD baseline, (2) device = MI25 (Vulkan1),
# (3) the ttl pin holds the model resident after the request.
set -u
URL=http://127.0.0.1:8080/v1/chat/completions
M=Dirk-Qwen3.8-9B-Q4_K_M
vram() { awk '{printf "%.2f GiB", $1/1073741824}' /sys/class/drm/card1/device/mem_info_vram_used; }
vram0() { awk '{printf "%.2f GiB", $1/1073741824}' /sys/class/drm/card2/device/mem_info_vram_used; }

echo "=== restarting llama-swap"
systemctl --user restart llama-swap
for i in $(seq 1 40); do curl -sf -m 2 http://127.0.0.1:8080/v1/models >/dev/null 2>&1 && break; sleep 1; done
pkill -x llama-server 2>/dev/null; sleep 1
echo "  ready. MI25 VRAM before: $(vram)   |   7700XT: $(vram0)"

echo "=== COLD request (loads 7.6 GB from NVMe, was 216 s from the USB HDD)"
curl -s -m 300 -o /tmp/dfl-cold.json -w "  ttfb=%{time_starttransfer}s  total=%{time_total}s\n" "$URL" \
  -H 'Content-Type: application/json' -d '{"model":"'"$M"'","max_tokens":40,"temperature":0.6,
  "messages":[{"role":"system","content":"You are Jamie accountability partner. One terse sentence, no preamble."},
  {"role":"user","content":"TRIPWIRE: 45 min, no code changes, distraction window open. One sentence."}]}'
echo "  reply: $(jq -r '.choices[0].message.content // .error' /tmp/dfl-cold.json 2>/dev/null | head -2)"
echo "  MI25 VRAM after cold: $(vram)   |   7700XT: $(vram0)"

echo "=== WARM request (model now resident)"
curl -s -m 120 -o /tmp/dfl-warm.json -w "  ttfb=%{time_starttransfer}s  total=%{time_total}s\n" "$URL" \
  -H 'Content-Type: application/json' -d '{"model":"'"$M"'","max_tokens":40,"temperature":0.7,
  "messages":[{"role":"user","content":"Say one short sentence to get someone back to work. Vary it."}]}'
echo "  reply: $(jq -r '.choices[0].message.content // .error' /tmp/dfl-warm.json 2>/dev/null | head -2)"

echo "=== ttl pin check (should still be resident, no request in between)"
sleep 20
echo "  MI25 VRAM 20 s later: $(vram)"
pgrep -x llama-server >/dev/null && echo "  llama-server still resident: YES" || echo "  llama-server resident: NO (ttl released it)"

echo "=== load log (llama-swap journal)"
journalctl --user -u llama-swap --since "-3 min" --no-pager 2>/dev/null | grep -iE 'load time|Vulkan|xfer|error|listening' | tail -8 | cut -c1-150
