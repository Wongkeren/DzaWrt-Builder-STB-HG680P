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
# Usage: dzawrt-wifi.sh [start|apply|ap|sta|enable|disable|stop|ap-internet|reapply]
# enabled=0 in the config keeps WiFi off across reboots until the
# user enables it again from LuCI (manual Enable/Disable).
ROOT="${DZAWRT_WIFI_ROOT:-}"
HOSTAPD="${DZAWRT_HOSTAPD_BIN:-/usr/sbin/hostapd}"
WPA="${DZAWRT_WPA_BIN:-/usr/sbin/wpa_supplicant}"
IP="${DZAWRT_IP_BIN:-ip}"
IW="${DZAWRT_IW_BIN:-iw}"
UDHCPC="${DZAWRT_UDHCPC_BIN:-udhcpc}"
IPTABLES="${DZAWRT_IPTABLES_BIN:-iptables}"
NFT="${DZAWRT_NFT_BIN:-nft}"
DNSMASQ_INIT="${DZAWRT_DNSMASQ_INIT:-/etc/init.d/dnsmasq}"
UDHCPC_SCRIPT="${DZAWRT_UDHCPC_SCRIPT:-/usr/lib/dzawrt/udhcpc.script}"
UCI="${DZAWRT_UCI_BIN:-uci}"
CONF="$ROOT/etc/dzawrt/wifi.conf"
CONF_BAK="$ROOT/etc/dzawrt/wifi.conf.bak"
HOSTAPD_RUN="$ROOT/tmp/dzawrt-hostapd.conf"
HOSTAPD_PID="$ROOT/tmp/dzawrt-hostapd.pid"
WPA_RUN="$ROOT/tmp/dzawrt-wpa.conf"
WPA_PID="$ROOT/tmp/dzawrt-wpa.pid"
DHCP_PID="$ROOT/tmp/dzawrt-udhcpc.pid"
LOG="$ROOT/tmp/dzawrt-wifi.log"
LEASE_FILE="$ROOT/tmp/dzawrt-sta-lease"
RESOLV_AUTO="$ROOT/tmp/resolv.conf.d/resolv.conf.auto"
PANTAU="${DZAWRT_WIFI_PANTAU:-60}"
STA_TIMEOUT="${DZAWRT_WIFI_STA_TIMEOUT:-60}"

log() {
    echo "dzawrt-wifi: $*" >> "$LOG" 2>/dev/null || true
    echo "dzawrt-wifi: $*" >> "$ROOT/etc/dzawrt-wifi.log" 2>/dev/null || true
    [ -n "$ROOT" ] || logger -t dzawrt-wifi "$*" 2>/dev/null || true
}

# Defaults = proven K6 AP. Config file overrides.
enabled=1; mode=ap; ap_ssid=DzaWrt; ap_channel=6; ap_htmode=ht20; ap_txpower=0; ap_max_sta=8; ap_isolate=0; ap_hidden=0; ap_country=ID; sched_enabled=0; sched_off=23:00; sched_on=05:00; ap_encryption=none; ap_key=
sta_ssid=; sta_encryption=none; sta_key=; sta_channel=; sta_interface=wwan
load_conf() {
    enabled=1; mode=ap; ap_ssid=DzaWrt; ap_channel=6; ap_htmode=ht20; ap_txpower=0; ap_max_sta=8; ap_isolate=0; ap_hidden=0; ap_country=ID; sched_enabled=0; sched_off=23:00; sched_on=05:00; ap_encryption=none; ap_key=
    sta_ssid=; sta_encryption=none; sta_key=; sta_channel=; sta_interface=wwan
    [ -f "$CONF" ] && . "$CONF"
    case "$ap_channel" in ''|*[!0-9]*) ap_channel=6 ;; esac
    [ "$ap_channel" -ge 1 ] && [ "$ap_channel" -le 13 ] || ap_channel=6
    [ -n "$ap_ssid" ] || ap_ssid=DzaWrt
    case "$enabled" in 0) ;; *) enabled=1 ;; esac
    case "$sta_channel" in ''|*[!0-9]*) sta_channel= ;; esac
    case "$sta_interface" in
        ''|[!A-Za-z]*|*[!A-Za-z0-9_]*|lan|loopback) sta_interface=wwan ;;
    esac
    [ "${#sta_interface}" -le 15 ] || sta_interface=wwan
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
        echo "ap_htmode='$(esc "$ap_htmode")'"
        echo "ap_txpower='$(esc "$ap_txpower")'"
        echo "ap_max_sta='$(esc "$ap_max_sta")'"
        echo "ap_isolate='$(esc "$ap_isolate")'"
        echo "ap_hidden='$(esc "$ap_hidden")'"
        echo "ap_country='$(esc "$ap_country")'"
        echo "sched_enabled='$(esc "$sched_enabled")'"
        echo "sched_off='$(esc "$sched_off")'"
        echo "sched_on='$(esc "$sched_on")'"
        echo "ap_encryption='$(esc "$ap_encryption")'"
        echo "ap_key='$(esc "$ap_key")'"
        echo "sta_ssid='$(esc "$sta_ssid")'"
        echo "sta_encryption='$(esc "$sta_encryption")'"
        echo "sta_key='$(esc "$sta_key")'"
        echo "sta_channel='$(esc "$sta_channel")'"
        echo "sta_interface='$(esc "$sta_interface")'"
    } > "$CONF.tmp" && mv "$CONF.tmp" "$CONF"
    chmod 600 "$CONF" 2>/dev/null || true
    sync 2>/dev/null || true
}

pid_alive() { [ -n "$1" ] && kill -0 "$1" 2>/dev/null; }
read_pid() { cat "$1" 2>/dev/null; }


# Client UCI interface (stock Join Network style): proto none
# and NO device option at all, so it shows in LuCI Interfaces
# and joins the wan firewall zone while netifd has no reference
# to wlan0 to evaluate on any reload. The radio name is kept
# only as dzawrt_device data. HARDWARE LESSON 2026-12-25: creating it BEFORE
# association and running ifup + firewall reload made netifd
# touch wlan0 and hung the box (LuCI XHR timeout, Bad Gateway),
# while wpa_supplicant + udhcpc alone connected fine. So the
# interface is created only AFTER station+DHCP prove stable,
# with auto=0 and NO ifup / NO network or firewall reload:
# netifd never brings wlan0 up or down. udhcpc (proven) keeps
# owning the lease; NAT is the manual masquerade rule. The
# created name is tracked in a marker so AP/disable/fallback
# can remove it cleanly even if the user later picks another
# name. An iface dicoba marker guards the creation step itself:
# if it ever hangs, the next boot skips creation and the client
# still connects via udhcpc.
STA_IFACE_MARKER="$ROOT/etc/dzawrt-wifi-sta-interface"
valid_iface_name() {
    [ -n "$1" ] && [ "${#1}" -le 15 ] || return 1
    case "$1" in [!A-Za-z]*|*[!A-Za-z0-9_]*|lan|loopback) return 1 ;; esac
    return 0
}
create_sta_interface() {
    valid_iface_name "$sta_interface" || sta_interface=wwan
    existing="$("$UCI" -q get "network.$sta_interface" 2>/dev/null)"
    if [ -n "$existing" ]; then
        dev="$("$UCI" -q get "network.$sta_interface.device" 2>/dev/null)"
        [ -n "$dev" ] || dev="$("$UCI" -q get "network.$sta_interface.dzawrt_device" 2>/dev/null)"
        if [ -n "$dev" ] && [ "$dev" != "wlan0" ]; then
            log "UCI interface $sta_interface already used by device $dev, not touching it; DHCP via udhcpc"
            return 1
        fi
    fi
    # Anti hang-loop marker before the (only remaining) UCI step.
    rm -f "$ROOT/etc/dzawrt-wifi-sta-iface-stabil" 2>/dev/null || true
    : > "$ROOT/etc/dzawrt-wifi-sta-iface-dicoba" 2>/dev/null || true
    sync 2>/dev/null || true
    # Record the lease address on the interface itself: an
    # auto=0 interface is never started by netifd, so the
    # Interfaces page cannot show its runtime IPv4. The IP is
    # stored as interface data (visible in Edit) and shown
    # live in the WiFi DzaWrt status card instead.
    wan_a="$(addr_of wlan0)"; wan_ip="${wan_a%/*}"
    sta_gw="$(lease_field router)"; sta_dns="$(lease_field dns)"
    sta_mask="$(lease_field mask)"; [ -n "$sta_mask" ] || sta_mask='255.255.255.0'
    "$UCI" -q batch <<EOF 2>>"$LOG"
set network.$sta_interface=interface
set network.$sta_interface.proto='none'
delete network.$sta_interface.device
set network.$sta_interface.dzawrt_device='wlan0'
set network.$sta_interface.auto='0'
set network.$sta_interface.ipaddr='$wan_ip'
set network.$sta_interface.netmask='$sta_mask'
set network.$sta_interface.gateway='$sta_gw'
set network.$sta_interface.dns='$sta_dns'
set network.$sta_interface.dzawrt_ip='$wan_ip'
commit network
EOF
    [ "$?" = 0 ] || { log "creating UCI interface $sta_interface failed; DHCP via udhcpc"; return 1; }
    # Join the wan firewall zone (forwarding/NAT) when present.
    zone=0
    while [ "$zone" -lt 8 ]; do
        zname="$("$UCI" -q get "firewall.@zone[$zone].name" 2>/dev/null)" || break
        [ -n "$zname" ] || break
        if [ "$zname" = "wan" ]; then
            "$UCI" -q add_list "firewall.@zone[$zone].network=$sta_interface" 2>>"$LOG" || true
            "$UCI" -q commit firewall 2>>"$LOG" || true
            break
        fi
        zone=$((zone + 1))
    done
    echo "$sta_interface" > "$STA_IFACE_MARKER" 2>/dev/null || true
    : > "$ROOT/etc/dzawrt-wifi-sta-iface-stabil" 2>/dev/null || true
    rm -f "$ROOT/etc/dzawrt-wifi-sta-iface-dicoba" 2>/dev/null || true
    sync 2>/dev/null || true
    # No ifup, no reload: netifd must not touch wlan0 (hang).
    log "UCI client interface $sta_interface created after stable station (proto none, no device, auto=0, no ifup/reload)"
    return 0
}
remove_sta_interface() {
    names=""
    [ -f "$STA_IFACE_MARKER" ] && names="$(cat "$STA_IFACE_MARKER" 2>/dev/null)"
    case " $names " in *" $sta_interface "*) ;; *) names="$names $sta_interface" ;; esac
    removed=0
    for name in $names; do
        valid_iface_name "$name" || continue
        dev="$("$UCI" -q get "network.$name.device" 2>/dev/null)"
        [ -n "$dev" ] || dev="$("$UCI" -q get "network.$name.dzawrt_device" 2>/dev/null)"
        # Only remove our own wlan0 client interface. Since the
        # no-device change it carries dzawrt_device, not device;
        # checking device alone left wwan behind on AP switch
        # and the next client connect rejected its own name
        # (hardware 2026-12-26).
        [ "$dev" = "wlan0" ] || continue
        # No ifdown: auto=0 interface was never brought up by
        # netifd, and netifd must not touch wlan0.
        zone=0
        while [ "$zone" -lt 8 ]; do
            zname="$("$UCI" -q get "firewall.@zone[$zone].name" 2>/dev/null)" || break
            [ -n "$zname" ] || break
            if [ "$zname" = "wan" ]; then
                "$UCI" -q del_list "firewall.@zone[$zone].network=$name" 2>>"$LOG" || true
                break
            fi
            zone=$((zone + 1))
        done
        "$UCI" -q delete "network.$name" 2>>"$LOG" || true
        removed=1
        log "UCI client interface $name removed"
    done
    if [ "$removed" = 1 ]; then
        "$UCI" -q commit network 2>>"$LOG" || true
        "$UCI" -q commit firewall 2>>"$LOG" || true
        # No firewall reload (manual masquerade rule is ours).
    fi
    rm -f "$STA_IFACE_MARKER" 2>/dev/null || true
    sync 2>/dev/null || true
}

# --- Client internet plumbing (own path, no netifd on wlan0) ---
# HARDWARE LESSON 2026-12-25 run #44: client associated + DHCP
# lease, but ping 8.8.8.8 100% loss, DNS REFUSED. Causes: LAN
# subnet 192.168.1.0/24 identical to upstream (gateway = own LAN
# IP), NAT added via legacy iptables (empty under fw4/nftables),
# and dnsmasq never learned the upstream DNS. Fixes below run
# only after station+DHCP prove stable: nftables masquerade out
# wlan0, LAN->wlan0 forwarding (wan zone only lists usb0/eth1,
# so fw4 rejects LAN->wlan0), Google DNS into dnsmasq
# resolvfile, and on subnet
# conflict only warns in LuCI (user changes LAN subnet manually).
addr_of() { # $1=dev -> "ip/prefix" or empty
    "$IP" -4 addr show dev "$1" 2>/dev/null | \
        sed -n 's/.*inet \([0-9.]*\/[0-9]*\).*/\1/p' | head -1
}
net_of() { # $1=ip $2=prefix -> network address
    printf '%s %s\n' "$1" "$2" | awk -F'[. ]' '{
        ip = $1*16777216 + $2*65536 + $3*256 + $4
        host = 32 - $5; size = 1
        for (i=0;i<host;i++) size *= 2
        net = ip - (ip % size)
        printf "%d.%d.%d.%d", net/16777216, (net%16777216)/65536, (net%65536)/256, net%256 }'
}
mask_prefix() { # dotted netmask -> prefix, default 24
    case "$1" in
        255.255.255.0) echo 24 ;; 255.255.0.0) echo 16 ;;
        255.0.0.0) echo 8 ;; 255.255.255.128) echo 25 ;;
        *) echo 24 ;;
    esac
}
lease_field() { # $1=key from udhcpc lease record
    [ -f "$LEASE_FILE" ] && sed -n "s/^$1=//p" "$LEASE_FILE" | head -1
}
nat_setup() { # $1 = upstream device (wlan0 in client mode,
    # whatever carries the default route in AP mode: modem,
    # USB tethering, ethernet WAN, ...)
    dev="$1"
    case "$dev" in
        ''|*[!A-Za-z0-9_.-]*)
            log "NAT setup skipped, invalid upstream device '$dev'"
            return 1 ;;
    esac
    echo 1 > "$ROOT/proc/sys/net/ipv4/ip_forward" 2>/dev/null || true
    mkdir -p "$ROOT/tmp" 2>/dev/null || true
    echo "$dev" > "$ROOT/tmp/dzawrt-nat-dev" 2>/dev/null || true
    if "$NFT" -f - >> "$LOG" 2>&1 <<EOF
table ip dzawrt_wifi {
    chain postrouting {
        type nat hook postrouting priority 100; policy accept;
        oifname "$dev" masquerade
    }
}
EOF
    then
        # Forwarding rules must live INSIDE fw4's own forward
        # chain, ahead of its reject. An accept in our own
        # base chain (even priority -10, before fw4) does not
        # stop traversal: nftables walks every base chain at
        # the hook and only drop/reject is final, so fw4 still
        # rejected LAN->wlan0 (hardware 2026-12-25: PC ping
        # 8.8.8.8 got "Destination port unreachable" from
        # 192.168.1.1). Insert at the head of inet fw4 forward,
        # tagged with a comment so cleanup can find the
        # handles. No firewall/network reload, netifd never
        # touches wlan0. A manual firewall reload wipes these;
        # they are re-inserted on the next client/AP start and
        # on iface ifup hotplug in AP mode.
        # Stale tagged rules for a previous upstream (AP mode
        # usb0) must not satisfy the check for this one
        # (client wlan0): hardware 2026-12-26, AP->client
        # switch kept usb0 rules, log said "already in chain",
        # PC forwarding was rejected. Drop tagged rules that
        # do not name $dev, then check for $dev specifically.
        for h in $("$NFT" -a list chain inet fw4 forward 2>/dev/null | \
            grep 'dzawrt-wifi' | grep -v "\"$dev\"" | \
            sed -n 's/.*handle \([0-9][0-9]*\).*/\1/p'); do
            "$NFT" delete rule inet fw4 forward handle "$h" >> "$LOG" 2>&1 || true
        done
        if "$NFT" list chain inet fw4 forward 2>/dev/null | \
            grep 'dzawrt-wifi' | grep -q "\"$dev\""; then
            log "LAN forwarding rules for $dev already in fw4 forward chain"
        elif "$NFT" -f - >> "$LOG" 2>&1 <<EOF
insert rule inet fw4 forward iifname "br-lan" oifname "$dev" accept comment "dzawrt-wifi"
insert rule inet fw4 forward iifname "$dev" oifname "br-lan" ct state established,related accept comment "dzawrt-wifi"
EOF
        then
            log "NAT masquerade out $dev + LAN forwarding inserted into fw4 forward chain"
        else
            log "WARNING could not insert LAN forwarding into fw4 forward chain"
        fi
    else
        "$IPTABLES" -t nat -C POSTROUTING -o "$dev" -j MASQUERADE 2>/dev/null || \
            "$IPTABLES" -t nat -A POSTROUTING -o "$dev" -j MASQUERADE >> "$LOG" 2>&1 || true
        "$IPTABLES" -C FORWARD -i br-lan -o "$dev" -j ACCEPT 2>/dev/null || \
            "$IPTABLES" -A FORWARD -i br-lan -o "$dev" -j ACCEPT >> "$LOG" 2>&1 || true
        "$IPTABLES" -C FORWARD -i "$dev" -o br-lan -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT 2>/dev/null || \
            "$IPTABLES" -A FORWARD -i "$dev" -o br-lan -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT >> "$LOG" 2>&1 || true
        log "NAT masquerade + LAN forwarding out $dev via iptables fallback"
    fi
}
nat_cleanup() {
    # Remove our tagged rules from fw4's forward chain by
    # handle (inserted in nat_setup).
    for h in $("$NFT" -a list chain inet fw4 forward 2>/dev/null | \
        sed -n 's/.*dzawrt-wifi.*handle \([0-9][0-9]*\).*/\1/p'); do
        "$NFT" delete rule inet fw4 forward handle "$h" >> "$LOG" 2>&1 || true
    done
    "$NFT" delete table ip dzawrt_wifi >> "$LOG" 2>&1 || true
    devs="wlan0"
    [ -f "$ROOT/tmp/dzawrt-nat-dev" ] && \
        devs="$devs $(cat "$ROOT/tmp/dzawrt-nat-dev" 2>/dev/null)"
    for d in $devs; do
        "$IPTABLES" -t nat -D POSTROUTING -o "$d" -j MASQUERADE >> "$LOG" 2>&1 || true
        "$IPTABLES" -D FORWARD -i br-lan -o "$d" -j ACCEPT >> "$LOG" 2>&1 || true
        "$IPTABLES" -D FORWARD -i "$d" -o br-lan -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT >> "$LOG" 2>&1 || true
    done
    rm -f "$ROOT/tmp/dzawrt-nat-dev" 2>/dev/null || true
}
dns_setup() {
    # Google DNS only, not upstream DNS.
    # Mode must be 644: under a restrictive umask the file
    # landed 600 root and the ujail dnsmasq user could not read
    # it, so DNS stayed REFUSED (hardware 2026-12-25). Write via
    # a temp file with umask 022 + explicit chmod so a
    # pre-existing 600 file is replaced, never truncated in
    # place (truncation keeps the old mode). The caller then
    # restarts dnsmasq (HUP/reload is not enough under ujail).
    dns_list="8.8.8.8 8.8.4.4"
    mkdir -p "$ROOT/tmp/resolv.conf.d" 2>/dev/null || true
    chmod 755 "$ROOT/tmp/resolv.conf.d" 2>/dev/null || true
    tmp="$RESOLV_AUTO.tmp"
    ( umask 022
      {
        echo "# dzawrt-wifi Google DNS for client mode"
        for d in $dns_list; do echo "nameserver $d"; done
      } > "$tmp" ) 2>/dev/null || true
    chmod 644 "$tmp" 2>/dev/null || true
    mv "$tmp" "$RESOLV_AUTO" 2>/dev/null || true
    chmod 644 "$RESOLV_AUTO" 2>/dev/null || true
    log "Google DNS for dnsmasq: $dns_list"
}
dns_cleanup() {
    # AP/disable teardown; the caller restarts dnsmasq after.
    if [ -f "$RESOLV_AUTO" ] && grep -q 'dzawrt-wifi Google DNS' "$RESOLV_AUTO" 2>/dev/null; then
        rm -f "$RESOLV_AUTO" 2>/dev/null || true
    elif [ -f "$RESOLV_AUTO" ]; then
        # Not ours: leave content, keep it readable by the
        # ujail dnsmasq user.
        chmod 644 "$RESOLV_AUTO" 2>/dev/null || true
    fi
}
dnsmasq_restart() {
    # Full restart, not reload/HUP: ujail dnsmasq only re-reads
    # the resolvfile on restart (hardware 2026-12-25).
    [ -x "$ROOT$DNSMASQ_INIT" ] && "$ROOT$DNSMASQ_INIT" restart >> "$LOG" 2>&1 || \
    [ -x "$DNSMASQ_INIT" ] && [ -z "$ROOT" ] && "$DNSMASQ_INIT" restart >> "$LOG" 2>&1 || true
}
lan_current() { # echoes "ip prefix"
    ip="$("$UCI" -q get network.lan.ipaddr 2>/dev/null)"
    if [ -n "$ip" ]; then
        echo "$ip $(mask_prefix "$("$UCI" -q get network.lan.netmask 2>/dev/null)")"
    else
        a="$(addr_of br-lan)"
        [ -n "$a" ] && echo "${a%/*} ${a#*/}"
    fi
}
subnet_warn_if_conflict() {
    # no automatic LAN shift; the user changes the LAN
    # subnet themselves. Only warn (log + LuCI status card).
    wan_a="$(addr_of wlan0)"; [ -n "$wan_a" ] || return 0
    wan_net="$(net_of "${wan_a%/*}" "${wan_a#*/}")"
    set -- $(lan_current); lan_ip="$1"; lan_pfx="${2:-24}"
    [ -n "$lan_ip" ] || return 0
    if [ "$(net_of "$lan_ip" "$lan_pfx")" = "$wan_net" ]; then
        log "WARNING subnet conflict: LAN $lan_ip/$lan_pfx same as upstream $wan_net; change the LAN subnet manually (LuCI Network > Interfaces > lan) for client internet"
    fi
}
restore_lan() {
    # Client teardown: NAT + upstream DNS cleanup. The LAN
    # subnet is never changed automatically.
    nat_cleanup
    dns_cleanup
    dnsmasq_restart
}
setup_client_network() {
    nat_setup wlan0
    dns_setup
    subnet_warn_if_conflict
    dnsmasq_restart
}

# AP internet sharing: whatever carries the default route
# (modem, phone USB tethering, ethernet WAN, ...) is shared to
# AP/LAN clients the same way client mode shares wlan0: fw4
# forward insert + NAT masquerade + Google DNS. The one
# exception is a WiFi upstream: one radio cannot be station
# and AP at the same time, so wlan0/br-lan defaults are
# skipped. Called after AP proves stable and again on iface
# ifup hotplug, because the upstream (tethering/modem) may
# only appear after the AP is already up.
default_dev() {
    # First default-route device that can actually be an
    # upstream. A stale client-mode default via wlan0 may
    # still be listed first (metric 0) after switching to AP
    # (hardware 2026-12-25: default via hotspot dev wlan0
    # beat tethering usb0 metric 20 and AP clients had no
    # internet), so skip wlan0/br-lan instead of taking the
    # first line blindly.
    "$IP" route show default 2>/dev/null | \
        sed -n 's/.* dev \([^ ]*\).*/\1/p' | \
        grep -v -e '^wlan0$' -e '^br-lan$' | head -1
}
clean_wlan0_addr() {
    # Client teardown: udhcpc is killed, its deconfig never
    # runs, so the lease IP and default route stay on wlan0.
    # In AP mode that stale default (metric 0) wins over the
    # real upstream (tethering/modem metric 20) and AP
    # clients get no internet. Remove both; AP wlan0 is a
    # bridge member and must not carry an IP.
    # Timeout-guarded: when the vendor driver is locked (e.g.
    # wpad's global wdev set_config raced us, hardware
    # 2026-12-26), a plain ip route del blocks forever in D
    # state and AP startup never reaches hostapd.
    n=0
    while [ "$n" -lt 4 ] && \
        timeout 3 "$IP" route del default dev wlan0 >> "$LOG" 2>&1; do
        n=$((n + 1))
    done
    timeout 3 "$IP" addr flush dev wlan0 >> "$LOG" 2>&1 || true
}
ensure_ap_bridge() {
    # A network reload after hostapd starts drops wlan0 from
    # br-lan (it is not in the network config), so AP clients
    # associate but DHCP never reaches dnsmasq (hardware
    # 2026-12-26: br-lan held only eth0, HP failed to connect
    # until wlan0 was re-added by hand). Re-attach whenever
    # AP sharing is (re)applied.
    [ -e "$ROOT/sys/class/net/br-lan" ] || return 0
    [ -e "$ROOT/sys/class/net/wlan0" ] || return 0
    [ -e "$ROOT/sys/class/net/br-lan/brif/wlan0" ] && return 0
    timeout 5 ip link set wlan0 master br-lan 2>/dev/null || true
    log "wlan0 dipasang kembali ke br-lan"
}

setup_ap_internet() {
    ensure_ap_bridge
    dev="$(default_dev)"
    case "$dev" in
        ''|wlan0|br-lan)
            log "AP internet sharing skipped, no upstream default route (dev='$dev')"
            return 0 ;;
    esac
    nat_setup "$dev"
    dns_setup
    dnsmasq_restart
    log "AP internet sharing via upstream $dev"
}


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
    remove_sta_interface
    restore_lan
    clean_wlan0_addr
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
        n=$((n + 1)); sleep 1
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
        echo "country_code=$ap_country"
        echo "ieee80211d=1"
        echo "auth_algs=1"
        # HT20 keeps the proven stable parameters (802.11g,
        # ~21 Mbps measured). HT40 is opt-in from LuCI for
        # speed; anti hang-loop + known-good restore guard it.
        if [ "$ap_htmode" = ht40 ]; then
            echo "wmm_enabled=1"
            echo "ieee80211n=1"
            echo "ht_capab=[HT40+][SHORT-GI-40]"
        else
            echo "wmm_enabled=0"
            echo "ieee80211n=0"
        fi
        case "$ap_encryption" in
            sae) echo "ieee80211w=2" ;;
            sae-mixed) echo "ieee80211w=1" ;;
            *) echo "ieee80211w=0" ;;
        esac
        echo "ignore_broadcast_ssid=$ap_hidden"
        echo "beacon_int=100"
        echo "dtim_period=2"
        echo "max_num_sta=$ap_max_sta"
        echo "ap_isolate=$ap_isolate"
        case "$ap_encryption" in
            wep)
                echo "wpa=0"
                echo "auth_algs=1"
                echo "wep_default_key=0"
                echo "wep_key0=\"$ap_key\""
                ;;
            psk)
                echo "wpa=1"
                echo "wpa_key_mgmt=WPA-PSK"
                echo "wpa_pairwise=TKIP"
                echo "wpa_passphrase=$ap_key"
                ;;
            psk2)
                echo "wpa=2"
                echo "wpa_key_mgmt=WPA-PSK"
                echo "rsn_pairwise=CCMP"
                echo "wpa_passphrase=$ap_key"
                ;;
            psk-mixed)
                echo "wpa=3"
                echo "wpa_key_mgmt=WPA-PSK"
                echo "wpa_pairwise=TKIP"
                echo "rsn_pairwise=CCMP"
                echo "wpa_passphrase=$ap_key"
                ;;
            sae)
                echo "wpa=2"
                echo "wpa_key_mgmt=SAE"
                echo "rsn_pairwise=CCMP"
                echo "sae_password=$ap_key"
                ;;
            sae-mixed)
                echo "wpa=2"
                echo "wpa_key_mgmt=WPA-PSK SAE"
                echo "rsn_pairwise=CCMP"
                echo "wpa_passphrase=$ap_key"
                echo "sae_password=$ap_key"
                ;;
            *)
                echo "wpa=0"
                ;;
        esac
        echo "ctrl_interface=/var/run/hostapd-dzawrt"
        # Blocked clients (LuCI Blokir): hostapd deny list.
        mkdir -p "$ROOT/etc/dzawrt" 2>/dev/null || true
        [ -f "$ROOT/etc/dzawrt/blocked-macs" ] || \
            : > "$ROOT/etc/dzawrt/blocked-macs" 2>/dev/null || true
        echo "macaddr_acl=0"
        echo "deny_mac_file=$ROOT/etc/dzawrt/blocked-macs"
    } > "$HOSTAPD_RUN"
}

start_ap() {
    # AP mode has no client UCI interface; clean client NAT/DNS.
    remove_sta_interface
    restore_lan
    # Already running (repeated hotplug): do not start twice,
    # but re-apply AP internet sharing in case the upstream
    # (modem/tethering) appeared after the AP came up.
    if pid_alive "$(read_pid "$HOSTAPD_PID")"; then
        log "hostapd already running, skipping"
        setup_ap_internet
        return 0
    fi
    # Anti hang-loop: previous AP attempt never proved stable.
    # Runtime applies (user in LuCI, LAN reachable) skip the
    # restore: changing SSID twice within the 60s monitor
    # window reverted the new name (hardware 2026-12-26).
    if [ "${DZAWRT_RUNTIME:-0}" != 1 ] && \
       [ -f "$ROOT/etc/dzawrt-wifi-ap-dicoba" ] && \
       [ ! -f "$ROOT/etc/dzawrt-wifi-ap-stabil" ]; then
        if [ -f "$CONF_BAK" ] && ! cmp -s "$CONF" "$CONF_BAK"; then
            log "ANTI HANG-LOOP: AP settings not proven, restoring last known-good config"
            cp "$CONF_BAK" "$CONF" 2>/dev/null || true
            rm -f "$ROOT/etc/dzawrt-wifi-ap-dicoba" 2>/dev/null || true
            sync 2>/dev/null || true
            load_conf
        elif [ ! -f "$ROOT/etc/dzawrt-wifi-ap-retry" ]; then
            # One automatic retry: the previous failure may have
            # been external (wpad wdev race, hardware 2026-12-26)
            # and holding AP forever needs manual marker removal.
            # Retry once with the same config; a second failure
            # holds as before.
            log "ANTI HANG-LOOP: previous AP not proven stable, retrying once automatically"
            : > "$ROOT/etc/dzawrt-wifi-ap-retry" 2>/dev/null || true
            rm -f "$ROOT/etc/dzawrt-wifi-ap-dicoba" \
                  "$ROOT/etc/dzawrt-wifi-ap-dimatikan" 2>/dev/null || true
            sync 2>/dev/null || true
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
    while [ ! -e "$ROOT/sys/class/net/br-lan" ] && [ "$n" -lt 30 ]; do
        n=$((n + 1)); sleep 1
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
    clean_wlan0_addr
    timeout 5 "$IP" link set wlan0 up >> "$LOG" 2>&1 || log "ip link set wlan0 up failed or timed out"
    log "starting hostapd directly on wlan0 (bypassing netifd), ssid=$ap_ssid channel=$ap_channel encryption=$ap_encryption"
    "$HOSTAPD" -B -P "$HOSTAPD_PID" "$HOSTAPD_RUN" >> "$LOG" 2>&1
    if [ "$?" != 0 ]; then
        log "hostapd failed to start, tried marker kept (next boot skips AP or restores backup)"
        return 0
    fi
    # Share whatever upstream exists to AP clients right away;
    # nft/DNS only, never touches the radio.
    setup_ap_internet
    if [ "$ap_txpower" != 0 ]; then
        timeout 5 "$IW" dev wlan0 set txpower fixed $((ap_txpower * 100)) 2>/dev/null || true
    fi
    # Stability monitor in background: SSID is already up, do
    # not block boot/reboot for PANTAU seconds.
    gen=$(cat "$ROOT/tmp/dzawrt-ap-gen" 2>/dev/null || echo 0)
    gen=$((gen + 1)); echo "$gen" > "$ROOT/tmp/dzawrt-ap-gen" 2>/dev/null || true
    ( sleep "$PANTAU"; ap_monitor "$gen" ) >/dev/null 2>&1 &
    return 0
}
ap_monitor() {
    # Stale monitor from a previous AP start must not restore
    # or bless a newer config.
    [ "$(cat "$ROOT/tmp/dzawrt-ap-gen" 2>/dev/null)" = "$1" ] || return 0
    load_conf
    if [ "$enabled" = 0 ]; then
        log "WiFi disabled during AP monitor, not restoring"
        return 0
    fi
    pid="$(read_pid "$HOSTAPD_PID")"
    if pid_alive "$pid" && \
       timeout 5 "$IW" dev wlan0 info 2>/dev/null | grep -q 'type AP'; then
        : > "$ROOT/etc/dzawrt-wifi-ap-stabil" 2>/dev/null || true
        rm -f "$ROOT/etc/dzawrt-wifi-ap-retry" 2>/dev/null || true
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
        case "$sta_encryption" in
            wep)
                echo "    key_mgmt=NONE"
                echo "    wep_key0=\"$sta_key\""
                echo "    wep_tx_keyidx=0"
                ;;
            psk)
                echo "    key_mgmt=WPA-PSK"
                echo "    proto=WPA"
                echo "    pairwise=TKIP CCMP"
                echo "    group=TKIP CCMP"
                echo "    psk=\"$sta_key\""
                ;;
            psk2)
                echo "    key_mgmt=WPA-PSK"
                echo "    proto=RSN"
                echo "    pairwise=CCMP"
                echo "    psk=\"$sta_key\""
                ;;
            psk-mixed)
                echo "    key_mgmt=WPA-PSK"
                echo "    proto=WPA RSN"
                echo "    pairwise=TKIP CCMP"
                echo "    group=TKIP CCMP"
                echo "    psk=\"$sta_key\""
                ;;
            sae)
                echo "    key_mgmt=SAE"
                echo "    ieee80211w=2"
                echo "    sae_password=\"$sta_key\""
                ;;
            sae-mixed)
                echo "    key_mgmt=WPA-PSK SAE"
                echo "    ieee80211w=1"
                echo "    psk=\"$sta_key\""
                echo "    sae_password=\"$sta_key\""
                ;;
            *)
                echo "    key_mgmt=NONE"
                ;;
        esac
        case "$sta_channel" in
            ''|*[!0-9]*) ;;
            *) echo "    freq_list=$((2407 + sta_channel * 5))" ;;
        esac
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
    # Proven order first: wpa_supplicant association + udhcpc
    # lease. The UCI interface comes only after that is stable
    # (creating it first + ifup hung the box, 2026-12-25).
    log "starting wpa_supplicant directly on wlan0 (bypassing netifd), ssid=$sta_ssid interface=$sta_interface"
    "$WPA" -B -i wlan0 -D nl80211 -c "$WPA_RUN" -P "$WPA_PID" >> "$LOG" 2>&1
    if [ "$?" != 0 ]; then
        log "wpa_supplicant failed to start, falling back to AP"
        rm -f "$ROOT/etc/dzawrt-wifi-sta-dicoba" 2>/dev/null || true
        mode=ap; save_conf; stop_all; start_ap; return 0
    fi
    # DHCP via busybox udhcpc: the proven path. netifd DHCP via
    # the UCI interface is what hung, so it never owns wlan0.
    "$UDHCPC" -i wlan0 -p "$DHCP_PID" -b -t 10 -T 3 \
        -s "$UDHCPC_SCRIPT" >> "$LOG" 2>&1 || \
        log "udhcpc start failed"
    # NAT/DNS/subnet plumbing runs after the lease proves
    # stable (setup_client_network), like the UCI interface.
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
            setup_client_network
            # Only now, proven stable, create the UCI interface
            # (auto=0, no ifup/reload). Skip it if a previous
            # creation attempt never proved stable (hang guard);
            # the client keeps working via udhcpc either way.
            if [ -f "$ROOT/etc/dzawrt-wifi-sta-iface-dicoba" ] && \
               [ ! -f "$ROOT/etc/dzawrt-wifi-sta-iface-stabil" ]; then
                log "ANTI HANG-LOOP: previous UCI interface creation not proven, skipping it (client stays up via udhcpc)"
            else
                create_sta_interface || \
                    log "UCI client interface not created; client stays up via udhcpc"
            fi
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
        [ "$1" = apply ] && DZAWRT_RUNTIME=1
        # Boot/hotplug and LuCI apply share this path. On apply the
        # caller stops the old mode first via "apply" handling in
        # rpcd (stop + start in background). A manual Disable
        # persists: enabled=0 keeps WiFi off across reboots.
        if [ "$enabled" = 0 ]; then
            log "WiFi disabled in config, not starting (enable from LuCI Network > WiFi DzaWrt)"
            stop_all
            restore_lan
            radio_down
        else
            case "$mode" in
                sta) start_sta ;;
                *)   start_ap ;;
            esac
        fi
        ;;
    ap)  enabled=1; mode=ap;  save_conf; stop_all; DZAWRT_RUNTIME=1 start_ap ;;
    sta) enabled=1; mode=sta; save_conf; stop_all; start_sta ;;
    enable) DZAWRT_RUNTIME=1 enable_wifi ;;
    disable) disable_wifi ;;
    stop) stop_all ;;
    ap-internet)
        # iface ifup hotplug: upstream may have just appeared.
        # Only in AP mode; never touches the radio.
        if [ "$enabled" = 1 ] && [ "$mode" = ap ]; then
            mkdir -p "$ROOT/tmp" 2>/dev/null || true
            lock="$ROOT/tmp/dzawrt-ap-internet.lock"; n=0
            while ! mkdir "$lock" 2>/dev/null; do
                n=$((n + 1)); [ "$n" -lt 30 ] || exit 0; sleep 1
            done
            setup_ap_internet
            rmdir "$lock" 2>/dev/null || true
        fi
        ;;
    reapply)
        # A manual edit may have restored proto dhcp/device on
        # the data interface; strip it before anything reloads.
        if [ -f "$STA_IFACE_MARKER" ]; then
            sname="$(cat "$STA_IFACE_MARKER" 2>/dev/null)"
            case "$sname" in ''|*[!A-Za-z0-9_]*) sname="" ;; esac
            if [ -n "$sname" ] && [ "$("$UCI" -q get "network.$sname" 2>/dev/null)" = interface ]; then
                "$UCI" -q batch <<EOF 2>>"$LOG" || true
set network.$sname.proto='none'
delete network.$sname.device
set network.$sname.dzawrt_device='wlan0'
set network.$sname.auto='0'
commit network
EOF
            fi
        fi
        # Firewall reload wiped our fw4 forward inserts (any LuCI
        # Save & Apply on network/firewall/DHCP pages, package
        # postinst, manual fw4 restart). Re-insert NAT +
        # forwarding for the current mode; never touches radio.
        if [ "$enabled" = 1 ]; then
            mkdir -p "$ROOT/tmp" 2>/dev/null || true
            lock="$ROOT/tmp/dzawrt-ap-internet.lock"; n=0
            while ! mkdir "$lock" 2>/dev/null; do
                n=$((n + 1)); [ "$n" -lt 30 ] || exit 0; sleep 1
            done
            case "$mode" in
                sta) nat_setup wlan0 ;;
                *)   setup_ap_internet ;;
            esac
            rmdir "$lock" 2>/dev/null || true
        fi
        ;;
    *) echo "usage: $0 [start|apply|ap|sta|enable|disable|stop|ap-internet|reapply]" >&2; exit 1 ;;
esac
exit 0
