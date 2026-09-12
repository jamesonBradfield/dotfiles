# How to tell "progressing slowly" from "wedged" in a LightRAG batch

## The trap

During a long document, LightRAG writes `kv_store_doc_status.json` and merges into the graph only when
the document's LAST chunk finishes. So while a 9-chunk document is mid-flight:

- `doc_status` mtime and the graphml mtime stay **flat**
- `GET /graphs` node/edge counts stay **flat** (the in-memory graph equals the merged graph)
- `status_counts` stays **flat**
- the process sits in `S (sleeping)` / `wchan=do_epoll_wait` with near-zero CPU between requests
- and both GPUs still read 90%+ busy

All of that together looks exactly like a wedged pipeline with a stuck storage lock, and it is not.
A false "wedge" call wastes a diagnostic cycle and can lead to restarting / deleting documents
unnecessarily. (Sibling failure mode that IS a real wedge: `NanoVectorDBStorage[*] RetryError[
InternalServerError]` - that one halts the pipeline and shows up in the log as an error, not a warning.)

## Meters that actually move

1. `tail lightrag.log` for `Chunk X of N extracted <doc>-chunk-NNN` - compare X across samples minutes
   apart. Advancing X = alive. This is the single best meter.
2. The extractor server logs: count `eval time = ... / N tokens` lines. Requests/min is steady and
   measurable; multiply by the known requests-per-chunk (`MAX_GLEANING=1` => 2 requests per chunk,
   one initial + one gleaning pass).
3. Generated-token histogram from those same lines: `>=4096` and `>=8000` buckets quantify how much of
   the GPU budget is going into truncated responses (degeneration) versus real extraction.
4. `py-spy dump --pid <pid>` gives the true stack but needs `ptrace` (sudo); `cat /proc/<pid>/wchan` and
   `ps -L -o tid,stat,wchan,pcpu` are the non-root fallbacks.

## Degenerate extraction (the real throughput killer)

Symptom: a chunk whose prompt is ~1.5-2K tokens produces 4K-8K tokens of output, hits the
`--n-predict` cap, and the log fills with `LLM output format error; found 4/5 fields on RELATION ...`.
Cause: repetitive technical content (character-encoding tables, message/byte man pages) makes the
extractor produce near-duplicate relation spam (`cp932`~`utf-8`, `utf-8`~`cp932`) until the budget runs out.

- Measured on one corpus tail: 14% of requests ran to the 8192 cap and ~41% of all decode tokens went
  into truncated/malformed output. Aggregate rate fell from ~2.0 to ~1.3 chunks/min.
- Levers: lower the extractor `--n-predict` (caps the waste, risks truncating legitimately long
  extractions) and `MAX_GLEANING=0` (halves requests per chunk, lowers yield per chunk). Both are
  quality trade-offs on the user's corpus - surface them with the numbers, do not apply unilaterally.
