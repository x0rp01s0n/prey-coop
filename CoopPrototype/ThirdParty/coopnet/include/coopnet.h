#ifndef COOPNET_H
#define COOPNET_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define COOPNET_MAX_PACKET_SIZE    1400
#define COOPNET_MAX_PAYLOAD_SIZE   1360
#define COOPNET_ROOM_CODE_LEN      6
#define COOPNET_MAX_GAME_ID_LEN    32
#define COOPNET_MAX_ROOM_NAME_LEN  48
#define COOPNET_MAX_DESC_LEN       100
#define COOPNET_MAX_PEERS          32
#define COOPNET_HOST_PEER_ID       0

typedef enum coopnet_conn_state {
    COOPNET_STATE_DISCONNECTED = 0,
    COOPNET_STATE_CONNECTING   = 1,
    COOPNET_STATE_DIRECT_P2P   = 2,
    COOPNET_STATE_RELAYED      = 3
} coopnet_conn_state_t;

typedef enum coopnet_error {
    COOPNET_ERR_NONE          = 0,
    COOPNET_ERR_INVALID_PKT   = 1,
    COOPNET_ERR_INVALID_CHARS = 2,
    COOPNET_ERR_ROOM_NOT_FOUND= 3,
    COOPNET_ERR_ROOM_FULL     = 4,
    COOPNET_ERR_RATE_LIMITED  = 5,
    COOPNET_ERR_SERVER_FULL   = 6,
    COOPNET_ERR_UNAUTHORIZED  = 7,
    COOPNET_ERR_TIMEOUT       = 100
} coopnet_error_t;

typedef enum coopnet_leave_reason {
    COOPNET_LEAVE_LEFT        = 0,
    COOPNET_LEAVE_TIMEOUT     = 1,
    COOPNET_LEAVE_HOST_CLOSED = 2
} coopnet_leave_reason_t;

typedef enum coopnet_event_type {
    COOPNET_EVENT_NONE = 0,
    COOPNET_EVENT_ROOM_CREATED,
    COOPNET_EVENT_ROOM_JOINED,
    COOPNET_EVENT_PEER_JOINED,
    COOPNET_EVENT_PEER_LEFT,
    COOPNET_EVENT_PEER_STATE_CHANGED,
    COOPNET_EVENT_ROOM_LIST_ENTRY,
    COOPNET_EVENT_ROOM_LIST_DONE,
    COOPNET_EVENT_ROOM_UPDATED,
    COOPNET_EVENT_ERROR
} coopnet_event_type_t;

#define COOPNET_UPDATE_MAX_PLAYERS  0x01
#define COOPNET_UPDATE_IS_PUBLIC    0x02
#define COOPNET_UPDATE_ROOM_NAME    0x04
#define COOPNET_UPDATE_DESCRIPTION  0x08

typedef struct coopnet_room_update {
    uint8_t     mask;        /* Bitmask of COOPNET_UPDATE_* fields to change */
    uint8_t     max_players; /* Used if COOPNET_UPDATE_MAX_PLAYERS is set (2..=32) */
    bool        is_public;   /* Used if COOPNET_UPDATE_IS_PUBLIC is set */
    const char *room_name;   /* Used if COOPNET_UPDATE_ROOM_NAME is set (1..=48) */
    const char *description; /* Used if COOPNET_UPDATE_DESCRIPTION is set (0..=100) */
} coopnet_room_update_t;

typedef struct coopnet_room_info {
    char     room_code[COOPNET_ROOM_CODE_LEN + 1];
    uint8_t  current_players;
    uint8_t  max_players;
    char     room_name[COOPNET_MAX_ROOM_NAME_LEN + 1];
    char     description[COOPNET_MAX_DESC_LEN + 1];
} coopnet_room_info_t;

typedef struct coopnet_event {
    coopnet_event_type_t  type;
    uint32_t              req_id;
    uint16_t              peer_id;
    coopnet_conn_state_t  state;
    coopnet_error_t       error;
    coopnet_leave_reason_t leave_reason;
    char                  room_code[COOPNET_ROOM_CODE_LEN + 1];
    uint16_t              total_rooms;
    uint16_t              page;
    coopnet_room_info_t   room_info;
} coopnet_event_t;

typedef struct coopnet_config {
    const char *server_host;           /* IPv4, IPv6, or hostname */
    uint16_t    server_port;           /* e.g. 27800 */
    const char *game_id;               /* A-Z, a-z, 0-9, '_', '-' (1..=32) */
    uint16_t    local_port;            /* 0 = OS ephemeral port */
    uint32_t    punch_timeout_ms;      /* Default: 2500 ms */
    uint32_t    p2p_upgrade_window_ms; /* Default: 20000 ms (background retry after relay fallback) */
    bool        force_relay;           /* Force relay path (testing / strict NAT override) */
} coopnet_config_t;

typedef struct coopnet_client coopnet_client_t;

/* Initialize default config values. */
void coopnet_config_init(coopnet_config_t *cfg);

/* Create/destroy client instance. Returns NULL on socket/address failure. */
coopnet_client_t *coopnet_create(const coopnet_config_t *cfg);
void              coopnet_destroy(coopnet_client_t *client);

/* Lobby / Room operations (non-blocking). Return req_id (> 0) or 0 on invalid input. */
uint32_t coopnet_create_room(coopnet_client_t *client,
                             uint8_t max_players,
                             bool is_public,
                             const char *room_name,
                             const char *description);
uint32_t coopnet_join_room(coopnet_client_t *client, const char *room_code);
uint32_t coopnet_list_rooms(coopnet_client_t *client, uint16_t page);
uint32_t coopnet_update_room(coopnet_client_t *client, const coopnet_room_update_t *update);
void     coopnet_leave_room(coopnet_client_t *client);

/* Call once per frame/tick from your game loop (non-blocking). */
void coopnet_tick(coopnet_client_t *client);

/* Send raw gameplay UDP payload (<= COOPNET_MAX_PAYLOAD_SIZE).
 * Clients send to COOPNET_HOST_PEER_ID (0). Host sends to specific peer_id.
 * Returns true if queued/sent to socket. */
bool coopnet_send_packet(coopnet_client_t *client,
                         uint16_t peer_id,
                         const void *data,
                         size_t len);

/* Poll received gameplay UDP payload.
 * Returns payload length (> 0) or 0 if no packet waiting. */
size_t coopnet_poll_packet(coopnet_client_t *client,
                           uint16_t *out_peer_id,
                           void *out_buf,
                           size_t buf_cap);

/* Poll lobby / connection state events. Returns true if an event was popped. */
bool coopnet_poll_event(coopnet_client_t *client, coopnet_event_t *out_event);

/* Status helpers. */
coopnet_conn_state_t coopnet_get_connection_state(const coopnet_client_t *client);
coopnet_conn_state_t coopnet_get_peer_state(const coopnet_client_t *client, uint16_t peer_id);
bool                 coopnet_get_room_code(const coopnet_client_t *client,
                                           char out_code[COOPNET_ROOM_CODE_LEN + 1]);
uint16_t             coopnet_get_local_peer_id(const coopnet_client_t *client);
bool                 coopnet_is_host(const coopnet_client_t *client);

/* ASCII whitelist validation helpers. */
bool coopnet_is_valid_game_id(const char *s);
bool coopnet_is_valid_room_text(const char *s, size_t min_len, size_t max_len);

/* Endpoint discovery helpers:
 *   1. Local override file (e.g. "coopnet_endpoint.txt" containing "host:port" or "[ipv6]:port")
 *   2. HTTPS JSON URL (endpoints.json)
 *   3. Signed Mainline DHT fallback (BEP 44, Ed25519 pubkey)
 */
bool coopnet_parse_hex_pubkey(const char *hex64, uint8_t out_pubkey[32]);
bool coopnet_read_override_file(const char *path,
                                char *out_host, size_t out_host_cap,
                                uint16_t *out_port);
bool coopnet_parse_endpoint_json(const char *json,
                                 char *out_host, size_t out_host_cap,
                                 uint16_t *out_port);
bool coopnet_fetch_endpoint(const char *url,
                            char *out_host, size_t out_host_cap,
                            uint16_t *out_port);
bool coopnet_dht_lookup(const uint8_t pubkey[32],
                        uint32_t timeout_ms,
                        char *out_host, size_t out_host_cap,
                        uint16_t *out_port);
bool coopnet_resolve_endpoint(const char *override_file,
                              const char *discovery_url,
                              const uint8_t *dht_pubkey,
                              uint32_t dht_timeout_ms,
                              char *out_host, size_t out_host_cap,
                              uint16_t *out_port);

/* Testing/diagnostics hook: when true, drops outgoing/incoming P2P punch & P2P data packets. */
void coopnet_set_drop_p2p(coopnet_client_t *client, bool drop);

#ifdef __cplusplus
}
#endif

#endif /* COOPNET_H */
