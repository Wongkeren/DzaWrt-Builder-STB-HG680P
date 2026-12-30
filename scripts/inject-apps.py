#!/usr/bin/env python3
"""Tanam aplikasi pilihan + modemdata + wwand ke rootfs, dipasang offline saat boot pertama.
Unduhan SHA256 terpaku; vendor di repo teks base64 (*.apk.b64), di-decode + diverifikasi saat tanam.
modemdata/wwand hanya .apk 25: modemdata dilewati di 24, wwand di 24
otomatis beralih ke ModemManager beserta auto-fix-nya. AdGuard cabang 24:
LuCI AdGuard Home 24 buatan DzaWrt 1.0.2-r1 vendor .ipk tertanam (feed
resmi 24 tidak punya luci-app-adguardhome); cabang 25 LuCI resmi via ASU."""
import argparse, base64, binascii, gzip, hashlib, io, json, os, pathlib
import re, subprocess, sys, tarfile, urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
UA = {'User-Agent': 'DzaWrt-Builder/1.0'}

NIKKI_FEED = 'https://nikkinikki.pages.dev/openwrt-25.12/aarch64_generic/nikki/'
OPENCLASH_URL = ('https://github.com/vernesong/OpenClash/releases/'
                 'download/v0.48.002/luci-app-openclash-0.48.002.apk')
MIHOMO_GZ_URL = ('https://github.com/MetaCubeX/mihomo/releases/'
                 'download/v1.19.36/mihomo-linux-arm64-v1.19.36.gz')
TOMATO_BASE = ('https://github.com/dudul19/luci-app-tomato-tunnel/'
               'releases/download/v1.9.2/')
TOMATO_XRAY_BASE = ('https://github.com/dudul19/luci-app-tomato-tunnel/'
                    'releases/download/v1.8.2/')

# Katalog terpaku: (nama file, URL, sha256). Tomato dipilih per
# format versi (.apk cabang 25, .ipk cabang 24), main + tambahan xray.

# Nikki .ipk upstream cabang 24: tar release resmi, SHA256 tar dan
# tiap .ipk di dalamnya terpaku. 24.10 = v1.27.0.
NIKKI_TAR = {
    '24': ('nikki_aarch64_generic-openwrt-24.10.tar.gz',
           'https://github.com/nikkinikki-org/OpenWrt-nikki/releases/download/v1.27.0/nikki_aarch64_generic-openwrt-24.10.tar.gz',
           'ecc21db86a6dfbc80553c503739ba979c6f2df2e462564b850c1aabc4e14f905',
           [('luci-app-nikki_1.27.0-r1_all.ipk','09f85dfdcd4680b31bca426f789d4ef1f5e011a1d216b4d8a17c10cc03dd6bfd'),
            ('nikki_2026.12.12-r1_aarch64_generic.ipk','8698c56926bfb898c03b02048f8fe24a2396d01dd210cbada66546dd36a38959'),
            ('mihomo-meta_1.19.35_aarch64_generic.ipk','d525ffe3fedc9d818ed364f53ddeaea6f13b0b2faf4d8e2a07d16e99538649de')]),
}
OPENCLASH_IPK = ('luci-app-openclash_0.48.002_all.ipk',
    'https://github.com/vernesong/OpenClash/releases/download/v0.48.002/luci-app-openclash_0.48.002_all.ipk',
    'f3f0d0514553aea8d542c62dc52ac26d1f79dbda24204280f1cb8ea7fff71e9e')

AMLOGIC_BASE = ('https://github.com/ophub/luci-app-amlogic/'
                'releases/download/26.12.2401-js/')
AMLOGIC = {
    'apk': [('luci-app-amlogic-26.12.2401-r2.apk',
             AMLOGIC_BASE + 'luci-app-amlogic-26.12.2401-r2.apk',
             'a220beb9e3dd717093fa5b6c1db2a4f19cd03d87457af027d9d45a1e473189b4')],
    'ipk': [('luci-app-amlogic_26.12.2401-r2_all.ipk',
             AMLOGIC_BASE + 'luci-app-amlogic_26.12.2401-r2_all.ipk',
             '434f192ad59349b2a2d2b80425671de0b77e0d3243e37250257aa10503b7b1c8')],
}
CATALOG = {
    'nikki': [
        ('luci-app-nikki-1.27.0-r1.apk', NIKKI_FEED + 'luci-app-nikki-1.27.0-r1.apk',
         'bc4290bdb532b5020f81e6d16f1ebd07d2e55b81ee00d24829d156a0b8cf7379'),
        ('nikki-2026.12.12-r1.apk', NIKKI_FEED + 'nikki-2026.12.12-r1.apk',
         '28ad9a36f94cb3d7add037f0ed756538fdd0e7a22c5fb04d40d4619e1f5d82fa'),
        ('mihomo-meta-1.19.35.apk', NIKKI_FEED + 'mihomo-meta-1.19.35.apk',
         'c51d930b02c6a197238d7aa92e58cadd035160c7915f9b6b4858bc838f3a23b9'),
    ],
    'openclash': [
        ('luci-app-openclash-0.48.002.apk', OPENCLASH_URL,
         'f7ebbd43f9be15c5e6df26e5d0c03d50d0bb8f7fa4cc0d2c2bf048b08c0b155b'),
    ],
    'tomato_apk': [
        ('luci-app-tomato-tunnel_1.9.2_aarch64_generic.apk',
         TOMATO_BASE + 'luci-app-tomato-tunnel_1.9.2_aarch64_generic.apk',
         'cebbb38cfc3c46a9d68f6dbfae19fa9fb4adf96a8881044dd4461080dc8d8695'),
        ('tomato-tunnel-xray_26.11.9_aarch64_generic.apk',
         TOMATO_XRAY_BASE + 'tomato-tunnel-xray_26.11.9_aarch64_generic.apk',
         'b885972253f910aa28a2c068cc33097c074a5d1edfacea9a48d1475780af7d19'),
    ],
    'tomato_ipk': [
        ('luci-app-tomato-tunnel_1.9.2_aarch64_generic.ipk',
         TOMATO_BASE + 'luci-app-tomato-tunnel_1.9.2_aarch64_generic.ipk',
         '97bfe8451d33d9f40972c905227a8b27438456978f2299e07856d9667bed1c3c'),
        ('tomato-tunnel-xray_26.11.9_aarch64_generic.ipk',
         TOMATO_XRAY_BASE + 'tomato-tunnel-xray_26.11.9_aarch64_generic.ipk',
         'c246e6be55afa7e88265b9179c603e496255298820503eb0ba5a8ad8798f54c8'),
    ],
}
OPENCLASH_CORE = ('mihomo-linux-arm64-v1.19.36.gz', MIHOMO_GZ_URL,
                  '8ded8c0519e8c10cecdc0e41f1317e798c47947f7337c91a562600ab3ce60925')

# Vendor di repo teks base64 (*.apk.b64); SHA256 terpaku = hash isi
# .apk hasil decode, tidak cocok = build gagal.
# LuCI AdGuard Home 24 buatan DzaWrt (repo LuCI-AdGuardHome-24) 1.0.2-r1.
ADGUARD_LUCI_24 = ('luci-app-adguardhome_1.0.2-r1_all.ipk',
                   '3aaccaff475d5db5c0d5c27e5e8243e9790282a3f6b553b695365d7cff09025c')
VENDOR_SHA256 = {
    'adguard-luci-vendor': {
        ADGUARD_LUCI_24[0]: ADGUARD_LUCI_24[1],
    },
    'dzawrt-apps-vendor': {
        'luci-app-modemdata-1.0.32-r20260709.apk':
            '9842b779b2218d6a73dde70bbd4569d98fc3047ba139c951b8c374edc93d8132',
        'modemdata-20261017-r1.apk':
            'e1b0313ff57fe362b301fce26370c9149025b9837d52995e15eaa5bec7d0bc00',
    },
    'wwand-packages': {
        'ddimension-feed-1-r4.apk':
            '196d2cc9941b1120f9a7cae846b6e95b17c10ab9dc6190e9a5a0d5e6fa119e99',
        'luci-app-wwand-1.9.0-r1.apk':
            '301e8001f3fe8910c2a681b52172fbb0cc6704c685ffa4c27e2286cdd2780388',
        'luci-proto-wwand-1.8.0-r1.apk':
            'c35818b58cdeb4c74c7a9ea35b3c4bcaff8114f2c87d4df49d8738e3e3643afe',
        'wwand-1.9.0-r1.apk':
            '267762925ea21ba631cd7b517fe6c1d7cd0de713a2290a0b541c58698d5c19fe',
        'wwand-mbim-1.9.0-r1.apk':
            'dd3cf505adbbc24f68a6119ab74aadd58cd69f5d5e647afcd65f561b4cc5b7a8',
        'wwand-ncm-1.9.0-r1.apk':
            '13053de598c0e9cc269b5a4f9397f1063934f989f693e63b7712aa446d943887',
        'wwand-qmi-1.9.0-r1.apk':
            '5f408fffb1fb087c510b3f234bf2c98e5ace86a554bc11236ae128e4a5880f32',
    },
}

APPS_SCRIPT = '''#!/bin/sh
# Pasang aplikasi DzaWrt tertanam (offline, dependensi sudah di rootfs).
# Gagal apa pun -> exit 1: penanda .installed tidak ditulis init
# S99 dan pemasangan dicoba lagi boot berikutnya. Exit 0 hanya
# untuk sukses penuh.
LOG=/root/dzawrt-apps/install.log
mkdir -p /root/dzawrt-apps
rc=0
{
echo "== Pasang aplikasi DzaWrt $(date) =="
found=0
if ls /root/dzawrt-apps/*.apk >/dev/null 2>&1; then
  found=1
  if command -v apk >/dev/null 2>&1; then
    st=0
    for f in /root/dzawrt-apps/*.apk; do
      timeout 600 apk add --allow-untrusted --force-non-repository "$f" </dev/null || st=1
    done
    echo "pasang .apk rc=$st"
    [ "$st" = 0 ] || rc=1
  else
    echo "GAGAL: apk tidak ditemukan untuk .apk tertanam"
    rc=1
  fi
fi
if ls /root/dzawrt-apps/*.ipk >/dev/null 2>&1; then
  found=1
  if command -v opkg >/dev/null 2>&1; then
    timeout 600 opkg install /root/dzawrt-apps/*.ipk </dev/null
    st=$?
    echo "pasang .ipk rc=$st"
    [ "$st" = 0 ] || rc=1
  else
    echo "GAGAL: opkg tidak ditemukan untuk .ipk tertanam"
    rc=1
  fi
fi
if [ -f /root/dzawrt-apps/clash_meta ]; then
  found=1
  mkdir -p /etc/openclash/core
  if cp /root/dzawrt-apps/clash_meta /etc/openclash/core/clash_meta && \\
     chmod 755 /etc/openclash/core/clash_meta; then
    echo "Core OpenClash terpasang di /etc/openclash/core/clash_meta"
  else
    echo "GAGAL: salin core OpenClash"
    rc=1
  fi
fi
# Amlogic Service: daftar model hanya HG680P.
for F in /etc/model_database.conf /etc/model_database.txt /etc/amlogic_model_database.conf; do
  if [ -f "$F" ] && grep -qi 'HG680P' "$F"; then
    grep -i 'HG680P' "$F" > "$F.tmp" && mv "$F.tmp" "$F"
    echo "Model database $F disaring ke HG680P"
  fi
done
[ "$found" = 1 ] || { echo "GAGAL: tidak ada aplikasi tertanam"; rc=1; }
echo "== Selesai rc=$rc =="
} >> "$LOG" 2>&1
exit $rc
'''

# Installer jalan init S99 latar belakang sesudah network/LuCI,
# BUKAN uci-defaults/S10boot (postinst menggantung di sana membuat
# LAN/LuCI tidak naik). flock berbatas waktu (flock -w, cadangan
# flock -n bila -w tidak didukung) agar antrean installer tidak
# menunggu tanpa batas; fd 9 ditutup untuk installer (9>&-) agar
# daemon anak postinst tidak mewarisi kunci flock. Timeout keras
# installer tetap 900 detik. Gagal: dicatat di log, penanda tidak
# ditulis, exit jujur dari subshell latar belakang, dicoba lagi
# boot berikutnya; start() selalu kembali 0 agar boot tidak tertahan.
INIT_APPS = """#!/bin/sh /etc/rc.common
START=99
STOP=10
start() {
  [ -f /etc/dzawrt-firstboot/apps.installed ] && return 0
  (
    exec 9>/tmp/dzawrt-firstboot.lock
    if ! flock -w "${DZAWRT_FLOCK_WAIT:-2700}" 9 2>/dev/null && \\
       ! flock -n 9 2>/dev/null; then
      mkdir -p /root/dzawrt-apps
      echo "$(date) GAGAL ambil flock installer, dicoba lagi boot berikutnya" >> /root/dzawrt-apps/install.log
      exit 1
    fi
    [ -f /etc/dzawrt-firstboot/apps.installed ] && exit 0
    sleep "${DZAWRT_INSTALL_DELAY:-20}"
    rc=1; try=0
    while [ "$rc" != 0 ] && [ "$try" -lt 30 ]; do
      nice -n 10 timeout "${DZAWRT_INSTALL_TIMEOUT:-900}" /usr/libexec/dzawrt-firstboot-apps </dev/null 9>&-
      rc=$?; try=$((try + 1))
      # Retry when internet appears, no reboot needed
      # (Farid 2026-12-27).
      [ "$rc" = 0 ] || sleep 60
    done
    if [ "$rc" = 0 ]; then
      mkdir -p /etc/dzawrt-firstboot
      touch /etc/dzawrt-firstboot/apps.installed
      # Bersihkan sisa installer di /root (catatan lapangan:
      # jangan sampai ketinggalan). Gagal = folder tetap untuk retry.
      # dzawrt.sh dipertahankan: penyelamat lewat SSH bila LuCI error.
      rm -rf /root/dzawrt-apps
    else
      mkdir -p /root/dzawrt-apps
      echo "$(date) GAGAL pasang aplikasi rc=$rc, penanda tidak ditulis, dicoba lagi boot berikutnya" >> /root/dzawrt-apps/install.log
    fi
    exit $rc
  ) </dev/null >/dev/null 2>&1 &
  return 0
}
"""

INIT_WWAND = """#!/bin/sh /etc/rc.common
START=99
STOP=10
start() {
  [ -f /etc/dzawrt-firstboot/wwand.installed ] && return 0
  (
    exec 9>/tmp/dzawrt-firstboot.lock
    if ! flock -w "${DZAWRT_FLOCK_WAIT:-2700}" 9 2>/dev/null && \\
       ! flock -n 9 2>/dev/null; then
      echo "$(date) GAGAL ambil flock installer, dicoba lagi boot berikutnya" >> /root/wwand-install.log
      exit 1
    fi
    [ -f /etc/dzawrt-firstboot/wwand.installed ] && exit 0
    sleep "${DZAWRT_INSTALL_DELAY:-20}"; nice -n 10 timeout "${DZAWRT_INSTALL_TIMEOUT:-900}" /usr/libexec/dzawrt-firstboot-wwand </dev/null 9>&-
    rc=$?
    if [ "$rc" = 0 ]; then
      mkdir -p /etc/dzawrt-firstboot
      touch /etc/dzawrt-firstboot/wwand.installed
      rm -rf /root/wwand-packages
      rm -f /root/wwand-install.log
    else
      echo "$(date) GAGAL pasang wwand rc=$rc, penanda tidak ditulis, dicoba lagi boot berikutnya" >> /root/wwand-install.log
    fi
    exit $rc
  ) </dev/null >/dev/null 2>&1 &
  return 0
}
"""

WWAND_SCRIPT = '''#!/bin/sh
# Pasang wwand tertanam offline saat boot pertama (cabang 25, .apk).
# Gagal apa pun (pasang/enable/start) -> exit 1: penanda .installed
# tidak ditulis init S99 dan dicoba lagi boot berikutnya.
LOG=/root/wwand-install.log
rc=0
{
echo "== Pasang wwand DzaWrt $(date) =="
if ! ls /root/wwand-packages/*.apk >/dev/null 2>&1; then
  echo "GAGAL: tidak ada .apk wwand tertanam"
  rc=1
elif ! command -v apk >/dev/null 2>&1; then
  echo "GAGAL: apk tidak ditemukan untuk .apk wwand tertanam"
  rc=1
else
  timeout 600 apk add --allow-untrusted --force-non-repository /root/wwand-packages/*.apk </dev/null
  st=$?
  echo "pasang wwand rc=$st"
  [ "$st" = 0 ] || rc=1
  if [ "$rc" = 0 ]; then
    for pkg in wwand wwand-qmi wwand-mbim wwand-ncm luci-app-wwand luci-proto-wwand; do
      if ! apk info -e "$pkg" >/dev/null 2>&1; then
        echo "GAGAL: package $pkg tidak terdaftar di apk"
        rc=1
      fi
    done
  fi
  if [ "$rc" = 0 ] && [ ! -x /etc/init.d/wwand ]; then
    echo "GAGAL: /etc/init.d/wwand tidak ada sesudah pasang"
    rc=1
  fi
  if [ "$rc" = 0 ]; then
    timeout 60 /etc/init.d/wwand enable </dev/null
    st=$?
    echo "wwand enable rc=$st"
    [ "$st" = 0 ] || rc=1
  fi
  if [ "$rc" = 0 ]; then
    timeout 60 /etc/init.d/wwand start </dev/null
    st=$?
    echo "wwand start rc=$st"
    [ "$st" = 0 ] || rc=1
  fi
fi
echo "== Selesai rc=$rc =="
} >> "$LOG" 2>&1
exit $rc
'''

# Guard DNS AdGuard Home: dnsmasq TIDAK diarahkan ke
# 127.0.0.1#5353 sejak boot pertama. Forwarding hanya dipasang
# sesudah wizard selesai (config ada, user terdaftar) dan AdGuard
# benar-benar menjawab query DNS di port config-nya; sebelum itu,
# dan bila AdGuard mati/dihapus, forwarding dilepas bersih dan
# dnsmasq kembali ke upstream WAN. Jalan latar belakang lewat
# procd (S99 sesudah LuCI), semua cek berbatas timeout.
ADGUARD_DNS_SCRIPT = '''#!/bin/sh
# DzaWrt AdGuard DNS guard.
PATH=/usr/sbin:/usr/bin:/sbin:/bin
INTERVAL="${DZAWRT_AGH_INTERVAL:-20}"
case "$INTERVAL" in ''|*[!0-9]*|0) INTERVAL=20 ;; esac
PROBE_TIMEOUT="${DZAWRT_AGH_PROBE_TIMEOUT:-4}"
case "$PROBE_TIMEOUT" in ''|*[!0-9]*|0) PROBE_TIMEOUT=4 ;; esac
TMPDIR_AGH="${DZAWRT_AGH_TMP:-/tmp}"
STATE="$TMPDIR_AGH/dzawrt-adguard-dns.healthy"
FAILFILE="$TMPDIR_AGH/dzawrt-adguard-dns.fails"
UCI="${DZAWRT_UCI:-uci}"
DNSMASQ_INIT="${DZAWRT_DNSMASQ_INIT:-/etc/init.d/dnsmasq}"
PORT=""

log() {
  logger -t dzawrt-adguard-dns "$*" 2>/dev/null
  echo "dzawrt-adguard-dns: $*"
}

config_file() {
  for f in "${DZAWRT_AGH_CONFIG:-}" \\
           "$($UCI -q get adguardhome.config.config_file 2>/dev/null)" \\
           "$($UCI -q get adguardhome.@adguardhome[0].config_file 2>/dev/null)" \\
           /etc/adguardhome.yaml /etc/adguardhome/adguardhome.yaml \\
           /etc/AdGuardHome/AdGuardHome.yaml; do
    [ -n "$f" ] && [ -s "$f" ] && { echo "$f"; return 0; }
  done
  return 1
}

# Wizard selesai = config memuat seksi dns: dan user terdaftar.
wizard_done() {
  grep -q '^dns:' "$1" 2>/dev/null || return 1
  awk '/^users:/{u=1;next} /^[^[:space:]]/{u=0} u && /name:/{found=1} END{exit !found}' "$1" 2>/dev/null
}

dns_port() {
  awk '/^dns:/{d=1;next} /^[^[:space:]]/{d=0} d && /^[[:space:]]+port:/{gsub(/[^0-9]/,"",$2); print $2; exit}' "$1" 2>/dev/null
}

# Query DNS nyata (root NS): jawaban apa pun >=12 byte berarti
# listener hidup dan menjawab, bukan sekadar socket terbuka.
probe() {
  if command -v bash >/dev/null 2>&1; then
    n="$(timeout "$PROBE_TIMEOUT" bash -c '
      exec 3<>"/dev/udp/127.0.0.1/$1" || exit 1
      printf "\\x12\\x34\\x01\\x00\\x00\\x01\\x00\\x00\\x00\\x00\\x00\\x00\\x00\\x00\\x02\\x00\\x01" >&3 || exit 1
      head -c 12 <&3 | wc -c
    ' _ "$1" 2>/dev/null | tr -d ' ')"
    [ "${n:-0}" -ge 12 ] 2>/dev/null
    return $?
  fi
  pidof adguardhome >/dev/null 2>&1 || \\
    pidof AdGuardHome >/dev/null 2>&1 || return 1
  hex="$(printf '%04X' "$1")"
  grep -qi ":$hex " /proc/net/udp /proc/net/udp6 2>/dev/null
}

healthy() {
  cfg="$(config_file)" || return 1
  wizard_done "$cfg" || return 1
  PORT="$(dns_port "$cfg")"
  # Port 53: AdGuard melayani DNS sendiri, forwarding dnsmasq ke
  # 127.0.0.1#53 akan berputar; bukan urusan guard ini.
  case "$PORT" in ''|*[!0-9]*|53) return 1 ;; esac
  probe "$PORT"
}

servers_now() {
  $UCI -q get 'dhcp.@dnsmasq[0].server' 2>/dev/null
}

apply_on() {
  entry="127.0.0.1#$1"
  servers="$(servers_now)"
  case " $servers " in *" $entry "*) return 0 ;; esac
  $UCI add_list "dhcp.@dnsmasq[0].server=$entry" 2>/dev/null || return 1
  # Kunci dnsmasq ke AdGuard hanya bila tidak ada server lain
  # pilihan pengguna; server lain tidak disentuh.
  [ -z "$servers" ] && \\
    $UCI set 'dhcp.@dnsmasq[0].noresolv=1' 2>/dev/null
  $UCI commit dhcp 2>/dev/null || return 1
  timeout 10 "$DNSMASQ_INIT" reload </dev/null >/dev/null 2>&1
  log "dnsmasq diarahkan ke AdGuard Home $entry"
}

apply_off() {
  servers="$(servers_now)"
  changed=0
  for entry in "127.0.0.1#5353" ${PORT:+"127.0.0.1#$PORT"}; do
    case " $servers " in
      *" $entry "*)
        $UCI del_list "dhcp.@dnsmasq[0].server=$entry" 2>/dev/null && \\
          changed=1
        ;;
    esac
  done
  [ "$changed" = 1 ] || return 0
  # Tanpa server tersisa, noresolv wajib dibuka lagi agar dnsmasq
  # kembali memakai upstream WAN, bukan tanpa upstream sama sekali.
  if [ -z "$(servers_now)" ] && \\
     [ "$($UCI -q get 'dhcp.@dnsmasq[0].noresolv' 2>/dev/null)" = 1 ]; then
    $UCI set 'dhcp.@dnsmasq[0].noresolv=0' 2>/dev/null
  fi
  $UCI commit dhcp 2>/dev/null || return 1
  timeout 10 "$DNSMASQ_INIT" reload </dev/null >/dev/null 2>&1
  log "forwarding AdGuard dilepas, dnsmasq kembali ke upstream WAN"
}

check_once() {
  if healthy; then
    echo 0 > "$FAILFILE" 2>/dev/null
    touch "$STATE" 2>/dev/null
    apply_on "$PORT"
  elif [ -f "$STATE" ]; then
    # Pernah sehat boot ini: restart sesaat AdGuard tidak boleh
    # mengocok dnsmasq; lepas sesudah 3 cek gagal berurutan.
    fails="$(cat "$FAILFILE" 2>/dev/null)"
    case "$fails" in ''|*[!0-9]*) fails=0 ;; esac
    fails=$((fails + 1))
    echo "$fails" > "$FAILFILE" 2>/dev/null
    if [ "$fails" -ge 3 ]; then
      apply_off
      rm -f "$STATE"
    fi
  else
    # Belum pernah sehat boot ini (wizard belum selesai atau
    # AdGuard tidak ada): forwarding basi dilepas segera.
    apply_off
  fi
}

ensure_sysupgrade_keep() {
  conf="${DZAWRT_SYSUPGRADE_CONF:-/etc/sysupgrade.conf}"
  [ -f "$conf" ] || return 0
  for f in /usr/libexec/dzawrt-adguard-dns \\
           /etc/init.d/dzawrt-adguard-dns \\
           /etc/rc.d/S99dzawrt-adguard-dns; do
    grep -qxF "$f" "$conf" 2>/dev/null || echo "$f" >> "$conf"
  done
}

ensure_sysupgrade_keep
if [ "$1" = "--once" ] || [ -n "${DZAWRT_AGH_ONCE:-}" ]; then
  check_once
  exit 0
fi
while :; do
  check_once
  sleep "$INTERVAL"
done
'''


# Benih config AdGuard Home: DNS di 127.0.0.1:5353 sejak awal agar
# wizard pertama tidak berebut port 53 dengan dnsmasq. users kosong
# berarti wizard tetap jalan di web 3000; guard DNS baru mengarahkan
# dnsmasq sesudah wizard selesai dan listener 5353 menjawab.
ADGUARD_SEED = """http:
  address: 0.0.0.0:3000
users: []
dns:
  bind_hosts:
    - 127.0.0.1
  port: 5353
  upstream_dns:
    - 1.1.1.1
    - 8.8.8.8
"""
ADGUARD_YAML = 'etc/adguardhome/adguardhome.yaml'

INIT_ADGUARD_DNS = """#!/bin/sh /etc/rc.common
# DzaWrt AdGuard DNS guard: latar belakang sesudah LuCI (S99),
# diawasi procd; boot tidak pernah menunggu guard ini.
USE_PROCD=1
START=99
STOP=10
start_service() {
  procd_open_instance
  procd_set_param command /usr/libexec/dzawrt-adguard-dns
  procd_set_param respawn 3600 5 0
  procd_set_param stdout 1
  procd_set_param stderr 1
  procd_close_instance
}
"""

# Auto-fix wwand DzaWrt: file yang sama dengan menu Auto-Fix panel,
# ditanam langsung ke image hanya bila manajer modem wwand dipilih.
# Tetap masuk walau panel dimatikan, agar deteksi modem maksimal.
AUTOFIX_DIR = ROOT / 'openwrt/hg680p/wwan-autofix'
AUTOFIX_FILES = (
    'usr/sbin/dzawrt-wwan-autofix',
    'usr/sbin/dzawrt-wwan-usbmode',
    'usr/sbin/dzawrt-wwan-tool',
    'etc/init.d/dzawrt-wwan-autofix',
    'etc/hotplug.d/usb/99-dzawrt-wwan',
)
AUTOFIX_SETUP = '''#!/bin/sh
# DzaWrt - aktifkan auto-fix wwand tertanam (idempotent, boot pertama).
R="${DZAWRT_ROOT:-}"
mkdir -p "$R/root/.dzawrt-files/wwan" "$R/etc/hotplug.d/usbmisc" \
  "$R/etc/hotplug.d/net" "$R/etc/rc.d"
for f in usr/sbin/dzawrt-wwan-autofix usr/sbin/dzawrt-wwan-usbmode \
         usr/sbin/dzawrt-wwan-tool etc/init.d/dzawrt-wwan-autofix \
         etc/hotplug.d/usb/99-dzawrt-wwan; do
  [ -f "$R/$f" ] && chmod 755 "$R/$f"
done
ln -sf "$R/etc/hotplug.d/usb/99-dzawrt-wwan" \
  "$R/etc/hotplug.d/usbmisc/99-dzawrt-wwan"
ln -sf "$R/etc/hotplug.d/usb/99-dzawrt-wwan" \
  "$R/etc/hotplug.d/net/99-dzawrt-wwan"
ln -sf ../init.d/dzawrt-wwan-autofix \
  "$R/etc/rc.d/S99dzawrt-wwan-autofix"
touch "$R/etc/sysupgrade.conf"
for f in /usr/sbin/dzawrt-wwan-usbmode /usr/sbin/dzawrt-wwan-autofix \
         /usr/sbin/dzawrt-wwan-tool /etc/init.d/dzawrt-wwan-autofix \
         /etc/hotplug.d/usb/99-dzawrt-wwan \
         /etc/hotplug.d/usbmisc/99-dzawrt-wwan \
         /etc/hotplug.d/net/99-dzawrt-wwan \
         /etc/rc.d/S99dzawrt-wwan-autofix; do
  grep -qxF "$f" "$R/etc/sysupgrade.conf" 2>/dev/null || \
    echo "$f" >> "$R/etc/sysupgrade.conf"
done
[ -x "$R/usr/sbin/dzawrt-wwan-usbmode" ] && \
  "$R/usr/sbin/dzawrt-wwan-usbmode" "$R/etc/usb-mode.json" >/dev/null 2>&1
exit 0
'''

# Auto-fix ModemManager DzaWrt: ditanam hanya bila manajer modem
# modemmanager dipilih, agar modem USB adapter terdeteksi dan berjalan
# lewat port net QMI/MBIM/NCM, bukan jatuh ke PPP (ppp0).
MM_AUTOFIX_DIR = ROOT / 'openwrt/hg680p/mm-autofix'
MM_AUTOFIX_FILES = (
    'usr/sbin/dzawrt-mm-autofix',
    'usr/sbin/dzawrt-mm-usbmode',
    'etc/init.d/dzawrt-mm-autofix',
    'etc/hotplug.d/usb/99-dzawrt-mm',
)
MM_AUTOFIX_SETUP = '''#!/bin/sh
# DzaWrt - aktifkan auto-fix ModemManager tertanam (idempotent, boot pertama).
R="${DZAWRT_ROOT:-}"
mkdir -p "$R/root/.dzawrt-files/modemmanager" "$R/etc/hotplug.d/usbmisc" \
  "$R/etc/hotplug.d/net" "$R/etc/rc.d"
for f in usr/sbin/dzawrt-mm-autofix usr/sbin/dzawrt-mm-usbmode \
         etc/init.d/dzawrt-mm-autofix etc/hotplug.d/usb/99-dzawrt-mm; do
  [ -f "$R/$f" ] && chmod 755 "$R/$f"
done
ln -sf "$R/etc/hotplug.d/usb/99-dzawrt-mm" \
  "$R/etc/hotplug.d/usbmisc/99-dzawrt-mm"
ln -sf "$R/etc/hotplug.d/usb/99-dzawrt-mm" \
  "$R/etc/hotplug.d/net/99-dzawrt-mm"
ln -sf ../init.d/dzawrt-mm-autofix \
  "$R/etc/rc.d/S99dzawrt-mm-autofix"
touch "$R/etc/sysupgrade.conf"
for f in /usr/sbin/dzawrt-mm-usbmode /usr/sbin/dzawrt-mm-autofix \
         /etc/init.d/dzawrt-mm-autofix \
         /etc/hotplug.d/usb/99-dzawrt-mm \
         /etc/hotplug.d/usbmisc/99-dzawrt-mm \
         /etc/hotplug.d/net/99-dzawrt-mm \
         /etc/rc.d/S99dzawrt-mm-autofix; do
  grep -qxF "$f" "$R/etc/sysupgrade.conf" 2>/dev/null || \
    echo "$f" >> "$R/etc/sysupgrade.conf"
done
[ -x "$R/usr/sbin/dzawrt-mm-usbmode" ] && \
  "$R/usr/sbin/dzawrt-mm-usbmode" "$R/etc/usb-mode.json" >/dev/null 2>&1
exit 0
'''

STRIP_PREFIXES = ('root/dzawrt-apps/', 'root/wwand-packages/')
STRIP_FILES = ('root/dzawrt-apps', 'root/wwand-packages',
               'etc/uci-defaults/99-zz-dzawrt-apps',
               'etc/uci-defaults/98-dzawrt-wwand',
               'etc/uci-defaults/97-dzawrt-wwan-autofix',
               'etc/hotplug.d/usbmisc/99-dzawrt-wwan',
               'etc/hotplug.d/net/99-dzawrt-wwan',
               'etc/rc.d/S99dzawrt-wwan-autofix',
               'etc/uci-defaults/97-dzawrt-mm-autofix',
               'etc/hotplug.d/usbmisc/99-dzawrt-mm',
               'etc/hotplug.d/net/99-dzawrt-mm',
               'etc/rc.d/S99dzawrt-mm-autofix',
               'usr/libexec/dzawrt-firstboot-apps',
               'etc/init.d/dzawrt-firstboot-apps',
               'etc/rc.d/S99dzawrt-firstboot-apps',
               'usr/libexec/dzawrt-firstboot-wwand',
               'etc/init.d/dzawrt-firstboot-wwand',
               'etc/rc.d/S99dzawrt-firstboot-wwand',
               'usr/libexec/dzawrt-adguard-dns',
               'etc/init.d/dzawrt-adguard-dns',
               'etc/rc.d/S99dzawrt-adguard-dns',
               ) + AUTOFIX_FILES + MM_AUTOFIX_FILES


def bool_arg(value):
    v = str(value).strip().lower()
    if v in ('true', '1', 'yes', 'on'):
        return True
    if v in ('false', '0', 'no', 'off', ''):
        return False
    raise argparse.ArgumentTypeError(f'nilai boolean tidak dikenal: {value}')


def is25(version):
    return version.startswith('25.')


# DzaTunnel: dari feed/release package builder DzaWrt sendiri (bukan
# Nikki), selalu versi terbaru yang terbit, SHA256 dari digest asset
# GitHub diverifikasi saat unduh. Cabang 25 dari release feed tetap
# dzawrt-feed-25.12; cabang 24 .ipk dari release package 24 terbaru.
DZAWRT_FEED_URL = ('https://github.com/Wongkeren/'
                   'DzaWrt-Builder-Package-OpenWrt/releases/download/'
                   'dzawrt-feed-25.12/packages.adb')
DZAWRT_PKG_REPO = 'Wongkeren/DzaWrt-Builder-Package-OpenWrt'


def _gh_assets(tag=None):
    import os
    headers = dict(UA)
    token = os.environ.get('GH_TOKEN') or os.environ.get('GITHUB_TOKEN')
    if token:
        headers['Authorization'] = 'Bearer ' + token
    if tag:
        urls = [f'https://api.github.com/repos/{DZAWRT_PKG_REPO}'
                f'/releases/tags/{tag}']
    else:
        urls = [f'https://api.github.com/repos/{DZAWRT_PKG_REPO}'
                '/releases?per_page=30']
    for url in urls:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=120) as r:
            data = json.load(r)
        for rel in ([data] if tag else data):
            yield rel.get('assets') or []


def dzatunnel_items(version):
    """[(file, url, sha256)] dzatunnel + mihomo-meta terbaru kita."""
    if is25(version):
        pola = (re.compile(r'^dzatunnel-[\d.]+-r\d+\.apk$'),
                re.compile(r'^mihomo-meta-[\d.]+-r\d+\.apk$'))
        sumber = _gh_assets('dzawrt-feed-25.12')
    else:
        pola = (re.compile(r'^dzatunnel_[\d.]+-r\d+_all\.ipk$'),
                re.compile(r'^mihomo-meta_[\d.]+-r\d+_aarch64_generic\.ipk$'))
        sumber = _gh_assets()
    for assets in sumber:
        pilih = []
        for rx in pola:
            cocok = [a for a in assets if rx.match(a.get('name', ''))]
            if cocok:
                a = sorted(cocok, key=lambda x: x['name'])[-1]
                sha = (a.get('digest') or '').removeprefix('sha256:')
                if not re.fullmatch(r'[0-9a-f]{64}', sha):
                    sys.exit(f"Digest SHA256 asset {a['name']} tidak ada")
                pilih.append((a['name'], a['browser_download_url'], sha))
        if len(pilih) == 2:
            return pilih
    sys.exit('dzatunnel + mihomo-meta tidak ditemukan di release '
             'package builder DzaWrt')


def manajer_efektif(version, manajer_modem):
    """wwand khusus cabang 25; di 24 otomatis beralih ke ModemManager."""
    if not is25(version) and manajer_modem == 'wwand':
        return 'modemmanager'
    return manajer_modem


def validate(version, nikki, openclash, manajer_modem):
    """Cabang 24.10/25.12, patch berapa pun hasil deteksi."""
    if not re.fullmatch(r'(24\.10|25\.12)\.\d+', version):
        sys.exit(f'Versi OpenWrt {version} tidak didukung. '
                 'Pilih cabang 24.10 atau 25.12.')


def vendor_files(subdir):
    """File teks base64 vendor di repo (*.apk.b64/*.ipk.b64), terurut."""
    folder = ROOT / 'files/root' / subdir
    return sorted(folder.glob('*.apk.b64')) + sorted(folder.glob('*.ipk.b64'))


def vendor_apk_name(path):
    """Nama package tujuan tanam dari nama file *.apk.b64/*.ipk.b64."""
    name = pathlib.Path(path).name
    assert name.endswith(('.apk.b64', '.ipk.b64')), name
    return name[:-len('.b64')]


def decode_vendor(path):
    """Decode satu *.apk.b64; gagal jelas bila rusak/tak dikenal/SHA256 tak cocok."""
    path = pathlib.Path(path)
    name = vendor_apk_name(path)
    pinned = None
    for katalog in VENDOR_SHA256.values():
        if name in katalog:
            pinned = katalog[name]
            break
    if pinned is None:
        sys.exit(f'Package vendor tidak dikenal (tanpa SHA256 '
                 f'terpaku): {name}')
    try:
        teks = path.read_text(encoding='utf-8')
        data = base64.b64decode(''.join(teks.split()), validate=True)
    except (UnicodeDecodeError, binascii.Error, ValueError) as e:
        sys.exit(f'Base64 package vendor rusak: {path.name}: {e}')
    digest = hashlib.sha256(data).hexdigest()
    if digest != pinned:
        sys.exit(f'SHA256 {name} hasil decode tidak cocok: '
                 f'{digest} != {pinned}')
    return data


def load_vendor(subdir):
    """Decode semua vendor satu folder; set file harus persis katalog terpaku."""
    paths = vendor_files(subdir)
    names = [vendor_apk_name(p) for p in paths]
    expected = sorted(VENDOR_SHA256[subdir])
    if names != expected:
        sys.exit(f'Package vendor {subdir} tidak lengkap/berlebih: '
                 f'{names} != {expected}')
    return {vendor_apk_name(p): decode_vendor(p) for p in paths}


def plan(version, nikki, openclash, tomato, manajer_modem, adguard=False, dzatunnel=False):
    """Rencana tanam tanpa jaringan (untuk dry-run dan uji)."""
    validate(version, nikki, openclash, manajer_modem)
    unduhan = []
    # Amlogic Service (ophub) selalu ditanam: install eMMC,
    # update, backup dari LuCI seperti firmware Flippy.
    key = 'apk' if is25(version) else 'ipk'
    unduhan += [{'aplikasi': 'amlogic', 'file': n, 'url': u, 'sha256': sh}
                for n, u, sh in AMLOGIC[key]]
    if dzatunnel:
        unduhan.append({'aplikasi': 'dzatunnel-feed',
                        'file': 'dzatunnel+mihomo-meta',
                        'url': DZAWRT_FEED_URL, 'sha256': 'dari-feed'})
    if nikki and is25(version):
        unduhan += [{'aplikasi': 'nikki', 'file': n, 'url': u, 'sha256': s}
                    for n, u, s in CATALOG['nikki']]
    elif nikki:
        n, u, sha, members = NIKKI_TAR['24']
        unduhan.append({'aplikasi': 'nikki-tar', 'file': n, 'url': u,
                        'sha256': sha, 'anggota': members})
    if openclash:
        katalog = CATALOG['openclash'] if is25(version) else [OPENCLASH_IPK]
        unduhan += [{'aplikasi': 'openclash', 'file': n, 'url': u, 'sha256': s}
                    for n, u, s in katalog]
        n, u, s = OPENCLASH_CORE
        unduhan.append({'aplikasi': 'openclash-core', 'file': n,
                        'url': u, 'sha256': s,
                        'tujuan': 'etc/openclash/core/clash_meta'})
    if tomato:
        key = 'tomato_apk' if is25(version) else 'tomato_ipk'
        unduhan += [{'aplikasi': 'tomato', 'file': n, 'url': u, 'sha256': s}
                    for n, u, s in CATALOG[key]]
    adguard_luci_24 = bool(adguard) and not is25(version)
    modemdata = is25(version)
    efektif = manajer_efektif(version, manajer_modem)
    wwand = efektif == 'wwand'
    return {
        'version': version,
        'unduhan': unduhan,
        'modemdata': modemdata,
        # Nama .apk tujuan tanam (hasil decode *.apk.b64 di repo).
        'modemdata_file': [vendor_apk_name(p)
                           for p in vendor_files('dzawrt-apps-vendor')]
        if modemdata else [],
        'wwand': wwand,
        'wwand_file': [vendor_apk_name(p)
                       for p in vendor_files('wwand-packages')]
        if wwand else [],
        'manajer_modem': efektif,
        'manajer_modem_diminta': manajer_modem,
        'manajer_modem_otomatis': efektif != manajer_modem,
        'wwan_autofix': wwand,
        'wwan_autofix_file': list(AUTOFIX_FILES) if wwand else [],
        'mm_autofix': efektif == 'modemmanager',
        'mm_autofix_file': list(MM_AUTOFIX_FILES)
        if efektif == 'modemmanager' else [],
        'dzatunnel': bool(dzatunnel),
        'dzawrt_feed': DZAWRT_FEED_URL if dzatunnel and is25(version) else None,
        'adguard': bool(adguard),
        'adguard_luci': ('resmi-25' if adguard and is25(version)
                         else 'dzawrt-24' if adguard_luci_24 else None),
        'adguard_luci_file': [ADGUARD_LUCI_24[0]] if adguard_luci_24 else [],
    }


def download_pinned(name, url, sha256):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=300) as r:
        data = r.read()
    digest = hashlib.sha256(data).hexdigest()
    if digest != sha256:
        sys.exit(f'SHA256 {name} tidak cocok: {digest} != {sha256}')
    print(f'Aplikasi terunduh: {name} sha256={digest}')
    return data


def collect(version, nikki, openclash, tomato, manajer_modem, adguard=False, dzatunnel=False):
    """Unduh terpilih + baca vendor; kembalikan (files, wwand_files)."""
    rencana = plan(version, nikki, openclash, tomato, manajer_modem, adguard, dzatunnel)
    files = {}
    for item in rencana['unduhan']:
        if item['aplikasi'] == 'dzatunnel-feed':
            for n, u, s in dzatunnel_items(version):
                files[n] = download_pinned(n, u, s)
            continue
        data = download_pinned(item['file'], item['url'], item['sha256'])
        if item['aplikasi'] == 'openclash-core':
            data = gzip.decompress(data)
            files['clash_meta'] = data
        elif item['aplikasi'] == 'nikki-tar':
            with tarfile.open(fileobj=io.BytesIO(data), mode='r:gz') as tar:
                isi = {m.name.lstrip('./'): m for m in tar.getmembers()}
                for nama, sha in item['anggota']:
                    if nama not in isi:
                        sys.exit(f'Anggota Nikki tidak ada di tar: {nama}')
                    blob = tar.extractfile(isi[nama]).read()
                    if hashlib.sha256(blob).hexdigest() != sha:
                        sys.exit(f'SHA256 anggota Nikki {nama} tidak cocok')
                    files[nama] = blob
                    print(f'Nikki .ipk tertanam: {nama} sha256={sha}')
        else:
            files[item['file']] = data
    if rencana['adguard_luci_file']:
        for name, data in load_vendor('adguard-luci-vendor').items():
            files[name] = data
            print(f'LuCI AdGuard Home 24 DzaWrt tertanam (decode base64, '
                  f'SHA256 terverifikasi): {name}')
    if rencana['modemdata']:
        for name, data in load_vendor('dzawrt-apps-vendor').items():
            files[name] = data
            print(f'modemdata tertanam (decode base64, SHA256 '
                  f'terverifikasi): {name}')
    else:
        print(f'PERINGATAN: modemdata hanya .apk cabang 25, dilewati '
              f'untuk OpenWrt {version} (tidak ada varian .ipk).')
    wwand_files = {}
    if rencana['wwand']:
        wwand_files = load_vendor('wwand-packages')
        print(f"wwand tertanam (decode base64, SHA256 "
              f"terverifikasi): {len(wwand_files)} .apk")
    return files, wwand_files


def plant(rootfs_path, files, wwand_files, mm_autofix=False,
          adguard=False, dzawrt_feed=False):
    """Tulis ulang rootfs: buang tanam lama, tanam yang terpilih."""
    rootfs_path = pathlib.Path(rootfs_path)
    tmp = rootfs_path.with_suffix('.apps.tmp.gz')
    seed_adguard = False
    if adguard:
        seed_adguard = True
        with tarfile.open(rootfs_path, 'r:gz') as src:
            for member in src:
                if member.name.lstrip('./') == ADGUARD_YAML and member.isfile():
                    lama = src.extractfile(member).read().decode(errors='replace')
                    # Config yang sudah wizard (ada user) tidak disentuh.
                    if 'name:' in lama and 'users:' in lama:
                        seed_adguard = False
                    break
    with tarfile.open(rootfs_path, 'r:gz') as src, \
            tarfile.open(tmp, 'w:gz') as dst:
        for member in src:
            name = member.name.lstrip('./').rstrip('/')
            if name in STRIP_FILES or \
                    name.startswith(STRIP_PREFIXES):
                continue
            if seed_adguard and name == ADGUARD_YAML:
                continue
            f = src.extractfile(member) if member.isfile() else None
            dst.addfile(member, f)
        if dzawrt_feed:
            data = (DZAWRT_FEED_URL + '\n').encode()
            info = tarfile.TarInfo('etc/apk/repositories.d/customfeeds.list')
            info.size = len(data); info.mode = 0o644
            dst.addfile(info, io.BytesIO(data))
        for name, data in sorted(files.items()):
            info = tarfile.TarInfo(f'root/dzawrt-apps/{name}')
            info.size = len(data)
            info.mode = 0o755 if name == 'clash_meta' else 0o644
            dst.addfile(info, io.BytesIO(data))
        if files:
            for name, text in (
                    ('usr/libexec/dzawrt-firstboot-apps', APPS_SCRIPT),
                    ('etc/init.d/dzawrt-firstboot-apps', INIT_APPS)):
                data = text.encode()
                info = tarfile.TarInfo(name)
                info.size = len(data)
                info.mode = 0o755
                dst.addfile(info, io.BytesIO(data))
            info = tarfile.TarInfo('etc/rc.d/S99dzawrt-firstboot-apps')
            info.type = tarfile.SYMTYPE
            info.linkname = '../init.d/dzawrt-firstboot-apps'
            info.mode = 0o777
            dst.addfile(info)
        for name, data in sorted(wwand_files.items()):
            info = tarfile.TarInfo(f'root/wwand-packages/{name}')
            info.size = len(data)
            info.mode = 0o644
            dst.addfile(info, io.BytesIO(data))
        if wwand_files:
            for name, text in (
                    ('usr/libexec/dzawrt-firstboot-wwand', WWAND_SCRIPT),
                    ('etc/init.d/dzawrt-firstboot-wwand', INIT_WWAND)):
                data = text.encode()
                info = tarfile.TarInfo(name)
                info.size = len(data)
                info.mode = 0o755
                dst.addfile(info, io.BytesIO(data))
            info = tarfile.TarInfo('etc/rc.d/S99dzawrt-firstboot-wwand')
            info.type = tarfile.SYMTYPE
            info.linkname = '../init.d/dzawrt-firstboot-wwand'
            info.mode = 0o777
            dst.addfile(info)
            for rel in AUTOFIX_FILES:
                data = (AUTOFIX_DIR / rel).read_bytes()
                info = tarfile.TarInfo(rel)
                info.size = len(data)
                info.mode = 0o755
                dst.addfile(info, io.BytesIO(data))
            script = AUTOFIX_SETUP.encode()
            info = tarfile.TarInfo(
                'etc/uci-defaults/97-dzawrt-wwan-autofix')
            info.size = len(script)
            info.mode = 0o755
            dst.addfile(info, io.BytesIO(script))
        if adguard:
            if seed_adguard:
                data = ADGUARD_SEED.encode()
                info = tarfile.TarInfo(ADGUARD_YAML)
                info.size = len(data)
                info.mode = 0o644
                dst.addfile(info, io.BytesIO(data))
            for name, text in (
                    ('usr/libexec/dzawrt-adguard-dns',
                     ADGUARD_DNS_SCRIPT),
                    ('etc/init.d/dzawrt-adguard-dns',
                     INIT_ADGUARD_DNS)):
                data = text.encode()
                info = tarfile.TarInfo(name)
                info.size = len(data)
                info.mode = 0o755
                dst.addfile(info, io.BytesIO(data))
            info = tarfile.TarInfo('etc/rc.d/S99dzawrt-adguard-dns')
            info.type = tarfile.SYMTYPE
            info.linkname = '../init.d/dzawrt-adguard-dns'
            info.mode = 0o777
            dst.addfile(info)
        if mm_autofix:
            for rel in MM_AUTOFIX_FILES:
                data = (MM_AUTOFIX_DIR / rel).read_bytes()
                info = tarfile.TarInfo(rel)
                info.size = len(data)
                info.mode = 0o755
                dst.addfile(info, io.BytesIO(data))
            script = MM_AUTOFIX_SETUP.encode()
            info = tarfile.TarInfo(
                'etc/uci-defaults/97-dzawrt-mm-autofix')
            info.size = len(script)
            info.mode = 0o755
            dst.addfile(info, io.BytesIO(script))
    tmp.replace(rootfs_path)


def gate(rootfs_path, files, wwand_files, mm_autofix=False,
         adguard=False, dzawrt_feed=False):
    """Gerbang sandbox: isi tanam benar-benar ada dan sehat."""
    with tarfile.open(rootfs_path, 'r:gz') as tar:
        members = {m.name.lstrip('./'): m for m in tar.getmembers()}
        for name in files:
            assert f'root/dzawrt-apps/{name}' in members, name
        if dzawrt_feed:
            m = members.get('etc/apk/repositories.d/customfeeds.list')
            assert m is not None, 'customfeeds.list'
            isi = tar.extractfile(m).read().decode()
            assert DZAWRT_FEED_URL in isi, isi
        for name in wwand_files:
            assert f'root/wwand-packages/{name}' in members, name
        for rel in AUTOFIX_FILES:
            if wwand_files:
                assert rel in members, rel
                assert members[rel].mode & 0o111, rel
            else:
                assert rel not in members, rel
        for rel in MM_AUTOFIX_FILES:
            if mm_autofix:
                assert rel in members, rel
                assert members[rel].mode & 0o111, rel
            else:
                assert rel not in members, rel
        for rel in ('usr/libexec/dzawrt-adguard-dns',
                    'etc/init.d/dzawrt-adguard-dns',
                    'etc/rc.d/S99dzawrt-adguard-dns'):
            if adguard:
                assert rel in members, rel
            else:
                assert rel not in members, rel
        for script in ('etc/uci-defaults/99-zz-dzawrt-apps',
                       'etc/uci-defaults/98-dzawrt-wwand',
                       'etc/uci-defaults/97-dzawrt-wwan-autofix',
                       'etc/uci-defaults/97-dzawrt-mm-autofix',
                       'usr/libexec/dzawrt-firstboot-apps',
                       'etc/init.d/dzawrt-firstboot-apps',
                       'usr/libexec/dzawrt-firstboot-wwand',
                       'etc/init.d/dzawrt-firstboot-wwand',
                       'usr/libexec/dzawrt-adguard-dns',
                       'etc/init.d/dzawrt-adguard-dns') + \
                AUTOFIX_FILES + MM_AUTOFIX_FILES:
            member = members.get(script)
            if member is None:
                continue
            assert member.mode & 0o111, script
            data = tar.extractfile(member).read()
            check = subprocess.run(['sh', '-n'], input=data,
                                   capture_output=True)
            assert check.returncode == 0, (script, check.stderr)
    print('Tanam aplikasi lulus gerbang sandbox')


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument('version')
    p.add_argument('rootfs', nargs='?', default='rootfs.tar.gz')
    p.add_argument('--dzatunnel', type=bool_arg, default=False)
    p.add_argument('--nikki', type=bool_arg, default=False)
    p.add_argument('--openclash', type=bool_arg, default=False)
    p.add_argument('--tomato', type=bool_arg, default=False)
    p.add_argument('--adguard', type=bool_arg, default=False)
    p.add_argument('--manajer-modem', choices=('wwand', 'modemmanager'),
                   default='wwand')
    p.add_argument('--dry-run', action='store_true',
                   help='cetak rencana JSON tanpa jaringan/rootfs')
    a = p.parse_args(argv)
    if a.dry_run:
        print(json.dumps(plan(a.version, a.nikki, a.openclash, a.tomato,
                              a.manajer_modem, a.adguard, a.dzatunnel), indent=2))
        return 0
    files, wwand_files = collect(a.version, a.nikki, a.openclash,
                                 a.tomato, a.manajer_modem, a.adguard, a.dzatunnel)
    mm_autofix = manajer_efektif(a.version, a.manajer_modem) == 'modemmanager'
    plant(a.rootfs, files, wwand_files, mm_autofix, a.adguard,
          a.dzatunnel and is25(a.version))
    gate(a.rootfs, files, wwand_files, mm_autofix, a.adguard,
         a.dzatunnel and is25(a.version))
    print(f'{len(files)} file aplikasi + {len(wwand_files)} file wwand '
          f'tertanam di {a.rootfs}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
