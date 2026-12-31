#ifndef COOPNET_HPP
#define COOPNET_HPP

#include "coopnet.h"

#include <cstdint>
#include <optional>
#include <string>
#include <string_view>
#include <utility>

namespace coopnet {

enum class ConnState : uint8_t {
    Disconnected = COOPNET_STATE_DISCONNECTED,
    Connecting   = COOPNET_STATE_CONNECTING,
    DirectP2P    = COOPNET_STATE_DIRECT_P2P,
    Relayed      = COOPNET_STATE_RELAYED
};

class Client {
public:
    Client() = default;

    explicit Client(const coopnet_config_t& cfg)
        : handle_(coopnet_create(&cfg)) {}

    Client(std::string_view server_host,
           uint16_t server_port,
           std::string_view game_id,
           bool force_relay = false) {
        coopnet_config_t cfg{};
        coopnet_config_init(&cfg);
        std::string host_s(server_host);
        std::string game_s(game_id);
        cfg.server_host = host_s.c_str();
        cfg.server_port = server_port;
        cfg.game_id = game_s.c_str();
        cfg.force_relay = force_relay;
        handle_ = coopnet_create(&cfg);
    }

    ~Client() { reset(); }

    Client(const Client&) = delete;
    Client& operator=(const Client&) = delete;

    Client(Client&& other) noexcept : handle_(other.handle_) {
        other.handle_ = nullptr;
    }

    Client& operator=(Client&& other) noexcept {
        if (this != &other) {
            reset();
            handle_ = other.handle_;
            other.handle_ = nullptr;
        }
        return *this;
    }

    bool valid() const noexcept { return handle_ != nullptr; }
    explicit operator bool() const noexcept { return valid(); }

    void reset() noexcept {
        if (handle_) {
            coopnet_destroy(handle_);
            handle_ = nullptr;
        }
    }

    uint32_t create_room(uint8_t max_players,
                         bool is_public,
                         std::string_view room_name,
                         std::string_view description = {}) {
        if (!handle_) return 0;
        std::string name_s(room_name);
        std::string desc_s(description);
        return coopnet_create_room(handle_, max_players, is_public, name_s.c_str(), desc_s.c_str());
    }

    uint32_t join_room(std::string_view room_code) {
        if (!handle_) return 0;
        std::string code_s(room_code);
        return coopnet_join_room(handle_, code_s.c_str());
    }

    uint32_t list_rooms(uint16_t page = 0) {
        return handle_ ? coopnet_list_rooms(handle_, page) : 0;
    }

    uint32_t update_room(const coopnet_room_update_t& update) {
        return handle_ ? coopnet_update_room(handle_, &update) : 0;
    }

    uint32_t update_room(std::optional<uint8_t> max_players,
                         std::optional<bool> is_public,
                         std::optional<std::string_view> room_name,
                         std::optional<std::string_view> description) {
        if (!handle_) return 0;
        coopnet_room_update_t upd{};
        std::string name_s;
        std::string desc_s;
        if (max_players) {
            upd.mask |= COOPNET_UPDATE_MAX_PLAYERS;
            upd.max_players = *max_players;
        }
        if (is_public) {
            upd.mask |= COOPNET_UPDATE_IS_PUBLIC;
            upd.is_public = *is_public;
        }
        if (room_name) {
            name_s.assign(*room_name);
            upd.mask |= COOPNET_UPDATE_ROOM_NAME;
            upd.room_name = name_s.c_str();
        }
        if (description) {
            desc_s.assign(*description);
            upd.mask |= COOPNET_UPDATE_DESCRIPTION;
            upd.description = desc_s.c_str();
        }
        return coopnet_update_room(handle_, &upd);
    }

    uint32_t update_description(std::string_view description) {
        return update_room(std::nullopt, std::nullopt, std::nullopt, description);
    }

    void leave_room() {
        if (handle_) coopnet_leave_room(handle_);
    }

    void tick() {
        if (handle_) coopnet_tick(handle_);
    }

    bool send_packet(uint16_t peer_id, const void* data, size_t len) {
        return handle_ && coopnet_send_packet(handle_, peer_id, data, len);
    }

    size_t poll_packet(uint16_t& out_peer_id, void* out_buf, size_t buf_cap) {
        return handle_ ? coopnet_poll_packet(handle_, &out_peer_id, out_buf, buf_cap) : 0;
    }

    std::optional<coopnet_event_t> poll_event() {
        if (!handle_) return std::nullopt;
        coopnet_event_t ev{};
        if (coopnet_poll_event(handle_, &ev)) {
            return ev;
        }
        return std::nullopt;
    }

    ConnState connection_state() const noexcept {
        return handle_
                   ? static_cast<ConnState>(coopnet_get_connection_state(handle_))
                   : ConnState::Disconnected;
    }

    ConnState peer_state(uint16_t peer_id) const noexcept {
        return handle_
                   ? static_cast<ConnState>(coopnet_get_peer_state(handle_, peer_id))
                   : ConnState::Disconnected;
    }

    std::string room_code() const {
        if (!handle_) return {};
        char buf[COOPNET_ROOM_CODE_LEN + 1] = {};
        if (coopnet_get_room_code(handle_, buf)) {
            return std::string(buf);
        }
        return {};
    }

    uint16_t local_peer_id() const noexcept {
        return handle_ ? coopnet_get_local_peer_id(handle_) : 0;
    }

    bool is_host() const noexcept {
        return handle_ && coopnet_is_host(handle_);
    }

    void set_drop_p2p(bool drop) noexcept {
        if (handle_) coopnet_set_drop_p2p(handle_, drop);
    }

    coopnet_client_t* raw() const noexcept { return handle_; }

private:
    coopnet_client_t* handle_ = nullptr;
};

inline std::optional<std::pair<std::string, uint16_t>>
fetch_endpoint(std::string_view url) {
    std::string url_s(url);
    char host[256] = {};
    uint16_t port = 0;
    if (coopnet_fetch_endpoint(url_s.c_str(), host, sizeof(host), &port)) {
        return std::make_pair(std::string(host), port);
    }
    return std::nullopt;
}

inline std::optional<std::pair<std::string, uint16_t>>
read_override_file(std::string_view path) {
    std::string path_s(path);
    char host[256] = {};
    uint16_t port = 0;
    if (coopnet_read_override_file(path_s.c_str(), host, sizeof(host), &port)) {
        return std::make_pair(std::string(host), port);
    }
    return std::nullopt;
}

inline std::optional<std::pair<std::string, uint16_t>>
resolve_endpoint(std::string_view override_file,
                 std::string_view discovery_url,
                 const uint8_t* dht_pubkey = nullptr,
                 uint32_t dht_timeout_ms = 4500) {
    std::string ov_s(override_file);
    std::string url_s(discovery_url);
    char host[256] = {};
    uint16_t port = 0;
    if (coopnet_resolve_endpoint(
            ov_s.empty() ? nullptr : ov_s.c_str(),
            url_s.empty() ? nullptr : url_s.c_str(),
            dht_pubkey,
            dht_timeout_ms,
            host,
            sizeof(host),
            &port)) {
        return std::make_pair(std::string(host), port);
    }
    return std::nullopt;
}

} // namespace coopnet

using CoopNetTransport = coopnet::Client;

#endif /* COOPNET_HPP */
