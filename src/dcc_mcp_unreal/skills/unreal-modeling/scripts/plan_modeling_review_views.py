"""Emit fixed review framing and optionally validate supplied captures."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry, skill_error, skill_success

from dcc_mcp_unreal.modeling_acceptance import (
    DEFAULT_REVIEW_RESOLUTION,
    REVIEW_VIEWS,
    ModelingAcceptanceError,
    evaluate_review_evidence,
    review_view_plan,
)


@skill_entry
def plan_modeling_review_views(
    resolution=None,
    views=None,
    captures=None,
    **_kwargs,
) -> dict:
    """Return the fixed framing plan or evaluate capture metadata against it."""
    try:
        if captures is None:
            result = review_view_plan(
                resolution if resolution is not None else DEFAULT_REVIEW_RESOLUTION,
                views if views is not None else REVIEW_VIEWS,
            )
        else:
            result = evaluate_review_evidence(
                captures,
                resolution=resolution if resolution is not None else DEFAULT_REVIEW_RESOLUTION,
                views=views if views is not None else REVIEW_VIEWS,
            )
    except ModelingAcceptanceError as exc:
        return skill_error("Invalid review framing", str(exc))
    return skill_success("Review framing evaluated", **result)
