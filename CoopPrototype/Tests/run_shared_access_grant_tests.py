#!/usr/bin/env python3
"""Exercise travel-safe story routing with stubbed engine and transport calls."""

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

    graph = section("bool QueueNativeCargoBayEarlyExit()", "bool FindAuthoredMissionTransitionEdge(")
    apply = section("    m_applyingRemoteStoryEvent = true;\n    const bool inCargoBay", "\n    if (!applied)")
    cargo_ids = section("constexpr char kCargoBayLevel[]", "constexpr uint64_t kCoopMainLiftOutageRemoteEventId")
    access = section("bool IsSharedAccessGrant(", "bool IsAreaScopedReliablePayload(")
    coalescing = section("bool IsSupersedableStoryPacket(", "ReliableSemanticKey BuildReliableSemanticKey(")
    send = section("bool ModMain::QueueLocalStoryEventForHook(", "std::vector<Vec3> ModMain::GetDoorPlayerPositions(")
    receive = section("void ModMain::HandleStoryEvent(", "    // A remote peer may commit conversation completion")
    broadcast = section("bool ModMain::SendReliablePayloadTo(", "bool ModMain::QueueReliablePayloadToEndpoint(")
    envelope = section("    if (!isCrossWorldControlPayload &&\n        !IsTravelSafeStoryPayload", "    {\n")
    relay = section("    const bool travelSafeStory = IsTravelSafeStoryPayload(packet.payloadType", "\n}\n")
    dispatch_start = source.index("void ModMain::HandleReliablePayload(")
    dispatch_start = source.index("    case CoopProtocol::PacketType::StoryEvent:", dispatch_start)
    dispatch = source[dispatch_start:source.index("    case CoopProtocol::PacketType::AreaObjectEvent:", dispatch_start)]
    refresh_doors = section("size_t ModMain::RefreshLockdownTransitionDoorsAfterReboot()", "bool ShouldSkipCookRegulatorStoryEvent(")
    cook_guard = section("bool ShouldSkipCookRegulatorStoryEvent(", "void ModMain::FlushPendingStoryEvents()")
    flush = section("void ModMain::FlushPendingStoryEvents()", "void ModMain::HandleStoryEvent(")
    fixture = r"""
#include "CoopProtocol.h"
#include <algorithm>
#include <cassert>
#include <cstring>
#include <map>
#include <set>
#include <string>
#include <string_view>
#include <tuple>
#include <utility>
#include <vector>

using CoopProtocol::PacketType;
using CoopProtocol::StoryEventPacket;
enum class CoopNetworkMode { Off, Host, Client };
enum class EArkObjectiveTaskState { ACTIVE = 0, INACTIVE = 1, COMPLETED = 2, FAILED = 3 };
enum class EArkObjectiveState { UNASSIGNED = 0, ASSIGNED = 1, COMPLETED = 2, FAILED = 3, CANCELLED = 4 };
struct ArkObjectiveComponent
{
    EArkObjectiveTaskState taskState = EArkObjectiveTaskState::ACTIVE;
    std::map<uint64_t, EArkObjectiveState> objectiveStates;
    std::map<uint64_t, EArkObjectiveTaskState> taskStates;
};
constexpr int kInvalidNetworkSocket = -1;
bool gameReady = true;
bool failGuardedCalls = false;
bool IsGameReady() { return gameReady; }
void LogCoop(const std::string&) {}
std::string StatusToken(const std::string& value) { return value; }
bool IsKnownSameLevel(const std::string& a, const std::string& b) { return a == b; }
bool IsLikelyRuntimeCppObject(const void* ptr, size_t = sizeof(void*)) { return ptr != nullptr; }
template <typename T, typename Func>
bool TryGuardedCall(const char*, Func&& func, T& outValue, std::string* = nullptr)
{
    if (failGuardedCalls)
        return false;
    outValue = func();
    return true;
}
template <typename Func>
bool TryGuardedVoidCall(const char*, Func&& func, std::string* = nullptr)
{
    if (failGuardedCalls)
        return false;
    func();
    return true;
}
template <typename T>
bool TryReadRuntimeValue(const T* ptr, T& outValue)
{
    if (!ptr || failGuardedCalls)
        return false;
    outValue = *ptr;
    return true;
}
bool TryReadStoryObjectiveState(const ArkObjectiveComponent* objectives, int64_t objectiveId, int& state, const char*, void*)
{
    if (!objectives || failGuardedCalls)
        return false;
    const auto it = objectives->objectiveStates.find(static_cast<uint64_t>(objectiveId));
    state = static_cast<int>(it != objectives->objectiveStates.end() ? it->second : EArkObjectiveState::UNASSIGNED);
    return true;
}
bool TryReadStoryTaskState(const ArkObjectiveComponent* objectives, int64_t taskId, int& state, const char*, void*)
{
    if (!objectives || failGuardedCalls)
        return false;
    const auto it = objectives->taskStates.find(static_cast<uint64_t>(taskId));
    state = static_cast<int>(it != objectives->taskStates.end() ? it->second : objectives->taskState);
    return true;
}
""" + cargo_ids + access + cook_guard + r"""
using EntityId = int;
constexpr EntityId INVALID_ENTITYID = 0;
constexpr int ENTITY_PROXY_FLOWGRAPH = 1;
struct SOutputPortConfig { const char* name; };
struct SFlowNodeConfig { const SOutputPortConfig* pOutputPorts = nullptr; };
struct IFlowEdgeIterator
{
    struct Edge { uint16_t fromNodeId; uint8_t fromPortId; uint16_t toNodeId; uint8_t toPortId; };
    const std::vector<Edge> edges{{1, 1, 21, 0}, {2, 1, 22, 0}, {2, 1, 23, 3}, {2, 0, 25, 2}, {2, 1, 24, 4}};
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
    int nodeId = 0, portId = 0;
    bool output = false;
    SFlowAddress() = default;
    SFlowAddress(int node, int port, bool isOutput) : nodeId(node), portId(port), output(isOutput) {}
};
struct SFlowSystemVoid {};
struct IFlowGraph
{
    static constexpr SOutputPortConfig kDoorOutputs[] = {{"Cancelled"}, {"Confirmed"}, {nullptr}};
    const SOutputPortConfig* doorOutputs = kDoorOutputs;
    IFlowEdgeIterator iterator;
    std::vector<SFlowAddress> activations;
    IFlowEdgeIterator* CreateEdgeIterator() { iterator.index = 0; return &iterator; }
    EntityId GetEntityId(int node) const { return node + 5; }
    void GetNodeConfiguration(int node, SFlowNodeConfig& config) const
    {
        config.pOutputPorts = (node == 2) ? doorOutputs : nullptr;
    }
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
struct ArkLevelTransitionDoor
{
    bool m_bInaccessible = true;
    bool locked = true;
    int refreshes = 0;
    void SetInaccessible(bool value)
    {
        m_bInaccessible = value;
        ++refreshes;
    }
};
struct IEntityFlowGraphProxy
{
    IFlowGraph* graph = nullptr;
    ArkLevelTransitionDoor* door = nullptr;
    IFlowGraph* GetFlowGraph() { return graph; }
    IEntityFlowGraphProxy* GetProxy(int type) { return type == ENTITY_PROXY_FLOWGRAPH ? this : nullptr; }
};
using IEntity = IEntityFlowGraphProxy;
IFlowGraph cargoGraph;
struct EntitySystem
{
    IEntityFlowGraphProxy proxy{&cargoGraph, nullptr};
    std::map<uint64_t, EntityId> doorIds;
    std::map<EntityId, IEntity> doorEntities;
    EntityId nextDoorId = 100;
    void ClearDoors()
    {
        doorIds.clear();
        doorEntities.clear();
        nextDoorId = 100;
    }
    void RegisterDoor(uint64_t guid, ArkLevelTransitionDoor* door)
    {
        const EntityId id = nextDoorId++;
        doorIds[guid] = id;
        doorEntities[id] = IEntity{nullptr, door};
    }
    EntityId FindEntityByGuid(uint64_t guid)
    {
        if (guid == kCargoBayLifeSupportDoor)
            return 7;
        if (guid == kCargoBayTransitionsGraph)
            return 8;
        const auto it = doorIds.find(guid);
        return it != doorIds.end() ? it->second : INVALID_ENTITYID;
    }
    IEntity* GetEntity(EntityId id)
    {
        if (id == 8)
            return &proxy;
        const auto it = doorEntities.find(id);
        return it != doorEntities.end() ? &it->second : nullptr;
    }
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
    bool sameAreaReady = false;
    bool applySucceeds = true;
    uint16_t m_remotePort = 1;
    uint32_t m_remoteAddress = 1;
    uint32_t m_localWorldEpoch = 6;
    uint32_t m_cargoBayExitReplayEpoch = 0;
    uint64_t m_localLevelId = 0;
    uint64_t m_pendingArkTransitionLocationId = 0;
    std::string m_localLevelName = "exterior";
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
    std::string lastApplyDetail;
    std::set<uint64_t> m_appliedStoryEventIds;
    struct PendingStoryEvent { StoryEventPacket packet; bool keepUntilArea; };
    std::vector<PendingStoryEvent> m_pendingStoryEvents;
    std::vector<StoryEventPacket> sent;
    std::vector<StoryEventPacket> nativeApply;
    bool nativeTurretsReady = false;
    std::vector<uint64_t> nativeBayCompletionDescriptions;
    std::vector<std::pair<int, RemotePeerSession>> m_remotePeers;
    std::vector<uint32_t> queuedAddresses;
    std::map<int, bool> mockBoolTokens;
    ArkObjectiveComponent objectives;
    struct { void RecordStoryCommit(bool, const std::string&) {} } m_coverageDiscovery;

    bool IsReplayingRemoteDialogue() const { return false; }
    bool IsClientAreaAuthorityActive() const { return false; }
    bool IsSessionGameplayReady() const { return sameAreaReady; }
    uint64_t CurrentHostSaveKeyHash() const { return save; }
    uint64_t GetLocalAccountToken() const { return 42; }
    ArkObjectiveComponent* GetStoryObjectiveComponent() { return &objectives; }
    ArkLevelTransitionDoor* QueryLevelTransitionDoor(IEntity& entity) const { return entity.door; }
    bool TryReadLocalBoolGameToken(int tokenId, bool& value) const
    {
        const auto it = mockBoolTokens.find(tokenId);
        if (it == mockBoolTokens.end())
            return false;
        value = it->second;
        return true;
    }
    bool ApplyStoryEventMutation(const StoryEventPacket& packet, std::string& detail)
    {
        assert(m_applyingRemoteStoryEvent);
        if (!applySucceeds)
        {
            detail = "apply_failed";
            return false;
        }
        if (IsCargoBayJournalPrerequisite(packet.eventKind, packet.targetId, packet.levelId))
            nativeTurretsReady = packet.count != 0;
        if (packet.eventKind == CoopProtocol::kStoryEventTaskCompleted && packet.targetId == kCargoBayOpenBayBTask)
        {
            // The native callback chooses the description before the next packet applies.
            nativeBayCompletionDescriptions.push_back(nativeTurretsReady
                ? kCargoBayShippingFinalTurretsDescription : kCargoBayEarlyExitDescription);
        }
        if (packet.eventKind == CoopProtocol::kStoryEventObjectiveAssigned)
            objectives.objectiveStates[packet.targetId] = EArkObjectiveState::ASSIGNED;
        else if (packet.eventKind == CoopProtocol::kStoryEventObjectiveCompleted)
            objectives.objectiveStates[packet.targetId] = EArkObjectiveState::COMPLETED;
        else if (packet.eventKind == CoopProtocol::kStoryEventObjectiveFailed)
            objectives.objectiveStates[packet.targetId] = EArkObjectiveState::FAILED;
        else if (packet.eventKind == CoopProtocol::kStoryEventObjectiveUnassigned)
            objectives.objectiveStates[packet.targetId] = EArkObjectiveState::UNASSIGNED;
        else if (packet.eventKind == CoopProtocol::kStoryEventTaskActivated)
            objectives.taskStates[packet.targetId] = EArkObjectiveTaskState::ACTIVE;
        else if (packet.eventKind == CoopProtocol::kStoryEventTaskDeactivated)
            objectives.taskStates[packet.targetId] = EArkObjectiveTaskState::INACTIVE;
        else if (packet.eventKind == CoopProtocol::kStoryEventTaskCompleted)
            objectives.taskStates[packet.targetId] = EArkObjectiveTaskState::COMPLETED;
        else if (packet.eventKind == CoopProtocol::kStoryEventTaskFailed)
            objectives.taskStates[packet.targetId] = EArkObjectiveTaskState::FAILED;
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
    size_t RefreshLockdownTransitionDoorsAfterReboot();
    void FlushPendingStoryEvents();
};
""" + send + broadcast + receive + r"""
    std::string detail;
""" + apply + r"""
    lastApplyDetail = detail;
    if (!applied)
        return;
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

""" + refresh_doors + flush + coalescing + r"""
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
        assert(IsTravelSafeStoryPayload(wireKind, &packet, sizeof(packet)));
        assert(!IsTravelSafeStoryPayload(wireKind, &packet, sizeof(packet) - 1));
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
        observer.FlushPendingStoryEvents();
        assert(observer.m_pendingStoryEvents.size() == 1 && observer.nativeApply.size() == 1);
        observer.m_arkLevelTransitionLoadActive = false;
        observer.m_saveLoadGuardActive = false;
        observer.FlushPendingStoryEvents();
        assert(observer.m_pendingStoryEvents.size() == 1 && observer.nativeApply.size() == 1);
        observer.m_pendingPostLoadResync = false;
        gameReady = false;
        observer.FlushPendingStoryEvents();
        assert(observer.m_pendingStoryEvents.size() == 1 && observer.nativeApply.size() == 1);
        gameReady = true;
        observer.FlushPendingStoryEvents();
        assert(observer.m_pendingStoryEvents.empty() && observer.nativeApply.size() == 2);

        ++later.eventId;
        observer.m_saveLoadGuardActive = true;
        observer.HandleStoryEvent(later);
        assert(observer.m_pendingStoryEvents.empty() && observer.nativeApply.size() == 2);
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
            kStoryEventRosterKilled, kStoryEventUtilityHidden, kStoryEventConversationStatus,
            kStoryEventResponseUsed, kStoryEventRemoteEvent})
        assert(!mod.QueueLocalStoryEventForHook(kind, 123, 1, 0, "unrelated story action"));
    mod.sameAreaReady = true;
    assert(mod.QueueLocalStoryEventForHook(kStoryEventGrantFabricationPlan, 123, 1, 0, "same area"));
    const auto unrelated = mod.sent.back();
    assert(!IsTravelSafeStoryPayload(wireKind, &unrelated, sizeof(unrelated)));
    ReliableEnvelopePacket unrelatedEnvelope;
    unrelatedEnvelope.payloadType = wireKind;
    unrelatedEnvelope.payloadSize = sizeof(unrelated);
    std::memcpy(unrelatedEnvelope.payload, &unrelated, sizeof(unrelated));
    assert(mod.RetireDuringLoad(unrelatedEnvelope));

    // Only the native Life Support departure gets permission to update a different area.
    ModMain departing;
    departing.m_localLevelName = kCargoBayLevel;
    departing.m_localLevelId = HashNormalizedLevelName(kCargoBayLevel);
    const auto failed = static_cast<int32_t>(EArkObjectiveTaskState::FAILED);
    const auto completed = static_cast<int32_t>(EArkObjectiveState::COMPLETED);
    assert(departing.QueueLocalStoryEventForHook(kStoryEventTaskFailed, kCargoBayEliminateTyphonTask, failed, 0, "not traveling"));
    const auto untagged = departing.sent.back();
    assert(!IsCargoBayEarlyExitStoryEvent(untagged));
    departing.m_arkLevelTransitionLoadActive = true;
    departing.m_pendingArkTransitionLocationId = 1;
    assert(!departing.QueueLocalStoryEventForHook(kStoryEventTaskFailed, kCargoBayEliminateTyphonTask, failed, 0, "other door"));
    departing.m_pendingArkTransitionLocationId = kLifeSupportLocation;
    assert(!departing.QueueLocalStoryEventForHook(kStoryEventTaskCompleted, kCargoBayEliminateTyphonTask, 2, 0, "normal defense"));
    const auto firstDeparture = departing.sent.size();
    // The authored exit changes the journal text before failing the task.
    assert(departing.QueueLocalStoryEventForHook(kStoryEventObjectiveDescription, kCargoBayEarlyExitDescription, 1, 0, "Life Support departure"));
    assert(departing.QueueLocalStoryEventForHook(kStoryEventTaskFailed, kCargoBayEliminateTyphonTask, failed, 0, "Life Support departure"));
    assert(departing.QueueLocalStoryEventForHook(kStoryEventObjectiveCompleted, kCargoBayShippingObjective, completed, 0, "Life Support departure"));
    const std::vector<StoryEventPacket> departureEvents(departing.sent.begin() + firstDeparture, departing.sent.end());
    const auto& departure = departureEvents[1];
    for (const auto& packet : departureEvents)
    {
        assert(IsCargoBayEarlyExitStoryEvent(packet));
        assert(IsTravelSafeStoryPayload(wireKind, &packet, sizeof(packet)));
    }

    auto packet = departure;
    packet.flags = 0;
    assert(!IsCargoBayEarlyExitStoryEvent(packet));
    packet.flags = kStoryEventFlagCargoBayEarlyExit;
    packet.levelId = exterior;
    assert(!IsCargoBayEarlyExitStoryEvent(packet));
    packet = departure;
    packet.count = 0;
    assert(!IsCargoBayEarlyExitStoryEvent(packet));
    packet = departure;
    packet.targetId = 1;
    assert(!IsCargoBayEarlyExitStoryEvent(packet));

    ModMain staying;
    staying.m_localLevelName = kCargoBayLevel;
    staying.m_localLevelId = departing.m_localLevelId;
    staying.save = departing.save + 1; // Live quicksave mismatch, not a loaded timeline.
    // Packet 1 (EarlyExitDescription) -> Packet 2 (EliminateTyphon FAILED) -> Packet 3 (Shipping COMPLETED):
    // triggers QueueNativeCargoBayEarlyExit() cleanly once on Packet 1 without premature direct mutation.
    for (const auto& event : departureEvents)
        staying.HandleStoryEvent(event);
    staying.HandleStoryEvent(departure);
    assert(cargoGraph.activations.size() == 1 && staying.nativeApply.empty());
    const auto& address = cargoGraph.activations.front();
    // Must skip the earlier non-"Confirmed" edge (node 25) and activate only the "Confirmed" edge (node 24).
    assert(address.nodeId == 24 && address.portId == 4 && !address.output);
    assert(!staying.QueueLocalStoryEventForHook(kStoryEventObjectiveDescription, kCargoBayEarlyExitDescription, 1, 0, "native replay echo"));
    assert(!staying.QueueLocalStoryEventForHook(kStoryEventTaskFailed, kCargoBayEliminateTyphonTask, failed, 0, "native replay echo"));
    assert(!staying.QueueLocalStoryEventForHook(kStoryEventObjectiveCompleted, kCargoBayShippingObjective, completed, 0, "native replay echo"));

    const RemotePeerSession sender{11, 1, 6, false, 0, 1, "cargobay"};
    staying.m_networkMode = CoopNetworkMode::Host;
    staying.m_remotePeers = {{2, {12, 1, 6, false, 0, 2, "lobby"}}, {3, {34, 1, 5, true, 0, 3, "labs"}}};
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

    // Off-area peer with full Cargo Bay progression queued (FindSarah COMPLETED, TurretsReadyToken=1,
    // OpenBayB COMPLETED, FinalTurretsDescription, EliminateTyphon ACTIVATED): early exit must purge
    // ALL 5 pre-exit items (both while idle off-area and while loading) so late Cargo Bay entry never
    // replays OpenBayBTask COMPLETED or TurretsReadyToken on top of the completed early exit.
    for (const bool loadDuringExit : {false, true})
    {
        ModMain elsewhere;
        elsewhere.m_localLevelId = exterior;
        elsewhere.HandleStoryEvent(untagged);
        assert(elsewhere.nativeApply.empty() && elsewhere.m_pendingStoryEvents.empty());

        auto makeCargoPending = [&](uint64_t eventId, uint16_t kind, uint64_t targetId, int32_t count)
        {
            StoryEventPacket p = departure;
            p.eventId = eventId;
            p.flags = 0;
            p.eventKind = kind;
            p.targetId = targetId;
            p.count = count;
            return p;
        };
        elsewhere.HandleStoryEvent(makeCargoPending(100, kStoryEventTaskCompleted, kCargoBayFindSarahTask, 2));
        elsewhere.HandleStoryEvent(makeCargoPending(101, kStoryEventTaskActivated, kCargoBayOpenBayBTask, static_cast<int32_t>(EArkObjectiveTaskState::ACTIVE)));
        elsewhere.HandleStoryEvent(makeCargoPending(102, kStoryEventObjectiveDescription, kCargoBayShippingDoorOpenDescription, 1));
        elsewhere.HandleStoryEvent(makeCargoPending(103, kStoryEventGlobalBool, kCargoBayTurretsReadyToken, 1));
        elsewhere.HandleStoryEvent(makeCargoPending(104, kStoryEventTaskCompleted, kCargoBayOpenBayBTask, 2));
        elsewhere.HandleStoryEvent(makeCargoPending(105, kStoryEventObjectiveDescription, kCargoBayShippingFinalTurretsDescription, 1));
        elsewhere.HandleStoryEvent(makeCargoPending(106, kStoryEventTaskActivated, kCargoBayEliminateTyphonTask, static_cast<int32_t>(EArkObjectiveTaskState::ACTIVE)));
        const auto unrelatedSideQuest = makeCargoPending(107, kStoryEventTaskCompleted, 999999999ULL, 2);
        elsewhere.HandleStoryEvent(unrelatedSideQuest);
        assert(elsewhere.m_pendingStoryEvents.size() == 6 && elsewhere.m_pendingStoryEvents.front().keepUntilArea);

        elsewhere.m_arkLevelTransitionLoadActive = loadDuringExit;
        for (const auto& event : departureEvents)
            elsewhere.HandleStoryEvent(event);
        if (loadDuringExit)
        {
            assert(elsewhere.nativeApply.empty() && elsewhere.m_pendingStoryEvents.size() == 4);
            elsewhere.m_arkLevelTransitionLoadActive = false;
            elsewhere.FlushPendingStoryEvents();
        }
        // Only the 3 early-exit events applied; the 5 stale Shipping-and-Receiving events were purged,
        // while the unrelated Cargo Bay side quest remained pending until Cargo Bay entry.
        assert(elsewhere.nativeApply.size() == 3 && elsewhere.m_pendingStoryEvents.size() == 1);
        assert(elsewhere.m_pendingStoryEvents.front().packet.eventId == unrelatedSideQuest.eventId);
        assert(cargoGraph.activations.size() == 1);
        assert(!elsewhere.nativeTurretsReady && elsewhere.nativeBayCompletionDescriptions.empty());

        elsewhere.m_localLevelId = departure.levelId;
        elsewhere.m_localLevelName = kCargoBayLevel;
        elsewhere.FlushPendingStoryEvents();
        assert(elsewhere.m_pendingStoryEvents.empty());
        assert(elsewhere.nativeApply.size() == 4 && elsewhere.nativeApply.back().eventId == unrelatedSideQuest.eventId);
        assert(!elsewhere.nativeTurretsReady && elsewhere.nativeBayCompletionDescriptions.empty());
    }

    // Fallback when native graph is unavailable, output ports are missing, or guarded calls fail.
    {
        ModMain fallback;
        fallback.m_localLevelName = kCargoBayLevel;
        fallback.m_localLevelId = departing.m_localLevelId;
        entities.proxy.graph = nullptr;
        for (const auto& event : departureEvents)
            fallback.HandleStoryEvent(event);
        assert(fallback.nativeApply.size() == 3 && cargoGraph.activations.size() == 1);
        entities.proxy.graph = &cargoGraph;

        ModMain missingPortFallback;
        missingPortFallback.m_localLevelName = kCargoBayLevel;
        missingPortFallback.m_localLevelId = departing.m_localLevelId;
        cargoGraph.doorOutputs = nullptr;
        missingPortFallback.HandleStoryEvent(departureEvents[0]);
        assert(missingPortFallback.nativeApply.size() == 1 && cargoGraph.activations.size() == 1);
        cargoGraph.doorOutputs = IFlowGraph::kDoorOutputs;

        ModMain guardFaultFallback;
        guardFaultFallback.m_localLevelName = kCargoBayLevel;
        guardFaultFallback.m_localLevelId = departing.m_localLevelId;
        failGuardedCalls = true;
        guardFaultFallback.HandleStoryEvent(departureEvents[0]);
        assert(guardFaultFallback.nativeApply.size() == 1 && cargoGraph.activations.size() == 1);
        failGuardedCalls = false;
    }

    // cargoBayDefenseAlreadyWon must block ALL 3 kStoryEventFlagCargoBayEarlyExit packets (including
    // kCargoBayShippingObjective COMPLETED), while still allowing non-early-exit victory completion.
    for (const bool duringTravel : {false, true})
    {
        ModMain defenseWon;
        defenseWon.m_localLevelName = duringTravel ? "exterior" : kCargoBayLevel;
        defenseWon.m_localLevelId = duringTravel ? exterior : departure.levelId;
        defenseWon.m_arkLevelTransitionLoadActive = duringTravel;
        if (!duringTravel)
            defenseWon.objectives.taskState = EArkObjectiveTaskState::COMPLETED;
        for (const auto& event : departureEvents)
            defenseWon.HandleStoryEvent(event);
        if (duringTravel)
        {
            assert(defenseWon.nativeApply.empty() && defenseWon.m_pendingStoryEvents.size() == 3);
            defenseWon.objectives.taskState = EArkObjectiveTaskState::COMPLETED;
            defenseWon.m_arkLevelTransitionLoadActive = false;
            defenseWon.FlushPendingStoryEvents();
        }
        assert(defenseWon.nativeApply.empty());
        assert(defenseWon.m_pendingStoryEvents.empty() && cargoGraph.activations.size() == 1);

        // Non-early-exit victory kCargoBayShippingObjective COMPLETED (flags == 0) must still apply.
        StoryEventPacket victoryComplete = departureEvents[2];
        victoryComplete.eventId = 9001;
        victoryComplete.flags = 0;
        defenseWon.m_localLevelName = kCargoBayLevel;
        defenseWon.m_localLevelId = departure.levelId;
        defenseWon.HandleStoryEvent(victoryComplete);
        assert(defenseWon.nativeApply.size() == 1 && defenseWon.nativeApply.front().targetId == kCargoBayShippingObjective);
    }

    ModMain rewind;
    rewind.m_localLevelName = kCargoBayLevel;
    rewind.m_saveLoadGuardActive = true;
    rewind.HandleStoryEvent(departure);
    assert(rewind.nativeApply.empty() && rewind.m_pendingStoryEvents.empty());
    rewind.m_saveLoadGuardActive = false;
    ++rewind.m_localWorldEpoch;
    rewind.HandleStoryEvent(departure);
    assert(rewind.nativeApply.empty() && cargoGraph.activations.size() == 1);
    // Both roles can author and receive journal progress during native Continue.
    // A parked player in another area must not get those native setters.
    for (const auto actorMode : {CoopNetworkMode::Host, CoopNetworkMode::Client})
    {
        ModMain actor;
        actor.m_networkMode = actorMode;
        actor.m_localLevelId = labs;
        actor.m_localLevelName = "labs";
        ModMain receiver;
        receiver.m_networkMode = actorMode == CoopNetworkMode::Host ? CoopNetworkMode::Client : CoopNetworkMode::Host;
        receiver.m_localLevelId = exterior;
        receiver.save = 101;
        receiver.m_saveLoadGuardActive = receiver.m_arkLevelTransitionLoadActive = true;

        const std::pair<uint16_t, int> journal[] = {
            {kStoryEventObjectiveAssigned, 1}, {kStoryEventTaskActivated, 0},
            {kStoryEventTaskCompleted, 2}, {kStoryEventObjectiveDescription, 1},
        };
        uint64_t id = 100;
        for (const auto& [kind, count] : journal)
        {
            assert(actor.QueueLocalStoryEventForHook(kind, ++id, count, 0, "native journal write"));
            const auto packet = actor.sent.back();
            ReliableEnvelopePacket envelope;
            envelope.payloadType = wireKind;
            envelope.payloadSize = sizeof(packet);
            std::memcpy(envelope.payload, &packet, sizeof(packet));
            assert(!receiver.RetireDuringLoad(envelope));
            receiver.DispatchStoryEvent(PacketType::StoryEvent, envelope.payload, envelope.payloadSize);
        }
        const auto packet = actor.sent.back();
        const RemotePeerSession sender{11, 1, 6, false, 0, 1, "labs"};
        ModMain router;
        router.m_networkMode = CoopNetworkMode::Host;
        router.m_remotePeers = {{2, {12, 1, 6, false, 0, 2, "exterior"}}, {3, {34, 1, 5, true, 0, 3, "labs"}}};
        assert(router.SendReliablePayloadTo(wireKind, &packet, sizeof(packet), 1, 1, "send"));
        assert(router.queuedAddresses == std::vector<uint32_t>{12});
        router.queuedAddresses.clear();
        ReliableEnvelopePacket envelope;
        envelope.payloadType = wireKind;
        envelope.payloadSize = sizeof(packet);
        std::memcpy(envelope.payload, &packet, sizeof(packet));
        router.m_remotePeers.push_back({1, sender});
        router.RelaySharedAccessGrant(envelope, sender);
        assert(router.queuedAddresses == std::vector<uint32_t>{12});

        receiver.FlushPendingStoryEvents();
        assert(receiver.nativeApply.empty() && receiver.m_pendingStoryEvents.size() == 4);
        receiver.m_saveLoadGuardActive = receiver.m_arkLevelTransitionLoadActive = false;
        receiver.m_localLevelId = labs;
        gameReady = false;
        receiver.FlushPendingStoryEvents();
        assert(receiver.nativeApply.empty());
        gameReady = true;
        receiver.FlushPendingStoryEvents();
        assert(receiver.m_pendingStoryEvents.empty() && receiver.nativeApply.size() == 4);
        for (size_t i = 0; i < receiver.nativeApply.size(); ++i)
            assert(receiver.nativeApply[i].eventId == actor.sent[i].eventId);
        receiver.HandleStoryEvent(packet);
        assert(receiver.nativeApply.size() == 4);

        auto late = packet;
        ++late.eventId;
        receiver.m_localLevelId = exterior;
        receiver.HandleStoryEvent(late);
        assert(receiver.m_pendingStoryEvents.empty() && receiver.nativeApply.size() == 4);
        assert(receiver.m_droppedStoryEventPackets == 0); // Keep the host's relay eligible.

        receiver.m_saveLoadGuardActive = receiver.m_arkLevelTransitionLoadActive = true;
        receiver.HandleStoryEvent(late);
        assert(receiver.m_pendingStoryEvents.size() == 1);
        receiver.m_saveLoadGuardActive = receiver.m_arkLevelTransitionLoadActive = false;
        receiver.FlushPendingStoryEvents(); // The player loaded a different destination.
        assert(receiver.nativeApply.size() == 4 && receiver.m_pendingStoryEvents.empty());

        receiver.m_saveLoadGuardActive = receiver.m_arkLevelTransitionLoadActive = true;
        receiver.HandleStoryEvent(late);
        assert(receiver.m_pendingStoryEvents.size() == 1);
        ++receiver.m_localWorldEpoch; // A rollback invalidates even already-deferred events.
        receiver.m_saveLoadGuardActive = receiver.m_arkLevelTransitionLoadActive = false;
        receiver.m_localLevelId = labs;
        receiver.FlushPendingStoryEvents();
        assert(receiver.nativeApply.size() == 4 && receiver.m_pendingStoryEvents.empty());
        late.worldEpoch = receiver.m_localWorldEpoch;
        receiver.m_saveLoadGuardActive = true;
        receiver.HandleStoryEvent(late);
        assert(receiver.nativeApply.size() == 4 && receiver.m_pendingStoryEvents.empty());
        actor.m_saveLoadGuardActive = true;
        assert(!actor.QueueLocalStoryEventForHook(kStoryEventTaskCompleted, id, 2, 0, "save restore"));
    }

    // The second player can start travelling after the greeting has finished.
    constexpr uint64_t cargo = HashNormalizedLevelName(kCargoBayLevel);
    for (const auto actorMode : {CoopNetworkMode::Host, CoopNetworkMode::Client})
    {
        ModMain actor;
        actor.m_networkMode = actorMode;
        actor.m_localLevelId = cargo;
        actor.m_localLevelName = kCargoBayLevel;
        ModMain receiver;
        receiver.m_networkMode = actorMode == CoopNetworkMode::Host ? CoopNetworkMode::Client : CoopNetworkMode::Host;
        receiver.m_localLevelId = exterior;

        auto publish = [&](uint16_t kind, uint64_t id, int count) {
            assert(actor.QueueLocalStoryEventForHook(kind, id, count, 0, "native Cargo journal"));
            const auto packet = actor.sent.back();
            receiver.DispatchStoryEvent(PacketType::StoryEvent,
                reinterpret_cast<const uint8_t*>(&packet), sizeof(packet));
            return packet;
        };
        const auto sarah = publish(kStoryEventTaskCompleted, kCargoBayFindSarahTask, 2);
        const auto bayDoor = publish(kStoryEventTaskActivated, kCargoBayOpenBayBTask, 0);
        const auto doorOpen = publish(kStoryEventObjectiveDescription, kCargoBayShippingDoorOpenDescription, 1);
        assert(receiver.m_pendingStoryEvents.size() == 3);
        for (const auto& packet : {sarah, bayDoor, doorOpen})
            assert(IsTravelSafeStoryPayload(wireKind, &packet, sizeof(packet)));

        // An area's catch-up must not admit journal updates from other areas.
        actor.m_localLevelId = labs;
        publish(kStoryEventTaskCompleted, kCargoBayFindSarahTask + 1, 2);
        actor.m_localLevelId = cargo;
        actor.sameAreaReady = true;
        const auto greeting = publish(kStoryEventDialogueLine, kCargoBayFindSarahTask, 1);
        assert(!IsTravelSafeStoryPayload(wireKind, &greeting, sizeof(greeting)));
        assert(receiver.m_pendingStoryEvents.size() == 3 && receiver.nativeApply.empty());
        actor.sameAreaReady = false;
        assert(!actor.QueueLocalStoryEventForHook(kStoryEventGlobalBool, kCargoBayTurretsReadyToken - 1,
            1, 0, "unrelated native token"));
        actor.m_localLevelId = labs;
        assert(!actor.QueueLocalStoryEventForHook(kStoryEventGlobalBool, kCargoBayTurretsReadyToken,
            1, 0, "unrelated area"));
        actor.m_localLevelId = cargo;

        // The native keypad/defense phase replaces the obsolete arrival fields before the second player enters.
        ModMain advancedReceiver = receiver;
        constexpr uint64_t eliminateTyphon = 4349723564945226064ull;
        const std::tuple<uint16_t, uint64_t, int> laterPhase[] = {
            {kStoryEventGlobalBool, kCargoBayTurretsReadyToken, 1},
            {kStoryEventTaskCompleted, kCargoBayOpenBayBTask, 2},
            {kStoryEventObjectiveDescription, kCargoBayShippingFinalTurretsDescription, 1},
            {kStoryEventTaskActivated, eliminateTyphon, 0},
        };
        const auto firstLater = actor.sent.size();
        ++advancedReceiver.save; // Auto-save in another area is not a timeline rollback.
        for (const auto& [kind, id, count] : laterPhase)
        {
            assert(actor.QueueLocalStoryEventForHook(kind, id, count, 0, "later Cargo phase"));
            advancedReceiver.HandleStoryEvent(actor.sent.back());
        }
        const auto phaseDuplicate = actor.sent.back();
        advancedReceiver.HandleStoryEvent(phaseDuplicate);
        assert(advancedReceiver.m_pendingStoryEvents.size() == 5 && advancedReceiver.nativeApply.empty());
        advancedReceiver.m_localLevelId = labs;
        advancedReceiver.FlushPendingStoryEvents();
        assert(advancedReceiver.m_pendingStoryEvents.size() == 5 && advancedReceiver.nativeApply.empty());
        assert(!advancedReceiver.nativeTurretsReady);
        const auto turretFact = actor.sent[firstLater];
        assert(IsTravelSafeStoryPayload(wireKind, &turretFact, sizeof(turretFact)));
        assert(!IsSupersedableStoryPacket(turretFact));
        auto unrelatedFact = turretFact;
        unrelatedFact.levelId = labs;
        assert(!IsTravelSafeStoryPayload(wireKind, &unrelatedFact, sizeof(unrelatedFact)));
        assert(IsSupersedableStoryPacket(unrelatedFact));

        ModMain rolledBackReceiver = advancedReceiver;
        ++rolledBackReceiver.m_localWorldEpoch;
        rolledBackReceiver.FlushPendingStoryEvents();
        rolledBackReceiver.m_localLevelId = cargo;
        rolledBackReceiver.HandleStoryEvent(turretFact);
        rolledBackReceiver.HandleStoryEvent(phaseDuplicate);
        assert(rolledBackReceiver.m_pendingStoryEvents.empty() && rolledBackReceiver.nativeApply.empty());
        assert(!rolledBackReceiver.nativeTurretsReady);

        advancedReceiver.m_localLevelId = cargo;
        advancedReceiver.FlushPendingStoryEvents();
        assert(advancedReceiver.m_pendingStoryEvents.empty() && advancedReceiver.nativeApply.size() == 5);
        assert(advancedReceiver.nativeApply.front().eventId == sarah.eventId);
        for (size_t i = 0; i < std::size(laterPhase); ++i)
            assert(advancedReceiver.nativeApply[i + 1].eventId == actor.sent[firstLater + i].eventId);
        assert(advancedReceiver.nativeBayCompletionDescriptions == std::vector<uint64_t>{kCargoBayShippingFinalTurretsDescription});

        ModMain unpreparedReceiver = receiver;
        unpreparedReceiver.HandleStoryEvent(turretFact);
        assert(actor.QueueLocalStoryEventForHook(kStoryEventGlobalBool, kCargoBayTurretsReadyToken, 0, 0, "native turret reset"));
        unpreparedReceiver.HandleStoryEvent(actor.sent.back());
        assert(actor.QueueLocalStoryEventForHook(kStoryEventTaskCompleted, kCargoBayOpenBayBTask, 2, 0, "native unprepared opening"));
        unpreparedReceiver.HandleStoryEvent(actor.sent.back());
        unpreparedReceiver.m_localLevelId = cargo;
        unpreparedReceiver.FlushPendingStoryEvents();
        assert(unpreparedReceiver.m_pendingStoryEvents.empty() && !unpreparedReceiver.nativeTurretsReady);
        assert(unpreparedReceiver.nativeBayCompletionDescriptions == std::vector<uint64_t>{kCargoBayEarlyExitDescription});

        receiver.m_arkLevelTransitionLoadActive = receiver.m_saveLoadGuardActive = true;
        actor.m_localLevelId = labs;
        publish(kStoryEventObjectiveDescription, kCargoBayShippingDoorOpenDescription + 1, 1);
        actor.m_localLevelId = cargo;
        receiver.FlushPendingStoryEvents();
        assert(receiver.m_pendingStoryEvents.size() == 4 && receiver.nativeApply.empty());
        receiver.m_localLevelId = HashNormalizedLevelName("other area");
        receiver.m_arkLevelTransitionLoadActive = receiver.m_saveLoadGuardActive = false;
        receiver.FlushPendingStoryEvents();
        assert(receiver.m_pendingStoryEvents.size() == 3 && receiver.nativeApply.empty());

        receiver.HandleStoryEvent(doorOpen);
        assert(receiver.m_pendingStoryEvents.size() == 3);
        const auto repeatedDoorOpen = publish(kStoryEventObjectiveDescription, kCargoBayShippingDoorOpenDescription, 1);
        assert(repeatedDoorOpen.eventId != doorOpen.eventId);
        assert(receiver.m_pendingStoryEvents.size() == 3);
        receiver.m_arkLevelTransitionLoadActive = receiver.m_saveLoadGuardActive = true;
        receiver.m_localLevelId = cargo;
        receiver.m_arkLevelTransitionLoadActive = receiver.m_saveLoadGuardActive = false;
        receiver.m_pendingPostLoadResync = true;
        receiver.FlushPendingStoryEvents();
        assert(receiver.m_pendingStoryEvents.size() == 3 && receiver.nativeApply.empty());
        receiver.m_pendingPostLoadResync = false;
        gameReady = false;
        receiver.FlushPendingStoryEvents();
        assert(receiver.m_pendingStoryEvents.size() == 3 && receiver.nativeApply.empty());
        gameReady = true;
        receiver.FlushPendingStoryEvents();
        assert(receiver.m_pendingStoryEvents.empty() && receiver.nativeApply.size() == 3);
        assert(receiver.nativeApply[0].eventId == sarah.eventId);
        assert(receiver.nativeApply[1].eventId == bayDoor.eventId);
        assert(receiver.nativeApply[2].eventId == doorOpen.eventId);
        receiver.HandleStoryEvent(sarah);
        assert(receiver.nativeApply.size() == 3);

        // After restoring an older save, queued or retransmitted Cargo progress belongs to the old world.
        receiver.m_localLevelId = exterior;
        const auto oldWorld = publish(kStoryEventTaskCompleted, kCargoBayFindSarahTask, 2);
        assert(receiver.m_pendingStoryEvents.size() == 1);
        ++receiver.m_localWorldEpoch;
        receiver.FlushPendingStoryEvents();
        receiver.m_localLevelId = cargo;
        receiver.HandleStoryEvent(oldWorld);
        assert(receiver.m_pendingStoryEvents.empty() && receiver.nativeApply.size() == 3);
        auto duringRestore = oldWorld;
        duringRestore.worldEpoch = receiver.m_localWorldEpoch;
        receiver.m_saveLoadGuardActive = true;
        receiver.HandleStoryEvent(duringRestore);
        assert(receiver.m_lastStoryEvent == "drop_journal_update_during_save_load");
        assert(receiver.m_pendingStoryEvents.empty() && receiver.nativeApply.size() == 3);
    }
    StoryEventPacket description = {};
    description.eventKind = kStoryEventObjectiveDescription;
    assert(!IsSupersedableStoryPacket(description));

    // Reactor reboot completion crosses areas, survives native travel / !IsGameReady(),
    // validates counts strictly, blocks outbound emits during any load, and refreshes
    // every lockdown-gated transition door in the current level whose other native gates are clear.
    constexpr uint64_t powerPlantLevelId = HashNormalizedLevelName(kPowerPlantLevel);
    constexpr uint64_t lifeSupportLevelId = HashNormalizedLevelName(kLifeSupportLevel);
    constexpr auto taskCompleted = static_cast<int32_t>(EArkObjectiveTaskState::COMPLETED);
    constexpr auto objectiveCompleted = static_cast<int32_t>(EArkObjectiveState::COMPLETED);
    const std::tuple<uint16_t, uint64_t, int32_t> completion[] = {
        {kStoryEventGlobalBool, kDeepStorageLockdownToken, 0},
        {kStoryEventGlobalBool, kReactorRebootedToken, 1},
        {kStoryEventGlobalBool, kPowerPlantRebootedToken, 1},
        {kStoryEventObjectiveCompleted, kRebootObjective, objectiveCompleted},
        {kStoryEventObjectiveDescription, kRebootCompletionDescription, 1},
        {kStoryEventTaskCompleted, kRebootPlantTask, taskCompleted},
        {kStoryEventTaskCompleted, kCompleteReactorSequenceTask, taskCompleted},
    };

    // Strict count and source-level validation in IsReactorCompletionStoryEvent.
    for (const auto& [kind, id, value] : completion)
    {
        assert(IsReactorCompletionStoryEvent(kind, id, value, powerPlantLevelId));
        assert(!IsReactorCompletionStoryEvent(kind, id, value, lifeSupportLevelId));
        assert(!IsReactorCompletionStoryEvent(kind, id, value + 1, powerPlantLevelId));
        assert(!IsReactorCompletionStoryEvent(kind, id, value - 1, powerPlantLevelId));
    }
    assert(!IsReactorCompletionStoryEvent(kStoryEventGlobalBool, kDeepStorageLockdownToken, 1, powerPlantLevelId));
    assert(!IsReactorCompletionStoryEvent(kStoryEventGlobalBool, kReactorRebootedToken, 0, powerPlantLevelId));
    assert(!IsReactorCompletionStoryEvent(kStoryEventGlobalBool, kPowerPlantRebootedToken, 0, powerPlantLevelId));
    assert(!IsReactorCompletionStoryEvent(kStoryEventObjectiveCompleted, kRebootObjective, 0, powerPlantLevelId));
    assert(!IsReactorCompletionStoryEvent(kStoryEventObjectiveDescription, kRebootCompletionDescription, 0, powerPlantLevelId));
    assert(!IsReactorCompletionStoryEvent(kStoryEventTaskCompleted, kRebootPlantTask, 0, powerPlantLevelId));
    assert(!IsReactorCompletionStoryEvent(kStoryEventTaskCompleted, kCompleteReactorSequenceTask, 3, powerPlantLevelId));

    for (const bool hostReboots : {true, false})
    {
        ModMain powerPlant;
        powerPlant.m_networkMode = hostReboots ? CoopNetworkMode::Host : CoopNetworkMode::Client;
        powerPlant.m_localLevelName = kPowerPlantLevel;
        powerPlant.m_localLevelId = powerPlantLevelId;
        assert(!powerPlant.QueueLocalStoryEventForHook(kStoryEventGlobalBool, kDeepStorageLockdownToken, 1, 0, "lockdown starts"));
        assert(!powerPlant.QueueLocalStoryEventForHook(kStoryEventGlobalBool, 123, 1, 0, "unrelated breaker"));
        for (const auto& [kind, id, value] : completion)
            assert(powerPlant.QueueLocalStoryEventForHook(kind, id, value, 0, "native reboot completion"));
        assert(powerPlant.sent.size() == 7);

        // Verify host broadcast and relay reach off-area / loading peers in the same world epoch.
        {
            ModMain hostRouter;
            hostRouter.m_networkMode = CoopNetworkMode::Host;
            const RemotePeerSession rebootSender{11, 1, 6, false, 0, 1, kPowerPlantLevel};
            hostRouter.m_remotePeers = {
                {2, {12, 1, 6, false, 0, 2, kArboretumLevel}},
                {3, {34, 1, 5, true, 0, 3, kLifeSupportLevel}},
            };
            const auto& lockdownClear = powerPlant.sent.front();
            assert(IsTravelSafeStoryPayload(wireKind, &lockdownClear, sizeof(lockdownClear)));
            assert(hostRouter.SendReliablePayloadTo(wireKind, &lockdownClear, sizeof(lockdownClear), 1, 1, "reboot"));
            assert(hostRouter.queuedAddresses == std::vector<uint32_t>{12});
            hostRouter.queuedAddresses.clear();
            ReliableEnvelopePacket relayEnv;
            relayEnv.payloadType = wireKind;
            relayEnv.payloadSize = sizeof(lockdownClear);
            std::memcpy(relayEnv.payload, &lockdownClear, sizeof(lockdownClear));
            hostRouter.m_remotePeers.push_back({1, rebootSender});
            hostRouter.RelaySharedAccessGrant(relayEnv, rebootSender);
            assert(hostRouter.queuedAddresses == std::vector<uint32_t>{12});
        }

        // 1. Life Support: deferred during area transition load AND !IsGameReady(), then flushed & refreshed.
        ArkLevelTransitionDoor lifeSupportDoor;
        ArkLevelTransitionDoor unrelatedQuestDoor;
        entities.ClearDoors();
        entities.RegisterDoor(kLifeSupportLobbyDoorGuid, &lifeSupportDoor);
        entities.RegisterDoor(0x1111222233334444ULL, &unrelatedQuestDoor);

        ModMain lifeSupport;
        lifeSupport.m_networkMode = hostReboots ? CoopNetworkMode::Client : CoopNetworkMode::Host;
        lifeSupport.m_localLevelName = kLifeSupportLevel;
        lifeSupport.m_localLevelId = lifeSupportLevelId;
        lifeSupport.m_arkLevelTransitionLoadActive = true;
        lifeSupport.m_saveLoadGuardActive = true;
        lifeSupport.m_pendingPostLoadResync = true;
        lifeSupport.save += 1;
        for (const auto& event : powerPlant.sent)
        {
            ReliableEnvelopePacket env;
            env.payloadType = wireKind;
            env.payloadSize = sizeof(event);
            std::memcpy(env.payload, &event, sizeof(event));
            assert(!lifeSupport.RetireDuringLoad(env));
            lifeSupport.DispatchStoryEvent(PacketType::StoryEvent, env.payload, env.payloadSize);
            assert(lifeSupport.m_lastStoryEvent == "deferred_reactor_completion_during_area_load");
        }
        assert(lifeSupport.m_pendingStoryEvents.size() == 7);
        assert(lifeSupport.nativeApply.empty() && lifeSupportDoor.m_bInaccessible && lifeSupportDoor.refreshes == 0);

        lifeSupport.m_arkLevelTransitionLoadActive = false;
        lifeSupport.m_saveLoadGuardActive = false;
        lifeSupport.FlushPendingStoryEvents();
        assert(lifeSupport.nativeApply.empty() && lifeSupportDoor.m_bInaccessible);
        lifeSupport.m_pendingPostLoadResync = false;
        gameReady = false;
        lifeSupport.FlushPendingStoryEvents();
        assert(lifeSupport.nativeApply.empty() && lifeSupport.m_pendingStoryEvents.size() == 7 && lifeSupportDoor.m_bInaccessible);
        gameReady = true;
        lifeSupport.FlushPendingStoryEvents();
        assert(lifeSupport.m_pendingStoryEvents.empty() && lifeSupport.nativeApply.size() == 7);
        assert(!lifeSupportDoor.m_bInaccessible && lifeSupportDoor.locked && lifeSupportDoor.refreshes == 1);
        assert(unrelatedQuestDoor.m_bInaccessible && unrelatedQuestDoor.refreshes == 0);
        for (size_t i = 0; i < powerPlant.sent.size(); ++i)
        {
            assert(lifeSupport.nativeApply[i].eventId == powerPlant.sent[i].eventId);
            lifeSupport.HandleStoryEvent(powerPlant.sent[i]);
        }
        assert(lifeSupport.nativeApply.size() == 7 && lifeSupportDoor.refreshes == 1);

        // Direct arrival while !IsGameReady() (not loading) must defer, not drop the door refresh.
        {
            ArkLevelTransitionDoor deferredReadyDoor;
            entities.ClearDoors();
            entities.RegisterDoor(kLifeSupportLobbyDoorGuid, &deferredReadyDoor);
            ModMain notReadyYet;
            notReadyYet.m_localLevelName = kLifeSupportLevel;
            notReadyYet.m_localLevelId = lifeSupportLevelId;
            gameReady = false;
            notReadyYet.HandleStoryEvent(powerPlant.sent.front());
            assert(notReadyYet.m_lastStoryEvent == "deferred_reactor_completion_during_area_load");
            assert(notReadyYet.m_pendingStoryEvents.size() == 1 && notReadyYet.nativeApply.empty());
            assert(deferredReadyDoor.m_bInaccessible && deferredReadyDoor.refreshes == 0);
            gameReady = true;
            notReadyYet.FlushPendingStoryEvents();
            assert(notReadyYet.m_pendingStoryEvents.empty() && notReadyYet.nativeApply.size() == 1);
            assert(!deferredReadyDoor.m_bInaccessible && deferredReadyDoor.locked && deferredReadyDoor.refreshes == 1);
        }

        // 2. Arboretum: refreshes Main Lift unconditionally; respects Apex/InternalLock/fail-closed on Airlock.
        {
            ArkLevelTransitionDoor arboretumLift;
            ArkLevelTransitionDoor arboretumAirlock;
            entities.ClearDoors();
            entities.RegisterDoor(kArboretumLobbyDoorGuid, &arboretumLift);
            entities.RegisterDoor(kArboretumExteriorDoorGuid, &arboretumAirlock);

            // Airlock internally sealed -> Main Lift unlocks, Airlock stays inaccessible!
            ModMain arbSealed;
            arbSealed.m_localLevelName = kArboretumLevel;
            arbSealed.m_localLevelId = HashNormalizedLevelName(kArboretumLevel);
            arbSealed.mockBoolTokens[kApexIsHereToken] = false;
            arbSealed.mockBoolTokens[kAirlockSealedInternallyArboretumToken] = true;
            arbSealed.HandleStoryEvent(powerPlant.sent.front());
            assert(!arboretumLift.m_bInaccessible && arboretumLift.locked && arboretumLift.refreshes == 1);
            assert(arboretumAirlock.m_bInaccessible && arboretumAirlock.refreshes == 0);

            // Token missing (fail-closed) -> Airlock stays inaccessible!
            arboretumLift = {};
            arboretumAirlock = {};
            ModMain arbMissingToken;
            arbMissingToken.m_localLevelName = kArboretumLevel;
            arbMissingToken.m_localLevelId = HashNormalizedLevelName(kArboretumLevel);
            arbMissingToken.HandleStoryEvent(powerPlant.sent.front());
            assert(!arboretumLift.m_bInaccessible && arboretumLift.refreshes == 1);
            assert(arboretumAirlock.m_bInaccessible && arboretumAirlock.refreshes == 0);

            // Apex active -> Airlock stays inaccessible!
            arboretumLift = {};
            arboretumAirlock = {};
            ModMain arbApex;
            arbApex.m_localLevelName = kArboretumLevel;
            arbApex.m_localLevelId = HashNormalizedLevelName(kArboretumLevel);
            arbApex.mockBoolTokens[kApexIsHereToken] = true;
            arbApex.mockBoolTokens[kAirlockSealedInternallyArboretumToken] = false;
            arbApex.HandleStoryEvent(powerPlant.sent.front());
            assert(!arboretumLift.m_bInaccessible && arboretumLift.refreshes == 1);
            assert(arboretumAirlock.m_bInaccessible && arboretumAirlock.refreshes == 0);

            // Both gates clear -> BOTH Arboretum Main Lift and Arboretum Airlock unlock!
            arboretumLift = {};
            arboretumAirlock = {};
            ModMain arbClear;
            arbClear.m_localLevelName = kArboretumLevel;
            arbClear.m_localLevelId = HashNormalizedLevelName(kArboretumLevel);
            arbClear.mockBoolTokens[kApexIsHereToken] = false;
            arbClear.mockBoolTokens[kAirlockSealedInternallyArboretumToken] = false;
            arbClear.HandleStoryEvent(powerPlant.sent.front());
            assert(!arboretumLift.m_bInaccessible && arboretumLift.refreshes == 1);
            assert(!arboretumAirlock.m_bInaccessible && arboretumAirlock.locked && arboretumAirlock.refreshes == 1);
        }

        // 3. Hardware Labs: Airlock requires Artax Propulsion System (27997929) in addition to !Apex && !InternalLock.
        {
            ArkLevelTransitionDoor hwAirlock;
            entities.ClearDoors();
            entities.RegisterDoor(kHardwareLabsExteriorDoorGuid, &hwAirlock);

            ModMain hwNoPropulsion;
            hwNoPropulsion.m_localLevelName = kHardwareLabsLevel;
            hwNoPropulsion.m_localLevelId = HashNormalizedLevelName(kHardwareLabsLevel);
            hwNoPropulsion.mockBoolTokens[kApexIsHereToken] = false;
            hwNoPropulsion.mockBoolTokens[kAirlockSealedInternallyHardwareLabsToken] = false;
            hwNoPropulsion.mockBoolTokens[kPlayerHasPropulsionSystemToken] = false;
            hwNoPropulsion.HandleStoryEvent(powerPlant.sent.front());
            assert(hwAirlock.m_bInaccessible && hwAirlock.refreshes == 0);

            ModMain hwWithPropulsion;
            hwWithPropulsion.m_localLevelName = kHardwareLabsLevel;
            hwWithPropulsion.m_localLevelId = HashNormalizedLevelName(kHardwareLabsLevel);
            hwWithPropulsion.mockBoolTokens[kApexIsHereToken] = false;
            hwWithPropulsion.mockBoolTokens[kAirlockSealedInternallyHardwareLabsToken] = false;
            hwWithPropulsion.mockBoolTokens[kPlayerHasPropulsionSystemToken] = true;
            hwWithPropulsion.HandleStoryEvent(powerPlant.sent.front());
            assert(!hwAirlock.m_bInaccessible && hwAirlock.refreshes == 1);
        }

        // 4. Exterior: unlocks only airlocks whose internal lock is false; leaves sealed ones locked.
        {
            ArkLevelTransitionDoor exPowerPlant;
            ArkLevelTransitionDoor exShuttleBay;
            entities.ClearDoors();
            entities.RegisterDoor(kExteriorPowerPlantDoorGuid, &exPowerPlant);
            entities.RegisterDoor(kExteriorShuttleBayDoorGuid, &exShuttleBay);

            ModMain exteriorPeer;
            exteriorPeer.m_localLevelName = kExteriorLevel;
            exteriorPeer.m_localLevelId = HashNormalizedLevelName(kExteriorLevel);
            exteriorPeer.mockBoolTokens[kApexIsHereToken] = false;
            exteriorPeer.mockBoolTokens[kAirlockSealedInternallyPowerSourceToken] = false;
            exteriorPeer.mockBoolTokens[kAirlockSealedInternallyShuttleBayToken] = true;
            exteriorPeer.HandleStoryEvent(powerPlant.sent.front());
            assert(!exPowerPlant.m_bInaccessible && exPowerPlant.refreshes == 1);
            assert(exShuttleBay.m_bInaccessible && exShuttleBay.refreshes == 0);
        }

        // 5. Lobby: applies cross-area reactor completion cleanly without touching non-lockdown transition doors.
        {
            ArkLevelTransitionDoor lobbyTransitionDoor;
            entities.ClearDoors();
            entities.RegisterDoor(0x4D9C80B7264C5C56ULL, &lobbyTransitionDoor);

            ModMain lobbyPeer;
            lobbyPeer.m_localLevelName = "campaign/research/lobby";
            lobbyPeer.m_localLevelId = HashNormalizedLevelName("campaign/research/lobby");
            for (const auto& event : powerPlant.sent)
                lobbyPeer.HandleStoryEvent(event);
            assert(lobbyPeer.nativeApply.size() == 7);
            assert(lobbyTransitionDoor.m_bInaccessible && lobbyTransitionDoor.refreshes == 0);
        }

        // 6. Older save load & world epoch rewind drop reactor completion (live and deferred).
        {
            ArkLevelTransitionDoor rewindDoor;
            entities.ClearDoors();
            entities.RegisterDoor(kLifeSupportLobbyDoorGuid, &rewindDoor);

            ModMain olderSave;
            olderSave.m_localLevelName = kLifeSupportLevel;
            olderSave.m_localLevelId = lifeSupportLevelId;
            olderSave.m_saveLoadGuardActive = true;
            olderSave.HandleStoryEvent(powerPlant.sent.front());
            assert(olderSave.m_lastStoryEvent == "drop_reactor_completion_during_save_load");
            assert(olderSave.nativeApply.empty() && olderSave.m_pendingStoryEvents.empty());
            olderSave.m_saveLoadGuardActive = false;
            ++olderSave.m_localWorldEpoch;
            olderSave.HandleStoryEvent(powerPlant.sent.front());
            assert(olderSave.nativeApply.empty() && olderSave.m_pendingStoryEvents.empty() && rewindDoor.refreshes == 0);

            // Already-deferred reactor completion invalidated by an older-save epoch bump.
            ModMain deferredRewind;
            deferredRewind.m_localLevelName = kLifeSupportLevel;
            deferredRewind.m_localLevelId = lifeSupportLevelId;
            deferredRewind.m_arkLevelTransitionLoadActive = true;
            deferredRewind.HandleStoryEvent(powerPlant.sent.front());
            assert(deferredRewind.m_pendingStoryEvents.size() == 1);
            ++deferredRewind.m_localWorldEpoch;
            deferredRewind.m_arkLevelTransitionLoadActive = false;
            deferredRewind.FlushPendingStoryEvents();
            assert(deferredRewind.m_pendingStoryEvents.empty() && deferredRewind.nativeApply.empty() && rewindDoor.refreshes == 0);
        }

        // 7. Failed ApplyStoryEventMutation does not refresh doors; guarded call fault leaves door intact.
        {
            ArkLevelTransitionDoor readyDoor;
            entities.ClearDoors();
            entities.RegisterDoor(kLifeSupportLobbyDoorGuid, &readyDoor);

            ModMain ready;
            ready.m_localLevelName = kLifeSupportLevel;
            ready.m_localLevelId = lifeSupportLevelId;
            ready.applySucceeds = false;
            ready.HandleStoryEvent(powerPlant.sent.front());
            assert(readyDoor.m_bInaccessible && readyDoor.refreshes == 0);
            ready.applySucceeds = true;
            failGuardedCalls = true;
            ready.HandleStoryEvent(powerPlant.sent.front());
            assert(readyDoor.m_bInaccessible && readyDoor.refreshes == 0);
            failGuardedCalls = false;
            auto retry = powerPlant.sent.front();
            ++retry.eventId;
            ready.HandleStoryEvent(retry);
            assert(!readyDoor.m_bInaccessible && readyDoor.locked && readyDoor.refreshes == 1);
        }

        // 8. Send-side guard: block outbound reactorCompletion during ANY load state
        // (including m_saveLoadGuardActive && m_arkLevelTransitionLoadActive!).
        powerPlant.m_saveLoadGuardActive = true;
        powerPlant.m_arkLevelTransitionLoadActive = false;
        assert(!powerPlant.QueueLocalStoryEventForHook(kStoryEventGlobalBool, kDeepStorageLockdownToken, 0, 0, "save restore"));
        powerPlant.m_arkLevelTransitionLoadActive = true;
        assert(!powerPlant.QueueLocalStoryEventForHook(kStoryEventGlobalBool, kDeepStorageLockdownToken, 0, 0, "transition + save load"));
        powerPlant.m_saveLoadGuardActive = false;
        assert(!powerPlant.QueueLocalStoryEventForHook(kStoryEventGlobalBool, kDeepStorageLockdownToken, 0, 0, "transition load"));
        powerPlant.m_arkLevelTransitionLoadActive = false;
        powerPlant.m_pendingPostLoadResync = true;
        assert(!powerPlant.QueueLocalStoryEventForHook(kStoryEventGlobalBool, kDeepStorageLockdownToken, 0, 0, "post load resync"));
        powerPlant.m_pendingPostLoadResync = false;
        powerPlant.m_localLevelId = lifeSupportLevelId;
        assert(!powerPlant.QueueLocalStoryEventForHook(kStoryEventGlobalBool, kDeepStorageLockdownToken, 0, 0, "wrong source area"));
    }

    // Cook's Request regulator lifecycle crosses areas cleanly across Arboretum and Crew Quarters,
    // validates counts and source areas strictly, survives native area transitions and !IsGameReady(),
    // blocks outbound emits during any load, drops on older save loads, and guards receiver terminal
    // and unassigned states so a failed/completed/repaired/unassigned quest is never resurrected.
    constexpr uint64_t arboretumLevelId = HashNormalizedLevelName(kArboretumLevel);
    constexpr uint64_t crewQuartersLevelId = HashNormalizedLevelName(kCrewQuartersLevel);
    constexpr uint64_t lobbyLevelId = HashNormalizedLevelName("campaign/research/lobby");
    constexpr auto taskActive = static_cast<int32_t>(EArkObjectiveTaskState::ACTIVE);
    constexpr auto taskInactive = static_cast<int32_t>(EArkObjectiveTaskState::INACTIVE);
    constexpr auto taskFailed = static_cast<int32_t>(EArkObjectiveTaskState::FAILED);
    constexpr auto objectiveAssigned = static_cast<int32_t>(EArkObjectiveState::ASSIGNED);
    constexpr auto objectiveFailed = static_cast<int32_t>(EArkObjectiveState::FAILED);

    const std::tuple<uint16_t, uint64_t, int32_t> arboretumPickupEvents[] = {
        {kStoryEventTaskCompleted, kFindRegulatorTask, taskCompleted},
        {kStoryEventTaskActivated, kInstallRegulatorTask, taskActive},
    };
    const std::tuple<uint16_t, uint64_t, int32_t> crewQuartersLifecycleEvents[] = {
        {kStoryEventTaskCompleted, kInstallRegulatorTask, taskCompleted},
        {kStoryEventTaskDeactivated, kRepairRegulatorTask, taskInactive},
        {kStoryEventTaskDeactivated, kFindRegulatorTask, taskInactive},
        {kStoryEventTaskCompleted, kRepairRegulatorTask, taskCompleted},
        {kStoryEventTaskFailed, kFindRegulatorTask, taskFailed},
        {kStoryEventTaskFailed, kInstallRegulatorTask, taskFailed},
        {kStoryEventTaskFailed, kRepairRegulatorTask, taskFailed},
        {kStoryEventObjectiveCompleted, kCookRequestObjective, objectiveCompleted},
        {kStoryEventObjectiveFailed, kCookRequestObjective, objectiveFailed},
    };

    // Strict source-level and state-count validation in IsCookRegulatorStoryEvent.
    for (const auto& [kind, id, value] : arboretumPickupEvents)
    {
        assert(IsCookRegulatorStoryEvent(kind, id, value, arboretumLevelId));
        assert(!IsCookRegulatorStoryEvent(kind, id, value, crewQuartersLevelId));
        assert(!IsCookRegulatorStoryEvent(kind, id, value, lobbyLevelId));
        assert(!IsCookRegulatorStoryEvent(kind, id, value + 1, arboretumLevelId));
        assert(!IsCookRegulatorStoryEvent(kind, id, value - 1, arboretumLevelId));
    }
    for (const auto& [kind, id, value] : crewQuartersLifecycleEvents)
    {
        assert(IsCookRegulatorStoryEvent(kind, id, value, crewQuartersLevelId));
        assert(!IsCookRegulatorStoryEvent(kind, id, value, arboretumLevelId));
        assert(!IsCookRegulatorStoryEvent(kind, id, value, lobbyLevelId));
        assert(!IsCookRegulatorStoryEvent(kind, id, value + 1, crewQuartersLevelId));
        assert(!IsCookRegulatorStoryEvent(kind, id, value - 1, crewQuartersLevelId));
    }
    assert(!IsCookRegulatorStoryEvent(kStoryEventTaskActivated, kFindRegulatorTask, taskActive, arboretumLevelId));
    assert(!IsCookRegulatorStoryEvent(kStoryEventTaskActivated, kFindRegulatorTask, taskActive, crewQuartersLevelId));
    assert(!IsCookRegulatorStoryEvent(kStoryEventObjectiveAssigned, kCookRequestObjective, objectiveAssigned, crewQuartersLevelId));

    auto initAssignedCookQuest = [](ModMain& peer) {
        peer.objectives.objectiveStates[kCookRequestObjective] = EArkObjectiveState::ASSIGNED;
        peer.objectives.taskStates[kFindRegulatorTask] = EArkObjectiveTaskState::ACTIVE;
        peer.objectives.taskStates[kInstallRegulatorTask] = EArkObjectiveTaskState::INACTIVE;
        peer.objectives.taskStates[kRepairRegulatorTask] = EArkObjectiveTaskState::ACTIVE;
    };

    for (const auto pickupRole : {CoopNetworkMode::Host, CoopNetworkMode::Client})
    {
        const auto otherRole = pickupRole == CoopNetworkMode::Host ? CoopNetworkMode::Client : CoopNetworkMode::Host;

        ModMain pickingUp;
        pickingUp.m_networkMode = pickupRole;
        pickingUp.m_localLevelName = kArboretumLevel;
        pickingUp.m_localLevelId = arboretumLevelId;
        assert(pickingUp.QueueLocalStoryEventForHook(kStoryEventTaskCompleted, kFindRegulatorTask, taskCompleted, 0, "regulator pickup"));
        assert(pickingUp.QueueLocalStoryEventForHook(kStoryEventTaskActivated, kInstallRegulatorTask, taskActive, 0, "regulator pickup"));
        assert(pickingUp.sent.size() == 2);

        // Host broadcast & relay reach off-area/loading peers in the same world epoch.
        {
            ModMain hostRouter;
            hostRouter.m_networkMode = CoopNetworkMode::Host;
            const RemotePeerSession sender{11, 1, 6, false, 0, 1, kArboretumLevel};
            hostRouter.m_remotePeers = {
                {2, {12, 1, 6, false, 0, 2, kCrewQuartersLevel}},
                {3, {34, 1, 5, true, 0, 3, kCrewQuartersLevel}},
            };
            const auto& firstPickup = pickingUp.sent.front();
            assert(IsTravelSafeStoryPayload(wireKind, &firstPickup, sizeof(firstPickup)));
            assert(hostRouter.SendReliablePayloadTo(wireKind, &firstPickup, sizeof(firstPickup), 1, 1, "cook pickup"));
            assert(hostRouter.queuedAddresses == std::vector<uint32_t>{12});
            hostRouter.queuedAddresses.clear();
            ReliableEnvelopePacket relayEnv;
            relayEnv.payloadType = wireKind;
            relayEnv.payloadSize = sizeof(firstPickup);
            std::memcpy(relayEnv.payload, &firstPickup, sizeof(firstPickup));
            hostRouter.m_remotePeers.push_back({1, sender});
            hostRouter.RelaySharedAccessGrant(relayEnv, sender);
            assert(hostRouter.queuedAddresses == std::vector<uint32_t>{12});
        }

        // 1. Standard split-area pickup (Arboretum -> Crew Quarters): idle peer applies cleanly and deduplicates.
        ModMain waiting;
        waiting.m_networkMode = otherRole;
        waiting.m_localLevelName = kCrewQuartersLevel;
        waiting.m_localLevelId = crewQuartersLevelId;
        waiting.save = pickingUp.save + 1;
        initAssignedCookQuest(waiting);
        for (const auto& event : pickingUp.sent)
        {
            waiting.HandleStoryEvent(event);
            waiting.HandleStoryEvent(event);
        }
        assert(waiting.nativeApply.size() == 2);
        assert(waiting.nativeApply[0].targetId == kFindRegulatorTask);
        assert(waiting.nativeApply[1].targetId == kInstallRegulatorTask);
        assert(waiting.objectives.taskStates[kFindRegulatorTask] == EArkObjectiveTaskState::COMPLETED);
        assert(waiting.objectives.taskStates[kInstallRegulatorTask] == EArkObjectiveTaskState::ACTIVE);

        // 2. Receiver during native area transition AND !IsGameReady() defers cleanly, then flushes.
        ModMain loading;
        loading.m_networkMode = otherRole;
        loading.m_localLevelName = kCrewQuartersLevel;
        loading.m_localLevelId = crewQuartersLevelId;
        loading.save = pickingUp.save + 1;
        initAssignedCookQuest(loading);
        loading.m_saveLoadGuardActive = loading.m_arkLevelTransitionLoadActive = loading.m_pendingPostLoadResync = true;
        for (const auto& event : pickingUp.sent)
        {
            ReliableEnvelopePacket envelope{};
            envelope.payloadType = wireKind;
            envelope.payloadSize = sizeof(event);
            std::memcpy(envelope.payload, &event, sizeof(event));
            assert(!loading.RetireDuringLoad(envelope));
            loading.DispatchStoryEvent(PacketType::StoryEvent, envelope.payload, envelope.payloadSize);
            assert(loading.m_lastStoryEvent == "deferred_cook_regulator_during_area_load");
        }
        assert(loading.nativeApply.empty() && loading.m_pendingStoryEvents.size() == 2);
        loading.m_saveLoadGuardActive = loading.m_arkLevelTransitionLoadActive = false;
        loading.FlushPendingStoryEvents();
        assert(loading.nativeApply.empty() && loading.m_pendingStoryEvents.size() == 2);
        loading.m_pendingPostLoadResync = false;

        // 3. Older save load drops live and deferred Cook regulator events.
        {
            ModMain rolledBack = loading;
            rolledBack.m_saveLoadGuardActive = true;
            rolledBack.HandleStoryEvent(pickingUp.sent.front());
            assert(rolledBack.m_lastStoryEvent == "drop_cook_regulator_during_save_load");
            rolledBack.m_saveLoadGuardActive = false;
            ++rolledBack.m_localWorldEpoch;
            rolledBack.FlushPendingStoryEvents();
            rolledBack.HandleStoryEvent(pickingUp.sent.back());
            assert(rolledBack.nativeApply.empty() && rolledBack.m_pendingStoryEvents.empty());
        }

        gameReady = false;
        loading.FlushPendingStoryEvents();
        assert(loading.nativeApply.empty() && loading.m_pendingStoryEvents.size() == 2);
        gameReady = true;
        loading.FlushPendingStoryEvents();
        assert(loading.nativeApply.size() == 2 && loading.m_pendingStoryEvents.empty());
        assert(loading.nativeApply[0].targetId == kFindRegulatorTask && loading.nativeApply[1].targetId == kInstallRegulatorTask);

        // Direct arrival while !IsGameReady() (not loading) defers and applies when ready.
        {
            ModMain notReady;
            notReady.m_networkMode = otherRole;
            notReady.m_localLevelName = kCrewQuartersLevel;
            notReady.m_localLevelId = crewQuartersLevelId;
            initAssignedCookQuest(notReady);
            gameReady = false;
            notReady.HandleStoryEvent(pickingUp.sent.front());
            assert(notReady.m_lastStoryEvent == "deferred_cook_regulator_during_area_load");
            assert(notReady.nativeApply.empty() && notReady.m_pendingStoryEvents.size() == 1);
            gameReady = true;
            notReady.FlushPendingStoryEvents();
            assert(notReady.nativeApply.size() == 1 && notReady.m_pendingStoryEvents.empty());
        }

        // 4. Receiver-side guard: Cook dead (objective FAILED) must NEVER resurrect kInstallRegulatorTask!
        {
            ModMain cookDead;
            cookDead.m_networkMode = otherRole;
            cookDead.m_localLevelName = kCrewQuartersLevel;
            cookDead.m_localLevelId = crewQuartersLevelId;
            cookDead.objectives.objectiveStates[kCookRequestObjective] = EArkObjectiveState::FAILED;
            cookDead.objectives.taskStates[kFindRegulatorTask] = EArkObjectiveTaskState::FAILED;
            cookDead.objectives.taskStates[kInstallRegulatorTask] = EArkObjectiveTaskState::INACTIVE;
            for (const auto& event : pickingUp.sent)
            {
                cookDead.HandleStoryEvent(event);
                assert(cookDead.lastApplyDetail == "cook_request_objective_already_failed");
                assert(cookDead.m_appliedStoryEventIds.count(event.eventId) == 1);
            }
            assert(cookDead.nativeApply.empty() && cookDead.m_storyEventFailures == 0);
            assert(cookDead.objectives.objectiveStates[kCookRequestObjective] == EArkObjectiveState::FAILED);
            assert(cookDead.objectives.taskStates[kInstallRegulatorTask] == EArkObjectiveTaskState::INACTIVE);
        }

        // 5. Receiver-side guard: objective already COMPLETED must NEVER be resurrected or failed!
        {
            ModMain questDone;
            questDone.m_networkMode = otherRole;
            questDone.m_localLevelName = kCrewQuartersLevel;
            questDone.m_localLevelId = crewQuartersLevelId;
            questDone.objectives.objectiveStates[kCookRequestObjective] = EArkObjectiveState::COMPLETED;
            questDone.objectives.taskStates[kFindRegulatorTask] = EArkObjectiveTaskState::COMPLETED;
            questDone.objectives.taskStates[kInstallRegulatorTask] = EArkObjectiveTaskState::COMPLETED;
            for (const auto& event : pickingUp.sent)
            {
                questDone.HandleStoryEvent(event);
                assert(questDone.lastApplyDetail == "cook_request_objective_already_completed");
                assert(questDone.m_appliedStoryEventIds.count(event.eventId) == 1);
            }
            assert(questDone.nativeApply.empty() && questDone.m_storyEventFailures == 0);
        }

        // 6. Receiver-side guard: unassigned / cancelled parent objective must NOT create orphaned task state!
        for (const auto unassignedState : {EArkObjectiveState::UNASSIGNED, EArkObjectiveState::CANCELLED})
        {
            ModMain unassignedPeer;
            unassignedPeer.m_networkMode = otherRole;
            unassignedPeer.m_localLevelName = "campaign/research/lobby";
            unassignedPeer.m_localLevelId = lobbyLevelId;
            unassignedPeer.objectives.objectiveStates[kCookRequestObjective] = unassignedState;
            unassignedPeer.objectives.taskStates[kFindRegulatorTask] = EArkObjectiveTaskState::INACTIVE;
            unassignedPeer.objectives.taskStates[kInstallRegulatorTask] = EArkObjectiveTaskState::INACTIVE;
            for (const auto& event : pickingUp.sent)
            {
                unassignedPeer.HandleStoryEvent(event);
                assert(unassignedPeer.lastApplyDetail == "cook_request_objective_unassigned");
                assert(unassignedPeer.m_appliedStoryEventIds.count(event.eventId) == 1);
            }
            assert(unassignedPeer.nativeApply.empty() && unassignedPeer.m_storyEventFailures == 0);
            assert(unassignedPeer.objectives.taskStates[kInstallRegulatorTask] == EArkObjectiveTaskState::INACTIVE);
        }

        // 7. Receiver-side guard: already-completed kInstallRegulatorTask is NEVER rewound to ACTIVE,
        // and already-repaired kRepairRegulatorTask blocks stale Arboretum pickup events!
        {
            ModMain alreadyInstalled;
            alreadyInstalled.m_networkMode = otherRole;
            alreadyInstalled.m_localLevelName = kCrewQuartersLevel;
            alreadyInstalled.m_localLevelId = crewQuartersLevelId;
            alreadyInstalled.objectives.objectiveStates[kCookRequestObjective] = EArkObjectiveState::ASSIGNED;
            alreadyInstalled.objectives.taskStates[kFindRegulatorTask] = EArkObjectiveTaskState::ACTIVE;
            alreadyInstalled.objectives.taskStates[kInstallRegulatorTask] = EArkObjectiveTaskState::COMPLETED;
            alreadyInstalled.objectives.taskStates[kRepairRegulatorTask] = EArkObjectiveTaskState::INACTIVE;
            alreadyInstalled.HandleStoryEvent(pickingUp.sent[0]);
            assert(alreadyInstalled.lastApplyDetail == "cook_install_task_already_terminal");
            alreadyInstalled.HandleStoryEvent(pickingUp.sent[1]);
            assert(alreadyInstalled.lastApplyDetail == "cook_regulator_task_already_terminal");
            assert(alreadyInstalled.nativeApply.empty() && alreadyInstalled.m_storyEventFailures == 0);
            assert(alreadyInstalled.objectives.taskStates[kInstallRegulatorTask] == EArkObjectiveTaskState::COMPLETED);

            ModMain alreadyRepaired;
            alreadyRepaired.m_networkMode = otherRole;
            alreadyRepaired.m_localLevelName = kCrewQuartersLevel;
            alreadyRepaired.m_localLevelId = crewQuartersLevelId;
            alreadyRepaired.objectives.objectiveStates[kCookRequestObjective] = EArkObjectiveState::ASSIGNED;
            alreadyRepaired.objectives.taskStates[kFindRegulatorTask] = EArkObjectiveTaskState::INACTIVE;
            alreadyRepaired.objectives.taskStates[kInstallRegulatorTask] = EArkObjectiveTaskState::INACTIVE;
            alreadyRepaired.objectives.taskStates[kRepairRegulatorTask] = EArkObjectiveTaskState::COMPLETED;
            for (const auto& event : pickingUp.sent)
            {
                alreadyRepaired.HandleStoryEvent(event);
                assert(alreadyRepaired.lastApplyDetail == "cook_repair_task_already_terminal");
            }
            assert(alreadyRepaired.nativeApply.empty() && alreadyRepaired.m_storyEventFailures == 0);
            assert(alreadyRepaired.objectives.taskStates[kInstallRegulatorTask] == EArkObjectiveTaskState::INACTIVE);
        }

        // 8. Guarded objective read fault fails closed without blindly mutating.
        {
            ModMain unreadable;
            unreadable.m_networkMode = otherRole;
            unreadable.m_localLevelName = kCrewQuartersLevel;
            unreadable.m_localLevelId = crewQuartersLevelId;
            initAssignedCookQuest(unreadable);
            failGuardedCalls = true;
            unreadable.HandleStoryEvent(pickingUp.sent.front());
            failGuardedCalls = false;
            assert(unreadable.lastApplyDetail == "cook_request_objective_state_unreadable");
            assert(unreadable.nativeApply.empty() && unreadable.m_storyEventFailures == 0);
        }

        // 9. Cross-area Crew Quarters lifecycle -> Arboretum / Lobby:
        //    (a) Install regulator + complete objective.
        {
            ModMain crewInstaller;
            crewInstaller.m_networkMode = pickupRole;
            crewInstaller.m_localLevelName = kCrewQuartersLevel;
            crewInstaller.m_localLevelId = crewQuartersLevelId;
            assert(crewInstaller.QueueLocalStoryEventForHook(kStoryEventTaskCompleted, kInstallRegulatorTask, taskCompleted, 0, "install regulator"));
            assert(crewInstaller.QueueLocalStoryEventForHook(kStoryEventTaskDeactivated, kRepairRegulatorTask, taskInactive, 0, "deactivate repair"));
            assert(crewInstaller.QueueLocalStoryEventForHook(kStoryEventObjectiveCompleted, kCookRequestObjective, objectiveCompleted, 0, "complete cook quest"));
            assert(crewInstaller.sent.size() == 3);

            ModMain arbPeer;
            arbPeer.m_networkMode = otherRole;
            arbPeer.m_localLevelName = kArboretumLevel;
            arbPeer.m_localLevelId = arboretumLevelId;
            arbPeer.objectives.objectiveStates[kCookRequestObjective] = EArkObjectiveState::ASSIGNED;
            arbPeer.objectives.taskStates[kFindRegulatorTask] = EArkObjectiveTaskState::COMPLETED;
            arbPeer.objectives.taskStates[kInstallRegulatorTask] = EArkObjectiveTaskState::ACTIVE;
            arbPeer.objectives.taskStates[kRepairRegulatorTask] = EArkObjectiveTaskState::ACTIVE;
            for (const auto& event : crewInstaller.sent)
                arbPeer.HandleStoryEvent(event);
            assert(arbPeer.nativeApply.size() == 3);
            assert(arbPeer.objectives.taskStates[kInstallRegulatorTask] == EArkObjectiveTaskState::COMPLETED);
            assert(arbPeer.objectives.taskStates[kRepairRegulatorTask] == EArkObjectiveTaskState::INACTIVE);
            assert(arbPeer.objectives.objectiveStates[kCookRequestObjective] == EArkObjectiveState::COMPLETED);

            // Late failure after completion must NOT overwrite COMPLETED!
            ModMain lateFailSource;
            lateFailSource.m_networkMode = pickupRole;
            lateFailSource.m_localLevelName = kCrewQuartersLevel;
            lateFailSource.m_localLevelId = crewQuartersLevelId;
            assert(lateFailSource.QueueLocalStoryEventForHook(kStoryEventObjectiveFailed, kCookRequestObjective, objectiveFailed, 0, "late fail"));
            auto lateFail = lateFailSource.sent.back();
            lateFail.eventId += 100;
            arbPeer.HandleStoryEvent(lateFail);
            assert(arbPeer.lastApplyDetail == "cook_request_objective_already_completed");
            assert(arbPeer.nativeApply.size() == 3);
            assert(arbPeer.objectives.objectiveStates[kCookRequestObjective] == EArkObjectiveState::COMPLETED);
        }

        //    (b) Repair broken regulator directly in Crew Quarters -> clears FetchFromHydro in Arboretum.
        {
            ModMain crewRepairer;
            crewRepairer.m_networkMode = pickupRole;
            crewRepairer.m_localLevelName = kCrewQuartersLevel;
            crewRepairer.m_localLevelId = crewQuartersLevelId;
            assert(crewRepairer.QueueLocalStoryEventForHook(kStoryEventTaskDeactivated, kFindRegulatorTask, taskInactive, 0, "repair clears fetch"));
            assert(crewRepairer.QueueLocalStoryEventForHook(kStoryEventTaskCompleted, kRepairRegulatorTask, taskCompleted, 0, "repair complete"));

            ModMain arbPeer;
            arbPeer.m_networkMode = otherRole;
            arbPeer.m_localLevelName = kArboretumLevel;
            arbPeer.m_localLevelId = arboretumLevelId;
            initAssignedCookQuest(arbPeer);
            for (const auto& event : crewRepairer.sent)
                arbPeer.HandleStoryEvent(event);
            assert(arbPeer.nativeApply.size() == 2);
            assert(arbPeer.objectives.taskStates[kFindRegulatorTask] == EArkObjectiveTaskState::INACTIVE);
            assert(arbPeer.objectives.taskStates[kRepairRegulatorTask] == EArkObjectiveTaskState::COMPLETED);
        }

        //    (c) Cook dies in Crew Quarters (ObjectiveFailed first, then TaskFailed) -> cleanly fails active task in Arboretum
        //        and ignores inactive task fails and late pickup packets.
        {
            ModMain crewCookDeath;
            crewCookDeath.m_networkMode = pickupRole;
            crewCookDeath.m_localLevelName = kCrewQuartersLevel;
            crewCookDeath.m_localLevelId = crewQuartersLevelId;
            assert(crewCookDeath.QueueLocalStoryEventForHook(kStoryEventObjectiveFailed, kCookRequestObjective, objectiveFailed, 0, "cook killed"));
            assert(crewCookDeath.QueueLocalStoryEventForHook(kStoryEventTaskFailed, kFindRegulatorTask, taskFailed, 0, "fail active find"));
            assert(crewCookDeath.QueueLocalStoryEventForHook(kStoryEventTaskFailed, kInstallRegulatorTask, taskFailed, 0, "fail inactive install"));

            ModMain arbPeer;
            arbPeer.m_networkMode = otherRole;
            arbPeer.m_localLevelName = kArboretumLevel;
            arbPeer.m_localLevelId = arboretumLevelId;
            initAssignedCookQuest(arbPeer);
            arbPeer.HandleStoryEvent(crewCookDeath.sent[0]);
            arbPeer.HandleStoryEvent(crewCookDeath.sent[1]);
            arbPeer.HandleStoryEvent(crewCookDeath.sent[2]);
            assert(arbPeer.nativeApply.size() == 2);
            assert(arbPeer.objectives.objectiveStates[kCookRequestObjective] == EArkObjectiveState::FAILED);
            assert(arbPeer.objectives.taskStates[kFindRegulatorTask] == EArkObjectiveTaskState::FAILED);
            assert(arbPeer.objectives.taskStates[kInstallRegulatorTask] == EArkObjectiveTaskState::INACTIVE);
            assert(arbPeer.lastApplyDetail == "cook_request_objective_already_failed");

            // Late Arboretum pickup after Cook death is safely skipped!
            auto latePickup = pickingUp.sent.back();
            latePickup.eventId += 200;
            arbPeer.HandleStoryEvent(latePickup);
            assert(arbPeer.lastApplyDetail == "cook_request_objective_already_failed");
            assert(arbPeer.nativeApply.size() == 2);
        }

        // 10. Send-side guard: block outbound cookRegulator during ANY load state
        //     (including m_saveLoadGuardActive && m_arkLevelTransitionLoadActive!).
        pickingUp.m_saveLoadGuardActive = true;
        pickingUp.m_arkLevelTransitionLoadActive = false;
        assert(!pickingUp.QueueLocalStoryEventForHook(kStoryEventTaskCompleted, kFindRegulatorTask, taskCompleted, 0, "save restore"));
        pickingUp.m_arkLevelTransitionLoadActive = true;
        assert(!pickingUp.QueueLocalStoryEventForHook(kStoryEventTaskCompleted, kFindRegulatorTask, taskCompleted, 0, "transition + save load"));
        assert(!pickingUp.QueueLocalStoryEventForHook(kStoryEventTaskActivated, kInstallRegulatorTask, taskActive, 0, "transition + save load"));
        pickingUp.m_saveLoadGuardActive = false;
        assert(!pickingUp.QueueLocalStoryEventForHook(kStoryEventTaskCompleted, kFindRegulatorTask, taskCompleted, 0, "transition load"));
        pickingUp.m_arkLevelTransitionLoadActive = false;
        pickingUp.m_pendingPostLoadResync = true;
        assert(!pickingUp.QueueLocalStoryEventForHook(kStoryEventTaskCompleted, kFindRegulatorTask, taskCompleted, 0, "post load resync"));
        pickingUp.m_pendingPostLoadResync = false;

        // Crew Quarters send-side load guard as well.
        ModMain crewLoading;
        crewLoading.m_networkMode = pickupRole;
        crewLoading.m_localLevelName = kCrewQuartersLevel;
        crewLoading.m_localLevelId = crewQuartersLevelId;
        crewLoading.m_saveLoadGuardActive = crewLoading.m_arkLevelTransitionLoadActive = true;
        assert(!crewLoading.QueueLocalStoryEventForHook(kStoryEventTaskCompleted, kInstallRegulatorTask, taskCompleted, 0, "transition + save load"));
        assert(!crewLoading.QueueLocalStoryEventForHook(kStoryEventObjectiveCompleted, kCookRequestObjective, objectiveCompleted, 0, "transition + save load"));

        // Non-matching Cook mutations remain area-scoped and skip on other areas.
        auto otherMutation = pickingUp.sent.front();
        otherMutation.eventId += 50;
        otherMutation.levelId = crewQuartersLevelId; // kFindRegulatorTask COMPLETED is only cross-area from Arboretum.
        waiting.m_localLevelId = arboretumLevelId;
        waiting.HandleStoryEvent(otherMutation);
        assert(waiting.nativeApply.size() == 2 && waiting.m_lastStoryEvent == "skip_journal_update_other_area");
    }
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
    print("Story routing: shared access, native travel, Cargo arrival/early exit, reactor completion, Cook regulator, and rewind passed")


if __name__ == "__main__":
    main()
