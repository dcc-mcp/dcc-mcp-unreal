"""Regression coverage for venv interpreter paths used by the installer."""

import os
import sys
from pathlib import Path

import pytest

from dcc_mcp_unreal.install_cli import _venv_safe_python_path


def test_venv_python_symlink_is_not_followed(tmp_path):
    venv_bin = tmp_path / "venv" / ("Scripts" if os.name == "nt" else "bin")
    venv_bin.mkdir(parents=True)
    link = venv_bin / ("python.exe" if os.name == "nt" else "python")
    try:
        os.symlink(sys.executable, link)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlinks are unavailable: {exc}")

    result = _venv_safe_python_path(link)

    assert result == link
    assert result != Path(link).resolve()
