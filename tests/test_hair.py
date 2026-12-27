"""Small synthetic meshes, no game installation or private samples required."""

import textwrap

import numpy as np
import pytest

from blender_runner import run
from thedas_io.hair_uv import classify, describe, file_uvs, repair
from thedas_io.mesh_edits import ordered_rows


def test_reorder_respects_winding_and_multiplicity():
    src = [(0, 1, 2), (2, 1, 3), (2, 1, 3)]
    live = [(1, 3, 2), (1, 3, 2), (1, 2, 0)]
    assert ordered_rows(src, live, range(4)) == live
    assert ordered_rows(src, [(1, 3, 2)] * 3, range(4)) is None
    assert ordered_rows(src, [*live[:2], (0, 2, 1)], range(4)) is None
    assert ordered_rows(src, live[:2], range(4)) is None


def test_welded_cards_match_their_own_source_rows():
    src = [(0, 1, 2), (5, 3, 4)]
    live = [(1, 4, 3), (1, 2, 0)]
    assert ordered_rows(src, live, [0, 1, 2, 4, 3, 1]) == [(5, 3, 4), (1, 2, 0)]
    assert ordered_rows([(0, 1, 2), (3, 4, 5)], [(1, 2, 0), (0, 1, 2)], [0, 1, 2] * 2) is None


def test_classification_separates_mirrors_source_and_file_damage():
    uv = np.array(
        [
            [0.0, 0.0],
            [0.0, 1.0],
            [1.0, 0.0],
            [0.6, 0.5],
            [0.6, 0.5001],
            [0.8, 0.5],
            [0.5, 0.2],
            [0.5, 0.4],
            [0.5, 0.8],
            [0.0, 0.0],
            [1.0, 0.0],
            [1.0, np.inf],
            [0.55, 0.50022],
            [0.65, 0.50010],
            [0.45, 0.50028],
        ]
    )
    faces = np.arange(15).reshape(-1, 3)
    result = classify(uv, faces)
    assert {k: list(v) for k, v in result.items()} == {
        "invalid": [3],
        "already flat": [2],
        "collapsed": [1],
        "flipped": [4],
    }
    out = repair(uv, np.arange(15), faces, np.ones(5, bool))
    np.testing.assert_array_equal(out[6:12], uv[6:12])
    assert describe(classify(out, faces)) == "1 invalid, 1 already flat"
    assert np.all((out[:6] >= 0) & (out[:6] <= 1))


def test_uv_group_stays_connected_and_selected_only():
    uv = np.array([[0.6, 0.5], [0.6, 0.5001], [0.8, 0.5], [0.6, 0.5], [0.6, 0.5001], [0.8, 0.5]])
    faces = np.array([[0, 1, 2], [3, 4, 5]])
    verts = np.array([0, 1, 2, 0, 1, 2])
    np.testing.assert_array_equal(repair(uv, verts, faces, np.array([True, False])), uv)
    fixed = repair(uv, verts, faces, np.ones(2, bool))
    np.testing.assert_array_equal(fixed[:3], fixed[3:])
    assert not describe(classify(fixed, faces))
    np.testing.assert_array_equal(repair(fixed, verts, faces, np.ones(2, bool)), fixed)
    assert uv[1, 1] == 0.5001


def test_v_flips_before_half_conversion():
    uv = np.array([[0.4, 0.9999], [0.4, 1.0], [0.6, 1.0]])
    indices = np.array([[0, 1, 2]])
    assert describe(classify(uv, indices)) == "1 collapsed"
    assert not describe(classify(file_uvs(uv), indices))


@pytest.mark.blender
def test_hair_controls_and_export_roundtrip():
    result = run(
        textwrap.dedent(r"""
        import sys,struct,tempfile
        from pathlib import Path
        sys.path.insert(0,str(Path("src").resolve()))
        import bpy, bmesh
        import thedas_io
        from thedas_io.builders import build_chunk_object
        from thedas_io.export import ITEMS, export_bytes
        from thedas_io.geometry import decode_chunk
        from thedas_io.hair import compare_chunk
        from thedas_io.hair_uv import classify,describe,mesh_uvs
        from thedas_io.msh.description import Mesh, MSHReader, MSHWriter

        def sample():
            # Two triangles with four rows. Tangent W carries a sentinel.
            points=[(0.,0.),(1.,0.),(1.,1.),(0.,1.)]
            vertex=b"".join(struct.pack("<4f2e4e4e",x,y,0,1,x,y,0,0,1,0,1,0,0,-1) for x,y in points)
            index=struct.pack("<6H",0,1,2,0,2,3)
            decls=[{8026:0,8027:off,8028:dt,8029:usage,8030:0}
                   for off,dt,usage in [(0,3,0),(16,15,5),(20,16,3),(28,16,6)]]
            bounds={8017:(0,0,0,1),8018:(1,1,0,1),8019:(.5,.5,0,1)}
            c={2:"HairM2",8000:36,8001:4,8002:6,8020:bounds,8025:decls}
            mesh=Mesh({2:"test",8021:[c],8022:list(vertex),8023:list(index),8032:0})
            return MSHWriter(mesh).write()

        def main():
            thedas_io.register()
            try:
                raw=sample()
                mesh=MSHReader(raw).mesh
                obj=build_chunk_object(bpy.context,mesh,mesh.chunks[0],raw,"test.msh",False)
                data=obj.data
                bpy.ops.object.select_all(action="DESELECT")
                obj.select_set(True)
                bpy.context.view_layer.objects.active=obj
                bpy.context.view_layer.update()
                item=ITEMS["test.msh"]
                assert export_bytes(item)==raw
                for i in range(2):
                    bpy.ops.object.mode_set(mode="EDIT")
                    bm=bmesh.from_edit_mesh(data)
                    bm.faces.index_update()
                    bm.faces.sort(key=lambda face:-face.index)
                    bmesh.update_edit_mesh(data)
                    bpy.ops.object.mode_set(mode="OBJECT")
                    bpy.context.view_layer.update()
                    ordered=export_bytes(item)
                    if i==0:
                        assert ordered==raw.replace(struct.pack("<6H",0,1,2,0,2,3),
                                                    struct.pack("<6H",0,2,3,0,1,2))
                    else:
                        assert ordered==raw
                data.uv_layers[0].data[3].uv.x=.25
                data.update()
                bpy.context.view_layer.update()
                out=export_bytes(item)
                assert out==export_bytes(item)
                post=MSHReader(out).mesh
                decoded=decode_chunk(post,post.chunks[0])
                assert decoded["vert_count"]==5
                assert decoded["triangles"]==[(0,1,2),(4,2,3)]
                assert not compare_chunk(data,post,post.chunks[0])
                with tempfile.TemporaryDirectory() as tmp:
                    bpy.context.scene.thedas_io_export_dir=tmp
                    (Path(tmp)/"test.msh").write_bytes(out)
                    assert bpy.ops.thedas_io.compare_hair()=={"FINISHED"}
                data.vertices[1].co.x+=.125
                data.update()
                bpy.context.view_layer.update()
                assert compare_chunk(data,post,post.chunks[0])
                moved=MSHReader(export_bytes(item)).mesh
                buf=bytes(moved.vertex_data)
                assert struct.unpack_from("<e",buf,moved.chunks[0].cells[8006]+36+34)[0]==-1
                layer=data.uv_layers[0].data
                for i,uv in enumerate([(.6,.5),(.6,.4999),(.8,.5)]):
                    layer[i].uv=uv
                data.update()
                assert bpy.ops.thedas_io.check_hair_uv()=={"FINISHED"}
                assert bpy.ops.thedas_io.select_hair_uv()=={"FINISHED"}
                assert obj.mode=="EDIT" and data.total_face_sel==1
                assert bpy.ops.thedas_io.repair_hair_uv()=={"FINISHED"}
                bpy.ops.object.mode_set(mode="OBJECT")
                uv,_,tri,_=mesh_uvs(data,0)
                assert not describe(classify(uv,tri))
                return True
            finally:
                thedas_io.unregister()
    """)
    )
    assert result


@pytest.mark.blender
def test_cycles_renders_card_opacity_in_the_right_direction():
    observed = run(
        textwrap.dedent(r"""
        import sys, tempfile
        sys.path.insert(0,"src")
        from PIL import Image
        from thedas_io.materials import parse_mao
        from thedas_io.blender_materials import build_material
        import bpy

        def main():
            bpy.ops.wm.read_factory_settings(use_empty=True)
            scene = bpy.context.scene
            scene.render.engine = "CYCLES"
            scene.cycles.samples = 4
            scene.cycles.use_denoising = False
            scene.cycles.device = "CPU"
            scene.render.resolution_x = scene.render.resolution_y = 64
            scene.render.resolution_percentage = 100
            scene.render.film_transparent = True
            scene.render.image_settings.file_format = "PNG"
            scene.render.image_settings.color_mode = "RGBA"
            bpy.ops.object.camera_add(location=(0, 0, 2))
            scene.camera = bpy.context.object
            scene.camera.data.type = "ORTHO"
            scene.camera.data.ortho_scale = 2
            bpy.ops.mesh.primitive_plane_add(size=2)
            card = bpy.context.object
            samples = {}
            with tempfile.TemporaryDirectory() as tmp:
                for packed in (True, False):
                    slot = "mml_tPackedTexture" if packed else "mml_tDiffuse"
                    semantic = "Default" if packed else "AlphaLerpedTint"
                    mao = parse_mao(
                        '<MaterialObject Name="M"><Material Name="HairAlpha.mat"></Material>'
                        f'<DefaultSemantic Name="{semantic}"></DefaultSemantic>'
                        f'<Texture Name="{slot}" ResName="h_0d.dds"></Texture></MaterialObject>')
                    img = bpy.data.images.new("h_0d.dds", 16, 16, alpha=True)
                    img.alpha_mode = "CHANNEL_PACKED"
                    img.colorspace_settings.name = "Non-Color"
                    # Left half transparent, right half opaque.
                    pixels = []
                    for y in range(16):
                        for x in range(16):
                            mask = float(x >= 8)
                            pixels.extend((.5, .1, mask, .5) if packed else (.5, .1, .5, mask))
                    img.pixels = pixels
                    img.update()
                    mat = build_material("Hair", mao, {slot:img})
                    card.data.materials.clear()
                    card.data.materials.append(mat)
                    scene.render.filepath = tmp + "/test.png"
                    bpy.ops.render.render(write_still=True)
                    with Image.open(scene.render.filepath) as output:
                        samples[slot] = [output.getpixel((x,32))[3] for x in (16,48)]
            return samples
    """)
    )
    assert observed == {"mml_tPackedTexture": [0, 255], "mml_tDiffuse": [0, 255]}
