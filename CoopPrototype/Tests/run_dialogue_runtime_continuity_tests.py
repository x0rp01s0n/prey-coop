#!/usr/bin/env python3
"""Check lease identity and local trigger routing around native dialogue."""

import os
from pathlib import Path
import shlex
import subprocess
import tempfile


def main():
    source = (Path(__file__).resolve().parents[1] / "Src/ModMain.cpp").read_text()

    def section(start, end):
        first = source.index(start)
        return source[first:source.index(end, first)]

    runtime = section("void ModMain::BindDialogueRuntimeId(", "static void ArkSpeakerBase_SetCharacter_CoopHook(")
    trigger = section("static ArkConversation*\nArkSpeakerBase_TriggerRule_CoopHook(",
                      "ArkConversation* ModMain::InvokeOriginalDialogueTrigger(")
    fixture = r"""
#include <cassert>
#include <cstdint>
#include <unordered_map>
#include <unordered_set>

struct ArkConversation { uint64_t m_conversationId; };
struct ArkSpeakerBase { ArkConversation* m_pCurrentConversation = nullptr; };
struct ArkResponseQuery {};

struct ModMain
{
    bool replaying = false;
    uint64_t duplicateRule = 0;
    uint64_t seenTrigger = 0, completed = 0;
    uint64_t m_dialogueLeaseDialogueId = 0, m_dialogueLeasePendingId = 0, m_lastActiveStoryConversationId = 0;
    std::unordered_map<uint64_t, uint64_t> m_dialogueStoryIdByRuntimeId;
    std::unordered_set<uint64_t> m_remoteDialogueRuntimeIds, m_remoteDialogueStoryIds;
    std::unordered_set<uint64_t> m_remoteDialogueCompletedDuringReplayIds;

    void BindDialogueRuntimeId(uint64_t runtimeId, uint64_t storyId);
    uint64_t ResolveDialogueStoryId(uint64_t runtimeId) const;
    bool IsRemoteDialogueRuntimeId(uint64_t runtimeId) const;
    void ForgetDialogueRuntimeId(uint64_t runtimeId);
    bool IsReplayingRemoteDialogue() const { return replaying; }
    bool ShouldSuppressRemoteDialogueRetrigger(uint64_t rule) const { return rule == duplicateRule; }
    void RememberDialogueSpeakerForHook(ArkSpeakerBase*, const char*) {}
    void ObserveLocalDialogueTrigger(ArkSpeakerBase*, ArkConversation*, uint64_t rule, bool,
        const char*, ArkResponseQuery*, int, bool, int) { seenTrigger = rule; }
    void OnLocalDialogueCompleted(uint64_t storyId, bool, const char*) { completed = storyId; }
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

template<typename Callback, typename Value>
bool TryGuardedCall(const char*, Callback callback, Value& output, std::nullptr_t)
{
    output = callback();
    return true;
}
""" + runtime + trigger + r"""
int main()
{
    // Later rules in the same native conversation still release its original lease.
    mod.BindDialogueRuntimeId(1, 100);
    mod.BindDialogueRuntimeId(1, 101);
    assert(mod.ResolveDialogueStoryId(1) == 100);
    mod.ForgetDialogueRuntimeId(1);
    mod.BindDialogueRuntimeId(1, 101);
    assert(mod.ResolveDialogueStoryId(1) == 101);

    ArkConversation remote{2}, local{3};
    ArkSpeakerBase speaker{&remote};
    mod.m_remoteDialogueRuntimeIds.insert(2);
    mod.duplicateRule = 200;
    auto triggerRule = [&](uint64_t rule) {
        return ArkSpeakerBase_TriggerRule_CoopHook(&speaker, rule, false, "", nullptr, 0, false, 0);
    };

    assert(triggerRule(200) == &remote && s_hookArkSpeakerBaseTriggerRule.calls == 0);
    s_hookArkSpeakerBaseTriggerRule.result = &remote;
    assert(triggerRule(201) == &remote && mod.seenTrigger == 0);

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
    print("Dialogue runtime: original lease, no remote echo, new local recording, and completion passed")


if __name__ == "__main__":
    main()
