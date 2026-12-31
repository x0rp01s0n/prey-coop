#pragma once

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <string>

namespace CoopSaveTransferPolicy
{
constexpr float kMinReliableResendSeconds = 0.12f;
constexpr float kDefaultReliableResendSeconds = 0.25f;
constexpr float kMaxReliableBaseResendSeconds = 1.0f;
constexpr float kMaxReliableBackoffResendSeconds = 1.5f;
constexpr float kRttSampleMinSeconds = 0.005f;
constexpr float kRttSampleMaxSeconds = 2.0f;
constexpr float kRttEwmaAlpha = 0.2f;

constexpr size_t kReliableMaxQueuedPerEndpoint = 256;
constexpr size_t kReliableMaxQueuedGlobal = 2048;

constexpr int kDirectP2PSendsPerFramePerPeer = 32;
constexpr int kTotalRelayedSendsPerFrame = 16;
constexpr int kMinRelayedSendsPerFramePerPeer = 1;

constexpr size_t kSaveTransferLowWaterDirect = 96;
constexpr size_t kSaveTransferLowWaterRelayedTotal = 48;
constexpr size_t kSaveTransferLowWaterRelayedMin = 12;

struct PeerSaveTransferSlot
{
    uint64_t accountToken = 0;
    uint32_t address = 0;
    uint16_t port = 0;
    uint32_t transferId = 0;
    uint32_t worldEpoch = 0;
    uint32_t totalBytes = 0;
    uint32_t chunkCount = 0;
    uint32_t nextChunk = 0;
    uint32_t checksum = 0;
    std::string sourcePath;
    bool waitingForSnapshot = false;
    bool sending = false;
    bool started = false;
    bool complete = false;
};

inline void UpdateSmoothedRtt(float& smoothedRttSeconds, bool& hasSample, float sampleSeconds)
{
    if (!(sampleSeconds >= 0.0f) || sampleSeconds > 30.0f)
        return;
    const float clamped = std::clamp(sampleSeconds, kRttSampleMinSeconds, kRttSampleMaxSeconds);
    if (!hasSample)
    {
        smoothedRttSeconds = clamped;
        hasSample = true;
        return;
    }
    smoothedRttSeconds = (1.0f - kRttEwmaAlpha) * smoothedRttSeconds + kRttEwmaAlpha * clamped;
}

inline float ComputeAdaptiveResendSeconds(
    float smoothedRttSeconds,
    bool hasRttSample,
    uint32_t sendAttempts)
{
    const float base = hasRttSample
        ? std::clamp(smoothedRttSeconds * 1.75f + 0.06f, kMinReliableResendSeconds, kMaxReliableBaseResendSeconds)
        : kDefaultReliableResendSeconds;
    const uint32_t backoffShift = sendAttempts > 0 ? std::min<uint32_t>(sendAttempts - 1u, 4u) : 0u;
    return std::min(kMaxReliableBackoffResendSeconds, base * static_cast<float>(1u << backoffShift));
}

inline int ComputeEndpointSendBudgetPerFrame(bool isDirectP2P, size_t activeRelayedEndpoints)
{
    if (isDirectP2P)
        return kDirectP2PSendsPerFramePerPeer;
    const int divisor = std::max(1, static_cast<int>(activeRelayedEndpoints));
    return std::max(kMinRelayedSendsPerFramePerPeer, kTotalRelayedSendsPerFrame / divisor);
}

inline size_t ComputeSaveTransferQueueLowWater(bool isDirectP2P, size_t activeRelayedTransfers)
{
    if (isDirectP2P)
        return kSaveTransferLowWaterDirect;
    const size_t divisor = std::max<size_t>(1, activeRelayedTransfers);
    return std::max(kSaveTransferLowWaterRelayedMin, kSaveTransferLowWaterRelayedTotal / divisor);
}

inline bool CanEnqueueReliableForEndpoint(size_t endpointQueuedCount, size_t totalQueuedCount)
{
    return endpointQueuedCount < kReliableMaxQueuedPerEndpoint &&
        totalQueuedCount < kReliableMaxQueuedGlobal;
}
} // namespace CoopSaveTransferPolicy
