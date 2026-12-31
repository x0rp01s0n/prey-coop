#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>

namespace CoopLivePropInterpBuffer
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

inline Vec3Like ClampLength(const Vec3Like& v, float maxLength)
{
    const float lenSq = LengthSq(v);
    if (!std::isfinite(lenSq) || lenSq <= maxLength * maxLength || lenSq <= 1e-12f)
        return v;
    const float scale = maxLength / std::sqrt(lenSq);
    return Scale(v, scale);
}

inline QuatLike NormalizeQuat(const QuatLike& q)
{
    const float lenSq = q.w * q.w + q.x * q.x + q.y * q.y + q.z * q.z;
    if (!std::isfinite(lenSq) || lenSq <= 1e-12f)
        return { 1.0f, 0.0f, 0.0f, 0.0f };
    const float invLen = 1.0f / std::sqrt(lenSq);
    return { q.w * invLen, q.x * invLen, q.y * invLen, q.z * invLen };
}

inline QuatLike SlerpQuat(const QuatLike& qa, const QuatLike& qb, float t)
{
    const QuatLike a = NormalizeQuat(qa);
    QuatLike b = NormalizeQuat(qb);
    float dot = a.w * b.w + a.x * b.x + a.y * b.y + a.z * b.z;
    if (dot < 0.0f)
    {
        dot = -dot;
        b = { -b.w, -b.x, -b.y, -b.z };
    }
    const float u = std::clamp(t, 0.0f, 1.0f);
    if (dot > 0.9995f)
    {
        return NormalizeQuat({
            a.w + (b.w - a.w) * u,
            a.x + (b.x - a.x) * u,
            a.y + (b.y - a.y) * u,
            a.z + (b.z - a.z) * u
        });
    }
    const float theta0 = std::acos(std::clamp(dot, -1.0f, 1.0f));
    const float sinTheta0 = std::sin(theta0);
    if (std::fabs(sinTheta0) <= 1e-6f)
        return a;
    const float theta = theta0 * u;
    const float s0 = std::sin(theta0 - theta) / sinTheta0;
    const float s1 = std::sin(theta) / sinTheta0;
    return NormalizeQuat({
        a.w * s0 + b.w * s1,
        a.x * s0 + b.x * s1,
        a.y * s0 + b.y * s1,
        a.z * s0 + b.z * s1
    });
}

struct InterpSnapshot
{
    float recvTime = -1000.0f;
    Vec3Like pos;
    QuatLike rot;
    Vec3Like scale{ 1.0f, 1.0f, 1.0f };
    Vec3Like vel;
    Vec3Like angVel;
    bool carried = false;
    bool active = false;
};

struct InterpEvalResult
{
    bool valid = false;
    bool settledNow = false;
    bool carried = false;
    bool extrapolated = false;
    Vec3Like pos;
    QuatLike rot;
    Vec3Like scale{ 1.0f, 1.0f, 1.0f };
    Vec3Like segChord;
    float expectedStepLen = 0.0f;
};

struct InterpSmoothnessStats
{
    uint32_t interpFrames = 0;
    uint32_t freezeFrames = 0;
    uint32_t backwardSteps = 0;
    float maxStepRatio = 0.0f;
    bool hasPrevPos = false;
    Vec3Like prevPos;

    void Reset()
    {
        interpFrames = 0;
        freezeFrames = 0;
        backwardSteps = 0;
        maxStepRatio = 0.0f;
        hasPrevPos = false;
        prevPos = {};
    }

    void RecordFrame(const InterpEvalResult& eval, float /*frameDt*/)
    {
        if (!eval.valid || eval.settledNow)
            return;
        if (hasPrevPos)
        {
            const Vec3Like step = Sub(eval.pos, prevPos);
            const float stepLen = Length(step);
            ++interpFrames;
            if (eval.expectedStepLen > 0.005f && !eval.extrapolated)
            {
                if (stepLen < 0.0001f)
                    ++freezeFrames;
                const float ratio = stepLen / eval.expectedStepLen;
                if (std::isfinite(ratio) && ratio > maxStepRatio)
                    maxStepRatio = ratio;
                const float chordLen = Length(eval.segChord);
                if (chordLen > 0.01f && Dot(step, eval.segChord) < -0.002f * chordLen)
                    ++backwardSteps;
            }
        }
        prevPos = eval.pos;
        hasPrevPos = true;
    }
};

class InterpBuffer
{
public:
    static constexpr size_t kCapacity = 12;
    static constexpr float kInterpDelaySeconds = 0.065f;
    static constexpr float kMaxExtrapSeconds = 0.035f;
    static constexpr float kStreamResetGapSeconds = 0.35f;

    void Clear()
    {
        m_count = 0;
        m_renderTime = 0.0f;
        m_clockInitialized = false;
    }

    bool Empty() const { return m_count == 0; }
    size_t Count() const { return m_count; }
    bool HasLatest() const { return m_count > 0; }
    const InterpSnapshot& Latest() const { return m_snaps[m_count - 1]; }
    float RenderTime() const { return m_renderTime; }

    void PushSnapshot(
        const InterpSnapshot& snap,
        const Vec3Like& currentPos,
        const QuatLike& currentRot,
        const Vec3Like& currentScale,
        const Vec3Like& currentVel)
    {
        if (m_count == 0 || (snap.recvTime - Latest().recvTime) > kStreamResetGapSeconds)
        {
            Clear();
            InterpSnapshot anchor;
            anchor.recvTime = snap.recvTime - kInterpDelaySeconds;
            anchor.pos = currentPos;
            anchor.rot = NormalizeQuat(currentRot);
            anchor.scale = currentScale;
            anchor.vel = currentVel;
            anchor.angVel = snap.angVel;
            anchor.carried = snap.carried;
            anchor.active = snap.active;
            m_snaps[0] = anchor;
            m_snaps[1] = snap;
            m_snaps[1].rot = NormalizeQuat(snap.rot);
            m_count = 2;
            m_renderTime = anchor.recvTime;
            m_clockInitialized = true;
            return;
        }

        if ((snap.recvTime - Latest().recvTime) < 0.002f)
        {
            m_snaps[m_count - 1] = snap;
            m_snaps[m_count - 1].rot = NormalizeQuat(snap.rot);
            return;
        }

        if (m_count == kCapacity)
        {
            for (size_t i = 1; i < kCapacity; ++i)
                m_snaps[i - 1] = m_snaps[i];
            --m_count;
        }
        m_snaps[m_count] = snap;
        m_snaps[m_count].rot = NormalizeQuat(snap.rot);
        ++m_count;
    }

    InterpEvalResult AdvanceAndEvaluate(float frameDt)
    {
        InterpEvalResult out;
        if (m_count < 2)
            return out;

        const float dt = std::clamp(std::isfinite(frameDt) ? frameDt : 0.016f, 0.001f, 0.050f);
        const InterpSnapshot& latest = Latest();
        const float targetRenderTime = latest.recvTime - kInterpDelaySeconds;
        if (!m_clockInitialized)
        {
            m_renderTime = targetRenderTime;
            m_clockInitialized = true;
        }
        else
        {
            const float skew = targetRenderTime - m_renderTime;
            if (std::fabs(skew) > 0.25f)
            {
                m_renderTime = targetRenderTime;
            }
            else if (!latest.active && !latest.carried)
            {
                // Coast cleanly at exact 1.0x into the final resting pose.
                m_renderTime += dt;
            }
            else
            {
                const float rate = std::clamp(1.0f + skew * 2.0f, 0.92f, 1.08f);
                m_renderTime += dt * rate;
            }
        }

        if (m_renderTime >= latest.recvTime)
        {
            if (!latest.active && !latest.carried)
            {
                out.valid = true;
                out.settledNow = true;
                out.carried = false;
                out.pos = latest.pos;
                out.rot = latest.rot;
                out.scale = latest.scale;
                return out;
            }

            const float ext = std::min(m_renderTime - latest.recvTime, kMaxExtrapSeconds);
            const bool allowVelocityExtrap = LengthSq(latest.vel) >= 0.0625f; // >= 0.25 m/s
            out.valid = true;
            out.settledNow = false;
            out.carried = latest.carried;
            out.extrapolated = true;
            out.pos = allowVelocityExtrap
                ? Add(latest.pos, Scale(latest.vel, ext * 0.5f))
                : latest.pos;
            out.rot = latest.rot;
            out.scale = latest.scale;
            return out;
        }

        if (m_renderTime <= m_snaps[0].recvTime)
        {
            out.valid = true;
            out.carried = m_snaps[0].carried;
            out.pos = m_snaps[0].pos;
            out.rot = m_snaps[0].rot;
            out.scale = m_snaps[0].scale;
            return out;
        }

        size_t segIdx = 0;
        for (size_t i = 0; i + 1 < m_count; ++i)
        {
            if (m_snaps[i].recvTime <= m_renderTime && m_renderTime <= m_snaps[i + 1].recvTime)
            {
                segIdx = i;
                break;
            }
        }

        const InterpSnapshot& s0 = m_snaps[segIdx];
        const InterpSnapshot& s1 = m_snaps[segIdx + 1];
        const float dtSeg = std::max(0.001f, s1.recvTime - s0.recvTime);
        const float u = std::clamp((m_renderTime - s0.recvTime) / dtSeg, 0.0f, 1.0f);

        const Vec3Like chord = Sub(s1.pos, s0.pos);
        const float chordLen = Length(chord);
        const float s0Speed = Length(s0.vel);
        const float s1Speed = Length(s1.vel);
        constexpr float kHermiteMinAlignCos = 0.70f;
        const bool useHermite =
            !s0.carried &&
            !s1.carried &&
            chordLen >= 0.002f &&
            s0Speed > 0.15f &&
            s1Speed > 0.15f &&
            Dot(s0.vel, s1.vel) >= kHermiteMinAlignCos * s0Speed * s1Speed &&
            Dot(s0.vel, chord) >= kHermiteMinAlignCos * s0Speed * chordLen &&
            Dot(s1.vel, chord) >= kHermiteMinAlignCos * s1Speed * chordLen;

        if (useHermite)
        {
            const Vec3Like m0 = ClampLength(Scale(s0.vel, dtSeg), 1.10f * chordLen);
            const Vec3Like m1 = ClampLength(Scale(s1.vel, dtSeg), 1.10f * chordLen);
            const float u2 = u * u;
            const float u3 = u2 * u;
            const float h00 = 2.0f * u3 - 3.0f * u2 + 1.0f;
            const float h10 = u3 - 2.0f * u2 + u;
            const float h01 = -2.0f * u3 + 3.0f * u2;
            const float h11 = u3 - u2;
            out.pos = {
                h00 * s0.pos.x + h10 * m0.x + h01 * s1.pos.x + h11 * m1.x,
                h00 * s0.pos.y + h10 * m0.y + h01 * s1.pos.y + h11 * m1.y,
                h00 * s0.pos.z + h10 * m0.z + h01 * s1.pos.z + h11 * m1.z
            };
        }
        else
        {
            out.pos = Add(s0.pos, Scale(chord, u));
        }

        out.rot = SlerpQuat(s0.rot, s1.rot, u);
        out.scale = Add(s0.scale, Scale(Sub(s1.scale, s0.scale), u));
        out.valid = true;
        out.settledNow = false;
        out.carried = s1.carried;
        out.extrapolated = false;
        out.segChord = chord;
        out.expectedStepLen = (chordLen / dtSeg) * dt;

        // Prune snapshots strictly older than s0 so buffer stays compact.
        if (segIdx > 0)
        {
            const size_t remain = m_count - segIdx;
            for (size_t i = 0; i < remain; ++i)
                m_snaps[i] = m_snaps[segIdx + i];
            m_count = remain;
        }

        return out;
    }

private:
    std::array<InterpSnapshot, kCapacity> m_snaps{};
    size_t m_count = 0;
    float m_renderTime = 0.0f;
    bool m_clockInitialized = false;
};
} // namespace CoopLivePropInterpBuffer
