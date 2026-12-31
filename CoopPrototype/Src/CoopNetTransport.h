#pragma once

#include <coopnet.h>

#include <cstddef>
#include <cstdint>
#include <mutex>
#include <string>
#include <string_view>
#include <thread>

namespace CoopNetTransport
{
// Non-routable RFC 5737 TEST-NET-1 base address used as a virtual endpoint
// key inside ModMain so CoopNet peers reuse all existing peer-table,
// reliable-channel, and telemetry code without colliding with real LAN IPs.
constexpr uint32_t kVirtualIpv4HostOrder = 0xC0000200u; // 192.0.2.0

inline uint32_t HostToNet32(uint32_t value)
{
    return ((value & 0x000000FFu) << 24) |
           ((value & 0x0000FF00u) << 8) |
           ((value & 0x00FF0000u) >> 8) |
           ((value & 0xFF000000u) >> 24);
}

inline uint16_t HostToNet16(uint16_t value)
{
    return static_cast<uint16_t>(((value & 0x00FFu) << 8) | ((value & 0xFF00u) >> 8));
}

inline uint16_t NetToHost16(uint16_t value)
{
    return HostToNet16(value);
}

inline uint32_t MakeVirtualAddress()
{
#if defined(_WIN32) || (defined(__BYTE_ORDER__) && __BYTE_ORDER__ == __ORDER_LITTLE_ENDIAN__)
    return HostToNet32(kVirtualIpv4HostOrder);
#else
    return kVirtualIpv4HostOrder;
#endif
}

inline uint16_t MakeVirtualPort(uint16_t peerId)
{
    const uint16_t hostPort = static_cast<uint16_t>(peerId + 1u);
#if defined(_WIN32) || (defined(__BYTE_ORDER__) && __BYTE_ORDER__ == __ORDER_LITTLE_ENDIAN__)
    return HostToNet16(hostPort);
#else
    return hostPort;
#endif
}

inline bool IsVirtualEndpoint(uint32_t address, uint16_t port)
{
    return address == MakeVirtualAddress() && port != 0;
}

inline uint16_t PeerIdFromVirtualPort(uint16_t port)
{
#if defined(_WIN32) || (defined(__BYTE_ORDER__) && __BYTE_ORDER__ == __ORDER_LITTLE_ENDIAN__)
    const uint16_t hostPort = NetToHost16(port);
#else
    const uint16_t hostPort = port;
#endif
    return hostPort > 0 ? static_cast<uint16_t>(hostPort - 1u) : 0;
}

std::string SanitizeRoomText(std::string_view input, size_t maxLen, std::string_view fallback);
std::string NormalizeRoomCode(std::string_view input);
const char* ConnectionStateLabel(coopnet_conn_state_t state);
const char* ErrorLabel(coopnet_error_t error);
bool HasConfiguredEndpoint();

class EndpointResolver final
{
public:
    EndpointResolver() = default;
    ~EndpointResolver();

    EndpointResolver(const EndpointResolver&) = delete;
    EndpointResolver& operator=(const EndpointResolver&) = delete;

    void StartAsync();
    bool PollResolved(std::string& outHost, uint16_t& outPort, bool& outOk);
    bool IsRunning() const;
    bool IsDone() const;
    bool IsOk() const;
    std::string StatusLabel() const;
    void Reset();

private:
    void JoinIfFinished();

    mutable std::mutex m_mutex;
    std::thread m_thread;
    bool m_started = false;
    bool m_done = false;
    bool m_ok = false;
    std::string m_host;
    uint16_t m_port = 0;
};

class ClientWrapper final
{
public:
    ClientWrapper() = default;
    ~ClientWrapper();

    ClientWrapper(const ClientWrapper&) = delete;
    ClientWrapper& operator=(const ClientWrapper&) = delete;

    bool Open(const std::string& serverHost, uint16_t serverPort, const char* gameId);
    void Close();
    bool IsOpen() const { return m_client != nullptr; }

    uint32_t CreateRoom(
        uint8_t maxPlayers,
        bool isPublic,
        const std::string& roomName,
        const std::string& description);
    uint32_t UpdateRoom(
        uint8_t mask,
        uint8_t maxPlayers,
        bool isPublic,
        const std::string& roomName,
        const std::string& description);
    uint32_t JoinRoom(const std::string& roomCode);
    uint32_t ListRooms(uint16_t page);
    void LeaveRoom();

    void Tick();
    bool SendPacket(uint16_t peerId, const void* data, size_t len);
    size_t PollPacket(uint16_t& outPeerId, void* outBuf, size_t bufCap);
    bool PollEvent(coopnet_event_t& outEvent);

    coopnet_conn_state_t GetConnectionState() const;
    coopnet_conn_state_t GetPeerState(uint16_t peerId) const;
    std::string GetRoomCode() const;
    uint16_t GetLocalPeerId() const;
    bool IsHost() const;
    const std::string& ServerEndpoint() const { return m_serverEndpoint; }

private:
    coopnet_client_t* m_client = nullptr;
    std::string m_serverEndpoint;
};
} // namespace CoopNetTransport
