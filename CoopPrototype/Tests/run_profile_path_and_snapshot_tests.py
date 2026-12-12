#!/usr/bin/env python3
"""Verify CryPak %USER% profile path resolution and host snapshot timeout bounding."""

import os
from pathlib import Path
import shlex
import subprocess
import tempfile


def main():
    src = Path(__file__).resolve().parents[1] / "Src"
    profile_header = (src / "CoopProfilePath.h").read_text()
    mod_cpp = (src / "ModMain.cpp").read_text()

    profile_body = profile_header[profile_header.index("namespace CoopProfilePath"):]
    tick_start = mod_cpp.index("void ModMain::TickSaveTransfer(float frameTime)")
    tick_end = mod_cpp.index("    if (!m_saveTransferSending)", tick_start)
    tick_body = mod_cpp[tick_start:tick_end] + "}\n"

    cpp = r"""
#include <algorithm>
#include <cassert>
#include <cctype>
#include <cstdint>
#include <cstring>
#include <filesystem>
#include <iostream>
#include <string>
#include <string_view>

namespace CoopFilesystem
{
std::filesystem::path envUserProfile;
inline std::filesystem::path FromUtf8(std::string_view value)
{
    std::string normalized(value);
    std::replace(normalized.begin(), normalized.end(), '\\', '/');
    return std::filesystem::path(normalized);
}
inline std::string ToUtf8(const std::filesystem::path& value) { return value.generic_string(); }
inline std::filesystem::path EnvironmentPath(const char* name)
{
    return std::strcmp(name, "USERPROFILE") == 0 ? envUserProfile : std::filesystem::path{};
}
}

struct ICVar
{
    std::string value;
    const char* GetString() const { return value.c_str(); }
};

struct IConsole
{
    ICVar userFolder;
    ICVar* GetCVar(const char* name)
    {
        return std::strcmp(name, "sys_user_folder") == 0 && !userFolder.value.empty() ? &userFolder : nullptr;
    }
};

struct ICryPak
{
    enum { g_nMaxPath = 2048, FLAGS_NO_LOWCASE = 16777216 };
    std::string aliasResult;
    std::string adjustedSaveGamesResult;
    const char* GetAlias(const char* name, bool) const
    {
        if (std::strcmp(name, "%USER%") != 0 || aliasResult.empty())
            return nullptr;
        return aliasResult.c_str();
    }
    const char* AdjustFileName(const char* src, char dst[g_nMaxPath], unsigned) const
    {
        if (std::strcmp(src, "%USER%/SaveGames") != 0 || adjustedSaveGamesResult.empty())
            return nullptr;
        std::strncpy(dst, adjustedSaveGamesResult.c_str(), g_nMaxPath - 1);
        dst[g_nMaxPath - 1] = '\0';
        return dst;
    }
};

struct SSystemGlobalEnvironment
{
    ICryPak* pCryPak = nullptr;
    IConsole* pConsole = nullptr;
};
SSystemGlobalEnvironment* gEnv = nullptr;

""" + profile_body + r"""

std::string StatusToken(const std::string& s) { return s; }
void LogCoop(const std::string&) {}
constexpr float kHostSnapshotPollTimeoutSeconds = 10.0f;
constexpr float kHostSnapshotRetrySeconds = 1.0f;

std::string mockExpectedObservedPath;
std::string mockResolvedFile;
std::filesystem::path mockSaveGamesRoot = "/redirected/Saved Games/Arkane Studios/Prey/SaveGames";

std::filesystem::path GetPreySaveGamesRoot() { return mockSaveGamesRoot; }

bool ResolveReadableSaveFile(const std::string& pathOrName, std::string& outPath)
{
    if (!mockExpectedObservedPath.empty() && pathOrName == mockExpectedObservedPath)
    {
        outPath = mockResolvedFile;
        return true;
    }
    return false;
}

bool FindNewestSaveCsf(std::string&) { return false; }

struct ModMain
{
    bool m_saveTransferSnapshotPending = false;
    bool m_saveTransferStarted = false;
    bool m_saveTransferSending = false;
    bool m_hostInternalSnapshotRetryPending = false;
    bool m_hostInternalSnapshotWriteCompleteReceived = false;
    bool m_hostInternalSnapshotWriteCompleteObserved = false;
    bool m_hasPendingHostWorldOffer = false;
    float m_saveTransferSnapshotWaitSeconds = 0.0f;
    float m_hostInternalSnapshotRetrySeconds = 0.0f;
    uint32_t m_saveTransferId = 1;
    uint32_t m_hostSnapshotConsecutiveTimeouts = 0;
    std::string m_saveTransferSourcePath;
    std::string m_hostInternalSnapshotObservedPath;
    std::string m_lastSaveTransferEvent;
    std::string startedTransferPath;

    void RequestHostSaveTransferSnapshot() {}
    bool StartHostSaveTransferFromFile(const std::string& path, uint32_t)
    {
        startedTransferPath = path;
        m_saveTransferSnapshotPending = false;
        m_hostSnapshotConsecutiveTimeouts = 0;
        return true;
    }
    void TickSaveTransfer(float frameTime);
};

""" + tick_body + r"""

int main()
{
    SSystemGlobalEnvironment env;
    ICryPak pak;
    IConsole console;
    gEnv = &env;
    CoopFilesystem::envUserProfile = "/home/user_c";

    // 1. CryPak %USER% alias overrides USERPROFILE/Saved Games when Saved Games is relocated.
    env.pCryPak = &pak;
    env.pConsole = &console;
    console.userFolder.value = "Arkane Studios/Prey";
    pak.aliasResult = "/mnt/d/Saved Games/Arkane Studios/Prey/";
    assert(CoopFilesystem::ToUtf8(CoopProfilePath::GetPreyProfileRoot()) == "/mnt/d/Saved Games/Arkane Studios/Prey");

    // 2. Unexpanded alias falls back to AdjustFileName("%USER%/SaveGames").
    pak.aliasResult = "%USER%";
    pak.adjustedSaveGamesResult = "/mnt/d/GOG/PreyProfile/SaveGames/";
    assert(CoopFilesystem::ToUtf8(CoopProfilePath::GetPreyProfileRoot()) == "/mnt/d/GOG/PreyProfile");

    // 3. Early boot (pCryPak == nullptr) falls back to Saved Games + sys_user_folder.
    env.pCryPak = nullptr;
    assert(CoopFilesystem::ToUtf8(CoopProfilePath::GetPreyProfileRoot()) == "/home/user_c/Saved Games/Arkane Studios/Prey");

    // 4. Absolute sys_user_folder is respected directly.
    console.userFolder.value = "/custom/prey/profile/";
    assert(CoopFilesystem::ToUtf8(CoopProfilePath::GetPreyProfileRoot()) == "/custom/prey/profile");

    // 5. Observed WriteComplete path resolves host snapshot even if bare slot name does not.
    {
        ModMain host;
        host.m_saveTransferSnapshotPending = true;
        host.m_saveTransferSourcePath = "CoopHostSnapshot";
        host.m_hostInternalSnapshotWriteCompleteReceived = true;
        host.m_hostInternalSnapshotWriteCompleteObserved = true;
        host.m_hostInternalSnapshotObservedPath = "%USER%/SaveGames/Campaign2/CoopHostSnapshot/save.CSF";
        mockExpectedObservedPath = host.m_hostInternalSnapshotObservedPath;
        mockResolvedFile = "/mnt/d/Saved Games/Arkane Studios/Prey/SaveGames/Campaign2/CoopHostSnapshot/save.CSF";
        host.TickSaveTransfer(0.1f);
        assert(host.startedTransferPath == mockResolvedFile);
        assert(!host.m_saveTransferSnapshotPending);
        assert(host.m_hostSnapshotConsecutiveTimeouts == 0);
    }

    // 6. Repeated unreadable snapshot timeouts stop re-offering after 3 attempts instead of looping forever.
    {
        mockExpectedObservedPath.clear();
        ModMain host;
        for (int attempt = 1; attempt <= 4; ++attempt)
        {
            host.m_saveTransferSnapshotPending = true;
            host.m_saveTransferSourcePath = "CoopHostSnapshot";
            host.m_hostInternalSnapshotWriteCompleteReceived = true;
            host.m_hostInternalSnapshotWriteCompleteObserved = true;
            host.m_hostInternalSnapshotObservedPath = "%USER%/SaveGames/Campaign0/CoopHostSnapshot/save.CSF";
            host.m_saveTransferSnapshotWaitSeconds = kHostSnapshotPollTimeoutSeconds;
            host.m_hasPendingHostWorldOffer = false;
            host.TickSaveTransfer(0.1f);
            assert(!host.m_saveTransferSnapshotPending);
            assert(host.m_lastSaveTransferEvent.find("observed=%USER%/SaveGames/Campaign0/CoopHostSnapshot/save.CSF") != std::string::npos);
            if (attempt < 3)
                assert(host.m_hasPendingHostWorldOffer);
            else
                assert(!host.m_hasPendingHostWorldOffer);
        }
    }

    std::cout << "Profile path %USER% resolution and host snapshot timeout cap passed\n";
    return 0;
}
"""

    with tempfile.TemporaryDirectory(prefix="prey-profile-path-") as tmp:
        src_path = Path(tmp) / "ProfilePathTests.cpp"
        bin_path = Path(tmp) / "ProfilePathTests"
        src_path.write_text(cpp)
        subprocess.run(
            [*shlex.split(os.environ.get("CXX", "c++")), "-std=c++17", "-Wall", "-Wextra", "-Werror", str(src_path), "-o", str(bin_path)],
            check=True,
        )
        subprocess.run([str(bin_path)], check=True)


if __name__ == "__main__":
    main()
