#!/bin/sh
# Patch wifi-on DzaWrt: AP internal aktif sendiri habis flash.
#
# Ditulis sendiri untuk builder DzaWrt. Cara kerja:
# 1. Bila konfigurasi wireless belum ada, minta OpenWrt membuatnya
#    (wifi config) supaya radio yang baru terdeteksi ikut tercatat.
# 2. Semua radio yang terdeteksi diaktifkan. Interface mode AP
#    diaktifkan dengan SSID DzaWrt di jaringan lan. Radio tanpa
#    interface AP dibuatkan satu. Interface mode sta (klien WiFi
#    untuk WAN) tidak diubah sama sekali.
# 3. Aman bila radio belum/tidak ada: script berhenti tanpa error
#    dan memasang pemicu hotplug, jadi saat radio muncul belakangan
#    (driver varian mana pun selesai dimuat) AP tetap diaktifkan.
# 4. Sekali berhasil, penanda dibuat dan pemicu hotplug dicabut,
#    supaya WiFi yang sengaja dimatikan pengguna tidak dinyalakan
#    lagi oleh patch ini.
#
# Variabel DZAWRT_WIFI_* hanya untuk uji sandbox; di STB kosong.

ROOT="${DZAWRT_WIFI_ROOT:-}"
UCI="${DZAWRT_WIFI_UCI:-uci}"
WIFI="${DZAWRT_WIFI_BIN:-wifi}"
MARKER="$ROOT/etc/dzawrt-wifi-on.done"
HOTPLUG_DIR="$ROOT/etc/hotplug.d/ieee80211"
HOTPLUG="$HOTPLUG_DIR/99-dzawrt-wifi-on"
SELF="$ROOT/usr/lib/dzawrt/wifi-on.sh"
LOG="$ROOT/tmp/dzawrt-wifi-on.log"

log() { echo "wifi-on: $*" >> "$LOG" 2>/dev/null || true; }

[ -f "$MARKER" ] && exit 0

install_hotplug() {
    mkdir -p "$HOTPLUG_DIR" 2>/dev/null || return 0
    cat > "$HOTPLUG" <<EOF
#!/bin/sh
# Pemicu patch wifi-on DzaWrt: radio baru muncul, aktifkan AP sekali.
[ "\$ACTION" = "add" ] || exit 0
[ -x "$SELF" ] && "$SELF" hotplug
exit 0
EOF
    chmod 755 "$HOTPLUG" 2>/dev/null || true
}

finish_ok() {
    mkdir -p "$(dirname "$MARKER")" 2>/dev/null || true
    : > "$MARKER" 2>/dev/null || true
    rm -f "$HOTPLUG" 2>/dev/null || true
    log "AP DzaWrt aktif, patch selesai"
    # Saat dipicu hotplug sesudah boot, muat ulang WiFi agar AP
    # langsung mengudara. Di boot awal netifd membaca konfigurasi
    # sendiri, jadi tidak perlu dan tidak boleh mengganggu boot.
    if [ "$1" = "hotplug" ]; then
        ( timeout 20 "$WIFI" reload >> "$LOG" 2>&1 ) &
    fi
    exit 0
}

# Konfigurasi belum ada: buat dulu dari radio yang terdeteksi.
if ! "$UCI" -q show wireless >/dev/null 2>&1; then
    "$WIFI" config >/dev/null 2>&1 || true
fi

sections() {
    # Cetak nama section wireless bertipe $1.
    "$UCI" -q show wireless 2>/dev/null | \
        sed -n "s/^wireless\.\([^.=]*\)=$1\$/\1/p"
}

radios="$(sections wifi-device)"
if [ -z "$radios" ]; then
    # Radio belum terdeteksi (driver belum termuat / varian lain).
    # Jangan gagalkan boot; tunggu lewat hotplug.
    install_hotplug
    log "radio belum terdeteksi, menunggu hotplug"
    exit 0
fi

changed=0
for radio in $radios; do
    "$UCI" set "wireless.$radio.disabled=0" 2>/dev/null && changed=1
    if [ -z "$("$UCI" -q get "wireless.$radio.country" 2>/dev/null)" ]; then
        "$UCI" set "wireless.$radio.country=ID" 2>/dev/null || true
    fi
done

ap_found=0
for iface in $(sections wifi-iface); do
    mode="$("$UCI" -q get "wireless.$iface.mode" 2>/dev/null)"
    case "$mode" in
        ap|"")
            ap_found=1
            "$UCI" set "wireless.$iface.mode=ap" 2>/dev/null || true
            "$UCI" set "wireless.$iface.disabled=0" 2>/dev/null || true
            "$UCI" set "wireless.$iface.ssid=DzaWrt" 2>/dev/null || true
            "$UCI" set "wireless.$iface.network=lan" 2>/dev/null || true
            changed=1
            ;;
        *)
            # sta/mesh/dll: bukan urusan patch ini.
            ;;
    esac
done

if [ "$ap_found" = "0" ]; then
    # Radio ada tetapi belum punya AP: buat satu di radio pertama.
    first_radio="$(echo "$radios" | head -n 1)"
    sec="default_$first_radio"
    "$UCI" set "wireless.$sec=wifi-iface" 2>/dev/null || true
    "$UCI" set "wireless.$sec.device=$first_radio" 2>/dev/null || true
    "$UCI" set "wireless.$sec.mode=ap" 2>/dev/null || true
    "$UCI" set "wireless.$sec.network=lan" 2>/dev/null || true
    "$UCI" set "wireless.$sec.ssid=DzaWrt" 2>/dev/null || true
    "$UCI" set "wireless.$sec.encryption=none" 2>/dev/null || true
    "$UCI" set "wireless.$sec.disabled=0" 2>/dev/null || true
    changed=1
    log "interface AP dibuat untuk $first_radio"
fi

[ "$changed" = "1" ] && "$UCI" commit wireless 2>/dev/null
finish_ok "$1"
