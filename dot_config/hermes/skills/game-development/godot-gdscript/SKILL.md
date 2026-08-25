---
name: godot-gdscript
description: Use when editing or debugging Godot 4 GDScript directly.
---

# Godot GDScript (direct file editing)

For working on `.gd` scripts by editing files directly and running the `godot`
binary from a shell — i.e. when the Godot MCP toolkit is NOT connected. If the
MCP toolkit IS connected, use the `godot-mcp-toolkit` skill instead (its
`script_write` / `script_edit` / `script_check` replace raw file edits).

User's active project: `C:/Users/mcraf/Projects/Godot/godot-wild-96`; binary at
`~/bin/godot` (Godot 4.7).

## Verify scripts parse (there is no test suite)

GDScript projects here have no unit tests or linter. The closest thing to a
build check is a headless import, which parses every script:

```bash
cd <project> && godot --headless --quit 2>&1 | grep -iE "player\.gd|my_script\.gd"
```

- Grep for YOUR changed files specifically. Unrelated pre-existing errors (e.g.
  a broken addon `.tscn` under `addons/`) always appear and are not your concern.
- Do NOT use `godot --script <file>` for a quick check — it runs the script as
  the main loop, grabs stdout, and can hang the terminal. The user flagged this.
  Use the `--headless --quit` import + grep pattern instead.

## GDScript pitfalls

- **Indentation is TABS**, not spaces. Confirm with `grep -cP '\t' <file>`.
  `patch` / `write_file` edits must reproduce tab indentation exactly, or the
  file fails to parse (GDScript is whitespace-sensitive).
- **`:=` type inference fails on untyped (Variant) operands.** If the operands of
  an expression are plain `var` (Variant), `:=` cannot infer the result type and
  throws:
  `Parse Error: Cannot infer the type of "x" variable because the value doesn't have a set type.`
  Example that breaks: `var ok := a >= (b - c)` where `a`, `b`, `c` are untyped
  `var`. Fix: annotate explicitly — `var ok: bool = a >= (b - c)`.
- **Enum → name string for logging:** `MyEnum.find_key(value)` returns the key
  name (e.g. `State.find_key(current_state)` → `"MOVE"`).

## Event-driven logging

Add `print("[ClassName] message")` only in discrete events (state transitions,
dash start/end, carve results), not inside `_process` / `_physics_process`
(which spam every frame). A `[ClassName]` prefix makes each line attributable.

## Polygon / area math

- The shoelace formula `area = Σ(x_i·y_{i+1} − y_i·x_{i+1}) / 2` is **signed**:
  clockwise polygons yield a negative area. When computing a "carved"/"removed"
  area as `old_area - new_area`, or testing `area > 0`, the sign can invert the
  result — apply `absf()` unless winding is guaranteed counter-clockwise.
- See `references/destructible-polygon-debugging.md` for the in-progress
  terrain-destruction negative-area debugging session (DestructiblePolygon2D).

## Debug instrumentation pattern

When a logic bug's cause is ambiguous, add temporary `print("[DEBUG-<tag>] ...")`
lines at the boundaries that distinguish hypotheses, then have the user run once
and paste the tagged lines. Use a unique tag so cleanup is a single grep. (This
is the `diagnosing-bugs` skill's Phase 4 applied to Godot.)
