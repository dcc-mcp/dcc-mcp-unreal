"""Read-only Unreal static-mesh fact collection for modeling acceptance.

Every fact is wrapped in ``observe`` so an unsupported engine API or plugin
becomes an explicit ``unavailable`` observation rather than a synthetic zero.
"""

from __future__ import annotations

from dcc_mcp_unreal.asset_details import observe

_REVIEW_CAPABILITIES = {
    "identity": "asset_registry",
    "bounds": "static_mesh_bounds",
    "material_slots": "static_mesh_materials",
    "lods": "static_mesh_editor_subsystem",
    "collision": "static_mesh_collision",
    "build_status": "static_mesh_build_status",
    "source_handoff": "asset_import_data",
}


def _get_editor_property(value, name: str):
    try:
        return value.get_editor_property(name)
    except Exception:
        return getattr(value, name, None)


def _safe_str(value):
    return str(value) if value is not None else None


def _subsystem(unreal):
    try:
        subsystem = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
        if subsystem is not None:
            return "StaticMeshEditorSubsystem", subsystem
    except Exception:
        pass
    return "EditorStaticMeshLibrary", getattr(unreal, "EditorStaticMeshLibrary", None)


def _identity(unreal, package_name: str, asset_obj) -> dict:
    def read():
        registry = unreal.AssetRegistryHelpers.get_asset_registry()
        matches = registry.get_assets_by_package_name(package_name)
        if not matches:
            raise RuntimeError("AssetRegistry has no record for package")
        data = matches[0]
        asset_class = _safe_str(_get_editor_property(data, "asset_class_path"))
        if asset_class is None:
            asset_class_obj = getattr(asset_obj, "get_class", None)
            asset_class = _safe_str(asset_class_obj().get_name()) if callable(asset_class_obj) else None
        if asset_class and "StaticMesh" not in asset_class:
            raise RuntimeError("Asset is not a StaticMesh")
        asset_class = "StaticMesh" if asset_class else "unavailable"
        dirty = None
        try:
            dirty = _get_editor_property(data, "package_dirty")
        except Exception:
            dirty = None
        object_path = _safe_str(_get_editor_property(data, "object_path")) or package_name
        return {
            "object_path": object_path,
            "asset_class": asset_class or "unavailable",
            "package_dirty": bool(dirty) if dirty is not None else None,
        }

    result = observe("AssetRegistry.get_assets_by_package_name", read)
    if result["status"] == "observed":
        value = result["value"]
        if not value.get("object_path"):
            value["object_path"] = package_name
        try:
            outer = asset_obj.get_outer() if asset_obj is not None else None
            if outer is not None and hasattr(outer, "is_dirty"):
                value["package_dirty"] = bool(outer.is_dirty())
        except Exception:
            pass
    return result


def _bounds(asset_obj) -> dict:
    def read():
        bounds = asset_obj.get_bounds()
        origin = bounds.origin
        extent = bounds.box_extent
        return {
            "min": [
                float(origin.x) - float(extent.x),
                float(origin.y) - float(extent.y),
                float(origin.z) - float(extent.z),
            ],
            "max": [
                float(origin.x) + float(extent.x),
                float(origin.y) + float(extent.y),
                float(origin.z) + float(extent.z),
            ],
        }

    return observe("StaticMesh.get_bounds", read)


def _material_slots(asset_obj) -> dict:
    def read():
        slots = []
        for index, slot in enumerate(asset_obj.get_editor_property("static_materials") or []):
            name = _safe_str(_get_editor_property(slot, "material_slot_name")) or f"slot_{index}"
            material = _get_editor_property(slot, "material_interface")
            slots.append(
                {
                    "slot_name": name,
                    "material": str(material.get_path_name()) if material is not None else None,
                }
            )
        if not slots:
            raise RuntimeError("StaticMesh has no material slots")
        return slots

    return observe("StaticMesh.static_materials", read)


def _lods(asset_obj, subsystem, source: str) -> dict:
    def read():
        count = int(asset_obj.get_num_lods())
        if count < 1:
            raise RuntimeError("StaticMesh has no LODs")
        lods = []
        for index in range(count):
            rows = {"index": index}
            uv_reader = getattr(subsystem, "get_num_uv_channels", None) if subsystem is not None else None
            if callable(uv_reader):
                rows["uv_sets"] = int(uv_reader(asset_obj, index))
            else:
                rows["uv_sets"] = int(asset_obj.get_num_uv_channels(index))
            rows["vertex_count"] = int(asset_obj.get_num_vertices(index))
            try:
                rows["triangle_count"] = int(asset_obj.get_num_triangles(index))
            except Exception:
                rows["triangle_count"] = None
            lods.append(rows)
        return lods

    return observe(source + ".lod_readback", read)


def _collision(asset_obj, subsystem, source: str) -> dict:
    if subsystem is None:
        return {"status": "unavailable", "source": source, "reason": "StaticMesh editor subsystem is unavailable"}
    reads = {
        "simple_count": "get_simple_collision_count",
        "convex_count": "get_convex_collision_count",
    }
    result = {"status": "observed", "source": source}
    observed = True
    for field, method in reads.items():
        entry = observe(source + "." + method, lambda method=method: int(getattr(subsystem, method)(asset_obj)))
        if entry["status"] == "observed":
            result[field] = entry["value"]
            if entry["value"] < 0:
                observed = False
                result[field + "_reason"] = "Unreal returned a negative collision count"
        else:
            observed = False
            result[field + "_reason"] = entry["reason"]
    if not observed:
        result["status"] = "unavailable"
    return result


def _build_status(asset_obj, subsystem, source: str) -> dict:
    result = {"status": "observed", "source": source}
    nanite = _get_editor_property(asset_obj, "nanite_settings")
    if nanite is not None:

        def read_nanite():
            enabled = _get_editor_property(nanite, "enabled")
            if not isinstance(enabled, bool):
                raise RuntimeError("nanite_settings.enabled is not a readable boolean")
            return enabled

        nanite_entry = observe("StaticMesh.nanite_settings.enabled", read_nanite)
    else:
        nanite_entry = {
            "status": "unavailable",
            "reason": "nanite_settings is unavailable in this engine version",
        }
    if nanite_entry["status"] == "observed":
        result["nanite_enabled"] = nanite_entry["value"]
    else:
        result["status"] = "unavailable"
        result["nanite_enabled_reason"] = nanite_entry["reason"]

    # Unreal's Python API does not expose a reliable build-freshness state.
    # Report it as unknown rather than inferring freshness from LOD count.
    result["build_state"] = "unknown"
    result["build_state_reason"] = "Unreal Python does not expose a reliable static-mesh build state"
    return result


def _source_handoff(asset_obj, subsystem, source: str) -> dict:
    def read():
        import_data = _get_editor_property(asset_obj, "asset_import_data")
        if import_data is None:
            raise RuntimeError("asset_import_data is unavailable")
        fields = {}
        for key in ("dcc", "source_asset", "source_hash", "unit_scale", "axis_conversion"):
            value = _safe_str(_get_editor_property(import_data, key))
            if value is not None:
                fields[key] = value
        if not fields:
            raise RuntimeError("asset_import_data exposes no handoff identity")
        return fields

    return observe(source + ".asset_import_data", read)


def collect_static_mesh_record(unreal, asset_path: str, name: str | None = None) -> dict:
    """Collect one bounded static-mesh readback record from a live Unreal host."""
    package_name = asset_path.split(".")[0]
    source, subsystem = _subsystem(unreal)
    asset_obj = unreal.load_asset(asset_path)
    if asset_obj is None:
        return {
            "name": name or package_name.rsplit("/", 1)[-1],
            "identity": {"status": "unavailable", "reason": "Asset could not be loaded"},
            "object_path": package_name,
            "capabilities": {key: False for key in _REVIEW_CAPABILITIES},
        }
    record = {
        "name": name or package_name.rsplit("/", 1)[-1],
        "object_path": package_name,
        "identity": _identity(unreal, package_name, asset_obj),
        "bounds": _bounds(asset_obj),
        "material_slots": _material_slots(asset_obj),
        "lods": _lods(asset_obj, subsystem, source),
        "collision": _collision(asset_obj, subsystem, source),
        "build_status": _build_status(asset_obj, subsystem, source),
        "source_handoff": _source_handoff(asset_obj, subsystem, source),
    }
    record["capabilities"] = {
        key: record[field]["status"] == "observed"
        for key, field in (
            ("identity", "identity"),
            ("bounds", "bounds"),
            ("material_slots", "material_slots"),
            ("lods", "lods"),
            ("collision", "collision"),
            ("build_status", "build_status"),
            ("source_handoff", "source_handoff"),
        )
    }
    return record
