#include "../Src/CoopTurretTyphonPolicy.h"

#include <cassert>
#include <iostream>

int main()
{
    using namespace CoopTurretTyphonPolicy;

    static_assert(kArkTurretDefaultFactionGuid == 0xf420d2485537f8cbULL,
        "Default turret faction GUID must match PreyDll ArkTurret::OnNeuromodUsed");

    // Typhon status hostility checks.
    assert(!ShouldDefaultTurretsBeHostileToLocalPlayer(kArkTyphonStatusNone));
    assert(!ShouldDefaultTurretsBeHostileToLocalPlayer(kArkTyphonStatusPartial));
    assert(ShouldDefaultTurretsBeHostileToLocalPlayer(kArkTyphonStatusFull));
    assert(!ShouldDefaultTurretsBeHostileToLocalPlayer(-1));
    assert(!ShouldDefaultTurretsBeHostileToLocalPlayer(3));

    // Client owns turret authority, Host is targeted locally -> never suppress Host damage.
    {
        const auto d = EvaluateTurretProjectileSuppression(
            /*isHost=*/true,
            /*localOwnsAuthority=*/false,
            /*fallbackHostAuthority=*/false,
            /*targetIsLocalPlayer=*/true);
        assert(!d.suppressProjectile);
        assert(!d.requestAuthorityClaim);
    }

    // Host owns turret authority, Client is targeted locally -> never suppress, never steal authority.
    {
        const auto d = EvaluateTurretProjectileSuppression(
            /*isHost=*/false,
            /*localOwnsAuthority=*/false,
            /*fallbackHostAuthority=*/true,
            /*targetIsLocalPlayer=*/true);
        assert(!d.suppressProjectile);
        assert(!d.requestAuthorityClaim);
    }

    // Host fallback authority, Client turret targets an NPC -> suppress and request claim.
    {
        const auto d = EvaluateTurretProjectileSuppression(
            /*isHost=*/false,
            /*localOwnsAuthority=*/false,
            /*fallbackHostAuthority=*/true,
            /*targetIsLocalPlayer=*/false);
        assert(d.suppressProjectile);
        assert(d.requestAuthorityClaim);
    }

    // Client owns authority, Host turret targets an NPC -> suppress, do not claim.
    {
        const auto d = EvaluateTurretProjectileSuppression(
            /*isHost=*/true,
            /*localOwnsAuthority=*/false,
            /*fallbackHostAuthority=*/false,
            /*targetIsLocalPlayer=*/false);
        assert(d.suppressProjectile);
        assert(!d.requestAuthorityClaim);
    }

    // Owner targets an NPC -> allow native projectile.
    {
        const auto hostOwner = EvaluateTurretProjectileSuppression(
            /*isHost=*/true,
            /*localOwnsAuthority=*/true,
            /*fallbackHostAuthority=*/false,
            /*targetIsLocalPlayer=*/false);
        assert(!hostOwner.suppressProjectile);
        assert(!hostOwner.requestAuthorityClaim);

        const auto hostFallback = EvaluateTurretProjectileSuppression(
            /*isHost=*/true,
            /*localOwnsAuthority=*/false,
            /*fallbackHostAuthority=*/true,
            /*targetIsLocalPlayer=*/false);
        assert(!hostFallback.suppressProjectile);
        assert(!hostFallback.requestAuthorityClaim);

        const auto clientOwner = EvaluateTurretProjectileSuppression(
            /*isHost=*/false,
            /*localOwnsAuthority=*/true,
            /*fallbackHostAuthority=*/false,
            /*targetIsLocalPlayer=*/false);
        assert(!clientOwner.suppressProjectile);
        assert(!clientOwner.requestAuthorityClaim);
    }

    std::cout << "PASS CoopTurretTyphonPolicyTests\n";
    return 0;
}
