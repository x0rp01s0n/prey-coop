#!/usr/bin/env python3
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "CoopPrototype" / "Src"
TESTS = ROOT / "CoopPrototype" / "Tests"


def require(text: str, needle: str, label: str) -> None:
    if needle not in text:
        raise AssertionError(f"missing {label}: {needle!r}")


def main() -> int:
    # 1. Compile and run CoopAreaObjectJournal unit test.
    with tempfile.TemporaryDirectory(prefix="coop_area_lease_test_") as td:
        exe = Path(td) / "test_bin"
        cmd = [
            "g++",
            "-std=c++17",
            "-Wall",
            "-Wextra",
            "-I",
            str(SRC),
            str(TESTS / "CoopDecentralizedAreaLeaseTests.cpp"),
            str(SRC / "CoopAreaObjectJournal.cpp"),
            "-o",
            str(exe),
        ]
        subprocess.run(cmd, check=True)
        subprocess.run([str(exe)], check=True)

    # 2. Verify key contract invariants in ModMain.cpp and CoopMultiplayerUi.cpp.
    mod_main = (SRC / "ModMain.cpp").read_text(encoding="utf-8", errors="ignore")
    ui = (SRC / "CoopMultiplayerUi.cpp").read_text(encoding="utf-8", errors="ignore")

    checks = [
        (mod_main, "uint32_t ModMain::GetHostActiveSessionWorldEpoch() const", "active host epoch helper"),
        (mod_main, "const bool hostActiveInPeerLevel =\n            IsHostWorldReadyForSaveTransfer() &&\n            IsKnownSameLevel(m_localLevelName, peer.levelName);", "TickAreaLease checks host world ready"),
        (mod_main, "const bool hostWorldReady = (peer.sessionFlags & CoopProtocol::kSessionFlagWorldReady) != 0;", "IsClientAreaAuthorityActive checks host world ready"),
        (mod_main, "m_sessionStatus = \"temporary area authority; host paused\";", "UpdateSessionGate temporary authority status"),
        (mod_main, "RecordHostLiveShadowAreaObjectEvent(sourceLevel, packet)", "HandleAreaObjectEvent records shadow journal"),
        (mod_main, "RecordHostLiveShadowAreaObjectEvent(payloadRemoteLevel, areaPacket);", "remote-area fast router records shadow journal"),
        (mod_main, "replaced host live shadow journal with client handoff journal level=", "client handoff replaces shadow journal"),
        (mod_main, "host resumed after client authority disconnect", "EndCoopLoadGuard crash fallback"),
        (mod_main, "client area authority disconnected", "RemoveRemotePeer crash fallback"),
        (mod_main, "area lease handoff timeout shadow fallback", "handoff timeout crash fallback"),
        (mod_main, "server area state ignored: client already live in leased area level=", "client keeps live leased area on failover or pause"),
        (mod_main, "if (m_networkMode == CoopNetworkMode::Host)\n        {\n            TickAreaLease(frameTime);\n            TickAreaJournalTransfer(frameTime);\n        }", "TickLoadControlNetwork pumps host area lease and journal transfer"),
        (mod_main, "const bool hostLoadControlPump =\n        m_networkMode == CoopNetworkMode::Host &&\n        m_loadControlNetworkPumpActive &&\n        m_saveLoadGuardActive;", "TickAreaJournalTransferForActivePeer allows paused host chunk pumping"),
        (mod_main, "packet.flags |= CoopProtocol::kSessionFlagHostInMainMenu;", "BuildSessionHelloPacket advertises host main menu flag"),
        (mod_main, "void ModMain::ReturnClientToHostMainMenuLobby(const char* reason)", "client returns to host main menu lobby helper"),
        (ui, "clientTempAreaAuthority", "UI suppresses blocking connecting modal during temp authority"),
    ]
    for text, needle, label in checks:
        require(text, needle, label)

    print("run_decentralized_area_lease_tests: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
