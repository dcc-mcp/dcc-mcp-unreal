"""Regression tests for truthful project-specific mutation results."""

from __future__ import annotations

from types import SimpleNamespace

from dcc_mcp_core.runtime.postcondition import POSTCONDITION_SCHEMA_VERSION, UNVERIFIED_FAIL

from dcc_mcp_unreal import __version__, verified_effect_result

WAVE_FIELDS = (
    "door_index",
    "current_wave",
    "count_current_wave",
    "num_current_wave",
    "hidden_enemy_count",
)


def _assert_postcondition_envelope(result: dict, *, verified: bool) -> dict:
    postcondition = result["postcondition"]
    assert postcondition["schema_version"] == POSTCONDITION_SCHEMA_VERSION
    assert postcondition["verified"] is verified
    assert postcondition["policy"] == UNVERIFIED_FAIL
    assert postcondition["method"] == "verified_effect_readback"
    assert postcondition["adapter_version"] == __version__
    assert isinstance(postcondition["host_version"], str) and postcondition["host_version"]
    assert isinstance(postcondition["checks"], list) and len(postcondition["checks"]) == 1
    assert postcondition["checks"][0]["verified"] is verified
    return postcondition


def test_unchanged_wave_recovery_state_fails_the_postcondition():
    state = {
        "door_index": 1,
        "current_wave": 2,
        "count_current_wave": 4,
        "num_current_wave": 4,
        "hidden_enemy_count": 1,
    }

    result = verified_effect_result(
        operation="advance wave after counter soft-lock",
        before=state,
        after=dict(state),
        required_fields=WAVE_FIELDS,
    )

    assert result["success"] is False
    assert result["context"]["outcome"] == "no_effect"
    assert result["context"]["effect_observed"] is False
    assert result["context"]["verification_required"] is True
    assert result["context"]["changed_fields"] == []
    assert result["context"]["unchanged_fields"] == list(WAVE_FIELDS)
    assert result["context"]["error_code"] == "postcondition_not_met"
    assert result["context"]["retryable"] is False
    assert result["context"]["before"] == state
    assert result["context"]["after"] == state
    postcondition = _assert_postcondition_envelope(result, verified=False)
    assert postcondition["expected"] == {"changed_from": state}
    assert postcondition["actual"] == state
    assert postcondition["host_version"] == "unavailable"


def test_changed_required_field_reports_a_verified_effect():
    before = {"current_wave": 2, "hidden_enemy_count": 1}
    after = {"current_wave": 3, "hidden_enemy_count": 1}

    result = verified_effect_result(
        operation="advance wave",
        before=before,
        after=after,
        required_fields=("current_wave", "hidden_enemy_count"),
    )

    assert result["success"] is True
    assert result["context"]["outcome"] == "changed"
    assert result["context"]["effect_observed"] is True
    assert result["context"]["verification_required"] is True
    assert result["context"]["changed_fields"] == ["current_wave"]
    assert result["context"]["unchanged_fields"] == ["hidden_enemy_count"]
    postcondition = _assert_postcondition_envelope(result, verified=True)
    assert postcondition["expected"] == {"changed_from": before}
    assert postcondition["actual"] == after
    assert postcondition["host_version"] == "unavailable"


def test_missing_required_observation_fails_closed():
    result = verified_effect_result(
        operation="advance wave",
        before={"current_wave": 2},
        after={},
        required_fields=("current_wave",),
    )

    assert result["success"] is False
    assert result["context"]["outcome"] == "unobservable"
    assert result["context"]["effect_observed"] is False
    assert result["context"]["error_code"] == "postcondition_unobservable"
    assert result["context"]["missing_before"] == []
    assert result["context"]["missing_after"] == ["current_wave"]
    assert result["context"]["retryable"] is True
    postcondition = _assert_postcondition_envelope(result, verified=False)
    assert "missing_after" in postcondition["checks"][0]["error"]


def test_invalid_or_unbounded_verification_contract_fails_closed():
    cases = [
        {"before": {"wave": 1}, "after": {"wave": 2}, "required_fields": ()},
        {"before": {"wave": {"nested": 1}}, "after": {"wave": 2}, "required_fields": ("wave",)},
        {
            "before": {f"field_{index}": index for index in range(65)},
            "after": {f"field_{index}": index for index in range(65)},
            "required_fields": tuple(f"field_{index}" for index in range(65)),
        },
    ]

    for case in cases:
        result = verified_effect_result(operation="recover state", **case)
        assert result["success"] is False
        assert result["context"]["outcome"] == "unobservable"
        assert result["context"]["effect_observed"] is False
        assert result["context"]["error_code"] == "invalid_postcondition_contract"
        postcondition = _assert_postcondition_envelope(result, verified=False)
        assert postcondition["checks"][0]["error"]


def test_bool_and_int_values_are_distinguished():
    result = verified_effect_result(
        operation="toggle wave flag",
        before={"active": 1},
        after={"active": True},
        required_fields=("active",),
    )

    assert result["success"] is True
    assert result["context"]["outcome"] == "changed"
    assert result["context"]["effect_observed"] is True
    assert result["context"]["changed_fields"] == ["active"]
    _assert_postcondition_envelope(result, verified=True)


def test_host_version_is_recorded_when_unreal_reports_it(monkeypatch):
    fake_ue = SimpleNamespace(
        SystemLibrary=SimpleNamespace(get_engine_version=lambda: "5.7.1-CL12345"),
    )
    monkeypatch.setattr("dcc_mcp_unreal.verified_effect.get_unreal", lambda: fake_ue)

    result = verified_effect_result(
        operation="advance wave",
        before={"current_wave": 1},
        after={"current_wave": 2},
        required_fields=("current_wave",),
    )

    assert result["success"] is True
    postcondition = _assert_postcondition_envelope(result, verified=True)
    assert postcondition["host_version"] == "5.7.1-CL12345"


def test_change_beyond_core_evidence_item_limit_is_still_verified():
    fields = tuple(f"field_{index}" for index in range(20))
    before = {field: 0 for field in fields}
    after = dict(before)
    after["field_19"] = 1

    result = verified_effect_result(
        operation="update late field",
        before=before,
        after=after,
        required_fields=fields,
    )

    assert result["success"] is True
    assert result["context"]["changed_fields"] == ["field_19"]
    postcondition = _assert_postcondition_envelope(result, verified=True)
    assert postcondition["actual"]["_truncated"] is True
