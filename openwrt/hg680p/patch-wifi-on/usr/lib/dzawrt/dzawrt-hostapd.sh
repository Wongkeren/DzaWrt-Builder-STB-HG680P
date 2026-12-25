#!/bin/sh
# DzaWrt K6: AP hostapd LANGSUNG di wlan0 existing, bypass
# netifd/mac80211.sh (hipotesis 1 riset-ap: urutan netifd
# hapus-buat ulang vif __ap + wdev.uc + ubus hostapd config_set
# mengunci cfg80211 vendor 8189fs; K4/K5 AP via wifi up hang,
# radio up+scan jalan). Config UCI wireless tetap disabled=1
# supaya netifd tidak menyentuh radio sama sekali.
# Dipanggil wifi-on.sh sesudah satu radio disiapkan disabled.
# Anti hang-loop: penanda ap-dicoba + sync SEBELUM hostapd;
# stabil ditulis sesudah hostapd hidup + wlan0 type AP selama
# masa pantau (default 60 detik). Hang -> boot berikut dicoba
# tanpa stabil -> hostapd TIDAK dijalankan, LuCI masuk.
# Uji ulang manual: rm /etc/dzawrt-wifi-ap-dicoba; sync; reboot
ROOT="${DZAWRT_WIFI_ROOT:-}"
HOSTAPD="${DZAWRT_HOSTAPD_BIN:-/usr/sbin/hostapd}"
IP="${DZAWRT_IP_BIN:-ip}"
IW="${DZAWRT_IW_BIN:-iw}"
CONF_SRC="$ROOT/etc/dzawrt/hostapd.conf"
CONF_RUN="$ROOT/tmp/dzawrt-hostapd.conf"
PIDFILE="$ROOT/tmp/dzawrt-hostapd.pid"
LOG="$ROOT/tmp/dzawrt-hostapd.log"
LOG_PERSISTEN="$ROOT/etc/dzawrt-hostapd.log"
PANTAU="${DZAWRT_HOSTAPD_PANTAU:-60}"
log() {
    echo "hostapd-dzawrt: $*" >> "$LOG" 2>/dev/null || true
    echo "hostapd-dzawrt: $*" >> "$LOG_PERSISTEN" 2>/dev/null || true
    [ -n "$ROOT" ] || logger -t dzawrt-hostapd "$*" 2>/dev/null || true
}
# Sudah jalan (hotplug berulang): jangan start dua kali.
if [ -f "$PIDFILE" ]; then
    pid="$(cat "$PIDFILE" 2>/dev/null)"
    if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
        log "hostapd sudah jalan pid=$pid, lewati"
        exit 0
    fi
fi
# Anti hang-loop: percobaan AP sebelumnya tidak terbukti stabil.
if [ -f "$ROOT/etc/dzawrt-wifi-ap-dicoba" ] && \
   [ ! -f "$ROOT/etc/dzawrt-wifi-ap-stabil" ]; then
    log "ANTI HANG-LOOP: AP hostapd sebelumnya tidak terbukti stabil, hostapd TIDAK dijalankan, boot bersih. Uji ulang: rm /etc/dzawrt-wifi-ap-dicoba; sync; reboot"
    : > "$ROOT/etc/dzawrt-wifi-ap-dimatikan" 2>/dev/null || true
    sync 2>/dev/null || true
    exit 0
fi
# Tunggu wlan0 existing (driver sudah dimuat pemilih).
n=0
while [ ! -e "$ROOT/sys/class/net/wlan0" ] && [ "$n" -lt 15 ]; do
    n=$((n + 1)); sleep 2
done
if [ ! -e "$ROOT/sys/class/net/wlan0" ]; then
    log "wlan0 tidak ada sesudah menunggu, hostapd tidak dijalankan"
    exit 0
fi
# Tunggu br-lan (netifd lan) maks ~30 detik; tanpa bridge pun
# hostapd tetap jalan (SSID terlihat), DHCP menyusul bridge ada.
n=0
while [ ! -e "$ROOT/sys/class/net/br-lan" ] && [ "$n" -lt 15 ]; do
    n=$((n + 1)); sleep 2
done
mkdir -p "$ROOT/tmp" 2>/dev/null || true
if [ -e "$ROOT/sys/class/net/br-lan" ]; then
    cp "$CONF_SRC" "$CONF_RUN" 2>/dev/null || true
    log "br-lan ada, AP di-bridge ke lan (DHCP dnsmasq lan)"
else
    grep -v '^bridge=' "$CONF_SRC" > "$CONF_RUN" 2>/dev/null || true
    log "br-lan tidak ada, AP tanpa bridge (SSID saja)"
fi
# Penanda dicoba + sync SEBELUM hostapd menyentuh radio.
rm -f "$ROOT/etc/dzawrt-wifi-ap-stabil" 2>/dev/null || true
: > "$ROOT/etc/dzawrt-wifi-ap-dicoba" 2>/dev/null || true
sync 2>/dev/null || true
"$IP" link set wlan0 up >> "$LOG" 2>&1 || log "ip link set wlan0 up gagal"
log "menjalankan hostapd langsung di wlan0 (bypass netifd): $HOSTAPD -B -P $PIDFILE $CONF_RUN"
"$HOSTAPD" -B -P "$PIDFILE" "$CONF_RUN" >> "$LOG" 2>&1
rc=$?
if [ "$rc" != 0 ]; then
    log "hostapd gagal start rc=$rc, penanda dicoba dibiarkan (boot berikut hostapd dilewati)"
    exit 0
fi
# Pantau masa stabil: hostapd hidup + wlan0 type AP.
sleep "$PANTAU"
pid="$(cat "$PIDFILE" 2>/dev/null)"
if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null && \
   "$IW" dev wlan0 info 2>/dev/null | grep -q 'type AP'; then
    : > "$ROOT/etc/dzawrt-wifi-ap-stabil" 2>/dev/null || true
    rm -f "$ROOT/etc/dzawrt-wifi-ap-dicoba" 2>/dev/null || true
    sync 2>/dev/null || true
    log "AP hostapd stabil ${PANTAU} detik (pid=$pid, wlan0 type AP), penanda stabil ditulis"
else
    log "AP hostapd tidak terbukti stabil sesudah ${PANTAU} detik (pid=$pid), penanda dicoba dibiarkan"
fi
exit 0
