#!/usr/bin/env python3
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "Src"
TEST_CPP = ROOT / "Tests" / "CoopTurretTyphonPolicyTests.cpp"


def read_text(name: str) -> str:
    return (SRC / name).read_text(encoding="utf-8", errors="strict")


def assert_contains(text: str, needle: str, label: str) -> None:
    if needle not in text:
        raise AssertionError(f"Missing expected source anchor ({label}): {needle!r}")


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="coop-turret-typhon-") as tmp:
        exe = Path(tmp) / "coop_turret_typhon_tests"
        subprocess.run(
            ["g++", "-std=c++17", "-O2", "-Wall", "-Wextra", "-Werror", str(TEST_CPP), "-o", str(exe)],
            check=True,
        )
        subprocess.run([str(exe)], check=True)

    mod_main = read_text("ModMain.cpp")
    sidecar = read_text("CoopPlayerSidecar.cpp")
    inv_bridge = read_text("CoopNativeInventoryBridge.cpp")

    assert_contains(mod_main, '#include "CoopTurretTyphonPolicy.h"', "ModMain includes turret policy")
    assert_contains(mod_main, "void ModMain::SyncLocalPlayerTurretTyphonHostility(", "SyncLocalPlayerTurretTyphonHostility definition")
    assert_contains(mod_main, "CoopTurretTyphonPolicy::EvaluateTurretProjectileSuppression(", "SuppressClientTurretProjectileForHook uses policy")
    assert_contains(mod_main, "CoopTurretTyphonPolicy::ShouldEmitTurretFireFx(", "#7d QueueLocalTurretFireEventForHook uses policy")
    assert_contains(mod_main, "CoopTurretTyphonPolicy::ShouldAcceptRemoteTurretFireFx(", "#7d remote turret fire FX accept uses policy")
    assert_contains(mod_main, "kEnemyAbilityFxFlagTurretLocalPlayerTarget", "#7d local-player-target turret fire flag wired")
    assert_contains(mod_main, 'SyncLocalPlayerTurretTyphonHostility("gameplay tick sync", false);', "gameplay tick calls turret hostility sync")
    assert_contains(sidecar, 'SyncLocalPlayerTurretTyphonHostility("sidecar abilities applied", true);', "sidecar calls turret hostility sync")
    assert_contains(inv_bridge, 'SyncLocalPlayerTurretTyphonHostility("native read boundary abilities applied", true);', "inventory bridge calls turret hostility sync")

    print("PASS source regression anchors for #7c (turret Typhon hostility and damage)")


if __name__ == "__main__":
    main()
