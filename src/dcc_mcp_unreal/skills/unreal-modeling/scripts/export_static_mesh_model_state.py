"""Export a bounded dcc-mcp/model-state@1 payload."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry, skill_error, skill_success

from dcc_mcp_unreal.modeling_acceptance import ModelingAcceptanceError
from dcc_mcp_unreal.modeling_acceptance import export_static_mesh_model_state as build_model_state


@skill_entry
def export_static_mesh_model_state(assets=None, **_kwargs) -> dict:
    """Normalize bounded static-mesh readback into the core modeling-state schema."""
    if not isinstance(assets, list):
        return skill_error("Invalid assets", "assets must be a non-empty array of readback records")
    try:
        state = build_model_state(assets)
    except ModelingAcceptanceError as exc:
        return skill_error("Cannot export modeling state", str(exc))
    return skill_success(
        "Exported dcc-mcp/model-state@1",
        state=state,
        unavailable=state["unavailable"],
    )
