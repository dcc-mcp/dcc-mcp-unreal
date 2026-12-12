# Native Unreal Editor identity

A Win64 Unreal 4.18 editor can publish its confirmed local sidecar registration to another trusted native editor module. Include `IDccMcpUnrealIdentity418.h` and call `IDccMcpUnrealIdentity418::GetCurrentInstanceId()` on the game thread. Do not load an adapter from this call. Keep the consumer disabled when support is absent.

The public getter returns an empty string when the initial sample is pending, when a lookup failed, when a process stopped or when the last confirmation is older than two seconds. It never selects a different process. Pass the complete UUID and the current editor PID to the native broker, which still verifies the caller and authorizes the operation.

The module generates a fresh launch UUID, registers one provider and schedules gateway reads off the game thread. The local registration must match the UUID, editor PID, launcher or its direct child, ready dispatch status, and loopback RPC address. Shutdown withdraws the provider before releasing its handles.

For this integration use a DCC-MCP Unreal launcher that advertises the native discovery catalog. Set `DCC_MCP_SERVER_EXECUTABLE` to its absolute path and configure a nonzero `DCC_MCP_GATEWAY_PORT` in the editor process. A raw server executable can transport requests but lacks the bundled native skill discovery endpoint. The optional [DCC Buddy native panel](https://github.com/dcc-mcp/unreal-assistant/tree/main/legacy/ue418) is distributed separately.

## Use a local CPython launcher

As an alternative to a frozen launcher, set `DCC_MCP_SERVER_EXECUTABLE` to the absolute path of a native CPython installation's python.exe and `DCC_MCP_UNREAL_SIDECAR_SCRIPT` to a trusted local dcc_mcp_unreal_sidecar.py entry. Use the [offline staging guide](https://github.com/dcc-mcp/unreal-assistant/blob/main/docs/python-sidecar.md). Both files must reside on a local fixed drive. Do not use a venv redirector or pip launcher. The editor launches Python directly in isolated mode without a command shell, user packages or site startup. The same PID, owner and UUID checks apply to the actual child server. An invalid explicit entry fails before spawning.

Run the native identity tests on Windows in an x64 MSVC developer shell with a matching Core server installed alongside the interpreter. The tests use isolated loopback ports and a temporary registry. They cover direct and wrapped launches, an unrelated process, replacement, stale samples and cleanup. A separate Win64 Editor plugin build is required before interactive deployment.
