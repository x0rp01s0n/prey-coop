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

inline float Length(const Vec3Like& a)
{
    return std::sqrt(Dot(a, a));
}

inline Vec3Like ClampLength(const Vec3Like& v, float maxLength)
{
    const float lenSq = Dot(v, v);
    if (!std::isfinite(lenSq) || lenSq <= maxLength * maxLength || lenSq <= 1e-12f)
        return v;
    const float scale = maxLength / std::sqrt(lenSq);
    return Scale(v, scale);
}

inline Vec3Like EstimateFlightAcceleration(
    const Vec3Like& prevVel,
    const Vec3Like& currVel,
    float packetDtSeconds)
{
    if (!std::isfinite(packetDtSeconds) || packetDtSeconds < 0.015f || packetDtSeconds > 0.25f)
        return { 0.0f, 0.0f, 0.0f };

    // Bounce / impulse guard: do not carry vertical acceleration across a hard collision.
    if (Dot(prevVel, currVel) < 0.0f || Length(Sub(currVel, prevVel)) > 4.0f)
        return { 0.0f, 0.0f, 0.0f };

    const float az = std::clamp((currVel.z - prevVel.z) / packetDtSeconds, -12.0f, 2.0f);
    return { 0.0f, 0.0f, az };
}

struct BallisticStepInput
{
    Vec3Like snapshotPos;
    Vec3Like snapshotVel;
    Vec3Like snapshotAccel;
    float elapsedSeconds = 0.0f;
    float leadSeconds = 0.020f;
    float frameDt = 0.016f;
    Vec3Like currentPos;
    Vec3Like currentVel;
};

struct BallisticStepOutput
{
    Vec3Like nextPos;
    Vec3Like nextVel;
    float posAlpha = 0.0f;
    float rotAlpha = 0.0f;
    float velAlpha = 0.0f;
    bool applyPositionBlend = false;
    float errDist = 0.0f;
};

inline BallisticStepOutput ComputeDampedBallisticStep(const BallisticStepInput& input)
{
    const float elapsed = std::max(0.0f, std::isfinite(input.elapsedSeconds) ? input.elapsedSeconds : 0.0f);
    const float lead = std::clamp(std::isfinite(input.leadSeconds) ? input.leadSeconds : 0.0f, 0.0f, 0.060f);
    const float tPred = std::clamp(elapsed + lead, 0.0f, 0.22f);
    const float dt = std::clamp(std::isfinite(input.frameDt) ? input.frameDt : 0.016f, 0.004f, 0.050f);

    const Vec3Like predPos = Add(
        Add(input.snapshotPos, Scale(input.snapshotVel, tPred)),
        Scale(input.snapshotAccel, 0.5f * tPred * tPred));
    const Vec3Like predVel = Add(input.snapshotVel, Scale(input.snapshotAccel, tPred));

    const Vec3Like err = Sub(predPos, input.currentPos);
    const float errDist = Length(err);

    const float velAlpha = 1.0f - std::exp(-dt / 0.075f);
    const Vec3Like correctionVel = ClampLength(Scale(err, 5.0f), 10.0f);
    const Vec3Like desiredVel = ClampLength(Add(predVel, correctionVel), 46.0f);
    const Vec3Like nextVel = Add(input.currentVel, Scale(Sub(desiredVel, input.currentVel), velAlpha));

    bool applyPositionBlend = false;
    float posAlpha = 0.0f;
    if (errDist <= 0.14f)
    {
        applyPositionBlend = false;
        posAlpha = 0.0f;
    }
    else if (errDist < 1.50f)
    {
        applyPositionBlend = true;
        posAlpha = 1.0f - std::exp(-dt * 8.0f);
    }
    else if (errDist < 6.00f)
    {
        applyPositionBlend = true;
        posAlpha = 1.0f - std::exp(-dt * 18.0f);
    }
    else
    {
        applyPositionBlend = true;
        posAlpha = 0.50f;
    }

    const Vec3Like nextPos = applyPositionBlend
        ? Add(input.currentPos, Scale(err, posAlpha))
        : input.currentPos;
    const float rotAlpha = applyPositionBlend
        ? posAlpha
        : (1.0f - std::exp(-dt * 10.0f));

    return { nextPos, nextVel, posAlpha, rotAlpha, velAlpha, applyPositionBlend, errDist };
}
} // namespace CoopLivePropBallisticPolicy
