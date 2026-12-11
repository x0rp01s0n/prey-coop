#!/usr/bin/env python3
"""Exercise the production native roster lookup with fake engine entities."""

import os
from pathlib import Path
import shlex
import subprocess
import tempfile


def main():
    root = Path(__file__).resolve().parents[1]
    source = (root / "Src" / "CoopEnemyReplication.cpp").read_text()
    mod_source = (root / "Src" / "ModMain.cpp").read_text()
    roster_flags_fn = mod_source[mod_source.index("uint32_t ModMain::BuildEnemyRosterFlags("):
                                 mod_source.index("\nModMain::EnemyAuthorityState& ModMain::EnsureEnemyAuthorityState(")]
    roster_flags_body = roster_flags_fn[roster_flags_fn.index("{"):]
    live_matching = source[source.index("    auto isLiveEnemyOfArchetype ="):
                           source.index("    auto removeRuntimeDuplicate =")]
    candidate_selection = source[source.index("    EntityId bestEntityId = INVALID_ENTITYID;",
                                               source.index("IEntity* ModMain::TryBindClientLocalEnemyForLocomotion")):
                                 source.index("\n}\n\nvoid ModMain::ApplyEnemyLocomotionStateToLocal(")]
    main_source = (root / "Src" / "ModMain.cpp").read_text()
    registration = main_source.index("void ModMain::ProcessPendingEnemyRegistryCandidates()")
    registration_guard = main_source[main_source.index("    if (", registration):
                                     main_source.index("    const bool clientAreaAuthority", registration)]

    fixture = r"""
#include <algorithm>
#include <cassert>
#include <cctype>
#include <cmath>
#include <cstdint>
#include <map>
#include <string>
#include <string_view>
#include <vector>

#include "CoopProtocol.h"

using EntityId = unsigned;
constexpr EntityId INVALID_ENTITYID = 0;
constexpr float kEnemyLocomotionBindDistanceMeters = 5.0f;
constexpr uint64_t kLiveExamSpawnerGuid = 0x418C1753456051E0ULL;
enum class CoopNetworkMode { Off, Host, Client };

template<class F, class T>
bool TryGuardedCall(const char*, F call, T& result, std::string*)
{
    result = call();
    return true;
}

struct Vec
{
    float x;
    Vec operator-(Vec rhs) const { return {x - rhs.x}; }
    float GetLengthSquared() const { return x * x; }
};

struct IEntityClass
{
    const char* name;
    const char* GetName() const { return name; }
};

struct IEntityArchetype
{
    uint64_t id;
    const char* name;
    uint64_t GetId() const { return id; }
    const char* GetName() const { return name; }
};

struct IEntity
{
    EntityId id;
    const char* name;
    const IEntityArchetype* type;
    Vec pos{0.1f};
    uint64_t guid = 0;
    bool dead = false;
    bool garbage = false;
    bool exact = false;
    bool scriptListener = false;
    uint64_t stableId = 0;
    bool loadedFromLevel = false;
    mutable IEntityClass entityClass{"ArkNpc"};
    EntityId GetId() const { return id; }
    const char* GetName() const { return name; }
    const IEntityArchetype* GetArchetype() const { return type; }
    IEntityClass* GetClass() const { return &entityClass; }
    Vec GetWorldPos() const { return pos; }
    uint64_t GetGuid() const { return guid; }
    bool IsGarbage() const { return garbage; }
    bool IsLoadedFromLevelFile() const { return loadedFromLevel; }
};

namespace EntityUtils
{
    IEntity* GetArkNpc(IEntity* entity) { return entity; }
}

bool IsRemoteProxyEntity(EntityId id) { return id == 10; }
bool IsCoopRuntimeEntityName(const char* name)
{
    return std::string_view(name).find("CoopEnemyReplica_") == 0;
}

struct Entities
{
    std::vector<IEntity*> values;
    size_t index = 0;
    void MoveFirst() { index = 0; }
    bool IsEnd() const { return index == values.size(); }
    IEntity* Next() { return values[index++]; }
    void Release() {}
    IEntity* GetEntity(EntityId id)
    {
        for (auto* candidate : values)
            if (candidate->id == id)
                return candidate;
        return nullptr;
    }
};

struct World { Entities* pEntitySystem; };
struct Binding { EntityId entityId; };
struct Roster
{
    uint64_t areaId = 40;
    uint64_t archetypeId = 9;
    uint64_t entityGuid = 0;
    uint64_t stableEnemyId = 70;
    uint32_t flags = CoopProtocol::kEnemyRosterFlagAlive |
        CoopProtocol::kEnemyRosterFlagStoryCritical | CoopProtocol::kEnemyRosterFlagLevelAuthored;
};

struct Registry
{
    std::vector<EntityId> m_pendingEnemyRegistryEntityIds{130360};
    CoopNetworkMode m_networkMode = CoopNetworkMode::Host;
    bool m_saveLoadGuardActive = false;
    bool m_arkLevelTransitionLoadActive = false;
    uint64_t m_localLevelId = 12122706789840940026ull; // Power Plant before the rewind
    uint64_t registeredAreaId = 0;

    void process()
    {
        auto IsGameReady = []() { return true; }; // Actor exists before routing catches up.
        Entities entities;
        World world{&entities};
        auto* gEnv = &world;
""" + registration_guard + r"""
        registeredAreaId = m_localLevelId;
        m_pendingEnemyRegistryEntityIds.clear();
    }
};

struct Fixture
{
    std::map<uint64_t, Roster> m_enemyRosterByNetId{{20, Roster{}}};
    std::map<uint64_t, Binding> m_enemyAuthorities;
    std::map<uint64_t, Binding> m_enemyPuppets;
    std::map<EntityId, uint64_t> m_enemyNetIdsByEntity;
    std::map<EntityId, uint64_t> m_enemyStableSpawnIdsByEntity;
    CoopNetworkMode m_networkMode = CoopNetworkMode::Client;
    bool clientAreaAuthority = false;
    uint64_t m_localLevelId = 40;
    int m_enemyLocomotionBinds = 0;
    uint64_t sourceGuid = 70;
    const uint64_t enemyNetId = 20;
    const uint64_t archetypeId = 9;
    const Vec position{0};
    bool rosterOnly = true;
    bool allowCommittedDeathBind = false;

    bool IsClientAreaAuthorityActive() const { return clientAreaAuthority; }
    uint32_t BuildEnemyRosterFlags(IEntity& entity) const
""" + roster_flags_body + r"""

    IEntity* find(std::initializer_list<IEntity*> actors)
    {
        Entities entities{{actors}};
        World world{&entities};
        auto* gEnv = &world;
        auto* iterator = &entities;
        const auto* rosterRecord = &m_enemyRosterByNetId.at(enemyNetId);
        const bool storyCritical = (rosterRecord->flags & CoopProtocol::kEnemyRosterFlagStoryCritical) != 0;
        const bool nativeWithoutGuid = storyCritical && rosterRecord->entityGuid == 0;
        auto isDeadOrHidden = [](const IEntity& actor) { return actor.dead; };
        auto entityMatchesSourceGuid = [](const IEntity& actor) { return actor.exact; };
        auto HasNativeEnemyScriptListener = [&](EntityId id) { return entities.GetEntity(id)->scriptListener; };
        auto ResolveEnemyStableId = [](const IEntity& actor, uint64_t, uint64_t) { return actor.stableId; };
        auto bindEntity = [](IEntity& actor, const char*) { return &actor; };
        auto spawnReplica = []() -> IEntity* { return nullptr; };
""" + live_matching + r"""
        (void)isMatchingLiveEnemy;
""" + candidate_selection + r"""
    }
};

int main()
{
    for (bool arkTransition : {false, true})
    {
        Registry rewind;
        rewind.m_saveLoadGuardActive = !arkTransition;
        rewind.m_arkLevelTransitionLoadActive = arkTransition;
        rewind.process();
        assert(rewind.registeredAreaId == 0);
        assert(rewind.m_pendingEnemyRegistryEntityIds.size() == 1);

        rewind.m_localLevelId = 3510896928221571891ull; // Life Support in the restored save
        rewind.m_saveLoadGuardActive = false;
        rewind.m_arkLevelTransitionLoadActive = false;
        rewind.process();
        assert(rewind.registeredAreaId == rewind.m_localLevelId);
        assert(rewind.m_pendingEnemyRegistryEntityIds.empty());
    }

    const IEntityArchetype named{9, "ArkRobots.Operator\\Named.KASPAR"};
    const IEntityArchetype storyHuman{9, "ArkHumans.Humans.SarahElazar"};
    const IEntityArchetype storyOperator{9, "ArkRobots.Operator.StoryOperator"};
    const IEntityArchetype unnamed{9, "ArkRobots.Operator.OperatorHome"};
    const IEntityArchetype otherType{8, "ArkRobots.Operator\\Named.Other"};
    IEntity native{1, "Operator147", &named};
    IEntity second{2, "Operator83", &named};
    IEntity replica{3, "CoopEnemyReplica_20", &named};
    IEntity other{4, "Other", &otherType};
    IEntity exact{5, "Operator16", &named};
    exact.exact = true;
    exact.pos = {2.0f};
    IEntity proxy{10, "OtherPlayer", &named};

    Fixture ready;
    assert(ready.find({&native}) == &native);
    assert(ready.find({&native, &second}) == nullptr);
    assert(ready.find({&native, &replica, &other, &proxy}) == &native);
    assert(ready.find({&native, &exact}) == &exact);
    assert(ready.find({&replica}) == nullptr);

    // Story-critical actors without "\Named." still bind via BuildEnemyRosterFlags.
    native.type = &storyHuman;
    assert(ready.find({&native}) == &native);
    native.type = &storyOperator;
    assert(ready.find({&native}) == &native);
    native.type = &named;

    second.dead = true;
    assert(ready.find({&native, &second}) == &native);
    second.dead = false;
    second.garbage = true;
    assert(ready.find({&native, &second}) == &native);

    Fixture twoRoster;
    twoRoster.m_enemyRosterByNetId.emplace(21, Roster{});
    assert(twoRoster.find({&native}) == nullptr);
    twoRoster.m_enemyRosterByNetId.at(21).areaId = 44;
    assert(twoRoster.find({&native}) == &native);
    twoRoster.m_enemyRosterByNetId.at(21).areaId = ready.m_localLevelId;
    twoRoster.m_enemyRosterByNetId.at(21).flags |= CoopProtocol::kEnemyRosterFlagRemoved;
    assert(twoRoster.find({&native}) == &native);
    ready.m_enemyRosterByNetId.at(20).flags &= ~CoopProtocol::kEnemyRosterFlagAlive;
    assert(ready.find({&native}) == nullptr);

    Fixture wrongIdentity;
    wrongIdentity.sourceGuid = 71;
    assert(wrongIdentity.find({&native}) == nullptr);
    wrongIdentity.sourceGuid = 70;
    wrongIdentity.m_enemyRosterByNetId.at(20).entityGuid = 900;
    assert(wrongIdentity.find({&native}) == nullptr);
    wrongIdentity.m_enemyRosterByNetId.at(20).entityGuid = 0;
    wrongIdentity.m_enemyNetIdsByEntity[native.id] = 21;
    assert(wrongIdentity.find({&native}) == nullptr);
    wrongIdentity.m_enemyNetIdsByEntity.clear();
    wrongIdentity.m_enemyStableSpawnIdsByEntity[native.id] = 71;
    assert(wrongIdentity.find({&native}) == nullptr);
    wrongIdentity.m_enemyStableSpawnIdsByEntity.clear();
    // Both area-authority roles (Host and Client Area Authority) do not run observer-only unique roster binding.
    wrongIdentity.m_networkMode = CoopNetworkMode::Host;
    assert(wrongIdentity.find({&native}) == nullptr);
    wrongIdentity.m_networkMode = CoopNetworkMode::Client;
    wrongIdentity.clientAreaAuthority = true;
    assert(wrongIdentity.find({&native}) == nullptr);
    wrongIdentity.clientAreaAuthority = false;
    assert(wrongIdentity.find({&native}) == &native);

    Fixture proximity;
    native.type = &unnamed;
    assert(proximity.find({&native}) == nullptr);
    native.type = &storyHuman;
    native.pos = {10.0f};
    // A proven unique native story-critical actor binds even when >5m from its spawn on NativeRoster.
    assert(proximity.find({&native}) == &native);
    proximity.rosterOnly = false;
    assert(proximity.find({&native}) == &native);

    Fixture scripted;
    scripted.rosterOnly = false;
    auto& roster = scripted.m_enemyRosterByNetId.at(20);
    roster.flags = CoopProtocol::kEnemyRosterFlagAlive | CoopProtocol::kEnemyRosterFlagDynamicSpawn;
    IEntity original{6, "SpawnedArkNpcs.Technopath45", &unnamed};
    original.pos = {10.0f};
    original.exact = true;
    original.scriptListener = true;
    original.stableId = roster.stableEnemyId;
    IEntity nearby{7, "CoopEnemyReplica_20", &unnamed};
    nearby.exact = true;
    assert(scripted.find({&nearby, &original}) == &original);

    roster.areaId = 41;
    assert(scripted.find({&nearby, &original}) == &nearby);
    roster.areaId = scripted.m_localLevelId;
    IEntity ambiguous = original;
    ambiguous.id = 8;
    assert(scripted.find({&nearby, &original, &ambiguous}) == &nearby);
    ambiguous.stableId = 71;
    assert(scripted.find({&nearby, &original, &ambiguous}) == &original);
    scripted.m_enemyNetIdsByEntity[original.id] = 21;
    assert(scripted.find({&nearby, &original}) == &nearby);
    scripted.m_enemyNetIdsByEntity.clear();
    original.scriptListener = false;
    assert(scripted.find({&nearby, &original}) == &nearby);

    // Unbound scripted actor receiving kEnemyRosterFlagScriptedKill (Alive == 0)
    // must still bind the exact original native actor via allowCommittedDeathBind
    // without spawning a replica, even when moved > 5m from spawnPosition.
    Fixture unboundScriptedKill;
    unboundScriptedKill.rosterOnly = true;
    unboundScriptedKill.allowCommittedDeathBind = true;
    auto& killedRoster = unboundScriptedKill.m_enemyRosterByNetId.at(20);
    killedRoster.flags = CoopProtocol::kEnemyRosterFlagDynamicSpawn |
        CoopProtocol::kEnemyRosterFlagScriptedKill;
    original.scriptListener = true;
    original.pos = {15.0f};
    assert(unboundScriptedKill.find({&nearby, &original}) == &original);
    unboundScriptedKill.allowCommittedDeathBind = false;
    assert(unboundScriptedKill.find({&nearby, &original}) == nullptr);

    // Unbound guidless named story actor receiving kEnemyRosterFlagScriptedKill
    // must also bind the exact unique native actor via allowCommittedDeathBind.
    Fixture unboundStoryKill;
    unboundStoryKill.rosterOnly = true;
    unboundStoryKill.allowCommittedDeathBind = true;
    auto& storyKilledRoster = unboundStoryKill.m_enemyRosterByNetId.at(20);
    storyKilledRoster.flags = CoopProtocol::kEnemyRosterFlagStoryCritical |
        CoopProtocol::kEnemyRosterFlagLevelAuthored |
        CoopProtocol::kEnemyRosterFlagScriptedKill;
    native.type = &named;
    native.pos = {15.0f};
    assert(unboundStoryKill.find({&native}) == &native);
    unboundStoryKill.allowCommittedDeathBind = false;
    assert(unboundStoryKill.find({&native}) == nullptr);
}
"""
    with tempfile.TemporaryDirectory(prefix="prey-enemy-roster-binding-") as directory:
        test = Path(directory) / "EnemyRosterBindingTests.cpp"
        test.write_text(fixture)
        binary = test.with_suffix("")
        subprocess.run([
            *shlex.split(os.environ.get("CXX", "c++")), "-std=c++17", "-Wall", "-Wextra", "-Werror",
            "-I", str(root / "Src"), str(test), "-o", str(binary),
        ], check=True)
        subprocess.run([str(binary)], check=True)
    print("Native enemy roster binding: rewinds, named and scripted NPCs, ambiguous matches and wrong areas checked")


if __name__ == "__main__":
    main()
