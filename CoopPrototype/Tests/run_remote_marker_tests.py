#!/usr/bin/env python3
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "CoopPrototype" / "Src"
TESTS = ROOT / "CoopPrototype" / "Tests"


def read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / "CoopRemoteMarkerPolicyTests"
        cmd = [
            "g++",
            "-std=c++20",
            "-Wall",
            "-Wextra",
            "-Werror",
            f"-I{SRC}",
            str(TESTS / "CoopRemoteMarkerPolicyTests.cpp"),
            "-o",
            str(exe),
        ]
        subprocess.run(cmd, check=True)
        subprocess.run([str(exe)], check=True)

    protocol = read("CoopPrototype/Src/CoopProtocol.h")
    for token in (
        "kPlayerPoseFlagVitalsValid",
        "kPlayerPoseFlagPsiVisible",
        "kPlayerPoseFlagArmorVisible",
        "uint16_t healthTenths = 0;",
        "uint16_t maxHealthTenths = 0;",
        "uint16_t armorTenths = 0;",
        "uint16_t maxArmorTenths = 0;",
        "uint16_t psiTenths = 0;",
        "uint16_t maxPsiTenths = 0;",
    ):
        assert token in protocol, f"missing in CoopProtocol.h: {token}"

    mod_h = read("CoopPrototype/Src/ModMain.h")
    for token in (
        "float armor = 0.0f;",
        "float psi = 0.0f;",
        "bool vitalsValid = false;",
        "float nameplateAlpha = 0.0f;",
        "m_lastRemoteMarkerProbeSummary",
    ):
        assert token in mod_h, f"missing in ModMain.h: {token}"

    mod_cpp = read("CoopPrototype/Src/ModMain.cpp")
    for token in (
        '#include "CoopRemoteMarkerPolicy.h"',
        "QuantizeVitalTenthsForEquivalence",
        'command == "coop_remote_marker_probe"',
        "kPlayerPoseFlagVitalsValid",
        "DequantizeVitalTenths",
    ):
        assert token in mod_cpp, f"missing in ModMain.cpp: {token}"

    hud_cpp = read("CoopPrototype/Src/CoopHudPostFx.cpp")
    for token in (
        '#include "CoopRemoteMarkerPolicy.h"',
        "GetBackgroundDrawList",
        "RayWorldIntersection",
        "EvaluateRemoteBillboardVisibility",
        "StepRemoteBillboardAlpha",
        "ShouldShowShieldBar",
        "ShouldShowPsiBar",
        "m_remotePeers",
        "m_lastRemoteMarkerProbeSummary",
    ):
        assert token in hud_cpp, f"missing in CoopHudPostFx.cpp: {token}"

    ui_cpp = read("CoopPrototype/Src/CoopMultiplayerUi.cpp")
    for token in (
        'Show player nametags (3D)',
        'profile_show_nametags',
    ):
        assert token in ui_cpp, f"missing in CoopMultiplayerUi.cpp: {token}"

    print("run_remote_marker_tests: ALL PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
