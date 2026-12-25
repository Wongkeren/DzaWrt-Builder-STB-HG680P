#!/bin/sh
# Compatibility wrapper: the proven K6 direct-hostapd AP now lives
# in dzawrt-wifi.sh (AP + station manager). Kept so existing
# hotplug/manual calls keep working.
ROOT="${DZAWRT_WIFI_ROOT:-}"
exec "$ROOT/usr/lib/dzawrt/dzawrt-wifi.sh" start
