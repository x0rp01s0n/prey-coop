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

struct TimerTask
{
    struct Data { int64_t m_id = kRescue; } data;
    EArkObjectiveTaskState state = EArkObjectiveTaskState::INACTIVE;
    float remaining = 0;
    bool m_bShowTimerOnHud = false;
    std::vector<ArkFlowNodeTaskState*> m_stateFlowNodes;

    const Data& GetData() const { return data; }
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
    TimerTask& Rescue() { return objectives.front().m_tasks.front(); }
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
        sent.push_back(*static_cast<const ObjectiveTimerPacket*>(input));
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

int main()
{
    TestSplitNativeStartAndObserver();
    TestStopAndRearmBeforeRoundTrip();
    TestHandoffAndTimeline();
    TestAreaLeaseAndLoadBoundary();
    TestZeroWaitsForNativeListener();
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
