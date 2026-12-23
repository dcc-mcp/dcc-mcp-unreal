---
name: unreal-modeling
description: >-
  Domain skill - Bounded Unreal static-mesh modeling acceptance and cross-DCC
  handoff. Export dcc-mcp/model-state@1 with explicit unavailable checks,
  collect static-mesh readback identity, bounds, material slots, LODs, collision,
  build status and source handoff, and evaluate fixed-view review evidence.
license: MIT
compatibility: Unreal Engine 5.0+, Python 3.9+
allowed-tools: Bash Read Write
metadata:
  dcc-mcp:
    dcc: unreal
    version: "0.1.0"
    layer: domain
    stage: verification
    search-hint: "unreal static mesh modeling acceptance model-state model-spec fixed review framing cross-DCC handoff"
    tags: "unreal, static-mesh, modeling, acceptance, verification, handoff"
    recall-context:
      app_type: unreal
      domain: verification
      workflow_stage: verification
      task_category: verify
    tools: tools.yaml
---

# Unreal Modeling

A breadth-first static-mesh acceptance surface for the modeling and asset-import
workflow. It maps bounded Unreal readback into the core
`dcc-mcp/model-state@1` contract and evaluates a strict `dcc-mcp/model-spec@1`
with `dcc_mcp_core.verification`.

## Review framing and unknown semantics

`plan_modeling_review_views` emits the fixed review framing (front, side, top,
three-quarter at 1920x1080, active viewport). `evaluate_modeling_acceptance`
requires matching fixed-view capture metadata; with no captures or an editor
that cannot supply a view, the verdict is `unknown` rather than `pass`.

Unreal does not expose a reliable general-purpose manifold check from Python.
`is_non_manifold` is only asserted for synthetic closed primitives whose
`topology` is declared by a trusted fixture; otherwise `non_manifold` is listed
in `unavailable`. Missing plugin support for Nanite, collision, import-data
handoff, or LOD reads is likewise reported as `unavailable` and rolls up to
`unknown` in the core spec evaluator. Never interpret a partial export or an
observed zero as proof of a passing check.

## Data handling

Use synthetic fixtures and sanitized asset identifiers only. Exported paths are
restricted to `/Game/...`; local disk paths are rejected, but the tools do not
inspect asset names for private identifiers. Callers must sanitize private asset
identifiers before invoking these tools.

## Scripts

- `export_static_mesh_model_state`
- `get_static_mesh_readback`
- `plan_modeling_review_views`
- `evaluate_modeling_acceptance`
