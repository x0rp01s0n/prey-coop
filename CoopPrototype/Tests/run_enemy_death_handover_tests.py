#!/usr/bin/env python3
"""Exercise the committed death and area-owner receive paths without Prey."""

import os
from pathlib import Path
import shlex
import subprocess
import tempfile


def main():
    source_dir = Path(__file__).resolve().parents[1] / "Src"
    replication = (source_dir / "CoopEnemyReplication.cpp").read_text()
    helpers = replication[
        replication.index("bool ModMain::HasCommittedEnemyDeath("):
        replication.index("IEntity* ModMain::TryBindClientLocalEnemyForLocomotion(")
    ]
    mirror_fallback = replication[
        replication.index("static bool ShouldFinishMirroredEnemyDeath("):
        replication.index("bool ModMain::ApplyEnemyDeathCommitToLocal(")
    ]
    dispatch_start = replication.index("void ModMain::HandleRemoteEnemyAuthorityStateOnAreaAuthority(")
    arbitration_start = replication.index("    const bool claim =", dispatch_start)
    dispatch = replication[dispatch_start:arbitration_start] + "    ++arbitrations;\n}\n"
    fixture = r"""
#include "CoopProtocol.h"
#include "CoopSerialSequence.h"
#include <cassert>
#include <string>
#include <unordered_map>

namespace CoopEnemyAuthorityPolicy { constexpr uint8_t kKnownAttention = 3; }
enum class CoopNetworkMode { Host, Client };
constexpr uint32_t INVALID_ENTITYID = 0;
constexpr uint64_t kTestMimicNetId = 1;
constexpr uint64_t net = 114, stable = 2000, archetype = 3000, host = 7, owner = 8, other = 9;
constexpr uint32_t alive = CoopProtocol::kEnemyRosterFlagAlive;
constexpr uint32_t authored = CoopProtocol::kEnemyRosterFlagLevelAuthored;
constexpr uint32_t death = CoopProtocol::kTestMimicStateFlagDead;
struct Env { bool pEntitySystem = true; };
Env env;
Env* gEnv = &env;

struct ModMain
{
    struct Roster { uint64_t stableEnemyId, archetypeId; uint32_t flags; };
    struct EnemyAuthorityState
    {
        uint64_t stableEnemyId = stable, archetypeId = archetype, authorityOwnerAccountToken = owner;
        uint32_t entityId = 200, authorityEpoch = 12, remoteAuthorityLastSequence = 39;
        uint32_t rosterFlags = authored | alive, rosterVersion = 3, rosterAnnouncedVersion = 3;
        uint32_t localDeathPresentationEpochSent = 0;
        bool sentDeadState = false;
    };
    struct Peer { bool sessionReady = true; std::string levelName = "LifeSupport"; };

    std::unordered_map<uint64_t, Roster> m_enemyRosterByNetId{{net, {stable, archetype, authored | alive}}};
    std::unordered_map<uint64_t, CoopProtocol::EnemyDeathPresentationPacket> m_enemyDeathPresentations;
    std::unordered_map<uint64_t, EnemyAuthorityState> m_enemyAuthorities{{net, {}}};
    std::unordered_map<uint64_t, Peer> m_remotePeers{{owner, {}}, {other, {}}};
    CoopNetworkMode m_networkMode = CoopNetworkMode::Host;
    bool m_enemyAttentionAuthoritySyncEnabled = true, m_enemyLocomotionSyncEnabled = true;
    bool m_syncTestMimicSpawn = false;
    uint64_t m_activePacketSourceAccountToken = owner;
    unsigned m_enemyAuthorityClaimsDenied = 0, m_enemyAuthorityCandidateReceives = 0;
    unsigned arbitrations = 0, announces = 0, applies = 0, relays = 0;
    uint32_t m_remoteAddress = 0;
    uint16_t m_remotePort = 0;
    uint64_t lastRelayExcludedAccount = 0;
    std::string m_localLevelName = "LifeSupport", m_lastEnemyAuthorityEvent;

    bool IsGameReady() const { return true; }
    bool IsClientAreaAuthorityActive() const { return m_networkMode == CoopNetworkMode::Client; }
    uint64_t GetLocalAccountToken() const { return host; }
    bool IsKnownSameLevel(const std::string& a, const std::string& b) const { return a == b; }
    EnemyAuthorityState* FindEnemyAuthorityByNetId(uint64_t id)
    {
        auto it = m_enemyAuthorities.find(id);
        return it == m_enemyAuthorities.end() ? nullptr : &it->second;
    }
    void EnsureEnemyRosterAnnounced(EnemyAuthorityState& state, const char*)
    {
        assert((state.rosterFlags & alive) == 0 && state.rosterAnnouncedVersion == 0);
        ++announces;
    }
    void ApplyEnemyLocomotionStateToLocal(const CoopProtocol::TestMimicStatePacket& packet)
    {
        assert((packet.flags & death) != 0 && announces == 1);
        ++applies;
    }
    void SendTestMimicStateTo(const CoopProtocol::TestMimicStatePacket&, uint32_t, uint16_t, const char*,
                            uint64_t excluded)
    {
        lastRelayExcludedAccount = excluded;
        ++relays;
    }
    void AppendEnemySyncTrace(const char*, const std::string&) {}
    bool HasCommittedEnemyDeath(uint64_t, uint64_t, uint64_t) const;
    bool SuppressLivingEnemyStateAfterDeath(const CoopProtocol::TestMimicStatePacket&);
    void HandleRemoteEnemyAuthorityStateOnAreaAuthority(const CoopProtocol::TestMimicStatePacket&, bool);
};
""" + helpers + dispatch + mirror_fallback + r"""
int main()
{
    // A confirmed peer kill may leave positive HP on its mirror. An already
    // dead, delayed, or locally credited native death must finish on its own.
    assert(ShouldFinishMirroredEnemyDeath(true, false, owner, host));
    assert(!ShouldFinishMirroredEnemyDeath(false, false, owner, host));
    assert(!ShouldFinishMirroredEnemyDeath(true, true, owner, host));
    assert(!ShouldFinishMirroredEnemyDeath(true, false, host, host));

    CoopProtocol::TestMimicStatePacket packet{};
    packet.enemyNetId = net;
    packet.entityGuid = stable;
    packet.archetypeId = archetype;
    packet.authorityEpoch = 12;
    packet.authorityOwnerAccountToken = owner;
    packet.sequence = 40;
    packet.sourceFlags = CoopProtocol::kEnemyStateSourceFlagAuthorityClaim;
    ModMain mod;
    mod.HandleRemoteEnemyAuthorityStateOnAreaAuthority(packet, false);
    assert(mod.arbitrations == 1 && "a living NPC can still switch attention normally");

    packet.flags = death;
    mod.HandleRemoteEnemyAuthorityStateOnAreaAuthority(packet, false);
    assert(mod.announces == 0 && "an unreliable dead pose cannot commit the roster");
    auto invalid = packet;
    invalid.authorityEpoch = 11;
    mod.HandleRemoteEnemyAuthorityStateOnAreaAuthority(invalid, true);
    invalid = packet;
    invalid.authorityOwnerAccountToken = other;
    mod.m_activePacketSourceAccountToken = other;
    mod.HandleRemoteEnemyAuthorityStateOnAreaAuthority(invalid, true);
    mod.m_activePacketSourceAccountToken = owner;
    invalid = packet;
    invalid.entityGuid = stable + 1;
    mod.HandleRemoteEnemyAuthorityStateOnAreaAuthority(invalid, true);
    invalid = packet;
    invalid.sequence = 39;
    mod.HandleRemoteEnemyAuthorityStateOnAreaAuthority(invalid, true);
    assert(mod.announces == 0 && mod.arbitrations == 1);
    assert(!mod.HasCommittedEnemyDeath(net, stable, archetype));

    mod.HandleRemoteEnemyAuthorityStateOnAreaAuthority(packet, true);
    mod.HandleRemoteEnemyAuthorityStateOnAreaAuthority(packet, true);
    assert(mod.announces == 1 && mod.applies == 1 && mod.relays == 1 && mod.arbitrations == 1);
    assert(mod.lastRelayExcludedAccount == owner);
    assert(mod.m_enemyAuthorities[net].rosterVersion == 4);
    // The local commit is still final if sending the roster must be retried.
    assert(mod.HasCommittedEnemyDeath(net, stable, archetype));
    packet.flags = 0;
    ++packet.sequence;
    ++packet.authorityEpoch;
    mod.HandleRemoteEnemyAuthorityStateOnAreaAuthority(packet, true);
    assert(mod.arbitrations == 1 && "a newer living claim cannot elect a corpse");
    assert(!mod.HasCommittedEnemyDeath(net, stable + 1, archetype));
    assert(!mod.HasCommittedEnemyDeath(net, stable, archetype + 1));
    assert(!mod.HasCommittedEnemyDeath(net, 0, archetype));

    mod = ModMain{};
    mod.m_networkMode = CoopNetworkMode::Client;
    packet.flags = death;
    packet.authorityEpoch = 12;
    mod.HandleRemoteEnemyAuthorityStateOnAreaAuthority(packet, true);
    assert(mod.announces == 1 && mod.applies == 1 && mod.arbitrations == 0);

    mod = ModMain{};
    packet.flags = 0;
    mod.m_enemyRosterByNetId[net].flags = authored;
    assert(mod.SuppressLivingEnemyStateAfterDeath(packet));
    mod.m_enemyRosterByNetId[net].flags = authored | alive;
    auto& presentation = mod.m_enemyDeathPresentations[net];
    presentation.stableEnemyId = stable;
    presentation.enemyArchetypeId = archetype;
    assert(mod.SuppressLivingEnemyStateAfterDeath(packet));
    packet.flags = death;
    assert(!mod.SuppressLivingEnemyStateAfterDeath(packet) && "the native death can still be applied");
    mod.m_enemyDeathPresentations.clear();
    assert(!mod.HasCommittedEnemyDeath(net, stable, archetype) && "no commitment remains after presentation state clears");
    mod.m_enemyAuthorities[net].localDeathPresentationEpochSent = 12;
    mod.m_enemyAuthorities[net].authorityEpoch = 13;
    assert(mod.HasCommittedEnemyDeath(net, stable, archetype));
}
"""
    with tempfile.TemporaryDirectory(prefix="prey-enemy-death-handover-") as directory:
        test = Path(directory) / "EnemyDeathHandoverTests.cpp"
        test.write_text(fixture)
        binary = test.with_suffix("")
        subprocess.run([
            *shlex.split(os.environ.get("CXX", "c++")), "-std=c++17", "-Wall", "-Wextra", "-Werror",
            "-I", str(source_dir), str(test), "-o", str(binary),
        ], check=True)
        subprocess.run([str(binary)], check=True)
    print("Enemy death handover: reliable owner, late living state, exact identity and reset checks passed")


if __name__ == "__main__":
    main()
