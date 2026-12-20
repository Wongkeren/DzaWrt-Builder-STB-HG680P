# DzaWrt Builder STB HG680P

Repo khusus **Muse × Farid** untuk membangun firmware OpenWrt STB **HG680P (Amlogic S905X)** langsung di GitHub Actions milik Farid (Wongkeren), supaya mesin dan ruang Muse tidak terbebani file build besar.

## Tujuan
Satu klik build menghasilkan image `.img.gz` + `SHA256SUMS.txt` siap diuji flash, tanpa build lokal di PC/HP.

## Cara kerja
1. Rootfs OpenWrt **armsr/armv8** diminta dari ASU resmi OpenWrt (`scripts/build-hg680p-rootfs.py`), paket dasar DzaWrt termasuk `dnsmasq-full`, `coreutils-base64`, `coreutils-timeout`.
2. Rootfs dipaketkan untuk board HG680P `s905x` dengan kernel ophub pilihan.
3. Image diverifikasi gzip, dihitung SHA256, diterbitkan ke Release `latest-hg680p`. Build sukses berikutnya mengganti release lama; sisakan terbaru saja.

## Pilihan build
- OpenWrt: 25.12.6 (bawaan), 24.10.8, 23.05.6
- Partisi rootfs: 1024/1536/2048/3072/4096 MiB
- Kernel ophub: 6.12.y (bawaan), 6.6.y, 6.1.y
- IP LAN bawaan 192.168.1.1, hostname Dza-Wrt, zona Asia/Jakarta

## Cara pakai
Tab **Actions** → **Builder STB HG680P** → **Run workflow** → tunggu hijau → download di **Releases** (`latest-hg680p`) atau artifact run.

## Catatan jujur
- Sukses build GitHub bukan bukti boot. WiFi internal, modem/wwand, dan tethering tetap wajib diuji Farid di STB asli sebelum disebut jalan.
- Rootfs saja bukan image flash; yang diflash hanya `.img.gz` hasil packaging.
- Jangan simpan token/password di repo ini.
