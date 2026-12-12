#!/usr/bin/env python3
"""Check that a repeated native Cargo Bay arrival cannot roll back the journal."""

import os
from pathlib import Path
import shlex
import subprocess
import tempfile


source_dir = Path(__file__).resolve().parents[1] / "Src"
source = (source_dir / "ModMain.cpp").read_text()


def section(start, end):
    first = source.index(start)
    return source[first:source.index(end, first)]


local_task = section("static void ArkObjectiveComponent_ActivateTask_Hook(",
                     "static void ArkObjectiveComponent_DeactivateTask_Hook(")
local_description = section("static void ArkObjectiveComponent_SetObjectiveDescription_Hook(",
                            "static bool TryReadStoryConversationStatus(")
apply_mutation = section("    if (packet.eventKind == CoopProtocol::kStoryEventTaskActivated ||",
                         "    if (packet.eventKind == CoopProtocol::kStoryEventConversationStatus)")

fixture = r"""
#include "CoopProtocol.h"
#include <cassert>
#include <cstdint>
#include <string>
#include <string_view>
""" + section("constexpr char kCargoBayLevel[]", "constexpr uint64_t kCoopMainLiftOutageRemoteEventId") + (
    section("constexpr uint64_t HashNormalizedLevelName(", "bool SupersedesPendingCargoJournal(")
) + r"""
enum class EArkObjectiveTaskState { ACTIVE = 0, INACTIVE = 1, COMPLETED = 2, FAILED = 3 };
enum class CoopNetworkMode { Off, Host, Client };
struct ArkObjective { int64_t m_currentDescriptionId; };
struct ArkObjectiveComponent
{
    ArkObjective shipping{kCargoBayShippingInitialDescription};
    bool hasShipping = true;
    EArkObjectiveTaskState taskState = EArkObjectiveTaskState::INACTIVE;
    int activations = 0;
    int descriptions = 0;
    const ArkObjective* FindObjective(uint64_t id) const
    {
        return hasShipping && id == kCargoBayShippingObjective ? &shipping : nullptr;
    }
    void ActivateTask(int64_t) { ++activations; taskState = EArkObjectiveTaskState::ACTIVE; }
    void CompleteTask(int64_t) { taskState = EArkObjectiveTaskState::COMPLETED; }
    void FailTask(int64_t) { taskState = EArkObjectiveTaskState::FAILED; }
    void DeactivateTask(int64_t) { taskState = EArkObjectiveTaskState::INACTIVE; }
    void SetObjectiveDescription(int64_t id) { ++descriptions; shipping.m_currentDescriptionId = id; }
};
struct NativeSetter
{
    void (ArkObjectiveComponent::*method)(int64_t);
    void InvokeOrig(ArkObjectiveComponent* obj, int64_t id) const { (obj->*method)(id); }
};
const NativeSetter s_hookArkObjectiveComponentActivateTask{&ArkObjectiveComponent::ActivateTask};
const NativeSetter s_hookArkObjectiveComponentSetObjectiveDescription{&ArkObjectiveComponent::SetObjectiveDescription};
bool TryFindStoryTask(ArkObjectiveComponent*, int64_t, const char*, std::string*) { return true; }
void TryReadStoryTaskState(ArkObjectiveComponent* obj, int64_t, int& state, const char*, std::string*)
{
    state = static_cast<int>(obj->taskState);
}
void TryReadStoryObjectiveDescriptionState(ArkObjectiveComponent* obj, int64_t id, bool& known, bool& active,
                                          const char*, std::string*)
{
    known = obj->hasShipping;
    active = obj->shipping.m_currentDescriptionId == id;
}
bool IsKnownSameLevel(std::string_view local, std::string_view level) { return local == level; }
std::string StatusToken(const std::string& value) { return value; }
template<class Fn>
bool TryGuardedCall(const char*, Fn fn, bool& result, void*) { result = fn(); return true; }
template<class Fn>
bool TryGuardedVoidCall(const char*, Fn fn, void*) { fn(); return true; }
struct ModMain
{
    CoopNetworkMode m_networkMode = CoopNetworkMode::Host;
    bool m_hasRemoteEndpoint = true;
    bool m_applyingRemoteStoryEvent = false;
    std::string_view m_localLevelName = kCargoBayLevel;
    ArkObjectiveComponent local;
    bool IsLocalStoryObjectiveComponent(const ArkObjectiveComponent* obj) const { return obj == &local; }
    ArkObjectiveComponent* GetStoryObjectiveComponent() { return &local; }
    void OnLocalStoryTaskStateChanged(ArkObjectiveComponent*, uint64_t, int, bool, const char*) {}
    void OnLocalStoryObjectiveDescriptionChanged(ArkObjectiveComponent*, uint64_t, bool, const char*) {}
    bool PreserveCompletedCargoArrivalTask(const ArkObjectiveComponent*, uint64_t, int) const;
    bool PreserveCargoBayShippingDescription(const ArkObjectiveComponent*, int64_t) const;
    bool ApplyTestMutation(const CoopProtocol::StoryEventPacket&, std::string&);
};
ModMain* gMod = nullptr;
""" + section("bool ModMain::PreserveCompletedCargoArrivalTask(", "bool ModMain::IsLocalStoryUtilityComponent(") + (
    local_task + local_description
) + r"""
bool ModMain::ApplyTestMutation(const CoopProtocol::StoryEventPacket& packet, std::string& detail)
{
""" + apply_mutation + r"""
    return false;
}

int main()
{
    ModMain mod;
    ArkObjectiveComponent other;
    auto holdTask = [&](EArkObjectiveTaskState state = EArkObjectiveTaskState::COMPLETED,
                        uint64_t task = kCargoBayFindSarahTask) {
        return mod.PreserveCompletedCargoArrivalTask(&mod.local, task, static_cast<int>(state));
    };
    auto holdDescription = [&](int64_t id = kCargoBayShippingInitialDescription) {
        return mod.PreserveCargoBayShippingDescription(&mod.local, id);
    };

    assert(!holdDescription());
    assert(!holdTask(EArkObjectiveTaskState::INACTIVE));
    assert(!holdTask(EArkObjectiveTaskState::ACTIVE));
    assert(holdTask(EArkObjectiveTaskState::FAILED));
    assert(!holdTask(EArkObjectiveTaskState::COMPLETED, kCargoBayFindSarahTask + 1));
    assert(!holdTask(EArkObjectiveTaskState::FAILED, kCargoBayFindSarahTask + 1));

    for (auto mode : {CoopNetworkMode::Host, CoopNetworkMode::Client})
    {
        mod.m_networkMode = mode;
        assert(holdTask(EArkObjectiveTaskState::COMPLETED));
        assert(holdTask(EArkObjectiveTaskState::FAILED));
        for (auto later : {kCargoBayShippingDoorOpenDescription, kCargoBayShippingSarahKilledDescription,
                           kCargoBayShippingFinalTurretsDescription, kCargoBayEarlyExitDescription})
        {
            mod.local.shipping.m_currentDescriptionId = later;
            assert(holdDescription());
            assert(!holdDescription(later));
        }
    }
    assert(!mod.PreserveCompletedCargoArrivalTask(&other, kCargoBayFindSarahTask,
        static_cast<int>(EArkObjectiveTaskState::COMPLETED)));
    assert(!mod.PreserveCompletedCargoArrivalTask(&other, kCargoBayFindSarahTask,
        static_cast<int>(EArkObjectiveTaskState::FAILED)));
    assert(!mod.PreserveCargoBayShippingDescription(&other, kCargoBayShippingInitialDescription));
    mod.local.hasShipping = false;
    assert(!holdDescription());
    mod.local.hasShipping = true;
    mod.m_localLevelName = "campaign/engineering/lifesupport";
    assert(!holdTask() && !holdDescription());
    mod.m_localLevelName = kCargoBayLevel;
    // Disconnecting a peer before the Host arrives must not re-enable journal rollback.
    mod.m_hasRemoteEndpoint = false;
    assert(holdTask(EArkObjectiveTaskState::COMPLETED));
    assert(holdTask(EArkObjectiveTaskState::FAILED));
    assert(holdDescription());
    assert(holdDescription(kCargoBayShippingDoorOpenDescription));
    mod.m_hasRemoteEndpoint = true;
    mod.m_networkMode = CoopNetworkMode::Off;
    assert(!holdTask() && !holdTask(EArkObjectiveTaskState::FAILED) && !holdDescription());

    // Both entry points must actually skip the native setter, not merely consult the predicate.
    gMod = &mod;
    mod.m_networkMode = CoopNetworkMode::Host;
    for (bool incoming : {false, true})
    {
        for (bool late : {false, true})
        {
            using namespace CoopProtocol;
            mod.local = {};
            mod.local.taskState = late ? EArkObjectiveTaskState::COMPLETED : EArkObjectiveTaskState::INACTIVE;
            mod.local.shipping.m_currentDescriptionId = late ? kCargoBayShippingDoorOpenDescription : 0;
            if (incoming)
            {
                std::string detail;
                StoryEventPacket packet{};
                packet.eventKind = kStoryEventTaskActivated;
                packet.targetId = kCargoBayFindSarahTask;
                assert(mod.ApplyTestMutation(packet, detail));
                packet.eventKind = kStoryEventObjectiveDescription;
                packet.targetId = kCargoBayShippingInitialDescription;
                assert(mod.ApplyTestMutation(packet, detail));
            }
            else
            {
                ArkObjectiveComponent_ActivateTask_Hook(&mod.local, kCargoBayFindSarahTask);
                ArkObjectiveComponent_SetObjectiveDescription_Hook(&mod.local, kCargoBayShippingInitialDescription);
            }
            assert(mod.local.activations == (late ? 0 : 1));
            assert(mod.local.descriptions == (late ? 0 : 1));
            assert(mod.local.taskState == (late ? EArkObjectiveTaskState::COMPLETED : EArkObjectiveTaskState::ACTIVE));
            assert(mod.local.shipping.m_currentDescriptionId ==
                (late ? kCargoBayShippingDoorOpenDescription : kCargoBayShippingInitialDescription));
        }
    }

    // Applying a late remote greeting must not rewind a task or description already advanced locally.
    using namespace CoopProtocol;
    StoryEventPacket packet{};
    packet.levelId = HashNormalizedLevelName(kCargoBayLevel);
    std::string detail;
    for (auto mode : {CoopNetworkMode::Host, CoopNetworkMode::Client})
    {
        mod.m_networkMode = mode;
        mod.m_applyingRemoteStoryEvent = true;
        packet.eventKind = kStoryEventObjectiveDescription;
        packet.targetId = kCargoBayShippingDoorOpenDescription;
        for (auto later : {kCargoBayShippingSarahKilledDescription, kCargoBayShippingFinalTurretsDescription,
                           kCargoBayEarlyExitDescription})
        {
            mod.local = {};
            mod.local.shipping.m_currentDescriptionId = later;
            assert(mod.ApplyTestMutation(packet, detail));
            assert(mod.local.descriptions == 0 && mod.local.shipping.m_currentDescriptionId == later);
            assert(!mod.PreserveCargoBayShippingDescription(&other, packet.targetId));
        }
        mod.local = {};
        assert(mod.ApplyTestMutation(packet, detail));
        assert(mod.local.descriptions == 1 && mod.local.shipping.m_currentDescriptionId == kCargoBayShippingDoorOpenDescription);

        packet.eventKind = kStoryEventTaskActivated;
        packet.targetId = kCargoBayOpenBayBTask;
        for (auto state : {EArkObjectiveTaskState::COMPLETED, EArkObjectiveTaskState::FAILED})
        {
            mod.local = {};
            mod.local.taskState = state;
            assert(mod.ApplyTestMutation(packet, detail));
            assert(mod.local.activations == 0 && mod.local.taskState == state);
        }
        mod.local = {};
        assert(mod.ApplyTestMutation(packet, detail));
        assert(mod.local.activations == 1 && mod.local.taskState == EArkObjectiveTaskState::ACTIVE);

        packet.eventKind = kStoryEventTaskCompleted;
        packet.targetId = kCargoBayFindSarahTask;
        mod.local = {};
        mod.local.taskState = EArkObjectiveTaskState::FAILED;
        assert(mod.ApplyTestMutation(packet, detail));
        assert(mod.local.taskState == EArkObjectiveTaskState::FAILED);
    }

    // Local native FlowGraph calls approaching Sarah's door also must not rewind progressed
    // descriptions back to DoorOpen, and failed Find Sarah must not reactivate locally or remotely.
    mod.m_networkMode = CoopNetworkMode::Host;
    mod.m_applyingRemoteStoryEvent = false;
    mod.m_hasRemoteEndpoint = false;
    for (auto later : {kCargoBayShippingSarahKilledDescription, kCargoBayShippingFinalTurretsDescription,
                       kCargoBayEarlyExitDescription})
    {
        mod.local = {};
        mod.local.shipping.m_currentDescriptionId = later;
        assert(holdDescription(kCargoBayShippingDoorOpenDescription));
        ArkObjectiveComponent_SetObjectiveDescription_Hook(&mod.local, kCargoBayShippingDoorOpenDescription);
        assert(mod.local.descriptions == 0 && mod.local.shipping.m_currentDescriptionId == later);
    }
    mod.local = {};
    mod.local.shipping.m_currentDescriptionId = kCargoBayShippingInitialDescription;
    ArkObjectiveComponent_SetObjectiveDescription_Hook(&mod.local, kCargoBayShippingDoorOpenDescription);
    assert(mod.local.descriptions == 1 && mod.local.shipping.m_currentDescriptionId == kCargoBayShippingDoorOpenDescription);

    mod.local = {};
    mod.local.taskState = EArkObjectiveTaskState::FAILED;
    ArkObjectiveComponent_ActivateTask_Hook(&mod.local, kCargoBayFindSarahTask);
    assert(mod.local.activations == 0 && mod.local.taskState == EArkObjectiveTaskState::FAILED);
    packet.eventKind = kStoryEventTaskActivated;
    packet.targetId = kCargoBayFindSarahTask;
    assert(mod.ApplyTestMutation(packet, detail));
    assert(mod.local.activations == 0 && mod.local.taskState == EArkObjectiveTaskState::FAILED);
    mod.m_hasRemoteEndpoint = true;

    mod.m_networkMode = CoopNetworkMode::Off;
    mod.local = {};
    mod.local.taskState = EArkObjectiveTaskState::COMPLETED;
    mod.local.shipping.m_currentDescriptionId = kCargoBayShippingDoorOpenDescription;
    ArkObjectiveComponent_ActivateTask_Hook(&mod.local, kCargoBayFindSarahTask);
    ArkObjectiveComponent_SetObjectiveDescription_Hook(&mod.local, kCargoBayShippingInitialDescription);
    assert(mod.local.activations == 1 && mod.local.descriptions == 1);
}
"""

with tempfile.TemporaryDirectory() as temp_dir:
    cpp = Path(temp_dir) / "test.cpp"
    exe = Path(temp_dir) / "test"
    cpp.write_text(fixture)
    compiler = shlex.split(os.environ.get("CXX", "c++"))
    subprocess.run([*compiler, "-std=c++17", "-Wall", "-Wextra", "-Werror", "-I", str(source_dir),
                    str(cpp), "-o", str(exe)], check=True)
    subprocess.run([str(exe)], check=True)

print("Cargo arrival journal: fresh and repeated arrival, late greeting, and offline behavior passed")
