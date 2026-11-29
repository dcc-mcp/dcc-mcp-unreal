"""Component playback and one-frame particle evidence using reflected Niagara APIs."""

import math

from dcc_mcp_unreal.api import find_level_actor

# UNiagaraComponent::AdvanceSimulation ignores deltas at or below UE_SMALL_NUMBER.
_MIN_TICK_SECONDS = 1e-8


def resolve_component(unreal, actor_name, component_name):
    actor = find_level_actor(actor_name)
    if actor is None:
        raise ValueError("Niagara actor was not found in the active world")
    components = list(actor.get_components_by_class(unreal.NiagaraComponent))
    if component_name:
        components = [component for component in components if component.get_name() == component_name]
    if len(components) != 1:
        raise ValueError("Select exactly one Niagara component by actor and component name")
    return components[0]


def playback(unreal, component, action, steps=None, delta_seconds=None):
    if action == "advance":
        if type(steps) is not int or not 1 <= steps <= 1024:
            raise ValueError("Supply between 1 and 1024 simulation steps")
        if (
            type(delta_seconds) not in (int, float)
            or not math.isfinite(delta_seconds)
            or delta_seconds <= _MIN_TICK_SECONDS
        ):
            raise ValueError(f"Supply a finite step duration greater than {_MIN_TICK_SECONDS} seconds")
        if not component.is_active():
            raise ValueError("Restart the component before advancing it")
        if component.is_paused():
            raise ValueError("Unpause the component before advancing it")
        component.advance_simulation(steps, delta_seconds)
    elif steps is not None or delta_seconds is not None:
        raise ValueError("Step count and duration apply only to advance")
    elif action == "interrupt":
        immediate = getattr(component, "deactivate_immediate", None)
        if immediate is not None:
            immediate()
        else:
            library = getattr(unreal, "DccMcpAutomationLibrary", None)
            stop = getattr(library, "interrupt_fx_component", None)
            if stop is None or not stop(component):
                raise ValueError("Immediate interruption requires native FX support on this host")
        if component.is_active():
            raise ValueError("The component is still active after the interruption request")
    elif action == "restart":
        component.activate(reset=True)
    else:
        raise ValueError("Unknown playback action")
    return {"action": action, "active": component.is_active(), "component": component.get_name()}


def inspect_emission(unreal, component):
    if not component.is_active():
        return {"active": False, "status": "inactive", "emitters": []}
    library = getattr(unreal, "NiagaraSimCacheFunctionLibrary", None)
    if library is None or not hasattr(library, "capture_niagara_sim_cache_immediate"):
        raise ValueError("This host does not expose immediate Niagara simulation cache capture")
    buffer = library.create_niagara_sim_cache(component)
    if buffer is None:
        raise ValueError("The selected component has no world for simulation cache capture")
    params = unreal.NiagaraSimCacheCreateParameters()
    cache = library.capture_niagara_sim_cache_immediate(buffer, params, component, False)
    if cache is None or not cache.is_cache_valid() or cache.get_num_frames() != 1:
        raise ValueError("No evaluated frame was available to capture")
    records = []
    for emitter in cache.get_emitter_names():
        positions = cache.read_position_attribute("Position", emitter, True, 0)
        record = {"emitter": str(emitter), "position_samples": len(positions)}
        if positions:
            lower = [math.inf] * 3
            upper = [-math.inf] * 3
            for point in positions:
                for i, coordinate in enumerate((point.x, point.y, point.z)):
                    if not math.isfinite(coordinate):
                        raise ValueError("Captured particle position is not finite")
                    lower[i] = min(lower[i], coordinate)
                    upper[i] = max(upper[i], coordinate)
            record.update(status="observed", bounds_world_cm={"min": lower, "max": upper})
        else:
            record["status"] = "no_position_samples"
        records.append(record)
    return {"active": True, "status": "captured", "age_seconds": cache.get_start_seconds(), "emitters": records}
