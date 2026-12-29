#!/usr/bin/env python3
"""Verify CoopAuthoredWorldPickups parsing and CryPak path normalization."""

import os
from pathlib import Path
import shlex
import subprocess
import tempfile


def main():
    src = Path(__file__).resolve().parents[1] / "Src"
    cpp_file = src / "CoopAuthoredWorldPickups.cpp"

    driver = r"""
#include "CoopAuthoredWorldPickups.h"
#include <cassert>
#include <cmath>
#include <iostream>
#include <string>

static bool Near(float a, float b) { return std::fabs(a - b) < 1e-4f; }

int main()
{
    using namespace CoopAuthoredWorldPickups;

    assert(BuildMissionXmlPakPath("campaign/research/lobby") == "levels/campaign/research/lobby/mission_mission0.xml");
    assert(BuildMissionXmlPakPath("Campaign\\Research\\Psychotronics/") == "levels/campaign/research/psychotronics/mission_mission0.xml");
    assert(BuildMissionXmlPakPath("levels/campaign/station/exterior") == "levels/campaign/station/exterior/mission_mission0.xml");
    assert(BuildMissionXmlPakPath("").empty());

    const std::string xml = R"XML(
<Mission Name="mission0">
  <Objects>
    <Entity Name="Weapons.GooGun1" Archetype="ArkPickups.Weapons.GooGun" Pos="374.90009,717.02496,480.19992" Rotate="0.24830654,0.73780078,-0.5575844,0.28825951" EntityClass="ArkWeaponGooGun" EntityId="4383" EntityGuid="430BC666D891CF66" Layer="Lobby_Scripting" HiddenInNodes="1"/>
    <Entity Name="Weapons.GooGun1Dup" Archetype="ArkPickups.Weapons.GooGun" Pos="1,2,3" EntityClass="ArkWeaponGooGun" EntityId="4384" EntityGuid="430BC666D891CF66" Layer="Lobby_Scripting"/>
    <Entity Name="Weapons.Instalaser1" Archetype="ArkPickups.Weapons.Instalaser" Pos="80.85,455.125,690.5" EntityClass="ArkWeaponInstalaser" EntityId="100" EntityGuid="44699B461FBDC44B" Layer="ZeroG_Scripting"/>
    <Entity Name="Player.Psychoscope3" Archetype="ArkPickups.Player.Psychoscope" Pos="1213.2467,1044.8396,162.81087" Rotate="1,0,0,0" EntityClass="ArkPsychoscope" EntityId="4108" EntityGuid="4D8782DC02330EAE" Layer="Pyschotronics_DataAnalysis" HiddenInNodes="1"/>
    <Entity Name="Player.Neuromod3" Archetype="ArkPickups.Player.Neuromod" Pos="319.6,671.55,520.575" Rotate="0.4617486,0,0,0.88701081" EntityClass="ArkNeuroMod" EntityId="4466" EntityGuid="4AE4220F0E742133" Layer="Lobby_Scripting"/>
    <Entity Name="Player.Neuromod_Calibration2" Archetype="ArkPickups.Player.Neuromod_Calibration" Pos="293.5,731.8,481.3" EntityClass="ArkFruitTree" EntityId="2776" EntityGuid="4885543E37BBC223" Layer="Lobby_Floor1AInt_Geo"/>
    <Entity Name="Player.Neuromod6" Archetype="ArkPickups.Player.Neuromod" Pos="335.925,688.225,488.95" EntityClass="ArkNeuroMod" EntityId="2903" EntityGuid="4D1FC8EC3614E126" Layer="Lobby_CoralPhase2" HiddenInNodes="1"/>
    <Entity Name="Weapons.ApexPistol" Archetype="ArkPickups.Weapons.Pistol" Pos="10,20,30" EntityClass="ArkWeaponPistol" EntityId="500" EntityGuid="4AAAAAAA00000001" Layer="Lobby_Apex_Spawn"/>
    <Entity Name="Weapons.EndgameShotgun" Archetype="ArkPickups.Weapons.Shotgun" Pos="10,20,30" EntityClass="ArkWeaponShotgun" EntityId="501" EntityGuid="4AAAAAAA00000002" Layer="EndGame_Arena"/>
    <Entity Name="Weapons.HiddenWrench" Archetype="ArkPickups.Weapons.Wrench" Pos="10,20,30" EntityClass="ArkWeaponWrench" EntityId="502" EntityGuid="4AAAAAAA00000003" HiddenInGame="1" Layer="Lobby_Scripting"/>
    <Entity Name="Weapons.AttachedWrench" Archetype="ArkPickups.Weapons.Wrench" Pos="10,20,30" EntityClass="ArkWeaponWrench" EntityId="503" EntityGuid="4AAAAAAA00000004" ParentId="999" Layer="Lobby_Scripting"/>
    <Entity Name="Weapons.BadArch" Archetype="Custom.Weapon" Pos="10,20,30" EntityClass="ArkWeaponWrench" EntityId="504" EntityGuid="4AAAAAAA00000005" Layer="Lobby_Scripting"/>
    <Entity Name="Mods.Weapon.WeaponUpgradeKit1" Archetype="ArkPickups.Mods.Weapon.WeaponUpgradeKit" Pos="10,20,30" EntityClass="ArkWeaponMod" EntityId="505" EntityGuid="4AAAAAAA00000006" Layer="Lobby_Scripting"/>
  </Objects>
</Mission>
)XML";

    const auto entries = ParseMissionXml(xml);
    assert(entries.size() == 5);

    assert(entries[0].entityGuid == 0x430BC666D891CF66ULL);
    assert(entries[0].isWeapon && !entries[0].isPsychoscope && !entries[0].isNeuromod && entries[0].hiddenInNodes);
    assert(entries[0].archetype == "ArkPickups.Weapons.GooGun");
    assert(Near(entries[0].posX, 374.90009f) && Near(entries[0].posY, 717.02496f) && Near(entries[0].posZ, 480.19992f));
    assert(Near(entries[0].rotW, 0.24830654f));

    assert(entries[1].entityGuid == 0x44699B461FBDC44BULL);
    assert(entries[1].isWeapon && entries[1].entityClass == "ArkWeaponInstalaser" && !entries[1].hiddenInNodes);
    assert(Near(entries[1].rotW, 1.0f) && Near(entries[1].rotX, 0.0f) && Near(entries[1].rotY, 0.0f) && Near(entries[1].rotZ, 0.0f));

    assert(entries[2].entityGuid == 0x4D8782DC02330EAEULL);
    assert(entries[2].isPsychoscope && !entries[2].isWeapon && !entries[2].isNeuromod && entries[2].hiddenInNodes);

    assert(entries[3].entityGuid == 0x4AE4220F0E742133ULL);
    assert(entries[3].isNeuromod && !entries[3].isNeuromodCalibration && !entries[3].isWeapon && !entries[3].isPsychoscope && !entries[3].hiddenInNodes);
    assert(Near(entries[3].rotZ, 0.88701081f));

    assert(entries[4].entityGuid == 0x4885543E37BBC223ULL);
    assert(entries[4].isNeuromod && entries[4].isNeuromodCalibration && entries[4].entityClass == "ArkFruitTree");
    assert(entries[4].archetype == "ArkPickups.Player.Neuromod_Calibration");

    return 0;
}
"""

    with tempfile.TemporaryDirectory(prefix="prey-authored-pickups-") as directory:
        driver_cpp = Path(directory) / "AuthoredWorldPickupsTests.cpp"
        binary = Path(directory) / "AuthoredWorldPickupsTests"
        driver_cpp.write_text(driver)
        cxx = shlex.split(os.environ.get("CXX", "c++"))
        subprocess.run(
            [*cxx, "-std=c++17", "-Wall", "-Wextra", "-Werror", "-I", str(src), str(cpp_file), str(driver_cpp), "-o", str(binary)],
            check=True,
        )
        subprocess.run([str(binary)], check=True)

    print("Authored world pickups parser and path tests passed")


if __name__ == "__main__":
    main()
