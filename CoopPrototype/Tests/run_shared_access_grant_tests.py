#!/usr/bin/env python3
"""Exercise cross-area access grants and roster deaths with engine stubs."""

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

    access = section("bool IsCrossAreaStoryEvent(", "bool IsAreaScopedReliablePayload(")
    dead_state = section("static bool IsStoryRosterDead(", "static void ArkRosterComponent_GivePassword_Hook(")
    roster_notice = section("void ModMain::OnLocalStoryRosterStatusNotified(", "void ModMain::RestoreLiveExamWeaverBinding(")
    application = section("        if (packet.eventKind == CoopProtocol::kStoryEventRosterKilled)\n        {",
                          "        bool before = false;")
    send = section("bool ModMain::QueueLocalStoryEventForHook(", "std::vector<Vec3> ModMain::GetDoorPlayerPositions(")
    receive = section("void ModMain::HandleStoryEvent(", "    // A remote peer may commit conversation completion")
    broadcast = section("bool ModMain::SendReliablePayloadTo(", "bool ModMain::QueueReliablePayloadToEndpoint(")
    envelope = section("    if (!isCrossWorldControlPayload &&\n        !IsCrossAreaStoryPayload", "    {\n")
    relay = section("    const bool crossAreaStory = IsCrossAreaStoryPayload(packet.payloadType", "\n}\n")
    dispatch_start = source.index("void ModMain::HandleReliablePayload(")
    dispatch_start = source.index("    case CoopProtocol::PacketType::StoryEvent:", dispatch_start)
    dispatch = source[dispatch_start:source.index("    case CoopProtocol::PacketType::AreaObjectEvent:", dispatch_start)]
    flush = section("    if (!m_pendingCrossAreaStoryEvents.empty()", "    TickReceivePackets(")
    fixture = r"""
#include "CoopProtocol.h"
#include <algorithm>
#include <cassert>
#include <cstring>
#include <memory>
#include <set>
#include <string>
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
    uint64_t id = 1;
    bool m_bIsAlive = true;
    EArkVitalSign m_vitalSign = EArkVitalSign::Conscious;
};
struct ArkRosterComponent
{
    CArkCharacterStatus status;
    const CArkCharacterStatus* GetCharacterStatus(uint64_t id) const { return id == status.id ? &status : nullptr; }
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
    std::set<uint64_t> m_appliedStoryEventIds;
    std::vector<StoryEventPacket> m_pendingCrossAreaStoryEvents;
    std::set<uint64_t> m_committedStoryRosterDeaths;
    std::vector<StoryEventPacket> sent;
    std::vector<StoryEventPacket> nativeApply;
    std::vector<std::pair<int, RemotePeerSession>> m_remotePeers;
    std::vector<uint32_t> queuedAddresses;
    struct { void RecordStoryCommit(bool, const std::string&) {} } m_coverageDiscovery;

    bool IsReplayingRemoteDialogue() const { return false; }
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
    void RelayCrossAreaStory(const CoopProtocol::ReliableEnvelopePacket&, const RemotePeerSession&);
    void FlushCrossAreaStory();
    void OnLocalStoryRosterStatusNotified(uint64_t, const CArkCharacterStatus*);
    bool ApplyRosterDeath(const StoryEventPacket&, std::string&);
};
ModMain* activeRosterObserver = nullptr;
void ArkRosterComponent::KillCharacter(uint64_t id)
{
    if (GetCharacterStatus(id))
    {
        status.m_bIsAlive = false;
        activeRosterObserver->OnLocalStoryRosterStatusNotified(id, &status);
        status.m_vitalSign = EArkVitalSign::NoLifeSigns;
        activeRosterObserver->OnLocalStoryRosterStatusNotified(id, &status);
    }
}
""" + dead_state + roster_notice + r"""
bool ModMain::ApplyRosterDeath(const StoryEventPacket& packet, std::string& detail)
{
    std::string reason;
    auto* component = ArkPlayer::GetInstancePtr()->m_playerComponent.m_pRosterComponent.get();
""" + application + r"""
    return false;
}
""" + access + send + broadcast + receive + r"""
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

void ModMain::RelayCrossAreaStory(const CoopProtocol::ReliableEnvelopePacket& packet, const RemotePeerSession& sender)
{
    const auto* sourcePeer = &sender;
    const auto fromAddress = sender.address;
    const auto fromPort = sender.port;
    const uint64_t targetAccountToken = 0;
    const bool areaScoped = false;
    const bool remoteEnemyAuthorityCandidate = false;
""" + relay + r"""
}

void ModMain::FlushCrossAreaStory()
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
        observer.RelayCrossAreaStory(envelope, sender);
        assert(observer.queuedAddresses == std::vector<uint32_t>{12});
        observer.m_arkLevelTransitionLoadActive = true;
        observer.m_saveLoadGuardActive = true;
        observer.m_pendingPostLoadResync = true;
        observer.DispatchStoryEvent(PacketType::StoryEvent, envelope.payload, envelope.payloadSize);
        assert(observer.m_lastStoryEvent == (kind == kStoryEventRosterKilled
            ? "deferred_roster_death_during_area_load" : "deferred_access_grant_during_area_load"));
        observer.FlushCrossAreaStory();
        assert(observer.m_pendingCrossAreaStoryEvents.size() == 1 && observer.nativeApply.size() == 1);
        observer.m_arkLevelTransitionLoadActive = false;
        observer.m_saveLoadGuardActive = false;
        observer.FlushCrossAreaStory();
        assert(observer.m_pendingCrossAreaStoryEvents.size() == 1 && observer.nativeApply.size() == 1);
        observer.m_pendingPostLoadResync = false;
        gameReady = false;
        observer.FlushCrossAreaStory();
        assert(observer.m_pendingCrossAreaStoryEvents.size() == 1 && observer.nativeApply.size() == 1);
        gameReady = true;
        observer.FlushCrossAreaStory();
        assert(observer.m_pendingCrossAreaStoryEvents.empty() && observer.nativeApply.size() == 2);

        ++later.eventId;
        observer.m_saveLoadGuardActive = true;
        observer.HandleStoryEvent(later);
        assert(observer.m_pendingCrossAreaStoryEvents.empty() && observer.nativeApply.size() == 2);
        assert(observer.m_lastStoryEvent == (kind == kStoryEventRosterKilled
            ? "drop_roster_death_during_save_load" : "drop_access_grant_during_save_load"));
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
            kStoryEventUtilityHidden, kStoryEventTaskActivated})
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

    // The authored nodes set vital signs and alive separately. Neither field alone commits a death.
    ModMain rosterObserver;
    activeRosterObserver = &rosterObserver;
    auto& roster = *ArkPlayer::GetInstancePtr()->m_playerComponent.m_pRosterComponent;
    auto& status = roster.status;
    const auto notify = [&] { rosterObserver.OnLocalStoryRosterStatusNotified(status.id, &status); };
    status.m_vitalSign = EArkVitalSign::NoLifeSigns;
    notify();
    assert(rosterObserver.sent.empty());
    status.m_bIsAlive = false;
    notify();
    notify();
    assert(rosterObserver.sent.size() == 1 && rosterObserver.sent.front().eventKind == kStoryEventRosterKilled);

    status = {};
    notify();
    status.m_bIsAlive = false;
    notify();
    assert(rosterObserver.sent.size() == 1);
    rosterObserver.m_saveLoadGuardActive = true;
    status.m_vitalSign = EArkVitalSign::NoLifeSigns;
    notify();
    rosterObserver.m_saveLoadGuardActive = false;
    CArkCharacterStatus unrelatedStatus = status;
    rosterObserver.OnLocalStoryRosterStatusNotified(status.id, &unrelatedStatus);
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

    status = {};
    notify();
    roster.KillCharacter(status.id);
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
    print("Cross-area story: access, native roster deaths, area-load deferral, quicksave and rewind passed")


if __name__ == "__main__":
    main()
