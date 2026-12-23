#!/bin/sh
# Patch wifi-on DzaWrt: AP internal aktif sendiri habis flash.
#
# Cara kerja:
# 1. Hanya radio dengan PHY asli di /sys/class/ieee80211 yang
#    dipertahankan. Section wireless tanpa PHY yang cocok (radio
#    hantu Generic unknown dari config lama/kernel lain) dibersihkan
#    beserta interface-nya, supaya Wireless Overview hanya
#    menampilkan WiFi internal asli.
# 2. Satu AP DzaWrt aktif di radio asli; AP ganda/SSID OpenWrt
#    bawaan dibersihkan. Interface sta tidak diubah.
# 3. PHY belum muncul (driver belum termuat): berhenti tanpa error,
#    pasang pemicu hotplug, config tidak dibersihkan dulu.
# 4. Sekali berhasil, penanda dibuat dan hotplug dicabut.
#
# Variabel DZAWRT_WIFI_* hanya untuk uji sandbox; di STB kosong.

ROOT="${DZAWRT_WIFI_ROOT:-}"
UCI="${DZAWRT_WIFI_UCI:-uci}"
WIFI="${DZAWRT_WIFI_BIN:-wifi}"
PHY_DIR="${DZAWRT_WIFI_PHY_DIR:-$ROOT/sys/class/ieee80211}"
[ -n "$ROOT" ] || PHY_DIR="${DZAWRT_WIFI_PHY_DIR:-/sys/class/ieee80211}"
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
    log "AP DzaWrt aktif di radio asli, patch selesai"
    if [ "$1" = "hotplug" ]; then
        ( timeout 20 "$WIFI" reload >> "$LOG" 2>&1 ) &
    fi
    exit 0
}

phys=""
for d in "$PHY_DIR"/phy*; do
    [ -e "$d" ] || continue
    phys="${phys:+$phys }$(basename "$d")"
done
if [ -z "$phys" ]; then
    install_hotplug
    log "PHY belum terdeteksi, menunggu hotplug"
    exit 0
fi

sections() {
    "$UCI" -q show wireless 2>/dev/null | \
        sed -n "s/^wireless\.\([^.=]*\)=$1\$/\1/p"
}

if ! "$UCI" -q show wireless >/dev/null 2>&1; then
    "$WIFI" config >/dev/null 2>&1 || true
fi

# Radio asli = option phy cocok PHY yang ada. Tanpa section cocok
# (config hantu semua): bersihkan lalu buat ulang dari PHY asli.
kept=""
for radio in $(sections wifi-device); do
    phy="$("$UCI" -q get "wireless.$radio.phy" 2>/dev/null)"
    [ -n "$phy" ] || continue
    case " $phys " in
        *" $phy "*) kept="$kept $radio" ;;
    esac
done
if [ -z "$kept" ]; then
    for sec in $(sections wifi-iface) $(sections wifi-device); do
        "$UCI" -q delete "wireless.$sec" 2>/dev/null || true
    done
    "$UCI" commit wireless 2>/dev/null || true
    rm -f "$ROOT/etc/config/wireless" 2>/dev/null || true
    "$WIFI" config >/dev/null 2>&1 || true
    for radio in $(sections wifi-device); do
        phy="$("$UCI" -q get "wireless.$radio.phy" 2>/dev/null)"
        [ -n "$phy" ] || continue
        case " $phys " in
            *" $phy "*) kept="$kept $radio" ;;
        esac
    done
fi
if [ -z "$kept" ]; then
    install_hotplug
    log "PHY ada tetapi config radio belum terbentuk, menunggu hotplug"
    exit 0
fi

changed=0
# Bersihkan radio hantu + interface-nya.
for radio in $(sections wifi-device); do
    case " $kept " in
        *" $radio "*) ;;
        *)
            for iface in $(sections wifi-iface); do
                if [ "$("$UCI" -q get "wireless.$iface.device" 2>/dev/null)" = "$radio" ]; then
                    "$UCI" -q delete "wireless.$iface" 2>/dev/null || true
                fi
            done
            "$UCI" -q delete "wireless.$radio" 2>/dev/null || true
            changed=1
            log "radio hantu $radio dibersihkan"
            ;;
    esac
done

first_radio="$(echo $kept | cut -d' ' -f1)"
for radio in $kept; do
    "$UCI" set "wireless.$radio.disabled=0" 2>/dev/null && changed=1
    if [ -z "$("$UCI" -q get "wireless.$radio.country" 2>/dev/null)" ]; then
        "$UCI" set "wireless.$radio.country=ID" 2>/dev/null || true
    fi
done

ap_kept=""
for iface in $(sections wifi-iface); do
    mode="$("$UCI" -q get "wireless.$iface.mode" 2>/dev/null)"
    dev="$("$UCI" -q get "wireless.$iface.device" 2>/dev/null)"
    case "$mode" in
        ap|"")
            if [ -z "$ap_kept" ] && [ "$dev" = "$first_radio" ]; then
                ap_kept="$iface"
                "$UCI" set "wireless.$iface.mode=ap" 2>/dev/null || true
                "$UCI" set "wireless.$iface.disabled=0" 2>/dev/null || true
                "$UCI" set "wireless.$iface.ssid=DzaWrt" 2>/dev/null || true
                "$UCI" set "wireless.$iface.network=lan" 2>/dev/null || true
            else
                "$UCI" -q delete "wireless.$iface" 2>/dev/null || true
                log "AP ganda $iface dibersihkan"
            fi
            changed=1
            ;;
        *)
            ;;
    esac
done

if [ -z "$ap_kept" ]; then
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
