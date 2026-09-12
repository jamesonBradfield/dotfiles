# Structured-extraction recipe (llama.cpp + LightRAG on this box)

Concrete flags and layout behind the rules in SKILL.md. LightRAG-specific details; the general rules
are in the skill body.

## Servers

Extractor (one card — see the card-choice rule below; llama-swap must be STOPPED for the run):
```
llama-server --port 8098 --model <EXTRACTOR.gguf> --flash-attn on --n-gpu-layers 99 \
  --ctx-size 32768 --parallel 2 --no-webui -dev Vulkan1 -ctk q8_0 -ctv q8_0 --jinja \
  --n-predict 4096 --chat-template-kwargs '{"enable_thinking":false}'
```
Embedder (a DIFFERENT card from the extractor; mandatory when llama-swap is down):
```
llama-server --port 8096 --model ~/models/nomic-embed-text-v1.5-q8_0.gguf --embeddings \
  --pooling mean --n-gpu-layers 99 --batch-size 4096 --ubatch-size 4096 -dev Vulkan0
```
(`--batch-size/--ubatch-size 4096` is required — the default ubatch 512 rejects LightRAG's longer chunks.)

**Card choice is free VRAM, not "the other card".** On this box the 7700XT is the display card: with an
extractor loaded it sits at ~11.4/12.3 GiB, and any further allocation risks killing the desktop
(framebuffer pin, hyprland dies). Put the embed server where `mem_info_vram_used` shows headroom —
usually the MI25 (`-dev Vulkan1`), which has ~5 GiB spare under an 11 GB extractor. Re-read both
cards' usage right after each load instead of trusting the role assignment.

**Two models, one per card, is a valid variant** — run a different extractor on each card and put a
round-robin proxy in front (`scripts/roundrobin-llm-proxy.py`), so both cards extract at once instead
of layer-splitting one model (where every token needs both cards and they take turns).

**Verify which device a `-dev VulkanN` really selected, by PCI id.**
`readlink -f /sys/class/drm/renderD*/device` + `cat <node>/device/device` gives the map:
`renderD128` = 0x6860 = MI25, `renderD129` = 0x747e = 7700XT; `-dev Vulkan0` = 7700XT,
`-dev Vulkan1` = MI25. Open-fd inspection only half-works: a `-dev Vulkan1` process opens BOTH render
nodes (it enumerates both) while `-dev Vulkan0` opens one — so confirm with per-card VRAM after load.
Reference rates with both running: 112.8 t/s median on the 7700XT (2507 IQ2_XXS) and 37.8 t/s on the
MI25 (HauhauCS IQ2_M), read from each server's own `tg_3s` line; one low sample is noise — take a
median over ~30 samples before concluding a card is being starved.

## LightRAG run layout

```
WORK=/home/jamesontb/lr-legs/<label>
rm -rf $WORK && mkdir -p $WORK/inputs            # one dir per run; storage lands in $WORK root
cp <docs>.md $WORK/inputs/                       # scan is NOT recursive — files must sit in the root
# .env = copy of ~/lightrag-server/.env with: PORT, LLM_MODEL,
#   LLM_BINDING_HOST=http://127.0.0.1:8098/v1, EMBEDDING_BINDING_HOST=http://127.0.0.1:8096/v1,
#   LLM_TIMEOUT=1800
(cd $WORK && setsid lightrag-server --working-dir $WORK --input-dir $WORK/inputs --port 9625 &)  # cwd = $WORK!
curl -X POST http://127.0.0.1:9625/documents/scan
# completion: processed + failed >= all  AND  parsing/analyzing/processing == 0  AND pending == 0
```
Reference harness: `~/benchmarks/lr-leg.sh <label> <llm_id> <model_path> "<devargs>" <timeout_min> [extra_llm_args]`
— dedicated LLM + embed servers, clean workspace, cwd set, token cap, thinking off (pass as the extra
arg), polls to true completion, copies artifacts to `~/benchmarks/leg-storage-<label>/`, reaps its own
servers, restores llama-swap via a trap.

## Known environment gaps that fail every doc (all previously hit)

- `No module named 'ollama'` at LightRAG startup: its per-role LLM resolution imports
  `lightrag.llm.ollama` unconditionally, but ollama is only the `[offline-llm]` extra. Fix:
  `uv pip install --python <lightrag venv>/bin/python ollama`. Not a workaround-only issue — the
  production service dies on its next restart until this is installed.
- `legacy source file not found: <file>.md` → launched without `cwd = working dir`.
- `NanoVectorDBStorage[entities]: ... APIConnectionError` → embeddings pointed at the stopped proxy.
- instant `failed` with no chunks → stale doc statuses from a previous run in the same workspace.

## Reading results

- Entities/relations: `graph_chunk_entity_relation.graphml` — count `<node>`/`<edge>`
  (ns `http://graphml.graphdrawing.org/xmlns`). `kv_store_full_entities.json` holds per-doc anchors
  only, so "0 entities" there can still mean a real graph.
- Quality bar: typed nodes (`concept`/`method`/`data`) with one-line descriptions and edges carrying
  semantics ("UndoRedo inherits from Object, its base class").
- Scoreboard kept in `~/benchmarks/results.csv` (+ `plot.py` → `chart.svg`); ad-hoc runs via
  `llmbench bench <model> [--devices v0 v1 both] [--mtp]` (kills resident llama-servers first,
  logs to the CSV).

## Model choice for extraction here

- Coder MoEs work fine for API/doc corpora once thinking is off — a coder model's terse template was
  never the problem; reasoning burn was.
- Prefer the fast MoE (35B-A3B class, ~60-76 t/s on the MI25 solo) over knowledge-heavy instruct
  models: extraction rewards instruction/format compliance more than trivia, and the knowledge models
  are ~8x slower on this box.
- Thinking-suppression flag per family: Qwen-style `'{"enable_thinking":false}'`, gpt-oss/harmony
  `'{"reasoning_effort":"low"}'` — the latter ignores enable_thinking.
- Measured reference run (35B-A3B coder MoE, IQ3_XXS, MI25 solo, thinking off): 2/2 docs processed,
  157 nodes / 100 edges, 6 min total (~3 min/doc, ~78 nodes/doc). The 9B extractor's corpus average is
  ~17 nodes/doc, so expect ~4-5x denser graphs — plan a 300-doc reindex at ~15 h on one card, ~8 h
  with `--parallel 2`.
- Skip abliterated variants (no refusal to dodge; some instruction-following tax) and non-standard
  quant families (NVFP4 / W4A16 / ROCmFPX fork types) — they cost decode speed on RDNA3 or need a
  fork build.
