#include "ModMain.h"
#include "CoopRemoteMarkerPolicy.h"
#include "CoopRuntimeGuards.h"
#include "CoopRuntimeLog.h"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <iomanip>
#include <sstream>
#include <string>
#include <string_view>
#include <vector>

#include <imgui.h>
#include <Prey/CryAction/FlashUI/FlashUI.h>
#include <Prey/Cry3DEngine/I3DEngine.h>
#include <Prey/CryGame/Game.h>
#include <Prey/CryMath/Cry_Camera.h>
#include <Prey/CryPhysics/physinterface.h>
#include <Prey/CryRenderer/IRenderAuxGeom.h>
#include <Prey/CryRenderer/IRenderer.h>
#include <Prey/CrySystem/ISystem.h>
#include <Prey/GameDll/ark/player/ArkPlayer.h>
#include <Prey/GameDll/ark/player/ArkPlayerInput.h>
#include <Prey/GameDll/ark/ui/arkuihud.h>

namespace
{
constexpr float kRemoteReviveDistanceMeters = 2.8f;
constexpr float kDownedFeedbackDurationSeconds = 3.8f;
constexpr float kDownedFeedbackRefreshSeconds = 3.0f;
constexpr float kSystemFeedbackMinDurationSeconds = 0.25f;
constexpr float kTimeoutFeedbackDurationSeconds = 1.2f;
constexpr float kTimeoutFeedbackRefreshSeconds = 0.75f;
constexpr float kPeerTimeoutCountdownSeconds = 300.0f;
constexpr float kJoinOverlayMaxSeconds = 180.0f;
constexpr float kJoinOverlayNoProgressFallbackSeconds = 110.0f;

struct PostFxCandidate
{
    const char* label;
    const char* paramName;
    float defaultValue;
    float testValue;
};

constexpr PostFxCandidate kPostFxCandidates[] = {
    { "Global saturation", "Global_User_Saturation", 1.0f, 0.0f },
    { "ColorGrading saturation", "ColorGrading_Saturation", 1.0f, 0.0f },
    { "Global brightness", "Global_User_Brightness", 1.0f, 0.85f },
    { "Global contrast", "Global_User_Contrast", 1.0f, 1.15f },
    { "Filter blur amount", "FilterBlurring_Amount", 0.0f, 0.45f },
    { "Filter blur type", "FilterBlurring_Type", 0.0f, 0.0f },
    { "Chroma shift", "FilterArtifacts_ChromaShift", 0.0f, 0.08f },
    { "Filter grain", "FilterGrain_Amount", 0.0f, 1.0f },
    { "Ark vignette falloff", "ArkVignette_Falloff", 0.2f, 1.0f },
    { "Distance desat active", "ArkDistanceDesaturation_Active", 0.0f, 1.0f },
    { "Distance desat amount", "ArkDistanceDesaturation_Amount", 0.0f, 1.0f },
    { "Alien glitch", "ArkPostAliens_Glitch", 0.0f, 0.35f },
    { "Alien glitch distance", "ArkPostAliens_GlitchDistance", 0.0f, 0.35f },
    { "Visual interlacing", "VisualArtifacts_Interlacing", 0.0f, 0.5f },
    { "Visual vsync", "VisualArtifacts_Vsync", 0.0f, 1.0f },
};

float GetHudNowSeconds()
{
    return gEnv && gEnv->pTimer ? gEnv->pTimer->GetAsyncCurTime() : 0.0f;
}

uint32_t ClampTransferBytes(uint32_t chunks, uint32_t totalBytes, uint32_t chunkSize)
{
    if (totalBytes == 0 || chunkSize == 0)
        return 0;

    const uint64_t bytes = static_cast<uint64_t>(chunks) * static_cast<uint64_t>(chunkSize);
    return static_cast<uint32_t>(std::min<uint64_t>(bytes, totalBytes));
}
}

void ModMain::OnArkUIHUDUpdateHook(CArkUIHUD* hud)
{
    ++m_uiHudUpdateHookCalls;
    if (hud)
    {
        m_lastArkUIHUD = hud;
        m_lastArkUIHUDPointer = reinterpret_cast<std::uintptr_t>(hud);
    }
}

void ModMain::OnArkUIHUDPreRenderHook(CArkUIHUD* hud)
{
    ++m_uiHudPreRenderHookCalls;
    if (hud)
    {
        m_lastArkUIHUD = hud;
        m_lastArkUIHUDPointer = reinterpret_cast<std::uintptr_t>(hud);
    }
}

void ModMain::RefreshUiLayerDebug()
{
    m_uiDebugRows.clear();
    m_uiLayerElementCount = 0;
    m_uiLayerSortedCount = 0;
    m_uiLayerVisibleCount = 0;
    m_uiLayerHudFlagCount = 0;
    m_flashUIPointer = gEnv && gEnv->pFlashUI ? reinterpret_cast<std::uintptr_t>(gEnv->pFlashUI) : 0;

    IUIElement* hudElement = CArkUIHUD::GetHUDUIElement();
    IUIElement* markerElement = CArkUIHUD::GetMarkerUIElement();
    m_hudUIElementPointer = reinterpret_cast<std::uintptr_t>(hudElement);
    m_markerUIElementPointer = reinterpret_cast<std::uintptr_t>(markerElement);

    if (!gEnv || !gEnv->pFlashUI)
    {
        m_uiDebugStatus = "no gEnv->pFlashUI";
        return;
    }

    CFlashUI* flashUI = reinterpret_cast<CFlashUI*>(gEnv->pFlashUI);
    CFlashUI::FUpdateSortedElements(flashUI);
    m_uiLayerElementCount = static_cast<uint32_t>(std::max(0, CFlashUI::FGetUIElementCount(flashUI)));

    const CFlashUI::TSortedElementList& sortedElements = CFlashUI::FGetSortedElements(flashUI);
    m_uiLayerSortedCount = static_cast<uint32_t>(sortedElements.size());

    size_t shown = 0;
    for (const auto& entry : sortedElements)
    {
        if (shown >= 80)
            break;

        IUIElement* element = entry.second;
        if (!element)
            continue;

        const bool visible = element->IsVisible();
        const bool isHud = element->HasFlag(IUIElement::eFUI_IS_HUD);
        if (visible)
            ++m_uiLayerVisibleCount;
        if (isHud)
            ++m_uiLayerHudFlagCount;

        int viewportX = 0;
        int viewportY = 0;
        int viewportW = 0;
        int viewportH = 0;
        float viewportScale = 0.0f;
        element->GetViewPort(viewportX, viewportY, viewportW, viewportH, viewportScale);
        const IUIElement::SUIConstraints& constraints = element->GetConstraints();

        char row[768];
        std::snprintf(row,
            sizeof(row),
            "#%02zu layer=%d ptr=%p name=%s group=%s flash=%s visible=%d init=%d valid=%d alpha=%.2f hud=%d lazy=%d vp=%d,%d %dx%d scale=%.2f consType=%d pos=%d,%d size=%dx%d",
            shown,
            entry.first,
            static_cast<void*>(element),
            element->GetName() ? element->GetName() : "-",
            element->GetGroupName() ? element->GetGroupName() : "-",
            element->GetFlashFile() ? element->GetFlashFile() : "-",
            visible ? 1 : 0,
            element->IsInit() ? 1 : 0,
            element->IsValid() ? 1 : 0,
            element->GetAlpha(),
            isHud ? 1 : 0,
            element->NeedLazyRender() ? 1 : 0,
            viewportX,
            viewportY,
            viewportW,
            viewportH,
            viewportScale,
            static_cast<int>(constraints.eType),
            constraints.iLeft,
            constraints.iTop,
            constraints.iWidth,
            constraints.iHeight);
        m_uiDebugRows.emplace_back(row);
        ++shown;
    }

    m_uiDebugStatus = "scanned " + std::to_string(m_uiLayerSortedCount) + " sorted UI elements";
}

void ModMain::TriggerHudFeedbackTest()
{
    if (!m_lastArkUIHUD)
    {
        m_uiDebugStatus = "cannot DisplayFeedback: no CArkUIHUD hook instance captured";
        return;
    }

    string message = "COOP HUD FEEDBACK TEST";
    m_lastArkUIHUD->DisplayFeedback(message, 4.0f);
    m_uiDebugStatus = "called CArkUIHUD::DisplayFeedback";
}

void ModMain::AddHudTargetTest()
{
    if (!m_lastArkUIHUD)
    {
        m_uiDebugStatus = "cannot AddTarget: no CArkUIHUD hook instance captured";
        return;
    }

    if (m_uiDebugTargetId >= 0)
        RemoveHudTargetTest();

    wstring text(L"COOP TARGET TEST");
    m_uiDebugTargetId = m_lastArkUIHUD->AddTarget(text, Vec2(0.5f, 0.35f), true);
    m_uiDebugStatus = "called CArkUIHUD::AddTarget id " + std::to_string(m_uiDebugTargetId);
}

void ModMain::RemoveHudTargetTest()
{
    if (m_lastArkUIHUD && m_uiDebugTargetId >= 0)
        m_lastArkUIHUD->RemoveTarget(m_uiDebugTargetId);

    m_uiDebugTargetId = -1;
    m_uiDebugStatus = "removed HUD target test";
}

void ModMain::QueueCoopHudFeedback(const std::string& message, float durationSeconds)
{
    if (message.empty())
        return;

    m_queuedHudFeedbackMessage = message;
    m_queuedHudFeedbackDuration = std::max(kSystemFeedbackMinDurationSeconds, durationSeconds);
    m_hasQueuedHudFeedback = true;
}

void ModMain::DrawUiLayerDebug()
{
    ImGui::Separator();
    if (!ImGui::CollapsingHeader("UI Layer Debug"))
        return;

    ImGui::Text("Status: %s", m_uiDebugStatus.c_str());
    ImGui::Text("Hooks: CArkUIHUD OnUpdate=%u OnPreRender=%u lastHud=0x%llx",
        m_uiHudUpdateHookCalls,
        m_uiHudPreRenderHookCalls,
        static_cast<unsigned long long>(m_lastArkUIHUDPointer));
    ImGui::Text("Coop HUD draw: renderRegistered=%d endFrame=%u mainUpdate=%u imgui=%u",
        m_coopRenderListenerRegistered ? 1 : 0,
        m_coopRenderEndFrameCalls,
        m_coopMainUpdateHudDrawCalls,
        m_coopMainUpdateImGuiDrawCalls);
    ImGui::Text("FlashUI=0x%llx HUDElement=0x%llx MarkerElement=0x%llx",
        static_cast<unsigned long long>(m_flashUIPointer),
        static_cast<unsigned long long>(m_hudUIElementPointer),
        static_cast<unsigned long long>(m_markerUIElementPointer));
    ImGui::Text("Elements: total=%u sorted=%u visible=%u hudFlag=%u targetTestId=%d",
        m_uiLayerElementCount,
        m_uiLayerSortedCount,
        m_uiLayerVisibleCount,
        m_uiLayerHudFlagCount,
        m_uiDebugTargetId);

    if (ImGui::Button("Refresh UI layers"))
        RefreshUiLayerDebug();
    ImGui::SameLine();
    if (ImGui::Button("HUD feedback test"))
        TriggerHudFeedbackTest();
    ImGui::SameLine();
    if (ImGui::Button("HUD target test"))
        AddHudTargetTest();
    ImGui::SameLine();
    if (ImGui::Button("Remove HUD target"))
        RemoveHudTargetTest();

    ImGui::TextWrapped("Use this block to identify the active Flash UI layers before adding a real coop overlay. Rows are captured only when Refresh is clicked.");
    for (const std::string& row : m_uiDebugRows)
        ImGui::TextUnformatted(row.c_str());
}

bool ModMain::IsPostFxParamAvailable(const char* paramName) const
{
    if (!paramName || !paramName[0])
        return false;

    if (gEnv && gEnv->pRenderer && gEnv->pRenderer->EF_IsPostEffectParam(paramName))
        return true;

    if (gEnv && gEnv->p3DEngine && gEnv->p3DEngine->IsPostEffectParam(paramName))
        return true;

    return false;
}

void ModMain::ApplyPostFxParam(const char* paramName, float value, bool force)
{
    if (!paramName || !paramName[0] || !gEnv || !gEnv->p3DEngine)
        return;
    if (!IsPostFxParamAvailable(paramName))
        return;

    gEnv->p3DEngine->SetPostEffectParam(paramName, value, force);
}

void ModMain::ApplyPostFxParamVec4(const char* paramName, const Vec4& value, bool force)
{
    if (!paramName || !paramName[0] || !gEnv || !gEnv->p3DEngine)
        return;
    if (!IsPostFxParamAvailable(paramName))
        return;

    gEnv->p3DEngine->SetPostEffectParamVec4(paramName, value, force);
}

void ModMain::ResetDownedPostFx()
{
    ApplyPostFxParam("Global_User_Saturation", 1.0f, true);
    ApplyPostFxParam("ColorGrading_Saturation", 1.0f, true);
    ApplyPostFxParam("Global_User_Brightness", 1.0f, true);
    ApplyPostFxParam("Global_User_Contrast", 1.0f, true);
    ApplyPostFxParam("FilterBlurring_Amount", 0.0f, true);
    ApplyPostFxParam("FilterArtifacts_ChromaShift", 0.0f, true);
    ApplyPostFxParam("ArkVignette_Falloff", 0.2f, true);
    ApplyPostFxParamVec4("ArkVignette_Border", Vec4(0.0f, 0.0f, 0.0f, 0.0f), true);
    ApplyPostFxParamVec4("ArkVignette_Color", Vec4(0.0f, 0.0f, 0.0f, 1.0f), true);
    m_downedPostFxApplied = false;
    m_postFxDebugStatus = "reset downed PostFX params";
}

void ModMain::ApplyDownedPostFx(bool active)
{
    if (!active)
    {
        if (m_downedPostFxApplied)
            ResetDownedPostFx();
        return;
    }

    ApplyPostFxParam("Global_User_Saturation", m_downedPostFxSaturation, true);
    ApplyPostFxParam("ColorGrading_Saturation", m_downedPostFxSaturation, true);
    ApplyPostFxParam("Global_User_Brightness", m_downedPostFxBrightness, true);
    ApplyPostFxParam("Global_User_Contrast", m_downedPostFxContrast, true);
    ApplyPostFxParam("FilterBlurring_Amount", m_downedPostFxBlur, true);
    ApplyPostFxParam("FilterArtifacts_ChromaShift", m_downedPostFxChroma, true);
    ApplyPostFxParam("ArkVignette_Falloff", 1.0f, true);
    ApplyPostFxParamVec4("ArkVignette_Border",
        Vec4(m_downedPostFxVignetteBorder, m_downedPostFxVignetteBorder, 0.60f, 0.50f),
        true);
    ApplyPostFxParamVec4("ArkVignette_Color", Vec4(0.0f, 0.0f, 0.0f, 1.0f), true);
    m_downedPostFxApplied = true;
}

void ModMain::TickDownedPostFx()
{
    const bool active = m_enableDownedPostFx &&
        m_downedModeEnabled &&
        (m_localPlayerDowned || m_previewDownedPostFx);
    ApplyDownedPostFx(active);
}

void ModMain::RefreshPostFxDebug()
{
    m_postFxDebugRows.clear();
    uint32_t availableCount = 0;
    for (size_t i = 0; i < sizeof(kPostFxCandidates) / sizeof(kPostFxCandidates[0]); ++i)
    {
        const PostFxCandidate& candidate = kPostFxCandidates[i];
        const bool available = IsPostFxParamAvailable(candidate.paramName);
        if (available)
            ++availableCount;

        float current = 0.0f;
        if (available && gEnv && gEnv->p3DEngine)
            gEnv->p3DEngine->GetPostEffectParam(candidate.paramName, current);

        char row[384];
        std::snprintf(row,
            sizeof(row),
            "#%02zu available=%d current=%.3f default=%.3f test=%.3f %s (%s)",
            i,
            available ? 1 : 0,
            current,
            candidate.defaultValue,
            candidate.testValue,
            candidate.label,
            candidate.paramName);
        m_postFxDebugRows.emplace_back(row);
    }

    m_postFxDebugStatus = "scanned " + std::to_string(availableCount) + "/" +
        std::to_string(sizeof(kPostFxCandidates) / sizeof(kPostFxCandidates[0])) +
        " candidate params";
}

void ModMain::DrawPostFxDebug()
{
    ImGui::Separator();
    if (!ImGui::CollapsingHeader("PostFX Debug"))
        return;

    ImGui::Text("Status: %s", m_postFxDebugStatus.c_str());
    ImGui::Checkbox("Enable downed PostFX", &m_enableDownedPostFx);
    ImGui::SameLine();
    ImGui::Checkbox("Preview downed PostFX", &m_previewDownedPostFx);
    ImGui::Text("Applied: %s", m_downedPostFxApplied ? "yes" : "no");
    ImGui::SliderFloat("Downed saturation", &m_downedPostFxSaturation, -1.5f, 1.0f);
    ImGui::SliderFloat("Downed brightness", &m_downedPostFxBrightness, 0.25f, 2.0f);
    ImGui::SliderFloat("Downed contrast", &m_downedPostFxContrast, 0.25f, 3.0f);
    ImGui::SliderFloat("Downed blur", &m_downedPostFxBlur, 0.0f, 2.0f);
    ImGui::SliderFloat("Downed chroma", &m_downedPostFxChroma, 0.0f, 0.75f);
    ImGui::SliderFloat("Downed vignette", &m_downedPostFxVignetteBorder, 0.0f, 1.5f);

    int maxCandidate = static_cast<int>(sizeof(kPostFxCandidates) / sizeof(kPostFxCandidates[0])) - 1;
    ImGui::SliderInt("Candidate", &m_postFxSelectedCandidate, 0, maxCandidate);
    const PostFxCandidate& candidate = kPostFxCandidates[std::clamp(m_postFxSelectedCandidate, 0, maxCandidate)];
    ImGui::Text("Selected: %s (%s)", candidate.label, candidate.paramName);
    if (ImGui::Button("Refresh PostFX params"))
        RefreshPostFxDebug();
    ImGui::SameLine();
    if (ImGui::Button("Apply selected test"))
    {
        ApplyPostFxParam(candidate.paramName, candidate.testValue, true);
        m_postFxDebugStatus = std::string("applied test ") + candidate.paramName + "=" + std::to_string(candidate.testValue);
    }
    ImGui::SameLine();
    if (ImGui::Button("Reset selected"))
    {
        ApplyPostFxParam(candidate.paramName, candidate.defaultValue, true);
        m_postFxDebugStatus = std::string("reset ") + candidate.paramName + "=" + std::to_string(candidate.defaultValue);
    }
    ImGui::SameLine();
    if (ImGui::Button("Reset downed PostFX"))
        ResetDownedPostFx();

    ImGui::TextWrapped("Confirmed useful params from ArkPostEffectParams.xml: Global_User_Saturation, ColorGrading_Saturation, FilterBlurring_Amount, FilterArtifacts_ChromaShift, ArkVignette_*.");
    for (const std::string& row : m_postFxDebugRows)
        ImGui::TextUnformatted(row.c_str());
}

void ModMain::DrawRemoteNameplate()
{
    m_lastRemoteMarkerDrawnCount = 0;
    m_lastRemoteMarkerOccludedCount = 0;

    if (!m_showRemoteNameplate)
    {
        m_lastRemoteMarkerProbeSummary = "marker_probe_suppressed_disabled";
        return;
    }
    if (!IsSessionGameplayReady())
    {
        m_lastRemoteMarkerProbeSummary = "marker_probe_suppressed_session_not_ready";
        return;
    }
    if (m_saveLoadGuardActive)
    {
        m_lastRemoteMarkerProbeSummary = "marker_probe_suppressed_load_guard";
        return;
    }
    if (m_showMultiplayerUi)
    {
        m_lastRemoteMarkerProbeSummary = "marker_probe_suppressed_multiplayer_ui";
        return;
    }
    if (m_joinOverlayActive)
    {
        m_lastRemoteMarkerProbeSummary = "marker_probe_suppressed_join_overlay";
        return;
    }
    if (!gEnv || !gEnv->pRenderer || !gEnv->pSystem || !gEnv->pEntitySystem)
    {
        m_lastRemoteMarkerProbeSummary = "marker_probe_suppressed_engine";
        return;
    }
    if (!gCL || !gCL->pImGui || !ImGui::GetCurrentContext())
    {
        m_lastRemoteMarkerProbeSummary = "marker_probe_suppressed_imgui";
        return;
    }
    if (gEnv->pGame && gEnv->pGame->GetIGameFramework() && gEnv->pGame->GetIGameFramework()->IsGamePaused())
    {
        m_lastRemoteMarkerProbeSummary = "marker_probe_suppressed_paused";
        return;
    }

    ArkPlayer* localPlayer = ArkPlayer::GetInstancePtr();
    IEntity* localPlayerEntity = localPlayer ? localPlayer->GetEntity() : nullptr;
    if (localPlayer)
    {
        bool inMenuMode = false;
        CoopRuntimeGuards::TryGuardedCall(
            "marker check input mode",
            [localPlayer]()
            {
                const auto& stack = localPlayer->m_input.m_modeStack;
                return !stack.empty() && stack.back().m_mode == ArkPlayerInput::Mode::menu;
            },
            inMenuMode,
            nullptr);
        if (inMenuMode)
        {
            m_lastRemoteMarkerProbeSummary = "marker_probe_suppressed_menu";
            return;
        }
    }

    ImGuiViewport* viewport = ImGui::GetMainViewport();
    ImDrawList* drawList = viewport ? ImGui::GetBackgroundDrawList(viewport) : nullptr;
    if (!drawList || viewport->Size.x <= 1.0f || viewport->Size.y <= 1.0f)
    {
        m_lastRemoteMarkerProbeSummary = "marker_probe_suppressed_viewport";
        return;
    }

    const float viewportX = viewport->Pos.x;
    const float viewportY = viewport->Pos.y;
    const float viewportW = viewport->Size.x;
    const float viewportH = viewport->Size.y;
    const float dpiScale = std::clamp(viewportH / 1080.0f, 0.75f, 1.75f);
    const float dtSeconds = gEnv->pTimer
        ? std::clamp(gEnv->pTimer->GetRealFrameTime(), 0.0f, 0.1f)
        : 0.016f;

    const CCamera& camera = gEnv->pSystem->GetViewCamera();
    const Vec3 camPos = camera.GetPosition();
    const Matrix34& camMatrix = camera.GetMatrix();
    const Vec3 camRight = camMatrix.GetColumn0().GetNormalizedSafe(Vec3(1.0f, 0.0f, 0.0f));
    const Vec3 camForward = camMatrix.GetColumn1().GetNormalizedSafe(Vec3(0.0f, 1.0f, 0.0f));
    const Vec3 camUp = camMatrix.GetColumn2().GetNormalizedSafe(Vec3(0.0f, 0.0f, 1.0f));

    IPhysicalEntity* localPlayerPhys = nullptr;
    if (localPlayerEntity)
    {
        CoopRuntimeGuards::TryGuardedCall(
            "marker local player physics",
            [localPlayerEntity]() { return localPlayerEntity->GetPhysics(); },
            localPlayerPhys,
            nullptr);
    }

    struct MarkerCandidate
    {
        RemotePeerSession* peer = nullptr;
        uint64_t accountToken = 0;
        std::string name;
        float distance = 0.0f;
        float alpha = 0.0f;
        bool unoccluded = false;
        bool downed = false;
        bool isPrimary = false;
        bool vitalsValid = false;
        float health = 0.0f;
        float maxHealth = 0.0f;
        float armor = 0.0f;
        float maxArmor = 0.0f;
        bool armorVisible = false;
        float psi = 0.0f;
        float maxPsi = 0.0f;
        bool psiVisible = false;
        CoopRemoteMarkerPolicy::RemoteBillboardScreenRect rect;
    };

    std::vector<MarkerCandidate> candidates;
    candidates.reserve(m_remotePeers.size() + 1);
    uint32_t sameLevelPeerCount = 0;
    std::ostringstream probePeers;

    auto processPeer = [&](RemotePeerSession* peer, uint64_t token, EntityId proxyId, const std::string& fallbackName, bool isPrimary)
    {
        if (peer)
        {
            peer->nameplateLastDrawn = false;
            peer->nameplateLastInFront = false;
            peer->nameplateLastOccluded = false;
            peer->nameplateLastDistance = 0.0f;
            peer->nameplateLastRectLeft = 0.0f;
            peer->nameplateLastRectTop = 0.0f;
            peer->nameplateLastRectRight = 0.0f;
            peer->nameplateLastRectBottom = 0.0f;
        }

        if (peer && !IsKnownSameLevel(m_localLevelName, peer->levelName))
            return;

        if (proxyId == INVALID_ENTITYID && isPrimary)
            proxyId = m_proxyEntityId;
        if (proxyId == INVALID_ENTITYID)
            return;

        IEntity* proxyEntity = gEnv->pEntitySystem->GetEntity(proxyId);
        if (!proxyEntity || proxyEntity == localPlayerEntity)
            return;

        ++sameLevelPeerCount;

        const uint32_t poseFlags = peer ? peer->lastPoseFlags : 0u;
        const bool peerDowned =
            (peer && peer->downed) ||
            (poseFlags & CoopProtocol::kPlayerPoseFlagDowned) != 0 ||
            (isPrimary && m_remotePlayerDowned);
        const bool peerCrawl = (poseFlags & CoopProtocol::kPlayerPoseFlagCrawl) != 0;
        const bool peerCrouch =
            (poseFlags & CoopProtocol::kPlayerPoseStanceMask) == static_cast<uint32_t>(EStance::STANCE_CROUCH);
        const bool peerZeroG = (poseFlags & CoopProtocol::kPlayerPoseFlagZeroG) != 0;

        const Vec3 proxyPos = proxyEntity->GetWorldPos();
        const Vec3 entityUp = peerZeroG
            ? proxyEntity->GetWorldRotation().GetColumn2().GetNormalizedSafe(Vec3(0.0f, 0.0f, 1.0f))
            : Vec3(0.0f, 0.0f, 1.0f);
        const float heightOffset = CoopRemoteMarkerPolicy::ResolveRemoteBillboardHeightMeters(
            peerDowned,
            peerCrawl,
            peerCrouch);
        const Vec3 anchorWorld = proxyPos + entityUp * heightOffset;
        const Vec3 headWorld = proxyPos + entityUp * std::max(0.45f, heightOffset - 0.34f);

        const Vec3 toAnchor = anchorWorld - camPos;
        const float distance = toAnchor.GetLength();
        const float forwardDot = toAnchor.Dot(camForward);
        if (peer)
            peer->nameplateLastDistance = distance;

        const std::string displayName = (!fallbackName.empty() ? fallbackName : (peer && !peer->username.empty() ? peer->username : std::string("Player")));

        auto decayAlpha = [&]()
        {
            if (peer)
                peer->nameplateAlpha = CoopRemoteMarkerPolicy::StepRemoteBillboardAlpha(peer->nameplateAlpha, 0.0f, dtSeconds);
        };

        auto appendProbe = [&](bool drawn, bool inFront, bool occluded, float alpha, float hp, float maxHp, float arm, float ps, const CoopRemoteMarkerPolicy::RemoteBillboardScreenRect* r)
        {
            probePeers << " | peer=" << displayName
                << " drawn=" << (drawn ? 1 : 0)
                << " inFront=" << (inFront ? 1 : 0)
                << " occluded=" << (occluded ? 1 : 0)
                << " alpha=" << std::fixed << std::setprecision(2) << alpha
                << " dist=" << std::setprecision(2) << distance
                << " hp=" << static_cast<int>(hp + 0.5f) << "/" << static_cast<int>(maxHp + 0.5f)
                << " armor=" << static_cast<int>(arm + 0.5f)
                << " psi=" << static_cast<int>(ps + 0.5f)
                << " downed=" << (peerDowned ? 1 : 0);
            if (r && r->valid)
            {
                probePeers << " rect=" << static_cast<int>(r->left) << "," << static_cast<int>(r->top)
                    << "," << static_cast<int>(r->right) << "," << static_cast<int>(r->bottom);
            }
        };

        if (distance < 0.35f || forwardDot <= 0.15f)
        {
            decayAlpha();
            appendProbe(false, false, false, peer ? peer->nameplateAlpha : 0.0f,
                peer ? peer->health : 0.0f, peer ? peer->maxHealth : 0.0f,
                peer ? peer->armor : 0.0f, peer ? peer->psi : 0.0f, nullptr);
            return;
        }
        if (peer)
            peer->nameplateLastInFront = true;

        float halfW = 0.0f;
        float halfH = 0.0f;
        float distAlpha = 0.0f;
        CoopRemoteMarkerPolicy::ComputeRemoteBillboardWorldHalfExtents(distance, peerDowned, halfW, halfH, distAlpha);

        const Vec3 billboardRight = camRight;
        const Vec3 billboardUp = peerZeroG
            ? camUp
            : (Vec3(0.0f, 0.0f, 1.0f) - camForward * camForward.z).GetNormalizedSafe(camUp);

        const Vec3 tl3D = anchorWorld - billboardRight * halfW + billboardUp * halfH;
        const Vec3 tr3D = anchorWorld + billboardRight * halfW + billboardUp * halfH;
        const Vec3 br3D = anchorWorld + billboardRight * halfW - billboardUp * halfH;
        const Vec3 bl3D = anchorWorld - billboardRight * halfW - billboardUp * halfH;

        auto projectCorner = [&](const Vec3& worldPos, float& outX, float& outY) -> bool
        {
            float sx = 0.0f;
            float sy = 0.0f;
            float sz = 0.0f;
            if (!gEnv->pRenderer->ProjectToScreen(worldPos.x, worldPos.y, worldPos.z, &sx, &sy, &sz))
                return false;
            if (!std::isfinite(sz) || sz < 0.0f || sz > 1.0f)
                return false;
            return CoopRemoteMarkerPolicy::ProjectScreenPercentToViewport(
                sx, sy, viewportX, viewportY, viewportW, viewportH, outX, outY);
        };

        float tlX = 0.0f, tlY = 0.0f, trX = 0.0f, trY = 0.0f, brX = 0.0f, brY = 0.0f, blX = 0.0f, blY = 0.0f;
        const bool projectedAll =
            projectCorner(tl3D, tlX, tlY) &&
            projectCorner(tr3D, trX, trY) &&
            projectCorner(br3D, brX, brY) &&
            projectCorner(bl3D, blX, blY);
        if (!projectedAll)
        {
            decayAlpha();
            appendProbe(false, false, false, peer ? peer->nameplateAlpha : 0.0f,
                peer ? peer->health : 0.0f, peer ? peer->maxHealth : 0.0f,
                peer ? peer->armor : 0.0f, peer ? peer->psi : 0.0f, nullptr);
            return;
        }

        const CoopRemoteMarkerPolicy::RemoteBillboardScreenRect rect =
            CoopRemoteMarkerPolicy::BuildRemoteBillboardScreenRect(
                tlX, tlY, trX, trY, brX, brY, blX, blY,
                viewportX, viewportY, viewportW, viewportH,
                dpiScale, distAlpha);
        if (!rect.valid)
        {
            decayAlpha();
            appendProbe(false, true, false, peer ? peer->nameplateAlpha : 0.0f,
                peer ? peer->health : 0.0f, peer ? peer->maxHealth : 0.0f,
                peer ? peer->armor : 0.0f, peer ? peer->psi : 0.0f, &rect);
            return;
        }

        IPhysicalEntity* proxyPhys = nullptr;
        CoopRuntimeGuards::TryGuardedCall(
            "marker proxy physics",
            [proxyEntity]() { return proxyEntity->GetPhysics(); },
            proxyPhys,
            nullptr);

        IPhysicalEntity* skipEnts[2] = {};
        int skipCount = 0;
        if (localPlayerPhys)
            skipEnts[skipCount++] = localPlayerPhys;
        if (proxyPhys && proxyPhys != localPlayerPhys)
            skipEnts[skipCount++] = proxyPhys;

        auto isWorldPointVisible = [&](const Vec3& targetPoint) -> bool
        {
            if (!gEnv->pPhysicalWorld)
                return true;
            const Vec3 rayDir = targetPoint - camPos;
            const float rayLen = rayDir.GetLength();
            if (rayLen <= 0.25f)
                return true;

            ray_hit hit = {};
            int hitCount = 0;
            const bool rayOk = CoopRuntimeGuards::TryGuardedCall(
                "marker occlusion raycast",
                [&]() -> int
                {
                    return gEnv->pPhysicalWorld->RayWorldIntersection(
                        camPos,
                        rayDir,
                        ent_static | ent_terrain | ent_rigid | ent_sleeping_rigid,
                        rwi_pierceability(1) | rwi_ignore_noncolliding,
                        &hit,
                        1,
                        skipCount > 0 ? skipEnts : nullptr,
                        skipCount,
                        nullptr,
                        0,
                        "CoopRemoteMarkerOcclusion");
                },
                hitCount,
                nullptr);
            if (!rayOk || hitCount <= 0)
                return true;
            if (proxyPhys && hit.pCollider == proxyPhys)
                return true;
            return hit.dist >= (rayLen - 0.18f);
        };

        const bool centerVis = isWorldPointVisible(anchorWorld);
        const bool headVis = isWorldPointVisible(headWorld);
        const bool leftVis = isWorldPointVisible(anchorWorld - billboardRight * (halfW * 0.55f));
        const bool rightVis = isWorldPointVisible(anchorWorld + billboardRight * (halfW * 0.55f));
        const bool unoccluded = CoopRemoteMarkerPolicy::EvaluateRemoteBillboardVisibility(
            centerVis, headVis, leftVis, rightVis);

        if (peer)
            peer->nameplateLastOccluded = !unoccluded;
        if (!unoccluded)
            ++m_lastRemoteMarkerOccludedCount;

        const float targetAlpha = unoccluded
            ? distAlpha
            : (peerDowned ? 0.72f : 0.0f);
        float alpha = targetAlpha;
        if (peer)
        {
            peer->nameplateAlpha = CoopRemoteMarkerPolicy::StepRemoteBillboardAlpha(
                peer->nameplateAlpha,
                targetAlpha,
                dtSeconds);
            alpha = peer->nameplateAlpha;
        }

        const bool hasVitals = peer && peer->vitalsValid;
        const float hp = hasVitals ? peer->health : (isPrimary && m_proxyHealthAvailable ? m_lastProxyHealth : 100.0f);
        const float maxHp = hasVitals ? peer->maxHealth : (isPrimary && m_proxyHealthAvailable ? m_lastProxyMaxHealth : 100.0f);
        const float arm = hasVitals ? peer->armor : 0.0f;
        const float maxArm = hasVitals ? peer->maxArmor : 0.0f;
        const bool armVis = hasVitals && peer->armorVisible;
        const float ps = hasVitals ? peer->psi : 0.0f;
        const float maxPs = hasVitals ? peer->maxPsi : 0.0f;
        const bool psVis = hasVitals && peer->psiVisible;

        const bool willDraw = alpha > 0.02f && rect.valid;
        if (willDraw)
        {
            MarkerCandidate c;
            c.peer = peer;
            c.accountToken = token;
            c.name = displayName;
            c.distance = distance;
            c.alpha = alpha;
            c.unoccluded = unoccluded;
            c.downed = peerDowned;
            c.isPrimary = isPrimary;
            c.vitalsValid = hasVitals;
            c.health = hp;
            c.maxHealth = maxHp;
            c.armor = arm;
            c.maxArmor = maxArm;
            c.armorVisible = armVis;
            c.psi = ps;
            c.maxPsi = maxPs;
            c.psiVisible = psVis;
            c.rect = rect;
            candidates.push_back(std::move(c));
        }

        appendProbe(willDraw, true, !unoccluded, alpha, hp, maxHp, arm, ps, &rect);
    };

    if (!m_remotePeers.empty())
    {
        for (auto& entry : m_remotePeers)
        {
            const bool isPrimary = entry.first == m_primaryRemotePeerToken;
            const std::string name = !entry.second.username.empty()
                ? entry.second.username
                : (isPrimary ? GetRemoteUsernameOrFallback() : std::string("Player"));
            processPeer(&entry.second, entry.first, entry.second.proxyEntityId, name, isPrimary);
        }
    }
    else if (IEntity* proxyEntity = GetProxyEntity())
    {
        processPeer(nullptr, 0, proxyEntity->GetId(), GetRemoteUsernameOrFallback(), true);
    }

    // Sort back-to-front so closer 3D billboards layer cleanly over farther ones.
    std::sort(candidates.begin(), candidates.end(), [](const MarkerCandidate& a, const MarkerCandidate& b)
    {
        return a.distance > b.distance;
    });

    ImFont* font = ImGui::GetFont();
    const float baseFontSize = std::max(1.0f, ImGui::GetFontSize());

    auto makeCol = [](int r, int g, int b, float a) -> ImU32
    {
        const int ia = std::clamp(static_cast<int>(a * 255.0f + 0.5f), 0, 255);
        return IM_COL32(r, g, b, ia);
    };

    for (const MarkerCandidate& c : candidates)
    {
        const float a = c.alpha;
        const bool showShield = CoopRemoteMarkerPolicy::ShouldShowShieldBar(c.vitalsValid, c.armorVisible, c.maxArmor);
        const bool showPsi = CoopRemoteMarkerPolicy::ShouldShowPsiBar(c.vitalsValid, c.psiVisible, c.maxPsi);
        const float healthRatio = c.maxHealth > 0.0f
            ? CoopRemoteMarkerPolicy::ComputeVitalRatio(c.health, c.maxHealth)
            : 1.0f;
        const float armorRatio = showShield
            ? CoopRemoteMarkerPolicy::ComputeVitalRatio(c.armor, c.maxArmor)
            : 0.0f;
        const float psiRatio = showPsi
            ? CoopRemoteMarkerPolicy::ComputeVitalRatio(c.psi, c.maxPsi)
            : 0.0f;
        const bool lowHp = CoopRemoteMarkerPolicy::IsLowHealthRatio(healthRatio, c.downed);

        const int distMetersInt = std::max(0, static_cast<int>(c.distance + 0.5f));
        const std::string distText = std::to_string(distMetersInt) + "m";

        if (!c.unoccluded && c.downed)
        {
            // Minimal amber rescue badge when a downed teammate is behind a wall.
            const std::string badgeText = "[DOWNED] " + c.name + "  " + distText;
            const float fontSize = std::clamp(13.5f * dpiScale, 11.5f, 18.0f);
            const float textScale = fontSize / baseFontSize;
            const ImVec2 textSize = font
                ? font->CalcTextSizeA(fontSize, FLT_MAX, 0.0f, badgeText.c_str())
                : ImVec2(ImGui::CalcTextSize(badgeText.c_str()).x * textScale, fontSize);
            const float padX = 8.0f * dpiScale;
            const float padY = 4.0f * dpiScale;
            const float cx = (c.rect.left + c.rect.right) * 0.5f;
            const float cy = (c.rect.top + c.rect.bottom) * 0.5f;
            const ImVec2 bMin(cx - textSize.x * 0.5f - padX, cy - textSize.y * 0.5f - padY);
            const ImVec2 bMax(cx + textSize.x * 0.5f + padX, cy + textSize.y * 0.5f + padY);
            drawList->AddRectFilled(bMin, bMax, makeCol(18, 15, 11, 0.78f * a), 2.0f);
            drawList->AddRect(bMin, bMax, makeCol(242, 184, 75, 0.85f * a), 2.0f, 0, 1.25f);
            drawList->AddRectFilled(bMin, ImVec2(bMin.x + 2.5f * dpiScale, bMax.y), makeCol(242, 184, 75, 0.95f * a), 0.0f);
            const ImVec2 textPos(bMin.x + padX, bMin.y + padY);
            drawList->AddText(font, fontSize, ImVec2(textPos.x + 1.0f, textPos.y + 1.0f), makeCol(0, 0, 0, 0.70f * a), badgeText.c_str());
            drawList->AddText(font, fontSize, textPos, makeCol(255, 224, 150, 0.96f * a), badgeText.c_str());
            if (c.peer)
            {
                c.peer->nameplateLastDrawn = true;
                c.peer->nameplateLastRectLeft = bMin.x;
                c.peer->nameplateLastRectTop = bMin.y;
                c.peer->nameplateLastRectRight = bMax.x;
                c.peer->nameplateLastRectBottom = bMax.y;
            }
            ++m_lastRemoteMarkerDrawnCount;
            continue;
        }

        const float padX = std::clamp(c.rect.width * 0.055f, 6.0f * dpiScale, 11.0f * dpiScale);
        const float padY = std::clamp(c.rect.height * 0.09f, 4.0f * dpiScale, 8.0f * dpiScale);
        const float fontSize = c.rect.fontSize;
        const float barGap = std::max(2.0f, 2.5f * dpiScale);
        const float hpBarH = std::max(4.0f, 5.0f * dpiScale);
        const float subBarH = std::max(3.0f, 3.5f * dpiScale);
        const float nameRowH = fontSize + 2.0f * dpiScale;
        const float dividerGap = 3.0f * dpiScale;
        const bool showDownedFooter = c.downed && c.isPrimary;
        const float footerH = showDownedFooter ? (fontSize * 0.85f + 4.0f * dpiScale) : 0.0f;

        float totalContentH = nameRowH + dividerGap + 1.0f + dividerGap + hpBarH;
        if (showShield)
            totalContentH += barGap + subBarH;
        if (showPsi)
            totalContentH += barGap + subBarH;
        if (showDownedFooter)
            totalContentH += barGap + footerH;

        const float cardH = totalContentH + padY * 2.0f;
        const float cardW = c.rect.width;
        const float centerX = (c.rect.left + c.rect.right) * 0.5f;
        const float cardLeft = centerX - cardW * 0.5f;
        const float cardBottom = c.rect.bottom;
        const float cardTop = cardBottom - cardH;
        const float cardRight = cardLeft + cardW;

        const ImVec2 qMin(cardLeft, cardTop);
        const ImVec2 qMax(cardRight, cardBottom);

        // Dark obsidian Prey HUD backing + subtle crisp teal/amber border + vertical accent strip.
        drawList->AddRectFilled(qMin, qMax, makeCol(11, 18, 23, 0.74f * a), 2.0f);
        const ImU32 borderCol = lowHp
            ? makeCol(242, 184, 75, 0.72f * a)
            : makeCol(103, 179, 183, 0.50f * a);
        const ImU32 accentCol = c.downed
            ? makeCol(242, 184, 75, 0.95f * a)
            : (lowHp ? makeCol(232, 90, 79, 0.95f * a) : makeCol(103, 179, 183, 0.92f * a));
        drawList->AddRect(qMin, qMax, borderCol, 2.0f, 0, 1.0f);
        drawList->AddRectFilled(qMin, ImVec2(qMin.x + std::max(2.0f, 2.5f * dpiScale), qMax.y), accentCol, 0.0f);

        // Subtle bottom-center pointer triangle anchoring billboard to player's head.
        const float ptrHalfW = std::clamp(5.0f * dpiScale, 3.5f, 7.0f);
        const float ptrH = std::clamp(5.5f * dpiScale, 4.0f, 8.0f);
        drawList->AddTriangleFilled(
            ImVec2(centerX - ptrHalfW, cardBottom),
            ImVec2(centerX + ptrHalfW, cardBottom),
            ImVec2(centerX, cardBottom + ptrH),
            makeCol(11, 18, 23, 0.78f * a));

        const float innerLeft = cardLeft + padX + 2.0f * dpiScale;
        const float innerRight = cardRight - padX;
        const float innerWidth = std::max(10.0f, innerRight - innerLeft);
        float cursorY = cardTop + padY;

        // Top row: username (left) + distance (right)
        const ImVec2 distSize = font
            ? font->CalcTextSizeA(fontSize * 0.86f, FLT_MAX, 0.0f, distText.c_str())
            : ImVec2(ImGui::CalcTextSize(distText.c_str()).x * ((fontSize * 0.86f) / baseFontSize), fontSize * 0.86f);
        const float nameMaxW = std::max(16.0f, innerWidth - distSize.x - 6.0f * dpiScale);
        std::string drawName = c.name;
        if (font && drawName.size() > 2)
        {
            ImVec2 nameSize = font->CalcTextSizeA(fontSize, FLT_MAX, 0.0f, drawName.c_str());
            while (nameSize.x > nameMaxW && drawName.size() > 3)
            {
                drawName.pop_back();
                nameSize = font->CalcTextSizeA(fontSize, FLT_MAX, 0.0f, (drawName + "..").c_str());
            }
            if (drawName.size() < c.name.size())
                drawName += "..";
        }
        drawList->AddText(font, fontSize, ImVec2(innerLeft + 1.0f, cursorY + 1.0f), makeCol(0, 0, 0, 0.75f * a), drawName.c_str());
        drawList->AddText(font, fontSize, ImVec2(innerLeft, cursorY), makeCol(240, 246, 250, 0.96f * a), drawName.c_str());

        const ImVec2 distPos(innerRight - distSize.x, cursorY + (fontSize - fontSize * 0.86f) * 0.5f);
        drawList->AddText(font, fontSize * 0.86f, ImVec2(distPos.x + 1.0f, distPos.y + 1.0f), makeCol(0, 0, 0, 0.70f * a), distText.c_str());
        drawList->AddText(font, fontSize * 0.86f, distPos, makeCol(164, 200, 208, 0.88f * a), distText.c_str());
        cursorY += nameRowH + dividerGap;

        // Crisp 1px Prey teal divider.
        drawList->AddLine(
            ImVec2(innerLeft, cursorY),
            ImVec2(innerRight, cursorY),
            makeCol(103, 179, 183, 0.35f * a),
            1.0f);
        cursorY += 1.0f + dividerGap;

        auto drawBar = [&](float y, float height, float ratio, ImU32 fillCol)
        {
            const ImVec2 bMin(innerLeft, y);
            const ImVec2 bMax(innerRight, y + height);
            drawList->AddRectFilled(bMin, bMax, makeCol(255, 255, 255, 0.14f * a), 0.0f);
            if (ratio > 0.001f)
            {
                const float fillW = std::max(1.0f, innerWidth * std::clamp(ratio, 0.0f, 1.0f));
                drawList->AddRectFilled(bMin, ImVec2(innerLeft + fillW, y + height), fillCol, 0.0f);
            }
        };

        // Health bar (crisp white, coral-red when low, amber when downed).
        const ImU32 hpCol = c.downed
            ? makeCol(242, 184, 75, 0.94f * a)
            : (lowHp ? makeCol(232, 90, 79, 0.94f * a) : makeCol(242, 247, 250, 0.94f * a));
        drawBar(cursorY, hpBarH, healthRatio, hpCol);
        cursorY += hpBarH;

        // Shield / Suit Integrity bar (Prey cyan).
        if (showShield)
        {
            cursorY += barGap;
            drawBar(cursorY, subBarH, armorRatio, makeCol(88, 196, 224, 0.92f * a));
            cursorY += subBarH;
        }

        // Psi bar (Prey indigo-violet).
        if (showPsi)
        {
            cursorY += barGap;
            drawBar(cursorY, subBarH, psiRatio, makeCol(154, 140, 255, 0.92f * a));
            cursorY += subBarH;
        }

        // Optional downed / revive prompt footer for primary downed peer.
        if (showDownedFooter)
        {
            cursorY += barGap;
            std::string footerText = "DOWNED";
            if (m_remoteRevivePromptActive)
            {
                const int pct = static_cast<int>(m_remoteReviveHoldProgress * 100.0f + 0.5f);
                footerText = "[F] REVIVE " + std::to_string(pct) + "%";
            }
            else if (m_remoteReviveDistance > 0.0f && m_remoteReviveDistance <= kRemoteReviveDistanceMeters + 1.5f)
            {
                footerText = "[F] REVIVE";
            }
            drawList->AddText(font, fontSize * 0.80f, ImVec2(innerLeft + 1.0f, cursorY + 1.0f), makeCol(0, 0, 0, 0.72f * a), footerText.c_str());
            drawList->AddText(font, fontSize * 0.80f, ImVec2(innerLeft, cursorY), makeCol(255, 214, 128, 0.95f * a), footerText.c_str());
            if (m_remoteRevivePromptActive)
            {
                drawBar(cursorY + fontSize * 0.82f + 1.5f, std::max(2.5f, 3.0f * dpiScale), m_remoteReviveHoldProgress, makeCol(242, 184, 75, 0.95f * a));
            }
        }

        if (c.peer)
        {
            c.peer->nameplateLastDrawn = true;
            c.peer->nameplateLastRectLeft = cardLeft;
            c.peer->nameplateLastRectTop = cardTop;
            c.peer->nameplateLastRectRight = cardRight;
            c.peer->nameplateLastRectBottom = cardBottom;
        }
        ++m_lastRemoteMarkerDrawnCount;
    }

    std::ostringstream summary;
    summary << "marker_probe_peers=" << sameLevelPeerCount
            << "_drawn=" << m_lastRemoteMarkerDrawnCount
            << "_occluded=" << m_lastRemoteMarkerOccludedCount
            << probePeers.str();
    m_lastRemoteMarkerProbeSummary = summary.str();
}

void ModMain::DrawCoopHudOverlayPreRender()
{
    const float now = GetHudNowSeconds();
    if (m_hasQueuedHudFeedback)
    {
        m_nullUi.ShowNotice(
            NullUiNoticeSlot::System,
            NullUiLayer::PreyHud,
            m_queuedHudFeedbackMessage,
            now,
            m_queuedHudFeedbackDuration);
        m_hasQueuedHudFeedback = false;
        m_queuedHudFeedbackMessage.clear();
    }

    DrawPeerTimeoutHudOverlay();
    m_nullUi.DrawPreyHud(now);
}

void ModMain::DrawPeerTimeoutHudOverlay()
{
    if (!m_peerTimeoutWarningActive || m_networkMode != CoopNetworkMode::Client)
    {
        m_lastPeerThrottleHudOverlayLogTime = -1000.0f;
        m_lastPeerTimeoutHudOverlayLogTime = -1000.0f;
        m_nullUi.ClearNotice(NullUiNoticeSlot::Timeout);
        return;
    }

    const float now = GetHudNowSeconds();
    if (now - m_lastPeerTimeoutHudOverlayLogTime < kTimeoutFeedbackRefreshSeconds)
        return;

    m_lastPeerTimeoutHudOverlayLogTime = now;
    const float elapsed = m_peerTimeoutWarningStartTime >= 0.0f ? std::max(0.0f, now - m_peerTimeoutWarningStartTime) : 0.0f;
    const int remaining = std::max(0, static_cast<int>(std::ceil(kPeerTimeoutCountdownSeconds - elapsed)));
    const std::string text = "(SERVER TIMEOUT) Disconnecting in " + std::to_string(remaining);
    m_nullUi.ShowNotice(NullUiNoticeSlot::Timeout, NullUiLayer::PreyHud, text, now, kTimeoutFeedbackDurationSeconds);
}

bool ModMain::ShouldBlockJoinInput() const
{
    if (m_networkMode != CoopNetworkMode::Client)
        return false;

    if (m_peerTimeoutWarningActive)
        return false;

    if (IsClientWaitingInHostMainMenuLobby())
        return false;

    const bool nativeLoadScreenActive =
        m_saveLoadGuardActive &&
        !m_waitingForPostLoadContinue;
    const bool awaitingInitialHostState =
        m_hasRemoteSession &&
        m_clientAwaitingHostPlayerState &&
        !m_sessionGameplayReady &&
        !m_waitingForPostLoadContinue &&
        !m_saveLoadGuardActive;

    return m_saveTransferReceiving ||
        m_saveTransferSnapshotPending ||
        nativeLoadScreenActive ||
        m_pendingHostWorldLoadAfterPlayerState ||
        awaitingInitialHostState ||
        (m_pendingReceivedPlayerStateApply && !m_waitingForPostLoadContinue) ||
        (m_playerStateTransferReceiving &&
            (m_playerStateTransferFlags & CoopProtocol::kPlayerStateTransferFlagHostAuthoritative) != 0);
}

void ModMain::ApplyJoinInputBlock(const char* reason)
{
    (void)reason;
    if ((!ShouldBlockJoinInput() && !m_showMultiplayerUi) || !ArkPlayer::GetInstancePtr())
    {
        ReleaseJoinInputBlock("join block inactive");
        return;
    }

    try
    {
        ArkPlayerInput& input = ArkPlayer::GetInstance().m_input;
        input.ClearMovement();
        input.m_bSprint = false;
        input.m_bUseHeld = false;
        input.m_bTriggeredUse = false;
        input.m_bTriggeredHoldUse = false;
        input.m_bTriggeredSpecialUse = false;
        input.m_bZeroGBraking = false;
        input.m_bSprintInhibited = true;
        input.m_bJumpInhibited = true;
        m_joinInputBlocked = true;
    }
    catch (...)
    {
        m_joinInputBlocked = false;
        m_networkStatus = "join input block threw";
        CoopRuntimeLog::Write(m_networkStatus);
    }
}

void ModMain::ReleaseJoinInputBlock(const char* reason)
{
    if (!m_joinInputBlocked)
        return;

    m_joinInputBlocked = false;
    if (!ArkPlayer::GetInstancePtr())
        return;

    try
    {
        ArkPlayerInput& input = ArkPlayer::GetInstance().m_input;
        input.m_bSprintInhibited = false;
        input.m_bJumpInhibited = false;
        input.ClearMovement();

        const std::string_view releaseReason = reason ? std::string_view(reason) : std::string_view();
        const bool chairloaderMenuClosed =
            releaseReason == "Chairloader menu closed" ||
            releaseReason == "multiplayer menu closed";
        if (chairloaderMenuClosed)
        {
            if (g_pGame && g_pGame->m_pActiveUserManager)
            {
                ArkActiveUserManagerBase* activeUserManager = g_pGame->m_pActiveUserManager.get();
                if (activeUserManager->m_bListening)
                    activeUserManager->SetListening(false);
            }
            if (gEnv && gEnv->pGame && gEnv->pGame->GetIGameFramework())
                gEnv->pGame->GetIGameFramework()->PauseGame(false, true, 0, false);
            if (gEnv && gEnv->pGame)
                gEnv->pGame->RequestPause(false);

            auto& modeStack = input.m_modeStack;
            modeStack.erase(
                std::remove_if(
                    modeStack.begin(),
                    modeStack.end(),
                    [](const ArkPlayerInput::ModeAndHandle& mode)
                    {
                        return mode.m_mode == ArkPlayerInput::Mode::menu;
                    }),
                modeStack.end());
            if (modeStack.empty())
                input.EnableInputMode(ArkPlayerInput::Mode::player);
            input.EnableActionMapForMode(ArkPlayerInput::Mode::player, true);
            input.EnablePlayerInputMode(true);
            CoopRuntimeLog::Write("restored gameplay input after " + std::string(releaseReason));
        }
    }
    catch (...)
    {
        m_networkStatus = "join input release threw";
        CoopRuntimeLog::Write(m_networkStatus);
    }
}

void ModMain::TickJoinOverlay(float frameTime)
{
    (void)frameTime;

    const float now = GetHudNowSeconds();
    const bool shouldShow = ShouldBlockJoinInput();
    uint32_t progressBytes = 0;
    if (m_saveTransferReceiving)
    {
        progressBytes = ClampTransferBytes(
            m_saveTransferReceivedChunks,
            m_saveTransferTotalBytes,
            static_cast<uint32_t>(CoopProtocol::kSaveTransferDataSize));
    }
    else if (m_playerStateTransferReceiving)
    {
        progressBytes = ClampTransferBytes(
            m_playerStateTransferReceivedChunks,
            m_playerStateTransferTotalBytes,
            static_cast<uint32_t>(CoopProtocol::kPlayerStateTransferDataSize));
    }

    if (!shouldShow)
    {
        if (m_joinOverlayActive)
        {
            m_joinOverlayActive = false;
            m_joinOverlayStartTime = -1.0f;
            m_joinOverlayLastProgressTime = -1.0f;
            m_joinOverlayLastProgressBytes = 0;
        }
        ReleaseJoinInputBlock("join overlay inactive");
        return;
    }

    if (!m_joinOverlayActive)
    {
        m_joinOverlayActive = true;
        m_joinOverlayStartTime = now;
        m_joinOverlayLastProgressTime = now;
        m_joinOverlayLastProgressBytes = progressBytes;
        if (m_showMultiplayerUi)
            CloseMultiplayerUi("joining host world");
    }

    if (progressBytes != m_joinOverlayLastProgressBytes)
    {
        m_joinOverlayLastProgressBytes = progressBytes;
        m_joinOverlayLastProgressTime = now;
    }

    const float activeSeconds = m_joinOverlayStartTime >= 0.0f ? now - m_joinOverlayStartTime : 0.0f;
    const float progressAge = m_joinOverlayLastProgressTime >= 0.0f ? now - m_joinOverlayLastProgressTime : 0.0f;
    if (activeSeconds > kJoinOverlayMaxSeconds ||
        (m_saveTransferReceiving && progressBytes > 0 && progressAge > kJoinOverlayNoProgressFallbackSeconds))
    {
        m_joinOverlayActive = false;
        ReleaseJoinInputBlock("join overlay fallback timeout");
        m_lastSaveTransferEvent = "join overlay fallback timeout";
        CoopRuntimeLog::Write(m_lastSaveTransferEvent);
        DisconnectRemotePeer("join timed out");
        return;
    }

    ApplyJoinInputBlock("join overlay");
}

void ModMain::ClearJoinOverlayState(const char* reason)
{
    m_joinOverlayActive = false;
    m_joinOverlayStartTime = -1.0f;
    m_joinOverlayLastProgressTime = -1.0f;
    m_joinOverlayLastProgressBytes = 0;
    m_joinOverlayStageOverride.clear();
    m_nullUi.ClearNotice(NullUiNoticeSlot::System);
    ReleaseJoinInputBlock(reason ? reason : "join complete");
}

void ModMain::DrawJoinOverlayImGui(float nowSeconds)
{
    (void)nowSeconds;
    if (!m_joinOverlayActive || !ImGui::GetCurrentContext())
        return;

    ImGuiViewport* viewport = ImGui::GetMainViewport();
    ImDrawList* drawList = viewport ? ImGui::GetForegroundDrawList(viewport) : nullptr;
    if (!drawList)
        return;

    const ImVec2 pos = viewport->Pos;
    const ImVec2 size = viewport->Size;
    if (size.x <= 1.0f || size.y <= 1.0f)
        return;

    std::string stage = "Preparing host world";
    uint32_t received = 0;
    uint32_t total = 0;
    if (!m_joinOverlayStageOverride.empty())
    {
        stage = m_joinOverlayStageOverride;
        total = 1;
        received = 1;
    }
    else if (m_saveTransferReceiving)
    {
        stage = "Downloading map";
        total = m_saveTransferTotalBytes;
        received = ClampTransferBytes(
            m_saveTransferReceivedChunks,
            total,
            static_cast<uint32_t>(CoopProtocol::kSaveTransferDataSize));
    }
    else if (m_pendingHostWorldLoadAfterPlayerState || (m_saveLoadGuardActive && !m_waitingForPostLoadContinue))
    {
        stage = "Loading host map";
        total = 1;
        received = 1;
    }
    else if (m_pendingReceivedPlayerStateApply)
    {
        stage = "Spawning player";
        total = 1;
        received = 1;
    }
    else if (m_playerStateTransferReceiving)
    {
        stage = "Syncing player state";
        total = m_playerStateTransferTotalBytes;
        received = ClampTransferBytes(
            m_playerStateTransferReceivedChunks,
            total,
            static_cast<uint32_t>(CoopProtocol::kPlayerStateTransferDataSize));
    }
    else if (m_clientAwaitingHostPlayerState)
    {
        stage = "Joining server";
        total = 1;
        received = 1;
    }

    const float progress = total > 0 ?
        std::clamp(static_cast<float>(received) / static_cast<float>(total), 0.0f, 1.0f) :
        0.0f;
    const std::string hostName = GetRemoteUsernameOrFallback();
    const std::string title = "Joining " + (hostName.empty() ? std::string("host") : hostName);
    const std::string detail = stage + " " + std::to_string(received) + " / " + std::to_string(total);

    drawList->AddRectFilled(
        pos,
        ImVec2(pos.x + size.x, pos.y + size.y),
        IM_COL32(0, 0, 0, 168));

    const float panelWidth = std::min(620.0f, std::max(320.0f, size.x - 64.0f));
    const float panelX = pos.x + (size.x - panelWidth) * 0.5f;
    const float panelY = pos.y + size.y * 0.42f;
    const float barHeight = 12.0f;
    const ImVec2 titleSize = ImGui::CalcTextSize(title.c_str());
    const ImVec2 detailSize = ImGui::CalcTextSize(detail.c_str());
    const ImU32 textColor = IM_COL32(236, 244, 255, 255);
    const ImU32 mutedColor = IM_COL32(180, 202, 226, 255);
    const ImU32 trackColor = IM_COL32(38, 55, 72, 235);
    const ImU32 fillColor = IM_COL32(72, 164, 224, 255);

    drawList->AddText(
        nullptr,
        28.0f,
        ImVec2(panelX + (panelWidth - titleSize.x * (28.0f / std::max(1.0f, ImGui::GetFontSize()))) * 0.5f, panelY),
        textColor,
        title.c_str());
    drawList->AddText(
        nullptr,
        18.0f,
        ImVec2(panelX + (panelWidth - detailSize.x * (18.0f / std::max(1.0f, ImGui::GetFontSize()))) * 0.5f, panelY + 42.0f),
        mutedColor,
        detail.c_str());

    const float barY = panelY + 78.0f;
    drawList->AddRectFilled(
        ImVec2(panelX, barY),
        ImVec2(panelX + panelWidth, barY + barHeight),
        trackColor,
        3.0f);
    drawList->AddRectFilled(
        ImVec2(panelX, barY),
        ImVec2(panelX + panelWidth * progress, barY + barHeight),
        fillColor,
        3.0f);
}

void ModMain::DrawDownedHudOverlay()
{
    const bool shouldShow = m_showCoopHudOverlay &&
        m_downedModeEnabled &&
        (m_localPlayerDowned || m_previewCoopHudOverlay);

    if (!shouldShow)
    {
        m_lastDownedHudOverlayLogTime = -1000.0f;
        m_nullUi.ClearNotice(NullUiNoticeSlot::Downed);
        return;
    }

    const float now = GetHudNowSeconds();
    if (now - m_lastDownedHudOverlayLogTime < kDownedFeedbackRefreshSeconds)
        return;

    m_lastDownedHudOverlayLogTime = now;
    std::string message = "COOP DOWNED HUD PREVIEW";
    if (m_teamWipe)
        message = "TEAM WIPE - Waiting for host checkpoint";
    else if (m_localPlayerDowned)
        message = "YOU ARE DOWNED - Find another player to revive you";
    m_nullUi.ShowNotice(NullUiNoticeSlot::Downed, NullUiLayer::PreyHud, message, now, kDownedFeedbackDurationSeconds);
}

void ModMain::ClearDownedHudOverlay()
{
    m_lastDownedHudOverlayLogTime = -1000.0f;
    m_previewCoopHudOverlay = false;
    m_nullUi.ClearNotice(NullUiNoticeSlot::Downed);
}
