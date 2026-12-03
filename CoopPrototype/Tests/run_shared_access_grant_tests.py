#!/usr/bin/env python3
"""Exercise production cross-area stories with stubbed engine and transport calls."""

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

    access = section("bool IsSharedAccessGrant(", "bool IsAreaScopedReliablePayload(")
    deep_storage_ids = section("constexpr char kDeepStorageLevel[]", "constexpr int kLevelTransitionDestinationToken")
    send = section("bool ModMain::QueueLocalStoryEventForHook(", "std::vector<Vec3> ModMain::GetDoorPlayerPositions(")
    receive = section("void ModMain::HandleStoryEvent(", "    // A remote peer may commit conversation completion")
    broadcast = section("bool ModMain::SendReliablePayloadTo(", "bool ModMain::QueueReliablePayloadToEndpoint(")
    envelope = section("    if (!isCrossWorldControlPayload &&\n        !IsCrossAreaStoryPayload", "    {\n")
    relay = section("    const bool crossAreaStory = IsCrossAreaStoryPayload(packet.payloadType", "\n}\n")
    coral = section("void ModMain::SerializeCoralQuestScans(", "bool ModMain::IsLocalStoryUtilityComponent(")
    coral_receive = section("bool ModMain::ApplyStoryEventMutation(", "    ArkPlayer* player =")
    vault_wait = section("bool ModMain::IsDataVaultWaitingForAlex(", "    auto* entities = gEnv->pEntitySystem;")
    reset_plot = section("void ModMain::ResetDeepStoragePlot(", "bool ModMain::EnsureDeepStorageForPlot(")
    alex_started = section("void ModMain::OnDeepStorageAlexStarted(", "    if (ShouldSuppressDialogueStoryEvent(id))")
    dispatch_start = source.index("void ModMain::HandleReliablePayload(")
    dispatch_start = source.index("    case CoopProtocol::PacketType::StoryEvent:", dispatch_start)
    dispatch = source[dispatch_start:source.index("    case CoopProtocol::PacketType::AreaObjectEvent:", dispatch_start)]
    flush = section("    if (!m_pendingSharedAccessGrants.empty()", "    TickReceivePackets(")
    fixture = r"""
#include "CoopProtocol.h"
#include <algorithm>
#include <array>
#include <cassert>
#include <cstring>
#include <set>
#include <string>
#include <tuple>
#include <utility>
#include <vector>

using CoopProtocol::PacketType;
using CoopProtocol::StoryEventPacket;
enum class CoopNetworkMode { Off, Host, Client };
enum class EArkObjectiveTaskState { INACTIVE, ACTIVE, COMPLETED };
enum class EArkConversationStatus { started, completed, interrupted };
struct ArkResponseManager {};
constexpr uint64_t kCoralExteriorTask = 844024417286442820ull;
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
int entities = 1;
struct { int* pEntitySystem = &entities; } engine;
auto* gEnv = &engine;
uint64_t HashLevelName(const std::string&) { return 414; }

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
    bool m_loadControlNetworkPumpActive = false;
    bool sameAreaReady = false;
    uint16_t m_remotePort = 1;
    uint32_t m_remoteAddress = 1;
    uint32_t m_localWorldEpoch = 6;
    uint64_t m_localLevelId = 0;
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
    std::string m_localLevelName;
    ArkObjectiveComponent objective;
    int m_coralQuestScans = 0;
    int m_pendingCoralQuestScans = 0;
    uint32_t m_deepStorageLockdownEpoch = 0;
    bool m_pendingDeepStorageLockdown = false;
    bool m_pendingDeepStorageLockdownBroadcast = false;
    float m_deepStorageAlexStartWait = 0.0f;
    bool m_deepStorageAlexPlaying = false;
    uint32_t m_dataVaultReleaseEpoch = 0;
    bool m_pendingDataVaultRelease = false;
    int nativeCabinRuns = 0;
    int nativePartyTravelRequests = 0;
    std::set<uint64_t> m_appliedStoryEventIds;
    std::vector<StoryEventPacket> m_pendingSharedAccessGrants;
    std::vector<StoryEventPacket> sent;
    std::vector<StoryEventPacket> nativeApply;
    std::vector<std::pair<int, RemotePeerSession>> m_remotePeers;
    std::vector<uint32_t> queuedAddresses;
    struct { void RecordStoryCommit(bool, const std::string&) {} } m_coverageDiscovery;

    bool IsReplayingRemoteDialogue() const { return false; }
    ArkObjectiveComponent* GetStoryObjectiveComponent() { return &objective; }
    bool IsLocalStoryObjectiveComponent(ArkObjectiveComponent* component) { return component == &objective; }
    void SerializeCoralQuestScans(ArkObjectiveComponent*, TSerialize);
    void ResetCoralQuestScans(ArkObjectiveComponent*);
    bool RecordCoralQuestScan(uint64_t, bool);
    void ApplyPendingCoralQuestScans();
    bool ApplyStoryEventMutation(const StoryEventPacket&, std::string&);
    bool EnsureDeepStorageForPlot() { ++nativePartyTravelRequests; return true; }
    bool IsDataVaultWaitingForAlex(float);
    bool PlayPendingDataVaultRelease(float);
    void ResetDeepStoragePlot();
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
    void FlushSharedAccessGrants();
};
""" + deep_storage_ids + access + send + coral + broadcast + reset_plot + vault_wait + r"""
    m_pendingDataVaultRelease = false;
    ++nativeCabinRuns;
    return false;
}
""" + alex_started + r"""
    (void)reason;
}
""" + coral_receive + r"""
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
        assert(observer.m_pendingSharedAccessGrants.size() == 1 && observer.nativeApply.size() == 1);
        observer.m_arkLevelTransitionLoadActive = false;
        observer.m_saveLoadGuardActive = false;
        observer.FlushSharedAccessGrants();
        assert(observer.m_pendingSharedAccessGrants.size() == 1 && observer.nativeApply.size() == 1);
        observer.m_pendingPostLoadResync = false;
        gameReady = false;
        observer.FlushSharedAccessGrants();
        assert(observer.m_pendingSharedAccessGrants.size() == 1 && observer.nativeApply.size() == 1);
        gameReady = true;
        observer.FlushSharedAccessGrants();
        assert(observer.m_pendingSharedAccessGrants.empty() && observer.nativeApply.size() == 2);

        ++later.eventId;
        observer.m_saveLoadGuardActive = true;
        observer.HandleStoryEvent(later);
        assert(observer.m_pendingSharedAccessGrants.empty() && observer.nativeApply.size() == 2);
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

    ModMain scanner;
    ModMain observer;
    const uint64_t a = kCoralExteriorMarkers[0];
    const uint64_t b = kCoralExteriorMarkers[1];
    assert(scanner.RecordCoralQuestScan(a, false));
    assert(!scanner.RecordCoralQuestScan(a, false));
    assert(scanner.sent.size() == 1);
    assert(!IsCrossAreaStoryEvent(kStoryEventCoralQuestScan, 123, 1, 0));
    assert(!IsCrossAreaStoryEvent(kStoryEventCoralQuestScan, a, 2, 0));
    observer.m_localLevelName = "campaign/station/lobby";
    observer.m_saveLoadGuardActive = true;
    observer.m_arkLevelTransitionLoadActive = true;
    observer.HandleStoryEvent(scanner.sent.back());
    observer.ApplyPendingCoralQuestScans();
    assert(observer.m_pendingCoralQuestScans == 1 && nativeCoralPulses == 0);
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

    ModMain vaultSource;
    ModMain latePeer;
    vaultSource.m_localLevelId = HashLevelName(kDeepStorageLevel);
    assert(!IsCrossAreaStoryEvent(kStoryEventGlobalBool, kDeepStorageLockdownToken, 0,
        kStoryEventFlagDeepStorageLockdown));
    assert(!IsCrossAreaStoryEvent(kStoryEventTaskCompleted, kDataVaultEscapeTask, 2, 0));
    assert(vaultSource.QueueLocalStoryEventForHook(kStoryEventGlobalBool, kDeepStorageLockdownToken, 1,
        kStoryEventFlagDeepStorageLockdown, "native Alex lockdown"));
    assert(vaultSource.QueueLocalStoryEventForHook(kStoryEventTaskCompleted, kDataVaultEscapeTask, 2,
        kStoryEventFlagDataVaultRelease, "native vault button"));
    const auto lockdown = vaultSource.sent.front();
    auto release = vaultSource.sent.back();
    latePeer.m_saveLoadGuardActive = true;
    latePeer.m_arkLevelTransitionLoadActive = true;
    latePeer.m_pendingPostLoadResync = true;
    latePeer.HandleStoryEvent(lockdown);
    latePeer.HandleStoryEvent(release);
    latePeer.PlayPendingDataVaultRelease(100.0f);
    assert(latePeer.m_pendingDataVaultRelease && latePeer.m_pendingDeepStorageLockdown &&
        latePeer.nativeCabinRuns == 0 && latePeer.nativePartyTravelRequests == 0);

    latePeer.m_saveLoadGuardActive = false;
    latePeer.m_arkLevelTransitionLoadActive = false;
    latePeer.m_pendingPostLoadResync = false;
    latePeer.m_localLevelName = kDeepStorageLevel;
    latePeer.m_pendingDeepStorageLockdown = false; // Native graph consumes lockdown.
    latePeer.m_deepStorageAlexStartWait = kDeepStorageAlexStartTimeout;
    latePeer.PlayPendingDataVaultRelease(1.0f);
    assert(latePeer.nativeCabinRuns == 0);
    latePeer.OnDeepStorageAlexStarted();
    latePeer.PlayPendingDataVaultRelease(100.0f);
    assert(latePeer.nativeCabinRuns == 0); // Active dialogue has no timeout.
    latePeer.OnLocalStoryConversationStatusChanged(nullptr, kDeepStorageLockdownAlex,
        static_cast<int>(EArkConversationStatus::completed), true, "native dialogue");
    latePeer.PlayPendingDataVaultRelease(1.0f);
    assert(latePeer.nativeCabinRuns == 1 && !latePeer.m_pendingDataVaultRelease);
    ++release.eventId;
    latePeer.HandleStoryEvent(release);
    latePeer.PlayPendingDataVaultRelease(1.0f);
    assert(latePeer.nativeCabinRuns == 1);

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

    ModMain offsite;
    offsite.m_localLevelName = "campaign/executive/arboretum";
    auto wrongLevel = release;
    wrongLevel.levelId = 12;
    offsite.HandleStoryEvent(wrongLevel);
    assert(!offsite.m_pendingDataVaultRelease && !offsite.PlayPendingDataVaultRelease(1.0f));
    offsite.HandleStoryEvent(release);
    assert(offsite.PlayPendingDataVaultRelease(1.0f) && offsite.nativePartyTravelRequests == 1);
    assert(offsite.nativeCabinRuns == 0);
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
    print("Cross-area story: access, unique Coral scans, Alex-before-cabin order and rewind passed")


if __name__ == "__main__":
    main()
