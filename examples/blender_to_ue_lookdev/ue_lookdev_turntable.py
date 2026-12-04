# -*- coding: utf-8 -*-
"""Unreal Engine 5.7.4 LookDev Studio Showcase Script:
1. Creates a fresh LookDev level (/Game/Showcase/LookDev_ArcaneLantern).
2. Imports `arcane_lantern.fbx` exported from Blender 5.1.1 (combined mesh + materials).
3. Builds a PBR LookDev Studio stage (dark pedestal, 3-point studio lighting:
   Warm Key, Cool Cyan Rim, Soft Fill, Skylight, and Hero Prop Emissive Accent).
4. Authors a 120-frame Level Sequence turntable animation (`Seq_LookDev_Turntable`).
5. Captures 16 crisp 640x720 PBR turntable frames via SceneCapture2D +
   RenderingLibrary.export_render_target (works cleanly under -RenderOffScreen).
"""

import json
import os
import time

import unreal

# Portable default: a "showcase_out" folder next to this script. Override with
# SHOWCASE_OUT_DIR to point at the FBX exported by blender_model_prop.py.
# No machine-specific path is embedded.
OUT_DIR = os.environ.get(
    "SHOWCASE_OUT_DIR",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "showcase_out"),
)
FBX_PATH = os.path.join(OUT_DIR, "arcane_lantern.fbx")
UE_FRAMES_DIR = os.path.join(OUT_DIR, "ue_frames")
METRICS_PATH = os.path.join(OUT_DIR, "ue57_lookdev_metrics.json")
os.makedirs(UE_FRAMES_DIR, exist_ok=True)


def import_blender_fbx(fbx_path, dest_path="/Game/Showcase/Props"):
    t0 = time.perf_counter()
    task = unreal.AssetImportTask()
    task.filename = fbx_path
    task.destination_path = dest_path
    task.destination_name = "SM_ArcaneLantern"
    task.automated = True
    task.replace_existing = True
    task.save = False

    options = unreal.FbxImportUI()
    options.import_mesh = True
    options.import_materials = True
    options.import_textures = False
    options.import_as_skeletal = False
    options.static_mesh_import_data.combine_meshes = True
    options.static_mesh_import_data.auto_generate_collision = False
    options.static_mesh_import_data.import_uniform_scale = 1.0
    task.options = options

    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    mesh = None
    for path in list(task.imported_object_paths or []):
        obj = unreal.EditorAssetLibrary.load_asset(path)
        if isinstance(obj, unreal.StaticMesh):
            mesh = obj
            break
    if mesh is None:
        raise RuntimeError(
            f"FBX import produced no StaticMesh from {fbx_path}; "
            "refusing to fall back to a stale SM_ArcaneLantern asset"
        )
    return mesh, elapsed_ms


def build_emissive_lookdev_material(name, base_rgb, metallic, roughness, emissive_rgb=None, emissive_boost=0.0):
    pkg = "/Game/Showcase/Materials"
    full = f"{pkg}/{name}"
    if unreal.EditorAssetLibrary.does_asset_exist(full):
        return unreal.EditorAssetLibrary.load_asset(full)

    asset_tools = unreal.AssetToolsHelpers.get_asset_tools()
    mat = asset_tools.create_asset(name, pkg, unreal.Material, unreal.MaterialFactoryNew())
    mel = unreal.MaterialEditingLibrary

    c_base = mel.create_material_expression(mat, unreal.MaterialExpressionConstant3Vector, -300, -150)
    c_base.constant = unreal.LinearColor(base_rgb[0], base_rgb[1], base_rgb[2], 1.0)
    mel.connect_material_property(c_base, "", unreal.MaterialProperty.MP_BASE_COLOR)

    c_met = mel.create_material_expression(mat, unreal.MaterialExpressionConstant, -300, 0)
    c_met.r = metallic
    mel.connect_material_property(c_met, "", unreal.MaterialProperty.MP_METALLIC)

    c_rough = mel.create_material_expression(mat, unreal.MaterialExpressionConstant, -300, 100)
    c_rough.r = roughness
    mel.connect_material_property(c_rough, "", unreal.MaterialProperty.MP_ROUGHNESS)

    if emissive_rgb is not None and emissive_boost > 0.0:
        c_em = mel.create_material_expression(mat, unreal.MaterialExpressionConstant3Vector, -300, 240)
        c_em.constant = unreal.LinearColor(
            emissive_rgb[0] * emissive_boost,
            emissive_rgb[1] * emissive_boost,
            emissive_rgb[2] * emissive_boost,
            1.0,
        )
        mel.connect_material_property(c_em, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)

    mel.recompile_material(mat)
    return mat


def main():
    t_all = time.perf_counter()
    level_sub = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    actor_sub = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)

    # 1. New clean LookDev Level
    t_lvl = time.perf_counter()
    level_path = f"/Game/Showcase/LookDev_{int(time.time())}"
    level_sub.new_level(level_path)
    new_level_ms = round((time.perf_counter() - t_lvl) * 1000.0, 2)

    # 2. Import Blender 5.1 FBX Hero Prop
    hero_mesh, import_ms = import_blender_fbx(FBX_PATH)
    if hero_mesh is None:
        raise RuntimeError(f"Failed to import {FBX_PATH}")

    # 3. Create high-craft LookDev PBR materials and assign by slot name.
    # Run-specific names ensure freshly parameterized materials are created
    # rather than silently reusing stale assets from a previous run.
    t_mat = time.perf_counter()
    run_tag = str(int(time.time()))
    m_dark = build_emissive_lookdev_material(f"M_UE_ObsidianMetal_{run_tag}", (0.04, 0.055, 0.08), 0.90, 0.28)
    m_brass = build_emissive_lookdev_material(f"M_UE_BrushedBrass_{run_tag}", (0.85, 0.62, 0.24), 0.95, 0.22)
    m_core = build_emissive_lookdev_material(
        f"M_UE_ArcaneCore_{run_tag}", (0.05, 0.85, 1.0), 0.05, 0.08, (0.08, 0.88, 1.0), 3.6
    )
    m_trim = build_emissive_lookdev_material(
        f"M_UE_EmissiveTrim_{run_tag}", (1.0, 0.45, 0.08), 0.2, 0.18, (1.0, 0.42, 0.08), 2.2
    )
    m_floor = build_emissive_lookdev_material(f"M_UE_StudioPedestal_{run_tag}", (0.03, 0.04, 0.06), 0.18, 0.36)

    static_mats = hero_mesh.get_editor_property("static_materials")
    for idx, sm in enumerate(static_mats):
        sname = str(sm.material_slot_name).lower()
        if "core" in sname:
            hero_mesh.set_material(idx, m_core)
        elif "brass" in sname:
            hero_mesh.set_material(idx, m_brass)
        elif "trim" in sname or "emissive" in sname:
            hero_mesh.set_material(idx, m_trim)
        else:
            hero_mesh.set_material(idx, m_dark)
    lookdev_mat_ms = round((time.perf_counter() - t_mat) * 1000.0, 2)

    # 4. Spawn Hero Prop + Studio Pedestal + 3-Point LookDev Lights
    t_stage = time.perf_counter()
    hero_actor = actor_sub.spawn_actor_from_class(
        unreal.StaticMeshActor, unreal.Vector(0.0, 0.0, 0.0), unreal.Rotator(0.0, 0.0, 0.0)
    )
    hero_actor.set_actor_label("Hero_ArcaneLantern")
    hero_actor.static_mesh_component.set_static_mesh(hero_mesh)
    hero_actor.static_mesh_component.set_mobility(unreal.ComponentMobility.MOVABLE)

    # Studio circular pedestal + dark cyclorama backdrop sphere
    cyl_mesh = unreal.EditorAssetLibrary.load_asset("/Engine/BasicShapes/Cylinder.Cylinder")
    pedestal = actor_sub.spawn_actor_from_class(
        unreal.StaticMeshActor, unreal.Vector(0.0, 0.0, -5.0), unreal.Rotator(0.0, 0.0, 0.0)
    )
    pedestal.set_actor_label("Studio_Pedestal")
    pedestal.static_mesh_component.set_static_mesh(cyl_mesh)
    pedestal.static_mesh_component.set_material(0, m_floor)
    pedestal.set_actor_scale3d(unreal.Vector(3.8, 3.8, 0.1))

    def spawn_point_light(label, loc, color, intensity, radius=1200.0):
        light = actor_sub.spawn_actor_from_class(unreal.PointLight, unreal.Vector(*loc), unreal.Rotator(0, 0, 0))
        light.set_actor_label(label)
        comp = light.point_light_component
        comp.set_light_color(unreal.LinearColor(color[0], color[1], color[2], 1.0))
        comp.set_intensity(intensity)
        comp.set_attenuation_radius(radius)
        return light

    spawn_point_light("KeyLight_Warm", (260.0, -240.0, 260.0), (1.0, 0.88, 0.72), 2600.0)
    spawn_point_light("RimLight_Cyan", (-240.0, 260.0, 220.0), (0.20, 0.78, 1.0), 3400.0)
    spawn_point_light("FillLight_Cool", (-240.0, -180.0, 140.0), (0.65, 0.78, 1.0), 850.0)
    spawn_point_light("CoreBounce_Cyan", (0.0, 0.0, 105.0), (0.10, 0.90, 1.0), 550.0, radius=320.0)
    stage_ms = round((time.perf_counter() - t_stage) * 1000.0, 2)

    # 5. Author Level Sequence 360-degree Turntable Animation
    t_seq = time.perf_counter()
    seq_name = f"Seq_LookDev_{int(time.time())}"
    seq = unreal.AssetToolsHelpers.get_asset_tools().create_asset(
        seq_name, "/Game/Showcase", unreal.LevelSequence, unreal.LevelSequenceFactoryNew()
    )
    seq.set_display_rate(unreal.FrameRate(30, 1))
    seq.set_playback_start(0)
    seq.set_playback_end(120)
    binding = seq.add_possessable(hero_actor)
    track = binding.add_track(unreal.MovieScene3DTransformTrack)
    section = track.add_section()
    section.set_range(0, 120)
    yaw_ch = section.get_all_channels()[5]
    yaw_ch.add_key(unreal.FrameNumber(0), 0.0)
    yaw_ch.add_key(unreal.FrameNumber(120), 360.0)
    seq_ms = round((time.perf_counter() - t_seq) * 1000.0, 2)

    # 6. Capture 16 PBR LookDev Turntable Frames via SceneCapture2D
    t_cap = time.perf_counter()
    world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    rt = unreal.RenderingLibrary.create_render_target2d(
        world, 640, 720, unreal.TextureRenderTargetFormat.RTF_RGBA8_SRGB
    )
    cam_pos = unreal.Vector(0.0, -355.0, 145.0)
    target_pos = unreal.Vector(0.0, 0.0, 102.0)
    cam_rot = unreal.MathLibrary.find_look_at_rotation(cam_pos, target_pos)

    cap_actor = actor_sub.spawn_actor_from_class(unreal.SceneCapture2D, cam_pos, cam_rot)
    cap_actor.set_actor_label("LookDev_SceneCapture")
    cap_comp = cap_actor.capture_component2d
    cap_comp.texture_target = rt
    cap_comp.fov_angle = 38.0
    cap_comp.capture_source = unreal.SceneCaptureSource.SCS_FINAL_COLOR_LDR
    cap_comp.capture_every_frame = False
    cap_comp.capture_on_movement = False

    num_frames = 16
    for i in range(num_frames):
        yaw_deg = (360.0 * i) / num_frames
        hero_actor.set_actor_rotation(unreal.Rotator(roll=0.0, pitch=0.0, yaw=yaw_deg), False)
        cap_comp.capture_scene()
        unreal.RenderingLibrary.export_render_target(world, rt, UE_FRAMES_DIR, f"ue_{i:02d}.png")
    capture_ms = round((time.perf_counter() - t_cap) * 1000.0, 2)

    metrics = {
        "engine_version": unreal.SystemLibrary.get_engine_version(),
        "new_level_ms": new_level_ms,
        "fbx_import_ms": import_ms,
        "lookdev_material_ms": lookdev_mat_ms,
        "studio_lighting_ms": stage_ms,
        "sequencer_turntable_ms": seq_ms,
        "capture_16f_ms": capture_ms,
        "total_ms": round((time.perf_counter() - t_all) * 1000.0, 2),
        "frames_exported": num_frames,
    }
    with open(METRICS_PATH, "w", encoding="utf-8") as fh:
        json.dump(metrics, fh, indent=2)
    print("UE57_LOOKDEV_PASS:", json.dumps(metrics))


if __name__ == "__main__":
    main()
