#!/usr/bin/env python3
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "Src"
TEST_CPP = ROOT / "Tests" / "CoopRevivePolicyTests.cpp"


def read_text(name: str) -> str:
    return (SRC / name).read_text(encoding="utf-8", errors="strict")


def assert_contains(text: str, needle: str, label: str) -> None:
    if needle not in text:
        raise AssertionError(f"Missing expected source anchor ({label}): {needle!r}")


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="coop-revive-policy-") as tmp:
        exe = Path(tmp) / "coop_revive_policy_tests"
        subprocess.run(
            ["g++", "-std=c++17", "-O2", "-Wall", "-Wextra", "-Werror", str(TEST_CPP), "-o", str(exe)],
            check=True,
        )
        subprocess.run([str(exe)], check=True)

    protocol = read_text("CoopProtocol.h")
    mod_h = read_text("ModMain.h")
    player_state = read_text("CoopPlayerState.cpp")
    hud = read_text("CoopHudPostFx.cpp")
    mod_cpp = read_text("ModMain.cpp")

    assert_contains(protocol, "kPlayerStatusFlagReviveInProgress", "Protocol defines ReviveInProgress flag")
    assert_contains(protocol, "uint64_t targetAccountToken = 0;", "PlayerStatusPacket carries targetAccountToken")
    assert_contains(protocol, "kPlayerPoseFlagReviving = 1u << 31;", "Protocol defines reviving pose flag")
    assert_contains(mod_h, '#include "CoopRevivePolicy.h"', "ModMain.h includes CoopRevivePolicy")
    assert_contains(player_state, "player.m_interaction.DisableInteractionPrompt(true)", "#10b hides world interact prompts while downed")
    assert_contains(player_state, "player.m_movementFSM.RestrictMovement(true)", "#10 locks crawl movement while being revived")
    assert_contains(player_state, "CoopRevivePolicy::StepReviveHold(", "#10 uses multi-peer revive hold state machine")
    assert_contains(player_state, '"Relaxed_Ragdoll_Recovery_Front"', "#10 uses updated hands-and-knees downed pose")
    assert_contains(hud, "IS REVIVING YOU (", "#10 displays live revive feedback to downed player")
    assert_contains(mod_cpp, "CoopRevivePolicy::EvaluatePlayerStatusRouting(", "#10 routes multi-peer revive & progress packets")
    assert_contains(mod_cpp, "CoopProtocol::kPlayerPoseFlagReviving", "#10 replicates reviving animation flag in pose packets")
    assert_contains(mod_cpp, '"SimulationLabs_Sq04_Mechanic_Working_2_Mechanic"', "#10 plays mechanic reviving animation on reviver proxy")
    assert_contains(mod_cpp, '"Relaxed_Ragdoll_Recovery_Front"', "#10 uses updated downed pose on remote proxies")
    if "combat_forceresist_front_out_empty" in mod_cpp or "combat_forceresist_front_out_empty" in player_state:
        raise AssertionError("Legacy downed clip combat_forceresist_front_out_empty still referenced in ModMain.cpp or CoopPlayerState.cpp")

    print("PASS source regression anchors for #10 and #10b")


if __name__ == "__main__":
    main()
