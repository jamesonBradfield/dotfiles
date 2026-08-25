# EditorNode3DGizmoPlugin — key methods for editor plugins

Condensed from the Godot 4.x stable docs. The full class reference is at
`https://docs.godotengine.org/en/stable/classes/class_editornode3dgizmoplugin.html`.

## Lifecycle & registration

```gdscript
# In EditorPlugin._enter_tree():
var gizmo_plugin := YourGizmoPlugin.new()
add_node_3d_gizmo_plugin(gizmo_plugin)

# In EditorPlugin._exit_tree():
remove_node_3d_gizmo_plugin(gizmo_plugin)
```

## Virtual methods you MUST override

| Method | Purpose |
|---|---|
| `_has_gizmo(for_node_3d: Node3D) -> bool` | Return `node is YourNodeClass`. Called whenever a Node3D is added to a scene. |
| `_get_gizmo_name() -> String` | Name in the gizmo visibility menu. |
| `_redraw(gizmo: EditorNode3DGizmo)` | Called every frame when visible. Draw wireframe, handles, collision segments. Start with `gizmo.clear()`. |

## Handle drag (resize)

| Method | Purpose |
|---|---|
| `_get_handle_value(gizmo, handle_id, secondary) -> Variant` | Snapshot at drag start. Used as `restore` in `_commit_handle`. |
| `_set_handle(gizmo, handle_id, secondary, camera, screen_pos)` | Called every drag frame. Cast ray from camera through screen_pos onto a drag plane, compute new value, assign to node property directly (setter gives live feedback). |
| `_commit_handle(gizmo, handle_id, secondary, restore, cancel)` | Called ONCE at drag end. If `cancel`: rewind property ← restore. Else: create `EditorUndoRedoManager` action with `add_do_property` / `add_undo_property`. |
| `_get_handle_name(gizmo, handle_id, secondary) -> String` | Tooltip shown when hovering the handle. |
| `_is_handle_highlighted(gizmo, handle_id, secondary) -> bool` | Return true unless you want some handles to never highlight. |

## Selection and visibility

| Method | Purpose |
|---|---|
| `_is_selectable_when_hidden() -> bool` | Return true so the node can be selected even when the gizmo is hidden. Default false. |
| `_can_be_hidden() -> bool` | Whether the gizmo can be toggled off in the viewport gizmo menu. Default true. |

## Drawing helpers (call inside `_redraw`)

```gdscript
# Wireframe lines
gizmo.add_lines(packed_vector3_array, material, false)

# Drag handles (numbered IDs, shown as colored diamonds)
gizmo.add_handles(positions_packed_vector3, handle_material, PackedInt32Array([1, 2, 3]))

# Collision segments for selection — these are 1D line segments used as
# click targets. IMPORTANT: they only work when the gizmo is ACTIVE
# (node IS selected). For INITIAL selection of an empty Node3D you need
# visible geometry on the node itself (MeshInstance3D child, CSG shape, etc).
gizmo.add_collision_segments(segments_packed_vector3)

# Solid mesh
gizmo.add_mesh(mesh, material, transform)

# Billboard (screen-facing icon)
gizmo.add_unscaled_billboard(material, default_scale)
```

## Material creation (call in `_init`)

```gdscript
func _init() -> void:
    # Simple unshaded color material
    create_material("main", Color(0.2, 0.5, 1.0, 0.8))

    # Handle material (auto-creates selected/editable variants)
    create_handle_material("handle")

    # Or manually add a StandardMaterial3D
    add_material("custom", some_standard_material)
```

## Getting materials in `_redraw`

```gdscript
var mat := get_material("main", gizmo)  # gizmo param = get correct variant
```

## Move detection (translation gizmo)

Godot's built-in translation gizmo has NO `_commit_handle` equivalent. Detect
the end of a move via `_forward_3d_gui_input` in the EditorPlugin:

```gdscript
func _forward_3d_gui_input(viewport_camera: Camera3D, event: InputEvent) -> int:
    if event is InputEventMouseButton \
            and event.button_index == MOUSE_BUTTON_LEFT \
            and not event.is_pressed():
        var sel := EditorInterface.get_selection().get_selected_nodes()
        if sel.size() == 1 and sel[0] is CSGRoom3D:
            (sel[0] as CSGRoom3D)._request_rebuild(true)
    return AFTER_GUI_INPUT_PASS
```

## Pitfalls

- **`add_collision_triangles()` needs a `TriangleMesh`**: the method rejects
  `PackedVector3Array` with "argument 1 should be TriangleMesh". A
  `TriangleMesh` cannot be constructed from GDScript in Godot 4.7 — it has
  no public data-setting methods. For face-level selection, use
  `add_collision_segments` with a denser grid instead, or rely on the
  node's own transparent `MeshInstance3D` child (see SKILL.md selection
  section).

- **Collision segments are thin**: 1D lines are hard to click. For reliable
  viewport selection of LOGICAL (no-geometry) nodes, add an invisible
  `MeshInstance3D` child with a `BoxMesh` sized to the node's bounds.
  The correct material approach is `TRANSPARENCY_ALPHA_SCISSOR` (threshold 0),
  NOT `TRANSPARENCY_ALPHA` (alpha blending causes raycast pass-through).

- **Gizmo activation = node already selected**: gizmo collision segments and
  handles are only active when the node IS selected. They cannot be used for
  INITIAL selection from nothing. Use node geometry for that.

- **_update_shape()** on CSGShape3D/CSGCombiner3D: call via
  `combiner.call("_update_shape")` — the deprecated-but-bound internal.
  `combiner.update_shape()` does not exist in 4.7.stable.
