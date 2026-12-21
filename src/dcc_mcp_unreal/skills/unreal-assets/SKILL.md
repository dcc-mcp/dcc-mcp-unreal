---
name: unreal-assets
description: >-
  Domain skill - Unreal Engine Content Browser asset management: list, import,
  export, inspect, and delete assets. Use for package and asset operations in
  the Unreal Editor. Not for actor placement or transforms - use unreal-actors
  for that.
license: MIT
compatibility: Unreal Engine 5.0+, Python 3.9+
allowed-tools: Bash Read Write
metadata:
  dcc-mcp:
    dcc: unreal
    version: "0.1.0"
    layer: domain
    stage: interchange
    search-hint: "unreal content browser asset registry import export delete fbx texture package"
    tags: "unreal, assets, content-browser, import, export, pipeline"
    recall-context:
      app_type: unreal
      domain: interchange
      workflow_stage: interchange
      task_category: mutate
    tools: tools.yaml
---

# Unreal Assets

## Detailed import verification

`import_asset` refuses a destination containing pre-existing unsaved assets.
After the synchronous import, it explicitly saves returned objects and assets
newly created or dirtied by that import inside the destination, including
materials and textures omitted from `AssetImportTask.imported_object_paths`.
The `persistence` receipt lists successful saves and failures. A partial save
returns an error while leaving imported assets available for inspection; it is
not rolled back. Saving is not a fresh-session reload verification.

Call `get_asset_info` with an exact object path, `include_dependencies: true`
and `include_details: true` after import. Details report each observation as
`observed` (including a real zero/empty value) or `unavailable` with a reason.
Static meshes include per-LOD render vertices/triangles/sections, section-to-slot
mapping, screen sizes, local bounds in centimeters, collision counts, material
slots, parent materials, global parameters and package dirty state. Material
property readbacks and instance overrides are raw evidence, not a synthesized
effective shader result. Layer parameters are outside the global parameter scope.

Direct dependency load checks exclude script packages explicitly. This is not a
recursive dependency closure or proof of saved disk state. Native SpeedTree wind
binding is not reflected by this contract; shader parameters are not dynamic wind
validation. The tool does not save assets, change the level or render a preview.

## Houdini -> Unreal interchange manifest

`import_interchange_manifest` consumes a typed JSON sidecar manifest describing
offline-baked Houdini outputs (baked HDA geometry and COPS/Copernicus PBR
textures). It validates the manifest with a pure-Python contract, then delegates
each import to `import_asset` and (optionally) the material build to
`create_texture_material`. Colour space is derived from each texture's PBR map
type: base colour / emissive are sRGB, while normal / roughness / metallic /
AO / opacity / displacement are linear (`non_color_texture=true`). Naming and the
target `/Game` folder come from the manifest.

Unit scale (m -> cm) and up-axis (Y -> Z) conversions are baked by the Houdini
producer at export time and **declared** in the manifest; the consumer validates
and surfaces them as readback (`coordinate_system.unit_scale`,
`unit_conversion_required`, `axis_conversion_required`) for `get_asset_info`
verification, and never double-applies a scale. No Houdini Engine plugin, HAPI
session, or live link is required on the Unreal side.

Use `validate_only=true` to dry-run the contract without an Unreal runtime. The
full, portable field reference is in
[references/INTERCHANGE_MANIFEST.md](references/INTERCHANGE_MANIFEST.md); the
authoritative constants and normalization live in
`scripts/_interchange_manifest.py`.

Tools for Content Browser asset discovery, import, export, inspection, and deletion.

## Incremental asset handoff

Use `plan_asset_handoff` after a fresh Asset Registry observation to produce a
deterministic dependency closure, copy list, destination paths, baseline-shared
assets, and separate missing-reference results. The plan is read-only and never
overwrites a destination. After an explicit external copy or reference update,
use `verify_asset_handoff` to inspect the translated roots again. A successful
plan does not prove that files were copied or that runtime string loads are
covered. Missing dependencies and pre-existing missing references remain
separate in both results.

Static Groom imports require `HairStrands` and `AlembicHairImporter`. Generic
imports of `.usd`, `.usda`, `.usdc`, or `.usdz` require `USDImporter`. These
dependencies are checked before an import task or Content Browser mutation is
created, and failures include the exact missing plugin names.

## Scripts

- `list_assets`
- `import_asset`
- `import_interchange_manifest`
- `import_groom_cache`
- `import_static_groom`
- `export_asset`
- `get_asset_info`
- `delete_asset`
- `create_ocio_configuration`

## Sample imported motion

Use `sample_animation_landmarks` with an animation sequence, named bones and increasing clip times in seconds. The returned `track.samples` contains evaluated bone origins in Unreal component-space centimeters. Convert basis and units into the comparison space before auditing an interchange. A packaged-game capture additionally measures runtime animation blending and actor movement.
