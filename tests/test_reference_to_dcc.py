"""Portable bundle regressions using small, independently generated RGBA frames."""

import json
import runpy
import shutil
import struct
import zlib
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "skills/reference-to-dcc/scripts/reference.py"
reference = runpy.run_path(str(SCRIPT))
pytestmark = pytest.mark.skipif(
    not all(shutil.which(tool) for tool in ("ffmpeg", "ffprobe")), reason="reference media helpers require FFmpeg"
)


def rgba_png(path, rows):
    def chunk(kind, payload):
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload))

    header = struct.pack(">II5B", len(rows[0]), len(rows), 8, 6, 0, 0, 0)
    pixels = b"".join(b"\0" + b"".join(bytes((81, 55, 202, alpha)) for alpha in row) for row in rows)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(pixels)) + chunk(b"IEND", b"")
    )


def test_atlas_keeps_alpha_frame_order_and_scaled_boundaries(tmp_path):
    frames = tmp_path / "input frames"
    frames.mkdir()
    masks = [[0, alpha, 0] for alpha in (32, 160, 251)]
    for filename, mask in zip(("tile1.png", "tile2.png", "tile10.png"), masks):
        rgba_png(frames / filename, [mask, mask])
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps(dict(schema_version=1, durations_us=[15, 35, 75], capture_speed=0.5, source={})))
    atlas = tmp_path / "packed"
    reference["pack"](manifest, frames, atlas)
    metadata = json.loads((atlas / "atlas.json").read_text())
    assert metadata["durations_us"] == [8, 17, 37]
    assert [metadata["columns"], metadata["rows"]] == [2, 2]
    expected = bytes(masks[0] + masks[1]) * 2 + bytes(masks[2] + [0, 0, 0]) * 2
    assert reference["alpha_plane"](atlas / "atlas.png") == expected
    with pytest.raises(ValueError, match="already exists"):
        reference["pack"](manifest, frames, atlas)


def test_gaps_in_an_axial_silhouette_remain_separate_closed_shells(tmp_path):
    mask = tmp_path / "side.png"
    rows = [[0, 255, 0]] * 2 + [[0, 0, 0]] + [[255, 255, 255]] * 2
    rgba_png(mask, rows)
    meta = reference["prepare"](mask, tmp_path / "still")
    assert meta["action_seconds"] == 0
    result = reference["lathe"](mask, tmp_path / "mesh", height=4, segments=6, rows=8)
    mesh = json.loads(Path(result["mesh"]).read_text())
    for face in mesh["faces"]:
        heights = [mesh["vertices"][i][2] for i in face]
        assert not (min(heights) <= 1 and max(heights) >= 3)
    assert reference["compare_masks"](mask, mask)["silhouette_iou"] == 1
    rgba_png(mask, [[255, 0, 255]] * 3)
    with pytest.raises(ValueError, match="interior gap"):
        reference["lathe"](mask, tmp_path / "invalid", height=4)
    assert not (tmp_path / "invalid").exists()


def test_calibrated_glow_matches_display_composite_over_measured_backing(tmp_path):
    np = pytest.importorskip("numpy")
    image = pytest.importorskip("PIL.Image")
    frame = tmp_path / "source.png"
    rgba_png(frame, [[0, 48, 128, 255]])
    target = tmp_path / "linear.png"
    background = [22, 25, 28]
    reference["calibrate_emission"](frame, target, background)
    original = np.asarray(image.open(frame)) / 255
    converted = np.asarray(image.open(target)) / 255
    backing = np.asarray(background) / 255
    expected = original[..., :3] * original[..., 3:] + backing * (1 - original[..., 3:])

    def srgb_to_linear(rgb):
        return np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)

    composite = srgb_to_linear(converted[..., :3]) * converted[..., 3:] + srgb_to_linear(backing) * (
        1 - converted[..., 3:]
    )
    assert np.max(np.abs(composite - srgb_to_linear(expected))) < 0.005
    assert converted[0, 0, 3] == 0


def test_gif_uses_presentation_times_and_portable_provenance(tmp_path):
    image = pytest.importorskip("PIL.Image")
    frames = [image.new("RGB", (4, 3), color) for color in ("red", "green", "blue")]
    source = tmp_path / "private-source-name.gif"
    frames[0].save(source, save_all=True, append_images=frames[1:], duration=[40, 90, 170], loop=0)
    target = tmp_path / "bundle"
    result = reference["prepare"](source, target, capture_speed=0.5, all_frames=True)
    meta = json.loads((target / "reference.json").read_text())
    assert [row["time_seconds"] for row in meta["samples"]] == pytest.approx([0, 0.04, 0.13])
    assert meta["durations_us"] == [40000, 90000, 170000]
    assert result["action_seconds"] == pytest.approx(0.15)
    assert source.name not in json.dumps(meta)
    assert all(Path(row["file"]).name == row["file"] for row in meta["samples"])


def test_square_profile_preserves_pixel_cell_aspect(tmp_path):
    side = tmp_path / "profile.png"
    rgba_png(side, [[0, 255, 255, 0]] * 2)
    result = reference["lathe"](side, tmp_path / "mesh", height=1, segments=8)
    vertices = json.loads(Path(result["mesh"]).read_text())["vertices"]
    for axis in (0, 2):
        extent = max(v[axis] for v in vertices) - min(v[axis] for v in vertices)
        assert extent == pytest.approx(1)
