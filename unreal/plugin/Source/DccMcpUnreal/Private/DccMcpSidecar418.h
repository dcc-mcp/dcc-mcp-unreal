#pragma once

#include "CoreTypes.h"
#include "Runtime/Launch/Resources/Version.h"

// UE 5.8+ redefines PLATFORM_64BITS as a deprecation token sequence that is
// not a constant expression in #if. Only expand it on UE 4.x, where it is a
// plain integer; the identity sidecar is a UE 4.18 Win64-only feature.
#if ENGINE_MAJOR_VERSION == 4
#define DCC_MCP_WITH_UE418_IDENTITY (ENGINE_MAJOR_VERSION == 4 && ENGINE_MINOR_VERSION == 18 && PLATFORM_WINDOWS && PLATFORM_64BITS && WITH_EDITOR)
#else
#define DCC_MCP_WITH_UE418_IDENTITY 0
#endif
#if DCC_MCP_WITH_UE418_IDENTITY
#include "IDccMcpUnrealIdentity418.h"
#include "Async/AsyncWork.h"
#include "HAL/PlatformProcess.h"
#include "Templates/UniquePtr.h"

namespace DccMcp418
{
	struct FLaunch
	{
		FString InstanceId;
		FString HostRpc;
		uint32 EditorPid = 0;
		uint32 LauncherPid = 0;
		uint32 BoundOwnerPid = 0;
		uint16 GatewayPort = 0;
	};

	// Only values cross the worker boundary. The module owns the task until it joins.
	class FLookup : public FNonAbandonableTask
	{
	public:
		explicit FLookup(const FLaunch& InLaunch) : Launch(InLaunch) {}
		~FLookup() { if (Owner.IsValid()) FPlatformProcess::CloseProc(Owner); }
		void DoWork();
		TStatId GetStatId() const
		{
			RETURN_QUICK_DECLARE_CYCLE_STAT(FLookup, STATGROUP_ThreadPoolAsyncTasks);
		}

		const FLaunch Launch;
		uint32 OwnerPid = 0;
		FProcHandle Owner;
	};

	class FSidecar final : public IDccMcpUnrealIdentity418
	{
	public:
		bool Start(const FString& Executable, const FString& Args, const FString& HostRpc, const FString& GatewayPort, const FString& Entry);
		void Stop();

	private:
		FString Snapshot() override;

		FLaunch Launch;
		FProcHandle Launcher;
		FProcHandle Owner;
		TUniquePtr<FAsyncTask<FLookup>> Pending;
		double RequestedAt = -1;
		double ConfirmedAt = -1;
		bool bConfirmed = false;
		bool bPublished = false;
	};
}
#endif
