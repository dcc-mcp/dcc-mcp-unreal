"""Regression tests for the portable Blender -> Unreal showcase scripts.

The scripts are executed inside Blender / Unreal and cannot be imported in the
unit-test environment, so these tests inspect their source directly. They guard
the public-surface rule that no machine-specific paths are checked in.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_DIR = REPO_ROOT / "examples" / "blender_to_ue_lookdev"
SCRIPTS = ("blender_model_prop.py", "ue_lookdev_turntable.py")

# Generic patterns that must never appear in a public example script: absolute
# Windows user-profile paths and per-user tool cache directories.
_FORBIDDEN = (
    re.compile(r"[A-Za-z]:\\+Users\\+", re.IGNORECASE),
    re.compile(r"[A-Za-z]:[\\/].*\\AppData\\", re.IGNORECASE),
    re.compile(r"\\\.gemini\\", re.IGNORECASE),
    re.compile(r"\\scratch\\", re.IGNORECASE),
)


def _source(name: str) -> str:
    return (SCRIPT_DIR / name).read_text(encoding="utf-8")


def test_showcase_scripts_contain_no_machine_specific_paths() -> None:
    for name in SCRIPTS:
        source = _source(name)
        for pattern in _FORBIDDEN:
            assert not pattern.search(source), f"{name} contains a machine-specific path matching {pattern.pattern!r}"


def test_showcase_scripts_use_portable_output_default() -> None:
    for name in SCRIPTS:
        source = _source(name)
        assert "SHOWCASE_OUT_DIR" in source, f"{name} must document SHOWCASE_OUT_DIR override"
        assert "showcase_out" in source, f"{name} must use the portable 'showcase_out' default"
