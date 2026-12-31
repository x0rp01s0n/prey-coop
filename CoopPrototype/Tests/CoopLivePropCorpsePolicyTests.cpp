#include "CoopLivePropCorpsePolicy.h"

#include <cassert>
#include <iostream>

int main()
{
    using namespace CoopLivePropCorpsePolicy;

    // 1. ShouldAllowPuppetEntityAsLiveProp
    assert(!ShouldAllowPuppetEntityAsLiveProp(true, false, false));
    assert(!ShouldAllowPuppetEntityAsLiveProp(true, true, true));
    assert(!ShouldAllowPuppetEntityAsLiveProp(false, true, false));
    assert(ShouldAllowPuppetEntityAsLiveProp(false, true, true));
    assert(ShouldAllowPuppetEntityAsLiveProp(false, false, false));
    assert(ShouldAllowPuppetEntityAsLiveProp(false, false, true));

    // 2. ShouldBypassRemoteEnemyTransformGate
    assert(!ShouldBypassRemoteEnemyTransformGate(false, false, false, false));
    assert(ShouldBypassRemoteEnemyTransformGate(true, false, false, false));
    assert(ShouldBypassRemoteEnemyTransformGate(false, true, false, false));
    assert(ShouldBypassRemoteEnemyTransformGate(false, false, true, false));
    assert(ShouldBypassRemoteEnemyTransformGate(false, false, false, true));

    // 3. SelectLivePropTrackingGuid
    assert(SelectLivePropTrackingGuid(0x123456789ULL, true, 999, 888, 777) == 0x123456789ULL);
    assert(SelectLivePropTrackingGuid(0, true, 0xC0DE000000001234ULL, 16827365897889152795ULL, 65037) == 0xC0DE000000001234ULL);
    const uint64_t operatorGuid = SelectLivePropTrackingGuid(0, true, 0, 16827365897889152795ULL, 130199);
    const uint64_t operatorGuidHost = SelectLivePropTrackingGuid(0, true, 0, 16827365897889152795ULL, 65037);
    assert((operatorGuid & kStableCorpseGuidTagMask) == kStableCorpseGuidTag);
    assert(operatorGuid == operatorGuidHost);
    assert(SelectLivePropTrackingGuid(0, true, 0, 0, 65037) == 0);
    assert(SelectLivePropTrackingGuid(0, false, 0, 0, 4012) == (kSyntheticGuidMask | 4012));
    assert(SelectLivePropTrackingGuid(0, false, 0, 0, 0) == 0);

    std::cout << "PASS: CoopLivePropCorpsePolicyTests\n";
    return 0;
}
