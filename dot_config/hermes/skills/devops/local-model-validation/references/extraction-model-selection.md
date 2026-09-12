# Picking the extraction engine (and why counts alone mislead)

For "which model should extract for the RAG index" questions. Measure on a FIXED pair of hard docs with thinking off and dedicated servers (the 7-bug recipe lives in the user-owned `local-rag-stack`); one candidate per leg, harness at ~/benchmarks/lr-leg.sh.

## Measured standings — 2 hard Godot docs (ParticleProcessMaterial.md + UndoRedo.md)

| model | nodes | edges | time | entity typing |
|---|---|---|---|---|
| 35B-A3B uncensored Q4_K_M (20GB, dual-GPU) | **202** | 213 | 7 min | **correct** (class/property/class on spot-checks) |
| 35B-A3B knowledge-tune Q4_K_XL (22.4GB, dual-GPU) | 192 | **229** | 8 min | sloppy (class->method, over-uses one type) |
| gpt-oss-20b Q4_K_M (MI25 solo) | 176 | 112 | 5 min | good, some UNKNOWN |
| 35B-A3B coder IQ3_XXS (MI25 solo) | 157 | 100 | 6 min | some mis-types |
| (reference) 9B over 1,087 docs, production index | 18,611 | 30,169 | ~19.5h | ~17 nodes/doc |

Instruct/knowledge MoEs beat both the smaller general model and the coder. ~3.5-4 min/doc means a 300-doc reindex is a ~17-20h overnight job.

## The chat-template confound — check it BEFORE comparing fine-tunes

House templates differ ~4x in size (17-29KB of jinja with tool-calling/vision macros vs a ~7.7KB plain Qwen template) and that preamble competes with a task prompt such as an extraction schema. Evidence: both models carrying the same 'Sharp'/froggeric template mislabelled the SAME entities the same way, while neither plain-template model did. A formatting/type drift caused this way is **prompt-shaped, not a capability deficit** — no fine-tune required.

- Fingerprint: `scripts/gguf-kv.py <file.gguf> tokenizer.chat_template out.jinja` (metadata only, no model load; run it with just the file to list all KVs).
- Isolate the weights: re-run the leg with `--jinja --chat-template-file out.jinja` and everything else unchanged.
- Check the thinking knob at the same time ('Sharp'/froggeric templates carry `reasoning_effort` as well as `enable_thinking`).

## Graph-quality metrics that survive (node counts do not)

- **Type discipline** — classes/properties/methods labelled correctly; wrong types degrade retrieval no matter how big the graph is.
- **Thin descriptions** — count entities with descriptions under ~40 chars (1 vs 9 across two candidates in one run); they are dead weight.
- **Junk entities** — diff the entity sets and inspect what is UNIQUE to a candidate: over-extraction surfaces bare values and identifiers lifted from code examples as entities, which pollute retrieval. More nodes with junk is a worse index.
- **Refusals** — grep descriptions for refusal text. If both candidates score zero, refusal behaviour is not the explanation for any difference; do not credit it (this is what kills the intuitive "uncensored extracts better" story: the edge came from the template, not from the missing safety layer).

Report densities against the production baseline (~17 nodes/doc) so the step-change is visible, and repeat the winner before finalizing — a 2-doc, single-rep comparison is a signal, not proof.
