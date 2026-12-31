#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <vector>

namespace CoopPreyUiIcons
{
struct DecodedRgbaImage
{
    int width = 0;
    int height = 0;
    std::vector<uint8_t> rgba;
};

struct StatusBadgeIconEntry
{
    uint32_t bitIndex = 0; // 0..18 matching CoopProtocol::kPlayerPoseStatusBadge*
    uint32_t flag = 0;
    const char* cryPakPath = nullptr;
};

inline constexpr const char* kNeuromodIconPath = "Libs/UI/textures/danielle_pda/neuromod_graphic.dds";

// Ordered by display priority: harmful statuses first, then positive buffs, then Typhon status.
inline constexpr StatusBadgeIconEntry kStatusBadgeIconEntries[] = {
    { 0,  1u << 0,  "Libs/UI/textures/danielle_shared_textures/icon_status_radiation_neg.dds" },
    { 3,  1u << 3,  "Libs/UI/textures/danielle_shared_textures/icon_status_suit_neg.dds" },
    { 2,  1u << 2,  "Libs/UI/textures/danielle_shared_textures/icon_status_suit_neg_1.dds" },
    { 1,  1u << 1,  "Libs/UI/textures/danielle_shared_textures/icon_status_suit_neg_2.dds" },
    { 4,  1u << 4,  "Libs/UI/textures/danielle_shared_textures/icon_status_bleeding_neg.dds" },
    { 5,  1u << 5,  "Libs/UI/textures/danielle_shared_textures/icon_status_burns_neg.dds" },
    { 6,  1u << 6,  "Libs/UI/textures/danielle_shared_textures/icon_status_concussion_neg.dds" },
    { 7,  1u << 7,  "Libs/UI/textures/danielle_shared_textures/icon_status_crippled_neg.dds" },
    { 8,  1u << 8,  "Libs/UI/textures/danielle_shared_textures/icon_status_blind_neg.dds" },
    { 9,  1u << 9,  "Libs/UI/textures/danielle_shared_textures/icon_status_fear_neg.dds" },
    { 10, 1u << 10, "Libs/UI/textures/danielle_shared_textures/icon_status_emp_neg.dds" },
    { 11, 1u << 11, "Libs/UI/textures/danielle_shared_textures/icon_status_psi_neg.dds" },
    { 12, 1u << 12, "Libs/UI/textures/danielle_shared_textures/icon_status_fatigue_neg.dds" },
    { 16, 1u << 16, "Libs/UI/textures/danielle_shared_textures/icon_status_oxygen_neg.dds" },
    { 13, 1u << 13, "Libs/UI/textures/danielle_shared_textures/icon_status_drunk_neg.dds" },
    { 14, 1u << 14, "Libs/UI/textures/danielle_shared_textures/icon_status_drunk_pos.dds" },
    { 15, 1u << 15, "Libs/UI/textures/danielle_shared_textures/icon_status_food_pos.dds" },
    { 18, 1u << 18, "Libs/UI/textures/danielle_shared_textures/icon_status_alien_2.dds" },
    { 17, 1u << 17, "Libs/UI/textures/danielle_shared_textures/icon_status_alien_1.dds" },
};

inline constexpr size_t kStatusBadgeIconCount = 19;

namespace detail
{
inline uint32_t ReadU32Le(const uint8_t* p)
{
    return static_cast<uint32_t>(p[0]) |
        (static_cast<uint32_t>(p[1]) << 8) |
        (static_cast<uint32_t>(p[2]) << 16) |
        (static_cast<uint32_t>(p[3]) << 24);
}

inline uint16_t ReadU16Le(const uint8_t* p)
{
    return static_cast<uint16_t>(p[0]) |
        static_cast<uint16_t>(static_cast<uint16_t>(p[1]) << 8);
}

inline void UnpackRgb565(uint16_t c, uint8_t& r, uint8_t& g, uint8_t& b)
{
    r = static_cast<uint8_t>((((c >> 11) & 0x1Fu) * 255u + 15u) / 31u);
    g = static_cast<uint8_t>((((c >> 5) & 0x3Fu) * 255u + 31u) / 63u);
    b = static_cast<uint8_t>(((c & 0x1Fu) * 255u + 15u) / 31u);
}

inline void DecodeBc1ColorBlock(const uint8_t* block, bool allowTransparent, uint8_t outColors[4][4])
{
    const uint16_t c0 = ReadU16Le(block);
    const uint16_t c1 = ReadU16Le(block + 2);
    UnpackRgb565(c0, outColors[0][0], outColors[0][1], outColors[0][2]);
    outColors[0][3] = 255;
    UnpackRgb565(c1, outColors[1][0], outColors[1][1], outColors[1][2]);
    outColors[1][3] = 255;

    if (!allowTransparent || c0 > c1)
    {
        for (int ch = 0; ch < 3; ++ch)
        {
            outColors[2][ch] = static_cast<uint8_t>((2u * outColors[0][ch] + outColors[1][ch] + 1u) / 3u);
            outColors[3][ch] = static_cast<uint8_t>((outColors[0][ch] + 2u * outColors[1][ch] + 1u) / 3u);
        }
        outColors[2][3] = 255;
        outColors[3][3] = 255;
    }
    else
    {
        for (int ch = 0; ch < 3; ++ch)
            outColors[2][ch] = static_cast<uint8_t>((outColors[0][ch] + outColors[1][ch]) / 2u);
        outColors[2][3] = 255;
        outColors[3][0] = 0;
        outColors[3][1] = 0;
        outColors[3][2] = 0;
        outColors[3][3] = 0;
    }
}

inline uint8_t BitCountMask(uint32_t mask, int& shiftOut)
{
    shiftOut = 0;
    if (mask == 0)
        return 0;
    while ((mask & 1u) == 0u)
    {
        mask >>= 1u;
        ++shiftOut;
    }
    uint8_t bits = 0;
    while ((mask & 1u) != 0u)
    {
        mask >>= 1u;
        ++bits;
    }
    return bits;
}
} // namespace detail

inline bool DecodeDdsToRgba8(const uint8_t* bytes, size_t len, DecodedRgbaImage& out)
{
    out = {};
    if (!bytes || len < 128)
        return false;
    if (std::memcmp(bytes, "DDS ", 4) != 0)
        return false;

    const uint32_t headerSize = detail::ReadU32Le(bytes + 4);
    if (headerSize != 124)
        return false;

    const uint32_t height = detail::ReadU32Le(bytes + 12);
    const uint32_t width = detail::ReadU32Le(bytes + 16);
    if (width == 0 || height == 0 || width > 4096 || height > 4096)
        return false;

    const uint32_t pfFlags = detail::ReadU32Le(bytes + 80);
    const uint8_t* fourCc = bytes + 84;
    const uint32_t rgbBitCount = detail::ReadU32Le(bytes + 88);
    const uint32_t rMask = detail::ReadU32Le(bytes + 92);
    const uint32_t gMask = detail::ReadU32Le(bytes + 96);
    const uint32_t bMask = detail::ReadU32Le(bytes + 100);
    const uint32_t aMask = detail::ReadU32Le(bytes + 104);

    size_t dataOffset = 128;
    const bool hasFourCc = (pfFlags & 0x4u) != 0;
    const bool hasRgb = (pfFlags & 0x40u) != 0;

    if (hasFourCc && std::memcmp(fourCc, "DXT5", 4) == 0)
    {
        const size_t bx = (static_cast<size_t>(width) + 3u) / 4u;
        const size_t by = (static_cast<size_t>(height) + 3u) / 4u;
        if (len < dataOffset + bx * by * 16u)
            return false;

        out.width = static_cast<int>(width);
        out.height = static_cast<int>(height);
        out.rgba.assign(static_cast<size_t>(width) * static_cast<size_t>(height) * 4u, 0u);

        size_t off = dataOffset;
        for (size_t ty = 0; ty < by; ++ty)
        {
            for (size_t tx = 0; tx < bx; ++tx)
            {
                const uint8_t a0 = bytes[off];
                const uint8_t a1 = bytes[off + 1];
                uint64_t aBits = 0;
                for (int i = 0; i < 6; ++i)
                    aBits |= static_cast<uint64_t>(bytes[off + 2 + i]) << (i * 8);

                uint8_t alphas[8] = { a0, a1, 0, 0, 0, 0, 0, 0 };
                if (a0 > a1)
                {
                    for (int i = 0; i < 6; ++i)
                        alphas[2 + i] = static_cast<uint8_t>(((6 - i) * a0 + (1 + i) * a1 + 3) / 7);
                }
                else
                {
                    for (int i = 0; i < 4; ++i)
                        alphas[2 + i] = static_cast<uint8_t>(((4 - i) * a0 + (1 + i) * a1 + 2) / 5);
                    alphas[6] = 0;
                    alphas[7] = 255;
                }

                uint8_t colors[4][4]{};
                detail::DecodeBc1ColorBlock(bytes + off + 8, false, colors);
                const uint32_t cBits = detail::ReadU32Le(bytes + off + 12);
                off += 16;

                for (size_t py = 0; py < 4; ++py)
                {
                    const size_t y = ty * 4u + py;
                    if (y >= height)
                        continue;
                    for (size_t px = 0; px < 4; ++px)
                    {
                        const size_t x = tx * 4u + px;
                        if (x >= width)
                            continue;
                        const size_t pi = py * 4u + px;
                        const uint8_t a = alphas[(aBits >> (pi * 3u)) & 7u];
                        const uint8_t* col = colors[(cBits >> (pi * 2u)) & 3u];
                        const size_t dst = (y * static_cast<size_t>(width) + x) * 4u;
                        out.rgba[dst + 0] = col[0];
                        out.rgba[dst + 1] = col[1];
                        out.rgba[dst + 2] = col[2];
                        out.rgba[dst + 3] = a;
                    }
                }
            }
        }
        return true;
    }

    if (hasFourCc && std::memcmp(fourCc, "DXT1", 4) == 0)
    {
        const size_t bx = (static_cast<size_t>(width) + 3u) / 4u;
        const size_t by = (static_cast<size_t>(height) + 3u) / 4u;
        if (len < dataOffset + bx * by * 8u)
            return false;

        out.width = static_cast<int>(width);
        out.height = static_cast<int>(height);
        out.rgba.assign(static_cast<size_t>(width) * static_cast<size_t>(height) * 4u, 0u);

        size_t off = dataOffset;
        for (size_t ty = 0; ty < by; ++ty)
        {
            for (size_t tx = 0; tx < bx; ++tx)
            {
                uint8_t colors[4][4]{};
                detail::DecodeBc1ColorBlock(bytes + off, true, colors);
                const uint32_t cBits = detail::ReadU32Le(bytes + off + 4);
                off += 8;

                for (size_t py = 0; py < 4; ++py)
                {
                    const size_t y = ty * 4u + py;
                    if (y >= height)
                        continue;
                    for (size_t px = 0; px < 4; ++px)
                    {
                        const size_t x = tx * 4u + px;
                        if (x >= width)
                            continue;
                        const size_t pi = py * 4u + px;
                        const uint8_t* col = colors[(cBits >> (pi * 2u)) & 3u];
                        const size_t dst = (y * static_cast<size_t>(width) + x) * 4u;
                        out.rgba[dst + 0] = col[0];
                        out.rgba[dst + 1] = col[1];
                        out.rgba[dst + 2] = col[2];
                        out.rgba[dst + 3] = col[3];
                    }
                }
            }
        }
        return true;
    }

    if (hasRgb && rgbBitCount == 32)
    {
        const size_t pixelCount = static_cast<size_t>(width) * static_cast<size_t>(height);
        if (len < dataOffset + pixelCount * 4u)
            return false;

        int rs = 0, gs = 0, bs = 0, as = 0;
        const uint8_t rb = detail::BitCountMask(rMask, rs);
        const uint8_t gb = detail::BitCountMask(gMask, gs);
        const uint8_t bb = detail::BitCountMask(bMask, bs);
        const uint8_t ab = detail::BitCountMask(aMask, as);
        if (rb == 0 || gb == 0 || bb == 0)
            return false;

        out.width = static_cast<int>(width);
        out.height = static_cast<int>(height);
        out.rgba.resize(pixelCount * 4u);

        auto extract = [](uint32_t v, uint32_t mask, int shift, uint8_t bits) -> uint8_t
        {
            if (mask == 0 || bits == 0)
                return 255u;
            const uint32_t raw = (v & mask) >> shift;
            const uint32_t maxVal = (1u << bits) - 1u;
            return static_cast<uint8_t>((raw * 255u + maxVal / 2u) / maxVal);
        };

        for (size_t i = 0; i < pixelCount; ++i)
        {
            const uint32_t px = detail::ReadU32Le(bytes + dataOffset + i * 4u);
            out.rgba[i * 4u + 0] = extract(px, rMask, rs, rb);
            out.rgba[i * 4u + 1] = extract(px, gMask, gs, gb);
            out.rgba[i * 4u + 2] = extract(px, bMask, bs, bb);
            out.rgba[i * 4u + 3] = (pfFlags & 0x1u) ? extract(px, aMask, as, ab) : 255u;
        }
        return true;
    }

    return false;
}

inline DecodedRgbaImage CropToOpaqueBounds(const DecodedRgbaImage& src, uint8_t alphaThreshold = 8)
{
    if (src.width <= 0 || src.height <= 0 ||
        src.rgba.size() != static_cast<size_t>(src.width) * static_cast<size_t>(src.height) * 4u)
    {
        return {};
    }

    int minX = src.width;
    int minY = src.height;
    int maxX = -1;
    int maxY = -1;
    for (int y = 0; y < src.height; ++y)
    {
        for (int x = 0; x < src.width; ++x)
        {
            const size_t idx = (static_cast<size_t>(y) * static_cast<size_t>(src.width) + static_cast<size_t>(x)) * 4u;
            if (src.rgba[idx + 3] > alphaThreshold)
            {
                minX = std::min(minX, x);
                minY = std::min(minY, y);
                maxX = std::max(maxX, x);
                maxY = std::max(maxY, y);
            }
        }
    }

    if (maxX < minX || maxY < minY)
        return src;

    DecodedRgbaImage out;
    out.width = maxX - minX + 1;
    out.height = maxY - minY + 1;
    out.rgba.resize(static_cast<size_t>(out.width) * static_cast<size_t>(out.height) * 4u);
    for (int y = 0; y < out.height; ++y)
    {
        const size_t srcOff = (static_cast<size_t>(minY + y) * static_cast<size_t>(src.width) + static_cast<size_t>(minX)) * 4u;
        const size_t dstOff = static_cast<size_t>(y) * static_cast<size_t>(out.width) * 4u;
        std::memcpy(out.rgba.data() + dstOff, src.rgba.data() + srcOff, static_cast<size_t>(out.width) * 4u);
    }
    return out;
}

inline DecodedRgbaImage PreprocessLineArtIconWithOutline(
    const DecodedRgbaImage& src,
    float strokeRadiusPx = 2.0f,
    float outlineRadiusPx = 5.0f,
    uint8_t strokeR = 146,
    uint8_t strokeG = 238,
    uint8_t strokeB = 246,
    uint8_t outlineR = 6,
    uint8_t outlineG = 10,
    uint8_t outlineB = 14,
    uint8_t outlineA = 245)
{
    if (src.width <= 0 || src.height <= 0 ||
        src.rgba.size() != static_cast<size_t>(src.width) * static_cast<size_t>(src.height) * 4u)
    {
        return {};
    }

    const int pad = static_cast<int>(std::ceil(std::max(0.0f, strokeRadiusPx) + std::max(0.0f, outlineRadiusPx))) + 2;
    const int pw = src.width + pad * 2;
    const int ph = src.height + pad * 2;
    const size_t total = static_cast<size_t>(pw) * static_cast<size_t>(ph);

    std::vector<float> padAlpha(total, 0.0f);
    for (int y = 0; y < src.height; ++y)
    {
        for (int x = 0; x < src.width; ++x)
        {
            const size_t srcIdx = (static_cast<size_t>(y) * static_cast<size_t>(src.width) + static_cast<size_t>(x)) * 4u;
            const size_t dstIdx = static_cast<size_t>(y + pad) * static_cast<size_t>(pw) + static_cast<size_t>(x + pad);
            padAlpha[dstIdx] = static_cast<float>(src.rgba[srcIdx + 3]) / 255.0f;
        }
    }

    auto dilateAlpha = [](const std::vector<float>& in, int w, int h, float radius) -> std::vector<float>
    {
        if (radius <= 0.01f)
            return in;
        const int rCeil = static_cast<int>(std::ceil(radius));
        struct Tap { int dx; int dy; float w; };
        std::vector<Tap> taps;
        taps.reserve(static_cast<size_t>((rCeil * 2 + 1) * (rCeil * 2 + 1)));
        for (int dy = -rCeil; dy <= rCeil; ++dy)
        {
            for (int dx = -rCeil; dx <= rCeil; ++dx)
            {
                const float d = std::hypot(static_cast<float>(dx), static_cast<float>(dy));
                const float wgt = std::clamp(radius - d + 0.5f, 0.0f, 1.0f);
                if (wgt > 0.01f)
                    taps.push_back({ dx, dy, wgt });
            }
        }
        std::vector<float> out(in.size(), 0.0f);
        for (int y = 0; y < h; ++y)
        {
            for (int x = 0; x < w; ++x)
            {
                float best = 0.0f;
                for (const Tap& t : taps)
                {
                    const int sx = x + t.dx;
                    const int sy = y + t.dy;
                    if (sx < 0 || sx >= w || sy < 0 || sy >= h)
                        continue;
                    const float a = in[static_cast<size_t>(sy) * static_cast<size_t>(w) + static_cast<size_t>(sx)] * t.w;
                    if (a > best)
                    {
                        best = a;
                        if (best >= 0.999f)
                            break;
                    }
                }
                out[static_cast<size_t>(y) * static_cast<size_t>(w) + static_cast<size_t>(x)] = best;
            }
        }
        return out;
    };

    const std::vector<float> strokeAlpha = dilateAlpha(padAlpha, pw, ph, strokeRadiusPx);
    const std::vector<float> outlineAlpha = dilateAlpha(strokeAlpha, pw, ph, outlineRadiusPx);

    DecodedRgbaImage out;
    out.width = pw;
    out.height = ph;
    out.rgba.assign(total * 4u, 0u);

    const float bgMaxA = static_cast<float>(outlineA) / 255.0f;
    for (size_t i = 0; i < total; ++i)
    {
        const float sa = std::clamp(strokeAlpha[i], 0.0f, 1.0f);
        const float ba = std::clamp(outlineAlpha[i], 0.0f, 1.0f) * bgMaxA;
        const float oa = sa + ba * (1.0f - sa);
        if (oa <= 0.001f)
            continue;
        const float fgW = sa;
        const float bgW = ba * (1.0f - sa);
        out.rgba[i * 4u + 0] = static_cast<uint8_t>(std::clamp(static_cast<int>(std::lround((static_cast<float>(strokeR) * fgW + static_cast<float>(outlineR) * bgW) / oa)), 0, 255));
        out.rgba[i * 4u + 1] = static_cast<uint8_t>(std::clamp(static_cast<int>(std::lround((static_cast<float>(strokeG) * fgW + static_cast<float>(outlineG) * bgW) / oa)), 0, 255));
        out.rgba[i * 4u + 2] = static_cast<uint8_t>(std::clamp(static_cast<int>(std::lround((static_cast<float>(strokeB) * fgW + static_cast<float>(outlineB) * bgW) / oa)), 0, 255));
        out.rgba[i * 4u + 3] = static_cast<uint8_t>(std::clamp(static_cast<int>(std::lround(oa * 255.0f)), 0, 255));
    }
    return out;
}
} // namespace CoopPreyUiIcons
