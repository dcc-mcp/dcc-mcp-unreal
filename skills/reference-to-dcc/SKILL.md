---
name: reference-to-dcc
description: Recreate editable motion, geometry and effects from a still, GIF or video. Measure frame timing, compare landmarks and silhouettes, and tune effect density against a registered reference.
license: MIT
metadata:
  dcc-mcp:
    dcc: any
    version: "0.1.0"
    layer: domain
    stage: authoring
    tags: [reference, animation, modeling, vfx, measurement]
    search-hint: "reference video GIF pose match particles smoke silhouettes motion transfer"
    recall-context:
      app_type: any
      domain: workflow
      workflow_stage: authoring
      task_category: verify
    tools: tools.yaml
---

# Recreate from reference

Identify the editable deliverable, available viewpoints and runtime behavior. Keep the footage in the review workspace. Record public attribution and redistribution terms for assets used in the deliverable.

## Establish a common timeline and projection

Use `prepare_reference_bundle` with a local source and a fresh output directory. It measures presentation times with FFprobe and decodes PNGs with FFmpeg. Set `all_frames` for a disputed motion interval. Recording speed is an input. Multiply elapsed capture time by `capture_speed` to obtain action time. A still has zero duration.

Match perspective against stable scene landmarks. Track the subject center and a visible length in each view. Mark cuts, occlusions, contacts and changes in facing. Keep observations used to fit the shot separate from held-out frames used to assess it. For missing source assets, discover a licensed provider by shape, material, compatible skeleton or motion. Record its public provenance.

## Author and measure

| Result | Authoring and verification |
| --- | --- |
| Editable character or prop motion | Key the observed landmarks on the rig. Sample evaluated bone origins at the same action times before and after import. Blender rigging and Unreal assets expose `sample_animation_landmarks` on supported adapters. Align axes, units, origin and landmark names explicitly. For a single-view reference, project into registered pixel space and mark hidden depth as inferred. |
| Orbitable particles, trails, fluid or smoke | Discover a native emitter or solver on the target host. Fit source position, trajectories, timing, spread and lifetime. Bake or simulate the interval. Compare an isolated effect pass and a full scene render at the same action times. |
| Fixed-view animated material | Supply isolated straight-alpha PNGs in natural frame order to `pack_reference_atlas`. The resulting atlas retains individual frame durations. Import it into a UV material in the target DCC. Check the alpha on two backgrounds and the transition to the final tile. |
| Geometry | Fit dimensions and silhouettes in registered views. For an axially symmetric object, `revolve_reference_profile` emits vertices and faces from a transparent side profile and a supplied height. Use calibrated multiview reconstruction for shapes with asymmetric or hidden features. |

Use `compare_reference_masks` for silhouette overlap and soft-alpha error. To compare peripheral density at different framings, call `measure_mask_region` on each isolated effect or color matte. Supply its tracked center in pixel-index coordinates, subject length in pixels, inner and outer radius in subject lengths, alpha threshold and inclusive component area range in squared subject lengths. Use matching rules for both images and inspect clipped regions. Connected marks count visible image components. Runtime particle counts require emitter telemetry. This operation needs Pillow, NumPy and OpenCV in the processing interpreter. The optional atlas glow calibration needs Pillow and NumPy.

Use `compare_landmark_tracks` on two UTF-8 JSON files. Each file contains a `space` label, a `unit` label and an ordered `samples` list. Each sample contains `time_seconds` and a `points` map from landmark name to a 2D or 3D position. Omit unobserved reference landmarks. Evaluate the target at those same timestamps. Optional `segments` pairs measure direction error. Inspect the worst frame and missing landmarks alongside median distance. Evaluate held-out frames separately. For transfer, compare the source bake and imported clip in a shared 3D basis. For continuity, inspect neighboring samples through contact, reversal and recovery.

## Validate runtime behavior

Render one uninterrupted take from the matched camera. Replay the same seed and input timeline from another fixed view and while orbiting. Compare the world-space landmark and emitter tracks across those runs. Exercise repeated input, a turn before emission, a turn after emission, and cancellation followed by a fresh cast when the requested effect supports them. Record the action clock and live particle counts so camera changes and active interruptions can be distinguished.

Open the native project or packaged build without reference plates and record its output. Keep the fixed-view render and interactive validation identifiable by camera, action time, resolution and playback cadence. Pass scene paths, bone mappings, thresholds, camera transforms and solver parameters as shot inputs.
