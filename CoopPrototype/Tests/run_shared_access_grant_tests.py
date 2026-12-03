#!/usr/bin/env python3
"""Exercise travel-safe story routing, access grants, Cargo journal, and native roster deaths with engine stubs."""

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
    dead_state = section("static bool IsStoryRosterDead(", "static void ArkRosterComponent_GivePassword_Hook(")
    roster_notice = section("void ModMain::SeedCommittedStoryRosterDeathsFromLocalRoster(", "void ModMain::RestoreLiveExamWeaverBinding(")
    application = section("        if (packet.eventKind == CoopProtocol::kStoryEventRosterKilled)\n        {",
                          "        bool before = false;")
    coalescing = section("bool IsSupersedableStoryPacket(", "ReliableSemanticKey BuildReliableSemanticKey(")
    send_story_actual = section("bool ModMain::SendStoryEventTo(", "bool ModMain::SendAreaObjectEventTo(").replace(
        "bool ModMain::SendStoryEventTo(", "bool ModMain::SendStoryEventToActual(", 1)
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
#include <memory>
#include <set>
#include <string>
#include <string_view>
#include <tuple>
#include <utility>
#include <vector>

using CoopProtocol::PacketType;
using CoopProtocol::StoryEventPacket;
enum class CoopNetworkMode { Off, Host, Client };
constexpr int kInvalidNetworkSocket = -1;
bool gameReady = true;
bool IsGameReady() { return gameReady; }
void LogCoop(const std::string&) {}
std::string StatusToken(const std::string& value) { return value; }
template<class Fn, class T>
bool TryGuardedCall(const char*, Fn fn, T& result, std::string*) { result = fn(); return true; }
template<class Fn>
bool TryGuardedVoidCall(const char*, Fn fn, std::string*) { fn(); return true; }

enum class EArkVitalSign { NoLifeSigns, Conscious };
struct CArkCharacterStatus
{
    uint64_t m_id = 1;
    bool m_bIsAlive = true;
    EArkVitalSign m_vitalSign = EArkVitalSign::Conscious;
};
struct ArkRosterComponent
{
    std::vector<CArkCharacterStatus> m_characterStatus{CArkCharacterStatus{1, true, EArkVitalSign::Conscious}};
    const CArkCharacterStatus* GetCharacterStatus(uint64_t id) const
    {
        for (const auto& entry : m_characterStatus)
        {
            if (entry.m_id == id)
                return &entry;
        }
        return nullptr;
    }
    CArkCharacterStatus* FindMutable(uint64_t id)
    {
        for (auto& entry : m_characterStatus)
        {
            if (entry.m_id == id)
                return &entry;
        }
        return nullptr;
    }
    void KillCharacter(uint64_t id);
};
struct ArkPlayer
{
    struct { std::unique_ptr<ArkRosterComponent> m_pRosterComponent = std::make_unique<ArkRosterComponent>(); } m_playerComponent;
    static ArkPlayer* GetInstancePtr() { static ArkPlayer player; return &player; }
};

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
    uint32_t resolvedHostAddress = 99;
    uint16_t resolvedHostPort = 27015;
    bool hostEndpointResolvable = true;
    uint32_t m_localWorldEpoch = 6;
    uint64_t m_localLevelId = 0;
    std::string m_localLevelName = "exterior";
    uint64_t save = 100;
    uint32_t m_storyRevision = 0;
    uint32_t m_reentrantStoryEventSkips = 0;
    uint32_t m_storyEventFailures = 0;
    uint32_t m_sentStoryEventPackets = 0;
    uint32_t m_receivedStoryEventPackets = 0;
    uint32_t m_droppedStoryEventPackets = 0;
    uint32_t m_duplicateStoryEventPackets = 0;
    uint32_t m_enemyAuthorityCandidateRouteSends = 0;
    uint64_t m_lastStoryEventId = 0;
    std::string m_lastStoryEvent;
    std::set<uint64_t> m_appliedStoryEventIds;
    struct PendingStoryEvent { StoryEventPacket packet; bool keepUntilArea; };
    std::vector<PendingStoryEvent> m_pendingStoryEvents;
    std::set<uint64_t> m_committedStoryRosterDeaths;
    std::vector<StoryEventPacket> sent;
    std::vector<StoryEventPacket> nativeApply;
    bool nativeTurretsReady = false;
    std::vector<uint64_t> nativeBayCompletionDescriptions;
    std::vector<std::pair<int, RemotePeerSession>> m_remotePeers;
    std::vector<uint32_t> queuedAddresses;
    std::vector<uint16_t> queuedPorts;
    struct { void RecordStoryCommit(bool, const std::string&) {} } m_coverageDiscovery;

    bool IsReplayingRemoteDialogue() const { return false; }
    bool IsClientAreaAuthorityActive() const { return false; }
    bool IsSessionGameplayReady() const { return sameAreaReady; }
    uint64_t CurrentHostSaveKeyHash() const { return save; }
    uint64_t GetLocalAccountToken() const { return 42; }
    bool ResolveSessionHostEndpoint(uint32_t& address, uint16_t& port) const
    {
        if (!hostEndpointResolvable)
            return false;
        address = resolvedHostAddress;
        port = resolvedHostPort;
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
    bool SendStoryEventToActual(const StoryEventPacket&, uint32_t, uint16_t, const char*);
    bool QueueReliablePayloadToEndpoint(uint16_t, const void*, uint16_t, uint32_t address, uint16_t port,
        uint64_t, const char*)
    {
        queuedAddresses.push_back(address);
        queuedPorts.push_back(port);
        return true;
    }
    bool QueueLocalStoryEventForHook(uint16_t, uint64_t, int32_t, uint16_t, const char*,
        const char* = nullptr, uint64_t = 0, uint64_t = 0, uint16_t = 0, int32_t = 0);
    bool SendReliablePayloadTo(uint16_t, const void*, uint16_t, uint32_t, uint16_t, const char*);
    void HandleStoryEvent(const StoryEventPacket&);
    void DispatchStoryEvent(PacketType, const uint8_t*, uint16_t);
    bool RetireDuringLoad(const CoopProtocol::ReliableEnvelopePacket&) const;
    void RelayTravelSafeStory(const CoopProtocol::ReliableEnvelopePacket&, const RemotePeerSession&);
    void FlushPendingStoryEvents();
    void SeedCommittedStoryRosterDeathsFromLocalRoster();
    void OnLocalStoryRosterStatusNotified(uint64_t, const CArkCharacterStatus*);
    bool ApplyRosterDeath(const StoryEventPacket&, std::string&);
};
ModMain* activeRosterObserver = nullptr;
void ArkRosterComponent::KillCharacter(uint64_t id)
{
    if (auto* entry = FindMutable(id))
    {
        entry->m_bIsAlive = false;
        activeRosterObserver->OnLocalStoryRosterStatusNotified(id, entry);
        entry->m_vitalSign = EArkVitalSign::NoLifeSigns;
        activeRosterObserver->OnLocalStoryRosterStatusNotified(id, entry);
    }
}
""" + cargo_ids + access + dead_state + roster_notice + r"""
bool ModMain::ApplyRosterDeath(const StoryEventPacket& packet, std::string& detail)
{
    std::string reason;
    auto* component = ArkPlayer::GetInstancePtr()->m_playerComponent.m_pRosterComponent.get();
""" + application + r"""
    return false;
}
""" + send_story_actual + send + broadcast + receive + r"""
    if (IsCargoBayJournalPrerequisite(packet.eventKind, packet.targetId, packet.levelId))
        nativeTurretsReady = packet.count != 0;
    if (packet.eventKind == CoopProtocol::kStoryEventTaskCompleted && packet.targetId == kCargoBayOpenBayBTask)
    {
        // Model the native completion callback's GameTokenCheck, before the next packet applies.
        nativeBayCompletionDescriptions.push_back(nativeTurretsReady
            ? kCargoBayShippingFinalTurretsDescription : kCargoBayEarlyExitDescription);
    }
    nativeApply.push_back(packet);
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

void ModMain::RelayTravelSafeStory(const CoopProtocol::ReliableEnvelopePacket& packet, const RemotePeerSession& sender)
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
    const std::tuple<uint16_t, uint64_t, const char*> sharedEvents[] = {
        {kStoryEventGrantKeycard, 844024417264850262ULL, ""},
        {kStoryEventGrantKeycode, 761057047999439940ULL, "0197"},
        {kStoryEventRosterPassword, 761057047963313144ULL, ""},
        {kStoryEventRosterKilled, 1, ""},
    };

    for (const auto& [kind, id, code] : sharedEvents)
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
        observer.RelayTravelSafeStory(envelope, sender);
        assert(observer.queuedAddresses == std::vector<uint32_t>{12});

        // Defer during active native area transition load.
        observer.m_arkLevelTransitionLoadActive = true;
        observer.m_saveLoadGuardActive = true;
        observer.m_pendingPostLoadResync = true;
        observer.DispatchStoryEvent(PacketType::StoryEvent, envelope.payload, envelope.payloadSize);
        assert(observer.m_lastStoryEvent == (kind == kStoryEventRosterKilled
            ? "deferred_roster_death_during_area_load" : "deferred_access_grant_during_area_load"));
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

        // Defer during post-area-transition window (!m_arkLevelTransitionLoadActive && m_pendingPostLoadResync)
        // AND while !IsGameReady(), instead of dropping permanently.
        auto postTransition = later;
        ++postTransition.eventId;
        observer.m_saveLoadGuardActive = false;
        observer.m_arkLevelTransitionLoadActive = false;
        observer.m_pendingPostLoadResync = true;
        observer.HandleStoryEvent(postTransition);
        assert(observer.m_pendingStoryEvents.size() == 1 && observer.nativeApply.size() == 2);
        assert(observer.m_lastStoryEvent == (kind == kStoryEventRosterKilled
            ? "deferred_roster_death_during_area_load" : "deferred_access_grant_during_area_load"));
        observer.FlushPendingStoryEvents();
        assert(observer.m_pendingStoryEvents.size() == 1 && observer.nativeApply.size() == 2);
        observer.m_pendingPostLoadResync = false;
        gameReady = false;
        auto notReadyYet = postTransition;
        ++notReadyYet.eventId;
        observer.HandleStoryEvent(notReadyYet);
        assert(observer.m_pendingStoryEvents.size() == 2 && observer.nativeApply.size() == 2);
        assert(observer.m_lastStoryEvent == (kind == kStoryEventRosterKilled
            ? "deferred_roster_death_during_area_load" : "deferred_access_grant_during_area_load"));
        observer.FlushPendingStoryEvents();
        assert(observer.m_pendingStoryEvents.size() == 2 && observer.nativeApply.size() == 2);
        gameReady = true;
        observer.FlushPendingStoryEvents();
        assert(observer.m_pendingStoryEvents.empty() && observer.nativeApply.size() == 4);

        // Drop during genuine save load (m_saveLoadGuardActive && !m_arkLevelTransitionLoadActive) and on rewind.
        later = notReadyYet;
        ++later.eventId;
        observer.m_saveLoadGuardActive = true;
        observer.HandleStoryEvent(later);
        assert(observer.m_pendingStoryEvents.empty() && observer.nativeApply.size() == 4);
        assert(observer.m_lastStoryEvent == (kind == kStoryEventRosterKilled
            ? "drop_roster_death_during_save_load" : "drop_access_grant_during_save_load"));
        observer.m_saveLoadGuardActive = false;
        ++observer.m_localWorldEpoch;
        observer.HandleStoryEvent(later); // Event from an old world after rewind.
        assert(observer.nativeApply.size() == 4);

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

    // Client SendStoryEventTo must route through the resolved session Host endpoint (3+ player safety).
    {
        ModMain client;
        client.m_networkMode = CoopNetworkMode::Client;
        client.resolvedHostAddress = 777;
        client.resolvedHostPort = 27016;
        StoryEventPacket packet = {};
        packet.eventKind = kStoryEventRosterKilled;
        packet.targetId = 1;
        packet.count = 1;
        assert(client.SendStoryEventToActual(packet, 123, 9999, "story send"));
        assert(client.queuedAddresses == std::vector<uint32_t>{777});
        assert(client.queuedPorts == std::vector<uint16_t>{27016});
        assert(client.m_sentStoryEventPackets == 1);
        client.hostEndpointResolvable = false;
        assert(!client.SendStoryEventToActual(packet, 123, 9999, "story send"));
        assert(client.m_sentStoryEventPackets == 1);
    }

    ModMain mod;
    for (const auto kind : {kStoryEventGrantFabricationPlan, kStoryEventRosterDiscovered,
            kStoryEventUtilityHidden, kStoryEventConversationStatus,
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
        router.RelayTravelSafeStory(envelope, sender);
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

    // The authored nodes set vital signs and alive separately. Neither field alone commits a death.
    ModMain rosterObserver;
    activeRosterObserver = &rosterObserver;
    auto& roster = *ArkPlayer::GetInstancePtr()->m_playerComponent.m_pRosterComponent;
    roster.m_characterStatus = {
        CArkCharacterStatus{1, true, EArkVitalSign::Conscious},
        CArkCharacterStatus{2, false, EArkVitalSign::NoLifeSigns},
    };
    auto& status = roster.m_characterStatus[0];
    const auto notify = [&] { rosterObserver.OnLocalStoryRosterStatusNotified(status.m_id, &status); };
    status.m_vitalSign = EArkVitalSign::NoLifeSigns;
    notify();
    assert(rosterObserver.sent.empty());
    status.m_bIsAlive = false;
    notify();
    notify();
    assert(rosterObserver.sent.size() == 1 && rosterObserver.sent.front().eventKind == kStoryEventRosterKilled);

    status = CArkCharacterStatus{1, true, EArkVitalSign::Conscious};
    notify();
    status.m_bIsAlive = false;
    notify();
    assert(rosterObserver.sent.size() == 1);
    rosterObserver.m_saveLoadGuardActive = true;
    status.m_vitalSign = EArkVitalSign::NoLifeSigns;
    notify();
    rosterObserver.m_saveLoadGuardActive = false;
    CArkCharacterStatus unrelatedStatus = status;
    rosterObserver.OnLocalStoryRosterStatusNotified(status.m_id, &unrelatedStatus);
    rosterObserver.OnLocalStoryRosterStatusNotified(0, &status);
    rosterObserver.OnLocalStoryRosterStatusNotified(status.m_id, nullptr);
    assert(rosterObserver.sent.size() == 1);

    // A partial local write isn't "already dead"; native KillCharacter completes it without an echo.
    status.m_vitalSign = EArkVitalSign::Conscious;
    const auto death = rosterObserver.sent.front();
    rosterObserver.m_applyingRemoteStoryEvent = true;
    std::string detail;
    assert(rosterObserver.ApplyRosterDeath(death, detail) && detail == "applied_roster_killed");
    assert(IsStoryRosterDead(status));
    assert(rosterObserver.ApplyRosterDeath(death, detail) && detail == "already_roster_killed");
    rosterObserver.m_applyingRemoteStoryEvent = false;
    notify();
    assert(rosterObserver.sent.size() == 1);

    status = CArkCharacterStatus{1, true, EArkVitalSign::Conscious};
    notify();
    roster.KillCharacter(status.m_id);
    assert(rosterObserver.sent.size() == 2);

    // Seeding on save-load completion prevents spurious broadcasts for already-dead crew when
    // NotifyListeners fires later (e.g., corpse discovery or security tracking), while still
    // broadcasting live deaths of living characters and resurrected characters after save rewind.
    roster.m_characterStatus = {
        CArkCharacterStatus{1, true, EArkVitalSign::Conscious},     // Resurrected in loaded save!
        CArkCharacterStatus{2, false, EArkVitalSign::NoLifeSigns},  // Already dead in loaded save!
        CArkCharacterStatus{3, true, EArkVitalSign::Conscious},     // Living in loaded save!
    };
    rosterObserver.sent.clear();
    rosterObserver.SeedCommittedStoryRosterDeathsFromLocalRoster();
    assert(rosterObserver.m_committedStoryRosterDeaths.count(2) == 1);
    assert(rosterObserver.m_committedStoryRosterDeaths.count(1) == 0);
    assert(rosterObserver.m_committedStoryRosterDeaths.count(3) == 0);
    // Corpse discovery / tracking triggers NotifyListeners on already-dead crew #2 -> must NOT broadcast.
    rosterObserver.OnLocalStoryRosterStatusNotified(2, &roster.m_characterStatus[1]);
    assert(rosterObserver.sent.empty());
    // Resurrected crew #1 killed live -> MUST broadcast.
    roster.KillCharacter(1);
    assert(rosterObserver.sent.size() == 1 && rosterObserver.sent.back().targetId == 1);
    // Living crew #3 killed live -> MUST broadcast once.
    roster.KillCharacter(3);
    assert(rosterObserver.sent.size() == 2 && rosterObserver.sent.back().targetId == 3);
    rosterObserver.OnLocalStoryRosterStatusNotified(3, &roster.m_characterStatus[2]);
    assert(rosterObserver.sent.size() == 2);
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
    print("Story routing: shared access, native roster deaths, native travel, late Cargo journal and rewind passed")


if __name__ == "__main__":
    main()
