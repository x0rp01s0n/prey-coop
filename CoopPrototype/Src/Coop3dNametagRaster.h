#pragma once

#include "CoopPreyUiIcons.h"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <string>
#include <vector>

namespace Coop3dNametagRaster
{
constexpr int kNametagTexWidth = 512;
constexpr int kNametagTexHeight = 176;

struct IconBitmap
{
    const uint8_t* rgba = nullptr;
    int width = 0;
    int height = 0;

    bool valid() const
    {
        return rgba != nullptr && width > 0 && height > 0;
    }
};

struct IconSet
{
    IconBitmap neuromodIcon;
    std::array<IconBitmap, CoopPreyUiIcons::kStatusBadgeIconCount> statusIcons{};
};

struct NametagRasterInput
{
    std::string name;
    int distanceMeters = 0;
    uint16_t neuromodsUsed = 0;
    bool showNeuromods = false;
    float healthRatio = 1.0f;
    bool showShield = false;
    float shieldRatio = 0.0f;
    bool showPsi = false;
    float psiRatio = 0.0f;
    bool lowHealth = false;
    bool downed = false;
    uint32_t statusBadgesMask = 0;
    uint32_t iconSetRevision = 0;
    std::string reviveFooter;
    float reviveProgress = 0.0f;
};

struct GlyphInfo
{
    bool valid = false;
    float u0 = 0.0f;
    float v0 = 0.0f;
    float u1 = 0.0f;
    float v1 = 0.0f;
    float x0 = 0.0f;
    float y0 = 0.0f;
    float x1 = 0.0f;
    float y1 = 0.0f;
    float advanceX = 0.0f;
};

struct GlyphAtlasView
{
    const uint8_t* alphaPixels = nullptr; // optional single-channel alpha atlas
    const uint8_t* rgbaPixels = nullptr;  // optional RGBA8 atlas (uses alpha channel)
    int width = 0;
    int height = 0;
    float fontPixelSize = 18.0f;
    float ascent = 14.0f;
    void* userData = nullptr;
    GlyphInfo (*findGlyph)(void* userData, uint32_t codepoint) = nullptr;
};

namespace detail
{
struct Rgba
{
    uint8_t r = 0;
    uint8_t g = 0;
    uint8_t b = 0;
    uint8_t a = 0;
};

inline void BlendPixel(std::vector<uint8_t>& buf, int x, int y, Rgba src, float coverage)
{
    if (x < 0 || x >= kNametagTexWidth || y < 0 || y >= kNametagTexHeight || coverage <= 0.001f)
        return;
    const float sa = (static_cast<float>(src.a) / 255.0f) * std::clamp(coverage, 0.0f, 1.0f);
    if (sa <= 0.001f)
        return;

    const size_t idx = (static_cast<size_t>(y) * static_cast<size_t>(kNametagTexWidth) + static_cast<size_t>(x)) * 4u;
    const float dr = static_cast<float>(buf[idx + 0]) / 255.0f;
    const float dg = static_cast<float>(buf[idx + 1]) / 255.0f;
    const float db = static_cast<float>(buf[idx + 2]) / 255.0f;
    const float da = static_cast<float>(buf[idx + 3]) / 255.0f;

    const float sr = static_cast<float>(src.r) / 255.0f;
    const float sg = static_cast<float>(src.g) / 255.0f;
    const float sb = static_cast<float>(src.b) / 255.0f;

    const float oa = sa + da * (1.0f - sa);
    if (oa <= 0.0001f)
        return;
    const float or_ = (sr * sa + dr * da * (1.0f - sa)) / oa;
    const float og_ = (sg * sa + dg * da * (1.0f - sa)) / oa;
    const float ob_ = (sb * sa + db * da * (1.0f - sa)) / oa;

    buf[idx + 0] = static_cast<uint8_t>(std::clamp(static_cast<int>(std::lround(or_ * 255.0f)), 0, 255));
    buf[idx + 1] = static_cast<uint8_t>(std::clamp(static_cast<int>(std::lround(og_ * 255.0f)), 0, 255));
    buf[idx + 2] = static_cast<uint8_t>(std::clamp(static_cast<int>(std::lround(ob_ * 255.0f)), 0, 255));
    buf[idx + 3] = static_cast<uint8_t>(std::clamp(static_cast<int>(std::lround(oa * 255.0f)), 0, 255));
}

inline void FillRect(std::vector<uint8_t>& buf, int x0, int y0, int x1, int y1, Rgba col)
{
    const int lx = std::max(0, x0);
    const int rx = std::min(kNametagTexWidth, x1);
    const int ty = std::max(0, y0);
    const int by = std::min(kNametagTexHeight, y1);
    for (int y = ty; y < by; ++y)
        for (int x = lx; x < rx; ++x)
            BlendPixel(buf, x, y, col, 1.0f);
}

inline void FillRoundedRect(std::vector<uint8_t>& buf, float x0, float y0, float x1, float y1, float radius, Rgba col)
{
    const int lx = std::max(0, static_cast<int>(std::floor(x0 - 1.0f)));
    const int rx = std::min(kNametagTexWidth, static_cast<int>(std::ceil(x1 + 1.0f)));
    const int ty = std::max(0, static_cast<int>(std::floor(y0 - 1.0f)));
    const int by = std::min(kNametagTexHeight, static_cast<int>(std::ceil(y1 + 1.0f)));
    const float cx = (x0 + x1) * 0.5f;
    const float cy = (y0 + y1) * 0.5f;
    const float hx = std::max(0.0f, (x1 - x0) * 0.5f - radius);
    const float hy = std::max(0.0f, (y1 - y0) * 0.5f - radius);

    for (int y = ty; y < by; ++y)
    {
        for (int x = lx; x < rx; ++x)
        {
            const float dx = std::fabs(static_cast<float>(x) + 0.5f - cx) - hx;
            const float dy = std::fabs(static_cast<float>(y) + 0.5f - cy) - hy;
            const float ox = std::max(dx, 0.0f);
            const float oy = std::max(dy, 0.0f);
            const float sd = std::sqrt(ox * ox + oy * oy) + std::min(std::max(dx, dy), 0.0f) - radius;
            const float cov = std::clamp(0.5f - sd, 0.0f, 1.0f);
            if (cov > 0.0f)
                BlendPixel(buf, x, y, col, cov);
        }
    }
}

inline void FillSlantedBar(std::vector<uint8_t>& buf, float leftX, float topY, float width, float height, float slant, Rgba col)
{
    if (width <= 0.1f || height <= 0.1f)
        return;
    const int ty = std::max(0, static_cast<int>(std::floor(topY)));
    const int by = std::min(kNametagTexHeight, static_cast<int>(std::ceil(topY + height)));
    for (int y = ty; y < by; ++y)
    {
        const float py = static_cast<float>(y) + 0.5f;
        const float t = std::clamp((py - topY) / height, 0.0f, 1.0f);
        const float rowYCov = std::clamp(std::min(py - topY, (topY + height) - py) + 0.5f, 0.0f, 1.0f);
        const float rowL = leftX + slant * (1.0f - t);
        const float rowR = rowL + width;
        const int lx = std::max(0, static_cast<int>(std::floor(rowL - 1.0f)));
        const int rx = std::min(kNametagTexWidth, static_cast<int>(std::ceil(rowR + 1.0f)));
        for (int x = lx; x < rx; ++x)
        {
            const float px = static_cast<float>(x) + 0.5f;
            const float covX = std::clamp(std::min(px - rowL, rowR - px) + 0.5f, 0.0f, 1.0f);
            const float cov = covX * rowYCov;
            if (cov > 0.0f)
                BlendPixel(buf, x, y, col, cov);
        }
    }
}

inline void FillCircle(std::vector<uint8_t>& buf, float cx, float cy, float r, Rgba col)
{
    const int lx = std::max(0, static_cast<int>(std::floor(cx - r - 1.5f)));
    const int rx = std::min(kNametagTexWidth, static_cast<int>(std::ceil(cx + r + 1.5f)));
    const int ty = std::max(0, static_cast<int>(std::floor(cy - r - 1.5f)));
    const int by = std::min(kNametagTexHeight, static_cast<int>(std::ceil(cy + r + 1.5f)));
    for (int y = ty; y < by; ++y)
    {
        for (int x = lx; x < rx; ++x)
        {
            const float d = std::hypot(static_cast<float>(x) + 0.5f - cx, static_cast<float>(y) + 0.5f - cy);
            const float cov = std::clamp(r - d + 0.5f, 0.0f, 1.0f);
            if (cov > 0.0f)
                BlendPixel(buf, x, y, col, cov);
        }
    }
}

inline float DistToSegment(float px, float py, float ax, float ay, float bx, float by)
{
    const float vx = bx - ax;
    const float vy = by - ay;
    const float wx = px - ax;
    const float wy = py - ay;
    const float lenSq = vx * vx + vy * vy;
    const float t = lenSq > 1e-6f ? std::clamp((wx * vx + wy * vy) / lenSq, 0.0f, 1.0f) : 0.0f;
    return std::hypot(px - (ax + vx * t), py - (ay + vy * t));
}

inline void StrokeSegment(std::vector<uint8_t>& buf, float ax, float ay, float bx, float by, float thickness, Rgba col)
{
    const float pad = thickness * 0.5f + 1.5f;
    const int lx = std::max(0, static_cast<int>(std::floor(std::min(ax, bx) - pad)));
    const int rx = std::min(kNametagTexWidth, static_cast<int>(std::ceil(std::max(ax, bx) + pad)));
    const int ty = std::max(0, static_cast<int>(std::floor(std::min(ay, by) - pad)));
    const int by_ = std::min(kNametagTexHeight, static_cast<int>(std::ceil(std::max(ay, by) + pad)));
    const float halfT = thickness * 0.5f;
    for (int y = ty; y < by_; ++y)
    {
        for (int x = lx; x < rx; ++x)
        {
            const float d = DistToSegment(static_cast<float>(x) + 0.5f, static_cast<float>(y) + 0.5f, ax, ay, bx, by);
            const float cov = std::clamp(halfT - d + 0.6f, 0.0f, 1.0f);
            if (cov > 0.0f)
                BlendPixel(buf, x, y, col, cov);
        }
    }
}

inline void StrokeRegularHex(std::vector<uint8_t>& buf, float cx, float cy, float radius, float thickness, Rgba col)
{
    float vx[6], vy[6];
    for (int i = 0; i < 6; ++i)
    {
        const float angle = static_cast<float>(i) * 1.04719755f - 1.57079633f;
        vx[i] = cx + std::cos(angle) * radius;
        vy[i] = cy + std::sin(angle) * radius;
    }
    for (int i = 0; i < 6; ++i)
        StrokeSegment(buf, vx[i], vy[i], vx[(i + 1) % 6], vy[(i + 1) % 6], thickness, col);
}

inline void FillTriangle(std::vector<uint8_t>& buf, float ax, float ay, float bx, float by, float cx, float cy, Rgba col)
{
    const int lx = std::max(0, static_cast<int>(std::floor(std::min({ ax, bx, cx }) - 1.0f)));
    const int rx = std::min(kNametagTexWidth, static_cast<int>(std::ceil(std::max({ ax, bx, cx }) + 1.0f)));
    const int ty = std::max(0, static_cast<int>(std::floor(std::min({ ay, by, cy }) - 1.0f)));
    const int by_ = std::min(kNametagTexHeight, static_cast<int>(std::ceil(std::max({ ay, by, cy }) + 1.0f)));
    auto edge = [](float px, float py, float x0, float y0, float x1, float y1) -> float
    {
        return (px - x0) * (y1 - y0) - (py - y0) * (x1 - x0);
    };
    const float area = edge(cx, cy, ax, ay, bx, by);
    if (std::fabs(area) < 1e-4f)
        return;
    const float sign = area > 0.0f ? 1.0f : -1.0f;
    for (int y = ty; y < by_; ++y)
    {
        for (int x = lx; x < rx; ++x)
        {
            const float px = static_cast<float>(x) + 0.5f;
            const float py = static_cast<float>(y) + 0.5f;
            const float e0 = edge(px, py, ax, ay, bx, by) * sign;
            const float e1 = edge(px, py, bx, by, cx, cy) * sign;
            const float e2 = edge(px, py, cx, cy, ax, ay) * sign;
            if (e0 >= 0.0f && e1 >= 0.0f && e2 >= 0.0f)
                BlendPixel(buf, x, y, col, 1.0f);
        }
    }
}

inline void DrawDownedSkullBadge(
    std::vector<uint8_t>& buf,
    float leftX,
    float topY,
    float size,
    bool reviving)
{
    if (size < 16.0f)
        return;

    const float x0 = leftX;
    const float y0 = topY;
    const float x1 = leftX + size;
    const float y1 = topY + size;
    const float radius = std::clamp(size * 0.16f, 5.0f, 12.0f);

    // Subtle dark drop shadow + Prey-HUD rounded crimson/amber warning tile
    FillRoundedRect(buf, x0 + 2.0f, y0 + 2.5f, x1 + 2.0f, y1 + 2.5f, radius, Rgba{ 0, 0, 0, 175 });
    const Rgba borderCol = reviving ? Rgba{ 252, 204, 96, 250 } : Rgba{ 255, 92, 82, 250 };
    const Rgba tileBg = reviving ? Rgba{ 164, 96, 20, 246 } : Rgba{ 176, 26, 26, 246 };
    FillRoundedRect(buf, x0, y0, x1, y1, radius, borderCol);
    FillRoundedRect(buf, x0 + 2.2f, y0 + 2.2f, x1 - 2.2f, y1 - 2.2f, std::max(2.0f, radius - 1.8f), tileBg);

    // Analytical SDF anatomical skull in normalized badge coordinates [-1..1]
    const float cx = leftX + size * 0.5f;
    const float cy = topY + size * 0.5f;
    const float invHalf = 2.0f / size;
    const Rgba skullBone{ 248, 250, 252, 254 };
    const Rgba skullCutout = reviving ? Rgba{ 112, 60, 12, 252 } : Rgba{ 118, 16, 16, 252 };

    auto sdRoundedBox = [](float px, float py, float bx, float by, float r) -> float
    {
        const float dx = std::fabs(px) - bx + r;
        const float dy = std::fabs(py) - by + r;
        const float ox = std::max(dx, 0.0f);
        const float oy = std::max(dy, 0.0f);
        return std::sqrt(ox * ox + oy * oy) + std::min(std::max(dx, dy), 0.0f) - r;
    };

    auto sdEllipseApprox = [](float px, float py, float rx, float ry) -> float
    {
        const float ex = px / rx;
        const float ey = py / ry;
        const float d = std::sqrt(ex * ex + ey * ey);
        return (d - 1.0f) * std::min(rx, ry);
    };

    const int ix0 = std::max(0, static_cast<int>(std::floor(x0 + 2.0f)));
    const int iy0 = std::max(0, static_cast<int>(std::floor(y0 + 2.0f)));
    const int ix1 = std::min(kNametagTexWidth, static_cast<int>(std::ceil(x1 - 2.0f)));
    const int iy1 = std::min(kNametagTexHeight, static_cast<int>(std::ceil(y1 - 2.0f)));
    const float aaWidth = invHalf * 0.9f;

    for (int py = iy0; py < iy1; ++py)
    {
        const float ny = (static_cast<float>(py) + 0.5f - cy) * invHalf;
        for (int px = ix0; px < ix1; ++px)
        {
            const float nx = (static_cast<float>(px) + 0.5f - cx) * invHalf;
            const float ax = std::fabs(nx);

            // Outer skull silhouette: cranium dome + subtle cheekbones + jaw block
            const float dCranium = sdEllipseApprox(nx, ny + 0.14f, 0.64f, 0.54f);
            const float dCheek = sdEllipseApprox(ax - 0.34f, ny - 0.12f, 0.24f, 0.20f);
            const float dJaw = sdRoundedBox(nx, ny - 0.43f, 0.36f, 0.27f, 0.10f);
            const float dSkull = std::min({ dCranium, dCheek, dJaw });

            const float skullCov = std::clamp(0.5f - dSkull / aaWidth, 0.0f, 1.0f);
            if (skullCov <= 0.002f)
                continue;

            // Symmetrical eye sockets (slightly angled outward for crisp readability)
            const float ex = ax - 0.26f;
            const float ey = ny + 0.02f;
            const float rotEx = ex * 0.97f + ey * 0.24f;
            const float rotEy = -ex * 0.24f + ey * 0.97f;
            const float dEye = sdEllipseApprox(rotEx, rotEy, 0.19f, 0.165f);

            // Nasal cavity (inverted teardrop below eyes)
            const float dNoseTop = sdEllipseApprox(nx, ny - 0.23f, 0.085f, 0.115f);
            const float dNoseLobe = sdEllipseApprox(ax - 0.045f, ny - 0.27f, 0.055f, 0.065f);
            const float dNose = std::min(dNoseTop, dNoseLobe);

            // Three crisp teeth divider slots along bottom of jaw
            const float dToothMid = sdRoundedBox(nx, ny - 0.62f, 0.036f, 0.135f, 0.015f);
            const float dToothSide = sdRoundedBox(ax - 0.165f, ny - 0.62f, 0.034f, 0.125f, 0.015f);
            const float dTeeth = std::min(dToothMid, dToothSide);

            const float dCut = std::min({ dEye, dNose, dTeeth });
            const float cutCov = std::clamp(0.5f - dCut / aaWidth, 0.0f, 1.0f);

            const float boneCov = skullCov * (1.0f - cutCov);
            if (boneCov > 0.002f)
                BlendPixel(buf, px, py, skullBone, boneCov);
            if (cutCov > 0.002f)
                BlendPixel(buf, px, py, skullCutout, skullCov * cutCov);
        }
    }
}

// Compact crisp 5x7 ASCII bitmap fallback font (used when ImGui cleared its CPU atlas).
inline const uint8_t* GetFallbackGlyph5x7(char c)
{
    static constexpr uint8_t kBlank[7] = { 0, 0, 0, 0, 0, 0, 0 };
    static constexpr uint8_t kUpper[26][7] = {
        { 0x0E, 0x11, 0x11, 0x1F, 0x11, 0x11, 0x11 }, // A
        { 0x1E, 0x11, 0x11, 0x1E, 0x11, 0x11, 0x1E }, // B
        { 0x0E, 0x11, 0x10, 0x10, 0x10, 0x11, 0x0E }, // C
        { 0x1C, 0x12, 0x11, 0x11, 0x11, 0x12, 0x1C }, // D
        { 0x1F, 0x10, 0x10, 0x1E, 0x10, 0x10, 0x1F }, // E
        { 0x1F, 0x10, 0x10, 0x1E, 0x10, 0x10, 0x10 }, // F
        { 0x0E, 0x11, 0x10, 0x17, 0x11, 0x11, 0x0F }, // G
        { 0x11, 0x11, 0x11, 0x1F, 0x11, 0x11, 0x11 }, // H
        { 0x0E, 0x04, 0x04, 0x04, 0x04, 0x04, 0x0E }, // I
        { 0x07, 0x02, 0x02, 0x02, 0x12, 0x12, 0x0C }, // J
        { 0x11, 0x12, 0x14, 0x18, 0x14, 0x12, 0x11 }, // K
        { 0x10, 0x10, 0x10, 0x10, 0x10, 0x10, 0x1F }, // L
        { 0x11, 0x1B, 0x15, 0x15, 0x11, 0x11, 0x11 }, // M
        { 0x11, 0x19, 0x15, 0x13, 0x11, 0x11, 0x11 }, // N
        { 0x0E, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0E }, // O
        { 0x1E, 0x11, 0x11, 0x1E, 0x10, 0x10, 0x10 }, // P
        { 0x0E, 0x11, 0x11, 0x11, 0x15, 0x12, 0x0D }, // Q
        { 0x1E, 0x11, 0x11, 0x1E, 0x14, 0x12, 0x11 }, // R
        { 0x0F, 0x10, 0x10, 0x0E, 0x01, 0x01, 0x1E }, // S
        { 0x1F, 0x04, 0x04, 0x04, 0x04, 0x04, 0x04 }, // T
        { 0x11, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0E }, // U
        { 0x11, 0x11, 0x11, 0x11, 0x11, 0x0A, 0x04 }, // V
        { 0x11, 0x11, 0x11, 0x15, 0x15, 0x1B, 0x11 }, // W
        { 0x11, 0x11, 0x0A, 0x04, 0x0A, 0x11, 0x11 }, // X
        { 0x11, 0x11, 0x0A, 0x04, 0x04, 0x04, 0x04 }, // Y
        { 0x1F, 0x01, 0x02, 0x04, 0x08, 0x10, 0x1F }, // Z
    };
    static constexpr uint8_t kDigits[10][7] = {
        { 0x0E, 0x11, 0x13, 0x15, 0x19, 0x11, 0x0E }, // 0
        { 0x04, 0x0C, 0x04, 0x04, 0x04, 0x04, 0x0E }, // 1
        { 0x0E, 0x11, 0x01, 0x06, 0x08, 0x10, 0x1F }, // 2
        { 0x1E, 0x01, 0x01, 0x0E, 0x01, 0x01, 0x1E }, // 3
        { 0x02, 0x06, 0x0A, 0x12, 0x1F, 0x02, 0x02 }, // 4
        { 0x1F, 0x10, 0x1E, 0x01, 0x01, 0x11, 0x0E }, // 5
        { 0x06, 0x08, 0x10, 0x1E, 0x11, 0x11, 0x0E }, // 6
        { 0x1F, 0x01, 0x02, 0x04, 0x08, 0x08, 0x08 }, // 7
        { 0x0E, 0x11, 0x11, 0x0E, 0x11, 0x11, 0x0E }, // 8
        { 0x0E, 0x11, 0x11, 0x0F, 0x01, 0x02, 0x0C }, // 9
    };
    static constexpr uint8_t kUnderscore[7] = { 0, 0, 0, 0, 0, 0, 0x1F };
    static constexpr uint8_t kDash[7] = { 0, 0, 0, 0x1F, 0, 0, 0 };
    static constexpr uint8_t kDot[7] = { 0, 0, 0, 0, 0, 0x0C, 0x0C };
    static constexpr uint8_t kLBracket[7] = { 0x0E, 0x08, 0x08, 0x08, 0x08, 0x08, 0x0E };
    static constexpr uint8_t kRBracket[7] = { 0x0E, 0x02, 0x02, 0x02, 0x02, 0x02, 0x0E };
    static constexpr uint8_t kPercent[7] = { 0x18, 0x19, 0x02, 0x04, 0x08, 0x13, 0x03 };
    static constexpr uint8_t kColon[7] = { 0, 0x0C, 0x0C, 0, 0x0C, 0x0C, 0 };
    static constexpr uint8_t kPlus[7] = { 0x00, 0x04, 0x04, 0x1F, 0x04, 0x04, 0x00 };

    if (c >= 'A' && c <= 'Z')
        return kUpper[c - 'A'];
    if (c >= 'a' && c <= 'z')
        return kUpper[c - 'a'];
    if (c >= '0' && c <= '9')
        return kDigits[c - '0'];
    if (c == '_')
        return kUnderscore;
    if (c == '-')
        return kDash;
    if (c == '.')
        return kDot;
    if (c == '[')
        return kLBracket;
    if (c == ']')
        return kRBracket;
    if (c == '%')
        return kPercent;
    if (c == ':')
        return kColon;
    if (c == '+')
        return kPlus;
    return kBlank;
}

inline bool HasAtlasPixels(const GlyphAtlasView* atlas)
{
    return atlas && atlas->findGlyph && atlas->width > 0 && atlas->height > 0 &&
        (atlas->alphaPixels != nullptr || atlas->rgbaPixels != nullptr) &&
        atlas->fontPixelSize > 1.0f;
}

inline float SampleAtlasAlpha(const GlyphAtlasView& atlas, int sx, int sy)
{
    sx = std::clamp(sx, 0, atlas.width - 1);
    sy = std::clamp(sy, 0, atlas.height - 1);
    if (atlas.alphaPixels)
        return static_cast<float>(atlas.alphaPixels[sy * atlas.width + sx]) / 255.0f;
    if (atlas.rgbaPixels)
        return static_cast<float>(atlas.rgbaPixels[(sy * atlas.width + sx) * 4 + 3]) / 255.0f;
    return 0.0f;
}

inline float MeasureText(const std::string& text, float targetPx, const GlyphAtlasView* atlas)
{
    if (HasAtlasPixels(atlas))
    {
        const float scale = targetPx / atlas->fontPixelSize;
        float w = 0.0f;
        for (unsigned char ch : text)
        {
            const GlyphInfo g = atlas->findGlyph(atlas->userData, static_cast<uint32_t>(ch));
            w += (g.valid ? g.advanceX : atlas->fontPixelSize * 0.45f) * scale;
        }
        return w;
    }
    const float cell = std::max(1.0f, targetPx / 7.0f);
    return static_cast<float>(text.size()) * (6.0f * cell);
}

inline void DrawText(
    std::vector<uint8_t>& buf,
    float x,
    float y,
    float targetPx,
    Rgba color,
    const std::string& text,
    const GlyphAtlasView* atlas)
{
    if (HasAtlasPixels(atlas))
    {
        const float scale = targetPx / atlas->fontPixelSize;
        float cursorX = x;
        for (unsigned char ch : text)
        {
            const GlyphInfo g = atlas->findGlyph(atlas->userData, static_cast<uint32_t>(ch));
            if (!g.valid)
            {
                cursorX += atlas->fontPixelSize * 0.45f * scale;
                continue;
            }
            const float dx0 = cursorX + g.x0 * scale;
            const float dy0 = y + g.y0 * scale;
            const float dx1 = cursorX + g.x1 * scale;
            const float dy1 = y + g.y1 * scale;
            const float dw = dx1 - dx0;
            const float dh = dy1 - dy0;
            if (dw > 0.25f && dh > 0.25f)
            {
                const int ix0 = std::max(0, static_cast<int>(std::floor(dx0)));
                const int iy0 = std::max(0, static_cast<int>(std::floor(dy0)));
                const int ix1 = std::min(kNametagTexWidth, static_cast<int>(std::ceil(dx1)));
                const int iy1 = std::min(kNametagTexHeight, static_cast<int>(std::ceil(dy1)));
                for (int py = iy0; py < iy1; ++py)
                {
                    const float tv = (static_cast<float>(py) + 0.5f - dy0) / dh;
                    const float v = g.v0 + (g.v1 - g.v0) * std::clamp(tv, 0.0f, 1.0f);
                    const float fy = v * static_cast<float>(atlas->height) - 0.5f;
                    const int sy0 = static_cast<int>(std::floor(fy));
                    const float wy = fy - static_cast<float>(sy0);
                    for (int px = ix0; px < ix1; ++px)
                    {
                        const float tu = (static_cast<float>(px) + 0.5f - dx0) / dw;
                        const float u = g.u0 + (g.u1 - g.u0) * std::clamp(tu, 0.0f, 1.0f);
                        const float fx = u * static_cast<float>(atlas->width) - 0.5f;
                        const int sx0 = static_cast<int>(std::floor(fx));
                        const float wx = fx - static_cast<float>(sx0);

                        const float a00 = SampleAtlasAlpha(*atlas, sx0, sy0);
                        const float a10 = SampleAtlasAlpha(*atlas, sx0 + 1, sy0);
                        const float a01 = SampleAtlasAlpha(*atlas, sx0, sy0 + 1);
                        const float a11 = SampleAtlasAlpha(*atlas, sx0 + 1, sy0 + 1);
                        const float a0 = a00 + (a10 - a00) * wx;
                        const float a1 = a01 + (a11 - a01) * wx;
                        const float alpha = a0 + (a1 - a0) * wy;
                        if (alpha > 0.02f)
                            BlendPixel(buf, px, py, color, alpha);
                    }
                }
            }
            cursorX += g.advanceX * scale;
        }
        return;
    }

    const int cell = std::max(1, static_cast<int>(std::lround(targetPx / 7.0f)));
    int cursorX = static_cast<int>(std::lround(x));
    const int baseY = static_cast<int>(std::lround(y));
    for (char ch : text)
    {
        const uint8_t* rows = GetFallbackGlyph5x7(ch);
        for (int ry = 0; ry < 7; ++ry)
        {
            const uint8_t bits = rows[ry];
            for (int rx = 0; rx < 5; ++rx)
            {
                if ((bits & (1u << (4 - rx))) != 0)
                {
                    FillRect(
                        buf,
                        cursorX + rx * cell,
                        baseY + ry * cell,
                        cursorX + (rx + 1) * cell,
                        baseY + (ry + 1) * cell,
                        color);
                }
            }
        }
        cursorX += 6 * cell;
    }
}

inline void DrawShadowText(
    std::vector<uint8_t>& buf,
    float x,
    float y,
    float targetPx,
    Rgba color,
    const std::string& text,
    const GlyphAtlasView* atlas)
{
    DrawText(buf, x + 2.0f, y + 2.0f, targetPx, Rgba{ 0, 0, 0, 210 }, text, atlas);
    DrawText(buf, x, y, targetPx, color, text, atlas);
}

inline void BlitIconRgba(
    std::vector<uint8_t>& buf,
    float dstX,
    float dstY,
    float dstW,
    float dstH,
    const IconBitmap& icon,
    Rgba tint,
    bool addShadow)
{
    if (!icon.valid() || dstW <= 0.5f || dstH <= 0.5f)
        return;

    auto sampleBilinear = [&](float u, float v, float& outR, float& outG, float& outB, float& outA)
    {
        const float fx = std::clamp(u, 0.0f, 1.0f) * static_cast<float>(icon.width) - 0.5f;
        const float fy = std::clamp(v, 0.0f, 1.0f) * static_cast<float>(icon.height) - 0.5f;
        const int x0 = static_cast<int>(std::floor(fx));
        const int y0 = static_cast<int>(std::floor(fy));
        const float wx = fx - static_cast<float>(x0);
        const float wy = fy - static_cast<float>(y0);

        auto fetch = [&](int sx, int sy, float& r, float& g, float& b, float& a)
        {
            sx = std::clamp(sx, 0, icon.width - 1);
            sy = std::clamp(sy, 0, icon.height - 1);
            const size_t idx = (static_cast<size_t>(sy) * static_cast<size_t>(icon.width) + static_cast<size_t>(sx)) * 4u;
            r = static_cast<float>(icon.rgba[idx + 0]);
            g = static_cast<float>(icon.rgba[idx + 1]);
            b = static_cast<float>(icon.rgba[idx + 2]);
            a = static_cast<float>(icon.rgba[idx + 3]) / 255.0f;
        };

        float r00, g00, b00, a00;
        float r10, g10, b10, a10;
        float r01, g01, b01, a01;
        float r11, g11, b11, a11;
        fetch(x0, y0, r00, g00, b00, a00);
        fetch(x0 + 1, y0, r10, g10, b10, a10);
        fetch(x0, y0 + 1, r01, g01, b01, a01);
        fetch(x0 + 1, y0 + 1, r11, g11, b11, a11);

        auto lerp = [](float a, float b, float t) { return a + (b - a) * t; };
        const float aTop = lerp(a00, a10, wx);
        const float aBot = lerp(a01, a11, wx);
        outA = lerp(aTop, aBot, wy);

        // Premultiply RGB by alpha during bilinear filtering to avoid dark fringes on transparent icons.
        const float rTop = lerp(r00 * a00, r10 * a10, wx);
        const float rBot = lerp(r01 * a01, r11 * a11, wx);
        const float gTop = lerp(g00 * a00, g10 * a10, wx);
        const float gBot = lerp(g01 * a01, g11 * a11, wx);
        const float bTop = lerp(b00 * a00, b10 * a10, wx);
        const float bBot = lerp(b01 * a01, b11 * a11, wx);
        const float pr = lerp(rTop, rBot, wy);
        const float pg = lerp(gTop, gBot, wy);
        const float pb = lerp(bTop, bBot, wy);
        if (outA > 0.001f)
        {
            outR = pr / outA;
            outG = pg / outA;
            outB = pb / outA;
        }
        else
        {
            outR = outG = outB = 0.0f;
        }
    };

    const int ix0 = std::max(0, static_cast<int>(std::floor(dstX)));
    const int iy0 = std::max(0, static_cast<int>(std::floor(dstY)));
    const int ix1 = std::min(kNametagTexWidth, static_cast<int>(std::ceil(dstX + dstW)));
    const int iy1 = std::min(kNametagTexHeight, static_cast<int>(std::ceil(dstY + dstH)));

    if (addShadow)
    {
        const int sx0 = std::max(0, ix0 + 2);
        const int sy0 = std::max(0, iy0 + 2);
        const int sx1 = std::min(kNametagTexWidth, ix1 + 2);
        const int sy1 = std::min(kNametagTexHeight, iy1 + 2);
        for (int py = sy0; py < sy1; ++py)
        {
            const float v = (static_cast<float>(py - 2) + 0.5f - dstY) / dstH;
            for (int px = sx0; px < sx1; ++px)
            {
                const float u = (static_cast<float>(px - 2) + 0.5f - dstX) / dstW;
                float r, g, b, a;
                sampleBilinear(u, v, r, g, b, a);
                if (a > 0.02f)
                    BlendPixel(buf, px, py, Rgba{ 0, 0, 0, 175 }, a);
            }
        }
    }

    const float tr = static_cast<float>(tint.r) / 255.0f;
    const float tg = static_cast<float>(tint.g) / 255.0f;
    const float tb = static_cast<float>(tint.b) / 255.0f;
    const float ta = static_cast<float>(tint.a) / 255.0f;

    for (int py = iy0; py < iy1; ++py)
    {
        const float v = (static_cast<float>(py) + 0.5f - dstY) / dstH;
        for (int px = ix0; px < ix1; ++px)
        {
            const float u = (static_cast<float>(px) + 0.5f - dstX) / dstW;
            float r, g, b, a;
            sampleBilinear(u, v, r, g, b, a);
            if (a > 0.01f)
            {
                const Rgba pxCol{
                    static_cast<uint8_t>(std::clamp(static_cast<int>(std::lround(r * tr)), 0, 255)),
                    static_cast<uint8_t>(std::clamp(static_cast<int>(std::lround(g * tg)), 0, 255)),
                    static_cast<uint8_t>(std::clamp(static_cast<int>(std::lround(b * tb)), 0, 255)),
                    255
                };
                BlendPixel(buf, px, py, pxCol, a * ta);
            }
        }
    }
}

inline void HashBytes(uint64_t& h, const void* data, size_t n)
{
    const auto* p = static_cast<const uint8_t*>(data);
    for (size_t i = 0; i < n; ++i)
    {
        h ^= static_cast<uint64_t>(p[i]);
        h *= 1099511628211ULL;
    }
}

inline void HashInt(uint64_t& h, int32_t v)
{
    HashBytes(h, &v, sizeof(v));
}
} // namespace detail

inline uint64_t BuildNametagContentKey(const NametagRasterInput& in)
{
    uint64_t h = 14695981039346656037ULL;
    detail::HashBytes(h, in.name.data(), in.name.size());
    detail::HashInt(h, in.distanceMeters);
    detail::HashInt(h, in.neuromodsUsed);
    detail::HashInt(h, in.showNeuromods ? 1 : 0);
    detail::HashInt(h, static_cast<int32_t>(std::lround(std::clamp(in.healthRatio, 0.0f, 1.0f) * 200.0f)));
    detail::HashInt(h, in.showShield ? 1 : 0);
    detail::HashInt(h, static_cast<int32_t>(std::lround(std::clamp(in.shieldRatio, 0.0f, 1.0f) * 200.0f)));
    detail::HashInt(h, in.showPsi ? 1 : 0);
    detail::HashInt(h, static_cast<int32_t>(std::lround(std::clamp(in.psiRatio, 0.0f, 1.0f) * 200.0f)));
    detail::HashInt(h, in.lowHealth ? 1 : 0);
    detail::HashInt(h, in.downed ? 1 : 0);
    detail::HashInt(h, static_cast<int32_t>(in.statusBadgesMask));
    detail::HashInt(h, static_cast<int32_t>(in.iconSetRevision));
    detail::HashBytes(h, in.reviveFooter.data(), in.reviveFooter.size());
    detail::HashInt(h, static_cast<int32_t>(std::lround(std::clamp(in.reviveProgress, 0.0f, 1.0f) * 100.0f)));
    return h;
}

inline void RasterizeNametagRgba8(
    const NametagRasterInput& in,
    const GlyphAtlasView* atlas,
    std::vector<uint8_t>& outRgba,
    const IconSet* icons = nullptr)
{
    using namespace detail;
    outRgba.assign(static_cast<size_t>(kNametagTexWidth) * static_cast<size_t>(kNametagTexHeight) * 4u, 0u);

    constexpr float kPadX = 16.0f;
    constexpr float kRightX = static_cast<float>(kNametagTexWidth) - kPadX;
    constexpr float kContentW = kRightX - kPadX;
    const float kHeaderY = in.downed ? 6.0f : 10.0f;
    const float kHeaderPx = in.downed ? 21.0f : 30.0f;
    const float kDistPx = in.downed ? 19.0f : 27.0f;

    const Rgba colName = in.downed ? Rgba{ 255, 224, 220, 252 } : Rgba{ 240, 246, 250, 250 };
    const Rgba colDist{ 232, 240, 245, 245 };
    const Rgba colTeal{ 96, 218, 224, 250 };
    const Rgba colDownedRed{ 250, 86, 76, 252 };
    const Rgba colHairline = in.downed
        ? (in.reviveProgress > 0.001f ? Rgba{ 246, 192, 82, 200 } : Rgba{ 244, 82, 74, 195 })
        : Rgba{ 205, 228, 236, 130 };
    const Rgba colTrack{ 26, 30, 38, 185 };
    const Rgba colHealthBlue{ 78, 148, 190, 248 };
    const Rgba colHealthLow{ 232, 86, 76, 248 };
    const Rgba colAmber{ 242, 184, 75, 248 };
    const Rgba colShieldSilver{ 218, 224, 230, 248 };
    const Rgba colPsiPurple{ 168, 108, 198, 248 };
    const Rgba colWhite{ 248, 250, 252, 252 };

    // 1. Top row: nametag (left) | real Prey neuromod icon (or hex fallback) + count | distance (right)
    const std::string distText = std::to_string(std::max(0, in.distanceMeters)) + "m";
    const float distW = MeasureText(distText, kDistPx, atlas);
    const bool drawNm = in.showNeuromods && in.neuromodsUsed > 0;
    const std::string nmText = drawNm ? std::to_string(in.neuromodsUsed) : std::string();
    const float nmTextW = drawNm ? MeasureText(nmText, kDistPx, atlas) : 0.0f;
    constexpr float kNmGap = 14.0f;
    const bool hasNmBitmap = icons && icons->neuromodIcon.valid();
    float nmIconDrawH = in.downed ? 20.0f : 28.0f;
    float nmIconDrawW = in.downed ? 18.0f : 24.0f;
    if (hasNmBitmap)
    {
        const float aspect = static_cast<float>(icons->neuromodIcon.width) /
            std::max(1.0f, static_cast<float>(icons->neuromodIcon.height));
        nmIconDrawW = std::clamp(nmIconDrawH * aspect, 14.0f, in.downed ? 26.0f : 34.0f);
    }
    const float nmClusterW = drawNm ? (kNmGap + nmIconDrawW + 8.0f + nmTextW) : 0.0f;

    std::string drawName = in.name.empty() ? std::string("Player") : in.name;
    const float maxNameW = std::max(80.0f, kContentW - distW - nmClusterW - 14.0f);
    while (MeasureText(drawName, kHeaderPx, atlas) > maxNameW && drawName.size() > 3)
        drawName.pop_back();
    if (drawName.size() < in.name.size() && drawName.size() >= 2)
    {
        drawName.pop_back();
        drawName += ".";
    }

    const float nameW = MeasureText(drawName, kHeaderPx, atlas);
    DrawShadowText(outRgba, kPadX, kHeaderY, kHeaderPx, colName, drawName, atlas);

    if (drawNm)
    {
        const float nmIconLeft = kPadX + nameW + kNmGap;
        const float nmIconCenterY = kHeaderY + kHeaderPx * 0.50f;
        if (hasNmBitmap)
        {
            BlitIconRgba(
                outRgba,
                nmIconLeft,
                nmIconCenterY - nmIconDrawH * 0.5f,
                nmIconDrawW,
                nmIconDrawH,
                icons->neuromodIcon,
                colWhite,
                false);
        }
        else
        {
            const float nmIconX = nmIconLeft + nmIconDrawW * 0.5f;
            StrokeRegularHex(outRgba, nmIconX + 1.5f, nmIconCenterY + 1.5f, 11.0f, 2.8f, Rgba{ 0, 0, 0, 175 });
            StrokeRegularHex(outRgba, nmIconX, nmIconCenterY, 11.0f, 2.6f, colTeal);
            StrokeRegularHex(outRgba, nmIconX, nmIconCenterY, 5.5f, 2.0f, colTeal);
            FillCircle(outRgba, nmIconX, nmIconCenterY, 2.2f, colTeal);
        }
        DrawShadowText(
            outRgba,
            nmIconLeft + nmIconDrawW + 8.0f,
            kHeaderY + (kHeaderPx - kDistPx) * 0.5f,
            kDistPx,
            colTeal,
            nmText,
            atlas);
    }

    DrawShadowText(
        outRgba,
        kRightX - distW,
        kHeaderY + (kHeaderPx - kDistPx) * 0.5f,
        kDistPx,
        colDist,
        distText,
        atlas);

    // 2. Thin horizontal hairline spanning full width below top row
    const int kLineY = in.downed ? 34 : 50;
    FillRect(outRgba, static_cast<int>(kPadX), kLineY, static_cast<int>(kRightX), kLineY + 2, colHairline);

    float triTop = 140.0f;

    if (in.downed)
    {
        // Downed players use a 1.7x larger 3D billboard + oversized skull (~2x)
        // and bold DOWNED / [F] REVIVE typography (~4x) so teammates spot and
        // read the revive prompt effortlessly from anywhere in the room.
        const bool activeRevive = in.reviveProgress > 0.001f;
        const bool hasActionPrompt =
            !in.reviveFooter.empty() && in.reviveFooter != "DOWNED";
        constexpr float kSkullSize = 86.0f;
        constexpr float kSkullGap = 18.0f;
        constexpr float kSkullTop = 45.0f;
        constexpr float kCenterX = static_cast<float>(kNametagTexWidth) * 0.5f;
        const float maxRightW = std::max(160.0f, kContentW - kSkullSize - kSkullGap);

        auto fitTextPx = [&](const std::string& text, float desiredPx, float maxW) -> float
        {
            const float measured = MeasureText(text, desiredPx, atlas);
            if (measured <= maxW || measured <= 0.1f)
                return desiredPx;
            return std::max(16.0f, desiredPx * (maxW / measured));
        };

        if (activeRevive)
        {
            constexpr float kBarH = 18.0f;
            constexpr float kBarSlant = 8.0f;
            const std::string label = in.reviveFooter.empty()
                ? ("REVIVING " + std::to_string(static_cast<int>(std::lround(std::clamp(in.reviveProgress, 0.0f, 1.0f) * 100.0f))) + "%")
                : in.reviveFooter;
            const float labelPx = fitTextPx(label, 48.0f, maxRightW);
            const float labelW = MeasureText(label, labelPx, atlas);
            const float barW = std::clamp(std::max(240.0f, labelW - kBarSlant), 240.0f, maxRightW - kBarSlant);
            const float rightBlockW = std::max(barW + kBarSlant, labelW);
            const float totalW = kSkullSize + kSkullGap + rightBlockW;
            const float startX = std::max(kPadX, kCenterX - totalW * 0.5f);

            DrawDownedSkullBadge(outRgba, startX, kSkullTop, kSkullSize, true);

            const float textX = startX + kSkullSize + kSkullGap;
            DrawShadowText(outRgba, textX, kSkullTop + 4.0f, labelPx, colAmber, label, atlas);
            const float barY = kSkullTop + kSkullSize - kBarH - 6.0f;
            FillSlantedBar(outRgba, textX, barY, barW, kBarH, kBarSlant, colTrack);
            FillSlantedBar(
                outRgba,
                textX,
                barY,
                std::max(4.0f, barW * std::clamp(in.reviveProgress, 0.0f, 1.0f)),
                kBarH,
                kBarSlant,
                colAmber);
            triTop = 144.0f;
        }
        else if (hasActionPrompt)
        {
            const std::string downedLabel = "DOWNED";
            const float downedPx = fitTextPx(downedLabel, 34.0f, maxRightW);
            const float promptPx = fitTextPx(in.reviveFooter, 52.0f, maxRightW);
            const float downedW = MeasureText(downedLabel, downedPx, atlas);
            const float promptW = MeasureText(in.reviveFooter, promptPx, atlas);
            const float rightBlockW = std::max(downedW, promptW);
            const float totalW = kSkullSize + kSkullGap + rightBlockW;
            const float startX = std::max(kPadX, kCenterX - totalW * 0.5f);

            DrawDownedSkullBadge(outRgba, startX, kSkullTop, kSkullSize, false);

            const float textX = startX + kSkullSize + kSkullGap;
            const float blockH = downedPx + 6.0f + promptPx;
            const float topY = kSkullTop + (kSkullSize - blockH) * 0.5f;
            DrawShadowText(outRgba, textX, topY, downedPx, colDownedRed, downedLabel, atlas);
            DrawShadowText(outRgba, textX, topY + downedPx + 6.0f, promptPx, colAmber, in.reviveFooter, atlas);
            triTop = 144.0f;
        }
        else
        {
            const std::string downedLabel = "DOWNED";
            const float downedPx = fitTextPx(downedLabel, 64.0f, maxRightW);
            const float downedW = MeasureText(downedLabel, downedPx, atlas);
            const float totalW = kSkullSize + kSkullGap + downedW;
            const float startX = std::max(kPadX, kCenterX - totalW * 0.5f);

            DrawDownedSkullBadge(outRgba, startX, kSkullTop, kSkullSize, false);
            DrawShadowText(
                outRgba,
                startX + kSkullSize + kSkullGap,
                kSkullTop + (kSkullSize - downedPx) * 0.5f,
                downedPx,
                colDownedRed,
                downedLabel,
                atlas);
            triTop = 144.0f;
        }
    }
    else
    {
        // 3. Collect all active real Prey HUD status badges in priority order
        std::array<uint32_t, CoopPreyUiIcons::kStatusBadgeIconCount> activeBadgeBits{};
        size_t totalActiveCount = 0;
        for (const CoopPreyUiIcons::StatusBadgeIconEntry& entry : CoopPreyUiIcons::kStatusBadgeIconEntries)
        {
            if ((in.statusBadgesMask & entry.flag) != 0 && totalActiveCount < activeBadgeBits.size())
                activeBadgeBits[totalActiveCount++] = entry.bitIndex;
        }
        const bool useTwoRows = totalActiveCount >= 4;
        const size_t badgeCols = useTwoRows ? 3u : totalActiveCount;
        const size_t badgeRows = totalActiveCount == 0 ? 0u : (useTwoRows ? 2u : 1u);
        const float badgeSize = useTwoRows ? 26.0f : 34.0f;
        const float badgeGap = useTwoRows ? 4.0f : 6.0f;
        const float badgeGridW = badgeCols > 0
            ? (static_cast<float>(badgeCols) * badgeSize + static_cast<float>(badgeCols - 1) * badgeGap)
            : 0.0f;
        const float badgeGridH = badgeRows > 0
            ? (static_cast<float>(badgeRows) * badgeSize + static_cast<float>(badgeRows - 1) * badgeGap)
            : 0.0f;
        const float badgeAreaW = totalActiveCount > 0 ? (badgeGridW + 14.0f) : 0.0f;

        // 4. Three slanted Prey-HUD bars in exact user-labeled order:
        //    Top = Health (steel-blue, coral-red when low)
        //    Middle = Shield (off-white/silver)
        //    Bottom = PsiKraft (purple)
        constexpr float kBarSlant = 8.0f;
        constexpr float kBarH = 14.0f;
        constexpr float kBarGap = 6.5f;
        const float barsLeft = kPadX;
        const float barsW = std::max(140.0f, kContentW - badgeAreaW - kBarSlant);
        const float barsTop = 62.0f;
        float barY = barsTop;

        auto drawBar = [&](float y, float ratio, Rgba fill)
        {
            FillSlantedBar(outRgba, barsLeft, y, barsW, kBarH, kBarSlant, colTrack);
            const float clamped = std::clamp(ratio, 0.0f, 1.0f);
            if (clamped > 0.002f)
                FillSlantedBar(outRgba, barsLeft, y, std::max(3.0f, barsW * clamped), kBarH, kBarSlant, fill);
        };

        const Rgba hpColor = in.lowHealth ? colHealthLow : colHealthBlue;
        drawBar(barY, in.healthRatio, hpColor);
        barY += kBarH;

        if (in.showShield)
        {
            barY += kBarGap;
            drawBar(barY, in.shieldRatio, colShieldSilver);
            barY += kBarH;
        }

        if (in.showPsi)
        {
            barY += kBarGap;
            drawBar(barY, in.psiRatio, colPsiPurple);
            barY += kBarH;
        }

        const float barsTotalH = barY - barsTop;

        // 5. Right-side real Prey status icon badges (1x1..3, 2x3 for 4..6, 5 icons + "+N" for 7+)
        if (totalActiveCount > 0)
        {
            const float gridLeft = barsLeft + barsW + kBarSlant + 14.0f;
            const float gridTop = barsTop + (barsTotalH - badgeGridH) * 0.5f;
            const bool hasOverflow = totalActiveCount > 6;
            const size_t drawIconCount = hasOverflow ? 5u : totalActiveCount;

            for (size_t slot = 0; slot < drawIconCount; ++slot)
            {
                const size_t row = useTwoRows ? (slot / 3u) : 0u;
                const size_t col = useTwoRows ? (slot % 3u) : slot;
                const float bx = gridLeft + static_cast<float>(col) * (badgeSize + badgeGap);
                const float by = gridTop + static_cast<float>(row) * (badgeSize + badgeGap);
                const uint32_t bit = activeBadgeBits[slot];
                const IconBitmap* bmp = (icons && bit < icons->statusIcons.size() && icons->statusIcons[bit].valid())
                    ? &icons->statusIcons[bit]
                    : nullptr;
                if (bmp)
                {
                    BlitIconRgba(outRgba, bx, by, badgeSize, badgeSize, *bmp, colWhite, false);
                }
                else
                {
                    // Fallback only when CryPak icons are unavailable (e.g. headless unit test)
                    Rgba fallbackBg{ 154, 30, 30, 242 };
                    if (bit == 1)
                        fallbackBg = Rgba{ 196, 152, 34, 242 };
                    else if (bit == 2)
                        fallbackBg = Rgba{ 200, 100, 32, 242 };
                    else if (bit == 14 || bit == 15)
                        fallbackBg = Rgba{ 46, 156, 76, 242 };
                    else if (bit == 17 || bit == 18)
                        fallbackBg = Rgba{ 120, 72, 164, 242 };
                    FillRoundedRect(outRgba, bx, by, bx + badgeSize, by + badgeSize, 4.0f, fallbackBg);
                }
            }

            if (hasOverflow)
            {
                const float bx = gridLeft + 2.0f * (badgeSize + badgeGap);
                const float by = gridTop + 1.0f * (badgeSize + badgeGap);
                FillRoundedRect(outRgba, bx, by, bx + badgeSize, by + badgeSize, 4.0f, Rgba{ 168, 198, 212, 180 });
                FillRoundedRect(outRgba, bx + 1.2f, by + 1.2f, bx + badgeSize - 1.2f, by + badgeSize - 1.2f, 3.2f, Rgba{ 28, 36, 46, 238 });
                const std::string ovText = "+" + std::to_string(totalActiveCount - 5u);
                const float ovPx = ovText.size() >= 3 ? 11.0f : 14.0f;
                const float ovW = MeasureText(ovText, ovPx, atlas);
                const float ovX = bx + (badgeSize - ovW) * 0.5f;
                const float ovY = by + (badgeSize - ovPx) * 0.5f;
                DrawText(outRgba, ovX, ovY, ovPx, colWhite, ovText, atlas);
            }
        }

        triTop = std::max(barY + 14.0f, 128.0f);
    }

    // 7. Bottom-center hollow downward triangle pointing directly at player head
    constexpr float kTriCenterX = static_cast<float>(kNametagTexWidth) * 0.5f;
    constexpr float kTriHalfW = 14.0f;
    const float triBottom = std::min(static_cast<float>(kNametagTexHeight) - 6.0f, triTop + 18.0f);
    const Rgba triOutline = in.downed
        ? (in.reviveProgress > 0.001f ? colAmber : colDownedRed)
        : Rgba{ 98, 200, 220, 250 };
    FillTriangle(outRgba, kTriCenterX - kTriHalfW, triTop, kTriCenterX + kTriHalfW, triTop, kTriCenterX, triBottom, Rgba{ 12, 22, 28, 110 });
    StrokeSegment(outRgba, kTriCenterX - kTriHalfW, triTop, kTriCenterX + kTriHalfW, triTop, 2.8f, triOutline);
    StrokeSegment(outRgba, kTriCenterX + kTriHalfW, triTop, kTriCenterX, triBottom, 2.8f, triOutline);
    StrokeSegment(outRgba, kTriCenterX, triBottom, kTriCenterX - kTriHalfW, triTop, 2.8f, triOutline);
}
} // namespace Coop3dNametagRaster
