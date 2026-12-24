#pragma once

#include <algorithm>
#include <cmath>

namespace CoopLivePropBallisticPolicy
{
struct Vec3Like
{
    float x = 0.0f;
    float y = 0.0f;
    float z = 0.0f;
};

inline Vec3Like Add(const Vec3Like& a, const Vec3Like& b)
{
    return { a.x + b.x, a.y + b.y, a.z + b.z };
}

inline Vec3Like Sub(const Vec3Like& a, const Vec3Like& b)
{
    return { a.x - b.x, a.y - b.y, a.z - b.z };
}

inline Vec3Like Scale(const Vec3Like& a, float s)
{
    return { a.x * s, a.y * s, a.z * s };
}

inline float Dot(const Vec3Like& a, const Vec3Like& b)
{
    return a.x * b.x + a.y * b.y + a.z * b.z;
}

inline float LengthSq(const Vec3Like& a)
{
    return Dot(a, a);
}

inline float Length(const Vec3Like& a)
{
    return std::sqrt(LengthSq(a));
}

struct BallisticCorrectionResult
{
    Vec3Like effectiveTargetPos;
    Vec3Like effectiveDelta;
    float effectiveDeltaSq = 0.0f;
    float trimmedAheadMeters = 0.0f;
    float mirrorAlpha = 0.0f;
    float velocityAlpha = 0.12f;
    bool applyPositionMirror = false;
};

inline BallisticCorrectionResult ComputeLatencyAwareBallisticCorrection(
    const Vec3Like& currentPos,
    const Vec3Like& targetPos,
    const Vec3Like& currentVel,
    const Vec3Like& targetVel,
    float maxLeadSeconds = 0.035f,
    float maxLeadMeters = 0.45f)
{
    BallisticCorrectionResult out;
    out.effectiveTargetPos = targetPos;

    const float targetSpeed = Length(targetVel);
    const float currentSpeed = Length(currentVel);
    const float velDot = Dot(currentVel, targetVel);

    // Only trim wire latency along velocity when both peers move in the same
    // direction. Immediately disable lead on bounces or slow settling props so
    // we never pull a rebounding object into a wall.
    if (targetSpeed >= 0.5f && currentSpeed >= 0.5f && velDot > 0.0f)
    {
        const Vec3Like velDir = Scale(targetVel, 1.0f / targetSpeed);
        const float aheadAlongVel = Dot(Sub(currentPos, targetPos), velDir);
        if (aheadAlongVel > 0.0f)
        {
            const float cap = std::min(
                std::max(0.0f, targetSpeed * std::max(0.0f, maxLeadSeconds)),
                std::max(0.0f, maxLeadMeters));
            out.trimmedAheadMeters = std::min(aheadAlongVel, cap);
            out.effectiveTargetPos = Add(targetPos, Scale(velDir, out.trimmedAheadMeters));
        }
    }

    out.effectiveDelta = Sub(out.effectiveTargetPos, currentPos);
    out.effectiveDeltaSq = LengthSq(out.effectiveDelta);

    // Strictly packet-driven deadzone and soft convergence bands.
    if (out.effectiveDeltaSq < 0.04f)
    {
        out.applyPositionMirror = false;
        out.mirrorAlpha = 0.0f;
    }
    else if (out.effectiveDeltaSq < 0.25f)
    {
        out.applyPositionMirror = true;
        out.mirrorAlpha = 0.22f;
    }
    else if (out.effectiveDeltaSq < 4.0f)
    {
        out.applyPositionMirror = true;
        out.mirrorAlpha = 0.42f;
    }
    else
    {
        out.applyPositionMirror = true;
        out.mirrorAlpha = 0.68f;
    }

    if (!out.applyPositionMirror && velDot > 0.0f)
        out.velocityAlpha = 0.12f;
    else if (out.effectiveDeltaSq < 0.25f)
        out.velocityAlpha = 0.25f;
    else if (out.effectiveDeltaSq < 4.0f)
        out.velocityAlpha = 0.45f;
    else
        out.velocityAlpha = 0.70f;

    return out;
}

inline bool ShouldTriggerBallisticLaunchSnap(
    bool hadSnapshot,
    bool wasRemoteBallistic,
    bool previousLaunchApplied,
    bool packetImpulse,
    bool ballisticVelocity,
    bool acceptHostHandoffPacket,
    float velocityJumpSq,
    float targetDeltaSq)
{
    // The throwing Client is already simulating locally along the exact throw
    // arc; never yank it backward on the Host handoff packet.
    if (acceptHostHandoffPacket && targetDeltaSq <= 2.25f)
        return false;

    if (!hadSnapshot || !wasRemoteBallistic)
        return true;

    if (!previousLaunchApplied && ballisticVelocity)
        return true;

    // Only a genuine new kick/explosion (>= 3 m/s jump) re-snaps mid-flight,
    // never continuation packets carrying a latched Impulse bit.
    if (packetImpulse && velocityJumpSq >= 9.0f)
        return true;

    return false;
}
} // namespace CoopLivePropBallisticPolicy
