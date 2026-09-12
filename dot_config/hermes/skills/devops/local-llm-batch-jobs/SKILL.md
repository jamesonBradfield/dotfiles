---
name: local-llm-batch-jobs
description: Use when bulk-running local-LLM extraction/re-index jobs.
---

# Local-LLM batch jobs (bulk extraction, re-index, long unattended runs)

For work measured in hours against local llama.cpp servers — corpus re-indexing, structured
extraction, bulk scoring. Interactive chat config (a swapping proxy like llama-swap) is the wrong
substrate for these; it evicts models mid-call and hides which tier failed.

## Non-negotiables

1. **Disable thinking for structured output.** Any reasoning model (Qwen3.x hybrid, gpt-oss, R1-style)
   will spend the whole output budget on chain-of-thought and return nothing usable. The knob is
   TEMPLATE-FAMILY-specific: Qwen/DeepSeek-style templates take
   `--chat-template-kwargs '{"enable_thinking":false}'`; harmony/effort-style templates (gpt-oss)
   ignore that variable and take `'{"reasoning_effort":"low"}'` instead. Verified on both: 0-130
   reasoning tokens, direct JSON, throughput unchanged. Confirm the flag worked (reasoning_content
   length ~0) before blaming the model — a silently-ignored kwarg looks exactly like a broken model.
   Two symptoms mean you forgot it —
   `Received empty content ... budget consumed by reasoning`, and a runaway generation that trips the
   pipeline's per-call worker timeout (e.g. "Worker execution timeout after 480s").
2. **Cap output at the server with `--n-predict`.** Extraction frameworks often send no `max_tokens`
   at all (LightRAG's OpenAI binding never sets it), so a single bad generation can run for the full
   context window and blow the worker timeout. 4096 is a sane ceiling for entity/relation output.
3. **Dedicated servers, not a proxy, for the run.** Stop the interactive proxy for the duration, and
   remember the proxy was serving *several* roles: if embeddings also went through it, every doc will
   fail at MERGE with `APIConnectionError` unless you start a replacement embed server on another
   device. Give the batch work one card, embeddings the other.
   - **Stopping the proxy is not enough — verify nothing can trigger a load during the run.** A
     swapping proxy that is left running will load whatever a later request names, and an entry with a
     long/pinned `ttl` goes nowhere else. One stray request from any consumer (an interactive chat, a
     memory/RAG service, a monitoring cron) then spills the card that is running a *dedicated*
     extractor, and throughput collapses with zero errors or warnings. Park the tier before the run
     (`systemctl --user stop <proxy> <framework-service>`), and re-check `pgrep -x llama-server` is
     empty as part of preflight.
   - Parking with `systemctl --user stop` does NOT kill the batch rig: servers launched via
     `nohup setsid` belong to the session/caller cgroup, not the unit's, so only the unit's own
     children die. Confirm afterwards with the port check (`ss -ltn`), not by assumption. Ship a
     `services-restore.sh` that starts the parked tier AND smoke-tests it, and run it when the batch
     finishes rather than trusting a trap inside the runner.
   - **Audit every endpoint the framework will call before launching.** `grep -E '_BINDING_HOST'` in
     the run's own `.env`/config and `curl` each one for a listener: a rig that starts the extractor
     but forgets the dedicated embed port looks completely healthy and only fails when the pipeline
     first needs embeddings (chunk flush/merge), hours in. The embed endpoint is the one that gets
     missed because a chat-only rig looks complete.
   - **Preflight the MODEL FILES, not just the endpoints — and treat an embedding model as part of the index's identity.** A run's model paths can sit behind a symlink onto a drive that failed to mount, so the resume aborts on `MISSING <path>` while every endpoint still answers; a `nofail` fstab entry makes that failure silent (no failed unit, just `Dependency failed for /mnt/...` in the journal). Check each model file exists BEFORE launching. Then: a second copy of the same-named embedding model is NOT a drop-in substitute mid-corpus — two copies here differed (146,146,432 B vs 146,029,824 B, md5 `16e1251d…` vs `a100b089…`), and swapping one in would have embedded new chunks with a different conversion than the documents already indexed, skewing similarity across the whole store. Compare size+md5 and use the file the index was actually built with, or re-embed.
4. **One working directory per run, and run with cwd = that directory.** Pipeline state lives in the
   working dir; if the tool also stores bare relative source paths, launching from anywhere else makes
   every document fail as "source file not found". Wipe the workspace between runs — stale doc
   statuses replay against files that moved.
5. **Poll for TRUE completion, then collect.** Done means every document is processed-or-failed AND
   nothing is parsing/analyzing/processing. A pipeline that reports a per-track status can look
   finished while the merge stage is still writing — and parse the status endpoint's actual SHAPE: LightRAG's `/documents/status_counts` NESTS its payload (`{"status_counts": {...}}`), so a reader that takes the top level reports 0/0 forever and looks like an empty run.; killing at that point yields a phantom empty
   result that looks like a model failure but is your own truncation.
6. **Verify where the artifacts actually land** before judging quality. Frameworks often keep a
   per-document anchor row in one file and the real output (graph/nodes/edges) in another — reading
   the anchor file reports "0 entities" for a perfectly good run. Check the real store.
7. **Budget several LLM calls per chunk**, not one: extraction typically runs extract + gleaning +
   per-entity/relation summarisation, serialised by the pipeline. A 20-chunk corpus is ~60-80 calls;
   estimate wall-clock from that, not from chunk count.
8. **An interrupted run does NOT resume itself.** After a kill/crash the per-document records sit in
   pending/parsing/analyzing/processing and the pipeline comes up IDLE (busy=false, LLM workers
   uninitialised) — it will sit there for hours with hundreds of unfinished documents while the
   service looks healthy. Restarting the servers is not enough: drive the framework's own recovery
   call (LightRAG: `POST /documents/reprocess_failed`, which picks up pending + interrupted records
   and grants each FAILED document exactly one retry per request). Do NOT reach for a cancel
   endpoint — LightRAG's `/documents/cancel_pipeline` marks every PROCESSING document FAILED. Confirm
   the kick worked by watching the pipeline go busy with a job named after the file count.
   Corollary: killing the inference server mid-run marks the in-flight documents FAILED with
   `APIConnectionError` — recoverable by the same call, so prefer killing the server over letting a
   misconfigured host cook the hardware.
9. **A run staged against a COPY leaves the source instance reporting its old totals — that is
   correct, not loss.** When the batch works on a snapshot (the standard "never re-index in place"
   staging), the source/production instance keeps reporting only its last promoted baseline for the
   entire run (e.g. "1087 processed, 0 pending/parsing/analyzing") while the copy accumulates
   baseline+new documents. Comparing the two status endpoints side by side and expecting them to agree
   is a false alarm, and a user watching the live instance will ask why it looks empty. Reconciling
   them is a separate, deliberate promotion step (backup -> stop the service -> copy the storage files
   -> drop the stale LLM response cache -> start -> verify) and it must NOT run mid-flight: in-flight
   documents cross over as partial chunk sets and the framework will not auto-resume them on the
   receiving side.
10. **Embedding health is proved by the VECTOR STORE growing, not by document counts.** Document
   counts stay busy and healthy-looking while embeddings fail, so they cannot confirm the index is
   being built. Two signals together are the check: the vector store file's size/mtime advancing as
   the run proceeds, and the pipeline log emitting its flush lines ("chunks flush: embedding N
   vectors") with no `APIConnectionError` against the embed port. A dead or unreachable embed
   endpoint shows as flush errors plus a frozen vector store — hours in, which is exactly why it is
   worth checking minutes in rather than at the end.
11. **Embedding also fails on INPUT SIZE, and that takes the pipeline with it — the merged text is
   what grows.** This is the sibling of the rule above: same store, same flush, different cause.
   - An embedding server clamps to the model's TRAINING context (2048 tokens/slot for
     nomic-embed-text-v1.5) and REJECTS anything longer; `--ctx-size` does not lift it and
     `--batch-size/--ubatch-size` only raise the physical-batch ceiling. The 500 reads
     `input (N tokens) is too large to process`.
   - The framework's own guard is a trap, not a safety net: LightRAG truncates embed inputs at
     `max_token_size` = 8192 by default — a provider default, not env-settable — which is four times
     the local window, so it never engages. Size the client for the server's window, not the other
     way round.
   - What overflows is MERGED text, not chunks: descriptions concatenate on every merge, so one hub
     node named after the corpus subject (or a primitive shared across corpora) grows without bound
     (measured: a `Vim` hub at ~6,138 tokens in a 5 MB corpus, the ONLY oversized input in 73,787
     descriptions). Size a long run for the worst input, never the average.
   - Symptom chain, and note that the last three name the STORE rather than the embedder:
     `send_error: input (N tokens) is too large to process` (embed server log) ->
     `openai.InternalServerError` -> `NanoVectorDBStorage[entities]: RetryError[...]` ->
     `IndexFlushError` -> `Pipeline halted on internal storage error`, every in-flight document
     flipped to FAILED with the servers still resident and `gpu_busy_percent` at 0/2%.
   - **A plain recovery retry reproduces it**, because re-processing re-merges into the same oversized
     text. Fix the input size FIRST, then `reprocess_failed`. Validated fix: a truncating proxy in
     front of the embed endpoint (`~/benchmarks/embed-truncate-proxy.py` + `test-embed-proxy.sh`,
     which proves it on a spare port without rewiring the live path); durable alternative for
     multi-corpus work is merge-summarisation (`FORCE_LLM_SUMMARY_ON_MERGE`). Sizing detail:
     the `local-llm-inference-tuning` skill's `references/embedding-server-sizing.md`.
   - After ANY halt, compare the vector store's mtime against the graph file's: if the store is
     older, everything extracted since the last successful flush has no vectors yet and queries
     silently miss it until a flush succeeds.

## Plan the corpus before running it

- Cost is per chunk, and chunks scale with text: on the dual-card rig ~1.9 chunks/min ->
  **1 MB of markdown ≈ 29 chunks ≈ 1.7 h**. Price a corpus before generating it — an
  "`--all`" scrape of installed-tool docs lands at 30-80 MB, i.e. days, not hours.
- **One working directory is one retrieval domain, permanently.** LightRAG 1.5.7 exposes no
  query-time document filter (nothing on `QueryParam` scopes by file/doc/ids), so corpora that share
  a workspace are inseparable at query time — every question searches all of them and `top_k` gets
  diluted by whichever is largest. Prefer per-domain workspaces (each its own working dir + port):
  fan-in stays small, each promotes independently, and a bad run costs one corpus instead of all.
- Merging is by NAME, so each new corpus adds a hub entity for its subject plus primitives
  (`Object`, `String`, `int`) that merge across ALL corpora and therefore grow fastest — measured
  4.5% of entities crossing corpora in a two-corpus graph, all of the worst offenders being those
  primitives. That is also what eventually trips the input-size rule above.
- Curate instead of ingesting everything: the graph earns its hours on synthesis across documents,
  while exact flag/option lookup is faster and free via `man`, `--help` and ripgrep. When a caller
  asks "should we index all of X?", answer with the cost model and the topology choice, not with a
  launch.

## Orchestrating the run so it survives

- Launch long jobs detached: `nohup setsid bash runner.sh ... &`. A wrapper that dies (or is killed)
  takes a trap with it, so the `restore the service` step must be verified afterwards, not assumed —
  check the service state yourself at the end of every run.
- A batch script can outlive the kill of its parent/wrapper and keep spawning work. After killing a
  run, re-scan for process survivors before starting another (two concurrent runs silently fight for
  the same GPU and both produce garbage).
- **Never put a search pattern inline in the command that kills or scans.** `pgrep -f <pattern>` /
  `pkill -f <pattern>` invoked through a shell wrapper (or an agent tool that wraps commands) matches
  the wrapper's own command line and kills or waits on itself. Put the pattern in a script FILE and
  run `python3 ~/benchmarks/scan2.py`, or kill by explicit PIDs from a previous listing.
- **Gate readiness on the health BODY, never on the command's exit code.** `curl` exits 0 for an
  HTTP error too, so `curl -s --max-time 2 .../health && break` passes on the first probe against a
  server answering `503 {"error":{"message":"Loading model"}}` — the rig reads as up, and the next
  request (or the resize test you just ran) hits a model that is still loading and reports a
  misleading failure. Loop on `curl -s .../health | grep -q '"ok"'` with a generous probe timeout,
  and re-check after any restart or reconfiguration before trusting a result.
- One candidate/config per invocation. Batch loops that iterate many candidates lose all results when
  they die mid-way; single-shot runners give incremental, resumable data.

## Stopping a run safely (and telling a stall from slowness)

- **Distinguish a stall from slowness with a FIXED-WINDOW count, never a monitor's ETA.** A monitor
  that divides by a counter which can reset prints confident garbage — one here reported a 41-hour
  ETA from a chunk counter that had read a HIGHER value earlier in the same run. Two checks settle
  it: count completed-chunk lines in the server log, wait ~90 s, count again (zero completions while
  a card sits at ~98% busy = one pathological request, not slow progress); and compare the mtimes of
  the PERSISTED stores against now (graphml + `kv_store_*.json` last written an hour ago (HOUR scale only — see the per-document granularity rule below) while the
  pipeline still reports documents in parsing/analyzing = wedged). Counters and ETA lines cannot show
  a wedge; file mtimes can.
- **Snapshot before stopping.** Status counts, `pipeline_status`, the monitor's tail and the process
  list into a dated file — after the stop that snapshot is the only record of how far the run got,
  and it is what decides whether a resume is worth the GPU hours.
- **Stop with TERM, verify by PROCESS EXIT, and never escalate to KILL on a file-backed store.**
  These pipelines persist to JSON/GraphML (`kv_store_doc_status.json`,
  `graph_chunk_entity_relation.graphml`); a kill mid-write corrupts them. A Postgres on the box is
  NOT evidence of a DB-backed store — a Docker pgvector instance here belonged to an unrelated
  service. The listening port closes while the app is still draining in-flight requests, so a script
  that polls the port reports success too early: check the PID.
- **Kill in dependency order: monitors and runners first, then the server**, or a supervisor
  re-queues work behind you. Runners/monitors also ACCUMULATE across resumes — two of each were alive
  at once here, both driving the same pipeline — so a resume script should refuse to start when its
  own runner/monitor is already alive (pattern in a file, per the self-match rule above).
- **Scope the kill by the instance's own argument, not by process name.** One host runs production
  and reindex instances of the same framework; match on the working-dir argument (or on explicit PIDs
  from a prior listing) so the stop is structurally incapable of touching production.
- **A streaming proxy that ignores client disconnects keeps the GPU busy for a dead caller.** If the
  proxy does not abort its upstream request when the caller goes away, the socket pair sits in
  CLOSE-WAIT/FIN-WAIT-2 while the upstream connection stays ESTAB and the model keeps generating at
  full rate (observed: `n_gen` still climbing 1913 -> 2734 in 15 s at 56 t/s, minutes after its client
  died). Check `ss -tnp` for a half-closed downstream beside an established upstream whenever
  throughput never approaches what the hardware has already measured.
- **A store-mtime freeze is not a stall at the 10-minute scale — these pipelines persist PER DOCUMENT.** Measured while chunks were actively being extracted: `graphml` and `kv_store_doc_status.json` untouched for 11+ minutes, `kv_store_entity_chunks.json` for a full day. So the mtime check catches a wedge only at the HOUR scale, and a monitor that treats a 10-minute freeze as death cries wolf during normal work on a large document. For minute-scale liveness, count finished-chunk lines in the server log CUMULATIVELY (a count that can only go up, unlike the framework's per-document `X of Y`). `~/benchmarks/reindex-watch.py [stall_min]` polls the status endpoint, the store mtimes and the two lane logs together, reports chunks/min, and alarms only when nothing at all has moved.

## Judging the output

- Speed: read the server's own timing line (tokens/s) — a collapse to a few t/s mid-run means spill or
  contention, not a slow model.
- **Report progress in chunks/min, never documents/hour.** Documents finish in size-dependent bursts,
  so a doc-rate ETA computed early in a run swings by hours against the truth (one batch that
  front-loaded a large file read as 16 h for a job that finished in 9) — and when the user is also
  watching a monitor that prints a doc-rate line, they get two conflicting numbers and trust neither.
  Chunks are roughly uniform work: count completed chunks in the server log and divide by elapsed
  minutes, against a corpus estimate (chunk count ~ corpus size / 1,200 tokens). Converted to a
  finish time, and say which unit you are quoting.
- Health: `finish_reason=stop` (not `length`) and a non-empty content field per call; a clean typed
  graph (nodes + edges with descriptions) from a sample document.
- Failure triage order: read the per-document error message FIRST (pipelines record it), then the
  server log, then the framework log. Each layer reported a different, actionable cause in practice.
- **Comparing two extraction runs needs a working LLM on BOTH sides.** Graph-traversal query modes
  (LightRAG `mix`/`local`/`global`) call the LLM to extract query keywords, so an instance whose LLM
  you stopped — e.g. to free VRAM for the other instance — answers every query with the canned
  "No relevant context found for the query." (~40 chars) and logs `keyword LLM func: ...
  APIConnectionError`. That looks exactly like an empty or broken graph and is a dead LLM tier. For a
  fair A/B: point both instances at the SAME model, warm both first (first query after a model load
  takes minutes), query with `"only_need_context": true`, and compare context size + entity/relation
  counts + referenced files. Sanity-check storage sizes too — equal chunk counts with a larger graph
  store on the candidate confirms the re-run did what it claims.

## Serving queries from a batch rig (the per-slot context trap)

A rig built for extraction can also answer RAG queries while the batch runs — but only if the prompt
fits a SLOT, and that is the failure nobody checks first.

- `--ctx-size N --parallel P` gives each slot **N/P**, not N. Verify from the running server
  (`/props` -> `default_generation_settings.n_ctx`) instead of from the launcher script: a rig at
  `--ctx-size 16384 --parallel 2` has 8192-token slots, sized for ~6.4K extraction prompts. An
  interactive/framework query prompt built for a 30K window then dies with
  `400 exceed_context_size_error ... n_prompt_tokens 27141, n_ctx 8192` — retrieval had already
  succeeded (64 entities / 499 relations selected), so the symptom reads as broken retrieval when it
  is a too-small slot.
- Fix at the framework's context budget, not by re-sizing the rig mid-run: cap the total
  (LightRAG `MAX_TOTAL_TOKENS`, default 30000) to the slot minus the answer, and **cap the
  entity/relation parts too** (`MAX_ENTITY_TOKENS` / `MAX_RELATION_TOKENS`, defaults 6000/8000).
  Capping only the total lets graph text eat the entire budget: the log shows
  `Final context: 14 entities, 76 relations, 0 chunks` and the response comes back with **empty
  `references`** — an uncited answer that still looks healthy and grounded.
- Two config traps around that edit: the framework's `.env` is read at startup only (restart after
  editing), and duplicate keys are silently first-wins, so a re-appended key looks set and is ignored.
- A service unit that declares `Wants=<proxy>.service` drags the parked proxy back up whenever you
  start it — start the service for queries, then stop the proxy again; the weak dependency does not
  stop the service with it. Confirm with `pgrep -x llama-server` that nothing got loaded.
- Quality tradeoff to state out loud rather than let the user discover: a slot-sized context answers
  from 2-7 chunks where the full window would feed 20. Correct and cited, but shallower.

## Reference

- `references/structured-extraction-recipe.md` — concrete llama.cpp flags, LightRAG run/env layout,
  harness script location, and model-choice notes for this machine's stack.
- `scripts/vim-help-to-md.py <srcdir> <outdir>` — convert Vim/Neovim `runtime/doc/*.txt` into
  house-style markdown for ingestion (section rules -> `##`, `>`/`<` example blocks -> fenced code,
  tags kept inline). Sanitize the file BASE name only: sanitizing a joined output path silently
  writes every file under a name derived from the whole path, into the CWD.
- `scripts/roundrobin-llm-proxy.py :8095 <backend> <backend>` — round-robin requests across two
  llama-server instances so ONE MODEL PER CARD works simultaneously, instead of one model layer-split
  across both cards (where every token needs both, so they take turns). Confirmed working: requests
  alternate across backends and both cards decode concurrently (measured per-card medians
  112.8 t/s and 37.8 t/s from the two servers' own timing lines). The END-TO-END speedup vs one card
  is still unmeasured — quote per-card numbers, not a speedup, until someone A/Bs it. It does NOT propagate client
  disconnects — see "Stopping a run safely", a dead caller can hold a card busy indefinitely.
  Put the EMBED server on the card with free VRAM, not the display card: the display card cannot
  afford the extra allocation when an extractor already fills it.
