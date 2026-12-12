#pragma once

#include "CoreTypes.h"
#include "Runtime/Launch/Resources/Version.h"

#if ENGINE_MAJOR_VERSION == 4 && ENGINE_MINOR_VERSION == 18 && PLATFORM_WINDOWS && PLATFORM_64BITS && WITH_EDITOR
#include "CoreGlobals.h"
#include "Features/IModularFeature.h"
#include "Features/IModularFeatures.h"
#include "Containers/UnrealString.h"

/**
 * Optional, in-process UE 4.18 Win64 Editor observation. Include this header
 * from a trusted companion using Core and the adapter's public include path.
 * Poll GetCurrentInstanceId() on the game thread without loading the adapter.
 * The first call schedules a lookup and returns empty. Later calls reuse a
 * confirmation for at most two seconds and request refreshes on demand.
 * Discard old values on any change, including an empty result. Never retain
 * a provider pointer or pass process handles or grants to web content.
 *
 * Pair the full lowercase UUID with dccType "unreal" and the calling Editor's
 * own PID. Never substitute a process ID from a launcher or a registry row.
 * Desktop must independently verify the requesting peer, current Editor PID,
 * registration and scoped grant for every operation.
 */
class IDccMcpUnrealIdentity418 : public IModularFeature
{
public:
	static FName FeatureName() { return FName(TEXT("DccMcpUnreal.Identity418.v1")); }

	static FString GetCurrentInstanceId()
	{
		if (!IsInGameThread()) return FString();
		const auto Providers = IModularFeatures::Get().GetModularFeatureImplementations<IDccMcpUnrealIdentity418>(FeatureName());
		return Providers.Num() == 1 && Providers[0] ? Providers[0]->Snapshot() : FString();
	}

protected:
	virtual ~IDccMcpUnrealIdentity418() = default;

private:
	virtual FString Snapshot() = 0;
};
#endif
