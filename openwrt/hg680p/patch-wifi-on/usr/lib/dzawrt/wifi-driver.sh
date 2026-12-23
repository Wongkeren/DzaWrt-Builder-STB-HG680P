#!/bin/sh
# DzaWrt: muat hanya driver WiFi internal yang cocok ID hardware.
# RTL8189ES SDIO 024c:8179, RTL8189FS SDIO 024c:f179,
# RTL8188FU USB 0bda:f179. Driver saudara yang tidak cocok tidak
# dimuat: probe SDIO/USB yang salah dapat memperlambat boot.
ROOT="${DZAWRT_WIFI_ROOT:-}"
MODPROBE="${DZAWRT_WIFI_MODPROBE:-modprobe}"
LOG="$ROOT/tmp/dzawrt-wifi-driver.log"
log() { echo "wifi-driver: $*" >> "$LOG" 2>/dev/null || true; }
load() {
    log "memuat $1 untuk $2"
    timeout 20 "$MODPROBE" "$1" >> "$LOG" 2>&1 || log "gagal memuat $1"
}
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
[ "$found" = 1 ] || log "WiFi internal tidak terdeteksi, tidak ada driver dimuat"
# AP diaktifkan sesudah PHY muncul; wifi-on memasang hotplug bila belum.
[ -x "$ROOT/usr/lib/dzawrt/wifi-on.sh" ] && "$ROOT/usr/lib/dzawrt/wifi-on.sh" hotplug
exit 0
