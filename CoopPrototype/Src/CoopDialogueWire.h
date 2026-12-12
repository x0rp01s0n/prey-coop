#pragma once

#include "CoopProtocol.h"

#include <algorithm>
#include <cstring>
#include <limits>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

namespace CoopProtocol
{
struct DialogueQueryFact
{
    uint64_t key = 0;
    uint64_t numberBits = 0; // Raw ArkResponseValue::num, including doubles.
    std::string stringValue;
};

struct DialogueLease : DialogueLeasePacket
{
    std::vector<DialogueQueryFact> queryFacts;
};
}

namespace CoopDialogueWire
{
constexpr size_t kMaxMessageSize = std::numeric_limits<uint16_t>::max();
constexpr size_t kFactHeaderSize = 2 * sizeof(uint64_t) + sizeof(uint16_t);

inline bool AppendFactSize(size_t& size, size_t textLength)
{
    if (kMaxMessageSize - size < kFactHeaderSize ||
        textLength > kMaxMessageSize - size - kFactHeaderSize)
        return false;
    size += kFactHeaderSize + textLength;
    return true;
}

struct FragmentHeader
{
    CoopProtocol::PacketHeader packet;
    uint16_t offset = 0;
    uint16_t totalSize = 0;
    uint64_t eventId = 0;
};

static_assert(sizeof(FragmentHeader) == 24);
constexpr size_t kFragmentDataSize = CoopProtocol::kReliablePayloadSize - sizeof(FragmentHeader);

inline bool Encode(const CoopProtocol::DialogueLease& lease, std::vector<uint8_t>& bytes)
{
    using CoopProtocol::DialogueLeaseCommand;
    bytes.clear();
    CoopProtocol::DialogueLeasePacket header{};
    std::memset(static_cast<void*>(&header), 0, sizeof(header));
    std::memcpy(static_cast<void*>(&header), static_cast<const void*>(static_cast<const CoopProtocol::DialogueLeasePacket*>(&lease)), sizeof(header));
    header.reserved16 = 0;
    header.reserved32 = 0;
    const auto command = static_cast<DialogueLeaseCommand>(header.command);
    const bool carriesQuery = command == DialogueLeaseCommand::Request || command == DialogueLeaseCommand::Grant;
    const size_t factCount = carriesQuery ? lease.queryFacts.size() : 0;
    if (!carriesQuery)
        header.flags &= ~CoopProtocol::kDialogueHasQuery;

    size_t size = sizeof(CoopProtocol::DialogueLeasePacket);
    for (size_t i = 0; i < factCount; ++i)
    {
        const auto& fact = lease.queryFacts[i];
        if (!AppendFactSize(size, fact.stringValue.size()))
            return false;
    }

    header.queryFactCount = static_cast<uint16_t>(factCount);
    bytes.resize(size);
    auto* next = bytes.data();
    const auto write = [&next](const void* data, size_t count)
    {
        std::memcpy(next, data, count);
        next += count;
    };
    write(&header, sizeof(header));
    for (size_t i = 0; i < factCount; ++i)
    {
        const auto& fact = lease.queryFacts[i];
        const auto length = static_cast<uint16_t>(fact.stringValue.size());
        write(&fact.key, sizeof(fact.key));
        write(&fact.numberBits, sizeof(fact.numberBits));
        write(&length, sizeof(length));
        write(fact.stringValue.data(), length);
    }
    return true;
}

inline bool Decode(const uint8_t* data, size_t size, CoopProtocol::DialogueLease& result)
{
    using namespace CoopProtocol;
    if (size < sizeof(DialogueLeasePacket) || size > kMaxMessageSize)
        return false;

    DialogueLease lease{};
    std::memcpy(static_cast<DialogueLeasePacket*>(&lease), data, sizeof(DialogueLeasePacket));
    lease.reserved16 = 0;
    lease.reserved32 = 0;
    data += sizeof(DialogueLeasePacket);
    size -= sizeof(DialogueLeasePacket);
    if (lease.queryFactCount > size / kFactHeaderSize)
        return false;

    lease.queryFacts.reserve(lease.queryFactCount);
    for (size_t i = 0; i < lease.queryFactCount; ++i)
    {
        if (size < kFactHeaderSize)
            return false;
        auto& fact = lease.queryFacts.emplace_back();
        std::memcpy(&fact.key, data, sizeof(fact.key));
        if (fact.key == 0)
            return false;
        std::memcpy(&fact.numberBits, data + sizeof(fact.key), sizeof(fact.numberBits));
        uint16_t length = 0;
        std::memcpy(&length, data + kFactHeaderSize - sizeof(length), sizeof(length));
        data += kFactHeaderSize;
        size -= kFactHeaderSize;
        if (length > size)
            return false;
        fact.stringValue.assign(reinterpret_cast<const char*>(data), length);
        data += length;
        size -= length;
    }
    if (size != 0)
        return false;

    result = std::move(lease);
    return true;
}

inline bool Decode(const std::vector<uint8_t>& bytes, CoopProtocol::DialogueLease& result)
{
    return Decode(bytes.data(), bytes.size(), result);
}

using Fragments = std::vector<std::vector<uint8_t>>;

inline bool Split(const CoopProtocol::DialogueLease& lease, Fragments& fragments)
{
    fragments.clear();
    std::vector<uint8_t> bytes;
    if (!Encode(lease, bytes))
        return false;

    FragmentHeader header{};
    header.packet.type = lease.type;
    header.packet.sequence = lease.sequence;
    header.totalSize = static_cast<uint16_t>(bytes.size());
    header.eventId = lease.eventId;
    for (size_t offset = 0; offset < bytes.size(); offset += kFragmentDataSize)
    {
        header.offset = static_cast<uint16_t>(offset);
        const size_t size = std::min(bytes.size() - offset, kFragmentDataSize);
        auto& fragment = fragments.emplace_back(sizeof(header) + size);
        std::memcpy(fragment.data(), &header, sizeof(header));
        std::memcpy(fragment.data() + sizeof(header), bytes.data() + offset, size);
    }
    return true;
}

class Receiver
{
public:
    bool Consume(const void* payload, size_t size, uint64_t source, CoopProtocol::DialogueLease& result)
    {
        using namespace CoopProtocol;
        if (size <= sizeof(FragmentHeader) || size > kReliablePayloadSize)
            return false;

        FragmentHeader header{};
        std::memcpy(&header, payload, sizeof(header));
        const auto* data = static_cast<const uint8_t*>(payload) + sizeof(header);
        size -= sizeof(header);
        if (header.packet.magic != kPacketMagic || header.packet.version != kProtocolVersion ||
            header.packet.type != static_cast<uint16_t>(PacketType::DialogueLease) ||
            header.totalSize < sizeof(DialogueLeasePacket) || header.offset >= header.totalSize ||
            size > static_cast<size_t>(header.totalSize - header.offset))
            return false;

        const auto finish = [&](const uint8_t* bytes)
        {
            DialogueLease lease;
            if (!Decode(bytes, header.totalSize, lease) || lease.eventId != header.eventId ||
                (source != 0 && lease.sourcePeerHash != source))
                return false;
            result = std::move(lease);
            return true;
        };

        // Reliable delivery is ordered. A new first fragment replaces any
        // unfinished command from that sender, never exposing a partial query.
        if (header.offset == 0)
        {
            pending.erase(source);
            if (size == header.totalSize)
                return finish(data);
            auto& message = pending[source];
            message.eventId = header.eventId;
            message.totalSize = header.totalSize;
            message.bytes.assign(data, data + size);
            return false;
        }

        auto entry = pending.find(source);
        if (entry == pending.end() || entry->second.eventId != header.eventId)
            return false;
        auto& message = entry->second;
        if (message.totalSize != header.totalSize || message.bytes.size() != header.offset)
        {
            pending.erase(entry);
            return false;
        }
        message.bytes.insert(message.bytes.end(), data, data + size);
        if (message.bytes.size() != message.totalSize)
            return false;

        const bool complete = finish(message.bytes.data());
        pending.erase(entry);
        return complete;
    }

    void Clear() { pending.clear(); }
    void RemovePeer(uint64_t source) { pending.erase(source); }

private:
    struct PendingMessage
    {
        uint64_t eventId = 0;
        uint16_t totalSize = 0;
        std::vector<uint8_t> bytes;
    };
    std::unordered_map<uint64_t, PendingMessage> pending;
};
}
