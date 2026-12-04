# -*- coding: utf-8 -*-
"""Blender 5.1.1 procedural hero prop modeling, PBR shading, FBX export,
and 360-degree turntable render for the dcc-mcp-unreal + dcc-cua showcase.
"""

import math
import os
import time

import bmesh
import bpy
from mathutils import Vector

# Portable default: a "showcase_out" folder next to this script. Override with
# SHOWCASE_OUT_DIR to write pipeline artifacts elsewhere. No machine-specific path.
OUT_DIR = os.environ.get(
    "SHOWCASE_OUT_DIR",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "showcase_out"),
)
BLENDER_FRAMES_DIR = os.path.join(OUT_DIR, "blender_frames")
FBX_PATH = os.path.join(OUT_DIR, "arcane_lantern.fbx")
os.makedirs(BLENDER_FRAMES_DIR, exist_ok=True)


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def make_material(name, base_color, metallic=0.0, roughness=0.4, emission=None, emission_strength=0.0):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    bsdf = nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*base_color, 1.0)
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    if emission is not None and emission_strength > 0.0:
        if "Emission Color" in bsdf.inputs:
            bsdf.inputs["Emission Color"].default_value = (*emission, 1.0)
        if "Emission Strength" in bsdf.inputs:
            bsdf.inputs["Emission Strength"].default_value = emission_strength
    return mat


def add_bevel(obj, width=0.02, segments=2):
    mod = obj.modifiers.new(name="Bevel", type="BEVEL")
    mod.width = width
    mod.segments = segments
    mod.limit_method = "ANGLE"


def set_smooth(obj):
    if obj.type == "MESH" and obj.data:
        for poly in obj.data.polygons:
            poly.use_smooth = True


def build_arcane_lantern():
    t0 = time.perf_counter()

    mat_dark = make_material("M_ObsidianMetal", (0.09, 0.11, 0.14), metallic=0.88, roughness=0.28)
    mat_brass = make_material("M_BrushedBrass", (0.82, 0.62, 0.28), metallic=0.95, roughness=0.22)
    mat_core = make_material(
        "M_ArcaneCore",
        (0.08, 0.85, 1.0),
        metallic=0.1,
        roughness=0.08,
        emission=(0.12, 0.88, 1.0),
        emission_strength=8.5,
    )
    mat_accent = make_material(
        "M_EmissiveTrim",
        (1.0, 0.48, 0.12),
        metallic=0.2,
        roughness=0.18,
        emission=(1.0, 0.45, 0.1),
        emission_strength=4.5,
    )

    root = bpy.data.objects.new("ArcaneLantern_Root", None)
    bpy.context.collection.objects.link(root)
    parts = []

    def link_part(obj, mat):
        obj.parent = root
        obj.data.materials.append(mat)
        parts.append(obj)
        return obj

    # 1. Stepped octagonal pedestal base
    bpy.ops.mesh.primitive_cylinder_add(vertices=8, radius=0.68, depth=0.18, location=(0, 0, 0.09))
    base1 = bpy.context.active_object
    base1.name = "Lantern_BaseLower"
    add_bevel(base1, 0.025, 2)
    link_part(base1, mat_dark)

    bpy.ops.mesh.primitive_cylinder_add(vertices=8, radius=0.52, depth=0.14, location=(0, 0, 0.24))
    base2 = bpy.context.active_object
    base2.name = "Lantern_BaseUpper"
    add_bevel(base2, 0.02, 2)
    link_part(base2, mat_brass)

    # 2. Glowing lower collar ring
    bpy.ops.mesh.primitive_torus_add(
        major_radius=0.42, minor_radius=0.028, major_segments=32, minor_segments=12, location=(0, 0, 0.34)
    )
    collar = bpy.context.active_object
    collar.name = "Lantern_GlowCollar"
    set_smooth(collar)
    link_part(collar, mat_accent)

    # 3. Faceted floating energy crystal core (octahedron-like elongated diamond)
    mesh_core = bpy.data.meshes.new("Lantern_CrystalCore_Mesh")
    bm = bmesh.new()
    top_v = bm.verts.new((0, 0, 1.48))
    bot_v = bm.verts.new((0, 0, 0.56))
    mid_ring = []
    for i in range(6):
        ang = i * (2.0 * math.pi / 6.0)
        mid_ring.append(bm.verts.new((0.26 * math.cos(ang), 0.26 * math.sin(ang), 1.02)))
    for i in range(6):
        v1 = mid_ring[i]
        v2 = mid_ring[(i + 1) % 6]
        bm.faces.new((top_v, v1, v2))
        bm.faces.new((bot_v, v2, v1))
    bm.to_mesh(mesh_core)
    bm.free()
    core_obj = bpy.data.objects.new("Lantern_CrystalCore", mesh_core)
    bpy.context.collection.objects.link(core_obj)
    link_part(core_obj, mat_core)

    # 4. Two tilted orbital brass containment rings
    for idx, (maj, rot_euler) in enumerate(
        [
            (0.46, (math.radians(65), math.radians(22), 0)),
            (0.54, (math.radians(-58), math.radians(38), math.radians(30))),
        ]
    ):
        bpy.ops.mesh.primitive_torus_add(
            major_radius=maj, minor_radius=0.024, major_segments=48, minor_segments=12, location=(0, 0, 1.02)
        )
        ring = bpy.context.active_object
        ring.name = f"Lantern_OrbitalRing_{idx + 1}"
        ring.rotation_euler = rot_euler
        set_smooth(ring)
        link_part(ring, mat_brass)

    # 5. Four armored frame struts
    for i in range(4):
        ang = i * (math.pi / 2.0) + math.pi / 4.0
        r = 0.50
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(r * math.cos(ang), r * math.sin(ang), 1.02))
        strut = bpy.context.active_object
        strut.name = f"Lantern_Strut_{i + 1}"
        strut.scale = (0.055, 0.085, 1.44)
        strut.rotation_euler = (0, 0, ang)
        bpy.ops.object.transform_apply(scale=True)
        add_bevel(strut, 0.012, 2)
        link_part(strut, mat_dark)

    # 6. Top crown cap & finial spire
    bpy.ops.mesh.primitive_cylinder_add(vertices=8, radius=0.58, depth=0.14, location=(0, 0, 1.76))
    crown1 = bpy.context.active_object
    crown1.name = "Lantern_CrownBase"
    add_bevel(crown1, 0.02, 2)
    link_part(crown1, mat_dark)

    bpy.ops.mesh.primitive_cone_add(vertices=8, radius1=0.42, radius2=0.06, depth=0.34, location=(0, 0, 2.00))
    crown2 = bpy.context.active_object
    crown2.name = "Lantern_CrownSpire"
    add_bevel(crown2, 0.015, 2)
    link_part(crown2, mat_brass)

    # Apply modifiers before FBX export so UE receives clean triangulated/beveled meshes
    bpy.ops.object.select_all(action="DESELECT")
    for obj in parts:
        bpy.context.view_layer.objects.active = obj
        for mod in list(obj.modifiers):
            try:
                bpy.ops.object.modifier_apply(modifier=mod.name)
            except RuntimeError as exc:
                # Surface the failure instead of silently shipping an unapplied modifier.
                print(f"WARNING: could not apply modifier {mod.name!r} on {obj.name!r}: {exc}")

    model_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    # Export clean FBX (Blender meters -> Unreal centimeters via apply_unit_scale)
    t_exp = time.perf_counter()
    bpy.ops.object.select_all(action="DESELECT")
    root.select_set(True)
    for obj in parts:
        obj.select_set(True)
    bpy.ops.export_scene.fbx(
        filepath=FBX_PATH,
        use_selection=True,
        global_scale=1.0,
        apply_unit_scale=True,
        bake_space_transform=True,
        object_types={"MESH", "EMPTY"},
        use_mesh_modifiers=True,
        mesh_smooth_type="FACE",
        path_mode="COPY",
    )
    export_ms = round((time.perf_counter() - t_exp) * 1000.0, 2)
    return root, parts, model_ms, export_ms


def setup_studio_and_render(root, num_frames=16):
    scene = bpy.context.scene
    # Use EEVEE Next (or BLENDER_EEVEE) for fast high-craft studio preview.
    # Record the engine actually selected so reported timings are reproducible.
    selected_engine = None
    for eng in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE", "BLENDER_WORKBENCH"):
        try:
            scene.render.engine = eng
            selected_engine = scene.render.engine
            break
        except (TypeError, ValueError):
            continue
    if selected_engine is None:
        raise RuntimeError("No supported EEVEE/Workbench render engine available in this Blender build")
    print(f"BLENDER_SHOWCASE_ENGINE: {selected_engine}")

    scene.render.resolution_x = 640
    scene.render.resolution_y = 720
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"

    # Dark studio world
    world = bpy.data.worlds.new("StudioWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.025, 0.032, 0.048, 1.0)
        bg.inputs["Strength"].default_value = 0.8

    # Studio pedestal floor
    bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=1.8, depth=0.1, location=(0, 0, -0.05))
    floor = bpy.context.active_object
    floor.data.materials.append(make_material("M_StudioFloor", (0.06, 0.07, 0.09), metallic=0.15, roughness=0.35))

    # 3-Point studio lighting (Warm Key, Cool Rim, Soft Fill)
    def add_area_light(name, loc, target, energy, color, size=2.0):
        ldata = bpy.data.lights.new(name=name, type="AREA")
        ldata.energy = energy
        ldata.color = color
        ldata.size = size
        lobj = bpy.data.objects.new(name=name, object_data=ldata)
        bpy.context.collection.objects.link(lobj)
        lobj.location = loc
        direction = Vector(target) - Vector(loc)
        lobj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
        return lobj

    add_area_light("KeyLight", (3.2, -2.6, 3.0), (0, 0, 1.0), 260.0, (1.0, 0.90, 0.78), 2.2)
    add_area_light("RimLight", (-2.8, 2.8, 2.6), (0, 0, 1.0), 220.0, (0.35, 0.78, 1.0), 1.8)
    add_area_light("FillLight", (-2.6, -2.0, 1.4), (0, 0, 1.0), 85.0, (0.72, 0.82, 1.0), 3.0)

    # Camera framed on the hero prop
    cam_data = bpy.data.cameras.new("ShowcaseCam")
    cam_data.lens = 50
    cam_obj = bpy.data.objects.new("ShowcaseCam", cam_data)
    bpy.context.collection.objects.link(cam_obj)
    cam_obj.location = (0.0, -3.55, 1.45)
    cam_obj.rotation_euler = (Vector((0.0, 0.0, 1.02)) - cam_obj.location).to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam_obj

    t0 = time.perf_counter()
    for i in range(num_frames):
        root.rotation_euler = (0.0, 0.0, (2.0 * math.pi * i) / num_frames)
        scene.render.filepath = os.path.join(BLENDER_FRAMES_DIR, f"blender_{i:02d}.png")
        bpy.ops.render.render(write_still=True)
    render_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return render_ms


def main():
    clear_scene()
    root, parts, model_ms, export_ms = build_arcane_lantern()
    render_ms = setup_studio_and_render(root, num_frames=16)
    print(
        f"BLENDER_SHOWCASE_PASS: parts={len(parts)} model_ms={model_ms} "
        f"export_ms={export_ms} render_16f_ms={render_ms} fbx_bytes={os.path.getsize(FBX_PATH)}"
    )


if __name__ == "__main__":
    main()
