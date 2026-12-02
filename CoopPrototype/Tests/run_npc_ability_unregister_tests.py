#!/usr/bin/env python3
"""Exercise the native NPC ability unregister guard and its transition policy."""

import os
from pathlib import Path
import shlex
import subprocess
import tempfile


def main():
    source = (Path(__file__).resolve().parents[1] / "Src" / "ModMain.cpp").read_text()
    policy = source[source.index("bool ModMain::ShouldGuardArkNpcAbilityOwnerRemoval()"):
                    source.index("void ModMain::RecordSkippedArkNpcAbilityOwnerRemoval(")]
    hook = source[source.index("static void ArkNpcAbilityManager_UnregisterNpc_TransitionGuard_Hook("):
                  source.index("static void CEntitySystem_DeleteEntity_LifecycleTrace_Hook(")]
    fixture = r"""
#include <cassert>
#include <string_view>

enum class CoopNetworkMode { Off, Host, Client };

struct ModMain
{
    CoopNetworkMode m_networkMode = CoopNetworkMode::Off;
    bool m_arkLevelTransitionLoadActive = false;
    bool m_saveLoadGuardActive = false;
    bool m_runtimeTransitionCleanupPrepared = false;
    int m_arkNpcAbilityOwnerRemovalGuardChecks = 0;
    bool ShouldGuardArkNpcAbilityOwnerRemoval();
};

ModMain* gMod = nullptr;

struct ArkNpc {};
struct AbilityManager
{
    ArkNpc* ownerA;
    ArkNpc* ownerB;
    int lookups = 0;
    int unregisters = 0;
    ArkNpc* lastUnregistered = nullptr;
};

bool s_funcArkNpcAbilityManagerFindRegisteredNpc(void* manager, ArkNpc* npc)
{
    auto& native = *static_cast<AbilityManager*>(manager);
    ++native.lookups;
    return native.ownerA == npc || native.ownerB == npc;
}

struct NativeUnregister
{
    void InvokeOrig(void* manager, ArkNpc* npc)
    {
        auto& native = *static_cast<AbilityManager*>(manager);
        ++native.unregisters;
        native.lastUnregistered = npc;
    }
} s_hookArkNpcAbilityManagerUnregisterNpc;

int skipLogs = 0;
void LogCoop(std::string_view message)
{
    assert(message.find("NPC not registered") != std::string_view::npos);
    ++skipLogs;
}
""" + policy + hook + r"""
int main()
{
    ArkNpc ownerA, ownerB, absent;
    AbilityManager manager{&ownerA, &ownerB};
    ModMain mod;

    ArkNpcAbilityManager_UnregisterNpc_TransitionGuard_Hook(&manager, &absent);
    assert(manager.unregisters == 1 && manager.lastUnregistered == &absent);
    assert(manager.lookups == 0 && skipLogs == 0);

    gMod = &mod;
    mod.m_arkLevelTransitionLoadActive = true;
    ArkNpcAbilityManager_UnregisterNpc_TransitionGuard_Hook(&manager, &absent);
    assert(manager.unregisters == 2 && manager.lastUnregistered == &absent);
    assert(manager.lookups == 0 && skipLogs == 0);
    mod.m_arkLevelTransitionLoadActive = false;

    constexpr CoopNetworkMode modes[]{CoopNetworkMode::Host, CoopNetworkMode::Client};
    constexpr bool ModMain::* transitionFlags[]{
        &ModMain::m_arkLevelTransitionLoadActive,
        &ModMain::m_saveLoadGuardActive,
        &ModMain::m_runtimeTransitionCleanupPrepared,
    };
    for (auto mode : modes)
    {
        mod.m_networkMode = mode;
        manager = {&ownerA, &ownerB};
        ArkNpcAbilityManager_UnregisterNpc_TransitionGuard_Hook(&manager, &absent);
        assert(manager.unregisters == 1 && manager.lastUnregistered == &absent);
        assert(manager.lookups == 0);

        for (auto flag : transitionFlags)
        {
            manager = {&ownerA, &ownerB};
            mod.*flag = true;
            skipLogs = 0;

            ArkNpcAbilityManager_UnregisterNpc_TransitionGuard_Hook(&manager, &ownerA);
            assert(manager.unregisters == 1 && manager.lastUnregistered == &ownerA);
            ArkNpcAbilityManager_UnregisterNpc_TransitionGuard_Hook(&manager, &ownerB);
            assert(manager.unregisters == 2 && manager.lastUnregistered == &ownerB);
            assert(manager.lookups == 2 && skipLogs == 0);

            ArkNpcAbilityManager_UnregisterNpc_TransitionGuard_Hook(&manager, &absent);
            assert(manager.unregisters == 2 && manager.lastUnregistered == &ownerB);
            assert(manager.lookups == 3 && skipLogs == 1);
            mod.*flag = false;
        }
    }
    assert(mod.m_arkNpcAbilityOwnerRemovalGuardChecks == 18);
}
"""
    with tempfile.TemporaryDirectory(prefix="prey-npc-ability-unregister-") as directory:
        test = Path(directory) / "NpcAbilityUnregisterTests.cpp"
        test.write_text(fixture)
        binary = test.with_suffix("")
        subprocess.run([
            *shlex.split(os.environ.get("CXX", "c++")), "-std=c++17", "-Wall", "-Wextra", "-Werror",
            str(test), "-o", str(binary),
        ], check=True)
        subprocess.run([str(binary)], check=True)
    print("NPC ability unregister: vanilla pass-through and both native registries checked for host and client transitions")


if __name__ == "__main__":
    main()
