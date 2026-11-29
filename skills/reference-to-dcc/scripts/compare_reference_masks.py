"""compare reference masks."""

from pathlib import Path
from runpy import run_path

from dcc_mcp_core.skill import skill_entry, skill_error, skill_success


@skill_entry
def main(**kwargs):
    try:
        operation = run_path(str(Path(__file__).with_name("reference.py")))["compare_masks"]
        return skill_success("compare_reference_masks completed", **operation(**kwargs))
    except (OSError, ValueError, KeyError, TypeError) as error:
        return skill_error("compare_reference_masks failed", str(error))
