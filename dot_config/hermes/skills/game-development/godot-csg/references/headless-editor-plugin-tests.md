# Headless smoke tests for Godot editor-plugin logic

Verified pattern from the csg-room-creator phase-1 build (Godot 4.7, GDScript,
no GUT). Editor-only plugins (gizmos, docks, tool modes) cannot run in game
mode, but the room/cluster core CAN: keep it free of `Editor*` symbols (only
the `_edit_group_` meta in `_enter_tree` is editor-guarded, and it is behind
`Engine.is_editor_hint()` anyway).

## Run command

```bash
godot --headless --path . -s tests/smoke_taskN.gd
```

Filter noise. Godot prints the version banner; an MCP addon (e.g. Godot MCP
Toolkit) prints `[MCPRuntimeServer]`/`[MCPRegistry]` lines; headless exit
prints ObjectDB leak warnings. The signal lines are `SMOKE OK`, `SCRIPT
ERROR`, and `Assertion`:

```bash
godot --headless --path . -s tests/smoke_taskN.gd 2>&1 \
  | grep -E "SMOKE OK|SCRIPT ERROR|Assertion"
```

Always wrap in `timeout 90` while iterating — a broken test can hang (below).

## Skeleton (verified working)

```gdscript
extends SceneTree

# Run: godot --headless --path . -s tests/smoke_taskN.gd
# A failed assert aborts _run_tests() only; _init() always quits, so the
# process never hangs. "SMOKE OK" prints only if every assert passed.

func _init() -> void:
	await _run_tests()
	quit()

func _run_tests() -> void:
	var root := Node3D.new()
	get_root().add_child(root)
	var a := CSGRoom3D.new()
	a.name = "A"
	root.add_child(a)
	# ... build scene, await process_frame, assert(...) ...
	print("SMOKE OK: taskN description")
```

## The assert/await trap (cost a hang)

- A failed `assert()` aborts ONLY the current function frame; the caller
  keeps running.
- If asserts sit at the TOP LEVEL of `_init()`, a failure aborts `_init()`
  before `quit()` runs -> the main loop keeps running -> the terminal hangs
  until your `timeout` kills it.
- Fix: put every assert inside `_run_tests()` and have `_init()` do
  `await _run_tests()` then `quit()`. Failure aborts `_run_tests()` only;
  `_init()` still reaches `quit()`. "SMOKE OK" prints only when every assert
  passed.
- A bare `"..." % arr` treats the Array as varargs -> "String formatting
  error: not all arguments converted". Wrap the value: `"op order %s" % [ops]`.

## Await rules

- Rebuilds are deferred (`call_deferred("_request_rebuild", ...)` from
  `_enter_tree`), so `await process_frame` once or twice after adding rooms
  before asserting on combiners.
- `PackedScene.pack()` only saves nodes whose `owner` is the pack root. Set
  `room.owner = pack_root` to simulate a saved scene (rooms save; hidden
  combiners do not). `packed.instantiate()` + `get_root().add_child(loaded)`
  then exercises the real load-time path — with the `_recluster_scheduled`
  parent meta, merges reproduce.

## Bugs the pattern caught (phase-1 build)

1. SAT overlap overestimate: `_overlap_on_axis` radius used FULL box sizes;
   the projection needs half-extents (`* 0.5` per component). Two 8-wide
   boxes 4 units apart wrongly reported overlapping.
2. Meta-tag mismatch: `_recluster_parent` freed combiners tagged `_cluster`
   while `rebuild_cluster_combiner` tagged them `_cluster_id` -> stale
   cluster combiners survived re-clustering and rendered forever.
3. Delete orphan sweep: a room's own combiner is a SIBLING, so
   `remove_child(room)` leaves it rendering. Sweep `_room`-meta combiners
   whose path is not a live sibling during re-cluster.
4. Undo/load re-cluster: transform restore and scene load never fire the
   release path. Undo -> `NOTIFICATION_TRANSFORM_CHANGED` with no mouse held
   (gizmo drags hold the button; discriminator
   `not Input.is_mouse_button_pressed(MOUSE_BUTTON_LEFT)`), throttled by a
   per-room pending flag. Load -> one parent-wide pass guarded by
   `_recluster_scheduled` meta on the parent.

## GDScript typing notes

- `var x := node.get_something()` fails to infer when the return is Variant
  ("Cannot infer the type"); write `var x: CSGCombiner3D = room._get_own_combiner()`.
- Parse-check a single script without running it:
  `godot --headless --check-only --script <file.gd>` — catches static-call
  errors like `Function "_recluster_parent()" not found in base self` (a
  not-yet-implemented method called from a parse-time-resolved site). Use a
  stub for forward references to keep every commit parseable.
