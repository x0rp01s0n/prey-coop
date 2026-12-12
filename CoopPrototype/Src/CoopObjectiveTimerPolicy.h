#pragma once

#include "CoopProtocol.h"

namespace CoopObjectiveTimerPolicy
{
inline bool CanAcceptProposal(const CoopProtocol::ObjectiveTimerPacket* current,
    const CoopProtocol::ObjectiveTimerPacket& proposed, uint64_t source)
{
    using Phase = CoopProtocol::ObjectiveTimerPhase;
    if (source == 0 || source != proposed.owner)
        return false;
    if (proposed.start)
        return proposed.phase == Phase::Running &&
            proposed.generation == (current ? current->generation : 0) &&
            (!current || current->phase != Phase::Running || current->owner == source);
    return current && current->owner == source && current->generation == proposed.generation &&
        current->phase == Phase::Running;
}
}
