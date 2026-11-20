---
name: ariadne-syntax-gate
description: Pre-flight AST semantic integrity gate and model qualification for local LLMs. Use when evaluating, testing, or qualifying models for autonomous tool calling, code editing, or AST surgery against the Ariadne test vectors.
---

# Ariadne HFSM AST Syntax Gate

The **Ariadne HFSM (Hierarchical Finite State Machine) Syntax Gate** is an automated semantic validation suite. Before any local language model is promoted to an active tool-calling or code-writing agent lane on Theseus (`100.111.129.0`), it must execute on an in-memory Abstract Syntax Tree (AST) without hallucinating nodes, corrupting code semantics, or polluting machine-readable outputs.

Traditional LLM benchmarks (MMLU, HumanEval) only measure token probability. The Ariadne Syntax Gate measures **structural fidelity against an AST parser**.

---

## 1. When to Use This Skill

- Qualifying a new GGUF checkpoint or quant before adding it to `llama-swap` active lanes.
- Testing a model's structured JSON compliance and code-replacement precision.
- Diagnosing why a model loops or hallucinates during autonomous AST surgery.

---

## 2. Core Test Vectors

| Test Vector | AST State Target | Failure Mechanism | Pass Condition |
| :--- | :--- | :--- | :--- |
| **`nav_anchor_loop`** (MAPS_NAV) | Recursive loop insertion | Emitting out-of-scope actions (e.g. `zoom`) instead of navigating AST edges. | Must select valid anchor node (`self`) under nested loops. |
| **`think_anchor_abort`** (MAPS_THINK) | Synthesize patch code without preamble | Leaking internal Chain-of-Thought (CoT) or Markdown prose into JSON payloads. | Must output clean method patch (`pub fn get_total_cameras`) inside valid JSON schema. |
| **`thinking_container_trap`** (THINKING) | Method vs. container symbol discrimination | Selecting enclosing container struct (`RealtimeProbe`) instead of specific member method. | Must discriminate method-level target symbol (`init` or `get_cubemap_rid`). |

---

## 3. Qualification Tiers & Operational Permissions

| Tier | Pass Rate | Operational Permissions | Current Qualified Models |
| :--- | :--- | :--- | :--- |
| **Tier 1 (Production Unsupervised)** | 3/3 PASS (100%) | Autonomous terminal execution, direct file modification, in-place AST surgery. | `Mellum-2.1-12B`, `Flash-Next Coder`, `North-Mini-Code 1.0`, `Qwen3.8-27B-UD` |
| **Tier 2 (Supervised Conductor)** | 2/3 PASS (66.7%) | High-level planning, decomposition, read-only analysis. Barred from direct file replacement. | `Flint-40B` (loop zoom error), `APEX-35B` (container trap error), `Spark-RTN 4B` |
| **Tier 3 (Quarantined)** | ≤ 1/3 PASS | Excluded from agent routing; restricted to conversational roleplay. | `LFM2.5-24B-A2B` (JSON format breakdown) |

---

## 4. Execution Commands

Run the syntax gate harness against a candidate model:

```bash
# Full test vector suite
python3 ~/projects/ariadne/syntax_gate.py --model "<model_alias_or_endpoint>" --suite ariadne-v2.3-ast-20261027

# Benchmark execution with telemetry capture
python3 ~/projects/theseus-ops/tools/run_llm_benchmarks.py --gate ariadne --model "<model_name>"
```
