"""Read the visible Unreal Canvas Native graph through the editor plugin."""

import json

from dcc_mcp_core.skill import run_main, skill_entry, skill_success


@skill_entry
def main() -> dict:
    import unreal

    library = getattr(unreal, "DccMcpAutomationLibrary", None)
    read = getattr(library, "get_live_unreal_canvas_json", None)
    snapshot = json.loads(read()) if callable(read) else {"status": "idle", "canvas": None}
    return skill_success("Unreal Canvas queried.", **snapshot)


if __name__ == "__main__":
    run_main(main)
