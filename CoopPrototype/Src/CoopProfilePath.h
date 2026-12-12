#pragma once

#include "CoopFilesystem.h"

#include <cctype>
#include <filesystem>
#include <string>
#include <string_view>

#if defined(_WIN32)
#include <knownfolders.h>
#include <objbase.h>
#include <shlobj.h>
#endif

#include <Prey/CrySystem/File/ICryPak.h>
#include <Prey/CrySystem/IConsole.h>
#include <Prey/CrySystem/ISystem.h>

namespace CoopProfilePath
{
inline bool IsExpandedAbsolutePath(const std::filesystem::path& path, std::string_view raw)
{
    return !raw.empty() && raw.find('%') == std::string_view::npos && path.is_absolute();
}

inline std::filesystem::path TrimTrailingSeparators(std::filesystem::path path)
{
    std::string utf8 = CoopFilesystem::ToUtf8(path);
    while (utf8.size() > 1 && (utf8.back() == '/' || utf8.back() == '\\'))
    {
        if (utf8.size() == 3 && utf8[1] == ':')
            break;
        utf8.pop_back();
    }
    return CoopFilesystem::FromUtf8(utf8);
}

inline std::filesystem::path ResolveCryPakUserRoot()
{
    if (!gEnv || !gEnv->pCryPak)
        return {};

    if (const char* alias = gEnv->pCryPak->GetAlias("%USER%", false))
    {
        const std::string_view raw(alias);
        const std::filesystem::path path = TrimTrailingSeparators(CoopFilesystem::FromUtf8(raw));
        if (IsExpandedAbsolutePath(path, raw))
            return path;
    }

    char adjusted[ICryPak::g_nMaxPath] = {};
    if (const char* resolved = gEnv->pCryPak->AdjustFileName("%USER%/SaveGames", adjusted, ICryPak::FLAGS_NO_LOWCASE))
    {
        const std::string_view raw(resolved);
        const std::filesystem::path path = TrimTrailingSeparators(CoopFilesystem::FromUtf8(raw));
        if (IsExpandedAbsolutePath(path, raw))
        {
            std::string leaf = CoopFilesystem::ToUtf8(path.filename());
            for (char& ch : leaf)
                ch = static_cast<char>(std::tolower(static_cast<unsigned char>(ch)));
            if (leaf == "savegames")
                return TrimTrailingSeparators(path.parent_path());
        }
    }

    return {};
}

inline std::filesystem::path GetWindowsSavedGamesRoot()
{
#if defined(_WIN32)
    PWSTR knownSavedGames = nullptr;
    if (SUCCEEDED(SHGetKnownFolderPath(FOLDERID_SavedGames, KF_FLAG_DEFAULT, nullptr, &knownSavedGames)) &&
        knownSavedGames)
    {
        std::filesystem::path resolved(knownSavedGames);
        CoTaskMemFree(knownSavedGames);
        if (!resolved.empty())
            return TrimTrailingSeparators(std::move(resolved));
    }
    else if (knownSavedGames)
    {
        CoTaskMemFree(knownSavedGames);
    }
#endif

    std::filesystem::path savedGames = CoopFilesystem::EnvironmentPath("USERPROFILE");
    if (savedGames.empty())
        return {};
    savedGames /= "Saved Games";
    return savedGames;
}

inline std::filesystem::path GetPreyProfileRoot()
{
    if (std::filesystem::path cryUserRoot = ResolveCryPakUserRoot(); !cryUserRoot.empty())
        return cryUserRoot;

    std::filesystem::path savedGames = GetWindowsSavedGamesRoot();
    if (savedGames.empty())
        return {};

    if (gEnv && gEnv->pConsole)
    {
        if (ICVar* userFolder = gEnv->pConsole->GetCVar("sys_user_folder"))
        {
            const char* value = userFolder->GetString();
            if (value && value[0])
            {
                const std::filesystem::path configured = CoopFilesystem::FromUtf8(value);
                return TrimTrailingSeparators(configured.is_absolute() ? configured : savedGames / configured);
            }
        }
    }

    return savedGames / "Arkane Studios" / "Prey";
}
}
