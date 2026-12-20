#!/usr/bin/env bash
# Kumpulkan image hasil packaging ophub ke dist/ + SHA256 + notes.
# Action ophub menulis output di luar workspace (openwrt/out di folder
# action) dan mengumumkannya lewat env PACKAGED_OUTPUTPATH.
set -euo pipefail

version="${1:-}"
kernel="${2:-}"
partition_mib="${3:-}"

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
  echo "- Image firmware STB HG680P (Amlogic S905X), OpenWrt $version, kernel ophub $kernel, partisi rootfs $partition_mib MiB."
  for f in dist/*.img.gz; do echo "- File: \`$(basename "$f")\` ($(du -h "$f" | cut -f1))"; done
  echo "- Tanggal build (UTC): $(date -u '+%Y-%m-%d %H:%M')"
  echo
  echo "## Update / isi"
  echo
  echo "- Rootfs dari ASU resmi OpenWrt (armsr/armv8), dipaketkan untuk board s905x."
  echo "- Package DzaWrt versi OpenWrt yang sama (dzaparental + LuCI, panel DzaWrt, JarvisWrt) tertanam dan terpasang offline saat boot pertama bila Release package-nya sudah terbit sebelum build ini; switch JarvisWrt tetap OFF."
  echo "- Patch wifi-on DzaWrt: AP internal aktif sendiri habis flash dengan SSID DzaWrt, aman bila radio belum terdeteksi (menunggu lewat hotplug, sekali berhasil tidak menyalakan ulang WiFi pilihan pengguna)."
  echo "- Release ini menggantikan image sebelumnya pada tag yang sama."
  echo
  echo "## Syarat dan langkah pasang"
  echo
  echo "Syarat: STB HG680P (Amlogic S905X) saja, microSD kosong untuk uji, kabel LAN, cadangan konfigurasi lama."
  echo
  echo "1. Cocokkan SHA256 image, tulis ke microSD dengan balenaEtcher/Rufus."
  echo "2. Masukkan microSD ke STB mati, nyalakan, tunggu boot pertama beberapa menit (package DzaWrt terpasang otomatis)."
  echo "3. Buka http://192.168.1.1, login user \`root\` password \`root\`, langsung ganti password root."
  echo "4. Cek internet/WiFi/modem. Beres dan yakin, baru pertimbangkan eMMC. Gagal boot: cabut microSD, STB kembali semula."
  echo "5. Remote jauh JarvisWrt wajib Tailscale: pasang di STB dan HP/PC, login akun sama, pakai alamat 100.x.x.x STB. Lokal di rumah tidak wajib Tailscale."
  echo
  echo "## Kelemahan / belum teruji"
  echo
  echo "- Build berhasil dan SHA256 cocok bukan bukti boot: boot, WiFi internal, modem, dan tethering belum teruji di STB asli untuk image ini."
  echo "- Pemasangan package saat boot pertama belum terbukti di hardware; lognya di /root/dzawrt-packages/install.log."
  echo "- Password bawaan root/root hanya untuk login pertama."
  echo
  echo "## SHA256"
  echo
  echo '```'
  cat dist/SHA256SUMS.txt
  echo '```'
} > dist/notes.md
echo "OK: $found image terkumpul di dist/"
