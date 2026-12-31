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


def test_native_bridge_keeps_accepted_sidecar_non_blocking_with_buffered_send() -> None:
    source = _native_bridge_source()

    assert 'Client = Listener->Accept(TEXT("DccMcpSidecar"));' in source
    assert "Client->SetNonBlocking(true);" in source
    assert "Client->SetNonBlocking(false);" not in source
    assert "TArray<uint8> SendBuffer;" in source
    assert "FlushSendBuffer();" in source
    assert "Err == SE_EWOULDBLOCK || Err == SE_TRY_AGAIN" in source
    assert "SendBuffer.RemoveAt(0, Sent);" in source
    handle_line = source.index("HandleLine(FString(Text.Length(), Text.Get()));")
    null_guard = source.index("if (!Client) return true;", handle_line)
    remove_at = source.index("ReceiveBuffer.RemoveAt(0, Newline + 1);", handle_line)
    assert handle_line < null_guard < remove_at


def test_native_bridge_accepts_both_server_binary_environment_names() -> None:
    source = _native_bridge_source()

    executable = source.index('GetEnvironmentVariable(TEXT("DCC_MCP_SERVER_EXECUTABLE"))')
    fallback_stmt = 'if (Executable.IsEmpty()) Executable = GetEnvironmentVariable(TEXT("DCC_MCP_SERVER_BIN"));'
    fallback = source.index(fallback_stmt)
    assert executable < fallback


def test_native_bridge_passes_loopback_discovery_url_to_sidecar() -> None:
    source = _native_bridge_source()

    assert 'GetEnvironmentVariable(TEXT("DCC_MCP_SIDECAR_DISCOVERY_MCP_URL"))' in source
    assert 'Args += FString::Printf(TEXT(" --discovery-mcp-url %s"), *DiscoveryUrl);' in source


def test_native_bridge_reports_dropped_response_frames() -> None:
    source = _native_bridge_source()

    assert 'UE_LOG(LogDccMcpUnreal, Warning, TEXT("Native bridge failed to send a response frame"))' in source
