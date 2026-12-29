#pragma once

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <deque>
#include <vector>

namespace CoopBreakableGlassPolicy
{
constexpr float kRemoteEchoSuppressSeconds = 2.5f;
constexpr float kRemoteEchoSuppressRadiusMeters = 0.65f;
constexpr float kLocalBurstSuppressSeconds = 0.25f;
constexpr float kLocalBurstSuppressRadiusMeters = 0.35f;
constexpr size_t kMaxEchoEntries = 64;
constexpr size_t kMaxPendingRemoteImpacts = 48;
constexpr size_t kMaxRemoteImpactsPerPhysicsTick = 4;

struct ImpactRecord
{
    uint64_t targetGuid = 0;
    float x = 0.0f;
    float y = 0.0f;
    float z = 0.0f;
    int16_t materialId = 0;
    float timestamp = 0.0f;
    bool fromRemote = false;
};

class EchoTracker
{
public:
    void Reset()
    {
        m_entries.clear();
    }

    void Prune(float nowSeconds)
    {
        while (!m_entries.empty())
        {
            const ImpactRecord& oldest = m_entries.front();
            const float ttl = oldest.fromRemote ? kRemoteEchoSuppressSeconds : kLocalBurstSuppressSeconds;
            if (nowSeconds - oldest.timestamp > ttl || nowSeconds < oldest.timestamp)
                m_entries.pop_front();
            else
                break;
        }
    }

    void RecordRemoteApplied(
        uint64_t targetGuid,
        float x,
        float y,
        float z,
        int16_t materialId,
        float nowSeconds)
    {
        Record(targetGuid, x, y, z, materialId, nowSeconds, true);
    }

    void RecordLocalSent(
        uint64_t targetGuid,
        float x,
        float y,
        float z,
        int16_t materialId,
        float nowSeconds)
    {
        Record(targetGuid, x, y, z, materialId, nowSeconds, false);
    }

    bool ShouldSuppressLocalImpact(
        uint64_t targetGuid,
        float x,
        float y,
        float z,
        int16_t materialId,
        float nowSeconds)
    {
        Prune(nowSeconds);
        for (const ImpactRecord& entry : m_entries)
        {
            const float age = nowSeconds - entry.timestamp;
            const float ttl = entry.fromRemote ? kRemoteEchoSuppressSeconds : kLocalBurstSuppressSeconds;
            if (age < 0.0f || age > ttl)
                continue;
            if (targetGuid != 0 && entry.targetGuid == targetGuid)
                return true;
            if (entry.materialId != materialId)
                continue;
            const float dx = x - entry.x;
            const float dy = y - entry.y;
            const float dz = z - entry.z;
            const float radius = entry.fromRemote ? kRemoteEchoSuppressRadiusMeters : kLocalBurstSuppressRadiusMeters;
            if (dx * dx + dy * dy + dz * dz <= radius * radius)
                return true;
        }
        return false;
    }

    size_t Size() const { return m_entries.size(); }

private:
    void Record(
        uint64_t targetGuid,
        float x,
        float y,
        float z,
        int16_t materialId,
        float nowSeconds,
        bool fromRemote)
    {
        Prune(nowSeconds);
        if (m_entries.size() >= kMaxEchoEntries)
            m_entries.pop_front();
        m_entries.push_back(ImpactRecord{targetGuid, x, y, z, materialId, nowSeconds, fromRemote});
    }

    std::deque<ImpactRecord> m_entries;
};

template <typename PacketT>
class DeferredRemoteImpactQueue
{
public:
    void Reset()
    {
        m_queue.clear();
    }

    bool Enqueue(uint64_t targetGuid, const PacketT& packet)
    {
        for (const Entry& existing : m_queue)
        {
            if (targetGuid != 0 && existing.targetGuid == targetGuid)
                return true;
        }
        if (m_queue.size() >= kMaxPendingRemoteImpacts)
            m_queue.pop_front();
        m_queue.push_back(Entry{targetGuid, packet});
        return true;
    }

    size_t DrainBatch(std::vector<PacketT>& outBatch, size_t maxCount = kMaxRemoteImpactsPerPhysicsTick)
    {
        outBatch.clear();
        const size_t take = std::min(m_queue.size(), std::max<size_t>(1, maxCount));
        outBatch.reserve(take);
        for (size_t i = 0; i < take; ++i)
        {
            outBatch.push_back(m_queue.front().packet);
            m_queue.pop_front();
        }
        return outBatch.size();
    }

    bool Empty() const { return m_queue.empty(); }
    size_t Size() const { return m_queue.size(); }

private:
    struct Entry
    {
        uint64_t targetGuid = 0;
        PacketT packet = {};
    };

    std::deque<Entry> m_queue;
};
} // namespace CoopBreakableGlassPolicy
