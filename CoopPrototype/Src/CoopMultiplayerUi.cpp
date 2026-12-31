#include "ModMain.h"
#include <Prey/GameDll/ark/player/ArkPlayer.h>

#include <algorithm>
#include <array>
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <thread>
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <Windows.h>
#include <Xinput.h>
#include <objbase.h>
#include <shellapi.h>

#include <imgui.h>
#include <imgui_internal.h>
#include <imgui_stdlib.h>

namespace
{
struct PlayerModelOption
{
    const char* label;
    uint64_t archetypeId;
};

constexpr std::array<PlayerModelOption, 6> kPlayerModels = {{
    {"Danielle Sho", 10739735956144685671ull},
    {"Morgan Yu (male)", 10739735956144685617ull},
    {"Morgan Yu (female)", 10739735956144685618ull},
    {"Sylvain Bellamy", 10739735956144685611ull},
    {"Grant Lockwood", 10739735956144685776ull},
    {"Mariana Arias", 10739735956144685771ull},
}};

bool IsValidIpv4Address(const std::string& value)
{
    unsigned octets[4] = {};
    char trailing = '\0';
    if (std::sscanf(
            value.c_str(),
            "%u.%u.%u.%u%c",
            &octets[0],
            &octets[1],
            &octets[2],
            &octets[3],
            &trailing) != 4)
    {
        return false;
    }
    return octets[0] <= 255 && octets[1] <= 255 && octets[2] <= 255 && octets[3] <= 255;
}

std::string FormatAccountToken(uint64_t token)
{
    char text[19] = {};
    std::snprintf(text, sizeof(text), "0x%016llX", static_cast<unsigned long long>(token));
    return text;
}

std::string FormatIpv4(uint32_t address)
{
    const auto* bytes = reinterpret_cast<const unsigned char*>(&address);
    char text[16] = {};
    std::snprintf(text, sizeof(text), "%u.%u.%u.%u", bytes[0], bytes[1], bytes[2], bytes[3]);
    return text;
}

template<typename Entry>
bool MatchesSearch(const Entry& entry, const std::string& search)
{
    if (search.empty())
        return true;
    std::string haystack = entry.serverName + " " + entry.hostUsername + " " + entry.levelName + " " + FormatIpv4(entry.address);
    std::string needle = search;
    std::transform(haystack.begin(), haystack.end(), haystack.begin(), [](unsigned char ch) { return static_cast<char>(std::tolower(ch)); });
    std::transform(needle.begin(), needle.end(), needle.begin(), [](unsigned char ch) { return static_cast<char>(std::tolower(ch)); });
    return haystack.find(needle) != std::string::npos;
}

bool BookmarkMatches(const CoopServerBookmark& bookmark, const std::string& address, uint16_t port)
{
    return bookmark.address == address && bookmark.port == port;
}

void DrawSectionLabel(const char* label)
{
    ImGui::PushStyleColor(ImGuiCol_Text, ImVec4(0.48f, 0.82f, 0.86f, 1.0f));
    ImGui::TextUnformatted(label);
    ImGui::PopStyleColor();
    ImGui::Separator();
}

struct GamepadButtonEdges
{
    bool connected = false;
    WORD heldButtons = 0;
    WORD pressedButtons = 0;
    bool back = false;
    bool previousTab = false;
    bool nextTab = false;
};

GamepadButtonEdges PollXInputButtonEdges()
{
    using GetStateFn = DWORD(WINAPI*)(DWORD, XINPUT_STATE*);
    static GetStateFn getState = []() -> GetStateFn
    {
        constexpr const char* kLibraries[] = {"xinput1_4.dll", "xinput1_3.dll", "xinput9_1_0.dll"};
        for (const char* library : kLibraries)
        {
            if (HMODULE module = LoadLibraryA(library))
            {
                if (auto* function = GetProcAddress(module, "XInputGetState"))
                    return reinterpret_cast<GetStateFn>(function);
            }
        }
        return nullptr;
    }();
    static std::array<WORD, XUSER_MAX_COUNT> previousButtons = {};

    GamepadButtonEdges edges;
    if (!getState)
        return edges;
    for (DWORD user = 0; user < XUSER_MAX_COUNT; ++user)
    {
        XINPUT_STATE state = {};
        const bool connected = getState(user, &state) == ERROR_SUCCESS;
        const WORD buttons = connected ? state.Gamepad.wButtons : 0;
        const WORD pressed = static_cast<WORD>(buttons & ~previousButtons[user]);
        previousButtons[user] = buttons;
        edges.connected = edges.connected || connected;
        edges.heldButtons = static_cast<WORD>(edges.heldButtons | buttons);
        edges.pressedButtons = static_cast<WORD>(edges.pressedButtons | pressed);
        edges.back = edges.back || (pressed & XINPUT_GAMEPAD_B) != 0;
        edges.previousTab = edges.previousTab || (pressed & XINPUT_GAMEPAD_LEFT_SHOULDER) != 0;
        edges.nextTab = edges.nextTab || (pressed & XINPUT_GAMEPAD_RIGHT_SHOULDER) != 0;
    }
    return edges;
}

void PublishXInputState(ImGuiIO& io, const GamepadButtonEdges& state, bool suppressed)
{
    if (state.connected)
        io.BackendFlags |= ImGuiBackendFlags_HasGamepad;
    else
        io.BackendFlags &= ~ImGuiBackendFlags_HasGamepad;
    const WORD heldButtons = suppressed ? 0 : state.heldButtons;
    io.AddKeyEvent(ImGuiKey_GamepadFaceDown, (heldButtons & XINPUT_GAMEPAD_A) != 0);
    io.AddKeyEvent(ImGuiKey_GamepadFaceLeft, (heldButtons & XINPUT_GAMEPAD_X) != 0);
    io.AddKeyEvent(ImGuiKey_GamepadFaceUp, (heldButtons & XINPUT_GAMEPAD_Y) != 0);
    io.AddKeyEvent(ImGuiKey_GamepadDpadLeft, (heldButtons & XINPUT_GAMEPAD_DPAD_LEFT) != 0);
    io.AddKeyEvent(ImGuiKey_GamepadDpadRight, (heldButtons & XINPUT_GAMEPAD_DPAD_RIGHT) != 0);
    io.AddKeyEvent(ImGuiKey_GamepadDpadUp, (heldButtons & XINPUT_GAMEPAD_DPAD_UP) != 0);
    io.AddKeyEvent(ImGuiKey_GamepadDpadDown, (heldButtons & XINPUT_GAMEPAD_DPAD_DOWN) != 0);
}
}

void ModMain::DrawMultiplayerUi()
{
    if (!m_showMultiplayerUi)
    {
        if (m_multiplayerInNativeOptions)
        {
            if (!m_joinOverlayActive)
                ReleaseJoinInputBlock("native options menu");
            return;
        }
        if (m_multiplayerRestoreChairloaderGuiOnClose)
            CloseMultiplayerUi("multiplayer menu closed");
        else if (!m_joinOverlayActive)
            ReleaseJoinInputBlock("multiplayer menu closed");
        return;
    }

    // The native production path draws from MainUpdate while Chairloader's
    // debug GUI stays disabled. This timestamp keeps input capture tied to an
    // actually rendered multiplayer frame rather than the F1 menu state.
    m_lastChairloaderDrawTickMs = GetTickCount64();

    ImGuiIO& io = ImGui::GetIO();
    io.ConfigFlags |= ImGuiConfigFlags_NavEnableKeyboard | ImGuiConfigFlags_NavEnableGamepad;
    m_multiplayerUiMouseX = io.MousePos.x;
    m_multiplayerUiMouseY = io.MousePos.y;
    if (ImGui::IsMouseClicked(ImGuiMouseButton_Left, false))
        ++m_multiplayerUiMouseClicks;
    m_multiplayerUiNavActive = io.NavActive;
    m_multiplayerUiWantCaptureMouse = io.WantCaptureMouse;
    ApplyJoinInputBlock("multiplayer menu");
    TickServerBrowser();
    if (!m_serverBrowserInitialRefresh)
    {
        m_serverBrowserInitialRefresh = true;
        RefreshServerBrowser();
    }

    const ImGuiViewport* viewport = ImGui::GetMainViewport();
    const float baseFontPx = std::max(1.0f, (ImGui::GetFont() ? ImGui::GetFont()->FontSize : 16.0f) * io.FontGlobalScale);
    const float minReadablePx = 13.5f;
    const float minFontScale = std::clamp(minReadablePx / baseFontPx, 0.55f, 1.0f);
    const float uiScale = std::clamp(std::min(viewport->Size.x / 1920.0f, viewport->Size.y / 1080.0f), 0.60f, 2.25f);
    const float fontScale = std::clamp(std::max(uiScale, minFontScale), 0.55f, 2.25f);
    const float controlScale = std::max(uiScale, fontScale);
    const auto S = [uiScale](float px) { return std::round(px * uiScale); };
    const auto C = [controlScale](float px) { return std::round(px * controlScale); };
    const auto SetTargetFontScale = [](float targetScale)
    {
        ImGuiWindow* win = ImGui::GetCurrentWindow();
        const float parentScale = (win && win->ParentWindow && win->ParentWindow->FontWindowScale > 0.0f)
            ? win->ParentWindow->FontWindowScale
            : 1.0f;
        ImGui::SetWindowFontScale(targetScale / parentScale);
    };
    ImGui::SetNextWindowPos(viewport->Pos);
    ImGui::SetNextWindowSize(viewport->Size);
    ImGui::PushStyleVar(ImGuiStyleVar_WindowRounding, 0.0f);
    ImGui::PushStyleVar(ImGuiStyleVar_WindowPadding, ImVec2(S(42.0f), S(28.0f)));
    ImGui::PushStyleVar(ImGuiStyleVar_FramePadding, ImVec2(S(8.0f), C(5.0f)));
    ImGui::PushStyleVar(ImGuiStyleVar_FrameRounding, S(2.0f));
    ImGui::PushStyleVar(ImGuiStyleVar_ChildRounding, 0.0f);
    ImGui::PushStyleVar(ImGuiStyleVar_ItemSpacing, ImVec2(S(12.0f), S(10.0f)));
    ImGui::PushStyleVar(ImGuiStyleVar_ItemInnerSpacing, ImVec2(S(6.0f), S(4.0f)));
    ImGui::PushStyleVar(ImGuiStyleVar_ScrollbarSize, S(14.0f));
    ImGui::PushStyleColor(ImGuiCol_WindowBg, ImVec4(0.025f, 0.03f, 0.032f, 0.985f));
    ImGui::PushStyleColor(ImGuiCol_ChildBg, ImVec4(0.055f, 0.06f, 0.062f, 0.96f));
    ImGui::PushStyleColor(ImGuiCol_Border, ImVec4(0.30f, 0.38f, 0.39f, 0.75f));
    ImGui::PushStyleColor(ImGuiCol_Button, ImVec4(0.12f, 0.15f, 0.16f, 1.0f));
    ImGui::PushStyleColor(ImGuiCol_ButtonHovered, ImVec4(0.22f, 0.34f, 0.36f, 1.0f));
    ImGui::PushStyleColor(ImGuiCol_ButtonActive, ImVec4(0.72f, 0.46f, 0.12f, 1.0f));
    ImGui::PushStyleColor(ImGuiCol_Header, ImVec4(0.12f, 0.20f, 0.21f, 1.0f));
    ImGui::PushStyleColor(ImGuiCol_HeaderHovered, ImVec4(0.20f, 0.33f, 0.35f, 1.0f));
    ImGui::PushStyleColor(ImGuiCol_HeaderActive, ImVec4(0.72f, 0.46f, 0.12f, 1.0f));

    const bool visible = ImGui::Begin(
        "Prey Multiplayer##Production",
        &m_showMultiplayerUi,
        ImGuiWindowFlags_NoDecoration | ImGuiWindowFlags_NoMove |
            ImGuiWindowFlags_NoResize | ImGuiWindowFlags_NoSavedSettings);
    if (!visible)
    {
        ImGui::End();
        ImGui::PopStyleColor(9);
        ImGui::PopStyleVar(8);
        return;
    }
    SetTargetFontScale(fontScale);
    const auto BtnWidth = [&](const char* label, float minPx, float padPx = 24.0f)
    {
        return std::max(S(minPx), ImGui::CalcTextSize(label).x + C(padPx));
    };
    const auto BtnHeight = [&](float basePx)
    {
        return std::max(C(basePx), ImGui::GetTextLineHeight() + C(14.0f));
    };

    const bool offline = m_networkMode == CoopNetworkMode::Off;
    const bool localGameReady = gEnv && gEnv->pEntitySystem && ArkPlayer::GetInstancePtr() && ArkPlayer::GetInstance().GetEntity();
    const bool waitingInHostLobby = IsClientWaitingInHostMainMenuLobby();
    const bool canOpenNativeOptions = !localGameReady && m_launcherMenu != nullptr;
    if (waitingInHostLobby && !m_wasClientWaitingInHostMainMenuLobby)
        m_multiplayerUiTab = 4;
    m_wasClientWaitingInHostMainMenuLobby = waitingInHostLobby;
    CoopIdentityConfigData& identity = m_identityConfig.MutableData();
    const bool openingInputSuppressed = GetTickCount64() < m_multiplayerInputSuppressUntilMs;
    const GamepadButtonEdges gamepad = PollXInputButtonEdges();
    if (m_multiplayerWaitForGamepadRelease && !openingInputSuppressed && gamepad.heldButtons == 0)
        m_multiplayerWaitForGamepadRelease = false;
    const bool gamepadInputSuppressed = openingInputSuppressed || m_multiplayerWaitForGamepadRelease;
    PublishXInputState(io, gamepad, gamepadInputSuppressed);
    m_multiplayerUiGamepadConnected = gamepad.connected;
    m_multiplayerUiGamepadInputSuppressed = gamepadInputSuppressed;
    m_multiplayerUiGamepadHeldButtons = gamepad.heldButtons;
    m_multiplayerUiGamepadPressedButtons = gamepad.pressedButtons;
    const uint32_t uiFrame = static_cast<uint32_t>(ImGui::GetFrameCount());
    if (!gamepadInputSuppressed && (gamepad.pressedButtons & XINPUT_GAMEPAD_A) != 0)
        m_multiplayerUiLastGamepadConfirmFrame = uiFrame;
    m_multiplayerUiFocusedControl = "-";
    m_multiplayerUiFocusedControlId = 0;
    m_multiplayerUiActiveControl = "-";
    m_multiplayerUiActiveControlId = 0;
    const auto trackUiItem = [&](const std::string& name)
    {
        const ImGuiID id = ImGui::GetItemID();
        if (ImGui::IsItemFocused())
        {
            m_multiplayerUiFocusedControl = name;
            m_multiplayerUiFocusedControlId = id;
        }
        if (ImGui::IsItemActive())
        {
            m_multiplayerUiActiveControl = name;
            m_multiplayerUiActiveControlId = id;
        }
        if (ImGui::IsItemActivated())
        {
            const ImGuiContext* context = ImGui::GetCurrentContext();
            ImGuiInputSource source = context ? context->ActiveIdSource : ImGuiInputSource_None;
            if (source == ImGuiInputSource_Nav && context)
                source = context->NavInputSource;
            const bool deliberateActivation =
                (source == ImGuiInputSource_Gamepad &&
                    m_multiplayerUiLastGamepadConfirmFrame != 0 &&
                    uiFrame - m_multiplayerUiLastGamepadConfirmFrame <= 2) ||
                (source == ImGuiInputSource_Keyboard &&
                    (ImGui::IsKeyPressed(ImGuiKey_Enter, false) ||
                        ImGui::IsKeyPressed(ImGuiKey_Space, false))) ||
                (source == ImGuiInputSource_Mouse &&
                    ImGui::IsMouseClicked(ImGuiMouseButton_Left, false));
            if (deliberateActivation)
            {
                m_multiplayerUiLastActivatedControl = name;
                m_multiplayerUiLastActivatedControlId = id;
                m_multiplayerUiLastActivationFrame = static_cast<uint32_t>(ImGui::GetFrameCount());
                m_multiplayerUiLastActivationSource = source == ImGuiInputSource_Gamepad
                    ? "gamepad"
                    : (source == ImGuiInputSource_Keyboard
                        ? "keyboard"
                        : (source == ImGuiInputSource_Mouse ? "mouse" : "other"));
                ++m_multiplayerUiActivationCount;
            }
        }
    };
    if (!openingInputSuppressed &&
        !waitingInHostLobby &&
        (ImGui::IsKeyPressed(ImGuiKey_Escape, false) ||
            (!gamepadInputSuppressed &&
                (ImGui::IsKeyPressed(ImGuiKey_GamepadFaceRight, false) || gamepad.back))))
    {
        CloseMultiplayerUi("multiplayer back action");
        ImGui::End();
        ImGui::PopStyleColor(9);
        ImGui::PopStyleVar(8);
        return;
    }
    ImGui::BeginDisabled(openingInputSuppressed);

    bool focusTabPrimaryCommand = m_multiplayerUiFocusPrimaryOnOpen;
    m_multiplayerUiFocusPrimaryOnOpen = false;
    if (!openingInputSuppressed)
    {
        const bool itemActive = ImGui::IsAnyItemActive();
        const bool previousTab =
            (!itemActive &&
                (ImGui::IsKeyPressed(ImGuiKey_Q, false) ||
                    ImGui::IsKeyPressed(ImGuiKey_LeftArrow, false))) ||
            (!gamepadInputSuppressed &&
                (ImGui::IsKeyPressed(ImGuiKey_GamepadL1, false) || gamepad.previousTab));
        const bool nextTab =
            (!itemActive &&
                (ImGui::IsKeyPressed(ImGuiKey_E, false) ||
                    ImGui::IsKeyPressed(ImGuiKey_RightArrow, false))) ||
            (!gamepadInputSuppressed &&
                (ImGui::IsKeyPressed(ImGuiKey_GamepadR1, false) || gamepad.nextTab));
        if (previousTab != nextTab)
        {
            ImGui::ClearActiveID();
            m_multiplayerUiTab = (m_multiplayerUiTab + (nextTab ? 1 : 4)) % 5;
            focusTabPrimaryCommand = true;
        }
    }

    SetTargetFontScale(fontScale * 1.55f);
    ImGui::TextUnformatted("MULTIPLAYER");
    SetTargetFontScale(fontScale);
    if (!m_activeRoomCode.empty() || m_hostCoopNetPendingStart || m_hostCoopNetRoomPending)
    {
        ImGui::SameLine(0.0f, S(28.0f));
        const std::string displayCode = m_activeRoomCode.empty()
            ? std::string("......")
            : FormatDisplayRoomCode(m_activeRoomCode);
        SetTargetFontScale(fontScale * 1.38f);
        ImGui::TextColored(ImVec4(0.44f, 0.86f, 0.58f, 1.0f), "CODE: %s", displayCode.c_str());
        SetTargetFontScale(fontScale);
        if (!m_activeRoomCode.empty())
        {
            ImGui::SameLine(0.0f, S(12.0f));
            if (ImGui::Button("COPY##topbar_copy_code", ImVec2(BtnWidth("COPY", 64.0f, 20.0f), BtnHeight(28.0f))))
            {
                ImGui::SetClipboardText(m_activeRoomCode.c_str());
                QueueCoopHudFeedback("ROOM CODE COPIED", 2.0f);
            }
            trackUiItem("topbar_copy_room_code");
        }
        ImGui::SameLine(0.0f, S(12.0f));
        if (ImGui::Checkbox("Censor code", &m_censorRoomCode))
            SavePersistentConfig("censor room code");
        trackUiItem("topbar_censor_room_code");
    }
    const float topPadX = ImGui::GetStyle().WindowPadding.x;
    const float closeBtnW = BtnWidth("X", 38.0f, 22.0f);
    const float topBtnH = BtnHeight(34.0f);
    const float closeBtnX = ImGui::GetWindowWidth() - topPadX - closeBtnW;
    if (canOpenNativeOptions)
    {
        const float optionsBtnW = BtnWidth("OPTIONS", 88.0f, 24.0f);
        ImGui::SameLine(closeBtnX - optionsBtnW - S(8.0f));
        const bool optionsPressed = ImGui::Button("OPTIONS##topbar_options", ImVec2(optionsBtnW, topBtnH));
        trackUiItem("topbar_options");
        if (optionsPressed)
            OpenNativeOptionsFromMultiplayerUi();
    }
    ImGui::SameLine(closeBtnX);
    ImGui::BeginDisabled(waitingInHostLobby);
    const bool closePressed = ImGui::Button("X##close_multiplayer", ImVec2(closeBtnW, topBtnH));
    trackUiItem("close");
    ImGui::EndDisabled();
    if (closePressed)
        CloseMultiplayerUi("multiplayer close button");
    if (ImGui::IsItemHovered(ImGuiHoveredFlags_AllowWhenDisabled))
        ImGui::SetTooltip("%s", waitingInHostLobby ? "Use LEAVE SESSION to exit the host lobby" : "Back");

    const char* tabs[] = {"SERVER BROWSER", "HOST GAME", "PROFILE", "FRIENDS", "SESSION"};
    std::array<float, 5> tabWidths = {};
    float totalTabWidth = 0.0f;
    float maxNaturalTabWidth = S(160.0f);
    const float tabSpacing = ImGui::GetStyle().ItemSpacing.x;
    for (int tab = 0; tab < 5; ++tab)
    {
        tabWidths[static_cast<size_t>(tab)] = BtnWidth(tabs[tab], 110.0f, 26.0f);
        maxNaturalTabWidth = std::max(maxNaturalTabWidth, tabWidths[static_cast<size_t>(tab)]);
    }
    const float availTabW = ImGui::GetContentRegionAvail().x - tabSpacing * 4.0f;
    if (maxNaturalTabWidth * 5.0f <= availTabW)
    {
        tabWidths.fill(std::min(maxNaturalTabWidth, S(220.0f)));
    }
    else
    {
        for (int tab = 0; tab < 5; ++tab)
            totalTabWidth += tabWidths[static_cast<size_t>(tab)];
        if (totalTabWidth > availTabW && totalTabWidth > 0.0f)
        {
            const float fitScale = availTabW / totalTabWidth;
            for (int tab = 0; tab < 5; ++tab)
                tabWidths[static_cast<size_t>(tab)] = std::floor(tabWidths[static_cast<size_t>(tab)] * fitScale);
        }
    }
    const float tabHeight = BtnHeight(38.0f);
    for (int tab = 0; tab < 5; ++tab)
    {
        if (tab > 0)
            ImGui::SameLine();
        const bool selected = m_multiplayerUiTab == tab;
        if (selected)
            ImGui::PushStyleColor(ImGuiCol_Button, ImVec4(0.63f, 0.39f, 0.10f, 1.0f));
        const bool tabPressed = ImGui::Button(tabs[tab], ImVec2(tabWidths[static_cast<size_t>(tab)], tabHeight));
        trackUiItem("tab_" + std::to_string(tab));
        if (tabPressed)
        {
            m_multiplayerUiTab = tab;
            focusTabPrimaryCommand = true;
        }
        const bool tabHasEnabledPrimary =
            (tab == 0 && offline) ||
            (tab == 1 && (offline || m_networkMode == CoopNetworkMode::Host)) ||
            (tab == 2) ||
            (tab == 3) ||
            (tab == 4 &&
                (m_networkMode != CoopNetworkMode::Off || m_lastUiNetworkMode == CoopNetworkMode::Client));
        if (selected && focusTabPrimaryCommand && !tabHasEnabledPrimary)
            ImGui::SetKeyboardFocusHere(-1);
        if (selected)
            ImGui::PopStyleColor();
    }
    ImGui::Separator();

    const float footerHeight = C(64.0f);
    ImGui::BeginChild(
        "multiplayer_content",
        ImVec2(0.0f, -footerHeight),
        false,
        ImGuiWindowFlags_NoScrollbar | ImGuiWindowFlags_NavFlattened);
    SetTargetFontScale(fontScale);

    if (m_multiplayerUiTab == 0)
    {
        for (ServerBrowserEntry& entry : m_serverBrowserEntries)
            entry.favorite = false;
        const auto ensureBookmark = [&](const CoopServerBookmark& bookmark, bool favorite)
        {
            uint32_t numericAddress = 0;
            unsigned octets[4] = {};
            if (std::sscanf(bookmark.address.c_str(), "%u.%u.%u.%u", &octets[0], &octets[1], &octets[2], &octets[3]) != 4)
                return;
            auto* bytes = reinterpret_cast<unsigned char*>(&numericAddress);
            for (size_t i = 0; i < 4; ++i)
                bytes[i] = static_cast<unsigned char>(std::min(octets[i], 255u));
            auto it = std::find_if(m_serverBrowserEntries.begin(), m_serverBrowserEntries.end(), [&](const ServerBrowserEntry& entry)
            {
                return entry.address == numericAddress && entry.port == bookmark.port;
            });
            if (it == m_serverBrowserEntries.end())
            {
                ServerBrowserEntry entry;
                entry.address = numericAddress;
                entry.port = bookmark.port;
                entry.serverName = bookmark.name.empty() ? bookmark.address : bookmark.name;
                entry.levelName = "offline";
                entry.favorite = favorite;
                m_serverBrowserEntries.push_back(std::move(entry));
            }
            else if (favorite)
            {
                it->favorite = true;
            }
        };
        for (const CoopServerBookmark& bookmark : identity.favoriteServers)
            ensureBookmark(bookmark, true);
        for (const CoopServerBookmark& bookmark : identity.recentServers)
            ensureBookmark(bookmark, false);

        ImGui::SetNextItemWidth(std::min(S(300.0f), ImGui::GetContentRegionAvail().x * 0.35f));
        ImGui::InputTextWithHint("##server_search", "Search servers", &m_serverSearch);
        trackUiItem("server_search");
        ImGui::SameLine();
        const bool refreshPressed = ImGui::Button("REFRESH", ImVec2(BtnWidth("REFRESH", 104.0f, 24.0f), BtnHeight(30.0f)));
        trackUiItem("server_refresh");
        if (refreshPressed)
            RefreshServerBrowser();
        ImGui::SameLine(0.0f, S(20.0f));
        const char* filters[] = {"ALL", "ONLINE", "LAN", "FAVORITES", "RECENT"};
        for (int filter = 0; filter < 5; ++filter)
        {
            if (filter > 0)
                ImGui::SameLine();
            const bool selected = m_serverBrowserFilter == filter;
            if (selected)
                ImGui::PushStyleColor(ImGuiCol_Button, ImVec4(0.30f, 0.46f, 0.47f, 1.0f));
            const bool filterPressed = ImGui::SmallButton(filters[filter]);
            trackUiItem("server_filter_" + std::to_string(filter));
            if (filterPressed)
                m_serverBrowserFilter = filter;
            if (selected)
                ImGui::PopStyleColor();
        }

        const float detailsWidth = std::clamp(ImGui::GetContentRegionAvail().x * 0.34f, S(280.0f), S(460.0f));
        ImGui::BeginChild(
            "server_list",
            ImVec2(-detailsWidth - S(16.0f), 0.0f),
            true,
            ImGuiWindowFlags_NavFlattened);
        SetTargetFontScale(fontScale);
        DrawSectionLabel("SERVERS");
        if (!m_onlineCoopAccepted && (m_serverBrowserFilter == 0 || m_serverBrowserFilter == 1))
        {
            ImGui::PushStyleColor(ImGuiCol_Text, ImVec4(0.95f, 0.72f, 0.25f, 1.0f));
            ImGui::TextWrapped(
                "Online server list is disabled. Online Co-op uses a community rendezvous/relay server and direct P2P (your IP may be visible to players in the same lobby). Only join lobbies you trust.");
            ImGui::PopStyleColor();
            ImGui::Spacing();
            const bool enableOnlinePressed = ImGui::Button("ENABLE ONLINE SERVER LIST", ImVec2(-1.0f, BtnHeight(36.0f)));
            trackUiItem("enable_online_server_list");
            if (enableOnlinePressed)
            {
                m_onlineCoopAccepted = true;
                SavePersistentConfig("enable online server list");
                RefreshServerBrowser();
            }
            ImGui::Spacing();
            ImGui::Separator();
            ImGui::Spacing();
        }
        const auto joinBrowserEntry = [&](const ServerBrowserEntry& target)
        {
            if (target.isCoopNetOnline)
            {
                m_lastUiNetworkMode = CoopNetworkMode::Client;
                StartClientRoom(target.roomCode);
            }
            else
            {
                const std::string targetAddress = FormatIpv4(target.address);
                m_hostAddress = targetAddress;
                m_networkPort = target.port;
                identity.recentServers.erase(
                    std::remove_if(identity.recentServers.begin(), identity.recentServers.end(), [&](const CoopServerBookmark& bookmark)
                    {
                        return BookmarkMatches(bookmark, targetAddress, target.port);
                    }),
                    identity.recentServers.end());
                identity.recentServers.insert(identity.recentServers.begin(), {target.serverName, targetAddress, target.port});
                if (identity.recentServers.size() > 16)
                    identity.recentServers.resize(16);
                SavePersistentConfig("join server browser");
                m_lastUiNetworkMode = CoopNetworkMode::Client;
                m_clientUsesCoopNet = false;
                StartClient();
            }
        };
        const auto toggleFavoriteEntry = [&](ServerBrowserEntry& target)
        {
            const std::string targetAddress = FormatIpv4(target.address);
            const bool isFavorite = std::any_of(identity.favoriteServers.begin(), identity.favoriteServers.end(), [&](const CoopServerBookmark& bookmark)
            {
                return BookmarkMatches(bookmark, targetAddress, target.port);
            });
            identity.favoriteServers.erase(
                std::remove_if(identity.favoriteServers.begin(), identity.favoriteServers.end(), [&](const CoopServerBookmark& bookmark)
                {
                    return BookmarkMatches(bookmark, targetAddress, target.port);
                }),
                identity.favoriteServers.end());
            if (!isFavorite)
                identity.favoriteServers.push_back({target.serverName, targetAddress, target.port});
            target.favorite = !isFavorite;
            SavePersistentConfig("server favorite");
        };

        int visibleServers = 0;
        for (size_t index = 0; index < m_serverBrowserEntries.size(); ++index)
        {
            ServerBrowserEntry& entry = m_serverBrowserEntries[index];
            const std::string address = FormatIpv4(entry.address);
            const bool recent = std::any_of(identity.recentServers.begin(), identity.recentServers.end(), [&](const CoopServerBookmark& bookmark)
            {
                return BookmarkMatches(bookmark, address, entry.port);
            });
            if (!MatchesSearch(entry, m_serverSearch) ||
                (m_serverBrowserFilter == 1 && !entry.isCoopNetOnline) ||
                (m_serverBrowserFilter == 2 && (entry.isCoopNetOnline || entry.lastSeenTime < 0.0f)) ||
                (m_serverBrowserFilter == 3 && !entry.favorite) ||
                (m_serverBrowserFilter == 4 && !recent))
            {
                continue;
            }
            ++visibleServers;
            const bool selected = m_selectedServerIndex == static_cast<int>(index);
            const float rowH = std::max(C(66.0f), ImGui::GetTextLineHeight() * 2.0f + C(26.0f));
            const float btnH = BtnHeight(34.0f);
            const float joinW = BtnWidth("JOIN", 74.0f, 22.0f);
            const float favW = entry.isCoopNetOnline ? 0.0f : BtnWidth("UNFAV", 74.0f, 20.0f);
            const float actionGap = S(8.0f);
            const float actionsTotalW = joinW + (favW > 0.0f ? (actionGap + favW) : 0.0f) + S(10.0f);
            const float popColW = std::max(BtnWidth("OFFLINE", 64.0f, 12.0f), BtnWidth("LOCKED", 64.0f, 12.0f));
            const float selectableW = std::max(S(160.0f), ImGui::GetContentRegionAvail().x - actionsTotalW);

            const bool serverOnline = entry.lastSeenTime >= 0.0f && entry.modBuild == CoopProtocol::kModBuild;
            const bool onlineConsentBlocked = entry.isCoopNetOnline && !m_onlineCoopAccepted;
            const bool serverFull = entry.maxPlayers > 0 && entry.playerCount >= entry.maxPlayers;
            const bool canJoin = offline && serverOnline && !onlineConsentBlocked && !serverFull;

            ImGui::PushID(static_cast<int>(index));
            const float rowStartY = ImGui::GetCursorPosY();
            const bool serverPressed = ImGui::Selectable("##server_row", selected, 0, ImVec2(selectableW, rowH));
            const float nextRowY = ImGui::GetCursorPosY();
            trackUiItem("server_row_" + std::to_string(index));
            if (serverPressed)
                m_selectedServerIndex = static_cast<int>(index);
            const bool doubleClickJoin =
                canJoin && ImGui::IsItemHovered() && ImGui::IsMouseDoubleClicked(ImGuiMouseButton_Left);
            const ImVec2 rowMin = ImGui::GetItemRectMin();
            const ImVec2 rowMax = ImGui::GetItemRectMax();
            const float popX = std::max(rowMin.x + S(120.0f), rowMax.x - popColW - S(6.0f));
            ImDrawList* draw = ImGui::GetWindowDrawList();
            draw->PushClipRect(rowMin, ImVec2(popX - S(6.0f), rowMax.y), true);
            draw->AddText(ImVec2(rowMin.x + S(14.0f), rowMin.y + C(8.0f)), IM_COL32(235, 239, 236, 255), entry.serverName.empty() ? "Unnamed server" : entry.serverName.c_str());
            const std::string endpoint = entry.isCoopNetOnline
                ? ("[ONLINE] " + entry.roomCode)
                : (address + ":" + std::to_string(entry.port));
            draw->AddText(ImVec2(rowMin.x + S(14.0f), rowMin.y + C(34.0f)), entry.isCoopNetOnline ? IM_COL32(112, 219, 148, 255) : IM_COL32(137, 177, 180, 255), endpoint.c_str());
            draw->PopClipRect();
            const std::string population = entry.maxPlayers > 0
                ? std::to_string(entry.playerCount) + "/" + std::to_string(entry.maxPlayers)
                : "OFFLINE";
            draw->AddText(ImVec2(popX, rowMin.y + C(8.0f)), IM_COL32(218, 165, 82, 255), population.c_str());
            if (entry.passworded)
                draw->AddText(ImVec2(popX, rowMin.y + C(34.0f)), IM_COL32(194, 204, 204, 255), "LOCKED");

            const float btnY = rowStartY + std::max(0.0f, (rowH - btnH) * 0.5f);
            ImGui::SameLine(0.0f, S(8.0f));
            ImGui::SetCursorPosY(btnY);
            ImGui::BeginDisabled(!canJoin);
            if (canJoin)
                ImGui::PushStyleColor(ImGuiCol_Button, ImVec4(0.24f, 0.44f, 0.46f, 1.0f));
            const bool joinPressed = ImGui::Button("JOIN", ImVec2(joinW, btnH));
            if (canJoin)
                ImGui::PopStyleColor();
            trackUiItem("server_row_join_" + std::to_string(index));
            ImGui::EndDisabled();

            bool favPressed = false;
            if (!entry.isCoopNetOnline)
            {
                ImGui::SameLine(0.0f, actionGap);
                ImGui::SetCursorPosY(btnY);
                const bool isFavorite = std::any_of(identity.favoriteServers.begin(), identity.favoriteServers.end(), [&](const CoopServerBookmark& bookmark)
                {
                    return BookmarkMatches(bookmark, address, entry.port);
                });
                favPressed = ImGui::Button(isFavorite ? "UNFAV" : "FAV", ImVec2(favW, btnH));
                trackUiItem("server_row_fav_" + std::to_string(index));
            }

            if (joinPressed || doubleClickJoin)
            {
                m_selectedServerIndex = static_cast<int>(index);
                joinBrowserEntry(entry);
            }
            else if (favPressed)
            {
                m_selectedServerIndex = static_cast<int>(index);
                toggleFavoriteEntry(entry);
            }

            ImGui::SetCursorPosY(nextRowY);
            ImGui::Dummy(ImVec2(0.0f, 0.0f));
            ImGui::PopID();
        }
        if (visibleServers == 0 && (m_onlineCoopAccepted || (m_serverBrowserFilter != 0 && m_serverBrowserFilter != 1)))
            ImGui::TextDisabled("No servers found");
        ImGui::EndChild();

        ImGui::SameLine();
        ImGui::BeginChild(
            "server_details",
            ImVec2(0.0f, 0.0f),
            true,
            ImGuiWindowFlags_NavFlattened);
        SetTargetFontScale(fontScale);
        DrawSectionLabel("SERVER DETAILS");
        ServerBrowserEntry* selected = m_selectedServerIndex >= 0 && m_selectedServerIndex < static_cast<int>(m_serverBrowserEntries.size())
            ? &m_serverBrowserEntries[static_cast<size_t>(m_selectedServerIndex)]
            : nullptr;
        if (selected)
        {
            const std::string address = FormatIpv4(selected->address);
            SetTargetFontScale(fontScale * 1.25f);
            ImGui::TextWrapped("%s", selected->serverName.c_str());
            SetTargetFontScale(fontScale);
            ImGui::Text("Host  %s", selected->hostUsername.empty() ? "-" : selected->hostUsername.c_str());
            if (selected->isCoopNetOnline)
            {
                ImGui::Text("Room  %s", selected->roomCode.c_str());
                ImGui::Text("Status  %s", selected->description.empty() ? "Online" : selected->description.c_str());
            }
            else
            {
                ImGui::Text("Area  %s", selected->levelName.empty() ? "-" : selected->levelName.c_str());
            }
            ImGui::Text("Players  %u / %u", selected->playerCount, selected->maxPlayers);
            ImGui::Text("Ping  %s", selected->pingMs >= 0 ? (std::to_string(selected->pingMs) + " ms").c_str() : "-");
            ImGui::Text("Protocol  %u", CoopProtocol::kProtocolVersion);
            ImGui::Spacing();
            if (selected->passworded)
            {
                ImGui::TextDisabled("PASSWORD (OPTIONAL)");
                ImGui::SetNextItemWidth(-1.0f);
                ImGui::InputText("##join_password", &m_joinPassword, ImGuiInputTextFlags_Password);
                trackUiItem("join_password");
            }
            if (selected->isCoopNetOnline && !m_onlineCoopAccepted)
            {
                ImGui::PushStyleColor(ImGuiCol_Text, ImVec4(0.95f, 0.72f, 0.25f, 1.0f));
                ImGui::TextWrapped(
                    "Online Co-op uses a community rendezvous/relay server and direct P2P (your IP may be visible to players in the same lobby). Only join lobbies you trust.");
                ImGui::PopStyleColor();
                if (ImGui::Checkbox("I accept online P2P / relay connections##details_accept", &m_onlineCoopAccepted))
                {
                    SavePersistentConfig("accept online coop");
                    if (m_onlineCoopAccepted)
                        RefreshServerBrowser();
                }
                trackUiItem("online_coop_accept_details");
            }
            ImGui::TextDisabled("Click JOIN on a server row to connect.");
        }
        else
        {
            ImGui::TextDisabled("Select a server");
        }

        ImGui::SetCursorPosY(std::max(ImGui::GetCursorPosY(), ImGui::GetWindowHeight() - C(265.0f)));
        ImGui::Separator();
        ImGui::Spacing();
        DrawSectionLabel("JOIN BY ROOM CODE");
        const float joinCodeBtnW = BtnWidth("JOIN CODE", 104.0f, 22.0f);
        ImGui::SetNextItemWidth(-(joinCodeBtnW + S(8.0f)));
        ImGui::InputTextWithHint("##join_room_code", "6-char code", &m_joinRoomCodeInput, ImGuiInputTextFlags_CharsUppercase);
        trackUiItem("join_room_code");
        const std::string normalizedInputCode = CoopNetTransport::NormalizeRoomCode(m_joinRoomCodeInput);
        ImGui::SameLine();
        ImGui::BeginDisabled(!offline || normalizedInputCode.empty() || !m_onlineCoopAccepted);
        const bool joinCodePressed = ImGui::Button("JOIN CODE", ImVec2(joinCodeBtnW, 0.0f));
        trackUiItem("join_room_code_btn");
        if (joinCodePressed)
        {
            m_lastUiNetworkMode = CoopNetworkMode::Client;
            StartClientRoom(normalizedInputCode);
        }
        ImGui::EndDisabled();
        if (!m_joinRoomCodeInput.empty() && !m_onlineCoopAccepted)
        {
            ImGui::PushStyleColor(ImGuiCol_Text, ImVec4(0.95f, 0.72f, 0.25f, 1.0f));
            ImGui::TextWrapped(
                "Online Co-op uses a community rendezvous/relay server and direct P2P (your IP may be visible to players in the same lobby). Only join lobbies you trust.");
            ImGui::PopStyleColor();
            if (ImGui::Checkbox("I accept online P2P / relay connections##code_accept", &m_onlineCoopAccepted))
            {
                SavePersistentConfig("accept online coop");
                if (m_onlineCoopAccepted)
                    RefreshServerBrowser();
            }
            trackUiItem("online_coop_accept_code");
        }
        ImGui::Spacing();
        DrawSectionLabel("DIRECT CONNECT");
        ImGui::SetNextItemWidth(-S(92.0f));
        ImGui::InputText("##direct_address", &m_hostAddress);
        trackUiItem("direct_address");
        ImGui::SameLine();
        ImGui::SetNextItemWidth(S(80.0f));
        ImGui::InputInt("##direct_port", &m_networkPort, 0, 0);
        trackUiItem("direct_port");
        m_networkPort = std::clamp(m_networkPort, 1, 65535);
        ImGui::SetNextItemWidth(-1.0f);
        ImGui::InputTextWithHint(
            "##direct_password",
            "Password (optional)",
            &m_joinPassword,
            ImGuiInputTextFlags_Password);
        trackUiItem("direct_password");
        const bool validEndpoint = IsValidIpv4Address(m_hostAddress);
        ImGui::BeginDisabled(!offline || !validEndpoint);
        if (focusTabPrimaryCommand && !selected)
            ImGui::SetKeyboardFocusHere();
        const bool connectPressed = ImGui::Button("CONNECT", ImVec2(-1.0f, BtnHeight(34.0f)));
        trackUiItem("connect");
        if (connectPressed)
        {
            SavePersistentConfig("direct connect");
            m_lastUiNetworkMode = CoopNetworkMode::Client;
            StartClient();
        }
        ImGui::EndDisabled();
        ImGui::EndChild();
    }
    else if (m_multiplayerUiTab == 1)
    {
        const float settingsWidth = std::clamp(ImGui::GetContentRegionAvail().x * 0.56f, S(380.0f), S(780.0f));
        ImGui::BeginChild(
            "host_settings",
            ImVec2(settingsWidth, 0.0f),
            true,
            ImGuiWindowFlags_NavFlattened);
        SetTargetFontScale(fontScale);
        DrawSectionLabel("HOST SETTINGS");
        const bool canEditHostSettings = offline || m_networkMode == CoopNetworkMode::Host;
        bool hostSettingsChanged = false;
        ImGui::BeginDisabled(!canEditHostSettings);
        ImGui::TextDisabled("SERVER NAME");
        ImGui::SetNextItemWidth(-1.0f);
        hostSettingsChanged |= ImGui::InputText("##host_server_name", &m_serverName);
        trackUiItem("host_name");
        ImGui::TextDisabled("PORT");
        ImGui::SetNextItemWidth(-1.0f);
        ImGui::BeginDisabled(!offline);
        hostSettingsChanged |= ImGui::InputInt("##host_port", &m_networkPort, 0, 0);
        trackUiItem("host_port");
        ImGui::EndDisabled();
        m_networkPort = std::clamp(m_networkPort, 1, 65535);
        const int minimumPlayers = m_networkMode == CoopNetworkMode::Host
            ? std::clamp(static_cast<int>(m_remotePeers.size()) + 1, 2, 16)
            : 2;
        if (m_maxSessionPlayers < minimumPlayers)
        {
            m_maxSessionPlayers = minimumPlayers;
            hostSettingsChanged = true;
        }
        ImGui::TextDisabled("MAX PLAYERS");
        ImGui::SetNextItemWidth(-1.0f);
        hostSettingsChanged |= ImGui::SliderInt("##host_max_players", &m_maxSessionPlayers, minimumPlayers, 16);
        trackUiItem("host_max_players");
        hostSettingsChanged |= ImGui::Checkbox("Visible on LAN", &m_serverLanVisible);
        trackUiItem("host_lan_visible");
        ImGui::BeginDisabled(!offline);
        hostSettingsChanged |= ImGui::Checkbox("Online lobby (CoopNet)", &m_hostOnlineCoopNet);
        trackUiItem("host_online_coopnet");
        ImGui::EndDisabled();
        if (m_hostOnlineCoopNet)
        {
            hostSettingsChanged |= ImGui::Checkbox("Publicly visible in online server browser", &m_hostOnlinePublic);
            trackUiItem("host_online_public");
            if (m_hostOnlinePublic)
            {
                ImGui::TextDisabled("Status shown: %s", BuildOnlineRoomDescription().c_str());
                ImGui::PushStyleColor(ImGuiCol_Text, ImVec4(0.95f, 0.72f, 0.25f, 1.0f));
                ImGui::TextWrapped(
                    "Public lobby: anyone in the online browser can see and join this lobby unless Password, Allowlist, or Friends access is enabled.");
                ImGui::PopStyleColor();
            }
            if (!m_onlineCoopAccepted)
            {
                ImGui::PushStyleColor(ImGuiCol_Text, ImVec4(0.95f, 0.72f, 0.25f, 1.0f));
                ImGui::TextWrapped(
                    "Online Co-op uses a community rendezvous/relay server and direct P2P (your IP may be visible to players in the same lobby). Only host lobbies for players you trust.");
                ImGui::PopStyleColor();
                if (ImGui::Checkbox("I accept online P2P / relay connections##host_accept", &m_onlineCoopAccepted))
                {
                    hostSettingsChanged = true;
                    if (m_onlineCoopAccepted)
                        RefreshServerBrowser();
                }
                trackUiItem("online_coop_accept_host");
            }
        }
        const char* accessModes[] = {"OPEN", "PASSWORD", "ALLOWLIST", "FRIENDS"};
        ImGui::TextUnformatted("Access");
        for (int mode = 0; mode < 4; ++mode)
        {
            if (mode > 0)
                ImGui::SameLine();
            const bool selected = m_serverAccessMode == mode;
            if (selected)
                ImGui::PushStyleColor(ImGuiCol_Button, ImVec4(0.30f, 0.46f, 0.47f, 1.0f));
            const bool accessPressed = ImGui::SmallButton(accessModes[mode]);
            trackUiItem("host_access_" + std::to_string(mode));
            if (accessPressed)
            {
                m_serverAccessMode = mode;
                hostSettingsChanged = true;
            }
            if (selected)
                ImGui::PopStyleColor();
        }
        if (m_serverAccessMode == 1)
        {
            ImGui::TextDisabled("PASSWORD");
            ImGui::SetNextItemWidth(-1.0f);
            hostSettingsChanged |= ImGui::InputText("##host_password", &m_serverPassword, ImGuiInputTextFlags_Password);
            trackUiItem("host_password");
        }
        else if (m_serverAccessMode == 2)
        {
            ImGui::TextDisabled("TOKENS OR PROFILE IDS");
            ImGui::SetNextItemWidth(-1.0f);
            hostSettingsChanged |= ImGui::InputText("##host_allowlist", &m_serverAllowlist);
            trackUiItem("host_allowlist");
            if (!identity.friends.empty())
            {
                ImGui::TextDisabled("Quick-toggle friends on allowlist:");
                for (const CoopFriendEntry& friendEntry : identity.friends)
                {
                    const std::string tokenHex = FormatAccountToken(friendEntry.accountToken);
                    const bool inList = m_serverAllowlist.find(tokenHex) != std::string::npos;
                    const std::string label = (inList ? "x " : "+ ") + friendEntry.name + "##al_" + tokenHex;
                    if (ImGui::SmallButton(label.c_str()))
                    {
                        std::vector<std::string> parts;
                        std::istringstream stream(m_serverAllowlist);
                        std::string item;
                        bool removed = false;
                        while (std::getline(stream, item, ','))
                        {
                            item.erase(std::remove_if(item.begin(), item.end(), [](unsigned char ch) { return std::isspace(ch) != 0; }), item.end());
                            if (item.empty())
                                continue;
                            uint64_t parsed = 0;
                            if (CoopIdentityConfig::ParseAccountTokenOrId(item, parsed) && parsed == friendEntry.accountToken)
                            {
                                removed = true;
                                continue;
                            }
                            parts.push_back(item);
                        }
                        if (!removed)
                            parts.push_back(tokenHex);
                        m_serverAllowlist.clear();
                        for (size_t i = 0; i < parts.size(); ++i)
                        {
                            if (i > 0)
                                m_serverAllowlist += ", ";
                            m_serverAllowlist += parts[i];
                        }
                        hostSettingsChanged = true;
                    }
                    ImGui::SameLine();
                }
                ImGui::NewLine();
            }
        }
        else if (m_serverAccessMode == 3)
        {
            if (identity.friends.empty())
                ImGui::TextColored(ImVec4(0.95f, 0.72f, 0.25f, 1.0f), "No friends saved yet. Add friends in Friends tab or from Session Roster.");
            else
                ImGui::TextColored(ImVec4(0.44f, 0.86f, 0.58f, 1.0f), "Friends allowed: %zu", identity.friends.size());
        }
        bool friendlyFire = identity.friendlyFire;
        const bool friendlyFirePressed = ImGui::Checkbox("Friendly fire", &friendlyFire);
        trackUiItem("host_friendly_fire");
        if (friendlyFirePressed)
        {
            identity.friendlyFire = friendlyFire;
            hostSettingsChanged = true;
        }
        ImGui::EndDisabled();
        if (hostSettingsChanged)
            SavePersistentConfig(m_networkMode == CoopNetworkMode::Host ? "live host settings" : "host settings");

        ImGui::Spacing();
        if (focusTabPrimaryCommand && (offline || m_networkMode == CoopNetworkMode::Host))
            ImGui::SetKeyboardFocusHere();
        if (offline)
        {
            const bool hostOnlineConsentBlocked = m_hostOnlineCoopNet && !m_onlineCoopAccepted;
            ImGui::BeginDisabled(hostOnlineConsentBlocked ||
                (m_serverAccessMode == 1 && m_serverPassword.empty()) ||
                (m_serverAccessMode == 2 && m_serverAllowlist.empty()) ||
                (m_serverAccessMode == 3 && identity.friends.empty()));
            const bool startHostingPressed = ImGui::Button("START HOSTING###host_primary", ImVec2(BtnWidth("START HOSTING", 210.0f, 34.0f), BtnHeight(42.0f)));
            trackUiItem("host_primary");
            if (startHostingPressed)
            {
                SavePersistentConfig("host game");
                m_lastUiNetworkMode = CoopNetworkMode::Host;
                StartHost();
            }
            ImGui::EndDisabled();
        }
        else if (m_networkMode == CoopNetworkMode::Host)
        {
            if (m_hostOnlineCoopNet)
            {
                ImGui::Spacing();
                ImGui::TextColored(
                    ImVec4(0.44f, 0.86f, 0.58f, 1.0f),
                    "Room Code: %s (%s)",
                    m_activeRoomCode.empty() ? "Creating room..." : FormatDisplayRoomCode(m_activeRoomCode).c_str(),
                    m_hostOnlinePublic ? "PUBLIC" : "PRIVATE");
                if (!m_activeRoomCode.empty())
                {
                    ImGui::SameLine();
                    if (ImGui::SmallButton("COPY CODE"))
                        ImGui::SetClipboardText(m_activeRoomCode.c_str());
                    trackUiItem("host_copy_room_code");
                }
                ImGui::TextDisabled("Transport: %s", CoopNetTransport::ConnectionStateLabel(m_coopNetConnState));
            }
            const bool stopHostingPressed = ImGui::Button("STOP HOSTING###host_primary", ImVec2(BtnWidth("STOP HOSTING", 210.0f, 34.0f), BtnHeight(42.0f)));
            trackUiItem("host_primary");
            if (stopHostingPressed)
                StopNetwork();
        }
        ImGui::EndChild();

        ImGui::SameLine();
        ImGui::BeginChild(
            "host_roster",
            ImVec2(0.0f, 0.0f),
            true,
            ImGuiWindowFlags_NavFlattened);
        SetTargetFontScale(fontScale);
        DrawSectionLabel("SESSION ROSTER");
        ImGui::TextColored(ImVec4(0.44f, 0.86f, 0.58f, 1.0f), "%s", GetLocalUsername().c_str());
        ImGui::SameLine();
        ImGui::TextDisabled("HOST");
        for (const auto& entry : m_remotePeers)
        {
            const RemotePeerSession& peer = entry.second;
            ImGui::PushID(static_cast<int>(peer.accountToken ^ (peer.accountToken >> 32)));
            ImGui::Separator();
            const bool peerWorldReady = (peer.sessionFlags & CoopProtocol::kSessionFlagWorldReady) != 0;
            const char* peerArea = (!peerWorldReady || peer.levelName.empty() || peer.levelName == "unknown")
                ? "Main Menu"
                : peer.levelName.c_str();
            ImGui::Text("%s", peer.username.empty() ? "Coop Player" : peer.username.c_str());
            ImGui::SameLine(0.0f, S(8.0f));
            ImGui::TextDisabled("%s", peerArea);
            const auto friendIt = std::find_if(
                identity.friends.begin(),
                identity.friends.end(),
                [&](const CoopFriendEntry& f) { return f.accountToken == peer.accountToken; });
            const bool isFriend = friendIt != identity.friends.end();
            if (ImGui::SmallButton(isFriend ? "UNFRIEND" : "ADD FRIEND"))
            {
                if (isFriend)
                {
                    identity.friends.erase(friendIt);
                    SavePersistentConfig("roster remove friend");
                }
                else
                {
                    identity.friends.push_back({peer.accountToken, peer.username.empty() ? "Friend" : peer.username});
                    SavePersistentConfig("roster add friend");
                }
            }
            trackUiItem("host_friend_" + FormatAccountToken(peer.accountToken));
            if (m_networkMode == CoopNetworkMode::Host)
            {
                ImGui::SameLine(0.0f, S(8.0f));
                ImGui::BeginDisabled(m_multiplayerKickRequestedToken != 0);
                const bool kickPressed = ImGui::SmallButton("KICK");
                trackUiItem("host_kick_" + FormatAccountToken(peer.accountToken));
                if (kickPressed)
                    m_multiplayerKickRequestedToken = peer.accountToken;
                ImGui::EndDisabled();
            }
            ImGui::TextDisabled("%s", FormatAccountToken(peer.accountToken).c_str());
            ImGui::PopID();
        }
        ImGui::EndChild();
    }
    else if (m_multiplayerUiTab == 2)
    {
        EnsurePlayerPortraitTextures();
        const float profileWidth = std::clamp(ImGui::GetContentRegionAvail().x * 0.36f, S(300.0f), S(460.0f));
        ImGui::BeginChild(
            "profile_identity",
            ImVec2(profileWidth, 0.0f),
            true,
            ImGuiWindowFlags_NavFlattened);
        SetTargetFontScale(fontScale);
        DrawSectionLabel("PLAYER PROFILE");
        const float portraitSize = S(120.0f);
        const ImVec2 portraitMin = ImGui::GetCursorScreenPos();
        const ImVec2 portraitMax(portraitMin.x + portraitSize, portraitMin.y + portraitSize);
        ImDrawList* draw = ImGui::GetWindowDrawList();
        size_t selectedPortrait = 0;
        for (size_t index = 0; index < kPlayerModels.size(); ++index)
        {
            if (identity.selectedModelArchetypeId == kPlayerModels[index].archetypeId)
                selectedPortrait = index;
        }
        if (ITexture* portrait = GetPlayerPortraitTexture(selectedPortrait))
            draw->AddImage(reinterpret_cast<ImTextureID>(portrait), portraitMin, portraitMax);
        else
            draw->AddRectFilled(portraitMin, portraitMax, IM_COL32(25, 43, 45, 255), S(2.0f));
        draw->AddRect(portraitMin, portraitMax, IM_COL32(103, 179, 183, 255), S(2.0f), 0, std::max(1.0f, S(2.0f)));
        ImGui::Dummy(ImVec2(portraitSize, portraitSize + S(8.0f)));
        ImGui::TextDisabled("USERNAME");
        ImGui::SetNextItemWidth(-1.0f);
        if (focusTabPrimaryCommand)
            ImGui::SetKeyboardFocusHere();
        const bool usernameChanged = ImGui::InputText("##profile_username", &m_localUsername);
        trackUiItem("profile_username");
        if (usernameChanged)
            m_localUsername = SanitizeUsername(m_localUsername);
        ImGui::BeginDisabled(!offline);
        const char* strategies[] = {"Generated UUID", "Platform account", "Custom profile"};
        int strategy = identity.accountStrategy == "steam" ? 1 : (identity.accountStrategy == "custom" ? 2 : 0);
        ImGui::TextDisabled("ACCOUNT MODE");
        ImGui::SetNextItemWidth(-1.0f);
        const bool strategyChanged = ImGui::Combo("##profile_account_mode", &strategy, strategies, 3);
        trackUiItem("profile_account_mode");
        if (strategyChanged)
        {
            if (strategy == 1 && !m_detectedPlatformAccountId.empty())
            {
                identity.accountStrategy = "steam";
                identity.accountId = m_detectedPlatformAccountId;
            }
            else if (strategy == 2)
            {
                identity.accountStrategy = "custom";
            }
            else
            {
                identity.accountStrategy = "generated_uuid";
                const auto stamp = std::chrono::high_resolution_clock::now().time_since_epoch().count();
                identity.accountId = "local:" + std::to_string(static_cast<unsigned long long>(stamp));
            }
        }
        ImGui::TextDisabled("PROFILE ID");
        ImGui::SetNextItemWidth(-1.0f);
        ImGui::BeginDisabled(strategy != 2);
        ImGui::InputText("##profile_id", &identity.accountId);
        trackUiItem("profile_id");
        ImGui::EndDisabled();
        ImGui::EndDisabled();
        const std::string localTokenStr = FormatAccountToken(GetLocalAccountToken());
        ImGui::TextDisabled("Token: %s", localTokenStr.c_str());
        ImGui::SameLine();
        if (ImGui::SmallButton("COPY TOKEN"))
            ImGui::SetClipboardText(localTokenStr.c_str());
        trackUiItem("profile_copy_token");
        if (!m_detectedPlatformAccountId.empty())
            ImGui::TextDisabled("Platform detected");
        const bool saveProfilePressed = ImGui::Button("SAVE PROFILE", ImVec2(-1.0f, BtnHeight(36.0f)));
        trackUiItem("profile_save");
        if (saveProfilePressed)
            SavePersistentConfig("profile save");
        ImGui::Spacing();
        ImGui::Separator();
        ImGui::Spacing();
        DrawSectionLabel("ONLINE CO-OP");
        if (ImGui::Checkbox("Allow online server list & P2P / relay", &m_onlineCoopAccepted))
        {
            SavePersistentConfig(m_onlineCoopAccepted ? "profile online opt-in" : "profile online opt-out");
            if (!m_onlineCoopAccepted)
            {
                m_coopNetBrowser.Close();
                m_coopNetBrowserRefreshPending = false;
                m_serverBrowserEntries.erase(
                    std::remove_if(
                        m_serverBrowserEntries.begin(),
                        m_serverBrowserEntries.end(),
                        [](const ServerBrowserEntry& entry) { return entry.isCoopNetOnline; }),
                    m_serverBrowserEntries.end());
                m_selectedServerIndex = -1;
            }
            else
            {
                RefreshServerBrowser();
            }
        }
        trackUiItem("profile_online_coop_consent");
        ImGui::TextDisabled(
            "%s",
            m_onlineCoopAccepted
                ? "Saved: online server list enabled"
                : "Saved: online server list disabled (LAN only)");
        ImGui::Spacing();
        ImGui::Separator();
        ImGui::Spacing();
        DrawSectionLabel("HUD");
        if (ImGui::Checkbox("Show player nametags (3D)", &m_showRemoteNameplate))
            SavePersistentConfig("profile nameplate toggle");
        trackUiItem("profile_show_nametags");
        ImGui::EndChild();

        ImGui::SameLine();
        ImGui::BeginChild(
            "profile_models",
            ImVec2(0.0f, 0.0f),
            true,
            ImGuiWindowFlags_NavFlattened);
        SetTargetFontScale(fontScale);
        DrawSectionLabel("PLAYER MODEL");
        int selectedModel = 0;
        for (size_t index = 0; index < kPlayerModels.size(); ++index)
        {
            if (identity.selectedModelArchetypeId == kPlayerModels[index].archetypeId)
                selectedModel = static_cast<int>(index);
        }
        const float modelWidth = std::max(S(140.0f), (ImGui::GetContentRegionAvail().x - S(18.0f)) * 0.5f);
        for (int index = 0; index < static_cast<int>(kPlayerModels.size()); ++index)
        {
            if ((index % 2) != 0)
                ImGui::SameLine();
            ImGui::PushID(index);
            const bool selected = selectedModel == index;
            if (selected)
                ImGui::PushStyleColor(ImGuiCol_Button, ImVec4(0.63f, 0.39f, 0.10f, 1.0f));
            const bool modelPressed = ImGui::Button(kPlayerModels[static_cast<size_t>(index)].label, ImVec2(modelWidth, C(114.0f)));
            trackUiItem("profile_model_" + std::to_string(index));
            if (modelPressed)
            {
                identity.selectedModelArchetypeId = kPlayerModels[static_cast<size_t>(index)].archetypeId;
                SavePersistentConfig("player model selection");
            }
            if (selected)
                ImGui::PopStyleColor();
            const ImVec2 min = ImGui::GetItemRectMin();
            const ImVec2 max = ImGui::GetItemRectMax();
            const ImVec2 imageMin(min.x + S(8.0f), min.y + S(8.0f));
            const ImVec2 imageMax(min.x + S(92.0f), max.y - S(8.0f));
            if (ITexture* portrait = GetPlayerPortraitTexture(static_cast<size_t>(index)))
                ImGui::GetWindowDrawList()->AddImage(reinterpret_cast<ImTextureID>(portrait), imageMin, imageMax);
            else
                ImGui::GetWindowDrawList()->AddRectFilled(imageMin, imageMax, IM_COL32(31 + index * 12, 45, 48 + index * 8, 255), S(2.0f));
            ImGui::PopID();
        }
        ImGui::EndChild();
    }
    else if (m_multiplayerUiTab == 3)
    {
        const float friendsListWidth = std::clamp(ImGui::GetContentRegionAvail().x * 0.50f, S(300.0f), S(620.0f));
        ImGui::BeginChild(
            "friends_list",
            ImVec2(friendsListWidth, 0.0f),
            true,
            ImGuiWindowFlags_NavFlattened);
        SetTargetFontScale(fontScale);
        DrawSectionLabel("FRIENDS");
        ImGui::TextDisabled("Saved friends: %zu", identity.friends.size());
        ImGui::Spacing();
        if (identity.friends.empty())
        {
            ImGui::TextDisabled("No friends added yet. Add a friend using their token or Profile ID, or click ADD FRIEND on a player in Session Roster.");
        }
        else
        {
            for (size_t fi = 0; fi < identity.friends.size(); ++fi)
            {
                const CoopFriendEntry& f = identity.friends[fi];
                const std::string fTok = FormatAccountToken(f.accountToken);
                ImGui::PushID(static_cast<int>(fi) + 10000);
                ImGui::Separator();
                ImGui::Text("%s", f.name.c_str());
                const float removeWidth = ImGui::CalcTextSize("REMOVE").x + ImGui::GetStyle().FramePadding.x * 2.0f + S(16.0f);
                ImGui::SameLine(std::max(ImGui::GetCursorPosX() + S(12.0f), ImGui::GetWindowWidth() - removeWidth));
                if (ImGui::SmallButton("REMOVE"))
                {
                    identity.friends.erase(identity.friends.begin() + static_cast<std::ptrdiff_t>(fi));
                    SavePersistentConfig("friends remove friend");
                    ImGui::PopID();
                    break;
                }
                trackUiItem("friends_remove_" + fTok);
                ImGui::TextDisabled("%s", fTok.c_str());
                if (m_serverAccessMode == 2)
                {
                    const bool inList = m_serverAllowlist.find(fTok) != std::string::npos;
                    ImGui::SameLine();
                    ImGui::TextColored(
                        inList ? ImVec4(0.44f, 0.86f, 0.58f, 1.0f) : ImVec4(0.60f, 0.65f, 0.65f, 1.0f),
                        "%s",
                        inList ? "[ALLOWLISTED]" : "");
                }
                ImGui::PopID();
            }
        }
        ImGui::EndChild();

        ImGui::SameLine();
        ImGui::BeginChild(
            "friends_add",
            ImVec2(0.0f, 0.0f),
            true,
            ImGuiWindowFlags_NavFlattened);
        SetTargetFontScale(fontScale);
        DrawSectionLabel("ADD FRIEND");
        const std::string localTokenStr = FormatAccountToken(GetLocalAccountToken());
        ImGui::TextDisabled("Your token: %s", localTokenStr.c_str());
        ImGui::SameLine();
        if (ImGui::SmallButton("COPY TOKEN##friends_copy_token"))
            ImGui::SetClipboardText(localTokenStr.c_str());
        trackUiItem("friends_copy_token");
        ImGui::Spacing();
        ImGui::Separator();
        ImGui::Spacing();
        ImGui::TextDisabled("Friend token (0x...) or Profile ID");
        ImGui::SetNextItemWidth(-1.0f);
        if (focusTabPrimaryCommand)
            ImGui::SetKeyboardFocusHere();
        ImGui::InputTextWithHint("##friend_token", "0x... or Profile ID", &m_friendTokenInput);
        trackUiItem("friends_token_input");
        ImGui::TextDisabled("Nickname (optional)");
        ImGui::SetNextItemWidth(-1.0f);
        ImGui::InputTextWithHint("##friend_name", "Nickname", &m_friendNameInput);
        trackUiItem("friends_name_input");
        uint64_t parsedFriendToken = 0;
        const bool canAddFriend = CoopIdentityConfig::ParseAccountTokenOrId(m_friendTokenInput, parsedFriendToken) &&
            parsedFriendToken != GetLocalAccountToken();
        ImGui::Spacing();
        ImGui::BeginDisabled(!canAddFriend);
        if (ImGui::Button("ADD FRIEND", ImVec2(-1.0f, BtnHeight(36.0f))))
        {
            const std::string name = m_friendNameInput.empty() ? "Friend" : m_friendNameInput;
            auto existing = std::find_if(
                identity.friends.begin(),
                identity.friends.end(),
                [&](const CoopFriendEntry& f) { return f.accountToken == parsedFriendToken; });
            if (existing != identity.friends.end())
                existing->name = name;
            else
                identity.friends.push_back({parsedFriendToken, name});
            SavePersistentConfig("friends tab add friend");
            m_friendTokenInput.clear();
            m_friendNameInput.clear();
        }
        trackUiItem("friends_add_btn");
        ImGui::EndDisabled();
        ImGui::Spacing();
        ImGui::TextWrapped("Share your token with friends so they can add you or put you on their allowlist without being in the same lobby.");
        ImGui::EndChild();
    }
    else
    {
        const float availW = ImGui::GetContentRegionAvail().x;
        const float summaryWidth = std::clamp(availW * 0.28f, S(240.0f), S(400.0f));
        const float rosterWidth = std::clamp(availW * 0.34f, S(260.0f), S(460.0f));
        ImGui::BeginChild(
            "session_summary",
            ImVec2(summaryWidth, 0.0f),
            true,
            ImGuiWindowFlags_NavFlattened);
        SetTargetFontScale(fontScale);
        DrawSectionLabel("CURRENT SESSION");
        SetTargetFontScale(fontScale * 1.25f);
        if (waitingInHostLobby)
            ImGui::TextColored(ImVec4(0.95f, 0.72f, 0.25f, 1.0f), "IN HOST LOBBY");
        else if (m_networkMode == CoopNetworkMode::Host && !localGameReady)
            ImGui::TextColored(ImVec4(0.44f, 0.86f, 0.58f, 1.0f), "HOSTING LOBBY");
        else
            ImGui::TextUnformatted(m_networkMode == CoopNetworkMode::Host
                ? "HOSTING"
                : (m_networkMode == CoopNetworkMode::Client ? "CONNECTED" : "OFFLINE"));
        SetTargetFontScale(fontScale);
        ImGui::Spacing();
        if (waitingInHostLobby)
        {
            ImGui::PushStyleColor(ImGuiCol_Text, ImVec4(0.95f, 0.72f, 0.25f, 1.0f));
            ImGui::TextWrapped("Host is in the Main Menu. Waiting for host to load a save or start a game...");
            ImGui::PopStyleColor();
            ImGui::TextDisabled("You can edit your Profile or open Options while waiting.");
            ImGui::Spacing();
        }
        else if (m_networkMode == CoopNetworkMode::Host && !localGameReady)
        {
            ImGui::TextWrapped("You are hosting in the Main Menu. Load a save or start a game to bring all lobby players in.");
            ImGui::Spacing();
        }
        ImGui::Text("Status  %s", m_sessionStatus.c_str());
        ImGui::Text("Area  %s", m_localLevelName.empty() ? "Main Menu" : m_localLevelName.c_str());
        ImGui::Text("Endpoint  %s:%d", m_networkMode == CoopNetworkMode::Host ? "0.0.0.0" : m_hostAddress.c_str(), m_networkPort);
        ImGui::Text("Protocol  %u", CoopProtocol::kProtocolVersion);
        ImGui::Text("Build  %u", CoopProtocol::kModBuild);
        ImGui::Spacing();
        if (canOpenNativeOptions)
        {
            const bool optionsBtnPressed = ImGui::Button("OPTIONS##session_options", ImVec2(-1.0f, BtnHeight(36.0f)));
            trackUiItem("session_options");
            if (optionsBtnPressed)
                OpenNativeOptionsFromMultiplayerUi();
        }
        if (m_networkMode != CoopNetworkMode::Off)
        {
            if (focusTabPrimaryCommand)
                ImGui::SetKeyboardFocusHere();
            const bool leavePressed = ImGui::Button("LEAVE SESSION", ImVec2(-1.0f, BtnHeight(42.0f)));
            trackUiItem("session_leave");
            if (leavePressed)
                m_multiplayerLeaveRequested = true;
        }
        else
        {
            ImGui::TextDisabled("No active multiplayer session");
            if (focusTabPrimaryCommand && m_lastUiNetworkMode == CoopNetworkMode::Client)
                ImGui::SetKeyboardFocusHere();
            if (m_lastUiNetworkMode == CoopNetworkMode::Client)
            {
                const bool reconnectPressed = ImGui::Button("RECONNECT", ImVec2(-1.0f, BtnHeight(38.0f)));
                trackUiItem("session_reconnect");
                if (reconnectPressed)
                    StartClient();
            }
        }
        ImGui::EndChild();

        ImGui::SameLine();
        ImGui::BeginChild(
            "session_roster",
            ImVec2(rosterWidth, 0.0f),
            true,
            ImGuiWindowFlags_NavFlattened);
        SetTargetFontScale(fontScale);
        DrawSectionLabel("PLAYERS");
        ImGui::TextColored(ImVec4(0.44f, 0.86f, 0.58f, 1.0f), "%s", GetLocalUsername().c_str());
        ImGui::SameLine();
        ImGui::TextDisabled("YOU%s", m_networkMode == CoopNetworkMode::Host ? " / HOST" : "");
        ImGui::TextDisabled("%s", localGameReady ? (m_localLevelName.empty() ? "In-Game" : m_localLevelName.c_str()) : "Main Menu");
        if (m_remotePeers.empty() && m_hasRemoteSession)
        {
            ImGui::Separator();
            ImGui::Text("%s", m_lastRemoteUsername.empty() ? "Coop Player" : m_lastRemoteUsername.c_str());
            ImGui::TextDisabled("%s", m_remoteLevelName.empty() ? "Main Menu" : m_remoteLevelName.c_str());
        }
        for (const auto& entry : m_remotePeers)
        {
            const RemotePeerSession& peer = entry.second;
            ImGui::PushID(static_cast<int>(peer.accountToken ^ (peer.accountToken >> 32)));
            ImGui::Separator();
            const bool peerWorldReady = (peer.sessionFlags & CoopProtocol::kSessionFlagWorldReady) != 0;
            const char* peerArea = (!peerWorldReady || peer.levelName.empty() || peer.levelName == "unknown")
                ? "Main Menu"
                : peer.levelName.c_str();
            ImGui::Text("%s", peer.username.empty() ? "Coop Player" : peer.username.c_str());
            ImGui::SameLine(0.0f, S(8.0f));
            ImGui::TextDisabled("%s", peerArea);
            const auto friendIt = std::find_if(
                identity.friends.begin(),
                identity.friends.end(),
                [&](const CoopFriendEntry& f) { return f.accountToken == peer.accountToken; });
            const bool isFriend = friendIt != identity.friends.end();
            if (ImGui::SmallButton(isFriend ? "UNFRIEND" : "ADD FRIEND"))
            {
                if (isFriend)
                {
                    identity.friends.erase(friendIt);
                    SavePersistentConfig("session remove friend");
                }
                else
                {
                    identity.friends.push_back({peer.accountToken, peer.username.empty() ? "Friend" : peer.username});
                    SavePersistentConfig("session add friend");
                }
            }
            trackUiItem("session_friend_" + FormatAccountToken(peer.accountToken));
            if (m_networkMode == CoopNetworkMode::Host)
            {
                ImGui::SameLine(0.0f, S(8.0f));
                ImGui::BeginDisabled(m_multiplayerKickRequestedToken != 0);
                const bool kickPressed = ImGui::SmallButton("KICK");
                trackUiItem("session_kick_" + FormatAccountToken(peer.accountToken));
                if (kickPressed)
                    m_multiplayerKickRequestedToken = peer.accountToken;
                ImGui::EndDisabled();
            }
            ImGui::TextDisabled("%s", FormatAccountToken(peer.accountToken).c_str());
            ImGui::PopID();
        }
        ImGui::EndChild();

        ImGui::SameLine();
        ImGui::BeginChild(
            "session_chat",
            ImVec2(0.0f, 0.0f),
            true,
            ImGuiWindowFlags_NavFlattened);
        SetTargetFontScale(fontScale);
        DrawSectionLabel("LOBBY CHAT");
        const auto chatLines = GetRecentChatLines(40);
        static size_t s_lastLobbyChatCount = 0;
        const bool chatConnected = m_networkMode != CoopNetworkMode::Off &&
            (m_networkMode == CoopNetworkMode::Host || m_hasRemoteSession);
        ImGui::BeginChild(
            "session_chat_messages",
            ImVec2(0.0f, -C(46.0f)),
            false,
            ImGuiWindowFlags_HorizontalScrollbar);
        SetTargetFontScale(fontScale);
        if (chatLines.empty())
        {
            ImGui::TextDisabled("%s", chatConnected ? "No messages yet." : "Connect to a session to use chat.");
        }
        else
        {
            for (const auto& line : chatLines)
            {
                ImGui::PushStyleColor(ImGuiCol_Text, ImVec4(0.48f, 0.82f, 0.86f, 1.0f));
                ImGui::Text("%s:", line.first.c_str());
                ImGui::PopStyleColor();
                ImGui::SameLine(0.0f, S(6.0f));
                ImGui::TextWrapped("%s", line.second.c_str());
            }
        }
        if (chatLines.size() != s_lastLobbyChatCount)
        {
            if (chatLines.size() > s_lastLobbyChatCount)
                ImGui::SetScrollHereY(1.0f);
            s_lastLobbyChatCount = chatLines.size();
        }
        ImGui::EndChild();
        ImGui::Separator();
        ImGui::BeginDisabled(!chatConnected);
        const float sendBtnW = BtnWidth("SEND", 72.0f, 22.0f);
        ImGui::SetNextItemWidth(-(sendBtnW + S(8.0f)));
        const bool chatSubmitted = ImGui::InputTextWithHint(
            "##lobby_chat_input",
            "Type message...",
            &m_lobbyChatInput,
            ImGuiInputTextFlags_EnterReturnsTrue);
        trackUiItem("session_chat_input");
        ImGui::SameLine();
        const bool sendPressed = ImGui::Button("SEND##lobby_chat_send", ImVec2(sendBtnW, 0.0f));
        trackUiItem("session_chat_send");
        if ((chatSubmitted || sendPressed) && !m_lobbyChatInput.empty())
        {
            if (SendChatTextCommand(m_lobbyChatInput))
                m_lobbyChatInput.clear();
            if (chatSubmitted)
                ImGui::SetKeyboardFocusHere(-1);
        }
        ImGui::EndDisabled();
        ImGui::EndChild();
    }

    ImGui::EndChild();

    ImGui::EndDisabled();

    const bool errorState = m_duplicateAccountRejected ||
        m_networkStatus.find("failed") != std::string::npos ||
        m_networkStatus.find("invalid") != std::string::npos ||
        m_sessionStatus.find("rejected") != std::string::npos ||
        m_sessionStatus.find("duplicate") != std::string::npos;
    const bool clientSplitAreaConnected =
        m_networkMode == CoopNetworkMode::Client &&
        m_hasRemoteSession &&
        localGameReady &&
        !m_saveLoadGuardActive &&
        !m_saveTransferReceiving &&
        !m_clientAwaitingHostPlayerState &&
        !m_pendingHostWorldLoadAfterPlayerState &&
        m_localWorldEpoch != 0 &&
        m_remoteWorldEpoch != 0 &&
        m_localWorldEpoch == m_remoteWorldEpoch &&
        (m_localLevelName != m_remoteLevelName ||
            m_sessionStatus.rfind("level mismatch;", 0) == 0);
    const bool clientTempAreaAuthority =
        m_networkMode == CoopNetworkMode::Client &&
        IsClientAreaAuthorityActive();
    const bool clientStillJoining =
        m_networkMode == CoopNetworkMode::Client &&
        !m_sessionGameplayReady &&
        !waitingInHostLobby &&
        !clientSplitAreaConnected &&
        !clientTempAreaAuthority &&
        (!m_hasRemoteSession ||
            !localGameReady ||
            m_saveTransferReceiving ||
            m_saveLoadGuardActive ||
            m_clientAwaitingHostPlayerState ||
            m_pendingHostWorldLoadAfterPlayerState ||
            m_localWorldEpoch == 0 ||
            m_remoteWorldEpoch == 0 ||
            m_localWorldEpoch != m_remoteWorldEpoch);

    const ImVec4 statusColor = errorState
        ? ImVec4(0.95f, 0.35f, 0.30f, 1.0f)
        : (m_sessionGameplayReady
            ? ImVec4(0.35f, 0.85f, 0.55f, 1.0f)
            : ((clientSplitAreaConnected || clientTempAreaAuthority)
                ? ImVec4(0.45f, 0.85f, 0.90f, 1.0f)
                : ImVec4(0.72f, 0.76f, 0.76f, 1.0f)));
    ImGui::TextColored(statusColor, "%s", m_sessionStatus.c_str());
    char protocolLabel[64] = {};
    std::snprintf(protocolLabel, sizeof(protocolLabel), "PROTOCOL %u  BUILD %u", CoopProtocol::kProtocolVersion, CoopProtocol::kModBuild);
    const float protocolWidth = ImGui::CalcTextSize(protocolLabel).x;
    ImGui::SameLine(std::max(S(240.0f), ImGui::GetWindowWidth() - protocolWidth - S(48.0f)));
    ImGui::TextDisabled("%s", protocolLabel);

    static std::atomic<bool> s_reportBugsLaunchFailed{false};
    static std::atomic<bool> s_reportBugsLaunchInFlight{false};
    static bool s_hasReportBugsClick = false;
    static std::chrono::steady_clock::time_point s_lastReportBugsClick{};

    if (s_reportBugsLaunchFailed.exchange(false, std::memory_order_acq_rel))
        QueueCoopHudFeedback("COULD NOT OPEN THE BUG REPORT PAGE", 4.0f);

    const auto now = std::chrono::steady_clock::now();
    const bool reportBugsCooldownActive = s_reportBugsLaunchInFlight.load(std::memory_order_acquire) ||
        (s_hasReportBugsClick && (now - s_lastReportBugsClick) < std::chrono::seconds(1));

    ImGui::BeginDisabled(openingInputSuppressed || reportBugsCooldownActive);
    const bool reportBugsPressed = ImGui::SmallButton("Report Bugs");
    trackUiItem("report_bugs");
    ImGui::EndDisabled();
    if (reportBugsPressed)
    {
        s_hasReportBugsClick = true;
        s_lastReportBugsClick = now;
        if (!s_reportBugsLaunchInFlight.exchange(true, std::memory_order_acq_rel))
        {
            try
            {
                std::thread([]()
                {
                    const HRESULT comResult = CoInitializeEx(
                        nullptr,
                        COINIT_APARTMENTTHREADED | COINIT_DISABLE_OLE1DDE);
                    const auto result = ShellExecuteW(
                        nullptr,
                        L"open",
                        L"https://github.com/x0rp01s0n/prey-coop/issues/new",
                        nullptr,
                        nullptr,
                        SW_SHOWNORMAL);
                    if (SUCCEEDED(comResult))
                        CoUninitialize();
                    if (reinterpret_cast<INT_PTR>(result) <= 32)
                        s_reportBugsLaunchFailed.store(true, std::memory_order_release);
                    s_reportBugsLaunchInFlight.store(false, std::memory_order_release);
                }).detach();
            }
            catch (...)
            {
                s_reportBugsLaunchInFlight.store(false, std::memory_order_release);
                QueueCoopHudFeedback("COULD NOT OPEN THE BUG REPORT PAGE", 4.0f);
            }
        }
    }

    if (clientStillJoining)
    {
        ImGui::OpenPopup("JOINING SESSION");
        ImGui::SetNextWindowSize(ImVec2(C(460.0f), C(215.0f)), ImGuiCond_Always);
        if (ImGui::BeginPopupModal("JOINING SESSION", nullptr, ImGuiWindowFlags_NoResize | ImGuiWindowFlags_NoMove))
        {
            SetTargetFontScale(fontScale * 1.25f);
            ImGui::TextUnformatted("CONNECTING");
            SetTargetFontScale(fontScale);
            ImGui::ProgressBar(-0.25f * static_cast<float>(ImGui::GetFrameCount() % 8), ImVec2(-1.0f, C(8.0f)), "");
            ImGui::TextWrapped("%s", m_sessionStatus.c_str());
            if (m_clientUsesCoopNet)
            {
                ImGui::TextDisabled(
                    "Room %s  (%s)",
                    FormatDisplayRoomCode(m_activeRoomCode.empty() ? m_joinRoomCode : m_activeRoomCode).c_str(),
                    CoopNetTransport::ConnectionStateLabel(m_coopNetConnState));
            }
            else
            {
                ImGui::TextDisabled("%s:%d", m_hostAddress.c_str(), m_networkPort);
            }
            const bool cancelPressed = ImGui::Button("CANCEL", ImVec2(-1.0f, BtnHeight(34.0f)));
            trackUiItem("join_cancel");
            if (cancelPressed)
            {
                StopNetwork();
                ImGui::CloseCurrentPopup();
            }
            ImGui::EndPopup();
        }
    }

    if (m_passwordPromptPending && offline)
    {
        ImGui::OpenPopup("SERVER PASSWORD REQUIRED");
        ImGui::SetNextWindowSize(ImVec2(C(440.0f), C(225.0f)), ImGuiCond_Always);
        if (ImGui::BeginPopupModal("SERVER PASSWORD REQUIRED", nullptr, ImGuiWindowFlags_NoResize | ImGuiWindowFlags_NoMove))
        {
            SetTargetFontScale(fontScale * 1.2f);
            ImGui::TextUnformatted("PASSWORD REQUIRED");
            SetTargetFontScale(fontScale);
            ImGui::PushStyleColor(ImGuiCol_Text, ImVec4(0.95f, 0.72f, 0.25f, 1.0f));
            ImGui::TextWrapped("%s", m_passwordPromptError.c_str());
            ImGui::PopStyleColor();
            if (m_passwordPromptUsesCoopNet)
                ImGui::TextDisabled("Room: %s", FormatDisplayRoomCode(m_passwordPromptRoomCode).c_str());
            else
                ImGui::TextDisabled("%s:%d", m_hostAddress.c_str(), m_networkPort);
            ImGui::SetNextItemWidth(-1.0f);
            const bool enterPressed = ImGui::InputTextWithHint(
                "##modal_join_password",
                "Server password",
                &m_joinPassword,
                ImGuiInputTextFlags_Password | ImGuiInputTextFlags_EnterReturnsTrue);
            trackUiItem("modal_join_password");
            const bool joinPressed = ImGui::Button("JOIN##modal_pw_join", ImVec2(BtnWidth("JOIN", 170.0f, 32.0f), BtnHeight(34.0f)));
            trackUiItem("modal_pw_join");
            ImGui::SameLine();
            const bool cancelPressed = ImGui::Button("CANCEL##modal_pw_cancel", ImVec2(-1.0f, BtnHeight(34.0f)));
            trackUiItem("modal_pw_cancel");
            if (joinPressed || enterPressed)
            {
                m_passwordPromptPending = false;
                ImGui::CloseCurrentPopup();
                if (m_passwordPromptUsesCoopNet)
                    StartClientRoom(m_passwordPromptRoomCode);
                else
                    StartClient();
            }
            else if (cancelPressed)
            {
                m_passwordPromptPending = false;
                ImGui::CloseCurrentPopup();
            }
            ImGui::EndPopup();
        }
    }

    m_multiplayerUiMouseHovered = ImGui::IsWindowHovered(ImGuiHoveredFlags_AnyWindow);
    ImGui::End();
    ImGui::PopStyleColor(9);
    ImGui::PopStyleVar(8);

    if (!m_showMultiplayerUi && !m_multiplayerInNativeOptions)
        CloseMultiplayerUi("multiplayer menu closed");
    else if (m_multiplayerInNativeOptions && !m_joinOverlayActive)
        ReleaseJoinInputBlock("native options menu");
}
