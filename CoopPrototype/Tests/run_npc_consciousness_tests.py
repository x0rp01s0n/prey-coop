#!/usr/bin/env python3
"""Exercise the native NPC consciousness edge with engine doubles."""

import os
from pathlib import Path
import shlex
import subprocess
import tempfile


def section(source, start, end):
    first = source.index(start)
    return source[first:source.index(end, first)]


def run_native_npc_tests(scenarios, name):
    source_dir = Path(__file__).resolve().parents[1] / "Src"
    enemy = (source_dir / "CoopEnemyReplication.cpp").read_text()
    main_source = (source_dir / "ModMain.cpp").read_text()
    lookup_and_apply = section(enemy, "uint64_t ModMain::GetNpcConsciousnessIdentity(", "bool ModMain::SendNpcConsciousness(")
    capture_and_receive = section(enemy, "IEntity* ModMain::BuildNpcConsciousnessPacket(", "bool ModMain::SendEnemyInteractionTo(")
    stun_hooks = section(main_source, "static void ArkNpc_StartStun_ProxyGuard_Hook(", "static void ArkNpc_PushFear_ProxyGuard_Hook(")
    area_policy = section(main_source, "bool IsAreaScopedReliablePayload(", "bool IsReliableTransferStartPayload(")
    fixture = r"""
#include "CoopProtocol.h"
#include "CoopReliableReorderBuffer.h"
#include <algorithm>
#include <cassert>
#include <cmath>
#include <functional>
#include <optional>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

using CoopProtocol::NpcConsciousnessPacket;
using Command = CoopProtocol::NpcConsciousnessCommand;
using EntityId = uint32_t;
constexpr EntityId INVALID_ENTITYID = 0;
enum class CoopNetworkMode { Off, Host, Client };

constexpr uint64_t host = 1, client = 2, otherPeer = 3, area = 44, stable = 55, archetypeId = 66;
constexpr uint32_t epoch = 5;

struct ArkNpc
{
    uint64_t m_characterId = stable;
    bool dead = false, unconscious = false;
    int nativeTransitions = 0;
    std::function<void(bool)> onChange;
    EntityId id = 0, lastInstigator = 0;
    int nativeStarts = 0, nativeStops = 0;
    float stunTime = 0;
    bool canStun = true;
    bool IsDead() const { return dead; }
    bool IsUnconscious() const { return unconscious; }
    bool IsStunned() const { return stunTime > 0; }
    void StartStun(EntityId instigator, float duration);
    void StopStun();
    void MakeUnconscious() { SetNative(true); }
    void MakeConscious() { SetNative(false); }
    void SetNative(bool value)
    {
        const bool before = unconscious;
        unconscious = value;
        ++nativeTransitions;
        if (onChange)
            onChange(before);
    }
};

struct Archetype { uint64_t id = archetypeId; uint64_t GetId() const { return id; } };
struct IEntity
{
    EntityId id;
    ArkNpc* npc;
    Archetype archetype;
    uint64_t guid = 0;
    bool combat = false;
    EntityId GetId() const { return id; }
    uint64_t GetGuid() const { return guid; }
    const Archetype* GetArchetype() const { return &archetype; }
};

struct EntitySystem
{
    std::vector<IEntity*> actors;
    struct Iterator
    {
        const std::vector<IEntity*>& actors;
        size_t cursor = 0;
        void MoveFirst() { cursor = 0; }
        bool IsEnd() { return cursor == actors.size(); }
        IEntity* Next() { return IsEnd() ? nullptr : actors[cursor++]; }
    };
    std::optional<Iterator> GetEntityIterator() { return Iterator{actors}; }
    IEntity* GetEntity(EntityId id) const
    {
        for (auto* actor : actors)
            if (actor->GetId() == id)
                return actor;
        return nullptr;
    }
};

using IEntityItPtr = std::optional<EntitySystem::Iterator>;
struct Environment { EntitySystem* pEntitySystem; };
Environment* gEnv = nullptr;
struct ArkPlayer
{
    static inline ArkPlayer* player = nullptr;
    IEntity* entity;
    static ArkPlayer* GetInstancePtr() { return player; }
    static ArkPlayer& GetInstance() { return *player; }
    IEntity* GetEntity() const { return entity; }
};
namespace EntityUtils { ArkNpc* GetArkNpc(IEntity* entity) { return entity ? entity->npc : nullptr; } }
void LogCoop(const std::string&) {}
template<class Fn> bool TryGuardedVoidCall(const char*, Fn fn, std::nullptr_t) { fn(); return true; }

struct ModMain
{
    struct Binding { EntityId entityId; uint64_t stableEnemyId, authorityOwnerAccountToken; };
    struct Peer
    {
        bool sessionReady = true;
        uint32_t worldEpoch = epoch;
        uint64_t levelId = area;
        uint32_t sessionFlags = 0;
        EntityId proxyEntityId = 0;
    };
    std::unordered_map<EntityId, uint64_t> m_enemyNetIdsByEntity;
    std::unordered_map<uint64_t, Binding> m_enemyAuthorities;
    std::unordered_map<uint64_t, Peer> m_remotePeers;
    std::vector<NpcConsciousnessPacket> sent;
    CoopNetworkMode m_networkMode = CoopNetworkMode::Host;
    uint64_t localAccount = host, m_activePacketSourceAccountToken = client, m_localLevelId = area;
    uint64_t m_areaLeaseAreaId = 0, m_areaLeaseAuthorityPeerToken = 0;
    uint32_t m_localWorldEpoch = epoch;
    uint32_t m_npcConsciousnessSequence = 0;
    EntityId m_remoteNpcConsciousnessEntity = 0, proxy = 0;
    bool m_areaLeaseActive = false, clientAreaAuthority = false, ready = true;
    bool canSend = true;
    bool m_saveLoadGuardActive = false, m_pendingPostLoadResync = false;
    bool m_arkLevelTransitionLoadActive = false, m_applyingRemoteStoryEvent = false;
    bool lastStunStoryEventSuppressed = false;

    bool IsEnemyRuntimeControlCandidate(IEntity& entity) const { return entity.combat; }
    bool IsRemoteProxyEntity(EntityId id) const { return id == proxy; }
    bool IsClientAreaAuthorityActive() const { return clientAreaAuthority; }
    bool IsEnemyReplicationGameplayReady() const { return ready; }
    uint64_t GetLocalAccountToken() const { return localAccount; }
    uint64_t ResolveEnemyStableId(IEntity&, uint64_t, uint64_t guid) const { return guid; }
    bool SendNpcConsciousness(const NpcConsciousnessPacket& packet)
    {
        if (!canSend)
            return false;
        sent.push_back(packet);
        return true;
    }
    bool ShouldSuppressProxyNpcNativeState(EntityId id, const char*) const { return IsRemoteProxyEntity(id); }
    void RecordNativeEntityLifecycleTrace(const char*, EntityId, ArkNpc*, std::nullptr_t) {}

    uint64_t GetNpcConsciousnessIdentity(IEntity&, const ArkNpc&, uint64_t) const;
    IEntity* ResolveNpcConsciousnessTarget(const NpcConsciousnessPacket&);
    uint64_t GetNpcConsciousnessAuthority(IEntity&) const;
    bool ApplyNativeNpcConsciousness(IEntity&, bool, bool = true);
    bool ApplyNativeNpcStun(IEntity&, const NpcConsciousnessPacket&);
    IEntity* BuildNpcConsciousnessPacket(EntityId, ArkNpc*, NpcConsciousnessPacket&);
    void OnNativeNpcConsciousnessChanged(EntityId, ArkNpc*, bool);
    bool DeferNativeNpcStun(EntityId, ArkNpc*, EntityId, float);
    void OnNativeNpcStunChanged(EntityId, ArkNpc*, EntityId, float, bool);
    void HandleNpcConsciousness(const NpcConsciousnessPacket&);
};

ModMain* gMod = nullptr;
bool EnvFlagEnabled(const char*) { return false; }
EntityId ResolveNpcEntityIdForLifecycleTrace(const ArkNpc* npc) { return npc ? npc->id : 0; }
struct StartStunHook
{
    void InvokeOrig(ArkNpc* npc, EntityId instigator, float duration) const
    {
        if (gMod)
            gMod->lastStunStoryEventSuppressed = gMod->m_applyingRemoteStoryEvent;
        ++npc->nativeStarts;
        npc->lastInstigator = instigator;
        if (npc->canStun && std::isfinite(duration) && duration > 0.0f)
            npc->stunTime = std::max(npc->stunTime, duration);
    }
} s_hookArkNpcStartStun;
struct StopStunHook
{
    void InvokeOrig(ArkNpc* npc) const
    {
        if (gMod)
            gMod->lastStunStoryEventSuppressed = gMod->m_applyingRemoteStoryEvent;
        ++npc->nativeStops;
        npc->stunTime = 0;
    }
} s_hookArkNpcStopStun;
""" + lookup_and_apply + capture_and_receive + area_policy + stun_hooks + r"""
void ArkNpc::StartStun(EntityId instigator, float duration)
{
    ArkNpc_StartStun_ProxyGuard_Hook(this, instigator, duration);
}
void ArkNpc::StopStun() { ArkNpc_StopStun_Hook(this); }

struct Fixture
{
    ModMain mod;
    ArkNpc npc;
    IEntity actor{9, &npc, {}};
    EntitySystem entities{{&actor}};
    Environment env{&entities};
    IEntity playerEntity{20, nullptr, {}};
    ArkPlayer player{&playerEntity};
    bool lastStoryEventSuppressed = false;

    Fixture()
    {
        Activate();
        npc.id = actor.id;
        npc.onChange = [&](bool before)
        {
            lastStoryEventSuppressed = mod.m_applyingRemoteStoryEvent;
            mod.OnNativeNpcConsciousnessChanged(actor.id, &npc, before);
        };
        mod.m_remotePeers[client] = {};
    }
    void Activate()
    {
        gEnv = &env;
        gMod = &mod;
        ArkPlayer::player = &player;
    }
    void BeClient()
    {
        mod.m_networkMode = CoopNetworkMode::Client;
        mod.localAccount = client;
        mod.m_activePacketSourceAccountToken = host;
        mod.m_remotePeers[host].sessionFlags = CoopProtocol::kSessionFlagHostAuthority;
    }
};

NpcConsciousnessPacket Event(Command command)
{
    NpcConsciousnessPacket packet;
    packet.worldEpoch = epoch;
    packet.levelId = area;
    packet.stableEnemyId = stable;
    packet.archetypeId = archetypeId;
    packet.command = command;
    return packet;
}
""" + scenarios
    with tempfile.TemporaryDirectory(prefix=f"prey-npc-{name}-") as directory:
        test = Path(directory) / "NpcStateTests.cpp"
        test.write_text(fixture)
        binary = test.with_suffix("")
        subprocess.run([
            *shlex.split(os.environ.get("CXX", "c++")), "-std=c++17", "-Wall", "-Wextra", "-Werror",
            "-I", str(source_dir), str(test), "-o", str(binary),
        ], check=True)
        subprocess.run([str(binary)], check=True)


def main():
    run_native_npc_tests(r"""
int main()
{
    Fixture source;
    source.mod.OnNativeNpcConsciousnessChanged(source.actor.id, &source.npc, false);
    assert(source.mod.sent.empty()); // No native edge.
    source.npc.MakeUnconscious();
    source.npc.MakeConscious();
    assert(source.mod.sent.size() == 2);
    assert(source.mod.sent[0].command == Command::SetUnconscious);
    assert(source.mod.sent[1].command == Command::SetConscious);
    assert(source.mod.sent[0].sequence == 1 && source.mod.sent[1].sequence == 2);
    assert(source.mod.sent[0].stableEnemyId == stable); // Unbound authored actor, no entity GUID.
    assert(source.mod.sent[0].characterId == stable);
    source.mod.m_pendingPostLoadResync = true;
    source.npc.MakeUnconscious();
    assert(source.mod.sent.size() == 2);

    Fixture reporter;
    reporter.BeClient();
    // A native human can have a local damage binding without joining the combat roster.
    reporter.mod.m_enemyNetIdsByEntity[reporter.actor.id] = 77;
    reporter.mod.m_enemyAuthorities[77] = {reporter.actor.id, stable + 1, client};
    assert(reporter.mod.GetNpcConsciousnessAuthority(reporter.actor) == host);
    reporter.npc.MakeUnconscious();
    reporter.npc.MakeConscious();
    assert(reporter.mod.sent.size() == 1 && reporter.mod.sent[0].command == Command::ReportKnockout);
    assert(reporter.mod.sent[0].stableEnemyId == stable);
    assert(reporter.mod.sent[0].sequence == 1);

    Fixture authority;
    authority.mod.HandleNpcConsciousness(reporter.mod.sent[0]);
    assert(authority.npc.IsUnconscious() && authority.npc.nativeTransitions == 1);
    assert(!authority.lastStoryEventSuppressed); // ReportKnockout MUST NOT suppress authority story/quest side effects.
    assert(authority.mod.sent.size() == 1 && authority.mod.sent[0].command == Command::SetUnconscious);
    assert(authority.mod.sent[0].sequence == 1);
    assert(authority.mod.m_remoteNpcConsciousnessEntity == 0 && !authority.mod.m_applyingRemoteStoryEvent);
    authority.mod.HandleNpcConsciousness(reporter.mod.sent[0]);
    assert(authority.npc.nativeTransitions == 1); // No second native stun or campaign callback.

    // Cross-peer identity resilience: fresh-load peer with entity GUID vs restored guidless human.
    Fixture guidHost;
    guidHost.actor.guid = 0x12345678ull;
    guidHost.npc.m_characterId = stable;
    guidHost.npc.MakeUnconscious();
    assert(guidHost.mod.sent.size() == 1);
    assert(guidHost.mod.sent[0].stableEnemyId == stable);
    assert(guidHost.mod.sent[0].entityGuid == 0x12345678ull);
    assert(guidHost.mod.sent[0].characterId == stable);

    Fixture guidlessObserver;
    guidlessObserver.BeClient();
    guidlessObserver.actor.guid = 0;
    guidlessObserver.npc.m_characterId = stable;
    guidlessObserver.mod.HandleNpcConsciousness(guidHost.mod.sent[0]);
    assert(guidlessObserver.npc.IsUnconscious() && guidlessObserver.npc.nativeTransitions == 1);
    assert(guidlessObserver.lastStoryEventSuppressed);

    // Reverse direction + combat candidate mismatch: combat-bound GUID peer -> non-combat guidless peer.
    Fixture combatHost;
    combatHost.actor.combat = true;
    combatHost.actor.guid = 0x9999ull;
    combatHost.npc.m_characterId = stable;
    combatHost.mod.m_enemyNetIdsByEntity[combatHost.actor.id] = 88;
    combatHost.mod.m_enemyAuthorities[88] = {combatHost.actor.id, 0xCAFEull, host};
    combatHost.npc.MakeUnconscious();
    assert(combatHost.mod.sent.size() == 1 && combatHost.mod.sent[0].stableEnemyId == 0xCAFEull);
    assert(combatHost.mod.sent[0].entityGuid == 0x9999ull && combatHost.mod.sent[0].characterId == stable);

    Fixture nonCombatObserver;
    nonCombatObserver.BeClient();
    nonCombatObserver.actor.combat = false;
    nonCombatObserver.actor.guid = 0;
    nonCombatObserver.npc.m_characterId = stable;
    nonCombatObserver.mod.HandleNpcConsciousness(combatHost.mod.sent[0]);
    assert(nonCombatObserver.npc.IsUnconscious() && nonCombatObserver.npc.nativeTransitions == 1);
    assert(nonCombatObserver.lastStoryEventSuppressed);

    // Reverse combat mismatch: guidless non-combat client reporting to combat-bound GUID host.
    Fixture guidlessClient;
    guidlessClient.BeClient();
    guidlessClient.actor.combat = false;
    guidlessClient.actor.guid = 0;
    guidlessClient.npc.m_characterId = stable;
    guidlessClient.npc.MakeUnconscious();
    assert(guidlessClient.mod.sent.size() == 1 && guidlessClient.mod.sent[0].command == Command::ReportKnockout);

    Fixture combatAuthority;
    combatAuthority.actor.combat = true;
    combatAuthority.actor.guid = 0x9999ull;
    combatAuthority.npc.m_characterId = stable;
    combatAuthority.mod.m_enemyNetIdsByEntity[combatAuthority.actor.id] = 88;
    combatAuthority.mod.m_enemyAuthorities[88] = {combatAuthority.actor.id, 0xCAFEull, host};
    combatAuthority.mod.HandleNpcConsciousness(guidlessClient.mod.sent[0]);
    assert(combatAuthority.npc.IsUnconscious() && !combatAuthority.lastStoryEventSuppressed);
    assert(combatAuthority.mod.sent.size() == 1 && combatAuthority.mod.sent[0].entityGuid == 0x9999ull);

    // Distinct non-zero GUIDs sharing characterId must NOT false-match.
    Fixture distinctGuidObserver;
    distinctGuidObserver.BeClient();
    distinctGuidObserver.actor.combat = true;
    distinctGuidObserver.actor.guid = 0x7777ull;
    distinctGuidObserver.npc.m_characterId = stable;
    distinctGuidObserver.mod.HandleNpcConsciousness(combatHost.mod.sent[0]);
    assert(!distinctGuidObserver.npc.IsUnconscious() && distinctGuidObserver.npc.nativeTransitions == 0);

    Fixture managedSource;
    managedSource.BeClient();
    managedSource.actor.combat = true;
    managedSource.mod.m_enemyNetIdsByEntity[managedSource.actor.id] = 77;
    managedSource.mod.m_enemyAuthorities[77] = {managedSource.actor.id, stable, client};
    managedSource.npc.MakeUnconscious();
    assert(managedSource.mod.sent.size() == 1 && managedSource.mod.sent[0].command == Command::SetUnconscious);

    Fixture observer;
    observer.BeClient();
    const auto knockout = Event(Command::SetUnconscious);
    const auto wake = Event(Command::SetConscious);
    auto wrong = knockout;
    wrong.worldEpoch--;
    observer.mod.HandleNpcConsciousness(wrong);
    wrong = knockout;
    wrong.levelId++;
    observer.mod.HandleNpcConsciousness(wrong);
    wrong = knockout;
    wrong.stableEnemyId++;
    observer.mod.HandleNpcConsciousness(wrong);
    wrong = knockout;
    wrong.archetypeId++;
    observer.mod.HandleNpcConsciousness(wrong);
    observer.mod.m_saveLoadGuardActive = true;
    observer.mod.HandleNpcConsciousness(knockout);
    observer.mod.m_saveLoadGuardActive = false;
    observer.npc.dead = true;
    observer.mod.HandleNpcConsciousness(knockout);
    observer.npc.dead = false;
    ArkNpc duplicateNpc;
    IEntity duplicate{10, &duplicateNpc, {}};
    observer.entities.actors.push_back(&duplicate);
    observer.mod.HandleNpcConsciousness(knockout);
    observer.entities.actors.pop_back();
    observer.mod.proxy = observer.actor.id;
    observer.mod.HandleNpcConsciousness(knockout);
    observer.mod.proxy = 0;
    assert(observer.npc.nativeTransitions == 0 && duplicateNpc.nativeTransitions == 0);
    assert(observer.entities.actors.size() == 1 && observer.mod.m_enemyAuthorities.empty());

    observer.actor.combat = true;
    observer.mod.m_enemyNetIdsByEntity[observer.actor.id] = 77;
    observer.mod.m_enemyAuthorities[77] = {observer.actor.id, stable, otherPeer};
    observer.mod.m_remotePeers[otherPeer] = {};
    observer.mod.HandleNpcConsciousness(knockout); // Area host no longer owns this actor.
    assert(observer.npc.nativeTransitions == 0);
    observer.mod.m_activePacketSourceAccountToken = otherPeer;

    // The production reliable buffer retains the wake until the earlier knockout arrives.
    assert(IsAreaScopedReliablePayload(knockout.type));
    CoopReliableReorder::Buffer<NpcConsciousnessPacket> reordered;
    uint32_t frontier = 0;
    assert(reordered.Store(frontier, 2, wake));
    assert(!reordered.Store(frontier, 2, wake));
    NpcConsciousnessPacket next;
    assert(!reordered.TakeNext(frontier, next));
    observer.mod.HandleNpcConsciousness(knockout);
    CoopSerialSequence::Advance(frontier);
    assert(observer.npc.IsUnconscious() && observer.npc.nativeTransitions == 1 && observer.lastStoryEventSuppressed);
    assert(reordered.TakeNext(frontier, next));
    observer.mod.HandleNpcConsciousness(next);
    CoopSerialSequence::Advance(frontier);
    assert(!observer.npc.IsUnconscious() && observer.npc.nativeTransitions == 2 && observer.lastStoryEventSuppressed);
    assert(!reordered.Store(frontier, 1, knockout));
    observer.mod.HandleNpcConsciousness(knockout); // A later real stun is not one-shot.
    observer.mod.HandleNpcConsciousness(knockout); // A committed state is idempotent.
    assert(observer.npc.IsUnconscious() && observer.npc.nativeTransitions == 3 && observer.mod.sent.empty());
}
""", "consciousness")
    print("NPC consciousness: native edges, authority, exact binding, rewind, and ordered wake/re-stun checks passed")


if __name__ == "__main__":
    main()
