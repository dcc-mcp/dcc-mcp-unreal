import json
import runpy
from pathlib import Path

import pytest

MODULE = Path(__file__).resolve().parents[1] / "skills/reference-to-dcc/scripts/measurements.py"
measure = runpy.run_path(str(MODULE))


def track_file(path, points, time=0):
    track = {"unit": "px", "space": "registered", "samples": [{"time_seconds": time, "points": points}]}
    path.write_text(json.dumps(track), encoding="utf-8")
    return path


def test_landmarks_report_rotation_missing_evidence_and_wrong_time(tmp_path):
    ref = track_file(tmp_path / "a.json", {"pivot": [0, 0], "tip": [2, 0], "marker": [2, 3]})
    render = track_file(tmp_path / "b.json", {"pivot": [0, 0], "tip": [0, 2]})
    result = measure["compare_tracks"](ref, render, [["pivot", "tip"]])
    assert result["worst_landmark"]["name"] == "tip"
    assert result["segment_angles"][0]["error_degrees"] == pytest.approx(90)
    assert result["missing_from_render"] == [{"name": "marker", "time_seconds": 0}]
    track_file(render, {"pivot": [0, 0]}, time=0.1)
    with pytest.raises(ValueError, match="same observation times"):
        measure["compare_tracks"](ref, render)


def test_annular_density_is_invariant_to_matched_scale(tmp_path):
    Image = pytest.importorskip("PIL.Image")
    pytest.importorskip("cv2")
    alpha = Image.new("L", (12, 12))
    for point in [(5, 5), (5, 8), (1, 5)]:
        alpha.putpixel(point, 255)
    frame = Image.new("RGBA", alpha.size)
    frame.putalpha(alpha)
    values = []
    for factor in [1, 2]:
        path = tmp_path / f"scale-{factor}.png"
        frame.resize((12 * factor, 12 * factor), Image.Resampling.NEAREST).save(path)
        center = [5 * factor + (factor - 1) / 2] * 2
        values.append(measure["measure_mask_region"](path, center, 5 * factor, [0.35, 0.95], 128, [0, 0.1]))
    assert [v["component_count"] for v in values] == [2, 2]
    assert values[0]["area_per_scale_squared"] == values[1]["area_per_scale_squared"]
