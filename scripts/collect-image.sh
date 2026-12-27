#!/usr/bin/env bash
# Kumpulkan image packaging ophub (env PACKAGED_OUTPUTPATH) ke dist/ + SHA256 + notes.
# Argumen ke-4: pilihan workflow untuk catatan release.
set -euo pipefail

version="${1:-}"
# Nama image/tag/notes wajib versi patch persis hasil deteksi (mis.
# 25.12.7 / 25.12.8), bukan cabang polos 25.12.
case "$version" in
  24.10.*|25.12.*) ;;
  *) echo "ERROR: versi '$version' bukan patch persis. Jalankan deteksi otomatis dulu (rootfs.tar.gz.version) lalu teruskan versi persisnya, mis. 25.12.7." >&2; exit 1 ;;
esac
kernel="${2:-}"
partition_mib="${3:-}"
pilihan="${4:-}"

# Nilai pilihan; bawaan sama dengan bawaan workflow.
wifi_internal=true; nikki=false; openclash=false; tomato=false
adguard=false; panel_dzawrt=true; jarviswrt=false
manajer_modem=wwand; sumber_kernel=ophub; optimasi_starlink=false
tinyfilemanager=true; alat_tambahan=true
sumber_rootfs=imagebuilder
for kv in $pilihan; do
  case "$kv" in
    wifi_internal=*) wifi_internal="${kv#*=}" ;;
    nikki=*) nikki="${kv#*=}" ;;
    openclash=*) openclash="${kv#*=}" ;;
    tomato=*) tomato="${kv#*=}" ;;
    adguard=*) adguard="${kv#*=}" ;;
    panel_dzawrt=*) panel_dzawrt="${kv#*=}" ;;
    jarviswrt=*) jarviswrt="${kv#*=}" ;;
    manajer_modem=*) manajer_modem="${kv#*=}" ;;
    sumber_kernel=*) sumber_kernel="${kv#*=}" ;;
    optimasi_starlink=*) optimasi_starlink="${kv#*=}" ;;
    tinyfilemanager=*) tinyfilemanager="${kv#*=}" ;;
    alat_tambahan=*) alat_tambahan="${kv#*=}" ;;
    sumber_rootfs=*) sumber_rootfs="${kv#*=}" ;;
  esac
done
centang() { [ "$1" = "true" ] && echo "x" || echo " "; }
# Judul wajib format persis: DzaWrt HG680P-OpenWrt <versi>-<sumber>
# kernel <versi-kernel> - WIFI On/Off sesuai centang wifi_internal.
# Nama file image asset ikut wifi-on/wifi-off agar jelas saat diunduh.
if [ "$wifi_internal" = "true" ]; then
  wifi_label="WIFI On"; wifi_slug="wifi-on"
else
  wifi_label="WIFI Off"; wifi_slug="wifi-off"
fi

# wwand hanya cabang 25: pilihan wwand di 24 otomatis ModemManager.
manajer_diminta="$manajer_modem"
case "$version" in
  25.*) ;;
  *) [ "$manajer_modem" = "wwand" ] && manajer_modem=modemmanager ;;
esac
if [ "$manajer_modem" = "wwand" ]; then
  manajer_nama="wwand"
else
  manajer_nama="ModemManager"
fi
if [ "$sumber_kernel" = "flippy" ]; then
  kernel_nama="Flippy"
else
  kernel_nama="ophub"
fi

aplikasi_terpilih=""
tambah_aplikasi() {
  if [ -n "$aplikasi_terpilih" ]; then
    aplikasi_terpilih="$aplikasi_terpilih, $1"
  else
    aplikasi_terpilih="$1"
  fi
}
[ "$nikki" = "true" ] && tambah_aplikasi "Nikki"
[ "$openclash" = "true" ] && tambah_aplikasi "OpenClash"
[ "$tomato" = "true" ] && tambah_aplikasi "Tomato Tunnel"
[ "$adguard" = "true" ] && tambah_aplikasi "AdGuard Home"
[ "$panel_dzawrt" = "true" ] && tambah_aplikasi "DzaWrt panel"
[ "$jarviswrt" = "true" ] && tambah_aplikasi "JarvisWrt"
[ "$optimasi_starlink" = "true" ] && tambah_aplikasi "Optimasi Starlink"
true

mkdir -p dist
rm -f dist/*.img.gz dist/*-rootfs.tar.gz dist/SHA256SUMS.txt dist/notes.md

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

# Nama file download dibedakan per sumber+cabang kernel dan WiFi
# ON/OFF agar hasil ophub/Flippy dan wifi-on/wifi-off tidak sama
# namanya sesudah diunduh. Rootfs tetap tanpa label WiFi.
cabang="${kernel%.y}"
for f in dist/*.img.gz; do
  base="$(basename "$f")"
  kver="$(printf '%s' "$base" | sed -n 's/.*[-_]k\([0-9][0-9.]*[0-9]\).*/\1/p')"
  [ -n "$kver" ] || kver="$cabang"
  tanggal="$(printf '%s' "$base" | sed -n 's/.*_\(20[0-9][0-9]\.[0-9][0-9]\.[0-9][0-9]\).*/\1/p')"
  [ -n "$tanggal" ] || tanggal="$(date -u '+%Y.%m.%d')"
  baru="dzawrt-hg680p-openwrt-${version}-${sumber_kernel}-k${kver}-${tanggal}-${wifi_slug}.img.gz"
  [ "$base" = "$baru" ] || mv -v "$f" "dist/$baru"
done
ls -lh dist
for f in dist/*.img.gz; do gzip -t "$f"; done
# Driver 8189fs: kernel 6.18 memakai 8189fs in-tree (compile
# eksternal gagal API cfg80211), kernel lain ditanam hasil compile
# noconcurrent. Keduanya postprocess sama: autoload pengganggu
# dihapus, alias SDIO dinetralkan, depmod diregenerasi, DTB 50MHz.
# WiFi menyala berarti wajib ikut; gagal = build gagal jelas.
if [ "$wifi_internal" = "true" ] && [ "${DZA_SKIP_8189:-}" != "1" ]; then
  case "$kernel" in
    6.18.*)
      echo "Postprocess driver 8189fs in-tree kernel 6.18..."
      python3 "$(dirname "$0")/inject-8189-image.py" --intree dist/*.img.gz
      ;;
    *)
      echo "Tanam driver RTL8189FS noconcurrent ke image..."
      python3 "$(dirname "$0")/inject-8189-image.py" \
        --modules "${DZA_8189_DIR:-wifi-8189}" dist/*.img.gz
      ;;
  esac
  echo "Patch DTB SDIO konservatif 50MHz..."
  python3 "$(dirname "$0")/patch-dtb-image.py" dist/*.img.gz
fi
echo "Verifikasi boot image..."
# Gerbang verifikasi boot: FAT32 wajib berisi zImage/uInitrd/DTB p212,
# uEnv/extlinux menunjuk p212 + root=UUID. Gagal = Release tidak terbit.
for f in dist/*.img.gz; do
  [ "${DZA_SKIP_VERIFY_BOOT:-}" = "1" ] && break
  tmp_img="$(mktemp --suffix=.img)"
  gzip -dc "$f" > "$tmp_img"
  python3 "$(dirname "$0")/verify-boot.py" "$tmp_img"
  rm -f "$tmp_img"
done
# Rootfs armsr/armv8 hasil build dibagikan sekalian di artifact +
# Release (permintaan pemilik repo), bernama jelas per versi.
# Sumber: $DZA_ROOTFS bila diset, selain itu ./rootfs.tar.gz di
# folder kerja (hasil build-hg680p-rootfs.py sebelum packaging).
rootfs_src="${DZA_ROOTFS:-rootfs.tar.gz}"
rootfs_name="dzawrt-hg680p-openwrt-${version}-rootfs.tar.gz"
if [ -f "$rootfs_src" ]; then
  gzip -t "$rootfs_src"
  cp -v "$rootfs_src" "dist/$rootfs_name"
elif [ -n "${DZA_ROOTFS:-}" ]; then
  echo "ERROR: rootfs '$rootfs_src' tidak ditemukan." >&2
  exit 1
else
  rootfs_name=""
fi
(cd dist && sha256sum *.img.gz ${rootfs_name:+"$rootfs_name"} > SHA256SUMS.txt)
# Versi kernel persis dari nama file image (mis. ..._k6.12.123_...),
# bila polanya tidak ketemu cukup sebut cabangnya.
kernel_versi=""
for f in dist/*.img.gz; do
  v="$(basename "$f" | sed -n 's/.*[-_]k\([0-9][0-9.]*[0-9]\).*/\1/p')"
  [ -n "$v" ] && kernel_versi="$v"
done
[ -n "$kernel_versi" ] || kernel_versi="$kernel"

# Catatan Release hanya berisi update perangkat: langsung What's
# new (judul Release workflow sudah menyebut perangkat/versi/
# kernel/WIFI On-Off, jangan diulang sebagai H1), Pembaruan dengan
# isi yang sama, pilihan centang persis, SHA256SUMS. Tanpa link
# download di badan catatan dan tanpa baris berulang.
updates_en=()
updates_id=()
tambah_update() {
  updates_en+=("$1")
  updates_id+=("$2")
}
tambah_update \
  "Updated the HG680P firmware base to OpenWrt $version with the $kernel_nama $kernel kernel ($kernel_versi) and a $partition_mib MiB rootfs partition." \
  "Memperbarui basis firmware HG680P ke OpenWrt $version dengan kernel $kernel_nama $kernel ($kernel_versi) dan partisi rootfs $partition_mib MiB."
if [ "$sumber_rootfs" = "asu" ]; then
  tambah_update \
    "Built the rootfs with the official OpenWrt ASU service after the automatic ImageBuilder attempt." \
    "Membangun rootfs dengan layanan ASU resmi OpenWrt sesudah percobaan ImageBuilder otomatis."
else
  tambah_update \
    "Built the rootfs on the builder runner with the official OpenWrt ImageBuilder, avoiding the ASU queue." \
    "Membangun rootfs di runner builder dengan ImageBuilder resmi OpenWrt, tanpa antre ASU."
fi
if [ -n "$rootfs_name" ]; then
  tambah_update \
    "Shared the armsr/armv8 rootfs archive ($rootfs_name) alongside the image for reuse and inspection." \
    "Membagikan arsip rootfs armsr/armv8 ($rootfs_name) bersama image untuk dipakai ulang dan diperiksa."
fi
tambah_update \
  "Improved first-boot reliability by installing selected packages in the background after networking and LuCI start, so package setup no longer blocks the boot sequence." \
  "Memperbaiki keandalan boot pertama dengan memasang package terpilih di latar belakang sesudah jaringan dan LuCI berjalan, sehingga pemasangan package tidak lagi menahan proses boot."
if [ "$panel_dzawrt" = "true" ] || [ "$jarviswrt" = "true" ] || [ "$optimasi_starlink" = "true" ]; then
  tambah_update \
    "Improved LuCI package registration after first-boot installation by reloading rpcd, so DzaWrt package pages are available without restarting the device." \
    "Memperbaiki pendaftaran package LuCI sesudah pemasangan boot pertama dengan memuat ulang rpcd, sehingga halaman package DzaWrt tersedia tanpa memulai ulang perangkat."
fi
if [ "$wifi_internal" = "true" ]; then
  tambah_update \
    "Added internal Wi-Fi for RTL8188FU and RTL8189FS: single-radio driver selection, direct hostapd DzaWrt access point bypassing netifd, and LuCI WiFi status." \
    "Menambahkan Wi-Fi internal RTL8188FU dan RTL8189FS: pemilih driver satu radio, access point DzaWrt hostapd langsung bypass netifd, dan status WiFi di LuCI."
else
  tambah_update \
    "Configured this image without internal Wi-Fi packages or the Wi-Fi startup patch." \
    "Mengatur image ini tanpa package Wi-Fi internal dan tanpa patch penyalaan Wi-Fi."
fi
if [ "$manajer_diminta" = "wwand" ] && [ "$manajer_modem" = "modemmanager" ]; then
  tambah_update \
    "Configured ModemManager as the single modem manager for OpenWrt $version, with automatic QMI, MBIM, and NCM detection plus USB mode-switch handling." \
    "Mengatur ModemManager sebagai satu-satunya manajer modem untuk OpenWrt $version, dengan deteksi otomatis QMI, MBIM, dan NCM serta penanganan mode-switch USB."
else
  tambah_update \
    "Configured $manajer_nama as the single modem manager, with automatic USB modem detection and mode-switch handling." \
    "Mengatur $manajer_nama sebagai satu-satunya manajer modem, dengan deteksi modem USB otomatis dan penanganan mode-switch."
fi
case "$version" in
  25.*)
    tambah_update \
      "Included modemdata for USB modem information on the OpenWrt 25 branch." \
      "Menyertakan modemdata untuk informasi modem USB pada cabang OpenWrt 25."
    ;;
esac
if [ -n "$aplikasi_terpilih" ]; then
  tambah_update \
    "Embedded the selected applications for offline first-boot installation: $aplikasi_terpilih." \
    "Menanam aplikasi terpilih untuk pemasangan offline saat boot pertama: $aplikasi_terpilih."
else
  tambah_update \
    "Built this image without optional applications." \
    "Membangun image ini tanpa aplikasi pilihan."
fi
if [ "$adguard" = "true" ]; then
  tambah_update \
    "Added an AdGuard Home DNS guard that enables local DNS forwarding after setup is complete and the service is responding." \
    "Menambahkan penjaga DNS AdGuard Home yang mengaktifkan forwarding DNS lokal sesudah pengaturan selesai dan layanannya merespons."
fi
if [ "$tinyfilemanager" = "true" ]; then
  tambah_update \
    "Updated Tiny File Manager integration so the root directory listing opens directly from the LuCI NAS menu." \
    "Memperbarui integrasi Tiny File Manager sehingga daftar direktori root langsung terbuka dari menu NAS LuCI."
fi
if [ "$alat_tambahan" = "true" ]; then
  tambah_update \
    "Included maintenance tools: htop, nano, parted, e2fsprogs, fdisk, lsblk, resize2fs, and dosfstools." \
    "Menyertakan alat perawatan: htop, nano, parted, e2fsprogs, fdisk, lsblk, resize2fs, dan dosfstools."
fi

{
  echo "## What's new"
  echo
  for update in "${updates_en[@]}"; do echo "- $update"; done
  echo
  echo "## Pembaruan"
  echo
  for update in "${updates_id[@]}"; do echo "- $update"; done
  echo
  echo "## Pilihan centang"
  echo
  echo "- [$(centang "$wifi_internal")] WiFi internal (\`wifi_internal=$wifi_internal\`)"
  echo "- [$(centang "$nikki")] Nikki (\`nikki=$nikki\`)"
  echo "- [$(centang "$openclash")] OpenClash (\`openclash=$openclash\`)"
  echo "- [$(centang "$tomato")] Tomato Tunnel (\`tomato=$tomato\`)"
  echo "- [$(centang "$adguard")] AdGuard Home (\`adguard=$adguard\`)"
  echo "- [$(centang "$panel_dzawrt")] Panel DzaWrt (\`panel_dzawrt=$panel_dzawrt\`)"
  echo "- [$(centang "$jarviswrt")] JarvisWrt (\`jarviswrt=$jarviswrt\`)"
  echo "- [$(centang "$optimasi_starlink")] Optimasi Starlink (\`optimasi_starlink=$optimasi_starlink\`)"
  echo "- [$(centang "$tinyfilemanager")] Tiny File Manager (\`tinyfilemanager=$tinyfilemanager\`)"
  echo "- [$(centang "$alat_tambahan")] Alat tambahan (\`alat_tambahan=$alat_tambahan\`)"
  echo "- Sumber rootfs dipakai: \`sumber_rootfs=$sumber_rootfs\`"
  echo "- Sumber kernel: \`sumber_kernel=$sumber_kernel\`"
  echo "- Cabang kernel: \`kernel=$kernel\`"
  echo "- Partisi rootfs: \`partition_mib=$partition_mib\`"
  if [ "$manajer_diminta" != "$manajer_modem" ]; then
    echo "- Manajer modem: \`manajer_modem=$manajer_diminta\`; efektif: \`$manajer_modem\`"
  else
    echo "- Manajer modem: \`manajer_modem=$manajer_modem\`"
  fi
  echo
  echo "## First boot"
  echo
  echo "- Wait about 1-2 minutes after first power-on: services prepare themselves and DHCP becomes ready. If Windows shows Unidentified network, wait a moment or toggle Ethernet off/on once to request an address again."
  echo
  echo "## Boot pertama"
  echo
  echo "- Tunggu sekitar 1-2 menit sesudah pertama dinyalakan: layanan menyiapkan diri dan DHCP menjadi siap. Kalau Windows menampilkan Unidentified network, tunggu sebentar atau matikan-nyalakan Ethernet sekali untuk meminta alamat lagi."
  echo
  echo "## SHA256SUMS"
  echo
  sed 's/^/    /' dist/SHA256SUMS.txt
} > dist/notes.md
echo "OK: $found image terkumpul di dist/"
