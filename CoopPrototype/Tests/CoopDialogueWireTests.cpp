#include "CoopDialogueWire.h"

#include <cassert>
#include <cstdint>
#include <cstring>
#include <iostream>
#include <vector>

namespace
{
using CoopProtocol::DialogueLease;
using CoopDialogueWire::Fragments;
using CoopDialogueWire::Receiver;

DialogueLease MakeLease(uint64_t peer, uint64_t eventId, size_t count, size_t stringBytes)
{
    DialogueLease lease;
    lease.sequence = 6;
    lease.worldEpoch = 2;
    lease.eventId = eventId;
    lease.triggerEventId = 7;
    lease.hostSaveKeyHash = 8;
    lease.areaId = 9;
    lease.sourcePeerHash = peer;
    lease.targetPeerHash = 3;
    lease.dialogueId = 10;
    lease.ownerPeerHash = peer;
    lease.speakerEntityGuid = 11;
    lease.ruleId = 12;
    lease.expectedResponseId = 13;
    lease.leaseEpoch = 14;
    lease.paChannel = -1;
    lease.priority = 15;
    lease.flags = CoopProtocol::kDialogueHasConcept | CoopProtocol::kDialogueHasQuery;
    constexpr char conceptName[] = "January";
    std::memcpy(lease.conceptText, conceptName, sizeof(conceptName));
    for (size_t i = 0; i < count; ++i)
    {
        // The same key spans fragments, but each occurrence has a distinct value.
        auto& fact = lease.queryFacts.emplace_back();
        fact.key = 100 + i % 4;
        fact.numberBits = UINT64_C(0x8000000000000000) ^ i;
        fact.stringValue.assign(stringBytes, static_cast<char>('A' + i % 26));
    }
    return lease;
}

void CheckLease(const DialogueLease& received, const DialogueLease& expected)
{
    assert(received.sequence == expected.sequence);
    assert(received.worldEpoch == expected.worldEpoch);
    assert(received.eventId == expected.eventId && received.triggerEventId == expected.triggerEventId);
    assert(received.hostSaveKeyHash == expected.hostSaveKeyHash && received.areaId == expected.areaId);
    assert(received.sourcePeerHash == expected.sourcePeerHash && received.targetPeerHash == expected.targetPeerHash);
    assert(received.dialogueId == expected.dialogueId && received.ownerPeerHash == expected.ownerPeerHash);
    assert(received.speakerEntityGuid == expected.speakerEntityGuid && received.ruleId == expected.ruleId);
    assert(received.expectedResponseId == expected.expectedResponseId && received.leaseEpoch == expected.leaseEpoch);
    assert(received.command == expected.command && received.flags == expected.flags);
    assert(received.paChannel == expected.paChannel && received.priority == expected.priority);
    assert(std::strcmp(received.conceptText, expected.conceptText) == 0);
    assert(received.queryFacts.size() == expected.queryFacts.size());
    for (size_t i = 0; i < expected.queryFacts.size(); ++i)
    {
        const auto& actual = received.queryFacts[i];
        const auto& wanted = expected.queryFacts[i];
        assert(actual.key == wanted.key);
        assert(actual.numberBits == wanted.numberBits);
        assert(actual.stringValue == wanted.stringValue);
    }
}

Fragments Split(const DialogueLease& lease)
{
    Fragments fragments;
    assert(CoopDialogueWire::Split(lease, fragments));
    assert(!fragments.empty());
    for (const auto& fragment : fragments)
    {
        assert(!fragment.empty());
        assert(fragment.size() + CoopProtocol::kReliableEnvelopeHeaderSize <= CoopProtocol::kMaxPacketSize);
    }
    return fragments;
}

bool Consume(Receiver& receiver, const std::vector<uint8_t>& fragment, uint64_t peer, DialogueLease& received)
{
    return receiver.Consume(fragment.data(), fragment.size(), peer, received);
}

void CheckRoundTrip(const DialogueLease& expected, size_t minimumFragments, size_t maximumFragments)
{
    std::vector<uint8_t> encoded;
    DialogueLease received;
    assert(CoopDialogueWire::Encode(expected, encoded));
    assert(CoopDialogueWire::Decode(encoded, received));
    CheckLease(received, expected);

    const auto fragments = Split(expected);
    assert(fragments.size() >= minimumFragments && fragments.size() <= maximumFragments);
    Receiver receiver;
    for (size_t i = 0; i < fragments.size(); ++i)
        assert(Consume(receiver, fragments[i], expected.sourcePeerHash, received) == (i + 1 == fragments.size()));
    CheckLease(received, expected);
}

void TestPeerStreams()
{
    const auto first = MakeLease(21, 40, 17, 63);
    const auto second = MakeLease(22, 40, 17, 62);
    const auto firstFragments = Split(first);
    const auto secondFragments = Split(second);
    assert(firstFragments.size() > 1 && secondFragments.size() > 1);
    Receiver receiver;
    DialogueLease received;
    assert(!Consume(receiver, firstFragments.front(), first.sourcePeerHash, received));
    for (size_t i = 0; i < secondFragments.size(); ++i)
        assert(Consume(receiver, secondFragments[i], second.sourcePeerHash, received) == (i + 1 == secondFragments.size()));
    CheckLease(received, second);
    for (size_t i = 1; i < firstFragments.size(); ++i)
        assert(Consume(receiver, firstFragments[i], first.sourcePeerHash, received) == (i + 1 == firstFragments.size()));
    CheckLease(received, first);

    assert(!Consume(receiver, firstFragments.front(), first.sourcePeerHash, received));
    assert(!Consume(receiver, secondFragments.front(), second.sourcePeerHash, received));
    receiver.RemovePeer(first.sourcePeerHash);
    for (size_t i = 1; i < firstFragments.size(); ++i)
        assert(!Consume(receiver, firstFragments[i], first.sourcePeerHash, received));
    for (size_t i = 1; i < secondFragments.size(); ++i)
        assert(Consume(receiver, secondFragments[i], second.sourcePeerHash, received) == (i + 1 == secondFragments.size()));
    CheckLease(received, second);
}

void TestIncompleteAndMalformed()
{
    const auto old = MakeLease(21, 40, 17, 63);
    const auto current = MakeLease(21, 41, 1, 0);
    const auto oldFragments = Split(old);
    const auto currentFragments = Split(current);
    assert(oldFragments.size() > 1 && currentFragments.size() == 1);

    Receiver receiver;
    DialogueLease received;
    assert(!Consume(receiver, oldFragments.front(), old.sourcePeerHash, received));
    assert(Consume(receiver, currentFragments.front(), current.sourcePeerHash, received));
    CheckLease(received, current);
    for (size_t i = 1; i < oldFragments.size(); ++i)
        assert(!Consume(receiver, oldFragments[i], old.sourcePeerHash, received));

    assert(!Consume(receiver, oldFragments.front(), old.sourcePeerHash, received));
    receiver.Clear();
    for (size_t i = 1; i < oldFragments.size(); ++i)
        assert(!Consume(receiver, oldFragments[i], old.sourcePeerHash, received));

    auto truncatedTail = oldFragments.back();
    truncatedTail.pop_back();
    for (size_t i = 0; i + 1 < oldFragments.size(); ++i)
        assert(!Consume(receiver, oldFragments[i], old.sourcePeerHash, received));
    assert(!Consume(receiver, truncatedTail, old.sourcePeerHash, received));
    assert(Consume(receiver, currentFragments.front(), current.sourcePeerHash, received));
    CheckLease(received, current);

    std::vector<uint8_t> encoded;
    assert(CoopDialogueWire::Encode(old, encoded));
    encoded.push_back(0);
    assert(!CoopDialogueWire::Decode(encoded, received));
    encoded.resize(encoded.size() - 2);
    assert(!CoopDialogueWire::Decode(encoded, received));

    // Zero-key query facts must be rejected on decode and receive.
    auto zeroKey = MakeLease(21, 42, 2, 4);
    zeroKey.queryFacts[1].key = 0;
    assert(CoopDialogueWire::Encode(zeroKey, encoded));
    assert(!CoopDialogueWire::Decode(encoded, received));
    const auto zeroKeyFragments = Split(zeroKey);
    assert(zeroKeyFragments.size() == 1);
    assert(!Consume(receiver, zeroKeyFragments.front(), zeroKey.sourcePeerHash, received));

    // Receiver must reject mismatched sourcePeerHash (single- and multi-fragment).
    assert(!Consume(receiver, currentFragments.front(), current.sourcePeerHash + 1, received));
    for (size_t i = 0; i < oldFragments.size(); ++i)
        assert(!Consume(receiver, oldFragments[i], old.sourcePeerHash + 1, received));

    // Receiver must reject mismatched eventId between FragmentHeader and DialogueLeasePacket.
    auto mismatchedEvent = currentFragments.front();
    CoopDialogueWire::FragmentHeader badHeader{};
    std::memcpy(&badHeader, mismatchedEvent.data(), sizeof(badHeader));
    badHeader.eventId += 99;
    std::memcpy(mismatchedEvent.data(), &badHeader, sizeof(badHeader));
    assert(!Consume(receiver, mismatchedEvent, current.sourcePeerHash, received));

    auto mismatchedMulti = oldFragments;
    for (auto& fragment : mismatchedMulti)
    {
        CoopDialogueWire::FragmentHeader header{};
        std::memcpy(&header, fragment.data(), sizeof(header));
        header.eventId += 99;
        std::memcpy(fragment.data(), &header, sizeof(header));
    }
    for (const auto& fragment : mismatchedMulti)
        assert(!Consume(receiver, fragment, old.sourcePeerHash, received));

    // Trailing reserved fields must always serialize deterministically as zero.
    auto clean = MakeLease(21, 43, 1, 5);
    auto dirty = clean;
    dirty.reserved16 = 0xBEEF;
    dirty.reserved32 = 0xDEADBEEF;
    std::vector<uint8_t> cleanBytes;
    std::vector<uint8_t> dirtyBytes;
    assert(CoopDialogueWire::Encode(clean, cleanBytes));
    assert(CoopDialogueWire::Encode(dirty, dirtyBytes));
    assert(cleanBytes.size() == dirtyBytes.size());
    assert(std::memcmp(cleanBytes.data(), dirtyBytes.data(), cleanBytes.size()) == 0);
}

void TestControlCommands()
{
    using CoopProtocol::DialogueLeaseCommand;
    auto lease = MakeLease(21, 40, 17, 63);
    for (const auto command : {DialogueLeaseCommand::Deny, DialogueLeaseCommand::Release, DialogueLeaseCommand::Activity})
    {
        lease.command = static_cast<uint16_t>(command);
        auto expected = lease;
        expected.queryFacts.clear();
        expected.flags &= ~CoopProtocol::kDialogueHasQuery;
        const auto fragments = Split(lease);
        assert(fragments.size() == 1);
        Receiver receiver;
        DialogueLease received;
        assert(Consume(receiver, fragments.front(), lease.sourcePeerHash, received));
        CheckLease(received, expected);
    }
}

void TestMessageLimit()
{
    const size_t maxStringBytes = CoopDialogueWire::kMaxMessageSize -
        sizeof(CoopProtocol::DialogueLeasePacket) - CoopDialogueWire::kFactHeaderSize;
    const size_t fragmentCount = (CoopDialogueWire::kMaxMessageSize +
        CoopDialogueWire::kFragmentDataSize - 1) / CoopDialogueWire::kFragmentDataSize;
    auto lease = MakeLease(21, 40, 1, maxStringBytes);
    CheckRoundTrip(lease, fragmentCount, fragmentCount);

    lease.queryFacts.front().stringValue.push_back('B');
    std::vector<uint8_t> encoded;
    Fragments fragments;
    assert(!CoopDialogueWire::Encode(lease, encoded));
    assert(!CoopDialogueWire::Split(lease, fragments));
}
}

int main()
{
    assert(CoopProtocol::kProtocolVersion >= 269);
    for (const size_t count : {1, 10, 11})
        CheckRoundTrip(MakeLease(21, 40, count, 0), 1, 1);

    auto small = MakeLease(21, 40, 17, 0);
    small.queryFacts[3].stringValue = "player";
    small.queryFacts[16].numberBits = UINT64_C(0x7ff8000000000037);
    CheckRoundTrip(small, 1, 1);
    CheckRoundTrip(MakeLease(21, 40, 17, 63), 2, 2);
    CheckRoundTrip(MakeLease(21, 40, 35, 63), 3, 4);

    auto empty = MakeLease(21, 40, 0, 0);
    CheckRoundTrip(empty, 1, 1);
    empty.flags &= ~CoopProtocol::kDialogueHasQuery;
    CheckRoundTrip(empty, 1, 1);

    TestPeerStreams();
    TestIncompleteAndMalformed();
    TestControlCommands();
    TestMessageLimit();
    std::cout << "Dialogue query facts, payload splitting, and complete-message receive: PASS\n";
}
