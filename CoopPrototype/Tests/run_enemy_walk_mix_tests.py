#!/usr/bin/env python3
import os
import subprocess
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEST_CPP = os.path.join(REPO, "Tests", "CoopEnemyWalkMixPolicyTests.cpp")

with tempfile.TemporaryDirectory() as td:
    exe = os.path.join(td, "test_enemy_walk_mix")
    subprocess.run(["g++", "-std=c++20", "-Wall", "-Wextra", "-Werror", TEST_CPP, "-o", exe], check=True)
    subprocess.run([exe], check=True)

# Source regression anchors
rep = open(os.path.join(REPO, "Src", "CoopEnemyReplication.cpp")).read()
mod = open(os.path.join(REPO, "Src", "ModMain.cpp")).read()
proto = open(os.path.join(REPO, "Src", "CoopProtocol.h")).read()

for needle, name in [
    ("0x10A2C60", "CActionMovement::EvaluateMovementState hook RVA"),
    ("0x5011F0", "CAnimatedCharacter::UpdateMotionParameters hook RVA"),
    ("QueueLocalEnemyShiftEventForHook", "Authority Phantom Shift event emission"),
]:
    assert needle in mod, f"Missing {name} ({needle}) in ModMain.cpp"

for needle, name in [
    ("kEnemyAbilityFxPhantomShiftTelegraph", "ShiftTelegraph protocol kind"),
    ("kEnemyAbilityFxPhantomShiftBegin", "ShiftBegin protocol kind"),
    ("kEnemyAbilityFxPhantomShiftEnd", "ShiftEnd protocol kind"),
]:
    assert needle in proto, f"Missing {name} ({needle}) in CoopProtocol.h"

for needle, name in [
    ("CoopEnemyWalkMixPolicy::UpdateRemoteWalkMix", "Walk mix smoothing update"),
    ("CoopEnemyWalkMixPolicy::ResolveMovementActionState", "CActionMovement state override"),
    ("kEnemyAbilityFxPhantomShiftBegin", "Remote Phantom ShiftBegin native replay"),
]:
    assert needle in rep, f"Missing {name} ({needle}) in CoopEnemyReplication.cpp"

print("PASS source regression anchors for #14 (walk mix & native Phantom Shift)")
