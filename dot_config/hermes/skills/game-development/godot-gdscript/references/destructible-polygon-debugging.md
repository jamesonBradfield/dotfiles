# DestructiblePolygon2D negative-area debugging (in progress)

Session state for the "entomb never fires" bug in the godot-wild-96 project.
Status: PARTIALLY RESOLVED — read carefully; the open items are NOT confirmed
fixes. Do not repeat the unresolved part as validated guidance.

## Files involved
- `Scripts/Entities/player.gd` — dash state machine; `_carve_dash_path()` calls
  `dest.destruct(mask, global_position)` then `DashMath.is_entombed(...)`.
- `Scripts/Entities/dash_math.gd` — `get_wall_limited_distance`,
  `get_destructible_hit`, `build_cut_mask`, `is_entombed`.
- `Scripts/Reusable/DestructiblePolygon2D.gd` — third-party geometry. `destruct()`
  returns removed area = `old_area - new_area` per Polygon2D child.

## Confirmed bug #1 (FIXED): max vs min
`get_wall_limited_distance` returned `max(base_max_dist, dist_to_wall)`, which
EXTENDS the dash to a wall farther than the base distance. Log proved it: wall at
724.4 px, base 200 px → dash 724.4 px. Correct is `min(...)` (clamp the dash to
the nearer of {base distance, wall}).

## Confirmed bug #2 (OPEN): negative "carved area"
`destruct()` returned `-1671098.2` for a ~724×52 tunnel that should be ~+37668.
`is_entombed` computes `carved_length = area / (2 * radius)` and compares
`>= dash_distance`; a negative length can never pass, so entomb never fires.

Root cause of the SIGN (CONFIRMED by reading code): `update_bounds_and_area`
stores/returns the shoelace area WITHOUT `absf()`. Clockwise terrain → negative
`old_area` and negative `new_area`; `old_area - new_area` inherits the sign.

Open question (MAGNITUDE): the returned value equals the FULL terrain area, not
the tunnel area — meaning `new_area` likely came back 0 (via `_destruct_child`
case `0:` `queue_free`, or the simplification `<3 vertices` path). Unconfirmed.

## Instrumentation added (temporary, tag `[DEBUG-7f3a]`)
In `DestructiblePolygon2D.gd`:
- `destruct()`: logs `mask_bounds`, `children`, `scale`; per-child
  `old_area/new_area/diff`; final `area_sum` + `empty`.
- `_destruct_child()`: logs `clip_polygons -> N result(s)` and
  `Geometry2D.is_polygon_clockwise(terrain)`.

Ranked hypotheses, each falsified by a specific log line:
1. H2 `new_area = 0` → a child line shows `new_area=0.0`.
2. H1 winding sign → `terrain_clockwise=true` and `diff` ≈ tunnel magnitude.
3. H3 mask/scale mismatch → `mask_bounds` far larger than 724×52, or `scale != 1`.
4. H4 case-2 hole-splitting wrong area → `clip_polygons -> 2 result(s)` with a
   summed `diff` that does not match the tunnel size.

Cleanup once diagnosed: `grep -rn "DEBUG-7f3a" Scripts/` and remove those lines.
