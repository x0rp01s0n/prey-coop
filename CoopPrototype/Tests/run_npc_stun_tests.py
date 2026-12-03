#!/usr/bin/env python3
"""Exercise the shared native stun hooks and current-owner handoff."""

from run_npc_consciousness_tests import run_native_npc_tests


if __name__ == "__main__":
    run_native_npc_tests(r"""
void Bind(Fixture& fixture, uint64_t owner)
{
    fixture.actor.combat = true;
    fixture.mod.m_enemyNetIdsByEntity[fixture.actor.id] = 77;
    fixture.mod.m_enemyAuthorities[77] = {fixture.actor.id, stable, owner};
}

void Shoot(Fixture& owner, Fixture& shooter, uint64_t shooterAccount)
{
    owner.mod.m_activePacketSourceAccountToken = shooterAccount;
    owner.mod.m_remotePeers[shooterAccount].proxyEntityId = 24;
    shooter.Activate();
    shooter.npc.StartStun(shooter.playerEntity.GetId(), 6);
    assert(shooter.npc.nativeStarts == 0);
    assert(shooter.mod.sent.size() == 1 && shooter.mod.sent[0].command == Command::ReportStun);

    owner.Activate();
    owner.mod.HandleNpcConsciousness(shooter.mod.sent[0]);
    assert(owner.npc.IsStunned() && owner.npc.nativeStarts == 1 && owner.npc.lastInstigator == 24);
    assert(owner.mod.sent.size() == 1 && owner.mod.sent[0].command == Command::StartStun);
    assert(owner.mod.sent[0].instigatorAccountToken == shooterAccount);

    shooter.Activate();
    shooter.mod.HandleNpcConsciousness(owner.mod.sent[0]);
    assert(shooter.npc.IsStunned() && shooter.npc.nativeStarts == 1);
    assert(shooter.npc.lastInstigator == shooter.playerEntity.GetId());
    assert(shooter.mod.sent.size() == 1); // Replay cannot request a second stun.
}

int main()
{
    Fixture server;
    Fixture joiner;
    joiner.BeClient();
    Bind(server, host);
    Bind(joiner, host);
    Shoot(server, joiner, client);

    server.Activate();
    server.npc.StartStun(server.playerEntity.GetId(), 10); // Owner refreshes native stun.
    assert(server.npc.stunTime == 10 && server.mod.sent.size() == 2);
    joiner.Activate();
    joiner.mod.HandleNpcConsciousness(server.mod.sent.back());
    assert(joiner.npc.stunTime == 10);

    Bind(server, client);
    Bind(joiner, client);
    joiner.mod.HandleNpcConsciousness(server.mod.sent.back()); // Stale owner cannot extend.
    assert(joiner.npc.nativeStarts == 2);
    joiner.npc.StopStun(); // Only current owner publishes the end.
    assert(joiner.mod.sent.size() == 2 && joiner.mod.sent.back().command == Command::StopStun);
    server.Activate();
    server.mod.HandleNpcConsciousness(joiner.mod.sent.back());
    assert(!server.npc.IsStunned() && server.npc.nativeStops == 1 && server.mod.sent.size() == 2);

    Fixture clientOwner;
    Fixture hostShooter;
    clientOwner.BeClient();
    Bind(clientOwner, client);
    Bind(hostShooter, client);
    Shoot(clientOwner, hostShooter, host);

    clientOwner.Activate();
    auto packet = hostShooter.mod.sent[0];
    packet.worldEpoch = epoch - 1;
    clientOwner.mod.HandleNpcConsciousness(packet);
    packet.worldEpoch = epoch;
    packet.levelId = area + 1;
    clientOwner.mod.HandleNpcConsciousness(packet);
    assert(clientOwner.npc.nativeStarts == 1);

    Fixture ownerShot;
    Fixture observer;
    observer.BeClient();
    Bind(ownerShot, host);
    Bind(observer, host);
    ownerShot.Activate();
    ownerShot.npc.StartStun(ownerShot.playerEntity.GetId(), 6);
    assert(ownerShot.npc.IsStunned() && ownerShot.mod.sent.size() == 1);
    assert(ownerShot.mod.sent.back().command == Command::StartStun);
    observer.Activate();
    observer.mod.HandleNpcConsciousness(ownerShot.mod.sent.back());
    assert(observer.npc.IsStunned());
    ownerShot.Activate();
    ownerShot.npc.StopStun();
    assert(ownerShot.mod.sent.back().command == Command::StopStun);
    observer.Activate();
    observer.mod.HandleNpcConsciousness(ownerShot.mod.sent.back());
    assert(!observer.npc.IsStunned() && observer.mod.sent.empty());

    ownerShot.Activate();
    ownerShot.npc.StartStun(ownerShot.playerEntity.GetId(), 6);
    observer.Activate();
    observer.mod.HandleNpcConsciousness(ownerShot.mod.sent.back());
    assert(observer.npc.stunTime == 6 && observer.npc.nativeStarts == 2);
    observer.npc.dead = true;
    observer.mod.HandleNpcConsciousness(ownerShot.mod.sent.back());
    assert(observer.npc.nativeStarts == 2 && observer.mod.sent.empty());

    Fixture resistant;
    Bind(resistant, host);
    resistant.npc.canStun = false;
    resistant.mod.HandleNpcConsciousness(hostShooter.mod.sent[0]);
    assert(resistant.npc.nativeStarts == 1 && !resistant.npc.IsStunned() && resistant.mod.sent.empty());

    Fixture offline;
    Bind(offline, client);
    offline.mod.canSend = false;
    offline.npc.StartStun(offline.playerEntity.GetId(), 6);
    assert(offline.npc.IsStunned() && offline.mod.sent.empty());
    offline.npc.StopStun();
    assert(!offline.npc.IsStunned() && offline.mod.sent.empty());
}
""", "stun")
    print("NPC stun: owner and non-owner hits, refresh, recovery, old owner, and cleared state checks passed")
