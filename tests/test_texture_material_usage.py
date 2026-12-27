import importlib.util
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest


@pytest.mark.parametrize("enabled", [False, True])
def test_cache_usage_opt_in(enabled):
    path = (
        Path(__file__).resolve().parents[1]
        / "src/dcc_mcp_unreal/skills/unreal-assets/scripts/create_texture_material.py"
    )
    spec = importlib.util.spec_from_file_location("texture_creation", path)
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    ue = MagicMock()
    ue.Texture = type("Texture", (), {})
    ue.EditorAssetLibrary.load_asset.side_effect = [ue.Texture(), None]
    material = ue.AssetToolsHelpers.get_asset_tools().create_asset.return_value
    args = {"geometry_cache_usage": True, "base_color_tint": [0.1, 0.3, 0.5]} if enabled else {}
    with patch.dict(sys.modules, unreal=ue), patch.object(tool, "_build_material_graph") as build:
        tool.create_texture_material(texture_path="/Game/T.T", material_name="Test", **args)
    if enabled:
        material.set_editor_property.assert_any_call("used_with_geometry_cache", True)
        material.get_editor_property.assert_called_with("used_with_geometry_cache")
    else:
        material.set_editor_property.assert_not_called()
    assert build.call_args.kwargs["base_color_tint"] == args.get("base_color_tint")
    ue.EditorAssetLibrary.save_loaded_asset.assert_called_once()
