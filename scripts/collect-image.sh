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
  esac
done
ya_tidak() { [ "$1" = "true" ] && echo "ya" || echo "tidak"; }
aplikasi=""
[ "$nikki" = "true" ] && aplikasi="$aplikasi Nikki"
[ "$openclash" = "true" ] && aplikasi="$aplikasi OpenClash"
[ "$tomato" = "true" ] && aplikasi="$aplikasi Tomato"
[ "$adguard" = "true" ] && aplikasi="$aplikasi AdGuard-Home"
[ "$panel_dzawrt" = "true" ] && aplikasi="$aplikasi panel-DzaWrt"
[ "$jarviswrt" = "true" ] && aplikasi="$aplikasi JarvisWrt"
[ "$optimasi_starlink" = "true" ] && aplikasi="$aplikasi Optimasi-Starlink"
[ "$tinyfilemanager" = "true" ] && aplikasi="$aplikasi Tiny-File-Manager"
[ "$alat_tambahan" = "true" ] && aplikasi="$aplikasi Alat-tambahan"
[ -n "$aplikasi" ] || aplikasi=" (tidak ada)"
case "$version" in
  25.*) modemdata="ya (selalu ikut, .apk cabang 25)" ;;
  *) modemdata="tidak (hanya .apk cabang 25, dilewati di $version)" ;;
esac
# wwand hanya cabang 25: pilihan wwand di 24 otomatis ModemManager.
manajer_diminta="$manajer_modem"
case "$version" in
  25.*) ;;
  *) [ "$manajer_modem" = "wwand" ] && manajer_modem=modemmanager ;;
esac
if [ "$manajer_modem" = "wwand" ]; then
  manajer_teks="wwand (tertanam, terpasang offline saat boot pertama, auto-fix USB path dan usb-mode cleaner aktif sendiri)"
elif [ "$manajer_diminta" = "wwand" ]; then
  manajer_teks="ModemManager (otomatis beralih dari pilihan wwand karena wwand hanya cabang 25 dan OpenWrt $version memakai ModemManager; package resmi ASU, auto-fix deteksi QMI/MBIM/NCM dan usb-mode cleaner aktif sendiri; PPP hanya cadangan terakhir)"
else
  manajer_teks="ModemManager (package resmi ASU, auto-fix deteksi QMI/MBIM/NCM dan usb-mode cleaner aktif sendiri; PPP hanya cadangan terakhir)"
fi


# Karakter kernel untuk catatan Release (ophub maupun Flippy).
if [ "$sumber_kernel" = "flippy" ]; then
  kernel_nama="Flippy"
  kernel_tag="kernel_flippy"
  kernel_karakter="seri kernel Flippy, yaitu rangkaian patch dan konfigurasi kernel yang berbeda dari seri stable ophub (berasal dari ekosistem kernel TV box Amlogic), dikemas upstream pada Release ophub/kernel tag kernel_flippy. Karena patch dan konfigurasinya beda, dukungan driver/perangkat dan perilaku boot-nya bisa berbeda dari ophub walaupun cabang versinya sama; tidak ada klaim lebih cepat atau lebih stabil sebelum terbukti di perangkat asli."
  kernel_beda="Beda dengan ophub: ophub adalah seri stable bawaan builder ini dan jalur yang selama ini dipakai DzaWrt di HG680P; Flippy adalah jalur alternatif berdampingan untuk dicoba/dibandingkan, bukan pengganti bawaan."
else
  kernel_nama="ophub"
  kernel_tag="kernel_stable"
  kernel_karakter="seri kernel stable ophub, yaitu rangkaian patch dan konfigurasi kernel ophub untuk TV box Amlogic (board s905x), dikemas upstream pada Release ophub/kernel tag kernel_stable. Ini sumber bawaan builder dan jalur yang selama ini dipakai DzaWrt di HG680P."
  kernel_beda="Beda dengan Flippy: Flippy adalah seri kernel alternatif dengan rangkaian patch dan konfigurasi yang berbeda dari ophub stable, jadi dukungan driver/perangkat dan perilaku boot-nya bisa berbeda walaupun cabang versinya sama; Flippy 6.12.y terbukti boot di HG680P asli 2026-12-21."
fi
case "$kernel" in
  6.18.y) cabang_karakter="cabang paling baru yang tersedia di kedua sumber; fitur dan driver paling mutakhir, tetapi paling sedikit teruji di HG680P" ;;
  6.12.y) cabang_karakter="cabang bawaan builder; pada sumber ophub cabang inilah yang terbukti boot di HG680P asli" ;;
  6.6.y|6.1.y) cabang_karakter="cabang LTS yang lebih lama dari bawaan; lebih matang di umurnya, tetapi fitur dan driver lebih tua dari 6.12.y" ;;
  5.15.y|5.10.y|5.4.y) cabang_karakter="cabang lama/legacy; hanya untuk kebutuhan kompatibilitas khusus, fitur dan driver jauh lebih tua dari bawaan" ;;
  *) cabang_karakter="cabang di luar daftar bawaan builder" ;;
esac
if [ "$kernel" = "6.12.y" ]; then
  boot_status="TERBUKTI boot di HG680P asli: ophub 6.12.y kombinasi bawaan terbukti menyala sampai LuCI, dan Flippy 6.12.123 terbukti boot dari microSD sampai LuCI pada 2026-12-21 (boot pertama perlu ditunggu beberapa menit). Image hasil build ini sendiri tetap wajib diuji microSD dulu sebelum eMMC, karena isi pilihannya bisa berbeda."
else
  boot_status="BELUM TERBUKTI boot di HG680P asli (yang terbukti ophub 6.12.y dan Flippy 6.12.y, Flippy terbukti 2026-12-21). Uji image ini di microSD dulu, jangan langsung eMMC; bila gagal boot, cabut microSD dan build ulang dengan cabang 6.12.y."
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

# Nama file download dibedakan per sumber+cabang kernel agar hasil
# ophub dan Flippy tidak sama namanya sesudah diunduh.
cabang="${kernel%.y}"
for f in dist/*.img.gz; do
  base="$(basename "$f")"
  kver="$(printf '%s' "$base" | sed -n 's/.*[-_]k\([0-9][0-9.]*[0-9]\).*/\1/p')"
  [ -n "$kver" ] || kver="$cabang"
  tanggal="$(printf '%s' "$base" | sed -n 's/.*_\(20[0-9][0-9]\.[0-9][0-9]\.[0-9][0-9]\).*/\1/p')"
  [ -n "$tanggal" ] || tanggal="$(date -u '+%Y.%m.%d')"
  baru="dzawrt-hg680p-openwrt-${version}-${sumber_kernel}-k${kver}-${tanggal}.img.gz"
  [ "$base" = "$baru" ] || mv -v "$f" "dist/$baru"
done
ls -lh dist
for f in dist/*.img.gz; do gzip -t "$f"; done
# Driver 8189es/fs ditanam ke partisi rootfs image; WiFi menyala
# berarti wajib ikut, folder compile tidak ada = build gagal jelas.
if [ "$wifi_internal" = "true" ] && [ "${DZA_SKIP_8189:-}" != "1" ]; then
  python3 "$(dirname "$0")/inject-8189-image.py" \
    --modules "${DZA_8189_DIR:-wifi-8189}" dist/*.img.gz
fi
# Gerbang verifikasi boot: FAT32 wajib berisi zImage/uInitrd/DTB p212,
# uEnv/extlinux menunjuk p212 + root=UUID. Gagal = Release tidak terbit.
for f in dist/*.img.gz; do
  [ "${DZA_SKIP_VERIFY_BOOT:-}" = "1" ] && break
  tmp_img="$(mktemp --suffix=.img)"
  gzip -dc "$f" > "$tmp_img"
  python3 "$(dirname "$0")/verify-boot.py" "$tmp_img"
  rm -f "$tmp_img"
done
(cd dist && sha256sum *.img.gz > SHA256SUMS.txt)
# Versi kernel persis dari nama file image (mis. ..._k6.12.123_...),
# bila polanya tidak ketemu cukup sebut cabangnya.
kernel_versi=""
for f in dist/*.img.gz; do
  v="$(basename "$f" | sed -n 's/.*[-_]k\([0-9][0-9.]*[0-9]\).*/\1/p')"
  [ -n "$v" ] && kernel_versi="$v"
done
[ -n "$kernel_versi" ] || kernel_versi="$kernel (versi persis lihat nama file image dan log Cek kernel upstream)"
{
  echo "Download: https://github.com/${GITHUB_REPOSITORY:-Wongkeren/DzaWrt-Builder-STB-HG680P}/releases/tag/hg680p-openwrt-$version-$sumber_kernel-${kernel%.y}"
  echo
  echo "## Hasil build"
  echo
  echo "- Image firmware STB HG680P (Amlogic S905X), OpenWrt $version, kernel $sumber_kernel $kernel, partisi rootfs $partition_mib MiB."
  echo "- Versi OpenWrt persis hasil deteksi otomatis saat Run: $version (patch stabil terbaru resmi OpenWrt, sama seperti firmware-selector.openwrt.org; dropdown workflow statis menyebut patch terbaru saat file workflow ditulis, build ini memakai hasil deteksi $version). Tag Release dan nama file image menyebut $version."
  for f in dist/*.img.gz; do echo "- File: \`$(basename "$f")\` ($(du -h "$f" | cut -f1))"; done
  echo "- Tanggal build (UTC): $(date -u '+%Y-%m-%d %H:%M')"
  echo "- Pilihan workflow build ini: sumber_kernel=$sumber_kernel wifi_internal=$wifi_internal nikki=$nikki openclash=$openclash tomato=$tomato adguard=$adguard panel_dzawrt=$panel_dzawrt jarviswrt=$jarviswrt optimasi_starlink=$optimasi_starlink tinyfilemanager=$tinyfilemanager alat_tambahan=$alat_tambahan manajer_modem=$manajer_modem"
  echo
  echo "## Isi build terpilih"
  echo
  echo "- Versi OpenWrt: $version; sumber kernel: $sumber_kernel; cabang kernel: $kernel; partisi rootfs: $partition_mib MiB."
  echo "- WiFi internal: $(ya_tidak "$wifi_internal")$([ "$wifi_internal" = "true" ] && echo ' (AP DzaWrt aktif sendiri habis flash)' || echo ' (tanpa package WiFi dan tanpa patch wifi-on)')."
  echo "- Aplikasi terpilih:$aplikasi."
  echo "- Manajer modem: $manajer_teks. Hanya satu manajer modem, tidak pernah dua-duanya."
  echo "- Modem 4G/5G USB: modeswitch, QMI/MBIM/NCM/Huawei-NCM/CDC-Ether/RNDIS/subset/EEM/Sierra/HSO, serial/ACM, uqmi/umbim, luci-proto-qmi/mbim/ncm, MHI PCIe tertanam. Adapter mandiri LAN-to-LAN: colok lewat adapter USB-LAN, tether_eth1 DHCP metric 20 zona wan; tethering HP USB tether_usb0 DHCP. Driver akhir mengikuti kernel terpilih; belum teruji di semua modem/adapter asli."
  echo "- modemdata: $modemdata."
  echo "- Login pertama LuCI http://192.168.1.1 user \`root\` password \`root\` — wajib langsung ganti password root."
  echo
  echo
  echo "## Kernel build ini: $kernel_nama cabang $kernel"
  echo
  echo "- Sumber kernel terpilih: $kernel_nama (Release ophub/kernel, tag $kernel_tag). Cabang terpilih: $kernel. Versi kernel persis pada image: $kernel_versi. Nama file dan SHA256 kernel upstream tercatat di log build langkah Cek kernel upstream."
  echo "- Karakter $kernel_nama: $kernel_karakter"
  echo "- $kernel_beda"
  echo "- Karakter cabang $kernel: $cabang_karakter."
  echo "- Status boot: $boot_status"
  echo "- Nama kernel: akhiran pada uname -r (mis. -ophub) adalah versi kernel upstream sebenarnya dan terikat ke folder modul serta vermagic, jadi tidak diganti menjadi -dzawrt agar modul WiFi/modem dan sysupgrade tetap aman. Branding DzaWrt tampil pada nama file image, hostname Dza-Wrt, banner, SSID AP, panel, dan catatan Release ini."
  echo "- Rencana kernel berbeda: build ulang dengan sumber/cabang kernel lain menghasilkan image terpisah dengan rootfs dan pilihan aplikasi yang sama persis, jadi perbandingannya murni kernel. Catatan Release build berikutnya akan menguraikan kernel barunya dengan cara yang sama. Tiap run menerbitkan Release baru bertag unik per sumber+cabang kernel (hg680p-$sumber_kernel-${kernel%.y}-tanggal-run): build berikutnya tidak menghapus atau menimpa Release ini. Jadi image ophub, Flippy, cabang lain, dan hasil lama bisa tersimpan berdampingan untuk dibandingkan."
  echo
  echo "## Update / isi"
  echo
  if [ "$sumber_kernel" = "flippy" ]; then
    echo "- Kernel seri Flippy (Release ophub/kernel tag kernel_flippy) cabang $kernel; nama file dan SHA256 kernel upstream tercatat di log build langkah Cek kernel upstream."
  else
    echo "- Kernel ophub stable (Release ophub/kernel tag kernel_stable) cabang $kernel; nama file dan SHA256 kernel upstream tercatat di log build langkah Cek kernel upstream."
  fi
  echo "- Rootfs dari ASU resmi OpenWrt (armsr/armv8), dipaketkan untuk board s905x, hostname Dza-Wrt, zona waktu Asia/Jakarta, dnsmasq-full, tethering USB."
  [ "$wifi_internal" = "true" ] && echo "- Patch wifi-on DzaWrt: AP internal aktif sendiri habis flash dengan SSID DzaWrt, aman bila radio belum terdeteksi (menunggu lewat hotplug, sekali berhasil tidak menyalakan ulang WiFi pilihan pengguna). Autoload etc/modules.d berurutan: 10-cfg80211 (rfkill/cfg80211/mac80211), 20-usb-wifi (rtl8xxxu, RTL8188FU, modul bawaan kernel), 30-sdio-wifi (8189es/8189fs, RTL8189ES/FS). Tanpa entri modules.d phy RTL8188FU tidak muncul dan menu Wireless LuCI hilang (terbukti Flippy 2026-12-21, sudah diperbaiki; hasil sesudah perbaikan belum teruji hardware). Modul 8189es/8189fs tidak ada di tarball kernel ophub/Flippy, jadi builder meng-compile-nya dari source publik GPL-2.0 jwrdegoede/rtl8189ES_linux (commit terpaku) mengikuti header kernel $sumber_kernel $kernel terpilih, vermagic diverifikasi sama persis dengan modul bawaan kernel itu, lalu ditanam ke partisi rootfs image; hanya chip yang benar-benar ada yang bind lewat ID SDIO-nya. Compile terbukti di sandbox untuk ophub dan Flippy cabang 6.12; cabang lain di-compile cara yang sama saat build dan build gagal jelas bila compile gagal, tetapi belum terbukti compile maupun hardware. Varian RTL8189ES/FS belum teruji di STB asli: uji microSD dulu, cek menu Network > Wireless dan SSID DzaWrt."
  echo "- Package aplikasi/utilitas disamakan dengan builder NanoPi R5S (paritas): tethering iPhone, tar/wget-ssl/picocom, bash/yq, ppp/pppoe, zoneinfo-asia dan aplikasi pilihan yang sama tertanam; yang berbeda hanya package sistem/perangkat Amlogic S905X dan kernel ophub/Flippy. Tiny File Manager + PHP dan alat tambahan (htop/nano/parted/e2fsprogs/fdisk/lsblk/resize2fs/dosfstools) adalah pilihan centang: tidak dicentang berarti tidak masuk rootfs, image lebih ringan. https-dns-proxy tidak disertakan."
  if [ "$tinyfilemanager" = "true" ]; then echo "- Tiny File Manager tertanam (menu NAS > Tiny File Manager). Auth Tiny File Manager mati bawaan (use_auth=0) sejak boot pertama, tanpa login admin/admin terpisah; menu LuCI tetap di balik login LuCI, tetapi akses langsung /tinyfilemanager/ dari LAN ikut terbuka tanpa login, jadi jangan buka port web router ke WAN. Daftar file root langsung tampil habis flash (root_path langsung '/.', scandir tanpa gerbang is_readable, stat baris file cast aman, cache translasi, php.ini memory_limit 16M + session.save_path /tmp + log error PHP /tmp/php-error.log)."; else echo "- Tiny File Manager tidak dipilih: PHP dan file TinyFM tidak masuk rootfs build ini."; fi
  if [ "$nikki" = "true" ]; then case "$version" in 24.*) echo "- Nikki 1.27.0 + mihomo-meta 1.19.35 .ipk upstream tertanam, SHA256 tar dan .ipk terpaku, terpasang offline saat boot pertama.";; *) echo "- Nikki 1.27.0 + mihomo-meta 1.19.35 .apk tertanam dari feed resmi Nikki, SHA256 terpaku, terpasang offline saat boot pertama.";; esac; fi
  [ "$openclash" = "true" ] && echo "- OpenClash 0.48.002 tertanam format sesuai versi (24 .ipk upstream, 25 .apk), SHA256 terpaku, core mihomo 1.19.35 terpasang di /etc/openclash/core/clash_meta saat boot pertama."
  [ "$tomato" = "true" ] && echo "- Tomato Tunnel 1.8.2 + tambahan xray tertanam, SHA256 terpaku, terpasang offline saat boot pertama; autostart bawaan mati."
  if [ "$adguard" = "true" ]; then case "$version" in 24.*) echo "- AdGuard Home: inti adguardhome dari feed resmi OpenWrt lewat ASU + LuCI AdGuard Home 24 buatan DzaWrt 1.0.2-r1 tertanam vendor, terpasang offline saat boot pertama (feed resmi 24 tidak menyediakan LuCI-nya); atur port DNS AdGuard Home ke 5353 dan port web UI-nya agar tidak bentrok dengan dnsmasq-full (53) dan LuCI (80); selama wizard belum selesai dnsmasq tetap memakai upstream WAN, forwarding ke 127.0.0.1#5353 hanya dipasang guard DzaWrt sesudah wizard selesai dan AdGuard Home menjawab, dan dilepas bersih bila AdGuard Home mati/dihapus.";; *) echo "- AdGuard Home dari feed resmi OpenWrt lewat ASU (inti + luci-app-adguardhome resmi cabang 25); atur port DNS AdGuard Home ke 5353 dan port web UI-nya agar tidak bentrok dengan dnsmasq-full (53) dan LuCI (80); selama wizard belum selesai dnsmasq tetap memakai upstream WAN, forwarding ke 127.0.0.1#5353 hanya dipasang guard DzaWrt sesudah wizard selesai dan AdGuard Home menjawab, dan dilepas bersih bila AdGuard Home mati/dihapus.";; esac; fi
  if [ "$panel_dzawrt" = "true" ] || [ "$jarviswrt" = "true" ] || [ "$optimasi_starlink" = "true" ]; then
    echo "- Package DzaWrt terpilih (panel DzaWrt=$(ya_tidak "$panel_dzawrt"), JarvisWrt=$(ya_tidak "$jarviswrt"), Optimasi Starlink=$(ya_tidak "$optimasi_starlink")) diambil dari Release Builder Package OpenWrt versi yang sama, diverifikasi SHA256, wajib tertanam dan terpasang offline saat boot pertama; gagal unduh menggagalkan build, image tanpa package terpilih tidak diterbitkan; saklar JarvisWrt tetap OFF."
  else
    echo "- Tidak ada package DzaWrt (panel/JarvisWrt/Optimasi Starlink semua mati): Release package tidak diunduh pada build ini."
  fi
  echo "- Tiap run menerbitkan Release baru bertag unik; Release lama tetap tersimpan di GitHub; builder tidak pernah menghapus atau menimpa hasil apa pun, penghapusan hanya manual oleh pemilik repo."
  echo
  echo "## Syarat dan langkah pasang (langkah demi langkah)"
  echo
  echo "Syarat: STB HG680P (Amlogic S905X) saja, microSD kosong untuk uji, kabel LAN, PC/HP untuk membuka LuCI, cadangan konfigurasi lama."
  echo
  echo "1. Unduh image \`.img.gz\` dan \`SHA256SUMS.txt\`, cocokkan SHA256 image."
  echo "2. Tulis image ke microSD dengan balenaEtcher/Rufus."
  echo "3. Matikan STB, masukkan microSD, nyalakan. Tunggu boot pertama beberapa menit (aplikasi/package terpilih terpasang otomatis saat itu)."
  echo "4. Sambungkan kabel LAN, buka http://192.168.1.1, login user \`root\` password \`root\`."
  echo "5. Wajib langsung ganti password root di LuCI → System → Administration sebelum perangkat dipakai."
  echo "6. Cek internet/WiFi/modem sesuai pilihan build ini. Beres dan yakin, baru pertimbangkan eMMC. Gagal boot: cabut microSD, STB kembali semula."
  [ "$jarviswrt" = "true" ] && echo "7. Remote jauh JarvisWrt: package Tailscale sudah terpasang otomatis di STB (saklar JarvisWrt tetap OFF); jalankan tailscale up di STB dan login akun sama di HP/PC, pakai alamat 100.x.x.x STB. Lokal di rumah tidak wajib Tailscale."
  echo
  echo "## Kelemahan / belum teruji"
  echo
  if [ "$kernel" != "6.12.y" ]; then echo "- Kernel $sumber_kernel cabang $kernel belum terbukti boot di HG680P asli (yang terbukti ophub 6.12.y dan Flippy 6.12.y): uji di microSD dulu, jangan langsung eMMC. Bila gagal boot, cabut microSD dan build ulang dengan cabang 6.12.y."; fi
  echo "- Build berhasil dan SHA256 cocok bukan bukti boot: boot, WiFi internal, modem, dan tethering belum teruji di STB asli untuk image ini."
  [ "$wifi_internal" = "true" ] && echo "- WiFi varian RTL8189ES/FS: driver hasil compile builder mengikuti kernel terpilih (vermagic sama persis, autoload 30-sdio-wifi), tetapi belum teruji di STB varian RTL8189ES/FS asli, termasuk radio, AP, dan stabilitasnya. Uji microSD dulu; bila menu Wireless tidak muncul, laporkan sumber+cabang kernel dan logread/dmesg bagian 8189."
  echo "- Pemasangan aplikasi/package saat boot pertama: package DzaWrt dipasang satu-satu, diverifikasi, lalu backend rpcd di-chmod executable dan rpcd di-reload agar objek ubus package LuCI (mis. Optimasi Starlink) terdaftar (perbaikan RPCError Object not found); gagal pasang dicoba lagi boot berikutnya. Hasil sesudah perbaikan belum teruji hardware; lognya di /root/dzawrt-apps/install.log dan /root/dzawrt-packages/install.log."
  echo "- Nikki/OpenClash pada build ini memakai format sesuai versi $version (24 .ipk upstream, 25 .apk); modemdata dan wwand hanya cabang 25, pada 24 modemdata dilewati dan manajer modem ModemManager (pilihan wwand di 24 otomatis beralih ke ModemManager)."
  echo "- Password bawaan root/root hanya untuk login pertama, wajib diganti."
  echo
  echo "## SHA256"
  echo
  echo '```'
  cat dist/SHA256SUMS.txt
  echo '```'
} > dist/notes.md
echo "OK: $found image terkumpul di dist/"
