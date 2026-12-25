#pragma once

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <vector>

namespace CoopRevivePolicy
{
struct Vec3Like
{
    float x = 0.0f;
    float y = 0.0f;
    float z = 0.0f;
};

constexpr float kReviveMaxDistanceMeters = 2.8f;
constexpr float kReviveKeepDistanceMeters = 3.25f;
constexpr float kReviveCloseOmniDistanceMeters = 1.05f;
constexpr float kReviveFacingDot = 0.25f;
constexpr float kReviveHoldDurationSeconds = 2.0f;
constexpr float kReviveHoldAimGraceSeconds = 0.35f;
constexpr float kReviveInProgressHeartbeatSeconds = 0.12f;
constexpr float kReviveInProgressTimeoutSeconds = 0.45f;

struct RevivePeerCandidate
{
    uint64_t accountToken = 0;
    uint32_t proxyEntityId = 0;
    bool downed = false;
    bool sameLevel = true;
    Vec3Like pos;
};

struct ReviveHoldState
{
    uint64_t targetToken = 0;
    uint32_t targetEntityId = 0;
    float holdSeconds = 0.0f;
    float holdProgress = 0.0f;
    float aimGraceRemaining = 0.0f;
    float targetDistance = 0.0f;
    bool promptActive = false;
    bool holding = false;

    void Reset()
    {
        targetToken = 0;
        targetEntityId = 0;
        holdSeconds = 0.0f;
        holdProgress = 0.0f;
        aimGraceRemaining = 0.0f;
        targetDistance = 0.0f;
        promptActive = false;
        holding = false;
    }
};

struct ReviveStepResult
{
    bool completedThisFrame = false;
    uint64_t completedTargetToken = 0;
    bool reviveJustCancelled = false;
    uint64_t cancelledTargetToken = 0;
};

inline Vec3Like Sub(const Vec3Like& a, const Vec3Like& b)
{
    return { a.x - b.x, a.y - b.y, a.z - b.z };
}

inline float Dot(const Vec3Like& a, const Vec3Like& b)
{
    return a.x * b.x + a.y * b.y + a.z * b.z;
}

inline float LengthSq(const Vec3Like& v)
{
    return Dot(v, v);
}

inline bool IsFacingReviveTarget(
    const Vec3Like& reviverPos,
    const Vec3Like& reviverViewForward,
    const Vec3Like& targetPos,
    float& outDistance)
{
    const Vec3Like toTarget = Sub(targetPos, reviverPos);
    const float distSq = LengthSq(toTarget);
    outDistance = std::sqrt(std::max(0.0f, distSq));

    // When standing right beside or directly above a crawling teammate, any
    // horizontal angle counts as facing so small crawl offsets beneath the
    // reviver never flip a 2D dot product negative and cancel a hold.
    if (outDistance <= kReviveCloseOmniDistanceMeters)
        return true;

    const float viewLenSq = LengthSq(reviverViewForward);
    if (viewLenSq <= 1e-6f || distSq <= 1e-6f)
        return true;

    const float dot3d = Dot(reviverViewForward, toTarget) / std::sqrt(viewLenSq * distSq);
    if (dot3d >= kReviveFacingDot)
        return true;

    const Vec3Like flatView{ reviverViewForward.x, reviverViewForward.y, 0.0f };
    const Vec3Like flatTo{ toTarget.x, toTarget.y, 0.0f };
    const float flatViewLenSq = LengthSq(flatView);
    const float flatToLenSq = LengthSq(flatTo);
    if (flatViewLenSq <= 1e-6f || flatToLenSq <= 1e-6f)
        return true;

    const float dot2d = Dot(flatView, flatTo) / std::sqrt(flatViewLenSq * flatToLenSq);
    return dot2d >= kReviveFacingDot;
}

inline ReviveStepResult StepReviveHold(
    ReviveHoldState& state,
    const std::vector<RevivePeerCandidate>& candidates,
    bool canReviveLocally,
    bool useHeld,
    const Vec3Like& reviverPos,
    const Vec3Like& reviverViewForward,
    float frameTime)
{
    ReviveStepResult result;
    const float dt = std::clamp(std::isfinite(frameTime) ? frameTime : 0.0f, 0.0f, 0.15f);
    const bool wasHolding = state.holding;
    const uint64_t previousTargetToken = state.targetToken;

    if (!canReviveLocally || candidates.empty())
    {
        if (wasHolding && previousTargetToken != 0)
        {
            result.reviveJustCancelled = true;
            result.cancelledTargetToken = previousTargetToken;
        }
        state.Reset();
        return result;
    }

    // If already actively holding revive on a specific peer, stay locked onto
    // that peer across multi-peer context switches and tolerate brief aim blips
    // or tiny distance jitter (kReviveKeepDistanceMeters) before cancelling.
    if (wasHolding && previousTargetToken != 0 && useHeld)
    {
        const RevivePeerCandidate* locked = nullptr;
        for (const RevivePeerCandidate& c : candidates)
        {
            if (c.accountToken == previousTargetToken && c.downed && c.sameLevel)
            {
                locked = &c;
                break;
            }
        }

        if (locked)
        {
            float dist = 0.0f;
            const bool facing = IsFacingReviveTarget(reviverPos, reviverViewForward, locked->pos, dist);
            const bool inKeepRange = dist <= kReviveKeepDistanceMeters;
            state.targetEntityId = locked->proxyEntityId;
            state.targetDistance = dist;

            if (inKeepRange && facing)
            {
                state.promptActive = true;
                state.holding = true;
                state.aimGraceRemaining = kReviveHoldAimGraceSeconds;
                state.holdSeconds += dt;
                state.holdProgress = std::min(1.0f, state.holdSeconds / kReviveHoldDurationSeconds);
                if (state.holdProgress >= 1.0f)
                {
                    result.completedThisFrame = true;
                    result.completedTargetToken = locked->accountToken;
                    state.Reset();
                }
                return result;
            }

            if (inKeepRange && state.aimGraceRemaining > 0.0f)
            {
                state.aimGraceRemaining = std::max(0.0f, state.aimGraceRemaining - dt);
                state.promptActive = true;
                state.holding = true;
                return result;
            }
        }

        result.reviveJustCancelled = true;
        result.cancelledTargetToken = previousTargetToken;
        state.Reset();
        return result;
    }

    // Released use key while holding -> immediately cancel and unlock target crawl.
    if (wasHolding && !useHeld && previousTargetToken != 0)
    {
        result.reviveJustCancelled = true;
        result.cancelledTargetToken = previousTargetToken;
        state.Reset();
    }

    // Scan ALL downed peers on the same level and pick the closest valid target.
    const RevivePeerCandidate* best = nullptr;
    float bestDistance = kReviveMaxDistanceMeters + 1.0f;
    for (const RevivePeerCandidate& c : candidates)
    {
        if (!c.downed || !c.sameLevel)
            continue;
        float dist = 0.0f;
        const bool facing = IsFacingReviveTarget(reviverPos, reviverViewForward, c.pos, dist);
        if (dist <= kReviveMaxDistanceMeters && facing && dist < bestDistance)
        {
            best = &c;
            bestDistance = dist;
        }
    }

    if (!best)
    {
        state.Reset();
        return result;
    }

    state.targetToken = best->accountToken;
    state.targetEntityId = best->proxyEntityId;
    state.targetDistance = bestDistance;
    state.promptActive = true;

    if (!useHeld)
    {
        state.holdSeconds = 0.0f;
        state.holdProgress = 0.0f;
        state.aimGraceRemaining = 0.0f;
        state.holding = false;
        return result;
    }

    state.holding = true;
    state.aimGraceRemaining = kReviveHoldAimGraceSeconds;
    state.holdSeconds += dt;
    state.holdProgress = std::min(1.0f, state.holdSeconds / kReviveHoldDurationSeconds);
    if (state.holdProgress >= 1.0f)
    {
        result.completedThisFrame = true;
        result.completedTargetToken = best->accountToken;
        state.Reset();
    }
    return result;
}

struct PlayerStatusRoutingDecision
{
    bool applyLocally = false;
    uint64_t relayToTargetToken = 0;
    bool broadcastToOtherPeers = false;
};

inline PlayerStatusRoutingDecision EvaluatePlayerStatusRouting(
    bool isHost,
    uint64_t localAccountToken,
    uint64_t sourceAccountToken,
    uint64_t targetAccountToken,
    bool targetLocalPlayer,
    bool reviveInProgress,
    bool downed,
    bool revived)
{
    PlayerStatusRoutingDecision out;

    if (targetLocalPlayer || reviveInProgress)
    {
        if (targetAccountToken == 0 || targetAccountToken == localAccountToken)
        {
            out.applyLocally = true;
        }
        else if (isHost)
        {
            out.relayToTargetToken = targetAccountToken;
        }
        return out;
    }

    // Peer's own status change (downed / revived / teleport).
    out.applyLocally = true;
    if (isHost && sourceAccountToken != 0 && sourceAccountToken != localAccountToken && (downed || revived))
        out.broadcastToOtherPeers = true;
    return out;
}

struct LocalDownedControlDecision
{
    bool shouldDisableInteractionPrompt = false;
    bool shouldRestrictMovement = false;
};

inline LocalDownedControlDecision EvaluateLocalDownedControlState(
    bool localPlayerDowned,
    bool beingRevivedActive)
{
    LocalDownedControlDecision out;
    out.shouldDisableInteractionPrompt = localPlayerDowned;
    out.shouldRestrictMovement = localPlayerDowned && beingRevivedActive;
    return out;
}
} // namespace CoopRevivePolicy
