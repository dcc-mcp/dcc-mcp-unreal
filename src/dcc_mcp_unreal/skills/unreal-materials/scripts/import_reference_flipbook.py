"""Import a timed straight-alpha atlas as a native world/sprite UV material."""

import json
import re
from pathlib import Path
from uuid import uuid4

from dcc_mcp_core.skill import skill_entry, skill_error, skill_success


def read_atlas(manifest):
    file = Path(manifest).resolve(strict=True)
    data = json.loads(file.read_text(encoding="utf-8"))
    if data.get("schema_version") != 1 or data.get("alpha") != "straight":
        raise ValueError("Expected a v1 straight-alpha atlas manifest")
    columns, rows = data["columns"], data["rows"]
    width, height = data["tile_size"]
    count = data["frame_count"]
    timing = data["durations_us"]
    if any(type(v) is not int or v <= 0 for v in (columns, rows, width, height, count)):
        raise ValueError("Invalid dimensions or frame count")
    if (
        count > rows * columns
        or len(timing) != count
        or any(type(t) is not int or t < 0 or (count > 1 and t == 0) for t in timing)
    ):
        raise ValueError("Invalid frame timeline")
    image = (file.parent / data["image"]).resolve(strict=True)
    image.relative_to(file.parent)
    with image.open("rb") as stream:
        header = stream.read(24)
    if header[:8] != b"\x89PNG\r\n\x1a\n" or (width * columns, height * rows) != tuple(
        int.from_bytes(header[i : i + 4], "big") for i in (16, 20)
    ):
        raise ValueError("Atlas PNG dimensions disagree with manifest")
    return image, columns, rows, width, height, timing


def uv_code(cols, rows, width, height, timing):
    count = len(timing)
    if count == 1:
        return f"float2 inset = 0.5 / float2({width},{height}); return clamp(UV,inset,1-inset)/float2({cols},{rows});"
    total_us = sum(timing)
    total = total_us / 1e6
    if len(set(timing)) == 1:
        frame = f"floor(phase * {count})"
    else:
        end = 0
        cuts = []
        for duration in timing[:-1]:
            end += duration
            cuts.append(end / total_us)

        # A balanced lookup avoids evaluating one comparison for every frame.
        def select(lo, hi):
            if lo == hi:
                return str(lo)
            mid = (lo + hi) // 2
            return f"(phase < {cuts[mid]:.12g} ? {select(lo, mid)} : {select(mid + 1, hi)})"

        frame = select(0, count - 1)
    return (
        f"float phase = frac(Seconds / {total:.12g});\n"
        f"float f = Frame < 0 ? {frame} : clamp(floor(Frame),0,{count - 1});\n"
        f"float2 inset = 0.5 / float2({width},{height});\n"
        f"return (clamp(UV, inset, 1-inset)+float2(fmod(f,{cols}),floor(f/{cols})))/float2({cols},{rows});"
    )


def import_texture(u, tools, library, image, folder, target):
    """Isolate importer-selected names, then copy the returned texture to the public path."""
    stage = f"{folder}/Import_{uuid4().hex}"
    if library.does_directory_exist(stage) or not library.make_directory(stage):
        raise ValueError("Could not allocate a temporary import folder")
    try:
        task = u.AssetImportTask()
        for key, value in dict(filename=str(image), destination_path=stage, automated=True, save=False).items():
            task.set_editor_property(key, value)
        tools.import_asset_tasks([task])
        objects = task.get_objects()
        if len(objects) != 1 or not isinstance(objects[0], u.Texture2D):
            raise ValueError("Atlas import must return exactly one 2D texture")
        if not objects[0].get_path_name().startswith(stage + "/"):
            raise ValueError("The importer returned an object outside its staging folder")
        tex = library.duplicate_loaded_asset(objects[0], target)
        if tex is None:
            raise ValueError("Could not create the requested texture asset")
        return tex
    finally:
        if not library.delete_directory(stage):
            raise ValueError(f"Could not clean up the temporary import folder {stage}")


@skill_entry
def main(manifest="", destination_path="", asset_name="", **kwargs):
    import unreal as u

    try:
        command_line = u.SystemLibrary.get_command_line()
        sync_flag = "Interchange.FeatureFlags.Import.SyncToBrowser"
        if re.search(r"(?:^|\s)-run=", command_line, re.IGNORECASE) and u.SystemLibrary.get_console_variable_bool_value(
            sync_flag
        ):
            raise ValueError(f"Commandlet texture import requires -dpcvars={sync_flag}=0 to disable Slate browser sync")
        image, cols, rows, w, h, timing = read_atlas(manifest)
        if not re.fullmatch(r"/Game(?:/[A-Za-z0-9_]+)*", destination_path) or not re.fullmatch(
            r"[A-Za-z0-9_]+", asset_name
        ):
            raise ValueError("Supply a /Game package folder and a valid asset name")
        if not hasattr(u, "MaterialExpressionCustom") or not hasattr(u, "MaterialEditingLibrary"):
            raise ValueError("Material editing and custom expressions are unavailable in this editor")
        names = ["T_" + asset_name, "M_" + asset_name]
        paths = [destination_path + "/" + n for n in names]
        library = u.EditorAssetLibrary
        if any(library.does_asset_exist(p) for p in paths):
            raise ValueError("Use an unused asset name in the destination folder")
        library.make_directory(destination_path)
        tools = u.AssetToolsHelpers.get_asset_tools()
        try:
            tex = import_texture(u, tools, library, image, destination_path, paths[0])
            tex.set_editor_property("compression_settings", u.TextureCompressionSettings.TC_EDITOR_ICON)
            tex.set_editor_property("srgb", True)
            tex.set_editor_property("mip_gen_settings", u.TextureMipGenSettings.TMGS_NO_MIPMAPS)
            tex.set_editor_property("never_stream", True)
            mat = tools.create_asset(names[1], destination_path, u.Material, u.MaterialFactoryNew())
            if mat is None:
                raise ValueError("Material creation failed")
            mat.set_editor_property("blend_mode", u.BlendMode.BLEND_TRANSLUCENT)
            mat.set_editor_property("shading_model", u.MaterialShadingModel.MSM_UNLIT)
            mat.set_editor_property("two_sided", True)
            edit = u.MaterialEditingLibrary

            def node(cls, x, y):
                return edit.create_material_expression(mat, cls, x, y)

            coord = node(u.MaterialExpressionTextureCoordinate, -700, 0)
            clock = node(u.MaterialExpressionTime, -700, 160)
            frame = node(u.MaterialExpressionScalarParameter, -700, 320)
            frame.set_editor_property("parameter_name", "FrameIndex")
            frame.set_editor_property("default_value", -1)
            uv = node(u.MaterialExpressionCustom, -410, 0)
            inputs = []
            for name in ("UV", "Seconds", "Frame"):
                item = u.CustomInput()
                item.set_editor_property("input_name", name)
                inputs.append(item)
            uv.set_editor_property("inputs", inputs)
            uv.set_editor_property("output_type", u.CustomMaterialOutputType.CMOT_FLOAT2)
            uv.set_editor_property("code", uv_code(cols, rows, w, h, timing))
            sample = node(u.MaterialExpressionTextureSampleParameter2D, -130, 0)
            sample.set_editor_property("parameter_name", "Atlas")
            sample.set_editor_property("texture", tex)
            for first, second, pin in (
                (coord, uv, "UV"),
                (clock, uv, "Seconds"),
                (frame, uv, "Frame"),
                (uv, sample, "UVs"),
            ):
                if not edit.connect_material_expressions(first, "", second, pin):
                    raise ValueError(f"Could not connect {pin}")
            for channel, pin in (("RGB", u.MaterialProperty.MP_EMISSIVE_COLOR), ("A", u.MaterialProperty.MP_OPACITY)):
                if not edit.connect_material_property(sample, channel, pin):
                    raise ValueError(f"Could not connect atlas {channel}")
            edit.recompile_material(mat)
            if not all(library.save_loaded_asset(a, only_if_is_dirty=False) for a in (tex, mat)):
                raise ValueError("Could not save the atlas and material")
        except Exception:
            for path in reversed(paths):
                if library.does_asset_exist(path):
                    library.delete_asset(path)
            raise
        return skill_success(
            "Imported reference flipbook",
            texture=paths[0],
            material=paths[1],
            frames=len(timing),
            duration_seconds=sum(timing) / 1e6,
            grid=[cols, rows],
        )
    except Exception as exc:
        return skill_error("Reference flipbook import failed", str(exc))
