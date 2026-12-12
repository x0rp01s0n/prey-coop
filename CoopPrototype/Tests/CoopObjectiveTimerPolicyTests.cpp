#include "CoopObjectiveTimerPolicy.h"

#include <cassert>
#include <iostream>

namespace
{
using CoopObjectiveTimerPolicy::CanAcceptProposal;
using CoopProtocol::ObjectiveTimerPacket;
using CoopProtocol::ObjectiveTimerPhase;

constexpr uint64_t kStarter = 101;
constexpr uint64_t kObserver = 202;
constexpr uint64_t kFirstTask = 301;
constexpr uint64_t kSecondTask = 302;

ObjectiveTimerPacket Timer(uint64_t task, uint64_t owner, uint32_t generation,
    ObjectiveTimerPhase phase, bool start = false)
{
    ObjectiveTimerPacket packet{};
    packet.taskId = task;
    packet.owner = owner;
    packet.generation = generation;
    packet.phase = phase;
    packet.start = start ? 1 : 0;
    packet.remaining = phase == ObjectiveTimerPhase::Running ? 30.0f : 0.0f;
    return packet;
}

void TestIndependentClientStarts()
{
    const auto first = Timer(kFirstTask, kStarter, 0, ObjectiveTimerPhase::Running, true);
    const auto second = Timer(kSecondTask, kStarter, 0, ObjectiveTimerPhase::Running, true);
    assert(CanAcceptProposal(nullptr, first, kStarter));
    assert(CanAcceptProposal(nullptr, second, kStarter));

    const auto firstGranted = Timer(kFirstTask, kStarter, 1, ObjectiveTimerPhase::Running);
    assert(!CanAcceptProposal(&firstGranted, first, kStarter));
    assert(CanAcceptProposal(nullptr, second, kStarter));

    assert(!CanAcceptProposal(nullptr, first, kObserver));
    assert(!CanAcceptProposal(nullptr, first, 0));
    for (const auto phase : {ObjectiveTimerPhase::Running, ObjectiveTimerPhase::Stopped, ObjectiveTimerPhase::Elapsed})
        assert(!CanAcceptProposal(nullptr, Timer(kFirstTask, kStarter, 0, phase), kStarter));
}

void TestOnlyTheActiveOwnerCanUpdate()
{
    const auto current = Timer(kFirstTask, kStarter, 5, ObjectiveTimerPhase::Running);
    assert(!CanAcceptProposal(&current, Timer(kFirstTask, kObserver, 5, ObjectiveTimerPhase::Running, true), kObserver));
    for (const auto phase : {ObjectiveTimerPhase::Running, ObjectiveTimerPhase::Stopped, ObjectiveTimerPhase::Elapsed})
    {
        assert(CanAcceptProposal(&current, Timer(kFirstTask, kStarter, 5, phase), kStarter));
        assert(!CanAcceptProposal(&current, Timer(kFirstTask, kObserver, 5, phase), kObserver));
        assert(!CanAcceptProposal(&current, Timer(kFirstTask, kStarter, 4, phase), kStarter));
        assert(!CanAcceptProposal(&current, Timer(kFirstTask, kStarter, 6, phase), kStarter));
    }
}

void TestHandoffRejectsOldPackets()
{
    const auto current = Timer(kFirstTask, kObserver, 6, ObjectiveTimerPhase::Running);
    assert(!CanAcceptProposal(&current, Timer(kFirstTask, kStarter, 5, ObjectiveTimerPhase::Elapsed), kStarter));
    assert(!CanAcceptProposal(&current, Timer(kFirstTask, kStarter, 6, ObjectiveTimerPhase::Running, true), kStarter));
    assert(!CanAcceptProposal(&current, Timer(kFirstTask, kObserver, 5, ObjectiveTimerPhase::Running), kObserver));
    assert(CanAcceptProposal(&current, Timer(kFirstTask, kObserver, 6, ObjectiveTimerPhase::Stopped), kObserver));
}

void TestNativeRearmAfterTerminalState()
{
    for (const auto terminal : {ObjectiveTimerPhase::Stopped, ObjectiveTimerPhase::Elapsed})
    {
        const auto current = Timer(kFirstTask, kStarter, 5, terminal);
        const auto newStart = Timer(kFirstTask, kObserver, 5, ObjectiveTimerPhase::Running, true);
        assert(CanAcceptProposal(&current, newStart, kObserver));
        assert(!CanAcceptProposal(&current, newStart, kStarter));
        assert(!CanAcceptProposal(&current, Timer(kFirstTask, kObserver, 0, ObjectiveTimerPhase::Running, true), kObserver));
        assert(!CanAcceptProposal(&current, Timer(kFirstTask, kStarter, 5, ObjectiveTimerPhase::Running), kStarter));
        assert(!CanAcceptProposal(&current, Timer(kFirstTask, kStarter, 5, terminal, true), kStarter));
    }
}
}

int main()
{
    TestIndependentClientStarts();
    TestOnlyTheActiveOwnerCanUpdate();
    TestHandoffRejectsOldPackets();
    TestNativeRearmAfterTerminalState();
    std::cout << "Objective timer ownership checks passed\n";
}
