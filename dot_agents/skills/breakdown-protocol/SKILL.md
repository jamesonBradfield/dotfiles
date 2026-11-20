---
name: breakdown-protocol
description: Explain complex concepts using a strict 4-step mechanical breakdown (Contract, Trace, Failure, Mapping). Use when asked to explain, teach, learn, or break down a new concept, system, architecture, or mechanism.
---

# Breakdown Protocol

When asked to explain, teach, or break down a concept or system, bypass standard conversational prose and high-level summaries. Default immediately to this strict 4-step mechanical breakdown:

## 1. The Interface Contract
Define the hard boundary:
- **Inputs**: What data, state, or signals enter the system (types, shapes, origins).
- **Outputs**: What is emitted or modified (return values, state mutations, side effects).
- **Invariants & Constraints**: Non-negotiable boundaries, operational limits, invariants, and assumptions.

## 2. The Mechanical Trace
Walk the execution pipeline step-by-step:
- Trace the data transformation through each stage of the pipeline.
- Explicitly show the state of the system or data structure **before** and **after** each transformation.
- Highlight memory handoffs, buffer transfers, or state transitions rather than abstract functional descriptions.

## 3. The Failure Point
Teach the system through its breaking points:
- Where does the mechanism bottleneck, starve, leak memory, or desynchronize?
- What happens under abnormal inputs or resource exhaustion?
- How is the failure observed (error codes, logs, kernel traces) and how is it isolated or debugged?

## 4. The Direct Mapping
Ground the new concept in low-level concrete domains already mastered:
- Map the mechanics directly to tangible parallels (e.g., C# / OS architecture, ROCm / Vulkan memory routing and barrier synchronization, Linux kernel / bootloader execution, Godot node / scene graph lifecycles, or physical engine mechanics).
- Use exact mechanical analogies, not vague metaphors.
