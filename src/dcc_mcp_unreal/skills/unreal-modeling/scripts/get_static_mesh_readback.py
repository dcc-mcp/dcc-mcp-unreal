"""Collect bounded static-mesh readback from the active Unreal editor."""

from __future__ import annotations

from _static_mesh_readback import collect_static_mesh_record
from dcc_mcp_core.skill import skill_entry, skill_error, skill_success

from dcc_mcp_unreal.modeling_acceptance import MAX_ASSETS, ModelingAcceptanceError, _clean_asset_path


@skill_entry
def get_static_mesh_readback(asset_paths=None, **_kwargs) -> dict:
    """Return identity, bounds, slots, LODs, collision, build and handoff readback."""
    if not isinstance(asset_paths, list) or not asset_paths or len(asset_paths) > MAX_ASSETS:
        return skill_error("Invalid asset_paths", f"Provide 1 to {MAX_ASSETS} /Game/... asset paths")
    try:
        paths = [_clean_asset_path(path, "asset_paths[]") for path in asset_paths]
    except ModelingAcceptanceError as exc:
        return skill_error("Invalid asset path", str(exc))
    try:
        import unreal  # noqa: PLC0415

        records = [collect_static_mesh_record(unreal, path) for path in paths]
    except Exception as exc:
        return skill_error("Static-mesh readback unavailable", str(exc))
    return skill_success("Collected bounded static-mesh readback", assets=records)
