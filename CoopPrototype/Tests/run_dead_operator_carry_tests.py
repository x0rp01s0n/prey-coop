#!/usr/bin/env python3
import pathlib
import subprocess
import sys
import tempfile

REPO = pathlib.Path(__file__).resolve().parents[2]
SRC = REPO / "CoopPrototype" / "Src"
TESTS = REPO / "CoopPrototype" / "Tests"


def assert_contains(path: pathlib.Path, needle: str) -> None:
    text = path.read_text(encoding="utf-8")
    if needle not in text:
        raise AssertionError(f"missing anchor {needle!r} in {path}")


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        exe = pathlib.Path(tmp) / "live_prop_corpse_policy_tests"
        subprocess.run(
            [
                "g++",
                "-std=c++17",
                "-Wall",
                "-Wextra",
                "-Werror",
                f"-I{SRC}",
                str(TESTS / "CoopLivePropCorpsePolicyTests.cpp"),
                "-o",
                str(exe),
            ],
            check=True,
        )
        subprocess.run([str(exe)], check=True)

    mod_h = SRC / "ModMain.h"
    mod_cpp = SRC / "ModMain.cpp"
    live_prop = SRC / "CoopLivePropSync.cpp"
    enemy_rep = SRC / "CoopEnemyReplication.cpp"

    assert_contains(mod_h, "ResolveLivePropTrackingGuid")
    assert_contains(mod_h, "bool allowRemoteCarriedCorpse = false")

    assert_contains(live_prop, "CoopLivePropCorpsePolicy.h")
    assert_contains(live_prop, "ShouldAllowPuppetEntityAsLiveProp(false, enemyPuppet, corpseNpc)")
    assert_contains(live_prop, "IsLivePropCorpseNpc(npc, localCarried || remoteCarried, npcReason)")
    assert_contains(live_prop, "carriedGuid = ResolveLivePropTrackingGuid(*carriedEntity, true, carriedReason);")
    assert_contains(live_prop, "guid = ResolveLivePropTrackingGuid(*releasedEntity, true, reason);")
    assert_contains(live_prop, "ResolveLivePropEntity(packet.guid, state.entityId, reason, packetCarried)")

    assert_contains(enemy_rep, "CoopLivePropCorpsePolicy.h")
    assert_contains(enemy_rep, "ShouldBypassRemoteEnemyTransformGate(")
    assert_contains(enemy_rep, "m_livePropApplyActive ||")

    assert_contains(mod_cpp, "ResolveLivePropTrackingGuid(*entity,")

    print("PASS: run_dead_operator_carry_tests.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
