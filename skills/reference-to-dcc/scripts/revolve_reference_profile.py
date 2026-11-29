"""revolve reference profile."""

from pathlib import Path
from runpy import run_path

from dcc_mcp_core.skill import skill_entry, skill_error, skill_success


@skill_entry
def main(**kwargs):
    try:
        operation = run_path(str(Path(__file__).with_name("reference.py")))["lathe"]
        return skill_success("revolve_reference_profile completed", **operation(**kwargs))
    except (OSError, ValueError, KeyError, TypeError) as error:
        return skill_error("revolve_reference_profile failed", str(error))
