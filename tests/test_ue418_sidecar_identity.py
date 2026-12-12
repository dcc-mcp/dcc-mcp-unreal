"""Headless UE 4.18 identity tests. Native cases need an x64 MSVC developer shell and Core."""

from __future__ import annotations

import ctypes
import http.client
import json
import os
import shutil
import socket
import subprocess
import sys
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path
from uuid import UUID, uuid4

import pytest

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "unreal/plugin/Source/DccMcpUnreal"
NATIVE = ROOT / "tests/native"
PUBLIC = MODULE / "Public/IDccMcpUnrealIdentity418.h"
PRIVATE = MODULE / "Private/DccMcpSidecar418.h"
SOURCE = PRIVATE.with_suffix(".cpp")
MODULE_CPP = MODULE / "Private/DccMcpUnrealModule.cpp"
SPAWN = ctypes.CFUNCTYPE(ctypes.c_uint32, ctypes.c_wchar_p)


def test_ue418_native_module_owns_the_launch():
    module = MODULE_CPP.read_text(encoding="utf-8")
    assert "ENGINE_MAJOR_VERSION == 4 && ENGINE_MINOR_VERSION == 18" in PRIVATE.read_text(encoding="utf-8")
    assert "sidecar --dcc unreal --host-rpc %s --watch-pid %u" in module
    assert "*HostRpc, FPlatformProcess::GetCurrentProcessId()" in module
    assert "Sidecar.Start(Executable, Args, HostRpc," in module
    assert "Sidecar.Stop();" in module
    assert "LoadModule" not in PUBLIC.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def native(tmp_path_factory):
    if sys.platform != "win32" or not shutil.which("cl.exe"):
        pytest.skip("requires a Win64 MSVC developer shell")
    import _ctypes

    directory = tmp_path_factory.mktemp("ue418_native")
    code = ['#include "ue418_identity_shim.hpp"']
    for path in (PUBLIC, PRIVATE, SOURCE):
        code.extend(
            line
            for line in path.read_text(encoding="utf-8").splitlines()
            if not line.startswith(("#include", "#pragma once"))
        )
    module = MODULE_CPP.read_text(encoding="utf-8")
    code.extend(
        [
            "using namespace DccMcp418;",
            "static FSidecar Sidecar;",
            "static FString GatewayPort;",
            "static FString Interpreter;",
            "static FString PythonEntry;",
            "static FString GetEnvironmentVariable(const TCHAR* name) {",
            '    if (!wcscmp(name, L"DCC_MCP_SERVER_EXECUTABLE")) return Interpreter;',
            '    if (!wcscmp(name, L"DCC_MCP_UNREAL_SIDECAR_SCRIPT")) return PythonEntry;',
            '    return !wcscmp(name, L"DCC_MCP_GATEWAY_PORT") ? GatewayPort : FString();',
            "}",
            "#define UE_LOG(...) ((void)0)",
            module[module.index("void StartSidecar(") : module.index("bool Tick(float)")],
            '#include "ue418_identity_cases.cpp"',
        ]
    )
    (directory / "probe.cpp").write_text("\n".join(code), encoding="utf-8")
    python = Path(sys.base_prefix)
    subprocess.run(
        [
            "cl.exe",
            "/nologo",
            "/std:c++17",
            "/EHsc",
            "/MD",
            "/LD",
            f"/I{NATIVE}",
            f"/I{python / 'include'}",
            "probe.cpp",
            "/link",
            f"/LIBPATH:{python / 'libs'}",
        ],
        cwd=directory,
        check=True,
        timeout=25,
    )
    lib = ctypes.PyDLL(str(directory / "probe.dll"))
    string = ctypes.c_wchar_p
    lib.start.argtypes = [ctypes.c_int32, string, SPAWN]
    lib.start.restype = None
    lib.start_python.argtypes = [ctypes.c_int32, string, string, string, SPAWN]
    lib.start_python.restype = None
    lib.poll.argtypes = [ctypes.c_double, ctypes.c_bool]
    lib.poll.restype = string
    lib.stop.restype = None
    lib.match.argtypes = [string, string, string, ctypes.c_uint32]
    lib.match.restype = ctypes.c_uint32
    try:
        yield lib
    finally:
        lib.stop()
        _ctypes.FreeLibrary(lib._handle)


def test_ue418_exact_gateway_registration(native):
    instance = "a3f22445-0659-4917-981c-f309ad1e7861"
    rpc = "qtserver://127.0.0.1:18765"
    row = {
        "instance_id": instance,
        "host_pid": 71,
        "pid": 72,
        "host": "127.0.0.1",
        "status": "available",
        "stale": False,
        "dcc_type": "unreal",
        "mcp_url": "http://127.0.0.1:12345/mcp",
        "dispatch": {"ready": True},
        "metadata": {
            "host_rpc_uri": rpc,
            "sidecar_pid": "72",
            "dispatch_status": "ready",
            "dcc_mcp_role": "per-dcc-sidecar",
        },
    }

    def match(*rows):
        return native.match(json.dumps({"instances": rows}), instance, rpc, 71)

    other = dict(row, instance_id=instance[:8] + str(uuid4())[8:])
    assert match(other, row) == 72
    assert match(dict(row, status="busy")) == 72
    assert not match(other)
    assert not match(row, dict(row, host_pid=5))
    assert not match(row, dict(row, instance_id=instance.upper()))
    assert not native.match("{}", instance, rpc, 71)
    for key, value in [
        ("instance_id", instance.upper()),
        ("instance_id", instance[:8]),
        ("host_pid", 72),
        ("host_pid", "71"),
        ("host_pid", None),
        ("pid", 72.5),
        ("pid", 73),
        ("host", "192.0.2.7"),
        ("dcc_type", "maya"),
        ("status", "booting"),
        ("stale", True),
        ("stale", "false"),
        ("dispatch", {"ready": False}),
        ("mcp_url", " "),
        ("metadata", None),
    ]:
        assert not match({**row, key: value}), key
    for key, value in [
        ("host_rpc_uri", rpc + "1"),
        ("sidecar_pid", 72),
        ("dcc_mcp_role", "runtime"),
        ("dispatch_status", "unavailable"),
    ]:
        assert not match(dict(row, metadata={**row["metadata"], key: value})), key


@contextmanager
def _child(server, args, root):
    env = {k: v for k, v in os.environ.items() if k.upper() in {"SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "PATH"}}
    env.update({key: str(root) for key in ("USERPROFILE", "HOME", "APPDATA", "LOCALAPPDATA", "TMP", "TEMP")})
    env["DCC_MCP_REGISTRY_DIR"] = str(root / "registry")
    with subprocess.Popen(
        [server, *args],
        env=env,
        cwd=root,
        creationflags=subprocess.CREATE_NO_WINDOW,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    ) as process:
        try:
            yield process
        finally:
            process.kill()
            process.wait(timeout=3)


def _instances(port):
    client = http.client.HTTPConnection("127.0.0.1", port, timeout=0.5)
    try:
        client.request("GET", "/v1/instances")
        return json.load(client.getresponse())["instances"]
    finally:
        client.close()


@pytest.mark.parametrize("launcher", ["direct", "wrapper", "unrelated"])
def test_ue418_real_gateway_handoff(native, tmp_path, launcher):
    server = Path(sys.executable).with_name("dcc-mcp-server.exe")
    if not server.is_file():
        pytest.skip("requires the Core server in this Python environment")
    with ExitStack() as stack:
        with socket.socket() as reservation:
            reservation.bind(("127.0.0.1", 0))
            port = str(reservation.getsockname()[1])
        args = ["gateway", "--port", port, "--remote-port", "0", "--no-admin", "--gateway-idle-timeout-secs", "10"]
        gateway = stack.enter_context(_child(server, args, tmp_path))
        listener = stack.enter_context(socket.socket())
        listener.bind(("127.0.0.1", 0))
        listener.listen(2)
        bound_port = listener.getsockname()[1]
        rpc = f"qtserver://127.0.0.1:{bound_port}"
        launches = []

        @SPAWN
        def launch(command):
            # Act as the standalone launcher when wrapped. Only the child owns the registration.
            args = command.split() + ["--no-ensure-gateway", "--gateway-port", "0"]
            child = stack.enter_context(_child(server, args, tmp_path))
            launches.append((child, args[args.index("--instance-id") + 1]))
            return {"direct": child.pid, "wrapper": os.getpid(), "unrelated": gateway.pid}[launcher]

        stack.callback(native.stop)
        native.start(bound_port, port, launch)
        child, instance = launches[0]
        assert str(UUID(instance)) == instance and UUID(instance).version == 4
        assert not native.poll(0, False)
        deadline = time.monotonic() + 6
        while True:
            assert gateway.poll() is None and child.poll() is None
            assert time.monotonic() < deadline, "no live Gateway registration"
            try:
                rows = [r for r in _instances(port) if r["instance_id"] == instance]
            except OSError:
                rows = []
            if rows and rows[0]["dispatch"]["ready"]:
                break
            time.sleep(0.04)
        assert len(rows) == 1
        assert rows[0]["host_pid"] == os.getpid() and rows[0]["pid"] == child.pid
        assert rows[0]["metadata"]["host_rpc_uri"] == rpc
        assert rows[0]["instance_short"] == instance[:8]
        if launcher == "unrelated":
            assert not native.poll(0.6, False)
            assert not native.poll(0.6, False)
            return
        assert native.poll(0.6, False) == instance
        assert native.poll(0.6, True) == instance
        assert not native.poll(2.1, True)
        assert not native.poll(0, False)  # reject the late sample
        assert native.poll(0, False) == instance
        if launcher == "wrapper":
            # The launcher remains alive after the actual owner exits.
            child.kill()
            child.wait(timeout=3)
            assert not native.poll(0, False)
        else:
            # A failed refresh invalidates even a fresh sample while the launcher lives.
            gateway.kill()
            gateway.wait(timeout=3)
            assert native.poll(0.6, False) == instance
            assert not native.poll(0, False)
            assert child.poll() is None
        native.start(bound_port, port, launch)
        assert launches[1][1] != instance
        assert not native.poll(0, False)
        # Withdrawal cancels the queued lookup before another provider can reuse it.
        native.start(bound_port, port, launch)
        assert len({uid for _, uid in launches}) == 3
        assert not native.poll(0, False)
        native.stop()
        assert not native.poll(0, False)


def test_ue418_interpreter_is_explicit_isolated_and_single_launch(native, tmp_path):
    """Inspect the native argument vector. No interpreter or editor is started here."""
    invocations = []
    interpreter = tmp_path / "Python" / "python.exe"
    interpreter.parent.mkdir()
    interpreter.touch()
    entry = tmp_path / "Studio tools" / "dcc_mcp_unreal_sidecar.py"
    entry.parent.mkdir()
    entry.touch()

    @SPAWN
    def capture(command):
        invocations.append(command)
        return os.getpid()

    try:
        native.start_python(17001, "9765", str(interpreter), str(entry), capture)
        assert len(invocations) == 1
        assert invocations[0].startswith(
            f'-I -B -S "{entry}" sidecar --dcc unreal --host-rpc qtserver://127.0.0.1:17001 '
        )
        assert str(UUID(invocations[0].split("--instance-id ")[-1]))
        for exe, path in (
            ("python.exe", str(entry)),
            (str(interpreter), "dcc_mcp_unreal_sidecar.py"),
            (str(interpreter), str(entry.with_name("wrong.py"))),
            (str(interpreter), str(entry) + '" --version'),
            (str(interpreter), str(entry.with_name("missing") / entry.name)),
            (str(entry), str(entry)),
        ):
            native.start_python(17001, "9765", exe, path, capture)
        assert len(invocations) == 1
    finally:
        native.stop()
