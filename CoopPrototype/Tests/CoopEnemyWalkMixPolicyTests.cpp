#include "../Src/CoopEnemyWalkMixPolicy.h"

#include <cmath>
#include <cstdio>
#include <cstdlib>

namespace
{
void Require(bool cond, const char* msg)
{
    if (!cond)
    {
        std::fprintf(stderr, "FAIL: %s\n", msg);
        std::exit(1);
    }
}

void TestForwardWalkStartsAndStopsCleanly()
{
    CoopEnemyWalkMixPolicy::RemoteWalkMixState state;
    CoopEnemyWalkMixPolicy::RemoteWalkMixInput in;
    in.tickSeconds = 1.0f / 60.0f;
    in.forwardX = 0.0f;
    in.forwardY = 1.0f;
    in.rightX = 1.0f;
    in.rightY = 0.0f;
    in.authorityContinuousMotion = true;

    // 2.4 m/s forward walk for 0.15s (9 frames)
    in.deltaX = 0.0f;
    in.deltaY = 2.4f * in.tickSeconds;
    for (int i = 0; i < 9; ++i)
        CoopEnemyWalkMixPolicy::UpdateRemoteWalkMix(state, in);

    Require(state.walkActive, "moving Phantom must activate Motion_Move");
    Require(state.localVelY > 1.8f, "forward walk must drive positive localVelY");
    Require(std::fabs(state.localVelX) < 0.01f, "forward walk must have ~0 strafe");
    Require(
        CoopEnemyWalkMixPolicy::ResolveMovementActionState(
            CoopEnemyWalkMixPolicy::kMovementStateIdle, state.walkActive, false, false) ==
            CoopEnemyWalkMixPolicy::kMovementStateMove,
        "moving Phantom must override Motion_Idle -> Motion_Move");

    // Stop moving completely: must exit Motion_Move within ~0.12s (never walk in place!)
    in.deltaX = 0.0f;
    in.deltaY = 0.0f;
    in.authorityContinuousMotion = false;
    for (int i = 0; i < 8; ++i)
        CoopEnemyWalkMixPolicy::UpdateRemoteWalkMix(state, in);

    Require(!state.walkActive, "stationary Phantom must exit Motion_Move promptly");
    Require(state.smoothedSpeed == 0.0f, "stationary Phantom must zero smoothedSpeed");
    Require(
        CoopEnemyWalkMixPolicy::ResolveMovementActionState(
            CoopEnemyWalkMixPolicy::kMovementStateMove, state.walkActive, false, false) ==
            CoopEnemyWalkMixPolicy::kMovementStateIdle,
        "stationary Phantom must clamp stale Motion_Move -> Motion_Idle");
    std::printf("PASS TestForwardWalkStartsAndStopsCleanly\n");
}

void TestLocalTargetWalkAndShootStrafeMix()
{
    // Phantom moves along +Y (toward Player A) while facing +X (shooting Player B in LocalTargetRemoteOwner!)
    // Local basis: forward = (+1, 0), right = (0, -1). Moving +Y means strafing LEFT (-right -> localVelX < 0)!
    CoopEnemyWalkMixPolicy::RemoteWalkMixState state;
    CoopEnemyWalkMixPolicy::RemoteWalkMixInput in;
    in.tickSeconds = 1.0f / 60.0f;
    in.forwardX = 1.0f;
    in.forwardY = 0.0f;
    in.rightX = 0.0f;
    in.rightY = -1.0f;
    // Even if authority flags momentarily omit Walking during an attack mix, visible displacement still drives legs!
    in.authorityContinuousMotion = false;
    in.deltaX = 0.0f;
    in.deltaY = 2.0f * in.tickSeconds;

    for (int i = 0; i < 10; ++i)
        CoopEnemyWalkMixPolicy::UpdateRemoteWalkMix(state, in);

    Require(state.walkActive, "LocalTargetRemoteOwner moving Phantom must stay in Motion_Move during attack mix");
    Require(state.localVelX < -1.4f, "strafing left while facing Player B must produce negative localVelX");
    Require(std::fabs(state.localVelY) < 0.01f, "pure sideways strafe must have ~0 localVelY");
    std::printf("PASS TestLocalTargetWalkAndShootStrafeMix\n");
}

void TestPacketPacingGapDoesNotFlickerIdle()
{
    CoopEnemyWalkMixPolicy::RemoteWalkMixState state;
    CoopEnemyWalkMixPolicy::RemoteWalkMixInput in;
    in.tickSeconds = 1.0f / 60.0f;
    in.authorityContinuousMotion = true;
    in.deltaY = 2.5f * in.tickSeconds;

    for (int i = 0; i < 8; ++i)
        CoopEnemyWalkMixPolicy::UpdateRemoteWalkMix(state, in);
    Require(state.walkActive, "walk active before packet gap");

    // 2 frames with zero delta while authority is still moving
    in.deltaY = 0.0f;
    for (int i = 0; i < 2; ++i)
        CoopEnemyWalkMixPolicy::UpdateRemoteWalkMix(state, in);

    Require(state.walkActive, "2-frame pacing gap must not flicker out of Motion_Move");
    Require(state.localVelY > 1.5f, "smoothed velocity must bridge brief pacing gap");
    std::printf("PASS TestPacketPacingGapDoesNotFlickerIdle\n");
}

void TestHardSnapAndBodyLockNeverWalk()
{
    CoopEnemyWalkMixPolicy::RemoteWalkMixState state;
    CoopEnemyWalkMixPolicy::RemoteWalkMixInput in;
    in.tickSeconds = 1.0f / 60.0f;
    in.authorityContinuousMotion = false;

    // 3m teleport snap in one frame -> must NOT activate walk!
    in.deltaY = 3.0f;
    in.hardSnap = true;
    CoopEnemyWalkMixPolicy::UpdateRemoteWalkMix(state, in);
    Require(!state.walkActive, "hard snap must never trigger walking legs");

    // Walk first, then enter Ragdoll / Shift / Gloo -> immediate reset!
    in.hardSnap = false;
    in.deltaY = 2.5f * in.tickSeconds;
    in.authorityContinuousMotion = true;
    for (int i = 0; i < 8; ++i)
        CoopEnemyWalkMixPolicy::UpdateRemoteWalkMix(state, in);
    Require(state.walkActive, "walk active before ragdoll/shift");

    in.blockedByBodyLockOrBurst = true;
    CoopEnemyWalkMixPolicy::UpdateRemoteWalkMix(state, in);
    Require(!state.walkActive, "ragdoll/shift/gloo must immediately clear walkActive");
    Require(
        CoopEnemyWalkMixPolicy::ResolveMovementActionState(
            CoopEnemyWalkMixPolicy::kMovementStateMove, true, true, false) ==
            CoopEnemyWalkMixPolicy::kMovementStateIdle,
        "body lock or burst must force Idle state");
    std::printf("PASS TestHardSnapAndBodyLockNeverWalk\n");
}
} // namespace

int main()
{
    TestForwardWalkStartsAndStopsCleanly();
    TestLocalTargetWalkAndShootStrafeMix();
    TestPacketPacingGapDoesNotFlickerIdle();
    TestHardSnapAndBodyLockNeverWalk();
    std::printf("PASS CoopEnemyWalkMixPolicyTests\n");
    return 0;
}
