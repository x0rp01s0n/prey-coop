#!/usr/bin/env python3
"""Exercise native death publication, mirror replay and removal without Prey."""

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
    tick = replication.index("void ModMain::TickLocalEnemyAreaAuthoritySync(")
    removal = replication[
        replication.index("        if (state.pendingNativeRemovalId", tick):
        replication.index("        if (entityGone && timedEthericDoppelganger)", tick)
    ]
    replay_start = replication.index("    bool nativeHitAttempted = false;")
    replay = replication[replay_start:replication.index("\n    if (!nativeDeathFinalized)", replay_start)]
    mirror_fallback = replication[
        replication.index("static bool ShouldFinishMirroredEnemyDeath("):
        replication.index("bool ModMain::ApplyEnemyDeathCommitToLocal(")
    ]
    fixture = r"""
#include "CoopProtocol.h"
#include <cassert>
#include <string>
#include <unordered_map>
#include <vector>

using EntityId = unsigned;
enum class CoopNetworkMode { Host, Client };
constexpr uint32_t INVALID_ENTITYID = 0;
constexpr uint32_t alive = CoopProtocol::kEnemyRosterFlagAlive;
constexpr uint32_t dynamic = CoopProtocol::kEnemyRosterFlagDynamicSpawn;
constexpr uint32_t removed = CoopProtocol::kEnemyRosterFlagRemoved;
constexpr uint32_t scripted = CoopProtocol::kEnemyRosterFlagScriptedKill;
unsigned s_npcWrenchFinisherDepth = 0;
struct HitInfo { unsigned shooterId = 4, uniqueId = 13; };
struct ArkNpc
{
    uint64_t m_lastDamagingPackageId = 9;
    HitInfo m_lastDamagingHitInfo;
    bool dead = true;
    bool m_bHasTimeToDeath = false;
    bool IsDead() const { return dead; }
};
struct IEntity { ArkNpc npc; bool combatCandidate = true; };
namespace EntityUtils { ArkNpc* GetArkNpc(IEntity* entity) { return &entity->npc; } }
bool NativeEnemyDeathTeardownComplete(const ArkNpc& npc) { return npc.dead; }
template<class Fn>
void TryGuardedCall(const char*, Fn call, bool& result, void*) { result = call(); }
struct EntitySystem
{
    IEntity entity;
    IEntity* GetEntity(EntityId id) { return id == 10 ? &entity : nullptr; }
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
        uint64_t stableEnemyId = 120, archetypeId = 30;
        float mimicReplacementOrphanUntilSeconds = -1000.0f;
        bool nativeScriptedKillPending = false, remoteLocomotionAuthority = false;
    };
    struct PendingEnemyDamageSignal
    {
        bool hasHitInfo = true;
        HitInfo hitInfo;
        uint64_t packageId = 9;
        float expiresAt = 3.0f, targetHealthBeforeHit = 200.0f, scale = 1.0f;
    };

    EnemyAuthorityState bound;
    std::unordered_map<EntityId, uint64_t> m_enemyNetIdsByEntity{{10, 114}};
    std::unordered_map<EntityId, PendingEnemyDamageSignal> m_pendingEnemyDamageSignals{{10, {}}};
    CoopNetworkMode m_networkMode = CoopNetworkMode::Host;
    bool m_applyingRemoteEnemyDeathCommit = false, m_damageSyncEnabled = true, gameplayReady = true;
    bool m_hasRemoteEndpoint = true;
    bool exactSendWorks = true, removeSendWorks = true;
    unsigned exactSignals = 0, uncreditedKills = 0, ownerCommits = 0, removalAnnouncements = 0;
    unsigned nativeHits = 0, nativeKills = 0;
    std::string m_lastEnemyLocomotionEvent;
    std::vector<uint64_t> retired;

    bool IsEnemyReplicationGameplayReady() const { return gameplayReady; }
    bool IsClientAreaAuthorityActive() const { return false; }
    EnemyAuthorityState* FindEnemyAuthorityByNetId(uint64_t id) { return id == 114 ? &bound : nullptr; }
    uint64_t GetLocalAccountToken() const { return 7; }
    float GetNowSeconds() const { return 1.0f; }
    float EnemyAnimationNowSeconds() const { return GetNowSeconds(); }
    bool IsEnemyRuntimeControlCandidate(IEntity& entity) { return entity.combatCandidate; }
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
        assert(state.rosterFlags == (dynamic | removed) && state.rosterAnnouncedVersion == 0);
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
        entities.entity.npc.dead = true;
        return true;
    }
    bool ReadEntityHealth(EntityId, float& hp, float& maxHealth)
    {
        hp = entities.entity.npc.dead ? 0.0f : 20.0f;
        maxHealth = 125.0f;
        return true;
    }
    bool applyOutcome(bool scriptedKill, bool nativeKill, const CoopProtocol::EnemyDeathPresentationPacket* deathPresentation)
    {
        constexpr EntityId entityId = 10;
        constexpr uint64_t enemyNetId = 114;
        IEntity* entity = &entities.entity;
        ArkNpc* npc = &entity->npc;
        auto* state = &bound;
        const bool alreadyDead = npc->IsDead();
        bool nativeDeathFinalized = alreadyDead;
""" + replay + r"""
        return nativeDeathFinalized;
    }
    void NoteNativeEnemyKill(EntityId, bool);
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
""" + publish + r"""
int main()
{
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

    mod.bound.pendingNativeRemovalId = 10;
    mod.bound.rosterFlags = dynamic | scripted;
    assert(!mod.tickRemoval(true, true) && "the timed NPC lifecycle remains separate");
    mod.bound.mimicReplacementOrphanUntilSeconds = 2.0f;
    assert(mod.tickRemoval(true, false) && mod.removalAnnouncements == 0);
    mod.bound.mimicReplacementOrphanUntilSeconds = 0.0f;
    assert(mod.tickRemoval(false, false) && mod.removalAnnouncements == 0);
    mod.removeSendWorks = false;
    assert(mod.tickRemoval(true, false) && mod.removalAnnouncements == 1 && mod.retired.empty());
    mod.removeSendWorks = true;
    assert(mod.tickRemoval(true, false) && mod.removalAnnouncements == 2 && mod.retired.size() == 1);
    assert(mod.bound.rosterVersion == 3 && mod.retired.front() == 114);

    mod = ModMain{};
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
    mod = ModMain{};
    entities.entity.npc.dead = false;
    presentation.damageSourceAccountToken = 7;
    assert(!mod.applyOutcome(false, false, &presentation));
    assert(!mod.applyOutcome(false, false, &presentation));
    assert(mod.nativeHits == 1 && mod.nativeKills == 0 && "do not replace the attacker's credited native result");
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
    print("Native NPC death: exact and uncredited publication/replay, no echo, and removal retry passed")


if __name__ == "__main__":
    main()
