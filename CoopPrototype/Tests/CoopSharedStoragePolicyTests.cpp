#include "CoopSharedStoragePolicy.h"

#include <cassert>
#include <iostream>

int main()
{
    using namespace CoopSharedStoragePolicy;

    // 1. ShouldBypassSharedStorageDefer
    assert(ShouldBypassSharedStorageDefer(true, 12345, true, true));
    assert(ShouldBypassSharedStorageDefer(false, 0, true, true));
    assert(ShouldBypassSharedStorageDefer(false, 12345, false, true));
    assert(ShouldBypassSharedStorageDefer(false, 12345, true, false));
    assert(!ShouldBypassSharedStorageDefer(false, 12345, true, true));

    // 2. IsSharedStorageGrantAndSnapshotReady
    // Snapshot applied before OpenGrant arrives
    assert(!IsSharedStorageGrantAndSnapshotReady(false, 0, 7));
    assert(IsSharedStorageGrantAndSnapshotReady(true, 7, 7));
    // OpenGrant arrives before Snapshot applied
    assert(!IsSharedStorageGrantAndSnapshotReady(true, 9, 0));
    assert(!IsSharedStorageGrantAndSnapshotReady(true, 9, 8));
    assert(IsSharedStorageGrantAndSnapshotReady(true, 9, 9));
    // Zero transaction id must never satisfy readiness
    assert(!IsSharedStorageGrantAndSnapshotReady(true, 0, 0));

    // 3. ShouldClearPendingSharedStorageOpen
    assert(!ShouldClearPendingSharedStorageOpen(false, 99.0f, kSharedStoragePendingOpenTimeoutSeconds, false, 1, 2));
    assert(!ShouldClearPendingSharedStorageOpen(true, 0.5f, kSharedStoragePendingOpenTimeoutSeconds, true, 42, 42));
    assert(!ShouldClearPendingSharedStorageOpen(true, 2.99f, kSharedStoragePendingOpenTimeoutSeconds, true, 42, 42));
    assert(ShouldClearPendingSharedStorageOpen(true, 3.0f, kSharedStoragePendingOpenTimeoutSeconds, true, 42, 42));
    assert(ShouldClearPendingSharedStorageOpen(true, 0.1f, kSharedStoragePendingOpenTimeoutSeconds, false, 42, 42));
    assert(ShouldClearPendingSharedStorageOpen(true, 0.1f, kSharedStoragePendingOpenTimeoutSeconds, true, 42, 99));

    // 4. ShouldAbortPendingSharedStorageCompletion
    assert(!ShouldAbortPendingSharedStorageCompletion(false, false, false, false, false, true));
    assert(ShouldAbortPendingSharedStorageCompletion(true, false, false, false, false, true));
    assert(ShouldAbortPendingSharedStorageCompletion(false, true, false, false, false, true));
    assert(ShouldAbortPendingSharedStorageCompletion(false, false, true, false, false, true));
    assert(ShouldAbortPendingSharedStorageCompletion(false, false, false, true, false, true));
    assert(ShouldAbortPendingSharedStorageCompletion(false, false, false, false, true, true));
    assert(ShouldAbortPendingSharedStorageCompletion(false, false, false, false, false, false));

    std::cout << "PASS: CoopSharedStoragePolicyTests\n";
    return 0;
}
