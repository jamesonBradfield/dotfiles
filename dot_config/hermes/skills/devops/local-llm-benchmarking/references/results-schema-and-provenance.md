# Bench rows: schema, provenance, residency

Why this exists: a results CSV that is missing the columns below produces confident wrong conclusions
later. The three that were absent from a long-running campaign's DB and each cost a wrong call:
`device`+`format` (the same file ran 34.02 t/s on one card and 97.59 on the other), the measured depth
(prefill moves ~4x between 512 and 6144 prompt tokens), and residency (a lane ran at 73% of its benched
rate while carrying 1.56 GiB in GTT, with nothing logged anywhere).

## One schema, enforced on write

Write with a fixed field list, never with the row's own keys:

```python
SCHEMA = ["ts","tag","hypothesis","model","format","arch","device","mtp","spec","test",
          "tps_mean","tps_min","tps_max","reps","pp_tps","acceptance",
          "prompt_n","gen_n","depth_n","ctx","kv_k","kv_v",
          "params_b","weights_gib","kv_gib_pred","kv_src","footprint_gib","size_gb",
          "free_vram_gib","free_gtt_gib","host_avail_gb","host_swap_gb","host_swap_max_gb",
          "vram_max_gib","gtt_max_gib","contaminated","storage","engine","flags","err"]
csv.DictWriter(f, fieldnames=SCHEMA, restval="", extrasaction="ignore")
```

**Store the INPUTS, not just a verdict.** `weights_gib` + `kv_gib_pred` (+ `kv_src`) are the demand,
`free_vram_gib` / `free_gtt_gib` / `host_avail_gb` / `host_swap_gb` are the supply measured at run start,
`footprint_gib` is what it actually cost. With those columns any later reader can re-derive the verdict
itself, including for rows written before the rule existed - a stored `contaminated=true` is a claim,
`weights 11.0 + kv 0.1 + margin <= 3.4 free` is a proof. Rows that lack the columns are `unknown`, never
`clean`, and are not eligible as evidence.

Gate on the arithmetic before running, against LIVE free memory on the card(s) that cell will use:
`weights_gib + kv_pred(ctx, kv dtypes) + margin <= free_now`. Refusals are recorded as rows too
(`err="refused: need X > free Y"`) rather than being silently skipped - a skipped cell looks like an
untested idea forever.

- Per-row `fieldnames` append extra columns the header never declared; later reads map values under the
  wrong names and print plausible garbage. Guard on write: if the file's first line does not equal the
  schema header, `os.rename()` it to `<db>.pre-schema-<ts>` and start a fresh file.
- Keep the old file. Rows measured under an older schema are not convertible, but they are still evidence.

## Residency must be sampled DURING the run

Post-run VRAM reads prove nothing: the bench frees the model before it exits. Sample in a background
thread and keep the maxima — the peak is what reveals a spill.

```python
CARD = {"card1": "MI25", "card2": "7700XT"}   # drm numbering, NOT hwmon numbering
def residency(card):
    d = f"/sys/class/drm/{card}/device"
    return (int(open(d+"/mem_info_vram_used").read()), int(open(d+"/mem_info_gtt_used").read()))
```

- Record BOTH `mem_info_vram_used` and `mem_info_gtt_used` (GiB). GTT is shared host memory: a non-trivial
  GTT figure means part of the working set is crossing PCIe, i.e. the card is running below spec.
- A GTT allocation is chosen at load time and does NOT migrate back into VRAM when other GPU processes
  exit. Freeing VRAM (closing a browser) does not un-spill the running server — it must be restarted.
- Card numbering is a trap: `/sys/class/drm/card1` is the MI25 (15.98 GiB) and `card2` is the 7700XT
  (11.98 GiB); hwmon numbering is the opposite order. Identify by `mem_info_vram_total`, not by habit.

## Guards a bench tool must carry

- **Refuse to run while a GPU-owning pipeline is busy** (e.g. query the RAG server's
  `/documents/pipeline_status` for `busy`), unless an explicit `--force`. Benching next to a resident
  extractor spills silently and yields garbage with no error.
- **`--dry-run`** that prints the exact row it WOULD write and touches nothing. This is the only way to
  verify a harness change on a box whose GPUs are busy — and it doubles as the schema review.
- **Do not bind ports the rig owns.** 8095-8099 are the extraction rig (8096 is the embedder, 8097 a
  truncating proxy); pick a port outside that range for a bench server.
- Auto-select the right binary per file: fork-only weight formats (ROCMFPX / ROCMFP4) need the fork build,
  stock errors out. Record which one ran in the `engine` column.

## Recording a spec-decode row

- `mtp` / `spec` columns hold the spec type and depth; `acceptance` holds accepted/generated as the server
  reported it. A spec row without acceptance is uninterpretable.
- Probe with raw `/completion` and read the response's own `timings`, not a chat-templated prompt: a
  chat template can make a model emit end-of-turn immediately (0 generated tokens, meaningless rate, and
  `#gen drafts = 0` even when the head works).
