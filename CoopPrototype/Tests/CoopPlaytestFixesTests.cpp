#include <cassert>
#include <cmath>
#include <cstdint>
#include <iostream>
#include <vector>

#include "../Src/CoopBreakableGlassPolicy.h"
#include "../Src/CoopEnemyRagdollPolicy.h"
#include "../Src/CoopSaveTransferPolicy.h"

namespace
{
constexpr uint32_t kFlagHitReacting = 1u << 12;
constexpr uint32_t kFlagRagdolled = 1u << 13;

void TestBreakableGlassEchoAndBatching()
{
    CoopBreakableGlassPolicy::EchoTracker tracker;
    tracker.RecordRemoteApplied(1001, 10.0f, 20.0f, 30.0f, 77, 100.0f);

    // Same GUID or nearby shard on same material within 2.5s must be suppressed.
    assert(tracker.ShouldSuppressLocalImpact(1001, 50.0f, 50.0f, 50.0f, 99, 100.5f));
    assert(tracker.ShouldSuppressLocalImpact(2002, 10.3f, 20.2f, 30.1f, 77, 101.2f));
    // Different pane far away or different material is NOT suppressed.
    assert(!tracker.ShouldSuppressLocalImpact(2002, 15.0f, 20.0f, 30.0f, 77, 101.2f));
    assert(!tracker.ShouldSuppressLocalImpact(2002, 10.1f, 20.0f, 30.0f, 88, 101.2f));
    // After TTL expires, local impacts are allowed again.
    assert(!tracker.ShouldSuppressLocalImpact(1001, 10.0f, 20.0f, 30.0f, 77, 103.0f));

    // Local explosion burst deduplication within 0.25s.
    tracker.RecordLocalSent(3003, 5.0f, 5.0f, 5.0f, 42, 200.0f);
    assert(tracker.ShouldSuppressLocalImpact(3004, 5.1f, 5.1f, 5.0f, 42, 200.1f));
    assert(!tracker.ShouldSuppressLocalImpact(3004, 5.1f, 5.1f, 5.0f, 42, 200.4f));

    // Deferred pre-physics queue deduplicates by GUID and drains at most 4 per tick.
    CoopBreakableGlassPolicy::DeferredRemoteImpactQueue<int> queue;
    for (int i = 1; i <= 10; ++i)
        queue.Enqueue(static_cast<uint64_t>(i), i);
    queue.Enqueue(5, 999); // duplicate GUID ignored
    assert(queue.Size() == 10);

    std::vector<int> batch;
    assert(queue.DrainBatch(batch) == 4);
    assert(batch.size() == 4 && batch[0] == 1 && batch[3] == 4);
    assert(queue.DrainBatch(batch) == 4);
    assert(batch[0] == 5 && batch[3] == 8);
    assert(queue.DrainBatch(batch) == 2);
    assert(batch[0] == 9 && batch[1] == 10);
    assert(queue.Empty());

    std::cout << "PASS TestBreakableGlassEchoAndBatching\n";
}

void TestEnemyRagdollPolicyAndUnderflowProtection()
{
    // Standing HitReacting must NOT permit local explosion ragdoll on remote-driven enemy.
    assert(!CoopEnemyRagdollPolicy::ShouldAllowLocalNativeRagdollEntry(
        true, false, false, kFlagHitReacting, kFlagRagdolled));
    // Explicit authority Ragdolled DOES permit it.
    assert(CoopEnemyRagdollPolicy::ShouldAllowLocalNativeRagdollEntry(
        true, false, false, kFlagRagdolled, kFlagRagdolled));
    // Local vanilla authority always permits it.
    assert(CoopEnemyRagdollPolicy::ShouldAllowLocalNativeRagdollEntry(
        false, true, false, 0, kFlagRagdolled));

    // Case 1: Stuck local explosive ragdoll (count=0, tracker=false) while authority stands.
    {
        CoopEnemyRagdollPolicy::RemoteRagdollSyncInput in = {};
        in.authorityRagdolled = false;
        in.localIsRagdolled = true;
        in.trackerApplied = false;
        in.inNativeRagdollFsmState = true;
        in.nativeIndefiniteCount = 0;
        in.mismatchSeconds = 0.15f;
        const auto d = CoopEnemyRagdollPolicy::EvaluateRemoteRagdollSync(in);
        assert(!d.shouldPopIndefinite); // CRITICAL: never underflow 0 -> 0xFFFFFFFFFFFFFFFF
        assert(!d.shouldZeroCorruptIndefiniteCount);
        assert(d.shouldZeroTimedRagdollInterval);
        assert(d.shouldZeroRagdollVelocity);
        assert(d.suppressRootTransformDrag);
        assert(!d.shouldForceStandUpFallback);
    }

    // Case 2: Still stuck after 0.35s grace -> force stand-up fallback + restore eAP_Alive physics.
    {
        CoopEnemyRagdollPolicy::RemoteRagdollSyncInput in = {};
        in.authorityRagdolled = false;
        in.localIsRagdolled = true;
        in.inNativeRagdollFsmState = true;
        in.nativeIndefiniteCount = 0;
        in.mismatchSeconds = 0.40f;
        const auto d = CoopEnemyRagdollPolicy::EvaluateRemoteRagdollSync(in);
        assert(d.shouldForceStandUpFallback);
        assert(d.shouldRestoreAlivePhysicsProfile);
        assert(d.suppressRootTransformDrag);
    }

    // Case 2a: Actively standing up inside ArkNpcStateRagdoll at 0.50s must NOT abort StandUp!
    {
        CoopEnemyRagdollPolicy::RemoteRagdollSyncInput in = {};
        in.authorityRagdolled = false;
        in.localIsRagdolled = false;
        in.localIsStandingUp = true;
        in.localPhysicsArticulated = true;
        in.inNativeRagdollFsmState = true;
        in.nativeIndefiniteCount = 0;
        in.standingUpSeconds = 0.50f;
        const auto d = CoopEnemyRagdollPolicy::EvaluateRemoteRagdollSync(in);
        assert(!d.shouldForceStandUpFallback);
        assert(!d.shouldRestoreAlivePhysicsProfile);
        assert(d.suppressRootTransformDrag);
    }

    // Case 2a2: Hung StandUp past 2.50s forces exit AND restores eAP_Alive physics.
    {
        CoopEnemyRagdollPolicy::RemoteRagdollSyncInput in = {};
        in.authorityRagdolled = false;
        in.localIsRagdolled = false;
        in.localIsStandingUp = true;
        in.localPhysicsArticulated = true;
        in.inNativeRagdollFsmState = true;
        in.nativeIndefiniteCount = 0;
        in.standingUpSeconds = 2.60f;
        const auto d = CoopEnemyRagdollPolicy::EvaluateRemoteRagdollSync(in);
        assert(d.shouldForceStandUpFallback);
        assert(d.shouldRestoreAlivePhysicsProfile);
        assert(d.suppressRootTransformDrag);
    }

    // Case 2a3: Zombie PE_ARTICULATED after FSM already left ragdoll restores eAP_Alive immediately.
    {
        CoopEnemyRagdollPolicy::RemoteRagdollSyncInput in = {};
        in.authorityRagdolled = false;
        in.localIsRagdolled = false;
        in.localIsStandingUp = false;
        in.localPhysicsArticulated = true;
        in.inNativeRagdollFsmState = false;
        const auto d = CoopEnemyRagdollPolicy::EvaluateRemoteRagdollSync(in);
        assert(!d.shouldForceStandUpFallback);
        assert(d.shouldRestoreAlivePhysicsProfile);
        assert(d.suppressRootTransformDrag);
    }

    // Case 2b: Once local ragdoll clears, root drag suppression clears immediately.
    {
        CoopEnemyRagdollPolicy::RemoteRagdollSyncInput in = {};
        in.authorityRagdolled = false;
        in.localIsRagdolled = false;
        in.inNativeRagdollFsmState = false;
        in.nativeIndefiniteCount = 0;
        in.mismatchSeconds = 0.0f;
        const auto d = CoopEnemyRagdollPolicy::EvaluateRemoteRagdollSync(in);
        assert(!d.shouldForceStandUpFallback);
        assert(!d.shouldRestoreAlivePhysicsProfile);
        assert(!d.suppressRootTransformDrag);
    }

    // Case 3: Underflowed uint64 refcount recovered safely without decrementing again.
    {
        CoopEnemyRagdollPolicy::RemoteRagdollSyncInput in = {};
        in.authorityRagdolled = false;
        in.localIsRagdolled = true;
        in.inNativeRagdollFsmState = true;
        in.nativeIndefiniteCount = UINT64_MAX;
        const auto d = CoopEnemyRagdollPolicy::EvaluateRemoteRagdollSync(in);
        assert(!d.shouldPopIndefinite);
        assert(d.shouldZeroCorruptIndefiniteCount);
    }

    // Case 4: Authority handoff safe pop vs underflow protection.
    {
        bool zeroCorrupt = false;
        assert(!CoopEnemyRagdollPolicy::ShouldPopIndefiniteOnAuthorityHandoff(true, 0, zeroCorrupt));
        assert(!zeroCorrupt);
        assert(CoopEnemyRagdollPolicy::ShouldPopIndefiniteOnAuthorityHandoff(true, 1, zeroCorrupt));
        assert(!zeroCorrupt);
        assert(!CoopEnemyRagdollPolicy::ShouldPopIndefiniteOnAuthorityHandoff(true, UINT64_MAX, zeroCorrupt));
        assert(zeroCorrupt);
    }

    std::cout << "PASS TestEnemyRagdollPolicyAndUnderflowProtection\n";
}

void TestMultiPeerSaveTransferAndAdaptiveRtt()
{
    // Direct P2P stays unthrottled regardless of peer count.
    assert(CoopSaveTransferPolicy::ComputeEndpointSendBudgetPerFrame(true, 4) ==
        CoopSaveTransferPolicy::kDirectP2PSendsPerFramePerPeer);
    assert(CoopSaveTransferPolicy::ComputeSaveTransferQueueLowWater(true, 4) ==
        CoopSaveTransferPolicy::kSaveTransferLowWaterDirect);

    // Relayed peers split shared relay budget fairly.
    assert(CoopSaveTransferPolicy::ComputeEndpointSendBudgetPerFrame(false, 1) == 16);
    assert(CoopSaveTransferPolicy::ComputeEndpointSendBudgetPerFrame(false, 4) == 4);
    assert(CoopSaveTransferPolicy::ComputeSaveTransferQueueLowWater(false, 1) == 48);
    assert(CoopSaveTransferPolicy::ComputeSaveTransferQueueLowWater(false, 4) == 12);

    // Per-endpoint queue cap supports 4 simultaneous downloading peers (384 total packets).
    assert(CoopSaveTransferPolicy::CanEnqueueReliableForEndpoint(96, 384));
    assert(!CoopSaveTransferPolicy::CanEnqueueReliableForEndpoint(256, 384));

    // Adaptive RTT resend timer: LAN (~5ms) stays at 120ms, transatlantic (~130ms) rises to ~287ms.
    float lanRtt = 0.0f;
    bool hasLan = false;
    CoopSaveTransferPolicy::UpdateSmoothedRtt(lanRtt, hasLan, 0.005f);
    assert(hasLan);
    const float lanResend = CoopSaveTransferPolicy::ComputeAdaptiveResendSeconds(lanRtt, hasLan, 1);
    assert(std::fabs(lanResend - 0.12f) < 0.001f);

    float usRtt = 0.0f;
    bool hasUs = false;
    CoopSaveTransferPolicy::UpdateSmoothedRtt(usRtt, hasUs, 0.130f);
    const float usResend = CoopSaveTransferPolicy::ComputeAdaptiveResendSeconds(usRtt, hasUs, 1);
    assert(usResend > 0.25f && usResend < 0.32f);
    // Exponential backoff caps cleanly at 1.5s.
    const float usBackoff = CoopSaveTransferPolicy::ComputeAdaptiveResendSeconds(usRtt, hasUs, 8);
    assert(std::fabs(usBackoff - 1.5f) < 0.001f);

    std::cout << "PASS TestMultiPeerSaveTransferAndAdaptiveRtt\n";
}
} // namespace

int main()
{
    TestBreakableGlassEchoAndBatching();
    TestEnemyRagdollPolicyAndUnderflowProtection();
    TestMultiPeerSaveTransferAndAdaptiveRtt();
    std::cout << "PASS CoopPlaytestFixesTests (#11, #12, #13)\n";
    return 0;
}
