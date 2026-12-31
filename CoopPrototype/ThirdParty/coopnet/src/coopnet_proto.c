#include "coopnet_internal.h"

#include <string.h>

static bool is_ascii_alnum(unsigned char c) {
    return (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9');
}

bool coopnet_is_valid_game_id(const char *s) {
    if (!s) return false;
    size_t len = strlen(s);
    if (len == 0 || len > COOPNET_MAX_GAME_ID_LEN) return false;
    for (size_t i = 0; i < len; ++i) {
        unsigned char c = (unsigned char)s[i];
        if (!is_ascii_alnum(c) && c != '_' && c != '-') {
            return false;
        }
    }
    return true;
}

bool coopnet_is_valid_room_text(const char *s, size_t min_len, size_t max_len) {
    if (!s) return min_len == 0;
    size_t len = strlen(s);
    if (len < min_len || len > max_len) return false;
    for (size_t i = 0; i < len; ++i) {
        unsigned char c = (unsigned char)s[i];
        if (!is_ascii_alnum(c) &&
            c != ' ' && c != '_' && c != '-' &&
            c != '#' && c != '?' && c != '=') {
            return false;
        }
    }
    return true;
}

void cn_write_header(uint8_t *buf, uint8_t msg_type) {
    buf[0] = CN_MAGIC_0;
    buf[1] = CN_MAGIC_1;
    buf[2] = CN_MAGIC_2;
    buf[3] = CN_MAGIC_3;
    buf[4] = CN_VERSION;
    buf[5] = msg_type;
}

void cn_write_u16(uint8_t *buf, uint16_t v) {
    buf[0] = (uint8_t)(v & 0xFF);
    buf[1] = (uint8_t)((v >> 8) & 0xFF);
}

void cn_write_u32(uint8_t *buf, uint32_t v) {
    buf[0] = (uint8_t)(v & 0xFF);
    buf[1] = (uint8_t)((v >> 8) & 0xFF);
    buf[2] = (uint8_t)((v >> 16) & 0xFF);
    buf[3] = (uint8_t)((v >> 24) & 0xFF);
}

uint16_t cn_read_u16(const uint8_t *buf) {
    return (uint16_t)buf[0] | ((uint16_t)buf[1] << 8);
}

uint32_t cn_read_u32(const uint8_t *buf) {
    return (uint32_t)buf[0] |
           ((uint32_t)buf[1] << 8) |
           ((uint32_t)buf[2] << 16) |
           ((uint32_t)buf[3] << 24);
}

size_t cn_encode_addr(uint8_t *buf, size_t cap, const cn_addr_t *a) {
    if (!a || a->family == 0) {
        if (cap < 1) return 0;
        buf[0] = 0;
        return 1;
    }
    if (a->family == 4) {
        if (cap < 7) return 0;
        buf[0] = 4;
        cn_write_u16(buf + 1, a->port);
        memcpy(buf + 3, a->ip, 4);
        return 7;
    }
    if (a->family == 6) {
        if (cap < 19) return 0;
        buf[0] = 6;
        cn_write_u16(buf + 1, a->port);
        memcpy(buf + 3, a->ip, 16);
        return 19;
    }
    return 0;
}

bool cn_decode_addr(const uint8_t *buf, size_t len, size_t *io_pos, cn_addr_t *out) {
    if (*io_pos >= len) return false;
    uint8_t fam = buf[(*io_pos)++];
    memset(out, 0, sizeof(*out));
    if (fam == 0) {
        return true;
    }
    if (fam == 4) {
        if (len - *io_pos < 6) return false;
        out->family = 4;
        out->port = cn_read_u16(buf + *io_pos);
        *io_pos += 2;
        memcpy(out->ip, buf + *io_pos, 4);
        *io_pos += 4;
        return true;
    }
    if (fam == 6) {
        if (len - *io_pos < 18) return false;
        out->family = 6;
        out->port = cn_read_u16(buf + *io_pos);
        *io_pos += 2;
        memcpy(out->ip, buf + *io_pos, 16);
        *io_pos += 16;
        return true;
    }
    return false;
}

bool cn_encode_str(uint8_t *buf, size_t cap, size_t *io_pos, const char *s) {
    size_t slen = s ? strlen(s) : 0;
    if (slen > 255 || *io_pos + 1 + slen > cap) return false;
    buf[(*io_pos)++] = (uint8_t)slen;
    if (slen > 0) {
        memcpy(buf + *io_pos, s, slen);
        *io_pos += slen;
    }
    return true;
}

bool cn_decode_str(const uint8_t *buf, size_t len, size_t *io_pos, char *out, size_t out_cap) {
    if (*io_pos >= len) return false;
    size_t slen = buf[(*io_pos)++];
    if (len - *io_pos < slen || slen + 1 > out_cap) return false;
    if (slen > 0) {
        memcpy(out, buf + *io_pos, slen);
        *io_pos += slen;
    }
    out[slen] = '\0';
    return true;
}
