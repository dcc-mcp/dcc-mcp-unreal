"""Regression coverage for venv interpreter paths used by the installer."""

import os
import sys
from pathlib import Path

import pytest

from dcc_mcp_unreal import install_cli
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


def test_symlinked_venv_bin_directory_is_preserved(tmp_path):
    """CPython looks for pyvenv.cfg beside the interpreter's lexical path."""
    venv = tmp_path / "venv"
    external_bin = tmp_path / "external"
    external_bin.mkdir()
    interpreter = external_bin / _python_name()
    interpreter.write_bytes(b"")
    link = venv / "bin"
    _directory_symlink(link, external_bin)

    result = _venv_safe_python_path(link / _python_name())

    assert result == link / _python_name()
    assert result != interpreter


def test_dot_segments_are_normalized_without_resolving_links(tmp_path):
    """Lexical normalization removes `..` while keeping venv directory aliases."""
    venv = tmp_path / "venv"
    interpreter = venv / "bin" / _python_name()
    interpreter.parent.mkdir(parents=True)
    interpreter.write_bytes(b"")

    candidate = venv / "bin" / ".." / "bin" / _python_name()
    assert _venv_safe_python_path(candidate) == interpreter
    assert _venv_safe_python_path(interpreter) == interpreter


def test_venv_python_symlink_is_lexically_normalized(tmp_path):
    """A venv `python` symlink is never followed to the base interpreter."""
    venv_bin = _venv_bin(tmp_path, "venv")
    venv_bin.mkdir(parents=True)
    link = venv_bin / _python_name()
    try:
        os.symlink(sys.executable, link)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlinks are unavailable: {exc}")

    messy = venv_bin / ".." / venv_bin.name / link.name
    result = _venv_safe_python_path(messy)

    assert result == link
    assert result != Path(link).resolve()


def test_next_command_uses_selected_interpreter_alias(tmp_path):
    """The install-plan command must replay the exact interpreter the caller chose."""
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


def test_target_runtime_preserves_lexical_distribution_root(tmp_path):
    """A symlinked distribution root stays consistent with the module origin."""
    site = tmp_path / "lib64" / "site-packages"
    origin = site / "dcc_mcp_unreal" / "__init__.py"
    origin.parent.mkdir(parents=True)
    origin.write_text("# adapter\n", encoding="utf-8")
    (origin.parent / "_plugin").mkdir()

    runtime = install_cli._bind_target_payload(
        {
            "adapter_origin": str(origin),
            "adapter_distribution_root": str(site),
            "plugin_payload": {
                "root": str(origin.parent / "_plugin"),
                "provenance": "wheel",
                "ownership_root": str(site),
            },
        }
    )

    assert runtime["adapter_module_identity"]["root"] == str(site)
    assert runtime["adapter_module_identity"]["origin"] == str(origin)


def test_legacy_receipt_alias_does_not_collapse_distinct_venvs(tmp_path):
    """Receipts from a different venv must never match by resolved interpreter."""
    venv = tmp_path / "venv"
    venv.mkdir()
    (venv / "pyvenv.cfg").write_text("home = /usr/bin\n", encoding="utf-8")
    selected = venv / "bin" / "python"
    selected.parent.mkdir()
    selected.write_bytes(b"")
    context = {"runtime": {"python_executable": str(selected)}}
    receipt = {"target_runtime": {"python_executable": str(tmp_path / "base-python")}}
    assert not install_cli._runtime_identity_matches(context, receipt)


def test_legacy_receipt_with_resolved_interpreter_is_not_partial(tmp_path):
    """A resolved interpreter alias in a legacy receipt stays manageable."""
    python_path = tmp_path / "bin" / "python"
    python_path.parent.mkdir()
    python_path.write_bytes(b"")
    alias = tmp_path / "bin" / "python3.11"
    try:
        os.symlink(python_path, alias)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlinks are unavailable: {exc}")
    context = {"runtime": {"python_executable": str(python_path)}}
    receipt = {"target_runtime": {"python_executable": str(python_path.resolve())}}
    assert install_cli._runtime_identity_matches(context, receipt)
