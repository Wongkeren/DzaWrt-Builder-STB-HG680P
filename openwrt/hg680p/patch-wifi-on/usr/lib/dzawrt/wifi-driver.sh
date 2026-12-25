#!/bin/sh
# DzaWrt: muat hanya driver WiFi internal yang cocok ID hardware.
# RTL8189ES SDIO 024c:8179, RTL8189FS SDIO 024c:f179,
# RTL8188FU USB 0bda:f179. Driver saudara yang tidak cocok tidak
# dimuat: probe SDIO/USB yang salah dapat memperlambat boot.
#
# Perbaikan3 (temuan hardware perbaikan2): sesudah boot log
# /tmp/dzawrt-wifi-driver.log tidak ada sama sekali, padahal
# script jalan sempurna manual. Sebab pastinya tidak bisa
# dibuktikan dari sandbox; tersangka: init START=19 berjalan
# terlalu dini (background child rc.common bisa terpotong /
# /tmp belum stabil / enumerasi belum selesai). Mitigasi:
# init dipindah ke START=99, log ditulis juga ke file persisten
# /etc/dzawrt-wifi-driver.log + logger, dan pemindaian SDIO/USB
# diulang sampai ~30 detik menunggu enumerasi.
ROOT="${DZAWRT_WIFI_ROOT:-}"
MODPROBE="${DZAWRT_WIFI_MODPROBE:-modprobe}"
UCI="${DZAWRT_WIFI_UCI:-uci}"
LOG="$ROOT/tmp/dzawrt-wifi-driver.log"
LOG_PERSISTEN="$ROOT/etc/dzawrt-wifi-driver.log"
log() {
    echo "wifi-driver: $*" >> "$LOG" 2>/dev/null || true
    echo "wifi-driver: $*" >> "$LOG_PERSISTEN" 2>/dev/null || true
    [ -n "$ROOT" ] || logger -t dzawrt-wifi-driver "$*" 2>/dev/null || true
}
load() {
    if [ -d "$ROOT/sys/module/$1" ]; then
        log "modul $1 sudah termuat untuk $2"
        return 0
    fi
    log "memuat $1 untuk $2"
    # Varian uji parameter aman 8189fs: matikan semua power saving
    # (IPS/LPS/smart-PS/low-power/HW power-down/USB selective
    # suspend) yang tersangka hang saat radio di-up. Parameter
    # ini ada di 8189fs eksternal 6.6/6.12 dan in-tree 6.18.
    if [ "$1" = "8189fs" ]; then
        set -- "$1" rtw_power_mgnt=0 rtw_ips_mode=0 rtw_lps_level=0 \
            rtw_smart_ps=0 rtw_low_power=0 rtw_hwpdn_mode=0 rtw_enusbss=0 \
            rtw_bw_mode=0 rtw_tx_bw_mode=0 rtw_wireless_mode=11 \
            rtw_ampdu_enable=0 rtw_tx_ampdu_amsdu=0 \
            rtw_dynamic_agg_enable=0 rtw_mc2u_disable=1 rtw_country_code=ID
        log "parameter AP HT20 perbaikan9-k5: $*"
    fi
    # Penjaga hang-modprobe perbaikan8: K1 hang dua boot karena
    # tidak ada penanda sebelum modprobe. Pasang dicoba + sync
    # SEBELUM memuat; penanda stabil ditulis pemilih sesudah PHY
    # terdeteksi. Hang saat modprobe -> boot berikut dicoba tanpa
    # stabil -> driver tidak dimuat, LuCI masuk.
    rm -f "$ROOT/etc/dzawrt-wifi-driver-stabil" 2>/dev/null || true
    : > "$ROOT/etc/dzawrt-wifi-driver-dicoba" 2>/dev/null || true
    sync 2>/dev/null || true
    timeout 20 "$MODPROBE" "$@" >> "$LOG" 2>&1 || log "gagal memuat $1"
}
pindai() {
    found=0
    for d in "$ROOT"/sys/bus/sdio/devices/*; do
        [ -e "$d/vendor" ] || continue
        id="$(cat "$d/vendor" 2>/dev/null):$(cat "$d/device" 2>/dev/null)"
        case "$id" in
            0x024c:0x8179) load 8189es "RTL8189ES $id"; found=1 ;;
            0x024c:0xf179) load 8189fs "RTL8189FS $id"; found=1 ;;
        esac
    done
    for d in "$ROOT"/sys/bus/usb/devices/*; do
        [ -e "$d/idVendor" ] || continue
        id="$(cat "$d/idVendor" 2>/dev/null):$(cat "$d/idProduct" 2>/dev/null)"
        case "$id" in
            0bda:f179|0bda:8179) load rtl8xxxu "RTL8188FU $id"; found=1 ;;
        esac
    done
    [ "$found" = 1 ]
}

# ANTI HANG-LOOP perbaikan6, dicek SEBELUM driver dimuat
# (perbaikan5 gagal: wifi-on baru jalan sesudah modprobe, netifd
# bisa menyalakan AP enabled duluan begitu PHY muncul -> hang
# berulang; penanda juga tanpa sync bisa hilang saat hang).
# Config AP enabled + penanda dicoba (dipasang wifi-on di muka)
# = percobaan AP manual sebelumnya tidak terbukti stabil:
# matikan semua radio/iface, jangan muat driver, boot bersih.
# Bila AP manual terbukti stabil, jalankan:
#   rm /etc/dzawrt-wifi-ap-dicoba; touch /etc/dzawrt-wifi-ap-stabil; sync
if [ -f "$ROOT/etc/dzawrt-wifi-driver-dicoba" ] && \
   [ ! -f "$ROOT/etc/dzawrt-wifi-driver-stabil" ]; then
    log "ANTI HANG-MODPROBE: percobaan muat driver sebelumnya tidak terbukti stabil, driver TIDAK dimuat, boot bersih. Uji ulang: rm /etc/dzawrt-wifi-driver-dicoba; sync; reboot"
    exit 0
fi
if [ -f "$ROOT/etc/dzawrt-wifi-ap-dicoba" ] && \
   [ ! -f "$ROOT/etc/dzawrt-wifi-ap-stabil" ] && \
   "$UCI" -q show wireless 2>/dev/null | grep -q "disabled='0'"; then
    log "ANTI HANG-LOOP: config AP enabled + penanda dicoba, AP dimatikan dan driver TIDAK dimuat"
    for sec in $("$UCI" -q show wireless 2>/dev/null | sed -n "s/^wireless\.\([^.=]*\)=wifi-\(device\|iface\)$/\1/p"); do
        "$UCI" set "wireless.$sec.disabled=1" 2>/dev/null || true
    done
    "$UCI" commit wireless 2>/dev/null || true
    : > "$ROOT/etc/dzawrt-wifi-ap-dimatikan" 2>/dev/null || true
    sync 2>/dev/null || true
    exit 0
fi
log "pemilih driver mulai (arg: ${1:-boot})"
percobaan=0
while ! pindai; do
    percobaan=$((percobaan + 1))
    if [ "$percobaan" -ge 15 ]; then
        log "WiFi internal tidak terdeteksi sesudah $percobaan percobaan, tidak ada driver dimuat"
        break
    fi
    sleep 2
done
# Tunggu PHY muncul (maks ~10 detik) sebelum pengaktif AP.
n=0
while [ "$n" -lt 5 ]; do
    ada_phy=0
    for d in "$ROOT"/sys/class/ieee80211/phy*; do
        [ -e "$d" ] && ada_phy=1 && break
    done
    [ "$ada_phy" = 1 ] && break
    n=$((n + 1))
    sleep 2
done
if [ "$ada_phy" = 1 ]; then
    : > "$ROOT/etc/dzawrt-wifi-driver-stabil" 2>/dev/null || true
    rm -f "$ROOT/etc/dzawrt-wifi-driver-dicoba" 2>/dev/null || true
    sync 2>/dev/null || true
    log "driver terbukti termuat (PHY ada), penanda stabil ditulis"
fi
log "selesai memindai, lanjut pengaktif AP"
[ -x "$ROOT/usr/lib/dzawrt/wifi-on.sh" ] && "$ROOT/usr/lib/dzawrt/wifi-on.sh" hotplug
exit 0
