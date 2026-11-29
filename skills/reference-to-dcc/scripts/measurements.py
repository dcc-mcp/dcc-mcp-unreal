"""Measure registered landmark tracks and subject-relative effect masks."""

import json
import math
from pathlib import Path
from statistics import median


def load_track(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    for key in ("space", "unit"):
        if not isinstance(data.get(key), str) or not data[key].strip():
            raise ValueError(f"Track needs a {key} label")
    rows = data["samples"]
    if not rows:
        raise ValueError("Track has no samples")
    previous = -math.inf
    dimension = None
    for row in rows:
        time = row["time_seconds"]
        if type(time) not in (int, float) or not math.isfinite(time) or time <= previous:
            raise ValueError("Track times must be finite and strictly increasing")
        previous = time
        if not isinstance(row["points"], dict):
            raise ValueError("Expected a map of visible landmark names to positions")
        for name, point in row["points"].items():
            if not name or not isinstance(point, list) or len(point) not in (2, 3):
                raise ValueError("Expected named 2D or 3D landmarks")
            if any(type(v) not in (int, float) or not math.isfinite(v) for v in point):
                raise ValueError("Non-finite landmark coordinates")
            dimension = dimension or len(point)
            if len(point) != dimension:
                raise ValueError("Landmark dimensions must be consistent")
    return data


def compare_tracks(reference, render, segments=()):
    """Compare the same requested observation times, preserving missing evidence."""
    src, dst = load_track(reference), load_track(render)
    if (src["space"], src["unit"]) != (dst["space"], dst["unit"]):
        raise ValueError("Register both tracks to the same space and unit first")
    if len(src["samples"]) != len(dst["samples"]):
        raise ValueError("Sample both tracks at the same observation times")
    if any(
        len(pair) != 2 or pair[0] == pair[1] or not all(isinstance(n, str) and n for n in pair) for pair in segments
    ):
        raise ValueError("Each segment needs two distinct landmark names")
    distances = []
    angles = []
    missing = []
    for source, target in zip(src["samples"], dst["samples"]):
        t = source["time_seconds"]
        if not math.isclose(t, target["time_seconds"], rel_tol=0, abs_tol=1e-9):
            raise ValueError("Sample both tracks at the same observation times")
        a, b = source["points"], target["points"]
        for name, point in a.items():
            if name not in b:
                missing.append({"time_seconds": t, "name": name})
                continue
            distances.append({"time_seconds": t, "name": name, "error": math.dist(point, b[name])})
        for start, end in segments:
            if not all(name in points for name in (start, end) for points in (a, b)):
                continue
            u, v = [[e - s for s, e in zip(points[start], points[end])] for points in (a, b)]
            norms = math.hypot(*u) * math.hypot(*v)
            if norms:
                cosine = sum(i * j for i, j in zip(u, v)) / norms
                angle = math.degrees(math.acos(max(-1, min(1, cosine))))
                angles.append({"time_seconds": t, "segment": [start, end], "error_degrees": angle})
    if not distances:
        raise ValueError("No commonly observed landmarks")
    return {
        "unit": src["unit"],
        "median_distance": median(row["error"] for row in distances),
        "worst_landmark": max(distances, key=lambda row: row["error"]),
        "landmarks": distances,
        "segment_angles": angles,
        "missing_from_render": missing,
    }


def measure_mask_region(mask, center_px, scale_px, radii, threshold, component_area_range):
    """Measure coverage and connected marks at radii expressed in subject lengths."""
    import cv2
    import numpy as np
    from PIL import Image

    if (
        len(center_px) != 2
        or len(radii) != 2
        or len(component_area_range) != 2
        or not all(math.isfinite(v) for v in (*center_px, scale_px, *radii, *component_area_range))
        or scale_px <= 0
        or not 0 <= radii[0] < radii[1]
        or not 0 <= component_area_range[0] <= component_area_range[1]
        or type(threshold) is not int
        or not 1 <= threshold <= 255
    ):
        raise ValueError("Invalid center, scale, annulus, area limits or alpha threshold")
    with Image.open(mask) as image:
        if image.format != "PNG" or ("A" not in image.getbands() and "transparency" not in image.info):
            raise ValueError("Supply a PNG with an explicit alpha matte")
        alpha = np.asarray(image.convert("RGBA").getchannel("A"))
    inside = alpha >= threshold
    y, x = np.ogrid[: alpha.shape[0], : alpha.shape[1]]
    radius_sq = ((x - center_px[0]) ** 2 + (y - center_px[1]) ** 2) / scale_px**2
    annulus = (radius_sq >= radii[0] ** 2) & (radius_sq <= radii[1] ** 2)
    visible = int(annulus.sum())
    if not visible:
        raise ValueError("Region has no sampled pixels on the canvas")
    pixels = int((inside & annulus).sum())
    _, _, stats, centers = cv2.connectedComponentsWithStats(inside.astype(np.uint8), connectivity=8)
    areas = stats[1:, cv2.CC_STAT_AREA] / scale_px**2
    distances = np.linalg.norm(centers[1:] - center_px, axis=1) / scale_px
    counted = (
        (distances >= radii[0])
        & (distances <= radii[1])
        & (areas >= component_area_range[0])
        & (areas <= component_area_range[1])
    )
    return {
        "visible_region_pixels": visible,
        "foreground_pixels": pixels,
        "area_per_scale_squared": pixels / scale_px**2,
        "visible_region_coverage": pixels / visible,
        "component_count": int(counted.sum()),
    }
