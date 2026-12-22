"""Minimal Unreal smoke path for static-mesh modeling acceptance evidence.

Run with ``just ue-static-mesh-smoke`` (or ``scripts/run_ue_smoke.ps1 -Mode
static-mesh-modeling``). It creates a synthetic static mesh from transient
geometry only when a builder is available, collects bounded readback, exports
``dcc-mcp/model-state@1``, and exercises fixed review framing without fabricating
a pass. All results are JSON-safe and contain no source project paths.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import unreal
from dcc_mcp_unreal.modeling_acceptance import (
    DEFAULT_REVIEW_RESOLUTION,
    REVIEW_VIEWS,
    evaluate_model_acceptance,
    evaluate_review_evidence,
    export_static_mesh_model_state,
    review_view_plan,
)


def _write_result(result: dict) -> None:
    result_path = os.environ.get("DCC_MCP_UNREAL_TEST_RESULT", "")
    if result_path:
        path = Path(result_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    unreal.log("DCC_MCP_STATIC_MESH_SMOKE=" + json.dumps(result, separators=(",", ":")))


def main() -> dict:
    result = {
        "fixture": "synthetic-static-mesh-modeling",
        "success": False,
        "schema_name": "dcc-mcp/model-state",
        "schema_version": 1,
        "review_framing": review_view_plan(DEFAULT_REVIEW_RESOLUTION, REVIEW_VIEWS),
    }
    try:
        engine_version = str(unreal.SystemLibrary.get_engine_version())
        result["engine_version"] = engine_version
        # A NullRHI commandlet cannot supply fixed viewport evidence; the
        # contract reports unknown instead of claiming a synthetic pass.
        review = evaluate_review_evidence(None)
        result["review_evidence"] = {"status": review["status"], "reason": review["reason"]}
        state = export_static_mesh_model_state([])
        spec = {"checks": ["parts"]}
        verdict = evaluate_model_acceptance(state, spec, review_evidence=review)
        result["model_state"] = {
            "schema_name": state["schema_name"],
            "schema_version": state["schema_version"],
            "partial": state["partial"],
            "unavailable": state["unavailable"],
            "parts": state["parts"],
            "hierarchy": state["hierarchy"],
            "meshes": state["meshes"],
            "objects": state["objects"],
        }
        result["verdict"] = verdict
        result["success"] = state["schema_name"] == "dcc-mcp/model-state" and verdict["status"] == "unknown"
    except Exception as exc:
        result["error"] = str(exc)
    _write_result(result)
    return result


if __name__ == "__main__":
    main()
