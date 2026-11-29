"""Evaluate named bone origins on a saved animation clip in component space."""

import math

from dcc_mcp_core.skill import skill_entry, skill_error, skill_success


def sample(animation, bone_names, times_seconds, unreal):
    if not isinstance(animation, unreal.AnimSequence):
        raise ValueError("Select an animation sequence asset")
    if not 1 <= len(bone_names) <= 128 or any(not isinstance(n, str) or not n.strip() for n in bone_names):
        raise ValueError("Supply between 1 and 128 named bones")
    if len(set(bone_names)) != len(bone_names):
        raise ValueError("Bone names must be distinct")
    length = animation.get_editor_property("sequence_length")
    if not 1 <= len(times_seconds) <= 256 or any(
        type(t) not in (int, float) or not math.isfinite(t) or not 0 <= t <= length for t in times_seconds
    ):
        raise ValueError("Supply 1 to 256 timestamps within the clip in seconds")
    if any(a >= b for a, b in zip(times_seconds, times_seconds[1:])):
        raise ValueError("Timestamps must be strictly increasing")
    if not hasattr(animation, "get_anim_pose_at_time") or not hasattr(unreal, "AnimPoseEvaluationOptions"):
        raise ValueError("This editor does not expose animation pose evaluation")
    options = unreal.AnimPoseEvaluationOptions()
    options.set_editor_property("retrieve_additive_as_full_pose", True)
    frames = []
    for t in times_seconds:
        pose = animation.get_anim_pose_at_time(t, options)
        missing = set(bone_names).difference(map(str, pose.get_bone_names()))
        if missing:
            raise ValueError(f"Pose lacks requested bones: {sorted(missing)}")
        points = {}
        for name in bone_names:
            p = pose.get_bone_pose(name, unreal.AnimPoseSpaces.WORLD).translation
            points[name] = [p.x, p.y, p.z]
        frames.append({"time_seconds": t, "points": points})
    return {"space": "unreal_component", "unit": "cm", "samples": frames}


@skill_entry
def main(asset_path, bone_names, times_seconds, **kwargs):
    import unreal

    try:
        track = sample(unreal.load_asset(asset_path), bone_names, times_seconds, unreal)
        return skill_success("Sampled animation landmarks", track=track)
    except Exception as exc:
        return skill_error("Animation sampling failed", str(exc))
