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

    cargo_ids = section("constexpr char kCargoBayLevel[]", "constexpr uint64_t kCoopMainLiftOutageRemoteEventId")
    access = section("bool IsSharedAccessGrant(", "bool IsAreaScopedReliablePayload(")
    coalescing = section("bool IsSupersedableStoryPacket(", "ReliableSemanticKey BuildReliableSemanticKey(")
    send = section("bool ModMain::QueueLocalStoryEventForHook(", "std::vector<Vec3> ModMain::GetDoorPlayerPositions(")
    receive = section("void ModMain::HandleStoryEvent(", "    // A remote peer may commit conversation completion")
    broadcast = section("bool ModMain::SendReliablePayloadTo(", "bool ModMain::QueueReliablePayloadToEndpoint(")
    envelope = section("    if (!isCrossWorldControlPayload &&\n        !IsTravelSafeStoryPayload", "    {\n")
    relay = section("    const bool travelSafeStory = IsTravelSafeStoryPayload(packet.payloadType", "\n}\n")
    coral = section("void ModMain::SerializeCoralQuestScans(", "void ModMain::ApplyPendingCoralQuestScans(")
    coral += section("void ModMain::ApplyPendingCoralQuestScans(", "\n}\n") + "\n}\n"
    coral_receive = section("bool ModMain::ApplyStoryEventMutation(", "    ArkPlayer* player =")
    coral_topic_filter = section("bool CoralScanNodeMatchesTopic(", "bool ActivateCoralQuestOutput(")
    load_guard_coral_clear = section(
        "    if (!arkLevelTransitionComplete)\n    {\n        m_pendingCoralQuestScans = 0;",
        "    if (!loadFailed && !arkLevelTransitionComplete)")
    load_guard_begin = section(
        "void ModMain::BeginCoopLoadGuard(const char* reason)",
        "        m_liveExamEntered = false;")
    load_save_started_clear = section(
        "        if (systemEvent == ESYSTEM_EVENT_LOAD_SAVE_STARTED && !m_arkLevelTransitionLoadActive)",
        "        if (m_saveLoadGuardActive || systemEvent != ESYSTEM_EVENT_LOAD_SAVE_STARTED)")
    deep_storage_plot = section(
        "void ModMain::ResetDeepStoragePlot()",
        "bool ModMain::IsLocalStoryReadableComponent(")
    alex_started = section(
        "void ModMain::OnDeepStorageAlexStarted()",
        "    if (ShouldSuppressDialogueStoryEvent(id))")
    area_vault_guard = section(
        "bool ModMain::ApplyAreaObjectEventMutation(",
        "    if (packet.eventKind == CoopProtocol::kAreaObjectEventNpcPerformedNotice)")
    dispatch_start = source.index("void ModMain::HandleReliablePayload(")
    dispatch_start = source.index("    case CoopProtocol::PacketType::StoryEvent:", dispatch_start)
    dispatch = source[dispatch_start:source.index("    case CoopProtocol::PacketType::AreaObjectEvent:", dispatch_start)]
    flush = section("void ModMain::FlushPendingStoryEvents()", "void ModMain::HandleStoryEvent(")
    fixture = r"""
#include "CoopProtocol.h"
#include <algorithm>
#include <array>
#include <cassert>
#include <cctype>
#include <cstring>
#include <memory>
#include <set>
#include <string>
#include <string_view>
#include <tuple>
#include <utility>
#include <vector>

using CoopProtocol::PacketType;
using CoopProtocol::StoryEventPacket;
using string = std::string;
using TFlowNodeId = uint16_t;
using TFlowPortId = uint8_t;
using EntityId = uint32_t;
using EntityGUID = uint64_t;
constexpr EntityId INVALID_ENTITYID = 0;
enum class CoopNetworkMode { Off, Host, Client };
enum class EArkObjectiveTaskState { INACTIVE, ACTIVE, COMPLETED };
enum class EArkConversationStatus { started, completed, interrupted };
enum ESystemEvent { ESYSTEM_EVENT_LOAD_SAVE_STARTED = 1, ESYSTEM_EVENT_LEVEL_UNLOAD = 2 };
struct ArkResponseManager {};
constexpr uint64_t kCoralResearchTopic = 3149325216948275658ull;
constexpr uint64_t kCoralExteriorTask = 844024417286442820ull;
constexpr TFlowPortId kCoralScanCompletedPort = 3;
bool failNextGuardedVoidCall = false;
int guardedVoidCallFailuresRemaining = 0;
template <typename Func, typename Out>
bool TryGuardedCall(const char*, Func&& func, Out& out, std::string*)
{
    out = func();
    return true;
}
template <typename Func>
bool TryGuardedVoidCall(const char*, Func&& func, std::string* reason)
{
    if (failNextGuardedVoidCall || guardedVoidCallFailuresRemaining > 0)
    {
        failNextGuardedVoidCall = false;
        if (guardedVoidCallFailuresRemaining > 0)
            --guardedVoidCallFailuresRemaining;
        if (reason)
            *reason = "injected_seh_failure";
        return false;
    }
    func();
    return true;
}
std::string ToLowerAscii(std::string value)
{
    for (char& ch : value)
        ch = static_cast<char>(std::tolower(static_cast<unsigned char>(ch)));
    return value;
}
bool TryParseUint64(std::string_view text, uint64_t& outValue)
{
    if (text.empty())
        return false;
    uint64_t value = 0;
    for (const char ch : text)
    {
        if (ch < '0' || ch > '9')
            return false;
        const uint64_t digit = static_cast<uint64_t>(ch - '0');
        if (value > (UINT64_MAX - digit) / 10ull)
            return false;
        value = value * 10ull + digit;
    }
    outValue = value;
    return true;
}
struct TFlowInputData
{
    std::string value;
    bool convertible = true;
    bool GetValueWithConversion(string& out) const
    {
        if (!convertible)
            return false;
        out = value;
        return true;
    }
};
struct SInputPortConfig
{
    const char* name = nullptr;
};
struct SFlowNodeConfig
{
    const SInputPortConfig* pInputPorts = nullptr;
};
struct SFlowSystemVoid {};
struct SFlowAddress
{
    TFlowNodeId node = 0;
    TFlowPortId port = 0;
    bool isOutput = false;
    SFlowAddress() = default;
    SFlowAddress(TFlowNodeId n, TFlowPortId p, bool o) : node(n), port(p), isOutput(o) {}
};
struct IFlowEdgeIterator
{
    struct Edge
    {
        TFlowNodeId fromNodeId = 0;
        TFlowPortId fromPortId = 0;
        TFlowNodeId toNodeId = 0;
        TFlowPortId toPortId = 0;
    };
    std::vector<Edge> edges;
    size_t index = 0;
    bool Next(Edge& out)
    {
        if (index >= edges.size())
            return false;
        out = edges[index++];
        return true;
    }
};
struct ModMain;
ModMain* activeTestMod = nullptr;
struct IFlowGraph
{
    enum EFlowGraphType { eFGT_Default = 0, eFGT_GlobalAction = 1 };
    EFlowGraphType type = eFGT_GlobalAction;
    const char* nodeTypeName = "ArkPlayer:AlienScanEvent";
    std::vector<SInputPortConfig> inputPorts;
    std::vector<TFlowInputData> inputValues;
    struct NodeInfo
    {
        TFlowNodeId id = 0;
        const char* typeName = "";
        EntityId entityId = INVALID_ENTITYID;
        std::vector<SInputPortConfig> ports;
        std::vector<TFlowInputData> values;
    };
    std::vector<NodeInfo> nodes;
    std::vector<IFlowEdgeIterator::Edge> edges;
    int activateCalls = 0;
    bool sawApplyingRemoteStory = false;
    bool sawApplyingRemoteArea = false;
    SFlowAddress lastActivated{};

    const NodeInfo* FindNode(TFlowNodeId id) const
    {
        for (const auto& n : nodes)
            if (n.id == id)
                return &n;
        return nullptr;
    }
    EFlowGraphType GetType() const { return type; }
    const char* GetNodeTypeName(TFlowNodeId id) const
    {
        if (const auto* n = FindNode(id))
            return n->typeName;
        return nodeTypeName;
    }
    EntityId GetEntityId(TFlowNodeId id) const
    {
        if (const auto* n = FindNode(id))
            return n->entityId;
        return INVALID_ENTITYID;
    }
    void GetNodeConfiguration(TFlowNodeId id, SFlowNodeConfig& cfg) const
    {
        if (const auto* n = FindNode(id))
        {
            cfg.pInputPorts = n->ports.empty() ? nullptr : n->ports.data();
            return;
        }
        cfg.pInputPorts = inputPorts.empty() ? nullptr : inputPorts.data();
    }
    const TFlowInputData* GetInputValue(TFlowNodeId id, TFlowPortId port) const
    {
        if (const auto* n = FindNode(id))
            return port < n->values.size() ? &n->values[port] : nullptr;
        return port < inputValues.size() ? &inputValues[port] : nullptr;
    }
    std::unique_ptr<IFlowEdgeIterator> CreateEdgeIterator() const
    {
        auto it = std::make_unique<IFlowEdgeIterator>();
        it->edges = edges;
        return it;
    }
    void ActivatePort(SFlowAddress addr, SFlowSystemVoid);
};
bool FlowInputMatches(IFlowGraph& graph, TFlowNodeId nodeId, const char* portName, const std::string& expected)
{
    SFlowNodeConfig config{};
    graph.GetNodeConfiguration(nodeId, config);
    if (!config.pInputPorts)
        return false;
    for (uint16_t port = 0; port < 64 && config.pInputPorts[port].name; ++port)
    {
        if (ToLowerAscii(config.pInputPorts[port].name) != ToLowerAscii(portName))
            continue;
        const TFlowInputData* input = graph.GetInputValue(nodeId, static_cast<TFlowPortId>(port));
        string value;
        return input && input->GetValueWithConversion(value) &&
            ToLowerAscii(value) == ToLowerAscii(expected);
    }
    return false;
}
struct IEntity
{
    EntityId id = 99;
    EntityId GetId() const { return id; }
};
IEntity stubVaultButton{99};
int stubVaultInteractive = 1;
struct IEntitySystem
{
    uint64_t buttonGuid = 4934231888997069649ULL;
    EntityId FindEntityByGuid(EntityGUID guid) const { return guid == buttonGuid ? stubVaultButton.id : INVALID_ENTITYID; }
    IEntity* GetEntity(EntityId id) const { return id == stubVaultButton.id ? &stubVaultButton : nullptr; }
};
void* GetArkInteractiveObjectExtensionFromEntity(IEntity* e) { return e == &stubVaultButton ? &stubVaultInteractive : nullptr; }
struct IGameToken
{
    std::string value;
    bool boolValue = false;
    void SetValueAsString(const char* v) { value = v ? v : ""; }
};
struct IGameTokenSystem
{
    IGameToken destinationToken;
    IGameToken lockdownToken;
    IGameToken* FindToken(int id)
    {
        if (id == 101193842) return &destinationToken;
        if (id == 362247578) return &lockdownToken;
        return nullptr;
    }
};
bool TryReadStoryGlobalBoolToken(IGameToken* tok, bool& out, const char*, std::string*)
{
    if (!tok) return false;
    out = tok->boolValue;
    return true;
}
struct IGameFramework
{
    int scheduledEndLevelCount = 0;
    std::string lastScheduledLevel;
    void ScheduleEndLevel(const char* lvl)
    {
        ++scheduledEndLevelCount;
        lastScheduledLevel = lvl ? lvl : "";
    }
};
using CCryAction = IGameFramework;
struct IGame
{
    IGameFramework framework;
    IGameFramework* GetIGameFramework() { return &framework; }
};
struct MockEnv
{
    IEntitySystem entitySystem;
    IGame game;
    IEntitySystem* pEntitySystem = &entitySystem;
    IGame* pGame = &game;
};
MockEnv engine;
MockEnv* gEnv = &engine;
IFlowGraph* activeLockdownGraph = nullptr;
IFlowGraph* activeVaultGraph = nullptr;
IFlowGraph* FindAuthoredEntityGraph(uint64_t guid)
{
    if (guid == 0x49202970879F5AB6ULL) return activeLockdownGraph;
    if (guid == 0x4DFBEBA0148F00F0ULL) return activeVaultGraph;
    return nullptr;
}
struct HookArkInteractiveObjectActivate
{
    int invokeCalls = 0;
    bool sawApplyingRemoteStory = false;
    bool sawApplyingRemoteArea = false;
    void InvokeOrig(void*, bool, bool, bool);
};
HookArkInteractiveObjectActivate s_hookArkInteractiveObjectActivate;
constexpr int eST_SaveGame = 1;
enum class SerializationMode { Read, Write };
struct TSerialize
{
    int target;
    SerializationMode mode;
    int& data;
    int GetSerializationTarget() const { return target; }
    void ValueWithDefault(const char*, int& value, int)
    {
        if (mode == SerializationMode::Read)
            value = data;
        else
            data = value;
    }
};
struct ArkObjectiveComponent
{
    EArkObjectiveTaskState state = EArkObjectiveTaskState::ACTIVE;
    EArkObjectiveTaskState GetTaskState(uint64_t id) const
    {
        assert(id == kCoralExteriorTask);
        return state;
    }
};
bool graphReady = true;
int nativeCoralPulses = 0;
bool ActivateCoralQuestOutput()
{
    if (!graphReady)
        return false;
    ++nativeCoralPulses;
    return true;
}
bool IsKnownSameLevel(const std::string&, const std::string&);
constexpr int kInvalidNetworkSocket = -1;
bool gameReady = true;
bool IsGameReady() { return gameReady; }
void LogCoop(const std::string&) {}
std::string StatusToken(const std::string& value) { return value; }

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
    bool m_applyingRemoteAreaObjectEvent = false;
    bool m_remoteMainLiftPresentationActive = false;
    bool m_saveLoadGuardActive = false;
    bool m_pendingPostLoadResync = false;
    bool m_arkLevelTransitionLoadActive = false;
    bool m_loadControlNetworkPumpActive = false;
    bool m_localPlayerDowned = false;
    bool sameAreaReady = false;
    uint32_t m_loadGuardBeginCount = 0;
    uint16_t m_remotePort = 1;
    uint32_t m_remoteAddress = 1;
    uint32_t m_localWorldEpoch = 6;
    uint64_t m_localLevelId = 0;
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
    ArkObjectiveComponent objective;
    IGameTokenSystem tokenSystem;
    int m_coralQuestScans = 0;
    int m_pendingCoralQuestScans = 0;
    uint32_t m_pendingCoralQuestScansEpoch = 0;
    uint32_t m_deepStorageLockdownEpoch = 0;
    bool m_pendingDeepStorageLockdown = false;
    bool m_pendingDeepStorageLockdownBroadcast = false;
    uint8_t m_deepStorageLockdownRetryCount = 0;
    float m_deepStorageAlexStartWait = 0.0f;
    bool m_deepStorageAlexPlaying = false;
    uint32_t m_dataVaultReleaseEpoch = 0;
    bool m_pendingDataVaultRelease = false;
    bool m_dataVaultReleaseActivatedLocally = false;
    uint8_t m_dataVaultReleaseRetryCount = 0;
    int nativePartyTravelRequests = 0;
    std::set<uint64_t> m_appliedStoryEventIds;
    struct PendingStoryEvent { StoryEventPacket packet; bool keepUntilArea; };
    std::vector<PendingStoryEvent> m_pendingStoryEvents;
    std::vector<StoryEventPacket> sent;
    std::vector<StoryEventPacket> nativeApply;
    bool nativeTurretsReady = false;
    std::vector<uint64_t> nativeBayCompletionDescriptions;
    std::vector<std::pair<int, RemotePeerSession>> m_remotePeers;
    std::vector<uint32_t> queuedAddresses;
    struct { void RecordStoryCommit(bool, const std::string&) {} } m_coverageDiscovery;

    bool IsReplayingRemoteDialogue() const { return false; }
    IGameTokenSystem* GetStoryGameTokenSystem() { return &tokenSystem; }
    void PrepareAuthoredMissionTransition(const char*) { ++nativePartyTravelRequests; m_arkLevelTransitionLoadActive = true; }
    ArkObjectiveComponent* GetStoryObjectiveComponent() { return &objective; }
    bool IsLocalStoryObjectiveComponent(ArkObjectiveComponent* component) { return component == &objective; }
    void SerializeCoralQuestScans(ArkObjectiveComponent*, TSerialize);
    void ResetCoralQuestScans(ArkObjectiveComponent*);
    bool RecordCoralQuestScan(uint64_t, bool);
    void ApplyPendingCoralQuestScans();
    bool ApplyStoryEventMutation(const StoryEventPacket&, std::string&);
    bool ApplyAreaObjectEventMutation(const CoopProtocol::AreaObjectEventPacket&, std::string&, uint64_t* = nullptr);
    bool EnsureDeepStorageForPlot();
    bool ApplyPendingDeepStorageLockdown();
    bool IsDataVaultWaitingForAlex(float);
    bool PlayPendingDataVaultRelease(float);
    void ResetDeepStoragePlot();
    void BeginCoopLoadGuard(const char* reason);
    void SimulateLoadSaveStartedEvent();
    void OnDeepStorageAlexStarted();
    void OnLocalStoryConversationStatusChanged(ArkResponseManager*, uint64_t, int, bool, const char*);
    bool IsLocalStoryResponseManager(ArkResponseManager*) const { return true; }
    bool IsValidStoryConversationStatus(int) const { return true; }
    bool IsClientAreaAuthorityActive() const { return false; }
    bool IsSessionGameplayReady() const { return sameAreaReady; }
    uint64_t CurrentHostSaveKeyHash() const { return save; }
    uint64_t GetLocalAccountToken() const { return 42; }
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
    void EndCoopLoadGuardCoralCleanup(bool loadFailed);
};
void IFlowGraph::ActivatePort(SFlowAddress addr, SFlowSystemVoid)
{
    ++activateCalls;
    lastActivated = addr;
    if (activeTestMod)
    {
        sawApplyingRemoteStory = activeTestMod->m_applyingRemoteStoryEvent;
        sawApplyingRemoteArea = activeTestMod->m_applyingRemoteAreaObjectEvent;
    }
}
void HookArkInteractiveObjectActivate::InvokeOrig(void*, bool, bool, bool)
{
    ++invokeCalls;
    if (activeTestMod)
    {
        sawApplyingRemoteStory = activeTestMod->m_applyingRemoteStoryEvent;
        sawApplyingRemoteArea = activeTestMod->m_applyingRemoteAreaObjectEvent;
    }
}
""" + cargo_ids + access + coral_topic_filter + send + coral + broadcast + deep_storage_plot + alex_started + r"""
    (void)reason;
}
""" + load_guard_begin + r"""
    }
    m_saveLoadGuardActive = true;
}
void ModMain::SimulateLoadSaveStartedEvent()
{
    const ESystemEvent systemEvent = ESYSTEM_EVENT_LOAD_SAVE_STARTED;
""" + load_save_started_clear + r"""
}
""" + area_vault_guard + r"""
    (void)doorOpenConfirmationGuid;
    detail = "allowed_area_object_event";
    return true;
}
""" + coral_receive + r"""
    if (IsCargoBayJournalPrerequisite(packet.eventKind, packet.targetId, packet.levelId))
        nativeTurretsReady = packet.count != 0;
    if (packet.eventKind == CoopProtocol::kStoryEventTaskCompleted && packet.targetId == kCargoBayOpenBayBTask)
    {
        // Model the native completion callback's GameTokenCheck, before the next packet applies.
        nativeBayCompletionDescriptions.push_back(nativeTurretsReady
            ? kCargoBayShippingFinalTurretsDescription : kCargoBayEarlyExitDescription);
    }
    nativeApply.push_back(packet);
    return true;
}
""" + receive + r"""
    std::string detail;
    if (ApplyStoryEventMutation(packet, detail))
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

bool IsKnownSameLevel(const std::string& a, const std::string& b) { return a == b; }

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

void ModMain::EndCoopLoadGuardCoralCleanup(bool loadFailed)
{
    const bool arkLevelTransitionComplete = !loadFailed && m_arkLevelTransitionLoadActive;
""" + load_guard_coral_clear + r"""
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

    ModMain scanner;
    ModMain observer;
    const uint64_t a = kCoralExteriorMarkers[0];
    const uint64_t b = kCoralExteriorMarkers[1];
    assert(scanner.RecordCoralQuestScan(a, false));
    assert(!scanner.RecordCoralQuestScan(a, false));
    assert(scanner.sent.size() == 1);
    assert(IsTravelSafeStoryPayload(wireKind, &scanner.sent.back(), sizeof(StoryEventPacket)));
    auto invalidCoral = scanner.sent.back();
    invalidCoral.targetId = 123;
    assert(!IsTravelSafeStoryPayload(wireKind, &invalidCoral, sizeof(invalidCoral)));
    invalidCoral.targetId = a;
    invalidCoral.count = 2;
    assert(!IsTravelSafeStoryPayload(wireKind, &invalidCoral, sizeof(invalidCoral)));
    assert(!IsCrossAreaStoryEvent(kStoryEventCoralQuestScan, 123, 1, 0));
    assert(!IsCrossAreaStoryEvent(kStoryEventCoralQuestScan, a, 2, 0));
    observer.m_localLevelName = "campaign/station/lobby";
    observer.m_saveLoadGuardActive = true;
    observer.HandleStoryEvent(scanner.sent.back());
    assert(observer.m_pendingCoralQuestScans == 0 && observer.m_pendingStoryEvents.empty());
    observer.m_arkLevelTransitionLoadActive = true;
    observer.HandleStoryEvent(scanner.sent.back());
    observer.ApplyPendingCoralQuestScans();
    assert(observer.m_pendingCoralQuestScans == 1 && observer.m_pendingStoryEvents.empty() && nativeCoralPulses == 0);
    observer.m_saveLoadGuardActive = false;
    observer.m_arkLevelTransitionLoadActive = false;
    observer.ApplyPendingCoralQuestScans();
    assert(observer.m_pendingCoralQuestScans == 1 && nativeCoralPulses == 0);
    observer.m_localLevelName = "campaign/station/exterior";
    graphReady = false;
    observer.ApplyPendingCoralQuestScans();
    assert(observer.m_pendingCoralQuestScans == 1 && observer.m_coralQuestScans == 0);
    graphReady = true;
    observer.ApplyPendingCoralQuestScans();
    assert(observer.m_pendingCoralQuestScans == 0 && nativeCoralPulses == 1);
    assert(!observer.RecordCoralQuestScan(a, false));
    assert(observer.RecordCoralQuestScan(b, false));
    assert(observer.sent.size() == 1);
    observer.sent.back().eventId = 2;
    int olderSave = 0;
    scanner.SerializeCoralQuestScans(&scanner.objective, {eST_SaveGame, SerializationMode::Write, olderSave});
    assert(olderSave == 1);
    scanner.m_localLevelName = observer.m_localLevelName;
    scanner.HandleStoryEvent(observer.sent.back());
    scanner.ApplyPendingCoralQuestScans();
    assert(scanner.m_coralQuestScans == 3 && observer.m_coralQuestScans == 3 && nativeCoralPulses == 2);

    scanner.ResetCoralQuestScans(&scanner.objective);
    scanner.SerializeCoralQuestScans(&scanner.objective, {eST_SaveGame, SerializationMode::Read, olderSave});
    ++scanner.m_localWorldEpoch;
    scanner.HandleStoryEvent(observer.sent.back());
    scanner.ApplyPendingCoralQuestScans();
    assert(scanner.m_coralQuestScans == 1 && nativeCoralPulses == 2);
    assert(!scanner.RecordCoralQuestScan(a, false));
    assert(scanner.RecordCoralQuestScan(b, false));

    // Pending Coral scans carry their worldEpoch and are discarded on epoch mismatch or failed load.
    {
        ModMain epochObserver;
        epochObserver.m_localLevelName = "campaign/station/lobby";
        epochObserver.m_localWorldEpoch = 6;
        StoryEventPacket scanA = scanner.sent.front();
        scanA.worldEpoch = 6;
        scanA.eventId = 101;
        std::string detail;
        assert(epochObserver.ApplyStoryEventMutation(scanA, detail));
        assert(epochObserver.m_pendingCoralQuestScans == 1);
        assert(epochObserver.m_pendingCoralQuestScansEpoch == 6);

        // Zero or mismatched worldEpoch is rejected directly by ApplyStoryEventMutation.
        StoryEventPacket staleScan = scanA;
        staleScan.worldEpoch = 0;
        assert(!epochObserver.ApplyStoryEventMutation(staleScan, detail));
        assert(detail == "stale_coral_quest_scan_world_epoch");
        staleScan.worldEpoch = 5;
        assert(!epochObserver.ApplyStoryEventMutation(staleScan, detail));
        assert(detail == "stale_coral_quest_scan_world_epoch");
        assert(epochObserver.m_pendingCoralQuestScans == 1 && epochObserver.m_pendingCoralQuestScansEpoch == 6);

        // Advancing m_localWorldEpoch discards stale pending scans without pulsing.
        const int pulsesBefore = nativeCoralPulses;
        epochObserver.m_localWorldEpoch = 7;
        epochObserver.m_localLevelName = "campaign/station/exterior";
        epochObserver.ApplyPendingCoralQuestScans();
        assert(epochObserver.m_pendingCoralQuestScans == 0);
        assert(epochObserver.m_pendingCoralQuestScansEpoch == 0);
        assert(nativeCoralPulses == pulsesBefore);

        // Recording a scan for a newer epoch clears any leftover bits from an older epoch.
        epochObserver.m_localLevelName = "campaign/station/lobby";
        epochObserver.m_pendingCoralQuestScans = 1;
        epochObserver.m_pendingCoralQuestScansEpoch = 6;
        StoryEventPacket scanB = scanA;
        scanB.targetId = b;
        scanB.worldEpoch = 7;
        assert(epochObserver.ApplyStoryEventMutation(scanB, detail));
        assert(epochObserver.m_pendingCoralQuestScans == 2);
        assert(epochObserver.m_pendingCoralQuestScansEpoch == 7);

        // Successful level transition preserves pending scans; failed load clears them.
        epochObserver.m_arkLevelTransitionLoadActive = true;
        epochObserver.ResetCoralQuestScans(&epochObserver.objective);
        assert(epochObserver.m_pendingCoralQuestScans == 2 && epochObserver.m_pendingCoralQuestScansEpoch == 7);
        epochObserver.EndCoopLoadGuardCoralCleanup(/*loadFailed=*/false);
        assert(epochObserver.m_pendingCoralQuestScans == 2 && epochObserver.m_pendingCoralQuestScansEpoch == 7);
        epochObserver.EndCoopLoadGuardCoralCleanup(/*loadFailed=*/true);
        assert(epochObserver.m_pendingCoralQuestScans == 0 && epochObserver.m_pendingCoralQuestScansEpoch == 0);

        // Non-transition objective reset also clears pending scans.
        assert(epochObserver.ApplyStoryEventMutation(scanB, detail));
        assert(epochObserver.m_pendingCoralQuestScans == 2 && epochObserver.m_pendingCoralQuestScansEpoch == 7);
        epochObserver.m_arkLevelTransitionLoadActive = false;
        epochObserver.ResetCoralQuestScans(&epochObserver.objective);
        assert(epochObserver.m_pendingCoralQuestScans == 0 && epochObserver.m_pendingCoralQuestScansEpoch == 0);
    }

    // IsCoralQuestOutput verifies the ArkPlayer:AlienScanEvent ResearchTopic input matches Coral.
    {
        IFlowGraph graph;
        graph.inputPorts = {
            {"Enable"},
            {"researchTopic_ResearchTopic"},
            {nullptr},
        };
        graph.inputValues = {
            {"1", true},
            {"3149325216948275658", true},
        };
        const SFlowAddress goodOut{73, kCoralScanCompletedPort, true};
        assert(IsCoralQuestOutput(graph, goodOut));

        // Unrelated AlienScanEvent research topic must not match.
        graph.inputValues[1].value = "999999999999999999";
        assert(!IsCoralQuestOutput(graph, goodOut));

        // Non-numeric or unconvertible topic must not match.
        graph.inputValues[1].value = "not-a-topic";
        assert(!IsCoralQuestOutput(graph, goodOut));
        graph.inputValues[1].value = "3149325216948275658";
        graph.inputValues[1].convertible = false;
        assert(!IsCoralQuestOutput(graph, goodOut));
        graph.inputValues[1].convertible = true;

        // Alternate "ResearchTopic" port name also matches.
        graph.inputPorts[1].name = "ResearchTopic";
        assert(IsCoralQuestOutput(graph, goodOut));

        // Wrong port, input address, node type, or non-GlobalAction graph must not match.
        assert(!IsCoralQuestOutput(graph, SFlowAddress{73, 2, true}));
        assert(!IsCoralQuestOutput(graph, SFlowAddress{73, kCoralScanCompletedPort, false}));
        graph.nodeTypeName = "Ark:RemoteEvent";
        assert(!IsCoralQuestOutput(graph, goodOut));
        graph.nodeTypeName = "ArkPlayer:AlienScanEvent";
        graph.type = IFlowGraph::eFGT_Default;
        assert(!IsCoralQuestOutput(graph, goodOut));
    }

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

    // Deep Storage lockdown, Alex-before-cabin ordering, FlowGraph guards, and save-load isolation.
    IFlowGraph lockdownGraph;
    lockdownGraph.nodes = {
        {14813, "Logic:Any", INVALID_ENTITYID, {}, {}},
        {522, "Logic:Gate", INVALID_ENTITYID, {}, {}},
        {14703, "Mission:GameTokenSet", INVALID_ENTITYID,
            {{"gametokenid_Token"}, {"Value"}, {nullptr}},
            {{"362247578", true}, {"True", true}}},
    };
    lockdownGraph.edges = {
        {522, 0, 14703, 0},
        {14813, 1, 522, 0},
    };
    IFlowGraph vaultGraph;
    vaultGraph.nodes = {
        {2592, "entity:ArkInteractiveObject", stubVaultButton.id, {}, {}},
        {2598, "Logic:Gate", INVALID_ENTITYID, {{"In"}, {"Open"}, {nullptr}}, {}},
    };
    vaultGraph.edges = {
        {2592, 0, 2598, 0},
    };
    activeLockdownGraph = &lockdownGraph;
    activeVaultGraph = &vaultGraph;

    ModMain vaultSource;
    ModMain latePeer;
    activeTestMod = &latePeer;
    vaultSource.m_localLevelId = HashNormalizedLevelName(kDeepStorageLevel);
    assert(!IsCrossAreaStoryEvent(kStoryEventGlobalBool, kDeepStorageLockdownToken, 0,
        kStoryEventFlagDeepStorageLockdown));
    assert(!IsCrossAreaStoryEvent(kStoryEventTaskCompleted, kDataVaultEscapeTask, 2, 0));
    assert(vaultSource.QueueLocalStoryEventForHook(kStoryEventGlobalBool, kDeepStorageLockdownToken, 1,
        kStoryEventFlagDeepStorageLockdown, "native Alex lockdown"));
    assert(vaultSource.QueueLocalStoryEventForHook(kStoryEventTaskCompleted, kDataVaultEscapeTask, 2,
        kStoryEventFlagDataVaultRelease, "native vault button"));
    const auto lockdown = vaultSource.sent.front();
    auto release = vaultSource.sent.back();
    assert(!IsSupersedableStoryPacket(lockdown));
    assert(IsTravelSafeStoryPayload(wireKind, &lockdown, sizeof(lockdown)));
    assert(IsTravelSafeStoryPayload(wireKind, &release, sizeof(release)));

    // Receive-side AreaObjectEvent guard ignores kDataVaultReleaseButtonGuid activation.
    {
        CoopProtocol::AreaObjectEventPacket btnEvent = {};
        btnEvent.eventKind = CoopProtocol::kAreaObjectEventInteractiveObjectActive;
        btnEvent.targetGuid = kDataVaultReleaseButtonGuid;
        btnEvent.value = 1;
        std::string areaDetail;
        assert(!latePeer.ApplyAreaObjectEventMutation(btnEvent, areaDetail));
        assert(areaDetail == "ignored_data_vault_release_button_area_event");
        btnEvent.targetGuid = kDataVaultReleaseButtonGuid + 1;
        assert(latePeer.ApplyAreaObjectEventMutation(btnEvent, areaDetail));
        assert(areaDetail == "allowed_area_object_event");
    }

    latePeer.m_saveLoadGuardActive = true;
    latePeer.m_arkLevelTransitionLoadActive = true;
    latePeer.m_pendingPostLoadResync = true;
    latePeer.HandleStoryEvent(lockdown);
    latePeer.HandleStoryEvent(release);
    assert(!latePeer.ApplyPendingDeepStorageLockdown());
    assert(!latePeer.PlayPendingDataVaultRelease(100.0f));
    assert(latePeer.m_pendingDataVaultRelease && latePeer.m_pendingDeepStorageLockdown &&
        lockdownGraph.activateCalls == 0 && s_hookArkInteractiveObjectActivate.invokeCalls == 0 &&
        latePeer.nativePartyTravelRequests == 0);

    // ApplyPendingDeepStorageLockdown must wait while saveLoadGuardActive or arkLevelTransitionLoadActive is set.
    latePeer.m_localLevelName = kDeepStorageLevel;
    latePeer.m_pendingPostLoadResync = false;
    latePeer.m_saveLoadGuardActive = true;
    latePeer.m_arkLevelTransitionLoadActive = false;
    assert(!latePeer.ApplyPendingDeepStorageLockdown() && lockdownGraph.activateCalls == 0);
    latePeer.m_saveLoadGuardActive = false;
    latePeer.m_arkLevelTransitionLoadActive = true;
    assert(!latePeer.ApplyPendingDeepStorageLockdown() && lockdownGraph.activateCalls == 0);

    // Once ready, ApplyPendingDeepStorageLockdown wraps ActivatePort with m_applyingRemoteStoryEvent = true.
    latePeer.m_arkLevelTransitionLoadActive = false;
    failNextGuardedVoidCall = true;
    assert(!latePeer.ApplyPendingDeepStorageLockdown());
    assert(latePeer.m_pendingDeepStorageLockdown && lockdownGraph.activateCalls == 0);
    assert(latePeer.m_deepStorageAlexStartWait == 0.0f);
    assert(latePeer.ApplyPendingDeepStorageLockdown());
    assert(!latePeer.m_pendingDeepStorageLockdown && lockdownGraph.activateCalls == 1);
    assert(lockdownGraph.sawApplyingRemoteStory && lockdownGraph.sawApplyingRemoteArea);
    assert(!latePeer.m_applyingRemoteStoryEvent && !latePeer.m_applyingRemoteAreaObjectEvent);
    assert(latePeer.m_deepStorageAlexStartWait == kDeepStorageAlexStartTimeout);

    // PlayPendingDataVaultRelease waits for Alex and retains m_pendingDataVaultRelease when TryGuardedVoidCall fails.
    latePeer.PlayPendingDataVaultRelease(1.0f);
    assert(s_hookArkInteractiveObjectActivate.invokeCalls == 0);
    latePeer.OnDeepStorageAlexStarted();
    latePeer.PlayPendingDataVaultRelease(100.0f);
    assert(s_hookArkInteractiveObjectActivate.invokeCalls == 0); // Active dialogue has no timeout.
    latePeer.OnLocalStoryConversationStatusChanged(nullptr, kDeepStorageLockdownAlex,
        static_cast<int>(EArkConversationStatus::completed), true, "native dialogue");

    failNextGuardedVoidCall = true;
    latePeer.PlayPendingDataVaultRelease(1.0f);
    assert(s_hookArkInteractiveObjectActivate.invokeCalls == 0);
    assert(latePeer.m_pendingDataVaultRelease && !latePeer.m_dataVaultReleaseActivatedLocally);
    assert(!latePeer.m_applyingRemoteStoryEvent && !latePeer.m_applyingRemoteAreaObjectEvent);

    // Next attempt succeeds, clears pending flag, sets local activation flag, and wrapped InvokeOrig with remote guards.
    latePeer.PlayPendingDataVaultRelease(1.0f);
    assert(s_hookArkInteractiveObjectActivate.invokeCalls == 1 && !latePeer.m_pendingDataVaultRelease);
    assert(latePeer.m_dataVaultReleaseActivatedLocally);
    assert(s_hookArkInteractiveObjectActivate.sawApplyingRemoteStory &&
        s_hookArkInteractiveObjectActivate.sawApplyingRemoteArea);
    assert(!latePeer.m_applyingRemoteStoryEvent && !latePeer.m_applyingRemoteAreaObjectEvent);
    ++release.eventId;
    latePeer.HandleStoryEvent(release);
    latePeer.PlayPendingDataVaultRelease(1.0f);
    assert(s_hookArkInteractiveObjectActivate.invokeCalls == 1);

    // Retry cap aborts persistently failing Data Vault release without arming cabin transition.
    {
        ModMain brokenPeer;
        activeTestMod = &brokenPeer;
        brokenPeer.m_localLevelName = kDeepStorageLevel;
        auto retryRelease = release;
        retryRelease.eventId = 999;
        brokenPeer.HandleStoryEvent(retryRelease);
        assert(brokenPeer.m_pendingDataVaultRelease);
        guardedVoidCallFailuresRemaining = kMaxDeepStorageReplayRetries;
        for (uint8_t i = 0; i < kMaxDeepStorageReplayRetries - 1; ++i)
        {
            brokenPeer.PlayPendingDataVaultRelease(1.0f);
            assert(brokenPeer.m_pendingDataVaultRelease && !brokenPeer.m_dataVaultReleaseActivatedLocally);
        }
        brokenPeer.PlayPendingDataVaultRelease(1.0f);
        assert(!brokenPeer.m_pendingDataVaultRelease && !brokenPeer.m_dataVaultReleaseActivatedLocally);
        activeTestMod = &latePeer;
    }

    // BeginCoopLoadGuard distinguishes genuine Data Vault cabin exit from manual save loads / quickloads.
    {
        // Genuine cabin exit after local activation sets m_arkLevelTransitionLoadActive = true.
        ModMain cabinPeer;
        cabinPeer.m_localLevelName = kDeepStorageLevel;
        cabinPeer.m_dataVaultReleaseEpoch = cabinPeer.m_localWorldEpoch;
        cabinPeer.m_dataVaultReleaseActivatedLocally = true;
        cabinPeer.BeginCoopLoadGuard("LEVEL_UNLOAD");
        assert(cabinPeer.m_arkLevelTransitionLoadActive);

        // Unactivated remote release must NOT misclassify LEVEL_UNLOAD as cabin exit.
        ModMain unactivatedPeer;
        unactivatedPeer.m_localLevelName = kDeepStorageLevel;
        unactivatedPeer.m_dataVaultReleaseEpoch = unactivatedPeer.m_localWorldEpoch;
        unactivatedPeer.m_dataVaultReleaseActivatedLocally = false;
        unactivatedPeer.BeginCoopLoadGuard("LEVEL_UNLOAD");
        assert(!unactivatedPeer.m_arkLevelTransitionLoadActive);

        // Manual save load via CCryAction::LoadGame clears release epoch and is NOT misclassified.
        ModMain loadGamePeer;
        loadGamePeer.m_localLevelName = kDeepStorageLevel;
        loadGamePeer.m_dataVaultReleaseEpoch = loadGamePeer.m_localWorldEpoch;
        loadGamePeer.m_dataVaultReleaseActivatedLocally = true;
        loadGamePeer.BeginCoopLoadGuard("CCryAction::LoadGame");
        assert(!loadGamePeer.m_arkLevelTransitionLoadActive && loadGamePeer.m_dataVaultReleaseEpoch == 0 &&
            !loadGamePeer.m_dataVaultReleaseActivatedLocally);
        loadGamePeer.m_saveLoadGuardActive = false;
        loadGamePeer.BeginCoopLoadGuard("LEVEL_LOAD_PREPARE");
        assert(!loadGamePeer.m_arkLevelTransitionLoadActive);

        // ESYSTEM_EVENT_LOAD_SAVE_STARTED clears release epoch before LEVEL_LOAD_PREPARE / LEVEL_UNLOAD.
        ModMain quickloadPeer;
        quickloadPeer.m_localLevelName = kDeepStorageLevel;
        quickloadPeer.m_dataVaultReleaseEpoch = quickloadPeer.m_localWorldEpoch;
        quickloadPeer.m_dataVaultReleaseActivatedLocally = true;
        quickloadPeer.SimulateLoadSaveStartedEvent();
        assert(quickloadPeer.m_dataVaultReleaseEpoch == 0 && !quickloadPeer.m_dataVaultReleaseActivatedLocally);
        quickloadPeer.BeginCoopLoadGuard("LEVEL_LOAD_PREPARE");
        assert(!quickloadPeer.m_arkLevelTransitionLoadActive);
    }

    latePeer.ResetDeepStoragePlot();
    latePeer.m_saveLoadGuardActive = true; // Real save rewind, not travel.
    latePeer.m_appliedStoryEventIds.clear();
    latePeer.HandleStoryEvent(lockdown);
    latePeer.HandleStoryEvent(release);
    assert(!latePeer.m_pendingDataVaultRelease && !latePeer.m_pendingDeepStorageLockdown);
    assert(latePeer.m_lastStoryEvent == "drop_cross_area_story_during_save_load");
    latePeer.m_saveLoadGuardActive = false;
    ++latePeer.m_localWorldEpoch;
    latePeer.HandleStoryEvent(release);
    assert(!latePeer.m_pendingDataVaultRelease);

    // Offsite EnsureDeepStorageForPlot waits while downed or loading, then travels when interactive.
    ModMain offsite;
    activeTestMod = &offsite;
    offsite.m_localLevelName = "campaign/executive/arboretum";
    auto wrongLevel = release;
    wrongLevel.levelId = 12;
    offsite.HandleStoryEvent(wrongLevel);
    assert(!offsite.m_pendingDataVaultRelease && !offsite.PlayPendingDataVaultRelease(1.0f));
    offsite.HandleStoryEvent(release);
    assert(offsite.m_pendingDataVaultRelease);
    const int scheduledBefore = engine.game.framework.scheduledEndLevelCount;
    offsite.m_localPlayerDowned = true;
    assert(!offsite.PlayPendingDataVaultRelease(1.0f));
    assert(offsite.nativePartyTravelRequests == 0 &&
        engine.game.framework.scheduledEndLevelCount == scheduledBefore);
    offsite.m_localPlayerDowned = false;
    offsite.m_saveLoadGuardActive = true;
    assert(!offsite.EnsureDeepStorageForPlot());
    offsite.m_saveLoadGuardActive = false;
    gameReady = false;
    assert(!offsite.EnsureDeepStorageForPlot());
    gameReady = true;
    assert(offsite.PlayPendingDataVaultRelease(1.0f));
    assert(offsite.nativePartyTravelRequests == 1 &&
        engine.game.framework.scheduledEndLevelCount == scheduledBefore + 1 &&
        engine.game.framework.lastScheduledLevel == "CorporateIT" &&
        offsite.tokenSystem.destinationToken.value == "From_Arboretum");
    assert(s_hookArkInteractiveObjectActivate.invokeCalls == 1);
    activeTestMod = nullptr;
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
    print("Story routing: shared access, native travel, late Cargo journal, unique Coral scans, Deep Storage sequence and rewind passed")


if __name__ == "__main__":
    main()
