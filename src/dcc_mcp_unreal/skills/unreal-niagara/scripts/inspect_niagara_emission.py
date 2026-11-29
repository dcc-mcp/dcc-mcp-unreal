"""Capture evaluated emitter position counts and world bounds without advancing playback."""

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_unreal.api import unreal_error, unreal_success
from dcc_mcp_unreal.niagara_preview import inspect_emission, resolve_component


@skill_entry
def main(actor_name, component_name="", **kwargs):
    try:
        import unreal

        component = resolve_component(unreal, actor_name, component_name)
        return unreal_success("Inspected Niagara emission", **inspect_emission(unreal, component))
    except Exception as exc:
        return unreal_error("Niagara emission inspection failed", str(exc))
