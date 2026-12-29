#include "CoopAuthoredWorldPickups.h"

#include <cctype>
#include <cmath>
#include <cstdlib>
#include <string>
#include <unordered_set>

namespace CoopAuthoredWorldPickups
{
namespace
{
std::string ToLowerAscii(std::string_view value)
{
    std::string out;
    out.reserve(value.size());
    for (char ch : value)
        out.push_back(static_cast<char>(std::tolower(static_cast<unsigned char>(ch))));
    return out;
}

bool ExtractAttribute(std::string_view tag, std::string_view attrName, std::string_view& outValue)
{
    size_t pos = 0;
    while (pos < tag.size())
    {
        const size_t found = tag.find(attrName, pos);
        if (found == std::string_view::npos)
            return false;

        const bool validStart = found > 0 && std::isspace(static_cast<unsigned char>(tag[found - 1]));
        const size_t eqPos = found + attrName.size();
        if (validStart && eqPos + 1 < tag.size() && tag[eqPos] == '=' && tag[eqPos + 1] == '"')
        {
            const size_t valueStart = eqPos + 2;
            const size_t valueEnd = tag.find('"', valueStart);
            if (valueEnd == std::string_view::npos)
                return false;
            outValue = tag.substr(valueStart, valueEnd - valueStart);
            return true;
        }
        pos = found + 1;
    }
    return false;
}

bool ParseHexGuid(std::string_view text, uint64_t& outGuid)
{
    if (text.empty() || text.size() > 16)
        return false;
    uint64_t value = 0;
    for (char ch : text)
    {
        uint64_t digit = 0;
        if (ch >= '0' && ch <= '9')
            digit = static_cast<uint64_t>(ch - '0');
        else if (ch >= 'a' && ch <= 'f')
            digit = static_cast<uint64_t>(ch - 'a' + 10);
        else if (ch >= 'A' && ch <= 'F')
            digit = static_cast<uint64_t>(ch - 'A' + 10);
        else
            return false;
        value = (value << 4) | digit;
    }
    if (value == 0)
        return false;
    outGuid = value;
    return true;
}

bool ParseFloatToken(std::string_view text, float& outValue)
{
    if (text.empty())
        return false;
    std::string copy(text);
    char* endPtr = nullptr;
    const float parsed = std::strtof(copy.c_str(), &endPtr);
    if (endPtr != copy.c_str() + copy.size() || !std::isfinite(parsed))
        return false;
    outValue = parsed;
    return true;
}

bool ParseCommaFloats(std::string_view text, float* outValues, size_t count)
{
    size_t start = 0;
    for (size_t i = 0; i < count; ++i)
    {
        const size_t comma = text.find(',', start);
        if (i + 1 < count)
        {
            if (comma == std::string_view::npos)
                return false;
            if (!ParseFloatToken(text.substr(start, comma - start), outValues[i]))
                return false;
            start = comma + 1;
        }
        else
        {
            if (comma != std::string_view::npos)
                return false;
            if (!ParseFloatToken(text.substr(start), outValues[i]))
                return false;
        }
    }
    return true;
}

bool IsWhitelistedWeaponClass(std::string_view entityClass)
{
    return entityClass == "ArkWeaponWrench" ||
           entityClass == "ArkWeaponGooGun" ||
           entityClass == "ArkWeaponPistol" ||
           entityClass == "ArkWeaponShotgun" ||
           entityClass == "ArkWeaponStunGun" ||
           entityClass == "ArkWeaponInstalaser" ||
           entityClass == "ArkWeaponToyGun";
}

bool IsExcludedLayer(std::string_view layer)
{
    if (layer.empty())
        return false;
    const std::string lower = ToLowerAscii(layer);
    return lower.find("coralphase2") != std::string::npos ||
           lower.find("apex") != std::string::npos ||
           lower.find("endgame") != std::string::npos;
}

bool IsNonZeroParentId(std::string_view parentId)
{
    if (parentId.empty())
        return false;
    for (char ch : parentId)
    {
        if (ch != '0' && !std::isspace(static_cast<unsigned char>(ch)))
            return true;
    }
    return false;
}
} // namespace

std::string BuildMissionXmlPakPath(std::string_view normalizedLevelName)
{
    std::string level = ToLowerAscii(normalizedLevelName);
    for (char& ch : level)
    {
        if (ch == '\\')
            ch = '/';
    }
    while (!level.empty() && level.front() == '/')
        level.erase(level.begin());
    while (!level.empty() && level.back() == '/')
        level.pop_back();
    if (level.empty())
        return {};
    if (level.rfind("levels/", 0) == 0)
        return level + "/mission_mission0.xml";
    return "levels/" + level + "/mission_mission0.xml";
}

std::vector<Entry> ParseMissionXml(std::string_view xml)
{
    std::vector<Entry> entries;
    std::unordered_set<uint64_t> seenGuids;

    size_t pos = 0;
    while (pos < xml.size())
    {
        const size_t open = xml.find("<Entity", pos);
        if (open == std::string_view::npos)
            break;

        const size_t afterKeyword = open + 7;
        if (afterKeyword >= xml.size() || !std::isspace(static_cast<unsigned char>(xml[afterKeyword])))
        {
            pos = afterKeyword;
            continue;
        }

        const size_t close = xml.find('>', afterKeyword);
        if (close == std::string_view::npos)
            break;

        const std::string_view tag = xml.substr(open, close - open + 1);
        pos = close + 1;

        std::string_view entityClass;
        if (!ExtractAttribute(tag, "EntityClass", entityClass))
            continue;

        const bool isWeapon = IsWhitelistedWeaponClass(entityClass);
        const bool isPsychoscope = entityClass == "ArkPsychoscope";
        const bool isNeuromodCalibration =
            entityClass == "ArkFruitTree" &&
            (tag.find("ArkPickups.Player.Neuromod_Calibration") != std::string_view::npos);
        const bool isNeuromod = entityClass == "ArkNeuroMod" || isNeuromodCalibration;
        if (!isWeapon && !isPsychoscope && !isNeuromod)
            continue;

        std::string_view archetype;
        if (!ExtractAttribute(tag, "Archetype", archetype) || archetype.rfind("ArkPickups.", 0) != 0)
            continue;
        if (isNeuromodCalibration && archetype != "ArkPickups.Player.Neuromod_Calibration")
            continue;

        std::string_view hiddenInGame;
        if (ExtractAttribute(tag, "HiddenInGame", hiddenInGame) && hiddenInGame == "1")
            continue;

        std::string_view parentId;
        if (ExtractAttribute(tag, "ParentId", parentId) && IsNonZeroParentId(parentId))
            continue;

        std::string_view layer;
        if (ExtractAttribute(tag, "Layer", layer) && IsExcludedLayer(layer))
            continue;

        std::string_view guidText;
        uint64_t guid = 0;
        if (!ExtractAttribute(tag, "EntityGuid", guidText) || !ParseHexGuid(guidText, guid))
            continue;

        if (!seenGuids.insert(guid).second)
            continue;

        std::string_view posText;
        float posValues[3] = {0.0f, 0.0f, 0.0f};
        if (!ExtractAttribute(tag, "Pos", posText) || !ParseCommaFloats(posText, posValues, 3))
            continue;

        float rotValues[4] = {1.0f, 0.0f, 0.0f, 0.0f};
        std::string_view rotText;
        if (ExtractAttribute(tag, "Rotate", rotText))
        {
            if (!ParseCommaFloats(rotText, rotValues, 4))
            {
                rotValues[0] = 1.0f;
                rotValues[1] = 0.0f;
                rotValues[2] = 0.0f;
                rotValues[3] = 0.0f;
            }
        }

        std::string_view name;
        ExtractAttribute(tag, "Name", name);

        std::string_view hiddenInNodes;
        const bool isHiddenInNodes = ExtractAttribute(tag, "HiddenInNodes", hiddenInNodes) && hiddenInNodes == "1";

        Entry entry;
        entry.entityGuid = guid;
        entry.entityClass.assign(entityClass.data(), entityClass.size());
        entry.archetype.assign(archetype.data(), archetype.size());
        entry.name.assign(name.data(), name.size());
        entry.posX = posValues[0];
        entry.posY = posValues[1];
        entry.posZ = posValues[2];
        entry.rotW = rotValues[0];
        entry.rotX = rotValues[1];
        entry.rotY = rotValues[2];
        entry.rotZ = rotValues[3];
        entry.isWeapon = isWeapon;
        entry.isPsychoscope = isPsychoscope;
        entry.isNeuromod = isNeuromod;
        entry.isNeuromodCalibration = isNeuromodCalibration;
        entry.hiddenInNodes = isHiddenInNodes;
        entries.push_back(std::move(entry));
    }

    return entries;
}
} // namespace CoopAuthoredWorldPickups
