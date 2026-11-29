"""Compare registered landmark samples at matching action times."""

from pathlib import Path
from runpy import run_path

from dcc_mcp_core.skill import skill_entry, skill_error, skill_success


@skill_entry
def main(**kwargs):
    try:
        operation = run_path(str(Path(__file__).with_name("measurements.py")))["compare_tracks"]
        return skill_success("Compare registered landmark samples at matching action times.", **operation(**kwargs))
    except (ImportError, OSError, ValueError, KeyError, TypeError) as exc:
        return skill_error("compare_landmark_tracks failed", str(exc))
