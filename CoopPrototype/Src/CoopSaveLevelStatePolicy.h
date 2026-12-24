#pragma once

#include <cctype>
#include <string>
#include <string_view>

namespace CoopSaveLevelStatePolicy
{
inline std::string NormalizeLowerSlash(std::string_view input)
{
    std::string out;
    out.reserve(input.size());
    for (char ch : input)
    {
        if (ch == '\\')
            out.push_back('/');
        else
            out.push_back(static_cast<char>(std::tolower(static_cast<unsigned char>(ch))));
    }
    return out;
}

inline bool TryParseCampaignSlotFromSavePath(std::string_view savePath, int& outSlot)
{
    outSlot = -1;
    if (savePath.empty())
        return false;

    const std::string normalized = NormalizeLowerSlash(savePath);
    size_t pos = 0;
    while (pos < normalized.size())
    {
        while (pos < normalized.size() && normalized[pos] == '/')
            ++pos;
        if (pos >= normalized.size())
            break;

        const size_t end = normalized.find('/', pos);
        const std::string_view part(
            normalized.data() + pos,
            (end == std::string::npos ? normalized.size() : end) - pos);

        if (part == "campaign0")
        {
            outSlot = 0;
            return true;
        }
        if (part == "campaign1")
        {
            outSlot = 1;
            return true;
        }
        if (part == "campaign2")
        {
            outSlot = 2;
            return true;
        }

        if (end == std::string::npos)
            break;
        pos = end + 1;
    }

    return false;
}

inline bool IsCoopLevelStateFileName(std::string_view fileName)
{
    if (fileName.size() <= 6)
        return false;
    if (fileName.find('/') != std::string_view::npos || fileName.find('\\') != std::string_view::npos)
        return false;

    const std::string lower = NormalizeLowerSlash(fileName);
    constexpr std::string_view kSuffix = ".level";
    return lower.size() > kSuffix.size() &&
        lower.compare(lower.size() - kSuffix.size(), kSuffix.size(), kSuffix) == 0;
}

inline bool IsCoopLevelStateSideFileName(std::string_view fileName)
{
    if (fileName.empty())
        return false;
    if (fileName.find('/') != std::string_view::npos || fileName.find('\\') != std::string_view::npos)
        return false;

    const std::string lower = NormalizeLowerSlash(fileName);
    if (lower == "save.meta")
        return false;

    constexpr std::string_view kLevelSuffix = ".level";
    if (lower.size() > kLevelSuffix.size() &&
        lower.compare(lower.size() - kLevelSuffix.size(), kLevelSuffix.size(), kLevelSuffix) == 0)
    {
        return true;
    }

    constexpr std::string_view kMetaSuffix = ".meta";
    return lower.size() > kMetaSuffix.size() &&
        lower.compare(lower.size() - kMetaSuffix.size(), kMetaSuffix.size(), kMetaSuffix) == 0;
}

inline std::string ExtractLevelStateStemFromLevelName(std::string_view normalizedLevelName)
{
    std::string lower = NormalizeLowerSlash(normalizedLevelName);
    while (!lower.empty() && lower.back() == '/')
        lower.pop_back();
    if (lower.empty())
        return {};

    const size_t slash = lower.rfind('/');
    std::string stem = (slash == std::string::npos) ? lower : lower.substr(slash + 1);
    while (!stem.empty() && (stem.back() == ' ' || stem.back() == '\t' || stem.back() == '\r' || stem.back() == '\n'))
        stem.pop_back();
    if (stem.empty() || stem == "-" || stem == "unknown")
        return {};

    return stem;
}

inline bool ShouldPreserveDepartedLevelFile(std::string_view fileName, std::string_view departedLevelStem)
{
    if (fileName.empty() || departedLevelStem.empty())
        return false;
    if (fileName.find('/') != std::string_view::npos || fileName.find('\\') != std::string_view::npos)
        return false;

    const std::string lowerFile = NormalizeLowerSlash(fileName);
    const std::string lowerStem = ExtractLevelStateStemFromLevelName(departedLevelStem);
    if (lowerStem.empty())
        return false;

    return lowerFile == (lowerStem + ".level") || lowerFile == (lowerStem + ".meta");
}
} // namespace CoopSaveLevelStatePolicy
