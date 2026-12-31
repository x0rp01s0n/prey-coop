#include "coopnet_internal.h"

#include <ctype.h>
#include <stdlib.h>
#include <string.h>

#define CN_KEEPALIVE_INTERVAL_MS   15000
#define CN_CTRL_RETRY_INTERVAL_MS    350
#define CN_CTRL_MAX_RETRIES            4
#define CN_PUNCH_INTERVAL_MS         120
#define CN_UPGRADE_INTERVAL_MS      1500
#define CN_P2P_KEEPALIVE_MS         2000
#define CN_P2P_STALE_MS             6000

static bool send_reliable_control(coopnet_client_t *c, uint32_t req_id, const uint8_t *buf, size_t len) {
    if (len > sizeof(c->pending_req_buf)) return false;
    c->has_pending_req = true;
    c->pending_req_id = req_id;
    memcpy(c->pending_req_buf, buf, len);
    c->pending_req_len = len;
    c->pending_req_next_ms = cn_now_ms() + CN_CTRL_RETRY_INTERVAL_MS;
    c->pending_req_retries_left = CN_CTRL_MAX_RETRIES;
    return cn_udp_send(c->sock, c->sock_is_ipv6, &c->server_addr, buf, len);
}

static void clear_pending_req(coopnet_client_t *c, uint32_t req_id) {
    if (c->has_pending_req && c->pending_req_id == req_id) {
        c->has_pending_req = false;
    }
}

static void send_peer_joined_ack(coopnet_client_t *c, uint16_t peer_id) {
    uint8_t ack[CN_HEADER_SIZE + CN_SESSION_TOKEN_LEN + 2];
    cn_write_header(ack, CN_MSG_PEER_JOINED_ACK);
    memcpy(ack + CN_HEADER_SIZE, c->session_token, CN_SESSION_TOKEN_LEN);
    cn_write_u16(ack + CN_HEADER_SIZE + CN_SESSION_TOKEN_LEN, peer_id);
    cn_udp_send(c->sock, c->sock_is_ipv6, &c->server_addr, ack, sizeof(ack));
}

void coopnet_config_init(coopnet_config_t *cfg) {
    if (!cfg) return;
    memset(cfg, 0, sizeof(*cfg));
    cfg->server_port = 27800;
    cfg->punch_timeout_ms = 2500;
    cfg->p2p_upgrade_window_ms = 20000;
    cfg->force_relay = false;
}

static void push_event(coopnet_client_t *c, const coopnet_event_t *ev) {
    if (c->ev_count >= CN_EVENT_QUEUE_CAP) {
        c->ev_head = (c->ev_head + 1) % CN_EVENT_QUEUE_CAP;
        c->ev_count--;
    }
    c->ev_queue[c->ev_tail] = *ev;
    c->ev_tail = (c->ev_tail + 1) % CN_EVENT_QUEUE_CAP;
    c->ev_count++;
}

static void push_packet(coopnet_client_t *c, uint16_t peer_id, const uint8_t *data, size_t len) {
    if (len == 0 || len > COOPNET_MAX_PAYLOAD_SIZE) return;
    if (c->pkt_count >= CN_PKT_QUEUE_CAP) {
        c->pkt_head = (c->pkt_head + 1) % CN_PKT_QUEUE_CAP;
        c->pkt_count--;
    }
    cn_pkt_entry_t *e = &c->pkt_queue[c->pkt_tail];
    e->peer_id = peer_id;
    e->len = (uint16_t)len;
    memcpy(e->data, data, len);
    c->pkt_tail = (c->pkt_tail + 1) % CN_PKT_QUEUE_CAP;
    c->pkt_count++;
}

static cn_peer_t *find_peer(coopnet_client_t *c, uint16_t peer_id) {
    for (int i = 0; i < COOPNET_MAX_PEERS; ++i) {
        if (c->peers[i].active && c->peers[i].peer_id == peer_id) {
            return &c->peers[i];
        }
    }
    return NULL;
}

static cn_peer_t *find_peer_by_punch(coopnet_client_t *c, uint16_t peer_id, const uint8_t token[CN_PUNCH_TOKEN_LEN]) {
    cn_peer_t *p = find_peer(c, peer_id);
    if (!p) return NULL;
    if (memcmp(p->punch_token, token, CN_PUNCH_TOKEN_LEN) != 0) return NULL;
    return p;
}

static void set_peer_state(coopnet_client_t *c, cn_peer_t *p, coopnet_conn_state_t new_state) {
    if (p->state == new_state) return;
    p->state = new_state;
    coopnet_event_t ev;
    memset(&ev, 0, sizeof(ev));
    ev.type = COOPNET_EVENT_PEER_STATE_CHANGED;
    ev.peer_id = p->peer_id;
    ev.state = new_state;
    push_event(c, &ev);
}

static void clear_peers(coopnet_client_t *c) {
    memset(c->peers, 0, sizeof(c->peers));
}

static cn_peer_t *add_peer(coopnet_client_t *c,
                           uint16_t peer_id,
                           const cn_addr_t *pub,
                           const cn_addr_t *loc,
                           const uint8_t punch_token[CN_PUNCH_TOKEN_LEN],
                           uint64_t now) {
    cn_peer_t *p = find_peer(c, peer_id);
    if (!p) {
        for (int i = 0; i < COOPNET_MAX_PEERS; ++i) {
            if (!c->peers[i].active) {
                p = &c->peers[i];
                break;
            }
        }
    }
    if (!p) return NULL;

    memset(p, 0, sizeof(*p));
    p->active = true;
    p->peer_id = peer_id;
    p->public_addr = *pub;
    p->local_addr = *loc;
    memcpy(p->punch_token, punch_token, CN_PUNCH_TOKEN_LEN);
    p->punch_start_ms = now;
    p->last_punch_sent_ms = 0;
    p->last_direct_recv_ms = now;
    p->upgrade_until_ms = now + c->punch_timeout_ms + c->p2p_upgrade_window_ms;

    uint8_t my_family = c->sock_is_ipv6 ? 6 : 4;
    if (c->server_addr.family == 4 && pub->family == 4) {
        p->compatible_family = true;
    } else if (pub->family == 6 && my_family == 6) {
        p->compatible_family = true;
    } else {
        p->compatible_family = false;
    }

    if (c->force_relay || !p->compatible_family) {
        p->state = COOPNET_STATE_RELAYED;
        p->upgrade_until_ms = 0;
    } else {
        p->state = COOPNET_STATE_CONNECTING;
    }
    return p;
}

static void send_punch(coopnet_client_t *c, cn_peer_t *p, uint8_t msg_type, uint32_t seq, const cn_addr_t *dst) {
    if (c->drop_p2p || c->force_relay || !dst || dst->family == 0) return;
    uint8_t buf[CN_HEADER_SIZE + CN_PUNCH_TOKEN_LEN + 2 + 4];
    cn_write_header(buf, msg_type);
    memcpy(buf + CN_HEADER_SIZE, p->punch_token, CN_PUNCH_TOKEN_LEN);
    cn_write_u16(buf + CN_HEADER_SIZE + CN_PUNCH_TOKEN_LEN, c->local_peer_id);
    cn_write_u32(buf + CN_HEADER_SIZE + CN_PUNCH_TOKEN_LEN + 2, seq);
    cn_udp_send(c->sock, c->sock_is_ipv6, dst, buf, sizeof(buf));
}

static void send_punch_probes(coopnet_client_t *c, cn_peer_t *p, uint64_t now) {
    p->last_punch_sent_ms = now;
    p->punch_seq++;
    if (p->has_active_p2p_addr) {
        send_punch(c, p, CN_MSG_PUNCH_PING, p->punch_seq, &p->active_p2p_addr);
    } else {
        send_punch(c, p, CN_MSG_PUNCH_PING, p->punch_seq, &p->public_addr);
        if (!cn_addr_is_unspecified(&p->local_addr) &&
            p->local_addr.family == p->public_addr.family &&
            !cn_addr_eq(&p->local_addr, &p->public_addr)) {
            send_punch(c, p, CN_MSG_PUNCH_PING, p->punch_seq, &p->local_addr);
        }
    }
}

coopnet_client_t *coopnet_create(const coopnet_config_t *cfg) {
    if (!cfg || !cfg->server_host || !coopnet_is_valid_game_id(cfg->game_id)) {
        return NULL;
    }
    if (!cn_net_init()) return NULL;

    cn_addr_t srv;
    if (!cn_resolve_host(cfg->server_host, cfg->server_port, &srv)) {
        return NULL;
    }

    bool sock_is_ipv6 = false;
    bool prefer_ipv6 = (srv.family == 6);
    coopnet_sock_t sock = cn_udp_open(cfg->local_port, prefer_ipv6, &sock_is_ipv6);
    if (sock == COOPNET_INVALID_SOCK) return NULL;

    /* If server resolved to IPv6 but OS only gave IPv4 socket, fail cleanly. */
    if (srv.family == 6 && !sock_is_ipv6) {
        cn_udp_close(sock);
        return NULL;
    }

    coopnet_client_t *c = (coopnet_client_t *)calloc(1, sizeof(*c));
    if (!c) {
        cn_udp_close(sock);
        return NULL;
    }

    c->sock = sock;
    c->sock_is_ipv6 = sock_is_ipv6;
    c->server_addr = srv;
    cn_detect_local_addr(sock, &srv, &c->local_addr);

    strncpy(c->game_id, cfg->game_id, COOPNET_MAX_GAME_ID_LEN);
    c->game_id[COOPNET_MAX_GAME_ID_LEN] = '\0';
    c->punch_timeout_ms = cfg->punch_timeout_ms ? cfg->punch_timeout_ms : 2500;
    c->p2p_upgrade_window_ms = cfg->p2p_upgrade_window_ms ? cfg->p2p_upgrade_window_ms : 20000;
    c->force_relay = cfg->force_relay;
    c->next_req_id = 1;
    return c;
}

void coopnet_destroy(coopnet_client_t *c) {
    if (!c) return;
    if (c->in_room) {
        coopnet_leave_room(c);
    }
    cn_udp_close(c->sock);
    free(c);
}

uint32_t coopnet_create_room(coopnet_client_t *c,
                             uint8_t max_players,
                             bool is_public,
                             const char *room_name,
                             const char *description) {
    if (!c || max_players < 2 || max_players > 32) return 0;
    if (!description) description = "";
    if (!coopnet_is_valid_room_text(room_name, 1, COOPNET_MAX_ROOM_NAME_LEN)) return 0;
    if (!coopnet_is_valid_room_text(description, 0, COOPNET_MAX_DESC_LEN)) return 0;

    uint32_t req_id = c->next_req_id++;
    if (c->next_req_id == 0) c->next_req_id = 1;

    uint8_t buf[COOPNET_MAX_PACKET_SIZE];
    cn_write_header(buf, CN_MSG_CREATE_ROOM);
    size_t pos = CN_HEADER_SIZE;
    cn_write_u32(buf + pos, req_id);
    pos += 4;
    if (!cn_encode_str(buf, sizeof(buf), &pos, c->game_id)) return 0;
    buf[pos++] = max_players;
    buf[pos++] = is_public ? CN_FLAG_IS_PUBLIC : 0;
    if (!cn_encode_str(buf, sizeof(buf), &pos, room_name)) return 0;
    if (!cn_encode_str(buf, sizeof(buf), &pos, description)) return 0;
    size_t alen = cn_encode_addr(buf + pos, sizeof(buf) - pos, &c->local_addr);
    if (alen == 0) return 0;
    pos += alen;

    if (!send_reliable_control(c, req_id, buf, pos)) return 0;
    return req_id;
}

uint32_t coopnet_join_room(coopnet_client_t *c, const char *room_code) {
    if (!c || !room_code || strlen(room_code) != COOPNET_ROOM_CODE_LEN) return 0;
    char upper[COOPNET_ROOM_CODE_LEN];
    for (int i = 0; i < COOPNET_ROOM_CODE_LEN; ++i) {
        unsigned char ch = (unsigned char)room_code[i];
        if (!isalnum(ch)) return 0;
        upper[i] = (char)toupper(ch);
    }

    uint32_t req_id = c->next_req_id++;
    if (c->next_req_id == 0) c->next_req_id = 1;

    uint8_t buf[COOPNET_MAX_PACKET_SIZE];
    cn_write_header(buf, CN_MSG_JOIN_ROOM);
    size_t pos = CN_HEADER_SIZE;
    cn_write_u32(buf + pos, req_id);
    pos += 4;
    if (!cn_encode_str(buf, sizeof(buf), &pos, c->game_id)) return 0;
    memcpy(buf + pos, upper, COOPNET_ROOM_CODE_LEN);
    pos += COOPNET_ROOM_CODE_LEN;
    size_t alen = cn_encode_addr(buf + pos, sizeof(buf) - pos, &c->local_addr);
    if (alen == 0) return 0;
    pos += alen;

    if (!send_reliable_control(c, req_id, buf, pos)) return 0;
    return req_id;
}

uint32_t coopnet_list_rooms(coopnet_client_t *c, uint16_t page) {
    if (!c) return 0;
    uint32_t req_id = c->next_req_id++;
    if (c->next_req_id == 0) c->next_req_id = 1;

    uint8_t buf[128];
    cn_write_header(buf, CN_MSG_LIST_ROOMS);
    size_t pos = CN_HEADER_SIZE;
    cn_write_u32(buf + pos, req_id);
    pos += 4;
    if (!cn_encode_str(buf, sizeof(buf), &pos, c->game_id)) return 0;
    cn_write_u16(buf + pos, page);
    pos += 2;

    if (!send_reliable_control(c, req_id, buf, pos)) return 0;
    return req_id;
}

uint32_t coopnet_update_room(coopnet_client_t *c, const coopnet_room_update_t *update) {
    if (!c || !c->in_room || !c->is_host || !update) return 0;
    uint8_t mask = (uint8_t)(update->mask & (COOPNET_UPDATE_MAX_PLAYERS |
                                             COOPNET_UPDATE_IS_PUBLIC |
                                             COOPNET_UPDATE_ROOM_NAME |
                                             COOPNET_UPDATE_DESCRIPTION));
    if (mask == 0) return 0;

    if ((mask & COOPNET_UPDATE_MAX_PLAYERS) &&
        (update->max_players < 2 || update->max_players > 32)) {
        return 0;
    }
    if ((mask & COOPNET_UPDATE_ROOM_NAME) &&
        !coopnet_is_valid_room_text(update->room_name, 1, COOPNET_MAX_ROOM_NAME_LEN)) {
        return 0;
    }
    const char *desc = update->description ? update->description : "";
    if ((mask & COOPNET_UPDATE_DESCRIPTION) &&
        !coopnet_is_valid_room_text(desc, 0, COOPNET_MAX_DESC_LEN)) {
        return 0;
    }

    uint32_t req_id = c->next_req_id++;
    if (c->next_req_id == 0) c->next_req_id = 1;

    uint8_t buf[COOPNET_MAX_PACKET_SIZE];
    cn_write_header(buf, CN_MSG_UPDATE_ROOM);
    size_t pos = CN_HEADER_SIZE;
    cn_write_u32(buf + pos, req_id);
    pos += 4;
    memcpy(buf + pos, c->session_token, CN_SESSION_TOKEN_LEN);
    pos += CN_SESSION_TOKEN_LEN;
    buf[pos++] = mask;

    if (mask & COOPNET_UPDATE_MAX_PLAYERS) {
        buf[pos++] = update->max_players;
    }
    if (mask & COOPNET_UPDATE_IS_PUBLIC) {
        buf[pos++] = update->is_public ? CN_FLAG_IS_PUBLIC : 0;
    }
    if (mask & COOPNET_UPDATE_ROOM_NAME) {
        if (!cn_encode_str(buf, sizeof(buf), &pos, update->room_name)) return 0;
    }
    if (mask & COOPNET_UPDATE_DESCRIPTION) {
        if (!cn_encode_str(buf, sizeof(buf), &pos, desc)) return 0;
    }

    if (!send_reliable_control(c, req_id, buf, pos)) return 0;
    return req_id;
}

void coopnet_leave_room(coopnet_client_t *c) {
    if (!c) return;
    c->has_pending_req = false;
    if (!c->in_room) return;
    uint8_t buf[CN_HEADER_SIZE + CN_SESSION_TOKEN_LEN];
    cn_write_header(buf, CN_MSG_LEAVE_ROOM);
    memcpy(buf + CN_HEADER_SIZE, c->session_token, CN_SESSION_TOKEN_LEN);
    cn_udp_send(c->sock, c->sock_is_ipv6, &c->server_addr, buf, sizeof(buf));
    c->in_room = false;
    c->is_host = false;
    c->room_code[0] = '\0';
    memset(c->session_token, 0, sizeof(c->session_token));
    clear_peers(c);
}

static void handle_packet(coopnet_client_t *c, const uint8_t *buf, size_t len, const cn_addr_t *src, uint64_t now) {
    if (len < CN_HEADER_SIZE || len > COOPNET_MAX_PACKET_SIZE) return;
    if (buf[0] != CN_MAGIC_0 || buf[1] != CN_MAGIC_1 ||
        buf[2] != CN_MAGIC_2 || buf[3] != CN_MAGIC_3 ||
        buf[4] != CN_VERSION) {
        return;
    }

    uint8_t msg_type = buf[5];
    size_t pos = CN_HEADER_SIZE;
    coopnet_event_t ev;
    memset(&ev, 0, sizeof(ev));

    switch (msg_type) {
    case CN_MSG_ROOM_CREATED: {
        if (len < pos + 4 + COOPNET_ROOM_CODE_LEN + CN_SESSION_TOKEN_LEN + 2) return;
        uint32_t req_id = cn_read_u32(buf + pos); pos += 4;
        clear_pending_req(c, req_id);
        memcpy(c->room_code, buf + pos, COOPNET_ROOM_CODE_LEN);
        c->room_code[COOPNET_ROOM_CODE_LEN] = '\0';
        pos += COOPNET_ROOM_CODE_LEN;
        memcpy(c->session_token, buf + pos, CN_SESSION_TOKEN_LEN); pos += CN_SESSION_TOKEN_LEN;
        c->local_peer_id = cn_read_u16(buf + pos); pos += 2;
        c->in_room = true;
        c->is_host = true;
        c->last_keepalive_ms = now;
        clear_peers(c);

        ev.type = COOPNET_EVENT_ROOM_CREATED;
        ev.req_id = req_id;
        ev.peer_id = c->local_peer_id;
        memcpy(ev.room_code, c->room_code, COOPNET_ROOM_CODE_LEN + 1);
        push_event(c, &ev);
        break;
    }

    case CN_MSG_ROOM_JOINED: {
        if (len < pos + 4 + COOPNET_ROOM_CODE_LEN + CN_SESSION_TOKEN_LEN + 4) return;
        uint32_t req_id = cn_read_u32(buf + pos); pos += 4;
        clear_pending_req(c, req_id);
        char code[COOPNET_ROOM_CODE_LEN + 1];
        memcpy(code, buf + pos, COOPNET_ROOM_CODE_LEN);
        code[COOPNET_ROOM_CODE_LEN] = '\0';
        pos += COOPNET_ROOM_CODE_LEN;
        uint8_t token[CN_SESSION_TOKEN_LEN];
        memcpy(token, buf + pos, CN_SESSION_TOKEN_LEN); pos += CN_SESSION_TOKEN_LEN;
        uint16_t my_peer_id = cn_read_u16(buf + pos); pos += 2;
        uint16_t host_peer_id = cn_read_u16(buf + pos); pos += 2;
        cn_addr_t host_pub, host_loc, my_pub;
        if (!cn_decode_addr(buf, len, &pos, &host_pub)) return;
        if (!cn_decode_addr(buf, len, &pos, &host_loc)) return;
        if (len - pos < CN_PUNCH_TOKEN_LEN) return;
        uint8_t punch_tok[CN_PUNCH_TOKEN_LEN];
        memcpy(punch_tok, buf + pos, CN_PUNCH_TOKEN_LEN); pos += CN_PUNCH_TOKEN_LEN;
        if (!cn_decode_addr(buf, len, &pos, &my_pub)) return;

        c->in_room = true;
        c->is_host = false;
        c->local_peer_id = my_peer_id;
        memcpy(c->room_code, code, COOPNET_ROOM_CODE_LEN + 1);
        memcpy(c->session_token, token, CN_SESSION_TOKEN_LEN);
        c->last_keepalive_ms = now;
        clear_peers(c);

        cn_peer_t *host = add_peer(c, host_peer_id, &host_pub, &host_loc, punch_tok, now);
        if (host && host->state == COOPNET_STATE_CONNECTING) {
            send_punch_probes(c, host, now);
        }

        ev.type = COOPNET_EVENT_ROOM_JOINED;
        ev.req_id = req_id;
        ev.peer_id = my_peer_id;
        ev.state = host ? host->state : COOPNET_STATE_DISCONNECTED;
        memcpy(ev.room_code, c->room_code, COOPNET_ROOM_CODE_LEN + 1);
        push_event(c, &ev);
        break;
    }

    case CN_MSG_PEER_JOINED: {
        if (len < pos + 2) return;
        uint16_t pid = cn_read_u16(buf + pos); pos += 2;
        cn_addr_t pub, loc;
        if (!cn_decode_addr(buf, len, &pos, &pub)) return;
        if (!cn_decode_addr(buf, len, &pos, &loc)) return;
        if (len - pos < CN_PUNCH_TOKEN_LEN) return;
        uint8_t punch_tok[CN_PUNCH_TOKEN_LEN];
        memcpy(punch_tok, buf + pos, CN_PUNCH_TOKEN_LEN); pos += CN_PUNCH_TOKEN_LEN;

        /* Always acknowledge PEER_JOINED and deduplicate retransmissions. */
        if (c->in_room) {
            send_peer_joined_ack(c, pid);
        }
        if (find_peer_by_punch(c, pid, punch_tok) != NULL) {
            return;
        }

        cn_peer_t *p = add_peer(c, pid, &pub, &loc, punch_tok, now);
        if (p && p->state == COOPNET_STATE_CONNECTING) {
            send_punch_probes(c, p, now);
        }

        ev.type = COOPNET_EVENT_PEER_JOINED;
        ev.peer_id = pid;
        ev.state = p ? p->state : COOPNET_STATE_DISCONNECTED;
        push_event(c, &ev);
        break;
    }

    case CN_MSG_PEER_LEFT: {
        if (len < pos + 3) return;
        uint16_t pid = cn_read_u16(buf + pos); pos += 2;
        uint8_t reason = buf[pos++];
        cn_peer_t *p = find_peer(c, pid);
        if (p) p->active = false;
        if (reason == COOPNET_LEAVE_HOST_CLOSED || (!c->is_host && pid == COOPNET_HOST_PEER_ID)) {
            c->in_room = false;
            c->room_code[0] = '\0';
            clear_peers(c);
        }
        ev.type = COOPNET_EVENT_PEER_LEFT;
        ev.peer_id = pid;
        ev.leave_reason = (coopnet_leave_reason_t)reason;
        push_event(c, &ev);
        break;
    }

    case CN_MSG_ROOM_LIST: {
        if (len < pos + 9) return;
        uint32_t req_id = cn_read_u32(buf + pos); pos += 4;
        clear_pending_req(c, req_id);
        uint16_t total = cn_read_u16(buf + pos); pos += 2;
        uint16_t page = cn_read_u16(buf + pos); pos += 2;
        uint8_t count = buf[pos++];
        for (uint8_t i = 0; i < count; ++i) {
            if (len - pos < COOPNET_ROOM_CODE_LEN + 2) return;
            coopnet_event_t entry_ev;
            memset(&entry_ev, 0, sizeof(entry_ev));
            entry_ev.type = COOPNET_EVENT_ROOM_LIST_ENTRY;
            entry_ev.req_id = req_id;
            entry_ev.total_rooms = total;
            entry_ev.page = page;
            memcpy(entry_ev.room_info.room_code, buf + pos, COOPNET_ROOM_CODE_LEN);
            entry_ev.room_info.room_code[COOPNET_ROOM_CODE_LEN] = '\0';
            pos += COOPNET_ROOM_CODE_LEN;
            entry_ev.room_info.current_players = buf[pos++];
            entry_ev.room_info.max_players = buf[pos++];
            if (!cn_decode_str(buf, len, &pos, entry_ev.room_info.room_name, sizeof(entry_ev.room_info.room_name))) return;
            if (!cn_decode_str(buf, len, &pos, entry_ev.room_info.description, sizeof(entry_ev.room_info.description))) return;
            push_event(c, &entry_ev);
        }
        ev.type = COOPNET_EVENT_ROOM_LIST_DONE;
        ev.req_id = req_id;
        ev.total_rooms = total;
        ev.page = page;
        push_event(c, &ev);
        break;
    }

    case CN_MSG_ROOM_UPDATED: {
        if (len < pos + 4) return;
        uint32_t req_id = cn_read_u32(buf + pos);
        clear_pending_req(c, req_id);
        ev.type = COOPNET_EVENT_ROOM_UPDATED;
        ev.req_id = req_id;
        push_event(c, &ev);
        break;
    }

    case CN_MSG_ERROR: {
        if (len < pos + 5) return;
        ev.type = COOPNET_EVENT_ERROR;
        ev.req_id = cn_read_u32(buf + pos); pos += 4;
        clear_pending_req(c, ev.req_id);
        ev.error = (coopnet_error_t)buf[pos];
        push_event(c, &ev);
        break;
    }

    case CN_MSG_PUNCH_PING: {
        if (c->drop_p2p || c->force_relay) return;
        if (len < pos + CN_PUNCH_TOKEN_LEN + 2 + 4) return;
        const uint8_t *tok = buf + pos; pos += CN_PUNCH_TOKEN_LEN;
        uint16_t from_id = cn_read_u16(buf + pos); pos += 2;
        uint32_t seq = cn_read_u32(buf + pos);
        cn_peer_t *p = find_peer_by_punch(c, from_id, tok);
        if (!p) return;
        p->active_p2p_addr = *src;
        p->has_active_p2p_addr = true;
        p->last_direct_recv_ms = now;
        send_punch(c, p, CN_MSG_PUNCH_PONG, seq, src);
        break;
    }

    case CN_MSG_PUNCH_PONG: {
        if (c->drop_p2p || c->force_relay) return;
        if (len < pos + CN_PUNCH_TOKEN_LEN + 2 + 4) return;
        const uint8_t *tok = buf + pos; pos += CN_PUNCH_TOKEN_LEN;
        uint16_t from_id = cn_read_u16(buf + pos);
        cn_peer_t *p = find_peer_by_punch(c, from_id, tok);
        if (!p) return;
        p->active_p2p_addr = *src;
        p->has_active_p2p_addr = true;
        p->last_direct_recv_ms = now;
        set_peer_state(c, p, COOPNET_STATE_DIRECT_P2P);
        break;
    }

    case CN_MSG_P2P_DATA: {
        if (c->drop_p2p || c->force_relay) return;
        if (len < pos + CN_PUNCH_TOKEN_LEN + 2) return;
        const uint8_t *tok = buf + pos; pos += CN_PUNCH_TOKEN_LEN;
        uint16_t from_id = cn_read_u16(buf + pos); pos += 2;
        cn_peer_t *p = find_peer_by_punch(c, from_id, tok);
        if (!p) return;
        p->active_p2p_addr = *src;
        p->has_active_p2p_addr = true;
        p->last_direct_recv_ms = now;
        set_peer_state(c, p, COOPNET_STATE_DIRECT_P2P);
        push_packet(c, from_id, buf + pos, len - pos);
        break;
    }

    case CN_MSG_RELAY_DATA: {
        if (len < pos + CN_SESSION_TOKEN_LEN + 2) return;
        if (!c->in_room) return;
        if (memcmp(buf + pos, c->session_token, CN_SESSION_TOKEN_LEN) != 0) return;
        pos += CN_SESSION_TOKEN_LEN;
        uint16_t from_id = cn_read_u16(buf + pos); pos += 2;
        if (!find_peer(c, from_id)) return;
        push_packet(c, from_id, buf + pos, len - pos);
        break;
    }

    default:
        break;
    }
}

void coopnet_tick(coopnet_client_t *c) {
    if (!c) return;
    uint64_t now = cn_now_ms();

    uint8_t buf[COOPNET_MAX_PACKET_SIZE];
    cn_addr_t src;
    for (int i = 0; i < 64; ++i) {
        int n = cn_udp_recv(c->sock, buf, sizeof(buf), &src);
        if (n <= 0) break;
        handle_packet(c, buf, (size_t)n, &src, now);
    }

    /* Reliable control request retry / timeout. */
    if (c->has_pending_req && now >= c->pending_req_next_ms) {
        if (c->pending_req_retries_left > 0) {
            c->pending_req_retries_left--;
            c->pending_req_next_ms = now + CN_CTRL_RETRY_INTERVAL_MS;
            cn_udp_send(c->sock, c->sock_is_ipv6, &c->server_addr,
                        c->pending_req_buf, c->pending_req_len);
        } else {
            uint32_t req_id = c->pending_req_id;
            c->has_pending_req = false;
            coopnet_event_t ev;
            memset(&ev, 0, sizeof(ev));
            ev.type = COOPNET_EVENT_ERROR;
            ev.req_id = req_id;
            ev.error = COOPNET_ERR_TIMEOUT;
            push_event(c, &ev);
        }
    }

    if (!c->in_room) return;

    /* Periodic keepalive to signaling/lobby server. */
    if (now - c->last_keepalive_ms >= CN_KEEPALIVE_INTERVAL_MS) {
        c->last_keepalive_ms = now;
        uint8_t ka[CN_HEADER_SIZE + CN_SESSION_TOKEN_LEN];
        cn_write_header(ka, CN_MSG_KEEPALIVE);
        memcpy(ka + CN_HEADER_SIZE, c->session_token, CN_SESSION_TOKEN_LEN);
        cn_udp_send(c->sock, c->sock_is_ipv6, &c->server_addr, ka, sizeof(ka));
    }

    /* Drive per-peer hole punching, relay fallback, and background P2P upgrade. */
    for (int i = 0; i < COOPNET_MAX_PEERS; ++i) {
        cn_peer_t *p = &c->peers[i];
        if (!p->active) continue;

        if (c->force_relay || !p->compatible_family) {
            if (p->state != COOPNET_STATE_RELAYED) {
                set_peer_state(c, p, COOPNET_STATE_RELAYED);
            }
            continue;
        }

        if (p->state == COOPNET_STATE_CONNECTING) {
            if (now - p->punch_start_ms >= c->punch_timeout_ms) {
                set_peer_state(c, p, COOPNET_STATE_RELAYED);
                p->last_punch_sent_ms = now;
            } else if (now - p->last_punch_sent_ms >= CN_PUNCH_INTERVAL_MS) {
                send_punch_probes(c, p, now);
            }
        } else if (p->state == COOPNET_STATE_RELAYED) {
            if (p->upgrade_until_ms > now && now - p->last_punch_sent_ms >= CN_UPGRADE_INTERVAL_MS) {
                send_punch_probes(c, p, now);
            }
        } else if (p->state == COOPNET_STATE_DIRECT_P2P) {
            if (now - p->last_direct_recv_ms >= CN_P2P_STALE_MS) {
                p->has_active_p2p_addr = false;
                p->upgrade_until_ms = now + c->p2p_upgrade_window_ms;
                p->last_punch_sent_ms = now;
                set_peer_state(c, p, COOPNET_STATE_RELAYED);
            } else if (now - p->last_direct_recv_ms >= CN_P2P_KEEPALIVE_MS &&
                       now - p->last_punch_sent_ms >= CN_P2P_KEEPALIVE_MS) {
                send_punch_probes(c, p, now);
            }
        }
    }
}

bool coopnet_send_packet(coopnet_client_t *c, uint16_t peer_id, const void *data, size_t len) {
    if (!c || !c->in_room || !data || len == 0 || len > COOPNET_MAX_PAYLOAD_SIZE) return false;
    cn_peer_t *p = find_peer(c, peer_id);
    if (!p) return false;

    uint8_t buf[COOPNET_MAX_PACKET_SIZE];
    if (p->state == COOPNET_STATE_DIRECT_P2P && p->has_active_p2p_addr && !c->drop_p2p && !c->force_relay) {
        cn_write_header(buf, CN_MSG_P2P_DATA);
        memcpy(buf + CN_HEADER_SIZE, p->punch_token, CN_PUNCH_TOKEN_LEN);
        cn_write_u16(buf + CN_HEADER_SIZE + CN_PUNCH_TOKEN_LEN, c->local_peer_id);
        memcpy(buf + CN_HEADER_SIZE + CN_PUNCH_TOKEN_LEN + 2, data, len);
        return cn_udp_send(c->sock, c->sock_is_ipv6, &p->active_p2p_addr, buf,
                           CN_HEADER_SIZE + CN_PUNCH_TOKEN_LEN + 2 + len);
    }

    /* Fallback / initial path: authenticated server relay. */
    cn_write_header(buf, CN_MSG_RELAY_DATA);
    memcpy(buf + CN_HEADER_SIZE, c->session_token, CN_SESSION_TOKEN_LEN);
    cn_write_u16(buf + CN_HEADER_SIZE + CN_SESSION_TOKEN_LEN, peer_id);
    memcpy(buf + CN_HEADER_SIZE + CN_SESSION_TOKEN_LEN + 2, data, len);
    return cn_udp_send(c->sock, c->sock_is_ipv6, &c->server_addr, buf,
                       CN_HEADER_SIZE + CN_SESSION_TOKEN_LEN + 2 + len);
}

size_t coopnet_poll_packet(coopnet_client_t *c, uint16_t *out_peer_id, void *out_buf, size_t buf_cap) {
    if (!c || !out_buf || c->pkt_count == 0) return 0;
    cn_pkt_entry_t *e = &c->pkt_queue[c->pkt_head];
    size_t copy_len = (e->len < buf_cap) ? e->len : buf_cap;
    memcpy(out_buf, e->data, copy_len);
    if (out_peer_id) *out_peer_id = e->peer_id;
    c->pkt_head = (c->pkt_head + 1) % CN_PKT_QUEUE_CAP;
    c->pkt_count--;
    return copy_len;
}

bool coopnet_poll_event(coopnet_client_t *c, coopnet_event_t *out_event) {
    if (!c || !out_event || c->ev_count == 0) return false;
    *out_event = c->ev_queue[c->ev_head];
    c->ev_head = (c->ev_head + 1) % CN_EVENT_QUEUE_CAP;
    c->ev_count--;
    return true;
}

coopnet_conn_state_t coopnet_get_peer_state(const coopnet_client_t *c, uint16_t peer_id) {
    if (!c) return COOPNET_STATE_DISCONNECTED;
    for (int i = 0; i < COOPNET_MAX_PEERS; ++i) {
        if (c->peers[i].active && c->peers[i].peer_id == peer_id) {
            return c->peers[i].state;
        }
    }
    return COOPNET_STATE_DISCONNECTED;
}

coopnet_conn_state_t coopnet_get_connection_state(const coopnet_client_t *c) {
    if (!c || !c->in_room) return COOPNET_STATE_DISCONNECTED;
    if (!c->is_host) {
        return coopnet_get_peer_state(c, COOPNET_HOST_PEER_ID);
    }
    bool any_peer = false;
    bool any_relayed = false;
    bool any_connecting = false;
    for (int i = 0; i < COOPNET_MAX_PEERS; ++i) {
        if (!c->peers[i].active) continue;
        any_peer = true;
        if (c->peers[i].state == COOPNET_STATE_CONNECTING) any_connecting = true;
        else if (c->peers[i].state == COOPNET_STATE_RELAYED) any_relayed = true;
    }
    if (!any_peer) return COOPNET_STATE_CONNECTING;
    if (any_connecting) return COOPNET_STATE_CONNECTING;
    if (any_relayed) return COOPNET_STATE_RELAYED;
    return COOPNET_STATE_DIRECT_P2P;
}

bool coopnet_get_room_code(const coopnet_client_t *c, char out_code[COOPNET_ROOM_CODE_LEN + 1]) {
    if (!c || !c->in_room || !out_code) return false;
    memcpy(out_code, c->room_code, COOPNET_ROOM_CODE_LEN + 1);
    return true;
}

uint16_t coopnet_get_local_peer_id(const coopnet_client_t *c) {
    return c ? c->local_peer_id : 0;
}

bool coopnet_is_host(const coopnet_client_t *c) {
    return c ? c->is_host : false;
}

void coopnet_set_drop_p2p(coopnet_client_t *c, bool drop) {
    if (c) c->drop_p2p = drop;
}
