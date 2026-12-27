"""Regression tests for unreal-actors read-only vs mutation risk annotations."""

from __future__ import annotations

from pathlib import Path

import dcc_mcp_core
import pytest

SKILLS_DIR = Path(__file__).resolve().parents[1] / "src" / "dcc_mcp_unreal" / "skills"


def _load_unreal_actors_actions() -> dict[str, dict]:
    registry = dcc_mcp_core.ToolRegistry()
    catalog = dcc_mcp_core.SkillCatalog(registry)
    if hasattr(catalog, "set_in_process_executor"):
        catalog.set_in_process_executor(lambda _name, _params: {"ok": True})
    catalog.discover([str(SKILLS_DIR)])
    catalog.load_skill("unreal-actors")
    return {action["name"]: action for action in registry.list_actions()}


def test_get_actor_transform_exposes_read_only_annotations() -> None:
    actions = _load_unreal_actors_actions()
    getter = actions["unreal_actors__get_actor_transform"]
    annotations = getter.get("annotations")
    assert isinstance(annotations, dict), "get_actor_transform must expose annotations in ToolRegistry"
    assert annotations.get("read_only_hint") is True
    assert annotations.get("destructive_hint") is False
    assert annotations.get("idempotent_hint") is True


def test_list_actors_exposes_read_only_annotations() -> None:
    actions = _load_unreal_actors_actions()
    lister = actions["unreal_actors__list_actors"]
    annotations = lister.get("annotations")
    assert isinstance(annotations, dict), "list_actors must expose annotations in ToolRegistry"
    assert annotations.get("read_only_hint") is True
    assert annotations.get("destructive_hint") is False
    assert annotations.get("idempotent_hint") is True


def test_set_actor_transform_retains_mutation_annotations() -> None:
    actions = _load_unreal_actors_actions()
    setter = actions["unreal_actors__set_actor_transform"]
    annotations = setter.get("annotations")
    assert isinstance(annotations, dict), "set_actor_transform must expose annotations in ToolRegistry"
    assert annotations.get("read_only_hint") is False
    assert annotations.get("destructive_hint") is False
    assert annotations.get("idempotent_hint") is True


@pytest.mark.parametrize(
    ("tool_name", "expected_read_only"),
    [
        ("unreal_actors__get_actor_transform", True),
        ("unreal_actors__list_actors", True),
        ("unreal_actors__set_actor_transform", False),
    ],
)
def test_actor_tool_manifest_matches_registered_annotation(
    tool_name: str,
    expected_read_only: bool,
) -> None:
    registry = dcc_mcp_core.ToolRegistry()
    catalog = dcc_mcp_core.SkillCatalog(registry)
    if hasattr(catalog, "set_in_process_executor"):
        catalog.set_in_process_executor(lambda _name, _params: {"ok": True})
    catalog.discover([str(SKILLS_DIR)])
    info = catalog.get_skill_info("unreal-actors")
    short_name = tool_name.split("__", 1)[1]
    manifest_tools = {tool["name"]: tool for tool in info["tools"]}
    assert manifest_tools[short_name]["read_only"] is expected_read_only

    catalog.load_skill("unreal-actors")
    registered = {action["name"]: action for action in registry.list_actions()}
    assert registered[tool_name]["annotations"]["read_only_hint"] is expected_read_only
