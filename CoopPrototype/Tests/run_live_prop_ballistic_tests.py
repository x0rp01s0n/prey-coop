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


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="coop-prop-ballistic-") as tmp:
        exe = Path(tmp) / "coop_prop_ballistic_tests"
        subprocess.run(
            ["g++", "-std=c++17", "-O2", "-Wall", "-Wextra", "-Werror", str(TEST_CPP), "-o", str(exe)],
            check=True,
        )
        subprocess.run([str(exe)], check=True)

    live_prop = read_text("CoopLivePropSync.cpp")
    assert_contains(live_prop, '#include "CoopLivePropBallisticPolicy.h"', "CoopLivePropSync includes ballistic policy")
    assert_contains(live_prop, "CoopLivePropBallisticPolicy::EstimateFlightAcceleration(", "HandleLivePropTransform estimates accel")
    assert_contains(live_prop, "CoopLivePropBallisticPolicy::ComputeDampedBallisticStep(", "ApplyLivePropRemoteBallisticState uses damped step")
    assert_contains(live_prop, "kMaxLivePropRemoteAppliesPerTick = 16;", "remote apply cap raised")

    print("PASS source regression anchors for #7b (damped live prop flight)")


if __name__ == "__main__":
    main()
