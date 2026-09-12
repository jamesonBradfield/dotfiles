#!/bin/bash
# Abort the nvim ingestion (too loud). Stops the extraction load; keeps ALL state so it can resume.
echo "=== stopping the ingestion driver"
for p in $(pgrep -f 'nvim-ingest\.py'); do echo "  TERM $p"; kill -TERM "$p" 2>/dev/null; done

echo "=== stopping the GPU extractors + proxy"
for port in 8098 8099; do
  for p in $(pgrep -f "llama-server --port $port"); do echo "  TERM :$port pid $p"; kill -TERM "$p" 2>/dev/null; done
done
for p in $(pgrep -f 'llm-roundrobin-proxy\.py'); do kill -TERM "$p" 2>/dev/null; done
sleep 6
for port in 8098 8099; do
  for p in $(pgrep -f "llama-server --port $port"); do kill -KILL "$p" 2>/dev/null; done
done

echo "=== stopping the reindex workspace LightRAG (:9626) — doc state stays on disk"
for p in $(pgrep -f 'lightrag-server --working-dir /home/jamesontb/reindex-work'); do kill -TERM "$p" 2>/dev/null; done
sleep 5
for p in $(pgrep -f 'lightrag-server --working-dir /home/jamesontb/reindex-work'); do kill -KILL "$p" 2>/dev/null; done

echo
echo "=== after 25s:"
sleep 25
for c in 1 2; do echo "  card$c VRAM: $(awk '{printf "%.1f", $1/1073741824}' /sys/class/drm/card$c/device/mem_info_vram_used) GiB"; done
echo "  MI25: $(awk '{printf "%.0f", $1/1000}' /sys/class/hwmon/hwmon1/temp2_input)C  blower $(cat /sys/class/hwmon/hwmon3/fan7_input) RPM"
echo "  7700XT: $(awk '{printf "%.0f", $1/1000}' /sys/class/hwmon/hwmon2/temp2_input)C  fan $(cat /sys/class/hwmon/hwmon2/fan1_input 2>/dev/null) RPM"
echo "  case fans: fan1=$(cat /sys/class/hwmon/hwmon3/fan1_input) fan2=$(cat /sys/class/hwmon/hwmon3/fan2_input) fan3=$(cat /sys/class/hwmon/hwmon3/fan3_input) fan4=$(cat /sys/class/hwmon/hwmon3/fan4_input) fan5=$(cat /sys/class/hwmon/hwmon3/fan5_input) RPM"
echo "  listening 8095/8098/8099/9626: $(ss -ltn 2>/dev/null | grep -cE ':(8095|8098|8099|9626) ')"
echo "  production :9621 still up: $(curl -s -m 5 http://127.0.0.1:9621/health >/dev/null 2>&1 && echo yes || echo NO)"
