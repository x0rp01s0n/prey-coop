#include "../Src/CoopLivePropBallisticPolicy.h"

#include <cassert>
#include <cmath>
#include <iostream>

int main()
{
    using namespace CoopLivePropBallisticPolicy;

    // 1. Clean flight 20ms ahead of the lagged Host snapshot: trim wire latency,
    // do NOT yank backward, use gentle velocity alpha.
    {
        const Vec3Like targetVel{ 10.0f, 0.0f, 0.0f };
        const Vec3Like currentVel{ 10.0f, 0.0f, -0.2f };
        const Vec3Like targetPos{ 1.00f, 2.0f, 3.0f };
        const Vec3Like currentPos{ 1.20f, 2.0f, 3.0f }; // 20ms ahead at 10 m/s
        const auto res = ComputeLatencyAwareBallisticCorrection(
            currentPos, targetPos, currentVel, targetVel);
        assert(std::fabs(res.trimmedAheadMeters - 0.20f) < 1e-4f);
        assert(res.effectiveDeltaSq < 0.001f);
        assert(!res.applyPositionMirror);
        assert(std::fabs(res.mirrorAlpha) < 1e-6f);
        assert(std::fabs(res.velocityAlpha - 0.12f) < 1e-6f);
    }

    // 2. Lateral / off-arc drift (0.35m perpendicular): gently mirror back onto arc
    // without pulling backward along the throw axis.
    {
        const Vec3Like targetVel{ 10.0f, 0.0f, 0.0f };
        const Vec3Like currentVel{ 10.0f, 0.0f, 0.0f };
        const Vec3Like targetPos{ 1.00f, 2.00f, 3.0f };
        const Vec3Like currentPos{ 1.20f, 2.35f, 3.0f };
        const auto res = ComputeLatencyAwareBallisticCorrection(
            currentPos, targetPos, currentVel, targetVel);
        assert(std::fabs(res.trimmedAheadMeters - 0.20f) < 1e-4f);
        assert(std::fabs(res.effectiveDelta.x) < 1e-4f);
        assert(std::fabs(res.effectiveDelta.y - (-0.35f)) < 1e-4f);
        assert(res.applyPositionMirror);
        assert(std::fabs(res.mirrorAlpha - 0.22f) < 1e-6f);
        assert(std::fabs(res.velocityAlpha - 0.25f) < 1e-6f);
    }

    // 3. Wall bounce (velocity reversed): disable lead immediately so we converge
    // straight to the authoritative rebounding position instead of into the wall.
    {
        const Vec3Like targetVel{ -4.0f, 0.0f, 0.0f };
        const Vec3Like currentVel{ 4.0f, 0.0f, 0.0f };
        const Vec3Like targetPos{ 5.0f, 0.0f, 1.0f };
        const Vec3Like currentPos{ 5.3f, 0.0f, 1.0f };
        const auto res = ComputeLatencyAwareBallisticCorrection(
            currentPos, targetPos, currentVel, targetVel);
        assert(res.trimmedAheadMeters == 0.0f);
        assert(std::fabs(res.effectiveTargetPos.x - 5.0f) < 1e-6f);
        assert(res.applyPositionMirror);
        assert(std::fabs(res.mirrorAlpha - 0.22f) < 1e-6f);
    }

    // 4. Slow / settling prop (< 0.5 m/s): no forward lead.
    {
        const auto res = ComputeLatencyAwareBallisticCorrection(
            { 1.15f, 0.0f, 0.0f }, { 1.0f, 0.0f, 0.0f },
            { 0.3f, 0.0f, 0.0f }, { 0.3f, 0.0f, 0.0f });
        assert(res.trimmedAheadMeters == 0.0f);
        assert(!res.applyPositionMirror);
    }

    // 5. Large divergence (>= 2.0m): strong convergence mirror + velocity alpha.
    {
        const auto res = ComputeLatencyAwareBallisticCorrection(
            { 3.5f, 0.0f, 0.0f }, { 1.0f, 0.0f, 0.0f },
            { 2.0f, 0.0f, 0.0f }, { 2.0f, 0.0f, 0.0f });
        assert(res.applyPositionMirror);
        assert(std::fabs(res.mirrorAlpha - 0.68f) < 1e-6f);
        assert(std::fabs(res.velocityAlpha - 0.70f) < 1e-6f);
    }

    // 6. Launch snap policy.
    // Client handoff within 1.5m (deltaSq <= 2.25) -> never snap backward.
    assert(!ShouldTriggerBallisticLaunchSnap(true, false, false, true, true, true, 0.2f, 0.30f));
    // Client handoff with huge divergence -> allow snap.
    assert(ShouldTriggerBallisticLaunchSnap(true, false, false, true, true, true, 0.2f, 4.0f));
    // Continuation packet carrying latched Impulse flag (small vel jump) -> no mid-flight snap.
    assert(!ShouldTriggerBallisticLaunchSnap(true, true, true, true, true, false, 1.0f, 0.25f));
    // Fresh kick/explosion mid-flight (>= 3 m/s jump -> velJumpSq >= 9.0) -> snap.
    assert(ShouldTriggerBallisticLaunchSnap(true, true, true, true, true, false, 16.0f, 0.25f));
    // First packet ever / starting ballistic -> snap.
    assert(ShouldTriggerBallisticLaunchSnap(false, false, false, true, true, false, 0.0f, 0.1f));
    assert(ShouldTriggerBallisticLaunchSnap(true, false, false, false, true, false, 0.0f, 0.1f));
    // Launch velocity not yet applied -> snap.
    assert(ShouldTriggerBallisticLaunchSnap(true, true, false, false, true, false, 0.0f, 0.1f));

    std::cout << "PASS CoopLivePropBallisticPolicyTests\n";
    return 0;
}
