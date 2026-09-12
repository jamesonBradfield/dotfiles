#!/bin/bash
# Park the reindex safely while the MI25 blower is fixed:
#   - stop the reindex LightRAG server (9626) so the pipeline stops burning docs on a dead extractor
#   - make sure the extractor/embed servers are down (no GPU load, card cools)
#   - stop the monitor (it would only report a stall)
# Doc states survive in doc_status; /documents/reprocess_failed retries everything later.
echo "=== stopping reindex LightRAG (9626)"
for p in $(pgrep -f 'lightrag-server --working-dir /home/jamesontb/reindex-work'); do
  echo "  TERM $p"; kill -TERM "$p" 2>/dev/null
done
for i in $(seq 1 15); do
  pgrep -f 'lightrag-server --working-dir /home/jamesontb/reindex-work' >/dev/null || break; sleep 1
done
for p in $(pgrep -f 'lightrag-server --working-dir /home/jamesontb/reindex-work'); do kill -KILL "$p" 2>/dev/null; done

echo "=== stopping monitor"
for p in $(pgrep -f 'reindex-monitor\.py'); do kill -TERM "$p" 2>/dev/null; done

echo "=== stopping any remaining GPU servers (8096/8098)"
for port in 8098 8096; do
  for p in $(pgrep -f "llama-server --port $port"); do kill -TERM "$p" 2>/dev/null; done
done
sleep 4
for port in 8098 8096; do
  for p in $(pgrep -f "llama-server --port $port"); do kill -KILL "$p" 2>/dev/null; done
done

echo
echo "=== ports (no listener = truly down):"
ss -ltn 2>/dev/null | grep -E ':(8096|8098|9626)' || echo "  8096/8098/9626 all closed"
echo "=== production LightRAG still healthy:"
curl -s -m 5 http://127.0.0.1:9621/health >/dev/null 2>&1 && echo "  :9621 OK" || echo "  :9621 PROBLEM"
echo "=== thermals:"
awk '{printf "  MI25 junction %.0fC\n", $1/1000}' /sys/class/hwmon/hwmon1/temp2_input
echo "  blower pwm7=$(cat /sys/class/hwmon/hwmon3/pwm7)/255 fan7=$(cat /sys/class/hwmon/hwmon3/fan7_input) RPM"
echo "=== doc states preserved:"
python3 -c "
import json, collections
d=json.load(open('/home/jamesontb/reindex-work/kv_store_doc_status.json'))
print('  ', dict(collections.Counter(v.get('status') for v in d.values())))
" 2>/dev/null
