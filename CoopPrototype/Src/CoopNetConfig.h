#pragma once

#if defined(__has_include)
#  if __has_include("coopnet_local_config.h")
#    include "coopnet_local_config.h"
#  endif
#endif

#ifndef COOPNET_MOD_GAME_ID
#  define COOPNET_MOD_GAME_ID "prey-coop"
#endif

#ifndef COOPNET_MOD_DISCOVERY_URL
#  define COOPNET_MOD_DISCOVERY_URL ""
#endif

#ifndef COOPNET_MOD_DHT_PUBKEY_HEX
#  define COOPNET_MOD_DHT_PUBKEY_HEX ""
#endif

#ifndef COOPNET_MOD_FALLBACK_HOST
#  define COOPNET_MOD_FALLBACK_HOST ""
#endif

#ifndef COOPNET_MOD_FALLBACK_PORT
#  define COOPNET_MOD_FALLBACK_PORT 27800
#endif
