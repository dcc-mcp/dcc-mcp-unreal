#pragma once

#include "CoreMinimal.h"
#include "HAL/Runnable.h"
#include "HAL/ThreadSafeBool.h"
#include "Widgets/SWidget.h"

class FRunnableThread;
class FJsonObject;

/**
 * Constrained Named Pipe CUA Semantic Probe Server for Unreal Engine (UE 4.18 - UE 5.x).
 *
 * Exposes a bounded, token-authenticated, one-shot-ref Slate UI & input bridge over
 * `\\.\pipe\dcc-cua-ue-<pid>` (protocol: `dcc-cua.ue-probe.v1`), matching the
 * security and semantic contract of `dcc-cua` without requiring PythonScriptPlugin
 * or OS UIA accessibility trees.
 */
class DCCMCPUNREAL_API FDccMcpCuaPipeServer : public FRunnable
{
public:
    FDccMcpCuaPipeServer();
    virtual ~FDccMcpCuaPipeServer();

    /** Starts the background Named Pipe listener thread (Windows only). */
    bool Start();

    /** Stops the listener thread and removes the discovery receipt. */
    void StopServer();

    const FString& GetPipeName() const { return PipeName; }
    const FString& GetSessionToken() const { return SessionToken; }

    /** Public for unit/automation tests: process one JSON request line on the Game Thread. */
    FString HandleRequestLineOnGameThread(const FString& RequestLine);

    // FRunnable interface
    virtual uint32 Run() override;
    virtual void Stop() override;

private:
    struct FSemanticRefEntry
    {
        TWeakPtr<SWidget> Widget;
        FString Role;
        FString Name;
        TArray<FString> Actions;
        bool bSensitive = false;
    };

    FString HandleRequestJson(const TSharedPtr<FJsonObject>& RootObj);
    FString HandlePing();
    FString HandleSnapshot(int32 MaxNodes);
    FString HandleClick(const FString& SnapshotId, const FString& RefId);
    FString HandleType(const FString& SnapshotId, const FString& RefId, const FString& Text, bool bReplace);

    bool ResolveAndConsumeRef(
        const FString& SnapshotId,
        const FString& RefId,
        const FString& RequiredAction,
        FSemanticRefEntry& OutEntry,
        FString& OutErrorCode,
        FString& OutErrorMessage);

    void WriteDiscoveryReceipt();
    void RemoveDiscoveryReceipt();

    static FString MakeOkResponse(const TSharedRef<FJsonObject>& ResultObj);
    static FString MakeErrorResponse(const FString& Code, const FString& Message);

    FString PipeName;
    FString SessionToken;
    FString DiscoveryReceiptPath;

    FThreadSafeBool bStopping;
    FRunnableThread* WorkerThread = nullptr;

    // Game-thread-only snapshot state
    uint64 Generation = 0;
    FString CurrentSnapshotId;
    TMap<FString, FSemanticRefEntry> CurrentRefs;
};
