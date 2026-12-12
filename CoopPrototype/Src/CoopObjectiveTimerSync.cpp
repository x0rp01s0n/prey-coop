#include "ModMain.h"
#include "CoopObjectiveTimerPolicy.h"
#include "CoopRuntimeGuards.h"
#include "CoopRuntimeLog.h"
#include "CoopSerialSequence.h"

#include <algorithm>
#include <cmath>
#include <utility>

#include <Prey/Ark/arkobjectiveutils.h>
#include <Prey/GameDll/ark/player/ArkObjectiveComponent.h>
#include <Prey/GameDll/ark/player/ArkPlayer.h>

namespace
{
using CoopProtocol::ObjectiveTimerPacket;
using CoopProtocol::ObjectiveTimerPhase;
using CoopRuntimeGuards::TryGuardedCall;
using CoopRuntimeGuards::TryGuardedVoidCall;
constexpr uint16_t kTimerPacket = static_cast<uint16_t>(CoopProtocol::PacketType::ObjectiveTimer);
constexpr float kTimerSampleInterval = 2.0f;

struct ScopedBoolFlag
{
    bool& target;
    bool previous;
    ScopedBoolFlag(bool& flag, bool value) : target(flag), previous(std::exchange(flag, value)) {}
    ~ScopedBoolFlag() { target = previous; }
    ScopedBoolFlag(const ScopedBoolFlag&) = delete;
    ScopedBoolFlag& operator=(const ScopedBoolFlag&) = delete;
};
}

void ModMain::ResetObjectiveTimers()
{
    m_objectiveTimers.clear();
    m_objectiveTimerGeneration = 0;
    m_objectiveTimerSampleSeconds = 0.0f;
    m_seededNativeObjectiveTimers = false;
    m_replayingObjectiveTimerExpiry = false;
}

void ModMain::SendObjectiveTimer(const ObjectiveTimerPacket& packet, uint32_t address, uint16_t port)
{
    if (address == 0 || port == 0)
    {
        const auto host = m_remotePeers.find(GetSessionHostAccountToken());
        if (m_networkMode != CoopNetworkMode::Client || host == m_remotePeers.end())
            return;
        address = host->second.address;
        port = host->second.port;
    }
    ObjectiveTimerPacket wire = packet;
    wire.reserved = 0;
    QueueReliablePayloadToEndpoint(kTimerPacket, &wire, sizeof(wire), address, port,
        GetLocalAccountToken(), "objective timer send failed");
}

void ModMain::PublishObjectiveTimer(ObjectiveTimerPacket packet)
{
    packet.reserved = 0;
    auto& timer = m_objectiveTimers[packet.taskId];
    if (timer.snapshot.generation != packet.generation)
        CoopRuntimeLog::Write("objective timer owner task=" + std::to_string(packet.taskId) +
            " owner=" + std::to_string(packet.owner) + " generation=" + std::to_string(packet.generation) +
            " remaining=" + std::to_string(packet.remaining));
    timer.snapshot = packet;
    timer.pendingApply = true;
    for (const auto& entry : m_remotePeers)
    {
        const auto& peer = entry.second;
        if (peer.worldEpoch == packet.worldEpoch && peer.address != 0 && peer.port != 0)
            SendObjectiveTimer(packet, peer.address, peer.port);
    }
}

void ModMain::HandleObjectiveTimer(const ObjectiveTimerPacket& packet)
{
    // Keep samples arriving during native travel, but do not republish a
    // live timer while a different save is replacing its timeline.
    if (!m_arkLevelTransitionLoadActive && (m_saveLoadGuardActive || m_pendingPostLoadResync))
        return;
    if (packet.taskId == 0 || packet.owner == 0 || packet.worldEpoch == 0 ||
        packet.worldEpoch != m_localWorldEpoch || !std::isfinite(packet.remaining) || packet.remaining < 0.0f ||
        packet.phase > ObjectiveTimerPhase::Elapsed || (packet.start && packet.remaining <= 0.0f))
        return;

    if (m_networkMode == CoopNetworkMode::Host)
    {
        auto found = m_objectiveTimers.find(packet.taskId);
        const auto* current = (found != m_objectiveTimers.end() && found->second.snapshot.generation != 0)
            ? &found->second.snapshot
            : nullptr;
        if (!CoopObjectiveTimerPolicy::CanAcceptProposal(current, packet, m_activePacketSourceAccountToken))
            return;
        ObjectiveTimerPacket next = packet;
        next.reserved = 0;
        if (packet.start)
        {
            next.start = 0;
            next.generation = CoopSerialSequence::Advance(m_objectiveTimerGeneration);
        }
        PublishObjectiveTimer(next);
    }
    else if (m_networkMode == CoopNetworkMode::Client && packet.generation != 0 && !packet.start &&
        m_activePacketSourceAccountToken != 0 && m_activePacketSourceAccountToken == GetSessionHostAccountToken())
    {
        auto& timer = m_objectiveTimers[packet.taskId];
        if (timer.snapshot.generation != 0 &&
            packet.generation != timer.snapshot.generation &&
            !CoopSerialSequence::IsAfter(packet.generation, timer.snapshot.generation))
            return;
        if (timer.snapshot.generation == packet.generation && timer.snapshot.phase != ObjectiveTimerPhase::Running)
            return;

        if (timer.pendingLocalStart && CoopSerialSequence::IsAfter(packet.generation, timer.pendingStartBaseGeneration))
        {
            const bool pendingStop = timer.pendingLocalStop;
            const bool pendingElapsed = timer.pendingLocalElapsed;
            const bool pendingUpdated = timer.pendingLocalUpdated;
            const float pendingRemaining = timer.pendingLocalRemaining;
            const bool pendingShowOnHud = timer.pendingLocalShowOnHud;
            timer.pendingLocalStart = false;
            timer.pendingLocalStop = false;
            timer.pendingLocalElapsed = false;
            timer.pendingLocalUpdated = false;

            if (packet.owner == GetLocalAccountToken() && packet.phase == ObjectiveTimerPhase::Running)
            {
                if (pendingStop || pendingElapsed)
                {
                    ObjectiveTimerPacket terminal = packet;
                    terminal.remaining = 0.0f;
                    terminal.phase = pendingElapsed ? ObjectiveTimerPhase::Elapsed : ObjectiveTimerPhase::Stopped;
                    terminal.showOnHud = 0;
                    terminal.start = 0;
                    terminal.reserved = 0;
                    timer.snapshot = terminal;
                    timer.appliedGeneration = packet.generation;
                    timer.appliedLevelEpoch = m_localLevelEpoch;
                    timer.pendingApply = false;
                    SendObjectiveTimer(terminal);
                    return;
                }
                if (pendingUpdated)
                {
                    ObjectiveTimerPacket updated = packet;
                    updated.remaining = pendingRemaining;
                    updated.showOnHud = pendingShowOnHud ? 1 : 0;
                    updated.start = 0;
                    updated.reserved = 0;
                    timer.snapshot = updated;
                    timer.appliedGeneration = packet.generation;
                    timer.appliedLevelEpoch = m_localLevelEpoch;
                    timer.pendingApply = false;
                    SendObjectiveTimer(updated);
                    return;
                }
            }
        }
        timer.snapshot = packet;
        timer.snapshot.reserved = 0;
        timer.pendingApply = true;
    }
    else
        return;
    ApplyObjectiveTimer(packet.taskId);
}

void ModMain::OnNativeObjectiveTimerSet(ArkObjectiveComponent* component, uint64_t taskId, float remaining, bool showOnHud)
{
    if (m_networkMode == CoopNetworkMode::Off || m_applyingRemoteStoryEvent || m_applyingObjectiveTimer ||
        m_saveLoadGuardActive || m_pendingPostLoadResync || m_arkLevelTransitionLoadActive ||
        taskId == 0 || !std::isfinite(remaining) || !IsLocalStoryObjectiveComponent(component))
        return;

    const uint64_t account = GetLocalAccountToken();
    auto found = m_objectiveTimers.find(taskId);
    const auto* current = (found != m_objectiveTimers.end() && found->second.snapshot.generation != 0)
        ? &found->second.snapshot
        : nullptr;
    if (current && current->phase == ObjectiveTimerPhase::Running && current->owner != account)
    {
        found->second.pendingApply = true;
        return;
    }
    if (m_networkMode == CoopNetworkMode::Client && found != m_objectiveTimers.end() && found->second.pendingLocalStart)
    {
        auto& timer = found->second;
        if (remaining <= 0.0f)
        {
            timer.pendingLocalStop = true;
            timer.pendingLocalElapsed = false;
            timer.pendingLocalRemaining = 0.0f;
            timer.pendingLocalShowOnHud = false;
            timer.pendingLocalUpdated = true;
        }
        else
        {
            timer.pendingLocalStop = false;
            timer.pendingLocalElapsed = false;
            timer.pendingLocalRemaining = remaining;
            timer.pendingLocalShowOnHud = showOnHud;
            timer.pendingLocalUpdated = true;
        }
        return;
    }
    if (remaining <= 0.0f && (!current || current->phase != ObjectiveTimerPhase::Running))
        return;

    ObjectiveTimerPacket packet{};
    packet.taskId = taskId;
    packet.owner = account;
    packet.originLevel = current && current->phase == ObjectiveTimerPhase::Running ? current->originLevel : m_localLevelId;
    packet.worldEpoch = m_localWorldEpoch;
    packet.generation = current ? current->generation : 0;
    packet.remaining = std::max(remaining, 0.0f);
    packet.phase = remaining > 0.0f ? ObjectiveTimerPhase::Running : ObjectiveTimerPhase::Stopped;
    packet.showOnHud = showOnHud ? 1 : 0;
    packet.start = (remaining > 0.0f && (!current || current->phase != ObjectiveTimerPhase::Running)) ? 1 : 0;
    packet.reserved = 0;
    if (m_networkMode == CoopNetworkMode::Host)
    {
        if (packet.start)
        {
            packet.start = 0;
            packet.generation = CoopSerialSequence::Advance(m_objectiveTimerGeneration);
        }
        PublishObjectiveTimer(packet);
    }
    else if (m_hasRemoteEndpoint)
    {
        SendObjectiveTimer(packet);
        if (packet.start)
        {
            auto& timer = m_objectiveTimers[taskId];
            timer.pendingLocalStart = true;
            timer.pendingLocalStop = false;
            timer.pendingLocalElapsed = false;
            timer.pendingLocalUpdated = false;
            timer.pendingStartBaseGeneration = packet.generation;
            timer.pendingLocalRemaining = packet.remaining;
            timer.pendingLocalShowOnHud = packet.showOnHud != 0;
        }
        else if (packet.phase == ObjectiveTimerPhase::Stopped)
            found->second.snapshot = packet;
    }
}

bool ModMain::OnNativeObjectiveTimerElapsed(const void* node)
{
    if (m_networkMode == CoopNetworkMode::Off || !node)
        return true;

    auto* component = GetStoryObjectiveComponent();
    if (!component)
        return true;
    // The game also uses this function address for a workstation popup callback.
    uint64_t taskId = 0;
    TryGuardedCall(
        "objective timer elapsed task lookup",
        [component, node]() -> uint64_t
        {
            for (const auto& objective : component->GetObjectives())
            {
                for (const auto& task : objective.m_tasks)
                {
                    if (!task.m_pData)
                        continue;
                    if (std::find(task.m_stateFlowNodes.begin(), task.m_stateFlowNodes.end(), node) !=
                        task.m_stateFlowNodes.end())
                        return static_cast<uint64_t>(task.m_pData->m_id);
                }
            }
            return 0;
        },
        taskId);
    if (!taskId)
        return true;
    if (m_applyingObjectiveTimer && !m_replayingObjectiveTimerExpiry)
        return false;

    const auto found = m_objectiveTimers.find(taskId);
    if (found == m_objectiveTimers.end())
        return m_networkMode == CoopNetworkMode::Host;

    if (m_saveLoadGuardActive || m_pendingPostLoadResync || m_arkLevelTransitionLoadActive)
        return false;

    auto& timer = found->second;
    if (timer.pendingLocalStart)
    {
        if (timer.pendingLocalStop)
            return false;
        timer.pendingLocalElapsed = true;
        CoopRuntimeLog::Write("objective timer pending native elapsed task=" + std::to_string(taskId) +
            " owner=" + std::to_string(GetLocalAccountToken()));
        return true;
    }

    if (timer.snapshot.owner != GetLocalAccountToken() || timer.snapshot.phase == ObjectiveTimerPhase::Stopped)
        return false;

    if (timer.snapshot.phase == ObjectiveTimerPhase::Running)
    {
        ObjectiveTimerPacket packet = timer.snapshot;
        packet.remaining = 0.0f;
        packet.phase = ObjectiveTimerPhase::Elapsed;
        packet.start = 0;
        packet.reserved = 0;
        if (m_networkMode == CoopNetworkMode::Host)
            PublishObjectiveTimer(packet);
        else
        {
            timer.snapshot = packet;
            SendObjectiveTimer(packet);
        }
        CoopRuntimeLog::Write("objective timer native elapsed task=" + std::to_string(packet.taskId) +
            " owner=" + std::to_string(packet.owner));
    }
    // The engine invokes this callback for every registered native listener.
    return true;
}

void ModMain::ApplyObjectiveTimer(uint64_t taskId)
{
    auto found = m_objectiveTimers.find(taskId);
    if (found == m_objectiveTimers.end() || m_saveLoadGuardActive || m_pendingPostLoadResync ||
        m_arkLevelTransitionLoadActive || !ArkPlayer::GetInstancePtr())
        return;

    auto& timer = found->second;
    if (timer.pendingLocalStart || timer.snapshot.generation == 0)
        return;

    const auto packet = timer.snapshot;
    const bool ownsTimer = packet.owner == GetLocalAccountToken();
    const bool reseed = timer.appliedGeneration != packet.generation ||
        (!ownsTimer && timer.appliedLevelEpoch != m_localLevelEpoch);
    if (!timer.pendingApply && !reseed)
    {
        if (ownsTimer)
            timer.appliedLevelEpoch = m_localLevelEpoch;
        return;
    }

    auto* component = GetStoryObjectiveComponent();
    const int64_t id = static_cast<int64_t>(taskId);
    const auto* task = component ? component->FindTask(id) : nullptr;
    if (!task)
        return;

    const auto state = task->GetState();
    {
        ScopedBoolFlag applyingTimer(m_applyingObjectiveTimer, true);
        ScopedBoolFlag applyingStory(m_applyingRemoteStoryEvent, true);
        if (packet.phase == ObjectiveTimerPhase::Running)
        {
            if ((!ownsTimer || reseed) &&
                (state == EArkObjectiveTaskState::ACTIVE || state == EArkObjectiveTaskState::INACTIVE))
                component->SetTaskTimeRemaining(id, packet.remaining, packet.showOnHud != 0);
            if (state == EArkObjectiveTaskState::INACTIVE)
                component->ActivateTask(id);
        }
        else if (!ownsTimer)
            // Only the owner runs the authored elapsed graph. Observers present its
            // countdown and receive the normal story commits from that graph.
            component->SetTaskTimeRemaining(id, 0.0f, false);
    }

    timer.appliedGeneration = packet.generation;
    timer.appliedLevelEpoch = m_localLevelEpoch;
    timer.pendingApply = false;
}

void ModMain::TickObjectiveTimers(float frameTime)
{
    const bool seed = m_networkMode == CoopNetworkMode::Host && !m_seededNativeObjectiveTimers;
    if (m_networkMode == CoopNetworkMode::Off || m_saveLoadGuardActive || m_pendingPostLoadResync ||
        m_arkLevelTransitionLoadActive || (!seed && m_objectiveTimers.empty()) || !ArkPlayer::GetInstancePtr())
        return;
    auto* component = GetStoryObjectiveComponent();
    if (!component)
        return;

    if (seed)
    {
        m_seededNativeObjectiveTimers = true;
        for (const auto& objective : component->GetObjectives())
            for (const auto& task : objective.m_tasks)
            {
                if (!task.m_pData)
                    continue;
                const auto id = static_cast<uint64_t>(task.m_pData->m_id);
                if (task.GetState() == EArkObjectiveTaskState::ACTIVE && task.GetTimeRemaining() > 0.0f &&
                    m_objectiveTimers.find(id) == m_objectiveTimers.end())
                    OnNativeObjectiveTimerSet(component, id, task.GetTimeRemaining(), task.m_bShowTimerOnHud);
            }
    }
    if (m_objectiveTimers.empty())
        return;

    m_objectiveTimerSampleSeconds -= frameTime;
    const bool sample = m_objectiveTimerSampleSeconds <= 0.0f;
    if (sample)
        m_objectiveTimerSampleSeconds = kTimerSampleInterval;

    const auto findReadyOriginPeer = [&](uint64_t originLevel) -> uint64_t
    {
        if (originLevel == 0)
            return 0;
        for (const auto& remote : m_remotePeers)
        {
            const auto& peer = remote.second;
            if (peer.worldEpoch == m_localWorldEpoch && peer.levelId == originLevel &&
                peer.areaLeaseActive && peer.areaLeasePeerReady)
                return peer.accountToken;
        }
        return 0;
    };

    const uint64_t localAccount = GetLocalAccountToken();
    for (auto& entry : m_objectiveTimers)
    {
        if (entry.second.pendingLocalStart || entry.second.snapshot.generation == 0)
            continue;

        auto packet = entry.second.snapshot;
        if (m_networkMode == CoopNetworkMode::Host && packet.phase == ObjectiveTimerPhase::Running &&
            packet.owner != localAccount && m_remotePeers.find(packet.owner) == m_remotePeers.end())
        {
            // Keep the live starter across ordinary travel. On departure prefer
            // the ready lease holder of that timer's original area.
            packet.owner = localAccount;
            if (m_localLevelId != packet.originLevel)
            {
                if (const uint64_t readyPeer = findReadyOriginPeer(packet.originLevel))
                    packet.owner = readyPeer;
            }
            packet.reserved = 0;
            packet.generation = CoopSerialSequence::Advance(m_objectiveTimerGeneration);
            PublishObjectiveTimer(packet);
        }
        else if (m_networkMode == CoopNetworkMode::Host && packet.phase == ObjectiveTimerPhase::Running &&
            packet.owner == localAccount && packet.originLevel != 0 && m_localLevelId != packet.originLevel)
        {
            const auto* task = component->FindTask(static_cast<int64_t>(entry.first));
            if (task && task->GetState() == EArkObjectiveTaskState::ACTIVE &&
                task->GetTimeRemaining() <= 0.0f && task->m_stateFlowNodes.empty())
            {
                if (const uint64_t readyPeer = findReadyOriginPeer(packet.originLevel))
                {
                    packet.owner = readyPeer;
                    packet.remaining = 0.0f;
                    packet.reserved = 0;
                    packet.generation = CoopSerialSequence::Advance(m_objectiveTimerGeneration);
                    PublishObjectiveTimer(packet);
                }
            }
        }
        ApplyObjectiveTimer(entry.first);
        if (!sample || packet.owner != localAccount || packet.phase != ObjectiveTimerPhase::Running)
            continue;

        const auto* task = component->FindTask(static_cast<int64_t>(entry.first));
        if (!task)
            continue;
        const auto state = task->GetState();
        packet.remaining = state == EArkObjectiveTaskState::ACTIVE ? task->GetTimeRemaining() : 0.0f;
        packet.reserved = 0;
        if (state != EArkObjectiveTaskState::ACTIVE)
        {
            packet.remaining = 0.0f;
            packet.phase = ObjectiveTimerPhase::Stopped;
        }
        else if (packet.remaining <= 0.0f && !task->m_stateFlowNodes.empty())
        {
            // A timer can reach zero while its graph isn't loaded. Let the
            // now-present native callback fire instead of inventing an outcome.
            ScopedBoolFlag applyingTimer(m_applyingObjectiveTimer, true);
            ScopedBoolFlag replayingExpiry(m_replayingObjectiveTimerExpiry, true);
            const int64_t id = static_cast<int64_t>(entry.first);
            const bool showOnHud = packet.showOnHud != 0;
            TryGuardedVoidCall(
                "objective timer deferred expiry nudge",
                [component, id, showOnHud]()
                {
                    component->SetTaskTimeRemaining(id, 0.001f, showOnHud);
                });
            continue;
        }
        else if (packet.remaining <= 0.0f && entry.second.snapshot.remaining <= 0.0f)
            continue;
        if (m_networkMode == CoopNetworkMode::Host)
            PublishObjectiveTimer(packet);
        else if (m_hasRemoteEndpoint)
            SendObjectiveTimer(packet);
    }
}
