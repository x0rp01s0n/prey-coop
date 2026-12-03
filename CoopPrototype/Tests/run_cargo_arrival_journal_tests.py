#!/usr/bin/env python3
"""Check that a repeated native Cargo Bay arrival cannot roll back the journal."""

import os
from pathlib import Path
import shlex
import subprocess
import tempfile


source = (Path(__file__).resolve().parents[1] / "Src" / "ModMain.cpp").read_text()


def section(start, end):
    first = source.index(start)
    return source[first:source.index(end, first)]


local_task = section("static void ArkObjectiveComponent_ActivateTask_Hook(",
                     "static void ArkObjectiveComponent_DeactivateTask_Hook(")
local_description = section("static void ArkObjectiveComponent_SetObjectiveDescription_Hook(",
                            "    bool knownBefore")
assert local_task.index("PreserveCompletedCargoArrivalTask(") < local_task.index("InvokeOrig(")
assert "PreserveCargoBayShippingDescription(component, descriptionId)" in local_description
apply_task = section('detail = "already_task_state_', "[component, taskId]() { component->ActivateTask(taskId); }")
assert "desiredState == EArkObjectiveTaskState::ACTIVE &&" in apply_task
assert "PreserveCompletedCargoArrivalTask(component, packet.targetId, before)" in apply_task
apply_description = section("if (packet.eventKind == CoopProtocol::kStoryEventObjectiveDescription)",
                            "    TryReadStoryObjectiveDescriptionState(")
assert "PreserveCargoBayShippingDescription(component, descriptionId)" in apply_description

fixture = r"""
#include <cassert>
#include <cstdint>
#include <string_view>
""" + section("constexpr char kCargoBayLevel[]", "constexpr uint64_t kCoopMainLiftOutageRemoteEventId") + r"""
enum class EArkObjectiveTaskState { INACTIVE, ACTIVE, COMPLETED, FAILED };
enum class CoopNetworkMode { Off, Host, Client };
struct ArkObjective { int64_t m_currentDescriptionId; };
struct ArkObjectiveComponent
{
    ArkObjective shipping{kCargoBayShippingInitialDescription};
    bool hasShipping = true;
    const ArkObjective* FindObjective(uint64_t id) const
    {
        return hasShipping && id == kCargoBayShippingObjective ? &shipping : nullptr;
    }
};
bool IsKnownSameLevel(std::string_view local, std::string_view level) { return local == level; }
template<class Fn>
bool TryGuardedCall(const char*, Fn fn, bool& result, void*) { result = fn(); return true; }
struct ModMain
{
    CoopNetworkMode m_networkMode = CoopNetworkMode::Host;
    bool m_hasRemoteEndpoint = true;
    std::string_view m_localLevelName = kCargoBayLevel;
    ArkObjectiveComponent local;
    bool IsLocalStoryObjectiveComponent(const ArkObjectiveComponent* obj) const { return obj == &local; }
    bool PreserveCompletedCargoArrivalTask(const ArkObjectiveComponent*, uint64_t, int) const;
    bool PreserveCargoBayShippingDescription(const ArkObjectiveComponent*, int64_t) const;
};
""" + section("bool ModMain::PreserveCompletedCargoArrivalTask(",
              "bool ModMain::IsLocalStoryUtilityComponent(") + r"""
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
    assert(!holdTask(EArkObjectiveTaskState::FAILED));
    assert(!holdTask(EArkObjectiveTaskState::COMPLETED, kCargoBayFindSarahTask + 1));

    for (auto mode : {CoopNetworkMode::Host, CoopNetworkMode::Client})
    {
        mod.m_networkMode = mode;
        assert(holdTask());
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
    assert(!mod.PreserveCargoBayShippingDescription(&other, kCargoBayShippingInitialDescription));
    mod.local.hasShipping = false;
    assert(!holdDescription());
    mod.local.hasShipping = true;
    mod.m_localLevelName = "campaign/engineering/lifesupport";
    assert(!holdTask() && !holdDescription());
    mod.m_localLevelName = kCargoBayLevel;
    mod.m_hasRemoteEndpoint = false;
    assert(!holdTask() && !holdDescription());
    mod.m_hasRemoteEndpoint = true;
    mod.m_networkMode = CoopNetworkMode::Off;
    assert(!holdTask() && !holdDescription());
}
"""

with tempfile.TemporaryDirectory() as temp_dir:
    cpp = Path(temp_dir) / "test.cpp"
    exe = Path(temp_dir) / "test"
    cpp.write_text(fixture)
    compiler = shlex.split(os.environ.get("CXX", "c++"))
    subprocess.run([*compiler, "-std=c++17", "-Wall", "-Wextra", "-Werror", str(cpp), "-o", str(exe)], check=True)
    subprocess.run([str(exe)], check=True)

print("Cargo arrival journal: fresh arrival, repeat arrival, alternate outcomes, and offline behavior passed")
