#!/usr/bin/env python3
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "Src"
TEST_CPP = ROOT / "Tests" / "CoopGooAndOrientationTests.cpp"


def read_text(name: str) -> str:
    return (SRC / name).read_text(encoding="utf-8", errors="strict")


def assert_contains(text: str, needle: str, label: str) -> None:
    if needle not in text:
        raise AssertionError(f"Missing expected source anchor ({label}): {needle!r}")


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="coop-goo-orient-") as tmp:
        exe = Path(tmp) / "coop_goo_orient_tests"
        subprocess.run(
            ["g++", "-std=c++17", "-O2", "-Wall", "-Wextra", "-Werror", str(TEST_CPP), "-o", str(exe)],
            check=True,
        )
        subprocess.run([str(exe)], check=True)

    mod_main = read_text("ModMain.cpp")
    sidecar = read_text("CoopPlayerSidecar.cpp")
    player_state = read_text("CoopPlayerState.cpp")
    side_blob = read_text("CoopNativeSideBlob.cpp")

    # GLOO destroy sync regression anchors (#6).
    assert_contains(mod_main, "static bool CaptureGooDestroySnapshot(", "goo pre-capture helper")
    assert_contains(mod_main, "m_saveLoadGuardActive ||\n        m_hostInNativeMainMenu ||\n        m_arkLevelTransitionLoadActive", "goo destroy unload guard")
    start_destroy_idx = mod_main.index("static void ArkProjectileGoo_StartDestroy_Hook(")
    start_destroy_slice = mod_main[start_destroy_idx:start_destroy_idx + 1400]
    if start_destroy_slice.index("CaptureGooDestroySnapshot(") > start_destroy_slice.index("s_hookArkProjectileGooStartDestroy.InvokeOrig("):
        raise AssertionError("ArkProjectileGoo_StartDestroy_Hook must capture snapshot before InvokeOrig")
    assert_contains(mod_main, '"remote goo destroy projectile Destroy immediate"', "HandleGooResult immediate destroy")
    assert_contains(mod_main, "goo->m_isDestroying", "TryCorrectRemoteGooFinalTransform destroying skip")
    assert_contains(mod_main, "destroyPosition.GetLengthSquared() > 0.0001f", "HandleGooResult skip zero pos nearest match")
    assert_contains(mod_main, "bool ModMain::SendGooResultTo(", "SendGooResultTo present")
    send_idx = mod_main.index("bool ModMain::SendGooResultTo(")
    assert_contains(mod_main[send_idx:send_idx + 800], "m_remotePeers", "SendGooResultTo multi-peer fanout")

    # Grounded player orientation regression anchors (#5 / Issue #7).
    assert_contains(sidecar, "MakeRollFreeViewQuat", "SaveLocalPlayerSidecar view sanitization")
    assert_contains(side_blob, "MakeRollFreeViewQuat", "CaptureNativePlayerSideBlobSnapshot view sanitization")
    assert_contains(mod_main, "MakeRollFreeViewQuat", "WriteDefaultHostPlayerStateFile view sanitization")
    assert_contains(sidecar, "m_postLoadUprightCameraGraceSeconds = 2.5f;", "ApplyLocalPlayerSidecar arms grace window")
    assert_contains(player_state, "void ModMain::NormalizeGroundedLocalPlayerOrientation(", "NormalizeGroundedLocalPlayerOrientation present")
    assert_contains(player_state, "const bool bodyRolled = gotBody && HasUnwantedCameraRollQuat(bodyRot);", "NormalizeGroundedLocalPlayerOrientation flattens tilted body")
    assert_contains(mod_main, 'GetExtensionId("ArkElectricalBox")', "goo probe uses safe ExtensionID lookup")
    assert_contains(mod_main, 'NormalizeGroundedLocalPlayerOrientation("grounded_roll_guard", false);', "MainUpdate grounded roll guard")

    # Electrical box GLOO spark suppression sync regression anchors (#6b).
    protocol_h = read_text("CoopProtocol.h")
    hazard_sync = read_text("CoopHazardSync.cpp")
    assert_contains(protocol_h, "kElectricalBoxStateGooed = 1u << 4;", "electrical box gooed flag")
    assert_contains(hazard_sync, "packet.scalar = std::isfinite(scalar) ? scalar : 0.0f;", "QueueLocalPersistentHazardState scalar")
    assert_contains(hazard_sync, "state |= CoopProtocol::kElectricalBoxStateGooed;", "OnNativeElectricalBoxStateChanged goo flag")
    assert_contains(hazard_sync, "box->UpdateGooAccumulation(delta);", "HandleHazardEvent applies goo accumulation")
    assert_contains(hazard_sync, "box->ClearGooAccumulation();", "HandleHazardEvent clears goo accumulation")
    assert_contains(hazard_sync, "box->UpdateArcs();", "HandleHazardEvent refreshes arcs")
    assert_contains(mod_main, "ArkElectricalBox::FUpdateGooAccumulation.MakeHook()", "UpdateGooAccumulation hook")
    assert_contains(mod_main, "ArkElectricalBox::FClearGooAccumulation.MakeHook()", "ClearGooAccumulation hook")
    assert_contains(mod_main, "beforeGoo <= 0.0f || (afterGoo - beforeGoo) >= 0.05f", "UpdateGooAccumulation anti-spam guard")

    print("PASS source regression anchors for #6 (GLOO destroy), #6b (GLOO spark sync), and #5 / Issue #7 (orientation)")


if __name__ == "__main__":
    main()
