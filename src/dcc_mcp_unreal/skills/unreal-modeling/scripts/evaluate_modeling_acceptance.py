"""Evaluate model-state@1 against a strict model-spec@1 and fixed-view evidence."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry, skill_error, skill_success

from dcc_mcp_unreal.modeling_acceptance import ModelingAcceptanceError, evaluate_model_acceptance


@skill_entry
def evaluate_modeling_acceptance(
    state=None, spec=None, review_evidence=None, editor_capabilities=None, **_kwargs
) -> dict:
    """Return pass, fail, or unknown; never treat missing evidence as a pass."""
    if state is None or spec is None:
        return skill_error("Missing state or spec", "Both state and spec objects are required")
    try:
        verdict = evaluate_model_acceptance(
            state,
            spec,
            review_evidence=review_evidence,
            editor_capabilities=editor_capabilities,
        )
    except (ModelingAcceptanceError, ValueError, TypeError) as exc:
        return skill_error("Invalid modeling acceptance input", str(exc))
    return skill_success("Modeling acceptance evaluated", verdict=verdict)
