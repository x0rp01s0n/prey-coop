#pragma once

#include <algorithm>
#include <cmath>
#include <cstdint>

namespace CoopRemoteMarkerPolicy
{
constexpr float kDefaultStandingHeightMeters = 2.02f;
constexpr float kDefaultCrouchHeightMeters = 1.38f;
constexpr float kDefaultCrawlHeightMeters = 1.05f;
constexpr float kDefaultDownedHeightMeters = 0.92f;

constexpr float kBaseHalfWidthMeters = 0.34f;
constexpr float kBaseHalfHeightMeters = 0.145f;
constexpr float kFadeStartMeters = 22.0f;
constexpr float kFadeEndMeters = 30.0f;
constexpr float kDownedMaxMeters = 80.0f;
constexpr float kDownedMinAlpha = 0.85f;
constexpr float kAlphaFadeRatePerSecond = 14.0f;
constexpr float kViewportClipMarginPixels = 80.0f;

// True 3D physical world-space billboard dimensions (exact 512:176 aspect ratio).
constexpr float kWorldBillboardWidthMeters = 0.86f;
constexpr float kWorldBillboardHeightMeters = 0.295f;
constexpr float kWorldDownedBillboardScale = 1.70f;
constexpr float kWorldDownedBillboardWidthMeters = kWorldBillboardWidthMeters * kWorldDownedBillboardScale;
constexpr float kWorldDownedBillboardHeightMeters = kWorldBillboardHeightMeters * kWorldDownedBillboardScale;
constexpr float kWorldStandingHeightMeters = 2.12f;
constexpr float kWorldCrouchHeightMeters = 1.48f;
constexpr float kWorldCrawlHeightMeters = 1.12f;
constexpr float kWorldDownedHeightMeters = 1.12f;
constexpr float kWorldFadeStartMeters = 22.0f;
constexpr float kWorldFadeEndMeters = 32.0f;
constexpr float kWorldNearFadeStartMeters = 0.45f;
constexpr float kWorldNearFadeEndMeters = 0.90f;

inline float ResolveWorldBillboardHeightMeters(bool downed, bool crawl, bool crouch)
{
    if (downed)
        return kWorldDownedHeightMeters;
    if (crawl)
        return kWorldCrawlHeightMeters;
    if (crouch)
        return kWorldCrouchHeightMeters;
    return kWorldStandingHeightMeters;
}

inline float ComputeWorldBillboardAlpha(float distanceMeters, bool downed)
{
    if (!std::isfinite(distanceMeters) || distanceMeters <= 0.0f)
        return 0.0f;
    if (distanceMeters <= kWorldNearFadeStartMeters)
        return 0.0f;
    float nearFade = 1.0f;
    if (distanceMeters < kWorldNearFadeEndMeters)
        nearFade = (distanceMeters - kWorldNearFadeStartMeters) / (kWorldNearFadeEndMeters - kWorldNearFadeStartMeters);

    if (downed)
    {
        if (distanceMeters > kDownedMaxMeters)
            return 0.0f;
        const float t = std::clamp(distanceMeters / kDownedMaxMeters, 0.0f, 1.0f);
        return nearFade * std::max(kDownedMinAlpha, 1.0f - t * (1.0f - kDownedMinAlpha));
    }

    if (distanceMeters <= kWorldFadeStartMeters)
        return nearFade;
    if (distanceMeters < kWorldFadeEndMeters)
        return nearFade * (1.0f - (distanceMeters - kWorldFadeStartMeters) / (kWorldFadeEndMeters - kWorldFadeStartMeters));
    return 0.0f;
}

struct RemoteBillboardScreenRect
{
    float left = 0.0f;
    float top = 0.0f;
    float right = 0.0f;
    float bottom = 0.0f;
    float width = 0.0f;
    float height = 0.0f;
    float fontSize = 14.0f;
    float distanceAlpha = 0.0f;
    bool valid = false;
};

inline uint16_t QuantizeVitalTenths(float value)
{
    if (!std::isfinite(value) || value <= 0.0f)
        return 0u;
    const double scaled = std::round(static_cast<double>(value) * 10.0);
    if (scaled >= 65535.0)
        return 65535u;
    return static_cast<uint16_t>(std::max(0.0, scaled));
}

inline float DequantizeVitalTenths(uint16_t tenths)
{
    return static_cast<float>(tenths) * 0.1f;
}

inline uint16_t QuantizeVitalTenthsForEquivalence(uint16_t tenths)
{
    // Round to nearest whole point (10 tenths) so minor regen jitter does not
    // force extra pose packets while real damage/heal/shield/psi deltas send.
    const uint32_t rounded = ((static_cast<uint32_t>(tenths) + 5u) / 10u) * 10u;
    return static_cast<uint16_t>(std::min<uint32_t>(rounded, 65530u));
}

inline float ComputeVitalRatio(float current, float maxValue)
{
    if (!std::isfinite(current) || !std::isfinite(maxValue) || maxValue <= 0.0f)
        return 0.0f;
    return std::clamp(current / maxValue, 0.0f, 1.0f);
}

inline float ResolveRemoteBillboardHeightMeters(bool downed, bool crawl, bool crouch)
{
    if (downed)
        return kDefaultDownedHeightMeters;
    if (crawl)
        return kDefaultCrawlHeightMeters;
    if (crouch)
        return kDefaultCrouchHeightMeters;
    return kDefaultStandingHeightMeters;
}

inline void ComputeRemoteBillboardWorldHalfExtents(
    float distanceMeters,
    bool downed,
    float& halfWidthMeters,
    float& halfHeightMeters,
    float& distanceAlpha)
{
    const float safeDist = std::isfinite(distanceMeters) ? std::max(0.0f, distanceMeters) : 0.0f;

    // Gentle distance scale keeps the quad compact when close and readable at
    // medium range while still shrinking naturally with 3D perspective.
    float scale = 1.0f;
    if (safeDist < 2.0f)
        scale = std::clamp(safeDist / 2.0f, 0.45f, 1.0f);
    else if (safeDist > 4.0f)
        scale = std::clamp(1.0f + (safeDist - 4.0f) * 0.055f, 1.0f, 2.35f);

    halfWidthMeters = kBaseHalfWidthMeters * scale;
    halfHeightMeters = kBaseHalfHeightMeters * scale;

    if (downed)
    {
        if (safeDist <= kDownedMaxMeters)
        {
            const float t = std::clamp(safeDist / kDownedMaxMeters, 0.0f, 1.0f);
            distanceAlpha = std::max(kDownedMinAlpha, 1.0f - t * (1.0f - kDownedMinAlpha));
        }
        else
        {
            distanceAlpha = 0.0f;
        }
        return;
    }

    if (safeDist <= kFadeStartMeters)
    {
        distanceAlpha = 1.0f;
    }
    else if (safeDist < kFadeEndMeters)
    {
        distanceAlpha = 1.0f - (safeDist - kFadeStartMeters) / (kFadeEndMeters - kFadeStartMeters);
    }
    else
    {
        distanceAlpha = 0.0f;
    }
}

inline bool ProjectScreenPercentToViewport(
    float screenXPercent,
    float screenYPercent,
    float viewportX,
    float viewportY,
    float viewportW,
    float viewportH,
    float& outX,
    float& outY)
{
    if (!std::isfinite(screenXPercent) || !std::isfinite(screenYPercent) ||
        !std::isfinite(viewportX) || !std::isfinite(viewportY) ||
        !std::isfinite(viewportW) || !std::isfinite(viewportH) ||
        viewportW <= 1.0f || viewportH <= 1.0f)
    {
        return false;
    }

    outX = viewportX + (screenXPercent * 0.01f) * viewportW;
    outY = viewportY + (screenYPercent * 0.01f) * viewportH;
    return true;
}

inline RemoteBillboardScreenRect BuildRemoteBillboardScreenRect(
    float tlX,
    float tlY,
    float trX,
    float trY,
    float brX,
    float brY,
    float blX,
    float blY,
    float viewportX,
    float viewportY,
    float viewportW,
    float viewportH,
    float dpiScale,
    float distanceAlpha)
{
    RemoteBillboardScreenRect rect;
    rect.distanceAlpha = std::isfinite(distanceAlpha) ? std::clamp(distanceAlpha, 0.0f, 1.0f) : 0.0f;
    if (!std::isfinite(tlX) || !std::isfinite(tlY) ||
        !std::isfinite(trX) || !std::isfinite(trY) ||
        !std::isfinite(brX) || !std::isfinite(brY) ||
        !std::isfinite(blX) || !std::isfinite(blY) ||
        viewportW <= 1.0f || viewportH <= 1.0f)
    {
        return rect;
    }

    const float safeDpi = std::isfinite(dpiScale) ? std::clamp(dpiScale, 0.5f, 3.0f) : 1.0f;
    const float minX = std::min({ tlX, trX, brX, blX });
    const float maxX = std::max({ tlX, trX, brX, blX });
    const float minY = std::min({ tlY, trY, brY, blY });
    const float maxY = std::max({ tlY, trY, brY, blY });
    const float centerX = (minX + maxX) * 0.5f;
    const float centerY = (minY + maxY) * 0.5f;

    float rawW = maxX - minX;
    float rawH = maxY - minY;
    if (rawW <= 1.0f || rawH <= 1.0f)
        return rect;

    const float aspect = std::clamp(rawH / rawW, 0.28f, 0.72f);
    const float minWidth = 104.0f * safeDpi;
    const float maxWidth = 250.0f * safeDpi;
    const float width = std::clamp(rawW, minWidth, maxWidth);
    const float height = width * aspect;

    const float left = centerX - width * 0.5f;
    const float top = centerY - height * 0.5f;
    const float right = left + width;
    const float bottom = top + height;

    const float margin = kViewportClipMarginPixels * safeDpi;
    if (right < viewportX - margin ||
        left > viewportX + viewportW + margin ||
        bottom < viewportY - margin ||
        top > viewportY + viewportH + margin)
    {
        return rect;
    }

    rect.left = left;
    rect.top = top;
    rect.right = right;
    rect.bottom = bottom;
    rect.width = width;
    rect.height = height;
    rect.fontSize = std::clamp(height * 0.27f, 11.0f * safeDpi, 19.0f * safeDpi);
    rect.valid = true;
    return rect;
}

inline bool EvaluateRemoteBillboardVisibility(
    bool centerVisible,
    bool headVisible,
    bool leftVisible,
    bool rightVisible)
{
    return centerVisible || (headVisible && (leftVisible || rightVisible));
}

inline float StepRemoteBillboardAlpha(float currentAlpha, float targetAlpha, float dtSeconds)
{
    const float cur = std::isfinite(currentAlpha) ? std::clamp(currentAlpha, 0.0f, 1.0f) : 0.0f;
    const float tgt = std::isfinite(targetAlpha) ? std::clamp(targetAlpha, 0.0f, 1.0f) : 0.0f;
    const float dt = std::isfinite(dtSeconds) ? std::clamp(dtSeconds, 0.0f, 0.1f) : 0.0f;
    const float blend = 1.0f - std::exp(-kAlphaFadeRatePerSecond * dt);
    float next = cur + (tgt - cur) * blend;
    if (std::fabs(next - tgt) <= 0.01f)
        next = tgt;
    if (next <= 0.01f && tgt == 0.0f)
        next = 0.0f;
    if (next >= 0.99f && tgt == 1.0f)
        next = 1.0f;
    return std::clamp(next, 0.0f, 1.0f);
}

inline bool ShouldShowShieldBar(bool vitalsValid, bool armorVisible, float maxArmor)
{
    return vitalsValid && armorVisible && std::isfinite(maxArmor) && maxArmor > 0.5f;
}

inline bool ShouldShowPsiBar(bool vitalsValid, bool psiVisible, float maxPsi)
{
    return vitalsValid && psiVisible && std::isfinite(maxPsi) && maxPsi > 0.5f;
}

inline bool IsLowHealthRatio(float healthRatio, bool downed)
{
    return downed || (std::isfinite(healthRatio) && healthRatio < 0.25f);
}
}
