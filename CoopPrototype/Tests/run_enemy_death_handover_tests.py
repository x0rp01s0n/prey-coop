#!/usr/bin/env python3
"""Exercise committed death, epoch handover, unbound death, and native-kill paths without Prey."""

import os
from pathlib import Path
import shlex
import subprocess
import tempfile


def main():
    source_dir = Path(__file__).resolve().parents[1] / "Src"
    replication = (source_dir / "CoopEnemyReplication.cpp").read_text()
    modmain = (source_dir / "ModMain.cpp").read_text()

    helpers = replication[
        replication.index("bool ModMain::HasCommittedEnemyDeath("):
        replication.index("IEntity* ModMain::TryBindClientLocalEnemyForLocomotion(")
    ]
    bind_start = replication.index("IEntity* ModMain::TryBindClientLocalEnemyForLocomotion(")
    bind_gate_end = replication.index("    // Let the dispenser finish native movement", bind_start)
    bind_gate = (
        replication[bind_start:bind_gate_end]
        + "    (void)position; (void)rotation;\n    ++committedDeathBinds;\n    return &boundEntity;\n}\n"
    )

    mirror_fallback = replication[
        replication.index("static bool ShouldFinishMirroredEnemyDeath("):
        replication.index("bool ModMain::ApplyEnemyDeathCommitToLocal(")
    ]
    apply_death_start = replication.index("bool ModMain::ApplyEnemyDeathCommitToLocal(")
    apply_death_lookup_end = replication.index("    const IEntityArchetype* localArchetype =", apply_death_start)
    apply_death_lookup = (
        replication[apply_death_start:apply_death_lookup_end]
        + "    (void)deathPacket; (void)reason;\n    ++deathApplyReachedBody;\n    return true;\n}\n"
    )

    dispatch_start = replication.index("void ModMain::HandleRemoteEnemyAuthorityStateOnAreaAuthority(")
    arbitration_start = replication.index("    const bool claim =", dispatch_start)
    dispatch = replication[dispatch_start:arbitration_start] + "    ++arbitrations;\n}\n"

    death_pres_start = modmain.index("void ModMain::HandleEnemyDeathPresentation(")
    death_pres_end = modmain.index("\nvoid ModMain::HandleGooResult(", death_pres_start)
    death_pres = modmain[death_pres_start:death_pres_end]

    native_death_start = modmain.index("void ModMain::NoteNativeEnemyKill(")
    native_death_end = modmain.index("\nbool ModMain::ReplayNativeScriptedEnemyKill(", native_death_start)
    native_death = modmain[native_death_start:native_death_end]

    native_kill_pres_start = modmain.index("bool ModMain::QueueLocalEnemyNativeKillPresentation(")
    native_kill_pres_end = modmain.index("\nbool ModMain::QueueLocalEnemyWrenchFinisherPresentation(", native_kill_pres_start)
    native_kill_pres = modmain[native_kill_pres_start:native_kill_pres_end]

    fixture = r"""
#include "CoopProtocol.h"
#include "CoopSerialSequence.h"
#include <algorithm>
#include <cassert>
#include <cmath>
#include <string>
#include <unordered_map>

namespace CoopEnemyAuthorityPolicy { constexpr uint8_t kKnownAttention = 3; }
enum class CoopNetworkMode { Off, Host, Client };
using EntityId = uint32_t;
constexpr EntityId INVALID_ENTITYID = 0;
constexpr uint64_t kTestMimicNetId = 1;
constexpr uint64_t net = 114, stable = 2000, archetype = 3000, host = 7, owner = 8, other = 9;
constexpr uint64_t levelId = 42;
constexpr uint32_t worldEpoch = 5;
constexpr uint32_t alive = CoopProtocol::kEnemyRosterFlagAlive;
constexpr uint32_t authored = CoopProtocol::kEnemyRosterFlagLevelAuthored;
constexpr uint32_t death = CoopProtocol::kTestMimicStateFlagDead;
constexpr int kInvalidNetworkSocket = -1;
unsigned s_npcWrenchFinisherDepth = 0;

struct Vec3
{
    float x = 0.0f, y = 0.0f, z = 0.0f;
    Vec3() = default;
    Vec3(float x_, float y_, float z_) : x(x_), y(y_), z(z_) {}
    float GetLengthSquared() const { return x * x + y * y + z * z; }
};
enum IdentityTag { IDENTITY };
struct Quat
{
    float w = 1.0f;
    Vec3 v{};
    Quat() = default;
    explicit Quat(IdentityTag) : w(1.0f), v(0.0f, 0.0f, 0.0f) {}
    Quat(float w_, float x_, float y_, float z_) : w(w_), v(x_, y_, z_) {}
    static Quat CreateIdentity() { return Quat(IDENTITY); }
    void Normalize() {}
};
struct HitInfo
{
    EntityId shooterId = 0;
    uint32_t uniqueId = 0;
};
struct ArkNpc
{
    bool dead = true;
    uint64_t m_lastDamagingPackageId = 0;
    HitInfo m_lastDamagingHitInfo{};
    bool IsDead() const { return dead; }
};
struct IEntity
{
    EntityId id = 200;
    bool hidden = false;
    ArkNpc npc{};
    EntityId GetId() const { return id; }
    bool IsHidden() const { return hidden; }
    Vec3 GetWorldPos() const { return Vec3(1.0f, 2.0f, 3.0f); }
    Quat GetWorldRotation() const { return Quat::CreateIdentity(); }
};
namespace EntityUtils
{
    ArkNpc* GetArkNpc(IEntity* entity) { return entity ? &entity->npc : nullptr; }
}
struct EntitySystem
{
    std::unordered_map<EntityId, IEntity*> entities;
    IEntity* GetEntity(EntityId id)
    {
        auto it = entities.find(id);
        return it == entities.end() ? nullptr : it->second;
    }
};
struct Env { EntitySystem* pEntitySystem = nullptr; };
EntitySystem entitySystem;
Env env{&entitySystem};
Env* gEnv = &env;

struct ModMain
{
    enum class EnemyBindMode { Existing, SpawnMissing, NativeRoster };
    struct EnemyRosterRecord
    {
        uint64_t stableEnemyId = stable;
        uint64_t areaId = levelId;
        uint64_t archetypeId = archetype;
        uint64_t entityGuid = stable;
        Vec3 spawnPosition{};
        uint32_t flags = authored | alive;
    };
    struct EnemyAuthorityState
    {
        uint64_t netId = net;
        uint64_t stableEnemyId = stable, archetypeId = archetype, authorityOwnerAccountToken = owner;
        EntityId entityId = 200;
        uint32_t authorityEpoch = 12, remoteAuthorityLastSequence = 39;
        uint64_t previousAuthorityOwnerAccountToken = 0;
        uint32_t previousAuthorityEpoch = 0;
        uint32_t previousAuthorityLastSequence = 0;
        uint32_t rosterFlags = authored | alive, rosterVersion = 3, rosterAnnouncedVersion = 3;
        uint32_t localDeathPresentationEpochSent = 0;
        bool sentDeadState = false;
        bool remoteLocomotionAuthority = true;
        bool remoteAuthorityHasAttention = false;
        bool remoteAuthorityBlocked = false;
        uint64_t remoteTargetAccountToken = 0;
        bool nativeScriptedKillPending = false;
    };
    struct Puppet { EntityId entityId = INVALID_ENTITYID; };
    struct PendingEnemyDeathCommit
    {
        uint64_t archetypeId = 0;
        Vec3 position{};
        Quat rotation = Quat::CreateIdentity();
    };
    struct PendingEnemyDamageSignal
    {
        bool hasHitInfo = false;
        double expiresAt = 100.0;
        uint64_t packageId = 0;
        float scale = 1.0f;
        float targetHealthBeforeHit = 50.0f;
        HitInfo hitInfo{};
    };
    struct Peer { bool sessionReady = true; std::string levelName = "LifeSupport"; };

    std::unordered_map<uint64_t, EnemyRosterRecord> m_enemyRosterByNetId{{net, EnemyRosterRecord{}}};
    std::unordered_map<uint64_t, CoopProtocol::EnemyDeathPresentationPacket> m_enemyDeathPresentations;
    std::unordered_map<uint64_t, uint32_t> m_enemyDeathPresentationLastSequences;
    std::unordered_map<uint64_t, PendingEnemyDeathCommit> m_pendingEnemyDeathCommits;
    std::unordered_map<uint64_t, EnemyAuthorityState> m_enemyAuthorities{{net, {}}};
    std::unordered_map<uint64_t, Puppet> m_enemyPuppets;
    std::unordered_map<EntityId, uint64_t> m_enemyNetIdsByEntity;
    std::unordered_map<EntityId, PendingEnemyDamageSignal> m_pendingEnemyDamageSignals;
    std::unordered_map<uint64_t, Peer> m_remotePeers{{owner, {}}, {other, {}}};
    CoopNetworkMode m_networkMode = CoopNetworkMode::Host;
    bool clientAreaAuthorityActive = false;
    bool m_enemyAttentionAuthoritySyncEnabled = true, m_enemyLocomotionSyncEnabled = true;
    bool m_syncTestMimicSpawn = false;
    bool m_applyingRemoteEnemyDeathCommit = false;
    bool m_damageSyncEnabled = true;
    bool m_hasRemoteEndpoint = true;
    uint64_t m_localAccountToken = host;
    uint64_t m_localLevelId = levelId;
    uint32_t m_localWorldEpoch = worldEpoch;
    uint32_t m_enemyDeathPresentationSequence = 0;
    uint64_t m_activePacketSourceAccountToken = owner;
    unsigned m_enemyAuthorityClaimsDenied = 0, m_enemyAuthorityCandidateReceives = 0;
    unsigned m_receivedEnemyDeathPresentationPackets = 0, m_droppedEnemyDeathPresentationPackets = 0;
    unsigned m_appliedEnemyDeathPresentationPackets = 0;
    unsigned arbitrations = 0, announces = 0, applies = 0, relays = 0;
    unsigned committedDeathBinds = 0, deathApplyReachedBody = 0;
    unsigned exactDeathPresentationsQueued = 0, nativeKillPresentationsSent = 0, clientStateSends = 0;
    CoopProtocol::TestMimicStatePacket lastAppliedPacket{};
    CoopProtocol::TestMimicStatePacket lastRelayedPacket{};
    CoopProtocol::EnemyDeathPresentationPacket lastSentDeathPresentation{};
    uint32_t m_remoteAddress = 0x7F000001u;
    uint16_t m_remotePort = 27015;
    int m_socket = 1;
    uint32_t resolvedHostAddress = 0x0A000001u;
    uint16_t resolvedHostPort = 27777;
    uint32_t lastSentDeathPresentationAddress = 0;
    uint16_t lastSentDeathPresentationPort = 0;
    unsigned hostEndpointResolutions = 0;
    uint64_t lastRelayExcludedAccount = 0;
    std::string m_localLevelName = "LifeSupport", m_lastEnemyAuthorityEvent;
    std::string m_lastEnemyLocomotionEvent, m_lastEnemyDeathPresentationEvent;
    IEntity boundEntity{};

    bool IsGameReady() const { return true; }
    bool IsEnemyReplicationGameplayReady() const { return true; }
    bool IsClientAreaAuthorityActive() const { return clientAreaAuthorityActive; }
    bool IsEnemyRuntimeControlCandidate(const IEntity&) const { return true; }
    double GetNowSeconds() const { return 10.0; }
    uint64_t GetLocalAccountToken() const { return m_localAccountToken; }
    bool IsKnownSameLevel(const std::string& a, const std::string& b) const { return a == b; }
    EnemyAuthorityState* FindEnemyAuthorityByNetId(uint64_t id)
    {
        auto it = m_enemyAuthorities.find(id);
        return it == m_enemyAuthorities.end() ? nullptr : &it->second;
    }
    void EnsureEnemyRosterAnnounced(EnemyAuthorityState& state, const char*)
    {
        assert((state.rosterFlags & alive) == 0 && state.rosterAnnouncedVersion == 0);
        ++announces;
    }
    void ApplyEnemyLocomotionStateToLocal(const CoopProtocol::TestMimicStatePacket& packet)
    {
        assert((packet.flags & death) != 0 && announces >= 1);
        lastAppliedPacket = packet;
        ++applies;
    }
    void SendTestMimicStateTo(const CoopProtocol::TestMimicStatePacket& packet, uint32_t, uint16_t, const char*,
                            uint64_t excluded)
    {
        lastRelayedPacket = packet;
        lastRelayExcludedAccount = excluded;
        ++relays;
    }
    bool QueueLocalEnemyDeathPresentation(
        EnemyAuthorityState& state, IEntity&, const HitInfo&, const char*, uint64_t, float, float)
    {
        state.localDeathPresentationEpochSent = state.authorityEpoch;
        ++exactDeathPresentationsQueued;
        return true;
    }
    bool ResolveSessionHostEndpoint(uint32_t& address, uint16_t& port)
    {
        ++hostEndpointResolutions;
        address = resolvedHostAddress;
        port = resolvedHostPort;
        return true;
    }
    bool SendEnemyDeathPresentationTo(
        const CoopProtocol::EnemyDeathPresentationPacket& packet, uint32_t address, uint16_t port, const char*)
    {
        lastSentDeathPresentation = packet;
        lastSentDeathPresentationAddress = address;
        lastSentDeathPresentationPort = port;
        ++nativeKillPresentationsSent;
        return true;
    }
    bool SendClientEnemyAuthorityStateNow(EnemyAuthorityState&, uint32_t, const char*)
    {
        ++clientStateSends;
        return true;
    }
    void AppendEnemySyncTrace(const char*, const std::string&) {}
    bool HasCommittedEnemyDeath(uint64_t, uint64_t, uint64_t) const;
    bool SuppressLivingEnemyStateAfterDeath(const CoopProtocol::TestMimicStatePacket&);
    IEntity* TryBindClientLocalEnemyForLocomotion(
        uint64_t, uint64_t, const Vec3&, const Quat&, uint64_t, EnemyBindMode, bool = false);
    bool ApplyEnemyDeathCommitToLocal(
        uint64_t, uint64_t, const Vec3*, const Quat*, const CoopProtocol::TestMimicStatePacket*, const char*);
    void HandleRemoteEnemyAuthorityStateOnAreaAuthority(const CoopProtocol::TestMimicStatePacket&, bool);
    void HandleEnemyDeathPresentation(const CoopProtocol::EnemyDeathPresentationPacket&);
    void NoteNativeEnemyKill(EntityId, bool);
    bool QueueLocalEnemyNativeKillPresentation(EnemyAuthorityState&, IEntity&, const char*);
};
""" + helpers + bind_gate + mirror_fallback + apply_death_lookup + dispatch + death_pres + native_death + native_kill_pres + r"""
int main()
{
    // 1. Mirrored death fallback: once the hit was attempted (or inapplicable),
    // finish any still-alive mirror regardless of whether the attacker was local
    // or remote, while still waiting for scheduled delayed deaths (e.g. Q-Beam).
    assert(ShouldFinishMirroredEnemyDeath(true, false, true));
    assert(!ShouldFinishMirroredEnemyDeath(false, false, true));
    assert(!ShouldFinishMirroredEnemyDeath(true, true, true));
    assert(!ShouldFinishMirroredEnemyDeath(true, false, false));

    // 2. Normal current-owner reliable death & invalid-packet rejection.
    CoopProtocol::TestMimicStatePacket packet{};
    packet.enemyNetId = net;
    packet.entityGuid = stable;
    packet.archetypeId = archetype;
    packet.authorityEpoch = 12;
    packet.authorityOwnerAccountToken = owner;
    packet.sequence = 40;
    packet.sourceFlags = CoopProtocol::kEnemyStateSourceFlagAuthorityClaim;
    ModMain mod;
    mod.HandleRemoteEnemyAuthorityStateOnAreaAuthority(packet, false);
    assert(mod.arbitrations == 1 && "a living NPC can still switch attention normally");

    packet.flags = death;
    mod.HandleRemoteEnemyAuthorityStateOnAreaAuthority(packet, false);
    assert(mod.announces == 0 && "an unreliable dead pose cannot commit the roster");
    auto invalid = packet;
    invalid.authorityEpoch = 11;
    mod.HandleRemoteEnemyAuthorityStateOnAreaAuthority(invalid, true);
    invalid = packet;
    invalid.authorityOwnerAccountToken = other;
    mod.m_activePacketSourceAccountToken = other;
    mod.HandleRemoteEnemyAuthorityStateOnAreaAuthority(invalid, true);
    mod.m_activePacketSourceAccountToken = owner;
    invalid = packet;
    invalid.entityGuid = stable + 1;
    mod.HandleRemoteEnemyAuthorityStateOnAreaAuthority(invalid, true);
    invalid = packet;
    invalid.sequence = 39;
    mod.HandleRemoteEnemyAuthorityStateOnAreaAuthority(invalid, true);
    assert(mod.announces == 0 && mod.arbitrations == 1);
    assert(!mod.HasCommittedEnemyDeath(net, stable, archetype));

    mod.HandleRemoteEnemyAuthorityStateOnAreaAuthority(packet, true);
    mod.HandleRemoteEnemyAuthorityStateOnAreaAuthority(packet, true);
    assert(mod.announces == 1 && mod.applies == 1 && mod.relays == 1 && mod.arbitrations == 1);
    assert(mod.lastRelayExcludedAccount == owner);
    assert(mod.m_enemyAuthorities[net].rosterVersion == 4);
    assert(mod.HasCommittedEnemyDeath(net, stable, archetype));
    packet.flags = 0;
    ++packet.sequence;
    ++packet.authorityEpoch;
    mod.HandleRemoteEnemyAuthorityStateOnAreaAuthority(packet, true);
    assert(mod.arbitrations == 1 && "a newer living claim cannot elect a corpse");
    assert(!mod.HasCommittedEnemyDeath(net, stable + 1, archetype));
    assert(!mod.HasCommittedEnemyDeath(net, stable, archetype + 1));
    assert(!mod.HasCommittedEnemyDeath(net, 0, archetype));

    // 3. Split-area Client Area Authority accepts current-owner reliable death.
    mod = ModMain{};
    mod.m_networkMode = CoopNetworkMode::Client;
    mod.clientAreaAuthorityActive = true;
    packet.flags = death;
    packet.authorityEpoch = 12;
    mod.HandleRemoteEnemyAuthorityStateOnAreaAuthority(packet, true);
    assert(mod.announces == 1 && mod.applies == 1 && mod.arbitrations == 0);

    // 4. Epoch-handover-during-death race (Bug 1):
    // 4a. HasCommittedEnemyDeath only treats localDeathPresentationEpochSent as
    // committed for the matching epoch, and non-area-authority Client is not
    // deafened to a newer living epoch if the death was never confirmed.
    mod = ModMain{};
    mod.m_networkMode = CoopNetworkMode::Client;
    mod.clientAreaAuthorityActive = false;
    mod.m_localAccountToken = owner;
    packet.flags = 0;
    mod.m_enemyRosterByNetId[net].flags = authored;
    assert(mod.SuppressLivingEnemyStateAfterDeath(packet));
    mod.m_enemyRosterByNetId[net].flags = authored | alive;
    auto& presentation = mod.m_enemyDeathPresentations[net];
    presentation.stableEnemyId = stable;
    presentation.enemyArchetypeId = archetype;
    assert(mod.SuppressLivingEnemyStateAfterDeath(packet));
    packet.flags = death;
    assert(!mod.SuppressLivingEnemyStateAfterDeath(packet) && "the native death can still be applied");
    mod.m_enemyDeathPresentations.clear();
    assert(!mod.HasCommittedEnemyDeath(net, stable, archetype));
    mod.m_enemyAuthorities[net].localDeathPresentationEpochSent = 12;
    mod.m_enemyAuthorities[net].authorityEpoch = 12;
    assert(mod.HasCommittedEnemyDeath(net, stable, archetype));
    packet.flags = 0;
    packet.authorityEpoch = 12;
    assert(mod.SuppressLivingEnemyStateAfterDeath(packet) && "same-epoch living state suppressed");
    packet.authorityEpoch = 13;
    assert(!mod.SuppressLivingEnemyStateAfterDeath(packet) &&
        "newer living epoch from AreaAuthority must not be permanently dropped");
    mod.m_enemyAuthorities[net].authorityEpoch = 13;
    assert(!mod.HasCommittedEnemyDeath(net, stable, archetype) &&
        "stale epoch-12 local death presentation cannot lock out epoch-13");

    // 4b. Outgoing-owner epoch-12 reliable death accepted cleanly on epoch-13 handover,
    // while non-previous-owner or older stale epochs are still rejected.
    mod = ModMain{};
    auto& handoverState = mod.m_enemyAuthorities[net];
    handoverState.authorityOwnerAccountToken = other;
    handoverState.authorityEpoch = 13;
    handoverState.remoteAuthorityLastSequence = 900;
    handoverState.previousAuthorityOwnerAccountToken = owner;
    handoverState.previousAuthorityEpoch = 12;
    handoverState.previousAuthorityLastSequence = 39;

    // Non-previous-owner sending stale epoch 12 must be rejected.
    auto spoof = packet;
    spoof.flags = death;
    spoof.authorityEpoch = 12;
    spoof.authorityOwnerAccountToken = other;
    spoof.sequence = 901;
    mod.m_activePacketSourceAccountToken = other;
    mod.HandleRemoteEnemyAuthorityStateOnAreaAuthority(spoof, true);
    assert(mod.announces == 0 && "non-previous owner stale epoch must be rejected");

    // Outgoing owner sending epoch 11 (2 epochs old) or stale seq 39 must be rejected.
    mod.m_activePacketSourceAccountToken = owner;
    auto tooOld = packet;
    tooOld.flags = death;
    tooOld.authorityOwnerAccountToken = owner;
    tooOld.authorityEpoch = 11;
    tooOld.sequence = 40;
    mod.HandleRemoteEnemyAuthorityStateOnAreaAuthority(tooOld, true);
    auto staleSeq = tooOld;
    staleSeq.authorityEpoch = 12;
    staleSeq.sequence = 39;
    mod.HandleRemoteEnemyAuthorityStateOnAreaAuthority(staleSeq, true);
    assert(mod.announces == 0 && "epoch-11 or stale seq from outgoing owner must be rejected");

    // Outgoing owner sending epoch 12 seq 40 while alive at epoch 13 is ACCEPTED!
    auto outgoingDeath = tooOld;
    outgoingDeath.authorityEpoch = 12;
    outgoingDeath.sequence = 40;
    mod.HandleRemoteEnemyAuthorityStateOnAreaAuthority(outgoingDeath, true);
    assert(mod.announces == 1 && mod.applies == 1 && mod.relays == 1);
    assert((mod.m_enemyAuthorities[net].rosterFlags & alive) == 0);
    assert(mod.m_enemyAuthorities[net].authorityOwnerAccountToken == host);
    assert(mod.lastAppliedPacket.authorityEpoch == 13);
    assert(mod.lastRelayedPacket.authorityEpoch == 13);
    assert(mod.lastRelayedPacket.authorityOwnerAccountToken == host);
    // Duplicate seq 40 is rejected.
    mod.HandleRemoteEnemyAuthorityStateOnAreaAuthority(outgoingDeath, true);
    assert(mod.announces == 1 && mod.applies == 1 && mod.relays == 1);

    // 4c. HandleEnemyDeathPresentation accepts outgoing-owner epoch-12 presentation
    // on epoch-13 handover and rejects non-previous-owner stale epoch-12.
    mod = ModMain{};
    auto& presState = mod.m_enemyAuthorities[net];
    presState.authorityOwnerAccountToken = other;
    presState.authorityEpoch = 13;
    presState.previousAuthorityOwnerAccountToken = owner;
    presState.previousAuthorityEpoch = 12;
    IEntity hostNpc{};
    hostNpc.id = 200;
    entitySystem.entities.clear();
    entitySystem.entities[200] = &hostNpc;

    CoopProtocol::EnemyDeathPresentationPacket deathPres{};
    deathPres.sequence = 1;
    deathPres.worldEpoch = worldEpoch;
    deathPres.levelId = levelId;
    deathPres.enemyNetId = net;
    deathPres.stableEnemyId = stable;
    deathPres.enemyArchetypeId = archetype;
    deathPres.authorityOwnerAccountToken = other;
    deathPres.authorityEpoch = 12;
    deathPres.flags = CoopProtocol::kEnemyDeathPresentationFlagNativeKill;
    mod.m_activePacketSourceAccountToken = other;
    mod.HandleEnemyDeathPresentation(deathPres);
    assert(mod.m_droppedEnemyDeathPresentationPackets == 1 &&
        "non-previous owner stale death presentation must be dropped");

    deathPres.authorityOwnerAccountToken = owner;
    mod.m_activePacketSourceAccountToken = owner;
    mod.HandleEnemyDeathPresentation(deathPres);
    assert(mod.m_droppedEnemyDeathPresentationPackets == 1);
    assert(mod.m_appliedEnemyDeathPresentationPackets == 1);
    assert(mod.announces == 1 && (mod.m_enemyAuthorities[net].rosterFlags & alive) == 0);
    assert(mod.m_enemyAuthorities[net].authorityOwnerAccountToken == host);

    // 5. Unbound enemy death binding (Bug 3):
    // Living locomotion bind is blocked once dead, while committed death bind
    // binds exact native roster identity and ApplyEnemyDeathCommitToLocal binds
    // an unbound enemy from its dead roster record.
    mod = ModMain{};
    mod.m_networkMode = CoopNetworkMode::Client;
    mod.clientAreaAuthorityActive = false;
    mod.m_localAccountToken = other;
    mod.m_enemyAuthorities.clear();
    mod.m_enemyNetIdsByEntity.clear();
    mod.m_enemyRosterByNetId[net].flags = authored; // Alive == 0
    assert(mod.HasCommittedEnemyDeath(net, stable, archetype));
    assert(mod.TryBindClientLocalEnemyForLocomotion(
        net, archetype, Vec3{}, Quat::CreateIdentity(), stable, ModMain::EnemyBindMode::Existing, false) == nullptr);
    assert(mod.TryBindClientLocalEnemyForLocomotion(
        net, archetype, Vec3{}, Quat::CreateIdentity(), stable, ModMain::EnemyBindMode::Existing, true) == nullptr &&
        "committed death bind must require NativeRoster mode");
    assert(mod.TryBindClientLocalEnemyForLocomotion(
        net, archetype, Vec3{}, Quat::CreateIdentity(), 0, ModMain::EnemyBindMode::NativeRoster, true) == nullptr &&
        "committed death bind must require non-zero stable id");
    // ApplyEnemyDeathCommitToLocal binds unbound dead roster record and reaches body!
    assert(mod.ApplyEnemyDeathCommitToLocal(net, archetype, nullptr, nullptr, nullptr, "unbound roster death"));
    assert(mod.committedDeathBinds == 1 && mod.deathApplyReachedBody == 1);

    // Unbound Client also accepts EnemyDeathPresentation against its roster record!
    mod.m_enemyDeathPresentations.clear();
    mod.m_enemyDeathPresentationLastSequences.clear();
    deathPres.sequence = 2;
    deathPres.authorityOwnerAccountToken = host;
    deathPres.authorityEpoch = 1;
    mod.m_activePacketSourceAccountToken = host;
    mod.HandleEnemyDeathPresentation(deathPres);
    assert(mod.m_droppedEnemyDeathPresentationPackets == 0);
    assert(mod.m_appliedEnemyDeathPresentationPackets == 1);
    assert(mod.committedDeathBinds == 2);

    // 6. Environmental / hazard / shooterId == 0 death in NoteNativeEnemyKill (Bug 4):
    mod = ModMain{};
    mod.m_networkMode = CoopNetworkMode::Client;
    mod.clientAreaAuthorityActive = false;
    mod.m_localAccountToken = owner;
    mod.m_enemyAuthorities[net].authorityOwnerAccountToken = owner;
    mod.m_enemyAuthorities[net].authorityEpoch = 12;
    mod.m_enemyAuthorities[net].remoteLocomotionAuthority = false;
    mod.m_enemyAuthorities[net].entityId = 200;
    mod.m_enemyNetIdsByEntity[200] = net;
    IEntity hazardNpc{};
    hazardNpc.id = 200;
    hazardNpc.npc.dead = true;
    hazardNpc.npc.m_lastDamagingPackageId = 0;
    hazardNpc.npc.m_lastDamagingHitInfo.shooterId = 0;
    entitySystem.entities.clear();
    entitySystem.entities[200] = &hazardNpc;
    mod.NoteNativeEnemyKill(200, false);
    assert(mod.nativeKillPresentationsSent == 1 && "environmental/hazard death must publish native kill");
    assert(mod.hostEndpointResolutions == 1 && "Client QueueLocalEnemyNativeKillPresentation resolves session host endpoint");
    assert(mod.lastSentDeathPresentationAddress == mod.resolvedHostAddress &&
        mod.lastSentDeathPresentationPort == mod.resolvedHostPort);
    assert((mod.lastSentDeathPresentation.flags & CoopProtocol::kEnemyDeathPresentationFlagNativeKill) != 0);
    assert(mod.m_enemyAuthorities[net].localDeathPresentationEpochSent == 12);
    assert(mod.clientStateSends == 1 && "non-area-authority client sends reliable dead state");

    // Package with shooterId == 0 also falls back to native kill.
    mod.m_enemyAuthorities[net].localDeathPresentationEpochSent = 0;
    hazardNpc.npc.m_lastDamagingPackageId = 777;
    hazardNpc.npc.m_lastDamagingHitInfo.shooterId = 0;
    mod.NoteNativeEnemyKill(200, false);
    assert(mod.nativeKillPresentationsSent == 2);

    // Matching exact hit with shooterId != 0 uses QueueLocalEnemyDeathPresentation.
    mod.m_enemyAuthorities[net].localDeathPresentationEpochSent = 0;
    hazardNpc.npc.m_lastDamagingPackageId = 777;
    hazardNpc.npc.m_lastDamagingHitInfo.shooterId = 99;
    hazardNpc.npc.m_lastDamagingHitInfo.uniqueId = 1234;
    ModMain::PendingEnemyDamageSignal sig{};
    sig.hasHitInfo = true;
    sig.expiresAt = 50.0;
    sig.packageId = 777;
    sig.hitInfo.shooterId = 99;
    sig.hitInfo.uniqueId = 1234;
    mod.m_pendingEnemyDamageSignals[200] = sig;
    mod.NoteNativeEnemyKill(200, false);
    assert(mod.exactDeathPresentationsQueued == 1 && mod.nativeKillPresentationsSent == 2);
}
"""
    with tempfile.TemporaryDirectory(prefix="prey-enemy-death-handover-") as directory:
        test = Path(directory) / "EnemyDeathHandoverTests.cpp"
        test.write_text(fixture)
        binary = test.with_suffix("")
        subprocess.run([
            *shlex.split(os.environ.get("CXX", "c++")), "-std=c++17", "-Wall", "-Wextra", "-Werror",
            "-I", str(source_dir), str(test), "-o", str(binary),
        ], check=True)
        subprocess.run([str(binary)], check=True)
    print("Enemy death handover: epoch handover, mirror fallback, unbound death and hazard native-kill checks passed")


if __name__ == "__main__":
    main()
