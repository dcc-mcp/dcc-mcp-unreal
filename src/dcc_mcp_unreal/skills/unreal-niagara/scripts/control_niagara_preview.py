"""Advance, interrupt or restart one selected Niagara component."""

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_unreal.api import unreal_error, unreal_success
from dcc_mcp_unreal.niagara_preview import playback, resolve_component


@skill_entry
def main(actor_name, action, component_name="", steps=None, delta_seconds=None, **kwargs):
    try:
        import unreal

        component = resolve_component(unreal, actor_name, component_name)
        return unreal_success(
            "Applied Niagara playback action", **playback(unreal, component, action, steps, delta_seconds)
        )
    except Exception as exc:
        return unreal_error("Niagara playback failed", str(exc))
