#pragma once

#include <cstdint>

namespace CoopSharedStoragePolicy
{
constexpr float kSharedStoragePendingOpenTimeoutSeconds = 3.0f;

inline bool ShouldBypassSharedStorageDefer(
    bool takesTrash,
    uint64_t guid,
    bool sessionGameplayReady,
    bool hasRemoteEndpoint)
{
    if (takesTrash)
        return true;
    if (guid == 0 || !sessionGameplayReady || !hasRemoteEndpoint)
        return true;
    return false;
}

inline bool IsSharedStorageGrantAndSnapshotReady(
    bool localGrantReceived,
    uint32_t localGrantTransaction,
    uint32_t lastAppliedSnapshotTransaction)
{
    return localGrantReceived &&
        localGrantTransaction != 0 &&
        lastAppliedSnapshotTransaction == localGrantTransaction;
}

inline bool ShouldClearPendingSharedStorageOpen(
    bool pendingActive,
    float pendingSeconds,
    float timeoutSeconds,
    bool sessionGameplayReady,
    uint64_t pendingAreaId,
    uint64_t currentAreaId)
{
    if (!pendingActive)
        return false;
    if (!sessionGameplayReady)
        return true;
    if (pendingAreaId != 0 && currentAreaId != 0 && pendingAreaId != currentAreaId)
        return true;
    return pendingSeconds >= timeoutSeconds;
}

inline bool ShouldAbortPendingSharedStorageCompletion(
    bool pdaOpened,
    bool pdaTransitioning,
    bool externalAlreadyOpen,
    bool localPlayerDowned,
    bool multiplayerUiOpen,
    bool sessionGameplayReady)
{
    return pdaOpened ||
        pdaTransitioning ||
        externalAlreadyOpen ||
        localPlayerDowned ||
        multiplayerUiOpen ||
        !sessionGameplayReady;
}
}
