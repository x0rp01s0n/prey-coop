#pragma once

#include <algorithm>
#include <cmath>
#include <cstdint>

namespace CoopEnemyWalkMixPolicy
{
// Native CryEngine / Prey CActionMovement::EState values (verified at PreyDll 0x1810a2c60 / 0x1810a3580).
constexpr int kMovementStateIdle = 1;
constexpr int kMovementStateIdleTurn = 2;
constexpr int kMovementStateIdleTurnBig = 3;
constexpr int kMovementStateMove = 4;
constexpr int kMovementStateInAir = 5;

constexpr float kWalkStartSpeed = 0.30f;
constexpr float kWalkStopSpeed = 0.16f;
constexpr float kWalkStopGraceSeconds = 0.09f;
constexpr float kWalkMaxTeleportSpeed = 9.0f;
constexpr float kWalkMaxBlendSpeed = 6.5f;
constexpr float kWalkRiseResponse = 16.0f;
constexpr float kWalkFallResponse = 26.0f;
constexpr float kWalkFastFallResponse = 36.0f;

struct RemoteWalkMixState
{
    float worldVelX = 0.0f;
    float worldVelY = 0.0f;
    float smoothedSpeed = 0.0f;
    float localVelX = 0.0f;
    float localVelY = 0.0f;
    float stopGraceSeconds = 0.0f;
    bool walkActive = false;

    void Reset()
    {
        worldVelX = 0.0f;
        worldVelY = 0.0f;
        smoothedSpeed = 0.0f;
        localVelX = 0.0f;
        localVelY = 0.0f;
        stopGraceSeconds = 0.0f;
        walkActive = false;
    }
};

struct RemoteWalkMixInput
{
    float deltaX = 0.0f;
    float deltaY = 0.0f;
    float tickSeconds = 0.0f;
    // Entity horizontal right (+X) and forward (+Y) unit axes after rotation update.
    float rightX = 1.0f;
    float rightY = 0.0f;
    float forwardX = 0.0f;
    float forwardY = 1.0f;
    bool authorityContinuousMotion = false;
    bool blockedByBodyLockOrBurst = false;
    bool hardSnap = false;
    bool isDead = false;
};

inline void UpdateRemoteWalkMix(RemoteWalkMixState& state, const RemoteWalkMixInput& in)
{
    if (in.isDead || in.blockedByBodyLockOrBurst)
    {
        state.Reset();
        return;
    }

    const float dt = std::clamp(in.tickSeconds, 0.0005f, 0.1f);
    const float dist = std::hypot(in.deltaX, in.deltaY);
    const float rawSpeed = std::isfinite(dist) ? (dist / dt) : 0.0f;

    // Reject single-frame teleport or hard-snap jumps so they never inject a fake walk spike.
    const bool validMotionSample = !in.hardSnap && rawSpeed <= kWalkMaxTeleportSpeed;

    float targetVelX = 0.0f;
    float targetVelY = 0.0f;
    bool hasMotionSample = false;

    if (validMotionSample && rawSpeed >= kWalkStartSpeed)
    {
        const float clampedSpeed = std::min(rawSpeed, kWalkMaxBlendSpeed);
        const float scale = clampedSpeed / std::max(dist, 0.0001f);
        targetVelX = in.deltaX * scale;
        targetVelY = in.deltaY * scale;
        hasMotionSample = true;
        state.stopGraceSeconds = kWalkStopGraceSeconds;
    }
    else if (validMotionSample && rawSpeed >= kWalkStopSpeed && state.walkActive)
    {
        const float scale = rawSpeed / std::max(dist, 0.0001f);
        targetVelX = in.deltaX * scale;
        targetVelY = in.deltaY * scale;
        hasMotionSample = true;
        state.stopGraceSeconds = std::max(state.stopGraceSeconds, kWalkStopGraceSeconds * 0.5f);
    }
    else
    {
        if (state.stopGraceSeconds > 0.0f)
        {
            const float graceDecay = in.authorityContinuousMotion ? dt : (dt * 1.5f);
            state.stopGraceSeconds = std::max(0.0f, state.stopGraceSeconds - graceDecay);
        }

        if (state.walkActive && state.stopGraceSeconds > 0.0f && in.authorityContinuousMotion)
        {
            // Bridge brief 1-2 frame packet pacing gaps without dropping out of Motion_Move.
            targetVelX = state.worldVelX;
            targetVelY = state.worldVelY;
            hasMotionSample = true;
        }
    }

    const float response = hasMotionSample
        ? kWalkRiseResponse
        : (in.authorityContinuousMotion ? kWalkFallResponse : kWalkFastFallResponse);
    const float alpha = std::clamp(1.0f - std::exp(-response * dt), 0.0f, 1.0f);
    state.worldVelX += (targetVelX - state.worldVelX) * alpha;
    state.worldVelY += (targetVelY - state.worldVelY) * alpha;

    state.smoothedSpeed = std::hypot(state.worldVelX, state.worldVelY);

    if (state.walkActive)
    {
        if ((!hasMotionSample && state.stopGraceSeconds <= 0.0f) ||
            state.smoothedSpeed < kWalkStopSpeed)
        {
            state.Reset();
            return;
        }
    }
    else
    {
        if (hasMotionSample && state.smoothedSpeed >= kWalkStartSpeed)
        {
            state.walkActive = true;
        }
        else if (!hasMotionSample && state.smoothedSpeed < kWalkStopSpeed)
        {
            state.Reset();
            return;
        }
    }

    if (!state.walkActive)
    {
        state.localVelX = 0.0f;
        state.localVelY = 0.0f;
        return;
    }

    // Project smoothed world velocity into entity horizontal local basis (+X right, +Y forward).
    float rx = in.rightX;
    float ry = in.rightY;
    const float rLen = std::hypot(rx, ry);
    if (rLen > 0.0001f)
    {
        rx /= rLen;
        ry /= rLen;
    }
    else
    {
        rx = 1.0f;
        ry = 0.0f;
    }

    float fx = in.forwardX;
    float fy = in.forwardY;
    const float fLen = std::hypot(fx, fy);
    if (fLen > 0.0001f)
    {
        fx /= fLen;
        fy /= fLen;
    }
    else
    {
        fx = 0.0f;
        fy = 1.0f;
    }

    state.localVelX = state.worldVelX * rx + state.worldVelY * ry;
    state.localVelY = state.worldVelX * fx + state.worldVelY * fy;
}

inline int ResolveMovementActionState(
    int origState,
    bool walkActive,
    bool blockedByBodyLockOrBurst,
    bool isDead)
{
    if (isDead || blockedByBodyLockOrBurst)
        return kMovementStateIdle;

    if (walkActive)
        return kMovementStateMove;

    // Stationary remote enemy must never stay in Motion_Move and walk in place.
    if (origState == kMovementStateMove)
        return kMovementStateIdle;

    return origState;
}
} // namespace CoopEnemyWalkMixPolicy
