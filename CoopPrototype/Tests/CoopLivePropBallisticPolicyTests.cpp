#include "../Src/CoopLivePropBallisticPolicy.h"

#include <cassert>
#include <cmath>
#include <iostream>

namespace
{
using namespace CoopLivePropBallisticPolicy;

struct Snapshot
{
    Vec3Like pos;
    Vec3Like vel;
    float recvTime = 0.0f;
};

void TestParabolicFlight(float sendInterval, const char* label)
{
    constexpr float g = -9.81f;
    constexpr float dt = 1.0f / 60.0f;
    constexpr float latency = 0.020f;
    constexpr float totalTime = 1.2f;

    const Vec3Like p0{ 0.0f, 0.0f, 1.5f };
    const Vec3Like v0{ 8.0f, 0.0f, 5.0f };

    auto truePos = [&](float t) -> Vec3Like {
        return { p0.x + v0.x * t, p0.y + v0.y * t, p0.z + v0.z * t + 0.5f * g * t * t };
    };
    auto trueVel = [&](float t) -> Vec3Like {
        return { v0.x, v0.y, v0.z + g * t };
    };

    Vec3Like clientPos = truePos(latency);
    Vec3Like clientVel = trueVel(latency);
    Vec3Like lastSnapVel = v0;
    Vec3Like estAccel{ 0.0f, 0.0f, 0.0f };
    bool hasPrevSnap = true;
    float lastSnapRecv = latency;
    Snapshot snap{ p0, v0, latency };

    float nextSendTime = sendInterval;
    float prevX = clientPos.x;
    float maxErr = 0.0f;
    int backwardJumps = 0;

    for (float t = latency + dt; t <= totalTime + 1e-5f; t += dt)
    {
        // Local physics integration for one frame.
        clientVel.z += g * dt;
        clientPos = Add(clientPos, Scale(clientVel, dt));

        // Host snapshot arrives after latency.
        if (t >= nextSendTime + latency)
        {
            const float sampleT = nextSendTime;
            const Vec3Like pv = trueVel(sampleT);
            const Vec3Like pp = truePos(sampleT);
            if (hasPrevSnap)
                estAccel = EstimateFlightAcceleration(lastSnapVel, pv, t - lastSnapRecv);
            lastSnapVel = pv;
            lastSnapRecv = t;
            snap = { pp, pv, t };
            nextSendTime += sendInterval;
        }

        const BallisticStepInput input{
            snap.pos,
            snap.vel,
            estAccel,
            t - snap.recvTime,
            latency,
            dt,
            clientPos,
            clientVel
        };
        const BallisticStepOutput out = ComputeDampedBallisticStep(input);
        if (out.applyPositionBlend)
            clientPos = out.nextPos;
        clientVel = out.nextVel;

        if (clientPos.x < prevX - 1e-4f)
            ++backwardJumps;
        prevX = clientPos.x;

        const float err = Length(Sub(clientPos, truePos(t)));
        if (err > maxErr)
            maxErr = err;
    }

    std::cout << label << " maxErr=" << maxErr << " backwardJumps=" << backwardJumps << "\n";
    assert(backwardJumps == 0);
    assert(maxErr < 0.14f);
}

void TestZeroGFlight()
{
    constexpr float dt = 1.0f / 60.0f;
    constexpr float latency = 0.020f;
    constexpr float sendInterval = 0.050f;
    const Vec3Like p0{ 1.0f, 2.0f, 3.0f };
    const Vec3Like v0{ 6.0f, -2.0f, 1.0f };

    Vec3Like clientPos = Add(p0, Scale(v0, latency));
    Vec3Like clientVel = v0;
    Vec3Like estAccel{ 0.0f, 0.0f, 0.0f };
    Snapshot snap{ p0, v0, latency };
    float nextSendTime = sendInterval;
    float maxErr = 0.0f;

    for (float t = latency + dt; t <= 1.0f + 1e-5f; t += dt)
    {
        clientPos = Add(clientPos, Scale(clientVel, dt));
        if (t >= nextSendTime + latency)
        {
            estAccel = EstimateFlightAcceleration(snap.vel, v0, t - snap.recvTime);
            snap = { Add(p0, Scale(v0, nextSendTime)), v0, t };
            nextSendTime += sendInterval;
        }
        const auto out = ComputeDampedBallisticStep({
            snap.pos, snap.vel, estAccel, t - snap.recvTime, latency, dt, clientPos, clientVel
        });
        if (out.applyPositionBlend)
            clientPos = out.nextPos;
        clientVel = out.nextVel;
        const float err = Length(Sub(clientPos, Add(p0, Scale(v0, t))));
        if (err > maxErr)
            maxErr = err;
    }

    std::cout << "ZeroG maxErr=" << maxErr << "\n";
    assert(std::fabs(estAccel.z) < 1e-4f);
    assert(maxErr < 0.10f);
}

void TestBounceGuard()
{
    const Vec3Like prev{ 4.0f, 0.0f, -6.0f };
    const Vec3Like bounced{ 3.5f, 0.0f, 4.0f };
    const Vec3Like accel = EstimateFlightAcceleration(prev, bounced, 0.033f);
    assert(accel.x == 0.0f && accel.y == 0.0f && accel.z == 0.0f);

    const Vec3Like impulseJump{ 4.0f, 0.0f, -1.0f };
    const Vec3Like accel2 = EstimateFlightAcceleration(prev, impulseJump, 0.033f);
    assert(accel2.x == 0.0f && accel2.y == 0.0f && accel2.z == 0.0f);
}

void TestLargeDivergenceConvergence()
{
    constexpr float dt = 1.0f / 60.0f;
    const Vec3Like targetVel{ 2.0f, 0.0f, 0.0f };
    Vec3Like targetPos{ 2.5f, 0.0f, 0.0f };
    Vec3Like clientPos{ 0.0f, 0.0f, 0.0f };
    Vec3Like clientVel{ 2.0f, 0.0f, 0.0f };

    float prevErr = 2.5f;
    for (int i = 0; i < 60; ++i)
    {
        targetPos = Add(targetPos, Scale(targetVel, dt));
        clientPos = Add(clientPos, Scale(clientVel, dt));
        const auto out = ComputeDampedBallisticStep({
            targetPos, targetVel, { 0.0f, 0.0f, 0.0f }, 0.0f, 0.0f, dt, clientPos, clientVel
        });
        if (out.applyPositionBlend)
            clientPos = out.nextPos;
        clientVel = out.nextVel;
        const float err = Length(Sub(targetPos, clientPos));
        assert(err <= prevErr + 0.02f);
        prevErr = err;
    }
    std::cout << "Divergence finalErr=" << prevErr << "\n";
    assert(prevErr < 0.25f);
}
} // namespace

int main()
{
    TestParabolicFlight(0.033f, "Parabolic30Hz");
    TestParabolicFlight(0.075f, "Parabolic13Hz");
    TestZeroGFlight();
    TestBounceGuard();
    TestLargeDivergenceConvergence();
    std::cout << "PASS CoopLivePropBallisticPolicyTests\n";
    return 0;
}
