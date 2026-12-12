#!/usr/bin/env python3
"""Check lease identity, activity heartbeats, and local trigger routing around native dialogue."""

import os
from pathlib import Path
import shlex
import subprocess
import tempfile


def main():
    src_dir = Path(__file__).resolve().parents[1] / "Src"
    mod_source = (src_dir / "ModMain.cpp").read_text()
    sync_source = (src_dir / "CoopDialogueSync.cpp").read_text()

    def section(source, start, end):
        first = source.index(start)
        return source[first:source.index(end, first)]

    runtime = section(
        mod_source,
        "void ModMain::BindDialogueRuntimeId(",
        "static void ArkSpeakerBase_SetCharacter_CoopHook(",
    )
    trigger = section(
        mod_source,
        "static ArkConversation*\nArkSpeakerBase_TriggerRule_CoopHook(",
        "ArkConversation* ModMain::InvokeOriginalDialogueTrigger(",
    )
    play_response = section(
        mod_source,
        "static bool ArkSpeakerBase_PlayResponse_Hook(",
        "static void ArkConversation_OnComplete_Hook(",
    )
    observe_activity = section(
        sync_source,
        "void ModMain::ObserveLocalDialogueActivity(",
        "void ModMain::OnLocalDialogueCompleted(",
    )

    fixture = r"""
#include <cassert>
#include <cstdint>
#include <cstring>
#include <memory>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>

namespace CoopProtocol
{
constexpr uint16_t kStoryEventDialogueLine = 1;
constexpr uint16_t kStoryEventResponseRuleUsed = 2;
constexpr uint16_t kStoryEventResponseUsed = 3;
struct DialogueLease
{
    uint64_t expectedResponseId = 0;
};
} // namespace CoopProtocol

struct ArkConversation { uint64_t m_conversationId = 0; };
struct ArkResponse { uint64_t m_id = 0; };
struct ArkResponseRule { uint64_t m_id = 0; };
struct ArkResponseQuery {};
struct ArkResponseManager {};

struct ArkSpeakerBase
{
    ArkConversation* m_pCurrentConversation = nullptr;
    const ArkResponse* m_pCurrentResponse = nullptr;
    uint64_t m_conversationId = 0;
};

struct FakeGame
{
    std::unique_ptr<ArkResponseManager> m_pArkResponseManager =
        std::make_unique<ArkResponseManager>();
};
FakeGame s_fakeGame;
FakeGame* g_pGame = &s_fakeGame;

struct ModMain
{
    bool replaying = false;
    uint64_t localAccountToken = 777;
    uint64_t duplicateRule = 0;
    uint64_t seenTrigger = 0, completed = 0;
    uint64_t m_dialogueLeaseDialogueId = 0, m_dialogueLeasePendingId = 0, m_lastActiveStoryConversationId = 0;
    uint64_t m_dialogueLeaseOwnerHash = 0;
    float m_dialogueLeaseSeconds = 0.0f;
    CoopProtocol::DialogueLease m_dialogueLeaseDescriptor{};
    std::unordered_map<uint64_t, uint64_t> m_dialogueStoryIdByRuntimeId;
    std::unordered_set<uint64_t> m_remoteDialogueRuntimeIds, m_remoteDialogueStoryIds;
    std::unordered_set<uint64_t> m_remoteDialogueCompletedDuringReplayIds;
    std::vector<std::pair<uint16_t, uint64_t>> queuedStoryEvents;
    std::vector<std::pair<uint16_t, uint64_t>> usageChanges;

    void BindDialogueRuntimeId(uint64_t runtimeId, uint64_t storyId);
    uint64_t ResolveDialogueStoryId(uint64_t runtimeId) const;
    bool IsRemoteDialogueRuntimeId(uint64_t runtimeId) const;
    void ForgetDialogueRuntimeId(uint64_t runtimeId);
    void ObserveLocalDialogueActivity(uint64_t dialogueId, uint64_t lineId, const char* reason);
    bool IsReplayingRemoteDialogue() const { return replaying; }
    bool IsCookIntroDialogue(uint64_t) const { return false; }
    void OnDeepStorageAlexStarted() { ++alexStarted; }
    int alexStarted = 0;
    uint64_t GetLocalAccountToken() const { return localAccountToken; }
    bool ShouldSuppressRemoteDialogueRetrigger(uint64_t rule) const { return rule == duplicateRule; }
    void RememberDialogueSpeakerForHook(ArkSpeakerBase*, const char*) {}
    void ObserveLocalDialogueTrigger(ArkSpeakerBase*, ArkConversation*, uint64_t rule, bool,
        const char*, ArkResponseQuery*, int, bool, int) { seenTrigger = rule; }
    void OnLocalDialogueCompleted(uint64_t storyId, bool, const char*) { completed = storyId; }
    void QueueLocalStoryEventForHook(uint16_t kind, uint64_t targetId, uint32_t, uint32_t, const char*)
    {
        queuedStoryEvents.emplace_back(kind, targetId);
    }
    void OnLocalStoryResponseUsageChanged(
        ArkResponseManager*,
        uint16_t kind,
        uint64_t id,
        uint16_t,
        bool,
        const char*,
        ArkSpeakerBase* = nullptr,
        int = -1)
    {
        usageChanges.emplace_back(kind, id);
    }
} mod;
ModMain* gMod = &mod;

struct NativeTrigger
{
    ArkConversation* result = nullptr;
    bool completeInline = false;
    int calls = 0;

    ArkConversation* InvokeOrig(ArkSpeakerBase* speaker, uint64_t, bool, const char*,
        ArkResponseQuery*, int, bool, int)
    {
        ++calls;
        speaker->m_pCurrentConversation = completeInline ? nullptr : result;
        return result;
    }
} s_hookArkSpeakerBaseTriggerRule;

struct NativePlayResponse
{
    bool returnValue = true;
    const ArkResponse* nextResponse = nullptr;
    ArkConversation* nextConversation = nullptr;
    uint64_t nextSpeakerConversationId = 0;
    int calls = 0;

    bool InvokeOrig(ArkSpeakerBase* speaker, ArkResponseRule&, ArkConversation*, float, bool, int)
    {
        ++calls;
        if (speaker)
        {
            speaker->m_pCurrentResponse = nextResponse;
            if (nextConversation)
                speaker->m_pCurrentConversation = nextConversation;
            if (nextSpeakerConversationId != 0)
                speaker->m_conversationId = nextSpeakerConversationId;
        }
        return returnValue;
    }
} s_hookArkSpeakerBasePlayResponse;

const char* s_failGuardedLabel = nullptr;

template<typename Callback, typename Value>
bool TryGuardedCall(const char* label, Callback callback, Value& output, std::string* reason)
{
    if (s_failGuardedLabel && label && std::strcmp(label, s_failGuardedLabel) == 0)
    {
        if (reason)
            *reason = "injected_guard_failure";
        return false;
    }
    output = callback();
    return true;
}

template<typename Callback, typename Value>
bool TryGuardedCall(const char* label, Callback callback, Value& output, std::nullptr_t)
{
    return TryGuardedCall(label, callback, output, static_cast<std::string*>(nullptr));
}

bool TryReadStoryResponseUsage(
    ArkResponseManager*, uint16_t, uint64_t, bool& usedOut, void*, const char*, std::string*)
{
    usedOut = false;
    return true;
}

uint16_t BuildStoryResponseUsageFlags(const ArkResponseRule*, const ArkResponse*)
{
    return 1;
}

bool EnvFlagEnabled(const char*) { return false; }
void LogCoop(const std::string&) {}
constexpr uint64_t kDeepStorageLockdownPa = 13680621263392408540ULL;
constexpr uint64_t kDeepStorageLockdownAlex = 13680621263372532993ULL;
bool IsDeepStorageLockdownDialogue(uint64_t ruleId)
{
    return ruleId == kDeepStorageLockdownPa || ruleId == kDeepStorageLockdownAlex;
}
""" + runtime + trigger + play_response + observe_activity + r"""
int main()
{
    // Later rules in the same native conversation still release its original lease.
    mod.BindDialogueRuntimeId(1, 100);
    mod.BindDialogueRuntimeId(1, 101);
    assert(mod.ResolveDialogueStoryId(1) == 100);
    mod.ForgetDialogueRuntimeId(1);
    mod.BindDialogueRuntimeId(1, 101);
    assert(mod.ResolveDialogueStoryId(1) == 101);

    ArkConversation remote{2}, local{3}, zeroRuntime{0};
    ArkSpeakerBase speaker{&remote, nullptr, 0};
    mod.m_remoteDialogueRuntimeIds.insert(2);
    mod.duplicateRule = 200;
    auto triggerRule = [&](uint64_t rule) {
        return ArkSpeakerBase_TriggerRule_CoopHook(&speaker, rule, false, "", nullptr, 0, false, 0);
    };

    assert(triggerRule(200) == &remote && s_hookArkSpeakerBaseTriggerRule.calls == 0);
    s_hookArkSpeakerBaseTriggerRule.result = &remote;
    assert(triggerRule(201) == &remote && mod.seenTrigger == 0);

    // Failed TryGuardedCall reading resultRuntimeId (leaving it 0) must NOT fall through
    // into ObserveLocalDialogueTrigger, even when previousRemoteRuntimeId != 0.
    speaker.m_pCurrentConversation = &remote;
    s_hookArkSpeakerBaseTriggerRule.result = &local;
    s_failGuardedLabel = "dialogue TriggerRule result runtime id";
    mod.seenTrigger = 0;
    mod.completed = 0;
    assert(triggerRule(202) == &local && mod.seenTrigger == 0 && mod.completed == 0);

    // Same guard when previousRemoteRuntimeId == 0.
    speaker.m_pCurrentConversation = nullptr;
    assert(triggerRule(203) == &local && mod.seenTrigger == 0 && mod.completed == 0);
    s_failGuardedLabel = nullptr;

    // A conversation with m_conversationId == 0 must also not enter ObserveLocalDialogueTrigger.
    s_hookArkSpeakerBaseTriggerRule.result = &zeroRuntime;
    assert(triggerRule(204) == &zeroRuntime && mod.seenTrigger == 0);

    // Normal new-conversation startup (previousRemoteRuntimeId == 0, resultRuntimeId != 0)
    // still triggers cleanly.
    speaker.m_pCurrentConversation = nullptr;
    s_hookArkSpeakerBaseTriggerRule.result = &local;
    assert(triggerRule(299) == &local && mod.seenTrigger == 299);
    mod.seenTrigger = 0;

    // A genuinely new local runtime may start while the old remote one is still registered.
    s_hookArkSpeakerBaseTriggerRule.result = &local;
    mod.replaying = true;
    assert(triggerRule(300) == &local && mod.seenTrigger == 0);
    speaker.m_pCurrentConversation = &remote;
    mod.replaying = false;
    assert(triggerRule(300) == &local && mod.seenTrigger == 300);
    assert(mod.IsRemoteDialogueRuntimeId(2));

    mod.BindDialogueRuntimeId(3, 300);
    mod.BindDialogueRuntimeId(3, 301);
    s_hookArkSpeakerBaseTriggerRule.completeInline = true;
    assert(triggerRule(301) == &local && mod.completed == 300);
    assert(mod.m_dialogueStoryIdByRuntimeId.count(3) == 0);
    s_hookArkSpeakerBaseTriggerRule.completeInline = false;

    // Continuation rules in ArkSpeakerBase_PlayResponse_Hook must resolve to the original
    // lease story ID so ObserveLocalDialogueActivity resets the lease timeout and queues the line.
    ArkConversation activeConv{10};
    ArkSpeakerBase activeSpeaker{&activeConv, nullptr, 0};
    ArkResponse initialResp{5001}, contResp{5002}, contResp2{5003};
    ArkResponseRule initialRule{1000}, contRule{1001}, contRule2{1002};

    mod.BindDialogueRuntimeId(10, 1000);
    mod.m_dialogueLeaseDialogueId = 1000;
    mod.m_dialogueLeaseOwnerHash = mod.localAccountToken;
    mod.m_dialogueLeaseSeconds = 18.5f;
    mod.m_lastActiveStoryConversationId = 1000;
    mod.queuedStoryEvents.clear();
    mod.usageChanges.clear();

    // First line uses original lease ruleId.
    s_hookArkSpeakerBasePlayResponse.nextResponse = &initialResp;
    assert(ArkSpeakerBase_PlayResponse_Hook(&activeSpeaker, initialRule, &activeConv, 1.0f, false, -1));
    assert(mod.m_dialogueLeaseSeconds == 0.0f);
    assert(mod.m_lastActiveStoryConversationId == 1000);
    assert(mod.m_dialogueLeaseDescriptor.expectedResponseId == 5001);
    assert(mod.queuedStoryEvents.size() == 1);
    assert(mod.queuedStoryEvents[0].first == CoopProtocol::kStoryEventDialogueLine);
    assert(mod.queuedStoryEvents[0].second == 5001);

    // Continuation line with ruleId (1001) != originalLeaseId (1000) on same runtime (10):
    // must keep lease alive (reset m_dialogueLeaseSeconds to 0), preserve m_lastActiveStoryConversationId,
    // and queue kStoryEventDialogueLine, while still recording per-rule usage for rule 1001.
    mod.m_dialogueLeaseSeconds = 19.25f;
    mod.queuedStoryEvents.clear();
    mod.usageChanges.clear();
    s_hookArkSpeakerBasePlayResponse.nextResponse = &contResp;
    assert(ArkSpeakerBase_PlayResponse_Hook(&activeSpeaker, contRule, &activeConv, 20.25f, false, -1));
    assert(mod.ResolveDialogueStoryId(10) == 1000);
    assert(mod.m_lastActiveStoryConversationId == 1000);
    assert(mod.m_dialogueLeaseSeconds == 0.0f);
    assert(mod.m_dialogueLeaseDescriptor.expectedResponseId == 5002);
    assert(mod.queuedStoryEvents.size() == 1);
    assert(mod.queuedStoryEvents[0].first == CoopProtocol::kStoryEventDialogueLine);
    assert(mod.queuedStoryEvents[0].second == 5002);
    assert(mod.usageChanges.size() == 2);
    assert(mod.usageChanges[0].first == CoopProtocol::kStoryEventResponseRuleUsed && mod.usageChanges[0].second == 1001);
    assert(mod.usageChanges[1].first == CoopProtocol::kStoryEventResponseUsed && mod.usageChanges[1].second == 5002);

    // Continuation line where conversation arg is nullptr and runtime ID comes from speaker->m_pCurrentConversation.
    mod.m_dialogueLeaseSeconds = 17.0f;
    mod.queuedStoryEvents.clear();
    s_hookArkSpeakerBasePlayResponse.nextResponse = &contResp2;
    assert(ArkSpeakerBase_PlayResponse_Hook(&activeSpeaker, contRule2, nullptr, 37.25f, false, -1));
    assert(mod.m_lastActiveStoryConversationId == 1000);
    assert(mod.m_dialogueLeaseSeconds == 0.0f);
    assert(mod.m_dialogueLeaseDescriptor.expectedResponseId == 5003);
    assert(mod.queuedStoryEvents.size() == 1 && mod.queuedStoryEvents[0].second == 5003);

    // Remote playback on a remote runtime must NOT touch the active lease timer or queue line events.
    ArkSpeakerBase remoteSpeaker{&remote, nullptr, 0};
    mod.m_dialogueLeaseSeconds = 12.0f;
    mod.queuedStoryEvents.clear();
    s_hookArkSpeakerBasePlayResponse.nextResponse = &contResp;
    assert(ArkSpeakerBase_PlayResponse_Hook(&remoteSpeaker, contRule, &remote, 40.0f, false, -1));
    assert(mod.m_dialogueLeaseSeconds == 12.0f);
    assert(mod.queuedStoryEvents.empty());

    // Fallback when runtimeConversationId == 0 still uses storyConversationId (ruleId).
    ArkSpeakerBase noRuntimeSpeaker{nullptr, nullptr, 0};
    ArkResponse noRuntimeResp{5009};
    ArkResponseRule noRuntimeRule{1000};
    mod.m_dialogueLeaseSeconds = 11.0f;
    mod.queuedStoryEvents.clear();
    s_hookArkSpeakerBasePlayResponse.nextResponse = &noRuntimeResp;
    s_hookArkSpeakerBasePlayResponse.nextConversation = nullptr;
    s_hookArkSpeakerBasePlayResponse.nextSpeakerConversationId = 0;
    assert(ArkSpeakerBase_PlayResponse_Hook(&noRuntimeSpeaker, noRuntimeRule, nullptr, 41.0f, false, -1));
    assert(mod.m_dialogueLeaseSeconds == 0.0f);
    assert(mod.m_lastActiveStoryConversationId == 1000);
    assert(mod.queuedStoryEvents.size() == 1 && mod.queuedStoryEvents[0].second == 5009);
}
"""
    with tempfile.TemporaryDirectory(prefix="prey-dialogue-runtime-") as directory:
        test = Path(directory) / "DialogueRuntimeTests.cpp"
        test.write_text(fixture)
        binary = test.with_suffix("")
        subprocess.run([
            *shlex.split(os.environ.get("CXX", "c++")), "-std=c++17", "-Wall", "-Wextra", "-Werror",
            "-Wno-c++20-compat",
            str(test), "-o", str(binary),
        ], check=True)
        subprocess.run([str(binary)], check=True)
    print(
        "Dialogue runtime: original lease, PlayResponse continuation heartbeat, "
        "zero-runtime guard, no remote echo, new local recording, and completion passed"
    )


if __name__ == "__main__":
    main()
