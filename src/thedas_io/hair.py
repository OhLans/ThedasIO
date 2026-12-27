"""Non-destructive checks and opt-in UV repairs for hair cards."""

from __future__ import annotations

import struct
from pathlib import Path
from typing import Any, ClassVar

import bpy
import numpy as np

from .export import ITEMS, _evaluated_mesh
from .geometry import chunk_blob, decode_chunk, uv_pairs
from .hair_uv import classify, describe, file_uvs, mesh_uvs, repair
from .msh.description import MSHReader


def compare_chunk(data: Any, model: Any, chunk: Any) -> list[str]:
    """Compare by face and corner so welding/splitting cannot mask an edit."""
    decoded = decode_chunk(model, chunk)
    if any(len(p.vertices) != 3 for p in data.polygons):
        return ["Triangulate the working copy before comparing face order"]
    if len(data.polygons) != len(decoded["triangles"]):
        return [
            f"Face count differs ({len(data.polygons)} live, {len(decoded['triangles'])} exported)"
        ]
    layers = uv_pairs(chunk, chunk_blob(model, chunk))
    if not layers or len(data.uv_layers) < len(layers):
        return ["UV layer missing from the mesh or file"]
    faces = np.asarray(decoded["triangles"], dtype=int).reshape(-1, 3)
    if not len(faces):
        return ["Empty chunk"]
    notes = []
    for layer, decl, _ in layers:
        uv, verts, loops, _ = mesh_uvs(data, layer)
        if layer == 0:
            live = np.array([v.co[:] for v in data.vertices])[verts[loops]]
            post = np.asarray(decoded["positions"])[faces]
            mismatched = np.count_nonzero(
                ~np.isclose(live, post, rtol=0, atol=1e-6).all(axis=(1, 2))
            )
            if mismatched:
                notes.append(f"{mismatched} faces differ in position or order")
        dtype = np.float16 if decl.dtype in (15, 16) else np.float32
        with np.errstate(over="ignore"):
            expected = uv[loops].astype(dtype)
        actual = file_uvs(np.asarray(decoded["uvs"][layer]))[faces]
        mismatch = np.count_nonzero((expected != actual).any(axis=2))
        if mismatch:
            notes.append(f"UV {layer} differs on {mismatch} corners")
        if dtype == np.float16:
            issues = describe(classify(uv, loops))
            if issues:
                notes.append(f"UV {layer} at export precision — {issues}")
    return notes


def _exported_chunk(scene: Any, obj: Any) -> tuple[Path, Any, Any]:
    if not scene.thedas_io_export_dir.strip():
        raise ValueError("Choose an export directory first")
    for item in ITEMS.values():
        if item.get("kind") != "msh":
            continue
        for pair in item.get("objects", []):
            if not isinstance(pair, (tuple, list)) or len(pair) != 2 or pair[0] != obj:
                continue
            index = next((i for i, c in enumerate(item["model"].chunks) if c is pair[1]), None)
            if index is None:
                continue
            name = (item.get("as") or "").strip() or item["file"]
            path = Path(bpy.path.abspath(scene.thedas_io_export_dir)) / Path(name).name
            model = MSHReader(path.read_bytes()).mesh
            if index >= len(model.chunks) or model.chunks[index].name != pair[1].name:
                raise ValueError("Chunk changed or missing in the exported MSH")
            return path, model, model.chunks[index]
    raise ValueError("Select a mesh imported by ThedasIO in this session")


class THEDAS_IO_OT_compare_hair(bpy.types.Operator):
    bl_idname = "thedas_io.compare_hair"
    bl_label = "Compare exported MSH"
    bl_description = "Read the last export from disk and check face order, positions and packed UVs of the active chunk"

    @classmethod
    def poll(cls, context: Any) -> bool:
        return context.mode == "OBJECT" and getattr(context.active_object, "type", None) == "MESH"

    def execute(self: Any, context: Any) -> set:
        obj = context.active_object
        try:
            path, model, chunk = _exported_chunk(context.scene, obj)
            data = _evaluated_mesh(obj)
            if data is None:
                raise ValueError("No evaluated mesh available")
            notes = compare_chunk(data, model, chunk)
        except (
            ValueError,
            RuntimeError,
            OSError,
            IndexError,
            KeyError,
            struct.error,
            ReferenceError,
        ) as e:
            self.report({"WARNING"}, str(e))
            return {"CANCELLED"}
        if notes:
            self.report({"WARNING"}, f"{path.name} — " + ", ".join(notes))
        else:
            self.report(
                {"INFO"}, f"{path.name} — position and UV sequence matches the active chunk"
            )
        return {"FINISHED"}


def _has_uv(context: Any) -> bool:
    obj = context.active_object
    return (
        getattr(obj, "type", None) == "MESH"
        and obj.data.uv_layers.active is not None
        and (
            context.mode == "OBJECT"
            or (context.mode == "EDIT_MESH" and len(context.objects_in_mode) == 1)
        )
    )


def _read_active(obj: Any) -> tuple:
    if obj.mode == "EDIT":
        # Edit meshes expose no UV layer data through RNA. Snapshot the
        # updated cage, keeping polygon/loop order and selection intact.
        obj.update_from_editmode()
        snapshot = obj.data.copy()
        try:
            return mesh_uvs(snapshot, snapshot.uv_layers.active_index)
        finally:
            bpy.data.meshes.remove(snapshot)
    return mesh_uvs(obj.data, obj.data.uv_layers.active_index)


class THEDAS_IO_OT_check_hair_uv(bpy.types.Operator):
    bl_idname = "thedas_io.check_hair_uv"
    bl_label = "Check FP16 UVs"
    bl_description = "Simulate DAO half precision on the active UV map, before modifiers"

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _has_uv(context)

    def execute(self: Any, context: Any) -> set:
        uv, _, tris, _ = _read_active(context.active_object)
        issues = describe(classify(uv, tris))
        self.report(
            {"WARNING"} if issues else {"INFO"},
            issues or "No flat, invalid or flipped UV triangles at FP16",
        )
        return {"FINISHED"}


class THEDAS_IO_OT_select_hair_uv(bpy.types.Operator):
    bl_idname = "thedas_io.select_hair_uv"
    bl_label = "Select risky faces"
    bl_description = (
        "Select visible polygons with invalid, flat, collapsed or flipped UV triangles in Edit Mode"
    )
    bl_options: ClassVar[set[str]] = {"REGISTER", "UNDO"}  # type: ignore

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _has_uv(context)

    def execute(self: Any, context: Any) -> set:
        import bmesh

        obj = context.active_object
        uv, _, tris, polys = _read_active(obj)
        issues = classify(uv, tris)
        risky = set(polys[np.concatenate(list(issues.values()))].tolist())
        if not risky:
            self.report({"INFO"}, "No risky UV faces")
            return {"CANCELLED"}
        if obj.mode != "EDIT":
            if sum(o.type == "MESH" for o in context.selected_objects) > 1:
                self.report({"WARNING"}, "Select only one mesh before entering Edit Mode")
                return {"CANCELLED"}
            bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_mode(type="FACE")
        bpy.ops.mesh.select_all(action="DESELECT")
        bm = bmesh.from_edit_mesh(obj.data)
        bm.faces.index_update()
        shown = 0
        for face in bm.faces:
            if face.index in risky and not face.hide:
                face.select_set(True)
                shown += 1
        bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=False)
        self.report({"INFO"}, f"Selected {shown} of {len(risky)} risky faces — {describe(issues)}")
        return {"FINISHED"}


class THEDAS_IO_OT_repair_hair_uv(bpy.types.Operator):
    bl_idname = "thedas_io.repair_hair_uv"
    bl_label = "Repair FP16 rounding"
    bl_description = "Adjust the active map only where packing would collapse or flip a triangle. Edit Mode limits changes to selected faces. Object Mode checks the entire mesh"
    bl_options: ClassVar[set[str]] = {"REGISTER", "UNDO"}  # type: ignore

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _has_uv(context)

    def execute(self: Any, context: Any) -> set:
        obj = context.active_object
        data = obj.data
        if data.users > 1 or not data.is_editable:
            self.report({"WARNING"}, "Use a single-user editable copy of this mesh")
            return {"CANCELLED"}
        uv, verts, tris, polys = _read_active(obj)
        edit = obj.mode == "EDIT"
        allowed = np.ones(len(tris), dtype=bool)
        if edit:
            allowed = np.asarray([p.select and not p.hide for p in data.polygons], dtype=bool)[
                polys
            ]
            if not allowed.any():
                self.report({"WARNING"}, "Select faces to repair in Edit Mode")
                return {"CANCELLED"}
        out = repair(uv, verts, tris, allowed)
        changed = np.flatnonzero(np.any(out != uv, axis=1) & np.isfinite(uv).all(axis=1))
        if not len(changed):
            self.report({"INFO"}, "No safe rounding adjustment in scope")
            return {"CANCELLED"}
        layer = data.uv_layers.active
        values = file_uvs(out)
        if edit:
            import bmesh

            bm = bmesh.from_edit_mesh(data)
            bm.faces.ensure_lookup_table()
            channel = bm.loops.layers.uv[layer.name]
            touched = set(changed.tolist())
            for p in data.polygons:
                for loop, li in zip(bm.faces[p.index].loops, p.loop_indices):
                    if li in touched:
                        loop[channel].uv = values[li]
            bmesh.update_edit_mesh(data, loop_triangles=False, destructive=False)
        else:
            for li in changed.tolist():
                layer.data[li].uv = values[li]
            data.update()
        now, _, current, _ = _read_active(obj)
        remaining = describe(classify(now, current))
        self.report(
            {"WARNING"} if remaining else {"INFO"},
            f"Adjusted {len(changed)} UV corners. Remaining on map — {remaining or 'none'}",
        )
        return {"FINISHED"}


class THEDAS_IO_PT_hair(bpy.types.Panel):
    bl_label = "Hair Export"
    bl_idname = "THEDAS_IO_PT_hair"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "ThedasIO"
    bl_parent_id = "THEDAS_IO_PT_export"
    bl_options: ClassVar[set[str]] = {"DEFAULT_CLOSED"}  # type: ignore

    def draw(self: Any, context: Any) -> None:
        layout = self.layout
        scene = context.scene
        layout.prop(scene, "thedas_io_weld", text="Weld seams on next import")
        layout.prop(scene, "thedas_io_keep_hair_frames", text="Keep hair normals and tangents")
        layout.label(text="Active UV map • before modifiers")
        layout.operator("thedas_io.check_hair_uv")
        layout.operator("thedas_io.select_hair_uv")
        layout.operator(
            "thedas_io.repair_hair_uv",
            text="Repair selected faces"
            if context.mode == "EDIT_MESH"
            else "Repair rounding on mesh",
        )
        layout.separator()
        layout.operator("thedas_io.compare_hair")
