#pragma once

#include <algorithm>
#include <cmath>

namespace CoopPlayerOrientationPolicy
{
    struct Vec3Like
    {
        float x = 0.0f;
        float y = 0.0f;
        float z = 0.0f;
    };

    struct QuatLike
    {
        float w = 1.0f;
        float x = 0.0f;
        float y = 0.0f;
        float z = 0.0f;
    };

    constexpr float kDefaultCameraRollThreshold = 0.004f; // ~0.23 degrees
    constexpr float kMaxGroundedPitchRadians = 1.48f;     // ~84.8 degrees

    inline bool IsFiniteQuat(const QuatLike& q)
    {
        return std::isfinite(q.w) &&
            std::isfinite(q.x) &&
            std::isfinite(q.y) &&
            std::isfinite(q.z);
    }

    inline QuatLike NormalizeOrIdentity(const QuatLike& q)
    {
        if (!IsFiniteQuat(q))
            return QuatLike{};

        const float lenSq = q.w * q.w + q.x * q.x + q.y * q.y + q.z * q.z;
        if (!std::isfinite(lenSq) || lenSq < 1e-8f)
            return QuatLike{};

        const float invLen = 1.0f / std::sqrt(lenSq);
        return QuatLike{q.w * invLen, q.x * invLen, q.y * invLen, q.z * invLen};
    }

    // Column 0 (local +X right axis) of a unit quaternion rotation matrix.
    inline Vec3Like GetRightColumn(const QuatLike& rawQ)
    {
        const QuatLike q = NormalizeOrIdentity(rawQ);
        return Vec3Like{
            1.0f - 2.0f * (q.y * q.y + q.z * q.z),
            2.0f * (q.x * q.y + q.w * q.z),
            2.0f * (q.x * q.z - q.w * q.y)};
    }

    // Column 1 (local +Y forward axis) of a unit quaternion rotation matrix.
    inline Vec3Like GetForwardColumn(const QuatLike& rawQ)
    {
        const QuatLike q = NormalizeOrIdentity(rawQ);
        return Vec3Like{
            2.0f * (q.x * q.y - q.w * q.z),
            1.0f - 2.0f * (q.x * q.x + q.z * q.z),
            2.0f * (q.y * q.z + q.w * q.x)};
    }

    inline QuatLike MultiplyQuat(const QuatLike& a, const QuatLike& b)
    {
        return QuatLike{
            a.w * b.w - a.x * b.x - a.y * b.y - a.z * b.z,
            a.w * b.x + a.x * b.w + a.y * b.z - a.z * b.y,
            a.w * b.y - a.x * b.z + a.y * b.w + a.z * b.x,
            a.w * b.z + a.x * b.y - a.y * b.x + a.z * b.w};
    }

    inline QuatLike MakeRotationZ(float yaw)
    {
        const float half = yaw * 0.5f;
        return QuatLike{std::cos(half), 0.0f, 0.0f, std::sin(half)};
    }

    inline QuatLike MakeRotationX(float pitch)
    {
        const float half = pitch * 0.5f;
        return QuatLike{std::cos(half), std::sin(half), 0.0f, 0.0f};
    }

    inline QuatLike MakeUprightPlayerBodyQuat(const QuatLike& rawQ)
    {
        if (!IsFiniteQuat(rawQ))
            return QuatLike{};

        const Vec3Like f = GetForwardColumn(rawQ);
        const float horizSq = f.x * f.x + f.y * f.y;
        if (!std::isfinite(horizSq) || horizSq < 1e-6f)
        {
            const Vec3Like r = GetRightColumn(rawQ);
            const float rHorizSq = r.x * r.x + r.y * r.y;
            if (!std::isfinite(rHorizSq) || rHorizSq < 1e-6f)
                return QuatLike{};
            const float yawFromRight = std::atan2(r.y, r.x);
            return NormalizeOrIdentity(MakeRotationZ(yawFromRight));
        }

        const float yaw = std::atan2(-f.x, f.y);
        return NormalizeOrIdentity(MakeRotationZ(yaw));
    }

    inline QuatLike MakeRollFreeViewQuat(const QuatLike& rawQ)
    {
        if (!IsFiniteQuat(rawQ))
            return QuatLike{};

        const QuatLike q = NormalizeOrIdentity(rawQ);
        const Vec3Like fRaw = GetForwardColumn(q);
        const float lenSq = fRaw.x * fRaw.x + fRaw.y * fRaw.y + fRaw.z * fRaw.z;
        if (!std::isfinite(lenSq) || lenSq < 1e-6f)
            return QuatLike{};

        const float invLen = 1.0f / std::sqrt(lenSq);
        const Vec3Like f{fRaw.x * invLen, fRaw.y * invLen, fRaw.z * invLen};
        const float horiz = std::hypot(f.x, f.y);

        float yaw = 0.0f;
        if (horiz < 1e-4f)
        {
            // Near straight up/down, derive yaw from right axis projected onto XY.
            const Vec3Like r = GetRightColumn(q);
            const float rHoriz = std::hypot(r.x, r.y);
            yaw = (rHoriz >= 1e-4f) ? std::atan2(r.y, r.x) : 0.0f;
        }
        else
        {
            yaw = std::atan2(-f.x, f.y);
        }

        const float pitch = std::clamp(std::atan2(f.z, horiz), -kMaxGroundedPitchRadians, kMaxGroundedPitchRadians);
        return NormalizeOrIdentity(MultiplyQuat(MakeRotationZ(yaw), MakeRotationX(pitch)));
    }

    inline bool HasUnwantedCameraRoll(const QuatLike& rawQ, float threshold = kDefaultCameraRollThreshold)
    {
        if (!IsFiniteQuat(rawQ))
            return true;

        const float lenSq = rawQ.w * rawQ.w + rawQ.x * rawQ.x + rawQ.y * rawQ.y + rawQ.z * rawQ.z;
        if (!std::isfinite(lenSq) || lenSq < 1e-8f)
            return true;

        const Vec3Like right = GetRightColumn(rawQ);
        return !std::isfinite(right.z) || std::fabs(right.z) > threshold;
    }

    // Matches EArkPlayerMovementStateId values from ArkEnums.h:
    // ground=1, jump=4, fall=5, slide=11
    // Matches ArkPlayerCamera::Mode::playerControl = 0.
    inline bool ShouldEnforceGroundedRollFreeCamera(
        bool zeroG,
        bool downed,
        int movementStateId,
        int cameraMode)
    {
        if (zeroG || downed)
            return false;
        if (cameraMode != 0)
            return false;

        switch (movementStateId)
        {
        case 1:  // ground
        case 4:  // jump
        case 5:  // fall
        case 11: // slide
            return true;
        default:
            return false;
        }
    }
} // namespace CoopPlayerOrientationPolicy
