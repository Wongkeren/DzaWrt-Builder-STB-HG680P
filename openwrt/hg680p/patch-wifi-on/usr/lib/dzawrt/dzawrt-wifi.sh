#!/bin/sh
# DzaWrt WiFi manager: AP via hostapd directly, client (station)
# via wpa_supplicant directly, both on the existing wlan0 and
# bypassing netifd/mac80211.sh (that sequence locks the 8189fs
# vendor driver and hangs the HG680P; proven 2026-12-25).
# UCI wireless stays disabled=1 so netifd never touches radio.
# One radio, one active mode. Settings live in /etc/dzawrt/wifi.conf
# and are edited from LuCI Network > WiFi DzaWrt.
#
# Anti hang-loop (same scheme as the proven K6 AP): a "dicoba"
# (tried) marker + sync is written BEFORE touching the radio and
# removed after the mode proves stable. If the box hangs, the next
# boot sees dicoba-without-stabil and falls back instead of looping:
# AP falls back to the last known-good backup config (or stays off
# when there is none), station falls back to AP mode so the user
# can always reach LuCI over the DzaWrt SSID again.
#
# Usage: dzawrt-wifi.sh [start|apply|ap|sta|enable|disable|stop]
# enabled=0 in the config keeps WiFi off across reboots until the
# user enables it again from LuCI (manual Enable/Disable).
ROOT="${DZAWRT_WIFI_ROOT:-}"
HOSTAPD="${DZAWRT_HOSTAPD_BIN:-/usr/sbin/hostapd}"
WPA="${DZAWRT_WPA_BIN:-/usr/sbin/wpa_supplicant}"
IP="${DZAWRT_IP_BIN:-ip}"
IW="${DZAWRT_IW_BIN:-iw}"
UDHCPC="${DZAWRT_UDHCPC_BIN:-udhcpc}"
IPTABLES="${DZAWRT_IPTABLES_BIN:-iptables}"
CONF="$ROOT/etc/dzawrt/wifi.conf"
CONF_BAK="$ROOT/etc/dzawrt/wifi.conf.bak"
HOSTAPD_RUN="$ROOT/tmp/dzawrt-hostapd.conf"
HOSTAPD_PID="$ROOT/tmp/dzawrt-hostapd.pid"
WPA_RUN="$ROOT/tmp/dzawrt-wpa.conf"
WPA_PID="$ROOT/tmp/dzawrt-wpa.pid"
DHCP_PID="$ROOT/tmp/dzawrt-udhcpc.pid"
LOG="$ROOT/tmp/dzawrt-wifi.log"
PANTAU="${DZAWRT_WIFI_PANTAU:-60}"
STA_TIMEOUT="${DZAWRT_WIFI_STA_TIMEOUT:-60}"

log() {
    echo "dzawrt-wifi: $*" >> "$LOG" 2>/dev/null || true
    echo "dzawrt-wifi: $*" >> "$ROOT/etc/dzawrt-wifi.log" 2>/dev/null || true
    [ -n "$ROOT" ] || logger -t dzawrt-wifi "$*" 2>/dev/null || true
}

# Defaults = proven K6 AP. Config file overrides.
enabled=1; mode=ap; ap_ssid=DzaWrt; ap_channel=6; ap_encryption=none; ap_key=
sta_ssid=; sta_encryption=none; sta_key=
load_conf() {
    enabled=1; mode=ap; ap_ssid=DzaWrt; ap_channel=6; ap_encryption=none; ap_key=
    sta_ssid=; sta_encryption=none; sta_key=
    [ -f "$CONF" ] && . "$CONF"
    case "$ap_channel" in ''|*[!0-9]*) ap_channel=6 ;; esac
    [ "$ap_channel" -ge 1 ] && [ "$ap_channel" -le 13 ] || ap_channel=6
    [ -n "$ap_ssid" ] || ap_ssid=DzaWrt
    case "$enabled" in 0) ;; *) enabled=1 ;; esac
}

save_conf() {
    mkdir -p "$ROOT/etc/dzawrt" 2>/dev/null || true
    esc() { printf '%s' "$1" | sed "s/'/'\\\\''/g"; }
    {
        echo "# DzaWrt WiFi config. Managed from LuCI Network > WiFi DzaWrt."
        echo "enabled='$(esc "$enabled")'"
        echo "mode='$(esc "$mode")'"
        echo "ap_ssid='$(esc "$ap_ssid")'"
        echo "ap_channel='$(esc "$ap_channel")'"
        echo "ap_encryption='$(esc "$ap_encryption")'"
        echo "ap_key='$(esc "$ap_key")'"
        echo "sta_ssid='$(esc "$sta_ssid")'"
        echo "sta_encryption='$(esc "$sta_encryption")'"
        echo "sta_key='$(esc "$sta_key")'"
    } > "$CONF.tmp" && mv "$CONF.tmp" "$CONF"
    chmod 600 "$CONF" 2>/dev/null || true
    sync 2>/dev/null || true
}

pid_alive() { [ -n "$1" ] && kill -0 "$1" 2>/dev/null; }
read_pid() { cat "$1" 2>/dev/null; }

stop_all() {
    for pf in "$HOSTAPD_PID" "$WPA_PID" "$DHCP_PID"; do
        pid="$(read_pid "$pf")"
        if pid_alive "$pid"; then
            kill "$pid" 2>/dev/null || true
            n=0; while pid_alive "$pid" && [ "$n" -lt 5 ]; do
                n=$((n + 1)); sleep 1
            done
            pid_alive "$pid" && kill -9 "$pid" 2>/dev/null || true
        fi
        rm -f "$pf" 2>/dev/null || true
    done
}

radio_down() {
    "$IP" link set wlan0 down >> "$LOG" 2>&1 || \
        log "ip link set wlan0 down failed"
}

# Manual Disable from LuCI: stop hostapd/wpa_supplicant, radio
# down, persist enabled=0 so WiFi stays off after reboot. Mode
# and settings are kept for the next Enable.
disable_wifi() {
    enabled=0; save_conf
    stop_all
    radio_down
    log "WiFi disabled manually (mode=$mode kept, stays off after reboot)"
}

# Manual Enable from LuCI: an explicit user retry, so clear the
# anti hang-loop tried markers, then start the saved mode with
# the usual marker+sync protection inside start_ap/start_sta.
enable_wifi() {
    enabled=1; save_conf
    rm -f "$ROOT/etc/dzawrt-wifi-ap-dicoba" \
          "$ROOT/etc/dzawrt-wifi-ap-dimatikan" \
          "$ROOT/etc/dzawrt-wifi-sta-dicoba" 2>/dev/null || true
    sync 2>/dev/null || true
    stop_all
    log "WiFi enabled manually, starting saved mode=$mode"
    case "$mode" in
        sta) start_sta ;;
        *)   start_ap ;;
    esac
}

wait_wlan0() {
    n=0
    while [ ! -e "$ROOT/sys/class/net/wlan0" ] && [ "$n" -lt 15 ]; do
        n=$((n + 1)); sleep 2
    done
    [ -e "$ROOT/sys/class/net/wlan0" ]
}

gen_hostapd_conf() {
    # $1 = bridge (br-lan) or empty. Same proven K6 parameters;
    # only ssid/channel/encryption come from the config.
    {
        echo "interface=wlan0"
        echo "driver=nl80211"
        [ -n "$1" ] && echo "bridge=$1"
        echo "ssid=$ap_ssid"
        echo "hw_mode=g"
        echo "channel=$ap_channel"
        echo "country_code=ID"
        echo "ieee80211d=1"
        echo "auth_algs=1"
        echo "wmm_enabled=0"
        echo "ieee80211n=0"
        echo "ieee80211w=0"
        echo "ignore_broadcast_ssid=0"
        echo "beacon_int=100"
        echo "dtim_period=2"
        echo "max_num_sta=8"
        echo "ap_isolate=0"
        if [ "$ap_encryption" = "psk2" ] && [ -n "$ap_key" ]; then
            echo "wpa=2"
            echo "wpa_key_mgmt=WPA-PSK"
            echo "rsn_pairwise=CCMP"
            echo "wpa_passphrase=$ap_key"
        else
            echo "wpa=0"
        fi
        echo "ctrl_interface=/var/run/hostapd-dzawrt"
    } > "$HOSTAPD_RUN"
}

start_ap() {
    # Already running (repeated hotplug): do not start twice.
    if pid_alive "$(read_pid "$HOSTAPD_PID")"; then
        log "hostapd already running, skipping"
        return 0
    fi
    # Anti hang-loop: previous AP attempt never proved stable.
    if [ -f "$ROOT/etc/dzawrt-wifi-ap-dicoba" ] && \
       [ ! -f "$ROOT/etc/dzawrt-wifi-ap-stabil" ]; then
        if [ -f "$CONF_BAK" ] && ! cmp -s "$CONF" "$CONF_BAK"; then
            log "ANTI HANG-LOOP: AP settings not proven, restoring last known-good config"
            cp "$CONF_BAK" "$CONF" 2>/dev/null || true
            rm -f "$ROOT/etc/dzawrt-wifi-ap-dicoba" 2>/dev/null || true
            sync 2>/dev/null || true
            load_conf
        else
            log "ANTI HANG-LOOP: previous AP not proven stable, hostapd NOT started. Retry: rm /etc/dzawrt-wifi-ap-dicoba; sync; reboot"
            : > "$ROOT/etc/dzawrt-wifi-ap-dimatikan" 2>/dev/null || true
            sync 2>/dev/null || true
            return 0
        fi
    fi
    wait_wlan0 || { log "wlan0 missing, hostapd not started"; return 0; }
    # Wait for br-lan (netifd lan) up to ~30s; without bridge the
    # SSID still shows, DHCP follows once the bridge exists.
    n=0
    while [ ! -e "$ROOT/sys/class/net/br-lan" ] && [ "$n" -lt 15 ]; do
        n=$((n + 1)); sleep 2
    done
    mkdir -p "$ROOT/tmp" 2>/dev/null || true
    if [ -e "$ROOT/sys/class/net/br-lan" ]; then
        gen_hostapd_conf br-lan
        log "br-lan present, AP bridged to lan (dnsmasq DHCP)"
    else
        gen_hostapd_conf ""
        log "br-lan missing, AP without bridge (SSID only)"
    fi
    # Tried marker + sync BEFORE hostapd touches the radio.
    rm -f "$ROOT/etc/dzawrt-wifi-ap-stabil" 2>/dev/null || true
    : > "$ROOT/etc/dzawrt-wifi-ap-dicoba" 2>/dev/null || true
    sync 2>/dev/null || true
    "$IP" link set wlan0 up >> "$LOG" 2>&1 || log "ip link set wlan0 up failed"
    log "starting hostapd directly on wlan0 (bypassing netifd), ssid=$ap_ssid channel=$ap_channel encryption=$ap_encryption"
    "$HOSTAPD" -B -P "$HOSTAPD_PID" "$HOSTAPD_RUN" >> "$LOG" 2>&1
    if [ "$?" != 0 ]; then
        log "hostapd failed to start, tried marker kept (next boot skips AP or restores backup)"
        return 0
    fi
    sleep "$PANTAU"
    load_conf
    if [ "$enabled" = 0 ]; then
        log "WiFi disabled during AP monitor, not restoring"
        return 0
    fi
    pid="$(read_pid "$HOSTAPD_PID")"
    if pid_alive "$pid" && \
       "$IW" dev wlan0 info 2>/dev/null | grep -q 'type AP'; then
        : > "$ROOT/etc/dzawrt-wifi-ap-stabil" 2>/dev/null || true
        rm -f "$ROOT/etc/dzawrt-wifi-ap-dicoba" 2>/dev/null || true
        cp "$CONF" "$CONF_BAK" 2>/dev/null || true
        sync 2>/dev/null || true
        log "AP stable ${PANTAU}s (pid=$pid, wlan0 type AP), config saved as known-good"
    else
        log "AP not proven stable after ${PANTAU}s (pid=$pid), tried marker kept"
        # Runtime failure (no hang): restore known-good AP now.
        if [ -f "$CONF_BAK" ] && ! cmp -s "$CONF" "$CONF_BAK"; then
            log "restoring last known-good AP config"
            cp "$CONF_BAK" "$CONF" 2>/dev/null || true
            rm -f "$ROOT/etc/dzawrt-wifi-ap-dicoba" 2>/dev/null || true
            stop_all; load_conf; start_ap
        fi
    fi
}

gen_wpa_conf() {
    {
        echo "ctrl_interface=/var/run/wpa_supplicant-dzawrt"
        echo "country=ID"
        echo "network={"
        echo "    ssid=\"$sta_ssid\""
        if [ "$sta_encryption" = "psk2" ] && [ -n "$sta_key" ]; then
            echo "    key_mgmt=WPA-PSK"
            echo "    psk=\"$sta_key\""
        else
            echo "    key_mgmt=NONE"
        fi
        echo "    scan_ssid=1"
        echo "}"
    } > "$WPA_RUN"
    chmod 600 "$WPA_RUN" 2>/dev/null || true
}

sta_connected() {
    "$IW" dev wlan0 link 2>/dev/null | grep -q '^Connected to'
}
sta_has_ip() {
    "$IP" -4 addr show dev wlan0 2>/dev/null | grep -q 'inet '
}

start_sta() {
    if [ -z "$sta_ssid" ]; then
        log "station mode without SSID, falling back to AP"
        mode=ap; save_conf; start_ap; return 0
    fi
    # Anti hang-loop / lockout: previous station attempt never
    # proved stable -> fall back to AP so LuCI stays reachable.
    if [ -f "$ROOT/etc/dzawrt-wifi-sta-dicoba" ] && \
       [ ! -f "$ROOT/etc/dzawrt-wifi-sta-stabil" ]; then
        log "ANTI LOCKOUT: previous station attempt not proven, falling back to AP mode"
        rm -f "$ROOT/etc/dzawrt-wifi-sta-dicoba" 2>/dev/null || true
        mode=ap; save_conf; start_ap; return 0
    fi
    wait_wlan0 || { log "wlan0 missing, station not started"; return 0; }
    mkdir -p "$ROOT/tmp" 2>/dev/null || true
    gen_wpa_conf
    rm -f "$ROOT/etc/dzawrt-wifi-sta-stabil" 2>/dev/null || true
    : > "$ROOT/etc/dzawrt-wifi-sta-dicoba" 2>/dev/null || true
    sync 2>/dev/null || true
    # Leave the LAN bridge and return the vif to managed type.
    "$IP" link set wlan0 nomaster >> "$LOG" 2>&1 || true
    "$IP" link set wlan0 down >> "$LOG" 2>&1 || true
    timeout 10 "$IW" dev wlan0 set type managed >> "$LOG" 2>&1 || \
        log "iw set type managed failed (continuing)"
    "$IP" link set wlan0 up >> "$LOG" 2>&1 || log "ip link set wlan0 up failed"
    log "starting wpa_supplicant directly on wlan0 (bypassing netifd), ssid=$sta_ssid"
    "$WPA" -B -i wlan0 -D nl80211 -c "$WPA_RUN" -P "$WPA_PID" >> "$LOG" 2>&1
    if [ "$?" != 0 ]; then
        log "wpa_supplicant failed to start, falling back to AP"
        rm -f "$ROOT/etc/dzawrt-wifi-sta-dicoba" 2>/dev/null || true
        mode=ap; save_conf; stop_all; start_ap; return 0
    fi
    # DHCP client on wlan0 (busybox udhcpc, not netifd).
    "$UDHCPC" -i wlan0 -p "$DHCP_PID" -b -t 10 -T 3 \
        -s /usr/share/udhcpc/default.script >> "$LOG" 2>&1 || \
        log "udhcpc start failed"
    # NAT for LAN clients behind the station uplink (WISP style).
    echo 1 > "$ROOT/proc/sys/net/ipv4/ip_forward" 2>/dev/null || true
    "$IPTABLES" -t nat -C POSTROUTING -o wlan0 -j MASQUERADE 2>/dev/null || \
        "$IPTABLES" -t nat -A POSTROUTING -o wlan0 -j MASQUERADE >> "$LOG" 2>&1 || true
    # Monitor: association + DHCP lease within the timeout.
    n=0
    while [ "$n" -lt "$STA_TIMEOUT" ]; do
        load_conf
        if [ "$enabled" = 0 ]; then
            log "WiFi disabled during station monitor, not falling back"
            return 0
        fi
        if sta_connected && sta_has_ip; then
            : > "$ROOT/etc/dzawrt-wifi-sta-stabil" 2>/dev/null || true
            rm -f "$ROOT/etc/dzawrt-wifi-sta-dicoba" 2>/dev/null || true
            cp "$CONF" "$CONF_BAK" 2>/dev/null || true
            sync 2>/dev/null || true
            log "station connected with DHCP lease after ${n}s, config saved as known-good"
            return 0
        fi
        n=$((n + 2)); sleep 2
    done
    log "station not connected within ${STA_TIMEOUT}s, falling back to AP mode"
    rm -f "$ROOT/etc/dzawrt-wifi-sta-dicoba" 2>/dev/null || true
    mode=ap; save_conf; stop_all; start_ap
}

load_conf
case "${1:-start}" in
    start|apply)
        # Boot/hotplug and LuCI apply share this path. On apply the
        # caller stops the old mode first via "apply" handling in
        # rpcd (stop + start in background). A manual Disable
        # persists: enabled=0 keeps WiFi off across reboots.
        if [ "$enabled" = 0 ]; then
            log "WiFi disabled in config, not starting (enable from LuCI Network > WiFi DzaWrt)"
            stop_all
            radio_down
        else
            case "$mode" in
                sta) start_sta ;;
                *)   start_ap ;;
            esac
        fi
        ;;
    ap)  enabled=1; mode=ap;  save_conf; stop_all; start_ap ;;
    sta) enabled=1; mode=sta; save_conf; stop_all; start_sta ;;
    enable) enable_wifi ;;
    disable) disable_wifi ;;
    stop) stop_all ;;
    *) echo "usage: $0 [start|apply|ap|sta|enable|disable|stop]" >&2; exit 1 ;;
esac
exit 0
