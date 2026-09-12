# Sizing an embedding server for a client that feeds it unbounded text

## The server contract (llama.cpp)

- An embedding server clamps to the model's TRAINING context and **rejects** oversized input — it never truncates. nomic-embed-text-v1.5 is 2048 tokens/slot however you configure it: `--ctx-size 8192` does not lift it, and `--batch-size/--ubatch-size` only raise the physical-batch ceiling.
- Oversized input answers `500` with the real reason: `input (5125 tokens) is too large to process. increase the physical batch size (current batch size: 4096)`. Confirm the effective window from the server itself: `curl -s http://127.0.0.1:8096/props` → `default_generation_settings.n_ctx` (per slot).
- Known-good sizing on this rig: `--embeddings --pooling mean --n-gpu-layers 99 --batch-size 4096 --ubatch-size 4096 -dev Vulkan1 --no-webui` (run it on the MI25; the 7700XT is the display card and is already at ~11.4/12.3 GiB with an extractor loaded). Chunks (~1200 tokens) and queries are far inside the window; the danger is any client that embeds MERGED or otherwise unbounded text.

## Why "the server will handle it" fails, and what the failure looks like downstream

- LightRAG truncates embed inputs at `max_token_size`, default **8192** — the openai provider default, a function parameter in `lightrag/llm/openai.py`, and **not settable by any env var** in 1.5.7. It is 4x the local embedder's window, so the protection never engages.
- The 500 comes back as `openai.InternalServerError`, which the storage retry wraps — so **the error names the STORE, not the embedder**: `NanoVectorDBStorage[entities]: RetryError[... InternalServerError]` → `IndexFlushError: NanoVectorDBStorage[entities] index flush failed` → `ERROR: Pipeline halted on internal storage error ... affected documents remain queued (PENDING/FAILED)`. Read it as "an embed call inside the upsert/flush failed" before suspecting the vector store.
- Blast radius: the pipeline halts itself (servers still resident, `gpu_busy_percent` at 0/2%) and every in-flight doc flips to FAILED (87 of 135 in one run). `reprocess_failed` recovers them, **but a plain retry reproduces the halt** whenever re-processing re-merges into the same oversized text — fix the input size first, then requeue.

### Diagnosis order

1. Failure text, straight out of the store (fastest discriminator):
   `python3 -c "import json,collections;d=json.load(open('<ws>/kv_store_doc_status.json'));print(collections.Counter(str(v.get('error_msg'))[:110] for v in d.values() if v.get('status')=='failed').most_common(3))"`
2. If it names a vector store, go to the EMBED server log, not the graph: `grep -aE 'too large|500 |send_error' <embed-server>.log` — that is where the actual message lives.
3. Measure the offenders: in the graphml the field ids are opaque (`dN`); map them with `attr.name` first, then count `description` values longer than `window_tokens * 4` chars.
4. `curl :8096/props` for the true per-slot window.
5. After any halt, check **store staleness**: `vdb_entities.json` mtime vs `graph_chunk_entity_relation.graphml` mtime — a stale vdb means entities extracted after the last successful flush have no vectors yet, so queries silently miss them.

## Fixes, most-preferred first

- **Truncate on the client side with a proxy in front of the embed server** (validated: the same 5,125-token input returns 500 directly and 200 through the proxy). `~/benchmarks/embed-truncate-proxy.py <listen> <upstream> <max_chars>` clips each `input` string, forwards everything else untouched, and logs what it cut; `~/benchmarks/test-embed-proxy.sh` proves it on a spare port WITHOUT rewiring the live path. Then point the client's embedding base URL at the proxy. No graph change, no extra GPU cost, survives library upgrades. Clipping is character-based (~4 chars/token for prose) — leave margin: 6000 chars ≈ 1500 tokens against a 2048 window.
- **Bound the growth at the source** (the durable answer when adding many corpora): LightRAG's `FORCE_LLM_SUMMARY_ON_MERGE=3` (+ `SUMMARY_MAX_TOKENS`, `SUMMARY_CONTEXT_SIZE`) makes each merge produce an LLM summary instead of a concatenation, so descriptions never exceed the window. Supported env vars, no patching; costs GPU calls per merge and changes how descriptions read.
- **Patch `max_token_size` 8192 -> ~2000** in `lightrag/llm/openai.py`: stored text stays complete, only the embed call is clipped. Cheap, but a site-packages edit a tool upgrade silently reverts.

## What a RAG client demands, as planning input

- Descriptions are unbounded BY DESIGN in a merging graph: every corpus contributes a hub entity named after its subject (`Vim` reached ~6,138 tokens in a 5 MB corpus) plus primitives (`Object`, `String`, `int`) that merge across ALL corpora and grow fastest.
- Measured extraction cost on the dual-card rig: ~1.9 chunks/min → **1 MB of markdown ≈ 29 chunks ≈ 1.7 h**. Decide corpus size against that before generating it (`--all` tool-doc scraping produces 30-80 MB, i.e. days).
- Graph-topology rules for multi-corpus work (one workspace = one retrieval domain because there is no query-time doc filter, per-domain workspaces, promotion per workspace) belong to the user-owned `local-rag-stack` skill — run `hermes curator adopt local-rag-stack` to make them curatable.

## Helpers (~/benchmarks)

- `embed-truncate-proxy.py` + `test-embed-proxy.sh` — the fix, with an inert self-test.
- `embed-status.py` — embedder latency (single + realistic batch) plus the job's chunk rate/ETA.
- `vdb-inspect.py` — structure/health of `vdb_*.json`; note vectors are base64+zlib strings, so a record's vector LENGTH (~1990 chars) is not the dimension (768) — do not read that as corruption.
