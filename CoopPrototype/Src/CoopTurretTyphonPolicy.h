#pragma once

#include <cstdint>

namespace CoopTurretTyphonPolicy
{
constexpr uint64_t kArkTurretDefaultFactionGuid = 0xf420d2485537f8cbULL;

constexpr int kArkTyphonStatusNone = 0;
constexpr int kArkTyphonStatusPartial = 1;
constexpr int kArkTyphonStatusFull = 2;

inline bool ShouldDefaultTurretsBeHostileToLocalPlayer(int typhonStatusValue)
{
    return typhonStatusValue == kArkTyphonStatusFull;
}

struct TurretProjectileSuppressionDecision
{
    bool suppressProjectile = false;
    bool requestAuthorityClaim = false;
};

inline TurretProjectileSuppressionDecision EvaluateTurretProjectileSuppression(
    bool isHost,
    bool localOwnsAuthority,
    bool fallbackHostAuthority,
    bool targetIsLocalPlayer)
{
    // Only the local machine can damage its own ArkPlayer. Never suppress a
    // turret shot aimed at the local player and never steal world or NPC
    // turret authority just because a turret targeted a player locally.
    if (targetIsLocalPlayer)
        return { false, false };

    if (localOwnsAuthority || (isHost && fallbackHostAuthority))
        return { false, false };

    if (!isHost && fallbackHostAuthority)
        return { true, true };

    return { true, false };
}
} // namespace CoopTurretTyphonPolicy
