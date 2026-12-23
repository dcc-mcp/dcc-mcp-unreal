"""Bounded ``dcc-mcp/model-state@1`` export and acceptance for Unreal static meshes.

This module is pure Python (no ``unreal`` import) so the contract can be tested
without a running editor. It maps a bounded readback of static-mesh identity,
bounds, material slots, LODs, collision, build status, and DCC source handoff
into the core modeling-state schema, evaluates a strict ``model-spec@1`` via
``dcc_mcp_core.verification``, and reports fixed-view evidence or explicit
``unknown`` when the editor or plugins cannot supply the required facts.

No check may be reported as ``pass`` on missing evidence: a partial export or
an explicit ``unavailable`` check rolls up to ``unknown``.
"""

from __future__ import annotations

from typing import Any, Mapping

from dcc_mcp_core.verification import (
    SCHEMA_MODEL_STATE,
    validate_scene_vs_spec,
    validate_spec_document,
    validate_state_export,
)

MODEL_STATE_SCHEMA_NAME = "dcc-mcp/model-state"
MODEL_STATE_SCHEMA_VERSION = 1
MODEL_SPEC_SCHEMA_NAME = "dcc-mcp/model-spec"
MODEL_SPEC_SCHEMA_VERSION = 1

MODEL_CHECK_NAMES = ("parts", "hierarchy", "materials", "uv_coverage", "non_manifold", "euler")
REVIEW_VIEWS = ("front", "side", "top", "three_quarter")
DEFAULT_REVIEW_RESOLUTION = (1920, 1080)
MAX_ASSETS = 64

# Normalized -> core check name. Unreal cannot prove manifoldness or exposure
# all required mesh facts on every engine/plugin combination, so missing inputs
# are declared in ``unavailable`` rather than defaulted to a passing value.
_CORE_CHECK_FOR_FIELD = {
    "identity": "parts",
    "bounds": "parts",
    "material_slots": "materials",
    "lods": "uv_coverage",
    "collision": "non_manifold",
    "build_status": "non_manifold",
    "source_handoff": "hierarchy",
}


class ModelingAcceptanceError(ValueError):
    """Raised when modeling-state input is invalid or unsafe."""


def _as_mapping(value: Any, field: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ModelingAcceptanceError(f"{field} must be an object")
    return value


def _clean_identifier(value: Any, field: str) -> str:
    """Keep identifiers bounded and free of local path separators."""
    if not isinstance(value, str):
        raise ModelingAcceptanceError(f"{field} must be a string")
    text = value.strip()
    if not text or len(text) > 256 or "\\" in text or "/" in text or ":" in text:
        raise ModelingAcceptanceError(f"{field} must be a bounded identifier without path separators")
    return text


def _clean_asset_path(value: Any, field: str) -> str:
    """Accept only sanitized Unreal Content Browser package/object paths."""
    if not isinstance(value, str):
        raise ModelingAcceptanceError(f"{field} must be a string")
    text = value.strip()
    if "." in text.rsplit("/", 1)[-1]:
        text = text.rsplit(".", 1)[0]
    if (
        not text.startswith("/Game/")
        or text == "/Game/"
        or len(text) > 256
        or "\\" in text
        or ":" in text
        or ".." in text.split("/")
        or any(part == "." for part in text.split("/")[1:])
    ):
        raise ModelingAcceptanceError(f"{field} must be a sanitized /Game/... asset path")
    return text


def _number(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ModelingAcceptanceError(f"{field} must be a number")
    result = float(value)
    if result != result or result in (float("inf"), float("-inf")):
        raise ModelingAcceptanceError(f"{field} must be finite")
    return result


def _non_negative_int(value: Any, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ModelingAcceptanceError(f"{field} must be a non-negative integer")
    return value


def _observed_or_unavailable(source: Mapping[str, Any], name: str) -> tuple[bool, Any, str | None]:
    """Return ``(observed, value, reason)`` for one readback field."""
    if name not in source or source[name] is None:
        return False, None, f"{name} readback is unavailable"
    entry = source[name]
    if isinstance(entry, Mapping) and entry.get("status") in ("unavailable", "unknown"):
        reason = entry.get("reason") or f"{name} readback is unavailable"
        return False, None, str(reason)[:256]
    if isinstance(entry, Mapping) and entry.get("status") == "observed" and "value" in entry:
        entry = entry["value"]
    return True, entry, None


_REQUIRED_FIELDS = (
    ("identity", "parts"),
    ("bounds", "parts"),
    ("material_slots", "materials"),
    ("lods", "uv_coverage"),
    ("collision", "non_manifold"),
    ("build_status", "non_manifold"),
    ("source_handoff", "hierarchy"),
    ("euler", "euler"),
)


def _slot_material_path(slot: Any, index: int, name: str) -> str | None:
    """Return the normalized full material path, or ``None`` when unbound."""
    field = f"{name}.material_slots[{index}]"
    if isinstance(slot, str):
        return _clean_asset_path(slot, field)
    slot_map = _as_mapping(slot, field)
    material = slot_map.get("material")
    if isinstance(material, str) and material.strip():
        return _clean_asset_path(material, f"{field}.material")
    return None


def _slot_material(slot: Any, index: int, name: str) -> str | None:
    """Return the sanitized material identity bound to a static-mesh slot."""
    path = _slot_material_path(slot, index, name)
    if path is None:
        return None
    return _clean_identifier(path.rsplit("/", 1)[-1].rsplit(".", 1)[0], f"{name}.material_slots[{index}].material")


def _record_unavailable(record: Mapping[str, Any], name: str) -> set[str]:
    """Compute unavailable core checks for one readback record."""
    missing = set()
    for field, core_check in _REQUIRED_FIELDS:
        observed, value, _ = _observed_or_unavailable(record, field)
        if not observed or value is None or value == [] or value == {}:
            missing.add(core_check)
        elif core_check == "materials" and (
            any(_slot_material_path(slot, i, name) is None for i, slot in enumerate(value))
            or len({_slot_material_path(slot, i, name) for i, slot in enumerate(value)}) != 1
        ):
            missing.add("materials")
        elif core_check == "uv_coverage" and not all(
            isinstance(row, Mapping)
            and isinstance(row.get("uv_sets"), int)
            and not isinstance(row.get("uv_sets"), bool)
            and row["uv_sets"] > 0
            and isinstance(row.get("vertex_count"), int)
            and not isinstance(row.get("vertex_count"), bool)
            and row["vertex_count"] > 0
            for row in value
        ):
            missing.add("uv_coverage")
    return missing


def _normalize_bounds(value: Any, name: str) -> dict[str, list[float]]:
    bounds = _as_mapping(value, f"{name}.bounds")
    result: dict[str, list[float]] = {}
    for key in ("min", "max"):
        if key not in bounds:
            raise ModelingAcceptanceError(f"{name}.bounds.{key} is required")
        vector = bounds[key]
        if not isinstance(vector, (list, tuple)) or len(vector) != 3:
            raise ModelingAcceptanceError(f"{name}.bounds.{key} must contain three numbers")
        result[key] = [_number(item, f"{name}.bounds.{key}") for item in vector]
    return result


def _slot_name(slot: Any, index: int, name: str) -> str:
    field = f"{name}.material_slots[{index}]"
    if isinstance(slot, str):
        return _clean_identifier(slot, field)
    slot_map = _as_mapping(slot, field)
    for key in ("slot_name", "name"):
        candidate = slot_map.get(key)
        if isinstance(candidate, str) and candidate.strip():
            return _clean_identifier(candidate, f"{field}.{key}")
    material = _slot_material(slot, index, name)
    return material if material is not None else f"slot_{index}"


def _primitive_topology(record: Mapping[str, Any]) -> bool:
    """Recognise synthetic closed primitives; never claim proof for arbitrary meshes."""
    topology = record.get("topology")
    if isinstance(topology, Mapping):
        return topology.get("primitive") in ("cube", "box", "sphere", "cylinder") and bool(
            topology.get("closed", False)
        )
    return False


def export_static_mesh_model_state(assets: list[Mapping[str, Any]]) -> dict[str, Any]:
    """Export a bounded ``dcc-mcp/model-state@1`` payload from static-mesh readbacks.

    Each entry is a mapping with:

    * ``name`` — sanitized mesh identifier (no path separators)
    * ``identity`` — optional observed/unavailable object with ``asset_path``,
      ``object_path``, ``asset_class``, ``package_dirty``
    * ``bounds`` — optional ``{"min": [x,y,z], "max": [x,y,z]}`` in cm
    * ``material_slots`` — optional list of slot names or objects
    * ``lods`` — optional list of LOD mappings with ``uv_sets``, ``vertex_count``,
      ``triangle_count``
    * ``collision`` — optional mapping with ``simple_count``, ``convex_count``
    * ``build_status`` — optional mapping with ``status`` / ``nanite_enabled`` /
      ``build_scale``
    * ``source_handoff`` — optional mapping with sanitized ``dcc``,
      ``source_asset``, ``source_hash``, ``unit_scale``, ``axis_conversion``
    * ``euler`` — optional three numbers describing the placement rotation

    Missing or unavailable fields are declared in ``unavailable`` and never
    fabricated, and extra readback facts are preserved under ``readback``.
    """
    if not isinstance(assets, list):
        raise ModelingAcceptanceError("assets must be a list")
    if len(assets) > MAX_ASSETS:
        raise ModelingAcceptanceError(f"at most {MAX_ASSETS} static meshes can be exported per call")

    record_unavailable: set[str] = set()
    parts: list[str] = []
    hierarchy: list[str] = []
    meshes: list[dict[str, Any]] = []
    objects: list[dict[str, Any]] = []
    readback: list[dict[str, Any]] = []
    seen: set[str] = set()

    for index, raw in enumerate(assets):
        record = _as_mapping(raw, f"assets[{index}]")
        name = _clean_identifier(record.get("name"), f"assets[{index}].name")
        if name in seen:
            raise ModelingAcceptanceError(f"duplicate mesh name: {name}")
        seen.add(name)
        parts.append(name)
        hierarchy.append(name)
        record_unavailable.update(_record_unavailable(record, name))

        identity_observed, identity, _ = _observed_or_unavailable(record, "identity")
        if identity_observed:
            identity_map = _as_mapping(identity, f"{name}.identity")
            object_path = _clean_asset_path(identity_map.get("object_path"), f"{name}.identity.object_path")
            entry_identity = {
                "object_path": object_path,
                "package_name": object_path.split(".")[0],
                "asset_class": _clean_identifier(
                    identity_map.get("asset_class", "StaticMesh"), f"{name}.identity.asset_class"
                ),
                "package_dirty": identity_map.get("package_dirty"),
            }
        else:
            entry_identity = {"status": "unknown"}

        bounds_observed, bounds, _ = _observed_or_unavailable(record, "bounds")
        entry_bounds = _normalize_bounds(bounds, name) if bounds_observed else None

        slots_observed, slots, _ = _observed_or_unavailable(record, "material_slots")
        if slots_observed:
            if not isinstance(slots, list):
                raise ModelingAcceptanceError(f"{name}.material_slots must be an array")
            slot_names = [_slot_name(slot, slot_index, name) for slot_index, slot in enumerate(slots)]
            slot_materials = [_slot_material(slot, slot_index, name) for slot_index, slot in enumerate(slots)]
            material_paths = [_slot_material_path(slot, slot_index, name) for slot_index, slot in enumerate(slots)]
            bound_materials = [material for material in slot_materials if material is not None]
            # Core's material checker inspects only meshes[].material. A mesh
            # with multiple distinct bindings (including distinct packages with
            # the same short name) cannot be represented without a false pass,
            # so keep materials unavailable in that case.
            primary_material = (
                bound_materials[0] if len(set(material_paths)) == 1 and material_paths[0] is not None else None
            )
        else:
            slot_names = []
            slot_materials = []
            primary_material = None

        lods_observed, lods, _ = _observed_or_unavailable(record, "lods")
        uv_sets = 0
        vertex_count = 0
        lod_rows: list[dict[str, Any]] = []
        if lods_observed:
            if not isinstance(lods, list):
                raise ModelingAcceptanceError(f"{name}.lods must be an array")
            for lod_index, raw_lod in enumerate(lods):
                lod = _as_mapping(raw_lod, f"{name}.lods[{lod_index}]")
                if "uv_sets" not in lod or lod["uv_sets"] is None:
                    lod_uv = None
                else:
                    lod_uv = _non_negative_int(lod["uv_sets"], f"{name}.lods[{lod_index}].uv_sets")
                lod_vertices = _non_negative_int(lod.get("vertex_count", 0), f"{name}.lods[{lod_index}].vertex_count")
                row: dict[str, Any] = {
                    "index": lod_index,
                    "vertex_count": lod_vertices,
                }
                if lod_uv is not None:
                    row["uv_sets"] = lod_uv
                if "triangle_count" in lod and lod["triangle_count"] is not None:
                    row["triangle_count"] = _non_negative_int(
                        lod["triangle_count"], f"{name}.lods[{lod_index}].triangle_count"
                    )
                lod_rows.append(row)
            if lod_rows:
                known_uv = [row["uv_sets"] for row in lod_rows if "uv_sets" in row]
                uv_sets = max(known_uv) if len(known_uv) == len(lod_rows) else 0
                vertex_count = sum(row["vertex_count"] for row in lod_rows)

        collision_observed, collision, _ = _observed_or_unavailable(record, "collision")
        collision_summary: dict[str, Any] = {
            "status": "observed" if collision_observed and collision is not None else "unknown"
        }
        if collision_observed and collision is not None:
            collision_map = _as_mapping(collision, f"{name}.collision")
            for field in ("simple_count", "convex_count"):
                if field in collision_map and collision_map[field] is not None:
                    collision_summary[field] = _non_negative_int(collision_map[field], f"{name}.collision.{field}")

        build_observed, build, _ = _observed_or_unavailable(record, "build_status")
        build_summary: dict[str, Any] = {"status": "observed" if build_observed and build is not None else "unknown"}
        if build_observed and build is not None:
            build_map = _as_mapping(build, f"{name}.build_status")
            if "status" in build_map and build_map["status"] is not None:
                build_summary["build_state"] = _clean_identifier(build_map["status"], f"{name}.build_status.status")
            for field in ("nanite_enabled", "nanite_supported"):
                if field in build_map and build_map[field] is not None:
                    if not isinstance(build_map[field], bool):
                        raise ModelingAcceptanceError(f"{name}.build_status.{field} must be a boolean")
                    build_summary[field] = build_map[field]
        is_non_manifold = False
        if not (collision_observed and build_observed and _primitive_topology(record)):
            record_unavailable.add("non_manifold")

        source_observed, source, _ = _observed_or_unavailable(record, "source_handoff")
        source_summary: dict[str, Any] = {"status": "observed" if source_observed and source is not None else "unknown"}
        if source_observed and source is not None:
            source_map = _as_mapping(source, f"{name}.source_handoff")
            for field in ("dcc", "source_asset", "source_hash", "unit_scale", "axis_conversion"):
                if field in source_map and source_map[field] is not None:
                    source_summary[field] = _clean_identifier(source_map[field], f"{name}.source_handoff.{field}")
            if "unit_conversion_required" in source_map:
                source_summary["unit_conversion_required"] = bool(source_map["unit_conversion_required"])

        euler_observed, euler, _ = _observed_or_unavailable(record, "euler")
        if euler_observed:
            if not isinstance(euler, (list, tuple)) or len(euler) != 3:
                raise ModelingAcceptanceError(f"{name}.euler must contain three numbers")
            euler_values = [_number(item, f"{name}.euler") for item in euler]
        else:
            euler_values = None

        mesh_entry: dict[str, Any] = {
            "name": name,
            "uv_sets": uv_sets,
            "vertex_count": vertex_count,
            "material": primary_material,
            "is_non_manifold": is_non_manifold,
        }
        if entry_bounds is not None:
            mesh_entry["bounds"] = entry_bounds
        meshes.append(mesh_entry)
        objects.append(
            {
                "name": name,
                "transform": {},
                **({"euler": euler_values} if euler_values is not None else {}),
            }
        )
        readback.append(
            {
                "name": name,
                "identity": entry_identity,
                "bounds": entry_bounds,
                "material_slots": slot_names if slots_observed else [],
                "material_bindings": slot_materials if slots_observed else [],
                "lods": lod_rows,
                "collision": collision_summary,
                "build_status": build_summary,
                "source_handoff": source_summary,
            }
        )

    payload = {
        "schema_name": MODEL_STATE_SCHEMA_NAME,
        "schema_version": MODEL_STATE_SCHEMA_VERSION,
        "partial": False,
        "unavailable": sorted(record_unavailable if assets else set(MODEL_CHECK_NAMES)),
        "parts": parts,
        "hierarchy": hierarchy,
        "meshes": meshes,
        "objects": objects,
        "readback": readback,
    }
    validate_state_export(payload, SCHEMA_MODEL_STATE)
    return payload


def review_view_plan(
    resolution: list[int] | tuple[int, int] = DEFAULT_REVIEW_RESOLUTION,
    views: list[str] | tuple[str, ...] = REVIEW_VIEWS,
) -> dict[str, Any]:
    """Return a deterministic fixed review framing and its exact view plan."""
    if not isinstance(resolution, (list, tuple)) or len(resolution) != 2:
        raise ModelingAcceptanceError("resolution must contain [width, height]")
    width = _non_negative_int(resolution[0], "resolution[0]")
    height = _non_negative_int(resolution[1], "resolution[1]")
    if width < 1 or height < 1:
        raise ModelingAcceptanceError("resolution values must be positive")
    if not isinstance(views, (list, tuple)) or not views:
        raise ModelingAcceptanceError("views must be a non-empty array")
    clean_views: list[str] = []
    for view in views:
        if view not in REVIEW_VIEWS or view in clean_views:
            raise ModelingAcceptanceError(f"unsupported or duplicate review view: {view!r}")
        clean_views.append(view)
    return {
        "schema": "dcc-mcp-unreal.review-framing.v1",
        "resolution": [width, height],
        "views": clean_views,
        "target": "active_viewport",
        "plan": [{"view": view, "target": "active_viewport", "resolution": [width, height]} for view in clean_views],
    }


def evaluate_review_evidence(
    captures: Any,
    *,
    resolution: list[int] | tuple[int, int] = DEFAULT_REVIEW_RESOLUTION,
    views: list[str] | tuple[str, ...] = REVIEW_VIEWS,
) -> dict[str, Any]:
    """Validate deterministic fixed-view capture metadata without inspecting pixels."""
    framing = review_view_plan(resolution=resolution, views=views)
    if captures is None:
        return {
            "schema": "dcc-mcp-unreal.review-evidence.v1",
            "status": "unknown",
            "framing": framing,
            "reason": "no fixed-view captures supplied",
            "failures": [],
        }
    if not isinstance(captures, list):
        raise ModelingAcceptanceError("captures must be an array")
    by_view: dict[str, Mapping[str, Any]] = {}
    for capture in captures:
        if isinstance(capture, Mapping) and isinstance(capture.get("view"), str):
            by_view[capture["view"]] = capture

    expected_resolution = framing["resolution"]
    required_views = framing["views"]
    failures: list[dict[str, Any]] = []
    missing_evidence = False
    captured_required: list[str] = []
    for view in required_views:
        capture = by_view.get(view)
        if capture is None:
            missing_evidence = True
            continue
        captured_required.append(view)
        status = capture.get("status")
        if status in ("error", "fail"):
            failures.append({"view": view, "check": "status", "message": "editor reported failed capture"})
            continue
        if status in ("unavailable", "unknown"):
            missing_evidence = True
            continue
        if capture.get("width") != expected_resolution[0] or capture.get("height") != expected_resolution[1]:
            failures.append({"view": view, "check": "resolution", "message": "capture resolution differs from plan"})
        if capture.get("target") not in (None, "active_viewport", "viewport", "scene_viewer"):
            failures.append({"view": view, "check": "target", "message": "capture target must be a viewport"})
        if capture.get("hidden") or capture.get("blocked"):
            failures.append({"view": view, "check": "hidden", "message": "window is hidden or blocked"})
        if capture.get("blank") or capture.get("is_blank"):
            failures.append({"view": view, "check": "blank", "message": "capture is blank"})
    status = "fail" if failures else "unknown" if missing_evidence else "pass"
    return {
        "schema": "dcc-mcp-unreal.review-evidence.v1",
        "status": status,
        "framing": framing,
        "captured_views": captured_required,
        "failures": failures,
        **({"reason": "required fixed-view capture evidence is missing or unavailable"} if missing_evidence else {}),
    }


def evaluate_model_acceptance(
    state: Mapping[str, Any],
    spec: Mapping[str, Any],
    *,
    review_evidence: Mapping[str, Any] | None = None,
    editor_capabilities: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Combine core ``model-spec@1`` evaluation with fixed-view evidence.

    Returns ``pass`` only when the core evaluator reports ``pass`` and the
    supplied fixed-view evidence passes. Missing or unsupported capabilities
    roll up to ``unknown`` and never become a pass.
    """
    state_map = _as_mapping(state, "state")
    spec_map = _as_mapping(spec, "spec")
    validate_spec_document(dict(spec_map))
    result = validate_scene_vs_spec(dict(state_map), dict(spec_map)).to_dict()

    path = ["model-state"]
    if result["status"] != "fail":
        if editor_capabilities is not None:
            caps = _as_mapping(editor_capabilities, "editor_capabilities")
            missing_caps = sorted(
                key for key, supported in caps.items() if supported is False and key in _CORE_CHECK_FOR_FIELD
            )
            if missing_caps:
                path.append("editor-capabilities:" + ",".join(missing_caps))
                result["status"] = "unknown"
                result["passed"] = False

    evidence_status = "unknown"
    if review_evidence is None:
        if result["status"] != "fail":
            path.append("review-evidence")
            result["status"] = "unknown"
            result["passed"] = False
    else:
        evidence = _as_mapping(review_evidence, "review_evidence")
        if evidence.get("schema") == "dcc-mcp-unreal.review-evidence.v1" and "captured_views" in evidence:
            framing = _as_mapping(evidence.get("framing"), "review_evidence.framing")
            required_views = framing.get("views")
            captured_views = evidence.get("captured_views")
            if evidence.get("status") == "pass" and (
                not isinstance(required_views, list)
                or not required_views
                or not isinstance(captured_views, list)
                or any(view not in captured_views for view in required_views)
            ):
                raise ModelingAcceptanceError(
                    "passing review_evidence must include captured_views for every required view"
                )
        evidence_status = str(evidence.get("status", "unknown"))
        if evidence_status in ("error", "fail"):
            result["status"] = "fail"
            result["passed"] = False
        elif evidence_status != "pass" and result["status"] != "fail":
            path.append("review-evidence")
            result["status"] = "unknown"
            result["passed"] = False

    missing_checks = sorted(set(state_map.get("unavailable", [])))
    return {
        "schema": "dcc-mcp-unreal.static-mesh-acceptance.v1",
        "status": result["status"],
        "passed": result["status"] == "pass",
        "checks": result["checks"],
        "failures": result["failures"],
        "unavailable_checks": missing_checks,
        "review_evidence_status": evidence_status,
        "unknown_sources": path if result["status"] == "unknown" else [],
    }
