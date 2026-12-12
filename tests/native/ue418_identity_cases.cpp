// Linked after the production feature and sidecar implementation in the probe.
#define PROBE extern "C" __declspec(dllexport)

PROBE void start(int32 boundPort, const wchar_t* port, decltype(FPlatformProcess::spawn) spawn)
{
    FPlatformProcess::spawn = spawn;
    GatewayPort = port;
    StartSidecar(boundPort);
}

PROBE void start_python(int32 boundPort, const wchar_t* port, const wchar_t* interpreter,
                        const wchar_t* script, decltype(FPlatformProcess::spawn) spawn)
{
    Interpreter = interpreter;
    PythonEntry = script;
    start(boundPort, port, spawn);
    Interpreter = FString();
    PythonEntry = FString();
}

PROBE const wchar_t* poll(double seconds, bool paused)
{
    FPlatformTime::now += seconds;
    FAsyncTask<FLookup>::paused = paused;
    static FString result;
    result = IDccMcpUnrealIdentity418::GetCurrentInstanceId();
    return *result;
}

PROBE void stop() { Sidecar.Stop(); }

PROBE uint32 match(const wchar_t* body, const wchar_t* id, const wchar_t* rpc, uint32 editor)
{
    FLaunch launch;
    launch.InstanceId = id;
    launch.HostRpc = rpc;
    launch.EditorPid = editor;
    return RegisteredOwner(body, launch);
}
