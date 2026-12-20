#!/usr/bin/env bash
# Kumpulkan image hasil packaging ophub ke dist/ + SHA256 + notes.
# Action ophub menulis output di luar workspace (openwrt/out di folder
# action) dan mengumumkannya lewat env PACKAGED_OUTPUTPATH.
# Argumen ke-4: pilihan workflow "wifi_internal=true nikki=false ..."
# (sama persis dengan input workflow) untuk catatan release.
set -euo pipefail

version="${1:-}"
kernel="${2:-}"
partition_mib="${3:-}"
pilihan="${4:-}"

# Nilai pilihan; bawaan sama dengan bawaan workflow.
wifi_internal=true; nikki=false; openclash=false; tomato=false
adguard=false; dzaparental=false; panel_dzawrt=true; jarviswrt=false
manajer_modem=wwand; sumber_kernel=ophub
for kv in $pilihan; do
  case "$kv" in
    wifi_internal=*) wifi_internal="${kv#*=}" ;;
    nikki=*) nikki="${kv#*=}" ;;
    openclash=*) openclash="${kv#*=}" ;;
    tomato=*) tomato="${kv#*=}" ;;
    adguard=*) adguard="${kv#*=}" ;;
    dzaparental=*) dzaparental="${kv#*=}" ;;
    panel_dzawrt=*) panel_dzawrt="${kv#*=}" ;;
    jarviswrt=*) jarviswrt="${kv#*=}" ;;
    manajer_modem=*) manajer_modem="${kv#*=}" ;;
    sumber_kernel=*) sumber_kernel="${kv#*=}" ;;
  esac
done
ya_tidak() { [ "$1" = "true" ] && echo "ya" || echo "tidak"; }
aplikasi=""
[ "$nikki" = "true" ] && aplikasi="$aplikasi Nikki"
[ "$openclash" = "true" ] && aplikasi="$aplikasi OpenClash"
[ "$tomato" = "true" ] && aplikasi="$aplikasi Tomato"
[ "$adguard" = "true" ] && aplikasi="$aplikasi AdGuard-Home"
[ "$dzaparental" = "true" ] && aplikasi="$aplikasi dzaparental"
[ "$panel_dzawrt" = "true" ] && aplikasi="$aplikasi panel-DzaWrt"
[ "$jarviswrt" = "true" ] && aplikasi="$aplikasi JarvisWrt"
[ -n "$aplikasi" ] || aplikasi=" (tidak ada)"
case "$version" in
  25.*) modemdata="ya (selalu ikut, .apk cabang 25)" ;;
  *) modemdata="tidak (hanya .apk cabang 25, dilewati di $version)" ;;
esac
if [ "$manajer_modem" = "wwand" ]; then
  manajer_teks="wwand (tertanam, terpasang offline saat boot pertama)"
else
  manajer_teks="ModemManager (package resmi ASU)"
fi

mkdir -p dist
rm -f dist/*.img.gz dist/SHA256SUMS.txt dist/notes.md

candidates=()
[ -n "${PACKAGED_OUTPUTPATH:-}" ] && candidates+=("$PACKAGED_OUTPUTPATH")
candidates+=("openwrt/out" ".")

found=0
for dir in "${candidates[@]}"; do
    [ -d "$dir" ] || continue
    while IFS= read -r -d '' f; do
        cp -v "$f" dist/
        found=$((found + 1))
    done < <(find "$dir" -maxdepth 2 -type f -name '*.img.gz' \
        -not -path './dist/*' -print0 2>/dev/null)
    [ "$found" -gt 0 ] && break
done

if [ "$found" -eq 0 ]; then
    echo "ERROR: tidak ada *.img.gz ditemukan." >&2
    echo "PACKAGED_OUTPUTPATH=${PACKAGED_OUTPUTPATH:-<kosong>}" >&2
    for dir in "${candidates[@]}"; do
        echo "--- isi $dir ---" >&2
        ls -lh "$dir" >&2 2>/dev/null || echo "(tidak ada)" >&2
    done
    exit 1
fi

ls -lh dist
for f in dist/*.img.gz; do gzip -t "$f"; done
(cd dist && sha256sum *.img.gz > SHA256SUMS.txt)
{
  echo "## Hasil build"
  echo
  echo "- Image firmware STB HG680P (Amlogic S905X), OpenWrt $version, kernel $sumber_kernel $kernel, partisi rootfs $partition_mib MiB."
  for f in dist/*.img.gz; do echo "- File: \`$(basename "$f")\` ($(du -h "$f" | cut -f1))"; done
  echo "- Tanggal build (UTC): $(date -u '+%Y-%m-%d %H:%M')"
  echo "- Pilihan workflow build ini: sumber_kernel=$sumber_kernel wifi_internal=$wifi_internal nikki=$nikki openclash=$openclash tomato=$tomato adguard=$adguard dzaparental=$dzaparental panel_dzawrt=$panel_dzawrt jarviswrt=$jarviswrt manajer_modem=$manajer_modem"
  echo
  echo "## Isi build terpilih"
  echo
  echo "- Versi OpenWrt: $version; sumber kernel: $sumber_kernel; cabang kernel: $kernel; partisi rootfs: $partition_mib MiB."
  echo "- WiFi internal: $(ya_tidak "$wifi_internal")$([ "$wifi_internal" = "true" ] && echo ' (AP DzaWrt aktif sendiri habis flash)' || echo ' (tanpa package WiFi dan tanpa patch wifi-on)')."
  echo "- Aplikasi terpilih:$aplikasi."
  echo "- Manajer modem: $manajer_teks. Hanya satu manajer modem, tidak pernah dua-duanya."
  echo "- modemdata: $modemdata."
  echo "- Login pertama LuCI http://192.168.1.1 user \`root\` password \`root\` — wajib langsung ganti password root."
  echo
  echo "## Update / isi"
  echo
  if [ "$sumber_kernel" = "flippy" ]; then
    echo "- Kernel seri Flippy (Release ophub/kernel tag kernel_flippy) cabang $kernel; nama file dan SHA256 kernel upstream tercatat di log build langkah Cek kernel upstream."
  else
    echo "- Kernel ophub stable (Release ophub/kernel tag kernel_stable) cabang $kernel; nama file dan SHA256 kernel upstream tercatat di log build langkah Cek kernel upstream."
  fi
  echo "- Rootfs dari ASU resmi OpenWrt (armsr/armv8), dipaketkan untuk board s905x, hostname Dza-Wrt, zona waktu Asia/Jakarta, dnsmasq-full, tethering USB."
  [ "$wifi_internal" = "true" ] && echo "- Patch wifi-on DzaWrt: AP internal aktif sendiri habis flash dengan SSID DzaWrt, aman bila radio belum terdeteksi (menunggu lewat hotplug, sekali berhasil tidak menyalakan ulang WiFi pilihan pengguna)."
  if [ "$nikki" = "true" ]; then case "$version" in 23.*) echo "- Nikki 1.25.0 .ipk upstream tertanam (release Nikki terbaru tidak lagi menerbitkan asset 23.05), SHA256 tar dan .ipk terpaku, terpasang offline saat boot pertama.";; 24.*) echo "- Nikki 1.27.0 + mihomo-meta 1.19.35 .ipk upstream tertanam, SHA256 tar dan .ipk terpaku, terpasang offline saat boot pertama.";; *) echo "- Nikki 1.27.0 + mihomo-meta 1.19.35 .apk tertanam dari feed resmi Nikki, SHA256 terpaku, terpasang offline saat boot pertama.";; esac; fi
  [ "$openclash" = "true" ] && echo "- OpenClash 0.48.002 tertanam format sesuai versi (.ipk upstream 23/24, .apk 25), SHA256 terpaku, core mihomo 1.19.35 terpasang di /etc/openclash/core/clash_meta saat boot pertama."
  [ "$tomato" = "true" ] && echo "- Tomato Tunnel 1.8.2 + add-on xray tertanam, SHA256 terpaku, terpasang offline saat boot pertama; autostart bawaan mati."
  [ "$adguard" = "true" ] && echo "- AdGuard Home dari feed resmi OpenWrt lewat ASU; atur port DNS/web UI-nya agar tidak bentrok dengan dnsmasq-full (53) dan LuCI (80)."
  if [ "$dzaparental" = "true" ] || [ "$panel_dzawrt" = "true" ] || [ "$jarviswrt" = "true" ]; then
    echo "- Package DzaWrt terpilih (dzaparental=$(ya_tidak "$dzaparental"), panel DzaWrt=$(ya_tidak "$panel_dzawrt"), JarvisWrt=$(ya_tidak "$jarviswrt")) diambil dari Release Builder Package OpenWrt versi yang sama, diverifikasi SHA256, tertanam dan terpasang offline saat boot pertama bila Release package-nya sudah terbit sebelum build ini; switch JarvisWrt tetap OFF."
  else
    echo "- Tidak ada package DzaWrt (dzaparental/panel/JarvisWrt semua mati): Release package tidak diunduh pada build ini."
  fi
  echo "- Release ini menggantikan image sebelumnya pada tag yang sama."
  echo
  echo "## Syarat dan langkah pasang (step by step)"
  echo
  echo "Syarat: STB HG680P (Amlogic S905X) saja, microSD kosong untuk uji, kabel LAN, PC/HP untuk membuka LuCI, cadangan konfigurasi lama."
  echo
  echo "1. Unduh image \`.img.gz\` dan \`SHA256SUMS.txt\`, cocokkan SHA256 image."
  echo "2. Tulis image ke microSD dengan balenaEtcher/Rufus."
  echo "3. Matikan STB, masukkan microSD, nyalakan. Tunggu boot pertama beberapa menit (aplikasi/package terpilih terpasang otomatis saat itu)."
  echo "4. Sambungkan kabel LAN, buka http://192.168.1.1, login user \`root\` password \`root\`."
  echo "5. Wajib langsung ganti password root di LuCI → System → Administration sebelum perangkat dipakai."
  echo "6. Cek internet/WiFi/modem sesuai pilihan build ini. Beres dan yakin, baru pertimbangkan eMMC. Gagal boot: cabut microSD, STB kembali semula."
  [ "$jarviswrt" = "true" ] && echo "7. Remote jauh JarvisWrt wajib Tailscale: pasang di STB dan HP/PC, login akun sama, pakai alamat 100.x.x.x STB. Lokal di rumah tidak wajib Tailscale."
  echo
  echo "## Kelemahan / belum teruji"
  echo
  if [ "$sumber_kernel" = "flippy" ] || [ "$kernel" != "6.12.y" ]; then echo "- Kernel $sumber_kernel cabang $kernel belum terbukti boot di HG680P asli (yang terbukti ophub 6.12.y): uji di microSD dulu, jangan langsung eMMC. Bila gagal boot, cabut microSD dan build ulang dengan ophub 6.12.y."; fi
  echo "- Build berhasil dan SHA256 cocok bukan bukti boot: boot, WiFi internal, modem, dan tethering belum teruji di STB asli untuk image ini."
  echo "- Pemasangan aplikasi/package saat boot pertama belum terbukti di hardware; lognya di /root/dzawrt-apps/install.log dan /root/dzawrt-packages/install.log."
  echo "- Nikki/OpenClash pada build ini memakai format sesuai versi $version (.ipk upstream 23/24, .apk 25); modemdata dan wwand hanya cabang 25, pada 23/24 modemdata dilewati dan manajer modem ModemManager."
  echo "- Password bawaan root/root hanya untuk login pertama, wajib diganti."
  echo
  echo "## SHA256"
  echo
  echo '```'
  cat dist/SHA256SUMS.txt
  echo '```'
} > dist/notes.md
echo "OK: $found image terkumpul di dist/"
