#!/usr/bin/env python3
"""Verify WriteDefaultHostPlayerStateFile writes 1000.0 (100 HUD HP) for fresh joining clients."""

import os
from pathlib import Path
import shlex
import subprocess
import tempfile


def main():
    src = Path(__file__).resolve().parents[1] / "Src"
    mod_cpp = (src / "ModMain.cpp").read_text()

    start = mod_cpp.index("bool ModMain::WriteDefaultHostPlayerStateFile(")
    end = mod_cpp.index("\nconst std::vector<CoopAuthoredWorldPickups::Entry>& ModMain::GetAuthoredWorldPickupsForLevel(", start)
    method = mod_cpp[start:end]

    harness = r"""
#include <cassert>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <locale>
#include <sstream>
#include <string>

struct Vec3
{
    float x = 0.0f;
    float y = 0.0f;
    float z = 0.0f;
    Vec3() = default;
    explicit Vec3(int) {}
    Vec3(float x_, float y_, float z_) : x(x_), y(y_), z(z_) {}
};
constexpr int ZERO = 0;

struct Quat
{
    float w = 1.0f;
    Vec3 v;
    static Quat CreateIdentity() { return Quat{}; }
};

struct IEntity
{
    Vec3 GetWorldPos() const { return Vec3{1.5f, 2.5f, 3.5f}; }
    Quat GetWorldRotation() const { return Quat::CreateIdentity(); }
};

struct ArkPlayer
{
    IEntity entity;
    bool hasEntity = true;
    IEntity* GetEntity() { return hasEntity ? &entity : nullptr; }
    Quat GetViewRotation() const { return Quat::CreateIdentity(); }
    static ArkPlayer& GetInstance()
    {
        static ArkPlayer instance;
        return instance;
    }
};

namespace CoopFilesystem
{
std::filesystem::path FromUtf8(const std::string& path) { return std::filesystem::path(path); }
}

static std::string gWrittenPayload;
static bool WriteTextFileWithIntegrityHash(const std::filesystem::path& path, const std::string& payload)
{
    std::ofstream out(path, std::ios::binary);
    if (!out)
        return false;
    out << payload;
    gWrittenPayload = payload;
    return out.good();
}

static std::string SanitizeUsername(const std::string& name) { return name; }
static Quat MakeUprightPlayerBodyRotation(const Quat& q) { return q; }

struct ModMain
{
    bool gameReady = true;
    uint32_t m_localWorldEpoch = 7;
    std::string m_lastPlayerStateTransferEvent;
    bool IsGameReady() const { return gameReady; }
    std::string GetCurrentLevelName() const { return "campaign/research/lobby"; }
    bool WriteDefaultHostPlayerStateFile(const std::string& path, const std::string& username);
};

""" + method + r"""

int main(int argc, char** argv)
{
    assert(argc == 2);
    const std::string outPath = argv[1];

    ModMain mod;
    mod.gameReady = true;
    assert(mod.WriteDefaultHostPlayerStateFile(outPath, "Player2"));
    assert(gWrittenPayload.find("health=1000.000000 1000.000000\n") != std::string::npos);
    assert(gWrittenPayload.find("health=100.000000") == std::string::npos);
    assert(gWrittenPayload.find("psi=0.000000\n") != std::string::npos);
    assert(gWrittenPayload.find("psychoscopeAvailable=0\n") != std::string::npos);
    assert(gWrittenPayload.find("collectedWorldPickupCount=0\n") != std::string::npos);
    assert(gWrittenPayload.find("resetTransientState=1\n") != std::string::npos);
    assert(gWrittenPayload.find("abilityCount=0\n") != std::string::npos);
    assert(gWrittenPayload.find("inventoryCount=1\n") != std::string::npos);
    assert(gWrittenPayload.find("item=10739735956144611849 1 -1 -1 0 2 1 17 -1 1 100.000000 0 0 0 0\n") != std::string::npos);
    assert(gWrittenPayload.find("equippedWeapon=10739735956144611849\n") != std::string::npos);
    assert(gWrittenPayload.find("quickSelectCount=2\n") != std::string::npos);
    assert(gWrittenPayload.find("quickSelect=0 0 1 10739735956144611849\n") != std::string::npos);
    assert(gWrittenPayload.find("quickSelect=1 0 1 10739735956144611849\n") != std::string::npos);
    assert(gWrittenPayload.find("position=1.500000 2.500000 3.500000\n") != std::string::npos);

    mod.gameReady = false;
    assert(mod.WriteDefaultHostPlayerStateFile(outPath, ""));
    assert(gWrittenPayload.find("health=1000.000000 1000.000000\n") != std::string::npos);
    assert(gWrittenPayload.find("health=100.000000") == std::string::npos);
    assert(gWrittenPayload.find("psychoscopeAvailable=0\n") != std::string::npos);
    assert(gWrittenPayload.find("collectedWorldPickupCount=0\n") != std::string::npos);
    assert(gWrittenPayload.find("inventoryCount=1\n") != std::string::npos);
    assert(gWrittenPayload.find("item=10739735956144611849 1 -1 -1 0 2 1 17 -1 1 100.000000 0 0 0 0\n") != std::string::npos);
    assert(gWrittenPayload.find("equippedWeapon=10739735956144611849\n") != std::string::npos);
    assert(gWrittenPayload.find("quickSelectCount=2\n") != std::string::npos);
    assert(gWrittenPayload.find("quickSelect=1 0 1 10739735956144611849\n") != std::string::npos);
    assert(gWrittenPayload.find("username=Player\n") != std::string::npos);
    assert(gWrittenPayload.find("position=") == std::string::npos);
    return 0;
}
"""

    with tempfile.TemporaryDirectory(prefix="prey-default-player-state-") as directory:
        cpp = Path(directory) / "DefaultPlayerStateTests.cpp"
        binary = Path(directory) / "DefaultPlayerStateTests"
        state_file = Path(directory) / "default.state"
        cpp.write_text(harness)
        cxx = shlex.split(os.environ.get("CXX", "c++"))
        subprocess.run(
            [*cxx, "-std=c++17", "-Wall", "-Wextra", "-Werror", str(cpp), "-o", str(binary)],
            check=True,
        )
        subprocess.run([str(binary), str(state_file)], check=True)

    sidecar_cpp = (src / "CoopPlayerSidecar.cpp").read_text()
    inventory_bridge_cpp = (src / "CoopNativeInventoryBridge.cpp").read_text()
    assert "item->SetFavorite(favorite);" in sidecar_cpp
    assert "EnsureLocalPlayerWeaponRegistered(itemId, \"sidecar equipment restore\");" in sidecar_cpp
    assert "CArkItem::GetItemFromEntityId(itemId)" in sidecar_cpp
    assert "item->GetArchetype();" in sidecar_cpp
    assert "player->m_weaponComponent.GetEquippedOrToEquipWeaponId()" in sidecar_cpp
    assert "sidecar inventory already applied during native PostSerialize items=" in sidecar_cpp
    assert "ReconcileMissingLocalPlayerWeaponsIfNeeded(\"PostSerializeForLevelChange\");" in inventory_bridge_cpp
    assert "ReconcileMissingLocalPlayerWeaponsIfNeeded(\"post-load interactive\");" in mod_cpp

    print("Default player state tests passed (health=1000.000000 1000.000000 + wrench wheel registration)")


if __name__ == "__main__":
    main()
