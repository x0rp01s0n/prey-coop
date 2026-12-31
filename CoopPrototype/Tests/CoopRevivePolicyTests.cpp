#include "../Src/CoopRevivePolicy.h"

#include <cassert>
#include <cmath>
#include <iostream>
#include <vector>

namespace
{
using namespace CoopRevivePolicy;

void TestMultiPeerReviveSurvivesThirdPeerActivity()
{
    ReviveHoldState state;
    const Vec3Like reviverPos{ 0.0f, 0.0f, 1.0f };
    const Vec3Like viewForward{ 0.0f, 1.0f, 0.0f };

    // Peer 200 is downed 1.5m ahead; Peer 300 is alive and moving around nearby.
    const std::vector<RevivePeerCandidate> peers = {
        { 300ULL, 30, false, true, { 0.5f, 0.5f, 1.0f } },
        { 200ULL, 20, true,  true, { 0.0f, 1.5f, 0.2f } },
    };

    bool completed = false;
    uint64_t completedToken = 0;
    for (int i = 0; i < 125; ++i)
    {
        // Even if candidate order shuffles every frame (simulating 3-player
        // packet arrivals), the hold stays locked onto Peer 200 and completes
        // cleanly at 2.0s without ever resetting!
        std::vector<RevivePeerCandidate> shuffled = peers;
        if (i % 2 == 1)
            std::swap(shuffled[0], shuffled[1]);

        const auto step = StepReviveHold(state, shuffled, true, true, reviverPos, viewForward, 0.016f);
        assert(!step.reviveJustCancelled);
        if (step.completedThisFrame)
        {
            completed = true;
            completedToken = step.completedTargetToken;
            break;
        }
        assert(state.holding);
        assert(state.targetToken == 200ULL);
    }

    assert(completed);
    assert(completedToken == 200ULL);
    std::cout << "PASS TestMultiPeerReviveSurvivesThirdPeerActivity\n";
}

void TestCloseRangeCrawlingUnderReviverNeverResets()
{
    ReviveHoldState state;
    const Vec3Like reviverPos{ 0.0f, 0.0f, 1.0f };
    const Vec3Like viewForward{ 0.0f, 1.0f, -0.4f };

    // Downed teammate starts 0.4m ahead, then crawls 0.5m slightly behind
    // the reviver's feet (within kReviveCloseOmniDistanceMeters = 1.05m).
    for (int i = 0; i < 60; ++i)
    {
        const float y = (i < 30) ? 0.4f : -0.35f;
        const std::vector<RevivePeerCandidate> peers = {
            { 200ULL, 20, true, true, { 0.1f, y, 0.2f } },
        };
        const auto step = StepReviveHold(state, peers, true, true, reviverPos, viewForward, 0.016f);
        assert(!step.reviveJustCancelled);
        assert(state.holding);
        assert(state.holdSeconds > 0.0f);
    }
    assert(state.holdSeconds >= 0.90f);
    std::cout << "PASS TestCloseRangeCrawlingUnderReviverNeverResets\n";
}

void TestBriefAimDipGraceAndReleaseCancel()
{
    ReviveHoldState state;
    const Vec3Like reviverPos{ 0.0f, 0.0f, 1.0f };
    const std::vector<RevivePeerCandidate> peers = {
        { 200ULL, 20, true, true, { 0.0f, 2.0f, 0.3f } },
    };

    // Hold for 1.0s looking at target.
    for (int i = 0; i < 50; ++i)
        StepReviveHold(state, peers, true, true, reviverPos, { 0.0f, 1.0f, 0.0f }, 0.02f);
    const float progressBeforeDip = state.holdSeconds;
    assert(progressBeforeDip >= 0.99f);

    // Look away for 0.20s (< 0.35s grace) while still holding F -> pauses, does NOT reset!
    for (int i = 0; i < 10; ++i)
    {
        const auto step = StepReviveHold(state, peers, true, true, reviverPos, { 0.0f, -1.0f, 0.0f }, 0.02f);
        assert(!step.reviveJustCancelled);
        assert(state.holding);
    }
    assert(std::fabs(state.holdSeconds - progressBeforeDip) < 1e-4f);

    // Release F -> immediate cancel notification to unlock downed player's crawl.
    const auto cancelStep = StepReviveHold(state, peers, true, false, reviverPos, { 0.0f, 1.0f, 0.0f }, 0.02f);
    assert(cancelStep.reviveJustCancelled);
    assert(cancelStep.cancelledTargetToken == 200ULL);
    assert(!state.holding);
    assert(state.holdSeconds == 0.0f);
    std::cout << "PASS TestBriefAimDipGraceAndReleaseCancel\n";
}

void TestMultiPeerStatusRouting()
{
    constexpr uint64_t kHost = 100ULL;
    constexpr uint64_t kClientA = 200ULL;
    constexpr uint64_t kClientB = 300ULL;

    // 1. Client A revives Client B -> Host relays to Client B, does NOT apply to Host.
    const auto relayRevive = EvaluatePlayerStatusRouting(true, kHost, kClientA, kClientB, true, false, false, true);
    assert(!relayRevive.applyLocally);
    assert(relayRevive.relayToTargetToken == kClientB);
    assert(!relayRevive.broadcastToOtherPeers);

    // 2. Client A sends ReviveInProgress for Client B -> Host relays to Client B.
    const auto relayProg = EvaluatePlayerStatusRouting(true, kHost, kClientA, kClientB, true, true, false, false);
    assert(!relayProg.applyLocally);
    assert(relayProg.relayToTargetToken == kClientB);

    // 3. Client B receives relayed ReviveInProgress -> applies locally.
    const auto clientBProg = EvaluatePlayerStatusRouting(false, kClientB, kClientA, kClientB, true, true, false, false);
    assert(clientBProg.applyLocally);
    assert(clientBProg.relayToTargetToken == 0);

    // 4. Client A revives Host -> Host applies locally.
    const auto reviveHost = EvaluatePlayerStatusRouting(true, kHost, kClientA, kHost, true, false, false, true);
    assert(reviveHost.applyLocally);
    assert(reviveHost.relayToTargetToken == 0);

    // 5. Client A goes downed -> Host applies locally AND broadcasts to other peers.
    const auto clientADowned = EvaluatePlayerStatusRouting(true, kHost, kClientA, 0, false, false, true, false);
    assert(clientADowned.applyLocally);
    assert(clientADowned.broadcastToOtherPeers);

    std::cout << "PASS TestMultiPeerStatusRouting\n";
}

void TestLocalDownedControlState()
{
    // Alive: prompts enabled, movement free.
    const auto alive = EvaluateLocalDownedControlState(false, false);
    assert(!alive.shouldDisableInteractionPrompt);
    assert(!alive.shouldRestrictMovement);

    // Downed, crawling alone: world prompts hidden (#10b), movement FREE so player can crawl.
    const auto downedAlone = EvaluateLocalDownedControlState(true, false);
    assert(downedAlone.shouldDisableInteractionPrompt);
    assert(!downedAlone.shouldRestrictMovement);

    // Downed, actively being revived: world prompts hidden (#10b) AND movement LOCKED (#10).
    const auto downedBeingRevived = EvaluateLocalDownedControlState(true, true);
    assert(downedBeingRevived.shouldDisableInteractionPrompt);
    assert(downedBeingRevived.shouldRestrictMovement);

    std::cout << "PASS TestLocalDownedControlState\n";
}
} // namespace

int main()
{
    TestMultiPeerReviveSurvivesThirdPeerActivity();
    TestCloseRangeCrawlingUnderReviverNeverResets();
    TestBriefAimDipGraceAndReleaseCancel();
    TestMultiPeerStatusRouting();
    TestLocalDownedControlState();
    std::cout << "PASS CoopRevivePolicyTests (#10 + #10b)\n";
    return 0;
}
