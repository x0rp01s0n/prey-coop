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
        "kPlayerPoseStatusBadgeRadiation",
        "kPlayerPoseStatusBadgeSuitYellow",
        "kPlayerPoseStatusBadgeTyphonFull",
        "uint16_t healthTenths = 0;",
        "uint16_t maxHealthTenths = 0;",
        "uint16_t armorTenths = 0;",
        "uint16_t maxArmorTenths = 0;",
        "uint16_t psiTenths = 0;",
        "uint16_t maxPsiTenths = 0;",
        "uint16_t neuromodsUsed = 0;",
        "uint32_t statusBadgesMask = 0;",
    ):
        assert token in protocol, f"missing in CoopProtocol.h: {token}"

    mod_h = read("CoopPrototype/Src/ModMain.h")
    for token in (
        "Coop3dNametagRenderer m_nametagRenderer;",
        "void RT_EndFrame() override;",
        "void RT_ShutdownRenderer() override;",
        "uint16_t neuromodsUsed = 0;",
        "uint32_t statusBadgesMask = 0;",
        "uint64_t nameplateContentKey = 0;",
        "nameplateCachedPixels",
        "m_lastRemoteMarkerProbeSummary",
    ):
        assert token in mod_h, f"missing in ModMain.h: {token}"

    mod_cpp = read("CoopPrototype/Src/ModMain.cpp")
    for token in (
        '#include "CoopRemoteMarkerPolicy.h"',
        "QuantizeVitalTenthsForEquivalence",
        'command == "coop_remote_marker_probe"',
        "kPlayerPoseFlagVitalsValid",
        "GetTraumaForStatus(EArkPlayerStatus::SuitIntegrity)",
        "GetTyphonStatus",
        "RequestDepthProbe",
        "DequantizeVitalTenths",
        "ModMain::CoopRenderListener::RT_EndFrame()",
        "eCRF_RT_EndFrame",
    ):
        assert token in mod_cpp, f"missing in ModMain.cpp: {token}"

    hud_cpp = read("CoopPrototype/Src/CoopHudPostFx.cpp")
    for token in (
        '#include "Coop3dNametagRaster.h"',
        '#include "CoopPreyUiIcons.h"',
        '#include "CoopRemoteMarkerPolicy.h"',
        "PreprocessLineArtIconWithOutline",
        "nameplateCachedPixels",
        "PreyUiIconCache",
        "mathMatrixLookAt",
        "mathMatrixPerspectiveFov",
        "BuildNametagContentKey",
        "RasterizeNametagRgba8",
        "m_nametagRenderer.PublishFrame",
        "m_remotePeers",
        "m_lastRemoteMarkerProbeSummary",
        "revivingThisPeer",
    ):
        assert token in hud_cpp, f"missing in CoopHudPostFx.cpp: {token}"

    raster_h = read("CoopPrototype/Src/Coop3dNametagRaster.h")
    assert "DrawDownedSkullBadge" in raster_h, "missing DrawDownedSkullBadge in Coop3dNametagRaster.h"

    # Ensure fake ImGui 2D overlay and raycast occlusion are completely removed from DrawRemoteNameplate
    draw_fn = hud_cpp.split("void ModMain::DrawRemoteNameplate()", 1)[1].split("void ModMain::DrawCoopHudOverlayPreRender()", 1)[0]
    assert "GetBackgroundDrawList" not in draw_fn, "fake ImGui background overlay must not remain in DrawRemoteNameplate"
    assert "RayWorldIntersection" not in draw_fn, "fake RayWorldIntersection occlusion must not remain in DrawRemoteNameplate"

    ren_cpp = read("CoopPrototype/Src/Coop3dNametagRenderer.cpp")
    for token in (
        "D3DCompile",
        "s_ptexZTarget",
        "gSceneZ.Load",
        "discard;",
        "D3D11StateGuard",
        "UpdateSubresource",
        "0.03f",
        "mathMatrixLookAt",
        "mathMatrixPerspectiveFov",
        "GetCamera()",
        "quadUv=",
        "m_depthProbeRequested",
    ):
        assert token in ren_cpp, f"missing in Coop3dNametagRenderer.cpp: {token}"

    cmake_txt = read("CoopPrototype/Src/CMakeLists.txt")
    for token in (
        "Coop3dNametagRaster.h",
        "Coop3dNametagRenderer.cpp",
        "Coop3dNametagRenderer.h",
        "d3d11",
        "d3dcompiler",
    ):
        assert token in cmake_txt, f"missing in CMakeLists.txt: {token}"

    ui_cpp = read("CoopPrototype/Src/CoopMultiplayerUi.cpp")
    for token in (
        "Show player nametags (3D)",
        "profile_show_nametags",
    ):
        assert token in ui_cpp, f"missing in CoopMultiplayerUi.cpp: {token}"

    print("run_remote_marker_tests: ALL PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
