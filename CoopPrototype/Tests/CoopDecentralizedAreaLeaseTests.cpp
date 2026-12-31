#include "../Src/CoopAreaObjectJournal.h"

#include <cstdio>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>

namespace
{
int g_failures = 0;

void Expect(bool condition, const char* message)
{
    if (!condition)
    {
        std::cerr << "FAIL: " << message << "\n";
        ++g_failures;
    }
}

CoopProtocol::AreaObjectEventPacket MakeEvent(
    uint64_t eventId,
    uint64_t levelId,
    uint64_t targetGuid,
    uint16_t eventKind,
    uint16_t value,
    uint32_t worldEpoch,
    uint64_t hostSaveKeyHash,
    uint32_t postVersion)
{
    CoopProtocol::AreaObjectEventPacket p = {};
    p.magic = CoopProtocol::kPacketMagic;
    p.version = CoopProtocol::kProtocolVersion;
    p.type = static_cast<uint16_t>(CoopProtocol::PacketType::AreaObjectEvent);
    p.eventId = eventId;
    p.levelId = levelId;
    p.targetGuid = targetGuid;
    p.eventKind = eventKind;
    p.value = value;
    p.worldEpoch = worldEpoch;
    p.hostSaveKeyHash = hostSaveKeyHash;
    p.postVersion = postVersion;
    return p;
}
} // namespace

int main()
{
    const std::string lobby = "campaign/research/lobby";
    const std::string labs = "campaign/research/prototype";

    CoopAreaObjectJournal shadow;
    Expect(!shadow.HasEntriesForLevel(lobby), "empty journal reports no lobby entries");
    Expect(!shadow.HasEntriesForLevel(labs), "empty journal reports no labs entries");

    const auto doorOpen = MakeEvent(
        101, 1001, 50001, CoopProtocol::kAreaObjectEventDoorOpen, 1, 2, 0xABC123ull, 1);
    const auto doorClose = MakeEvent(
        102, 1001, 50001, CoopProtocol::kAreaObjectEventDoorOpen, 0, 2, 0xABC123ull, 2);
    const auto staleDoor = MakeEvent(
        103, 1001, 50001, CoopProtocol::kAreaObjectEventDoorOpen, 1, 2, 0xABC123ull, 1);
    const auto labsDoor = MakeEvent(
        201, 2002, 60001, CoopProtocol::kAreaObjectEventDoorOpen, 1, 2, 0xABC123ull, 1);

    Expect(shadow.Record(lobby, doorOpen), "record lobby doorOpen");
    Expect(shadow.Record(lobby, doorClose), "record lobby doorClose supersedes doorOpen");
    Expect(shadow.Record(lobby, staleDoor), "record stale lobby door ignored safely");
    Expect(shadow.Record(labs, labsDoor), "record labs door");
    Expect(shadow.HasEntriesForLevel(lobby), "journal reports lobby entries");
    Expect(shadow.HasEntriesForLevel(labs), "journal reports labs entries");
    Expect(shadow.GetEntryCount() == 2, "entry count tracks one deduplicated entry per level");

    // Export lobby JSONL and replay into a fresh journal (simulating Host crash fallback).
    const std::filesystem::path tempPath =
        std::filesystem::temp_directory_path() / "coop_decentralized_area_lease_test.jsonl";
    {
        std::ofstream out(tempPath, std::ios::binary | std::ios::trunc);
        out << "{\"type\":\"area_journal_summary\",\"levels\":1,\"dirtyEntities\":0}\n";
        Expect(shadow.ExportLevelJsonl(lobby, out), "export lobby jsonl");
    }

    CoopAreaObjectJournal replayed;
    std::vector<CoopProtocol::AreaObjectEventPacket> applied;
    CoopAreaObjectJournal::ReplayStats stats;
    const bool replayOk = replayed.ReplayLevelJsonl(
        tempPath,
        lobby,
        [&](const CoopProtocol::AreaObjectEventPacket& pkt, std::string& detail)
        {
            applied.push_back(pkt);
            detail = "ok";
            return true;
        },
        stats);
    std::filesystem::remove(tempPath);

    Expect(replayOk, "replay lobby jsonl succeeded");
    Expect(stats.applied == 1, "replayed exactly one lobby entry");
    Expect(applied.size() == 1 && applied[0].eventId == 102 && applied[0].value == 0 && applied[0].postVersion == 2,
        "replayed latest doorClose state instead of stale doorOpen");
    Expect(replayed.HasEntriesForLevel(lobby), "replayed journal records lobby entry");

    // ClearLevel for lobby must replace lobby without touching labs.
    shadow.ClearLevel(lobby);
    Expect(!shadow.HasEntriesForLevel(lobby), "ClearLevel removes lobby entries");
    Expect(shadow.HasEntriesForLevel(labs), "ClearLevel preserves labs entries");
    Expect(shadow.GetEntryCount() == 1, "only labs entry remains");

    if (g_failures != 0)
        return 1;
    std::cout << "CoopDecentralizedAreaLeaseTests: ALL PASSED\n";
    return 0;
}
