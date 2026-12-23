"""Regression tests for static-mesh modeling acceptance and model-state@1 export."""

from __future__ import annotations

import importlib.util
import sys
import types

import pytest
from dcc_mcp_core.verification import SCHEMA_MODEL_STATE, validate_state_export

from dcc_mcp_unreal.modeling_acceptance import (
    DEFAULT_REVIEW_RESOLUTION,
    MODEL_CHECK_NAMES,
    REVIEW_VIEWS,
    ModelingAcceptanceError,
    evaluate_model_acceptance,
    evaluate_review_evidence,
    export_static_mesh_model_state,
    review_view_plan,
)

ROOT = __import__("pathlib").Path(__file__).resolve().parents[1]


def synthetic_mesh(**overrides):
    mesh = {
        "name": "SM_SyntheticCube",
        "identity": {
            "object_path": "/Game/Acceptance/SM_SyntheticCube.SM_SyntheticCube",
            "asset_class": "StaticMesh",
            "package_dirty": False,
        },
        "bounds": {"min": [-50.0, -50.0, -50.0], "max": [50.0, 50.0, 50.0]},
        "material_slots": [{"slot_name": "M_Synthetic", "material": "/Game/Acceptance/M_Synthetic.M_Synthetic"}],
        "lods": [{"uv_sets": 1, "vertex_count": 24, "triangle_count": 12}],
        "collision": {"simple_count": 1, "convex_count": 0},
        "build_status": {"status": "UpToDate", "nanite_enabled": False},
        "source_handoff": {
            "dcc": "blender",
            "source_asset": "synthetic_cube",
            "source_hash": "deadbeef",
            "unit_scale": "m_to_cm",
            "axis_conversion": "y_to_z",
        },
        "euler": [0.0, 0.0, 0.0],
        "topology": {"primitive": "cube", "closed": True},
    }
    mesh.update(overrides)
    return mesh


def full_spec():
    return {
        "checks": list(MODEL_CHECK_NAMES),
        "required_parts": ["SM_SyntheticCube"],
        "required_hierarchy": ["SM_SyntheticCube"],
        "required_materials": ["M_Synthetic"],
    }


def passing_captures(resolution=DEFAULT_REVIEW_RESOLUTION):
    return [
        {
            "view": view,
            "status": "pass",
            "width": resolution[0],
            "height": resolution[1],
            "target": "active_viewport",
        }
        for view in REVIEW_VIEWS
    ]


def test_export_matches_dcc_model_state_v1_schema_with_full_readback():
    state = export_static_mesh_model_state([synthetic_mesh()])
    validate_state_export(state, SCHEMA_MODEL_STATE)
    assert state["schema_name"] == "dcc-mcp/model-state"
    assert state["schema_version"] == 1
    assert state["partial"] is False
    assert state["unavailable"] == []
    assert state["parts"] == ["SM_SyntheticCube"]
    assert state["hierarchy"] == ["SM_SyntheticCube"]
    assert state["meshes"][0]["bounds"] == {"min": [-50.0, -50.0, -50.0], "max": [50.0, 50.0, 50.0]}
    assert state["meshes"][0]["uv_sets"] == 1
    assert state["meshes"][0]["vertex_count"] == 24
    assert state["meshes"][0]["material"] == "M_Synthetic"
    assert state["meshes"][0]["is_non_manifold"] is False
    readback = state["readback"][0]
    assert readback["collision"]["simple_count"] == 1
    assert readback["build_status"]["build_state"] == "UpToDate"
    assert readback["build_status"]["nanite_enabled"] is False
    assert readback["source_handoff"]["source_hash"] == "deadbeef"


def test_missing_facts_are_declared_unavailable_not_synthetic_zeroes():
    state = export_static_mesh_model_state([{"name": "SM_Unknown"}])
    validate_state_export(state, SCHEMA_MODEL_STATE)
    assert set(state["unavailable"]) == set(MODEL_CHECK_NAMES)
    assert state["meshes"][0]["uv_sets"] == 0
    assert state["meshes"][0]["material"] is None
    verdict = evaluate_model_acceptance(
        state, full_spec(), review_evidence=evaluate_review_evidence(passing_captures())
    )
    assert verdict["status"] == "unknown"
    assert verdict["passed"] is False
    assert "model-state" in verdict["unknown_sources"]


def test_explicit_unavailable_observations_roll_up_to_unknown():
    mesh = synthetic_mesh(
        collision={"status": "unavailable", "reason": "collision API unavailable"},
        build_status={"status": "unknown", "reason": "Nanite plugin disabled"},
        topology=None,
    )
    state = export_static_mesh_model_state([mesh])
    assert "non_manifold" in state["unavailable"]
    assert state["readback"][0]["collision"]["status"] == "unknown"
    verdict = evaluate_model_acceptance(
        state, full_spec(), review_evidence=evaluate_review_evidence(passing_captures())
    )
    assert verdict["status"] == "unknown"
    assert verdict["passed"] is False


def test_acceptance_passes_only_with_complete_state_and_fixed_view_evidence():
    state = export_static_mesh_model_state([synthetic_mesh()])
    evidence = evaluate_review_evidence(passing_captures())
    assert evidence["status"] == "pass"
    verdict = evaluate_model_acceptance(state, full_spec(), review_evidence=evidence)
    assert verdict["status"] == "pass"
    assert verdict["passed"] is True
    assert verdict["unknown_sources"] == []


def test_missing_review_evidence_never_passes():
    state = export_static_mesh_model_state([synthetic_mesh()])
    verdict = evaluate_model_acceptance(state, full_spec())
    assert verdict["status"] == "unknown"
    assert verdict["review_evidence_status"] == "unknown"
    assert "review-evidence" in verdict["unknown_sources"]


def test_unsupported_editor_capability_is_unknown():
    state = export_static_mesh_model_state([synthetic_mesh()])
    verdict = evaluate_model_acceptance(
        state,
        full_spec(),
        review_evidence=evaluate_review_evidence(passing_captures()),
        editor_capabilities={"collision": False, "build_status": True},
    )
    assert verdict["status"] == "unknown"
    assert any("editor-capabilities" in source for source in verdict["unknown_sources"])


def test_empty_export_declares_every_check_unavailable():
    state = export_static_mesh_model_state([])
    validate_state_export(state, SCHEMA_MODEL_STATE)
    assert state["unavailable"] == sorted(MODEL_CHECK_NAMES)
    assert state["objects"] == []
    verdict = evaluate_model_acceptance(
        state, full_spec(), review_evidence=evaluate_review_evidence(passing_captures())
    )
    assert verdict["status"] == "unknown"
    assert verdict["passed"] is False


def test_screenshot_status_preserves_fail_and_unknown_semantics():
    error = evaluate_review_evidence([{**capture, "status": "error"} for capture in passing_captures()])
    assert error["status"] == "fail"
    assert any(f["check"] == "status" for f in error["failures"])
    unknown = evaluate_review_evidence([{**capture, "status": "unavailable"} for capture in passing_captures()])
    assert unknown["status"] == "unknown"
    assert unknown["failures"] == []

    state = export_static_mesh_model_state([synthetic_mesh()])
    failed = evaluate_model_acceptance(state, full_spec(), review_evidence={"status": "error"})
    assert failed["status"] == "fail"
    assert failed["review_evidence_status"] == "error"
    unavailable = evaluate_model_acceptance(state, full_spec(), review_evidence={"status": "unavailable"})
    assert unavailable["status"] == "unknown"
    assert "review-evidence" in unavailable["unknown_sources"]


def test_incomplete_readback_never_passes_uv_or_transform_claims():
    mesh = synthetic_mesh(
        bounds={"status": "unavailable", "reason": "no bounds"}, lods=[{"uv_sets": 0, "vertex_count": 0}]
    )
    state = export_static_mesh_model_state([mesh])
    assert "uv_coverage" in state["unavailable"]
    assert "parts" in state["unavailable"]
    assert state["objects"][0]["transform"] == {}
    verdict = evaluate_model_acceptance(
        state, full_spec(), review_evidence=evaluate_review_evidence(passing_captures())
    )
    assert verdict["status"] == "unknown"
    assert verdict["passed"] is False


def test_failed_spec_check_reports_fail():
    state = export_static_mesh_model_state([synthetic_mesh()])
    spec = {**full_spec(), "required_parts": ["SM_Missing"]}
    verdict = evaluate_model_acceptance(state, spec, review_evidence=evaluate_review_evidence(passing_captures()))
    assert verdict["status"] == "fail"
    assert verdict["passed"] is False
    assert any(failure["check"] == "parts" for failure in verdict["failures"])


def test_fixed_review_framing_is_deterministic_and_validates_captures():
    plan = review_view_plan()
    assert plan["resolution"] == [1920, 1080]
    assert [item["view"] for item in plan["plan"]] == list(REVIEW_VIEWS)
    assert evaluate_review_evidence(None)["status"] == "unknown"
    bad = passing_captures()[:-1]
    result = evaluate_review_evidence(bad)
    assert result["status"] == "unknown"
    assert result["failures"] == []
    blank = passing_captures()
    blank[0]["blank"] = True
    assert any(f["check"] == "blank" for f in evaluate_review_evidence(blank)["failures"])


@pytest.mark.parametrize(
    "bad_assets",
    [
        [{"name": "../escape"}],
        [{"name": "SM_A"}, {"name": "SM_A"}],
        [synthetic_mesh(identity={"object_path": "C:/private/SM_A"})],
        [synthetic_mesh(bounds={"min": [0, 0], "max": [1, 1, 1]})],
        [synthetic_mesh(euler=[0, float("nan"), 0])],
    ],
)
def test_unsafe_or_malformed_readback_is_rejected(bad_assets):
    with pytest.raises(ModelingAcceptanceError):
        export_static_mesh_model_state(bad_assets)


def test_skill_tools_and_smoke_wiring_are_registered():
    skill = ROOT / "src/dcc_mcp_unreal/skills/unreal-modeling"
    tools = (skill / "tools.yaml").read_text(encoding="utf-8")
    for name in (
        "export_static_mesh_model_state",
        "get_static_mesh_readback",
        "plan_modeling_review_views",
        "evaluate_modeling_acceptance",
    ):
        assert (skill / "scripts" / f"{name}.py").is_file()
        assert f"name: {name}" in tools
    smoke = (ROOT / "tests/ue_static_mesh_modeling_smoke.py").read_text(encoding="utf-8")
    assert "dcc-mcp/model-state" not in smoke or "fixture" in smoke
    assert "evaluate_review_evidence" in smoke
    assert "export_static_mesh_model_state" in smoke
    assert "static-mesh-modeling" in (ROOT / "scripts/run_ue_smoke.ps1").read_text(encoding="utf-8")
    assert "ue-static-mesh-smoke" in (ROOT / "justfile").read_text(encoding="utf-8")


def _load_readback_module():
    script = ROOT / "src/dcc_mcp_unreal/skills/unreal-modeling/scripts/_static_mesh_readback.py"
    spec = importlib.util.spec_from_file_location("_static_mesh_readback_pip7327", script)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class _FakeProperty:
    def __init__(self, path_name=None, **values):
        self._path_name = path_name
        self._values = values

    def get_path_name(self):
        return self._path_name

    def get_editor_property(self, name):
        return self._values.get(name)


class _FakeVector:
    def __init__(self, x, y, z):
        self.x, self.y, self.z = x, y, z


class _FakeBounds:
    origin = _FakeVector(0.0, 0.0, 0.0)
    box_extent = _FakeVector(50.0, 50.0, 50.0)


class _FakePackage:
    def is_dirty(self):
        return False


class _FakeAsset:
    def __init__(self):
        self.nanite_settings = _FakeProperty(enabled=False)
        self.asset_import_data = _FakeProperty(
            dcc="blender",
            source_asset="synthetic_cube",
            source_hash="deadbeef",
            unit_scale="m_to_cm",
            axis_conversion="y_to_z",
        )

    def get_outer(self):
        return _FakePackage()

    def get_bounds(self):
        return _FakeBounds()

    def get_editor_property(self, name):
        if name == "static_materials":
            return [
                _FakeProperty(
                    material_slot_name="M_Synthetic",
                    material_interface=_FakeProperty("/Game/Acceptance/M_Synthetic.M_Synthetic"),
                )
            ]
        if name == "nanite_settings":
            return self.nanite_settings
        if name == "asset_import_data":
            return self.asset_import_data
        raise AttributeError(name)

    def get_num_lods(self):
        return 1

    def get_num_uv_channels(self, lod):
        return 1

    def get_num_vertices(self, lod):
        return 24

    def get_num_triangles(self, lod):
        return 12


class _FakeSubsystem:
    def get_num_uv_channels(self, asset, lod):
        return 1

    def get_simple_collision_count(self, asset):
        return 1

    def get_convex_collision_count(self, asset):
        return 0


class _FakeRegistry:
    def __init__(self, asset_class_path="StaticMesh"):
        self.asset_class_path = asset_class_path

    def get_assets_by_package_name(self, package_name):
        return [
            _FakeProperty(
                object_path=package_name + ".SM_SyntheticCube",
                asset_class_path=self.asset_class_path,
                package_dirty=False,
            )
        ]


class _FakeUnrealModule(types.ModuleType):
    StaticMeshEditorSubsystem = type("StaticMeshEditorSubsystem", (), {})

    class AssetRegistryHelpers:
        @staticmethod
        def get_asset_registry():
            return _FakeRegistry()

    @staticmethod
    def get_editor_subsystem(_cls):
        return _FakeSubsystem()

    def load_asset(self, asset_path):
        return self.asset


def test_collect_static_mesh_record_chains_into_model_state_export():
    readback = _load_readback_module()
    fake_unreal = _FakeUnrealModule("unreal")
    fake_unreal.asset = _FakeAsset()
    record = readback.collect_static_mesh_record(fake_unreal, "/Game/Acceptance/SM_SyntheticCube")
    assert record["identity"]["status"] == "observed"
    assert record["identity"]["value"]["object_path"] == "/Game/Acceptance/SM_SyntheticCube.SM_SyntheticCube"
    assert record["collision"]["status"] == "observed"
    assert record["collision"]["simple_count"] == 1
    assert record["build_status"]["status"] == "observed"
    assert record["build_status"]["build_state"] == "unknown"
    assert record["build_status"]["nanite_enabled"] is False

    state = export_static_mesh_model_state([record])
    validate_state_export(state, SCHEMA_MODEL_STATE)
    assert "euler" in state["unavailable"]
    assert "non_manifold" in state["unavailable"]
    assert state["readback"][0]["identity"]["object_path"] == "/Game/Acceptance/SM_SyntheticCube"
    assert state["readback"][0]["collision"]["simple_count"] == 1
    assert state["readback"][0]["collision"]["convex_count"] == 0
    assert state["readback"][0]["build_status"]["status"] == "observed"
    assert state["readback"][0]["build_status"]["nanite_enabled"] is False
    assert state["readback"][0]["material_slots"] == ["M_Synthetic"]
    assert state["readback"][0]["material_bindings"] == ["M_Synthetic"]
    assert record["build_status"]["status"] == "observed"
    assert record["build_status"]["build_state"] == "unknown"


def test_fail_verdict_is_not_downgraded_by_missing_evidence():
    verdict = evaluate_model_acceptance(
        {"unavailable": ["parts"]},
        {**full_spec(), "required_parts": ["SM_Missing"]},
        review_evidence=None,
        editor_capabilities={"collision": False},
    )
    assert verdict["status"] == "fail"
    assert verdict["review_evidence_status"] == "unknown"
    assert verdict["passed"] is False


@pytest.mark.parametrize("bad_path", ["/Game/", "/Game/SM_A/../SM_B"])
def test_empty_or_traversal_game_asset_path_is_rejected(bad_path):
    with pytest.raises(ModelingAcceptanceError):
        export_static_mesh_model_state([synthetic_mesh(identity={"object_path": bad_path})])


def test_legal_object_path_material_binding_and_slot_name_are_distinct():
    mesh = synthetic_mesh(
        material_slots=[{"slot_name": "Body", "material": "/Game/Acceptance/M_Synthetic.M_Synthetic"}]
    )
    state = export_static_mesh_model_state([mesh])
    assert state["meshes"][0]["material"] == "M_Synthetic"
    assert state["readback"][0]["material_slots"] == ["Body"]
    assert state["readback"][0]["material_bindings"] == ["M_Synthetic"]


def test_multiple_distinct_material_bindings_never_pass_core_material_check():
    mesh = synthetic_mesh(
        material_slots=[
            {"slot_name": "A", "material": "/Game/Acceptance/M_Synthetic.M_Synthetic"},
            {"slot_name": "B", "material": "/Game/Acceptance/M_Other.M_Other"},
        ]
    )
    state = export_static_mesh_model_state([mesh])
    assert state["meshes"][0]["material"] is None
    assert state["readback"][0]["material_bindings"] == ["M_Synthetic", "M_Other"]
    assert "materials" in state["unavailable"]
    verdict = evaluate_model_acceptance(
        state, full_spec(), review_evidence=evaluate_review_evidence(passing_captures())
    )
    assert verdict["status"] == "unknown"


def test_distinct_material_packages_with_same_short_name_never_pass():
    mesh = synthetic_mesh(
        material_slots=[
            {"slot_name": "A", "material": "/Game/A/M_Synthetic.M_Synthetic"},
            {"slot_name": "B", "material": "/Game/B/M_Synthetic.M_Synthetic"},
        ]
    )
    state = export_static_mesh_model_state([mesh])
    assert state["meshes"][0]["material"] is None
    assert "materials" in state["unavailable"]
    verdict = evaluate_model_acceptance(
        state, full_spec(), review_evidence=evaluate_review_evidence(passing_captures())
    )
    assert verdict["status"] == "unknown"


def test_generated_unknown_or_failed_evidence_is_accepted_by_evaluator():
    state = export_static_mesh_model_state([synthetic_mesh()])
    unknown = evaluate_review_evidence([])
    assert unknown["status"] == "unknown"
    verdict = evaluate_model_acceptance(state, full_spec(), review_evidence=unknown)
    assert verdict["status"] == "unknown"
    assert "review-evidence" in verdict["unknown_sources"]

    partial = passing_captures()
    partial[0]["status"] = "error"
    partial.pop()
    failed = evaluate_review_evidence(partial)
    assert failed["status"] == "fail"
    failed_verdict = evaluate_model_acceptance(state, full_spec(), review_evidence=failed)
    assert failed_verdict["status"] == "fail"


def test_missing_facts_are_unioned_across_all_records_in_batch():
    complete = synthetic_mesh()
    missing_euler = synthetic_mesh(name="SM_NoEuler")
    missing_euler.pop("euler")
    state = export_static_mesh_model_state([missing_euler, complete])
    assert "euler" in state["unavailable"]

    complete_bounds = synthetic_mesh(name="SM_A")
    missing_bounds = synthetic_mesh(name="SM_B", bounds={"status": "unavailable", "reason": "no bounds"})
    state = export_static_mesh_model_state([missing_bounds, complete_bounds])
    assert "parts" in state["unavailable"]
    verdict = evaluate_model_acceptance(
        state,
        {**full_spec(), "required_parts": ["SM_A", "SM_B"], "required_hierarchy": ["SM_A", "SM_B"]},
        review_evidence=evaluate_review_evidence(passing_captures()),
    )
    assert verdict["status"] == "unknown"


def test_review_evidence_rejects_incomplete_or_wrong_schema_documents():
    state = export_static_mesh_model_state([synthetic_mesh()])
    for bad in (
        {
            "schema": "dcc-mcp-unreal.review-evidence.v1",
            "status": "pass",
            "framing": {"views": list(REVIEW_VIEWS)},
            "captured_views": [],
        },
        {
            "schema": "dcc-mcp-unreal.review-evidence.v1",
            "status": "pass",
            "framing": {"views": list(REVIEW_VIEWS)},
            "captured_views": ["front"],
        },
    ):
        with pytest.raises(ModelingAcceptanceError):
            evaluate_model_acceptance(state, full_spec(), review_evidence=bad)


def test_extra_unplanned_capture_cannot_fail_passing_evaluation():
    captures = passing_captures() + [{"view": "debug", "status": "error"}]
    evidence = evaluate_review_evidence(captures)
    assert evidence["status"] == "pass"
    assert "debug" not in evidence["captured_views"]
    assert evidence["captured_views"] == list(REVIEW_VIEWS)
    state = export_static_mesh_model_state([synthetic_mesh()])
    verdict = evaluate_model_acceptance(state, full_spec(), review_evidence=evidence)
    assert verdict["status"] == "pass"


def test_missing_uv_sets_and_bounds_do_not_fabricate_coverage_or_translation():
    mesh = synthetic_mesh(
        bounds=None,
        lods=[{"vertex_count": 24}, {"uv_sets": 1, "vertex_count": 12}],
    )
    state = export_static_mesh_model_state([mesh])
    assert "parts" in state["unavailable"]
    assert "uv_coverage" in state["unavailable"]
    assert state["meshes"][0]["uv_sets"] == 0
    assert state["objects"][0]["transform"] == {}
    assert state["readback"][0]["lods"][0] == {"index": 0, "vertex_count": 24}


def test_readback_nanite_non_bool_is_unavailable_and_identity_requires_static_mesh(monkeypatch):
    readback = _load_readback_module()
    fake_unreal = _FakeUnrealModule("unreal")
    fake_unreal.asset = _FakeAsset()
    fake_unreal.asset.nanite_settings = _FakeProperty(enabled=None)
    record = readback.collect_static_mesh_record(fake_unreal, "/Game/Acceptance/SM_SyntheticCube")
    assert record["build_status"]["status"] == "unavailable"
    assert "nanite_enabled" not in record["build_status"]
    assert "nanite_enabled_reason" in record["build_status"]
    assert record["capabilities"]["build_status"] is False

    fake_unreal.asset = _FakeAsset()
    texture_registry = _FakeRegistry(asset_class_path="/Script/Engine.Texture2D")
    monkeypatch.setattr(
        _FakeUnrealModule.AssetRegistryHelpers,
        "get_asset_registry",
        staticmethod(lambda: texture_registry),
    )
    record = readback.collect_static_mesh_record(fake_unreal, "/Game/Acceptance/SM_SyntheticCube")
    assert record["identity"]["status"] == "unavailable"
    assert record["capabilities"]["identity"] is False
