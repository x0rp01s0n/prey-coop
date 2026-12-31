#pragma once

#include <cstdint>

namespace CoopLivePropCorpsePolicy
{
constexpr uint64_t kStableCorpseGuidTagMask = 0xFFFF000000000000ULL;
constexpr uint64_t kStableCorpseGuidTag = 0xC0DE000000000000ULL;
constexpr uint64_t kStableCorpseGuidPayloadMask = 0x0000FFFFFFFFFFFFULL;
constexpr uint64_t kSyntheticGuidMask = 0x8000000000000000ULL;

inline bool ShouldAllowPuppetEntityAsLiveProp(
    bool isPlayerProxyOrMimic,
    bool isEnemyPuppet,
    bool isCorpseOrCarried)
{
    if (isPlayerProxyOrMimic)
        return false;
    if (isEnemyPuppet)
        return isCorpseOrCarried;
    return true;
}

inline bool ShouldBypassRemoteEnemyTransformGate(
    bool livePropApplyActive,
    bool areaOverlayApplyActive,
    bool enemyDead,
    bool locallyCarried)
{
    return livePropApplyActive ||
        areaOverlayApplyActive ||
        enemyDead ||
        locallyCarried;
}

inline uint64_t SelectLivePropTrackingGuid(
    uint64_t rawGuid,
    bool isCorpseNpc,
    uint64_t scriptedCorpseKey,
    uint64_t stableEnemyId,
    uint32_t entityId)
{
    if (rawGuid != 0)
        return rawGuid;
    if (isCorpseNpc)
    {
        if (scriptedCorpseKey != 0)
            return scriptedCorpseKey;
        if (stableEnemyId == 0)
            return 0;
        return kStableCorpseGuidTag | (stableEnemyId & kStableCorpseGuidPayloadMask);
    }
    if (entityId == 0)
        return 0;
    return kSyntheticGuidMask | entityId;
}
}
