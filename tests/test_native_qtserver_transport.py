from pathlib import Path


def _native_bridge_source() -> str:
    return (
        Path(__file__).parents[1]
        / "unreal"
        / "plugin"
        / "Source"
        / "DccMcpUnreal"
        / "Private"
        / "DccMcpUnrealModule.cpp"
    ).read_text(encoding="utf-8")


def test_native_bridge_restores_blocking_mode_for_accepted_sidecar() -> None:
    source = _native_bridge_source()

    assert 'Client = Listener->Accept(TEXT("DccMcpSidecar"));' in source
    assert "Client->SetNonBlocking(false);" in source


def test_native_bridge_accepts_both_server_binary_environment_names() -> None:
    source = _native_bridge_source()

    executable = source.index('GetEnvironmentVariable(TEXT("DCC_MCP_SERVER_EXECUTABLE"))')
    fallback = source.index('GetEnvironmentVariable(TEXT("DCC_MCP_SERVER_BIN"))')
    assert executable < fallback


def test_native_bridge_passes_loopback_discovery_url_to_sidecar() -> None:
    source = _native_bridge_source()

    assert 'GetEnvironmentVariable(TEXT("DCC_MCP_SIDECAR_DISCOVERY_MCP_URL"))' in source
    assert 'Args += FString::Printf(TEXT(" --discovery-mcp-url %s"), *DiscoveryUrl);' in source


def test_native_bridge_reports_dropped_response_frames() -> None:
    source = _native_bridge_source()

    assert 'UE_LOG(LogDccMcpUnreal, Warning, TEXT("Native bridge failed to send a response frame"))' in source
