#!/usr/bin/env python3
"""Exercise the production corpse binding and root sync without loading Prey."""

import os
from pathlib import Path
import shlex
import subprocess
import tempfile


def extract(source, start, end):
    begin = source.index(start)
    return source[begin:source.index(end, begin)]


def main():
    source_dir = Path(__file__).resolve().parents[1] / "Src"
    source = (source_dir / "CoopLivePropSync.cpp").read_text()
    header = (source_dir / "ModMain.h").read_text()
    fixture = r"""
#include "CoopProtocol.h"
#include "CoopSerialSequence.h"
#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstdio>
#include <limits>
#include <string>
#include <string_view>
#include <unordered_map>
#include <vector>

using EntityId = uint32_t;
constexpr EntityId INVALID_ENTITYID = 0;
constexpr int ZERO = 0, IDENTITY = 1, ENTITY_XFORM_USER = 3;
constexpr int PE_LIVING = 4, PE_ARTICULATED = 6;
struct Vec3
{
    float x, y, z;
    explicit Vec3(float uniform) : Vec3(uniform, uniform, uniform) {}
    Vec3(float x, float y, float z) : x(x), y(y), z(z) {}
    Vec3 operator-(const Vec3& b) const { return Vec3(x - b.x, y - b.y, z - b.z); }
    Vec3 operator+(const Vec3& b) const { return Vec3(x + b.x, y + b.y, z + b.z); }
    float GetLengthSquared() const { return x*x + y*y + z*z; }
};
struct Quat
{
    float w;
    Vec3 v;
    explicit Quat(float w) : Quat(w, 0, 0, 0) {}
    Quat(float w, float x, float y, float z) : w(w), v(x,y,z) {}
    Quat GetInverted() const { return Quat(w, -v.x, -v.y, -v.z); }
    Quat operator*(const Quat& b) const
    {
        return Quat(w*b.w - v.x*b.v.x - v.y*b.v.y - v.z*b.v.z,
            w*b.v.x + v.x*b.w + v.y*b.v.z - v.z*b.v.y,
            w*b.v.y + v.y*b.w + v.z*b.v.x - v.x*b.v.z,
            w*b.v.z + v.z*b.w + v.x*b.v.y - v.y*b.v.x);
    }
    Vec3 operator*(const Vec3& b) const { return (*this * Quat(0,b.x,b.y,b.z) * GetInverted()).v; }
    void Normalize()
    {
        const float len = std::sqrt(w*w + v.GetLengthSquared());
        assert(len > 0);
        w /= len;
        v.x /= len;
        v.y /= len;
        v.z /= len;
    }
};
struct pe_status_pos { Vec3 pos{ZERO}; Quat q{IDENTITY}; };
struct pe_status_awake {};
struct pe_status_nparts {};
struct pe_action_reset { int bClearContacts = 1; };
struct pe_action_set_velocity { int ipart = -1; Vec3 v{1}, w{1}; };
struct pe_action_awake { int bAwake = 1; };
unsigned engineCalls = 0;
struct IPhysicalEntity
{
    int type = PE_ARTICULATED;
    bool awake = true;
    bool rootMoving = true;
    unsigned movingParts = 0b111;
    unsigned sleeps = 0, lastSleep = 0;
    pe_status_pos root;
    int GetType() const { return type; }
    int GetStatus(pe_status_pos* status) const { *status = root; return 1; }
    int GetStatus(pe_status_awake*) const { return awake; }
    int GetStatus(pe_status_nparts*) const { return 3; }
    int Action(pe_action_reset* action)
    {
        assert(!action->bClearContacts && type == PE_ARTICULATED);
        rootMoving = false;
        return 1;
    }
    int Action(pe_action_set_velocity* action)
    {
        assert(action->ipart >= 0 && action->ipart < 3 && !rootMoving);
        assert(action->v.GetLengthSquared() == 0 && action->w.GetLengthSquared() == 0);
        movingParts &= ~(1u << action->ipart);
        return 1;
    }
    int Action(pe_action_awake* action)
    {
        assert(action->bAwake == 0 && type == PE_ARTICULATED);
        assert(!rootMoving && !movingParts);
        awake = false;
        lastSleep = ++engineCalls;
        ++sleeps;
        return 1;
    }
};
struct IEntityClass
{
    enum { EVT_INT = 1 };
    const char* name;
    const char* GetName() const { return name; }
};
struct SEntityEvent { uintptr_t nParam[4] = {}; };
struct ArkNpc { bool dead = true; bool IsDead() const { return dead; } };
struct IEntityArchetype { uint64_t GetId() const { return 2000; } };
struct IEntity
{
    uint64_t guid;
    EntityId id = 0;
    const char* name;
    IEntityClass type;
    IEntityArchetype archetype;
    ArkNpc npc;
    IEntity* parent = nullptr;
    IPhysicalEntity physics;
    pe_status_pos transform;
    Vec3 scale{2, 3, 4};
    unsigned writes = 0, lastWrite = 0;
    IEntity(uint64_t guid, const char* name, const char* className) : guid(guid), name(name), type{className} {}
    const IEntityClass* GetClass() const { return &type; }
    const IEntityArchetype* GetArchetype() const { return &archetype; }
    uint64_t GetGuid() const { return guid; }
    EntityId GetId() const { return id; }
    IEntity* GetParent() const { return parent; }
    IPhysicalEntity* GetPhysics() { return &physics; }
    Vec3 GetWorldPos() const { return transform.pos; }
    Quat GetWorldRotation() const { return transform.q; }
    const Vec3& GetScale() const { return scale; }
    void SetPosRotScale(const Vec3& pos, const Quat& rotation, const Vec3& localScale, int flags)
    {
        assert(flags == ENTITY_XFORM_USER && !parent);
        assert((localScale - scale).GetLengthSquared() == 0);
        transform = {pos, rotation};
        physics.awake = true;
        ++writes;
        lastWrite = ++engineCalls;
    }
};
namespace EntityUtils { ArkNpc* GetArkNpc(IEntity* entity) { return &entity->npc; } }
using EntityMap = std::unordered_map<EntityId, IEntity*>;
struct IEntityIt
{
    const EntityMap& entities;
    EntityMap::const_iterator current;
    void MoveFirst() { current = entities.begin(); }
    bool IsEnd() const { return current == entities.end(); }
    IEntity* Next() { return (current++)->second; }
    void Release() { delete this; }
};
struct EntitySystem
{
    EntityMap entities;
    IEntity* GetEntity(EntityId id) const
    {
        const auto it = entities.find(id);
        return it == entities.end() ? nullptr : it->second;
    }
    IEntityIt* GetEntityIterator() const { return new IEntityIt{entities, entities.begin()}; }
};
struct Env { EntitySystem* pEntitySystem = nullptr; } env;
Env* gEnv = &env;
enum class CoopNetworkMode { Off, Host, Client };
template<class F>
bool TryGuardedVoidCall(const char*, F call, std::string*) { call(); return true; }
template<class F, class T>
bool TryGuardedCall(const char*, F call, T& result, std::string*) { result = call(); return true; }
bool IsLivePropCorpseNpc(ArkNpc* npc, bool, std::string&) { return npc->IsDead(); }
bool IsLivePropCorpseEntity(IEntity& entity, bool carried, std::string& reason)
{
    return IsLivePropCorpseNpc(EntityUtils::GetArkNpc(&entity), carried, reason);
}

struct ModMain
{
    struct LivePropState
    {
        uint64_t guid = 0, levelId = 0;
        EntityId entityId = INVALID_ENTITYID;
        uint32_t flags = 0;
        std::string levelName;
        Vec3 position{ZERO}, scale{1}, velocity{ZERO}, angularVelocity{ZERO};
        Quat rotation{IDENTITY};
        bool hasSnapshot = false, activelyMoving = false;
        float localAuthorityUntilTime = -1;
    };
    struct TurretAuthority { uint32_t epoch = 0; };
    struct RemotePeerSession { bool sessionReady; uint32_t address; uint16_t port; std::string levelName; };
    std::unordered_map<uint64_t, LivePropState> m_liveProps;
    std::unordered_map<uint64_t, TurretAuthority> m_turretAuthorities;
    std::unordered_map<EntityId, uint64_t> m_enemyNetIdsByEntity;
    std::unordered_map<uint64_t, RemotePeerSession> m_remotePeers;
""" + extract(header, "    struct ScriptedCorpseRoot\n", "    std::unordered_set<uint64_t> m_areaOverlayLivePropCandidates") + r"""
    CoopNetworkMode m_networkMode;
    bool m_enableLivePropSync = true, m_livePropApplyActive = false;
    bool m_saveLoadGuardActive = false, m_arkLevelTransitionLoadActive = false;
    bool m_runtimeTransitionCleanupPrepared = false;
    bool areaAuthority = false, gameplayReady = true;
    uint64_t m_localLevelId = 0x123456789ab;
    uint32_t m_localWorldEpoch = 21, m_areaLeaseEpoch = 12;
    uint32_t m_remoteAddress = 0, m_appliedLivePropPackets = 0, m_livePropSequence = 0;
    uint32_t m_receivedLivePropPackets = 0, m_receivedLivePropBytes = 0, m_droppedLivePropPackets = 0;
    uint16_t m_remotePort = 0;
    EntityId carried = INVALID_ENTITYID;
    std::string m_localLevelName = "campaign/exterior";
    std::string m_lastLivePropEvent;
    uint64_t account;
    std::vector<CoopProtocol::LivePropTransformPacket> sent;
    ModMain(CoopNetworkMode mode, uint64_t account) : m_networkMode(mode), account(account) {}
    bool IsSessionGameplayReady() { return gameplayReady; }
    bool IsEnemyReplicationGameplayReady() { return gameplayReady; }
    bool IsClientAreaAuthorityActive() { return areaAuthority; }
    bool IsLocalPlayerCarryingEntity(EntityId id) { return id == carried; }
    uint64_t ResolveEnemyStableId(IEntity& entity, uint64_t archetype, uint64_t guid)
    {
        return guid ? guid : archetype + entity.GetId();
    }
    bool IsKnownSameLevel(const std::string& a, const std::string& b) { return a == b; }
    std::string NormalizeLevelName(std::string level) { return level; }
    uint64_t GetLocalAccountToken() { return account; }
    float NowSeconds() { return 0; }
    bool ResolveSessionHostEndpoint(uint32_t& address, uint16_t& port)
    {
        address = 1;
        port = 2;
        return true;
    }
    void CopyFixedString(char* dest, size_t size, const std::string& value) const
    {
        std::snprintf(dest, size, "%s", value.c_str());
    }
    bool SendLivePropTransformTo(const CoopProtocol::LivePropTransformPacket& packet, uint32_t address,
        uint16_t port, const char*)
    {
        if (m_networkMode == CoopNetworkMode::Client)
            assert(address == 1 && port == 2);
        sent.push_back(packet);
        return true;
    }
    void AppendLivePropDebugTrace(const char*, uint64_t, EntityId, const LivePropState*, const char*) {}
    void LogCoop(const std::string&) {}
    void BindScriptedCorpse(IEntity&, const SEntityEvent&);
    void RemoveScriptedCorpseBinding(EntityId);
    void NoteScriptedCorpseImpulse(IEntity&);
    void TickScriptedCorpseRoots(float);
    void ReceiveScriptedCorpseRoot(const CoopProtocol::LivePropTransformPacket&);
    IEntity* ResolveLivePropEntity(uint64_t, EntityId, std::string&);
    void HandleLivePropTransform(const CoopProtocol::LivePropTransformPacket&);
    bool BuildLivePropTransformPacket(CoopProtocol::LivePropTransformPacket&, const LivePropState&);
};

std::string ReadLivePropLevelName(const CoopProtocol::LivePropTransformPacket& packet) { return packet.levelName; }
""" + extract(source, "constexpr uint64_t kLivePropStableCorpseGuidTag =", "\n") + "\n" \
        + extract(source, "constexpr uint64_t kLivePropStableCorpseGuidTagMask =", "\n") + "\n" \
        + extract(source, "constexpr uint64_t kLivePropStableCorpseGuidPayloadMask =", "\n") + "\n" \
        + extract(source, "constexpr float kLivePropMaxAbsCoordinate =", "\n") + "\n" \
        + extract(source, "bool IsStableCorpseLivePropGuid(", "\nuint64_t BuildSyntheticLivePropGuid(") \
        + extract(source, "bool IsFiniteFloat(", "\nbool IsReasonableScale(") \
        + extract(source, "bool RotationChangedEnough(", "\n}\n\nvoid ModMain::ResetLivePropSyncState") \
        + extract(source, "void ModMain::BindScriptedCorpse(", "\nvoid ModMain::PromoteAreaOverlayLiveProp(") \
        + extract(source, "IEntity* ModMain::ResolveLivePropEntity(", "\n    if (IsSyntheticLivePropGuid(guid))") + r"""
    assert(false && "fixture expects the stable corpse resolver");
    return nullptr;
}
""" \
        + extract(source, "void ModMain::HandleLivePropTransform(", "\n    Vec3 packetPosition(") + r"""
    assert(false && "a root packet must never enter the ordinary prop transform lane");
}
""" \
        + extract(source, "bool ModMain::BuildLivePropTransformPacket(", "\nvoid ModMain::QueueLivePropTransform(") + r"""

void EmitSpawn(ModMain& mod, IEntity& spawner, EntityId id, const char* output = "SpawnedEntityId")
{
    SEntityEvent event;
    event.nParam[0] = reinterpret_cast<uintptr_t>(output);
    event.nParam[1] = IEntityClass::EVT_INT;
    event.nParam[2] = reinterpret_cast<uintptr_t>(&id);
    mod.BindScriptedCorpse(spawner, event);
}

int main()
{
    EntitySystem entities;
    gEnv->pEntitySystem = &entities;
    ModMain host(CoopNetworkMode::Host, 40), client(CoopNetworkMode::Client, 41);
    IEntity spawner(0x123456789ab, "CorpseSpawner", "ArkNpcSpawner");
    IEntity hostCorpse(0, "ArkHuman02", "ArkHuman");
    IEntity clientCorpse(0, "ArkHuman15", "ArkHuman");
    IEntity unrelated(0, "ArkHuman02", "ArkHuman");
    entities.entities = {{7, &hostCorpse}, {8, &clientCorpse}, {9, &unrelated}};
    for (const auto& [id, entity] : entities.entities)
        entity->id = id;

    EmitSpawn(client, spawner, 9, "OtherScriptOutput");
    unrelated.npc.dead = false;
    EmitSpawn(client, spawner, 9);
    unrelated.npc.dead = true;
    assert(client.m_scriptedCorpseKeys.empty() && "other outputs and living NPCs are not bindings");
    EmitSpawn(host, spawner, 7);
    EmitSpawn(client, spawner, 8);
    const uint64_t key = host.m_scriptedCorpseKeys.at(7);
    assert(std::string_view(hostCorpse.name) != clientCorpse.name);
    assert(client.m_scriptedCorpseKeys.at(8) == key && "same spawner, different local names and entity IDs");
    std::string reason;
    assert(BuildStableCorpseLivePropGuid(client.ResolveEnemyStableId(clientCorpse, 2000, 0)) != key);
    assert(client.ResolveLivePropEntity(key, 9, reason) == &clientCorpse && "carry resolves the native binding, not a local name or stale cached ID");
    const uint64_t legacyKey = BuildStableCorpseLivePropGuid(client.ResolveEnemyStableId(unrelated, 2000, 0));
    assert(client.ResolveLivePropEntity(legacyKey, INVALID_ENTITYID, reason) == &unrelated && "unbound bodies still use the ordinary resolver");
    clientCorpse.npc.dead = false;
    assert(!client.ResolveLivePropEntity(key, 9, reason) && "a stale binding cannot turn a living NPC into a carry target");
    clientCorpse.npc.dead = true;
    EmitSpawn(client, spawner, 9);
    EmitSpawn(client, spawner, 8);
    assert(client.m_scriptedCorpseKeys.size() == 1 && client.m_scriptedCorpseRoots.at(key).entityId == 8);

    hostCorpse.physics.type = PE_LIVING;
    hostCorpse.physics.root = {Vec3(10,20,30), Quat(0,0,0,1)};
    host.TickScriptedCorpseRoots(0);
    assert(host.sent.empty() && "spawn alone does not publish movement");
    host.NoteScriptedCorpseImpulse(hostCorpse);
    host.TickScriptedCorpseRoots(1);
    assert(host.sent.empty() && "no same-area recipient");
    host.m_remotePeers.emplace(client.account, ModMain::RemotePeerSession{true, 1, 2, client.m_localLevelName});
    host.TickScriptedCorpseRoots(1.1f);
    assert(host.sent.empty() && "wait for native ragdoll, do not send the living capsule");
    hostCorpse.physics.type = PE_ARTICULATED;
    host.TickScriptedCorpseRoots(2);
    hostCorpse.physics.root.pos.x = 11;
    host.TickScriptedCorpseRoots(2.1f);
    host.TickScriptedCorpseRoots(2.2f);
    assert(host.sent.size() == 2 && "send native motion but not stationary repeats");
    const auto moving = host.sent.back();
    assert(moving.flags == (CoopProtocol::kLivePropTransformFlagCorpseRoot | CoopProtocol::kLivePropTransformFlagActive));

    hostCorpse.physics.awake = false;
    hostCorpse.physics.root.pos.x = 12;
    for (float now = 2.7f; now < 10; now += 0.1f)
        host.TickScriptedCorpseRoots(now);
    assert(host.sent.size() >= 3 && !host.m_scriptedCorpseRoots.at(key).armed);
    const auto packet = host.sent[2];
    assert(packet.guid == key && packet.sequence > 2 && packet.worldEpoch == host.m_localWorldEpoch);
    assert(packet.levelId == host.m_localLevelId);
    assert(packet.flags == CoopProtocol::kLivePropTransformFlagCorpseRoot);
    assert(packet.sourceAccountToken == host.account && packet.px == 12);

    auto altered = packet;
    altered.guid = key + 1;
    client.ReceiveScriptedCorpseRoot(altered);
    assert(client.m_livePropSequencesBySource.empty() && !client.m_scriptedCorpseRoots.at(key).receiving);
    altered = packet;
    altered.px = std::numeric_limits<float>::infinity();
    client.HandleLivePropTransform(altered);
    assert(client.m_livePropSequencesBySource.empty() && "non-finite positions do not consume sequence");
    altered = packet;
    --altered.worldEpoch;
    client.HandleLivePropTransform(altered);
    altered = packet;
    client.CopyFixedString(altered.levelName, sizeof(altered.levelName), "campaign/lobby");
    client.HandleLivePropTransform(altered);
    assert(client.m_livePropSequencesBySource.empty() && "different world epochs and areas do not reach the root lane");
    client.areaAuthority = true;
    client.ReceiveScriptedCorpseRoot(packet);
    assert(!client.m_scriptedCorpseRoots.at(key).receiving && "area owner does not mirror a peer");
    client.areaAuthority = false;
    client.HandleLivePropTransform(moving);
    client.HandleLivePropTransform(host.sent.front());
    altered = moving;
    altered.px = 99;
    client.ReceiveScriptedCorpseRoot(altered);
    assert(client.m_scriptedCorpseRoots.at(key).position.x == 11 && "stale and duplicate datagrams cannot rewind");
    clientCorpse.physics.type = PE_LIVING;
    client.TickScriptedCorpseRoots(4);
    assert(clientCorpse.writes == 0 && client.m_scriptedCorpseRoots.at(key).receiving);
    clientCorpse.physics.type = PE_ARTICULATED;
    clientCorpse.transform.pos = Vec3(1,2,3); // The entity and physics origins are not the same.
    clientCorpse.transform.q = Quat(0,1,0,0);
    client.TickScriptedCorpseRoots(5);
    assert((clientCorpse.transform.pos - Vec3(10,18,33)).GetLengthSquared() == 0);
    assert(clientCorpse.transform.q.v.y == 1 && clientCorpse.physics.type == PE_ARTICULATED);
    clientCorpse.physics.root = {Vec3(11,20,30), Quat(0,0,0,1)}; // Simulate the engine accepting that root delta.
    client.TickScriptedCorpseRoots(5.1f);
    assert(clientCorpse.writes == 1 && unrelated.writes == 0 && hostCorpse.writes == 0);
    assert(client.sent.empty() && !client.m_livePropApplyActive && client.m_appliedLivePropPackets == 1);
    assert(clientCorpse.physics.awake && clientCorpse.physics.rootMoving && clientCorpse.physics.movingParts == 0b111 &&
        "moving snapshots preserve local momentum");

    client.HandleLivePropTransform(packet);
    clientCorpse.physics.awake = false; // The final placement can wake a previously sleeping body.
    client.TickScriptedCorpseRoots(5.2f);
    assert((clientCorpse.transform.pos - Vec3(11,18,33)).GetLengthSquared() == 0);
    assert(!clientCorpse.physics.awake && clientCorpse.physics.sleeps == 1);
    assert(clientCorpse.lastWrite < clientCorpse.physics.lastSleep && "sleep follows root placement");
    clientCorpse.physics.root = hostCorpse.physics.root;
    client.HandleLivePropTransform(host.sent.back());
    client.TickScriptedCorpseRoots(5.3f);
    assert(clientCorpse.writes == 2 && clientCorpse.physics.sleeps == 1 && "final resends do not rewrite a settled body");

    altered.sequence = host.sent.back().sequence + 1;
    client.m_liveProps[key] = {};
    client.ReceiveScriptedCorpseRoot(altered);
    assert(client.m_scriptedCorpseRoots.at(key).position.x == 12 && "ordinary prop lease takes precedence");
    client.m_liveProps.clear();
    client.ReceiveScriptedCorpseRoot(altered);
    client.carried = 8;
    client.TickScriptedCorpseRoots(6);
    client.carried = INVALID_ENTITYID;
    client.TickScriptedCorpseRoots(6.1f);
    assert(clientCorpse.writes == 2 && clientCorpse.physics.sleeps == 1 && "starting a carry cancels correction and settle");
    client.RemoveScriptedCorpseBinding(8);
    EmitSpawn(client, spawner, 9);
    assert(!client.ResolveLivePropEntity(key, 8, reason) && "late carry packets cannot remap a removed script corpse");
    ++altered.sequence;
    client.ReceiveScriptedCorpseRoot(altered);
    client.TickScriptedCorpseRoots(7);
    assert(client.m_scriptedCorpseKeys.empty() && unrelated.writes == 0 && !client.m_scriptedCorpseRoots.at(key).receiving);

    ModMain areaOwner(CoopNetworkMode::Client, 44);
    areaOwner.areaAuthority = true;
    IEntity authoredCorpse(12345, "ScriptedCorpse", "ArkHuman");
    authoredCorpse.id = 5;
    entities.entities.emplace(authoredCorpse.id, &authoredCorpse);
    EmitSpawn(areaOwner, spawner, 5);
    areaOwner.NoteScriptedCorpseImpulse(authoredCorpse);
    areaOwner.TickScriptedCorpseRoots(8);
    assert(areaOwner.sent.size() == 1 && areaOwner.sent[0].guid == authoredCorpse.guid);
    assert(areaOwner.sent[0].authorityEpoch == areaOwner.m_areaLeaseEpoch);
    areaOwner.TickScriptedCorpseRoots(14.1f);
    assert(areaOwner.sent.size() == 1 && areaOwner.m_scriptedCorpseRoots.at(authoredCorpse.guid).armed);
    authoredCorpse.physics.root.pos.x = 5;
    areaOwner.TickScriptedCorpseRoots(14.2f);
    assert(areaOwner.sent.size() == 2 && areaOwner.sent.back().px == 5);
    assert((areaOwner.sent.back().flags & CoopProtocol::kLivePropTransformFlagActive) != 0);
    authoredCorpse.physics.root.pos.x = 6;
    areaOwner.TickScriptedCorpseRoots(14.21f);
    assert(areaOwner.sent.size() == 2 && "late motion still respects the send rate");
    authoredCorpse.physics.awake = false;
    areaOwner.TickScriptedCorpseRoots(25);
    assert(areaOwner.sent.size() == 3 && areaOwner.sent.back().px == 6);
    assert(areaOwner.sent.back().flags == CoopProtocol::kLivePropTransformFlagCorpseRoot);
    assert(authoredCorpse.physics.sleeps == 0 && "the authority only reports native rest");

    ModMain successor(CoopNetworkMode::Client, 45);
    IEntity successorCorpse(0, "ArkHuman20", "ArkHuman");
    successorCorpse.id = 10;
    entities.entities.emplace(successorCorpse.id, &successorCorpse);
    EmitSpawn(successor, spawner, successorCorpse.id);
    successor.HandleLivePropTransform(moving);
    successor.TickScriptedCorpseRoots(26);
    assert(successor.sent.empty() && "observer cannot publish before the handoff");
    successorCorpse.physics.root.pos = Vec3(13,20,30);
    successor.areaAuthority = true;
    successor.TickScriptedCorpseRoots(27);
    assert(successor.sent.size() == 1 && successor.sent.back().px == 13 && "new owner publishes its current in-flight root without a second native impulse");
    successorCorpse.physics.awake = false;
    successor.TickScriptedCorpseRoots(28);
    assert(successor.sent.size() == 2 && successor.sent.back().flags == CoopProtocol::kLivePropTransformFlagCorpseRoot);
    successor.areaAuthority = false;
    successor.HandleLivePropTransform(packet);
    successor.areaAuthority = true;
    successor.TickScriptedCorpseRoots(29);
    assert(successor.sent.size() == 2 && "taking ownership of a settled corpse does not restart publication");

    // Antipodal quaternions (-q) represent the same rotation and must not wake/re-send.
    assert(!RotationChangedEnough(Quat(0.6f, 0.8f, 0.0f, 0.0f), Quat(-0.6f, -0.8f, 0.0f, 0.0f), 0.00004f));
    assert(RotationChangedEnough(Quat(0.6f, 0.8f, 0.0f, 0.0f), Quat(0.8f, 0.6f, 0.0f, 0.0f), 0.00004f));

    IEntity nullClassSpawner(0x123456789ac, "NullClassSpawner", nullptr);
    EmitSpawn(areaOwner, nullClassSpawner, 9);
    assert(areaOwner.m_scriptedCorpseKeys.find(9) == areaOwner.m_scriptedCorpseKeys.end());

    ModMain quatHost(CoopNetworkMode::Host, 50), quatClient(CoopNetworkMode::Client, 51);
    IEntity quatHostCorpse(0, "ArkHuman30", "ArkHuman");
    IEntity quatClientCorpse(0, "ArkHuman31", "ArkHuman");
    quatHostCorpse.id = 30;
    quatClientCorpse.id = 31;
    entities.entities.emplace(30, &quatHostCorpse);
    entities.entities.emplace(31, &quatClientCorpse);
    EmitSpawn(quatHost, spawner, 30);
    EmitSpawn(quatClient, spawner, 31);
    quatHost.m_remotePeers.emplace(quatClient.account, ModMain::RemotePeerSession{true, 1, 2, quatClient.m_localLevelName});

    quatHostCorpse.physics.root = {Vec3(4, 5, 6), Quat(0.6f, 0.8f, 0.0f, 0.0f)};
    quatHostCorpse.physics.awake = true;
    quatHost.NoteScriptedCorpseImpulse(quatHostCorpse);
    quatHost.TickScriptedCorpseRoots(30.0f);
    assert(quatHost.sent.size() == 1);
    quatHostCorpse.physics.root.q = Quat(-0.6f, -0.8f, 0.0f, 0.0f);
    quatHost.TickScriptedCorpseRoots(30.1f);
    assert(quatHost.sent.size() == 1 && "antipodal -q while awake must not trigger redundant re-sends");

    quatHostCorpse.physics.awake = false;
    quatHost.TickScriptedCorpseRoots(30.2f);
    assert(quatHost.sent.size() == 2);
    const auto settledQuatPacket = quatHost.sent.back();

    // Zero-length and near-zero quaternions must be rejected before Normalize() and without consuming sequence.
    auto zeroQuat = settledQuatPacket;
    zeroQuat.qw = zeroQuat.qx = zeroQuat.qy = zeroQuat.qz = 0.0f;
    quatClient.ReceiveScriptedCorpseRoot(zeroQuat);
    assert(quatClient.m_livePropSequencesBySource.empty() && !quatClient.m_scriptedCorpseRoots.at(key).receiving);
    auto tinyQuat = settledQuatPacket;
    tinyQuat.qw = 1e-4f;
    tinyQuat.qx = tinyQuat.qy = tinyQuat.qz = 0.0f;
    quatClient.ReceiveScriptedCorpseRoot(tinyQuat);
    assert(quatClient.m_livePropSequencesBySource.empty() && !quatClient.m_scriptedCorpseRoots.at(key).receiving);

    // Observer already at exact antipodal -q of settled root must not wake/write/sleep thrash.
    quatClientCorpse.physics.root = {Vec3(4, 5, 6), Quat(0.6f, 0.8f, 0.0f, 0.0f)};
    quatClientCorpse.physics.awake = false;
    quatClient.ReceiveScriptedCorpseRoot(settledQuatPacket);
    quatClient.TickScriptedCorpseRoots(31.0f);
    assert(quatClientCorpse.writes == 0 && quatClientCorpse.physics.sleeps == 0 &&
        !quatClient.m_scriptedCorpseRoots.at(key).receiving &&
        "antipodal -q on settled observer must not wake or rewrite the corpse");
}
"""
    with tempfile.TemporaryDirectory(prefix="prey-scripted-corpse-root-") as directory:
        test = Path(directory) / "ScriptedCorpseRootTests.cpp"
        test.write_text(fixture)
        binary = test.with_suffix("")
        subprocess.run([
            *shlex.split(os.environ.get("CXX", "c++")), "-std=c++17", "-Wall", "-Wextra", "-Werror",
            "-I", str(source_dir), str(test), "-o", str(binary),
        ], check=True)
        subprocess.run([str(binary)], check=True)
    print("Scripted corpse root: binding, native motion, authority handoff, ordering, carry and removal passed")


if __name__ == "__main__":
    main()
