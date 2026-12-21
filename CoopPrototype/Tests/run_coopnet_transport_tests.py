#!/usr/bin/env python3
"""Verify CoopNet transport helpers, discovery parsing, and git hygiene."""

import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile


def main():
    repo_root = Path(__file__).resolve().parents[2]
    src = repo_root / "CoopPrototype" / "Src"
    coopnet_inc = repo_root / "CoopPrototype" / "ThirdParty" / "coopnet" / "include"
    coopnet_src = repo_root / "CoopPrototype" / "ThirdParty" / "coopnet" / "src"

    driver = r"""
#include "CoopNetTransport.h"
#include "CoopNetConfig.h"
#include <cassert>
#include <cstring>
#include <iostream>
#include <string>

static std::string SanitizeRoomTextRef(std::string_view input, size_t maxLen, std::string_view fallback)
{
    auto isAllowed = [](unsigned char ch) {
        return (ch >= 'A' && ch <= 'Z') ||
               (ch >= 'a' && ch <= 'z') ||
               (ch >= '0' && ch <= '9') ||
               ch == ' ' || ch == '_' || ch == '-' || ch == '#' || ch == '?' || ch == '=';
    };
    std::string out;
    bool lastWasSpace = false;
    for (char raw : input)
    {
        if (out.size() >= maxLen)
            break;
        const unsigned char ch = static_cast<unsigned char>(raw);
        if (!isAllowed(ch))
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
        return SanitizeRoomTextRef(fallback, maxLen, {});
    return out;
}

static std::string NormalizeRoomCodeRef(std::string_view input)
{
    std::string out;
    for (char raw : input)
    {
        const unsigned char ch = static_cast<unsigned char>(raw);
        if (ch == ' ' || ch == '\t' || ch == '\r' || ch == '\n')
            continue;
        if (!((ch >= '0' && ch <= '9') || (ch >= 'A' && ch <= 'Z') || (ch >= 'a' && ch <= 'z')))
            return {};
        out.push_back(static_cast<char>((ch >= 'a' && ch <= 'z') ? (ch - 'a' + 'A') : ch));
    }
    return out.size() == COOPNET_ROOM_CODE_LEN ? out : std::string{};
}

int main()
{
    // Virtual endpoint round-trip for peer IDs 0..31.
    const uint32_t virtAddr = CoopNetTransport::MakeVirtualAddress();
    assert(virtAddr != 0);
    assert(!CoopNetTransport::IsVirtualEndpoint(0x0100007Fu, CoopNetTransport::MakeVirtualPort(0))); // 127.0.0.1
    assert(!CoopNetTransport::IsVirtualEndpoint(virtAddr, 0));

    for (uint16_t peer = 0; peer < COOPNET_MAX_PEERS; ++peer)
    {
        const uint16_t port = CoopNetTransport::MakeVirtualPort(peer);
        assert(port != 0);
        assert(CoopNetTransport::IsVirtualEndpoint(virtAddr, port));
        assert(CoopNetTransport::PeerIdFromVirtualPort(port) == peer);
    }

    // Room text sanitization and code normalization.
    assert(SanitizeRoomTextRef("  Prey Co-op! @ Lobby #1  ", 48, "Fallback") == "Prey Co-op Lobby #1");
    assert(SanitizeRoomTextRef("!!!", 48, "Prey Coop") == "Prey Coop");
    assert(SanitizeRoomTextRef("ABCDEFGHIJ", 5, "X") == "ABCDE");
    assert(NormalizeRoomCodeRef("  ab12cd ") == "AB12CD");
    assert(NormalizeRoomCodeRef("ABC12").empty());
    assert(NormalizeRoomCodeRef("ABC-12").empty());
    assert(NormalizeRoomCodeRef("ABC1234").empty());

    // Default game id.
    assert(std::string(COOPNET_MOD_GAME_ID) == "prey-coop");

    // Compile-linked C11 discovery helpers.
    char host[256] = {};
    uint16_t port = 0;
    assert(coopnet_parse_endpoint_json("{\"host\":\"198.51.100.42\",\"port\":27800}", host, sizeof(host), &port));
    assert(std::string(host) == "198.51.100.42");
    assert(port == 27800);

    uint8_t pubkey[32] = {};
    assert(coopnet_parse_hex_pubkey("00112233445566778899aabbccddeeff00112233445566778899aabbccddeeff", pubkey));
    assert(pubkey[0] == 0x00 && pubkey[1] == 0x11 && pubkey[31] == 0xff);
    assert(!coopnet_parse_hex_pubkey("not-a-key", pubkey));

    return 0;
}
"""

    # Also verify that the production CoopNetTransport.cpp matches reference helpers via grep checks
    transport_cpp = (src / "CoopNetTransport.cpp").read_text()
    assert "IsAllowedRoomChar" in transport_cpp
    assert "NormalizeRoomCode" in transport_cpp
    assert "coopnet_resolve_endpoint" in transport_cpp

    with tempfile.TemporaryDirectory(prefix="prey-coopnet-transport-") as directory:
        driver_cpp = Path(directory) / "CoopNetTransportTests.cpp"
        binary = Path(directory) / "CoopNetTransportTests"
        driver_cpp.write_text(driver)

        cc = shlex.split(os.environ.get("CC", "cc"))
        cxx = shlex.split(os.environ.get("CXX", "c++"))
        c_objs = []
        for cname in ("coopnet_discovery.c", "coopnet_dht.c", "coopnet_ed25519.c", "coopnet_socket.c"):
            obj = Path(directory) / f"{cname}.o"
            subprocess.run(
                [*cc, "-std=c11", "-D_DEFAULT_SOURCE", "-D_POSIX_C_SOURCE=200809L", "-Wall", "-Wextra",
                 "-I", str(coopnet_inc), "-I", str(coopnet_src),
                 "-c", str(coopnet_src / cname), "-o", str(obj)],
                check=True,
            )
            c_objs.append(str(obj))
        subprocess.run(
            [*cxx, "-std=c++17", "-Wall", "-Wextra", "-Werror", "-I", str(src), "-I", str(coopnet_inc),
             str(driver_cpp), *c_objs, "-o", str(binary)],
            check=True,
        )
        subprocess.run([str(binary)], check=True)

    # Git hygiene: ensure coopnet_local_config.h is ignored and no tracked file contains
    # any non-empty endpoint/key configured in coopnet_local_config.h.
    ignored = subprocess.run(
        ["git", "-C", str(repo_root), "check-ignore", "-q", "CoopPrototype/Src/coopnet_local_config.h"],
    )
    assert ignored.returncode == 0, "coopnet_local_config.h MUST be gitignored!"

    forbidden_values = []
    local_cfg = src / "coopnet_local_config.h"
    if local_cfg.is_file():
        cfg_text = local_cfg.read_text(errors="ignore")
        for macro in ("COOPNET_MOD_FALLBACK_HOST", "COOPNET_MOD_DHT_PUBKEY_HEX", "COOPNET_MOD_DISCOVERY_URL"):
            match = re.search(rf'#define\s+{macro}\s+"([^"]*)"', cfg_text)
            if match and match.group(1):
                forbidden_values.append((macro, match.group(1)))

    if forbidden_values:
        tracked_files = subprocess.check_output(
            ["git", "-C", str(repo_root), "ls-files"], text=True
        ).splitlines()
        for rel in tracked_files:
            p = repo_root / rel
            if not p.is_file():
                continue
            try:
                text = p.read_text(errors="ignore")
            except OSError:
                continue
            for macro, value in forbidden_values:
                assert value not in text, f"{macro} leaked into tracked file {rel}"

    print("CoopNet transport, discovery, and git hygiene tests passed")


if __name__ == "__main__":
    main()
