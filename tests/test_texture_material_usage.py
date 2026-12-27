import importlib.util
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest


def _load_tool():
    path = (
        Path(__file__).resolve().parents[1]
        / "src/dcc_mcp_unreal/skills/unreal-assets/scripts/create_texture_material.py"
    )
    spec = importlib.util.spec_from_file_location("texture_creation", path)
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    return tool


def _make_unreal(readback=True):
    ue = MagicMock()
    ue.Texture = type("Texture", (), {})
    ue.Material = type("Material", (), {})
    ue.EditorAssetLibrary.load_asset.side_effect = [ue.Texture(), None]
    ue.EditorAssetLibrary.save_loaded_asset.return_value = True
    material = ue.AssetToolsHelpers.get_asset_tools().create_asset.return_value
    material.get_editor_property.return_value = readback
    library = ue.MaterialEditingLibrary
    library.connect_material_expressions.return_value = True
    return ue, material, library


@pytest.mark.parametrize("enabled", [False, True])
def test_cache_usage_opt_in_and_real_graph_build(enabled):
    tool = _load_tool()
    ue, material, library = _make_unreal(readback=True)
    tint = [0.1, 0.3, 0.5]
    args = {"geometry_cache_usage": True, "base_color_tint": tint} if enabled else {}
    with patch.dict(sys.modules, unreal=ue):
        result = tool.create_texture_material(texture_path="/Game/T.T", material_name="Test", **args)

    assert result["success"] is True
    assert result["context"]["geometry_cache_usage"] is enabled
    assert result["context"]["base_color_tint"] == (tint if enabled else None)
    if enabled:
        material.set_editor_property.assert_any_call("used_with_geometry_cache", True)
        material.get_editor_property.assert_called_with("used_with_geometry_cache")
        ue.LinearColor.assert_called_once_with(0.1, 0.3, 0.5, 1.0)
        created_classes = [call.args[1] for call in library.create_material_expression.call_args_list]
        assert ue.MaterialExpressionConstant3Vector in created_classes
        assert ue.MaterialExpressionMultiply in created_classes
        assert library.connect_material_expressions.call_count == 3
    else:
        assert not any(
            call.args == ("used_with_geometry_cache", True)
            for call in material.set_editor_property.call_args_list
        )
        ue.LinearColor.assert_not_called()
    ue.EditorAssetLibrary.save_loaded_asset.assert_called_once()


def test_game_root_destination_allowed_for_geometry_cache():
    tool = _load_tool()
    ue, material, _ = _make_unreal(readback=True)
    with patch.dict(sys.modules, unreal=ue):
        result = tool.create_texture_material(
            texture_path="/Game/T.T",
            material_name="Test",
            destination_path="/Game",
            geometry_cache_usage=True,
        )
    assert result["success"] is True
    assert result["context"]["object_path"] == "/Game/Test.Test"
    material.set_editor_property.assert_any_call("used_with_geometry_cache", True)


@pytest.mark.parametrize(
    "bad_tint",
    [
        [0.1, 0.2],
        [0.1, 0.2, 0.3, 0.4],
        [True, 0.2, 0.3],
        [-0.1, 0.2, 0.3],
        [0.1, 1.5, 0.3],
        (0.1, 0.2, 0.3),
        "0.1,0.2,0.3",
    ],
)
def test_invalid_base_color_tint_rejected(bad_tint):
    tool = _load_tool()
    ue, _, _ = _make_unreal()
    with patch.dict(sys.modules, unreal=ue):
        result = tool.create_texture_material(
            texture_path="/Game/T.T",
            material_name="Test",
            base_color_tint=bad_tint,
        )
    assert result["success"] is False
    assert "Invalid tint" in result["message"]


def test_non_game_destination_rejected_for_geometry_cache():
    tool = _load_tool()
    ue, _, _ = _make_unreal()
    with patch.dict(sys.modules, unreal=ue):
        result = tool.create_texture_material(
            texture_path="/Game/T.T",
            material_name="Test",
            destination_path="/Engine/Materials",
            geometry_cache_usage=True,
        )
    assert result["success"] is False
    assert "Invalid destination" in result["message"]


def test_geometry_cache_readback_false_returns_error():
    tool = _load_tool()
    ue, _, _ = _make_unreal(readback=False)
    with patch.dict(sys.modules, unreal=ue):
        result = tool.create_texture_material(
            texture_path="/Game/T.T",
            material_name="Test",
            geometry_cache_usage=True,
        )
    assert result["success"] is False
    assert "Geometry Cache usage was not enabled" in result["message"]
    ue.EditorAssetLibrary.save_loaded_asset.assert_not_called()


@pytest.mark.parametrize(
    "side_effect, expected",
    [
        ([True, False], "Could not connect base color"),
        ([True, True, False], "Could not connect tint"),
    ],
)
def test_build_material_graph_tint_connect_failure_raises(side_effect, expected):
    tool = _load_tool()
    ue, material, library = _make_unreal()
    library.connect_material_expressions.side_effect = side_effect
    with pytest.raises(RuntimeError, match=expected):
        tool._build_material_graph(
            ue,
            material,
            ue.Texture(),
            uv_scale=1.0,
            base_color_scale=1.0,
            roughness=0.85,
            specular=0.15,
            unlit=False,
            two_sided=False,
            base_color_tint=[0.1, 0.3, 0.5],
        )
