# csg-room-creator — shared empty space & bake-on-play design history (2026-08)

**SUPERSEDED** by the 2026-08 GRILL session. The final settled model is
"logical rooms + hidden combiners + overlap clustering" (see SKILL.md "Merging
rooms — settled pattern"; repo records: CONTEXT.md, docs/adr/0001-0004,
docs/design/01-03). This file keeps the analysis trail: the constraint, the
options considered, and why they were rejected. Do not implement Option A as
"the" design — it was abandoned.

## How the user drives design sessions

- Interactive `clarify` tool, one question at a time, up to 4 choices.
- Wants cherry-pickable design docs in the repo's `docs/design/` (01-vision.md,
  02-shared-empty-space.md, 03-bake-modifiers-api.md) BEFORE the main README.
- Write STE-style. Steers with tldr-style corrections; surface trade-offs
  crisply and let them pick.

## The vision (still current)

- General-purpose plugin for other Godot devs (not a private tool).
- CSG is the editable EDITOR medium only; bake to meshes before shipping.
- "The node IS the room — everything else is invisible plumbing."
- Bake-on-play: in-scene at play start → MeshInstance3D + StaticBody3D
  (trimesh). Play-mode only, player-facing, uneditable, NOT saved back.
- Low-end target: 2015-era laptops / integrated GPUs. Per-room (isolated) or
  per-cluster meshes enable granular rebuilds.
- Blender-like modifier stack per room; ARRAYS are the v1 headline; booleans
  come free from subtractive CSG children.
- Editor-only generation API mirroring the editor tools.

## The core constraint (why sharing is hard — still true)

- A CSGCombiner3D is opaque to its parent; a node has one parent. Room A's void
  can never carve room B's walls while each room has its own combiner.
- Exactly three ways to share empty space:
  1. Coordinated geometry — each room extends its own void through the shared
     wall (per-room combiners AND per-room bakes; Option A — ABANDONED).
  2. Shared combiner topology — rooms' shapes in one combiner (real single
     void, cluster-wide rebuilds; this is what the settled design uses, hidden).
  3. Bake-time union — transient flat combiner, mesh extracted, freed.

## The settled model (2026-08 grill) — what replaced Option A

- Rooms are LOGICAL: exported properties + transform only, ZERO CSG children.
- Hidden owned-less combiners (siblings, never saved, rebuilt from props on
  load): one per ISOLATED room, one per CLUSTER of overlapping rooms.
- Merge trigger = bounds OVERLAP (rotation-safe OBB). Touching rooms do NOT
  merge. Same-parent scope only.
- Cluster combiner: all bounds UNION, all voids SUBTRACT, all floors/roofs
  UNION → true single void, no interior walls, no z-fighting, rotation works.
- **Full-footprint floors/roofs**: span full outer bounds always (ADR-0004) →
  no seam gaps. (This generalizes Option A's floor/roof extension rule.)
- One-parent rule ⇒ connected chain = one atomic combiner; chain-wide rebuilds
  ACCEPTED for v1 (ADR-0002 known limitation; perf hit on low-end laptops for
  very long chains).
- Re-cluster on move/resize RELEASE, not per drag frame. No manager — cluster
  graph re-derived from sibling queries per rebuild.
- Edge cases: room-inside-room renders as a hollow box inside the outer hall;
  shallow overlaps carve partial notches; coplanar floors merge cleanly inside
  one combiner (no z-fighting, unlike the copy model).

## Why Option A (coordinated void extension) was abandoned

It was the mid-session recommendation (per-room combiners, voids/floor/roof
extend to full bounds + epsilon on open faces, sibling face detection,
ping-pong-guarded neighbor rebuilds). The grill abandoned it because: face
logic + partial-coverage (T-junction) problems, no TRUE single void (two voids
meeting at a seam), floor strips at seams with the copy variant, and the user's
chain/tree intuition — progressive updates need per-room combiners with copied
neighbor voids, which reintroduces signal plumbing and z-fighting strips.

## The void-COPY model (deferred escape hatch)

Per-room combiners, each subtracting copies of overlapping neighbors' voids
(synced by signals, guard against feedback loops, transform-matched). Rebuild
scope = room + direct overlap partners (one hop) → progressive chain updates.
Costs: signal plumbing, coplanar floor strips at seams (z-fighting), partial
notches on shallow overlap. Deferred; revisit if long chains hurt on low-end.

## Bake-on-play pipeline (still current)

- Trigger: _ready() when NOT Engine.is_editor_hint(). Per combiner:
  get_meshes() → MeshInstance3D under StaticBody3D + CollisionShape3D
  (trimesh). No owner on baked nodes — NEVER run setup_owner_and_group() on
  them (they persist stale geometry otherwise). CSG hidden at play.
- Editor guards: no bake in editor; setters skip rebuilds after bake at play.
- @tool scripts run _ready() in the EDITOR process — an unguarded bake pollutes
  the editor scene, so the is_editor_hint() guard is mandatory.

## Modifier system (still current)

- CSGRoomModifier extends Resource; stack = Array[CSGRoomModifier] @export on
  the room; evaluated at combiner rebuild in order; dock UI for add/remove/
  reorder.
- Booleans are free: any OPERATION_SUBTRACTION child IS a boolean cutter.
- ARRAY modifier (v1): count / axis / spacing / merge. Copies live in the SAME
  combiner as the base room → their voids merge with real booleans, no
  cross-room coordination. merge=true spaces copies so voids overlap (spacing
  < size − 2×wall_thickness) → contiguous row with one true void from ONE room
  node.
- Stack edits are property changes → normal undo.

## Generation API (editor-only, still current)

Mirrors the tools: create_room(parent, center, size), set_size, set_thickness,
set_material, set_roof, delete, add_modifier. Undo-aware, merge-aware
(procedural rooms merge like painted rooms), unique naming like the paint
tool. Thin wrapper over the same code paths.

## Roadmap (adjusted for the settled model)

1. Logical rooms + hidden combiners + overlap clustering (editor-side).
2. Bake on play (per combiner).
3. Array modifier.
4. Generation API.
5. (Future) progressive chain updates via the void-COPY model.
