"""Use the same native manifest reader as the embedded server."""

from pathlib import Path

import pytest
import yaml
from dcc_mcp_core import parse_skill_md


@pytest.mark.parametrize("name", ["unreal-assets", "unreal-niagara", "unreal-project-config"])
def test_native_loader_keeps_declared_tools(name):
    # Invalid next-tools can discard the whole sidecar and expose scripts
    # through fallback discovery without their game-thread metadata.
    root = Path(__file__).parents[1] / "src" / "dcc_mcp_unreal" / "skills" / name
    declared = yaml.safe_load((root / "tools.yaml").read_text(encoding="utf-8"))["tools"]
    parsed = parse_skill_md(str(root))
    assert {tool.name for tool in parsed.tools} == {tool["name"] for tool in declared}
