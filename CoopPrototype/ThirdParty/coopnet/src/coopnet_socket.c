#include "coopnet_internal.h"

#include <stdio.h>
#include <string.h>

#ifdef _WIN32
#  ifdef _MSC_VER
#    pragma comment(lib, "ws2_32.lib")
#  endif
static bool g_wsa_initialized = false;
#else
#  include <errno.h>
#  include <fcntl.h>
#  include <time.h>
#endif

bool cn_net_init(void) {
#ifdef _WIN32
    if (!g_wsa_initialized) {
        WSADATA wsa;
        if (WSAStartup(MAKEWORD(2, 2), &wsa) != 0) {
            return false;
        }
        g_wsa_initialized = true;
    }
#endif
    return true;
}

uint64_t cn_now_ms(void) {
#ifdef _WIN32
    return (uint64_t)GetTickCount64();
#else
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000ULL + (uint64_t)(ts.tv_nsec / 1000000ULL);
#endif
}

static bool is_ipv4_mapped(const uint8_t ip6[16]) {
    static const uint8_t prefix[12] = {0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0xFF, 0xFF};
    return memcmp(ip6, prefix, 12) == 0;
}

static void sockaddr_to_cn(const struct sockaddr *sa, cn_addr_t *out) {
    memset(out, 0, sizeof(*out));
    if (sa->sa_family == AF_INET) {
        const struct sockaddr_in *in4 = (const struct sockaddr_in *)sa;
        out->family = 4;
        out->port = ntohs(in4->sin_port);
        memcpy(out->ip, &in4->sin_addr, 4);
    } else if (sa->sa_family == AF_INET6) {
        const struct sockaddr_in6 *in6 = (const struct sockaddr_in6 *)sa;
        const uint8_t *bytes = (const uint8_t *)&in6->sin6_addr;
        if (is_ipv4_mapped(bytes)) {
            out->family = 4;
            out->port = ntohs(in6->sin6_port);
            memcpy(out->ip, bytes + 12, 4);
        } else {
            out->family = 6;
            out->port = ntohs(in6->sin6_port);
            memcpy(out->ip, bytes, 16);
        }
    }
}

static bool cn_to_sockaddr(const cn_addr_t *a, bool sock_is_ipv6, struct sockaddr_storage *ss, socklen_t *out_len) {
    memset(ss, 0, sizeof(*ss));
    if (a->family == 4) {
        if (sock_is_ipv6) {
            struct sockaddr_in6 *in6 = (struct sockaddr_in6 *)ss;
            in6->sin6_family = AF_INET6;
            in6->sin6_port = htons(a->port);
            uint8_t *bytes = (uint8_t *)&in6->sin6_addr;
            bytes[10] = 0xFF;
            bytes[11] = 0xFF;
            memcpy(bytes + 12, a->ip, 4);
            *out_len = sizeof(*in6);
            return true;
        } else {
            struct sockaddr_in *in4 = (struct sockaddr_in *)ss;
            in4->sin_family = AF_INET;
            in4->sin_port = htons(a->port);
            memcpy(&in4->sin_addr, a->ip, 4);
            *out_len = sizeof(*in4);
            return true;
        }
    } else if (a->family == 6 && sock_is_ipv6) {
        struct sockaddr_in6 *in6 = (struct sockaddr_in6 *)ss;
        in6->sin6_family = AF_INET6;
        in6->sin6_port = htons(a->port);
        memcpy(&in6->sin6_addr, a->ip, 16);
        *out_len = sizeof(*in6);
        return true;
    }
    return false;
}

bool cn_resolve_host(const char *host, uint16_t port, cn_addr_t *out) {
    if (!host || host[0] == '\0' || port == 0) return false;
    char port_str[16];
    snprintf(port_str, sizeof(port_str), "%u", (unsigned)port);

    struct addrinfo hints;
    memset(&hints, 0, sizeof(hints));
    hints.ai_family = AF_UNSPEC;
    hints.ai_socktype = SOCK_DGRAM;

    struct addrinfo *res = NULL;
    if (getaddrinfo(host, port_str, &hints, &res) != 0 || !res) {
        return false;
    }

    bool ok = false;
    for (struct addrinfo *p = res; p != NULL; p = p->ai_next) {
        if (p->ai_family == AF_INET || p->ai_family == AF_INET6) {
            sockaddr_to_cn(p->ai_addr, out);
            ok = (out->family == 4 || out->family == 6);
            if (ok) break;
        }
    }
    freeaddrinfo(res);
    return ok;
}

static bool set_nonblocking(coopnet_sock_t sock) {
#ifdef _WIN32
    u_long mode = 1;
    return ioctlsocket(sock, FIONBIO, &mode) == 0;
#else
    int flags = fcntl(sock, F_GETFL, 0);
    if (flags < 0) return false;
    return fcntl(sock, F_SETFL, flags | O_NONBLOCK) == 0;
#endif
}

coopnet_sock_t cn_udp_open(uint16_t local_port, bool prefer_ipv6, bool *out_is_ipv6) {
    *out_is_ipv6 = false;
    coopnet_sock_t sock = COOPNET_INVALID_SOCK;

    if (prefer_ipv6) {
        sock = socket(AF_INET6, SOCK_DGRAM, IPPROTO_UDP);
        if (sock != COOPNET_INVALID_SOCK) {
            int v6only = 0;
            setsockopt(sock, IPPROTO_IPV6, IPV6_V6ONLY, (const char *)&v6only, sizeof(v6only));
            struct sockaddr_in6 addr6;
            memset(&addr6, 0, sizeof(addr6));
            addr6.sin6_family = AF_INET6;
            addr6.sin6_port = htons(local_port);
            addr6.sin6_addr = in6addr_any;
            if (bind(sock, (struct sockaddr *)&addr6, sizeof(addr6)) == 0) {
                if (set_nonblocking(sock)) {
                    *out_is_ipv6 = true;
                    return sock;
                }
            }
            cn_udp_close(sock);
            sock = COOPNET_INVALID_SOCK;
        }
    }

    sock = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
    if (sock == COOPNET_INVALID_SOCK) return COOPNET_INVALID_SOCK;

    struct sockaddr_in addr4;
    memset(&addr4, 0, sizeof(addr4));
    addr4.sin_family = AF_INET;
    addr4.sin_port = htons(local_port);
    addr4.sin_addr.s_addr = htonl(INADDR_ANY);
    if (bind(sock, (struct sockaddr *)&addr4, sizeof(addr4)) != 0 || !set_nonblocking(sock)) {
        cn_udp_close(sock);
        return COOPNET_INVALID_SOCK;
    }

    *out_is_ipv6 = false;
    return sock;
}

void cn_udp_close(coopnet_sock_t sock) {
    if (sock == COOPNET_INVALID_SOCK) return;
#ifdef _WIN32
    closesocket(sock);
#else
    close(sock);
#endif
}

void cn_detect_local_addr(coopnet_sock_t sock, const cn_addr_t *server, cn_addr_t *out_local) {
    memset(out_local, 0, sizeof(*out_local));

    /* Retrieve bound port from the real socket. */
    struct sockaddr_storage bound_ss;
    socklen_t bound_len = sizeof(bound_ss);
    if (getsockname(sock, (struct sockaddr *)&bound_ss, &bound_len) != 0) {
        return;
    }
    cn_addr_t bound_addr;
    sockaddr_to_cn((struct sockaddr *)&bound_ss, &bound_addr);

    /* Probe routing table via unconnected dummy UDP connect to determine LAN IP. */
    int fam = (server->family == 6) ? AF_INET6 : AF_INET;
    coopnet_sock_t probe = socket(fam, SOCK_DGRAM, IPPROTO_UDP);
    if (probe == COOPNET_INVALID_SOCK) return;

    struct sockaddr_storage ss;
    socklen_t sslen = 0;
    if (cn_to_sockaddr(server, server->family == 6, &ss, &sslen)) {
        if (connect(probe, (struct sockaddr *)&ss, sslen) == 0) {
            struct sockaddr_storage ls;
            socklen_t lslen = sizeof(ls);
            if (getsockname(probe, (struct sockaddr *)&ls, &lslen) == 0) {
                sockaddr_to_cn((struct sockaddr *)&ls, out_local);
                out_local->port = bound_addr.port;
            }
        }
    }
    cn_udp_close(probe);
}

bool cn_udp_send(coopnet_sock_t sock, bool sock_is_ipv6, const cn_addr_t *dst, const uint8_t *buf, size_t len) {
    if (!dst || dst->family == 0 || len > COOPNET_MAX_PACKET_SIZE) return false;
    struct sockaddr_storage ss;
    socklen_t sslen = 0;
    if (!cn_to_sockaddr(dst, sock_is_ipv6, &ss, &sslen)) return false;
    int sent = (int)sendto(sock, (const char *)buf, (int)len, 0, (struct sockaddr *)&ss, sslen);
    return sent == (int)len;
}

int cn_udp_recv(coopnet_sock_t sock, uint8_t *buf, size_t cap, cn_addr_t *out_src) {
    struct sockaddr_storage ss;
    socklen_t sslen = sizeof(ss);
    int n = (int)recvfrom(sock, (char *)buf, (int)cap, 0, (struct sockaddr *)&ss, &sslen);
    if (n <= 0) {
#ifdef _WIN32
        int err = WSAGetLastError();
        if (n < 0 && err == WSAEWOULDBLOCK) return 0;
#else
        if (n < 0 && (errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR)) return 0;
#endif
        return -1;
    }
    sockaddr_to_cn((struct sockaddr *)&ss, out_src);
    return n;
}

bool cn_addr_eq(const cn_addr_t *a, const cn_addr_t *b) {
    if (a->family != b->family || a->port != b->port) return false;
    if (a->family == 4) return memcmp(a->ip, b->ip, 4) == 0;
    if (a->family == 6) return memcmp(a->ip, b->ip, 16) == 0;
    return true;
}

bool cn_addr_is_unspecified(const cn_addr_t *a) {
    static const uint8_t zeros[16] = {0};
    if (a->family == 0 || a->port == 0) return true;
    if (a->family == 4) return memcmp(a->ip, zeros, 4) == 0;
    if (a->family == 6) return memcmp(a->ip, zeros, 16) == 0;
    return true;
}
