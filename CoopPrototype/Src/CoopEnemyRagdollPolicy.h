#pragma once

#include <cstdint>

namespace CoopEnemyRagdollPolicy
{
constexpr uint64_t kMaxSaneIndefiniteRagdollCount = 8;
constexpr float kRagdollRecoveryGraceSeconds = 0.75f;

struct RemoteRagdollSyncInput
{
    bool authorityRagdolled = false;
    bool localIsRagdolled = false;
    bool trackerApplied = false;
    bool inNativeRagdollFsmState = false;
    uint64_t nativeIndefiniteCount = 0;
    float mismatchSeconds = 0.0f;
};

struct RemoteRagdollSyncDecision
{
    bool shouldPushIndefinite = false;
    bool shouldPopIndefinite = false;
    bool shouldZeroCorruptIndefiniteCount = false;
    bool shouldZeroTimedRagdollInterval = false;
    bool shouldZeroRagdollVelocity = false;
    bool shouldForceStandUpFallback = false;
    bool suppressRootTransformDrag = false;
    bool nextTrackerApplied = false;
};

inline bool ShouldAllowLocalNativeRagdollEntry(
    bool remoteDriven,
    bool localVanillaAuthority,
    bool applyingRemoteDeathCommit,
    uint32_t authorityBodyFlags,
    uint32_t ragdolledFlagMask)
{
    if (!remoteDriven || localVanillaAuthority || applyingRemoteDeathCommit)
        return true;

    // Only explicit authority ragdoll allows local ragdoll entry on a remote-driven
    // NPC. Standing HitReact flinches must not allow local explosions to collapse
    // a remote-owned enemy into an unsynced ragdoll.
    return (authorityBodyFlags & ragdolledFlagMask) != 0;
}

inline RemoteRagdollSyncDecision EvaluateRemoteRagdollSync(const RemoteRagdollSyncInput& in)
{
    RemoteRagdollSyncDecision out = {};
    out.nextTrackerApplied = in.trackerApplied;

    if (in.authorityRagdolled)
    {
        if (!in.localIsRagdolled || !in.trackerApplied ||
            (in.inNativeRagdollFsmState && in.nativeIndefiniteCount == 0))
        {
            out.shouldPushIndefinite = true;
        }
        out.nextTrackerApplied = true;
        return out;
    }

    // Authority is standing/not ragdolled.
    out.nextTrackerApplied = false;

    if (in.inNativeRagdollFsmState)
    {
        if (in.nativeIndefiniteCount > kMaxSaneIndefiniteRagdollCount)
        {
            // Recover from uint64 underflow (0 -> 0xFFFFFFFFFFFFFFFF) in native PopIndefiniteRagdoll.
            out.shouldZeroCorruptIndefiniteCount = true;
        }
        else if (in.nativeIndefiniteCount > 0)
        {
            out.shouldPopIndefinite = true;
        }
        out.shouldZeroTimedRagdollInterval = true;
    }

    if (in.localIsRagdolled)
    {
        out.shouldZeroRagdollVelocity = true;
        if (in.mismatchSeconds >= kRagdollRecoveryGraceSeconds)
        {
            out.shouldForceStandUpFallback = true;
        }
        else
        {
            // Stop dragging the ragdoll with SetWorldTM during the short exit window
            // so CryEngine sees a settled body and finishes standing up naturally.
            out.suppressRootTransformDrag = true;
        }
    }

    return out;
}

inline bool ShouldPopIndefiniteOnAuthorityHandoff(
    bool inNativeRagdollFsmState,
    uint64_t nativeIndefiniteCount,
    bool& outZeroCorruptCount)
{
    outZeroCorruptCount = false;
    if (!inNativeRagdollFsmState || nativeIndefiniteCount == 0)
        return false;
    if (nativeIndefiniteCount > kMaxSaneIndefiniteRagdollCount)
    {
        outZeroCorruptCount = true;
        return false;
    }
    return true;
}
} // namespace CoopEnemyRagdollPolicy
