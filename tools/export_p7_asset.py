"""Export a lightweight semantic GLB of the XPeng P7 (E29) from the sibling Blender project.

Run from the Julongwan root without modifying the source .blend file:
  "C:\\Program Files\\Blender Foundation\\Blender 5.3\\blender.exe" -b ^
    "D:\\Code-4070-Tail\\261128-【3D】小鹏P7\\model\\P7-E29.blend" ^
    --python-exit-code 1 -P tools\\export_p7_asset.py -- --wheels cross
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Matrix

ROOT = Path(__file__).resolve().parents[1]
OUT_PATH = ROOT / "web" / "assets" / "xpeng-p7-e29.glb"
WHEEL_STYLES = ("stock", "cross")

MATERIAL_BUCKETS = {
    "01 · E29 | multicoat body paint": "p7_body_paint",
    "02 · Solar glazing | smoke": "p7_glass",
    "03 · Side glazing | smoked graphite": "p7_glass",
    "04 · Panoramic roof | dark blue": "p7_glass",
    "26 · Hatch privacy glazing": "p7_glass",
    "17 · DRL | daylight": "p7_lamp_front",
    "18 · Matrix elements": "p7_lamp_front",
    "19 · Tail light | ruby": "p7_lamp_rear",
    "24 · Taillamp | passive ruby lens": "p7_lamp_rear",
    "07 · Carbon black rubber": "p7_rubber",
    "08 · Raised tire lettering compound": "p7_rubber",
    "Wheel | pearl white machined face": "p7_wheel_white",
    "11 · Forged wheel | anthracite": "p7_wheel_dark",
    "Wheel | silver root facets": "p7_alloy",
    "10 · Diamond cut alloy": "p7_alloy",
    "20 · Brushed bright emblem": "p7_alloy",
    "09 · Silvered mirror": "p7_alloy",
    "14 · Performance orange": "p7_caliper",
    "05 · Satin graphite": "p7_trim",
    "06 · Panel lines and seals": "p7_trim",
    "12 · Grey cast iron": "p7_trim",
    "15 · Black chrome": "p7_trim",
    "16 · Optical smoked lens": "p7_trim",
    "23 · Glazing | enamel frit": "p7_trim",
    "25 · Tailgate | dark titanium": "p7_trim",
    "21 · Cabin | mineral grey": "p7_cabin",
    "22 · Centre display": "p7_cabin",
}

BUCKET_STYLES = {
    "p7_body_paint": {"color": (0.019, 0.108, 0.126, 1.0), "metallic": 0.84, "roughness": 0.24, "alpha": 1.0},
    "p7_glass": {"color": (0.075, 0.110, 0.145, 1.0), "metallic": 0.05, "roughness": 0.08, "alpha": 0.56},
    "p7_lamp_front": {"color": (0.94, 0.96, 1.0, 1.0), "metallic": 0.0, "roughness": 0.18, "alpha": 1.0},
    "p7_lamp_rear": {"color": (0.78, 0.06, 0.08, 1.0), "metallic": 0.0, "roughness": 0.2, "alpha": 1.0},
    "p7_rubber": {"color": (0.04, 0.042, 0.048, 1.0), "metallic": 0.0, "roughness": 0.82, "alpha": 1.0},
    "p7_wheel_white": {"color": (0.86, 0.88, 0.90, 1.0), "metallic": 0.25, "roughness": 0.26, "alpha": 1.0},
    "p7_wheel_dark": {"color": (0.015, 0.018, 0.022, 1.0), "metallic": 0.72, "roughness": 0.25, "alpha": 1.0},
    "p7_alloy": {"color": (0.58, 0.61, 0.65, 1.0), "metallic": 0.86, "roughness": 0.28, "alpha": 1.0},
    "p7_caliper": {"color": (0.86, 0.24, 0.03, 1.0), "metallic": 0.25, "roughness": 0.34, "alpha": 1.0},
    "p7_trim": {"color": (0.08, 0.085, 0.095, 1.0), "metallic": 0.32, "roughness": 0.42, "alpha": 1.0},
    "p7_cabin": {"color": (0.14, 0.15, 0.17, 1.0), "metallic": 0.0, "roughness": 0.78, "alpha": 1.0},
}

DECIMATE_RATIOS = {
    "p7_body_paint": 0.28,
    "p7_trim": 0.35,
    "p7_wheel_dark": 0.50,
    "p7_alloy": 0.45,
    "p7_glass": 0.25,
    "p7_rubber": 0.22,
    "p7_lamp_rear": 0.45,
    "p7_cabin": 0.50,
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Export semantic XPeng P7 (E29) GLB")
    parser.add_argument("--wheels", choices=WHEEL_STYLES, default="cross")
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    return parser.parse_args(argv)


def make_material(name: str, spec: dict) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = spec["color"]
        bsdf.inputs["Metallic"].default_value = spec["metallic"]
        bsdf.inputs["Roughness"].default_value = spec["roughness"]
        bsdf.inputs["Alpha"].default_value = spec["alpha"]
    if spec["alpha"] < 1.0:
        mat.blend_method = "BLEND"
    return mat


def main() -> None:
    args = parse_args()
    wheel_style = args.wheels

    src_col = bpy.data.collections.get("P7 · E29")
    if src_col is None:
        raise RuntimeError("Missing 'P7 · E29' collection in source .blend")

    scene = bpy.context.scene
    if "轮毂样式" in scene:
        scene["轮毂样式"] = WHEEL_STYLES.index(wheel_style)
        scene.update_tag()
        bpy.context.view_layer.update()
    graph = bpy.context.evaluated_depsgraph_get()
    rot_z = Matrix.Rotation(math.pi / 2.0, 4, "Z")

    bucket_bms = {name: bmesh.new() for name in BUCKET_STYLES}
    unmapped_materials: set[str] = set()

    src_objs = [obj for obj in list(src_col.all_objects) if obj.type in ("MESH", "CURVE")]

    for obj in src_objs:
        evaluated = obj.evaluated_get(graph)
        if evaluated.hide_render:
            continue
        obj_wheel_style = obj.get("wheel_style")
        if obj_wheel_style and obj_wheel_style != wheel_style:
            continue
        mesh = evaluated.to_mesh()
        try:
            if not mesh.polygons:
                continue
            mats = list(mesh.materials)
            world_mat = rot_z @ evaluated.matrix_world

            by_bucket: dict[str, list[int]] = {}
            for poly in mesh.polygons:
                mat = mats[poly.material_index] if poly.material_index < len(mats) else None
                mat_name = mat.name if mat else ""
                bucket = MATERIAL_BUCKETS.get(mat_name)
                if bucket:
                    by_bucket.setdefault(bucket, []).append(poly.index)
                elif mat_name:
                    unmapped_materials.add(mat_name)

            if not by_bucket:
                continue

            sharp_edges = set()
            for e in mesh.edges:
                if e.use_edge_sharp:
                    a, b = e.vertices
                    sharp_edges.add((a, b) if a < b else (b, a))

            verts_world = [world_mat @ v.co for v in mesh.vertices]
            for bucket, keep_indices in by_bucket.items():
                bm_dst = bucket_bms[bucket]
                used: dict[int, bmesh.types.BMVert] = {}
                for pi in keep_indices:
                    poly = mesh.polygons[pi]
                    fverts = []
                    for vi in poly.vertices:
                        bv = used.get(vi)
                        if bv is None:
                            bv = bm_dst.verts.new(verts_world[vi])
                            used[vi] = bv
                        fverts.append(bv)
                    try:
                        bf = bm_dst.faces.new(fverts)
                        bf.smooth = poly.use_smooth
                        bf.material_index = 0
                    except ValueError:
                        pass
                if sharp_edges:
                    for edge_key in sharp_edges:
                        va, vb = used.get(edge_key[0]), used.get(edge_key[1])
                        if va is not None and vb is not None:
                            be = bm_dst.edges.get((va, vb))
                            if be is not None:
                                be.smooth = False
        finally:
            evaluated.to_mesh_clear()

    export_col = bpy.data.collections.new("Export · P7")
    scene.collection.children.link(export_col)

    created_objs: list[bpy.types.Object] = []
    min_co = [math.inf, math.inf, math.inf]
    max_co = [-math.inf, -math.inf, -math.inf]

    for bucket, bm in bucket_bms.items():
        if not bm.faces:
            bm.free()
            continue
        for uv_layer in list(bm.loops.layers.uv.values()):
            bm.loops.layers.uv.remove(uv_layer)
        me = bpy.data.meshes.new(bucket)
        bm.to_mesh(me)
        bm.free()

        mat = make_material(bucket, BUCKET_STYLES[bucket])
        me.materials.append(mat)
        obj = bpy.data.objects.new(bucket, me)
        export_col.objects.link(obj)
        created_objs.append(obj)

        if len(me.polygons) > 2500 and bucket in DECIMATE_RATIOS:
            mod = obj.modifiers.new(name="Decimate", type="DECIMATE")
            mod.decimate_type = "COLLAPSE"
            mod.ratio = DECIMATE_RATIOS[bucket]
            mod.use_collapse_triangulate = True
            bpy.context.view_layer.objects.active = obj
            bpy.ops.object.select_all(action="DESELECT")
            obj.select_set(True)
            bpy.ops.object.modifier_apply(modifier=mod.name)

        for v in obj.data.vertices:
            for i in range(3):
                if v.co[i] < min_co[i]:
                    min_co[i] = v.co[i]
                if v.co[i] > max_co[i]:
                    max_co[i] = v.co[i]

    if not created_objs:
        raise RuntimeError("No geometry collected for export")

    shift_x = -(min_co[0] + max_co[0]) / 2.0
    shift_y = -(min_co[1] + max_co[1]) / 2.0
    shift_z = -min_co[2]

    total_tris = 0
    for obj in created_objs:
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        bmesh.ops.translate(bm, verts=bm.verts, vec=(shift_x, shift_y, shift_z))
        bmesh.ops.triangulate(bm, faces=bm.faces[:])
        bm.normal_update()
        bm.to_mesh(obj.data)
        bm.free()
        obj.data.update()
        total_tris += len(obj.data.polygons)

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.object.select_all(action="DESELECT")
    for obj in created_objs:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = created_objs[0]

    bpy.ops.export_scene.gltf(
        filepath=str(OUT_PATH),
        export_format="GLB",
        use_selection=True,
        export_materials="EXPORT",
        export_normals=True,
        export_texcoords=False,
        export_yup=True,
    )

    if unmapped_materials:
        print(f"WARNING unmapped materials: {sorted(unmapped_materials)}")
    size_kb = OUT_PATH.stat().st_size / 1024.0
    dim = [round(max_co[i] - min_co[i], 3) for i in range(3)]
    print(
        f"Exported {OUT_PATH} ({size_kb:.1f} KB), wheels={wheel_style}, "
        f"objects={len(created_objs)}, tris={total_tris}, size_bl={dim}"
    )
    for obj in created_objs:
        print(f"  - {obj.name}: {len(obj.data.polygons)} tris")


if __name__ == "__main__":
    main()
