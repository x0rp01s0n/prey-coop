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
    flush = section("void ModMain::FlushPendingStoryEvents()", "void ModMain::HandleStoryEvent(")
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
enum class EArkObjectiveTaskState { ACTIVE = 0, INACTIVE = 1, COMPLETED = 2, FAILED = 3 };
enum class EArkObjectiveState { COMPLETED = 2 };
struct ArkObjectiveComponent { EArkObjectiveTaskState taskState = EArkObjectiveTaskState::ACTIVE; };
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
bool TryReadStoryTaskState(const ArkObjectiveComponent* objectives, uint64_t, int& state, const char*, void*)
{
    state = static_cast<int>(objectives->taskState);
    return true;
}
""" + cargo_ids + access + r"""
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
struct IEntityFlowGraphProxy
{
    IFlowGraph* graph = nullptr;
    IFlowGraph* GetFlowGraph() { return graph; }
    IEntityFlowGraphProxy* GetProxy(int type) { return type == ENTITY_PROXY_FLOWGRAPH ? this : nullptr; }
};
using IEntity = IEntityFlowGraphProxy;
IFlowGraph cargoGraph;
struct EntitySystem
{
    IEntityFlowGraphProxy proxy{&cargoGraph};
    EntityId FindEntityByGuid(uint64_t guid) { return guid == kCargoBayLifeSupportDoor ? 7 : guid == kCargoBayTransitionsGraph ? 8 : 0; }
    IEntity* GetEntity(EntityId id) { return id == 8 ? &proxy : nullptr; }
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
    std::set<uint64_t> m_appliedStoryEventIds;
    struct PendingStoryEvent { StoryEventPacket packet; bool keepUntilArea; };
    std::vector<PendingStoryEvent> m_pendingStoryEvents;
    std::vector<StoryEventPacket> sent;
    std::vector<StoryEventPacket> nativeApply;
    bool nativeTurretsReady = false;
    std::vector<uint64_t> nativeBayCompletionDescriptions;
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
    bool ApplyStoryEventMutation(const StoryEventPacket& packet, std::string& detail)
    {
        assert(m_applyingRemoteStoryEvent);
        if (IsCargoBayJournalPrerequisite(packet.eventKind, packet.targetId, packet.levelId))
            nativeTurretsReady = packet.count != 0;
        if (packet.eventKind == CoopProtocol::kStoryEventTaskCompleted && packet.targetId == kCargoBayOpenBayBTask)
        {
            // The native callback chooses the description before the next packet applies.
            nativeBayCompletionDescriptions.push_back(nativeTurretsReady
                ? kCargoBayShippingFinalTurretsDescription : kCargoBayEarlyExitDescription);
        }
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
    void FlushPendingStoryEvents();
};
""" + send + broadcast + receive + r"""
    std::string detail;
""" + apply + r"""
    assert(applied);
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

""" + flush + coalescing + r"""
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

    {
        ModMain hostInLobby;
        hostInLobby.m_networkMode = CoopNetworkMode::Host;
        hostInLobby.sameAreaReady = true;
        hostInLobby.m_localLevelId = 101;
        hostInLobby.m_localLevelName = "campaign/lobby";
        StoryEventPacket liveExam = {};
        liveExam.eventId = 999;
        liveExam.eventKind = kStoryEventLiveExamEntered;
        liveExam.targetId = 0x492643BCF6871AE4ULL;
        liveExam.count = 1;
        liveExam.worldEpoch = hostInLobby.m_localWorldEpoch;
        liveExam.levelId = 202; // Psychotronics
        liveExam.hostSaveKeyHash = hostInLobby.save;
        hostInLobby.HandleStoryEvent(liveExam);
        assert(hostInLobby.m_droppedStoryEventPackets == 0 &&
            hostInLobby.nativeApply.empty() &&
            hostInLobby.m_lastStoryEvent == "skip_live_exam_entered_other_area");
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
    print("Story routing: shared access, native travel, Cargo arrival and early exit, and rewind passed")


if __name__ == "__main__":
    main()
