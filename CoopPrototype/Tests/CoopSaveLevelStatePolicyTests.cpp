#include "../Src/CoopSaveLevelStatePolicy.h"

#include <cassert>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <string>
#include <unordered_set>
#include <vector>

namespace
{
void WriteDummy(const std::filesystem::path& path, const std::string& content)
{
    std::filesystem::create_directories(path.parent_path());
    std::ofstream out(path, std::ios::binary | std::ios::trunc);
    assert(out.is_open());
    out << content;
}

std::string ReadAll(const std::filesystem::path& path)
{
    std::ifstream in(path, std::ios::binary);
    assert(in.is_open());
    return std::string(std::istreambuf_iterator<char>(in), std::istreambuf_iterator<char>());
}

void TestCampaignSlotParsing()
{
    int slot = -1;
    assert(CoopSaveLevelStatePolicy::TryParseCampaignSlotFromSavePath(
        "C:\\Users\\null234\\Saved Games\\Arkane Studios\\Prey\\SaveGames\\Campaign1\\autosave2\\save.CSF", slot));
    assert(slot == 1);

    assert(CoopSaveLevelStatePolicy::TryParseCampaignSlotFromSavePath(
        "%USER%/SaveGames/Campaign0/autosave0/save.CSF", slot));
    assert(slot == 0);

    assert(CoopSaveLevelStatePolicy::TryParseCampaignSlotFromSavePath(
        "/saves/campaign2/manual5", slot));
    assert(slot == 2);

    assert(CoopSaveLevelStatePolicy::TryParseCampaignSlotFromSavePath(
        "Campaign1/autosave2/save.CSF", slot));
    assert(slot == 1);

    assert(!CoopSaveLevelStatePolicy::TryParseCampaignSlotFromSavePath(
        "C:\\Saves\\Campaign3\\autosave0\\save.CSF", slot));
    assert(slot == -1);

    assert(!CoopSaveLevelStatePolicy::TryParseCampaignSlotFromSavePath(
        "C:\\Saves\\Campaign9\\autosave0\\save.CSF", slot));

    assert(!CoopSaveLevelStatePolicy::TryParseCampaignSlotFromSavePath(
        "CoopHostSnapshot", slot));

    assert(!CoopSaveLevelStatePolicy::TryParseCampaignSlotFromSavePath(
        "C:\\Prey\\CoopPrototype\\ClientSessionSaves\\HostWorld_00000001\\slot\\save.CSF", slot));

    assert(!CoopSaveLevelStatePolicy::TryParseCampaignSlotFromSavePath(
        "C:\\Saves\\mycampaign1\\autosave0\\save.CSF", slot));
}

void TestLevelFilePredicates()
{
    assert(CoopSaveLevelStatePolicy::IsCoopLevelStateFileName("prototype.level"));
    assert(CoopSaveLevelStatePolicy::IsCoopLevelStateFileName("PROTOTYPE.LEVEL"));
    assert(!CoopSaveLevelStatePolicy::IsCoopLevelStateFileName(".level"));
    assert(!CoopSaveLevelStatePolicy::IsCoopLevelStateFileName("save.CSF"));
    assert(!CoopSaveLevelStatePolicy::IsCoopLevelStateFileName("save.meta"));
    assert(!CoopSaveLevelStatePolicy::IsCoopLevelStateFileName("sub/prototype.level"));
    assert(!CoopSaveLevelStatePolicy::IsCoopLevelStateFileName("sub\\prototype.level"));

    assert(CoopSaveLevelStatePolicy::IsCoopLevelStateSideFileName("prototype.level"));
    assert(CoopSaveLevelStatePolicy::IsCoopLevelStateSideFileName("lobby.meta"));
    assert(CoopSaveLevelStatePolicy::IsCoopLevelStateSideFileName("Lobby.META"));
    assert(!CoopSaveLevelStatePolicy::IsCoopLevelStateSideFileName("save.meta"));
    assert(!CoopSaveLevelStatePolicy::IsCoopLevelStateSideFileName("SAVE.META"));
    assert(!CoopSaveLevelStatePolicy::IsCoopLevelStateSideFileName("save.CSF"));
    assert(!CoopSaveLevelStatePolicy::IsCoopLevelStateSideFileName("coop_client_levelstate_bridge.marker"));
}

void TestDepartedLevelStemAndPreservation()
{
    assert(CoopSaveLevelStatePolicy::ExtractLevelStateStemFromLevelName("campaign/research/lobby") == "lobby");
    assert(CoopSaveLevelStatePolicy::ExtractLevelStateStemFromLevelName("Campaign\\Research\\Prototype/") == "prototype");
    assert(CoopSaveLevelStatePolicy::ExtractLevelStateStemFromLevelName("lobby") == "lobby");
    assert(CoopSaveLevelStatePolicy::ExtractLevelStateStemFromLevelName("-").empty());
    assert(CoopSaveLevelStatePolicy::ExtractLevelStateStemFromLevelName("unknown").empty());
    assert(CoopSaveLevelStatePolicy::ExtractLevelStateStemFromLevelName("").empty());

    assert(CoopSaveLevelStatePolicy::ShouldPreserveDepartedLevelFile("lobby.level", "lobby"));
    assert(CoopSaveLevelStatePolicy::ShouldPreserveDepartedLevelFile("LOBBY.META", "campaign/research/lobby"));
    assert(!CoopSaveLevelStatePolicy::ShouldPreserveDepartedLevelFile("prototype.level", "lobby"));
    assert(!CoopSaveLevelStatePolicy::ShouldPreserveDepartedLevelFile("save.meta", "lobby"));
    assert(!CoopSaveLevelStatePolicy::ShouldPreserveDepartedLevelFile("lobby.level", ""));
}

void TestSimulatedFallbackMergeAndBridgeStaging()
{
    const auto tempRoot = std::filesystem::temp_directory_path() / "coop-save-levelstate-policy-test";
    std::error_code ec;
    std::filesystem::remove_all(tempRoot, ec);

    // Simulate host fallback merge priority: slotDir > campaignTempDir > loadedSlotDir.
    const auto slotDir = tempRoot / "CoopHostSnapshot";
    const auto campaignTempDir = tempRoot / "Campaign1" / "temp";
    const auto loadedSlotDir = tempRoot / "Campaign1" / "autosave2";
    WriteDummy(slotDir / "save.CSF", "csf-snapshot");
    WriteDummy(slotDir / "save.meta", "meta-snapshot");
    WriteDummy(slotDir / "lobby.level", "lobby-from-slot");
    WriteDummy(campaignTempDir / "lobby.level", "lobby-from-temp");
    WriteDummy(campaignTempDir / "prototype.level", "proto-from-temp");
    WriteDummy(campaignTempDir / "ignored.meta", "not-included-by-fallback");
    WriteDummy(loadedSlotDir / "prototype.level", "proto-from-loaded");
    WriteDummy(loadedSlotDir / "exterior.level", "ext-from-loaded");

    std::unordered_set<std::string> included;
    std::vector<std::pair<std::string, std::string>> merged;
    auto collect = [&](const std::filesystem::path& dir, bool onlyLevel)
    {
        for (const auto& entry : std::filesystem::directory_iterator(dir))
        {
            if (!entry.is_regular_file())
                continue;
            const std::string name = entry.path().filename().string();
            if (onlyLevel && !CoopSaveLevelStatePolicy::IsCoopLevelStateFileName(name))
                continue;
            const std::string lower = CoopSaveLevelStatePolicy::NormalizeLowerSlash(name);
            if (!included.insert(lower).second)
                continue;
            merged.emplace_back(lower, ReadAll(entry.path()));
        }
    };
    collect(slotDir, false);
    collect(campaignTempDir, true);
    collect(loadedSlotDir, true);

    assert(merged.size() == 5);
    assert(included.count("ignored.meta") == 0);
    auto findContent = [&](const std::string& name) -> std::string
    {
        for (const auto& kv : merged)
            if (kv.first == name)
                return kv.second;
        return {};
    };
    assert(findContent("lobby.level") == "lobby-from-slot");
    assert(findContent("prototype.level") == "proto-from-temp");
    assert(findContent("exterior.level") == "ext-from-loaded");

    // Simulate client bridge staging: prune stale, preserve departed lobby, copy host prototype.
    const auto coopTemp = tempRoot / "coop_temp";
    const auto arkTemp = tempRoot / "ark_temp";
    WriteDummy(coopTemp / "lobby.level", "lobby-join-time");
    WriteDummy(coopTemp / "prototype.level", "proto-host-state");
    WriteDummy(arkTemp / "lobby.level", "lobby-fresh-departed");
    WriteDummy(arkTemp / "lobby.meta", "lobby-fresh-meta");
    WriteDummy(arkTemp / "stale_sp.level", "stale-sp-garbage");
    WriteDummy(arkTemp / "stale_sp.meta", "stale-sp-meta");
    WriteDummy(arkTemp / "save.meta", "keep-non-levelstate");

    const std::string departedStem = CoopSaveLevelStatePolicy::ExtractLevelStateStemFromLevelName("campaign/research/lobby");
    for (const auto& entry : std::filesystem::directory_iterator(arkTemp))
    {
        const std::string name = entry.path().filename().string();
        if (CoopSaveLevelStatePolicy::IsCoopLevelStateSideFileName(name) &&
            !CoopSaveLevelStatePolicy::ShouldPreserveDepartedLevelFile(name, departedStem))
        {
            std::filesystem::remove(entry.path());
        }
    }
    for (const auto& entry : std::filesystem::directory_iterator(coopTemp))
    {
        const std::string name = entry.path().filename().string();
        const auto target = arkTemp / name;
        if (CoopSaveLevelStatePolicy::ShouldPreserveDepartedLevelFile(name, departedStem) &&
            std::filesystem::is_regular_file(target))
        {
            continue;
        }
        std::filesystem::copy_file(entry.path(), target, std::filesystem::copy_options::overwrite_existing);
    }

    assert(!std::filesystem::exists(arkTemp / "stale_sp.level"));
    assert(!std::filesystem::exists(arkTemp / "stale_sp.meta"));
    assert(std::filesystem::exists(arkTemp / "save.meta"));
    assert(ReadAll(arkTemp / "lobby.level") == "lobby-fresh-departed");
    assert(ReadAll(arkTemp / "lobby.meta") == "lobby-fresh-meta");
    assert(ReadAll(arkTemp / "prototype.level") == "proto-host-state");

    std::filesystem::remove_all(tempRoot, ec);
}
} // namespace

int main()
{
    TestCampaignSlotParsing();
    TestLevelFilePredicates();
    TestDepartedLevelStemAndPreservation();
    TestSimulatedFallbackMergeAndBridgeStaging();
    std::cout << "PASS CoopSaveLevelStatePolicyTests\n";
    return 0;
}
