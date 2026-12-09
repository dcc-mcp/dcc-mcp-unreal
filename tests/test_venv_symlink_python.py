"""Regression coverage for venv interpreter paths used by the installer."""

import os
import sys
from pathlib import Path

import pytest

from dcc_mcp_unreal.install_cli import _venv_safe_python_path


def _python_name() -> str:
    return "python.exe" if os.name == "nt" else "python"


def _venv_bin(root: Path, name: str) -> Path:
    return root / name / ("Scripts" if os.name == "nt" else "bin")


def _directory_symlink(link: Path, target: Path) -> None:
    try:
        os.symlink(target, link, target_is_directory=True)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlinks are unavailable: {exc}")


def test_venv_python_symlink_is_not_followed(tmp_path):
    venv_bin = _venv_bin(tmp_path, "venv")
    venv_bin.mkdir(parents=True)
    link = venv_bin / _python_name()
    try:
        os.symlink(sys.executable, link)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlinks are unavailable: {exc}")

    result = _venv_safe_python_path(link)

    assert result == link
    assert result != Path(link).resolve()


def test_symlinked_venv_parent_is_resolved_but_interpreter_link_is_kept(tmp_path):
    """Resolve the parent symlink but keep the final venv interpreter link."""
    real_bin = _venv_bin(tmp_path, "venv")
    real_bin.mkdir(parents=True)
    base = tmp_path / "base-python"
    base.write_bytes(b"")
    interpreter = real_bin / _python_name()
    try:
        os.symlink(base, interpreter)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlinks are unavailable: {exc}")
    link = tmp_path / "venv-link"
    _directory_symlink(link, real_bin)

    result = _venv_safe_python_path(link / _python_name())

    assert result == interpreter
    assert result != base
    assert result != link / _python_name()


def test_dotdot_under_symlinked_parent_uses_filesystem_semantics(tmp_path):
    """`..` on POSIX must follow the symlinked parent, not collapse lexically."""
    real_bin = _venv_bin(tmp_path, "venv")
    real_bin.mkdir(parents=True)
    nested = real_bin / "nested"
    nested.mkdir()
    interpreter = real_bin / _python_name()
    interpreter.write_bytes(b"")
    link = tmp_path / "venv-link"
    _directory_symlink(link, nested)
    decoy = tmp_path / _python_name()
    decoy.write_bytes(b"")

    candidate = link / ".." / _python_name()

    # POSIX resolves `..` after following the symlink; some platforms collapse
    # `..` lexically instead, in which case this case does not apply.
    if (link / "..").resolve() != real_bin:
        pytest.skip("this platform collapses '..' before symlink resolution")

    result = _venv_safe_python_path(candidate)

    assert result == interpreter
    assert result != decoy


def test_next_command_uses_selected_interpreter_alias(tmp_path):
    """The install-plan command must replay the exact interpreter the caller chose."""
    from dcc_mcp_unreal import install_cli

    real_bin = _venv_bin(tmp_path, "venv")
    real_bin.mkdir(parents=True)
    interpreter = real_bin / _python_name()
    interpreter.write_bytes(b"")
    alias = tmp_path / "python-alias"
    try:
        os.symlink(interpreter, alias)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlinks are unavailable: {exc}")

    args = install_cli._parser().parse_args(["install", "--json", "--python", str(alias), "--dcc-path", str(tmp_path)])
    context = {
        "engine_root": tmp_path,
        "python_path": _venv_safe_python_path(alias),
        "project_file": tmp_path / "Sample.uproject",
        "instance_id": None,
    }

    command = install_cli._next_command(args, context)

    assert command[command.index("--python") + 1] == str(_venv_safe_python_path(alias))
    assert command[command.index("--python") + 1] != str(Path(alias).resolve())


def test_failure_next_step_replays_interpreter_alias(tmp_path):
    """Retry commands keep the caller's interpreter alias instead of resolving it."""
    from dcc_mcp_unreal import install_cli

    real_bin = _venv_bin(tmp_path, "venv")
    real_bin.mkdir(parents=True)
    interpreter = real_bin / _python_name()
    interpreter.write_bytes(b"")
    alias = tmp_path / "python-alias"
    try:
        os.symlink(interpreter, alias)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlinks are unavailable: {exc}")

    args = install_cli._parser().parse_args(["install", "--json", "--python", str(alias)])
    step = install_cli._failure_next_step(args, "preflight")

    assert step["command"][step["command"].index("--python") + 1] == str(_venv_safe_python_path(alias))
    assert step["command"][step["command"].index("--python") + 1] != str(Path(alias).resolve())
