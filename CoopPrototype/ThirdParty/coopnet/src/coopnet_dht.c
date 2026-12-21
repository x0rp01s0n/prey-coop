#include "coopnet_internal.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static const char *DHT_BOOTSTRAP_HOSTS[] = {
    "router.bittorrent.com",
    "dht.transmissionbt.com",
    "router.utorrent.com"
};

#define DHT_BOOTSTRAP_PORT 6881
#define DHT_MAX_NODES      128

typedef struct dht_node {
    uint8_t   id[20];
    cn_addr_t addr;
    bool      queried;
    bool      has_id;
} dht_node_t;

/* Simple bencode parser to extract BEP 44 `r` fields (`k`, `seq`, `sig`, `v`, `nodes`). */
static bool bc_read_int(const uint8_t *buf, size_t len, size_t *pos, int64_t *out) {
    if (*pos >= len || buf[*pos] != 'i') return false;
    (*pos)++;
    bool neg = false;
    if (*pos < len && buf[*pos] == '-') { neg = true; (*pos)++; }
    if (*pos >= len || buf[*pos] < '0' || buf[*pos] > '9') return false;
    int64_t val = 0;
    while (*pos < len && buf[*pos] >= '0' && buf[*pos] <= '9') {
        val = val * 10 + (buf[*pos] - '0');
        (*pos)++;
    }
    if (*pos >= len || buf[*pos] != 'e') return false;
    (*pos)++;
    *out = neg ? -val : val;
    return true;
}

static bool bc_read_bytes(const uint8_t *buf, size_t len, size_t *pos, const uint8_t **out_ptr, size_t *out_len) {
    if (*pos >= len || buf[*pos] < '0' || buf[*pos] > '9') return false;
    size_t slen = 0;
    while (*pos < len && buf[*pos] >= '0' && buf[*pos] <= '9') {
        slen = slen * 10 + (size_t)(buf[*pos] - '0');
        (*pos)++;
        if (slen > len) return false;
    }
    if (*pos >= len || buf[*pos] != ':') return false;
    (*pos)++;
    if (len - *pos < slen) return false;
    *out_ptr = buf + *pos;
    *out_len = slen;
    *pos += slen;
    return true;
}

static bool bc_skip(const uint8_t *buf, size_t len, size_t *pos, int depth) {
    if (depth > 16 || *pos >= len) return false;
    uint8_t ch = buf[*pos];
    if (ch == 'i') {
        int64_t dummy = 0;
        return bc_read_int(buf, len, pos, &dummy);
    }
    if (ch == 'l') {
        (*pos)++;
        while (*pos < len && buf[*pos] != 'e') {
            if (!bc_skip(buf, len, pos, depth + 1)) return false;
        }
        if (*pos >= len) return false;
        (*pos)++;
        return true;
    }
    if (ch == 'd') {
        (*pos)++;
        while (*pos < len && buf[*pos] != 'e') {
            const uint8_t *kp = NULL; size_t kl = 0;
            if (!bc_read_bytes(buf, len, pos, &kp, &kl)) return false;
            if (!bc_skip(buf, len, pos, depth + 1)) return false;
        }
        if (*pos >= len) return false;
        (*pos)++;
        return true;
    }
    if (ch >= '0' && ch <= '9') {
        const uint8_t *sp = NULL; size_t sl = 0;
        return bc_read_bytes(buf, len, pos, &sp, &sl);
    }
    return false;
}

typedef struct bep44_resp {
    const uint8_t *k;     size_t k_len;
    const uint8_t *sig;   size_t sig_len;
    const uint8_t *v;     size_t v_len;
    const uint8_t *nodes; size_t nodes_len;
    bool           has_seq;
    int64_t        seq;
} bep44_resp_t;

static bool parse_bep44_response(const uint8_t *buf, size_t len, bep44_resp_t *out) {
    memset(out, 0, sizeof(*out));
    size_t pos = 0;
    if (len == 0 || buf[pos++] != 'd') return false;
    while (pos < len && buf[pos] != 'e') {
        const uint8_t *kp = NULL; size_t kl = 0;
        if (!bc_read_bytes(buf, len, &pos, &kp, &kl)) return false;
        if (kl == 1 && kp[0] == 'r' && pos < len && buf[pos] == 'd') {
            pos++;
            while (pos < len && buf[pos] != 'e') {
                const uint8_t *rkp = NULL; size_t rkl = 0;
                if (!bc_read_bytes(buf, len, &pos, &rkp, &rkl)) return false;
                if (rkl == 1 && rkp[0] == 'k') {
                    if (!bc_read_bytes(buf, len, &pos, &out->k, &out->k_len)) return false;
                } else if (rkl == 3 && memcmp(rkp, "sig", 3) == 0) {
                    if (!bc_read_bytes(buf, len, &pos, &out->sig, &out->sig_len)) return false;
                } else if (rkl == 1 && rkp[0] == 'v') {
                    if (!bc_read_bytes(buf, len, &pos, &out->v, &out->v_len)) return false;
                } else if (rkl == 5 && memcmp(rkp, "nodes", 5) == 0) {
                    if (!bc_read_bytes(buf, len, &pos, &out->nodes, &out->nodes_len)) return false;
                } else if (rkl == 3 && memcmp(rkp, "seq", 3) == 0) {
                    if (!bc_read_int(buf, len, &pos, &out->seq)) return false;
                    out->has_seq = true;
                } else {
                    if (!bc_skip(buf, len, &pos, 1)) return false;
                }
            }
            if (pos >= len) return false;
            pos++;
        } else {
            if (!bc_skip(buf, len, &pos, 1)) return false;
        }
    }
    return true;
}

static size_t build_get_query(uint8_t *out, uint16_t tx, const uint8_t node_id[20], const uint8_t target[20]) {
    size_t p = 0;
    memcpy(out + p, "d1:ad2:id20:", 12); p += 12;
    memcpy(out + p, node_id, 20); p += 20;
    memcpy(out + p, "6:target20:", 11); p += 11;
    memcpy(out + p, target, 20); p += 20;
    memcpy(out + p, "e1:q3:get1:t2:", 14); p += 14;
    out[p++] = (uint8_t)(tx >> 8);
    out[p++] = (uint8_t)(tx & 0xFF);
    memcpy(out + p, "1:y1:qe", 7); p += 7;
    return p;
}

static bool xor_closer(const uint8_t a[20], const uint8_t b[20], const uint8_t target[20]) {
    for (int i = 0; i < 20; ++i) {
        uint8_t da = a[i] ^ target[i];
        uint8_t db = b[i] ^ target[i];
        if (da != db) return da < db;
    }
    return false;
}

static void add_node(dht_node_t *nodes, size_t *count, const uint8_t id[20], bool has_id, const cn_addr_t *addr) {
    if (addr->family != 4 || addr->port == 0) return;
    for (size_t i = 0; i < *count; ++i) {
        if (cn_addr_eq(&nodes[i].addr, addr)) return;
    }
    if (*count >= DHT_MAX_NODES) return;
    dht_node_t *n = &nodes[(*count)++];
    memset(n, 0, sizeof(*n));
    if (has_id) {
        memcpy(n->id, id, 20);
        n->has_id = true;
    }
    n->addr = *addr;
}

static bool verify_bep44_item(const uint8_t pubkey[32], const bep44_resp_t *r) {
    if (!r->has_seq || r->k_len != 32 || r->sig_len != 64 || r->v_len == 0 || r->v_len > 1000) {
        return false;
    }
    if (memcmp(r->k, pubkey, 32) != 0) {
        return false;
    }
    char prefix[64];
    int plen = snprintf(prefix, sizeof(prefix), "3:seqi%llde1:v%lu:",
                        (long long)r->seq, (unsigned long)r->v_len);
    if (plen <= 0 || (size_t)plen >= sizeof(prefix)) return false;

    uint8_t signable[1088];
    if ((size_t)plen + r->v_len > sizeof(signable)) return false;
    memcpy(signable, prefix, (size_t)plen);
    memcpy(signable + plen, r->v, r->v_len);
    return cn_ed25519_verify(pubkey, signable, (size_t)plen + r->v_len, r->sig);
}

bool coopnet_dht_lookup(const uint8_t pubkey[32],
                        uint32_t timeout_ms,
                        char *out_host, size_t out_host_cap,
                        uint16_t *out_port) {
    if (!pubkey || !out_host || out_host_cap < 2 || !out_port) return false;
    if (!cn_net_init()) return false;
    if (timeout_ms == 0) timeout_ms = 4500;

    uint8_t target[20];
    cn_sha1(pubkey, 32, target);

    /* Derive a deterministic-ish ephemeral node ID from current clock + target. */
    uint8_t id_seed[28];
    uint64_t now = cn_now_ms();
    memcpy(id_seed, target, 20);
    memcpy(id_seed + 20, &now, 8);
    uint8_t node_id[20];
    cn_sha1(id_seed, sizeof(id_seed), node_id);

    bool is_v6 = false;
    coopnet_sock_t sock = cn_udp_open(0, false, &is_v6);
    if (sock == COOPNET_INVALID_SOCK) return false;

    dht_node_t nodes[DHT_MAX_NODES];
    size_t node_count = 0;

    for (size_t i = 0; i < sizeof(DHT_BOOTSTRAP_HOSTS) / sizeof(DHT_BOOTSTRAP_HOSTS[0]); ++i) {
        cn_addr_t baddr;
        if (cn_resolve_host(DHT_BOOTSTRAP_HOSTS[i], DHT_BOOTSTRAP_PORT, &baddr) && baddr.family == 4) {
            add_node(nodes, &node_count, target, false, &baddr);
        }
    }

    uint8_t qbuf[128];
    uint8_t rbuf[2048];
    uint16_t tx = 1;
    uint64_t deadline = cn_now_ms() + timeout_ms;
    uint64_t last_send = 0;

    bool found = false;
    int64_t best_seq = -1;
    char best_host[256] = {0};
    uint16_t best_port = 0;

    while (cn_now_ms() < deadline) {
        uint64_t t = cn_now_ms();
        if (t - last_send >= 120) {
            last_send = t;
            /* Send up to 6 closest unqueried nodes. */
            for (int round = 0; round < 6; ++round) {
                size_t best_idx = DHT_MAX_NODES;
                for (size_t i = 0; i < node_count; ++i) {
                    if (nodes[i].queried) continue;
                    if (best_idx == DHT_MAX_NODES ||
                        (nodes[i].has_id && (!nodes[best_idx].has_id ||
                         xor_closer(nodes[i].id, nodes[best_idx].id, target)))) {
                        best_idx = i;
                    }
                }
                if (best_idx == DHT_MAX_NODES) break;
                nodes[best_idx].queried = true;
                size_t qlen = build_get_query(qbuf, tx++, node_id, target);
                cn_udp_send(sock, false, &nodes[best_idx].addr, qbuf, qlen);
            }
        }

        cn_addr_t src;
        int n = cn_udp_recv(sock, rbuf, sizeof(rbuf), &src);
        if (n > 0) {
            bep44_resp_t resp;
            if (parse_bep44_response(rbuf, (size_t)n, &resp)) {
                if (resp.nodes && resp.nodes_len >= 26) {
                    size_t cnt = resp.nodes_len / 26;
                    for (size_t i = 0; i < cnt; ++i) {
                        const uint8_t *e = resp.nodes + i * 26;
                        cn_addr_t na;
                        memset(&na, 0, sizeof(na));
                        na.family = 4;
                        memcpy(na.ip, e + 20, 4);
                        na.port = (uint16_t)(((uint16_t)e[24] << 8) | e[25]);
                        add_node(nodes, &node_count, e, true, &na);
                    }
                }
                if (verify_bep44_item(pubkey, &resp) && resp.seq > best_seq) {
                    char vstr[1024];
                    if (resp.v_len < sizeof(vstr)) {
                        memcpy(vstr, resp.v, resp.v_len);
                        vstr[resp.v_len] = '\0';
                        char phost[256] = {0};
                        uint16_t pport = 0;
                        if (coopnet_parse_endpoint_json(vstr, phost, sizeof(phost), &pport)) {
                            best_seq = resp.seq;
                            snprintf(best_host, sizeof(best_host), "%s", phost);
                            best_port = pport;
                            found = true;
                            break;
                        }
                    }
                }
            }
        } else {
#ifdef _WIN32
            Sleep(15);
#else
            usleep(15000);
#endif
        }
    }

    cn_udp_close(sock);
    if (found) {
        if (strlen(best_host) + 1 > out_host_cap) return false;
        strcpy(out_host, best_host);
        *out_port = best_port;
        return true;
    }
    return false;
}
