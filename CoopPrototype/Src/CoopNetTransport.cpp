#include "pch.h"

#include "CoopNetTransport.h"
#include "CoopNetConfig.h"

#include <algorithm>
#include <cctype>
#include <filesystem>

namespace CoopNetTransport
{
namespace
{
bool IsAllowedRoomChar(unsigned char ch)
{
    return (ch >= 'A' && ch <= 'Z') ||
           (ch >= 'a' && ch <= 'z') ||
           (ch >= '0' && ch <= '9') ||
           ch == ' ' || ch == '_' || ch == '-' || ch == '#' || ch == '?' || ch == '=';
}

bool HasOverrideFile()
{
    std::error_code ec;
    return std::filesystem::is_regular_file("coopnet_endpoint.txt", ec);
}
} // namespace

std::string SanitizeRoomText(std::string_view input, size_t maxLen, std::string_view fallback)
{
    std::string out;
    out.reserve(std::min(input.size(), maxLen));
    bool lastWasSpace = false;
    for (char raw : input)
    {
        if (out.size() >= maxLen)
            break;
        const unsigned char ch = static_cast<unsigned char>(raw);
        if (!IsAllowedRoomChar(ch))
            continue;
        if (ch == ' ')
        {
            if (out.empty() || lastWasSpace)
                continue;
            lastWasSpace = true;
        }
        else
        {
            lastWasSpace = false;
        }
        out.push_back(static_cast<char>(ch));
    }
    while (!out.empty() && out.back() == ' ')
        out.pop_back();
    if (out.empty() && !fallback.empty())
        return SanitizeRoomText(fallback, maxLen, {});
    return out;
}

std::string NormalizeRoomCode(std::string_view input)
{
    std::string out;
    out.reserve(COOPNET_ROOM_CODE_LEN);
    for (char raw : input)
    {
        const unsigned char ch = static_cast<unsigned char>(raw);
        if (std::isspace(ch))
            continue;
        if (!std::isalnum(ch))
            return {};
        out.push_back(static_cast<char>(std::toupper(ch)));
    }
    if (out.size() != COOPNET_ROOM_CODE_LEN)
        return {};
    return out;
}

const char* ConnectionStateLabel(coopnet_conn_state_t state)
{
    switch (state)
    {
    case COOPNET_STATE_CONNECTING:
        return "connecting";
    case COOPNET_STATE_DIRECT_P2P:
        return "direct_p2p";
    case COOPNET_STATE_RELAYED:
        return "relayed";
    case COOPNET_STATE_DISCONNECTED:
    default:
        return "disconnected";
    }
}

const char* ErrorLabel(coopnet_error_t error)
{
    switch (error)
    {
    case COOPNET_ERR_NONE:
        return "none";
    case COOPNET_ERR_INVALID_PKT:
        return "invalid_packet";
    case COOPNET_ERR_INVALID_CHARS:
        return "invalid_chars";
    case COOPNET_ERR_ROOM_NOT_FOUND:
        return "room_not_found";
    case COOPNET_ERR_ROOM_FULL:
        return "room_full";
    case COOPNET_ERR_RATE_LIMITED:
        return "rate_limited";
    case COOPNET_ERR_SERVER_FULL:
        return "server_full";
    case COOPNET_ERR_UNAUTHORIZED:
        return "unauthorized";
    case COOPNET_ERR_TIMEOUT:
        return "timeout";
    default:
        return "unknown_error";
    }
}

bool HasConfiguredEndpoint()
{
    return (COOPNET_MOD_DISCOVERY_URL[0] != '\0') ||
           (COOPNET_MOD_DHT_PUBKEY_HEX[0] != '\0') ||
           (COOPNET_MOD_FALLBACK_HOST[0] != '\0') ||
           HasOverrideFile();
}

EndpointResolver::~EndpointResolver()
{
    if (m_thread.joinable())
        m_thread.join();
}

void EndpointResolver::JoinIfFinished()
{
    bool shouldJoin = false;
    {
        std::lock_guard<std::mutex> lock(m_mutex);
        shouldJoin = m_done;
    }
    if (shouldJoin && m_thread.joinable())
        m_thread.join();
}

void EndpointResolver::StartAsync()
{
    JoinIfFinished();
    {
        std::lock_guard<std::mutex> lock(m_mutex);
        if (m_started)
            return;
        m_started = true;
        m_done = false;
        m_ok = false;
        m_host = COOPNET_MOD_FALLBACK_HOST;
        m_port = static_cast<uint16_t>(COOPNET_MOD_FALLBACK_PORT);
    }

    m_thread = std::thread([this]()
    {
        char host[256] = COOPNET_MOD_FALLBACK_HOST;
        uint16_t port = static_cast<uint16_t>(COOPNET_MOD_FALLBACK_PORT);

        uint8_t dhtPubkey[32] = {};
        const bool hasDht = coopnet_parse_hex_pubkey(COOPNET_MOD_DHT_PUBKEY_HEX, dhtPubkey);
        const uint8_t* dhtPtr = hasDht ? dhtPubkey : nullptr;
        const char* url = COOPNET_MOD_DISCOVERY_URL[0] != '\0' ? COOPNET_MOD_DISCOVERY_URL : nullptr;

        const bool resolved = coopnet_resolve_endpoint(
            "coopnet_endpoint.txt",
            url,
            dhtPtr,
            4500,
            host,
            sizeof(host),
            &port);
        const bool usable = resolved || (host[0] != '\0' && port != 0);

        std::lock_guard<std::mutex> lock(m_mutex);
        m_host = usable ? std::string(host) : std::string();
        m_port = usable ? port : 0;
        m_ok = usable;
        m_done = true;
    });
}

bool EndpointResolver::PollResolved(std::string& outHost, uint16_t& outPort, bool& outOk)
{
    bool done = false;
    {
        std::lock_guard<std::mutex> lock(m_mutex);
        if (!m_done)
            return false;
        outHost = m_host;
        outPort = m_port;
        outOk = m_ok;
        done = true;
    }
    if (done && m_thread.joinable())
        m_thread.join();
    return true;
}

bool EndpointResolver::IsRunning() const
{
    std::lock_guard<std::mutex> lock(m_mutex);
    return m_started && !m_done;
}

bool EndpointResolver::IsDone() const
{
    std::lock_guard<std::mutex> lock(m_mutex);
    return m_done;
}

bool EndpointResolver::IsOk() const
{
    std::lock_guard<std::mutex> lock(m_mutex);
    return m_done && m_ok;
}

std::string EndpointResolver::StatusLabel() const
{
    std::lock_guard<std::mutex> lock(m_mutex);
    if (!m_started)
        return "idle";
    if (!m_done)
        return "resolving";
    if (!m_ok || m_host.empty() || m_port == 0)
        return "unavailable";
    return m_host + ":" + std::to_string(m_port);
}

void EndpointResolver::Reset()
{
    if (m_thread.joinable())
        m_thread.join();
    std::lock_guard<std::mutex> lock(m_mutex);
    m_started = false;
    m_done = false;
    m_ok = false;
    m_host.clear();
    m_port = 0;
}

ClientWrapper::~ClientWrapper()
{
    Close();
}

bool ClientWrapper::Open(const std::string& serverHost, uint16_t serverPort, const char* gameId)
{
    Close();
    if (serverHost.empty() || serverPort == 0 || !gameId || gameId[0] == '\0')
        return false;

    coopnet_config_t cfg = {};
    coopnet_config_init(&cfg);
    cfg.server_host = serverHost.c_str();
    cfg.server_port = serverPort;
    cfg.game_id = gameId;
    m_client = coopnet_create(&cfg);
    if (!m_client)
        return false;
    m_serverEndpoint = serverHost + ":" + std::to_string(serverPort);
    return true;
}

void ClientWrapper::Close()
{
    if (m_client)
    {
        coopnet_leave_room(m_client);
        coopnet_destroy(m_client);
        m_client = nullptr;
    }
    m_serverEndpoint.clear();
}

uint32_t ClientWrapper::CreateRoom(
    uint8_t maxPlayers,
    bool isPublic,
    const std::string& roomName,
    const std::string& description)
{
    if (!m_client)
        return 0;
    const std::string safeName = SanitizeRoomText(roomName, COOPNET_MAX_ROOM_NAME_LEN, "Prey Coop");
    const std::string safeDesc = SanitizeRoomText(description, COOPNET_MAX_DESC_LEN, "");
    return coopnet_create_room(
        m_client,
        static_cast<uint8_t>(std::clamp<int>(maxPlayers, 2, COOPNET_MAX_PEERS)),
        isPublic,
        safeName.c_str(),
        safeDesc.c_str());
}

uint32_t ClientWrapper::UpdateRoom(
    uint8_t mask,
    uint8_t maxPlayers,
    bool isPublic,
    const std::string& roomName,
    const std::string& description)
{
    if (!m_client || mask == 0)
        return 0;
    const std::string safeName = SanitizeRoomText(roomName, COOPNET_MAX_ROOM_NAME_LEN, "Prey Coop");
    const std::string safeDesc = SanitizeRoomText(description, COOPNET_MAX_DESC_LEN, "");
    coopnet_room_update_t upd = {};
    upd.mask = mask;
    upd.max_players = static_cast<uint8_t>(std::clamp<int>(maxPlayers, 2, COOPNET_MAX_PEERS));
    upd.is_public = isPublic;
    upd.room_name = safeName.c_str();
    upd.description = safeDesc.c_str();
    return coopnet_update_room(m_client, &upd);
}

uint32_t ClientWrapper::JoinRoom(const std::string& roomCode)
{
    if (!m_client)
        return 0;
    const std::string normalized = NormalizeRoomCode(roomCode);
    if (normalized.empty())
        return 0;
    return coopnet_join_room(m_client, normalized.c_str());
}

uint32_t ClientWrapper::ListRooms(uint16_t page)
{
    if (!m_client)
        return 0;
    return coopnet_list_rooms(m_client, page);
}

void ClientWrapper::LeaveRoom()
{
    if (m_client)
        coopnet_leave_room(m_client);
}

void ClientWrapper::Tick()
{
    if (m_client)
        coopnet_tick(m_client);
}

bool ClientWrapper::SendPacket(uint16_t peerId, const void* data, size_t len)
{
    if (!m_client || !data || len == 0 || len > COOPNET_MAX_PAYLOAD_SIZE)
        return false;
    return coopnet_send_packet(m_client, peerId, data, len);
}

size_t ClientWrapper::PollPacket(uint16_t& outPeerId, void* outBuf, size_t bufCap)
{
    if (!m_client || !outBuf || bufCap == 0)
        return 0;
    return coopnet_poll_packet(m_client, &outPeerId, outBuf, bufCap);
}

bool ClientWrapper::PollEvent(coopnet_event_t& outEvent)
{
    if (!m_client)
        return false;
    return coopnet_poll_event(m_client, &outEvent);
}

coopnet_conn_state_t ClientWrapper::GetConnectionState() const
{
    return m_client ? coopnet_get_connection_state(m_client) : COOPNET_STATE_DISCONNECTED;
}

coopnet_conn_state_t ClientWrapper::GetPeerState(uint16_t peerId) const
{
    return m_client ? coopnet_get_peer_state(m_client, peerId) : COOPNET_STATE_DISCONNECTED;
}

std::string ClientWrapper::GetRoomCode() const
{
    if (!m_client)
        return {};
    char code[COOPNET_ROOM_CODE_LEN + 1] = {};
    if (!coopnet_get_room_code(m_client, code))
        return {};
    return std::string(code);
}

uint16_t ClientWrapper::GetLocalPeerId() const
{
    return m_client ? coopnet_get_local_peer_id(m_client) : 0;
}

bool ClientWrapper::IsHost() const
{
    return m_client && coopnet_is_host(m_client);
}
} // namespace CoopNetTransport
