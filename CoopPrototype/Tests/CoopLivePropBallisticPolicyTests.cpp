#include "../Src/CoopLivePropInterpBuffer.h"

#include <cassert>
#include <cmath>
#include <iostream>

namespace
{
using namespace CoopLivePropInterpBuffer;

float QuatAngleDiff(const QuatLike& a, const QuatLike& b)
{
    const QuatLike na = NormalizeQuat(a);
    const QuatLike nb = NormalizeQuat(b);
    const float dot = std::min(1.0f, std::fabs(na.w * nb.w + na.x * nb.x + na.y * nb.y + na.z * nb.z));
    return 2.0f * std::acos(dot);
}

void TestParabolicThrow(float sendInterval, float fps, const char* label)
{
    constexpr float g = -9.81f;
    const float frameDt = 1.0f / fps;
    constexpr float totalTime = 1.2f;
    const Vec3Like p0{ 0.0f, 0.0f, 1.5f };
    const Vec3Like v0{ 8.0f, 1.0f, 5.0f };

    auto truePos = [&](float t) -> Vec3Like {
        return { p0.x + v0.x * t, p0.y + v0.y * t, p0.z + v0.z * t + 0.5f * g * t * t };
    };
    auto trueVel = [&](float t) -> Vec3Like {
        return { v0.x, v0.y, v0.z + g * t };
    };

    InterpBuffer buf;
    InterpSmoothnessStats stats;

    float nextSend = 0.0f;
    int pktIdx = 0;
    float maxErr = 0.0f;
    bool settled = false;

    for (float t = 0.0f; t <= totalTime + 0.20f; t += frameDt)
    {
        // Deterministic ±8ms network jitter.
        const float jitter = ((pktIdx % 3) - 1) * 0.008f;
        if (t <= totalTime && t >= nextSend + std::max(0.0f, jitter))
        {
            const float sampleT = std::min(totalTime, nextSend);
            InterpSnapshot s;
            s.recvTime = t;
            s.pos = truePos(sampleT);
            s.vel = trueVel(sampleT);
            s.rot = { 1.0f, 0.0f, 0.0f, 0.0f };
            s.active = sampleT < totalTime;
            s.carried = false;
            // For test consistency, evaluate error against delayed timeline matching recvTime - delay.
            s.pos = truePos(t);
            s.vel = trueVel(t);
            buf.PushSnapshot(s, p0, { 1.0f, 0.0f, 0.0f, 0.0f }, { 1.0f, 1.0f, 1.0f }, v0);
            nextSend += sendInterval;
            ++pktIdx;
        }
        else if (t > totalTime && !buf.Empty() && buf.Latest().active)
        {
            InterpSnapshot s;
            s.recvTime = t;
            s.pos = truePos(totalTime);
            s.vel = { 0.0f, 0.0f, 0.0f };
            s.rot = { 1.0f, 0.0f, 0.0f, 0.0f };
            s.active = false;
            s.carried = false;
            buf.PushSnapshot(s, s.pos, s.rot, s.scale, s.vel);
        }

        const auto eval = buf.AdvanceAndEvaluate(frameDt);
        if (!eval.valid)
            continue;
        stats.RecordFrame(eval, frameDt);
        if (eval.settledNow)
        {
            settled = true;
            const float endErr = Length(Sub(eval.pos, truePos(totalTime)));
            assert(endErr < 1e-5f);
            break;
        }
        if (t > 0.10f && t < totalTime - 0.05f && !eval.extrapolated)
        {
            const Vec3Like ref = truePos(std::clamp(buf.RenderTime(), 0.0f, totalTime));
            const float err = Length(Sub(eval.pos, ref));
            if (err > maxErr)
                maxErr = err;
        }
    }

    std::cout << label
        << " maxErr=" << maxErr
        << " frames=" << stats.interpFrames
        << " freeze=" << stats.freezeFrames
        << " back=" << stats.backwardSteps
        << " maxRatio=" << stats.maxStepRatio << "\n";
    assert(settled);
    assert(stats.interpFrames > 30);
    assert(stats.freezeFrames == 0);
    assert(stats.backwardSteps == 0);
    assert(maxErr < 0.025f);
    assert(stats.maxStepRatio < 1.45f);
}

void TestWallBounceNoPenetration()
{
    constexpr float frameDt = 1.0f / 144.0f;
    InterpBuffer buf;
    InterpSmoothnessStats stats;

    // Approach wall at x=4.0m, bounce cleanly back to x=2.8m.
    const InterpSnapshot snaps[] = {
        { 0.000f, { 3.60f, 0.0f, 1.0f }, { 1, 0, 0, 0 }, { 1, 1, 1 }, {  8.0f, 0.0f, 0.0f }, {}, false, true },
        { 0.025f, { 3.80f, 0.0f, 1.0f }, { 1, 0, 0, 0 }, { 1, 1, 1 }, {  8.0f, 0.0f, 0.0f }, {}, false, true },
        { 0.050f, { 4.00f, 0.0f, 1.0f }, { 1, 0, 0, 0 }, { 1, 1, 1 }, { -6.0f, 0.0f, 0.0f }, {}, false, true },
        { 0.075f, { 3.85f, 0.0f, 1.0f }, { 1, 0, 0, 0 }, { 1, 1, 1 }, { -6.0f, 0.0f, 0.0f }, {}, false, true },
        { 0.100f, { 3.70f, 0.0f, 1.0f }, { 1, 0, 0, 0 }, { 1, 1, 1 }, { -6.0f, 0.0f, 0.0f }, {}, false, true },
        { 0.125f, { 3.55f, 0.0f, 1.0f }, { 1, 0, 0, 0 }, { 1, 1, 1 }, {  0.0f, 0.0f, 0.0f }, {}, false, false },
    };

    size_t nextIdx = 0;
    float maxX = 0.0f;
    for (float t = 0.0f; t <= 0.30f; t += frameDt)
    {
        while (nextIdx < sizeof(snaps) / sizeof(snaps[0]) && t >= snaps[nextIdx].recvTime)
        {
            buf.PushSnapshot(snaps[nextIdx], snaps[0].pos, snaps[0].rot, snaps[0].scale, snaps[0].vel);
            ++nextIdx;
        }
        const auto eval = buf.AdvanceAndEvaluate(frameDt);
        if (!eval.valid)
            continue;
        stats.RecordFrame(eval, frameDt);
        if (eval.pos.x > maxX)
            maxX = eval.pos.x;
        if (eval.settledNow)
            break;
    }

    std::cout << "WallBounce maxX=" << maxX << " freeze=" << stats.freezeFrames << "\n";
    assert(maxX <= 4.001f);
    assert(stats.freezeFrames == 0);
}

void TestCarriedRotationSmoothness()
{
    constexpr float frameDt = 1.0f / 144.0f;
    constexpr float sendInterval = 0.025f;
    InterpBuffer buf;
    InterpSmoothnessStats stats;

    float nextSend = 0.0f;
    bool hasPrevRot = false;
    QuatLike prevRot{};
    float maxAngStep = 0.0f;

    for (float t = 0.0f; t <= 1.0f; t += frameDt)
    {
        if (t >= nextSend)
        {
            const float angle = t * 6.2831853f; // full 360 degree turn (crosses quat sign boundary!)
            InterpSnapshot s;
            s.recvTime = t;
            s.pos = { std::cos(angle) * 1.5f, std::sin(angle) * 1.5f, 1.2f };
            s.rot = { std::cos(angle * 0.5f), 0.0f, 0.0f, std::sin(angle * 0.5f) };
            // Deliberately flip sign past 180 deg to test shortest-arc slerp.
            if (angle > 3.14159f)
                s.rot = { -s.rot.w, -s.rot.x, -s.rot.y, -s.rot.z };
            s.active = true;
            s.carried = true;
            buf.PushSnapshot(s, s.pos, s.rot, s.scale, s.vel);
            nextSend += sendInterval;
        }
        const auto eval = buf.AdvanceAndEvaluate(frameDt);
        if (!eval.valid)
            continue;
        stats.RecordFrame(eval, frameDt);
        if (hasPrevRot && !eval.extrapolated)
        {
            const float angStep = QuatAngleDiff(prevRot, eval.rot);
            if (angStep > maxAngStep)
                maxAngStep = angStep;
        }
        prevRot = eval.rot;
        hasPrevRot = true;
    }

    std::cout << "Carried360 maxAngStep=" << maxAngStep << " freeze=" << stats.freezeFrames << "\n";
    assert(maxAngStep < 0.06f);
    assert(stats.freezeFrames == 0);
}

void TestPacketGapExtrapolationBounded()
{
    constexpr float frameDt = 1.0f / 60.0f;
    InterpBuffer buf;
    buf.PushSnapshot(
        { 0.00f, { 0.0f, 0.0f, 1.0f }, { 1, 0, 0, 0 }, { 1, 1, 1 }, { 5.0f, 0.0f, 0.0f }, {}, false, true },
        { 0.0f, 0.0f, 1.0f }, { 1, 0, 0, 0 }, { 1, 1, 1 }, { 5.0f, 0.0f, 0.0f });
    buf.PushSnapshot(
        { 0.025f, { 0.125f, 0.0f, 1.0f }, { 1, 0, 0, 0 }, { 1, 1, 1 }, { 5.0f, 0.0f, 0.0f }, {}, false, true },
        { 0.0f, 0.0f, 1.0f }, { 1, 0, 0, 0 }, { 1, 1, 1 }, { 5.0f, 0.0f, 0.0f });

    float maxExtrapX = 0.0f;
    for (int i = 0; i < 20; ++i)
    {
        const auto eval = buf.AdvanceAndEvaluate(frameDt);
        assert(eval.valid);
        if (eval.extrapolated && eval.pos.x > maxExtrapX)
            maxExtrapX = eval.pos.x;
    }
    // Max allowed extrapolation: 0.125 + 5.0 * (0.035 * 0.5) = 0.2125m
    std::cout << "PacketGap maxExtrapX=" << maxExtrapX << "\n";
    assert(maxExtrapX <= 0.215f);
}

void TestGrazingBounceAndSlowNoDrift()
{
    constexpr float frameDt = 1.0f / 144.0f;
    InterpBuffer buf;
    // Grazing/perpendicular velocities after landing must fall back to linear
    // lerp rather than bulging upward against gravity, and slow landed
    // snapshots (< 0.25 m/s) must never extrapolate past the landing pose.
    buf.PushSnapshot(
        { 0.000f, { 1.00f, 0.0f, 0.50f }, { 1, 0, 0, 0 }, { 1, 1, 1 }, { 0.10f, 0.0f, 4.0f }, {}, false, true },
        { 1.00f, 0.0f, 0.50f }, { 1, 0, 0, 0 }, { 1, 1, 1 }, { 0.10f, 0.0f, 4.0f });
    buf.PushSnapshot(
        { 0.033f, { 1.04f, 0.0f, 0.50f }, { 1, 0, 0, 0 }, { 1, 1, 1 }, { 0.10f, 0.0f, 4.0f }, {}, false, true },
        { 1.00f, 0.0f, 0.50f }, { 1, 0, 0, 0 }, { 1, 1, 1 }, { 0.10f, 0.0f, 4.0f });
    buf.PushSnapshot(
        { 0.066f, { 1.05f, 0.0f, 0.50f }, { 1, 0, 0, 0 }, { 1, 1, 1 }, { 0.15f, 0.0f, 0.0f }, {}, false, true },
        { 1.00f, 0.0f, 0.50f }, { 1, 0, 0, 0 }, { 1, 1, 1 }, { 0.10f, 0.0f, 4.0f });

    float maxZ = 0.0f;
    float maxX = 0.0f;
    for (int i = 0; i < 40; ++i)
    {
        const auto eval = buf.AdvanceAndEvaluate(frameDt);
        if (!eval.valid)
            continue;
        if (eval.pos.z > maxZ)
            maxZ = eval.pos.z;
        if (eval.pos.x > maxX)
            maxX = eval.pos.x;
    }
    std::cout << "GrazingSlow maxZ=" << maxZ << " maxX=" << maxX << "\n";
    assert(maxZ <= 0.501f);
    assert(maxX <= 1.051f);
}
} // namespace

int main()
{
    TestParabolicThrow(0.025f, 60.0f, "Parabolic40Hz_60fps");
    TestParabolicThrow(0.025f, 144.0f, "Parabolic40Hz_144fps");
    TestParabolicThrow(0.033f, 60.0f, "Parabolic30Hz_60fps");
    TestParabolicThrow(0.033f, 144.0f, "Parabolic30Hz_144fps");
    TestWallBounceNoPenetration();
    TestCarriedRotationSmoothness();
    TestPacketGapExtrapolationBounded();
    TestGrazingBounceAndSlowNoDrift();
    std::cout << "PASS CoopLivePropBallisticPolicyTests (Hermite InterpBuffer)\n";
    return 0;
}
