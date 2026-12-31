#!/usr/bin/env python3
"""Verify hot transform hook fast paths avoid VirtualQuery and policy probes for untracked and host-owned entities."""

import os
from pathlib import Path
import shlex
import subprocess
import tempfile


def main():
    src = Path(__file__).resolve().parents[1] / "Src"
    mod_cpp = (src / "ModMain.cpp").read_text()
    enemy_cpp = (src / "CoopEnemyReplication.cpp").read_text()

    proxy_start = mod_cpp.index("bool ModMain::ShouldBlockRemoteProxyTransformWrite(")
    proxy_end = mod_cpp.index("bool ModMain::ShouldSuppressProxyNpcNativeState(", proxy_start)
    proxy_body = mod_cpp[proxy_start:proxy_end]

    override_start = enemy_cpp.index("bool ModMain::TryGetRemoteDrivenEnemyTransformOverride(")
    override_end = enemy_cpp.index("bool ModMain::TryGetDebugEnemyAttentionOverride(", override_start)
    override_body = enemy_cpp[override_start:override_end]

    live_prop_cpp = (src / "CoopLivePropSync.cpp").read_text()
    assert "PreflightRuntimePointer" not in live_prop_cpp[
        live_prop_cpp.index("bool TryReadLivePropCollisionPayload("):
        live_prop_cpp.index("IEntity* ResolveLivePropCollisionPhysicsEntity(")
    ], "TryReadLivePropCollisionPayload must use TryReadRuntimeValue without PreflightRuntimePointer"
    assert "IsLikelyRuntimeCppObject" not in live_prop_cpp[
        live_prop_cpp.index("IEntity* ResolveLivePropCollisionPhysicsEntity("):
        live_prop_cpp.index("std::string DescribeCarryEntityForTrace(")
    ], "ResolveLivePropCollisionPhysicsEntity must avoid IsLikelyRuntimeCppObject VQ probes"
    q_coll_body = live_prop_cpp[
        live_prop_cpp.index("bool ModMain::QueueLivePropCollisionAuthority("):
        live_prop_cpp.index("bool ModMain::QueueLivePropXformContactAuthority(")
    ]
    assert q_coll_body.index("if (!chained && !directLocalContact)") < q_coll_body.index("CaptureLivePropState("), (
        "QueueLivePropCollisionAuthority must fast-reject untracked non-direct collisions before CaptureLivePropState"
    )
    q_xform_player = live_prop_cpp[
        live_prop_cpp.index("bool ModMain::QueueLivePropXformLocalPlayerAuthority("):
        live_prop_cpp.index("void ModMain::HandleLivePropCollisionEvent(")
    ]
    assert q_xform_player.index("IsLocalPlayerNearPosition(fastPosition") < q_xform_player.index("CaptureLivePropState("), (
        "QueueLivePropXformLocalPlayerAuthority must reject distant entities before CaptureLivePropState"
    )
    assert q_xform_player.index("CapturePhysicsDynamics(entity") < q_xform_player.index("CaptureLivePropState("), (
        "QueueLivePropXformLocalPlayerAuthority must reject stationary entities before CaptureLivePropState"
    )
    h_coll_body = live_prop_cpp[
        live_prop_cpp.index("void ModMain::HandleLivePropCollisionEvent("):
        live_prop_cpp.index("bool ModMain::IsLivePropHeldByPeer(")
    ]
    assert "worldOnlyContact" in h_coll_body and "IsSessionGameplayReady()" in h_coll_body, (
        "HandleLivePropCollisionEvent must gate on session readiness and fast-exit world-only contacts when m_liveProps is empty"
    )

    move_gate_cpp = (src / "CoopEnemyMovementGate.cpp").read_text()
    assert "IsReadableRuntimePointer" not in move_gate_cpp and "IsLikelyRuntimeCppObject" not in move_gate_cpp, (
        "GateRemoteDrivenEnemyMovement must avoid VirtualQuery preflights on per-tick NPC movement hooks"
    )

    for fn_header, next_header in [
        ("bool TrySetEnemyLegMotionParams(", "uint8_t ClampNativeAttentionLevel("),
        ("bool ModMain::ShouldBlockRemoteDrivenEnemyLook(", "bool ModMain::ShouldBlockRemoteDrivenEnemyLookaround("),
        ("bool ModMain::ShouldBlockRemoteDrivenEnemyLookaround(", "bool ModMain::ShouldBlockRemoteDrivenEnemyFacing("),
        ("bool ModMain::ShouldBlockRemoteDrivenEnemyFacing(", "void ModMain::RecordAuthorityEnemyMovementDesire("),
        ("void ModMain::RecordAuthorityEnemyMovementDesire(", "void ModMain::RecordAuthorityEnemyMovementRequest("),
        ("void ModMain::RecordAuthorityEnemyMovementRequest(", "void ModMain::RecordAuthorityEnemyMovementResult("),
    ]:
        start_idx = enemy_cpp.index(fn_header)
        end_idx = enemy_cpp.index(next_header, start_idx) if next_header in enemy_cpp[start_idx:] else start_idx + 1800
        span = enemy_cpp[start_idx:end_idx]
        assert "IsLikelyRuntimeCppObject" not in span and "IsReadableRuntimePointer" not in span and "IsExecutableRuntimePointer" not in span, (
            f"{fn_header} must not call VirtualQuery-backed probes on per-frame NPC ticks"
        )

    anim_cpp = (src / "CoopAnimationTest.cpp").read_text()
    for fn_header, next_header in [
        ("ActionBaseProbe ProbeActionBaseCandidate(", "std::string DumpResolvedFragmentIntsNear("),
        ("MannequinActionSnapshot CaptureMannequinActionSnapshot(", "std::string FormatMannequinActionSnapshot("),
    ]:
        start_idx = anim_cpp.index(fn_header)
        end_idx = anim_cpp.index(next_header, start_idx)
        span = anim_cpp[start_idx:end_idx]
        assert "IsLikelyRuntimeCppObject" not in span and "IsReadableRuntimePointer" not in span, (
            f"{fn_header} must avoid VirtualQuery probes on hot Mannequin transitions"
        )

    extractor_cpp = (src / "CoopRuntimeExtractor.cpp").read_text()
    lvl_span = extractor_cpp[
        extractor_cpp.index("std::string CoopRuntimeExtractor::GetCurrentLevelName() const"):
        extractor_cpp.index("std::string CoopRuntimeExtractor::GetExtractorRootPath() const")
    ]
    assert "IsLikelyRuntimeCppObject" not in lvl_span, (
        "CoopRuntimeExtractor::GetCurrentLevelName must avoid IsLikelyRuntimeCppObject VirtualQuery probes"
    )

    journal_cpp = (src / "CoopAreaStateJournal.cpp").read_text()
    assert "IsLikelyRuntimeCppObject" not in journal_cpp, (
        "CoopAreaStateJournal must avoid IsLikelyRuntimeCppObject VirtualQuery probes on entity transform events"
    )

    intent_cpp = (src / "CoopEnemyIntentGate.cpp").read_text()
    assert "IsLikelyRuntimeCppObject" not in intent_cpp, (
        "CoopEnemyIntentGate must avoid IsLikelyRuntimeCppObject VirtualQuery probes on per-tick NPC intent evaluation"
    )

    evt_span = mod_cpp[
        mod_cpp.index("void ModMain::OnCoopRuntimeEntityEvent("):
        mod_cpp.index("void ModMain::PurgeCoopRuntimeEntitiesForSave(")
    ]
    assert evt_span.index("if (!journaledEvent && event.event != ENTITY_EVENT_COLLISION)") < evt_span.index("GetCurrentLevelName()"), (
        "OnCoopRuntimeEntityEvent must filter non-journaled events before calling GetCurrentLevelName()"
    )
    for fn_header, next_header in [
        ("uint32_t ClassifyPoseWeapon(", "uint32_t CaptureLocalPoseWeaponClass("),
        ("void ModMain::RecordNpcSemanticTrace(", "void ModMain::RecordNpcAbilityFailureTrace("),
        ("ArkNpcAbility_Perform_SemanticTrace_Hook(", "static bool ArkOperatorLaserHelper_Update_Hook("),
    ]:
        if next_header in mod_cpp:
            span = mod_cpp[mod_cpp.index(fn_header):mod_cpp.index(next_header)]
        else:
            span = mod_cpp[mod_cpp.index(fn_header):mod_cpp.index(fn_header) + 1600]
        assert "IsLikelyRuntimeCppObject" not in span and "IsReadableRuntimePointer" not in span, (
            f"{fn_header} must avoid VirtualQuery probes on per-frame / per-ability runtime hooks"
        )

    cpp = r"""
#include "CoopLivePropCorpsePolicy.h"
#include <cassert>
#include <cmath>
#include <cstdint>
#include <iostream>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

using EntityId = unsigned;
constexpr EntityId INVALID_ENTITYID = 0;
constexpr int ZERO = 0;

struct Vec3
{
    float x = 0, y = 0, z = 0;
    Vec3() = default;
    explicit Vec3(int) {}
    Vec3(float a, float b, float c) : x(a), y(b), z(c) {}
    Vec3 operator-(const Vec3& o) const { return {x - o.x, y - o.y, z - o.z}; }
    float GetLength() const { return std::sqrt(x*x + y*y + z*z); }
};

struct Quat
{
    float w = 1, x = 0, y = 0, z = 0;
    static Quat CreateIdentity() { return {}; }
    void Normalize() {}
};

struct IEntityArchetype
{
    uint64_t id = 0;
    uint64_t GetId() const { return id; }
};

struct IEntity
{
    EntityId id = INVALID_ENTITYID;
    IEntityArchetype* archetype = nullptr;
    Vec3 pos{1.f, 2.f, 3.f};
    Quat rot = Quat::CreateIdentity();
    EntityId GetId() const { return id; }
    IEntityArchetype* GetArchetype() const { return archetype; }
    Vec3 GetWorldPos() const { return pos; }
    Quat GetWorldRotation() const { return rot; }
};

struct ArkNpc
{
    bool dead = false;
    bool IsDead() const { return dead; }
};
namespace EntityUtils
{
inline ArkNpc* GetArkNpc(IEntity*) { return nullptr; }
}
struct ArkPlayerCarry { EntityId m_pickedUpEntityId = INVALID_ENTITYID; };
struct ArkPlayerInteraction { ArkPlayerCarry m_playerCarry; };
struct ArkPlayer
{
    ArkPlayerInteraction m_interaction;
    static ArkPlayer* GetInstancePtr() { return nullptr; }
    static ArkPlayer& GetInstance() { static ArkPlayer s; return s; }
};

struct ITimer { float GetAsyncCurTime() const { return 10.0f; } };
struct SSystemGlobalEnvironment { int* pEntitySystem = nullptr; ITimer* pTimer = nullptr; };
SSystemGlobalEnvironment* gEnv = nullptr;

int gObjectProbes = 0;
int gGuardedCalls = 0;
int gEnvChecks = 0;
int gPolicyBuilds = 0;
bool gObjectProbeResult = true;

namespace CoopRuntimeGuards
{
bool IsLikelyRuntimeCppObject(const void*, size_t = sizeof(void*))
{
    ++gObjectProbes;
    return gObjectProbeResult;
}
}

template <typename T, typename Func>
bool TryGuardedCall(const char*, Func&& func, T& outValue, std::string* = nullptr)
{
    ++gGuardedCalls;
    outValue = func();
    return true;
}

bool EnvFlagEnabled(const char*)
{
    ++gEnvChecks;
    return false;
}

namespace CoopEnemyAuthorityPolicy { constexpr uint8_t kUnknownAttention = 0; }
namespace CoopEnemyControlPolicy
{
struct Context { bool remoteDriven = false; };
struct Decision
{
    bool remoteDriven = false;
    bool localVanillaAuthority = false;
    bool blockMovement = false;
    bool blockTurn = false;
    bool localFocus = false;
};
Decision Evaluate(const Context& c)
{
    Decision d;
    d.remoteDriven = c.remoteDriven;
    d.localVanillaAuthority = !c.remoteDriven;
    d.blockMovement = c.remoteDriven;
    d.blockTurn = c.remoteDriven;
    return d;
}
}

enum class CoopNetworkMode { Off, Host, Client };

struct EnemyAuthorityState
{
    uint64_t netId = 0;
    EntityId entityId = INVALID_ENTITYID;
    uint64_t archetypeId = 0;
    bool hasLastPosition = true;
    bool remoteLocomotionAuthority = false;
    bool remoteAuthorityHasAttention = false;
    uint8_t authorityAttentionLevel = 0;
    std::vector<int> attentionCandidates;
    uint64_t remoteTargetAccountToken = 0;
    bool remoteTransformNeedsAuthoritySnap = false;
    bool sentDeadState = false;
    Vec3 remoteTargetPosition;
};

struct EnemyRosterEntry { uint64_t archetypeId = 0; };
struct RemotePeer { EntityId proxyEntityId = INVALID_ENTITYID; };

struct ModMain
{
    CoopNetworkMode m_networkMode = CoopNetworkMode::Host;
    uint32_t m_remoteProxyTransformWriteDepth = 0;
    uint32_t m_remoteEnemyTransformWriteDepth = 0;
    bool m_livePropApplyActive = false;
    bool m_areaOverlayApplyActive = false;
    uint32_t m_remoteProxyTransformRequestBlocks = 0;
    uint32_t m_enemyTransformRequestBlocks = 0;
    bool m_enemyLocomotionSyncEnabled = true;
    bool gameplayReady = true;
    EntityId m_proxyEntityId = INVALID_ENTITYID;
    std::unordered_map<uint64_t, RemotePeer> m_remotePeers;
    std::unordered_set<EntityId> m_transitionRuntimeProxyEntityIds;
    std::unordered_map<EntityId, uint64_t> m_enemyNetIdsByEntity;
    std::unordered_map<EntityId, uint64_t> m_enemyStableSpawnIdsByEntity;
    std::unordered_map<uint64_t, EnemyAuthorityState> m_enemyAuthorities;
    std::unordered_map<uint64_t, EnemyRosterEntry> m_enemyRosterByNetId;
    std::string m_lastRemoteProxyTransformEvent;
    std::string m_lastEnemyLocomotionEvent;

    bool IsRemoteProxyEntity(EntityId entityId) const
    {
        if (entityId == INVALID_ENTITYID)
            return false;
        if (entityId == m_proxyEntityId)
            return true;
        if (m_transitionRuntimeProxyEntityIds.count(entityId))
            return true;
        for (const auto& kv : m_remotePeers)
            if (kv.second.proxyEntityId == entityId)
                return true;
        return false;
    }

    bool IsEnemyReplicationGameplayReady() const { return gameplayReady; }

    EnemyAuthorityState* FindEnemyAuthorityByNetId(uint64_t netId)
    {
        auto it = m_enemyAuthorities.find(netId);
        return it == m_enemyAuthorities.end() ? nullptr : &it->second;
    }

    void ClearRemoteEnemyMovementDesire(uint64_t, const char*) {}
    void AppendEnemySyncTrace(const char*, const std::string&) {}

    CoopEnemyControlPolicy::Context BuildLocalEnemyControlPolicyContext(const EnemyAuthorityState& s, const IEntity&) const
    {
        ++gPolicyBuilds;
        CoopEnemyControlPolicy::Context ctx;
        ctx.remoteDriven = m_networkMode == CoopNetworkMode::Client || s.remoteLocomotionAuthority || s.remoteAuthorityHasAttention;
        return ctx;
    }

    bool TryBuildReadOnlyLocalFacingMixTarget(const EnemyAuthorityState&, const IEntity&, float, Quat&) const { return false; }

    bool ShouldBlockRemoteProxyTransformWrite(IEntity* entity, const char* stage, EntityId preReadEntityId = INVALID_ENTITYID);
    bool TryGetRemoteDrivenEnemyTransformOverride(
        IEntity* entity, const char* stage, bool overridePosition, bool overrideRotation,
        Vec3& ioPosition, Quat& ioRotation, EntityId preReadEntityId = INVALID_ENTITYID);
};

""" + proxy_body + "\n" + override_body + r"""

int main()
{
    int dummyEntitySystem = 1;
    ITimer timer;
    SSystemGlobalEnvironment env{&dummyEntitySystem, &timer};
    gEnv = &env;

    ModMain host;
    host.m_networkMode = CoopNetworkMode::Host;
    host.m_remotePeers[1] = RemotePeer{900};

    IEntityArchetype arch{42};
    IEntity prop{10, &arch};
    IEntity hostNpc{20, &arch};
    IEntity remoteOwnedNpc{30, &arch};
    IEntity proxy{900, &arch};

    EnemyAuthorityState hostNpcState{};
    hostNpcState.netId = 1002;
    hostNpcState.entityId = 20;
    hostNpcState.archetypeId = 42;
    hostNpcState.hasLastPosition = true;
    host.m_enemyNetIdsByEntity[20] = 1002;
    host.m_enemyAuthorities[1002] = hostNpcState;

    EnemyAuthorityState remoteNpcState{};
    remoteNpcState.netId = 1003;
    remoteNpcState.entityId = 30;
    remoteNpcState.archetypeId = 42;
    remoteNpcState.hasLastPosition = true;
    remoteNpcState.remoteLocomotionAuthority = true;
    host.m_enemyNetIdsByEntity[30] = 1003;
    host.m_enemyAuthorities[1003] = remoteNpcState;

    Vec3 pos{9.f, 9.f, 9.f};
    Quat rot = Quat::CreateIdentity();

    // 1. Untracked prop uses zero VQ object probes, zero guarded calls, zero policy builds.
    gObjectProbes = gGuardedCalls = gPolicyBuilds = 0;
    assert(!host.ShouldBlockRemoteProxyTransformWrite(&prop, "SetPosRotScale", prop.id));
    assert(!host.TryGetRemoteDrivenEnemyTransformOverride(&prop, "SetPosRotScale", true, true, pos, rot, prop.id));
    assert(gObjectProbes == 0 && gGuardedCalls == 0 && gPolicyBuilds == 0);
    assert(gEnvChecks == 1);

    // 2. Host-owned NPC exits BEFORE IsLikelyRuntimeCppObject, GetArchetype, or BuildLocalEnemyControlPolicyContext!
    gObjectProbes = gGuardedCalls = gPolicyBuilds = 0;
    for (int i = 0; i < 50; ++i)
    {
        assert(!host.ShouldBlockRemoteProxyTransformWrite(&hostNpc, "SetRotation", hostNpc.id));
        assert(!host.TryGetRemoteDrivenEnemyTransformOverride(&hostNpc, "SetRotation", false, true, pos, rot, hostNpc.id));
    }
    assert(gObjectProbes == 0 && gGuardedCalls == 0 && gPolicyBuilds == 0);
    assert(gEnvChecks == 1); // EnvFlagEnabled cached once per process!

    // 3. Remote-owned NPC on Host STILL runs full validation and rewrites transform!
    gObjectProbes = gGuardedCalls = gPolicyBuilds = 0;
    assert(host.TryGetRemoteDrivenEnemyTransformOverride(&remoteOwnedNpc, "SetPosRotScale", true, true, pos, rot, remoteOwnedNpc.id));
    assert(gObjectProbes == 1 && gPolicyBuilds == 1 && pos.x == 1.f && pos.y == 2.f && pos.z == 3.f);

    // 4. Remote proxy is STILL blocked using preReadEntityId with zero guarded calls!
    gGuardedCalls = 0;
    assert(host.ShouldBlockRemoteProxyTransformWrite(&proxy, "SetRotation", proxy.id));
    assert(gGuardedCalls == 0 && host.m_remoteProxyTransformRequestBlocks == 1);

    // 5. Client-mode tracked NPC STILL runs full remote-driven override!
    ModMain client;
    client.m_networkMode = CoopNetworkMode::Client;
    client.m_enemyNetIdsByEntity[20] = 1002;
    client.m_enemyAuthorities[1002] = hostNpcState;
    pos = Vec3{9.f, 9.f, 9.f};
    gObjectProbes = gPolicyBuilds = 0;
    assert(client.TryGetRemoteDrivenEnemyTransformOverride(&hostNpc, "SetPosRotScale", true, true, pos, rot, hostNpc.id));
    assert(gObjectProbes == 1 && gPolicyBuilds == 1 && pos.x == 1.f);

    // 6. Dead enemy and LiveProp apply bypass remote transform override.
    client.m_livePropApplyActive = true;
    assert(!client.TryGetRemoteDrivenEnemyTransformOverride(&hostNpc, "SetPosRotScale", true, true, pos, rot, hostNpc.id));
    client.m_livePropApplyActive = false;
    client.m_enemyAuthorities[1002].sentDeadState = true;
    assert(!client.TryGetRemoteDrivenEnemyTransformOverride(&hostNpc, "SetPosRotScale", true, true, pos, rot, hostNpc.id));

    std::cout << "Hot transform hook fast-path tests passed\n";
    return 0;
}
"""

    with tempfile.TemporaryDirectory(prefix="prey-hot-transform-") as tmp:
        src_path = Path(tmp) / "HotTransformTests.cpp"
        bin_path = Path(tmp) / "HotTransformTests"
        src_path.write_text(cpp)
        subprocess.run(
            [*shlex.split(os.environ.get("CXX", "c++")), "-std=c++17", "-Wall", "-Wextra", "-Werror", f"-I{src}", str(src_path), "-o", str(bin_path)],
            check=True,
        )
        subprocess.run([str(bin_path)], check=True)


if __name__ == "__main__":
    main()
