#!/bin/sh
uci set system.@system[0].hostname='Dza-Wrt'
uci set system.@system[0].zonename='Asia/Jakarta'
uci set system.@system[0].timezone='WIB-7'
uci -q delete system.ntp.server
uci add_list system.ntp.server='id.pool.ntp.org'
uci add_list system.ntp.server='0.openwrt.pool.ntp.org'
uci commit system
echo "DzaWrt" > /etc/banner
sed -i -e '/12d1:15c1/,+5d' /etc/usb-mode.json
sed -i -e '/413c:81d7/,+5d' /etc/usb-mode.json
echo -e "root\nroot" | passwd root
uci set luci.main.mediaurlbase='/luci-static/material'
uci commit luci
for DEV in usb0 eth1; do
  IF="tether_$DEV"
  uci set network.$IF=interface
  uci set network.$IF.proto='dhcp'
  uci set network.$IF.device="$DEV"
  uci set network.$IF.metric='20'
done
uci commit network
# DHCP authoritative: clients (Windows) accept the lease at
# once instead of lingering on Unidentified network after boot.
uci set dhcp.lan.force='1'
uci commit dhcp
# microSD boot: do not automount the internal eMMC Android
# partitions (EMMC_BOOT/ROOTFS/SHARED), Overview storage
# should show only the OpenWrt microSD. USB storage can
# still be mounted manually in LuCI Mount Points.
uci set fstab.@global[0].anon_mount='0'
uci commit fstab
for Z in $(uci show firewall | grep "=zone" | cut -d. -f2 | cut -d= -f1); do
  if [ "$(uci -q get firewall.$Z.name)" = "wan" ]; then
    uci add_list firewall.$Z.network='tether_usb0'
    uci add_list firewall.$Z.network='tether_eth1'
  fi
done
uci commit firewall
# Amlogic Service: daftar model hanya HG680P.
for F in /etc/model_database.conf /etc/model_database.txt \
         /etc/amlogic_model_database.conf; do
  if [ -f "$F" ] && grep -qi 'HG680P' "$F"; then
    grep -i 'HG680P' "$F" > "$F.tmp" && mv "$F.tmp" "$F"
  fi
done
# Kunci publik tanda tangan paket DzaWrt: apk (25.x) menerima paket
# bertanda tangan kunci ini tanpa --allow-untrusted. Jalur ASU hanya
# membawa skrip ini, jadi kunci ditanam di sini; jalur ImageBuilder
# juga menanamnya langsung ke overlay. Di 24 (opkg) tidak dipakai.
mkdir -p /etc/apk/keys
cat > /etc/apk/keys/dzawrt-signing.pub <<'EOF'
-----BEGIN PUBLIC KEY-----
MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEUhOzTbFc3XSebN53yysWHxk8wCao
PXRQdTOsSwlSNSZS9cZdMvEtLtJ0yOBRoO3dPBCLS6PdZlUz2c8qnO2Fgw==
-----END PUBLIC KEY-----
EOF
chmod 644 /etc/apk/keys/dzawrt-signing.pub
# AP internal diaktifkan patch wifi-on (99-zz-dzawrt-wifi-on) sesudah
# konfigurasi wireless terbentuk; aman bila radio belum ada.
exit 0
