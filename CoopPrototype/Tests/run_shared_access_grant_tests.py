#!/usr/bin/env python3
"""Exercise cross-area story routing with stubbed engine and transport calls."""

import os
from pathlib import Path
import shlex
import subprocess
import tempfile


def main():
    source_dir = Path(__file__).resolve().parents[1] / "Src"
    source = (source_dir / "ModMain.cpp").read_text()

    def section(start, end):
        first = source.index(start)
        return source[first:source.index(end, first)]

    cargo = section("constexpr char kCargoBayLevel[]", "constexpr uint64_t kWeaverArchetypeId")
    graph = section("bool QueueNativeCargoBayEarlyExit()", "bool FindAuthoredMissionTransitionEdge(")
    access = section("constexpr uint64_t HashCanonicalLevelName(", "bool IsAreaScopedReliablePayload(")
    send = section("bool ModMain::QueueLocalStoryEventForHook(", "std::vector<Vec3> ModMain::GetDoorPlayerPositions(")
    receive = section("void ModMain::HandleStoryEvent(", "    // A remote peer may commit conversation completion")
    broadcast = section("bool ModMain::SendReliablePayloadTo(", "bool ModMain::QueueReliablePayloadToEndpoint(")
    apply = section("    m_applyingRemoteStoryEvent = true;\n    const bool inCargoBay", "\n    if (!applied)")
    envelope = section("    if (!isCrossWorldControlPayload &&\n        !IsCrossAreaStoryPayload", "    {\n")
    relay = section("    const bool crossAreaStory = IsCrossAreaStoryPayload(packet.payloadType", "\n}\n")
    dispatch_start = source.index("void ModMain::HandleReliablePayload(")
    dispatch_start = source.index("    case CoopProtocol::PacketType::StoryEvent:", dispatch_start)
    dispatch = source[dispatch_start:source.index("    case CoopProtocol::PacketType::AreaObjectEvent:", dispatch_start)]
    flush = section("    if (!m_pendingAreaStoryEvents.empty()", "    TickReceivePackets(")
    fixture = r"""
#include "CoopProtocol.h"
#include <algorithm>
#include <cassert>
#include <cstring>
#include <set>
#include <string>
#include <string_view>
#include <tuple>
#include <utility>
#include <vector>

using CoopProtocol::PacketType;
using CoopProtocol::StoryEventPacket;
enum class CoopNetworkMode { Off, Host, Client };
enum class EArkObjectiveTaskState { ACTIVE = 1, COMPLETED = 2, FAILED = 3 };
enum class EArkObjectiveState { COMPLETED = 2 };
struct ArkObjectiveComponent { EArkObjectiveTaskState taskState = EArkObjectiveTaskState::ACTIVE; };
constexpr int kInvalidNetworkSocket = -1;
bool gameReady = true;
bool IsGameReady() { return gameReady; }
void LogCoop(const std::string&) {}
std::string StatusToken(const std::string& value) { return value; }
bool IsKnownSameLevel(const std::string& a, const std::string& b) { return a == b; }
template<class Callback>
bool TryGuardedVoidCall(const char*, Callback callback, void*)
{
    callback();
    return true;
}
bool TryReadStoryTaskState(const ArkObjectiveComponent* objectives, uint64_t, int& state, const char*, void*)
{
    state = static_cast<int>(objectives->taskState);
    return true;
}
""" + cargo + r"""
using EntityId = int;
constexpr EntityId INVALID_ENTITYID = 0;
constexpr int ENTITY_PROXY_FLOWGRAPH = 1;
struct IFlowEdgeIterator
{
    struct Edge { int fromNodeId; int toNodeId; int toPortId; };
    const std::vector<Edge> edges{{1, 21, 0}, {2, 22, 0}, {2, 23, 3}, {2, 24, 4}};
    size_t index = 0;
    bool Next(Edge& edge)
    {
        if (index == edges.size())
            return false;
        edge = edges[index++];
        return true;
    }
};
struct SFlowAddress
{
    int nodeId, portId;
    bool output;
    SFlowAddress(int node, int port, bool isOutput) : nodeId(node), portId(port), output(isOutput) {}
};
struct SFlowSystemVoid {};
struct IFlowGraph
{
    IFlowEdgeIterator iterator;
    std::vector<SFlowAddress> activations;
    IFlowEdgeIterator* CreateEdgeIterator() { iterator.index = 0; return &iterator; }
    EntityId GetEntityId(int node) const { return node + 5; }
    const char* GetNodeTypeName(int node) const
    {
        return node == 22 ? "Mission:LoadNextLevel" : "Ark:Objectives:GetTaskState";
    }
    void ActivatePort(SFlowAddress address, SFlowSystemVoid) { activations.push_back(address); }
};
bool FlowInputMatches(IFlowGraph&, int node, const char* port, const std::string& value)
{
    return node != 23 && std::string(port) == "task_Task" && value == std::to_string(kCargoBayEliminateTyphonTask);
}
struct IEntityFlowGraphProxy
{
    IFlowGraph* graph = nullptr;
    IFlowGraph* GetFlowGraph() { return graph; }
    IEntityFlowGraphProxy* GetProxy(int type) { return type == ENTITY_PROXY_FLOWGRAPH ? this : nullptr; }
};
IFlowGraph cargoGraph;
struct ArkLevelTransitionDoor
{
    bool inaccessible = true;
    bool locked = true;
    int refreshes = 0;
    void SetInaccessible(bool value) { inaccessible = value; ++refreshes; }
} lifeSupportDoor;
struct EntitySystem
{
    IEntityFlowGraphProxy proxy{&cargoGraph};
    IEntityFlowGraphProxy liftEntity;
    EntityId FindEntityByGuid(uint64_t guid)
    {
        return guid == kCargoBayLifeSupportDoor ? 7 : guid == kCargoBayTransitionsGraph ? 8 : guid == kLifeSupportLobbyDoorGuid ? 9 : 0;
    }
    IEntityFlowGraphProxy* GetEntity(EntityId id) { return id == 8 ? &proxy : id == 9 ? &liftEntity : nullptr; }
} entities;
struct GameEnvironment { EntitySystem* pEntitySystem; } environment{&entities};
GameEnvironment* gEnv = &environment;
""" + graph + r"""

struct RemotePeerSession
{
    uint32_t address;
    uint16_t port;
    uint32_t worldEpoch;
    bool sessionReady;
    uint32_t sessionFlags = 0;
    uint64_t accountToken = 0;
    std::string levelName;
};

struct ModMain
{
    CoopNetworkMode m_networkMode = CoopNetworkMode::Client;
    int m_socket = 1;
    bool m_hasRemoteEndpoint = true;
    bool m_applyingRemoteStoryEvent = false;
    bool m_remoteMainLiftPresentationActive = false;
    bool m_saveLoadGuardActive = false;
    bool m_pendingPostLoadResync = false;
    bool m_arkLevelTransitionLoadActive = false;
    bool applySucceeds = true;
    bool sameAreaReady = false;
    uint16_t m_remotePort = 1;
    uint32_t m_remoteAddress = 1;
    uint32_t m_localWorldEpoch = 6;
    uint32_t m_cargoBayExitReplayEpoch = 0;
    uint64_t m_localLevelId = 0;
    uint64_t m_pendingArkTransitionLocationId = 0;
    std::string m_localLevelName;
    uint64_t save = 100;
    uint32_t m_storyRevision = 0;
    uint32_t m_reentrantStoryEventSkips = 0;
    uint32_t m_storyEventFailures = 0;
    uint32_t m_receivedStoryEventPackets = 0;
    uint32_t m_droppedStoryEventPackets = 0;
    uint32_t m_duplicateStoryEventPackets = 0;
    uint32_t m_enemyAuthorityCandidateRouteSends = 0;
    uint64_t m_lastStoryEventId = 0;
    std::string m_lastStoryEvent;
    std::set<uint64_t> m_appliedStoryEventIds;
    std::vector<StoryEventPacket> m_pendingAreaStoryEvents;
    std::vector<StoryEventPacket> sent;
    std::vector<StoryEventPacket> nativeApply;
    std::vector<std::pair<int, RemotePeerSession>> m_remotePeers;
    std::vector<uint32_t> queuedAddresses;
    ArkObjectiveComponent objectives;
    struct { void RecordStoryCommit(bool, const std::string&) {} } m_coverageDiscovery;

    bool IsReplayingRemoteDialogue() const { return false; }
    bool IsClientAreaAuthorityActive() const { return false; }
    bool IsSessionGameplayReady() const { return sameAreaReady; }
    uint64_t CurrentHostSaveKeyHash() const { return save; }
    uint64_t GetLocalAccountToken() const { return 42; }
    ArkObjectiveComponent* GetStoryObjectiveComponent() { return &objectives; }
    ArkLevelTransitionDoor* QueryLevelTransitionDoor(IEntityFlowGraphProxy& entity) const
    {
        return &entity == &entities.liftEntity ? &lifeSupportDoor : nullptr;
    }
    bool ApplyStoryEventMutation(const StoryEventPacket& packet, std::string& detail)
    {
        assert(m_applyingRemoteStoryEvent);
        if (!applySucceeds)
            return false;
        nativeApply.push_back(packet);
        detail = "applied_story";
        return true;
    }
    bool BuildStoryEventPacket(StoryEventPacket& p, uint16_t kind, uint64_t id, int32_t count,
        uint16_t flags, const char*, const char* text)
    {
        p.eventKind = kind;
        p.targetId = id;
        p.count = count;
        p.flags = flags;
        p.worldEpoch = m_localWorldEpoch;
        p.levelId = m_localLevelId;
        p.hostSaveKeyHash = save;
        p.sourcePeerHash = GetLocalAccountToken();
        p.eventId = sent.size() + 1;
        if (text)
            std::strcpy(p.textValue, text);
        return true;
    }
    bool SendStoryEventTo(const StoryEventPacket& p, uint32_t, uint16_t, const char*)
    {
        sent.push_back(p);
        return true;
    }
    bool QueueReliablePayloadToEndpoint(uint16_t, const void*, uint16_t, uint32_t address, uint16_t,
        uint64_t, const char*)
    {
        queuedAddresses.push_back(address);
        return true;
    }
    bool QueueLocalStoryEventForHook(uint16_t, uint64_t, int32_t, uint16_t, const char*,
        const char* = nullptr, uint64_t = 0, uint64_t = 0, uint16_t = 0, int32_t = 0);
    bool SendReliablePayloadTo(uint16_t, const void*, uint16_t, uint32_t, uint16_t, const char*);
    void HandleStoryEvent(const StoryEventPacket&);
    void DispatchStoryEvent(PacketType, const uint8_t*, uint16_t);
    bool RetireDuringLoad(const CoopProtocol::ReliableEnvelopePacket&) const;
    void RelaySharedAccessGrant(const CoopProtocol::ReliableEnvelopePacket&, const RemotePeerSession&);
    void FlushSharedAccessGrants();
};
""" + access + send + broadcast + receive + r"""
    std::string detail;
""" + apply + r"""
    if (applied)
        m_appliedStoryEventIds.insert(packet.eventId);
}

void ModMain::DispatchStoryEvent(PacketType type, const uint8_t* payload, uint16_t payloadSize)
{
    switch (type)
    {
""" + dispatch + r"""
    default:
        assert(false);
    }
}

bool ModMain::RetireDuringLoad(const CoopProtocol::ReliableEnvelopePacket& packet) const
{
    const bool isCrossWorldControlPayload = false;
    const bool sharedDropServiceReceiveReady = false;
    const bool isEnemyReplicationPayload = false;
    const bool enemyReplicationReceiveReady = false;
    const bool sharedDropReplayReceiveReady = false;
    const bool m_loadControlNetworkPumpActive = true;
""" + envelope + r"""
        return true;
    return false;
}

void ModMain::RelaySharedAccessGrant(const CoopProtocol::ReliableEnvelopePacket& packet, const RemotePeerSession& sender)
{
    const auto* sourcePeer = &sender;
    const auto fromAddress = sender.address;
    const auto fromPort = sender.port;
    const uint64_t targetAccountToken = 0;
    const bool areaScoped = false;
    const bool remoteEnemyAuthorityCandidate = false;
""" + relay + r"""
}

void ModMain::FlushSharedAccessGrants()
{
    if (m_saveLoadGuardActive || m_arkLevelTransitionLoadActive)
        return;
""" + flush + r"""
}

int main()
{
    using namespace CoopProtocol;
    constexpr auto wireKind = static_cast<uint16_t>(PacketType::StoryEvent);
    constexpr uint64_t exterior = 11;
    constexpr uint64_t labs = 22;
    const std::tuple<uint16_t, uint64_t, const char*> grants[] = {
        {kStoryEventGrantKeycard, 844024417264850262ULL, ""},
        {kStoryEventGrantKeycode, 761057047999439940ULL, "0197"},
        {kStoryEventRosterPassword, 761057047963313144ULL, ""},
    };

    for (const auto& [kind, id, code] : grants)
    {
        ModMain source;
        source.m_localLevelId = exterior;
        ModMain observer;
        observer.m_networkMode = CoopNetworkMode::Host;
        observer.m_localLevelId = labs;

        assert(source.QueueLocalStoryEventForHook(kind, id, 1, 0, "native", code));
        const auto packet = source.sent.back();
        assert(IsCrossAreaStoryPayload(wireKind, &packet, sizeof(packet)));
        assert(!IsCrossAreaStoryPayload(wireKind, &packet, sizeof(packet) - 1));
        observer.save = 101; // A quicksave does not replace the live world.
        const auto* payload = reinterpret_cast<const uint8_t*>(&packet);
        observer.DispatchStoryEvent(PacketType::StoryEvent, payload, sizeof(packet));
        assert(observer.nativeApply.size() == 1);
        assert(observer.nativeApply.front().targetId == id);
        assert(std::string(observer.nativeApply.front().textValue) == code);
        observer.HandleStoryEvent(packet);
        assert(observer.nativeApply.size() == 1);

        const RemotePeerSession sender{11, 1, 6, false, 0, 1, "exterior"};
        observer.m_remotePeers = {{2, {12, 1, 6, false, 0, 2, "lobby"}}, {3, {34, 1, 5, true, 0, 3, "labs"}}};
        assert(observer.SendReliablePayloadTo(wireKind, &packet, sizeof(packet), 1, 1, "send"));
        assert(observer.queuedAddresses == std::vector<uint32_t>{12});

        auto later = packet;
        ++later.eventId;
        ReliableEnvelopePacket envelope;
        envelope.payloadType = wireKind;
        envelope.payloadSize = sizeof(later);
        std::memcpy(envelope.payload, &later, sizeof(later));
        assert(!observer.RetireDuringLoad(envelope));
        observer.queuedAddresses.clear();
        observer.m_remotePeers.push_back({1, sender});
        observer.RelaySharedAccessGrant(envelope, sender);
        assert(observer.queuedAddresses == std::vector<uint32_t>{12});
        observer.m_arkLevelTransitionLoadActive = true;
        observer.m_saveLoadGuardActive = true;
        observer.m_pendingPostLoadResync = true;
        observer.DispatchStoryEvent(PacketType::StoryEvent, envelope.payload, envelope.payloadSize);
        assert(observer.m_lastStoryEvent == "deferred_access_grant_during_area_load");
        observer.FlushSharedAccessGrants();
        assert(observer.m_pendingAreaStoryEvents.size() == 1 && observer.nativeApply.size() == 1);
        observer.m_arkLevelTransitionLoadActive = false;
        observer.m_saveLoadGuardActive = false;
        observer.FlushSharedAccessGrants();
        assert(observer.m_pendingAreaStoryEvents.size() == 1 && observer.nativeApply.size() == 1);
        observer.m_pendingPostLoadResync = false;
        gameReady = false;
        observer.FlushSharedAccessGrants();
        assert(observer.m_pendingAreaStoryEvents.size() == 1 && observer.nativeApply.size() == 1);
        gameReady = true;
        observer.FlushSharedAccessGrants();
        assert(observer.m_pendingAreaStoryEvents.empty() && observer.nativeApply.size() == 2);

        ++later.eventId;
        observer.m_saveLoadGuardActive = true;
        observer.HandleStoryEvent(later);
        assert(observer.m_pendingAreaStoryEvents.empty() && observer.nativeApply.size() == 2);
        assert(observer.m_lastStoryEvent == "drop_access_grant_during_save_load");
        observer.m_saveLoadGuardActive = false;
        ++observer.m_localWorldEpoch;
        observer.HandleStoryEvent(later); // Event from an old world after rewind.
        assert(observer.nativeApply.size() == 2);

        source.m_saveLoadGuardActive = true;
        assert(!source.QueueLocalStoryEventForHook(kind, id, 1, 0, "save restore"));
        source.m_saveLoadGuardActive = false;
        source.m_pendingPostLoadResync = true;
        assert(!source.QueueLocalStoryEventForHook(kind, id, 1, 0, "save restore"));
        source.m_arkLevelTransitionLoadActive = true;
        assert(source.QueueLocalStoryEventForHook(kind, id, 1, 0, "native area travel"));
        source.m_applyingRemoteStoryEvent = true;
        assert(!source.QueueLocalStoryEventForHook(kind, id, 1, 0, "remote replay"));
    }

    ModMain mod;
    for (const auto kind : {kStoryEventGrantFabricationPlan, kStoryEventRosterDiscovered,
            kStoryEventRosterKilled, kStoryEventUtilityHidden, kStoryEventTaskActivated})
        assert(!mod.QueueLocalStoryEventForHook(kind, 123, 1, 0, "unrelated story action"));
    mod.sameAreaReady = true;
    assert(mod.QueueLocalStoryEventForHook(kStoryEventGrantFabricationPlan, 123, 1, 0, "same area"));
    const auto unrelated = mod.sent.back();
    assert(!IsCrossAreaStoryPayload(wireKind, &unrelated, sizeof(unrelated)));
    ReliableEnvelopePacket unrelatedEnvelope;
    unrelatedEnvelope.payloadType = wireKind;
    unrelatedEnvelope.payloadSize = sizeof(unrelated);
    std::memcpy(unrelatedEnvelope.payload, &unrelated, sizeof(unrelated));
    assert(mod.RetireDuringLoad(unrelatedEnvelope));

    ModMain departing;
    departing.m_localLevelId = HashCanonicalLevelName(kCargoBayLevel);
    const auto failed = static_cast<int32_t>(EArkObjectiveTaskState::FAILED);
    const auto completed = static_cast<int32_t>(EArkObjectiveState::COMPLETED);
    assert(!departing.QueueLocalStoryEventForHook(kStoryEventTaskFailed, kCargoBayEliminateTyphonTask, failed, 0, "not traveling"));
    departing.m_arkLevelTransitionLoadActive = true;
    departing.m_pendingArkTransitionLocationId = 1;
    assert(!departing.QueueLocalStoryEventForHook(kStoryEventTaskFailed, kCargoBayEliminateTyphonTask, failed, 0, "other door"));
    departing.m_pendingArkTransitionLocationId = kLifeSupportLocation;
    assert(!departing.QueueLocalStoryEventForHook(kStoryEventTaskCompleted, kCargoBayEliminateTyphonTask, 2, 0, "normal defense"));
    assert(departing.QueueLocalStoryEventForHook(kStoryEventTaskFailed, kCargoBayEliminateTyphonTask, failed, 0, "Life Support departure"));
    assert(departing.QueueLocalStoryEventForHook(kStoryEventObjectiveCompleted, kCargoBayShippingObjective, completed, 0, "Life Support departure"));
    assert(departing.QueueLocalStoryEventForHook(kStoryEventObjectiveDescription, kCargoBayEarlyExitDescription, 1, 0, "Life Support departure"));
    for (const auto& packet : departing.sent)
        assert(IsCrossAreaStoryPayload(wireKind, &packet, sizeof(packet)));

    auto packet = departing.sent.front();
    packet.flags = 0;
    assert(!IsCrossAreaStoryEvent(packet));
    packet.flags = kStoryEventFlagCargoBayEarlyExit;
    packet.levelId = exterior;
    assert(!IsCrossAreaStoryEvent(packet));
    packet = departing.sent.front();
    packet.count = 0;
    assert(!IsCrossAreaStoryEvent(packet));
    packet = departing.sent.front();
    packet.targetId = 1;
    assert(!IsCrossAreaStoryEvent(packet));

    ModMain staying;
    staying.m_localLevelName = kCargoBayLevel;
    staying.m_localLevelId = departing.m_localLevelId;
    staying.save = departing.save + 1; // Live quicksave mismatch, not a loaded timeline.
    for (const auto& event : departing.sent)
        staying.HandleStoryEvent(event);
    staying.HandleStoryEvent(departing.sent.front());
    assert(cargoGraph.activations.size() == 1 && staying.nativeApply.empty());
    const auto& address = cargoGraph.activations.front();
    assert(address.nodeId == 24 && address.portId == 4 && !address.output);
    assert(!staying.QueueLocalStoryEventForHook(kStoryEventTaskFailed, kCargoBayEliminateTyphonTask, failed, 0, "native replay echo"));

    const RemotePeerSession sender{11, 1, 6, false, 0, 1, "cargobay"};
    staying.m_networkMode = CoopNetworkMode::Host;
    staying.m_remotePeers = {{2, {12, 1, 6, false, 0, 2, "lobby"}}, {3, {34, 1, 5, true, 0, 3, "labs"}}};
    const auto& departure = departing.sent.front();
    assert(staying.SendReliablePayloadTo(wireKind, &departure, sizeof(departure), 1, 1, "send"));
    assert(staying.queuedAddresses == std::vector<uint32_t>{12});
    ReliableEnvelopePacket departureEnvelope;
    departureEnvelope.payloadType = wireKind;
    departureEnvelope.payloadSize = sizeof(departure);
    std::memcpy(departureEnvelope.payload, &departure, sizeof(departure));
    assert(!staying.RetireDuringLoad(departureEnvelope));
    staying.queuedAddresses.clear();
    staying.m_remotePeers.push_back({1, sender});
    staying.RelaySharedAccessGrant(departureEnvelope, sender);
    assert(staying.queuedAddresses == std::vector<uint32_t>{12});

    ModMain elsewhere;
    elsewhere.m_arkLevelTransitionLoadActive = true;
    for (const auto& event : departing.sent)
        elsewhere.HandleStoryEvent(event);
    assert(elsewhere.nativeApply.empty() && elsewhere.m_pendingAreaStoryEvents.size() == 3);
    elsewhere.m_arkLevelTransitionLoadActive = false;
    elsewhere.FlushSharedAccessGrants();
    assert(elsewhere.nativeApply.size() == 3 && cargoGraph.activations.size() == 1);

    ModMain fallback;
    fallback.m_localLevelName = kCargoBayLevel;
    entities.proxy.graph = nullptr;
    fallback.HandleStoryEvent(departing.sent.front());
    assert(fallback.nativeApply.size() == 1 && cargoGraph.activations.size() == 1);
    ModMain defenseWon;
    defenseWon.m_localLevelName = kCargoBayLevel;
    defenseWon.objectives.taskState = EArkObjectiveTaskState::COMPLETED;
    entities.proxy.graph = &cargoGraph;
    defenseWon.HandleStoryEvent(departing.sent.front());
    assert(cargoGraph.activations.size() == 1);

    ModMain rewind;
    rewind.m_localLevelName = kCargoBayLevel;
    rewind.m_saveLoadGuardActive = true;
    rewind.HandleStoryEvent(departing.sent.front());
    assert(rewind.nativeApply.empty() && rewind.m_pendingAreaStoryEvents.empty());
    rewind.m_saveLoadGuardActive = false;
    ++rewind.m_localWorldEpoch;
    rewind.HandleStoryEvent(departing.sent.front());
    assert(rewind.nativeApply.empty() && cargoGraph.activations.size() == 1);

    const std::tuple<uint16_t, uint64_t, int32_t> completion[] = {
        {kStoryEventGlobalBool, kDeepStorageLockdownToken, 0},
        {kStoryEventGlobalBool, kPowerPlantRebootedToken, 1},
        {kStoryEventGlobalBool, kReactorRebootedToken, 1},
        {kStoryEventTaskCompleted, kCompleteReactorSequenceTask, 2},
        {kStoryEventTaskCompleted, kRebootPlantTask, 2},
        {kStoryEventObjectiveCompleted, kRebootObjective, completed},
        {kStoryEventObjectiveDescription, kRebootCompletionDescription, 1},
    };
    for (bool hostReboots : {false, true})
    {
        ModMain powerPlant;
        powerPlant.m_networkMode = hostReboots ? CoopNetworkMode::Host : CoopNetworkMode::Client;
        powerPlant.m_localLevelId = HashCanonicalLevelName(kPowerPlantLevel);
        assert(!powerPlant.QueueLocalStoryEventForHook(kStoryEventGlobalBool, kDeepStorageLockdownToken, 1, 0, "lockdown starts"));
        assert(!powerPlant.QueueLocalStoryEventForHook(kStoryEventGlobalBool, 123, 1, 0, "unrelated breaker"));
        assert(!powerPlant.QueueLocalStoryEventForHook(kStoryEventTaskActivated, kRebootPlantTask, 1, 0, "reboot begins"));
        for (const auto& [kind, id, value] : completion)
            assert(powerPlant.QueueLocalStoryEventForHook(kind, id, value, 0, "native reboot completion"));

        ModMain lifeSupport;
        lifeSupport.m_networkMode = hostReboots ? CoopNetworkMode::Client : CoopNetworkMode::Host;
        lifeSupport.m_localLevelName = kLifeSupportLevel;
        lifeSupport.m_arkLevelTransitionLoadActive = true;
        lifeSupport.m_saveLoadGuardActive = true;
        lifeSupport.m_pendingPostLoadResync = true;
        lifeSupport.save += 1;
        lifeSupportDoor = {};
        for (const auto& event : powerPlant.sent)
        {
            ReliableEnvelopePacket envelope;
            envelope.payloadType = wireKind;
            envelope.payloadSize = sizeof(event);
            std::memcpy(envelope.payload, &event, sizeof(event));
            assert(!lifeSupport.RetireDuringLoad(envelope));
            lifeSupport.DispatchStoryEvent(PacketType::StoryEvent, envelope.payload, envelope.payloadSize);
            assert(lifeSupport.m_lastStoryEvent == "deferred_reactor_completion_during_area_load");
        }
        assert(lifeSupport.m_pendingAreaStoryEvents.size() == 7);
        assert(lifeSupport.nativeApply.empty() && lifeSupportDoor.inaccessible && lifeSupportDoor.refreshes == 0);

        lifeSupport.m_arkLevelTransitionLoadActive = false;
        lifeSupport.m_saveLoadGuardActive = false;
        lifeSupport.FlushSharedAccessGrants();
        assert(lifeSupport.nativeApply.empty() && lifeSupportDoor.inaccessible);
        lifeSupport.m_pendingPostLoadResync = false;
        lifeSupport.FlushSharedAccessGrants();
        assert(lifeSupport.m_pendingAreaStoryEvents.empty() && lifeSupport.nativeApply.size() == 7);
        assert(!lifeSupportDoor.inaccessible && lifeSupportDoor.locked && lifeSupportDoor.refreshes == 1);
        for (size_t i = 0; i < powerPlant.sent.size(); ++i)
        {
            assert(lifeSupport.nativeApply[i].eventId == powerPlant.sent[i].eventId);
            lifeSupport.HandleStoryEvent(powerPlant.sent[i]);
        }
        assert(lifeSupport.nativeApply.size() == 7 && lifeSupportDoor.refreshes == 1);

        ModMain unrelatedArea;
        unrelatedArea.HandleStoryEvent(powerPlant.sent.front());
        assert(unrelatedArea.nativeApply.size() == 1 && lifeSupportDoor.refreshes == 1);

        ModMain olderSave;
        olderSave.m_localLevelName = kLifeSupportLevel;
        olderSave.m_saveLoadGuardActive = true;
        olderSave.HandleStoryEvent(powerPlant.sent.front());
        assert(olderSave.m_lastStoryEvent == "drop_reactor_completion_during_save_load");
        olderSave.m_saveLoadGuardActive = false;
        ++olderSave.m_localWorldEpoch;
        olderSave.HandleStoryEvent(powerPlant.sent.front());
        assert(olderSave.nativeApply.empty() && olderSave.m_pendingAreaStoryEvents.empty() && lifeSupportDoor.refreshes == 1);

        ModMain ready;
        ready.m_localLevelName = kLifeSupportLevel;
        lifeSupportDoor = {};
        ready.applySucceeds = false;
        ready.HandleStoryEvent(powerPlant.sent.front());
        assert(lifeSupportDoor.inaccessible && lifeSupportDoor.refreshes == 0);
        ready.applySucceeds = true;
        ready.HandleStoryEvent(powerPlant.sent.front());
        assert(!lifeSupportDoor.inaccessible && lifeSupportDoor.locked && lifeSupportDoor.refreshes == 1);

        powerPlant.m_saveLoadGuardActive = true;
        assert(!powerPlant.QueueLocalStoryEventForHook(kStoryEventGlobalBool, kDeepStorageLockdownToken, 0, 0, "restored token"));
        powerPlant.m_saveLoadGuardActive = false;
        powerPlant.m_localLevelId = HashCanonicalLevelName(kLifeSupportLevel);
        assert(!powerPlant.QueueLocalStoryEventForHook(kStoryEventGlobalBool, kDeepStorageLockdownToken, 0, 0, "wrong source area"));
    }

    constexpr uint64_t findRegulator = 844024417276246077ULL;
    constexpr uint64_t installRegulator = 844024417276408230ULL;
    const auto taskCompleted = static_cast<int32_t>(EArkObjectiveTaskState::COMPLETED);
    const auto taskActive = static_cast<int32_t>(EArkObjectiveTaskState::ACTIVE);
    ModMain pickingUp;
    pickingUp.m_localLevelId = HashCanonicalLevelName("campaign/executive/arboretum");
    assert(!pickingUp.QueueLocalStoryEventForHook(kStoryEventTaskActivated, findRegulator, taskActive, 0, "find begins"));
    assert(!pickingUp.QueueLocalStoryEventForHook(kStoryEventTaskCompleted, installRegulator, taskCompleted, 0, "install complete"));
    assert(!pickingUp.QueueLocalStoryEventForHook(kStoryEventTaskCompleted, 123, taskCompleted, 0, "unrelated task"));
    assert(pickingUp.QueueLocalStoryEventForHook(kStoryEventTaskCompleted, findRegulator, taskCompleted, 0, "regulator pickup"));
    assert(pickingUp.QueueLocalStoryEventForHook(kStoryEventTaskActivated, installRegulator, taskActive, 0, "regulator pickup"));

    ModMain waitingInCrewQuarters;
    waitingInCrewQuarters.m_networkMode = CoopNetworkMode::Host;
    waitingInCrewQuarters.m_localLevelId = HashCanonicalLevelName("campaign/executive/crewfacilities");
    waitingInCrewQuarters.save = pickingUp.save + 1;
    for (const auto& event : pickingUp.sent)
    {
        assert(IsCrossAreaStoryPayload(wireKind, &event, sizeof(event)));
        waitingInCrewQuarters.HandleStoryEvent(event);
        waitingInCrewQuarters.HandleStoryEvent(event);
    }
    assert(waitingInCrewQuarters.nativeApply.size() == 2);
    assert(waitingInCrewQuarters.nativeApply[0].targetId == findRegulator);
    assert(waitingInCrewQuarters.nativeApply[1].targetId == installRegulator);

    ModMain travelingToCrewQuarters;
    travelingToCrewQuarters.m_arkLevelTransitionLoadActive = true;
    for (const auto& event : pickingUp.sent)
        travelingToCrewQuarters.HandleStoryEvent(event);
    assert(travelingToCrewQuarters.nativeApply.empty() && travelingToCrewQuarters.m_pendingAreaStoryEvents.size() == 2);
    travelingToCrewQuarters.m_arkLevelTransitionLoadActive = false;
    travelingToCrewQuarters.FlushSharedAccessGrants();
    assert(travelingToCrewQuarters.nativeApply.size() == 2 && travelingToCrewQuarters.m_pendingAreaStoryEvents.empty());

    ++waitingInCrewQuarters.m_localWorldEpoch;
    auto oldPickup = pickingUp.sent.front();
    ++oldPickup.eventId;
    waitingInCrewQuarters.HandleStoryEvent(oldPickup);
    assert(waitingInCrewQuarters.nativeApply.size() == 2);
    pickingUp.m_saveLoadGuardActive = true;
    assert(!pickingUp.QueueLocalStoryEventForHook(kStoryEventTaskCompleted, findRegulator, taskCompleted, 0, "restore"));
    pickingUp.m_saveLoadGuardActive = false;
    pickingUp.m_localLevelId = waitingInCrewQuarters.m_localLevelId;
    assert(!pickingUp.QueueLocalStoryEventForHook(kStoryEventTaskCompleted, findRegulator, taskCompleted, 0, "other area"));
}
"""
    with tempfile.TemporaryDirectory(prefix="prey-shared-access-grants-") as directory:
        test = Path(directory) / "SharedAccessGrantTests.cpp"
        test.write_text(fixture)
        binary = test.with_suffix("")
        subprocess.run([
            *shlex.split(os.environ.get("CXX", "c++")), "-std=c++17", "-Wall", "-Wextra", "-Werror",
            "-I", str(source_dir), str(test), "-o", str(binary),
        ], check=True)
        subprocess.run([str(binary)], check=True)
    print("Cross-area story: credentials, Cargo Bay exit, reactor completion and Cook regulator pickup passed")


if __name__ == "__main__":
    main()
