#!/usr/bin/env python3
"""Exercise native death publication, mirror replay, bounded retry, and removal without Prey."""

import os
from pathlib import Path
import shlex
import subprocess
import tempfile


def main():
    source_dir = Path(__file__).resolve().parents[1] / "Src"
    main_source = (source_dir / "ModMain.cpp").read_text()
    replication = (source_dir / "CoopEnemyReplication.cpp").read_text()

    publish = main_source[
        main_source.index("void ModMain::NoteNativeEnemyKill("):
        main_source.index("bool ModMain::ReplayNativeScriptedEnemyKill(")
    ]

    on_remove_start = main_source.index("                // Native removal of a published body is not a level teardown or a reveal.")
    on_remove_end = main_source.index("                authorityState.mimicReplacementOrphanUntilSeconds =", on_remove_start)
    on_remove_guard = main_source[on_remove_start:on_remove_end]

    tick = replication.index("void ModMain::TickLocalEnemyAreaAuthoritySync(")
    removal = replication[
        replication.index("        if (state.pendingNativeRemovalId", tick):
        replication.index("        if (entityGone && timedEthericDoppelganger)", tick)
    ]

    discard_start = replication.index("EntityId ModMain::FindUnboundNativeEnemyForRemoval(")
    discard_end = replication.index("\nvoid ModMain::ApplyEnemyStateToPuppet(", discard_start)
    discard_impl = replication[discard_start:discard_end]

    replay_start = replication.index("    constexpr uint32_t kMaxScriptedKillReplayAttempts =")
    replay_end = replication.index("\n        const bool waitingForNativeFinalization =", replay_start)
    replay_and_stage = replication[replay_start:replay_end]

    tick_pending_start = replication.index("void ModMain::TickPendingEnemyDeathCommits(")
    tick_pending_end = replication.index("\nbool ModMain::ApplyRemoteEnemyMannequinAnimation(", tick_pending_start)
    tick_pending_impl = replication[tick_pending_start:tick_pending_end]

    mirror_fallback = replication[
        replication.index("static bool ShouldFinishMirroredEnemyDeath("):
        replication.index("bool ModMain::ApplyEnemyDeathCommitToLocal(")
    ]

    fixture = r"""
#include "CoopProtocol.h"
#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <string>
#include <string_view>
#include <unordered_map>
#include <vector>

using EntityId = unsigned;
using EntityGUID = uint64_t;
enum class CoopNetworkMode { Off, Host, Client };
constexpr EntityId INVALID_ENTITYID = 0;
constexpr uint32_t alive = CoopProtocol::kEnemyRosterFlagAlive;
constexpr uint32_t dynamic = CoopProtocol::kEnemyRosterFlagDynamicSpawn;
constexpr uint32_t authored = CoopProtocol::kEnemyRosterFlagLevelAuthored;
constexpr uint32_t storyCritical = CoopProtocol::kEnemyRosterFlagStoryCritical;
constexpr uint32_t removed = CoopProtocol::kEnemyRosterFlagRemoved;
constexpr uint32_t scripted = CoopProtocol::kEnemyRosterFlagScriptedKill;
constexpr uint32_t etheric = CoopProtocol::kEnemyRosterFlagEthericDoppelganger;
constexpr uint32_t kCoopRuntimeEntityFlags = 0x7u;
unsigned s_npcWrenchFinisherDepth = 0;

enum ZeroTag { ZERO };
struct Vec3
{
    float x = 0.0f, y = 0.0f, z = 0.0f;
    Vec3() = default;
    explicit Vec3(ZeroTag) {}
};
struct Quat
{
    float w = 1.0f, x = 0.0f, y = 0.0f, z = 0.0f;
    static Quat CreateIdentity() { return Quat{}; }
};
struct HitInfo { unsigned shooterId = 4, uniqueId = 13; };
struct IEntityArchetype
{
    uint64_t id = 30;
    const char* name = "ArkNpcs.Mimic";
    uint64_t GetId() const { return id; }
    const char* GetName() const { return name; }
};
struct ArkNpc
{
    uint64_t m_lastDamagingPackageId = 9;
    HitInfo m_lastDamagingHitInfo;
    bool dead = true;
    bool m_bHasTimeToDeath = false;
    bool IsDead() const { return dead; }
    void SetEthericDoppelgangerId(EntityId) {}
};
struct IEntity
{
    EntityId id = 10;
    uint64_t guid = 0;
    uint64_t stableId = 120;
    uint32_t flags = 0;
    const char* name = "NativeActor";
    const IEntityArchetype* archetype = nullptr;
    bool garbage = false;
    bool hasNpc = true;
    bool combatCandidate = true;
    ArkNpc npc;

    EntityId GetId() const { return id; }
    uint64_t GetGuid() const { return guid; }
    uint32_t GetFlags() const { return flags; }
    const char* GetName() const { return name; }
    const IEntityArchetype* GetArchetype() const { return archetype; }
    bool IsGarbage() const { return garbage; }
    Vec3 GetWorldPos() const { return Vec3(ZERO); }
    Quat GetWorldRotation() const { return Quat::CreateIdentity(); }
};
namespace EntityUtils
{
    ArkNpc* GetArkNpc(IEntity* entity) { return (entity && entity->hasNpc) ? &entity->npc : nullptr; }
}
bool NativeEnemyDeathTeardownComplete(const ArkNpc& npc) { return npc.dead; }
bool IsCoopRuntimeEntityName(const char* name)
{
    return name && std::string_view(name).find("CoopEnemyReplica_") == 0;
}
template<class Fn, class Out>
bool TryGuardedCall(const char*, Fn call, Out& result, void*)
{
    result = call();
    return true;
}
template<class Fn>
bool TryGuardedVoidCall(const char*, Fn call, void*)
{
    call();
    return true;
}

struct IEntityIt
{
    std::vector<IEntity*> items;
    size_t idx = 0;
    void MoveFirst() { idx = 0; }
    bool IsEnd() const { return idx >= items.size(); }
    IEntity* Next() { return items[idx++]; }
    void Release() {}
};

struct EntitySystem
{
    IEntityArchetype defaultArch{30, "ArkNpcs.Mimic"};
    IEntity entity;
    std::unordered_map<EntityId, IEntity*> extraEntities;
    IEntityIt iterator;

    EntitySystem()
    {
        entity.archetype = &defaultArch;
    }

    IEntity* GetEntity(EntityId id)
    {
        if (auto it = extraEntities.find(id); it != extraEntities.end())
            return it->second;
        return id == 10 ? &entity : nullptr;
    }

    EntityId FindEntityByGuid(EntityGUID guid)
    {
        for (const auto& kv : extraEntities)
        {
            if (kv.second && kv.second->guid == guid && guid != 0)
                return kv.first;
        }
        if (entity.guid == guid && guid != 0)
            return entity.id;
        return INVALID_ENTITYID;
    }

    IEntityIt* GetEntityIterator()
    {
        iterator.items.clear();
        for (const auto& kv : extraEntities)
            if (kv.second)
                iterator.items.push_back(kv.second);
        iterator.idx = 0;
        return &iterator;
    }
};
EntitySystem entities;
struct Env { EntitySystem* pEntitySystem = &entities; };
Env env;
Env* gEnv = &env;

""" + mirror_fallback + r"""
struct ModMain
{
    struct EnemyAuthorityState
    {
        EntityId entityId = 10, pendingNativeRemovalId = INVALID_ENTITYID;
        uint32_t rosterFlags = alive | dynamic, rosterVersion = 2, rosterAnnouncedVersion = 2;
        uint32_t authorityEpoch = 5, localDeathPresentationEpochSent = 0;
        uint32_t remoteDeathPresentationSignalAppliedSequence = 0;
        uint64_t authorityOwnerAccountToken = 7;
        uint64_t stableEnemyId = 120, sourceStableEnemyId = 0, archetypeId = 30;
        uint64_t activeEthericDoppelgangerStableEnemyId = 0;
        float mimicReplacementOrphanUntilSeconds = -1000.0f;
        bool nativeScriptedKillPending = false, remoteLocomotionAuthority = false;
    };
    struct EnemyPuppetState
    {
        EntityId entityId = INVALID_ENTITYID;
    };
    struct EnemyRosterRecord
    {
        uint64_t areaId = 40;
        uint64_t archetypeId = 30;
        uint64_t entityGuid = 0;
        uint64_t stableEnemyId = 120;
        uint32_t flags = alive | dynamic;
    };
    struct PendingEnemyDeathCommit
    {
        uint64_t archetypeId = 0;
        Vec3 position = Vec3(ZERO);
        Quat rotation = Quat::CreateIdentity();
        CoopProtocol::TestMimicStatePacket statePacket = {};
        bool hasStatePacket = false;
        uint32_t scriptedKillReplayAttempts = 0;
        float scriptedKillRetryCooldownSeconds = 0.0f;
        bool scriptedKillReplayExhausted = false;
    };
    struct PendingEnemyDamageSignal
    {
        bool hasHitInfo = true;
        HitInfo hitInfo;
        uint64_t packageId = 9;
        float expiresAt = 3.0f, targetHealthBeforeHit = 200.0f, scale = 1.0f;
    };

    EnemyAuthorityState bound;
    std::unordered_map<uint64_t, EnemyAuthorityState> m_enemyAuthorities;
    std::unordered_map<uint64_t, EnemyPuppetState> m_enemyPuppets;
    std::unordered_map<uint64_t, EnemyRosterRecord> m_enemyRosterByNetId;
    std::unordered_map<uint64_t, CoopProtocol::EnemyDeathPresentationPacket> m_enemyDeathPresentations;
    std::unordered_map<uint64_t, PendingEnemyDeathCommit> m_pendingEnemyDeathCommits;
    std::unordered_map<EntityId, uint64_t> m_enemyNetIdsByEntity{{10, 114}};
    std::unordered_map<EntityId, uint64_t> m_enemyStableSpawnIdsByEntity;
    std::unordered_map<EntityId, uint64_t> m_enemyEthericDoppelgangerSourcesByEntity;
    std::unordered_map<EntityId, uint32_t> m_enemyEthericDoppelgangerGenerationsByEntity;
    std::unordered_map<EntityId, uint32_t> m_enemyEthericDoppelgangerRequestsSentByEntity;
    std::unordered_map<EntityId, int> m_remoteEnemyPhysicsSnapshots;
    std::unordered_map<EntityId, PendingEnemyDamageSignal> m_pendingEnemyDamageSignals{{10, {}}};
    CoopNetworkMode m_networkMode = CoopNetworkMode::Host;
    uint64_t m_localLevelId = 40;
    bool m_applyingRemoteEnemyDeathCommit = false, m_damageSyncEnabled = true, gameplayReady = true;
    bool m_hasRemoteEndpoint = true;
    bool m_saveLoadGuardActive = false, m_waitingForPostLoadContinue = false;
    bool m_pendingPostLoadResync = false, m_arkLevelTransitionLoadActive = false;
    bool m_runtimeTransitionCleanupPrepared = false, m_areaOverlayApplyActive = false;
    bool m_applyingRemoteCorpsePhantomResult = false;
    bool exactSendWorks = true, removeSendWorks = true;
    bool replayKillsNpc = true;
    unsigned exactSignals = 0, uncreditedKills = 0, ownerCommits = 0, removalAnnouncements = 0;
    unsigned nativeHits = 0, nativeKills = 0;
    unsigned m_remoteEnemyPhysicsDrops = 0;
    unsigned prepareForRemovalCalls = 0;
    std::vector<EntityId> removedEntities;
    std::string m_lastEnemyLocomotionEvent;
    std::vector<uint64_t> retired;
    std::vector<std::string> deathTraces;

    bool IsGameReady() const { return gameplayReady; }
    bool IsEnemyReplicationGameplayReady() const { return gameplayReady; }
    bool IsClientAreaAuthorityActive() const { return false; }
    bool IsRemoteProxyEntity(EntityId id) const { return id == 999; }
    uint64_t ResolveEnemyStableId(IEntity& entity, uint64_t, uint64_t) const { return entity.stableId; }
    EnemyAuthorityState* FindEnemyAuthorityByNetId(uint64_t id)
    {
        if (auto it = m_enemyAuthorities.find(id); it != m_enemyAuthorities.end())
            return &it->second;
        return id == 114 ? &bound : nullptr;
    }
    uint64_t GetLocalAccountToken() const { return 7; }
    float GetNowSeconds() const { return 1.0f; }
    float EnemyAnimationNowSeconds() const { return GetNowSeconds(); }
    bool IsEnemyRuntimeControlCandidate(IEntity& entity) { return entity.combatCandidate; }
    void AppendEnemySyncTrace(const char*, const std::string& msg) { deathTraces.push_back(msg); }
    void ClearRemoteEnemyMovementDesire(uint64_t, const char*) {}
    void SetRemoteEnemyMirrorPhysics(IEntity&, bool, const char*) {}
    bool PrepareCoopEntityForRemoval(EntityId, bool, bool, const char*)
    {
        ++prepareForRemovalCalls;
        return true;
    }
    bool RemoveCoopEntityGuarded(EntityId id, bool, const char*)
    {
        removedEntities.push_back(id);
        return true;
    }
    bool QueueLocalEnemyDeathPresentation(EnemyAuthorityState&, IEntity&, const HitInfo& hit,
                                         const char*, uint64_t, float, float)
    {
        assert(hit.shooterId == 4 && hit.uniqueId == 13);
        ++exactSignals;
        return exactSendWorks;
    }
    bool QueueLocalEnemyNativeKillPresentation(EnemyAuthorityState&, IEntity&, const char*)
    {
        ++uncreditedKills;
        return true;
    }
    void SendClientEnemyAuthorityStateNow(EnemyAuthorityState&, uint32_t flags, const char*)
    {
        assert((flags & CoopProtocol::kEnemyStateSourceFlagAuthoritySnapshot) != 0);
        ++ownerCommits;
    }
    bool EnsureEnemyRosterAnnounced(EnemyAuthorityState& state, const char*)
    {
        assert((state.rosterFlags & removed) != 0 && (state.rosterFlags & (alive | scripted)) == 0);
        assert(state.rosterAnnouncedVersion == 0);
        ++removalAnnouncements;
        return removeSendWorks;
    }
    void SetEntityHealthFromAuthority(EntityId, float health, bool, bool) { assert(health > 0.0f); }
    bool TryApplyVanillaEnemyDeathHit(ArkNpc&, IEntity&, const CoopProtocol::EnemyDeathPresentationPacket&)
    {
        ++nativeHits;
        return true;
    }
    bool ReplayNativeScriptedEnemyKill(EntityId)
    {
        ++nativeKills;
        if (replayKillsNpc)
            entities.entity.npc.dead = true;
        return true;
    }
    bool ReadEntityHealth(EntityId, float& hp, float& maxHealth)
    {
        hp = entities.entity.npc.dead ? 0.0f : 20.0f;
        maxHealth = 125.0f;
        return true;
    }
    bool ApplyEnemyDeathCommitToLocal(
        uint64_t enemyNetId, uint64_t archetypeId, const Vec3*, const Quat*,
        const CoopProtocol::TestMimicStatePacket*, const char*)
    {
        const auto rosterIt = m_enemyRosterByNetId.find(enemyNetId);
        const bool scriptedKill = rosterIt != m_enemyRosterByNetId.end() &&
            (rosterIt->second.flags & CoopProtocol::kEnemyRosterFlagScriptedKill) != 0;
        const auto presIt = m_enemyDeathPresentations.find(enemyNetId);
        const CoopProtocol::EnemyDeathPresentationPacket* deathPresentation =
            (!scriptedKill && presIt != m_enemyDeathPresentations.end()) ? &presIt->second : nullptr;
        const bool nativeKill = deathPresentation &&
            (deathPresentation->flags & CoopProtocol::kEnemyDeathPresentationFlagNativeKill) != 0;
        return applyOutcome(scriptedKill, nativeKill, deathPresentation, enemyNetId, archetypeId);
    }
    bool applyOutcome(
        bool scriptedKill, bool nativeKill,
        const CoopProtocol::EnemyDeathPresentationPacket* deathPresentation,
        uint64_t enemyNetId = 114, uint64_t archetypeId = 30)
    {
        constexpr EntityId entityId = 10;
        IEntity* entity = &entities.entity;
        ArkNpc* npc = &entity->npc;
        auto* state = FindEnemyAuthorityByNetId(enemyNetId);
        const bool alreadyDead = npc->IsDead();
        bool nativeDeathFinalized = alreadyDead && NativeEnemyDeathTeardownComplete(*npc);
""" + replay_and_stage + r"""
        return false;
    }
        m_pendingEnemyDeathCommits.erase(enemyNetId);
        return true;
    }
    void NoteNativeEnemyKill(EntityId, bool);
    EntityId FindUnboundNativeEnemyForRemoval(uint64_t enemyNetId) const;
    void DiscardRemoteEnemyBinding(uint64_t enemyNetId, const char* reason, bool nativeRemoval = false);
    void TickPendingEnemyDeathCommits(float frameTime);
    void simulateOnRemove(uint64_t enemyNetId, EntityId removedEntityId, EnemyAuthorityState& authorityState)
    {
""" + on_remove_guard + r"""
    }
    bool tickRemoval(bool entityGone, bool timedEthericDoppelganger)
    {
        auto& state = bound;
        for (auto entry : std::unordered_map<uint64_t, bool>{{114, true}})
        {
            auto& staleNetIds = retired;
""" + removal + r"""
            return false;
        }
        return true;
    }
};
""" + publish + discard_impl + tick_pending_impl + r"""
int main()
{
    // 1. NoteNativeEnemyKill: scripted, exact combat, uncredited fallback, hazard/shooterId==0, guards.
    ModMain mod;
    mod.NoteNativeEnemyKill(10, true);
    assert(mod.bound.nativeScriptedKillPending && mod.exactSignals == 0 && mod.uncreditedKills == 0);

    mod = ModMain{};
    mod.NoteNativeEnemyKill(10, false);
    assert(mod.exactSignals == 1 && mod.uncreditedKills == 0 && mod.ownerCommits == 0);
    mod = ModMain{};
    mod.m_networkMode = CoopNetworkMode::Client;
    mod.m_pendingEnemyDamageSignals[10].hitInfo.uniqueId = 12;
    mod.NoteNativeEnemyKill(10, false);
    assert(mod.exactSignals == 0 && mod.uncreditedKills == 1 && mod.ownerCommits == 1);
    mod = ModMain{};
    entities.entity.npc.m_lastDamagingPackageId = 0;
    entities.entity.npc.m_lastDamagingHitInfo.shooterId = 0;
    mod.NoteNativeEnemyKill(10, false);
    assert(mod.exactSignals == 0 && mod.uncreditedKills == 1 && "environmental/hazard death publishes native kill");
    entities.entity.npc.m_lastDamagingPackageId = 9;
    entities.entity.npc.m_lastDamagingHitInfo.shooterId = 4;
    mod = ModMain{};
    mod.exactSendWorks = false;
    mod.NoteNativeEnemyKill(10, false);
    assert(mod.exactSignals == 1 && mod.uncreditedKills == 1);
    mod = ModMain{};
    mod.bound.remoteLocomotionAuthority = true;
    mod.NoteNativeEnemyKill(10, false);
    assert(mod.exactSignals == 0 && mod.uncreditedKills == 0);
    mod.bound.remoteLocomotionAuthority = false;
    mod.m_applyingRemoteEnemyDeathCommit = true;
    mod.NoteNativeEnemyKill(10, true);
    mod.NoteNativeEnemyKill(10, false);
    assert(!mod.bound.nativeScriptedKillPending && mod.exactSignals == 0 && mod.uncreditedKills == 0);

    mod = ModMain{};
    ++s_npcWrenchFinisherDepth;
    mod.NoteNativeEnemyKill(10, false);
    --s_npcWrenchFinisherDepth;
    assert(mod.exactSignals == 0 && mod.uncreditedKills == 0);
    entities.entity.npc.dead = false;
    mod.NoteNativeEnemyKill(10, false);
    assert(mod.exactSignals == 0 && mod.uncreditedKills == 0);

    // 2. Native removal propagation for BOTH dynamic and level-authored (non-dynamic) NPCs.
    mod = ModMain{};
    mod.m_enemyRosterByNetId[114] = {40, 30, 5001, 120, alive | authored};
    mod.bound.rosterFlags = alive | authored;
    mod.simulateOnRemove(114, 10, mod.bound);
    assert(mod.bound.pendingNativeRemovalId == 10 && "level-authored native NPC removal propagates");
    mod.removeSendWorks = true;
    assert(mod.tickRemoval(true, false) && mod.removalAnnouncements == 1 && mod.retired.size() == 1);
    assert(mod.bound.rosterFlags == (authored | removed));

    // Etheric Doppelganger and load guards do NOT trigger generic pendingNativeRemovalId.
    mod = ModMain{};
    mod.m_enemyRosterByNetId[114] = {40, 30, 0, 120, alive | dynamic | etheric};
    mod.simulateOnRemove(114, 10, mod.bound);
    assert(mod.bound.pendingNativeRemovalId == INVALID_ENTITYID);
    mod.m_enemyRosterByNetId[114] = {40, 30, 5001, 120, alive | authored};
    mod.m_saveLoadGuardActive = true;
    mod.simulateOnRemove(114, 10, mod.bound);
    assert(mod.bound.pendingNativeRemovalId == INVALID_ENTITYID);

    mod = ModMain{};
    mod.bound.pendingNativeRemovalId = 10;
    mod.bound.rosterFlags = dynamic | scripted;
    assert(!mod.tickRemoval(true, true) && "the timed NPC lifecycle remains separate");
    mod.bound.mimicReplacementOrphanUntilSeconds = 2.0f;
    assert(mod.tickRemoval(true, false) && mod.removalAnnouncements == 0 && "Mimic morph swap defers removal");
    mod.bound.mimicReplacementOrphanUntilSeconds = 0.0f;
    assert(mod.tickRemoval(false, false) && mod.removalAnnouncements == 0);
    mod.removeSendWorks = false;
    assert(mod.tickRemoval(true, false) && mod.removalAnnouncements == 1 && mod.retired.empty());
    mod.removeSendWorks = true;
    assert(mod.tickRemoval(true, false) && mod.removalAnnouncements == 2 && mod.retired.size() == 1);
    assert(mod.bound.rosterVersion == 3 && mod.retired.front() == 114);

    // 3. Mirror replay: scriptedKill, nativeKill, local-attacker parity fallback, and scheduled death wait.
    mod = ModMain{};
    entities.entity.npc.dead = false;
    assert(mod.applyOutcome(true, false, nullptr));
    assert(mod.nativeHits == 0 && mod.nativeKills == 1 && entities.entity.npc.dead);

    mod = ModMain{};
    entities.entity.npc.dead = false;
    CoopProtocol::EnemyDeathPresentationPacket presentation{};
    presentation.sequence = 9;
    presentation.stableEnemyId = mod.bound.stableEnemyId;
    assert(mod.applyOutcome(false, true, &presentation));
    assert(mod.applyOutcome(false, true, &presentation));
    assert(mod.nativeHits == 0 && mod.nativeKills == 1 && entities.entity.npc.dead);

    mod = ModMain{};
    entities.entity.npc.dead = false;
    presentation.damageSourceAccountToken = 8;
    presentation.targetHealthBeforeHit = 200.0f;
    assert(mod.applyOutcome(false, false, &presentation));
    assert(mod.nativeHits == 1 && mod.nativeKills == 1);

    // Local attacker nonlethal mirror hit parity drift MUST still finish death (ag/pr80 fix).
    mod = ModMain{};
    entities.entity.npc.dead = false;
    presentation.damageSourceAccountToken = 7;
    assert(mod.applyOutcome(false, false, &presentation));
    assert(mod.nativeHits == 1 && mod.nativeKills == 1);

    // Scheduled delayed death (m_bHasTimeToDeath) must NOT prematurely call ReplayNativeScriptedEnemyKill.
    mod = ModMain{};
    entities.entity.npc.dead = false;
    entities.entity.npc.m_bHasTimeToDeath = true;
    assert(!mod.applyOutcome(false, false, &presentation));
    assert(mod.nativeHits == 1 && mod.nativeKills == 0);
    entities.entity.npc.m_bHasTimeToDeath = false;

    // 4. Bounded scripted-kill retry loop in TickPendingEnemyDeathCommits:
    // If ReplayNativeScriptedEnemyKill leaves NPC alive (!IsDead && !m_bHasTimeToDeath),
    // retries are rate-limited (0.25s backoff) and capped at 3 attempts (never infinite every-frame spin).
    mod = ModMain{};
    mod.replayKillsNpc = false;
    entities.entity.npc.dead = false;
    entities.entity.npc.m_bHasTimeToDeath = false;
    mod.m_enemyRosterByNetId[114] = {40, 30, 0, 120, dynamic | scripted};
    assert(!mod.ApplyEnemyDeathCommitToLocal(114, 30, nullptr, nullptr, nullptr, "scripted kill"));
    assert(mod.nativeKills == 1);
    assert(mod.m_pendingEnemyDeathCommits.count(114) == 1);
    assert(mod.m_pendingEnemyDeathCommits[114].scriptedKillReplayAttempts == 1);
    // Tick 10 frames of 16ms (0.16s < 0.25s): ZERO extra kill calls!
    for (int i = 0; i < 10; ++i)
        mod.TickPendingEnemyDeathCommits(0.016f);
    assert(mod.nativeKills == 1 && "cooldown prevents every-frame spin");
    // Tick 100 more frames of 16ms (1.60s total): caps at exactly 3 attempts total and exhausts!
    for (int i = 0; i < 100; ++i)
        mod.TickPendingEnemyDeathCommits(0.016f);
    assert(mod.nativeKills == 3 && "scripted kill replay must cap at 3 attempts, not loop forever");
    assert(mod.m_pendingEnemyDeathCommits[114].scriptedKillReplayExhausted);
    // If the NPC later actually finishes dying, TickPendingEnemyDeathCommits still finalizes & clears pending.
    entities.entity.npc.dead = true;
    mod.TickPendingEnemyDeathCommits(0.016f);
    assert(mod.nativeKills == 3 && mod.m_pendingEnemyDeathCommits.empty());

    // 5. Unbound scripted/story/level-authored actors receiving kEnemyRosterFlagRemoved:
    IEntityArchetype scriptedArch{30, "ArkNpcs.Technopath"};
    IEntityArchetype namedArch{31, "ArkRobots.Operator\\Named.KASPAR"};

    // 5a. Bound native actor WITHOUT kCoopRuntimeEntityFlags is removed only when nativeRemoval=true.
    mod = ModMain{};
    entities.extraEntities.clear();
    IEntity boundNative;
    boundNative.id = 50;
    boundNative.archetype = &scriptedArch;
    boundNative.flags = 0; // NOT marked with kCoopRuntimeEntityFlags!
    boundNative.name = "SpawnedArkNpcs.Technopath45";
    entities.extraEntities[50] = &boundNative;
    mod.m_enemyAuthorities[200].entityId = 50;
    mod.DiscardRemoteEnemyBinding(200, "non-native discard", false);
    assert(mod.removedEntities.empty() && "non-native discard must not remove native actor");
    mod.m_enemyAuthorities[200].entityId = 50;
    mod.DiscardRemoteEnemyBinding(200, "native removal", true);
    assert(mod.removedEntities.size() == 1 && mod.removedEntities[0] == 50);
    assert(mod.prepareForRemovalCalls == 0 && "native removal preserves native listeners");

    // 5b. Unbound guidless scripted actor resolved by exact stableEnemyId & removed without replica!
    mod = ModMain{};
    entities.extraEntities.clear();
    IEntity unboundScripted;
    unboundScripted.id = 51;
    unboundScripted.guid = 0;
    unboundScripted.stableId = 7777;
    unboundScripted.archetype = &scriptedArch;
    unboundScripted.name = "SpawnedArkNpcs.Technopath45";
    entities.extraEntities[51] = &unboundScripted;
    mod.m_enemyRosterByNetId[201] = {40, 30, 0, 7777, dynamic | removed};
    mod.DiscardRemoteEnemyBinding(201, "enemy roster removed", true);
    assert(mod.removedEntities.size() == 1 && mod.removedEntities[0] == 51);
    assert(mod.prepareForRemovalCalls == 0);

    // 5c. Wrong area must NOT remove unbound actor.
    mod = ModMain{};
    mod.m_enemyRosterByNetId[201] = {99, 30, 0, 7777, dynamic | removed};
    mod.DiscardRemoteEnemyBinding(201, "enemy roster removed", true);
    assert(mod.removedEntities.empty());

    // 5d. Ambiguous guidless actors must NOT be guessed/removed.
    mod = ModMain{};
    IEntity duplicateScripted = unboundScripted;
    duplicateScripted.id = 52;
    entities.extraEntities[52] = &duplicateScripted;
    mod.m_enemyRosterByNetId[201] = {40, 30, 0, 7777, dynamic | removed};
    mod.DiscardRemoteEnemyBinding(201, "enemy roster removed", true);
    assert(mod.removedEntities.empty());

    // 5e. Unbound GUID'd level-authored actor resolved by FindEntityByGuid & removed!
    mod = ModMain{};
    entities.extraEntities.clear();
    IEntity unboundGuidActor;
    unboundGuidActor.id = 60;
    unboundGuidActor.guid = 0xABCD1234ull;
    unboundGuidActor.stableId = 0xABCD1234ull;
    unboundGuidActor.archetype = &scriptedArch;
    unboundGuidActor.name = "LevelPhantom_01";
    entities.extraEntities[60] = &unboundGuidActor;
    mod.m_enemyRosterByNetId[202] = {40, 30, 0xABCD1234ull, 0xABCD1234ull, authored | removed};
    mod.DiscardRemoteEnemyBinding(202, "enemy roster removed", true);
    assert(mod.removedEntities.size() == 1 && mod.removedEntities[0] == 60);
    assert(mod.prepareForRemovalCalls == 0);

    // 5f. Unbound guidless unique named story actor (\\Named.KASPAR) resolved & removed!
    mod = ModMain{};
    entities.extraEntities.clear();
    IEntity unboundNamedStory;
    unboundNamedStory.id = 70;
    unboundNamedStory.guid = 0;
    unboundNamedStory.stableId = 9999; // regenerated local name hash differs from host stable id
    unboundNamedStory.archetype = &namedArch;
    unboundNamedStory.name = "Operator147";
    entities.extraEntities[70] = &unboundNamedStory;
    mod.m_enemyRosterByNetId[203] = {40, 31, 0, 8888, authored | storyCritical | removed};
    mod.DiscardRemoteEnemyBinding(203, "enemy roster removed", true);
    assert(mod.removedEntities.size() == 1 && mod.removedEntities[0] == 70);
    assert(mod.prepareForRemovalCalls == 0);
}
"""
    with tempfile.TemporaryDirectory(prefix="prey-native-npc-death-") as directory:
        test = Path(directory) / "NativeNpcDeathTests.cpp"
        test.write_text(fixture)
        binary = test.with_suffix("")
        subprocess.run([
            *shlex.split(os.environ.get("CXX", "c++")), "-std=c++17", "-Wall", "-Wextra", "-Werror",
            "-I", str(source_dir), str(test), "-o", str(binary),
        ], check=True)
        subprocess.run([str(binary)], check=True)
    print("Native NPC death: publication, mirror replay, bounded retry, level-authored & unbound removal passed")


if __name__ == "__main__":
    main()
