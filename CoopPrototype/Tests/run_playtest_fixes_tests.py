#!/usr/bin/env python3
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "Src"
TEST_CPP = ROOT / "Tests" / "CoopPlaytestFixesTests.cpp"


def read_text(name: str) -> str:
    return (SRC / name).read_text(encoding="utf-8", errors="strict")


def assert_contains(text: str, needle: str, label: str) -> None:
    if needle not in text:
        raise AssertionError(f"Missing expected source anchor ({label}): {needle!r}")


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="coop-playtest-fixes-") as tmp:
        exe = Path(tmp) / "coop_playtest_fixes_tests"
        subprocess.run(
            ["g++", "-std=c++17", "-O2", "-Wall", "-Wextra", "-Werror", str(TEST_CPP), "-o", str(exe)],
            check=True,
        )
        subprocess.run([str(exe)], check=True)

    mod_h = read_text("ModMain.h")
    mod_cpp = read_text("ModMain.cpp")
    breakable = read_text("CoopBreakableSync.cpp")
    enemy = read_text("CoopEnemyReplication.cpp")
    anim = read_text("CoopAnimationTest.cpp")
    hazard = read_text("CoopHazardSync.cpp")

    assert_contains(mod_h, '#include "CoopBreakableGlassPolicy.h"', "#11 header included")
    assert_contains(mod_h, '#include "CoopEnemyRagdollPolicy.h"', "#12 header included")
    assert_contains(mod_h, '#include "CoopSaveTransferPolicy.h"', "#13 header included")
    assert_contains(mod_cpp, "void ModMain::UpdateBeforePhysics(unsigned updateFlags)", "#11 drains remote glass impacts in UpdateBeforePhysics")
    assert_contains(breakable, "m_pendingRemoteBreakableGlassImpacts.Enqueue(", "#11 defers remote glass physics mutation out of MainUpdate")
    assert_contains(breakable, "m_breakableGlassEchoTracker.ShouldSuppressLocalImpact(", "#11 suppresses glass shard echo storms")
    assert_contains(mod_cpp, "s_hookArkNpcOnKnockdownHitReaction = ArkNpc::FOnKnockdownHitReaction.MakeHook()", "#12 gates ArkNpc::OnKnockdownHitReaction")
    assert_contains(enemy, "CoopEnemyRagdollPolicy::EvaluateRemoteRagdollSync(", "#12 reconciles stuck local ragdolls against authority")
    assert_contains(enemy, "CoopEnemyRagdollPolicy::ShouldAllowLocalNativeRagdollEntry(", "#12 blocks HitReacting ragdoll leaks")
    assert_contains(enemy, "state.remoteRagdollRecoverySuppressDrag", "#12 pauses SetWorldTM dragging during ragdoll stand-up")
    assert_contains(enemy, "s_funcArkNpcFsmTransitionToStanding(0x11FAE60)", "#12 invokes native ArkNpcFsm standing transition")
    assert_contains(anim, "remote_ragdoll_recovery_standup", "#12 unblocks stand-up Mannequin action during ragdoll recovery")
    assert_contains(hazard, "persistent explosive tank snap detonation transform", "#12 snaps explosive tank to detonation transform before Explode")
    assert_contains(mod_cpp, "BeginHostSaveTransferForPeer(", "#13 starts parallel per-peer host save transfers")
    assert_contains(mod_cpp, "CoopSaveTransferPolicy::ComputeAdaptiveResendSeconds(", "#13 uses RTT-adaptive reliable resend timeout")
    assert_contains(mod_cpp, "CoopSaveTransferPolicy::ComputeEndpointSendBudgetPerFrame(", "#13 keeps P2P unthrottled and splits relay budget")
    assert_contains(mod_cpp, "CoopSaveTransferPolicy::CanEnqueueReliableForEndpoint(", "#13 uses per-endpoint reliable queue cap")

    print("PASS source regression anchors for #11, #12, and #13")


if __name__ == "__main__":
    main()
