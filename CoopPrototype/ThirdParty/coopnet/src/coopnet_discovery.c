#include "coopnet.h"

#include <ctype.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
#  ifndef WIN32_LEAN_AND_MEAN
#    define WIN32_LEAN_AND_MEAN
#  endif
#  include <windows.h>
#  include <winhttp.h>
#  ifdef _MSC_VER
#    pragma comment(lib, "winhttp.lib")
#  endif
#endif

static const char *skip_ws(const char *p) {
    while (p && (*p == ' ' || *p == '\t' || *p == '\r' || *p == '\n')) {
        ++p;
    }
    return p;
}

bool coopnet_parse_endpoint_json(const char *json,
                                 char *out_host, size_t out_host_cap,
                                 uint16_t *out_port) {
    if (!json || !out_host || out_host_cap < 2 || !out_port) {
        return false;
    }

    /* Extract first "host": "..." */
    const char *hp = strstr(json, "\"host\"");
    if (!hp) return false;
    hp = skip_ws(hp + 6);
    if (*hp != ':') return false;
    hp = skip_ws(hp + 1);
    if (*hp != '"') return false;
    ++hp;

    size_t hlen = 0;
    while (hp[hlen] != '\0' && hp[hlen] != '"') {
        unsigned char ch = (unsigned char)hp[hlen];
        if (!isalnum(ch) && ch != '.' && ch != '-' && ch != ':') {
            return false;
        }
        if (hlen + 1 >= out_host_cap) {
            return false;
        }
        out_host[hlen] = (char)ch;
        ++hlen;
    }
    if (hlen == 0 || hp[hlen] != '"') {
        return false;
    }
    out_host[hlen] = '\0';

    /* Extract first "port": <1..65535> after "host" */
    const char *pp = strstr(hp + hlen, "\"port\"");
    if (!pp) return false;
    pp = skip_ws(pp + 6);
    if (*pp != ':') return false;
    pp = skip_ws(pp + 1);
    if (!isdigit((unsigned char)*pp)) return false;

    unsigned long port = 0;
    while (isdigit((unsigned char)*pp)) {
        port = port * 10UL + (unsigned long)(*pp - '0');
        if (port > 65535UL) return false;
        ++pp;
    }
    if (port == 0) return false;

    *out_port = (uint16_t)port;
    return true;
}

#ifdef _WIN32

bool coopnet_fetch_endpoint(const char *url,
                            char *out_host, size_t out_host_cap,
                            uint16_t *out_port) {
    if (!url || url[0] == '\0' || !out_host || out_host_cap < 2 || !out_port) {
        return false;
    }

    wchar_t wurl[512];
    if (MultiByteToWideChar(CP_UTF8, 0, url, -1, wurl, 512) <= 0) {
        return false;
    }

    wchar_t host_buf[256] = {0};
    wchar_t path_buf[512] = {0};
    URL_COMPONENTS uc;
    memset(&uc, 0, sizeof(uc));
    uc.dwStructSize = sizeof(uc);
    uc.lpszHostName = host_buf;
    uc.dwHostNameLength = 256;
    uc.lpszUrlPath = path_buf;
    uc.dwUrlPathLength = 512;

    if (!WinHttpCrackUrl(wurl, 0, 0, &uc)) {
        return false;
    }
    if (uc.nScheme != INTERNET_SCHEME_HTTPS && uc.nScheme != INTERNET_SCHEME_HTTP) {
        return false;
    }

    bool ok = false;
    HINTERNET hSession = WinHttpOpen(L"coopnet/1.0",
                                     WINHTTP_ACCESS_TYPE_DEFAULT_PROXY,
                                     WINHTTP_NO_PROXY_NAME,
                                     WINHTTP_NO_PROXY_BYPASS, 0);
    if (!hSession) return false;
    WinHttpSetTimeouts(hSession, 5000, 5000, 5000, 5000);

    HINTERNET hConnect = WinHttpConnect(hSession, host_buf, uc.nPort, 0);
    if (hConnect) {
        DWORD flags = (uc.nScheme == INTERNET_SCHEME_HTTPS) ? WINHTTP_FLAG_SECURE : 0;
        HINTERNET hRequest = WinHttpOpenRequest(hConnect, L"GET", path_buf,
                                                NULL, WINHTTP_NO_REFERER,
                                                WINHTTP_DEFAULT_ACCEPT_TYPES, flags);
        if (hRequest) {
            if (WinHttpSendRequest(hRequest, WINHTTP_NO_ADDITIONAL_HEADERS, 0,
                                   WINHTTP_NO_REQUEST_DATA, 0, 0, 0) &&
                WinHttpReceiveResponse(hRequest, NULL)) {
                char body[4096];
                size_t total = 0;
                DWORD avail = 0;
                while (total + 1 < sizeof(body) && WinHttpQueryDataAvailable(hRequest, &avail) && avail > 0) {
                    DWORD to_read = (DWORD)((sizeof(body) - 1 - total < avail) ? (sizeof(body) - 1 - total) : avail);
                    DWORD read = 0;
                    if (!WinHttpReadData(hRequest, body + total, to_read, &read) || read == 0) {
                        break;
                    }
                    total += read;
                }
                body[total] = '\0';
                if (total > 0) {
                    ok = coopnet_parse_endpoint_json(body, out_host, out_host_cap, out_port);
                }
            }
            WinHttpCloseHandle(hRequest);
        }
        WinHttpCloseHandle(hConnect);
    }
    WinHttpCloseHandle(hSession);
    return ok;
}

#else

static bool is_safe_url(const char *url) {
    if (!url) return false;
    size_t len = strlen(url);
    if (len < 10 || len > 256) return false;
    if (strncmp(url, "https://", 8) != 0 && strncmp(url, "http://", 7) != 0) {
        return false;
    }
    for (size_t i = 0; i < len; ++i) {
        unsigned char c = (unsigned char)url[i];
        if (!isalnum(c) &&
            c != ':' && c != '/' && c != '.' && c != '_' &&
            c != '-' && c != '?' && c != '=' && c != '&' && c != '%') {
            return false;
        }
    }
    return true;
}

bool coopnet_fetch_endpoint(const char *url,
                            char *out_host, size_t out_host_cap,
                            uint16_t *out_port) {
    if (!is_safe_url(url) || !out_host || out_host_cap < 2 || !out_port) {
        return false;
    }

    char cmd[384];
    int written = snprintf(cmd, sizeof(cmd), "curl -fsSL --max-time 5 '%s'", url);
    if (written < 0 || (size_t)written >= sizeof(cmd)) {
        return false;
    }

    FILE *fp = popen(cmd, "r");
    if (!fp) return false;

    char body[4096];
    size_t total = fread(body, 1, sizeof(body) - 1, fp);
    body[total] = '\0';
    int status = pclose(fp);
    if (status != 0 || total == 0) {
        return false;
    }
    return coopnet_parse_endpoint_json(body, out_host, out_host_cap, out_port);
}

#endif

bool coopnet_read_override_file(const char *path,
                                char *out_host, size_t out_host_cap,
                                uint16_t *out_port) {
    if (!path || path[0] == '\0' || !out_host || out_host_cap < 2 || !out_port) {
        return false;
    }
    FILE *fp = fopen(path, "r");
    if (!fp) return false;

    char line[320];
    bool ok = false;
    while (fgets(line, sizeof(line), fp)) {
        char *p = line;
        while (*p == ' ' || *p == '\t' || *p == '\r' || *p == '\n') ++p;
        if (*p == '\0' || *p == '#') continue;

        size_t len = strlen(p);
        while (len > 0 && (p[len - 1] == ' ' || p[len - 1] == '\t' ||
                           p[len - 1] == '\r' || p[len - 1] == '\n')) {
            p[--len] = '\0';
        }
        if (len == 0) continue;

        const char *host_start = p;
        size_t host_len = 0;
        const char *port_str = NULL;

        if (p[0] == '[') {
            const char *close = strchr(p + 1, ']');
            if (!close || close[1] != ':') break;
            host_start = p + 1;
            host_len = (size_t)(close - host_start);
            port_str = close + 2;
        } else {
            const char *colon = strrchr(p, ':');
            if (!colon) break;
            host_len = (size_t)(colon - host_start);
            port_str = colon + 1;
        }

        if (host_len == 0 || host_len + 1 > out_host_cap || !isdigit((unsigned char)*port_str)) {
            break;
        }
        unsigned long port = 0;
        const char *q = port_str;
        while (isdigit((unsigned char)*q)) {
            port = port * 10UL + (unsigned long)(*q - '0');
            if (port > 65535UL) break;
            ++q;
        }
        if (*q != '\0' || port == 0 || port > 65535UL) break;

        memcpy(out_host, host_start, host_len);
        out_host[host_len] = '\0';
        *out_port = (uint16_t)port;
        ok = true;
        break;
    }

    fclose(fp);
    return ok;
}

bool coopnet_resolve_endpoint(const char *override_file,
                              const char *discovery_url,
                              const uint8_t *dht_pubkey,
                              uint32_t dht_timeout_ms,
                              char *out_host, size_t out_host_cap,
                              uint16_t *out_port) {
    if (override_file && coopnet_read_override_file(override_file, out_host, out_host_cap, out_port)) {
        return true;
    }
    if (discovery_url && coopnet_fetch_endpoint(discovery_url, out_host, out_host_cap, out_port)) {
        return true;
    }
    if (dht_pubkey && coopnet_dht_lookup(dht_pubkey, dht_timeout_ms, out_host, out_host_cap, out_port)) {
        return true;
    }
    return false;
}
