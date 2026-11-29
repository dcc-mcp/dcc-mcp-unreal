import runpy
from pathlib import Path
from types import SimpleNamespace

import pytest

SCRIPT = (
    Path(__file__).resolve().parents[1]
    / "src/dcc_mcp_unreal/skills/unreal-assets/scripts/sample_animation_landmarks.py"
)


def test_evaluates_component_space_and_rejects_identity_fallback():
    class Options:
        def set_editor_property(self, name, value):
            assert name == "retrieve_additive_as_full_pose"
            self.full_pose = value

    class Clip:
        def get_editor_property(self, name):
            return 0.5

        def get_anim_pose_at_time(self, time, options):
            assert options.full_pose

            def get_bone_pose(name, space):
                assert space == "component"
                return SimpleNamespace(translation=SimpleNamespace(x=time, y=0, z=0))

            return SimpleNamespace(get_bone_names=lambda: ["joint"], get_bone_pose=get_bone_pose)

    api = SimpleNamespace(
        AnimSequence=Clip, AnimPoseEvaluationOptions=Options, AnimPoseSpaces=SimpleNamespace(WORLD="component")
    )
    sample = runpy.run_path(str(SCRIPT))["sample"]
    track = sample(Clip(), ["joint"], [0, 0.5], api)
    assert track["samples"][-1]["points"] == {"joint": [0.5, 0, 0]}
    with pytest.raises(ValueError, match="lacks requested"):
        sample(Clip(), ["other"], [0.1], api)
    with pytest.raises(ValueError, match="within the clip"):
        sample(Clip(), ["joint"], [1], api)
