#!/usr/bin/env python3
import pathlib
import subprocess
import sys
import tempfile

REPO = pathlib.Path(__file__).resolve().parents[2]
SRC = REPO / "CoopPrototype" / "Src"
TESTS = REPO / "CoopPrototype" / "Tests"


def assert_contains(path: pathlib.Path, needle: str) -> None:
    text = path.read_text(encoding="utf-8")
    if needle not in text:
        raise AssertionError(f"missing anchor {needle!r} in {path}")


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        exe = pathlib.Path(tmp) / "shared_storage_policy_tests"
        subprocess.run(
            [
                "g++",
                "-std=c++17",
                "-Wall",
                "-Wextra",
                "-Werror",
                f"-I{SRC}",
                str(TESTS / "CoopSharedStoragePolicyTests.cpp"),
                "-o",
                str(exe),
            ],
            check=True,
        )
        subprocess.run([str(exe)], check=True)

    mod_h = SRC / "ModMain.h"
    mod_cpp = SRC / "ModMain.cpp"
    storage_cpp = SRC / "CoopSharedStorageSync.cpp"

    assert_contains(mod_h, "uint32_t lastAppliedSnapshotTransaction = 0;")
    assert_contains(mod_h, "ShouldDeferSharedStorageOpenFromPda")
    assert_contains(mod_h, "ResolveSharedStoragePeerEndpoint")
    assert_contains(mod_h, "TryCompletePendingSharedStorageOpen")
    assert_contains(mod_h, "CancelPendingSharedStorageOpen")
    assert_contains(mod_h, "RestoreOrphanedExternalInventoryMenuIfNeeded")

    assert_contains(mod_cpp, "ArkPDAComponent::FOpenExternalInventory.MakeHook()")
    assert_contains(mod_cpp, "ShouldDeferSharedStorageOpenFromPda")
    assert_contains(mod_cpp, "RestoreOrphanedExternalInventoryMenuIfNeeded(\"CArkExternalInventoryUI::Open deferred\")")
    assert_contains(mod_cpp, "coop_shared_storage_open_test")
    assert_contains(mod_cpp, "coop_shared_storage_close_test")

    assert_contains(storage_cpp, "CoopSharedStoragePolicy.h")
    assert_contains(storage_cpp, "host open request lazy register")
    assert_contains(storage_cpp, "record.lastAppliedSnapshotTransaction = transaction;")
    assert_contains(storage_cpp, "IsSharedStorageGrantAndSnapshotReady")
    assert_contains(storage_cpp, "ShouldClearPendingSharedStorageOpen")
    assert_contains(storage_cpp, "ResolveSharedStoragePeerEndpoint")
    assert_contains(storage_cpp, "CancelPendingSharedStorageOpen(\"open_denied\", false);")
    assert_contains(storage_cpp, "CancelPendingSharedStorageOpen(\"pending_open_timeout\", false);")

    print("PASS: run_shared_storage_open_tests.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
