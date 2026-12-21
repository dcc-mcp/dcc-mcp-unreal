---
name: unreal-niagara
description: >-
  Domain skill — semantic Niagara VFX system authoring, component parameter
  configuration, and preview. Use when creating or editing
  Niagara particle effects, setting float/color/vector parameters,
  spawning Niagara actors, controlling preview playback, or measuring evaluated emission.
  Not for Chaos destruction (unreal-chaos) or material editing
  (unreal-materials).
license: MIT
compatibility: Unreal Engine 5.0+, Python 3.9+; UE 5.8+ for semantic emitter/module/renderer authoring
allowed-tools: Read Bash Write
metadata:
  dcc-mcp:
    dcc: unreal
    version: "0.1.0"
    layer: domain
    stage: authoring
    search-hint: "niagara vfx particle effect emitter system float color vector parameter cascade"
    tags: [unreal, niagara, vfx, particle, emitter, effect, cascade]
    recall-context:
      app_type: unreal
      domain: simulation
      workflow_stage: authoring
      task_category: mutate
    tools: tools.yaml
---

# unreal-niagara (Authoring stage)

Create and configure Niagara VFX systems, spawn them as actors in the
level, set float/color/vector parameters at runtime, inspect basic asset and
component state, and preview particle effects.

`create_niagara_data_channel` accepts only an explicitly observed UE type
registry index. It verifies the persisted channel payload and Global/Islands
routing after save and reopen. Runtime writer/reader frame ordering, GPU
visibility, and PIE teardown require a separate qualified fixture.

`verify_niagara_data_channel_runtime` is the post-run evidence gate for Data
Channels. It records writer/reader timing, visibility path, delayed frame
semantics, unsubscribe, PIE restart and world teardown separately. GPU
visibility is qualified only when its own observation is present.

## Workflow

1. On UE 5.8+, call `author_niagara_system` to create and finalize emitters,
   module stacks, typed inputs, and renderers in one operation. This requires a
   fully loaded interactive Editor; commandlets fail closed before mutation.
2. Use `create_niagara_system` to duplicate a populated system template or create an empty system.
3. Use `spawn_niagara_actor` to place the system in the current level.
4. Configure parameters via `set_niagara_float_parameter`,
   `set_niagara_color_parameter`, and `set_niagara_vector_parameter`.
5. Inspect the system with `get_niagara_system_info`.
6. Reset the system with `reset_niagara_system` during iteration.

When UE 5.8+ official MCP is available with `include_niagara_toolsets: true`,
the `unreal-official-mcp` skill provides additional Niagara authoring tools
through Epic's toolset registry. Prefer the official path for complex
emitter graph authoring.

## Scripts

- `create_niagara_data_channel` — Create and verify a typed NDC asset
- `author_niagara_system` — Author and finalize an emitter/module/renderer graph on UE 5.8+
- `create_niagara_system` — Create an empty system or duplicate a populated system template
- `spawn_niagara_actor` — Spawn a Niagara system as an actor in the level
- `set_niagara_float_parameter` — Set a float parameter on a Niagara component
- `set_niagara_color_parameter` — Set a linear color parameter
- `set_niagara_vector_parameter` — Set a 3D vector parameter
- `get_niagara_system_info` — Resolve an asset or actor and inspect basic component state
- `control_niagara_preview` — Advance, interrupt or restart a selected component
- `inspect_niagara_emission` — Measure evaluated emitter positions and bounds
- `reset_niagara_system` — Deactivate and reactivate a Niagara component

## Match a native effect to a reference

Discover a populated Niagara **system** in the project or enabled plugin content. Pass its asset path as `system_template` to `create_niagara_system` to create an independent system using the existing emitters, renderers, modules and exposed controls. Dependencies referenced by the system remain shared. Set instance parameters on a spawned actor.

Use `control_niagara_preview` for an explicit number of fixed simulation steps, immediate interruption or restart. Use `inspect_niagara_emission` to capture the current evaluated frame and measure particle position samples per emitter in world-space centimeters. Empty or unavailable position attributes are reported separately from observed bounds. Immediate interruption uses a reflected host method or the native adapter bridge on UE 5.5 and newer. Normal world ticking may continue between calls. Compare captures by the returned simulation age. Supply a component name for actors with multiple Niagara components.
