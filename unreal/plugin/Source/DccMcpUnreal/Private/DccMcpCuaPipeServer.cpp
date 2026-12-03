#include "DccMcpCuaPipeServer.h"

#include "Async/Async.h"
#include "Dom/JsonObject.h"
#include "Framework/Application/SlateApplication.h"
#include "HAL/Event.h"
#include "HAL/FileManager.h"
#include "HAL/PlatformMisc.h"
#include "HAL/PlatformProcess.h"
#include "HAL/PlatformTime.h"
#include "HAL/RunnableThread.h"
#include "Input/Events.h"
#include "Layout/Children.h"
#include "Layout/Geometry.h"
#include "Misc/FileHelper.h"
#include "Misc/Guid.h"
#include "Misc/Paths.h"
#include "Policies/CondensedJsonPrintPolicy.h"
#include "Runtime/Launch/Resources/Version.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"
#include "Serialization/JsonWriter.h"
#include "Widgets/SWindow.h"
#include "Widgets/Text/STextBlock.h"

#if PLATFORM_WINDOWS
#include "Windows/AllowWindowsPlatformTypes.h"
#include <windows.h>
#include "Windows/HideWindowsPlatformTypes.h"
#endif

DEFINE_LOG_CATEGORY_STATIC(LogDccMcpCuaPipe, Log, All);

namespace
{
static const TCHAR* CuaProbeSchema = TEXT("dcc-cua.ue-probe.v1");
static const int32 MaxNameChars = 256;
static const int32 MaxSnapshotNodes = 500;
static const int32 MaxTextChars = 4096;
static const int32 MaxLineBytes = 1024 * 1024;

FString ReadEnvVar(const TCHAR* Name)
{
#if ENGINE_MAJOR_VERSION >= 5 || (ENGINE_MAJOR_VERSION == 4 && ENGINE_MINOR_VERSION >= 21)
    return FPlatformMisc::GetEnvironmentVariable(Name);
#else
    TCHAR Buffer[1024] = { 0 };
    FPlatformMisc::GetEnvironmentVariable(Name, Buffer, static_cast<int32>((sizeof(Buffer) / sizeof(Buffer[0])) - 1));
    return FString(Buffer);
#endif
}

FString BoundedText(const FString& Raw, int32 MaxLen = MaxNameChars)
{
    FString Clean = Raw;
    Clean.ReplaceInline(TEXT("\r"), TEXT(" "));
    Clean.ReplaceInline(TEXT("\n"), TEXT(" "));
    Clean.ReplaceInline(TEXT("\t"), TEXT(" "));
    Clean.TrimStartAndEndInline();
    if (Clean.Len() > MaxLen)
    {
        Clean = Clean.Left(MaxLen);
    }
    return Clean;
}

FString ExtractChildTextLabel(const TSharedRef<SWidget>& Widget, int32 Depth = 0)
{
    if (Depth > 4)
    {
        return FString();
    }
    const FString TypeStr = Widget->GetTypeAsString();
    if (TypeStr == TEXT("STextBlock") || TypeStr == TEXT("SRichTextBlock"))
    {
        if (TypeStr == TEXT("STextBlock"))
        {
            const TSharedRef<STextBlock> TextBlock = StaticCastSharedRef<STextBlock>(Widget);
            const FString Text = BoundedText(TextBlock->GetText().ToString());
            if (!Text.IsEmpty())
            {
                return Text;
            }
        }
    }

    FChildren* Children = Widget->GetChildren();
    if (Children == nullptr)
    {
        return FString();
    }
    const int32 Num = FMath::Min(Children->Num(), 16);
    for (int32 Idx = 0; Idx < Num; ++Idx)
    {
        const FString ChildText = ExtractChildTextLabel(Children->GetChildAt(Idx), Depth + 1);
        if (!ChildText.IsEmpty())
        {
            return ChildText;
        }
    }
    return FString();
}

bool ClassifySlateWidget(
    const TSharedRef<SWidget>& Widget,
    FString& OutRole,
    TArray<FString>& OutActions,
    bool& OutSensitive)
{
    OutActions.Reset();
    OutSensitive = false;

    const FString TypeStr = Widget->GetTypeAsString();
    const bool bEnabled = Widget->IsEnabled();

    if (TypeStr == TEXT("SButton") || TypeStr == TEXT("SMenuEntryBlock") || TypeStr == TEXT("SToolBarButtonBlock"))
    {
        OutRole = TEXT("button");
        if (bEnabled) OutActions.Add(TEXT("click"));
        return true;
    }
    if (TypeStr == TEXT("SCheckBox"))
    {
        OutRole = TEXT("checkbox");
        if (bEnabled) OutActions.Add(TEXT("click"));
        return true;
    }
    if (TypeStr == TEXT("SComboButton") || TypeStr.StartsWith(TEXT("SComboBox")))
    {
        OutRole = TEXT("combobox");
        if (bEnabled) OutActions.Add(TEXT("click"));
        return true;
    }
    if (TypeStr == TEXT("SEditableText") ||
        TypeStr == TEXT("SEditableTextBox") ||
        TypeStr == TEXT("SMultiLineEditableText") ||
        TypeStr == TEXT("SMultiLineEditableTextBox") ||
        TypeStr == TEXT("SSearchBox"))
    {
        OutRole = (TypeStr == TEXT("SSearchBox")) ? TEXT("searchbox") : TEXT("textbox");
        if (bEnabled)
        {
            OutActions.Add(TEXT("type"));
            OutActions.Add(TEXT("click"));
        }
        // Heuristic sensitive marking based on tag/tooltip only; never reads input text.
        const FString LowerTag = Widget->GetTag().ToString().ToLower();
        if (LowerTag.Contains(TEXT("password")) || LowerTag.Contains(TEXT("secret")) || LowerTag.Contains(TEXT("token")))
        {
            OutSensitive = true;
        }
        return true;
    }
    if (TypeStr.StartsWith(TEXT("SSpinBox")) || TypeStr.StartsWith(TEXT("SNumericEntryBox")))
    {
        OutRole = TEXT("spinbutton");
        if (bEnabled)
        {
            OutActions.Add(TEXT("type"));
            OutActions.Add(TEXT("click"));
        }
        return true;
    }
    if (TypeStr == TEXT("SSlider"))
    {
        OutRole = TEXT("slider");
        if (bEnabled) OutActions.Add(TEXT("click"));
        return true;
    }
    if (TypeStr == TEXT("SDockTab") || TypeStr == TEXT("STab"))
    {
        OutRole = TEXT("tab");
        if (bEnabled) OutActions.Add(TEXT("click"));
        return true;
    }
    return false;
}

FString BuildWidgetPublicName(const TSharedRef<SWidget>& Widget, const FString& Role, bool bSensitive)
{
    // Security: never read current user-entered value of textboxes.
    if (Role != TEXT("textbox") && Role != TEXT("searchbox") && !bSensitive)
    {
        const FString ChildText = ExtractChildTextLabel(Widget);
        if (!ChildText.IsEmpty())
        {
            return ChildText;
        }
    }

    const TSharedPtr<IToolTip> ToolTip = Widget->GetToolTip();
    if (ToolTip.IsValid() && !ToolTip->IsEmpty())
    {
        const FString TipText = ExtractChildTextLabel(ToolTip->AsWidget());
        if (!TipText.IsEmpty())
        {
            return TipText;
        }
    }

    const FName Tag = Widget->GetTag();
    if (!Tag.IsNone())
    {
        return BoundedText(Tag.ToString());
    }

    return BoundedText(Widget->GetTypeAsString(), 64);
}
} // namespace

FDccMcpCuaPipeServer::FDccMcpCuaPipeServer()
    : bStopping(false)
{
    const uint32 Pid = FPlatformProcess::GetCurrentProcessId();
    const FString EnvPipe = ReadEnvVar(TEXT("DCC_MCP_CUA_PIPE_NAME"));
    PipeName = EnvPipe.IsEmpty()
        ? FString::Printf(TEXT("\\\\.\\pipe\\dcc-cua-ue-%u"), Pid)
        : EnvPipe;

    const FString EnvToken = ReadEnvVar(TEXT("DCC_MCP_CUA_PIPE_TOKEN"));
    SessionToken = EnvToken.IsEmpty()
        ? FGuid::NewGuid().ToString(EGuidFormats::Digits)
        : EnvToken;
}

FDccMcpCuaPipeServer::~FDccMcpCuaPipeServer()
{
    StopServer();
}

bool FDccMcpCuaPipeServer::Start()
{
#if PLATFORM_WINDOWS
    const FString Disabled = ReadEnvVar(TEXT("DCC_MCP_CUA_PIPE_DISABLE"));
    if (Disabled == TEXT("1") || Disabled.Equals(TEXT("true"), ESearchCase::IgnoreCase))
    {
        return false;
    }
    if (WorkerThread != nullptr)
    {
        return true;
    }

    bStopping = false;
    WriteDiscoveryReceipt();
    WorkerThread = FRunnableThread::Create(this, TEXT("DccMcpCuaPipeServer"), 0, TPri_BelowNormal);
    if (WorkerThread == nullptr)
    {
        RemoveDiscoveryReceipt();
        return false;
    }
    UE_LOG(LogDccMcpCuaPipe, Log, TEXT("DCC-CUA UE Named Pipe probe listening on %s"), *PipeName);
    return true;
#else
    return false;
#endif
}

void FDccMcpCuaPipeServer::Stop()
{
    bStopping = true;
}

void FDccMcpCuaPipeServer::StopServer()
{
    bStopping = true;
#if PLATFORM_WINDOWS
    // Wake a blocking ConnectNamedPipe wait by making a transient local connection.
    if (WorkerThread != nullptr)
    {
        HANDLE WakeHandle = CreateFileW(
            *PipeName,
            GENERIC_READ | GENERIC_WRITE,
            0,
            nullptr,
            OPEN_EXISTING,
            0,
            nullptr);
        if (WakeHandle != INVALID_HANDLE_VALUE)
        {
            CloseHandle(WakeHandle);
        }
        WorkerThread->WaitForCompletion();
        delete WorkerThread;
        WorkerThread = nullptr;
    }
#endif
    RemoveDiscoveryReceipt();
}

void FDccMcpCuaPipeServer::WriteDiscoveryReceipt()
{
    const FString LocalAppData = ReadEnvVar(TEXT("LOCALAPPDATA"));
    if (LocalAppData.IsEmpty())
    {
        return;
    }
    const FString Dir = FPaths::Combine(LocalAppData, TEXT("dcc-cua"), TEXT("ue-probes"));
    IFileManager::Get().MakeDirectory(*Dir, true);
    const uint32 Pid = FPlatformProcess::GetCurrentProcessId();
    DiscoveryReceiptPath = FPaths::Combine(Dir, FString::Printf(TEXT("ue-%u.json"), Pid));

    TSharedRef<FJsonObject> Obj = MakeShareable(new FJsonObject());
    Obj->SetStringField(TEXT("schema"), CuaProbeSchema);
    Obj->SetNumberField(TEXT("pid"), static_cast<double>(Pid));
    Obj->SetStringField(TEXT("pipe_name"), PipeName);
    Obj->SetStringField(TEXT("token"), SessionToken);
    Obj->SetStringField(
        TEXT("engine_version"),
        FString::Printf(TEXT("%d.%d.%d"), ENGINE_MAJOR_VERSION, ENGINE_MINOR_VERSION, ENGINE_PATCH_VERSION));

    FString OutJson;
    TSharedRef<TJsonWriter<>> Writer = TJsonWriterFactory<>::Create(&OutJson);
    FJsonSerializer::Serialize(Obj, Writer);
    FFileHelper::SaveStringToFile(OutJson, *DiscoveryReceiptPath, FFileHelper::EEncodingOptions::ForceUTF8WithoutBOM);
}

void FDccMcpCuaPipeServer::RemoveDiscoveryReceipt()
{
    if (!DiscoveryReceiptPath.IsEmpty())
    {
        IFileManager::Get().Delete(*DiscoveryReceiptPath, false, true, true);
        DiscoveryReceiptPath.Empty();
    }
}

uint32 FDccMcpCuaPipeServer::Run()
{
#if PLATFORM_WINDOWS
    while (!bStopping)
    {
        HANDLE Pipe = CreateNamedPipeW(
            *PipeName,
            PIPE_ACCESS_DUPLEX,
            PIPE_TYPE_BYTE | PIPE_READMODE_BYTE | PIPE_WAIT | PIPE_REJECT_REMOTE_CLIENTS,
            PIPE_UNLIMITED_INSTANCES,
            64 * 1024,
            64 * 1024,
            0,
            nullptr);

        if (Pipe == INVALID_HANDLE_VALUE)
        {
            FPlatformProcess::Sleep(0.25f);
            continue;
        }

        const bool bConnected = (ConnectNamedPipe(Pipe, nullptr) != 0)
            || (GetLastError() == ERROR_PIPE_CONNECTED);

        if (!bConnected || bStopping)
        {
            CloseHandle(Pipe);
            continue;
        }

        TArray<uint8> Buffer;
        uint8 Chunk[4096];
        DWORD BytesRead = 0;

        while (!bStopping && ReadFile(Pipe, Chunk, sizeof(Chunk), &BytesRead, nullptr) && BytesRead > 0)
        {
            if (Buffer.Num() + static_cast<int32>(BytesRead) > MaxLineBytes)
            {
                break;
            }
            Buffer.Append(Chunk, BytesRead);

            int32 NewlineIdx = INDEX_NONE;
            while (Buffer.Find(static_cast<uint8>('\n'), NewlineIdx))
            {
                TArray<uint8> LineBytes;
                LineBytes.Append(Buffer.GetData(), NewlineIdx);
                LineBytes.Add(0);
                Buffer.RemoveAt(0, NewlineIdx + 1, false);

                const FString RequestLine = FString(UTF8_TO_TCHAR(reinterpret_cast<const char*>(LineBytes.GetData())));
                FString ResponseLine;

                if (IsInGameThread())
                {
                    ResponseLine = HandleRequestLineOnGameThread(RequestLine);
                }
                else
                {
                    FEvent* DoneEvent = FPlatformProcess::GetSynchEventFromPool(false);
                    AsyncTask(ENamedThreads::GameThread, [this, RequestLine, &ResponseLine, DoneEvent]()
                    {
                        ResponseLine = HandleRequestLineOnGameThread(RequestLine);
                        DoneEvent->Trigger();
                    });
                    DoneEvent->Wait();
                    FPlatformProcess::ReturnSynchEventToPool(DoneEvent);
                }

                ResponseLine.AppendChar(TEXT('\n'));
                FTCHARToUTF8 Utf8Resp(*ResponseLine);
                DWORD BytesWritten = 0;
                WriteFile(Pipe, Utf8Resp.Get(), static_cast<DWORD>(Utf8Resp.Length()), &BytesWritten, nullptr);
                FlushFileBuffers(Pipe);
            }
        }

        DisconnectNamedPipe(Pipe);
        CloseHandle(Pipe);
    }
#endif
    return 0;
}

FString FDccMcpCuaPipeServer::HandleRequestLineOnGameThread(const FString& RequestLine)
{
    TSharedPtr<FJsonObject> RootObj;
    TSharedRef<TJsonReader<>> Reader = TJsonReaderFactory<>::Create(RequestLine);
    if (!FJsonSerializer::Deserialize(Reader, RootObj) || !RootObj.IsValid())
    {
        return MakeErrorResponse(TEXT("invalid_request"), TEXT("malformed JSON request"));
    }
    return HandleRequestJson(RootObj);
}

FString FDccMcpCuaPipeServer::HandleRequestJson(const TSharedPtr<FJsonObject>& RootObj)
{
    FString Schema;
    if (!RootObj->TryGetStringField(TEXT("schema"), Schema) || Schema != CuaProbeSchema)
    {
        return MakeErrorResponse(TEXT("invalid_request"), TEXT("unsupported probe schema"));
    }

    FString Token;
    if (!RootObj->TryGetStringField(TEXT("token"), Token) || Token != SessionToken)
    {
        return MakeErrorResponse(TEXT("unauthorized"), TEXT("session token mismatch"));
    }

    FString Method;
    if (!RootObj->TryGetStringField(TEXT("method"), Method))
    {
        return MakeErrorResponse(TEXT("invalid_request"), TEXT("missing method"));
    }

    if (Method == TEXT("ping"))
    {
        return HandlePing();
    }
    if (Method == TEXT("snapshot"))
    {
        int32 MaxNodes = 200;
        RootObj->TryGetNumberField(TEXT("max_nodes"), MaxNodes);
        return HandleSnapshot(FMath::Clamp(MaxNodes, 1, MaxSnapshotNodes));
    }
    if (Method == TEXT("click"))
    {
        FString SnapshotId;
        FString RefId;
        if (!RootObj->TryGetStringField(TEXT("snapshot_id"), SnapshotId) ||
            !RootObj->TryGetStringField(TEXT("ref"), RefId))
        {
            return MakeErrorResponse(TEXT("invalid_request"), TEXT("click requires snapshot_id and ref"));
        }
        return HandleClick(SnapshotId, RefId);
    }
    if (Method == TEXT("type"))
    {
        FString SnapshotId;
        FString RefId;
        FString Text;
        bool bReplace = true;
        if (!RootObj->TryGetStringField(TEXT("snapshot_id"), SnapshotId) ||
            !RootObj->TryGetStringField(TEXT("ref"), RefId) ||
            !RootObj->TryGetStringField(TEXT("text"), Text))
        {
            return MakeErrorResponse(TEXT("invalid_request"), TEXT("type requires snapshot_id, ref, and text"));
        }
        RootObj->TryGetBoolField(TEXT("replace"), bReplace);
        return HandleType(SnapshotId, RefId, Text, bReplace);
    }

    return MakeErrorResponse(TEXT("invalid_request"), FString::Printf(TEXT("unsupported method: %s"), *Method));
}

FString FDccMcpCuaPipeServer::HandlePing()
{
    TSharedRef<FJsonObject> Result = MakeShareable(new FJsonObject());
    Result->SetStringField(TEXT("schema"), CuaProbeSchema);
    Result->SetNumberField(TEXT("pid"), static_cast<double>(FPlatformProcess::GetCurrentProcessId()));
    Result->SetStringField(
        TEXT("engine_version"),
        FString::Printf(TEXT("%d.%d.%d"), ENGINE_MAJOR_VERSION, ENGINE_MINOR_VERSION, ENGINE_PATCH_VERSION));
    Result->SetBoolField(TEXT("slate_initialized"), FSlateApplication::IsInitialized());
    Result->SetBoolField(TEXT("has_python_script_plugin"), DCC_MCP_HAS_PYTHON_SCRIPT_PLUGIN != 0);
    return MakeOkResponse(Result);
}

FString FDccMcpCuaPipeServer::HandleSnapshot(int32 MaxNodes)
{
    if (!FSlateApplication::IsInitialized())
    {
        return MakeErrorResponse(TEXT("slate_unavailable"), TEXT("Slate application is not initialized"));
    }

    const double StartSec = FPlatformTime::Seconds();
    Generation += 1;
    CurrentSnapshotId = FString::Printf(TEXT("ue-%llu-%s"), Generation, *FGuid::NewGuid().ToString(EGuidFormats::Digits).Left(8));
    CurrentRefs.Reset();

    TArray<TSharedRef<SWindow>> Windows = FSlateApplication::Get().GetInteractiveTopLevelWindows();
    TArray<TSharedRef<SWidget>> Stack;
    for (int32 i = Windows.Num() - 1; i >= 0; --i)
    {
        Stack.Add(Windows[i]);
    }

    TArray<TSharedPtr<FJsonValue>> RefsJson;
    const int32 CandidateLimit = FMath::Min(MaxNodes * 8, 4000);
    int32 Scanned = 0;

    while (Stack.Num() > 0 && RefsJson.Num() < MaxNodes && Scanned < CandidateLimit)
    {
        TSharedRef<SWidget> Widget = Stack.Pop(false);
        if (!Widget->GetVisibility().IsVisible())
        {
            continue;
        }
        Scanned += 1;

        FString Role;
        TArray<FString> Actions;
        bool bSensitive = false;
        if (ClassifySlateWidget(Widget, Role, Actions, bSensitive) && Actions.Num() > 0)
        {
            const FGeometry& Geo = Widget->GetCachedGeometry();
            const FVector2D AbsPos = Geo.GetAbsolutePosition();
            const FVector2D AbsSize = Geo.GetAbsoluteSize();
            if (AbsSize.X > 0.5f && AbsSize.Y > 0.5f)
            {
                const FString Name = BuildWidgetPublicName(Widget, Role, bSensitive);
                const FString RefId = FString::Printf(TEXT("u%llu:%d"), Generation, RefsJson.Num() + 1);

                FSemanticRefEntry Entry;
                Entry.Widget = Widget;
                Entry.Role = Role;
                Entry.Name = Name;
                Entry.Actions = Actions;
                Entry.bSensitive = bSensitive;
                CurrentRefs.Add(RefId, Entry);

                TSharedRef<FJsonObject> RefObj = MakeShareable(new FJsonObject());
                RefObj->SetStringField(TEXT("ref"), RefId);
                RefObj->SetStringField(TEXT("role"), Role);
                RefObj->SetStringField(TEXT("slate_type"), Widget->GetTypeAsString());
                RefObj->SetStringField(TEXT("tag"), Widget->GetTag().IsNone() ? TEXT("") : Widget->GetTag().ToString());
                RefObj->SetStringField(TEXT("name"), Name);

                TArray<TSharedPtr<FJsonValue>> ActionsJson;
                for (const FString& Act : Actions)
                {
                    ActionsJson.Add(MakeShareable(new FJsonValueString(Act)));
                }
                RefObj->SetArrayField(TEXT("actions"), ActionsJson);

                TSharedRef<FJsonObject> StatesObj = MakeShareable(new FJsonObject());
                StatesObj->SetBoolField(TEXT("disabled"), false);
                StatesObj->SetBoolField(TEXT("sensitive"), bSensitive);
                RefObj->SetObjectField(TEXT("states"), StatesObj);

                TSharedRef<FJsonObject> RectObj = MakeShareable(new FJsonObject());
                RectObj->SetNumberField(TEXT("x"), FMath::RoundToInt(AbsPos.X));
                RectObj->SetNumberField(TEXT("y"), FMath::RoundToInt(AbsPos.Y));
                RectObj->SetNumberField(TEXT("width"), FMath::RoundToInt(AbsSize.X));
                RectObj->SetNumberField(TEXT("height"), FMath::RoundToInt(AbsSize.Y));
                RefObj->SetObjectField(TEXT("rect"), RectObj);

                RefsJson.Add(MakeShareable(new FJsonValueObject(RefObj)));
            }
        }

        FChildren* Children = Widget->GetChildren();
        if (Children != nullptr)
        {
            for (int32 Idx = Children->Num() - 1; Idx >= 0; --Idx)
            {
                Stack.Add(Children->GetChildAt(Idx));
            }
        }
    }

    const double ElapsedMs = (FPlatformTime::Seconds() - StartSec) * 1000.0;
    TSharedRef<FJsonObject> Result = MakeShareable(new FJsonObject());
    Result->SetStringField(TEXT("snapshot_id"), CurrentSnapshotId);
    Result->SetNumberField(TEXT("generation"), static_cast<double>(Generation));
    Result->SetBoolField(TEXT("complete"), RefsJson.Num() < MaxNodes && Scanned < CandidateLimit);
    Result->SetNumberField(TEXT("elapsed_ms"), FMath::RoundToDouble(ElapsedMs * 100.0) / 100.0);
    Result->SetNumberField(TEXT("scanned_widgets"), Scanned);
    Result->SetArrayField(TEXT("refs"), RefsJson);
    return MakeOkResponse(Result);
}

bool FDccMcpCuaPipeServer::ResolveAndConsumeRef(
    const FString& SnapshotId,
    const FString& RefId,
    const FString& RequiredAction,
    FSemanticRefEntry& OutEntry,
    FString& OutErrorCode,
    FString& OutErrorMessage)
{
    if (SnapshotId != CurrentSnapshotId)
    {
        OutErrorCode = TEXT("stale_observation");
        OutErrorMessage = TEXT("snapshot_id is no longer current");
        return false;
    }

    const FSemanticRefEntry* Found = CurrentRefs.Find(RefId);
    if (Found == nullptr)
    {
        OutErrorCode = TEXT("stale_observation");
        OutErrorMessage = TEXT("semantic ref is unknown or expired");
        return false;
    }

    TSharedPtr<SWidget> Pinned = Found->Widget.Pin();
    if (!Pinned.IsValid() || !Pinned->GetVisibility().IsVisible() || !Pinned->IsEnabled())
    {
        OutErrorCode = TEXT("stale_observation");
        OutErrorMessage = TEXT("Slate widget is no longer valid, visible, or enabled");
        return false;
    }

    if (!Found->Actions.Contains(RequiredAction))
    {
        OutErrorCode = TEXT("stale_observation");
        OutErrorMessage = FString::Printf(TEXT("semantic ref does not allow action '%s'"), *RequiredAction);
        return false;
    }

    OutEntry = *Found;
    // One-shot consumption matching dcc-cua browser/Qt contracts.
    CurrentRefs.Reset();
    CurrentSnapshotId.Empty();
    return true;
}

FString FDccMcpCuaPipeServer::HandleClick(const FString& SnapshotId, const FString& RefId)
{
    if (!FSlateApplication::IsInitialized())
    {
        return MakeErrorResponse(TEXT("slate_unavailable"), TEXT("Slate application is not initialized"));
    }

    FSemanticRefEntry Entry;
    FString ErrCode, ErrMsg;
    if (!ResolveAndConsumeRef(SnapshotId, RefId, TEXT("click"), Entry, ErrCode, ErrMsg))
    {
        return MakeErrorResponse(ErrCode, ErrMsg);
    }

    TSharedPtr<SWidget> Widget = Entry.Widget.Pin();
    const FGeometry& Geo = Widget->GetCachedGeometry();
    const FVector2D Center = Geo.GetAbsolutePosition() + (Geo.GetAbsoluteSize() * 0.5f);

    FSlateApplication& SlateApp = FSlateApplication::Get();
    TSharedPtr<SWindow> Window = SlateApp.FindWidgetWindow(Widget.ToSharedRef());
    TSharedPtr<FGenericWindow> NativeWin = Window.IsValid() ? Window->GetNativeWindow() : nullptr;

    TSet<FKey> PressedButtons;
    PressedButtons.Add(EKeys::LeftMouseButton);

#if ENGINE_MAJOR_VERSION >= 5
    FPointerEvent MouseDownEvent(
        0,
        FSlateApplicationBase::CursorPointerIndex,
        FVector2f(Center),
        FVector2f(Center),
        PressedButtons,
        EKeys::LeftMouseButton,
        0.0f,
        FModifierKeysState());
    PressedButtons.Reset();
    FPointerEvent MouseUpEvent(
        0,
        FSlateApplicationBase::CursorPointerIndex,
        FVector2f(Center),
        FVector2f(Center),
        PressedButtons,
        EKeys::LeftMouseButton,
        0.0f,
        FModifierKeysState());
#else
    FPointerEvent MouseDownEvent(
        0,
        Center,
        Center,
        PressedButtons,
        EKeys::LeftMouseButton,
        0.0f,
        FModifierKeysState());
    PressedButtons.Reset();
    FPointerEvent MouseUpEvent(
        0,
        Center,
        Center,
        PressedButtons,
        EKeys::LeftMouseButton,
        0.0f,
        FModifierKeysState());
#endif

    SlateApp.ProcessMouseButtonDownEvent(NativeWin, MouseDownEvent);
    SlateApp.ProcessMouseButtonUpEvent(MouseUpEvent);

    TSharedRef<FJsonObject> Result = MakeShareable(new FJsonObject());
    Result->SetBoolField(TEXT("action_attempted"), true);
    Result->SetBoolField(TEXT("in_process_dispatched"), true);
    Result->SetBoolField(TEXT("physical_input_sent"), false);
    Result->SetNumberField(TEXT("x"), FMath::RoundToInt(Center.X));
    Result->SetNumberField(TEXT("y"), FMath::RoundToInt(Center.Y));
    return MakeOkResponse(Result);
}

FString FDccMcpCuaPipeServer::HandleType(const FString& SnapshotId, const FString& RefId, const FString& Text, bool bReplace)
{
    if (!FSlateApplication::IsInitialized())
    {
        return MakeErrorResponse(TEXT("slate_unavailable"), TEXT("Slate application is not initialized"));
    }
    if (Text.Len() > MaxTextChars)
    {
        return MakeErrorResponse(TEXT("invalid_request"), TEXT("text exceeds maximum length"));
    }
    if (!bReplace)
    {
        return MakeErrorResponse(TEXT("invalid_request"), TEXT("type currently requires replace=true"));
    }

    FSemanticRefEntry Entry;
    FString ErrCode, ErrMsg;
    if (!ResolveAndConsumeRef(SnapshotId, RefId, TEXT("type"), Entry, ErrCode, ErrMsg))
    {
        return MakeErrorResponse(ErrCode, ErrMsg);
    }

    if (Entry.bSensitive)
    {
        return MakeErrorResponse(TEXT("trusted_human_required"), TEXT("password fields remain a trusted human boundary"));
    }

    TSharedPtr<SWidget> Widget = Entry.Widget.Pin();
    FSlateApplication& SlateApp = FSlateApplication::Get();
    SlateApp.SetKeyboardFocus(Widget, EFocusCause::SetDirectly);

    // Select all existing text (Ctrl+A) before inserting replacement characters.
    const FModifierKeysState CtrlState(false, false, true, false, false, false, false, false, false);
    FKeyEvent SelectAllEvent(EKeys::A, CtrlState, 0, false, 0, 0);
    SlateApp.ProcessKeyDownEvent(SelectAllEvent);
    SlateApp.ProcessKeyUpEvent(SelectAllEvent);

    const FModifierKeysState NoMods;
    for (int32 i = 0; i < Text.Len(); ++i)
    {
        FCharacterEvent CharEvent(Text[i], NoMods, 0, false);
        SlateApp.ProcessKeyCharEvent(CharEvent);
    }

    TSharedRef<FJsonObject> Result = MakeShareable(new FJsonObject());
    Result->SetBoolField(TEXT("action_attempted"), true);
    Result->SetBoolField(TEXT("in_process_dispatched"), true);
    Result->SetBoolField(TEXT("physical_input_sent"), false);
    Result->SetNumberField(TEXT("chars_sent"), Text.Len());
    return MakeOkResponse(Result);
}

FString FDccMcpCuaPipeServer::MakeOkResponse(const TSharedRef<FJsonObject>& ResultObj)
{
    TSharedRef<FJsonObject> Envelope = MakeShareable(new FJsonObject());
    Envelope->SetBoolField(TEXT("ok"), true);
    Envelope->SetObjectField(TEXT("result"), ResultObj);

    FString Out;
    TSharedRef<TJsonWriter<TCHAR, TCondensedJsonPrintPolicy<TCHAR>>> Writer =
        TJsonWriterFactory<TCHAR, TCondensedJsonPrintPolicy<TCHAR>>::Create(&Out);
    FJsonSerializer::Serialize(Envelope, Writer);
    return Out;
}

FString FDccMcpCuaPipeServer::MakeErrorResponse(const FString& Code, const FString& Message)
{
    TSharedRef<FJsonObject> ErrObj = MakeShareable(new FJsonObject());
    ErrObj->SetStringField(TEXT("code"), Code);
    ErrObj->SetStringField(TEXT("message"), BoundedText(Message));

    TSharedRef<FJsonObject> Envelope = MakeShareable(new FJsonObject());
    Envelope->SetBoolField(TEXT("ok"), false);
    Envelope->SetObjectField(TEXT("error"), ErrObj);

    FString Out;
    TSharedRef<TJsonWriter<TCHAR, TCondensedJsonPrintPolicy<TCHAR>>> Writer =
        TJsonWriterFactory<TCHAR, TCondensedJsonPrintPolicy<TCHAR>>::Create(&Out);
    FJsonSerializer::Serialize(Envelope, Writer);
    return Out;
}
