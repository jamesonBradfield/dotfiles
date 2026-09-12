#!/bin/bash
# Kick the interrupted reindex docs and confirm the pipeline actually starts.
echo "=== reproducing: POST /documents/reprocess_failed"
curl -s -m 60 -X POST http://127.0.0.1:9626/documents/reprocess_failed \
     -H 'Content-Type: application/json' -d '{}' | head -c 300
echo
sleep 25
echo "=== pipeline status:"
curl -s -m 10 http://127.0.0.1:9626/documents/pipeline_status | python3 -c "
import json,sys
d=json.load(sys.stdin)
print(' ', {k: d.get(k) for k in ('busy','job_name','latest_message')})"
echo "=== counts:"
curl -s -m 10 http://127.0.0.1:9626/documents/status_counts
echo
echo "=== extractor seeing work? (recent slot activity)"
tail -3 /home/jamesontb/benchmarks/reindex-llm.log | cut -c1-140
