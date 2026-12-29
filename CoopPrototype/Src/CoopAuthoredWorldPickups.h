#pragma once

#include <cstdint>
#include <string>
#include <string_view>
#include <vector>

namespace CoopAuthoredWorldPickups
{
struct Entry
{
    uint64_t entityGuid = 0;
    std::string entityClass;
    std::string archetype;
    std::string name;
    float posX = 0.0f;
    float posY = 0.0f;
    float posZ = 0.0f;
    float rotW = 1.0f;
    float rotX = 0.0f;
    float rotY = 0.0f;
    float rotZ = 0.0f;
    bool isWeapon = false;
    bool isPsychoscope = false;
    bool isNeuromod = false;
    bool isNeuromodCalibration = false;
    bool hiddenInNodes = false;
};

std::string BuildMissionXmlPakPath(std::string_view normalizedLevelName);
std::vector<Entry> ParseMissionXml(std::string_view xml);
} // namespace CoopAuthoredWorldPickups
