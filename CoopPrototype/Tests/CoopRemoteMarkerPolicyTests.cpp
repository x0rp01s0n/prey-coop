#include "CoopRemoteMarkerPolicy.h"
#include "Coop3dNametagRaster.h"
#include "CoopPreyUiIcons.h"

#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <iostream>
#include <limits>
#include <vector>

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

    // 11. True 3D world-space billboard constants & alpha
    assert(Approx(ResolveWorldBillboardHeightMeters(true, false, false), kWorldDownedHeightMeters));
    assert(Approx(ResolveWorldBillboardHeightMeters(false, true, false), kWorldCrawlHeightMeters));
    assert(Approx(ResolveWorldBillboardHeightMeters(false, false, true), kWorldCrouchHeightMeters));
    assert(Approx(ResolveWorldBillboardHeightMeters(false, false, false), kWorldStandingHeightMeters));
    assert(Approx(ComputeWorldBillboardAlpha(0.2f, false), 0.0f));
    assert(ComputeWorldBillboardAlpha(0.7f, false) > 0.4f && ComputeWorldBillboardAlpha(0.7f, false) < 0.7f);
    assert(Approx(ComputeWorldBillboardAlpha(5.0f, false), 1.0f));
    assert(ComputeWorldBillboardAlpha(27.0f, false) > 0.4f && ComputeWorldBillboardAlpha(27.0f, false) < 0.6f);
    assert(Approx(ComputeWorldBillboardAlpha(35.0f, false), 0.0f));
    assert(ComputeWorldBillboardAlpha(50.0f, true) >= kDownedMinAlpha);
    assert(Approx(ComputeWorldBillboardAlpha(85.0f, true), 0.0f));

    // 12. CPU 3D nametag texture rasterizer (exact mockup layout & transparent background)
    {
        Coop3dNametagRaster::NametagRasterInput ri;
        ri.name = "0234_00_L234";
        ri.distanceMeters = 8;
        ri.neuromodsUsed = 34;
        ri.showNeuromods = true;
        ri.healthRatio = 0.65f;
        ri.showShield = true;
        ri.shieldRatio = 0.78f;
        ri.showPsi = true;
        ri.psiRatio = 0.42f;
        ri.statusBadgesMask = (1u << 0) | (1u << 1); // Radiation + SuitYellow
        ri.iconSetRevision = 1;

        const uint64_t k1 = Coop3dNametagRaster::BuildNametagContentKey(ri);
        const uint64_t k2 = Coop3dNametagRaster::BuildNametagContentKey(ri);
        assert(k1 == k2);
        ri.distanceMeters = 9;
        assert(Coop3dNametagRaster::BuildNametagContentKey(ri) != k1);
        ri.distanceMeters = 8;
        ri.iconSetRevision = 2;
        assert(Coop3dNametagRaster::BuildNametagContentKey(ri) != k1);
        ri.iconSetRevision = 1;

        std::vector<uint8_t> rgba;
        Coop3dNametagRaster::RasterizeNametagRgba8(ri, nullptr, rgba);
        assert(rgba.size() == static_cast<size_t>(Coop3dNametagRaster::kNametagTexWidth) *
            static_cast<size_t>(Coop3dNametagRaster::kNametagTexHeight) * 4u);

        // Corner pixels must stay fully transparent (borderless floating quad)
        assert(rgba[3] == 0);
        assert(rgba[(Coop3dNametagRaster::kNametagTexWidth - 1) * 4 + 3] == 0);

        // Sample exact bar order: top=health(blue), middle=shield(silver), bottom=psikraft(purple)
        auto sample = [&](int x, int y) -> const uint8_t*
        {
            return &rgba[(static_cast<size_t>(y) * Coop3dNametagRaster::kNametagTexWidth + static_cast<size_t>(x)) * 4u];
        };
        const uint8_t* hpPx = sample(80, 69);     // top bar (blue: b > r)
        const uint8_t* shPx = sample(80, 90);     // middle bar (silver/white: high r,g,b)
        const uint8_t* psPx = sample(80, 110);    // bottom bar (purple: r,b > g)
        assert(hpPx[3] > 200 && hpPx[2] > hpPx[0] + 40);
        assert(shPx[3] > 200 && shPx[0] > 180 && shPx[1] > 180 && shPx[2] > 180);
        assert(psPx[3] > 200 && psPx[0] > psPx[1] + 20 && psPx[2] > psPx[1] + 40);

        // Verify non-empty header text, status badges, and hollow cyan bottom triangle
        int opaqueHeader = 0;
        for (int y = 8; y < 40; ++y)
            for (int x = 16; x < 490; ++x)
                if (sample(x, y)[3] > 150) ++opaqueHeader;
        assert(opaqueHeader > 400);

        int cyanTriPixels = 0;
        for (int y = 126; y < 152; ++y)
            for (int x = 235; x < 277; ++x)
                if (sample(x, y)[3] > 180 && sample(x, y)[2] > 180) ++cyanTriPixels;
        assert(cyanTriPixels > 60);

        // Verify custom IconSet bitmap compositing for both neuromod and status icons
        std::vector<uint8_t> nmBmp(4 * 4 * 4, 255); // solid white 4x4 (tinted cyan in header)
        std::vector<uint8_t> radBmp(4 * 4 * 4, 0);
        for (size_t i = 0; i < 16; ++i)
        {
            radBmp[i * 4 + 0] = 40;
            radBmp[i * 4 + 1] = 240; // distinctive bright green test marker
            radBmp[i * 4 + 2] = 60;
            radBmp[i * 4 + 3] = 255;
        }
        Coop3dNametagRaster::IconSet icons;
        icons.neuromodIcon = { nmBmp.data(), 4, 4 };
        icons.statusIcons[0] = { radBmp.data(), 4, 4 };
        Coop3dNametagRaster::RasterizeNametagRgba8(ri, nullptr, rgba, &icons);
        int greenStatusPixels = 0;
        for (int y = 60; y < 120; ++y)
            for (int x = 400; x < 500; ++x)
                if (sample(x, y)[3] > 200 && sample(x, y)[1] > 200 && sample(x, y)[0] < 80)
                    ++greenStatusPixels;
        assert(greenStatusPixels > 400);

        // Verify 2-row 2x3 wrapping + "+N" overflow pill for 8 active badges (0xFFu)
        ri.statusBadgesMask = 0xFFu;
        Coop3dNametagRaster::RasterizeNametagRgba8(ri, nullptr, rgba, &icons);
        int topRowPx = 0;
        int botRowPx = 0;
        int overflowPillPx = 0;
        for (int y = 61; y < 87; ++y)
            for (int x = 408; x < 496; ++x)
                if (sample(x, y)[3] > 200) ++topRowPx;
        for (int y = 91; y < 117; ++y)
            for (int x = 408; x < 496; ++x)
                if (sample(x, y)[3] > 200) ++botRowPx;
        // Slot 5 (row 1, col 2) contains dark slate overflow pill + white "+3"
        for (int y = 91; y < 117; ++y)
            for (int x = 468; x < 496; ++x)
                if (sample(x, y)[3] > 200 && sample(x, y)[0] > 200 && sample(x, y)[1] > 200 && sample(x, y)[2] > 200)
                    ++overflowPillPx;
        assert(topRowPx > 1200);
        assert(botRowPx > 1200);
        assert(overflowPillPx > 15);

        // 12b. Downed player replaces health/shield/psi bars with prominent skull badge + DOWNED / REVIVE
        {
            Coop3dNametagRaster::NametagRasterInput downedIn = ri;
            downedIn.downed = true;
            downedIn.healthRatio = 1.0f;
            downedIn.shieldRatio = 1.0f;
            downedIn.psiRatio = 1.0f;
            downedIn.reviveFooter = "DOWNED";
            downedIn.reviveProgress = 0.0f;

            std::vector<uint8_t> downedRgba;
            Coop3dNametagRaster::RasterizeNametagRgba8(downedIn, nullptr, downedRgba, &icons);
            auto sampleD = [&](int x, int y) -> const uint8_t*
            {
                return &downedRgba[(static_cast<size_t>(y) * Coop3dNametagRaster::kNametagTexWidth + static_cast<size_t>(x)) * 4u];
            };

            // Left margin outside the centered skull badge must remain transparent (no full-width vital bars)
            int leftMarginPixels = 0;
            for (int y = 58; y < 120; ++y)
                for (int x = 16; x < 34; ++x)
                    if (sampleD(x, y)[3] > 50)
                        ++leftMarginPixels;
            assert(leftMarginPixels == 0);

            // Oversized crimson skull badge + bright bone skull pixels must be present
            int crimsonTilePx = 0;
            int skullBonePx = 0;
            for (int y = 44; y < 134; ++y)
            {
                for (int x = 30; x < 240; ++x)
                {
                    const uint8_t* p = sampleD(x, y);
                    if (p[3] > 200 && p[0] > 140 && p[1] < 80 && p[2] < 80)
                        ++crimsonTilePx;
                    if (p[3] > 200 && p[0] > 230 && p[1] > 230 && p[2] > 230)
                        ++skullBonePx;
                }
            }
            assert(crimsonTilePx > 1400);
            assert(skullBonePx > 1400);
            assert(kWorldDownedBillboardWidthMeters > kWorldBillboardWidthMeters * 1.5f);
            assert(kWorldDownedBillboardHeightMeters > kWorldBillboardHeightMeters * 1.5f);

            // Active reviving state renders amber revive bar + amber skull tile
            downedIn.reviveFooter = "[F] REVIVE 65%";
            downedIn.reviveProgress = 0.65f;
            Coop3dNametagRaster::RasterizeNametagRgba8(downedIn, nullptr, downedRgba, &icons);
            int amberPixels = 0;
            for (int y = 60; y < 135; ++y)
            {
                for (int x = 80; x < 430; ++x)
                {
                    const uint8_t* p = sampleD(x, y);
                    if (p[3] > 200 && p[0] > 200 && p[1] > 140 && p[2] < 110)
                        ++amberPixels;
                }
            }
            assert(amberPixels > 1500);
        }
    }

    // 13. DXT5 DDS decoder & CropToOpaqueBounds unit tests
    {
        std::vector<uint8_t> dds(128 + 16, 0);
        std::memcpy(dds.data(), "DDS ", 4);
        auto writeU32 = [&](size_t off, uint32_t v)
        {
            dds[off + 0] = static_cast<uint8_t>(v & 0xFFu);
            dds[off + 1] = static_cast<uint8_t>((v >> 8) & 0xFFu);
            dds[off + 2] = static_cast<uint8_t>((v >> 16) & 0xFFu);
            dds[off + 3] = static_cast<uint8_t>((v >> 24) & 0xFFu);
        };
        writeU32(4, 124);  // dwSize
        writeU32(12, 4);   // dwHeight
        writeU32(16, 4);   // dwWidth
        writeU32(80, 0x4); // DDPF_FOURCC
        std::memcpy(dds.data() + 84, "DXT5", 4);

        // Alpha block: a0=200, a1=100, indices=0 (a0) everywhere
        dds[128] = 200;
        dds[129] = 100;
        // Color block: c0=0xF800 (red), c1=0x001F (blue), indices=0 (red) everywhere
        dds[136] = 0x00; dds[137] = 0xF8;
        dds[138] = 0x1F; dds[139] = 0x00;

        CoopPreyUiIcons::DecodedRgbaImage img;
        assert(CoopPreyUiIcons::DecodeDdsToRgba8(dds.data(), dds.size(), img));
        assert(img.width == 4 && img.height == 4 && img.rgba.size() == 64);
        assert(img.rgba[0] == 255 && img.rgba[1] == 0 && img.rgba[2] == 0 && img.rgba[3] == 200);

        // CropToOpaqueBounds trims transparent borders
        CoopPreyUiIcons::DecodedRgbaImage padded;
        padded.width = 6;
        padded.height = 6;
        padded.rgba.assign(6 * 6 * 4, 0);
        for (int y = 2; y <= 4; ++y)
            for (int x = 1; x <= 3; ++x)
                padded.rgba[(y * 6 + x) * 4 + 3] = 255;
        CoopPreyUiIcons::DecodedRgbaImage cropped = CoopPreyUiIcons::CropToOpaqueBounds(padded, 8);
        assert(cropped.width == 3 && cropped.height == 3);

        // PreprocessLineArtIconWithOutline thickens thin strokes and bakes a dark outer outline
        CoopPreyUiIcons::DecodedRgbaImage cross;
        cross.width = 7;
        cross.height = 7;
        cross.rgba.assign(7 * 7 * 4, 0);
        for (int i = 0; i < 7; ++i)
        {
            cross.rgba[(3 * 7 + i) * 4 + 0] = 255;
            cross.rgba[(3 * 7 + i) * 4 + 1] = 255;
            cross.rgba[(3 * 7 + i) * 4 + 2] = 255;
            cross.rgba[(3 * 7 + i) * 4 + 3] = 255;
            cross.rgba[(i * 7 + 3) * 4 + 0] = 255;
            cross.rgba[(i * 7 + 3) * 4 + 1] = 255;
            cross.rgba[(i * 7 + 3) * 4 + 2] = 255;
            cross.rgba[(i * 7 + 3) * 4 + 3] = 255;
        }
        CoopPreyUiIcons::DecodedRgbaImage outlined = CoopPreyUiIcons::PreprocessLineArtIconWithOutline(cross);
        assert(outlined.width > cross.width && outlined.height > cross.height);
        // Outer corners stay transparent
        assert(outlined.rgba[3] == 0);
        // Center pixel is bright cyan-white core
        const size_t centerIdx = (static_cast<size_t>(outlined.height / 2) * static_cast<size_t>(outlined.width) +
            static_cast<size_t>(outlined.width / 2)) * 4u;
        assert(outlined.rgba[centerIdx + 3] > 240);
        assert(outlined.rgba[centerIdx + 1] > 200 && outlined.rgba[centerIdx + 2] > 200);
        // Ring outside thickened core has dark opaque outline pixels
        int darkOutlinePx = 0;
        for (size_t i = 0; i < static_cast<size_t>(outlined.width) * static_cast<size_t>(outlined.height); ++i)
        {
            if (outlined.rgba[i * 4 + 3] > 180 &&
                outlined.rgba[i * 4 + 0] < 30 &&
                outlined.rgba[i * 4 + 1] < 30 &&
                outlined.rgba[i * 4 + 2] < 35)
            {
                ++darkOutlinePx;
            }
        }
        assert(darkOutlinePx > 20);
    }

    std::cout << "CoopRemoteMarkerPolicyTests: ALL PASS\n";
    return 0;
}
