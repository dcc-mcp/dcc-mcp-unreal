"""Measure effect coverage and component count around a tracked subject."""

from pathlib import Path
from runpy import run_path

from dcc_mcp_core.skill import skill_entry, skill_error, skill_success


@skill_entry
def main(**kwargs):
    try:
        operation = run_path(str(Path(__file__).with_name("measurements.py")))["measure_mask_region"]
        return skill_success(
            "Measure effect coverage and component count around a tracked subject.", **operation(**kwargs)
        )
    except (ImportError, OSError, ValueError, KeyError, TypeError) as exc:
        return skill_error("measure_mask_region failed", str(exc))
