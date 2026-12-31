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
wifi_internal=true; dzatunnel=false; nikki=false; openclash=false; tomato=false
adguard=false; panel_dzawrt=true; jarviswrt=false
manajer_modem=wwand; sumber_kernel=ophub; optimasi_starlink=false
tinyfilemanager=true; alat_tambahan=true; microsd_only=false
sumber_rootfs=imagebuilder
for kv in $pilihan; do
  case "$kv" in
    wifi_internal=*) wifi_internal="${kv#*=}" ;;
    dzatunnel=*) dzatunnel="${kv#*=}" ;;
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
    microsd_only=*) microsd_only="${kv#*=}" ;;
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
[ "$dzatunnel" = "true" ] && tambah_aplikasi "DzaTunnel"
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
  emmc_slug=""; [ "$microsd_only" = "true" ] && emmc_slug="-microsd-only"
  baru="dzawrt-hg680p-openwrt-${version}-${sumber_kernel}-k${kver}-${tanggal}-${wifi_slug}-${manajer_modem}${emmc_slug}.img.gz"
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
if [ "$microsd_only" = "true" ]; then
  echo "microSD Only: boot hanya dari microSD..."
  python3 "$(dirname "$0")/microsd-only-image.py" dist/*.img.gz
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
# Inti OpenWrt saja.
tambah_update \
  "OpenWrt $version, $kernel_nama kernel $kernel ($kernel_versi), rootfs $partition_mib MiB." \
  "OpenWrt $version, kernel $kernel_nama $kernel ($kernel_versi), rootfs $partition_mib MiB."
# Versi aplikasi terpaku di katalog builder.
versi_app() { grep -o "$1" "$(dirname "$0")/inject-apps.py" | head -1; }
[ "$tomato" = "true" ] && tambah_update \
  "Tomato Tunnel $(versi_app 'luci-app-tomato-tunnel_[0-9.]*' | sed 's/.*_//')." \
  "Tomato Tunnel versi $(versi_app 'luci-app-tomato-tunnel_[0-9.]*' | sed 's/.*_//')."
[ "$openclash" = "true" ] && tambah_update \
  "OpenClash $(versi_app 'luci-app-openclash-[0-9.]*' | sed 's/.*-//'), mihomo core $(versi_app 'mihomo-linux-arm64-v[0-9.]*' | sed 's/.*-v//')." \
  "OpenClash $(versi_app 'luci-app-openclash-[0-9.]*' | sed 's/.*-//'), core mihomo $(versi_app 'mihomo-linux-arm64-v[0-9.]*' | sed 's/.*-v//')."
[ "$nikki" = "true" ] && tambah_update \
  "Nikki $(versi_app 'luci-app-nikki-[0-9.]*' | sed 's/.*-//')." \
  "Nikki versi $(versi_app 'luci-app-nikki-[0-9.]*' | sed 's/.*-//')."
# DzaTunnel + mihomo-meta: versi persis dari file tertanam di
# rootfs (root/dzawrt-apps/), cadangan env untuk uji.
if [ "$dzatunnel" = "true" ]; then
  dz_ver="${DZATUNNEL_VERSION:-}"; mh_ver="${MIHOMO_META_VERSION:-}"
  if [ -f "$rootfs_src" ]; then
    daftar="$(tar -tzf "$rootfs_src" 2>/dev/null || true)"
    [ -n "$dz_ver" ] || dz_ver="$(printf '%s\n' "$daftar" | sed -n 's|.*dzatunnel[-_]\([0-9][0-9.]*-r[0-9]*\).*|\1|p' | head -1)"
    [ -n "$mh_ver" ] || mh_ver="$(printf '%s\n' "$daftar" | sed -n 's|.*mihomo-meta[-_]\([0-9][0-9.]*-r[0-9]*\).*|\1|p' | head -1)"
  fi
  tambah_update \
    "DzaTunnel ${dz_ver:-latest}, mihomo-meta ${mh_ver:-latest} (DzaWrt feed)." \
    "DzaTunnel ${dz_ver:-terbaru}, mihomo-meta ${mh_ver:-terbaru} (feed DzaWrt)."
fi
tambah_update \
  "Amlogic Service $(versi_app 'luci-app-amlogic-[0-9.]*' | sed 's/.*-//') (install eMMC, model HG680P)." \
  "Amlogic Service $(versi_app 'luci-app-amlogic-[0-9.]*' | sed 's/.*-//') (pasang eMMC, model HG680P)."
if [ "$jarviswrt" = "true" ]; then
  tambah_update \
    "JarvisWrt is included: phone users get the Android app at https://github.com/Wongkeren/DzaWrt-Build-Android-Universal/releases" \
    "JarvisWrt terpasang: pengguna HP ambil aplikasi Android-nya di https://github.com/Wongkeren/DzaWrt-Build-Android-Universal/releases"
fi
if [ "$microsd_only" = "true" ]; then
  tambah_update \
    "microSD Only build for damaged/bootlooping eMMC: boots only from microSD, eMMC ignored." \
    "Build microSD Only khusus eMMC rusak/bootloop: boot hanya dari microSD, eMMC diabaikan."
fi
tambah_update \
  "Modem manager: $manajer_nama." \
  "Manajer modem: $manajer_nama."
if [ "$manajer_modem" = "wwand" ]; then
  tambah_update \
    "wwand note: after first boot, reboot once so the wwand protocol appears in LuCI Interfaces." \
    "Catatan wwand: sesudah boot pertama, reboot sekali agar protokol wwand muncul di LuCI Interfaces."
fi
# Patch publik terbaru: hash + subjek commit HEAD builder.
if git rev-parse --git-dir >/dev/null 2>&1; then
  patch_publik="$(git rev-parse --short=7 HEAD)"
  subjek_publik="$(git log -1 --pretty=%s)"
  tambah_update \
    "Latest public patch $patch_publik: $subjek_publik." \
    "Patch publik terbaru $patch_publik: $subjek_publik."
fi
# Patch privat terbaru: hash commit DzaWrt-Private diteruskan
# workflow (DZAWRT_PRIVATE_PATCH), penjelasan update terakhir dari
# changelog di dalam bundle privat (baris "en: "/"id: ").
if [ -n "${DZAWRT_PRIVATE_PATCH:-}" ]; then
  privat_en=""; privat_id=""
  if [ -f dzawrt-private-changelog.txt ]; then
    privat_en="$(sed -n 's/^en: //p' dzawrt-private-changelog.txt | head -1)"
    privat_id="$(sed -n 's/^id: //p' dzawrt-private-changelog.txt | head -1)"
  fi
  [ -n "$privat_en" ] || privat_en="private DzaWrt components updated"
  [ -n "$privat_id" ] || privat_id="komponen privat DzaWrt diperbarui"
  tambah_update \
    "Latest private patch $DZAWRT_PRIVATE_PATCH: $privat_en." \
    "Patch privat terbaru $DZAWRT_PRIVATE_PATCH: $privat_id."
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
  echo "## What's Changed"
  echo
  echo "- Core: OpenWrt $version, $kernel_nama kernel $kernel_versi, modem manager $manajer_nama."
  [ -n "$aplikasi_terpilih" ] && echo "- Bundled apps: $aplikasi_terpilih."
  echo
  echo "## Bug & Fix"
  echo
  echo "- Latest fixes are listed in What's new / Pembaruan above (public and private patch lines)."
  echo
  echo "## Pilihan centang"
  echo
  echo "- [$(centang "$wifi_internal")] WiFi internal (\`wifi_internal=$wifi_internal\`)"
  echo "- [$(centang "$dzatunnel")] DzaTunnel (\`dzatunnel=$dzatunnel\`)"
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
