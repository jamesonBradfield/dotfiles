---
name: hermes-tool-hygiene
description: Use when tool output is swallowed, large, or prompts bloat.
---

# Hermes Tools, Aliases & Prompt Hygiene

To operate fast, deterministic agent loops on local hardware (V320, RX 7700 XT, MI25), prompt bloat and excessive tool definitions must be aggressively controlled. Unused tool schemas eat context window space and inflate TTFT (time-to-first-token).

---

## 1. When to Use This Skill

- Setting up or tuning local model profiles in `~/.config/hermes/profiles/`.
- Reducing prompt prefill latency and KV cache footprint on local GPUs.
- Choosing temperature, top_p, and sampling flags for tool-calling agents.

---

## 2. Prompt Hygiene & Tool Deferral Standard

- **Trimmed System Prompt:** `/home/jamesontb/spark-probe/sysprompt_trim.txt` (1.95k tokens). Strips unnecessary persona narrative and focuses strictly on tool calling format and environment boundaries.
- **Core Tools (13 tools, 6.6k tokens):** `/home/jamesontb/spark-probe/tools_core_defer.json`. Core filesystem, command execution, and search tools kept active in prefill.
- **Deferred Tools:** High-token or specialized tools (web search, audio transcription, image generation) are registered as deferred and injected into context only when user intent requires them.

---

## 3. Model Alias Mapping

| Alias | Model Target | Primary Role | Hardware Pinning |
| :--- | :--- | :--- | :--- |
| `agent`, `fast` | `mellum-2.1-12b` | Rapid AST Code Repair & SWA | Vulkan1 (MI25 16GB) |
| `apex` | `qwen38-35b` | Orchestrator & Task Conductor | Dual-GPU pinned VRAM (Vulkan0+1) |
| `coder` | `swift` / `dirk-qwen38-27b` | Concurrent Coder | Dedicated on RX 7700 XT (Vulkan0) |
| `flint` | `flint-40b` | High-Throughput MoE Coder | Dual-GPU pinned VRAM (Vulkan0+1) |
| `draft` | `north-mini-code` | High-Accuracy Tool Lane | Vulkan1 (MI25 16GB) |

---

## 4. Sampling Defaults for Local Agents

Deterministic tool execution requires low temperature and constrained sampling:

- **Mellum (12B):** `temperature: 0.2`, `top_p: 0.95`, `top_k: 20` (tool calling contracts degrade above `temperature: 0.2`).
- **APEX (35B):** `temperature: 0.2`, `top_p: 0.95`, `top_k: 40`.
- **Reasoning Flag:** Enforce `--reasoning off` for high-speed agent tool loops; reserve thinking tokens strictly for deep offline reasoning lanes.

---

## 5. Reading compressed tool output and skill bodies

Large tool results and long skill bodies come back replaced by a marker: `<<ccr:<id>,<type>,<size>>`.
The content is not lost, it is one hop away, but **printing the hop to the terminal usually returns
the marker again** — that costs two calls to discover each time.

- Before you run: any command whose output you will read (several statements, a loop, `ps`,
  `systemctl status`, a Python heredoc) goes straight to a file — `{ cmd; } > /tmp/x.txt 2>&1`
  then `read_file`. Compound commands return the marker, an empty string, or nothing, and each
  blind retry costs a turn.
- Reliable route, one intended call:
  `/home/jamesontb/projects/theseus-ops/tools/ccr-get <id> > /tmp/x.txt 2>&1` then `read_file /tmp/x.txt`.
  Redirect first, read second; never let `ccr-get` print straight to the console.
- A skill whose *description* is itself a marker still loads, and `skill_view` reports
  `description: <<ccr:...>>`. The skill is usable; the index entry is degraded until the skill file
  is re-saved.
- Marker TTL is 1800 s. An older marker is unrecoverable — re-run the command that produced it.
- Output over ~20 lines should be written to a file from the start
  (`python3 script.py > /tmp/out.txt`, then read it back). Terminal output can be cleared
  mid-session, and a number you cannot re-read is a number you cannot quote in a report.
