# Shared Voids — CSG draw-order approach

**Status: OBSOLETE.** The 2026-08-08 session corrected this file.
**Do not use face detection or void extension for Shared Voids.**

The correct approach is purely CSG draw order — no void resizing.

## Why face detection was wrong

The original design extended each room's void through detected shared faces.
This failed because:

- When rooms only partially overlap, extending the void carves into empty
  interior space (no wall there to carve — just hollow space).
- It required complex AABB-based face detection limited to axis-aligned rooms.
- CSG draw order handles the same problem naturally.

## Correct approach

In `rebuild_combiner_from()`, collect all shape defs in two passes:

**Pass 1** — collect from every room into flat lists:
```
all_bounds = [defs[0] from every room]
all_voids  = [defs[1] from every room]
all_floors = [defs[2] from every room]
all_roofs  = [defs[3] from every room with has_roof]
```

**Pass 2** — emit in CSG order:
1. ALL bounds (UNION) — every room's wall shell
2. ALL voids (SUBTRACTION) — every room's interior carve
3. ALL floors (UNION) — every room's floor slab
4. ALL roofs (UNION) — every room's roof slab

Because all walls enter the combiner before any void, every void sees every
room's walls. Both voids carve both walls symmetrically. Zero void resizing,
zero face detection, zero coordinate math.

## Implementation

```gdscript
static func rebuild_combiner_from(combiner: CSGCombiner3D, rooms: Array[CSGRoom3D]) -> void:
    for child in combiner.get_children():
        combiner.remove_child(child)
        child.queue_free()
    # Collect all shape defs first.
    var all_bounds: Array = []
    var all_voids: Array = []
    var all_floors: Array = []
    var all_roofs: Array = []
    for room in rooms:
        var defs := room._shape_defs()
        all_bounds.append({"room": room, "def": defs[0]})
        all_voids.append({"room": room, "def": defs[1]})
        all_floors.append({"room": room, "def": defs[2]})
        if room.has_roof:
            all_roofs.append({"room": room, "def": defs[3]})
    # Emit in CSG order.
    for entry in all_bounds:
        _add_box(combiner, entry["room"], entry["def"], CSGShape3D.OPERATION_UNION, "CSGBounds", entry["room"].wall_material)
    for entry in all_voids:
        _add_box(combiner, entry["room"], entry["def"], CSGShape3D.OPERATION_SUBTRACTION, "CSGEmpty", entry["room"].wall_material)
    for entry in all_floors:
        _add_box(combiner, entry["room"], entry["def"], CSGShape3D.OPERATION_UNION, "CSGFloor", entry["room"].floor_material)
    for entry in all_roofs:
        _add_box(combiner, entry["room"], entry["def"], CSGShape3D.OPERATION_UNION, "CSGRoof", entry["room"].roof_material)
    combiner.call("_update_shape")
```

## Why this works

CSG booleans apply in child-index order. A subtraction only affects geometry
that was added BEFORE it in the combiner. So:

- Add all walls first → complete shell of BOTH rooms
- Then subtract all voids → carves into the combined shell, removing the
  shared wall AND the individual interiors
- Then add floors/roofs → these sit on top, unaffected by the subtraction

The result is one continuous interior volume regardless of how many rooms
overlap. The child order IS the merge algorithm.

## Obsolete functions (removed from codebase, kept here for history)

The `_detect_shared_faces()`, `_room_aabb()`, `_aabbs_overlap()`,
`_range_overlap()`, `_extend_void()`, and the `Face` enum were all
removed from `csg_room_cluster.gd` in the 2026-08-08 session.
