from pathlib import Path
from unittest.mock import Mock

import pytest
from dcc_mcp_core import SkillCatalog, ToolRegistry

from dcc_mcp_unreal.native_discovery import NATIVE_TOOL_SPECS, native_discovery_server


def test_native_discovery_only_advertises_cpp_bridge_actions() -> None:
    source = (
        Path(__file__).parents[1]
        / "unreal"
        / "plugin"
        / "Source"
        / "DccMcpUnreal"
        / "Private"
        / "DccMcpUnrealModule.cpp"
    ).read_text(encoding="utf-8")

    advertised = {spec["name"] for spec in NATIVE_TOOL_SPECS}
    implemented = {
        line.split('TEXT("', 1)[1].split('")', 1)[0]
        for line in source.splitlines()
        if 'if (Action == TEXT("unreal_' in line
    }

    assert advertised == implemented


def test_native_discovery_marks_read_tools() -> None:
    by_name = {spec["name"]: spec for spec in NATIVE_TOOL_SPECS}

    assert by_name["unreal_actors__list_actors"]["read_only"] is True
    assert by_name["unreal_level__get_level_info"]["read_only"] is True
    assert by_name["unreal_assets__list_assets"]["read_only"] is True
    assert by_name["unreal_actors__delete_actor"]["destructive"] is True


def test_native_skills_load_by_name_without_python_tools(monkeypatch: pytest.MonkeyPatch) -> None:
    registry = ToolRegistry()
    catalog = SkillCatalog(registry)
    server = Mock(registry=registry, load_skill_object=catalog.load_skill_object)
    monkeypatch.setattr("dcc_mcp_unreal.server.UnrealMcpServer", lambda **kwargs: server)

    with native_discovery_server():
        assert {skill.name for skill in catalog.list_skills()} == {
            "unreal-actors",
            "unreal-assets",
            "unreal-blueprints",
            "unreal-level",
        }
        level_tools = {"unreal_level__get_level_info", "unreal_level__save_level"}
        assert set(catalog.load_skill("unreal-level")) == level_tools
        catalog.unload_skill("unreal-level")
        assert set(catalog.load_skill("unreal-level")) == level_tools
        assert set(registry.list_actions_for_dcc("unreal")) == {spec["name"] for spec in NATIVE_TOOL_SPECS}
        for spec in NATIVE_TOOL_SPECS:
            action = registry.get_action(spec["name"])
            assert action["skill_name"] == spec["name"].split("__")[0].replace("_", "-")
            assert action["input_schema"] == spec["schema"]
            assert action["description"] == spec["description"]
            assert not action["source_file"]
            assert action["execution"] == "sync"
            assert action["timeout_hint_secs"] == 120
            assert action["thread_affinity"] == "main"
            assert action["enforce_thread_affinity"] is True
            assert action["annotations"]["read_only_hint"] is spec["read_only"]
            assert action["annotations"]["destructive_hint"] is spec["destructive"]


def test_native_discovery_rejects_incomplete_catalog(monkeypatch: pytest.MonkeyPatch) -> None:
    server = Mock()
    server.load_skill_object.side_effect = lambda skill: skill.name != "unreal-level"
    monkeypatch.setattr("dcc_mcp_unreal.server.UnrealMcpServer", lambda **kwargs: server)

    with pytest.raises(RuntimeError, match="unreal-level"), native_discovery_server():
        pytest.fail("Failed skill registration must not publish a discovery URL")
    server.start.assert_not_called()
    server.stop.assert_called_once_with()
