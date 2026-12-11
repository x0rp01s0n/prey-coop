#!/usr/bin/env python3
"""Run the shipped timer state machine against two fake native objective components."""

import os
from pathlib import Path
import shlex
import subprocess
import tempfile


def main():
    src = Path(__file__).resolve().parents[1] / "Src"
    implementation = (src / "CoopObjectiveTimerSync.cpp").read_text()
    implementation = implementation[implementation.index("namespace\n{"):]
    header = (src / "ModMain.h").read_text()
    state = header[header.index("    struct ObjectiveTimerState"):
                   header.index("    bool m_applyingObjectiveTimer = false;")]
    fixture = r"""
#include "CoopObjectiveTimerPolicy.h"
#include "CoopSerialSequence.h"
#include <algorithm>
#include <cassert>
#include <cmath>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

using CoopProtocol::ObjectiveTimerPacket;
using CoopProtocol::ObjectiveTimerPhase;
enum class EArkObjectiveTaskState { ACTIVE, INACTIVE, COMPLETED, FAILED };
enum class CoopNetworkMode { Off, Host, Client };

constexpr uint64_t kHost = 101;
constexpr uint64_t kClient = 202;
constexpr uint64_t kExterior = 301;
constexpr uint64_t kLobby = 302;
constexpr uint64_t kRescue = 4349723564883707540ULL;

struct ArkPlayer { static bool GetInstancePtr() { return true; } };
struct ArkFlowNodeTaskState {};
namespace CoopRuntimeLog { void Write(const std::string&) {} }
namespace CoopRuntimeGuards
{
template <typename T, typename Func>
bool TryGuardedCall(const char*, Func&& func, T& outValue, std::string* = nullptr)
{
    outValue = func();
    return true;
}
template <typename Func>
bool TryGuardedVoidCall(const char*, Func&& func, std::string* = nullptr)
{
    func();
    return true;
}
}

struct TimerTask
{
    struct Data { int64_t m_id = kRescue; } data;
    const Data* m_pData = &data;
    EArkObjectiveTaskState state = EArkObjectiveTaskState::INACTIVE;
    float remaining = 0;
    bool m_bShowTimerOnHud = false;
    std::vector<ArkFlowNodeTaskState*> m_stateFlowNodes;

    TimerTask() = default;
    TimerTask(const TimerTask& other)
        : data(other.data),
          m_pData(other.m_pData ? &data : nullptr),
          state(other.state),
          remaining(other.remaining),
          m_bShowTimerOnHud(other.m_bShowTimerOnHud),
          m_stateFlowNodes(other.m_stateFlowNodes)
    {}
    TimerTask& operator=(const TimerTask& other)
    {
        if (this != &other)
        {
            data = other.data;
            m_pData = other.m_pData ? &data : nullptr;
            state = other.state;
            remaining = other.remaining;
            m_bShowTimerOnHud = other.m_bShowTimerOnHud;
            m_stateFlowNodes = other.m_stateFlowNodes;
        }
        return *this;
    }

    const Data& GetData() const { return *m_pData; }
    float GetTimeRemaining() const { return remaining; }
    EArkObjectiveTaskState GetState() const { return state; }
};

struct ModMain;
struct ArkObjectiveComponent
{
    struct Objective { std::vector<TimerTask> m_tasks = {TimerTask{}}; };
    ModMain* mod;
    std::vector<Objective> objectives = {Objective{}};
    int activations = 0;
    bool syncElapsedOnZero = false;
    bool syncElapsedOnNudge = false;
    int syncElapsedAllowed = 0;
    int syncElapsedBlocked = 0;
    TimerTask& Rescue() { return objectives.front().m_tasks.back(); }
    const auto& GetObjectives() const { return objectives; }
    const TimerTask* FindTask(int64_t id) { return id == Rescue().data.m_id ? &Rescue() : nullptr; }
    void SetTaskTimeRemaining(int64_t id, float remaining, bool showOnHud);
    void ActivateTask(int64_t id)
    {
        assert(id == Rescue().data.m_id);
        Rescue().state = EArkObjectiveTaskState::ACTIVE;
        ++activations;
    }
};

struct ModMain
{
    struct Peer
    {
        uint64_t accountToken;
        uint64_t levelId;
        uint32_t worldEpoch = 4;
        uint32_t address = 1;
        uint16_t port = 27016;
        bool areaLeaseActive = true;
        bool areaLeasePeerReady = true;
    };
    CoopNetworkMode m_networkMode;
    uint64_t account;
    ArkObjectiveComponent native{this};
    ArkFlowNodeTaskState listener;
    bool m_applyingRemoteStoryEvent = false;
    bool m_applyingObjectiveTimer = false;
    bool m_replayingObjectiveTimerExpiry = false;
    bool m_saveLoadGuardActive = false;
    bool m_pendingPostLoadResync = false;
    bool m_arkLevelTransitionLoadActive = false;
    bool m_hasRemoteEndpoint = true;
    uint32_t m_localWorldEpoch = 4;
    uint32_t m_localLevelEpoch = 1;
    uint64_t m_localLevelId;
    uint64_t m_activePacketSourceAccountToken = 0;
    std::unordered_map<uint64_t, Peer> m_remotePeers;
    std::vector<ObjectiveTimerPacket> sent;
""" + state + r"""
    ModMain(CoopNetworkMode mode, uint64_t token, uint64_t level)
        : m_networkMode(mode), account(token), m_localLevelId(level)
    {
        native.Rescue().m_stateFlowNodes.push_back(&listener);
    }

    uint64_t GetLocalAccountToken() const { return account; }
    uint64_t GetSessionHostAccountToken() const { return kHost; }
    auto* GetStoryObjectiveComponent() { return &native; }
    bool IsLocalStoryObjectiveComponent(const ArkObjectiveComponent* obj) const { return obj == &native; }
    bool QueueReliablePayloadToEndpoint(uint16_t kind, const void* input, uint16_t size, uint32_t,
        uint16_t, uint64_t source, const char*)
    {
        assert(kind == static_cast<uint16_t>(CoopProtocol::PacketType::ObjectiveTimer));
        assert(size == sizeof(ObjectiveTimerPacket) && source == account);
        const auto& wire = *static_cast<const ObjectiveTimerPacket*>(input);
        assert(wire.reserved == 0);
        sent.push_back(wire);
        return true;
    }
    void Receive(const ObjectiveTimerPacket& packet, uint64_t source)
    {
        m_activePacketSourceAccountToken = source;
        HandleObjectiveTimer(packet);
    }

    void ResetObjectiveTimers();
    void SendObjectiveTimer(const ObjectiveTimerPacket&, uint32_t = 0, uint16_t = 0);
    void PublishObjectiveTimer(ObjectiveTimerPacket);
    void HandleObjectiveTimer(const ObjectiveTimerPacket&);
    void OnNativeObjectiveTimerSet(ArkObjectiveComponent*, uint64_t, float, bool);
    bool OnNativeObjectiveTimerElapsed(const void*);
    void ApplyObjectiveTimer(uint64_t);
    void TickObjectiveTimers(float);
};

void ArkObjectiveComponent::SetTaskTimeRemaining(int64_t id, float remaining, bool showOnHud)
{
    assert(id == Rescue().data.m_id);
    Rescue().remaining = remaining;
    Rescue().m_bShowTimerOnHud = showOnHud;
    if ((syncElapsedOnZero && remaining <= 0.0f) || (syncElapsedOnNudge && remaining > 0.0f && remaining <= 0.002f))
    {
        if (mod->OnNativeObjectiveTimerElapsed(&mod->listener))
            ++syncElapsedAllowed;
        else
            ++syncElapsedBlocked;
    }
    mod->OnNativeObjectiveTimerSet(this, static_cast<uint64_t>(id), remaining, showOnHud);
}
""" + implementation + r"""

struct SplitPair
{
    ModMain host{CoopNetworkMode::Host, kHost, kLobby};
    ModMain client{CoopNetworkMode::Client, kClient, kExterior};

    explicit SplitPair(bool slowHost = false)
    {
        host.m_remotePeers.emplace(kClient, ModMain::Peer{kClient, kExterior});
        client.m_remotePeers.emplace(kHost, ModMain::Peer{kHost, kLobby});
        host.m_arkLevelTransitionLoadActive = slowHost;
        client.native.SetTaskTimeRemaining(kRescue, 420, true);
        client.native.ActivateTask(kRescue);
        assert(client.sent.size() == 1 && client.sent.back().start);
        host.Receive(client.sent.back(), kClient);
        assert(host.sent.size() == 1);
        const auto grant = host.sent.back();
        assert(!grant.start && grant.owner == kClient && grant.generation != 0 && grant.originLevel == kExterior);
        assert(grant.remaining == 420 && grant.showOnHud);
        client.Receive(grant, kHost);
        assert(client.sent.size() == 1);
    }
};

void TestSplitNativeStartAndObserver()
{
    SplitPair pair(true);
    auto& host = pair.host;
    auto& client = pair.client;
    assert(host.native.activations == 0 && host.native.Rescue().remaining == 0);
    host.m_arkLevelTransitionLoadActive = false;
    ++host.m_localLevelEpoch;
    host.TickObjectiveTimers(0);
    assert(host.native.activations == 1 && host.native.Rescue().remaining == 420);
    assert(host.native.Rescue().m_bShowTimerOnHud);

    host.native.SetTaskTimeRemaining(kRescue, 900, true); // Another local entry tries to restart it.
    host.TickObjectiveTimers(0);
    assert(host.native.Rescue().remaining == 420);
    assert(!host.OnNativeObjectiveTimerElapsed(&host.listener));
    assert(host.sent.size() == 1);
    assert(client.OnNativeObjectiveTimerElapsed(&client.listener));
    assert(client.sent.size() == 2 && client.sent.back().phase == ObjectiveTimerPhase::Elapsed);
    host.Receive(client.sent.back(), kClient);
    assert(host.native.Rescue().remaining == 0 && !host.native.Rescue().m_bShowTimerOnHud);
    assert(!host.OnNativeObjectiveTimerElapsed(&host.listener));
    int workstationPopup = 0;
    assert(client.OnNativeObjectiveTimerElapsed(&workstationPopup));
    ModMain observerWithoutSnapshot{CoopNetworkMode::Client, kClient, kExterior};
    assert(!observerWithoutSnapshot.OnNativeObjectiveTimerElapsed(&observerWithoutSnapshot.listener));
    assert(observerWithoutSnapshot.OnNativeObjectiveTimerElapsed(&workstationPopup));
}

void TestStopAndRearmBeforeRoundTrip()
{
    SplitPair pair;
    auto& host = pair.host;
    auto& client = pair.client;
    const uint32_t generation = host.sent.back().generation;
    client.native.SetTaskTimeRemaining(kRescue, 0, false);
    client.native.SetTaskTimeRemaining(kRescue, 120, true);
    assert(client.sent.size() == 3);
    assert(client.sent[1].phase == ObjectiveTimerPhase::Stopped && !client.sent[1].start);
    assert(client.sent[2].phase == ObjectiveTimerPhase::Running && client.sent[2].start);
    host.Receive(client.sent[1], kClient);
    host.Receive(client.sent[2], kClient);
    assert(host.sent.size() == 3);
    assert(host.sent.back().owner == kClient && host.sent.back().generation != generation);
    assert(host.native.Rescue().remaining == 120 && host.native.activations == 1);
    client.Receive(host.sent[1], kHost);
    client.Receive(host.sent[2], kHost);
    assert(client.native.Rescue().remaining == 120 && client.sent.size() == 3);
}

void TestHandoffAndTimeline()
{
    SplitPair pair;
    auto& host = pair.host;
    auto sample = host.sent.back();
    sample.remaining = 77.5f;
    host.Receive(sample, kClient);
    assert(host.native.Rescue().remaining == 77.5f);
    // The local observer countdown drifted while the starter disappeared.
    host.native.Rescue().remaining = 76.0f;
    host.m_remotePeers.erase(kClient);
    host.TickObjectiveTimers(0);
    const auto handoff = host.m_objectiveTimers.at(kRescue).snapshot;
    assert(handoff.owner == kHost && handoff.generation != sample.generation);
    assert(handoff.originLevel == kExterior && handoff.remaining == 77.5f);
    assert(host.native.Rescue().remaining == 77.5f);

    host.Receive(sample, kClient);
    assert(host.m_objectiveTimers.at(kRescue).snapshot.owner == kHost);

    host.ResetObjectiveTimers();
    ++host.m_localWorldEpoch;
    host.native.Rescue().state = EArkObjectiveTaskState::ACTIVE;
    host.native.Rescue().remaining = 105;
    host.TickObjectiveTimers(0);
    const auto loaded = host.m_objectiveTimers.at(kRescue).snapshot;
    assert(loaded.owner == kHost && loaded.remaining == 105 && loaded.worldEpoch == host.m_localWorldEpoch);

    auto staleStart = sample;
    staleStart.start = 1;
    staleStart.taskId = kRescue + 1;
    staleStart.generation = 0;
    host.Receive(staleStart, kClient);
    assert(host.m_objectiveTimers.size() == 1 && host.native.Rescue().remaining == 105);
}

void TestAreaLeaseAndLoadBoundary()
{
    SplitPair pair;
    auto& host = pair.host;
    auto& client = pair.client;
    auto sample = host.sent.back();
    sample.remaining = 72.0f;
    host.m_saveLoadGuardActive = true;
    host.Receive(sample, kClient);
    assert(host.sent.size() == 1 && host.m_objectiveTimers.at(kRescue).snapshot.remaining == 420);

    host.m_arkLevelTransitionLoadActive = true;
    host.Receive(sample, kClient);
    assert(host.sent.size() == 2 && host.m_objectiveTimers.at(kRescue).snapshot.remaining == 72);
    assert(host.native.Rescue().remaining == 420);
    host.m_saveLoadGuardActive = false;
    host.m_arkLevelTransitionLoadActive = false;

    constexpr uint64_t areaPeer = 44;
    host.m_remotePeers.emplace(areaPeer, ModMain::Peer{areaPeer, kExterior});
    host.m_remotePeers.erase(kClient);
    host.TickObjectiveTimers(0);
    const auto handoff = host.m_objectiveTimers.at(kRescue).snapshot;
    assert(handoff.owner == areaPeer && handoff.generation != sample.generation && handoff.remaining == 72);
    client.Receive(handoff, kHost);
    assert(!client.OnNativeObjectiveTimerElapsed(&client.listener));
}

void TestZeroWaitsForNativeListener()
{
    SplitPair pair;
    auto& host = pair.host;
    auto& client = pair.client;
    client.native.Rescue().m_stateFlowNodes.clear();
    client.native.Rescue().remaining = 0;
    client.TickObjectiveTimers(0);
    const auto pending = client.sent.back();
    assert(client.sent.size() == 2 && pending.remaining == 0 && pending.phase == ObjectiveTimerPhase::Running);
    host.Receive(pending, kClient);
    client.Receive(host.sent.back(), kHost);
    client.TickObjectiveTimers(2);
    assert(client.sent.size() == 2 && client.native.Rescue().remaining == 0);

    client.native.Rescue().m_stateFlowNodes.push_back(&client.listener);
    client.TickObjectiveTimers(2);
    assert(client.sent.size() == 2 && client.native.Rescue().remaining > 0);
    client.native.Rescue().remaining = 0;
    assert(client.OnNativeObjectiveTimerElapsed(&client.listener));
    assert(client.sent.size() == 3 && client.sent.back().phase == ObjectiveTimerPhase::Elapsed);
}

void TestSaveLoadGuardDoesNotBurnSeedFlag()
{
    ModMain host{CoopNetworkMode::Host, kHost, kLobby};
    host.m_remotePeers.emplace(kClient, ModMain::Peer{kClient, kExterior});
    host.native.Rescue().state = EArkObjectiveTaskState::ACTIVE;
    host.native.Rescue().remaining = 180.0f;
    host.native.Rescue().m_bShowTimerOnHud = true;
    host.m_saveLoadGuardActive = true;
    host.TickObjectiveTimers(0);
    assert(!host.m_seededNativeObjectiveTimers);
    assert(host.m_objectiveTimers.empty());
    assert(host.sent.empty());

    host.m_saveLoadGuardActive = false;
    host.TickObjectiveTimers(0);
    assert(host.m_seededNativeObjectiveTimers);
    assert(host.m_objectiveTimers.size() == 1);
    assert(host.m_objectiveTimers.at(kRescue).snapshot.remaining == 180.0f);
    assert(!host.sent.empty() && host.sent.back().remaining == 180.0f);
}

void TestClientPendingStart1RttWindow()
{
    // Case A: stop during 1-RTT before Host grant arrives must not resurrect.
    {
        ModMain host{CoopNetworkMode::Host, kHost, kLobby};
        ModMain client{CoopNetworkMode::Client, kClient, kExterior};
        host.m_remotePeers.emplace(kClient, ModMain::Peer{kClient, kExterior});
        client.m_remotePeers.emplace(kHost, ModMain::Peer{kHost, kLobby});

        client.native.SetTaskTimeRemaining(kRescue, 420.0f, true);
        client.native.ActivateTask(kRescue);
        assert(client.m_objectiveTimers.find(kRescue) != client.m_objectiveTimers.end());
        assert(client.m_objectiveTimers.at(kRescue).pendingLocalStart);
        assert(client.sent.size() == 1 && client.sent.back().start == 1);

        client.native.SetTaskTimeRemaining(kRescue, 0.0f, false);
        assert(client.native.Rescue().remaining == 0.0f);
        assert(client.m_objectiveTimers.at(kRescue).pendingLocalStop);
        assert(!client.OnNativeObjectiveTimerElapsed(&client.listener));

        host.Receive(client.sent[0], kClient);
        assert(host.sent.size() == 1);
        const auto grant = host.sent.back();
        assert(grant.phase == ObjectiveTimerPhase::Running && grant.remaining == 420.0f);

        client.Receive(grant, kHost);
        assert(client.native.Rescue().remaining == 0.0f);
        assert(!client.m_objectiveTimers.at(kRescue).pendingLocalStart);
        assert(client.sent.size() == 2);
        assert(client.sent.back().phase == ObjectiveTimerPhase::Stopped);
        assert(client.sent.back().generation == grant.generation);

        host.Receive(client.sent.back(), kClient);
        assert(host.m_objectiveTimers.at(kRescue).snapshot.phase == ObjectiveTimerPhase::Stopped);
        assert(host.native.Rescue().remaining == 0.0f);
    }

    // Case B: expiry during 1-RTT before Host grant arrives must fire locally and notify Host on grant.
    {
        ModMain host{CoopNetworkMode::Host, kHost, kLobby};
        ModMain client{CoopNetworkMode::Client, kClient, kExterior};
        host.m_remotePeers.emplace(kClient, ModMain::Peer{kClient, kExterior});
        client.m_remotePeers.emplace(kHost, ModMain::Peer{kHost, kLobby});

        client.native.SetTaskTimeRemaining(kRescue, 0.25f, true);
        client.native.ActivateTask(kRescue);
        assert(client.m_objectiveTimers.at(kRescue).pendingLocalStart);

        client.native.Rescue().remaining = 0.0f;
        assert(client.OnNativeObjectiveTimerElapsed(&client.listener));
        assert(client.m_objectiveTimers.at(kRescue).pendingLocalElapsed);

        host.Receive(client.sent[0], kClient);
        const auto grant = host.sent.back();
        client.Receive(grant, kHost);
        assert(client.native.Rescue().remaining == 0.0f);
        assert(client.sent.size() == 2);
        assert(client.sent.back().phase == ObjectiveTimerPhase::Elapsed);
        assert(client.sent.back().generation == grant.generation);

        host.Receive(client.sent.back(), kClient);
        assert(host.m_objectiveTimers.at(kRescue).snapshot.phase == ObjectiveTimerPhase::Elapsed);
        assert(host.native.Rescue().remaining == 0.0f);
    }

    // Case C: start -> stop -> rearm all within 1-RTT updates remaining cleanly on grant.
    {
        ModMain host{CoopNetworkMode::Host, kHost, kLobby};
        ModMain client{CoopNetworkMode::Client, kClient, kExterior};
        host.m_remotePeers.emplace(kClient, ModMain::Peer{kClient, kExterior});
        client.m_remotePeers.emplace(kHost, ModMain::Peer{kHost, kLobby});

        client.native.SetTaskTimeRemaining(kRescue, 420.0f, true);
        client.native.ActivateTask(kRescue);
        client.native.SetTaskTimeRemaining(kRescue, 0.0f, false);
        client.native.SetTaskTimeRemaining(kRescue, 120.0f, true);
        assert(client.sent.size() == 1);

        host.Receive(client.sent[0], kClient);
        const auto grant = host.sent.back();
        client.Receive(grant, kHost);
        assert(client.native.Rescue().remaining == 120.0f);
        assert(client.sent.size() == 2);
        assert(client.sent.back().phase == ObjectiveTimerPhase::Running);
        assert(client.sent.back().remaining == 120.0f);
        assert(client.sent.back().generation == grant.generation);

        host.Receive(client.sent.back(), kClient);
        assert(host.native.Rescue().remaining == 120.0f);
    }
}

void TestOwnerLevelTransitionDoesNotRollback()
{
    SplitPair pair;
    auto& host = pair.host;
    auto& client = pair.client;

    // Owner counts down locally before the next sample and transitions levels.
    client.native.Rescue().remaining = 398.5f;
    ++client.m_localLevelEpoch;
    client.TickObjectiveTimers(0.5f);
    assert(client.native.Rescue().remaining == 398.5f);
    assert(client.m_objectiveTimers.at(kRescue).appliedLevelEpoch == client.m_localLevelEpoch);

    // An echo from Host during/after level transition still must not roll owner backwards.
    client.Receive(host.sent.back(), kHost);
    assert(client.native.Rescue().remaining == 398.5f);

    // Observers transitioning levels MUST still be reseeded from the snapshot.
    host.native.Rescue().remaining = 0.0f;
    ++host.m_localLevelEpoch;
    host.TickObjectiveTimers(0);
    assert(host.native.Rescue().remaining == 420.0f);
}

void TestObserverSyncZeroBlocksSynchronousElapsed()
{
    SplitPair pair;
    auto& host = pair.host;
    auto& client = pair.client;

    host.native.syncElapsedOnZero = true;
    assert(client.OnNativeObjectiveTimerElapsed(&client.listener));
    host.Receive(client.sent.back(), kClient);
    assert(host.native.Rescue().remaining == 0.0f);
    assert(host.native.syncElapsedBlocked == 1 && host.native.syncElapsedAllowed == 0);
    assert(!host.m_applyingObjectiveTimer && !host.m_replayingObjectiveTimerExpiry);

    // Owner deferred expiry nudge sets m_replayingObjectiveTimerExpiry and allows synchronous elapsed.
    SplitPair nudgePair;
    auto& owner = nudgePair.client;
    owner.native.Rescue().remaining = 0.0f;
    owner.native.syncElapsedOnNudge = true;
    owner.TickObjectiveTimers(0);
    assert(owner.native.syncElapsedAllowed == 1 && owner.native.syncElapsedBlocked == 0);
    assert(!owner.m_applyingObjectiveTimer && !owner.m_replayingObjectiveTimerExpiry);
    assert(owner.sent.back().phase == ObjectiveTimerPhase::Elapsed);
}

void TestCrossAreaZeroHandoffWhenPeerEntersOrigin()
{
    SplitPair pair;
    auto& host = pair.host;
    host.native.Rescue().m_stateFlowNodes.clear();

    // Starter disconnects while Host is in Lobby (no one in Exterior).
    host.m_remotePeers.erase(kClient);
    host.TickObjectiveTimers(0);
    const auto hostOwned = host.m_objectiveTimers.at(kRescue).snapshot;
    assert(hostOwned.owner == kHost && hostOwned.originLevel == kExterior);

    // Timer hits 0:00 on Host while Host remains in Lobby with no listeners.
    host.native.Rescue().remaining = 0.0f;
    host.TickObjectiveTimers(2.0f);
    assert(host.m_objectiveTimers.at(kRescue).snapshot.owner == kHost);
    assert(host.m_objectiveTimers.at(kRescue).snapshot.remaining == 0.0f);
    assert(host.m_objectiveTimers.at(kRescue).snapshot.phase == ObjectiveTimerPhase::Running);

    // Ready Client B arrives in Exterior while Host stays in Lobby -> Host hands off!
    constexpr uint64_t kClientB = 303;
    ModMain clientB{CoopNetworkMode::Client, kClientB, kExterior};
    clientB.m_remotePeers.emplace(kHost, ModMain::Peer{kHost, kLobby});
    host.m_remotePeers.emplace(kClientB, ModMain::Peer{kClientB, kExterior});
    host.TickObjectiveTimers(0.1f);

    const auto handoff = host.m_objectiveTimers.at(kRescue).snapshot;
    assert(handoff.owner == kClientB && handoff.generation != hostOwned.generation);
    assert(handoff.remaining == 0.0f && handoff.phase == ObjectiveTimerPhase::Running);

    clientB.Receive(handoff, kHost);
    clientB.TickObjectiveTimers(0);
    assert(clientB.native.Rescue().remaining > 0.0f);
    clientB.native.Rescue().remaining = 0.0f;
    assert(clientB.OnNativeObjectiveTimerElapsed(&clientB.listener));
    assert(clientB.sent.back().phase == ObjectiveTimerPhase::Elapsed);
}

void TestMonotonicGenerationAndNullTaskDataGuard()
{
    SplitPair pair;
    auto& host = pair.host;
    auto& client = pair.client;
    const auto oldGenPacket = host.sent.back();
    assert(oldGenPacket.generation == 1);

    auto newerGenPacket = oldGenPacket;
    newerGenPacket.generation = 2;
    newerGenPacket.owner = kHost;
    newerGenPacket.remaining = 150.0f;
    client.Receive(newerGenPacket, kHost);
    assert(client.m_objectiveTimers.at(kRescue).snapshot.generation == 2);
    assert(client.native.Rescue().remaining == 150.0f);

    // Stale older generation packet from Host must be rejected.
    client.Receive(oldGenPacket, kHost);
    assert(client.m_objectiveTimers.at(kRescue).snapshot.generation == 2);
    assert(client.m_objectiveTimers.at(kRescue).snapshot.owner == kHost);
    assert(client.native.Rescue().remaining == 150.0f);

    // Null task.m_pData must never crash OnNativeObjectiveTimerElapsed (COMDAT hook safety).
    TimerTask nullDataTask;
    nullDataTask.m_pData = nullptr;
    nullDataTask.m_stateFlowNodes.push_back(&client.listener);
    client.native.objectives.front().m_tasks.insert(
        client.native.objectives.front().m_tasks.begin(), nullDataTask);
    int workstationPopup = 0;
    assert(client.OnNativeObjectiveTimerElapsed(&workstationPopup));
    assert(!client.OnNativeObjectiveTimerElapsed(&client.listener));
}

int main()
{
    TestSplitNativeStartAndObserver();
    TestStopAndRearmBeforeRoundTrip();
    TestHandoffAndTimeline();
    TestAreaLeaseAndLoadBoundary();
    TestZeroWaitsForNativeListener();
    TestSaveLoadGuardDoesNotBurnSeedFlag();
    TestClientPendingStart1RttWindow();
    TestOwnerLevelTransitionDoesNotRollback();
    TestObserverSyncZeroBlocksSynchronousElapsed();
    TestCrossAreaZeroHandoffWhenPeerEntersOrigin();
    TestMonotonicGenerationAndNullTaskDataGuard();
}
"""
    with tempfile.TemporaryDirectory(prefix="prey-objective-timer-") as directory:
        test = Path(directory) / "CoopObjectiveTimerSyncTests.cpp"
        test.write_text(fixture)
        binary = test.with_suffix("")
        subprocess.run([
            *shlex.split(os.environ.get("CXX", "c++")), "-std=c++17", "-Wall", "-Wextra", "-Werror", "-pedantic",
            "-I", str(src), str(test), "-o", str(binary),
        ], check=True)
        subprocess.run([str(binary)], check=True)
    print("Objective timers: split start, native expiry, stop/rearm, owner handoff and rewind passed")


if __name__ == "__main__":
    main()
