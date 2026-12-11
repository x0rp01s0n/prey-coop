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
    voice_ids = section("static constexpr uint64_t kDeepStorageVoiceUnlockEventId", "\n\n")
    access = section("bool IsSharedAccessGrant(", "bool IsAreaScopedReliablePayload(")
    coalescing = section("bool IsSupersedableStoryPacket(", "ReliableSemanticKey BuildReliableSemanticKey(")
    send = section("bool ModMain::QueueLocalStoryEventForHook(", "std::vector<Vec3> ModMain::GetDoorPlayerPositions(")
    receive = section("void ModMain::HandleStoryEvent(", "    // A remote peer may commit conversation completion")
    broadcast = section("bool ModMain::SendReliablePayloadTo(", "bool ModMain::QueueReliablePayloadToEndpoint(")
    envelope = section("    if (!isCrossWorldControlPayload &&\n        !IsTravelSafeStoryPayload", "    {\n")
    relay = section("    const bool travelSafeStory = IsTravelSafeStoryPayload(packet.payloadType", "\n}\n")
    coral = section("void ModMain::SerializeCoralQuestScans(", "void ModMain::ApplyPendingCoralQuestScans(")
    coral += section("void ModMain::ApplyPendingCoralQuestScans(", "void ModMain::SerializeGatheringEchoesSamples(")
    gathering_echoes = section("void ModMain::SerializeGatheringEchoesSamples(", "bool ModMain::PreserveCompletedCargoArrivalTask(")
    coral_receive = section("bool ModMain::ApplyStoryEventMutation(", "    ArkPlayer* player =")
    remote_event_apply = section(
        "    if (packet.eventKind == CoopProtocol::kStoryEventRemoteEvent)\n    {",
        "    if (packet.eventKind == CoopProtocol::kStoryEventGlobalBool)")
    coral_topic_filter = section("bool CoralScanNodeMatchesTopic(", "bool ActivateCoralQuestOutput(")
    gathering_echoes_filter = section("static bool ReadStoryRemoteEventNodeId(", "bool ActivateGatheringEchoesSampleOutput(")
    cook = section("static constexpr char kCookIntroLevel[]", "static IFlowGraph* FindCookIntroGraph(")
    remote_send = section("bool ModMain::CanPlayNativeCookIntro(", "bool ModMain::OnLocalMainLiftOutageRemoteEvent(")
    flow_hook = section("void FlowVoidOutput_Hook(", "void ArkObjectiveComponent_Serialize_Hook(")
    activate_remote_event = section(
        "static bool ActivateRegisteredStoryRemoteEventById(",
        "static bool IsWhitelistedStoryGlobalBoolTokenId(")
    dialogue_trigger_hook = section(
        "static ArkConversation*\nArkSpeakerBase_TriggerRule_CoopHook(",
        "ArkConversation* ModMain::InvokeOriginalDialogueTrigger(")
    dialogue_play_hook = section(
        "static bool ArkSpeakerBase_PlayResponse_Hook(",
        "static void ArkConversation_OnComplete_Hook(")
    conversation_status_cb = section(
        "void ModMain::OnLocalStoryConversationStatusChanged(",
        "void ModMain::OnLocalStoryGlobalBoolChanged(")
    handle_retry = section(
        "    if (!applied)\n    {\n        static constexpr uint16_t kMaxPendingStoryApplyRetries",
        "        const bool missingDialogueSpeaker =")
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
        "void ModMain::OnLocalStoryConversationStatusChanged(")
    voice_box_pred = section(
        "static bool IsDeepStorageVoiceBoxActivation(",
        "static constexpr StoryRemoteEventWhitelistEntry")
    area_vault_guard = section(
        "bool ModMain::ApplyAreaObjectEventMutation(",
        "    if (packet.eventKind == CoopProtocol::kAreaObjectEventNpcPerformedNotice)")
    load_guard_story_clear = section(
        "    if (!loadFailed && !arkLevelTransitionComplete)\n    {\n        m_pendingStoryEvents.clear();",
        "        // A native save load starts a different save timeline.") + "    }\n"
    load_guard_level_exit = section(
        "    m_localLevelName = nextLevelName;\n    m_localLevelId = HashLevelName(m_localLevelName);",
        "    if (m_networkMode == CoopNetworkMode::Client)")
    remove_peer_cook_clear = section(
        "    m_hasRemoteEndpoint = !m_remotePeers.empty();",
        "    if (m_networkMode == CoopNetworkMode::Host)")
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
#include <limits>
#include <map>
#include <memory>
#include <set>
#include <string>
#include <string_view>
#include <tuple>
#include <unordered_map>
#include <unordered_set>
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
enum ESystemEvent { ESYSTEM_EVENT_LOAD_SAVE_STARTED = 1, ESYSTEM_EVENT_LEVEL_UNLOAD = 2 };
bool failNextGuardedVoidCall = false;
int guardedVoidCallFailuresRemaining = 0;
""" + voice_ids + r"""
""" + cook + r"""
struct StoryRemoteEventWhitelistEntry
{
    uint64_t id = 0;
    const char* name = "";
};
static constexpr StoryRemoteEventWhitelistEntry kDeepStorageVoiceUnlockEntry{ kDeepStorageVoiceUnlockEventId, "" };
static constexpr StoryRemoteEventWhitelistEntry kCookIntroStartEntry{ kCookIntroStartEventId, "" };
const StoryRemoteEventWhitelistEntry* FindStoryRemoteEventById(uint64_t id)
{
    if (id == kDeepStorageVoiceUnlockEventId)
        return &kDeepStorageVoiceUnlockEntry;
    if (id == kCookIntroStartEventId)
        return &kCookIntroStartEntry;
    return nullptr;
}
struct CArkFlowGraphManager
{
    struct ConsoleEvent
    {
        uint32_t m_graphID = 0;
        TFlowNodeId m_nodeID = 0;
    };
    std::vector<ConsoleEvent> m_remoteEvents;
    void ExecuteRemoteEvent(const string&) {}
};
CArkFlowGraphManager gFakeFlowGraphManager{};
bool flowGraphManagerReady = true;
bool voiceUnlockEventRegistered = true;
bool cookGraphRegistered = true;
int voiceUnlockActivations = 0;
CArkFlowGraphManager* GetStoryFlowGraphManagerForCoop()
{
    return flowGraphManagerReady ? &gFakeFlowGraphManager : nullptr;
}
struct IFlowGraph;
bool cookGraphLoaded = true;
bool gatheringEchoesGraphReady = true;
std::vector<uint64_t> gatheringEchoesActivations;
bool ActivateGatheringEchoesSampleOutput(uint64_t sampleId)
{
    if (!gatheringEchoesGraphReady)
        return false;
    gatheringEchoesActivations.push_back(sampleId);
    return true;
}
enum class EArkObjectiveTaskState { ACTIVE = 0, INACTIVE = 1, COMPLETED = 2, FAILED = 3 };
enum class EArkObjectiveState { COMPLETED = 2 };
constexpr uint64_t kCoralResearchTopic = 3149325216948275658ull;
constexpr uint64_t kCoralExteriorTask = 844024417286442820ull;
constexpr TFlowPortId kCoralScanCompletedPort = 3;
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
    EArkObjectiveTaskState taskState = EArkObjectiveTaskState::ACTIVE;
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
bool TryGuardedVoidCall(const char*, Func&& func, std::string* reason = nullptr)
{
    if (failGuardedCalls || failNextGuardedVoidCall || guardedVoidCallFailuresRemaining > 0)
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
bool TryReadStoryTaskState(const ArkObjectiveComponent* objectives, uint64_t, int& state, const char*, void*)
{
    state = static_cast<int>(objectives->taskState);
    return true;
}
""" + cargo_ids + access + r"""
constexpr int ENTITY_PROXY_FLOWGRAPH = 1;
struct SOutputPortConfig { const char* name = nullptr; };
struct SFlowNodeConfig
{
    const SInputPortConfig* pInputPorts = nullptr;
    const SOutputPortConfig* pOutputPorts = nullptr;
};
struct IFlowEdgeIterator
{
    struct Edge { TFlowNodeId fromNodeId; TFlowPortId fromPortId; TFlowNodeId toNodeId; TFlowPortId toPortId; };
    std::vector<Edge> edges{{1, 1, 21, 0}, {2, 1, 22, 0}, {2, 1, 23, 3}, {2, 0, 25, 2}, {2, 1, 24, 4}};
    size_t index = 0;
    bool Next(Edge& edge)
    {
        if (index >= edges.size())
            return false;
        edge = edges[index++];
        return true;
    }
};
struct SFlowAddress
{
    TFlowNodeId node = 0;
    TFlowPortId port = 0;
    bool isOutput = false;
    int nodeId = 0, portId = 0;
    bool output = false;
    SFlowAddress() = default;
    SFlowAddress(int n, int p, bool out)
        : node(static_cast<TFlowNodeId>(n)), port(static_cast<TFlowPortId>(p)), isOutput(out),
          nodeId(n), portId(p), output(out) {}
};
struct SFlowSystemVoid {};
namespace NFlowSystemUtils { template<class T> struct Wrapper {}; }
struct ModMain;
ModMain* activeTestMod = nullptr;
struct IFlowGraph;
void FlowVoidOutput_Hook(IFlowGraph* graph, SFlowAddress address, const NFlowSystemUtils::Wrapper<SFlowSystemVoid>& value);
struct IFlowGraph
{
    enum EFlowGraphType { eFGT_Default = 0, eFGT_GlobalAction = 1 };
    static constexpr SOutputPortConfig kDoorOutputs[] = {{"Cancelled"}, {"Confirmed"}, {nullptr}};
    struct NodeInfo
    {
        TFlowNodeId id = 0;
        const char* typeName = "";
        EntityId entityId = INVALID_ENTITYID;
        std::vector<SInputPortConfig> ports{};
        std::vector<TFlowInputData> values{};
    };
    EFlowGraphType type = eFGT_GlobalAction;
    const char* nodeTypeName = "ArkPlayer:AlienScanEvent";
    std::vector<SInputPortConfig> inputPorts{};
    std::vector<SOutputPortConfig> outputPorts{};
    std::vector<TFlowInputData> inputValues{};
    int nativeOutputs = 0;
    std::vector<TFlowNodeId> activatedNodes{};
    bool isVoiceUnlockGraph = false;
    bool routeThroughFlowHook = false;
    bool isCargoDoorGraph = false;
    const SOutputPortConfig* doorOutputs = kDoorOutputs;
    mutable IFlowEdgeIterator iterator{};
    std::vector<SFlowAddress> activations{};
    std::vector<NodeInfo> nodes{};
    std::vector<IFlowEdgeIterator::Edge> edges{};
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
    IFlowEdgeIterator* CreateEdgeIterator() const
    {
        if (!isCargoDoorGraph && !edges.empty())
            iterator.edges = edges;
        iterator.index = 0;
        return &iterator;
    }
    EntityId GetEntityId(TFlowNodeId node) const
    {
        if (const auto* n = FindNode(node))
            return n->entityId;
        return isCargoDoorGraph ? static_cast<EntityId>(node + 5) : INVALID_ENTITYID;
    }
    void GetNodeConfiguration(TFlowNodeId node, SFlowNodeConfig& cfg) const
    {
        if (const auto* n = FindNode(node))
        {
            cfg.pInputPorts = n->ports.empty() ? nullptr : n->ports.data();
            cfg.pOutputPorts = nullptr;
            return;
        }
        if (isCargoDoorGraph)
        {
            cfg.pInputPorts = nullptr;
            cfg.pOutputPorts = (node == 2) ? doorOutputs : nullptr;
            return;
        }
        cfg.pInputPorts = inputPorts.empty() ? nullptr : inputPorts.data();
        cfg.pOutputPorts = outputPorts.empty() ? nullptr : outputPorts.data();
    }
    const char* GetNodeTypeName(TFlowNodeId node) const
    {
        if (const auto* n = FindNode(node))
            return n->typeName;
        if (isCargoDoorGraph)
        {
            if (node == 22)
                return "Mission:LoadNextLevel";
            if (node == 21 || node == 23 || node == 24 || node == 25)
                return "Ark:Objectives:GetTaskState";
        }
        return nodeTypeName;
    }
    const TFlowInputData* GetInputValue(TFlowNodeId node, TFlowPortId port) const
    {
        if (const auto* n = FindNode(node))
            return port < n->values.size() ? &n->values[port] : nullptr;
        return port < inputValues.size() ? &inputValues[port] : nullptr;
    }
    void ActivatePort(SFlowAddress address, SFlowSystemVoid);
};
IFlowGraph MakeRemoteEventGraph(uint64_t eventId, bool voiceUnlock, bool routeThroughHook)
{
    IFlowGraph g;
    g.type = IFlowGraph::eFGT_Default;
    g.nodeTypeName = "Ark:RemoteEvent";
    g.inputValues = { TFlowInputData{ std::to_string(eventId), true } };
    g.isVoiceUnlockGraph = voiceUnlock;
    g.routeThroughFlowHook = routeThroughHook;
    return g;
}
IFlowGraph MakeCargoDoorGraph()
{
    IFlowGraph g;
    g.type = IFlowGraph::eFGT_Default;
    g.nodeTypeName = "Ark:Objectives:GetTaskState";
    g.isCargoDoorGraph = true;
    return g;
}
IFlowGraph voiceUnlockGraph = MakeRemoteEventGraph(kDeepStorageVoiceUnlockEventId, true, false);
IFlowGraph cookGraph = MakeRemoteEventGraph(kCookIntroStartEventId, false, true);
IFlowGraph cookQuestOtherGraph = MakeRemoteEventGraph(kCookIntroStartEventId, false, false);
IFlowGraph introSeqOtherGraph = MakeRemoteEventGraph(kCookIntroStartEventId, false, false);
IFlowGraph cargoGraph = MakeCargoDoorGraph();
struct IFlowSystem
{
    IFlowGraph* GetGraphById(uint32_t graphId)
    {
        switch (graphId)
        {
        case 1: return &voiceUnlockGraph;
        case 10: return &cookGraph;
        case 11: return &cookQuestOtherGraph;
        case 12: return &introSeqOtherGraph;
        default: return nullptr;
        }
    }
} gFakeFlowSystem;
struct FakeSystem
{
    IFlowSystem* GetIFlowSystem() { return &gFakeFlowSystem; }
} gFakeSystem;
bool FlowInputMatches(IFlowGraph& graph, TFlowNodeId nodeId, const char* portName, const std::string& expected)
{
    if (graph.isCargoDoorGraph)
        return nodeId != 23 && std::string(portName) == "task_Task" && expected == std::to_string(kCargoBayEliminateTyphonTask);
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
struct IEntityFlowGraphProxy
{
    IFlowGraph* graph = nullptr;
    EntityId id = 0;
    EntityId GetId() const { return id; }
    IFlowGraph* GetFlowGraph() { return graph; }
    IEntityFlowGraphProxy* GetProxy(int type) { return type == ENTITY_PROXY_FLOWGRAPH ? this : nullptr; }
};
using IEntity = IEntityFlowGraphProxy;
IEntity stubVaultButton{nullptr, 99};
int stubVaultInteractive = 1;
void* GetArkInteractiveObjectExtensionFromEntity(IEntity* e) { return e == &stubVaultButton ? &stubVaultInteractive : nullptr; }
struct EntitySystem
{
    IEntityFlowGraphProxy proxy{&cargoGraph, 8};
    EntityId FindEntityByGuid(uint64_t guid)
    {
        if (guid == kCargoBayLifeSupportDoor)
            return 7;
        if (guid == kCargoBayTransitionsGraph)
            return 8;
        if (guid == kDataVaultReleaseButtonGuid)
            return stubVaultButton.id;
        return INVALID_ENTITYID;
    }
    IEntity* GetEntity(EntityId id)
    {
        if (id == 8)
            return &proxy;
        if (id == stubVaultButton.id)
            return &stubVaultButton;
        return nullptr;
    }
} entities;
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
struct GameEnvironment
{
    IGame game;
    EntitySystem* pEntitySystem = &entities;
    FakeSystem* pSystem = &gFakeSystem;
    IGame* pGame = &game;
} engine{};
GameEnvironment* gEnv = &engine;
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
void SyncRegisteredRemoteEvents()
{
    gFakeFlowGraphManager.m_remoteEvents.clear();
    if (voiceUnlockEventRegistered)
        gFakeFlowGraphManager.m_remoteEvents.push_back({1u, 1});
    // Mirror CrewFacilities mission_mission0.xml: CookQuestFGE (two nodes) and FG_IntroSequence
    // also listen to kCookIntroStartEventId alongside FG_Sq_01_CookIntro.
    gFakeFlowGraphManager.m_remoteEvents.push_back({11u, 15056});
    gFakeFlowGraphManager.m_remoteEvents.push_back({11u, 15366});
    gFakeFlowGraphManager.m_remoteEvents.push_back({12u, 15366});
    if (cookGraphRegistered)
    {
        gFakeFlowGraphManager.m_remoteEvents.push_back({10u, 2});
        gFakeFlowGraphManager.m_remoteEvents.push_back({10u, 9});
    }
}
struct FlowOutputHook
{
    void InvokeOrig(IFlowGraph* graph, SFlowAddress addr, NFlowSystemUtils::Wrapper<SFlowSystemVoid>)
    {
        ++graph->nativeOutputs;
        graph->activatedNodes.push_back(addr.node);
    }
} s_hookFlowVoidOutput;
uint32_t s_localCoralScanMarker = 0;
bool IsCoralQuestOutput(const IFlowGraph&, SFlowAddress) { return false; }
IFlowGraph* FindCookIntroGraph() { return cookGraphLoaded ? &cookGraph : nullptr; }
enum class EArkConversationStatus { not_started = 0, started = 1, interrupted = 2, completed = 3, last = 4 };
bool IsValidStoryConversationStatus(int status)
{
    return status >= static_cast<int>(EArkConversationStatus::not_started) &&
        status < static_cast<int>(EArkConversationStatus::last);
}
struct ArkResponseManager {};
struct ArkResponseRule { uint64_t m_id = 0; };
struct ArkResponse { uint64_t m_id = 0; };
struct ArkConversation { uint64_t m_conversationId = 0; };
struct ArkResponseQuery {};
struct ArkSpeakerBase
{
    ArkConversation* m_pCurrentConversation = nullptr;
    const ArkResponse* m_pCurrentResponse = nullptr;
    uint64_t m_conversationId = 0;
};
struct FakeGame
{
    std::unique_ptr<ArkResponseManager> m_pArkResponseManager = std::make_unique<ArkResponseManager>();
};
FakeGame gFakeGame;
FakeGame* g_pGame = &gFakeGame;
bool EnvFlagEnabled(const char*) { return false; }
bool TryReadStoryResponseUsage(ArkResponseManager*, uint16_t, uint64_t, bool& used, void*, const char*, std::string*)
{
    used = false;
    return true;
}
uint16_t BuildStoryResponseUsageFlags(const ArkResponseRule*, const ArkResponse*) { return 1; }
struct TriggerRuleHook
{
    ArkConversation* nextResult = nullptr;
    ArkConversation* InvokeOrig(ArkSpeakerBase* speaker, uint64_t, bool, const char*, ArkResponseQuery*, int, bool, int)
    {
        if (speaker)
            speaker->m_pCurrentConversation = nextResult;
        return nextResult;
    }
} s_hookArkSpeakerBaseTriggerRule;
struct PlayResponseHook
{
    bool nextResult = true;
    bool InvokeOrig(ArkSpeakerBase*, ArkResponseRule&, ArkConversation*, float, bool, int)
    {
        return nextResult;
    }
} s_hookArkSpeakerBasePlayResponse;
bool TryReadStoryConversationStatus(EArkConversationStatus current, uint64_t id, int& status, const char*, std::string*)
{
    assert(id == kCookIntroConversation);
    status = static_cast<int>(current);
    return true;
}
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
    bool m_hasRemoteSession = true;
    bool m_applyingRemoteStoryEvent = false;
    bool m_applyingRemoteAreaObjectEvent = false;
    bool m_mirroringCookIntro = false;
    bool m_cookIntroStartedByRemote = false;
    std::unordered_set<uint16_t> m_cookIntroLocalNodesFired;
    bool m_remoteMainLiftPresentationActive = false;
    bool m_saveLoadGuardActive = false;
    bool m_pendingPostLoadResync = false;
    bool m_arkLevelTransitionLoadActive = false;
    bool m_loadControlNetworkPumpActive = false;
    bool m_localPlayerDowned = false;
    bool replayingRemoteDialogue = false;
    bool sameAreaReady = false;
    uint32_t m_loadGuardBeginCount = 0;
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
    ArkObjectiveComponent objective;
    IGameTokenSystem tokenSystem;
    int m_coralQuestScans = 0;
    int m_pendingCoralQuestScans = 0;
    uint32_t m_pendingCoralQuestScansEpoch = 0;
    int m_gatheringEchoesSamples = 0;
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
    std::map<uint64_t, uint32_t> m_storyRemoteEventCounts;
    std::set<uint64_t> m_appliedStoryEventIds;
    struct PendingStoryEvent { StoryEventPacket packet; bool keepUntilArea = false; uint16_t retryCount = 0; };
    std::vector<PendingStoryEvent> m_pendingStoryEvents;
    uint16_t m_activePendingStoryRetryCount = 0;
    std::vector<StoryEventPacket> sent;
    std::vector<StoryEventPacket> nativeApply;
    bool nativeTurretsReady = false;
    std::vector<uint64_t> nativeBayCompletionDescriptions;
    EArkConversationStatus conversationStatus = EArkConversationStatus::not_started;
    uint64_t m_lastActiveStoryConversationId = 0;
    uint64_t m_dialogueLeaseDialogueId = 0;
    uint64_t m_dialogueLeaseOwnerHash = 0;
    float m_dialogueLeaseSeconds = 0.0f;
    std::vector<uint64_t> observedDialogueTriggers;
    std::vector<uint64_t> observedDialogueActivities;
    std::vector<std::pair<uint16_t, uint64_t>> observedResponseUsages;
    std::vector<std::pair<int, RemotePeerSession>> m_remotePeers;
    std::vector<uint32_t> queuedAddresses;
    ArkObjectiveComponent& objectives = objective;
    struct { void RecordStoryCommit(bool, const std::string&) {} } m_coverageDiscovery;

    bool IsReplayingRemoteDialogue() const { return replayingRemoteDialogue; }
    IGameTokenSystem* GetStoryGameTokenSystem() { return &tokenSystem; }
    void PrepareAuthoredMissionTransition(const char*) { ++nativePartyTravelRequests; m_arkLevelTransitionLoadActive = true; }
    bool IsRemoteDialogueRuntimeId(uint64_t) const { return false; }
    bool ShouldSuppressRemoteDialogueRetrigger(uint64_t) const { return false; }
    void RememberDialogueSpeakerForHook(ArkSpeakerBase*, const char*) {}
    void ObserveLocalDialogueTrigger(ArkSpeakerBase*, ArkConversation*, uint64_t ruleId, bool, const char*, ArkResponseQuery*, int, bool, int)
    {
        observedDialogueTriggers.push_back(ruleId);
    }
    std::unordered_map<uint64_t, uint64_t> m_dialogueStoryIdByRuntimeId;
    uint64_t ResolveDialogueStoryId(uint64_t runtimeId) const
    {
        const auto it = m_dialogueStoryIdByRuntimeId.find(runtimeId);
        return it != m_dialogueStoryIdByRuntimeId.end() ? it->second : runtimeId;
    }
    void OnLocalDialogueCompleted(uint64_t, bool, const char*) {}
    void ForgetDialogueRuntimeId(uint64_t runtimeId) { m_dialogueStoryIdByRuntimeId.erase(runtimeId); }
    void BindDialogueRuntimeId(uint64_t runtimeId, uint64_t storyId)
    {
        if (runtimeId != 0 && storyId != 0)
            m_dialogueStoryIdByRuntimeId.emplace(runtimeId, storyId);
    }
    void ObserveLocalDialogueActivity(uint64_t dialogueId, uint64_t, const char*)
    {
        observedDialogueActivities.push_back(dialogueId);
    }
    void OnLocalStoryResponseUsageChanged(ArkResponseManager*, uint16_t eventKind, uint64_t id, uint16_t, bool, const char*, ArkSpeakerBase* = nullptr, int = -1)
    {
        observedResponseUsages.push_back({eventKind, id});
    }
    bool IsLocalStoryResponseManager(ArkResponseManager* manager) const
    {
        return manager != nullptr && manager == g_pGame->m_pArkResponseManager.get();
    }
    bool ShouldSuppressDialogueStoryEvent(uint64_t) const { return false; }
    void OnLocalStoryConversationStatusChanged(ArkResponseManager*, uint64_t, int, bool, const char*);
    ArkObjectiveComponent* GetStoryObjectiveComponent() { return &objective; }
    bool IsLocalStoryObjectiveComponent(ArkObjectiveComponent* component) { return component == &objective; }
    void SerializeCoralQuestScans(ArkObjectiveComponent*, TSerialize);
    void ResetCoralQuestScans(ArkObjectiveComponent*);
    bool RecordCoralQuestScan(uint64_t, bool);
    void ApplyPendingCoralQuestScans();
    void SerializeGatheringEchoesSamples(ArkObjectiveComponent*, TSerialize);
    void ResetGatheringEchoesSamples(ArkObjectiveComponent*);
    bool RecordGatheringEchoesSample(uint64_t, bool);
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
    bool IsClientAreaAuthorityActive() const { return false; }
    EArkConversationStatus GetStoryResponseManager() const { return conversationStatus; }
    bool CanPlayNativeCookIntro(uint16_t nodeId = 0) const;
    void RecordLocalCookIntroNodePlayed(uint16_t nodeId);
    bool IsCookIntroDialogue(uint64_t ruleId) const;
    void OnLocalStoryRemoteEventTriggered(uint64_t, const char*);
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
    void EndCoopLoadGuardStoryCleanup(bool loadFailed);
    void EndCoopLoadGuardLevelUpdate(const std::string& nextLevelName);
    void ApplyRemoveRemotePeerEndpointState();
};
ModMain* gMod = nullptr;
void IFlowGraph::ActivatePort(SFlowAddress addr, SFlowSystemVoid)
{
    if (isCargoDoorGraph)
    {
        activations.push_back(addr);
        return;
    }
    activations.push_back(addr);
    if (isVoiceUnlockGraph)
        ++voiceUnlockActivations;
    if (routeThroughFlowHook)
    {
        FlowVoidOutput_Hook(this, addr, {});
        return;
    }
    ++nativeOutputs;
    activatedNodes.push_back(addr.node);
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
""" + voice_box_pred + coral_topic_filter + gathering_echoes_filter + send + coral + gathering_echoes + broadcast + remote_send + flow_hook + activate_remote_event + deep_storage_plot + alex_started + r"""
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
#if defined(__GNUC__)
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wc++20-compat"
#endif
""" + dialogue_trigger_hook + r"""
#if defined(__GNUC__)
#pragma GCC diagnostic pop
#endif
""" + dialogue_play_hook + conversation_status_cb + coral_receive + r"""
""" + remote_event_apply + r"""
    assert(m_applyingRemoteStoryEvent);
    if (IsCargoBayJournalPrerequisite(packet.eventKind, packet.targetId, packet.levelId))
        nativeTurretsReady = packet.count != 0;
    if (packet.eventKind == CoopProtocol::kStoryEventTaskCompleted && packet.targetId == kCargoBayOpenBayBTask)
    {
        // Model the native completion callback's GameTokenCheck, before the next packet applies.
        nativeBayCompletionDescriptions.push_back(nativeTurretsReady
            ? kCargoBayShippingFinalTurretsDescription : kCargoBayEarlyExitDescription);
    }
    nativeApply.push_back(packet);
    detail = "applied_story";
    return true;
}
""" + receive + r"""
    std::string detail;
""" + apply + r"""
""" + handle_retry + r"""
        ++m_droppedStoryEventPackets;
        ++m_storyEventFailures;
        m_lastStoryEvent = "failed_story_event_" + detail;
        return;
    }
    if (packet.eventId != 0)
        m_appliedStoryEventIds.insert(packet.eventId);
    if (packet.eventKind == CoopProtocol::kStoryEventRemoteEvent)
        nativeApply.push_back(packet);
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

void ModMain::EndCoopLoadGuardCoralCleanup(bool loadFailed)
{
    const bool arkLevelTransitionComplete = !loadFailed && m_arkLevelTransitionLoadActive;
""" + load_guard_coral_clear + r"""
}

void ModMain::EndCoopLoadGuardStoryCleanup(bool loadFailed)
{
    const bool arkLevelTransitionComplete = !loadFailed && m_arkLevelTransitionLoadActive;
""" + load_guard_story_clear + r"""
}

static uint64_t HashLevelName(const std::string& levelName) { return HashNormalizedLevelName(levelName); }

void ModMain::EndCoopLoadGuardLevelUpdate(const std::string& nextLevelName)
{
""" + load_guard_level_exit + r"""
}

void ModMain::ApplyRemoveRemotePeerEndpointState()
{
""" + remove_peer_cook_clear + r"""
}

""" + flush + coalescing + r"""
int main()
{
    SyncRegisteredRemoteEvents();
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

    // Cook intro: multi-node initiator without self-suppression, real ActivateRegisteredStoryRemoteEventById
    // expectedGraph filtering + beforeCount idempotency, DialogueLease/PlayResponse suppression, and
    // m_mirroringCookIntro clearing on conversation completion/interruption, level exit, disconnect & reload.
    {
        cookGraph.nativeOutputs = 0;
        cookGraph.activatedNodes.clear();
        cookQuestOtherGraph.nativeOutputs = 0;
        cookQuestOtherGraph.activatedNodes.clear();
        introSeqOtherGraph.nativeOutputs = 0;
        introSeqOtherGraph.activatedNodes.clear();
        cookGraphLoaded = true;
        cookGraphRegistered = true;
        SyncRegisteredRemoteEvents();

        ModMain cookInitiator;
        cookInitiator.m_localLevelName = kCookIntroLevel;
        cookInitiator.m_localLevelId = 42;
        cookInitiator.sameAreaReady = true;
        gMod = &cookInitiator;

        // Multi-node initiator firing: both Ark:RemoteEvent nodes (2 and 9) on FG_Sq_01_CookIntro
        // must execute natively without node 1 self-suppressing node 2, while sending only 1 wire packet.
        FlowVoidOutput_Hook(&cookGraph, {2, 0, true}, {});
        FlowVoidOutput_Hook(&cookGraph, {9, 0, true}, {});
        assert(cookGraph.nativeOutputs == 2);
        assert((cookGraph.activatedNodes == std::vector<TFlowNodeId>{2, 9}));
        assert(cookInitiator.sent.size() == 1);

        // Retriggering the same nodes later on the initiator must be suppressed.
        FlowVoidOutput_Hook(&cookGraph, {2, 0, true}, {});
        FlowVoidOutput_Hook(&cookGraph, {9, 0, true}, {});
        assert(cookGraph.nativeOutputs == 2 && cookInitiator.sent.size() == 1);

        const auto introPacket = cookInitiator.sent.front();
        assert(introPacket.eventKind == kStoryEventRemoteEvent && introPacket.targetId == kCookIntroStartEventId);
        assert(!IsCrossAreaStoryEvent(introPacket.eventKind, introPacket.targetId, introPacket.count));

        // DialogueLease + PlayResponse suppression for all 6 Sq_01_CookIntro rules in Crew Quarters.
        constexpr uint64_t kCookIntroRuleIds[] = {
            kCookIntroConversation,
            13680621263377555310ULL,
            13680621263400358911ULL,
            13680621263400358933ULL,
            13680621263400358989ULL,
            13680621263400359003ULL,
        };
        ArkSpeakerBase speaker{};
        ArkConversation nativeConversation{9001};
        ArkResponse nativeResponse{7001};
        speaker.m_pCurrentResponse = &nativeResponse;
        s_hookArkSpeakerBaseTriggerRule.nextResult = &nativeConversation;
        for (const uint64_t ruleId : kCookIntroRuleIds)
        {
            assert(cookInitiator.IsCookIntroDialogue(ruleId));
            ArkResponseRule rule{ruleId};
            assert(ArkSpeakerBase_TriggerRule_CoopHook(&speaker, ruleId, false, nullptr, nullptr, -1, false, 0) == &nativeConversation);
            assert(ArkSpeakerBase_PlayResponse_Hook(&speaker, rule, &nativeConversation, 0.0f, false, -1));
        }
        assert(cookInitiator.observedDialogueTriggers.empty());
        assert(cookInitiator.observedDialogueActivities.empty());
        assert(cookInitiator.observedResponseUsages.empty());

        // Unrelated Luka PA rule in Crew Quarters MUST still acquire DialogueLease & record response usage.
        constexpr uint64_t kUnrelatedLukaRuleId = 13680621263390535964ULL;
        assert(!cookInitiator.IsCookIntroDialogue(kUnrelatedLukaRuleId));
        {
            ArkResponseRule unrelatedRule{kUnrelatedLukaRuleId};
            assert(ArkSpeakerBase_TriggerRule_CoopHook(&speaker, kUnrelatedLukaRuleId, false, nullptr, nullptr, -1, false, 0) == &nativeConversation);
            assert(ArkSpeakerBase_PlayResponse_Hook(&speaker, unrelatedRule, &nativeConversation, 0.0f, false, -1));
            assert(cookInitiator.observedDialogueTriggers.size() == 1 && cookInitiator.observedDialogueTriggers.back() == kUnrelatedLukaRuleId);
            assert(cookInitiator.observedDialogueActivities.size() == 1 && cookInitiator.observedDialogueActivities.back() == kUnrelatedLukaRuleId);
            assert(cookInitiator.observedResponseUsages.size() == 2);
        }

        // Outside Crew Quarters, IsCookIntroDialogue must return false and never suppress.
        ModMain arboretumPeer;
        arboretumPeer.m_localLevelName = "campaign/executive/arboretum";
        gMod = &arboretumPeer;
        assert(!arboretumPeer.IsCookIntroDialogue(kCookIntroConversation));
        {
            ArkResponseRule rule{kCookIntroConversation};
            assert(ArkSpeakerBase_TriggerRule_CoopHook(&speaker, kCookIntroConversation, false, nullptr, nullptr, -1, false, 0) == &nativeConversation);
            assert(ArkSpeakerBase_PlayResponse_Hook(&speaker, rule, &nativeConversation, 0.0f, false, -1));
            assert(arboretumPeer.observedDialogueTriggers.size() == 1);
            assert(arboretumPeer.observedDialogueActivities.size() == 1);
            assert(arboretumPeer.observedResponseUsages.size() == 2);
        }

        // Listener replay via REAL ActivateRegisteredStoryRemoteEventById:
        // must fail cleanly if presentationGraph is not loaded or not registered,
        // and must NEVER activate matching nodes on unrelated graphs (CookQuestFGE / FG_IntroSequence).
        ModMain cookListener;
        cookListener.m_localLevelName = kCookIntroLevel;
        cookListener.m_localLevelId = cookInitiator.m_localLevelId;
        cookListener.sameAreaReady = true;
        cookListener.m_applyingRemoteStoryEvent = true;
        gMod = &cookListener;
        std::string detail;
        cookGraphLoaded = false;
        assert(!cookListener.ApplyStoryEventMutation(introPacket, detail) && !cookListener.m_mirroringCookIntro);
        assert(cookQuestOtherGraph.nativeOutputs == 0 && introSeqOtherGraph.nativeOutputs == 0);

        cookGraphLoaded = true;
        cookGraphRegistered = false;
        SyncRegisteredRemoteEvents();
        assert(!cookListener.ApplyStoryEventMutation(introPacket, detail) && !cookListener.m_mirroringCookIntro);
        assert(detail.find("registered_presentation_graph_not_found") != std::string::npos);
        assert(cookGraph.nativeOutputs == 2);
        assert(cookQuestOtherGraph.nativeOutputs == 0 && introSeqOtherGraph.nativeOutputs == 0);

        cookGraphRegistered = true;
        SyncRegisteredRemoteEvents();
        assert(cookListener.ApplyStoryEventMutation(introPacket, detail) && cookListener.m_mirroringCookIntro);
        assert(cookGraph.nativeOutputs == 4);
        assert((cookGraph.activatedNodes == std::vector<TFlowNodeId>{2, 9, 2, 9}));
        assert(cookQuestOtherGraph.nativeOutputs == 0 && introSeqOtherGraph.nativeOutputs == 0);

        // Idempotent second ApplyStoryEventMutation hits beforeCount != 0 without re-activating any graph.
        assert(cookListener.ApplyStoryEventMutation(introPacket, detail));
        assert(detail == "already_started_cook_intro");
        assert(cookGraph.nativeOutputs == 4);
        assert(cookQuestOtherGraph.nativeOutputs == 0 && introSeqOtherGraph.nativeOutputs == 0);

        // Subsequent local trigger on listener after remote replay must be suppressed for both nodes.
        cookListener.m_applyingRemoteStoryEvent = false;
        FlowVoidOutput_Hook(&cookGraph, {2, 0, true}, {});
        FlowVoidOutput_Hook(&cookGraph, {9, 0, true}, {});
        assert(cookGraph.nativeOutputs == 4 && cookListener.sent.empty());

        // While mirroring, the 4 Cook intro quest effects are suppressed; unrelated keycard pickup still sends.
        assert(!cookListener.QueueLocalStoryEventForHook(kStoryEventGlobalBool, 1546502705, 1, 0, "card shown"));
        assert(!cookListener.QueueLocalStoryEventForHook(kStoryEventGlobalBool, 1391021953, 1, 0, "waiting for award"));
        assert(!cookListener.QueueLocalStoryEventForHook(kStoryEventTaskCompleted, 12889009725031931472ULL, 2, 0, "talk completed"));
        assert(!cookListener.QueueLocalStoryEventForHook(kStoryEventTaskActivated, 844024417275571221ULL, 0, 0, "fetch award"));
        assert(cookListener.QueueLocalStoryEventForHook(kStoryEventGrantKeycard, 844024417296040047ULL, 1, 0, "native card pickup"));

        // m_mirroringCookIntro clearing 1: conversation started keeps it true; completed clears it.
        ArkResponseManager* respMgr = g_pGame->m_pArkResponseManager.get();
        const size_t sentBeforeStatus = cookListener.sent.size();
        cookListener.OnLocalStoryConversationStatusChanged(
            respMgr, kCookIntroConversation, static_cast<int>(EArkConversationStatus::started), true, "started");
        assert(cookListener.m_mirroringCookIntro);
        assert(cookListener.sent.size() == sentBeforeStatus);

        cookListener.OnLocalStoryConversationStatusChanged(
            respMgr, kCookIntroConversation, static_cast<int>(EArkConversationStatus::completed), true, "completed");
        assert(!cookListener.m_mirroringCookIntro);
        assert(cookListener.sent.size() == sentBeforeStatus);
        // Once cleared, quest effects are no longer permanently suppressed!
        assert(cookListener.QueueLocalStoryEventForHook(kStoryEventGlobalBool, 1546502705, 1, 0, "card shown after end"));
        assert(cookListener.QueueLocalStoryEventForHook(kStoryEventGlobalBool, 1391021953, 1, 0, "waiting for award after end"));
        assert(cookListener.QueueLocalStoryEventForHook(kStoryEventTaskCompleted, 12889009725031931472ULL, 2, 0, "talk completed after end"));
        assert(cookListener.QueueLocalStoryEventForHook(kStoryEventTaskActivated, 844024417275571221ULL, 0, 0, "fetch award after end"));

        // m_mirroringCookIntro clearing 2: conversation interrupted clears it.
        cookListener.m_mirroringCookIntro = true;
        cookListener.OnLocalStoryConversationStatusChanged(
            respMgr, kCookIntroConversation, static_cast<int>(EArkConversationStatus::interrupted), true, "interrupted");
        assert(!cookListener.m_mirroringCookIntro);

        // m_mirroringCookIntro clearing 3: leaving Crew Quarters in EndCoopLoadGuard clears it (staying keeps it).
        cookListener.m_mirroringCookIntro = true;
        cookListener.EndCoopLoadGuardLevelUpdate(kCookIntroLevel);
        assert(cookListener.m_mirroringCookIntro);
        cookListener.EndCoopLoadGuardLevelUpdate("campaign/executive/arboretum");
        assert(!cookListener.m_mirroringCookIntro);

        // m_mirroringCookIntro clearing 4: losing last remote peer in RemoveRemotePeer clears it.
        cookListener.m_localLevelName = kCookIntroLevel;
        cookListener.m_mirroringCookIntro = true;
        cookListener.m_remotePeers = {{1, RemotePeerSession{1, 1, 6, true, 0, 1, kCookIntroLevel}}};
        cookListener.ApplyRemoveRemotePeerEndpointState();
        assert(cookListener.m_mirroringCookIntro && cookListener.m_hasRemoteEndpoint);
        cookListener.m_remotePeers.clear();
        cookListener.ApplyRemoveRemotePeerEndpointState();
        assert(!cookListener.m_mirroringCookIntro && !cookListener.m_hasRemoteEndpoint);

        // Full save reload clears Cook intro replay & local node state so a reloaded save can run it again.
        cookListener.m_arkLevelTransitionLoadActive = false;
        cookListener.m_mirroringCookIntro = true;
        cookListener.m_hasRemoteEndpoint = true;
        cookListener.EndCoopLoadGuardStoryCleanup(false);
        assert(!cookListener.m_mirroringCookIntro);
        assert(!cookListener.m_cookIntroStartedByRemote);
        assert(cookListener.m_cookIntroLocalNodesFired.empty());
        assert(cookListener.m_storyRemoteEventCounts.count(kCookIntroStartEventId) == 0);
        assert(cookListener.CanPlayNativeCookIntro(2));

        ModMain alreadyPlaying;
        alreadyPlaying.m_localLevelName = kCookIntroLevel;
        alreadyPlaying.m_localLevelId = cookInitiator.m_localLevelId;
        alreadyPlaying.conversationStatus = EArkConversationStatus::started;
        gMod = &alreadyPlaying;
        assert(alreadyPlaying.ApplyStoryEventMutation(introPacket, detail));
        assert(!alreadyPlaying.m_mirroringCookIntro && cookGraph.nativeOutputs == 4);
        alreadyPlaying.m_localLevelName = "campaign/executive/arboretum";
        assert(!alreadyPlaying.ApplyStoryEventMutation(introPacket, detail) && cookGraph.nativeOutputs == 4);
        gMod = nullptr;
    }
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
    // Let the player at the voice lock finish natively while the other is still in Exterior.
    constexpr uint64_t arboretum = HashNormalizedLevelName(kDeepStorageEntranceLevel);
    for (const auto actorMode : {CoopNetworkMode::Host, CoopNetworkMode::Client})
    {
        ModMain actor;
        actor.m_networkMode = actorMode;
        actor.m_localLevelId = arboretum;
        actor.m_localLevelName = kDeepStorageEntranceLevel;
        actor.OnLocalStoryRemoteEventTriggered(kDeepStorageVoiceUnlockEventId, "native voice accepted");
        assert(actor.sent.size() == 1);
        const auto accepted = actor.sent.back();
        assert(accepted.eventKind == kStoryEventRemoteEvent && accepted.levelId == arboretum);
        assert(IsTravelSafeStoryPayload(wireKind, &accepted, sizeof(accepted)));
        // Only the authored event and its owning level get this route.
        auto wrongId = accepted;
        ++wrongId.targetId;
        assert(!IsTravelSafeStoryPayload(wireKind, &wrongId, sizeof(wrongId)));
        auto wrongLevel = accepted;
        wrongLevel.levelId = exterior;
        assert(!IsTravelSafeStoryPayload(wireKind, &wrongLevel, sizeof(wrongLevel)));
        actor.m_localLevelId = exterior;
        actor.m_localLevelName = "exterior";
        actor.sameAreaReady = true;
        actor.OnLocalStoryRemoteEventTriggered(kDeepStorageVoiceUnlockEventId, "wrong area");
        assert(actor.sent.size() == 1);

        ModMain receiver;
        receiver.m_networkMode = actorMode == CoopNetworkMode::Host ? CoopNetworkMode::Client : CoopNetworkMode::Host;
        receiver.m_localLevelId = exterior;
        ReliableEnvelopePacket envelope = {};
        envelope.payloadType = wireKind;
        envelope.payloadSize = sizeof(accepted);
        std::memcpy(envelope.payload, &accepted, sizeof(accepted));
        assert(!receiver.RetireDuringLoad(envelope));
        receiver.DispatchStoryEvent(PacketType::StoryEvent, envelope.payload, envelope.payloadSize);
        receiver.HandleStoryEvent(accepted);
        assert(receiver.m_pendingStoryEvents.size() == 1 && receiver.nativeApply.empty());

        // A pending voice acceptance must not retain unrelated journal writes in Arboretum.
        auto unrelated = accepted;
        ++unrelated.eventId;
        unrelated.eventKind = kStoryEventObjectiveDescription;
        unrelated.targetId = 123;
        receiver.HandleStoryEvent(unrelated);
        assert(receiver.m_pendingStoryEvents.size() == 1 && receiver.nativeApply.empty());

        ModMain rewound = receiver;
        ++rewound.m_localWorldEpoch;
        rewound.m_localLevelId = arboretum;
        rewound.FlushPendingStoryEvents();
        rewound.HandleStoryEvent(accepted);
        assert(rewound.m_pendingStoryEvents.empty() && rewound.nativeApply.empty());
        auto duringRestore = accepted;
        duringRestore.worldEpoch = rewound.m_localWorldEpoch;
        rewound.m_saveLoadGuardActive = true;
        rewound.HandleStoryEvent(duringRestore);
        assert(rewound.m_pendingStoryEvents.empty() && rewound.nativeApply.empty());

        ++receiver.save; // Same timeline: a quicksave need not have the same key.
        receiver.FlushPendingStoryEvents();
        assert(receiver.m_pendingStoryEvents.size() == 1 && receiver.nativeApply.empty());
        receiver.m_localLevelId = arboretum;
        receiver.m_localLevelName = kDeepStorageEntranceLevel;
        receiver.m_arkLevelTransitionLoadActive = true;
        receiver.FlushPendingStoryEvents();
        assert(receiver.m_pendingStoryEvents.size() == 1 && receiver.nativeApply.empty());
        receiver.m_arkLevelTransitionLoadActive = false;
        receiver.FlushPendingStoryEvents();
        receiver.HandleStoryEvent(accepted);
        assert(receiver.m_pendingStoryEvents.empty() && receiver.nativeApply.size() == 1);
        assert(receiver.nativeApply.front().eventId == accepted.eventId);
        receiver.m_applyingRemoteStoryEvent = true;
        receiver.OnLocalStoryRemoteEventTriggered(kDeepStorageVoiceUnlockEventId, "remote replay callback");
        assert(receiver.sent.empty());
        receiver.m_applyingRemoteStoryEvent = false;
    }

    // Deep Storage voice unlock: send-side deduplication, receiver-side beforeCount != 0
    // idempotency, EndCoopLoadGuard rewind clear, and Arboretum arrival retry.
    {
        voiceUnlockActivations = 0;
        voiceUnlockEventRegistered = true;
        SyncRegisteredRemoteEvents();
        flowGraphManagerReady = true;

        // Send-side deduplication: multiple listener nodes / both hooks must send only once.
        ModMain actor;
        actor.m_networkMode = CoopNetworkMode::Off;
        actor.m_localLevelId = arboretum;
        actor.m_localLevelName = kDeepStorageEntranceLevel;
        actor.OnLocalStoryRemoteEventTriggered(kDeepStorageVoiceUnlockEventId, "offline before host");
        assert(actor.sent.empty() && actor.m_storyRemoteEventCounts[kDeepStorageVoiceUnlockEventId] == 0);

        actor.m_networkMode = CoopNetworkMode::Host;
        actor.OnLocalStoryRemoteEventTriggered(kDeepStorageVoiceUnlockEventId, "FlowVoidOutput_Hook");
        actor.OnLocalStoryRemoteEventTriggered(kDeepStorageVoiceUnlockEventId, "CArkFlowGraphManager::ExecuteRemoteEvent");
        actor.OnLocalStoryRemoteEventTriggered(kDeepStorageVoiceUnlockEventId, "second SendRemoteEvent node");
        assert(actor.sent.size() == 1);
        assert(actor.m_storyRemoteEventCounts[kDeepStorageVoiceUnlockEventId] == 1);

        // Native area transition keeps the sent count; real save load / rewind clears it.
        actor.m_arkLevelTransitionLoadActive = true;
        actor.EndCoopLoadGuardStoryCleanup(false);
        assert(actor.m_storyRemoteEventCounts[kDeepStorageVoiceUnlockEventId] == 1);
        actor.OnLocalStoryRemoteEventTriggered(kDeepStorageVoiceUnlockEventId, "re-entering Arboretum");
        assert(actor.sent.size() == 1);

        actor.m_arkLevelTransitionLoadActive = false;
        actor.EndCoopLoadGuardStoryCleanup(true); // Failed load must not wipe state.
        assert(actor.m_storyRemoteEventCounts[kDeepStorageVoiceUnlockEventId] == 1);

        actor.EndCoopLoadGuardStoryCleanup(false); // Real save load / rewind clears it!
        assert(actor.m_storyRemoteEventCounts.count(kDeepStorageVoiceUnlockEventId) == 0);
        actor.OnLocalStoryRemoteEventTriggered(kDeepStorageVoiceUnlockEventId, "unlocked again after reload");
        assert(actor.sent.size() == 2);

        // Receiver-side arrival retry: FlowGraph not registered on tick 1, registers on tick 2.
        const auto accepted = actor.sent.front();
        ModMain receiver;
        receiver.m_networkMode = CoopNetworkMode::Client;
        receiver.m_localLevelId = exterior;
        receiver.m_localLevelName = "exterior";
        receiver.HandleStoryEvent(accepted);
        assert(receiver.m_pendingStoryEvents.size() == 1 && voiceUnlockActivations == 0);

        // Arrive in Arboretum before Ark:RemoteEvent node finishes registering.
        receiver.m_localLevelId = arboretum;
        receiver.m_localLevelName = kDeepStorageEntranceLevel;
        voiceUnlockEventRegistered = false;
        SyncRegisteredRemoteEvents();
        receiver.FlushPendingStoryEvents();
        assert(voiceUnlockActivations == 0);
        assert(receiver.m_pendingStoryEvents.size() == 1);
        assert(receiver.m_pendingStoryEvents.front().retryCount == 1);
        assert(receiver.m_droppedStoryEventPackets == 0);

        // If a save rewind happens while waiting to retry, pending unlock is cleanly dropped.
        ModMain rewoundWhileRetrying = receiver;
        ++rewoundWhileRetrying.m_localWorldEpoch;
        rewoundWhileRetrying.EndCoopLoadGuardStoryCleanup(false);
        voiceUnlockEventRegistered = true;
        SyncRegisteredRemoteEvents();
        rewoundWhileRetrying.FlushPendingStoryEvents();
        assert(rewoundWhileRetrying.m_pendingStoryEvents.empty() && voiceUnlockActivations == 0);

        // Tick 2 in Arboretum: FlowGraph node is now registered -> succeeds!
        voiceUnlockEventRegistered = true;
        SyncRegisteredRemoteEvents();
        receiver.FlushPendingStoryEvents();
        assert(receiver.m_pendingStoryEvents.empty());
        assert(voiceUnlockActivations == 1);
        assert(receiver.m_storyRemoteEventCounts[kDeepStorageVoiceUnlockEventId] == 1);

        // Receiver-side beforeCount != 0 idempotency guard: a second packet with a NEW eventId
        // must succeed idempotently WITHOUT activating the FlowGraph a second time.
        auto duplicateNewId = accepted;
        duplicateNewId.eventId = accepted.eventId + 99;
        std::string detail;
        assert(receiver.ApplyStoryEventMutation(duplicateNewId, detail));
        assert(detail == "already_applied_deep_storage_voice_unlock");
        assert(voiceUnlockActivations == 1);

        // After save rewind, EndCoopLoadGuard clears the count so a pre-unlock save can unlock again.
        receiver.m_arkLevelTransitionLoadActive = false;
        receiver.EndCoopLoadGuardStoryCleanup(false);
        assert(receiver.m_storyRemoteEventCounts.count(kDeepStorageVoiceUnlockEventId) == 0);
        auto postReloadUnlock = accepted;
        postReloadUnlock.eventId = accepted.eventId + 200;
        assert(receiver.ApplyStoryEventMutation(postReloadUnlock, detail));
        assert(voiceUnlockActivations == 2);

        // Bounded retry exhaustion: never loops forever if graph stays unregistered.
        ModMain stuckReceiver;
        stuckReceiver.m_networkMode = CoopNetworkMode::Client;
        stuckReceiver.m_localLevelId = arboretum;
        stuckReceiver.m_localLevelName = kDeepStorageEntranceLevel;
        voiceUnlockEventRegistered = false;
        SyncRegisteredRemoteEvents();
        stuckReceiver.HandleStoryEvent(accepted);
        for (int tick = 0; tick < 305; ++tick)
            stuckReceiver.FlushPendingStoryEvents();
        assert(stuckReceiver.m_pendingStoryEvents.empty());
        assert(stuckReceiver.m_droppedStoryEventPackets == 1);
        assert(stuckReceiver.m_storyEventFailures == 1);
        voiceUnlockEventRegistered = true;
        SyncRegisteredRemoteEvents();
    }

    // Gathering Echoes: unique Danielle voice samples (11 conversations + Pool +30%)
    // must sync across split areas without double-counting in same-area playback.
    {
        gatheringEchoesGraphReady = true;
        gatheringEchoesActivations.clear();

        constexpr uint64_t crewSample10 = 844024417291200561ULL;
        constexpr uint64_t lobbySample20 = 13680621263377264382ULL;
        constexpr uint64_t poolSample30 = kGatheringEchoesPoolSampleEventId;
        constexpr uint64_t crewQuarters = HashNormalizedLevelName("campaign/executive/crewfacilities");

        // FlowGraph RemoteEvent & ConversationEvent output filter checks.
        IFlowGraph remoteEventGraph;
        remoteEventGraph.nodeTypeName = "Ark:RemoteEvent";
        remoteEventGraph.inputValues = {{std::to_string(kDeepStorageVoiceUnlockEventId), true}};
        uint64_t parsedRemoteEventId = 0;
        assert(ReadStoryRemoteEventNodeId(remoteEventGraph, 1, parsedRemoteEventId) &&
            parsedRemoteEventId == kDeepStorageVoiceUnlockEventId);
        remoteEventGraph.inputValues = {{std::to_string(poolSample30), true}};
        assert(ReadStoryRemoteEventNodeId(remoteEventGraph, 1, parsedRemoteEventId) &&
            parsedRemoteEventId == poolSample30);
        remoteEventGraph.nodeTypeName = "Ark:SendRemoteEvent";
        assert(!ReadStoryRemoteEventNodeId(remoteEventGraph, 1, parsedRemoteEventId));

        IFlowGraph convGraph;
        convGraph.type = IFlowGraph::eFGT_GlobalAction;
        convGraph.nodeTypeName = "Ark:Dialog:ConversationEvent";
        convGraph.inputPorts = {{"conversation_Conversation"}, {nullptr}};
        convGraph.outputPorts = {{"OnStart"}, {"OnComplete"}, {"OnInterrupt"}, {nullptr}};
        convGraph.inputValues = {{std::to_string(crewSample10), true}};
        uint64_t parsedSample = 0;
        assert(!ReadGatheringEchoesConversationOutput(convGraph, {1, 0, true}, parsedSample)); // OnStart ignored
        assert(!ReadGatheringEchoesConversationOutput(convGraph, {1, 1, false}, parsedSample)); // input port ignored
        assert(ReadGatheringEchoesConversationOutput(convGraph, {1, 1, true}, parsedSample) && parsedSample == crewSample10);
        parsedSample = 0;
        assert(ReadGatheringEchoesConversationOutput(convGraph, {1, 2, true}, parsedSample) && parsedSample == crewSample10);
        convGraph.type = IFlowGraph::eFGT_Default;
        assert(!ReadGatheringEchoesConversationOutput(convGraph, {1, 1, true}, parsedSample)); // non-GlobalAction rejected
        convGraph.type = IFlowGraph::eFGT_GlobalAction;
        convGraph.inputValues = {{std::to_string(poolSample30), true}};
        assert(!ReadGatheringEchoesConversationOutput(convGraph, {1, 1, true}, parsedSample)); // Pool RemoteEvent ID rejected on ConversationEvent
        convGraph.inputValues = {{"999999999", true}};
        assert(!ReadGatheringEchoesConversationOutput(convGraph, {1, 1, true}, parsedSample)); // unrelated conversation rejected

        // Split-area collection: Player A in Crew Quarters plays recordings + Pool encounter,
        // while Player B is in Lobby/Exterior and plays Trauma Center counseling log.
        ModMain playerA;
        playerA.m_networkMode = CoopNetworkMode::Host;
        playerA.m_localLevelId = crewQuarters;
        playerA.m_localLevelName = "campaign/executive/crewfacilities";

        ModMain playerB;
        playerB.m_networkMode = CoopNetworkMode::Client;
        playerB.m_localLevelId = labs;
        playerB.m_localLevelName = "campaign/research/lobby";

        assert(playerA.RecordGatheringEchoesSample(crewSample10, false));
        assert(!playerA.RecordGatheringEchoesSample(crewSample10, false)); // local replay deduplicated
        assert(playerA.RecordGatheringEchoesSample(poolSample30, false));
        assert(!playerA.RecordGatheringEchoesSample(poolSample30, false)); // pool +30% deduplicated
        assert(playerA.sent.size() == 2);
        for (const auto& pkt : playerA.sent)
        {
            assert(pkt.eventKind == kStoryEventGatheringEchoesSample && pkt.count == 1);
            assert(IsTravelSafeStoryPayload(wireKind, &pkt, sizeof(pkt)));
            assert(!IsSupersedableStoryPacket(pkt));
        }

        // Player B receives Crew Quarters samples while in Lobby (split-area!).
        playerB.HandleStoryEvent(playerA.sent[0]);
        playerB.HandleStoryEvent(playerA.sent[1]);
        assert(gatheringEchoesActivations == (std::vector<uint64_t>{crewSample10, poolSample30}));
        // Later when Player B plays crewSample10 locally (or finishes a same-area replay), it is suppressed!
        assert(!playerB.RecordGatheringEchoesSample(crewSample10, false));
        assert(!playerB.RecordGatheringEchoesSample(poolSample30, false));

        // Player B plays Lobby Trauma Center +20% sample while Player A is still in Crew Quarters.
        assert(playerB.RecordGatheringEchoesSample(lobbySample20, false));
        assert(playerB.sent.size() == 1);
        auto lobbyPkt = playerB.sent.front();
        lobbyPkt.eventId = 501;
        playerA.HandleStoryEvent(lobbyPkt);
        assert(gatheringEchoesActivations == (std::vector<uint64_t>{crewSample10, poolSample30, lobbySample20}));
        assert(playerA.m_gatheringEchoesSamples == playerB.m_gatheringEchoesSamples);

        // Same-area reverse timing: peer's replayed recording finishes FIRST, then remote packet arrives.
        constexpr uint64_t sameAreaSample = 844024417278848244ULL;
        ModMain peerA;
        peerA.m_networkMode = CoopNetworkMode::Host;
        peerA.sameAreaReady = true;
        ModMain peerB;
        peerB.m_networkMode = CoopNetworkMode::Client;
        peerB.sameAreaReady = true;
        peerB.replayingRemoteDialogue = true;
        assert(peerB.RecordGatheringEchoesSample(sameAreaSample, false)); // B's native replay counts once
        assert(peerB.sent.empty()); // Dialogue replay does not echo
        peerB.replayingRemoteDialogue = false;
        assert(peerA.RecordGatheringEchoesSample(sameAreaSample, false)); // A finishes slightly later
        assert(peerA.sent.size() == 1);
        const size_t beforeActivations = gatheringEchoesActivations.size();
        peerB.HandleStoryEvent(peerA.sent.front()); // Must NOT double-count on B!
        assert(gatheringEchoesActivations.size() == beforeActivations);
        assert(peerA.m_gatheringEchoesSamples == peerB.m_gatheringEchoesSamples);

        // Area-load deferral + graph-not-ready retry + save/restore serialization.
        constexpr uint64_t deferredSample = 844024417294586548ULL;
        assert(peerA.RecordGatheringEchoesSample(deferredSample, false));
        const auto deferredPkt = peerA.sent.back();
        peerB.m_arkLevelTransitionLoadActive = true;
        peerB.HandleStoryEvent(deferredPkt);
        assert(peerB.m_pendingStoryEvents.size() == 1);
        peerB.m_arkLevelTransitionLoadActive = false;
        gatheringEchoesGraphReady = false;
        peerB.FlushPendingStoryEvents();
        assert(peerB.m_pendingStoryEvents.size() == 1 && peerB.m_pendingStoryEvents.front().retryCount == 1);
        gatheringEchoesGraphReady = true;
        peerB.FlushPendingStoryEvents();
        assert(peerB.m_pendingStoryEvents.empty());
        assert(gatheringEchoesActivations.back() == deferredSample);

        // Save/restore via ArkObjectiveComponent::Serialize and Reset.
        int savedSamples = 0;
        peerB.SerializeGatheringEchoesSamples(&peerB.objective, TSerialize{eST_SaveGame, SerializationMode::Write, savedSamples});
        assert(savedSamples == peerB.m_gatheringEchoesSamples && savedSamples != 0);
        peerB.ResetGatheringEchoesSamples(&peerB.objective);
        assert(peerB.m_gatheringEchoesSamples == 0);
        peerB.SerializeGatheringEchoesSamples(&peerB.objective, TSerialize{eST_SaveGame, SerializationMode::Read, savedSamples});
        assert(peerB.m_gatheringEchoesSamples == savedSamples);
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

    // Deep Storage lockdown, Alex-before-cabin ordering, FlowGraph guards, and save-load isolation.
    {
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

        // Receive-side AreaObjectEvent guard handles both Data Vault button (#83) and Arboretum voice box (#79).
        {
            CoopProtocol::AreaObjectEventPacket btnEvent = {};
            btnEvent.eventKind = CoopProtocol::kAreaObjectEventInteractiveObjectActive;
            btnEvent.targetGuid = kDataVaultReleaseButtonGuid;
            btnEvent.value = 1;
            std::string areaDetail;
            assert(!latePeer.ApplyAreaObjectEventMutation(btnEvent, areaDetail));
            assert(areaDetail == "ignored_data_vault_release_button_area_event");
            btnEvent.targetGuid = 0x402B53E2A7465E1CULL;
            assert(latePeer.ApplyAreaObjectEventMutation(btnEvent, areaDetail));
            assert(areaDetail == "local_only_deep_storage_voice_box");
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
        latePeer.OnLocalStoryConversationStatusChanged(g_pGame->m_pArkResponseManager.get(), kDeepStorageLockdownAlex,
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
            // Genuine cabin exit after local activation sets m_arkLevelTransitionLoadActive = true once.
            ModMain cabinPeer;
            cabinPeer.m_localLevelName = kDeepStorageLevel;
            cabinPeer.m_dataVaultReleaseEpoch = cabinPeer.m_localWorldEpoch;
            cabinPeer.m_dataVaultReleaseActivatedLocally = true;
            cabinPeer.BeginCoopLoadGuard("LEVEL_UNLOAD");
            assert(cabinPeer.m_arkLevelTransitionLoadActive && !cabinPeer.m_dataVaultReleaseActivatedLocally);
            // A subsequent visit to Deep Storage in the same world epoch does not reuse the consumed flag.
            cabinPeer.m_saveLoadGuardActive = false;
            cabinPeer.m_arkLevelTransitionLoadActive = false;
            cabinPeer.BeginCoopLoadGuard("LEVEL_UNLOAD");
            assert(!cabinPeer.m_arkLevelTransitionLoadActive &&
                cabinPeer.m_dataVaultReleaseEpoch == cabinPeer.m_localWorldEpoch);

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

            // EndCoopLoadGuardStoryCleanup resets Deep Storage plot state on real save load.
            ModMain saveRewindPeer;
            saveRewindPeer.m_deepStorageLockdownEpoch = saveRewindPeer.m_localWorldEpoch;
            saveRewindPeer.m_pendingDeepStorageLockdown = true;
            saveRewindPeer.m_dataVaultReleaseEpoch = saveRewindPeer.m_localWorldEpoch;
            saveRewindPeer.m_pendingDataVaultRelease = true;
            saveRewindPeer.EndCoopLoadGuardStoryCleanup(false);
            assert(saveRewindPeer.m_deepStorageLockdownEpoch == 0 && !saveRewindPeer.m_pendingDeepStorageLockdown &&
                saveRewindPeer.m_dataVaultReleaseEpoch == 0 && !saveRewindPeer.m_pendingDataVaultRelease);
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
    print("Story routing: shared access, native travel, Cargo arrival and early exit, unique Coral scans, Gathering Echoes, Deep Storage voice lock/lockdown/Data Vault, Cook intro and rewind passed")


if __name__ == "__main__":
    main()
