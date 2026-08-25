---
name: godot-csg
description: Use when working with Godot CSG geometry or editor plugins.
version: 0.1.0
author: hermes
license: MIT
platforms: [linux, macos, windows]
metadata:
  hermes:
    tags: [godot, csg, editor-plugin, gdscript, 3d, gamedev]
    related_skills: [asd-ste100]
---

# Godot CSG & Editor Plugins

Godot 4.x Constructive Solid Geometry (CSG) semantics and the patterns for
building editor plugins around them. Learned building the csg-room-creator
plugin (a room-painting Godot editor plugin).

## When to use

- Boolean/combining questions: "can rooms share walls", "one combiner vs many",
  "why doesn't nesting merge", "how do I remove the wall between two rooms"
- Building or extending Godot editor plugins: docks, gizmos, tool modes, undo/redo
- CSG level prototyping in Godot 4.x

## CSG engine semantics (core facts)

### CSGCombiner3D encapsulates its children

From the official docs: "The node encapsulates the result of the CSG operations
of its children." Consequence:

- A combiner is an **opaque single shape** to its parent combiner. You cannot
  boolean across sibling combiners.
- Nested combiners give structure/grouping only — NOT cross-group booleans.
- To make geometry from different groups interact (subtract room A's void from
  room B's walls, merge two rooms' interiors), **all CSG shapes must be direct
  children of ONE combiner**.
- **Child order matters**: operations apply in child index order. Recipe:
  UNIONs (shells/bounds) first, then SUBTRACTions (voids), then re-added
  UNIONs (floors/roofs).
- **One-parent rule**: a CSG node has one parent, so one shape cannot live in
  two combiners. This is why a room cannot join two merge groups, and why a
  connected chain of rooms forces one atomic combiner.

### Merging adjacent rooms / removing shared walls

- A hollow box room = bounds box (UNION) − interior void (SUBTRACTION), void
  inset by wall thickness on all faces.
- Two adjacent rooms each inset by their wall thickness leave a
  **2×wall_thickness solid slab between the two voids**. Being in the same
  combiner does NOT merge them.
- **Correct approach (2026-08-08 session)**: CSG draw order. In the cluster
  combiner, emit ALL walls first (UNION), then ALL voids (SUBTRACTION),
  then ALL floors (UNION), then ALL roofs (UNION). Because every void sees
  every room's walls already in the combiner, both voids carve both walls
  symmetrically — zero void resizing, zero face detection.
- **Do NOT use void extension or shared-face detection**. The earlier
  approach (extending voids through detected shared faces) can carve into
  empty interior space when rooms only partially overlap. The draw order
  handles partial overlap naturally.
- **Three forms of cross-combiner sharing**: a combiner is opaque to its parent
  and a node has one parent, so sharing empty space between per-room combiners
  is only possible as (1) draw-order emission — emit all walls before all
  voids in one combiner (the settled Shared Voids approach), (2) shared
  combiner topology — all rooms' shapes in one combiner with correct child
  order, or (3) bake-time union — transient flat combiner at bake time,
  mesh extracted, freed.

### Merging rooms — settled pattern (2026-08 grill)

The design grill SUPERSEDED Option A (coordinated void extension). Settled
model (repo records: CONTEXT.md glossary, docs/adr/0001-0004, docs/design/01-03):

- Rooms are LOGICAL: exported properties + transform only, ZERO CSG children.
- All shapes live in owned-less hidden combiners (siblings of the rooms, never
  saved, rebuilt from room properties on load): one per ISOLATED room, one per
  CLUSTER of overlapping rooms.
- Merge trigger = bounds OVERLAP (rotation-safe OBB test, separating axis
  theorem). Rooms that merely touch do NOT merge. Same-parent scope only.
- Cluster combiner = all bounds UNION, all voids SUBTRACT, all floors/roofs
  UNION → true single void, no interior walls, no z-fighting, rotation works.
- **Full-footprint floors/roofs**: always span the room's full outer bounds
  (not the interior width) so merged seams have no floor gap.
- One-parent rule ⇒ a connected chain is one atomic combiner; chain-wide
  rebuilds accepted for v1. The void-COPY model (per-room combiners subtracting
  copies of overlapping neighbors' voids, synced by signals with a guard) is
  the deferred escape hatch for progressive one-hop chain updates on low-end
  hardware.
- Re-cluster on move/resize RELEASE, not per drag frame. No manager object —
  the cluster graph is re-derived from sibling queries per rebuild.
- Edge cases: room-inside-room renders as a hollow box inside the outer hall;
  shallow overlaps carve partial notches (depth follows overlap depth).

### Overlap modes — Shared Voids vs Last Drawn Wins (2026-08 grill)

When two rooms overlap, TWO behaviors are useful — not one. The 2026-08
grill settled on a scene-global toggle with no per-room override (different
scenes for different behaviours):

**Shared Voids** (symmetric merge):
- All rooms' wall bounds go into the cluster combiner first (UNION), then
  all voids (SUBTRACTION), then all floors, then all roofs. Because every
  void sees every room's walls, both voids carve both walls — symmetric
  merge with zero void resizing.
- This is purely a CSG draw-order solution. No shared-face detection, no
  void extension, no coordinate math. The child order IS the algorithm.

**Last Drawn Wins** (isolated combiners):
- No clustering. Each room stays in its own hidden combiner.
- Overlapping rooms clip through each other with no boolean interaction.
- Render order = child index in the scene tree (last-placed room draws on top).
- THIS IS THE CURRENT BROKEN MERGE BEHAVIOR — kept as a deliberate mode for
  Diablo/FATE-style dungeon generators where rooms should NOT merge.

**Storage**: project setting (`csg_room_creator/overlap_mode`) sets the
default for new scenes. Each scene can override it via scene-root metadata
(`scene_root.set_meta("csg_overlap_mode", "shared_voids")`). The dock reads
the metadata first, falls back to the project setting.

**Implementation — project setting registration** (in plugin `_enter_tree`):
```gdscript
if not ProjectSettings.has_setting("csg_room_creator/overlap_mode"):
    ProjectSettings.set_setting("csg_room_creator/overlap_mode", "Shared Voids")
ProjectSettings.set_initial_value("csg_room_creator/overlap_mode", "Shared Voids")
var info: Dictionary = {
    "name": "csg_room_creator/overlap_mode",
    "type": TYPE_STRING,
    "hint": PROPERTY_HINT_ENUM,
    "hint_string": "Shared Voids,Last Drawn Wins",
}
ProjectSettings.add_property_info(info)
ProjectSettings.set_as_basic("csg_room_creator/overlap_mode", true)
```
- `hint_string` is comma-separated with a space after each comma.
- `set_initial_value` ensures the default survives project restarts.
- `set_as_basic` makes it visible in the Project Settings dialog by default.

**Implementation — resolution chain** (in the room node's `_recluster_parent`):
```gdscript
func _get_overlap_mode() -> String:
    if Engine.is_editor_hint():
        var root := get_tree().get_edited_scene_root()
        if root and root.has_meta("csg_overlap_mode"):
            return root.get_meta("csg_overlap_mode")
    if ProjectSettings.has_setting("csg_room_creator/overlap_mode"):
        return ProjectSettings.get_setting("csg_room_creator/overlap_mode")
    return "Shared Voids"
```
Priority: scene root metadata → project setting → hardcoded default.

**Implementation — _recluster_parent with mode guard**:
```gdscript
func _recluster_parent() -> void:
    var parent := get_parent()
    if parent == null: return
    # … drop stale cluster combiners, orphaned own combiners …
    # Everyone renders via their own combiner first.
    for child in parent.get_children():
        if child is CSGRoom3D:
            (child as CSGRoom3D)._set_in_cluster(false)
    # In Last Drawn Wins, skip clustering entirely.
    if _get_overlap_mode() == "Last Drawn Wins":
        for child in parent.get_children():
            if child is CSGRoom3D:
                (child as CSGRoom3D)._sync_own_combiner()
        return   # early return — never falls through to cluster computation
    # Shared Voids: rebuild merged clusters.
    for cluster in CSGRoomCluster.compute_all_clusters(parent):
        var combiner := CSGRoomCluster.rebuild_cluster_combiner(cluster)
        for room in cluster:
            room._set_in_cluster(true)
```
Key detail: the `return` after syncing own combiners prevents fall-through to
cluster computation. The cleanup (dropping stale combiners, resetting
in-cluster flags) runs in both modes.

**Implementation — dock OptionButton** (scene-global, always visible):
```gdscript
func _build_overlap_mode_section() -> void:
    var section := HBoxContainer.new()
    section.name = "OverlapModeSection"
    add_child(section)
    var label := Label.new()
    label.text = "Overlap Mode: "
    section.add_child(label)
    _overlap_mode_option = OptionButton.new()
    _overlap_mode_option.add_item("Shared Voids")
    _overlap_mode_option.add_item("Last Drawn Wins")
    _overlap_mode_option.size_flags_horizontal = Control.SIZE_EXPAND_FILL
    section.add_child(_overlap_mode_option)
    _refresh_overlap_mode_ui()

func _on_overlap_mode_changed(index: int) -> void:
    var mode := _overlap_mode_option.get_item_text(index)
    var root := EditorInterface.get_edited_scene_root()
    if root:
        root.set_meta("csg_overlap_mode", mode)
    _trigger_rebuild_all_rooms()
```
- The section is built BETWEEN the toolbar and the properties panel so it's
  always visible (not hidden when no room is selected).
- `_refresh_overlap_mode_ui()` reads the current mode from metadata/project
  setting and selects the matching dropdown item.
- On change, writes to scene root metadata AND triggers a full rebuild:
  iterate every CSGRoom3D under the scene root, call
  `_request_rebuild(true)` once per unique parent (one parent-wide
  re-cluster pass covers all rooms under that parent).

**Pitfall — asymmetric merge is a draw-order bug, not a void-extension gap**:
When the combiner builds per-room (bounds→void→floor→roof for room A, then
bounds→void→floor→roof for room B), the result is asymmetric: B's void sees
A's walls but A's void does NOT see B's walls. The fix is NOT void extension
— it's collecting ALL bounds first, then ALL voids. The naive per-room loop
pattern produces what LOOKS like a CSG engine bug but is just child order.
This is also the deliberate behavior of "Last Drawn Wins" mode.

### Performance

- CSG nodes cost significant CPU vs MeshInstance3D + PrimitiveMesh.
- Moving a CSG node inside another CSG node is expensive — avoid during
  gameplay. CSG is for prototyping; bake to meshes for shipping.
- **Bake-on-play pattern (editor-only CSG)**: keep CSG as the editable editor
  medium; at play start extract each combiner's mesh (`combiner.get_meshes()`)
  into a transient `MeshInstance3D` under a `StaticBody3D` with a trimesh
  `CollisionShape3D`, hide the CSG, assign no owner (never saved back). Guard
  with `Engine.is_editor_hint()`: no bake in the editor, property setters skip
  rebuilds at play. Per-combiner bakes = granular load cost; baked nodes are
  player-facing and uneditable.
- **Structural trade-off when choosing combiners**: any child change rebuilds
  the ENTIRE combiner it lives in. Per-room nested combiners = cheap isolated
  rebuilds but NO cross-room merging. One flat combiner = merging works but
  every edit rebuilds every room (fine in the editor, not per-frame).
- **Hybrid option**: keep per-room nested combiners for independence, and only
  flatten into a shared merge combiner when rooms actually intersect. More code
  paths, but you skip whole-scene rebuilds for the common non-intersecting case.
  The settled csg-room-creator design does this with hidden combiners: one per
  isolated room (per-room rebuilds), one per overlap cluster (atomic cluster
  rebuilds, chain-wide worst case, accepted for v1).

## Editor plugin patterns (node-driven, Godot 4.4+)

The scene tree is the source of truth — no manager class, no data dictionary,
no metadata polling. See `references/csg-room-creator-architecture.md` for the
worked example, and `references/shared-empty-space-design.md` for the design
history (its recommended Option A was SUPERSEDED by the 2026-08 grill — see
"Merging rooms — settled pattern" above).

- **Room node owns its geometry**: a `Node3D` (e.g. `CSGRoom3D`) creates a
  `CSGCombiner3D` child with bounds/empty/floor/roof `CSGBox3D` children.
  (Settled 2026-08 grill: the design moved to LOGICAL rooms that own no CSG
  children; combiners become hidden owned-less siblings — see "Merging rooms —
  settled pattern" above.)
- **Transient children trick**: children created WITHOUT an `owner` are hidden
  from the Scene Tree dock, not saved into `.tscn`, and viewport clicks pass
  through to select the parent room node. Assign owner explicitly after
  `add_child` (e.g. `setup_owner_and_group(scene_root)`) when you DO want them
  saved. **Caveat (verified 2026-08)**: the plugin's `setup_owner_and_group()`
  assigns owner to the combiner AND its children, so plugin-PAINTED rooms save
  their full CSG hierarchy into the `.tscn` (main.tscn proves it); the trick
  only holds for hand-placed rooms that never receive ownership propagation.
  Baked runtime nodes must stay ownerless AND be excluded from ownership
  propagation or stale geometry persists into the file.
- **Selection (viewport click)**: `set_meta("_edit_group_", true)` in
  `_enter_tree` registers the node for editor selection groups, but a
  LOGICAL room with no visual children (no CSG, no MeshInstance3D) has
  nothing to raycast against — viewport clicks pass right through.
  **Fix**: add a visually transparent `MeshInstance3D` child with a `BoxMesh`
  sized to the room bounds as a hit-test target. **`visible = false` DOES
  NOT WORK** — Godot's editor viewport skips invisible `MeshInstance3D`
  nodes for selection raycasting (they're excluded from the spatial index).
  Even `TRANSPARENCY_ALPHA` with alpha=0 DOES NOT WORK for single-click
  point picking — alpha-blended fragments are treated as transparent and the
  ray passes through (drag-select works via AABB but single-click fails).
  **Correct fix**: keep the mesh visible, give it a `StandardMaterial3D` with
  `transparency = TRANSPARENCY_ALPHA_SCISSOR`, `alpha_scissor_threshold = 0.0`,
  and `albedo_color` alpha = 0. The scissor test with threshold 0 always
  passes, keeping the mesh solid for raycasting while rendering nothing.
  Also `cast_shadow = SHADOW_CASTING_SETTING_OFF`.
  Gizmo collision segments (`gizmo.add_collision_segments()`) only activate
  AFTER the node is selected (they power the gizmo resize handles), not for
  initial selection — only the mesh child provides the selection AABB.
  **Do NOT** try `gizmo.add_collision_triangles()` — it requires a
  `TriangleMesh` which cannot be constructed from GDScript in Godot 4.7.
  See `references/editor-node-3d-gizmo-plugin.md` for the full
  EditorNode3DGizmoPlugin API surface.
- **Live rebuild**: `@export` property setters call a `_rebuild_csg()` that
  updates child CSG boxes and calls `_update_shape()` on the combiner.
  `set_notify_transform(true)` + `NOTIFICATION_TRANSFORM_CHANGED` → rebuild on
  move.
- **CSG shape refresh API (verified 4.7.stable)**: `CSGShape3D`/`CSGCombiner3D`
  expose `_update_shape()` (deprecated-but-bound) and do NOT expose a public
  `update_shape()`. Call via `combiner.call("_update_shape")` — a direct
  `combiner.update_shape()` errors "Nonexistent function". Do not trust git
  history claims of a rename; probe with `get_method_list()` if unsure.
- **Code-built dock (no .tscn)**: `EditorDock` API (Godot 4.4+) with
  `dock.default_slot = EditorDock.DOCK_SLOT_BOTTOM_L`; UI built from
  `EditorSpinSlider` / `EditorResourcePicker` / `Button`. Dock binds directly
  to the selected node's `@export` props; write via setters so the rebuild
  cascade fires. Subscribe to
  `EditorInterface.get_selection().selection_changed`.
  **Pitfall — `extends Control` without a root container**: a bare `Control`
  has no layout engine. Children added directly (HBoxContainer, VBoxContainer,
  etc.) all render at (0,0) and overlap visually. Always add a single
  `VBoxContainer` with `anchor_right = 1.0` + `anchor_bottom = 1.0` as the
  first child, then build sections into that container:
  ```gdscript
  func _ready():
      var root := VBoxContainer.new()
      root.anchor_right = 1.0
      root.anchor_bottom = 1.0
      add_child(root)
      _build_toolbar(root)
      _build_properties_panel(root)
  ```
  Every section builder receives the root VBoxContainer and adds its
  own HBoxContainer or VBoxContainer to it. This guarantees vertical
  stacking without overlap.
- **Gizmo**: `EditorNode3DGizmoPlugin`; `_has_gizmo` checks `node is CSGRoom3D`
  (type check, not metadata). Resize handles: `_set_handle` assigns the
  property directly (setter gives live feedback), `_commit_handle` records
  `add_do_property` / `add_undo_property`; `restore` param rewinds on cancel.
  Position via Godot's built-in translation gizmo — no custom handle, no polling.
  The built-in translation gizmo has NO commit hook — detect move end via the
  plugin's `_forward_3d_gui_input` catching the mouse release while a room is
  selected (needed for release-time re-clustering).
- **Tool modes**: enum (NONE/PAINT/SELECT) + `_forward_3d_gui_input` routing.
  Paint = LMB drag → preview → spawn on release; RMB/ESC cancels; Alt+LMB
  passes through for orbit/pan.

### Material presets (bundled Resource, .tres-backed)

A material preset bundles wall/floor/roof materials + thicknesses + roof flag
into a single named Resource saved as a `.tres` file. Settled 2026-08 grill:

- **What's in a preset**: `wall_material`, `floor_material`, `roof_material`,
  `wall_thickness`, `floor_thickness`, `roof_thickness`, `has_roof`.
  Room SIZE is EXCLUDED — size comes from paint bounds.
- **Resource class**: custom `MaterialPreset extends Resource` with
  `@export var wall_material: StandardMaterial3D` etc. Saved as
  `res://materials/dungeon_stone.tres` (project-level, sharable).
- **Create**: "Save Current as Preset" button in the dock (grabs the selected
  room's current materials + thicknesses → opens Save dialog) PLUS the
  standard Inspector workflow (right-click FileSystem → New Resource →
  MaterialPreset, fill in the Inspector).
- **Apply**: a dropdown in the dock lists all `MaterialPreset` `.tres` files
  found under `res://`. "Apply" sets the selected room; "Apply to All Rooms"
  batch-sets every `CSGRoom3D` in the scene. Apply writes directly to
  `@export` setters so the rebuild cascade fires.
- **Discovery**: scan `res://` for `*.tres` files whose `[gd_resource]`
  header declares `class_name="MaterialPreset"` using `ResourceLoader.load()`
  + `is` check, or use `EditorFileSystem.get_filesystem()` to walk the VFS
  without touching disk.
- **Pitfall — EditorFileSystem API (Godot 4.7)**: `EditorFileSystem` is
  exposed through `EditorInterface.get_resource_filesystem()`, not as a
  directly-callable singleton. Both the `filesystem_changed` signal AND
  the `get_filesystem()` directory-tree method live on the instance
  returned by `EditorInterface.get_resource_filesystem()`:
  ```gdscript
  var efs := EditorInterface.get_resource_filesystem()
  efs.filesystem_changed.connect(_scan_material_presets)
  var root_dir: EditorFileSystemDirectory = efs.get_filesystem()
  ```
  Calling `EditorFileSystem.filesystem_changed` or
  `EditorFileSystem.get_filesystem()` directly causes parse errors:
  "Cannot call non-static function 'get_filesystem()' on the class
  'EditorFileSystem' directly." Always go through `EditorInterface`.

## Headless verification of editor-plugin logic (no GUT)

Editor-only plugins (gizmos, docks, tool modes) cannot run in game mode, but
their non-editor core CAN be smoke-tested headlessly: keep room/cluster logic
free of `Editor*` symbols (only the `_edit_group_` meta is editor-guarded),
then `godot --headless --path . -s tests/smoke_taskN.gd` with a
`extends SceneTree` script. Full skeleton, run commands, and the assert/await
semantics that hang the process if done wrong:
`references/headless-editor-plugin-tests.md`.

For fast feedback without opening Godot, a static cross-reference script
can catch signal-wiring and API-surface bugs in seconds:
`references/static-gdscript-cross-ref-verification.md`.

Non-obvious implementation pitfalls from the phase-1 build (all caught by
these smoke tests):

- **SAT radius projection uses HALF extents.** `_overlap_on_axis` computes a
  projected radius; if callers pass FULL box sizes, multiply components by
  0.5 or overlap is overestimated 2x (two boxes 4 units apart reported as
  overlapping).
- **Keep meta tags consistent.** If cleanup drops combiners tagged `_cluster`
  but the builder tags them `_cluster_id`, stale combiners survive forever.
  One name, used everywhere.
- **Deleting a room orphans its sibling own-combiner.** Hidden combiners are
  SIBLINGS, not children — `remove_child(room)` leaves its combiner rendering
  forever. Re-cluster must sweep `_room`-meta combiners whose room path is no
  longer a live sibling.
- **Undo of a move needs a re-cluster hook.** Undo restores transforms with no
  mouse held; gizmo drags hold the button. Re-cluster on
  `NOTIFICATION_TRANSFORM_CHANGED` only when
  `not Input.is_mouse_button_pressed(MOUSE_BUTTON_LEFT)`, throttled with a
  pending flag (at most one deferred pass per room).
- **Scene load must re-cluster once per parent.** Rooms enter the tree one at
  a time with per-room rebuilds; guard a `_recluster_scheduled` meta on the
  PARENT so N rooms produce exactly one load-time pass (saved scenes then
  reproduce merges).
- **PackedScene.pack() only saves nodes whose `owner` is the pack root.**
  Set `room.owner = pack_root` to simulate a saved scene; `instantiate()` +
  `add_child` then exercises the real load-time path.

## Undo/redo (EditorUndoRedoManager)

- Create/delete: `add_do_method(parent, "remove_child", node)` +
  `add_undo_method` re-adding. **Orphan the node (remove_child) but do NOT
  free it** — the undo manager keeps a reference so undo can re-parent.
- Resize: property sets (`add_do_property` / `add_undo_property`) on the room
  node; the setter rebuilds CSG on both do and undo.
- Create action, `commit_action()`; Ctrl+Z / Ctrl+Shift+Z.
- Derived state (hidden combiners, cluster graphs) needs no undo entries: undo
  restores the properties; the rebuild re-derives the plumbing.

## Picking / raycasting

- Primary: `PhysicsRayQueryParameters3D` via
  `camera.get_world_3d().direct_space_state.intersect_ray()` — hits real scene
  collision geometry.
- Fallback: `Plane(Vector3.UP, 0.0).intersects_ray(origin, normal)` (Y=0 ground).
- `.round()` results to snap to an integer grid.

**Pitfall — subagents re-add removed `@export` vars**: When delegating
parallel tasks that touch the same file, subagents may independently
re-add export variables that were explicitly removed by design decision
(e.g. per-room `allow_merge` was rejected in favor of scene-global mode).
Always verify the final state of shared files after parallel subagent runs
complete. The overlap-mode agent re-added `allow_merge` three separate
times during the 2026-08-08 session.


## Docs style for this user

- README/API docs for Godot plugins: write in ASD-STE100 style (see
  `asd-ste100` skill); keep API identifiers verbatim; one instruction per
  sentence; tables for reference data.
- VERIFY every claim against the actual code on the current branch — old
  READMEs are often stale or factually wrong (e.g. claimed "combiner does no
  boolean operations" when it does).
- The user confirmed: existing docs predate the STE preference; apply STE to
  FUTURE docs only.
- Design/decision docs: glossary in the repo's CONTEXT.md, decisions in
  docs/adr/ (see the `domain-modeling` skill). The user drives multi-question
  design sessions via interactive `clarify` (one question at a time with
  choices) rather than prose question lists, and wants cherry-pickable design
  docs in the repo's `docs/design/` before the main md is written.
