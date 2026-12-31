#include "../Src/CoopPlayerOrientationPolicy.h"

#include <cassert>
#include <cmath>
#include <cstdio>
#include <limits>

using namespace CoopPlayerOrientationPolicy;

static float Dot3(const Vec3Like& a, const Vec3Like& b)
{
    return a.x * b.x + a.y * b.y + a.z * b.z;
}

static float QuatNorm(const QuatLike& q)
{
    return std::sqrt(q.w * q.w + q.x * q.x + q.y * q.y + q.z * q.z);
}

static QuatLike MakeRotationY(float roll)
{
    const float half = roll * 0.5f;
    return QuatLike{std::cos(half), 0.0f, std::sin(half), 0.0f};
}

static QuatLike MakeEulerZXY(float yaw, float pitch, float roll)
{
    return NormalizeOrIdentity(
        MultiplyQuat(MultiplyQuat(MakeRotationZ(yaw), MakeRotationX(pitch)), MakeRotationY(roll)));
}

int main()
{
    constexpr float kDegToRad = 3.14159265358979323846f / 180.0f;
    int testedCombos = 0;

    // 1. Sweep arbitrary yaw, pitch, and roll combinations.
    for (int yawDeg = -180; yawDeg <= 180; yawDeg += 45)
    {
        for (int pitchDeg = -70; pitchDeg <= 70; pitchDeg += 35)
        {
            for (int rollDeg = -170; rollDeg <= 170; rollDeg += 34)
            {
                const QuatLike input = MakeEulerZXY(yawDeg * kDegToRad, pitchDeg * kDegToRad, rollDeg * kDegToRad);
                const QuatLike cleanView = MakeRollFreeViewQuat(input);
                const QuatLike uprightBody = MakeUprightPlayerBodyQuat(input);

                assert(IsFiniteQuat(cleanView));
                assert(std::fabs(QuatNorm(cleanView) - 1.0f) < 1e-4f);
                assert(std::fabs(GetRightColumn(cleanView).z) < 1e-4f);
                assert(!HasUnwantedCameraRoll(cleanView));

                const Vec3Like inFwd = GetForwardColumn(input);
                const Vec3Like outFwd = GetForwardColumn(cleanView);
                assert(Dot3(inFwd, outFwd) > 0.9999f);

                assert(IsFiniteQuat(uprightBody));
                assert(std::fabs(QuatNorm(uprightBody) - 1.0f) < 1e-4f);
                assert(std::fabs(GetRightColumn(uprightBody).z) < 1e-4f);
                assert(std::fabs(GetForwardColumn(uprightBody).z) < 1e-4f);
                if (std::fabs(rollDeg) >= 2)
                {
                    assert(HasUnwantedCameraRoll(input));
                }
                ++testedCombos;
            }
        }
    }

    // 2. Extreme vertical look with heavy roll (must never produce NaN or roll).
    for (float pitchDeg : {-89.9f, -89.0f, 89.0f, 89.9f, -90.0f, 90.0f})
    {
        for (float rollDeg : {-90.0f, -30.0f, 30.0f, 135.0f})
        {
            const QuatLike input = MakeEulerZXY(25.0f * kDegToRad, pitchDeg * kDegToRad, rollDeg * kDegToRad);
            const QuatLike cleanView = MakeRollFreeViewQuat(input);
            const QuatLike uprightBody = MakeUprightPlayerBodyQuat(input);
            assert(IsFiniteQuat(cleanView));
            assert(std::fabs(QuatNorm(cleanView) - 1.0f) < 1e-4f);
            assert(std::fabs(GetRightColumn(cleanView).z) < 1e-4f);
            assert(!HasUnwantedCameraRoll(cleanView));
            assert(IsFiniteQuat(uprightBody));
            assert(std::fabs(GetRightColumn(uprightBody).z) < 1e-4f);
        }
    }

    // 3. Degenerate zero / NaN inputs safely return identity.
    const QuatLike zeroQ{0.0f, 0.0f, 0.0f, 0.0f};
    const QuatLike nanQ{std::numeric_limits<float>::quiet_NaN(), 0.0f, 0.0f, 0.0f};
    assert(HasUnwantedCameraRoll(zeroQ));
    assert(HasUnwantedCameraRoll(nanQ));
    assert(std::fabs(MakeRollFreeViewQuat(zeroQ).w - 1.0f) < 1e-6f);
    assert(std::fabs(MakeRollFreeViewQuat(nanQ).w - 1.0f) < 1e-6f);
    assert(std::fabs(MakeUprightPlayerBodyQuat(zeroQ).w - 1.0f) < 1e-6f);
    assert(std::fabs(MakeUprightPlayerBodyQuat(nanQ).w - 1.0f) < 1e-6f);

    // 4. Policy gating across movement states and camera modes.
    assert(ShouldEnforceGroundedRollFreeCamera(false, false, 1, 0));   // ground
    assert(ShouldEnforceGroundedRollFreeCamera(false, false, 4, 0));   // jump
    assert(ShouldEnforceGroundedRollFreeCamera(false, false, 5, 0));   // fall
    assert(ShouldEnforceGroundedRollFreeCamera(false, false, 11, 0));  // slide
    assert(!ShouldEnforceGroundedRollFreeCamera(true, false, 1, 0));   // zeroG
    assert(!ShouldEnforceGroundedRollFreeCamera(false, true, 1, 0));   // downed
    assert(!ShouldEnforceGroundedRollFreeCamera(false, false, 1, 1));  // animation cam
    assert(!ShouldEnforceGroundedRollFreeCamera(false, false, 1, 2));  // custom cam
    assert(!ShouldEnforceGroundedRollFreeCamera(false, false, 9, 0));  // zerog state
    assert(!ShouldEnforceGroundedRollFreeCamera(false, false, 15, 0)); // gravShaftZeroG
    assert(!ShouldEnforceGroundedRollFreeCamera(false, false, 10, 0)); // cinematic
    assert(!ShouldEnforceGroundedRollFreeCamera(false, false, 6, 0));  // climb
    assert(!ShouldEnforceGroundedRollFreeCamera(false, false, 12, 0)); // mimic
    assert(!ShouldEnforceGroundedRollFreeCamera(false, false, 8, 0));  // smoke
    assert(!ShouldEnforceGroundedRollFreeCamera(false, false, 2, 0));  // death

    std::printf("PASS CoopGooAndOrientationTests (%d euler combos + edge cases + policy)\n", testedCombos);
    return 0;
}
