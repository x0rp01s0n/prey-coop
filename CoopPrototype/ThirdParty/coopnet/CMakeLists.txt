cmake_minimum_required(VERSION 3.16)

add_library(coopnet STATIC
    src/coopnet_socket.c
    src/coopnet_proto.c
    src/coopnet_client.c
    src/coopnet_discovery.c
    src/coopnet_ed25519.c
    src/coopnet_dht.c
)

set_target_properties(coopnet PROPERTIES
    C_STANDARD 11
    C_STANDARD_REQUIRED ON
    SKIP_PRECOMPILE_HEADERS ON
)

target_include_directories(coopnet PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}/include
)

if(WIN32)
    target_link_libraries(coopnet PUBLIC ws2_32 winhttp)
endif()

target_compile_definitions(coopnet PRIVATE _CRT_SECURE_NO_WARNINGS)
