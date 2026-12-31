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

inline bool ShouldEmitTurretFireFx(
    bool isHost,
    bool localOwnsAuthority,
    bool fallbackHostAuthority,
    bool targetIsLocalPlayer)
{
    // A peer that is personally shot by a turret (for example because of Typhon
    // neuromod hostility) fires real projectiles locally even if another peer
    // currently holds turret authority. Always broadcast fire FX so remote
    // peers see the turret aim, recoil, and muzzle flash.
    if (targetIsLocalPlayer)
        return true;

    return localOwnsAuthority || (isHost && fallbackHostAuthority);
}

inline bool ShouldAcceptRemoteTurretFireFx(
    bool hasAuthorityEntry,
    bool ownerMatchesPacket,
    bool epochMatchesPacket,
    bool sourceMatchesPacketOwner,
    bool packetTargetsSourceLocalPlayer,
    bool sourceIsKnownPeerOrHost)
{
    if (hasAuthorityEntry && ownerMatchesPacket && epochMatchesPacket && sourceMatchesPacketOwner)
        return true;

    return packetTargetsSourceLocalPlayer && sourceIsKnownPeerOrHost && sourceMatchesPacketOwner;
}
} // namespace CoopTurretTyphonPolicy
