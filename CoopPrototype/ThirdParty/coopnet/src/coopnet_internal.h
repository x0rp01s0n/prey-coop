#ifndef COOPNET_INTERNAL_H
#define COOPNET_INTERNAL_H

#include "coopnet.h"

#ifdef _WIN32
#  ifndef WIN32_LEAN_AND_MEAN
#    define WIN32_LEAN_AND_MEAN
#  endif
#  include <winsock2.h>
#  include <ws2tcpip.h>
   typedef SOCKET coopnet_sock_t;
#  define COOPNET_INVALID_SOCK INVALID_SOCKET
#else
#  include <arpa/inet.h>
#  include <netdb.h>
#  include <netinet/in.h>
#  include <sys/socket.h>
#  include <sys/types.h>
#  include <unistd.h>
   typedef int coopnet_sock_t;
#  define COOPNET_INVALID_SOCK (-1)
#endif

#define CN_MAGIC_0 'C'
#define CN_MAGIC_1 'N'
#define CN_MAGIC_2 'E'
#define CN_MAGIC_3 'T'
#define CN_VERSION 1
#define CN_HEADER_SIZE 6
#define CN_SESSION_TOKEN_LEN 16
#define CN_PUNCH_TOKEN_LEN 8

#define CN_FLAG_IS_PUBLIC 0x01

#define CN_MSG_CREATE_ROOM   0x01
#define CN_MSG_ROOM_CREATED  0x02
#define CN_MSG_JOIN_ROOM     0x03
#define CN_MSG_ROOM_JOINED   0x04
#define CN_MSG_PEER_JOINED   0x05
#define CN_MSG_PEER_LEFT     0x06
#define CN_MSG_LIST_ROOMS    0x07
#define CN_MSG_ROOM_LIST     0x08
#define CN_MSG_LEAVE_ROOM    0x09
#define CN_MSG_KEEPALIVE     0x0A
#define CN_MSG_KEEPALIVE_ACK 0x0B
#define CN_MSG_PEER_JOINED_ACK 0x0C
#define CN_MSG_UPDATE_ROOM     0x0D
#define CN_MSG_ROOM_UPDATED    0x0E
#define CN_MSG_ERROR           0x0F

#define CN_MSG_PUNCH_PING    0x10
#define CN_MSG_PUNCH_PONG    0x11
#define CN_MSG_P2P_DATA      0x12

#define CN_MSG_RELAY_DATA    0x20

#define CN_PKT_QUEUE_CAP     64
#define CN_EVENT_QUEUE_CAP   64

typedef struct cn_addr {
    uint8_t  family; /* 0=none, 4=IPv4, 6=IPv6 */
    uint16_t port;   /* host byte order */
    uint8_t  ip[16]; /* network byte order (4 bytes used for IPv4) */
} cn_addr_t;

typedef struct cn_peer {
    bool                 active;
    uint16_t             peer_id;
    uint8_t              punch_token[CN_PUNCH_TOKEN_LEN];
    cn_addr_t            public_addr;
    cn_addr_t            local_addr;
    cn_addr_t            active_p2p_addr;
    bool                 has_active_p2p_addr;
    coopnet_conn_state_t state;
    uint64_t             punch_start_ms;
    uint64_t             last_punch_sent_ms;
    uint64_t             last_direct_recv_ms;
    uint64_t             upgrade_until_ms;
    uint32_t             punch_seq;
    bool                 compatible_family;
} cn_peer_t;

typedef struct cn_pkt_entry {
    uint16_t peer_id;
    uint16_t len;
    uint8_t  data[COOPNET_MAX_PAYLOAD_SIZE];
} cn_pkt_entry_t;

struct coopnet_client {
    coopnet_sock_t sock;
    bool           sock_is_ipv6;
    cn_addr_t      server_addr;
    cn_addr_t      local_addr;

    char     game_id[COOPNET_MAX_GAME_ID_LEN + 1];
    uint32_t punch_timeout_ms;
    uint32_t p2p_upgrade_window_ms;
    bool     force_relay;
    bool     drop_p2p;

    bool     in_room;
    bool     is_host;
    char     room_code[COOPNET_ROOM_CODE_LEN + 1];
    uint8_t  session_token[CN_SESSION_TOKEN_LEN];
    uint16_t local_peer_id;
    uint32_t next_req_id;
    uint64_t last_keepalive_ms;

    bool     has_pending_req;
    uint32_t pending_req_id;
    uint8_t  pending_req_buf[COOPNET_MAX_PACKET_SIZE];
    size_t   pending_req_len;
    uint64_t pending_req_next_ms;
    uint8_t  pending_req_retries_left;

    cn_peer_t peers[COOPNET_MAX_PEERS];

    cn_pkt_entry_t pkt_queue[CN_PKT_QUEUE_CAP];
    size_t         pkt_head;
    size_t         pkt_tail;
    size_t         pkt_count;

    coopnet_event_t ev_queue[CN_EVENT_QUEUE_CAP];
    size_t          ev_head;
    size_t          ev_tail;
    size_t          ev_count;
};

/* Socket helpers (coopnet_socket.c) */
bool     cn_net_init(void);
uint64_t cn_now_ms(void);
bool     cn_resolve_host(const char *host, uint16_t port, cn_addr_t *out);
coopnet_sock_t cn_udp_open(uint16_t local_port, bool prefer_ipv6, bool *out_is_ipv6);
void     cn_udp_close(coopnet_sock_t sock);
void     cn_detect_local_addr(coopnet_sock_t sock, const cn_addr_t *server, cn_addr_t *out_local);
bool     cn_udp_send(coopnet_sock_t sock, bool sock_is_ipv6, const cn_addr_t *dst, const uint8_t *buf, size_t len);
int      cn_udp_recv(coopnet_sock_t sock, uint8_t *buf, size_t cap, cn_addr_t *out_src);
bool     cn_addr_eq(const cn_addr_t *a, const cn_addr_t *b);
bool     cn_addr_is_unspecified(const cn_addr_t *a);

/* Protocol helpers (coopnet_proto.c) */
void cn_write_header(uint8_t *buf, uint8_t msg_type);
void cn_write_u16(uint8_t *buf, uint16_t v);
void cn_write_u32(uint8_t *buf, uint32_t v);
uint16_t cn_read_u16(const uint8_t *buf);
uint32_t cn_read_u32(const uint8_t *buf);
size_t cn_encode_addr(uint8_t *buf, size_t cap, const cn_addr_t *a);
bool   cn_decode_addr(const uint8_t *buf, size_t len, size_t *io_pos, cn_addr_t *out);
bool   cn_encode_str(uint8_t *buf, size_t cap, size_t *io_pos, const char *s);
bool   cn_decode_str(const uint8_t *buf, size_t len, size_t *io_pos, char *out, size_t out_cap);

/* Crypto helpers (coopnet_ed25519.c) */
void cn_sha1(const uint8_t *data, size_t len, uint8_t out[20]);
bool cn_ed25519_verify(const uint8_t pubkey[32],
                       const uint8_t *msg, size_t msg_len,
                       const uint8_t sig[64]);

#endif /* COOPNET_INTERNAL_H */
