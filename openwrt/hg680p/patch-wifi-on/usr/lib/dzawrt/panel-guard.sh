#!/bin/sh
# DzaWrt panel Overview guard. The panel include
# 60_dzav_wifi_49acf934.js requires dzawrt.netui_49acf934,
# which only exists after the user installs Overview+Banner
# from the DzaWrt panel. Shipping the include in the image
# broke Overview with HTTP 404 before that install
# (hardware 2026-12-26). So the include lives in
# /usr/lib/dzawrt/panel/ and this guard, run every minute
# from cron, installs it only while netui exists (panel
# installed, original look, FS direct data) and removes
# our copy while netui is absent.
ROOT="${DZAWRT_PANEL_ROOT:-}"
SRC="$ROOT/usr/lib/dzawrt/panel/60_dzav_wifi_49acf934.js"
DST="$ROOT/www/luci-static/resources/view/status/include/60_dzav_wifi_49acf934.js"
NETUI="$ROOT/www/luci-static/resources/dzawrt/netui_49acf934.js"
[ -f "$SRC" ] || exit 0
if [ -f "$NETUI" ]; then
    cmp -s "$SRC" "$DST" 2>/dev/null && exit 0
    mkdir -p "$(dirname "$DST")" 2>/dev/null || exit 0
    cp "$SRC" "$DST" 2>/dev/null || true
else
    if [ -f "$DST" ] && grep -q "DZAWRT-WIFI" "$DST" 2>/dev/null; then
        rm -f "$DST" 2>/dev/null || true
    fi
fi
exit 0
