# DzaWrt Builder STB HG680P

Builder firmware OpenWrt profesional untuk STB **HG680P (Amlogic S905X)**, dikembangkan dan dikelola secara mandiri oleh **DzaWrt** — spesialis OpenWrt untuk STB Amlogic, modem USB, dan jaringan rumahan.

Build berjalan sepenuhnya di GitHub Actions. Satu kali klik menghasilkan image firmware siap uji flash, lengkap dengan checksum, tanpa perlu build lokal.

## Keahlian

- Firmware OpenWrt untuk STB Amlogic S905X (HG680P)
- Rootfs armsr/armv8 dari ASU resmi OpenWrt
- Packaging image ophub untuk board `s905x`
- Konfigurasi siap pakai: dnsmasq-full, tethering USB, modem, panel DzaWrt
- Otomasi build dan rilis yang rapi dan dapat diulang

## Fitur

- Pilihan versi OpenWrt: **25.12.6** (bawaan), 24.10.8, 23.05.6
- Pilihan ukuran partisi rootfs: 1024 / 1536 / 2048 / 3072 / 4096 MiB
- Pilihan kernel ophub: 6.12.y (bawaan), 6.6.y, 6.1.y
- IP LAN bawaan `192.168.1.1`, hostname `Dza-Wrt`, zona waktu Asia/Jakarta
- Login LuCI pertama: user `root`, password `root`
- Hasil berupa image `.img.gz` terverifikasi gzip beserta `SHA256SUMS.txt`
- Terhubung ke **Builder Package OpenWrt**: package DzaWrt terbaru per versi yang sama (dzaparental, panel DzaWrt, JarvisWrt) otomatis tertanam dan terpasang saat boot pertama
- Patch **wifi-on DzaWrt**: AP internal aktif sendiri habis flash, SSID `DzaWrt`, aman bila radio belum terdeteksi (menunggu lewat hotplug; sekali berhasil, WiFi pilihan pengguna tidak dinyalakan ulang). Berlaku untuk radio varian mana pun yang terdeteksi driver-nya
- Rilis terbaru saja: build sukses berikutnya mengganti rilis sebelumnya

## Cara kerja

1. Rootfs OpenWrt armsr/armv8 diminta dari ASU resmi OpenWrt melalui `scripts/build-hg680p-rootfs.py`, dengan paket dasar DzaWrt termasuk `dnsmasq-full`, `coreutils-base64`, dan `coreutils-timeout`.
2. Package DzaWrt terbaru diambil otomatis dari Release Builder Package OpenWrt per versi yang sama (`latest-package-<versi>`; `.ipk` untuk 23.05.6/24.10.8, `.apk` untuk 25.12.6), diverifikasi SHA256, ditanam ke rootfs, dan terpasang offline saat boot pertama. Bila Release package belum ada, build tetap lanjut dengan peringatan di log.
3. Rootfs dipaketkan untuk board HG680P `s905x` dengan kernel ophub pilihan.
4. Image diverifikasi, dihitung SHA256-nya, lalu diterbitkan ke Release `latest-hg680p`.

## Cara pakai

1. Buka tab **Actions** → **Builder STB HG680P** → **Run workflow**.
2. Pilih versi OpenWrt, ukuran partisi, dan kernel.
3. Tunggu build selesai (tanda hijau).
4. Unduh image dari **Releases** (`latest-hg680p`), verifikasi SHA256, lalu flash sesuai prosedur perangkat Anda.
5. Buka LuCI di `http://192.168.1.1`, login dengan user `root` dan password `root`, lalu **wajib langsung ganti password root** sebelum perangkat dipakai.

## Syarat dan langkah flash (pemula)

Syarat: STB HG680P (Amlogic S905X), microSD kosong untuk uji pertama, kabel LAN, PC/HP untuk membuka LuCI, dan cadangan konfigurasi lama. Image ini khusus HG680P, jangan dipasang di STB lain.

Langkah berurutan:

1. Unduh image `.img.gz` dan `SHA256SUMS.txt` dari Release, cocokkan SHA256-nya.
2. Tulis image ke microSD dengan balenaEtcher atau Rufus.
3. Matikan STB, masukkan microSD, nyalakan. Tunggu beberapa menit pada boot pertama (package DzaWrt terpasang otomatis saat itu).
4. Sambungkan kabel LAN, buka `http://192.168.1.1` di browser.
5. Login user `root`, password `root`. Langsung ganti password root di LuCI → System → Administration.
6. Cek internet, WiFi, dan modem. Bila semua beres dan Anda yakin, baru pertimbangkan pasang ke eMMC. Bila gagal boot, cabut microSD dan STB kembali seperti semula.
7. Untuk remote jauh JarvisWrt: pasang Tailscale di STB dan HP/PC dengan akun yang sama, lalu ikuti langkah JarvisWrt di repo Builder Package OpenWrt. Untuk lokal di rumah, Tailscale tidak wajib.

## Catatan penting

- Yang diflash hanya image `.img.gz` hasil packaging. Rootfs saja bukan image flash.
- Build yang sukses di GitHub bukan jaminan boot di semua unit. WiFi internal, modem, dan tethering tetap wajib diuji di perangkat asli sebelum dipakai harian.
- Password bawaan `root` hanya untuk login pertama. **Wajib ganti password root segera setelah login pertama** — jangan biarkan password bawaan terpasang, terutama bila perangkat terhubung ke jaringan yang tidak sepenuhnya Anda kendalikan.
- Flash firmware selalu berisiko. Cadangkan konfigurasi dan data Anda terlebih dahulu; segala risiko kerusakan perangkat menjadi tanggung jawab pengguna.

## Dukungan

Pertanyaan, laporan masalah, dan permintaan fitur silakan dibuka melalui tab **Issues** di repositori ini. Sertakan versi OpenWrt, kernel, ukuran partisi, dan log yang relevan agar dapat ditindaklanjuti dengan cepat.

---

**DzaWrt** — OpenWrt builder & developer mandiri untuk STB Amlogic dan jaringan rumahan.
