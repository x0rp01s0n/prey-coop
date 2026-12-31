#!/usr/bin/env python3
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "Src"
TEST_CPP = ROOT / "Tests" / "CoopSaveLevelStatePolicyTests.cpp"


def read_text(name: str) -> str:
    return (SRC / name).read_text(encoding="utf-8", errors="strict")


def assert_contains(text: str, needle: str, label: str) -> None:
    if needle not in text:
        raise AssertionError(f"Missing expected source anchor ({label}): {needle!r}")


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="coop-save-levelstate-") as tmp:
        exe = Path(tmp) / "coop_save_levelstate_tests"
        subprocess.run(
            ["g++", "-std=c++17", "-O2", "-Wall", "-Wextra", "-Werror", str(TEST_CPP), "-o", str(exe)],
            check=True,
        )
        subprocess.run([str(exe)], check=True)

    mod_main = read_text("ModMain.cpp")
    mod_main_h = read_text("ModMain.h")

    assert_contains(mod_main, '#include "CoopSaveLevelStatePolicy.h"', "policy header include")
    assert_contains(mod_main_h, "bool SyncArkCampaignSlotFromSavePath(", "SyncArkCampaignSlotFromSavePath declaration")
    assert_contains(mod_main_h, "std::string m_clientTransitionSavedLevelStem;", "departed stem member")
    assert_contains(mod_main, "bool ModMain::SyncArkCampaignSlotFromSavePath(", "SyncArkCampaignSlotFromSavePath definition")
    assert_contains(mod_main, 'SyncArkCampaignSlotFromSavePath(m_lastSaveLoadPath, "CCryAction::LoadGame");', "LoadGame slot sync")
    assert_contains(mod_main, 'SyncArkCampaignSlotFromSavePath(m_lastSaveLoadPath, "host snapshot save");', "Snapshot save slot sync")
    assert_contains(mod_main, "fallbackLevelDirs", "BuildCoopSavePackageFromSlot fallback level dirs")
    assert_contains(mod_main, "levelFiles=", "package summary levelFiles count")
    assert_contains(mod_main, "fallbackLevels=", "package summary fallbackLevels count")
    assert_contains(mod_main, "PruneCoopLevelStateSideFiles(arkTempDirectory, m_clientTransitionSavedLevelStem);", "prepare prunes stale ark temp files")
    assert_contains(mod_main, "m_clientTransitionSavedLevelStem = savedStem;", "record departed level stem")
    assert_contains(mod_main, "m_clientTransitionSavedLevelStem.clear();", "clear departed level stem")

    print("PASS source regression anchors for save levelstate packaging & client bridge")


if __name__ == "__main__":
    main()
