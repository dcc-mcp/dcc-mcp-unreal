#include "DccMcpSidecar418.h"

#if DCC_MCP_WITH_UE418_IDENTITY
#include "HAL/PlatformTime.h"
#include "Json.h"
#include <string>
#include "Windows/AllowWindowsPlatformTypes.h"
#include <objbase.h>
#include <winhttp.h>
#include "Windows/HideWindowsPlatformTypes.h"

#pragma comment(lib, "ole32.lib")
#pragma comment(lib, "winhttp.lib")

namespace DccMcp418
{
namespace
{
	constexpr double MaxSampleAge = 2.0;
	constexpr double RefreshInterval = 0.5;

	// An explicitly selected system interpreter can own the launcher when a
	// frozen distribution is unavailable. There is no command shell or PATH lookup.
	bool IsLocalFile(const FString& Input, const wchar_t* Expected)
	{
		const std::wstring Path(*Input);
		if (Path.size() < 4 || Path.size() >= 1023 || Path[1] != L':' ||
			(Path[2] != L'/' && Path[2] != L'\\') ||
			Path.find_first_of(L"\r\n\t\"") != std::wstring::npos ||
			Path.find(L':', 2) != std::wstring::npos) return false;
		const wchar_t Drive[] = { Path[0], L':', L'\\', 0 };
		if (::GetDriveTypeW(Drive) != DRIVE_FIXED) return false;
		const size_t Leaf = Path.find_last_of(L"/\\") + 1;
		if (_wcsicmp(Path.c_str() + Leaf, Expected)) return false;
		const DWORD Attributes = ::GetFileAttributesW(Path.c_str());
		return Attributes != INVALID_FILE_ATTRIBUTES &&
			!(Attributes & (FILE_ATTRIBUTE_DIRECTORY | FILE_ATTRIBUTE_REPARSE_POINT));
	}

	uint16 ParseGatewayPort(const FString& Value)
	{
		if (Value.IsEmpty()) return 9765;
		if (Value.Len() > 5) return 0;
		uint32 Port = 0;
		for (TCHAR Digit : Value)
		{
			if (Digit < '0' || Digit > '9') return 0;
			Port = Port * 10 + (Digit - '0');
		}
		return Port <= 65535 ? static_cast<uint16>(Port) : 0;
	}

	struct FHttpHandle
	{
		explicit FHttpHandle(HINTERNET InHandle) : Handle(InHandle) {}
		~FHttpHandle() { if (Handle) WinHttpCloseHandle(Handle); }
		FHttpHandle(const FHttpHandle&) = delete;
		FHttpHandle& operator=(const FHttpHandle&) = delete;
		HINTERNET Handle;
	};

	// WinINet in 4.18 inherits browser settings. Keep this read strictly local.
	bool ReadInstances(uint16 Port, FString& Body)
	{
		const double Deadline = FPlatformTime::Seconds() + 1.0;
		FHttpHandle Session(WinHttpOpen(L"DccMcpUnreal/4.18", WINHTTP_ACCESS_TYPE_NO_PROXY,
			WINHTTP_NO_PROXY_NAME, WINHTTP_NO_PROXY_BYPASS, 0));
		if (!Session.Handle || !WinHttpSetTimeouts(Session.Handle, 250, 250, 250, 250)) return false;
		FHttpHandle Connection(WinHttpConnect(Session.Handle, L"127.0.0.1", Port, 0));
		if (!Connection.Handle) return false;
		FHttpHandle Request(WinHttpOpenRequest(Connection.Handle, L"GET", L"/v1/instances", nullptr,
			WINHTTP_NO_REFERER, WINHTTP_DEFAULT_ACCEPT_TYPES, WINHTTP_FLAG_REFRESH));
		if (!Request.Handle) return false;
		uint32 Disable = WINHTTP_DISABLE_REDIRECTS | WINHTTP_DISABLE_COOKIES | WINHTTP_DISABLE_AUTHENTICATION;
		if (!WinHttpSetOption(Request.Handle, WINHTTP_OPTION_DISABLE_FEATURE, &Disable, sizeof(Disable)) ||
			!WinHttpSendRequest(Request.Handle, WINHTTP_NO_ADDITIONAL_HEADERS, 0, nullptr, 0, 0, 0) ||
			!WinHttpReceiveResponse(Request.Handle, nullptr)) return false;

		::DWORD Status = 0, Size = sizeof(Status);
		if (!WinHttpQueryHeaders(Request.Handle, WINHTTP_QUERY_STATUS_CODE | WINHTTP_QUERY_FLAG_NUMBER,
			nullptr, &Status, &Size, nullptr) || Status != 200) return false;

		TArray<ANSICHAR> Bytes;
		ANSICHAR Buffer[8192];
		while (FPlatformTime::Seconds() < Deadline)
		{
			::DWORD Count = 0;
			if (!WinHttpReadData(Request.Handle, Buffer, sizeof(Buffer), &Count)) return false;
			if (!Count)
			{
				if (!Bytes.Num() || Bytes.Contains('\0')) return false;
				FUTF8ToTCHAR Text(Bytes.GetData(), Bytes.Num());
				Body = FString(Text.Length(), Text.Get());
				return true;
			}
			if (Bytes.Num() + Count > 1024 * 1024) return false;
			Bytes.Append(Buffer, static_cast<int32>(Count));
		}
		return false;
	}

	FString StringField(const FJsonObject& Row, const TCHAR* Key)
	{
		return Row.HasTypedField<EJson::String>(Key) ? Row.GetStringField(Key) : FString();
	}

	// UE 4.18 FString operators compare case-insensitively.
	bool Exact(const FString& Value, const FString& Expected)
	{
		return Value.Len() == Expected.Len() && Value.Equals(Expected, ESearchCase::CaseSensitive);
	}

	uint32 ProcessId(const FJsonObject& Row, const TCHAR* Key)
	{
		if (!Row.HasTypedField<EJson::Number>(Key)) return 0;
		const double Value = Row.GetNumberField(Key);
		return Value > 0 && Value <= MAX_uint32 && static_cast<uint32>(Value) == Value
			? static_cast<uint32>(Value) : 0;
	}

	uint32 RegisteredOwner(const FString& Body, const FLaunch& Launch)
	{
		TSharedPtr<FJsonObject> Root;
		const TArray<TSharedPtr<FJsonValue>>* Rows = nullptr;
		if (!FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Body), Root) ||
			!Root.IsValid() || !Root->TryGetArrayField(TEXT("instances"), Rows) || !Rows) return 0;

		const FJsonObject* Match = nullptr;
		for (const auto& Value : *Rows)
		{
			const TSharedPtr<FJsonObject>* Row = nullptr;
			if (!Value.IsValid() || !Value->TryGetObject(Row) || !Row || !Row->IsValid()) return 0;
			const FString Id = StringField(**Row, TEXT("instance_id"));
			if (!Id.Equals(Launch.InstanceId, ESearchCase::IgnoreCase)) continue;
			if (Match || !Exact(Id, Launch.InstanceId)) return 0;
			Match = Row->Get();
		}
		if (!Match) return 0;

		const uint32 Pid = ProcessId(*Match, TEXT("pid"));
		const FString Status = StringField(*Match, TEXT("status"));
		const TSharedPtr<FJsonObject>* Metadata = nullptr;
		const TSharedPtr<FJsonObject>* Dispatch = nullptr;
		if (!Pid || Pid == Launch.EditorPid || ProcessId(*Match, TEXT("host_pid")) != Launch.EditorPid ||
			!Exact(StringField(*Match, TEXT("dcc_type")), TEXT("unreal")) ||
			!Exact(StringField(*Match, TEXT("host")), TEXT("127.0.0.1")) ||
			(!Exact(Status, TEXT("available")) && !Exact(Status, TEXT("busy"))) ||
			!Match->HasTypedField<EJson::Boolean>(TEXT("stale")) || Match->GetBoolField(TEXT("stale")) ||
			StringField(*Match, TEXT("mcp_url")).TrimStartAndEnd().IsEmpty() ||
			!Match->TryGetObjectField(TEXT("dispatch"), Dispatch) || !Dispatch || !Dispatch->IsValid() ||
			!(*Dispatch)->HasTypedField<EJson::Boolean>(TEXT("ready")) || !(*Dispatch)->GetBoolField(TEXT("ready")) ||
			!Match->TryGetObjectField(TEXT("metadata"), Metadata) || !Metadata || !Metadata->IsValid()) return 0;

		const FJsonObject& Meta = **Metadata;
		if (!Exact(StringField(Meta, TEXT("dcc_mcp_role")), TEXT("per-dcc-sidecar")) ||
			!Exact(StringField(Meta, TEXT("sidecar_pid")), FString::Printf(TEXT("%u"), Pid)) ||
			!Exact(StringField(Meta, TEXT("host_rpc_uri")), Launch.HostRpc) ||
			!Exact(StringField(Meta, TEXT("dispatch_status")), TEXT("ready"))) return 0;
		return Pid;
	}
}

void FLookup::DoWork()
{
	FString Body;
	if (!ReadInstances(Launch.GatewayPort, Body)) return;
	const uint32 Pid = RegisteredOwner(Body, Launch);
	if (!Pid) return;
	if (Launch.BoundOwnerPid)
	{
		if (Pid == Launch.BoundOwnerPid) OwnerPid = Pid;
		return;
	}
	// Pin the OS process before checking its parent. Later reads use this same handle.
	Owner = FProcHandle(::OpenProcess(SYNCHRONIZE, false, Pid));
	if (!Owner.IsValid() || !FPlatformProcess::IsProcRunning(Owner)) return;
	if (Pid == Launch.LauncherPid)
	{
		OwnerPid = Pid;
		return;
	}
	// The standalone dcc-mcp-unreal launcher starts the server as its direct child.
	FPlatformProcess::FProcEnumerator Processes;
	while (Processes.MoveNext())
	{
		const auto Info = Processes.GetCurrent();
		if (Info.GetPID() == Pid)
		{
			if (Info.GetParentPID() == Launch.LauncherPid) OwnerPid = Pid;
			return;
		}
	}
}

bool FSidecar::Start(const FString& Executable, const FString& Args, const FString& HostRpc, const FString& GatewayPort, const FString& Entry)
{
	Stop();
	// Preserve the Windows GUID field order. UE 4.18 formats four uint32 words.
	GUID Id = {};
	TCHAR Braced[39] = {};
	if (::CoCreateGuid(&Id) != S_OK || ::StringFromGUID2(Id, Braced, 39) != 39) return false;
	Launch.InstanceId = FString(36, Braced + 1).ToLower();
	Launch.EditorPid = FPlatformProcess::GetCurrentProcessId();
	Launch.HostRpc = HostRpc;
	Launch.GatewayPort = ParseGatewayPort(GatewayPort);
	FString Command = Args + TEXT(" --instance-id ") + Launch.InstanceId;
	if (!Entry.IsEmpty())
	{
		if (!IsLocalFile(Executable, L"python.exe") || !IsLocalFile(Entry, L"dcc_mcp_unreal_sidecar.py")) return false;
		Command = FString(TEXT("-I -B -S \"")) + Entry + TEXT("\" ") + Command;
	}
	Launcher = FPlatformProcess::CreateProc(*Executable, *Command, true, true, true, &Launch.LauncherPid, 0, nullptr, nullptr);
	if (!Launcher.IsValid()) return false;
	if (Launch.LauncherPid && Launch.GatewayPort)
	{
		bPublished = true;
		IModularFeatures::Get().RegisterModularFeature(FeatureName(), this);
	}
	return true;
}

FString FSidecar::Snapshot()
{
	if (!bPublished || !GThreadPool || Launch.EditorPid != FPlatformProcess::GetCurrentProcessId() ||
		!FPlatformProcess::IsProcRunning(Launcher)) return FString();

	const double Now = FPlatformTime::Seconds();
	if (Pending && Pending->IsDone())
	{
		FLookup& Result = Pending->GetTask();
		bConfirmed = Result.OwnerPid && Now - RequestedAt <= MaxSampleAge;
		if (bConfirmed && !Launch.BoundOwnerPid)
		{
			Owner = Result.Owner;
			Result.Owner.Reset();
			Launch.BoundOwnerPid = Result.OwnerPid;
		}
		Pending.Reset();
		if (bConfirmed) ConfirmedAt = RequestedAt;
	}
	if (Launch.BoundOwnerPid && !FPlatformProcess::IsProcRunning(Owner)) return FString();
	if (!Pending && Now - RequestedAt >= RefreshInterval)
	{
		RequestedAt = Now;
		Pending = MakeUnique<FAsyncTask<FLookup>>(Launch);
		Pending->StartBackgroundTask();
	}
	return bConfirmed && Now - ConfirmedAt <= MaxSampleAge ? Launch.InstanceId : FString();
}

void FSidecar::Stop()
{
	if (bPublished)
	{
		bPublished = false;
		IModularFeatures::Get().UnregisterModularFeature(FeatureName(), this);
	}
	if (Pending)
	{
		if (!Pending->Cancel()) Pending->EnsureCompletion(false);
		Pending.Reset();
	}
	if (Owner.IsValid()) FPlatformProcess::CloseProc(Owner);
	if (Launcher.IsValid())
	{
		if (FPlatformProcess::IsProcRunning(Launcher)) FPlatformProcess::TerminateProc(Launcher, true);
		FPlatformProcess::CloseProc(Launcher);
	}
	Launch = FLaunch();
	bConfirmed = false;
	RequestedAt = -1;
}
}
#endif
