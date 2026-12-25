#!/usr/bin/env python3
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "Src"
TEST_CPP = ROOT / "Tests" / "CoopLivePropBallisticPolicyTests.cpp"


def read_text(name: str) -> str:
    return (SRC / name).read_text(encoding="utf-8", errors="strict")


def assert_contains(text: str, needle: str, label: str) -> None:
    if needle not in text:
        raise AssertionError(f"Missing expected source anchor ({label}): {needle!r}")


def assert_not_contains(text: str, needle: str, label: str) -> None:
    if needle in text:
        raise AssertionError(f"Unexpected forbidden source anchor ({label}): {needle!r}")


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="coop-prop-interp-") as tmp:
        exe = Path(tmp) / "coop_prop_interp_tests"
        subprocess.run(
            ["g++", "-std=c++17", "-O2", "-Wall", "-Wextra", "-Werror", str(TEST_CPP), "-o", str(exe)],
            check=True,
        )
        subprocess.run([str(exe)], check=True)

    mod_h = read_text("ModMain.h")
    live_prop = read_text("CoopLivePropSync.cpp")

    assert_contains(mod_h, '#include "CoopLivePropInterpBuffer.h"', "ModMain.h includes InterpBuffer")
    assert_contains(mod_h, "CoopLivePropInterpBuffer::InterpBuffer interpBuffer;", "LivePropState has interpBuffer")
    assert_contains(live_prop, "ApplyLivePropInterpolatedRemoteFrame(*entity, state, frameTime, reason)", "TickLivePropSync runs per-frame Hermite interp")
    assert_contains(live_prop, "state.interpBuffer.PushSnapshot(", "HandleLivePropTransform pushes snapshots")
    assert_contains(live_prop, "CaptureLivePropState(entity, removed, snapshot, guardReason, wasTracked)", "QueueLivePropTransform preserves ArkLight tracking")
    assert_contains(live_prop, "RelayLivePropTransformToOtherPeers(packet)", "Host relays client-authored prop streams")
    assert_contains(live_prop, "tick.host_failsafe_takeover", "Host mid-throw disconnect failsafe present")
    assert_contains(live_prop, "state.remoteAuthorityUntilTime = now + 0.75f;", "Post-settle echo shield present")
    assert_not_contains(live_prop, "recv.client_auth.import_host_flight", "No premature Host mid-flight takeover")
    assert_not_contains(live_prop, "acceptHostHandoffPacket", "Client never surrenders throw to Host handoff")
    assert_not_contains(live_prop, "synthesizedThrowVelocity = true;", "No fake synthesized throw velocity")

    print("PASS source regression anchors for #7b (thrower-owned flight + Hermite interpolation)")


if __name__ == "__main__":
    main()
