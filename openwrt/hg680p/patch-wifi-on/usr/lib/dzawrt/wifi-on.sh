#!/bin/sh
# Patch wifi-on DzaWrt K6: AP via hostapd langsung, UCI disabled.
# Radio hang saat di-up di semua kernel + perbaikan5 tidak boot;
# prioritas STB pasti boot/LuCI masuk. Script hanya menyiapkan
# satu radio + AP DzaWrt disabled=1; AP dinyalakan manual
# dari LuCI. Penanda ap-dicoba dipasang di muka (pre-armed) +
# sync: bila AP manual hang lalu reboot, pemilih melihat
# dicoba+config enabled dan mematikan AP SEBELUM memuat driver.
#
# Cara kerja:
# 1. Radio asli dikenali dari option phy yang cocok PHY di
#    /sys/class/ieee80211 ATAU option path hasil `wifi config`
#    (mis. platform/.../mmc_host/mmc0/mmc0:0001/mmc0:0001:1).
#    Config nyata HG680P memakai option path TANPA option phy;
#    versi lama yang hanya mencari option phy selalu menganggap
#    config belum terbentuk dan AP tidak pernah aktif (temuan
#    hardware perbaikan2, 2026-12-24).
# 2. HANYA SATU radio dipertahankan (8189fs memunculkan 2 PHY/
#    radio0+radio1 dari satu chip; jangan 2 radio).
#    Radio lain + interface-nya dihapus. Satu AP DzaWrt aktif
#    di radio pertama; AP ganda/SSID OpenWrt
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
LOG_PERSISTEN="$ROOT/etc/dzawrt-wifi-on.log"
DZ_CHANNEL="${DZAWRT_WIFI_CHANNEL:-6}"
DZ_HTMODE="${DZAWRT_WIFI_HTMODE:-HT20}"

# Kunci anti-reentransi hotplug perbaikan8: hotplug ieee80211
# bisa memanggil wifi-on bersamaan/berulang; satu saja yang jalan.
LOCKDIR="$ROOT/tmp/dzawrt-wifi-on.lock"
mkdir -p "$ROOT/tmp" 2>/dev/null || true
if ! mkdir "$LOCKDIR" 2>/dev/null; then
    exit 0
fi
trap 'rmdir "$LOCKDIR" 2>/dev/null || true' EXIT INT TERM

log() {
    echo "wifi-on: $*" >> "$LOG" 2>/dev/null || true
    echo "wifi-on: $*" >> "$LOG_PERSISTEN" 2>/dev/null || true
    [ -n "$ROOT" ] || logger -t dzawrt-wifi-on "$*" 2>/dev/null || true
}

# Perbaikan7: marker TIDAK menghentikan script. netifd me-regen
# radio1 (PHY kedua) sesudah pembersihan pertama (bukti hardware
# perbaikan6: radio1 lahir lagi tanpa disabled). Hotplug ieee80211
# harus membersihkan radio lain TIAP kali PHY muncul.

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

sanitize_client_interface() {
    # Sysupgrade restore or a manual edit can bring back a
    # proto dhcp / device=wlan0 client interface. Strip it back
    # to display-only data: proto none, no device, auto=0.
    marker="$ROOT/etc/dzawrt-wifi-sta-interface"
    [ -f "$marker" ] || return 0
    name="$(cat "$marker" 2>/dev/null)"
    case "$name" in ''|*[!A-Za-z0-9_]*) return 0 ;; esac
    [ "$("$UCI" -q get "network.$name" 2>/dev/null)" = interface ] || return 0
    "$UCI" -q batch <<EOF2 2>/dev/null || true
set network.$name.proto='none'
delete network.$name.device
set network.$name.dzawrt_device='wlan0'
set network.$name.auto='0'
commit network
EOF2
    log "interface data client $name dibersihkan ke proto none tanpa device"
}

sections() {
    "$UCI" -q show wireless 2>/dev/null | \
        sed -n "s/^wireless\.\([^.=]*\)=$1\$/\1/p"
}

delete_wireless_config_fs() {
    # RTL8189FS only: even a disabled radio0 config makes
    # wpad's global wdev set_config touch phy0 on boot/reload
    # and lock the vendor driver (hardware 2026-12-26: wdev
    # and ip route del stuck in D state, wlan0 gone, AP never
    # started; deleting the config and rebooting brought the
    # SSID back with AP stable). Remove the whole wireless
    # config so netifd has no radio to evaluate; hostapd and
    # wpa_supplicant run directly on wlan0. RTL8188FU keeps
    # its stock config and netifd path.
    grep -qi 'SDIO_ID=024C:F179' "$ROOT"/sys/bus/sdio/devices/*/uevent 2>/dev/null || return 0
    for sec in $(sections wifi-iface) $(sections wifi-device); do
        "$UCI" -q delete "wireless.$sec" 2>/dev/null || true
    done
    "$UCI" commit wireless 2>/dev/null || true
    log "config wireless dihapus untuk RTL8189FS (wpad tidak menyentuh phy0)"
}

finish_ok() {
    sanitize_client_interface
    delete_wireless_config_fs
    mkdir -p "$(dirname "$MARKER")" 2>/dev/null || true
    : > "$MARKER" 2>/dev/null || true
    install_hotplug
    sync 2>/dev/null || true
    log "satu radio disiapkan, config UCI AP DISABLED (netifd tidak menyentuh radio, K6); AP via hostapd langsung wlan0"
    # AP/station langsung bypass netifd. Penanda anti
    # hang-loop dipasang dzawrt-wifi.sh sebelum radio disentuh,
    # BUKAN di muka di sini (kalau di muka, boot pertama
    # langsung dianggap percobaan gagal).
    if [ -x "$ROOT/usr/lib/dzawrt/dzawrt-wifi.sh" ]; then
        "$ROOT/usr/lib/dzawrt/dzawrt-wifi.sh" start
    fi
    exit 0
}

# RTL8189FS fast path: never prepare a wireless config at
# all. Preparing then deleting it (previous build) let
# netifd regenerate a stock radio0/OpenWrt config after the
# delete, and wpad evaluated phy0 again (hardware
# 2026-12-26 run #54: config back with channel 1 NOHT, AP
# stuck after br-lan, load 8.3). Delete whatever exists,
# start the direct manager, done.
if grep -qi 'SDIO_ID=024C:F179' "$ROOT"/sys/bus/sdio/devices/*/uevent 2>/dev/null; then
    sanitize_client_interface
    delete_wireless_config_fs
    mkdir -p "$(dirname "$MARKER")" 2>/dev/null || true
    : > "$MARKER" 2>/dev/null || true
    install_hotplug
    sync 2>/dev/null || true
    log "RTL8189FS: tanpa config wireless, AP/client langsung bypass netifd"
    if [ -x "$ROOT/usr/lib/dzawrt/dzawrt-wifi.sh" ]; then
        "$ROOT/usr/lib/dzawrt/dzawrt-wifi.sh" start
    fi
    exit 0
fi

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

if ! "$UCI" -q show wireless >/dev/null 2>&1; then
    "$WIFI" config >/dev/null 2>&1 || true
fi

# Radio asli: option phy cocok PHY yang ada, ATAU option path
# menunjuk perangkat platform/SDIO/USB (config hasil wifi config
# di HG680P memakai path, bukan phy). Hanya radio PERTAMA yang
# cocok dipertahankan; radio berikutnya (PHY kedua 8189fs)
# dibersihkan di bawah.
radio_asli() {
    phy="$("$UCI" -q get "wireless.$1.phy" 2>/dev/null)"
    if [ -n "$phy" ]; then
        case " $phys " in *" $phy "*) return 0 ;; esac
    fi
    path="$("$UCI" -q get "wireless.$1.path" 2>/dev/null)"
    case "$path" in
        *mmc_host/*|platform/*|*usb*/*) return 0 ;;
    esac
    return 1
}
cari_radio_pertama() {
    kept=""
    for radio in $(sections wifi-device); do
        if radio_asli "$radio"; then
            kept="$radio"
            break
        fi
    done
}
cari_radio_pertama
if [ -z "$kept" ]; then
    # Config kosong/hantu semua: buat ulang dari PHY asli.
    for sec in $(sections wifi-iface) $(sections wifi-device); do
        "$UCI" -q delete "wireless.$sec" 2>/dev/null || true
    done
    "$UCI" commit wireless 2>/dev/null || true
    rm -f "$ROOT/etc/config/wireless" 2>/dev/null || true
    "$WIFI" config >/dev/null 2>&1 || true
    cari_radio_pertama
fi
if [ -z "$kept" ]; then
    install_hotplug
    log "PHY ada tetapi config radio belum terbentuk, menunggu hotplug"
    exit 0
fi
log "radio dipertahankan (satu-satunya): $kept"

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
            log "radio lain/hantu $radio dibersihkan (hanya satu radio)"
            ;;
    esac
done

first_radio="$kept"
for radio in $kept; do
    # K6: UCI radio SELALU disabled, netifd tidak boleh
    # menyentuh radio; AP hostapd langsung yang bekerja.
    "$UCI" set "wireless.$radio.disabled=1" 2>/dev/null && changed=1
    "$UCI" set "wireless.$radio.country=ID" 2>/dev/null || true
    [ -n "$DZ_CHANNEL" ] && "$UCI" set "wireless.$radio.channel=$DZ_CHANNEL" 2>/dev/null || true
    [ -n "$DZ_HTMODE" ] && "$UCI" set "wireless.$radio.htmode=$DZ_HTMODE" 2>/dev/null || true
    "$UCI" set "wireless.$radio.txpower=10" 2>/dev/null || true
    "$UCI" set "wireless.$radio.legacy_rates=1" 2>/dev/null || true
    "$UCI" set "wireless.$radio.noscan=1" 2>/dev/null || true
    "$UCI" set "wireless.$radio.beacon_int=100" 2>/dev/null || true
    "$UCI" set "wireless.$radio.cell_density=0" 2>/dev/null || true
    "$UCI" -q delete "wireless.$radio.ht_capab" 2>/dev/null || true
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
                "$UCI" set "wireless.$iface.disabled=1" 2>/dev/null || true
                "$UCI" set "wireless.$iface.ssid=DzaWrt" 2>/dev/null || true
                "$UCI" set "wireless.$iface.network=lan" 2>/dev/null || true
                "$UCI" set "wireless.$iface.encryption=none" 2>/dev/null || true
                "$UCI" set "wireless.$iface.ieee80211w=0" 2>/dev/null || true
                "$UCI" set "wireless.$iface.short_preamble=0" 2>/dev/null || true
                "$UCI" set "wireless.$iface.maxassoc=8" 2>/dev/null || true
                "$UCI" set "wireless.$iface.hidden=0" 2>/dev/null || true
                "$UCI" set "wireless.$iface.isolate=0" 2>/dev/null || true
            else
                "$UCI" -q delete "wireless.$iface" 2>/dev/null || true
                log "AP ganda $iface dibersihkan"
            fi
            changed=1
            ;;
        *)
            # Station/manual wifi-iface: netifd would evaluate it
            # on reload and lock the 8189fs driver. Our client
            # runs on its own path, so remove it.
            "$UCI" -q delete "wireless.$iface" 2>/dev/null || true
            changed=1
            log "wifi-iface non-AP $iface dibersihkan (client jalur sendiri)"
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
    "$UCI" set "wireless.$sec.ieee80211w=0" 2>/dev/null || true
    "$UCI" set "wireless.$sec.short_preamble=0" 2>/dev/null || true
    "$UCI" set "wireless.$sec.maxassoc=8" 2>/dev/null || true
    "$UCI" set "wireless.$sec.hidden=0" 2>/dev/null || true
    "$UCI" set "wireless.$sec.isolate=0" 2>/dev/null || true
    "$UCI" set "wireless.$sec.disabled=1" 2>/dev/null || true
    changed=1
    log "interface AP dibuat untuk $first_radio"
fi

[ "$changed" = "1" ] && "$UCI" commit wireless 2>/dev/null
finish_ok "$1"
