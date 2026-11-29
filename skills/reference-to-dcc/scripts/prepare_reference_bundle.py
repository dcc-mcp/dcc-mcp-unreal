"""Measure presentation times and export representative PNGs from a video, GIF or still into a fresh portable bundle."""

from pathlib import Path
from runpy import run_path

from dcc_mcp_core.skill import skill_entry, skill_error, skill_success


@skill_entry
def main(**kwargs):
    try:
        operation = run_path(str(Path(__file__).with_name("reference.py")))["prepare"]
        return skill_success("prepare_reference_bundle completed", **operation(**kwargs))
    except (OSError, ValueError, KeyError, TypeError) as error:
        return skill_error("prepare_reference_bundle failed", str(error))
