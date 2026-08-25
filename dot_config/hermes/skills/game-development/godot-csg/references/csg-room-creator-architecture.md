# csg-room-creator — architecture & combining analysis

Repo: `C:\Users\mcraf\Projects\Godot\csg-room-creator` (Godot 4.7 project,
GL Compatibility renderer, Jolt Physics).
Active branch: `refactor/node-driven` — a full rewrite replacing the old
"Manager-Driven" architecture (RoomManager/RoomData/metadata/position-polling).

## Module layout

| File | Class | Role |
|---|---|---|
| `csg_room_creator.gd` | `csg_room_creator` (EditorPlugin) | Entry point; tool modes; viewport input; undo/redo; owns gizmo + dock |
| `Scripts/csg_room_3d.gd` | `CSGRoom3D` (Node3D) | The room node; builds/rebuilds its own CSG children |
| `Scripts/csg_room_creator_dock.gd` | `CSGRoomCreatorDock` (Control) | Code-built dock; binds to selected room's `@export` props |
| `Scripts/room_gizmo_plugin.gd` | `RoomGizmoPlugin` (EditorNode3DGizmoPlugin) | Wireframe + 3 resize handles |

plugin.cfg: name "CSG Room Creator", version 0.2.0.

## CSGRoom3D internals

- Constants: `MIN_SIZE = 0.5`, `MIN_THICKNESS = 0.01`;
  child names `CSGCombiner` / `CSGBounds` / `CSGEmpty` / `CSGFloor` / `CSGRoof`.
- `@export` props: `room_size = Vector3(8,4,8)`, `wall/floor/roof_thickness = 0.5`,
  `has_roof = true`, `wall/floor/roof_material` (StandardMaterial3D).
- Node sits at **bottom-center** (Y = floor level). Combiner positioned at
  `(0, sy/2, 0)`.
- Geometry: bounds (UNION) − empty (SUBTRACTION, inset by wall thickness on
  X/Z) + floor (UNION) + roof (UNION, hidden unless has_roof).
- Children created via `_ensure_csg_child()` with **no owner assigned** →
  transient: hidden in Scene Tree dock, not saved to .tscn, viewport clicks
  pass through. `setup_owner_and_group(scene_root)` is called explicitly after
  `add_child` (via `_do_add_room`) to persist rooms created by the plugin.
- `set_notify_transform(true)` in `_enter_tree`; `NOTIFICATION_TRANSFORM_CHANGED`
  → `_rebuild_csg()`.
- `set_meta("_edit_group_", true)` for viewport selection.

## Dock

- Built 100% in code (no .tscn). `EditorDock` with title "CSG Rooms",
  `default_slot = EditorDock.DOCK_SLOT_BOTTOM_L`. (EditorDock API = Godot 4.4+.)
- Toolbar: Paint / Select toggle buttons + status label.
- Properties panel (hidden until selection): Size X/Y/Z spin sliders (step 0.5,
  min MIN_SIZE), Has Roof checkbox, 3 thickness spinners (step 0.1,
  min MIN_THICKNESS), 3 `EditorResourcePicker`s (StandardMaterial3D).
- `_spawn_defaults` dict is separate from edited-room state. Setters write
  directly to `_edited_room.set(prop, value)` → CSGRoom3D setter → rebuild.
- Subscribes to `EditorInterface.get_selection().selection_changed`.

## Gizmo

- `_has_gizmo`: `node is CSGRoom3D`.
- Handles: 1 = Width (+X), 2 = Height (+Y), 3 = Depth (+Z); `_set_handle`
  assigns `room.room_size` directly (setter gives live rebuild), rounds to
  integers, clamps MIN_SIZE; `_commit_handle` → `add_do_property` /
  `add_undo_property` on room_size (restore param rewinds on cancel).
- Move = built-in translation gizmo; no custom handle, no polling.

## Undo/redo

- Create: `create_action("Create Room")`; do = `_do_add_room` (add_child +
  setup_owner_and_group), undo = `_do_remove_room` (remove_child only — orphan,
  never free).
- Delete: remove_child/add_child on selection.
- Resize: property do/undo on room_size.

## Painting flow

- `_forward_3d_gui_input`: ESC cancels tool; Delete key deletes selected room;
  PAINT mode routes LMB down (raycast ground → drag origin) → mouse motion
  (translucent blue preview box) → LMB up (spawn if size ≥ MIN_SIZE).
- Alt+LMB passes through (orbit/pan); RMB cancels.
- Raycast: primary = `PhysicsRayQueryParameters3D` via
  `camera.get_world_3d().direct_space_state`; fallback = Y=0 plane; results
  `.round()`ed to integer grid.
- Room names: `CSGRoom3D`, `CSGRoom3D2`, ... (unique per scene root).

## Room combining — the open design question (from 2026-08 session)

**SUPERSEDED TWICE** — first by the 2026-08 design session (see
`references/shared-empty-space-design.md`), then by the 2026-08 GRILL session,
which abandoned Option A (coordinated void extension). Settled model: LOGICAL
rooms (exported props + transform, ZERO CSG children) + hidden owned-less
combiners (one per isolated room, one per cluster of overlapping rooms) +
full-footprint floors/roofs + release-time re-clustering + chain-wide atomic
rebuilds accepted for v1 (void-COPY model deferred as the progressive escape
hatch for long chains on low-end hardware). Repo records: CONTEXT.md (glossary)
and docs/adr/0001-0004. User design drafts in `docs/design/` (01-vision.md,
02-shared-empty-space.md, 03-bake-modifiers-api.md) — the user cherry-picks
sections into the main md.

User goal (original): merge adjacent rooms so they share interior space and the shared
("waste") wall is removed.

Analysis reached:

1. **Nested per-room combiners block merging.** Each CSGRoom3D currently has
   its own CSGCombiner3D; a combiner is opaque to its parent (docs: "encapsulates
   the result of the CSG operations of its children"). The parent combiner sees
   each room as ONE already-resolved shape, so room A's void can never subtract
   from room B's walls. Structure ≠ cross-group booleans.
2. **One shared combiner is necessary but not sufficient.** All rooms' bounds
   and voids must be direct children of a single scene-level CSGCombiner3D
   (like the old `CSGRooms` container). Child order matters: all UNION bounds
   first, then SUBTRACT voids, then UNION floors/roofs (or per-room groups —
   operations apply in index order).
3. **The shared wall survives unless voids overlap.** Each void is inset by
   wall_thickness on every face; two adjacent rooms leave a 2×wall_thickness
   slab between voids. To remove it, voids must extend through the shared face
   (void reaches full bounds + epsilon on open faces), so the void union carves
   one continuous interior. Bounds union defines the outer shell.
4. **Implementation options**: per-room `open_faces` flags (4 bools for
   ±X/±Z) OR automatic pairwise adjacency detection (AABB face overlap).
   Exterior faces must stay closed or the perimeter wall gets carved.
   Hybrid: keep per-room combiners for independence, flatten into a shared
   merge combiner only when rooms intersect (avoids whole-scene rebuilds for
   non-intersecting rooms).
5. **Watch-outs**: coplanar/overlapping CSG faces → z-fighting/artifacts (use
   small epsilon overlap); one combiner rebuilds ALL rooms on any edit (fine in
   editor, avoid per-frame); CSG is prototyping-grade — bake to meshes for
   shipping; moving CSG nodes is CPU-expensive.

## Session notes (2026-08)

- Rewrote `addons/csg_room_creator/README.md` from the (stale, manager-driven)
  text to match the node-driven code, in ASD-STE100 style per user preference.
  Old README was wrong in places (e.g. "combiner does no boolean operations").
- User preference (also in memory): STE style for FUTURE docs; old docs predate
  the preference. Domain terms stay verbatim.
- Design session 2026-08: user drives multi-question design discussions via the
  clarify tool (one question at a time, up to 4 choices) rather than prose
  question lists. Design drafts go to `docs/design/` in the repo for
  cherry-picking into the main README; the design decisions supersede the
  "open design question" section above (see shared-empty-space-design.md).
- Grill session 2026-08 (grill-with-docs + domain-modeling): settled the
  architecture — logical rooms + hidden combiners + overlap clustering (see
  SKILL.md "Merging rooms — settled pattern"; repo CONTEXT.md + docs/adr/0001-
  0004). User corrections captured: (1) painted rooms DO save their CSG
  hierarchy — setup_owner_and_group() re-owns combiner + children, main.tscn
  proves it; "nothing saves" is false, and baked nodes must stay ownerless and
  excluded from ownership propagation; (2) tldr-style steering; (3) chain/tree
  intuition: progressive chain updates matter on low-end hardware — deferred
  to the void-COPY model, recorded in ADR-0002 as a known limitation.
