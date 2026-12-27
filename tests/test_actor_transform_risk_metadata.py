"""Regression tests for unreal-actors read-only vs mutation risk annotations."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib import request

import dcc_mcp_core
import pytest

SKILLS_DIR = Path(__file__).resolve().parents[1] / "src" / "dcc_mcp_unreal" / "skills"


def _build_unreal_actors_registry() -> tuple[dcc_mcp_core.ToolRegistry, dcc_mcp_core.SkillCatalog]:
    registry = dcc_mcp_core.ToolRegistry()
    catalog = dcc_mcp_core.SkillCatalog(registry)
    if hasattr(catalog, "set_in_process_executor"):
        catalog.set_in_process_executor(lambda _name, _params: {"ok": True})
    catalog.discover([str(SKILLS_DIR)])
    catalog.load_skill("unreal-actors")
    return registry, catalog


def _load_unreal_actors_actions() -> dict[str, dict]:
    registry, _catalog = _build_unreal_actors_registry()
    return {action["name"]: action for action in registry.list_actions()}


def _mcp_tools_list(mcp_url: str) -> dict[str, dict]:
    payload = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}).encode("utf-8")
    req = request.Request(
        mcp_url,
        data=payload,
        headers={"Content-Type": "application/json", "Accept": "application/json, text/event-stream"},
        method="POST",
    )
    with request.urlopen(req, timeout=10) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    return {tool["name"]: tool for tool in body["result"]["tools"]}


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


def test_mcp_http_server_tools_list_preserves_risk_annotations() -> None:
    registry, _catalog = _build_unreal_actors_registry()
    config = dcc_mcp_core.McpHttpConfig(port=0, server_name="dcc-mcp-unreal-test", shutdown_on_drop=True)
    config.gateway_port = 0
    server = dcc_mcp_core.McpHttpServer(registry, config)
    handle = server.start()
    try:
        tools = _mcp_tools_list(handle.mcp_url())
    finally:
        handle.shutdown()

    getter = tools["get_actor_transform"]
    assert getter["annotations"]["readOnlyHint"] is True
    assert getter["annotations"]["destructiveHint"] is False
    assert getter["annotations"]["idempotentHint"] is True

    lister = tools["list_actors"]
    assert lister["annotations"]["readOnlyHint"] is True
    assert lister["annotations"]["destructiveHint"] is False
    assert lister["annotations"]["idempotentHint"] is True

    setter = tools["set_actor_transform"]
    assert setter["annotations"]["readOnlyHint"] is False
    assert setter["annotations"]["destructiveHint"] is False
    assert setter["annotations"]["idempotentHint"] is True


def test_get_actor_transform_read_only_readback() -> None:
    import importlib.util

    script_path = SKILLS_DIR / "unreal-actors" / "scripts" / "get_actor_transform.py"
    spec = importlib.util.spec_from_file_location("test_get_actor_transform_mod", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    loc = SimpleNamespace(x=10.0, y=20.0, z=30.0)
    rot = SimpleNamespace(pitch=1.0, yaw=2.0, roll=3.0)
    scale = SimpleNamespace(x=1.0, y=1.5, z=2.0)
    bounds_origin = SimpleNamespace(x=10.0, y=20.0, z=30.0)
    bounds_extent = SimpleNamespace(x=5.0, y=5.0, z=5.0)
    write_calls: list[str] = []

    class _ReadOnlyMockActor:
        def get_actor_location(self):
            return loc

        def get_actor_rotation(self):
            return rot

        def get_actor_scale3d(self):
            return scale

        def get_actor_bounds(self, _only_colliding: bool):
            return bounds_origin, bounds_extent

        def __getattr__(self, name: str):
            write_calls.append(name)
            raise AssertionError(f"Unexpected write/attribute access on actor: {name}")

    actor = _ReadOnlyMockActor()
    with patch.object(mod, "find_level_actor", return_value=actor):
        result = mod.get_actor_transform(actor_name="Cube_01")

    assert result["success"] is True
    assert write_calls == []
    assert result["context"]["location"] == [10.0, 20.0, 30.0]
    assert result["context"]["rotation"] == [1.0, 2.0, 3.0]
    assert result["context"]["scale"] == [1.0, 1.5, 2.0]
    assert (loc.x, loc.y, loc.z) == (10.0, 20.0, 30.0)
