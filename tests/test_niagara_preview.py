"""Contracts for component playback and evaluated Niagara position evidence."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from dcc_mcp_unreal.niagara_preview import inspect_emission, playback, resolve_component


def test_step_only_an_active_unpaused_component():
    component = MagicMock()
    component.is_active.return_value = True
    component.is_paused.return_value = True
    host = SimpleNamespace()
    with pytest.raises(ValueError, match="Unpause"):
        playback(host, component, "advance", 2, 0.25)
    component.advance_simulation.assert_not_called()
    component.is_paused.return_value = False
    playback(host, component, "advance", 2, 0.25)
    component.advance_simulation.assert_called_once_with(2, 0.25)
    for count, delta in [(True, 0.1), (0, 0.1), (2, float("nan")), (1, 0), (1, 1e-9)]:
        with pytest.raises(ValueError):
            playback(host, component, "advance", count, delta)


def test_immediate_native_stop_and_reset():
    component = MagicMock(spec=["is_active", "activate", "get_name"])
    component.is_active.return_value = False
    with pytest.raises(ValueError, match="native FX"):
        playback(SimpleNamespace(), component, "interrupt")
    stop = MagicMock(return_value=True)
    host = SimpleNamespace(DccMcpAutomationLibrary=SimpleNamespace(interrupt_fx_component=stop))
    assert not playback(host, component, "interrupt")["active"]
    stop.assert_called_once_with(component)
    playback(host, component, "restart")
    component.activate.assert_called_once_with(reset=True)


def test_single_frame_readback_distinguishes_empty_emitters():
    component = MagicMock()
    component.is_active.return_value = True
    cache = MagicMock()
    cache.get_num_frames.return_value = 1
    cache.get_start_seconds.return_value = 0.4
    cache.get_emitter_names.return_value = ["Visible", "Empty"]
    cache.read_position_attribute.side_effect = [[SimpleNamespace(x=4, y=0, z=-3), SimpleNamespace(x=1, y=2, z=0)], []]
    host = MagicMock()
    capture = host.NiagaraSimCacheFunctionLibrary.capture_niagara_sim_cache_immediate
    capture.return_value = cache
    result = inspect_emission(host, component)
    buffer = host.NiagaraSimCacheFunctionLibrary.create_niagara_sim_cache.return_value
    capture.assert_called_once_with(buffer, host.NiagaraSimCacheCreateParameters.return_value, component, False)
    assert result["age_seconds"] == 0.4
    observed, empty = result["emitters"]
    assert observed["position_samples"] == 2
    assert observed["bounds_world_cm"] == {"min": [1, 0, -3], "max": [4, 2, 0]}
    assert empty == {"emitter": "Empty", "status": "no_position_samples", "position_samples": 0}
    with pytest.raises(ValueError, match="capture"):
        inspect_emission(SimpleNamespace(), component)
    component.is_active.return_value = False
    assert inspect_emission(SimpleNamespace(), component)["status"] == "inactive"


def test_selects_exact_component_on_multi_emitter_actor(monkeypatch):
    actor = MagicMock()
    first, second = MagicMock(), MagicMock()
    first.get_name.return_value, second.get_name.return_value = "First", "Second"
    actor.get_components_by_class.return_value = [first, second]
    monkeypatch.setattr("dcc_mcp_unreal.niagara_preview.find_level_actor", lambda name: actor)
    host = SimpleNamespace(NiagaraComponent=object)
    with pytest.raises(ValueError, match="exactly one"):
        resolve_component(host, "Effect", "")
    assert resolve_component(host, "Effect", "Second") is second
