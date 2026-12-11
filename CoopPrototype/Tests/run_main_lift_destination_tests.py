#!/usr/bin/env python3
"""Exercise real production main lift replay, settle-tail press, mid-transit guard, and timeout logic."""

import os
from pathlib import Path
import shlex
import subprocess
import tempfile


def extract_function(source: str, signature: str, next_marker: str) -> str:
    start = source.index(signature)
    end = source.index(next_marker, start)
    return source[start:end]


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    source = (root / "Src" / "ModMain.cpp").read_text()

    output_helper = extract_function(
        source,
        "static const char* ArkKioskPressedOutputFromButton(",
        "static bool ArkEntity_DispatchScriptOutputEvent_Hook(",
    )

    deferred_start = source.index(
        "const std::string pendingLink = m_pendingRemoteMainLiftTransitLink;"
    )
    button_start = source.index("button =\n", deferred_start)
    button_end = source.index(";", button_start) + 1
    deferred_button_expr = source[button_start:button_end]

    generic_press_fn = extract_function(
        source,
        "void ModMain::OnLocalAreaObjectGenericElevatorKioskButtonPressed(",
        "void ModMain::OnLocalHelicopterPassengerStartForHook(",
    )
    kiosk_press_fn = extract_function(
        source,
        "void ModMain::OnLocalAreaObjectKioskButtonPressed(",
        "bool ModMain::ShouldRouteLocalKioskPressToAreaAuthorityForHook(",
    )
    presentation_helpers = extract_function(
        source,
        "bool ModMain::IsRemoteMainLiftPresentationSettledAtPosition(",
        "void ModMain::TickMainLiftPassengerCarry(",
    )
    queue_hook_start = source.index("bool ModMain::QueueLocalAreaObjectEventForHook(")
    queue_hook_body_end = source.index(
        "    if (m_networkMode == CoopNetworkMode::Off)", queue_hook_start
    )
    queue_hook_prefix = source[queue_hook_start:queue_hook_body_end]

    fixture = (
        r"""
#include <algorithm>
#include <array>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <sstream>
#include <string>
#include <string_view>
#include <vector>

#include "CoopProtocol.h"

struct Vec3
{
    float x = 0.0f;
    float y = 0.0f;
    float z = 0.0f;
    Vec3() = default;
    Vec3(float x_, float y_, float z_) : x(x_), y(y_), z(z_) {}
    explicit Vec3(int) : x(0.0f), y(0.0f), z(0.0f) {}
    Vec3 operator-(const Vec3& rhs) const
    {
        return Vec3(x - rhs.x, y - rhs.y, z - rhs.z);
    }
    float GetLengthSquared() const { return x * x + y * y + z * z; }
};

constexpr int ZERO = 0;
constexpr uint64_t kCoopLobbyMainLiftGuid = 5617616201710343076ULL;
constexpr uint64_t kCoopLobbyMainLiftKioskGuid = 5360973934226282836ULL;

enum class CoopNetworkMode
{
    Off,
    Host,
    Client,
};

struct ArkInteractiveScreen
{
    uint64_t stableId = 0;
    uint64_t entityGuid = 0;
};
struct ArkGenericElevatorKiosk : ArkInteractiveScreen
{
    ArkGenericElevatorKiosk()
    {
        stableId = kCoopLobbyMainLiftKioskGuid;
        entityGuid = kCoopLobbyMainLiftKioskGuid;
    }
};
struct ArkKiosk : ArkInteractiveScreen
{
    ArkKiosk()
    {
        stableId = 9001ULL;
        entityGuid = 9001ULL;
    }
};

static std::string StatusToken(const std::string& text)
{
    return text.empty() ? "-" : text;
}

static std::string FormatVec3Trace(const Vec3& v)
{
    std::ostringstream oss;
    oss << "(" << v.x << "," << v.y << "," << v.z << ")";
    return oss.str();
}

"""
        + output_helper
        + r"""

struct FakeLift
{
    float z;
    FakeLift GetWorldPos() const { return *this; }
};

static std::string_view ReplayDestinationOutput(
    std::string_view pendingLink,
    float currentZ,
    float destinationZ)
{
    const FakeLift lift{currentZ};
    const auto* liftEntity = &lift;
    const FakeLift m_pendingRemoteMainLiftTransitTargetPosition{destinationZ};
    int button = -1;
"""
        + deferred_button_expr
        + r"""
    return ArkKioskPressedOutputFromButton(button);
}

struct QueuedEvent
{
    uint16_t eventKind = 0;
    uint64_t targetGuid = 0;
    uint16_t value = 0;
    uint32_t flags = 0;
    int32_t count = 0;
};

class ModMain
{
public:
    CoopNetworkMode m_networkMode = CoopNetworkMode::Client;
    bool m_clientAreaAuthority = false;
    bool m_applyingRemoteAreaObjectEvent = false;
    uint32_t m_localAreaObjectCommandMutationDepth = 0;
    float m_remoteAreaObjectEchoSuppressSeconds = 0.0f;
    bool m_remoteMainLiftPresentationActive = false;
    Vec3 m_remoteMainLiftTargetPosition = Vec3(ZERO);
    Vec3 m_remoteMainLiftVelocity = Vec3(ZERO);
    float m_remoteMainLiftPresentationSettleSeconds = 0.0f;
    float m_remoteMainLiftPresentationActiveSeconds = 0.0f;
    float m_remoteMainLiftPresentationStalledSeconds = 0.0f;
    uint32_t m_remoteMainLiftPresentationFrames = 0;
    std::string m_lastRemoteMainLiftPresentationEvent = "-";
    bool m_pendingRemoteMainLiftTransit = false;
    bool m_pendingRemoteMainLiftObserverReplay = false;
    bool m_replayingRemoteMainLiftKioskPress = false;
    uint32_t m_pendingRemoteMainLiftTransitDelayFrames = 0;
    uint32_t m_pendingRemoteMainLiftTransitAttempts = 0;
    std::string m_pendingRemoteMainLiftTransitLink;
    Vec3 m_pendingRemoteMainLiftTransitTargetPosition = Vec3(ZERO);
    bool m_pendingMainLiftOutagePresentation = false;
    bool m_mainLiftPassengerAttached = false;
    bool m_hasLiveLiftPosition = true;
    Vec3 m_liveLiftPosition = Vec3(0.0f, 0.0f, 478.0f);
    bool m_captureConsequence = false;
    uint16_t m_remoteAreaObjectConsequenceInputKind = 0;
    uint64_t m_remoteAreaObjectConsequenceInputEventId = 0;
    uint32_t m_capturedAreaObjectAuthorityOutcomes = 0;
    uint32_t m_reentrantAreaObjectEventSkips = 0;
    std::string m_lastAreaObjectEvent = "-";
    std::vector<QueuedEvent> m_queuedEvents;
    std::vector<std::string> m_logs;
    int m_transitScanCalls = 0;
    int m_kioskRecoveryCalls = 0;

    bool IsClientAreaAuthorityActive() const { return m_clientAreaAuthority; }
    bool ShouldCaptureRemoteAreaObjectConsequenceForHook(uint16_t) const
    {
        return m_captureConsequence;
    }
    bool TryGetLobbyMainLiftWorldPosition(Vec3& outPosition) const
    {
        if (!m_hasLiveLiftPosition)
            return false;
        outPosition = m_liveLiftPosition;
        return true;
    }
    uint64_t GetArkInteractiveScreenStableIdForCoop(
        ArkInteractiveScreen* screen,
        uint64_t* outEntityGuid,
        std::string*) const
    {
        if (!screen)
            return 0;
        if (outEntityGuid)
            *outEntityGuid = screen->entityGuid;
        return screen->stableId;
    }
    void ArmArkElevatorTransitScan(const char*, uint64_t = 0)
    {
        ++m_transitScanCalls;
    }
    void ArmKnownKioskActionRecovery(ArkKiosk*, int, const char*)
    {
        ++m_kioskRecoveryCalls;
    }
    void LogCoop(const std::string& msg) { m_logs.push_back(msg); }

    bool IsRemoteMainLiftPresentationSettledAtPosition(
        const Vec3& liftPosition,
        bool hasLiftPosition) const;
    bool IsRemoteMainLiftPresentationSettled() const;
    void ClearRemoteMainLiftPresentation(
        const char* eventReason,
        bool clearPendingTransit = false);
    void TickRemoteMainLiftPresentationState(
        const Vec3& liftPosition,
        bool hasLastPosition,
        bool liftMoving,
        float frameTime);
    void OnLocalAreaObjectGenericElevatorKioskButtonPressed(
        ArkGenericElevatorKiosk* kiosk,
        int button,
        const char* reason);
    void OnLocalAreaObjectKioskButtonPressed(
        ArkKiosk* kiosk,
        int button,
        const char* reason);
    bool QueueLocalAreaObjectEventForHook(
        uint16_t eventKind,
        uint64_t targetGuid,
        uint16_t value,
        uint32_t flags,
        const char* reason,
        int32_t count = 0,
        const char* textValue = nullptr);
};

"""
        + presentation_helpers
        + generic_press_fn
        + kiosk_press_fn
        + queue_hook_prefix
        + r"""
    (void)textValue;
    if (m_networkMode == CoopNetworkMode::Off)
        return false;
    m_queuedEvents.push_back({eventKind, targetGuid, value, flags, count});
    return true;
}

static void TestDestinationButtonMapping()
{
    assert(ReplayDestinationOutput("Life Support", 898.f, 338.f) == "ButtonThreePressed");
    assert(ReplayDestinationOutput("Life Support", 478.f, 338.f) == "ButtonThreePressed");
    assert(ReplayDestinationOutput("Life Support", 338.f, 338.f) == "ButtonThreePressed");
    assert(ReplayDestinationOutput("Lobby", 338.f, 478.f) == "ButtonTwoPressed");
    assert(ReplayDestinationOutput("Lobby", 898.f, 478.f) == "ButtonTwoPressed");
    assert(ReplayDestinationOutput("Arboretum", 478.f, 898.f) == "ButtonOnePressed");
    assert(ReplayDestinationOutput("Arboretum", 338.f, 898.f) == "ButtonOnePressed");
    assert(ReplayDestinationOutput("other", 898.f, 478.f) == "ButtonTwoPressed");
    assert(ReplayDestinationOutput("other", 478.f, 898.f) == "ButtonOnePressed");
}

static void TestSettledLocalPressAllowedAndClearsPresentation()
{
    ModMain mod;
    ArkGenericElevatorKiosk cabinKiosk;
    mod.m_remoteMainLiftPresentationActive = true;
    mod.m_remoteMainLiftTargetPosition = Vec3(0.0f, 0.0f, 478.0f);
    mod.m_remoteMainLiftPresentationSettleSeconds = 0.4f;
    mod.m_remoteMainLiftPresentationActiveSeconds = 12.0f;
    mod.m_remoteAreaObjectEchoSuppressSeconds = 0.75f;
    mod.m_liveLiftPosition = Vec3(0.0f, 0.0f, 478.0f);
    mod.m_mainLiftPassengerAttached = true;

    // Even with echo suppress window > 0 and presentation active in settle tail,
    // a real local cabin press must be forwarded AND clear presentation state so
    // the local cabin departing from z=478 does not wedge presentation active.
    mod.OnLocalAreaObjectGenericElevatorKioskButtonPressed(
        &cabinKiosk, 2, "ArkGenericElevatorKiosk::OnButtonPress output");
    assert(mod.m_queuedEvents.size() == 1);
    assert(mod.m_queuedEvents[0].eventKind ==
        CoopProtocol::kAreaObjectEventGenericElevatorKioskButtonPressed);
    assert(mod.m_queuedEvents[0].count == 2);
    assert(!mod.m_remoteMainLiftPresentationActive);
    assert(mod.m_remoteMainLiftPresentationSettleSeconds == 0.0f);
    assert(mod.m_remoteMainLiftPresentationActiveSeconds == 0.0f);
    assert(mod.m_remoteMainLiftPresentationStalledSeconds == 0.0f);

    // Cabin now departs toward Life Support without Host sending an ElevatorTransit:
    // presentation remains inactive and normal events are not wedged.
    mod.TickRemoteMainLiftPresentationState(
        Vec3(0.0f, 0.0f, 420.0f), true, true, 0.5f);
    assert(!mod.m_remoteMainLiftPresentationActive);
    assert(mod.QueueLocalAreaObjectEventForHook(
        CoopProtocol::kAreaObjectEventDoorOpen, 1234ULL, 1, 0, "door open"));
}

static void TestMidTransitPressBlocked()
{
    ModMain mod;
    ArkGenericElevatorKiosk cabinKiosk;
    mod.m_remoteMainLiftPresentationActive = true;
    mod.m_remoteMainLiftTargetPosition = Vec3(0.0f, 0.0f, 898.0f);
    mod.m_liveLiftPosition = Vec3(0.0f, 0.0f, 610.0f);
    mod.m_mainLiftPassengerAttached = true;

    // Moving mid-transit click must NOT be forwarded to Host and must keep
    // observer presentation active.
    mod.OnLocalAreaObjectGenericElevatorKioskButtonPressed(
        &cabinKiosk, 1, "ArkGenericElevatorKiosk::OnButtonPress output");
    assert(mod.m_queuedEvents.empty());
    assert(mod.m_remoteMainLiftPresentationActive);
    assert(mod.m_reentrantAreaObjectEventSkips == 1);

    // Pending deferred replay at target position must ALSO stay blocked.
    mod.m_liveLiftPosition = Vec3(0.0f, 0.0f, 898.0f);
    mod.m_pendingRemoteMainLiftTransit = true;
    mod.OnLocalAreaObjectGenericElevatorKioskButtonPressed(
        &cabinKiosk, 1, "ArkGenericElevatorKiosk::OnButtonPress output");
    assert(mod.m_queuedEvents.empty());
    assert(mod.m_remoteMainLiftPresentationActive);
    assert(mod.m_reentrantAreaObjectEventSkips == 2);

    // Pending outage presentation must ALSO stay blocked.
    mod.m_pendingRemoteMainLiftTransit = false;
    mod.m_pendingMainLiftOutagePresentation = true;
    mod.OnLocalAreaObjectGenericElevatorKioskButtonPressed(
        &cabinKiosk, 0, "ArkGenericElevatorKiosk::OnButtonPress output");
    assert(mod.m_queuedEvents.empty());
    assert(mod.m_remoteMainLiftPresentationActive);
    assert(mod.m_reentrantAreaObjectEventSkips == 3);
}

static void TestFloorCallKioskAndEchoSuppression()
{
    ModMain mod;
    ArkKiosk floorCallKiosk;
    ArkGenericElevatorKiosk cabinKiosk;
    mod.m_remoteMainLiftPresentationActive = true;
    mod.m_remoteMainLiftTargetPosition = Vec3(0.0f, 0.0f, 898.0f);
    mod.m_liveLiftPosition = Vec3(0.0f, 0.0f, 650.0f);

    // Outside-cabin player pressing an ArkKiosk (e.g. floor call / lobby kiosk)
    // is allowed even while remote lift presentation is mid-transit.
    mod.m_mainLiftPassengerAttached = false;
    mod.OnLocalAreaObjectKioskButtonPressed(
        &floorCallKiosk, 0, "ArkKiosk::OnButtonPress output");
    assert(mod.m_queuedEvents.size() == 1);
    assert(mod.m_queuedEvents[0].eventKind ==
        CoopProtocol::kAreaObjectEventKioskButtonPressed);
    assert(mod.m_remoteMainLiftPresentationActive);

    // Inside-cabin passenger mid-transit cannot leak ArkKiosk press.
    mod.m_mainLiftPassengerAttached = true;
    mod.OnLocalAreaObjectKioskButtonPressed(
        &floorCallKiosk, 0, "ArkKiosk::OnButtonPress output");
    assert(mod.m_queuedEvents.size() == 1);

    // Once settled at target, ArkKiosk press is allowed even when attached,
    // while delayed door/kiosk-state outputs remain suppressed during settle tail.
    mod.m_liveLiftPosition = Vec3(0.0f, 0.0f, 898.0f);
    mod.OnLocalAreaObjectKioskButtonPressed(
        &floorCallKiosk, 0, "ArkKiosk::OnButtonPress output");
    assert(mod.m_queuedEvents.size() == 2);
    assert(mod.m_remoteMainLiftPresentationActive);
    assert(!mod.QueueLocalAreaObjectEventForHook(
        CoopProtocol::kAreaObjectEventDoorOpen, 555ULL, 1, 0, "delayed door"));
    assert(!mod.QueueLocalAreaObjectEventForHook(
        CoopProtocol::kAreaObjectEventElevatorKioskState, 556ULL, 0, 0, "delayed kiosk state"));
    assert(mod.QueueLocalAreaObjectEventForHook(
        CoopProtocol::kAreaObjectEventMainLiftOutage, kCoopLobbyMainLiftGuid, 1, 0, "outage"));
    assert(mod.m_queuedEvents.size() == 3);

    // Remote replay / echo flags must never leak presses.
    mod.m_applyingRemoteAreaObjectEvent = true;
    mod.m_localAreaObjectCommandMutationDepth = 0;
    mod.OnLocalAreaObjectGenericElevatorKioskButtonPressed(
        &cabinKiosk, 0, "remote echo");
    mod.OnLocalAreaObjectKioskButtonPressed(
        &floorCallKiosk, 0, "remote echo");
    assert(mod.m_queuedEvents.size() == 3);

    mod.m_applyingRemoteAreaObjectEvent = false;
    mod.m_replayingRemoteMainLiftKioskPress = true;
    mod.OnLocalAreaObjectGenericElevatorKioskButtonPressed(
        &cabinKiosk, 0, "observer replay");
    mod.OnLocalAreaObjectKioskButtonPressed(
        &floorCallKiosk, 0, "observer replay");
    assert(mod.m_queuedEvents.size() == 3);
    assert(mod.m_remoteMainLiftPresentationActive);

    // Command mutation depth consistency: with m_localAreaObjectCommandMutationDepth > 0
    // OnLocalAreaObjectGenericElevatorKioskButtonPressed delegates to QueueLocalAreaObjectEventForHook
    // (same gate as OnLocalAreaObjectKioskButtonPressed).
    mod.m_replayingRemoteMainLiftKioskPress = false;
    mod.m_applyingRemoteAreaObjectEvent = true;
    mod.m_localAreaObjectCommandMutationDepth = 1;
    mod.m_captureConsequence = true;
    mod.OnLocalAreaObjectGenericElevatorKioskButtonPressed(
        &cabinKiosk, 1, "command mutation");
    assert(mod.m_queuedEvents.size() == 4);
    assert(!mod.m_remoteMainLiftPresentationActive);
}

static void TestSettleCompletionAndSafetyTimeouts()
{
    // 1. Normal completion after 2.0s settle at target.
    {
        ModMain mod;
        mod.m_remoteMainLiftPresentationActive = true;
        mod.m_remoteMainLiftTargetPosition = Vec3(0.0f, 0.0f, 338.0f);

        // 2.5s door-close wait before departing must NOT trigger stalled timeout.
        mod.TickRemoteMainLiftPresentationState(
            Vec3(0.0f, 0.0f, 478.0f), true, false, 2.5f);
        assert(mod.m_remoteMainLiftPresentationActive);

        // Cabin starts moving: stalled timer resets.
        mod.TickRemoteMainLiftPresentationState(
            Vec3(0.0f, 0.0f, 450.0f), true, true, 1.0f);
        assert(mod.m_remoteMainLiftPresentationActive);
        assert(mod.m_remoteMainLiftPresentationStalledSeconds == 0.0f);

        // Cabin arrives at z=338 and settles for 1.5s (still active), then +0.6s (clears).
        mod.TickRemoteMainLiftPresentationState(
            Vec3(0.0f, 0.0f, 338.0f), true, false, 1.5f);
        assert(mod.m_remoteMainLiftPresentationActive);
        mod.TickRemoteMainLiftPresentationState(
            Vec3(0.0f, 0.0f, 338.0f), true, false, 0.6f);
        assert(!mod.m_remoteMainLiftPresentationActive);
        assert(mod.m_logs.empty());
    }

    // 2. Stalled off-target safety timeout clears wedged presentation after 4.0s.
    {
        ModMain mod;
        mod.m_remoteMainLiftPresentationActive = true;
        mod.m_remoteMainLiftTargetPosition = Vec3(0.0f, 0.0f, 338.0f);

        mod.TickRemoteMainLiftPresentationState(
            Vec3(0.0f, 0.0f, 478.0f), true, false, 3.5f);
        assert(mod.m_remoteMainLiftPresentationActive);

        mod.TickRemoteMainLiftPresentationState(
            Vec3(0.0f, 0.0f, 478.0f), true, false, 0.6f);
        assert(!mod.m_remoteMainLiftPresentationActive);
        assert(mod.m_logs.size() == 1);
        assert(mod.m_logs[0].find("warning: cleared stalled") != std::string::npos);
    }

    // 3. Hard max-duration safety timeout clears presentation after 35.0s even while moving/pending.
    {
        ModMain mod;
        mod.m_remoteMainLiftPresentationActive = true;
        mod.m_pendingRemoteMainLiftTransit = true;
        mod.m_remoteMainLiftTargetPosition = Vec3(0.0f, 0.0f, 898.0f);

        for (int i = 0; i < 34; ++i)
        {
            mod.TickRemoteMainLiftPresentationState(
                Vec3(0.0f, 0.0f, 500.0f + static_cast<float>(i)), true, true, 1.0f);
            assert(mod.m_remoteMainLiftPresentationActive);
        }
        mod.TickRemoteMainLiftPresentationState(
            Vec3(0.0f, 0.0f, 540.0f), true, true, 1.5f);
        assert(!mod.m_remoteMainLiftPresentationActive);
        assert(!mod.m_pendingRemoteMainLiftTransit);
        assert(mod.m_logs.size() == 1);
        assert(mod.m_logs[0].find("warning: cleared timed-out") != std::string::npos);
    }
}

int main()
{
    TestDestinationButtonMapping();
    TestSettledLocalPressAllowedAndClearsPresentation();
    TestMidTransitPressBlocked();
    TestFloorCallKioskAndEchoSuppression();
    TestSettleCompletionAndSafetyTimeouts();
    return 0;
}
"""
    )

    with tempfile.TemporaryDirectory() as directory:
        cpp = Path(directory) / "main_lift_destination.cpp"
        binary = Path(directory) / "main_lift_destination"
        cpp.write_text(fixture)
        subprocess.run(
            shlex.split(os.environ.get("CXX", "c++"))
            + [
                "-std=c++17",
                "-Wall",
                "-Wextra",
                "-Werror",
                f"-I{root / 'Src'}",
                str(cpp),
                "-o",
                str(binary),
            ],
            check=True,
        )
        subprocess.run([str(binary)], check=True)


if __name__ == "__main__":
    main()
