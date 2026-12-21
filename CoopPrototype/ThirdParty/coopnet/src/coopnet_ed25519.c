#include "coopnet_internal.h"

#include <ctype.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* ---- SHA-1 (RFC 3174) for BEP 44 target = SHA1(pubkey) and DHT node ID ---- */

static uint32_t rotl32(uint32_t x, unsigned n) {
    return (x << n) | (x >> (32U - n));
}

void cn_sha1(const uint8_t *data, size_t len, uint8_t out[20]) {
    uint32_t h0 = 0x67452301U;
    uint32_t h1 = 0xEFCDAB89U;
    uint32_t h2 = 0x98BADCFEU;
    uint32_t h3 = 0x10325476U;
    uint32_t h4 = 0xC3D2E1F0U;

    size_t padded_len = len + 1 + ((56 + 64 - ((len + 1) % 64)) % 64) + 8;
    uint8_t *msg = (uint8_t *)calloc(1, padded_len);
    if (!msg) {
        memset(out, 0, 20);
        return;
    }
    if (len > 0) memcpy(msg, data, len);
    msg[len] = 0x80;
    uint64_t bit_len = (uint64_t)len * 8ULL;
    for (int i = 0; i < 8; ++i) {
        msg[padded_len - 1 - i] = (uint8_t)(bit_len >> (i * 8));
    }

    uint32_t w[80];
    for (size_t off = 0; off < padded_len; off += 64) {
        const uint8_t *c = msg + off;
        for (int i = 0; i < 16; ++i) {
            w[i] = ((uint32_t)c[i * 4] << 24) |
                   ((uint32_t)c[i * 4 + 1] << 16) |
                   ((uint32_t)c[i * 4 + 2] << 8) |
                   ((uint32_t)c[i * 4 + 3]);
        }
        for (int i = 16; i < 80; ++i) {
            w[i] = rotl32(w[i - 3] ^ w[i - 8] ^ w[i - 14] ^ w[i - 16], 1);
        }

        uint32_t a = h0, b = h1, cc = h2, d = h3, e = h4;
        for (int i = 0; i < 80; ++i) {
            uint32_t f, k;
            if (i < 20)      { f = (b & cc) | ((~b) & d);            k = 0x5A827999U; }
            else if (i < 40) { f = b ^ cc ^ d;                       k = 0x6ED9EBA1U; }
            else if (i < 60) { f = (b & cc) | (b & d) | (cc & d);    k = 0x8F1BBCDCU; }
            else             { f = b ^ cc ^ d;                       k = 0xCA62C1D6U; }
            uint32_t tmp = rotl32(a, 5) + f + e + k + w[i];
            e = d; d = cc; cc = rotl32(b, 30); b = a; a = tmp;
        }
        h0 += a; h1 += b; h2 += cc; h3 += d; h4 += e;
    }
    free(msg);

    uint32_t hv[5] = {h0, h1, h2, h3, h4};
    for (int i = 0; i < 5; ++i) {
        out[i * 4]     = (uint8_t)(hv[i] >> 24);
        out[i * 4 + 1] = (uint8_t)(hv[i] >> 16);
        out[i * 4 + 2] = (uint8_t)(hv[i] >> 8);
        out[i * 4 + 3] = (uint8_t)(hv[i]);
    }
}

/* ---- SHA-512 (FIPS 180-4) ---- */

static uint64_t rotr64(uint64_t x, unsigned n) {
    return (x >> n) | (x << (64U - n));
}

static const uint64_t K512[80] = {
    0x428a2f98d728ae22ULL, 0x7137449123ef65cdULL, 0xb5c0fbcfec4d3b2fULL, 0xe9b5dba58189dbbcULL,
    0x3956c25bf348b538ULL, 0x59f111f1b605d019ULL, 0x923f82a4af194f9bULL, 0xab1c5ed5da6d8118ULL,
    0xd807aa98a3030242ULL, 0x12835b0145706fbeULL, 0x243185be4ee4b28cULL, 0x550c7dc3d5ffb4e2ULL,
    0x72be5d74f27b896fULL, 0x80deb1fe3b1696b1ULL, 0x9bdc06a725c71235ULL, 0xc19bf174cf692694ULL,
    0xe49b69c19ef14ad2ULL, 0xefbe4786384f25e3ULL, 0x0fc19dc68b8cd5b5ULL, 0x240ca1cc77ac9c65ULL,
    0x2de92c6f592b0275ULL, 0x4a7484aa6ea6e483ULL, 0x5cb0a9dcbd41fbd4ULL, 0x76f988da831153b5ULL,
    0x983e5152ee66dfabULL, 0xa831c66d2db43210ULL, 0xb00327c898fb213fULL, 0xbf597fc7beef0ee4ULL,
    0xc6e00bf33da88fc2ULL, 0xd5a79147930aa725ULL, 0x06ca6351e003826fULL, 0x142929670a0e6e70ULL,
    0x27b70a8546d22ffcULL, 0x2e1b21385c26c926ULL, 0x4d2c6dfc5ac42aedULL, 0x53380d139d95b3dfULL,
    0x650a73548baf63deULL, 0x766a0abb3c77b2a8ULL, 0x81c2c92e47edaee6ULL, 0x92722c851482353bULL,
    0xa2bfe8a14cf10364ULL, 0xa81a664bbc423001ULL, 0xc24b8b70d0f89791ULL, 0xc76c51a30654be30ULL,
    0xd192e819d6ef5218ULL, 0xd69906245565a910ULL, 0xf40e35855771202aULL, 0x106aa07032bbd1b8ULL,
    0x19a4c116b8d2d0c8ULL, 0x1e376c085141ab53ULL, 0x2748774cdf8eeb99ULL, 0x34b0bcb5e19b48a8ULL,
    0x391c0cb3c5c95a63ULL, 0x4ed8aa4ae3418acbULL, 0x5b9cca4f7763e373ULL, 0x682e6ff3d6b2b8a3ULL,
    0x748f82ee5defb2fcULL, 0x78a5636f43172f60ULL, 0x84c87814a1f0ab72ULL, 0x8cc702081a6439ecULL,
    0x90befffa23631e28ULL, 0xa4506cebde82bde9ULL, 0xbef9a3f7b2c67915ULL, 0xc67178f2e372532bULL,
    0xca273eceea26619cULL, 0xd186b8c721c0c207ULL, 0xeada7dd6cde0eb1eULL, 0xf57d4f7fee6ed178ULL,
    0x06f067aa72176fbaULL, 0x0a637dc5a2c898a6ULL, 0x113f9804bef90daeULL, 0x1b710b35131c471bULL,
    0x28db77f523047d84ULL, 0x32caab7b40c72493ULL, 0x3c9ebe0a15c9bebcULL, 0x431d67c49c100d4cULL,
    0x4cc5d4becb3e42b6ULL, 0x597f299cfc657e2aULL, 0x5fcb6fab3ad6faecULL, 0x6c44198c4a475817ULL
};

static void cn_sha512(const uint8_t *data, size_t len, uint8_t out[64]) {
    uint64_t h[8] = {
        0x6a09e667f3bcc908ULL, 0xbb67ae8584caa73bULL, 0x3c6ef372fe94f82bULL, 0xa54ff53a5f1d36f1ULL,
        0x510e527fade682d1ULL, 0x9b05688c2b3e6c1fULL, 0x1f83d9abfb41bd6bULL, 0x5be0cd19137e2179ULL
    };

    size_t padded_len = len + 1 + ((112 + 128 - ((len + 1) % 128)) % 128) + 16;
    uint8_t *msg = (uint8_t *)calloc(1, padded_len);
    if (!msg) {
        memset(out, 0, 64);
        return;
    }
    if (len > 0) memcpy(msg, data, len);
    msg[len] = 0x80;
    uint64_t bit_len_lo = (uint64_t)len * 8ULL;
    uint64_t bit_len_hi = (uint64_t)len >> 61;
    for (int i = 0; i < 8; ++i) {
        msg[padded_len - 1 - i] = (uint8_t)(bit_len_lo >> (i * 8));
        msg[padded_len - 9 - i] = (uint8_t)(bit_len_hi >> (i * 8));
    }

    uint64_t w[80];
    for (size_t off = 0; off < padded_len; off += 128) {
        const uint8_t *c = msg + off;
        for (int i = 0; i < 16; ++i) {
            uint64_t v = 0;
            for (int j = 0; j < 8; ++j) v = (v << 8) | c[i * 8 + j];
            w[i] = v;
        }
        for (int i = 16; i < 80; ++i) {
            uint64_t s0 = rotr64(w[i - 15], 1) ^ rotr64(w[i - 15], 8) ^ (w[i - 15] >> 7);
            uint64_t s1 = rotr64(w[i - 2], 19) ^ rotr64(w[i - 2], 61) ^ (w[i - 2] >> 6);
            w[i] = w[i - 16] + s0 + w[i - 7] + s1;
        }
        uint64_t a=h[0], b=h[1], cc=h[2], d=h[3], e=h[4], f=h[5], g=h[6], hh=h[7];
        for (int i = 0; i < 80; ++i) {
            uint64_t s1 = rotr64(e, 14) ^ rotr64(e, 18) ^ rotr64(e, 41);
            uint64_t ch = (e & f) ^ ((~e) & g);
            uint64_t t1 = hh + s1 + ch + K512[i] + w[i];
            uint64_t s0 = rotr64(a, 28) ^ rotr64(a, 34) ^ rotr64(a, 39);
            uint64_t maj = (a & b) ^ (a & cc) ^ (b & cc);
            uint64_t t2 = s0 + maj;
            hh = g; g = f; f = e; e = d + t1;
            d = cc; cc = b; b = a; a = t1 + t2;
        }
        h[0]+=a; h[1]+=b; h[2]+=cc; h[3]+=d; h[4]+=e; h[5]+=f; h[6]+=g; h[7]+=hh;
    }
    free(msg);

    for (int i = 0; i < 8; ++i) {
        for (int j = 0; j < 8; ++j) {
            out[i * 8 + j] = (uint8_t)(h[i] >> ((7 - j) * 8));
        }
    }
}

/* ---- Ed25519 Verify (RFC 8032, TweetNaCl-style 16x64-bit limbs) ---- */

typedef int64_t cn_gf[16];

static const cn_gf GF0 = {0};
static const cn_gf GF1 = {1};
static const cn_gf ED_D = {
    0x78a3, 0x1359, 0x4dca, 0x75eb, 0xd8ab, 0x4141, 0x0a4d, 0x0070,
    0xe898, 0x7779, 0x4079, 0x8cc7, 0xfe73, 0x2b6f, 0x6cee, 0x5203
};
static const cn_gf ED_D2 = {
    0xf159, 0x26b2, 0x9b94, 0xebd6, 0xb156, 0x8283, 0x149a, 0x00e0,
    0xd130, 0xeef3, 0x80f2, 0x198e, 0xfce7, 0x56df, 0xd9dc, 0x2406
};
static const cn_gf ED_X = {
    0xd51a, 0x8f25, 0x2d60, 0xc956, 0xa7b2, 0x9525, 0xc760, 0x692c,
    0xdc5c, 0xfdd6, 0xe231, 0xc0a4, 0x53fe, 0xcd6e, 0x36d3, 0x2169
};
static const cn_gf ED_Y = {
    0x6658, 0x6666, 0x6666, 0x6666, 0x6666, 0x6666, 0x6666, 0x6666,
    0x6666, 0x6666, 0x6666, 0x6666, 0x6666, 0x6666, 0x6666, 0x6666
};
static const cn_gf ED_I = {
    0xa0b0, 0x4a0e, 0x1b27, 0xc4ee, 0xe478, 0xad2f, 0x1806, 0x2f43,
    0xd7a7, 0x3dfb, 0x0099, 0x2b4d, 0xdf0b, 0x4fc1, 0x2480, 0x2b83
};
static const uint64_t ED_L[32] = {
    0xed,0xd3,0xf5,0x5c,0x1a,0x63,0x12,0x58,0xd6,0x9c,0xf7,0xa2,0xde,0xf9,0xde,0x14,
    0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x10
};

static void gf_copy(cn_gf o, const cn_gf a) { memcpy(o, a, sizeof(cn_gf)); }

static void car25519(cn_gf o) {
    for (int i = 0; i < 16; ++i) {
        o[i] += (1LL << 16);
        int64_t c = o[i] >> 16;
        if (i < 15) o[i + 1] += c - 1;
        else        o[0] += 38 * (c - 1);
        o[i] -= c << 16;
    }
}

static void sel25519(cn_gf p, cn_gf q, int64_t b) {
    int64_t c = ~(b - 1);
    for (int i = 0; i < 16; ++i) {
        int64_t t = c & (p[i] ^ q[i]);
        p[i] ^= t;
        q[i] ^= t;
    }
}

static void pack25519(uint8_t o[32], const cn_gf n) {
    cn_gf t, m;
    gf_copy(t, n);
    car25519(t); car25519(t); car25519(t);
    for (int j = 0; j < 2; ++j) {
        m[0] = t[0] - 0xffed;
        for (int i = 1; i < 15; ++i) {
            m[i] = t[i] - 0xffff - ((m[i - 1] >> 16) & 1);
            m[i - 1] &= 0xffff;
        }
        m[15] = t[15] - 0x7fff - ((m[14] >> 16) & 1);
        int64_t b = (m[15] >> 16) & 1;
        m[14] &= 0xffff;
        sel25519(t, m, 1 - b);
    }
    for (int i = 0; i < 16; ++i) {
        o[2 * i]     = (uint8_t)(t[i] & 0xff);
        o[2 * i + 1] = (uint8_t)((t[i] >> 8) & 0xff);
    }
}

static void unpack25519(cn_gf o, const uint8_t n[32]) {
    for (int i = 0; i < 16; ++i) {
        o[i] = (int64_t)n[2 * i] + ((int64_t)n[2 * i + 1] << 8);
    }
    o[15] &= 0x7fff;
}

static void gf_add(cn_gf o, const cn_gf a, const cn_gf b) {
    for (int i = 0; i < 16; ++i) o[i] = a[i] + b[i];
}

static void gf_sub(cn_gf o, const cn_gf a, const cn_gf b) {
    for (int i = 0; i < 16; ++i) o[i] = a[i] - b[i];
}

static void gf_mul(cn_gf o, const cn_gf a, const cn_gf b) {
    int64_t t[31] = {0};
    for (int i = 0; i < 16; ++i)
        for (int j = 0; j < 16; ++j)
            t[i + j] += a[i] * b[j];
    for (int i = 0; i < 15; ++i) t[i] += 38 * t[i + 16];
    for (int i = 0; i < 16; ++i) o[i] = t[i];
    car25519(o);
    car25519(o);
}

static void gf_sq(cn_gf o, const cn_gf a) { gf_mul(o, a, a); }

static void inv25519(cn_gf o, const cn_gf in) {
    cn_gf c;
    gf_copy(c, in);
    for (int a = 253; a >= 0; --a) {
        gf_sq(c, c);
        if (a != 2 && a != 4) gf_mul(c, c, in);
    }
    gf_copy(o, c);
}

static void pow2523(cn_gf o, const cn_gf in) {
    cn_gf c;
    gf_copy(c, in);
    for (int a = 250; a >= 0; --a) {
        gf_sq(c, c);
        if (a != 1) gf_mul(c, c, in);
    }
    gf_copy(o, c);
}

static uint8_t par25519(const cn_gf a) {
    uint8_t d[32];
    pack25519(d, a);
    return d[0] & 1;
}

static bool neq25519(const cn_gf a, const cn_gf b) {
    uint8_t c[32], d[32];
    pack25519(c, a);
    pack25519(d, b);
    return memcmp(c, d, 32) != 0;
}

typedef cn_gf cn_pt[4];

static void pt_add(cn_pt p, cn_pt q) {
    cn_gf a, b, c, d, e, f, g, h, t;
    gf_sub(a, p[1], p[0]); gf_sub(t, q[1], q[0]); gf_mul(a, a, t);
    gf_add(b, p[1], p[0]); gf_add(t, q[1], q[0]); gf_mul(b, b, t);
    gf_mul(c, p[3], q[3]); gf_mul(c, c, ED_D2);
    gf_add(d, p[2], p[2]); gf_mul(d, d, q[2]);
    gf_sub(e, b, a); gf_sub(f, d, c); gf_add(g, d, c); gf_add(h, b, a);
    gf_mul(p[0], e, f); gf_mul(p[1], h, g);
    gf_mul(p[2], g, f); gf_mul(p[3], e, h);
}

static void pt_cswap(cn_pt p, cn_pt q, int64_t b) {
    for (int i = 0; i < 4; ++i) sel25519(p[i], q[i], b);
}

static void pt_scalarmult(cn_pt p, cn_pt q, const uint8_t s[32]) {
    cn_pt qt;
    memcpy(qt, q, sizeof(cn_pt));
    gf_copy(p[0], GF0); gf_copy(p[1], GF1);
    gf_copy(p[2], GF1); gf_copy(p[3], GF0);
    for (int i = 255; i >= 0; --i) {
        int64_t b = (s[i / 8] >> (i & 7)) & 1;
        pt_cswap(p, qt, b);
        pt_add(qt, p);
        cn_pt p_copy;
        memcpy(p_copy, p, sizeof(cn_pt));
        pt_add(p, p_copy);
        pt_cswap(p, qt, b);
    }
}

static void pt_scalarbase(cn_pt p, const uint8_t s[32]) {
    cn_pt q;
    gf_copy(q[0], ED_X); gf_copy(q[1], ED_Y);
    gf_copy(q[2], GF1);  gf_mul(q[3], ED_X, ED_Y);
    pt_scalarmult(p, q, s);
}

static void pt_pack(uint8_t r[32], cn_pt q) {
    cn_gf zi, tx, ty;
    inv25519(zi, q[2]);
    gf_mul(tx, q[0], zi);
    gf_mul(ty, q[1], zi);
    pack25519(r, ty);
    r[31] ^= (uint8_t)(par25519(tx) << 7);
}

static bool pt_unpackneg(cn_pt r, const uint8_t p[32]) {
    cn_gf t, chk, num, den, den2, den3, den7, tmp;
    gf_copy(r[0], GF0);
    unpack25519(r[1], p);
    gf_copy(r[2], GF1);
    gf_copy(r[3], GF0);

    gf_sq(num, r[1]);
    gf_mul(den, num, ED_D);
    gf_sub(num, num, GF1);
    gf_add(den, den, GF1);

    gf_sq(den2, den);
    gf_mul(den3, den2, den);
    gf_sq(den7, den3);
    gf_mul(den7, den7, den);
    gf_mul(tmp, num, den7);
    pow2523(t, tmp);
    gf_mul(tmp, num, den3);
    gf_mul(t, tmp, t);

    gf_sq(chk, t); gf_mul(chk, chk, den);
    if (neq25519(chk, num)) {
        gf_mul(t, t, ED_I);
        gf_sq(chk, t); gf_mul(chk, chk, den);
        if (neq25519(chk, num)) return false;
    }
    if (par25519(t) == (p[31] >> 7)) {
        gf_sub(t, GF0, t);
    }
    gf_copy(r[0], t);
    gf_mul(r[3], r[0], r[1]);
    return true;
}

static void reduce_l(uint8_t out[32], const uint8_t in[64]) {
    int64_t x[64];
    for (int i = 0; i < 64; ++i) x[i] = in[i];
    for (int i = 63; i >= 32; --i) {
        int64_t carry = 0;
        for (int j = i - 32; j < i - 12; ++j) {
            x[j] += carry - 16 * x[i] * (int64_t)ED_L[j - (i - 32)];
            carry = (x[j] + 128) >> 8;
            x[j] -= carry << 8;
        }
        x[i - 12] += carry;
        x[i] = 0;
    }
    int64_t carry = 0;
    for (int j = 0; j < 32; ++j) {
        x[j] += carry - (x[31] >> 4) * (int64_t)ED_L[j];
        carry = x[j] >> 8;
        x[j] &= 255;
    }
    for (int j = 0; j < 32; ++j) x[j] -= carry * (int64_t)ED_L[j];
    for (int i = 0; i < 32; ++i) {
        x[i + 1] += x[i] >> 8;
        out[i] = (uint8_t)(x[i] & 255);
    }
}

bool cn_ed25519_verify(const uint8_t pubkey[32],
                       const uint8_t *msg, size_t msg_len,
                       const uint8_t sig[64]) {
    cn_pt q, p, sb;
    if (!pt_unpackneg(q, pubkey)) return false;

    size_t h_in_len = 64 + msg_len;
    uint8_t *h_in = (uint8_t *)malloc(h_in_len);
    if (!h_in) return false;
    memcpy(h_in, sig, 32);
    memcpy(h_in + 32, pubkey, 32);
    if (msg_len > 0) memcpy(h_in + 64, msg, msg_len);

    uint8_t h[64], h32[32];
    cn_sha512(h_in, h_in_len, h);
    free(h_in);
    reduce_l(h32, h);

    pt_scalarmult(p, q, h32);
    pt_scalarbase(sb, sig + 32);
    pt_add(p, sb);

    uint8_t t[32];
    pt_pack(t, p);
    return memcmp(t, sig, 32) == 0;
}

static int hex_nibble(char c) {
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return -1;
}

bool coopnet_parse_hex_pubkey(const char *hex64, uint8_t out_pubkey[32]) {
    if (!hex64 || !out_pubkey || strlen(hex64) != 64) return false;
    for (int i = 0; i < 32; ++i) {
        int hi = hex_nibble(hex64[i * 2]);
        int lo = hex_nibble(hex64[i * 2 + 1]);
        if (hi < 0 || lo < 0) return false;
        out_pubkey[i] = (uint8_t)((hi << 4) | lo);
    }
    return true;
}
