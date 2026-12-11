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
    recorder = source[source.index("void ModMain::RecordSkippedArkNpcAbilityOwnerUnregister("):
                      source.index("bool ModMain::IsPostLoadNativeQuarantineActive()")]
    hook = source[source.index("static void ArkNpcAbilityManager_UnregisterNpc_TransitionGuard_Hook("):
                  source.index("static void CEntitySystem_DeleteEntity_LifecycleTrace_Hook(")]
    fixture = r"""
#include <cassert>
#include <cstdint>
#include <sstream>
#include <string>
#include <string_view>

enum class CoopNetworkMode { Off, Host, Client };

bool forceGuardFault = false;
template<class F, class T>
bool TryGuardedCall(const char*, F call, T& result, std::string* reason)
{
    if (forceGuardFault)
    {
        if (reason)
            *reason = "seh_fault";
        return false;
    }
    result = call();
    return true;
}

std::string PointerHex(const void* ptr)
{
    std::ostringstream out;
    out << "0x" << std::hex << reinterpret_cast<uintptr_t>(ptr);
    return out.str();
}

int skipLogs = 0;
std::string lastSkipLog;
void LogCoop(std::string_view message)
{
    lastSkipLog = std::string(message);
    assert(message.find("UnregisterNpc during transition") != std::string_view::npos);
    ++skipLogs;
}

struct ModMain
{
    CoopNetworkMode m_networkMode = CoopNetworkMode::Off;
    bool m_arkLevelTransitionLoadActive = false;
    bool m_saveLoadGuardActive = false;
    bool m_runtimeTransitionCleanupPrepared = false;
    int m_arkNpcAbilityOwnerRemovalGuardChecks = 0;
    int m_arkNpcAbilityOwnerRemovalGuardSkips = 0;
    std::string m_lastArkNpcAbilityOwnerRemovalGuardEvent;
    bool ShouldGuardArkNpcAbilityOwnerRemoval();
    void RecordSkippedArkNpcAbilityOwnerUnregister(const void* manager, const void* npc, const char* reason);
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

void* s_funcArkNpcAbilityManagerFindRegisteredNpc(void* manager, ArkNpc* npc)
{
    assert(manager != nullptr);
    auto& native = *static_cast<AbilityManager*>(manager);
    ++native.lookups;
    return (native.ownerA == npc || native.ownerB == npc) ? static_cast<void*>(npc) : nullptr;
}

struct NativeUnregister
{
    void InvokeOrig(void* manager, ArkNpc* npc)
    {
        assert(manager != nullptr);
        auto& native = *static_cast<AbilityManager*>(manager);
        ++native.unregisters;
        native.lastUnregistered = npc;
    }
} s_hookArkNpcAbilityManagerUnregisterNpc;
""" + policy + recorder + hook + r"""
int main()
{
    ArkNpc ownerA, ownerB, absent;
    AbilityManager manager{&ownerA, &ownerB};
    ModMain mod;

    ArkNpcAbilityManager_UnregisterNpc_TransitionGuard_Hook(&manager, &absent);
    assert(manager.unregisters == 1 && manager.lastUnregistered == &absent);
    assert(manager.lookups == 0 && skipLogs == 0 && mod.m_arkNpcAbilityOwnerRemovalGuardSkips == 0);

    gMod = &mod;
    mod.m_arkLevelTransitionLoadActive = true;
    ArkNpcAbilityManager_UnregisterNpc_TransitionGuard_Hook(&manager, &absent);
    assert(manager.unregisters == 2 && manager.lastUnregistered == &absent);
    assert(manager.lookups == 0 && skipLogs == 0 && mod.m_arkNpcAbilityOwnerRemovalGuardSkips == 0);
    mod.m_arkLevelTransitionLoadActive = false;

    constexpr CoopNetworkMode modes[]{CoopNetworkMode::Host, CoopNetworkMode::Client};
    constexpr bool ModMain::* transitionFlags[]{
        &ModMain::m_arkLevelTransitionLoadActive,
        &ModMain::m_saveLoadGuardActive,
        &ModMain::m_runtimeTransitionCleanupPrepared,
    };
    int expectedSkips = 0;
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
            ++expectedSkips;
            assert(manager.unregisters == 2 && manager.lastUnregistered == &ownerB);
            assert(manager.lookups == 3 && skipLogs == 1);
            assert(mod.m_arkNpcAbilityOwnerRemovalGuardSkips == expectedSkips);
            assert(mod.m_lastArkNpcAbilityOwnerRemovalGuardEvent.find("reason=npc_not_registered") != std::string::npos);

            ArkNpcAbilityManager_UnregisterNpc_TransitionGuard_Hook(nullptr, &ownerA);
            ++expectedSkips;
            assert(manager.unregisters == 2 && manager.lookups == 3 && skipLogs == 2);
            assert(mod.m_arkNpcAbilityOwnerRemovalGuardSkips == expectedSkips);
            assert(mod.m_lastArkNpcAbilityOwnerRemovalGuardEvent.find("reason=manager_missing") != std::string::npos);

            forceGuardFault = true;
            ArkNpcAbilityManager_UnregisterNpc_TransitionGuard_Hook(&manager, &ownerA);
            forceGuardFault = false;
            ++expectedSkips;
            assert(manager.unregisters == 2 && manager.lookups == 3 && skipLogs == 3);
            assert(mod.m_arkNpcAbilityOwnerRemovalGuardSkips == expectedSkips);
            assert(mod.m_lastArkNpcAbilityOwnerRemovalGuardEvent.find("reason=seh_fault") != std::string::npos);

            mod.*flag = false;
        }
    }
    assert(mod.m_arkNpcAbilityOwnerRemovalGuardChecks == 30);
    assert(mod.m_arkNpcAbilityOwnerRemovalGuardSkips == 18);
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
