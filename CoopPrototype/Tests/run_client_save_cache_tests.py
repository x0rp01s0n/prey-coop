#!/usr/bin/env python3
"""Check client area-cache routing and received native save isolation."""

import os
from pathlib import Path
import shlex
import subprocess
import tempfile


src = Path(__file__).resolve().parents[1] / "Src"
source = (src / "ModMain.cpp").read_text()


def region(start, end):
    offset = source.index(start)
    return source[offset:source.index(end, offset)]


def function(signature):
    offset = source.index(signature)
    return source[offset:source.index("\n}", offset) + 2] + "\n"


fixture = r"""
#include "CoopAreaObjectJournal.h"
#include "CoopSaveLevelStatePolicy.h"
#include <algorithm>
#include <array>
#include <cassert>
#include <cctype>
#include <cstdint>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <limits>
#include <sstream>
#include <string>

namespace fs = std::filesystem;
namespace CoopFilesystem
{
    fs::path FromUtf8(const std::string& path) { return path; }
    std::string ToUtf8(const fs::path& path) { return path.string(); }
}

fs::path testRoot;
fs::path GetPreyProfileRoot() { return testRoot / "Profile"; }
fs::path BuildCoopProcessTempRoot() { return testRoot / "Process"; }
void LogCoop(const std::string&) {}

enum class CoopNetworkMode { Off, Host, Client };
struct ModMain
{
    CoopNetworkMode m_networkMode = CoopNetworkMode::Client;
    uint64_t host = 0;
    std::string m_currentHostSaveStateKey;
    uint64_t m_currentHostTimelineId = 0;
    uint32_t m_localWorldEpoch = 5;
    CoopAreaObjectJournal m_areaObjectJournal;
    std::string m_activeClientCoopSaveSlotDirectory, m_activeClientCoopLevelStateDirectory;
    uint32_t m_activeClientCoopSaveTransferId = 0;
    bool m_clientCoopArkTempBridgeActive = false, m_clientCoopArkTempBridgeNeedsCleanup = false;
    std::string m_clientCoopArkTempBridgePath, m_clientTransitionSavedLevelStem, m_lastClientLevelStateBridgeEvent;
    unsigned m_clientLevelStateBridgeFailures = 0, m_clientLevelStateBridgeSeeds = 0;
    bool m_arkLevelTransitionLoadActive = false, m_localInventoryDirty = false;
    std::string m_localInventoryDirtySaveKey;
    uint64_t m_localInventoryDirtyHostAccountToken = 0;

    bool failBridgeCleanup = false;
    unsigned bridgeCleanupCalls = 0;
    uint64_t GetSessionHostAccountToken() const { return host; }
    void CleanupClientCoopLevelStateBridge(const char*)
    {
        ++bridgeCleanupCalls;
        if (failBridgeCleanup)
            return;
        m_clientCoopArkTempBridgeActive = false;
        m_clientCoopArkTempBridgeNeedsCleanup = false;
        m_clientCoopArkTempBridgePath.clear();
    }
    void ResetAreaJournalTransferState(const char*) {}
    void ResetStoryEventState(const char*) {}
    void ResetAreaObjectEventState(const char*, bool) { m_areaObjectJournal.Reset(); }
    void ReconcileLocalInventoryDirtyForSaveKey(const std::string&) {}
    void ActivateClientCoopSaveSlot(const std::string&, uint32_t, const char*);
    bool SeedClientCoopLevelStateFromSaveSlot(const char*);
    uint64_t HashStoryString(const std::string&) const;
    uint64_t CurrentHostSaveKeyHash() const;
    void SetCurrentHostSaveStateKey(const std::string&, bool);
};
"""
fixture += region("constexpr uint32_t kFnv1aOffsetBasis", "constexpr uint64_t kMaxNativePlayerSnapshotSaveBytes")
for signature in (
    "std::string Hex64(",
    "uint32_t UpdateFnv1a(",
    "bool IsReadableFile(",
    "template<typename T>\nbool WriteBinaryValue(",
    "template<typename T>\nbool ReadBinaryValue(",
    "std::filesystem::path BuildCoopClientSessionSavesRoot(",
    "std::filesystem::path BuildCoopReceivedSaveTransferDirectory(",
    "std::string BuildCoopReceivedSavePath(",
    "std::string SanitizePathComponent(",
    "std::filesystem::path BuildCoopClientLevelStateDirectory(",
    "bool IsSafeCoopSavePackageFileName(",
):
    fixture += function(signature)
fixture += region("constexpr const char* kCoopClientLevelStateBridgeMarker", "bool DirectoryHasRegularFiles(")
for signature in (
    "bool CopyRegularFilesFlat(",
    "uint32_t PruneCoopLevelStateSideFiles(",
    "bool ExtractCoopSavePackageToSlot(",
    "void ModMain::ActivateClientCoopSaveSlot(",
    "bool ModMain::SeedClientCoopLevelStateFromSaveSlot(",
    "uint64_t ModMain::HashStoryString(",
    "uint64_t ModMain::CurrentHostSaveKeyHash(",
    "void ModMain::SetCurrentHostSaveStateKey(",
):
    fixture += function(signature)

fixture += r"""
void Put(const fs::path& path, const std::string& value)
{
    fs::create_directories(path.parent_path());
    std::ofstream(path, std::ios::binary) << value;
}

std::string Get(const fs::path& path)
{
    std::ifstream input(path, std::ios::binary);
    assert(input);
    return {std::istreambuf_iterator<char>(input), std::istreambuf_iterator<char>()};
}

void PackageEntry(std::ofstream& package, const std::string& name, const std::string& data)
{
    const uint32_t checksum = UpdateFnv1a(kFnv1aOffsetBasis,
        reinterpret_cast<const uint8_t*>(data.data()), data.size());
    assert(WriteBinaryValue(package, static_cast<uint16_t>(name.size())));
    assert(WriteBinaryValue(package, static_cast<uint32_t>(data.size())));
    assert(WriteBinaryValue(package, checksum));
    package << name << data;
}

std::string Import(bool includesExterior)
{
    const auto path = testRoot / "downloaded.package";
    {
        std::ofstream package(path, std::ios::binary);
        package.write(kCoopSavePackageMagic.data(), kCoopSavePackageMagic.size());
        assert(WriteBinaryValue(package, kCoopSavePackageVersion));
        assert(WriteBinaryValue(package, uint32_t(includesExterior ? 3 : 2)));
        PackageEntry(package, "save.CSF", "native save");
        PackageEntry(package, "save.meta", "metadata");
        if (includesExterior)
            PackageEntry(package, "exterior.level", "host exterior");
    }
    const auto slot = fs::path(BuildCoopReceivedSavePath(7)).parent_path();
    const auto staleNativeTemp = slot.parent_path() / "temp" / "exterior.level";
    Put(staleNativeTemp, "previous transfer");
    Put(slot / "lobby.level", "previous package");
    std::string save, summary;
    assert(ExtractCoopSavePackageToSlot(path.string(), 7, save, summary));
    assert(fs::path(save).parent_path() == slot);
    assert(!fs::exists(staleNativeTemp) && !fs::exists(slot / "lobby.level"));
    return save;
}

int main(int argc, char** argv)
{
    assert(argc == 2);
    testRoot = argv[1];
    ModMain mod;
    auto active = [&] { return fs::path(mod.m_activeClientCoopLevelStateDirectory); };

    const auto legacy = BuildCoopClientSessionSavesRoot() / "temp" / "exterior.level";
    Put(legacy, "unrelated older session");
    auto save = Import(false);
    mod.ActivateClientCoopSaveSlot(save, 7, "no host identity");
    const auto scratch = active();
    assert(scratch == BuildCoopProcessTempRoot() / "ClientLevelState");
    Put(scratch / "exterior.level", "another direct import");
    mod.ActivateClientCoopSaveSlot(save, 7, "repeated direct import");
    assert(!fs::exists(scratch / "exterior.level"));

    mod.host = 11;
    mod.m_currentHostTimelineId = 12;
    mod.SetCurrentHostSaveStateKey("old", false);
    save = Import(true);
    mod.ActivateClientCoopSaveSlot(save, 7, "complete host package");
    const auto original = active();
    assert(Get(original / "exterior.level") == "host exterior");
    assert(!fs::exists(original / "save.CSF"));
    Put(original / "labs.level", "live client area state");

    CoopProtocol::AreaObjectEventPacket door = {};
    door.eventKind = CoopProtocol::kAreaObjectEventDoorOpen;
    door.eventId = 1;
    door.targetGuid = 2;
    door.levelId = 3;
    door.worldEpoch = mod.m_localWorldEpoch;
    door.hostSaveKeyHash = mod.CurrentHostSaveKeyHash();
    assert(mod.m_areaObjectJournal.Record("labs", door));
    mod.SetCurrentHostSaveStateKey("new", true);
    std::ostringstream liveArea;
    assert(mod.m_areaObjectJournal.ExportLevelJsonl("labs", liveArea));
    assert(liveArea.str().find("\"hostSaveKeyHash\":" + std::to_string(mod.CurrentHostSaveKeyHash()) + ",") != std::string::npos);
    const auto checkpoint = active();
    assert(original != checkpoint && !fs::exists(original));
    assert(Get(checkpoint / "labs.level") == "live client area state");
    mod.ActivateClientCoopSaveSlot(save, 8, "rejoin same scope");
    assert(active() == checkpoint && Get(checkpoint / "labs.level") == "live client area state");

    mod.m_currentHostTimelineId = 13;
    mod.SetCurrentHostSaveStateKey("old", false);
    assert(mod.m_areaObjectJournal.GetEntryCount() == 0);
    save = Import(false);
    mod.ActivateClientCoopSaveSlot(save, 7, "rewind with incomplete package");
    const auto rollback = active();
    assert(rollback != original && rollback != checkpoint);
    assert(Get(rollback / "save.meta") == "metadata");
    assert(!fs::exists(rollback / "exterior.level") && !fs::exists(rollback / "labs.level"));
    Put(rollback / "exterior.level", "record belonging to first host");

    mod.host = 21;
    mod.ActivateClientCoopSaveSlot(save, 7, "different host, same save key");
    assert(active() != rollback && !fs::exists(active() / "exterior.level"));
    assert(Get(legacy) == "unrelated older session");

    // Repeated save key (quick0 -> autosave0 -> quick0 already existing on disk)
    // must replace the stale target directory cleanly instead of detaching.
    mod.host = 31;
    mod.m_currentHostTimelineId = 32;
    mod.SetCurrentHostSaveStateKey("quick0", false);
    save = Import(true);
    mod.ActivateClientCoopSaveSlot(save, 9, "initial quick0");
    const auto quick0Dir = active();
    Put(quick0Dir / "labs.level", "live v1");
    mod.SetCurrentHostSaveStateKey("autosave0", true);
    const auto autosave0Dir = active();
    assert(autosave0Dir != quick0Dir && !fs::exists(quick0Dir));
    assert(Get(autosave0Dir / "labs.level") == "live v1");
    Put(quick0Dir / "stale.level", "stale quick0 from reconnect");
    Put(quick0Dir / "labs.level", "stale labs");
    Put(autosave0Dir / "labs.level", "live v2");
    mod.SetCurrentHostSaveStateKey("quick0", true);
    assert(active() == quick0Dir);
    assert(!fs::exists(autosave0Dir));
    assert(Get(quick0Dir / "labs.level") == "live v2");
    assert(!fs::exists(quick0Dir / "stale.level"));

    // Do not remove an existing target directory if the active source directory is missing.
    fs::remove_all(quick0Dir);
    Put(autosave0Dir / "preserved.level", "should remain when source missing");
    mod.SetCurrentHostSaveStateKey("autosave0", true);
    assert(active() == quick0Dir);
    assert(Get(autosave0Dir / "preserved.level") == "should remain when source missing");

    // Scratch fallback directory must be promoted to the scoped cache when identity arrives.
    mod.host = 0;
    mod.m_currentHostTimelineId = 0;
    mod.m_currentHostSaveStateKey.clear();
    mod.ActivateClientCoopSaveSlot(save, 10, "direct import before identity");
    assert(active() == scratch);
    Put(scratch / "cargo.level", "live cargo from scratch");
    const auto promotedTarget = BuildCoopClientLevelStateDirectory(41, "quick0", 42);
    Put(promotedTarget / "stale.level", "stale promoted target");
    mod.host = 41;
    mod.m_currentHostTimelineId = 42;
    mod.SetCurrentHostSaveStateKey("quick0", true);
    assert(active() == promotedTarget);
    assert(!fs::exists(scratch));
    assert(Get(promotedTarget / "cargo.level") == "live cargo from scratch");
    assert(!fs::exists(promotedTarget / "stale.level"));

    // Promotion must also work when saveKey was already set before timelineId arrived.
    mod.m_currentHostTimelineId = 0;
    mod.ActivateClientCoopSaveSlot(save, 11, "direct import before timeline");
    assert(active() == scratch);
    Put(scratch / "crew.level", "live crew from scratch");
    mod.m_currentHostTimelineId = 43;
    mod.SetCurrentHostSaveStateKey("quick0", true);
    const auto promotedSameKey = BuildCoopClientLevelStateDirectory(41, "quick0", 43);
    assert(active() == promotedSameKey);
    assert(!fs::exists(scratch));
    assert(Get(promotedSameKey / "crew.level") == "live crew from scratch");

    // ActivateClientCoopSaveSlot must preserve bridge cleanup state when cleanup fails,
    // and clear it when cleanup succeeds.
    const std::string dirtyBridge = (testRoot / "Campaign0" / "temp").string();
    mod.m_clientCoopArkTempBridgeActive = true;
    mod.m_clientCoopArkTempBridgeNeedsCleanup = true;
    mod.m_clientCoopArkTempBridgePath = dirtyBridge;
    mod.failBridgeCleanup = true;
    mod.ActivateClientCoopSaveSlot(save, 12, "import with deferred bridge cleanup");
    assert(mod.bridgeCleanupCalls == 1);
    assert(mod.m_clientCoopArkTempBridgeActive);
    assert(mod.m_clientCoopArkTempBridgeNeedsCleanup);
    assert(mod.m_clientCoopArkTempBridgePath == dirtyBridge);

    mod.failBridgeCleanup = false;
    mod.ActivateClientCoopSaveSlot(save, 13, "import after bridge cleanup succeeds");
    assert(mod.bridgeCleanupCalls == 2);
    assert(!mod.m_clientCoopArkTempBridgeActive);
    assert(!mod.m_clientCoopArkTempBridgeNeedsCleanup);
    assert(mod.m_clientCoopArkTempBridgePath.empty());
    assert(mod.m_clientLevelStateBridgeFailures == 0);
}
"""

with tempfile.TemporaryDirectory(prefix="prey-client-save-cache-") as directory:
    test = Path(directory) / "ClientSaveCacheTests.cpp"
    test.write_text(fixture)
    binary = test.with_suffix("")
    subprocess.run([
        *shlex.split(os.environ.get("CXX", "c++")), "-std=c++17", "-Wall", "-Wextra", "-Werror",
        "-I", str(src), str(test), str(src / "CoopAreaObjectJournal.cpp"), "-o", str(binary),
    ], check=True)
    subprocess.run([str(binary), directory], check=True)
print("Client save cache: native transfer reuse, incomplete packages, checkpoint, rejoin, rollback and host isolation")
