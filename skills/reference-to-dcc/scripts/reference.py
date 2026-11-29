"""Portable reference measurements. Run outside a DCC or through the typed skill."""

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
from fractions import Fraction
from itertools import groupby
from pathlib import Path


def binary(name):
    executable = shutil.which(name)
    if not executable:
        raise ValueError(f"{name} is required on PATH")
    return executable


def run(name, *args):
    command = [binary(name), "-v", "error", *map(str, args)]
    result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    if result.returncode:
        raise ValueError(result.stderr.decode(errors="replace")[-1800:] or f"{name} failed")
    return result.stdout


def media_info(path):
    path = Path(path).resolve(strict=True)
    entries = (
        "stream=width,height,avg_frame_rate,duration,pix_fmt:"
        "frame=best_effort_timestamp_time,duration_time,pkt_duration_time"
    )
    data = json.loads(
        run("ffprobe", "-select_streams", "v:0", "-show_entries", entries, "-show_frames", "-of", "json", path)
    )
    streams, frames = data.get("streams", []), data.get("frames", [])
    if not streams or not frames:
        raise ValueError(f"No decodable video frames in {path.name}")
    stream = streams[0]
    pts = [Fraction(f["best_effort_timestamp_time"]) for f in frames]
    if any(b <= a for a, b in zip(pts, pts[1:])):
        raise ValueError("Presentation timestamps are not strictly increasing")
    tail = frames[-1].get("duration_time") or frames[-1].get("pkt_duration_time")
    if not tail or Fraction(tail) <= 0:
        if stream.get("duration") not in (None, "N/A"):
            tail = Fraction(stream["duration"]) - (pts[-1] - pts[0])
        elif len(pts) > 1:
            tail = pts[-1] - pts[-2]
        else:
            tail = 0
    duration = [b - a for a, b in zip(pts, pts[1:])] + [max(Fraction(0), Fraction(tail))]
    if len(frames) == 1 and path.suffix.lower() in {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".exr"}:
        duration = [Fraction(0)]
    return stream, duration


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1048576), b""):
            digest.update(block)
    return digest.hexdigest()


def write_json(path, value):
    path.write_bytes(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False).encode("utf-8"))


def create_directory(output, build):
    destination = Path(output).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        raise ValueError(f"Output already exists: {destination}")
    stage = Path(tempfile.mkdtemp(prefix=".reference-", dir=destination.parent))
    try:
        result = build(stage)
        stage.rename(destination)
        return result
    finally:
        if stage.exists():
            shutil.rmtree(stage)


def frame_size(png):
    with Path(png).open("rb") as file:
        header = file.read(24)
    if header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
        raise ValueError("Expected a PNG frame")
    return [int.from_bytes(header[i : i + 4], "big") for i in (16, 20)]


def prepare(source, output, capture_speed=1.0, samples=12, attribution="", source_url="", all_frames=False):
    source = Path(source).resolve(strict=True)
    if not math.isfinite(capture_speed) or capture_speed <= 0 or not 1 <= samples <= 128:
        raise ValueError("capture_speed must be positive and samples must be between 1 and 128")
    stream, durations = media_info(source)
    count = len(durations)
    ends = []
    elapsed = Fraction(0)
    for d in durations:
        elapsed += d
        ends.append(elapsed)
    # Sample across real elapsed time. Preserve every PTS in the manifest.
    from bisect import bisect_right

    limit = count if all_frames else min(samples, count)
    if limit == count:
        indices = list(range(count))
    else:
        indices = sorted({min(count - 1, bisect_right(ends, elapsed * j / max(1, limit - 1))) for j in range(limit)})

    def build(stage):
        filters = []
        if len(indices) < count:
            expression = "+".join(f"eq(n\\,{i})" for i in indices)
            filters = ["-vf", "select=" + expression]
        run(
            "ffmpeg",
            "-i",
            source,
            "-map",
            "0:v:0",
            *filters,
            "-vsync",
            "0",
            "-pix_fmt",
            "rgba",
            "-start_number",
            "0",
            stage / "sample_%05d.png",
        )
        files = sorted(stage.glob("sample_*.png"))
        if len(files) != len(indices):
            raise ValueError("Decoded frame count differs from the probed timeline")
        result = {
            "schema_version": 1,
            "source": {
                "sha256": sha256(source),
                "url": source_url,
                "attribution": attribution,
            },
            "size": frame_size(files[0]),
            "pixel_format": stream.get("pix_fmt"),
            "capture_speed": capture_speed,
            "durations_us": [round(d * 1000000) for d in durations],
            "duration_seconds": float(elapsed),
            "samples": [
                {"index": i, "file": p.name, "time_seconds": float(ends[i] - durations[i])}
                for i, p in zip(indices, files)
            ],
        }
        write_json(stage / "reference.json", result)
        return {
            "manifest": str(Path(output).resolve() / "reference.json"),
            "size": result["size"],
            "frames": count,
            "samples": len(files),
            "capture_seconds": float(elapsed),
            "action_seconds": float(elapsed) * capture_speed,
        }

    return create_directory(output, build)


def natural(path):
    return tuple((0, int(s)) if s.isdigit() else (1, s.casefold()) for s in re.split(r"(\d+)", path.name))


def alpha_plane(path):
    return run(
        "ffmpeg",
        "-i",
        Path(path).resolve(),
        "-frames:v",
        "1",
        "-vf",
        "format=rgba,alphaextract",
        "-pix_fmt",
        "gray",
        "-f",
        "rawvideo",
        "pipe:1",
    )


def has_alpha(path):
    with path.open("rb") as image:
        header = image.read(33)
        if header[25] in (4, 6):
            return True
        while True:
            chunk = image.read(8)
            if len(chunk) != 8 or chunk[4:] in (b"IDAT", b"IEND"):
                return False
            if chunk[4:] == b"tRNS":
                return True
            image.seek(int.from_bytes(chunk[:4], "big") + 4, 1)


def compare_masks(reference, render, threshold=128):
    """Measure two registered PNG mattes in the same pixel coordinate system."""
    size = frame_size(reference)
    if size != frame_size(render):
        raise ValueError("Use the same camera canvas and pixel dimensions for both masks")
    if not 1 <= threshold <= 255:
        raise ValueError("Alpha threshold must be in [1, 255]")
    lut = bytes(int(i >= threshold) for i in range(256))
    planes = [alpha_plane(path) for path in (reference, render)]
    if any(len(p) != size[0] * size[1] for p in planes):
        raise ValueError("Incomplete alpha plane")
    expected, actual = [p.translate(lut) for p in planes]
    if expected.count(b"\x01") == len(expected):
        raise ValueError("Reference mask fills the canvas; supply an isolated subject")
    intersection = (int.from_bytes(expected, "little") & int.from_bytes(actual, "little")).to_bytes(
        len(actual), "little"
    )
    common = intersection.count(b"\x01")
    missed = expected.count(b"\x01") - common
    extra = actual.count(b"\x01") - common
    union = common + missed + extra
    return dict(
        size=size,
        threshold=threshold,
        silhouette_iou=common / union if union else None,
        overlap_pixels=common,
        missing_pixels=missed,
        excess_pixels=extra,
        alpha_mean_absolute_error=sum(abs(a - b) for a, b in zip(*planes)) / (255 * len(actual)),
    )


def calibrate_emission(source, target, backdrop):
    """Preserve a display-space glow over its measured backing in a linear renderer."""
    try:
        import numpy as np
        from PIL import Image
    except ImportError as exc:
        raise ValueError("Emission calibration requires NumPy and Pillow in the processing environment") from exc

    def linear(values):
        return np.where(values <= 0.04045, values / 12.92, ((values + 0.055) / 1.055) ** 2.4)

    def display(values):
        return np.where(values <= 0.0031308, 12.92 * values, 1.055 * values ** (1 / 2.4) - 0.055)

    bg = np.asarray(backdrop, dtype=np.float32) / 255
    with Image.open(source) as frame:
        rgba = np.asarray(frame.convert("RGBA"), dtype=np.float32) / 255
    alpha = rgba[:, :, 3:4]
    bg_linear = linear(bg)
    expected = linear(rgba[:, :, :3] * alpha + bg * (1 - alpha))
    delta = expected - bg_linear
    bounds = np.where(delta >= 0, delta / np.maximum(1 - bg_linear, 1e-7), -delta / np.maximum(bg_linear, 1e-7))
    coverage = np.maximum(linear(alpha), bounds.max(axis=2, keepdims=True)).clip(0, 1)
    foreground = np.clip(bg_linear + delta / np.maximum(coverage, 1e-7), 0, 1)
    output = np.concatenate((display(foreground), coverage), axis=2)
    Image.fromarray(np.rint(output * 255).astype(np.uint8)).save(target)


def pack(manifest, frame_folder, output, max_side=8192, emission_background_rgb=None):
    meta = json.loads(Path(manifest).read_text(encoding="utf-8"))
    if meta.get("schema_version") != 1:
        raise ValueError("Unsupported reference manifest")
    durations = meta["durations_us"]
    if emission_background_rgb is not None and (
        len(emission_background_rgb) != 3
        or any(type(v) is not int or not 0 <= v <= 255 for v in emission_background_rgb)
    ):
        raise ValueError("Supply three sRGB background bytes for emission calibration")
    speed = meta["capture_speed"]
    if not math.isfinite(speed) or speed <= 0 or max_side < 1:
        raise ValueError("Invalid capture speed or atlas limit")
    if any(type(t) is not int or t < 0 or (len(durations) > 1 and t == 0) for t in durations):
        raise ValueError("Invalid reference frame durations")
    # Scale boundaries, then difference them to avoid cumulative rounding drift.
    boundaries = [0]
    elapsed = 0
    for duration in durations:
        elapsed += duration
        boundaries.append(round(elapsed * speed))
    playback = [b - a for a, b in zip(boundaries, boundaries[1:])]
    if len(playback) > 1 and min(playback) < 1:
        raise ValueError("Playback duration below microsecond precision")
    frames = sorted(Path(frame_folder).resolve(strict=True).glob("*.png"), key=natural)
    if not frames or len(frames) != len(durations):
        raise ValueError("Supply exactly one RGBA frame per original timestamp in natural filename order")
    w, h = frame_size(frames[0])
    columns = min(max_side // w, max(1, math.ceil(math.sqrt(len(frames) * h / w))))
    if not columns or math.ceil(len(frames) / columns) * h > max_side:
        columns = max_side // w
    if not columns or math.ceil(len(frames) / columns) * h > max_side:
        raise ValueError("Atlas exceeds max_side; resize the source tiles or split the shot")
    rows = math.ceil(len(frames) / columns)

    def build(stage):
        transparent = False
        visible = False
        for i, p in enumerate(frames):
            if frame_size(p) != [w, h]:
                raise ValueError("All tiles must share one canvas and pivot")
            if not has_alpha(p):
                raise ValueError(f"Missing alpha channel or transparency chunk in {p.name}")
            alpha = alpha_plane(p)
            if len(alpha) != w * h:
                raise ValueError("Incomplete alpha readback")
            transparent |= min(alpha) < 255
            visible |= max(alpha) > 0
            target = stage / f"tile_{i:07d}.png"
            if emission_background_rgb is not None:
                calibrate_emission(p, target, emission_background_rgb)
            else:
                try:
                    os.link(p, target)
                except OSError:
                    shutil.copyfile(p, target)
        if not visible or not transparent:
            raise ValueError("A usable isolated matte requires both visible and transparent pixels")
        run(
            "ffmpeg",
            "-start_number",
            "0",
            "-i",
            stage / "tile_%07d.png",
            "-vf",
            f"format=rgba,tile={columns}x{rows}:color=black@0",
            "-frames:v",
            "1",
            stage / "atlas.png",
        )
        for tile in stage.glob("tile_*.png"):
            tile.unlink()
        data = {
            "schema_version": 1,
            "image": "atlas.png",
            "tile_size": [w, h],
            "columns": columns,
            "rows": rows,
            "frame_count": len(frames),
            "alpha": "straight",
            "durations_us": playback,
            "source": meta["source"],
        }
        if emission_background_rgb is not None:
            data["linear_emission_background_srgb"] = emission_background_rgb
        write_json(stage / "atlas.json", data)
        return dict(manifest=str(Path(output).resolve() / "atlas.json"), grid=[columns, rows], frames=len(frames))

    return create_directory(output, build)


def lathe(mask, output, height, segments=48, rows=64, threshold=128):
    w, h = frame_size(mask)
    if (
        not math.isfinite(height)
        or height <= 0
        or not 3 <= segments <= 256
        or not 2 <= rows <= 256
        or not 1 <= threshold <= 255
    ):
        raise ValueError("Invalid lathe dimensions or alpha threshold")
    alpha = alpha_plane(mask)
    if len(alpha) != w * h or min(alpha) >= threshold:
        raise ValueError("Supply an isolated transparent side-view silhouette")
    spans = []
    midpoints = []
    for y in range(h):
        line = alpha[y * w : (y + 1) * w]
        start = next((i for i, p in enumerate(line) if p >= threshold), None)
        if start is not None:
            end = w - 1 - next(i for i, p in enumerate(reversed(line)) if p >= threshold)
            if any(p < threshold for p in line[start : end + 1]):
                raise ValueError("Side profile has an interior gap; use a multiview geometry route")
            spans.append((y, (end - start + 1) * 0.5))
            midpoints.append((end + start) / 2)
    if len(spans) < 2:
        raise ValueError("The lathe requires a measurable vertical profile")
    radius = max(r for _, r in spans)
    axis_error = (max(midpoints) - min(midpoints)) / max(1, 2 * radius)
    if axis_error > 0.1:
        raise ValueError(f"Unstable symmetry axis ({axis_error:.1%} of silhouette width); fit another model")
    scale = height / (spans[-1][0] - spans[0][0] + 1)
    vertices = []
    faces = []
    for _, adjacent in groupby(enumerate(spans), key=lambda row: row[1][0] - row[0]):
        component = [span for _, span in adjacent]
        if len(component) < 2:
            raise ValueError("Profile contains an unresolved single-pixel component")
        samples = max(2, round(rows * len(component) / len(spans)))
        chosen = {round(i * (len(component) - 1) / (samples - 1)) for i in range(samples)}
        for i in range(1, len(component)):
            if abs(component[i][1] - component[i - 1][1]) > radius * 0.04:
                chosen.update((i - 1, i))
        first = len(vertices)
        for i in sorted(chosen, reverse=True):
            y, r = component[i]
            # Fit the end caps to pixel-cell boundaries on both axes.
            offset_from_center = 0.5 if i == 0 else -0.5 if i == len(component) - 1 else 0.0
            z = (spans[-1][0] + 0.5 - y + offset_from_center) * scale
            offset = len(vertices)
            for j in range(segments):
                theta = 2 * math.pi * j / segments
                vertices.append([r * scale * math.cos(theta), r * scale * math.sin(theta), z])
                if offset > first:
                    a = offset + j
                    b = offset + (j + 1) % segments
                    faces.append([a - segments, b - segments, b, a])
        faces.append(list(reversed(range(first, first + segments))))
        faces.append(list(range(len(vertices) - segments, len(vertices))))

    def build(stage):
        write_json(stage / "mesh.json", {"vertices": vertices, "faces": faces})
        return {
            "mesh": str(Path(output).resolve() / "mesh.json"),
            "vertices": len(vertices),
            "faces": len(faces),
            "axis_drift_fraction": axis_error,
            "height": height,
            "assumption": "axial symmetry",
        }

    return create_directory(output, build)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="operation", required=True)
    prep = commands.add_parser("prepare")
    prep.add_argument("source")
    prep.add_argument("output")
    prep.add_argument("--capture-speed", type=float, default=1.0)
    prep.add_argument("--samples", type=int, default=12)
    prep.add_argument("--all-frames", action="store_true")
    prep.add_argument("--source-url", default="")
    prep.add_argument("--attribution", default="")
    atlas = commands.add_parser("pack")
    atlas.add_argument("manifest")
    atlas.add_argument("frame_folder")
    atlas.add_argument("output")
    atlas.add_argument("--max-side", type=int, default=8192)
    atlas.add_argument("--emission-background-rgb", type=int, nargs=3)
    profile = commands.add_parser("lathe")
    profile.add_argument("mask")
    profile.add_argument("output")
    profile.add_argument("height", type=float)
    profile.add_argument("--segments", type=int, default=48)
    profile.add_argument("--rows", type=int, default=64)
    compare = commands.add_parser("compare")
    compare.add_argument("reference")
    compare.add_argument("render")
    compare.add_argument("--threshold", type=int, default=128)
    values = vars(parser.parse_args())
    function = {"prepare": prepare, "pack": pack, "lathe": lathe, "compare": compare_masks}[values.pop("operation")]
    print(json.dumps(function(**values), ensure_ascii=False))
