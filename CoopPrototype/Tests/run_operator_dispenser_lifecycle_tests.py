#!/usr/bin/env python3
"""Exercise the dispenser hooks with stubbed native state and callbacks."""

import os
from pathlib import Path
import shlex
import subprocess
import tempfile


def main():
    source = (Path(__file__).resolve().parents[1] / "Src" / "ModMain.cpp").read_text()

    def extract(start, end):
        begin = source.index(start)
        return source[begin:source.index(end, begin + len(start))]

    state_policy = extract("static bool TryReadArkOperatorDispenserLocked(",
                           "static ArkOperatorDispenser* FindNearestArkOperatorDispenserForCoop(")
    state_hooks = extract("static void ArkOperatorDispenser_SetLocked_Hook(",
                         "static int ArkOperatorDispenser_AssignOperator_Hook(")
    exit_hook = extract("static void ArkOperatorDispenser_MovementDesireCallback_Hook(",
                        "static void ArkOperatorDispenser_PostSerialize_Hook(")
    is_pending = extract("bool ModMain::IsNativeOperatorDispensing(",
                         "void ModMain::RegisterOperatorDispenserAssignedOperatorForHook(")
    release = extract("void ModMain::OnOperatorDispenserExitCompletedForHook(",
                      "uint32_t ModMain::RefreshOperatorDispenserStableSpawnIdsForHook(")
    receive = extract("    if (packet.eventKind == CoopProtocol::kAreaObjectEventOperatorDispenserState)",
                      "    if (packet.eventKind == CoopProtocol::kAreaObjectEventInteractiveMachinePowered)")
    fixture = r"""
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

using EntityId = unsigned;
constexpr EntityId INVALID_ENTITYID = 0;
constexpr EntityId kDispenserEntityId = 3;
constexpr uint64_t kDispenserGuid = 17;
namespace CoopProtocol
{
constexpr uint16_t kAreaObjectEventOperatorDispenserLocked = 9;
constexpr uint16_t kAreaObjectEventOperatorDispenserState = 10;
}
enum class EArkDispenserState { Invalid = 0, Locked, Unlocked, Processing, Error, Overridden };
enum class EArkNpcMovementDesireCallbackEvent { activated = 0, fulfilled = 2, failed = 3 };
using State = EArkDispenserState;
using Movement = EArkNpcMovementDesireCallbackEvent;
using Event = std::pair<uint16_t, uint16_t>;

struct ArkOperatorDispenser
{
    struct Slot { EntityId m_operatorId; bool m_bDispensed; bool m_bExited; };
    State m_state = State::Locked;
    bool m_bLocked = true;
    unsigned stateCalls = 0;
    unsigned lockOutputs = 0;
    unsigned movementCalls = 0;
    int m_spawningIndex = -1;
    std::vector<Slot> m_spawnedOperators;

    void SetState(State state, bool)
    {
        m_state = state;
        ++stateCalls;
    }

    void SetLocked(bool locked, bool force);
} dispenser;

template<class F, class T>
bool TryGuardedCall(const char*, F call, T& result, std::string*)
{
    result = call();
    return true;
}

template<class F>
bool TryGuardedVoidCall(const char*, F call, std::string*)
{
    call();
    return true;
}

ArkOperatorDispenser* FindArkOperatorDispenserByStableIdForCoop(
    uint64_t target, EntityId* id, uint64_t* guid, float* distance, std::string*)
{
    if (target != kDispenserGuid)
        return nullptr;
    *id = kDispenserEntityId;
    *guid = target;
    *distance = 1.0f;
    return &dispenser;
}

const std::string& StatusToken(const std::string& text) { return text; }

struct ModMain
{
    struct Binding { EntityId dispenserId; size_t slotIndex; };
    std::vector<Event> sent;
    std::unordered_map<EntityId, Binding> m_nativeDispensingOperators;

    void OnLocalAreaObjectOperatorDispenserStateChanged(
        ArkOperatorDispenser*, uint16_t kind, uint16_t value, bool changed, const char*)
    {
        if (changed)
            sent.emplace_back(kind, value);
    }

    bool ShouldTraceNativeNpcSpawn() { return false; }
    void RecordNativeNpcSpawnTrace(const char*, void*, const char*) {}
    bool IsNativeOperatorDispensing(EntityId operatorId) const;
    void OnOperatorDispenserExitCompletedForHook(EntityId operatorId);
} mod, *gMod = &mod;

struct EntitySystem
{
    ArkOperatorDispenser* GetEntity(EntityId id) { return id == kDispenserEntityId ? &dispenser : nullptr; }
} entitySystem;
struct Environment { EntitySystem* pEntitySystem; } environment{&entitySystem}, *gEnv = &environment;
ArkOperatorDispenser* GetArkOperatorDispenserExtensionFromEntity(ArkOperatorDispenser* entity) { return entity; }

struct NativeSetState
{
    void InvokeOrig(ArkOperatorDispenser* target, State state, bool force)
    {
        target->SetState(state, force);
    }
} s_hookArkOperatorDispenserSetState;

struct NativeSetLocked
{
    void InvokeOrig(ArkOperatorDispenser* target, bool locked, bool force);
} s_hookArkOperatorDispenserSetLocked;

struct NativeMovement
{
    void (*next)(ArkOperatorDispenser&) = nullptr;

    void InvokeOrig(ArkOperatorDispenser* target, Movement)
    {
        ++target->movementCalls;
        if (next)
            next(*target);
    }
} s_hookArkOperatorDispenserMovementDesireCallback;
""" + state_policy + state_hooks + exit_hook + is_pending + release + r"""
void NativeSetLocked::InvokeOrig(ArkOperatorDispenser* target, bool locked, bool force)
{
    target->m_bLocked = locked;
    ++target->lockOutputs;
    ArkOperatorDispenser_SetState_Hook(target, locked ? State::Locked : State::Unlocked, force);
}

void ArkOperatorDispenser::SetLocked(bool locked, bool force)
{
    ArkOperatorDispenser_SetLocked_Hook(this, locked, force);
}

static bool ApplyEvent(uint16_t kind, uint16_t value, uint64_t target = kDispenserGuid)
{
    const struct { uint16_t eventKind; uint16_t value; uint64_t targetGuid; } packet{kind, value, target};
    std::string detail;
""" + receive + r"""
    assert(false);
    return false;
}

static bool ApplyRawState(State state, uint64_t target = kDispenserGuid)
{
    return ApplyEvent(CoopProtocol::kAreaObjectEventOperatorDispenserState, static_cast<uint16_t>(state), target);
}

static void TestLocalState()
{
    ArkOperatorDispenser_SetState_Hook(&dispenser, State::Processing, false);
    assert(dispenser.m_state == State::Processing && mod.sent.empty());
    ArkOperatorDispenser_SetState_Hook(&dispenser, State::Locked, false);
    assert(dispenser.m_state == State::Locked && mod.sent.empty());
    ArkOperatorDispenser_SetState_Hook(&dispenser, State::Error, false);
    assert(dispenser.m_state == State::Error && mod.sent.empty());
    ArkOperatorDispenser_SetState_Hook(&dispenser, State::Unlocked, false);
    assert(dispenser.m_state == State::Unlocked && mod.sent.empty());

    ArkOperatorDispenser_SetState_Hook(&dispenser, State::Overridden, true);
    ArkOperatorDispenser_SetState_Hook(&dispenser, State::Overridden, true);
    assert(dispenser.m_state == State::Overridden && dispenser.stateCalls == 6);
    assert((mod.sent == std::vector<Event>{{CoopProtocol::kAreaObjectEventOperatorDispenserState,
                                           static_cast<uint16_t>(State::Overridden)}}));
}

static void TestRemoteState()
{
    dispenser = ArkOperatorDispenser{};
    assert(ApplyRawState(State::Processing));
    assert(ApplyRawState(State::Error, 0));
    assert(!ApplyRawState(State::Invalid));
    assert(!ApplyRawState(static_cast<State>(6)));
    assert(dispenser.m_state == State::Locked && dispenser.stateCalls == 0);

    dispenser.m_state = State::Processing;
    assert(ApplyRawState(State::Locked));
    assert(dispenser.m_state == State::Processing && dispenser.stateCalls == 0);

    dispenser.m_state = State::Locked;
    assert(ApplyRawState(State::Overridden));
    assert(ApplyRawState(State::Overridden));
    assert(dispenser.m_state == State::Overridden && dispenser.stateCalls == 1);
}

static void TestMovementExit()
{
    constexpr EntityId otherId = 20;
    constexpr EntityId operatorId = 21;
    dispenser.m_state = State::Processing;
    dispenser.m_spawningIndex = 1;
    dispenser.m_spawnedOperators = {{otherId, true, true}, {operatorId, true, false}};
    mod.m_nativeDispensingOperators = {{otherId, {kDispenserEntityId, 0}}, {operatorId, {kDispenserEntityId, 1}}};
    auto callback = [](Movement event) {
        ArkOperatorDispenser_MovementDesireCallback_Hook(&dispenser, event);
    };

    callback(Movement::fulfilled);
    assert(dispenser.movementCalls == 1 && mod.IsNativeOperatorDispensing(operatorId));

    s_hookArkOperatorDispenserMovementDesireCallback.next = [](ArkOperatorDispenser& target) {
        target.m_spawnedOperators[1].m_bExited = true;
        target.m_spawningIndex = -1;
    };
    callback(Movement::fulfilled);
    assert(dispenser.movementCalls == 2 && !mod.m_nativeDispensingOperators.count(operatorId));
    assert(mod.m_nativeDispensingOperators.count(otherId));

    dispenser.m_spawningIndex = 1;
    dispenser.m_spawnedOperators[1].m_bExited = false;
    mod.m_nativeDispensingOperators[operatorId] = {kDispenserEntityId, 1};
    s_hookArkOperatorDispenserMovementDesireCallback.next = nullptr;
    callback(Movement::failed);
    assert(dispenser.movementCalls == 3 && mod.IsNativeOperatorDispensing(operatorId));

    // When a later operator dispenses in another slot, an earlier failed slot must not be re-trapped.
    dispenser.m_spawnedOperators[0] = {otherId, true, false};
    mod.m_nativeDispensingOperators[otherId] = {kDispenserEntityId, 0};
    assert(!mod.IsNativeOperatorDispensing(otherId) && "slotIndex must match m_spawningIndex");
    assert(mod.IsNativeOperatorDispensing(operatorId));
    dispenser.m_spawnedOperators[0] = {otherId, true, true};

    // When failed egress clears m_spawningIndex (or exits Processing), clean up m_nativeDispensingOperators.
    s_hookArkOperatorDispenserMovementDesireCallback.next = [](ArkOperatorDispenser& target) {
        target.m_spawningIndex = -1;
        target.m_state = State::Error;
    };
    callback(Movement::failed);
    assert(dispenser.movementCalls == 4 && !mod.m_nativeDispensingOperators.count(operatorId));
    assert(!mod.IsNativeOperatorDispensing(operatorId));

    dispenser.m_state = State::Processing;
    dispenser.m_spawningIndex = 1;
    dispenser.m_spawnedOperators[1] = {operatorId, true, false};
    mod.m_nativeDispensingOperators[operatorId] = {kDispenserEntityId, 1};
    dispenser.m_state = State::Overridden;
    assert(!mod.IsNativeOperatorDispensing(operatorId));
    dispenser.m_state = State::Processing;
    dispenser.m_spawnedOperators[1].m_bDispensed = false;
    assert(!mod.IsNativeOperatorDispensing(operatorId));
    dispenser.m_spawnedOperators[1].m_bDispensed = true;
    assert(mod.IsNativeOperatorDispensing(operatorId));

    s_hookArkOperatorDispenserMovementDesireCallback.next = [](ArkOperatorDispenser& target) {
        target.m_spawnedOperators[1] = {otherId, true, true};
    };
    callback(Movement::fulfilled);
    assert(dispenser.movementCalls == 5 && mod.m_nativeDispensingOperators.size() == 2);
    assert(!mod.IsNativeOperatorDispensing(operatorId));
}

static void TestExplicitLock()
{
    using CoopProtocol::kAreaObjectEventOperatorDispenserLocked;
    for (bool locked : {false, true})
    {
        dispenser = ArkOperatorDispenser{};
        dispenser.m_state = State::Processing;
        dispenser.m_bLocked = !locked;
        assert(ApplyEvent(kAreaObjectEventOperatorDispenserLocked, locked));
        assert(ApplyEvent(kAreaObjectEventOperatorDispenserLocked, locked));
        assert(dispenser.m_bLocked == locked && dispenser.lockOutputs == 1);
        assert(dispenser.m_state == State::Processing && dispenser.stateCalls == 0);

        const State idle = dispenser.m_bLocked ? State::Locked : State::Unlocked;
        ArkOperatorDispenser_SetState_Hook(&dispenser, idle, false);
        assert(dispenser.m_state == idle && dispenser.stateCalls == 1);
    }

    mod.sent.clear();
    dispenser = ArkOperatorDispenser{};
    dispenser.m_state = State::Processing;
    dispenser.SetLocked(false, true);
    assert(!dispenser.m_bLocked && dispenser.lockOutputs == 1);
    assert(dispenser.m_state == State::Unlocked && dispenser.stateCalls == 1);
    assert((mod.sent == std::vector<Event>{{kAreaObjectEventOperatorDispenserLocked, 0}}));
}

int main()
{
    TestLocalState();
    TestRemoteState();
    TestExplicitLock();
    TestMovementExit();
}
"""
    with tempfile.TemporaryDirectory(prefix="prey-operator-dispenser-") as directory:
        test = Path(directory) / "OperatorDispenserLifecycleTests.cpp"
        test.write_text(fixture)
        binary = test.with_suffix("")
        subprocess.run([
            *shlex.split(os.environ.get("CXX", "c++")), "-std=c++17", "-Wall", "-Wextra", "-Werror",
            str(test), "-o", str(binary),
        ], check=True)
        subprocess.run([str(binary)], check=True)
    print("Operator dispenser: local progress, explicit locks, durable overrides and native exit callbacks checked")


if __name__ == "__main__":
    main()
