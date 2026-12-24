#include "CoopRemoteMarkerPolicy.h"

#include <cassert>
#include <cmath>
#include <iostream>
#include <limits>

using namespace CoopRemoteMarkerPolicy;

static bool Approx(float a, float b, float eps = 1e-3f)
{
    return std::fabs(a - b) <= eps;
}

int main()
{
    // 1. Vitals quantization & dequantization
    assert(QuantizeVitalTenths(0.0f) == 0u);
    assert(QuantizeVitalTenths(-12.5f) == 0u);
    assert(QuantizeVitalTenths(std::numeric_limits<float>::quiet_NaN()) == 0u);
    assert(QuantizeVitalTenths(std::numeric_limits<float>::infinity()) == 0u);
    assert(QuantizeVitalTenths(100.0f) == 1000u);
    assert(QuantizeVitalTenths(87.64f) == 876u);
    assert(QuantizeVitalTenths(87.66f) == 877u);
    assert(QuantizeVitalTenths(99999.0f) == 65535u);
    assert(Approx(DequantizeVitalTenths(1000u), 100.0f));
    assert(Approx(DequantizeVitalTenths(876u), 87.6f));

    // 2. Equivalence rounding (nearest whole point = 10 tenths)
    assert(QuantizeVitalTenthsForEquivalence(1000u) == 1000u);
    assert(QuantizeVitalTenthsForEquivalence(1004u) == 1000u);
    assert(QuantizeVitalTenthsForEquivalence(1005u) == 1010u);
    assert(QuantizeVitalTenthsForEquivalence(996u) == 1000u);
    assert(QuantizeVitalTenthsForEquivalence(994u) == 990u);
    assert(QuantizeVitalTenthsForEquivalence(65535u) == 65530u);

    // 3. Vital ratio safety & clamping
    assert(Approx(ComputeVitalRatio(50.0f, 100.0f), 0.5f));
    assert(Approx(ComputeVitalRatio(150.0f, 100.0f), 1.0f));
    assert(Approx(ComputeVitalRatio(-5.0f, 100.0f), 0.0f));
    assert(Approx(ComputeVitalRatio(50.0f, 0.0f), 0.0f));
    assert(Approx(ComputeVitalRatio(50.0f, -10.0f), 0.0f));
    assert(Approx(ComputeVitalRatio(std::numeric_limits<float>::quiet_NaN(), 100.0f), 0.0f));
    assert(Approx(ComputeVitalRatio(50.0f, std::numeric_limits<float>::quiet_NaN()), 0.0f));

    // 4. Stance height offsets
    assert(Approx(ResolveRemoteBillboardHeightMeters(true, false, false), 0.92f));
    assert(Approx(ResolveRemoteBillboardHeightMeters(true, true, true), 0.92f));
    assert(Approx(ResolveRemoteBillboardHeightMeters(false, true, false), 1.05f));
    assert(Approx(ResolveRemoteBillboardHeightMeters(false, false, true), 1.38f));
    assert(Approx(ResolveRemoteBillboardHeightMeters(false, false, false), 2.02f));

    // 5. World half-extents and distance fade
    float hw = 0.0f, hh = 0.0f, alpha = 0.0f;
    ComputeRemoteBillboardWorldHalfExtents(3.0f, false, hw, hh, alpha);
    assert(Approx(hw, kBaseHalfWidthMeters));
    assert(Approx(hh, kBaseHalfHeightMeters));
    assert(Approx(alpha, 1.0f));

    float hwClose = 0.0f, hhClose = 0.0f, alphaClose = 0.0f;
    ComputeRemoteBillboardWorldHalfExtents(1.0f, false, hwClose, hhClose, alphaClose);
    assert(hwClose < hw);
    assert(hhClose < hh);
    assert(Approx(alphaClose, 1.0f));

    float hwFar = 0.0f, hhFar = 0.0f, alphaMidFade = 0.0f;
    ComputeRemoteBillboardWorldHalfExtents(26.0f, false, hwFar, hhFar, alphaMidFade);
    assert(hwFar > hw);
    assert(alphaMidFade > 0.4f && alphaMidFade < 0.6f);

    float hwOut = 0.0f, hhOut = 0.0f, alphaOut = 0.0f;
    ComputeRemoteBillboardWorldHalfExtents(35.0f, false, hwOut, hhOut, alphaOut);
    assert(Approx(alphaOut, 0.0f));

    // Downed player stays visible up to 80m
    float hwDown = 0.0f, hhDown = 0.0f, alphaDown = 0.0f;
    ComputeRemoteBillboardWorldHalfExtents(50.0f, true, hwDown, hhDown, alphaDown);
    assert(alphaDown >= kDownedMinAlpha);
    ComputeRemoteBillboardWorldHalfExtents(85.0f, true, hwDown, hhDown, alphaDown);
    assert(Approx(alphaDown, 0.0f));

    // 6. Screen percent to viewport pixel mapping
    float px = 0.0f, py = 0.0f;
    assert(ProjectScreenPercentToViewport(50.0f, 25.0f, 10.0f, 20.0f, 1920.0f, 1080.0f, px, py));
    assert(Approx(px, 10.0f + 960.0f));
    assert(Approx(py, 20.0f + 270.0f));
    assert(!ProjectScreenPercentToViewport(std::numeric_limits<float>::quiet_NaN(), 25.0f, 0.0f, 0.0f, 1920.0f, 1080.0f, px, py));
    assert(!ProjectScreenPercentToViewport(50.0f, 25.0f, 0.0f, 0.0f, 0.0f, 1080.0f, px, py));

    // 7. Screen rect clamping & offscreen rejection
    RemoteBillboardScreenRect rMid = BuildRemoteBillboardScreenRect(
        900.0f, 400.0f, 1040.0f, 400.0f, 1040.0f, 460.0f, 900.0f, 460.0f,
        0.0f, 0.0f, 1920.0f, 1080.0f, 1.0f, 1.0f);
    assert(rMid.valid);
    assert(rMid.width >= 104.0f && rMid.width <= 250.0f);
    assert(rMid.fontSize >= 11.0f && rMid.fontSize <= 19.0f);

    // Clamps small projected quad to min readable width
    RemoteBillboardScreenRect rSmall = BuildRemoteBillboardScreenRect(
        950.0f, 450.0f, 970.0f, 450.0f, 970.0f, 460.0f, 950.0f, 460.0f,
        0.0f, 0.0f, 1920.0f, 1080.0f, 1.0f, 0.8f);
    assert(rSmall.valid);
    assert(Approx(rSmall.width, 104.0f));

    // Clamps huge close quad to max width
    RemoteBillboardScreenRect rHuge = BuildRemoteBillboardScreenRect(
        400.0f, 200.0f, 1400.0f, 200.0f, 1400.0f, 600.0f, 400.0f, 600.0f,
        0.0f, 0.0f, 1920.0f, 1080.0f, 1.0f, 1.0f);
    assert(rHuge.valid);
    assert(Approx(rHuge.width, 250.0f));

    // Offscreen rejection beyond margin
    RemoteBillboardScreenRect rOff = BuildRemoteBillboardScreenRect(
        -500.0f, 400.0f, -350.0f, 400.0f, -350.0f, 460.0f, -500.0f, 460.0f,
        0.0f, 0.0f, 1920.0f, 1080.0f, 1.0f, 1.0f);
    assert(!rOff.valid);

    // 8. Multi-sample 3D occlusion policy
    assert(EvaluateRemoteBillboardVisibility(true, false, false, false));
    assert(EvaluateRemoteBillboardVisibility(false, true, true, false));
    assert(EvaluateRemoteBillboardVisibility(false, true, false, true));
    assert(!EvaluateRemoteBillboardVisibility(false, true, false, false));
    assert(!EvaluateRemoteBillboardVisibility(false, false, true, true));
    assert(!EvaluateRemoteBillboardVisibility(false, false, false, false));

    // 9. Alpha fade smoothing
    float a = 0.0f;
    a = StepRemoteBillboardAlpha(a, 1.0f, 0.05f);
    assert(a > 0.35f && a < 0.75f);
    for (int i = 0; i < 20; ++i)
        a = StepRemoteBillboardAlpha(a, 1.0f, 0.05f);
    assert(Approx(a, 1.0f));
    for (int i = 0; i < 20; ++i)
        a = StepRemoteBillboardAlpha(a, 0.0f, 0.05f);
    assert(Approx(a, 0.0f));

    // 10. Bar visibility & low health helpers
    assert(ShouldShowShieldBar(true, true, 100.0f));
    assert(!ShouldShowShieldBar(false, true, 100.0f));
    assert(!ShouldShowShieldBar(true, false, 100.0f));
    assert(!ShouldShowShieldBar(true, true, 0.0f));

    assert(ShouldShowPsiBar(true, true, 100.0f));
    assert(!ShouldShowPsiBar(false, true, 100.0f));
    assert(!ShouldShowPsiBar(true, false, 100.0f));
    assert(!ShouldShowPsiBar(true, true, 0.0f));

    assert(IsLowHealthRatio(0.24f, false));
    assert(!IsLowHealthRatio(0.26f, false));
    assert(IsLowHealthRatio(1.0f, true));

    std::cout << "CoopRemoteMarkerPolicyTests: ALL PASS\n";
    return 0;
}
