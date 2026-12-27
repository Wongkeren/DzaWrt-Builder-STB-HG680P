# DzaWrt Builder STB HG680P

Builder firmware OpenWrt profesional untuk STB **HG680P (Amlogic S905X)**, dikembangkan dan dikelola secara mandiri oleh **DzaWrt** — spesialis OpenWrt untuk STB Amlogic, modem USB, dan jaringan rumahan.

Build berjalan sepenuhnya di GitHub Actions. Satu kali klik menghasilkan image firmware siap uji flash, lengkap dengan checksum, tanpa perlu build lokal. Pilihan workflow sama dengan builder DzaWrt: versi, partisi, sumber kernel (ophub bawaan atau Flippy), cabang kernel, WiFi internal, aplikasi, dan manajer modem — isi image mengikuti pilihan itu persis, dan catatan Release hasil build menyebut pilihan yang dipakai.

## Keahlian

- Firmware OpenWrt untuk STB Amlogic S905X (HG680P)
- Rootfs armsr/armv8 otomatis: ImageBuilder resmi dulu di runner sendiri (cache + SHA256 resmi, tanpa antre ASU), gagal baru ASU resmi sebagai cadangan (batas tunggu 75 menit); tidak ada pilihan sumber manual saat Run
- Packaging image untuk board `s905x`, kernel ophub stable atau seri Flippy
- Konfigurasi siap pakai: dnsmasq-full, tethering USB, modem, panel DzaWrt
- Otomasi build dan rilis yang rapi dan dapat diulang

## Pilihan workflow (input Run workflow)

| Input | Jenis | Bawaan | Keterangan |
|---|---|---|---|
| `version` | choice | `25.12.7` | Versi OpenWrt: 25.12.7 / 24.10.8 — patch terbaru terdeteksi otomatis saat Run (bila 25.12.8 rilis, otomatis memakai 25.12.8) |
| `partition_mib` | choice | `1536` | Partisi rootfs MiB: 1024 / 1536 / 2048 / 3072 / 4096 |
| `sumber_kernel` | choice | `ophub` | Sumber kernel: `ophub` (kernel_stable, bawaan) atau `flippy` (kernel seri Flippy, tag kernel_flippy) |
| `kernel` | choice | `6.12.y` | Cabang kernel lengkap sesuai asset upstream kedua sumber (ophub kernel_stable dan Flippy kernel_flippy): 6.18.y / 6.12.y (bawaan) / 6.6.y / 6.1.y / 5.15.y / 5.10.y / 5.4.y. Bawaan 6.12.y yang terbukti boot; cabang lain belum terbukti boot di HG680P, uji microSD dulu |
| `wifi_internal` | boolean | `true` | WiFi internal varian RTL8188FU (pantat putih) + varian RTL8189FS (pantat hitam): AP DzaWrt aktif habis flash. Mati = tanpa package WiFi, tanpa patch wifi-on, tanpa compile driver 8189fs |
| `nikki` | boolean | `false` | Nikki + mihomo-meta (24.10 v1.27.0 .ipk, 25 .apk) |
| `openclash` | boolean | `false` | OpenClash 0.48.002 + core mihomo 1.19.35 (24 .ipk, 25 .apk) |
| `tomato` | boolean | `false` | Tomato Tunnel 1.8.2 + tambahan xray (25 .apk, 24 .ipk) |
| `adguard` | boolean | `false` | AdGuard Home: inti feed resmi lewat ASU; LuCI resmi cabang 25, cabang 24 LuCI AdGuard Home 24 buatan DzaWrt 1.0.2-r1 tertanam |
| `panel_dzawrt` | boolean | `true` | Panel DzaWrt |
| `jarviswrt` | boolean | `false` | JarvisWrt (remote OpenWrt, saklar tetap OFF) |
| `optimasi_starlink` | boolean | `false` | Optimasi Starlink (dibuat oleh DzaWrt, saklar utama OFF) |
| `manajer_modem` | choice | `wwand` | `wwand` (hanya 25.12.7) atau `modemmanager`; tidak pernah dua-duanya |

- **Modem 4G/5G USB + adapter**: package dasar tertanam usb-modeswitch, QMI/MBIM/NCM/Huawei-NCM/CDC-Ether/RNDIS/CDC-Subset/CDC-EEM/Sierra/HSO, serial option/wwan/qualcomm/sierrawireless, ACM, uqmi/umbim, luci-proto-qmi/mbim/ncm, comgt/chat/sms-tool, rmnet (wwand), dan MHI (bus/pci-generic/net/wwan-ctrl/wwan-mbim) untuk modul PCIe. **Adapter mandiri LAN-to-LAN** (modem/CPE keluar port LAN): STB hanya satu port LAN, jadi colok lewat adapter USB-LAN — interface `tether_eth1` DHCP metric 20 zona wan sudah disiapkan; tethering HP USB `tether_usb0` juga DHCP. Batas jujur: driver kernel akhir mengikuti kernel ophub/Flippy terpilih, modem 5G tertentu butuh daya USB cukup dan mode USB yang benar di modulnya; belum teruji di semua modem/adapter asli.
- **wwand auto-fix tertanam**: bila manajer modem `wwand` dipilih, auto-fix panel DzaWrt (`dzawrt-wwan-autofix`, hotplug USB/usbmisc/net, init boot `S99`, usb-mode cleaner) ditanam langsung ke image dan aktif sendiri saat boot pertama, termasuk bila panel DzaWrt dimatikan. Fungsinya memperbaiki USB path modem, membuang entri `usb-mode.json` yang bentrok (termasuk Huawei ME909s `12d1:15c1` dan Dell DW5821e `413c:81d7`), lalu memverifikasi wwand benar-benar terhubung (context CONNECTED/attach + IPv4), bukan sekadar reload berhasil; path yang sudah benar tapi belum terhubung di-reload sekali dengan anti-loop. Bila `modemmanager` dipilih, auto-fix wwand tidak ditanam.
- **ModemManager auto-fix tertanam**: bila manajer modem `modemmanager` dipilih, auto-fix DzaWrt (`dzawrt-mm-autofix`, hotplug USB/usbmisc/net, init boot `S99`, usb-mode cleaner) ditanam langsung ke image dan aktif sendiri saat boot pertama. Fungsinya mengutamakan deteksi QMI/MBIM/NCM untuk modem USB adapter: menunggu ModemManager siap di bus, memuat driver net modem, melaporkan ulang event kernel (`ttyUSB`/`wwan0`/`cdc-wdm`) bila probing boot terlewat sehingga `mmcli -L` kosong padahal port modem ada (restart ModemManager saja tidak memindai ulang), mengaktifkan FCC unlock modem yang dikenal termasuk Dell DW5821e `413c:81d7` via script Foxconn, memperbaiki `device` interface ke sysfs path yang benar, mengubah interface PPP/3G (`ppp0`) menjadi proto `modemmanager` bila modem menyediakan port net QMI/MBIM/NCM (APN pengguna dipertahankan), membuat interface `wwan` bila belum ada, lalu `ifup` dan verifikasi IPv4 sebelum mengklaim sukses. PPP hanya cadangan terakhir bila modem memang tidak punya QMI/MBIM/NCM. Bila `wwand` dipilih, auto-fix ini tidak ditanam.

### Modem QMI/NCM/MBIM yang entri usb-modeswitch-nya dihapus

Penjelasan untuk pemula: modem di daftar ini adalah kartu modem (M.2/mPCIe) yang dipakai lewat adapter USB. Kartu seperti ini tidak punya mode storage/CD-ROM, jadi tidak perlu di-switch. Di data usb-modeswitch, entri mereka bertuliskan `Configuration=0`, yang artinya "jangan disentuh, cari konfigurasi MBIM". Masalahnya, `usbmode` di OpenWrt tidak memahami arti khusus itu dan benar-benar menulis konfigurasi 0 ke modem. Akibatnya modem yang sudah dalam mode QMI/NCM/MBIM hilang, muncul lagi, lalu hilang lagi berputar-putar dan susah terdeteksi. Karena itu builder ini menghapus semua entri `"config": 0` dari `/etc/usb-mode.json` saat boot pertama dan saat modem dicolok. Entri dongle yang memang harus di-switch dari mode storage (berisi pesan switch/`msg`) tidak dihapus, karena dongle seperti itu justru butuh modeswitch agar modemnya muncul.

| ID USB | Modem | Protokol |
| --- | --- | --- |
| `12d1:1570` | Huawei ME906E | MBIM/NCM |
| `12d1:1571` | Huawei EM820W | NCM |
| `12d1:1572` | Huawei MU733 | NCM |
| `12d1:1573` | Huawei ME909u-521 | MBIM |
| `12d1:15bb` | Huawei ME936 | MBIM/NCM |
| `12d1:15c0` | Huawei ME906C | MBIM/NCM |
| `12d1:15c1` | Huawei ME906, ME909, ME909s | MBIM/NCM |
| `12d1:15f0` | Huawei MU736 | NCM |
| `12d1:1c25` | Huawei MU709s-2 | NCM |
| `413c:81a2` | Dell DW5806 | QMI/MBIM |
| `413c:81a3` | Dell DW5570 | QMI/MBIM |
| `413c:81a4` | Dell DW5570e | QMI/MBIM |
| `413c:81a8` | Dell DW5808 | QMI/MBIM |
| `413c:81b1` | Dell DW5809e | QMI/MBIM |
| `413c:81b3` | Dell DW5809e | QMI/MBIM |
| `413c:81d7` | Dell DW5821e | MBIM |
| `413c:81e0` | Dell DW5821e-eSIM | MBIM |
| `03f0:0857` | HP lt4220 | MBIM |
| `03f0:371d` | HP un2430 | QMI |
| `03f0:4b1d` | HP hs2434 | QMI/NCM |
| `03f0:4e1d` | HP lt4111 | QMI/MBIM |
| `03f0:521d` | HP hs3110 | QMI/NCM |
| `03f0:531d` | HP hs3120 | QMI/NCM |
| `03f0:541d` | HP hs3114 | QMI/NCM |
| `03f0:581d` | HP hs4112 | QMI/NCM |
| `03f0:631d` | HP lt4225 | MBIM |
| `03f0:641d` | HP lt4226 | MBIM |
| `03f0:681d` | HP lt4227 | MBIM |
| `03f0:911d` | HP lt4211 | MBIM |
| `03f0:931d` | HP lt4110 | QMI/MBIM |
| `03f0:9a1d` | HP lt4114 | QMI/MBIM |
| `03f0:9d1d` | HP lt4120 | QMI/MBIM |
| `03f0:a31d` | HP lt4132 | MBIM |

Pembersihannya generik berdasarkan pola `"config": 0`, bukan hanya daftar di atas, jadi ID kartu modem lain dengan pola yang sama di data yang lebih baru ikut bersih. Sierra Wireless EM/MC, Quectel EC/EM/RM, Fibocom, Telit, ZTE, dan Lenovo EM tidak punya entri `config: 0` di data usb-modeswitch, jadi tidak ada yang dihapus untuk mereka; entri switch dongle storage mereka tetap dipertahankan.

- **modemdata selalu ikut** pada cabang 25 (.apk vendor tertanam, terpasang offline saat boot pertama). Pada 24.10.8 modemdata dilewati dengan peringatan di log karena tidak ada varian .ipk-nya.
- **Package vendor disimpan sebagai teks base64**: modemdata dan wwand tidak disimpan di repo sebagai .apk binary, melainkan sebagai file teks UTF-8 `*.apk.b64` di `files/root/dzawrt-apps-vendor/` dan `files/root/wwand-packages/`. Saat build, `scripts/inject-apps.py` men-decode file base64 itu kembali menjadi .apk dan memverifikasi SHA256 isi .apk hasil decode terhadap hash terpaku sebelum ditanam ke rootfs, jadi isi yang terpasang sama persis dengan .apk vendor aslinya.
- Nikki dan OpenClash tersedia di 24.10.8/25.12.7: .ipk upstream terpaku SHA256 untuk 24 (Nikki 24.10 v1.27.0, OpenClash 0.48.002 .ipk), .apk untuk 25. wwand hanya cabang 25 (.apk feed resminya); di 24.10.8 pilihan `wwand` otomatis beralih ke `modemmanager` beserta auto-fix ModemManager, build tidak gagal.
- Aplikasi mati berarti benar-benar tidak ditanam. panel/JarvisWrt/Optimasi Starlink semua mati berarti Release package tidak diunduh sama sekali.
- IP LAN bawaan `192.168.1.1`, hostname `Dza-Wrt`, zona waktu Asia/Jakarta. Login LuCI pertama: user `root`, password `root` — **wajib langsung ganti password root**.
- Hasil berupa image bernama `dzawrt-hg680p-openwrt-<versi>-<ophub/flippy>-k<versi-kernel>-<tanggal>-wifi-on.img.gz` bila `wifi_internal` dicentang, `...-wifi-off.img.gz` bila tidak (nama dibedakan per sumber kernel dan WIFI On/Off agar unduhan ophub/Flippy dan wifi-on/wifi-off tidak sama) terverifikasi gzip beserta arsip rootfs armsr/armv8 `dzawrt-hg680p-openwrt-<versi>-rootfs.tar.gz` (rootfs tanpa label WiFi) dan `SHA256SUMS.txt` (mencakup image + rootfs) di artifact dan Release dan catatan Release berisi update perangkat saja: judul persis `DzaWrt HG680P-OpenWrt <versi>-<sumber> kernel <versi-kernel> - WIFI On` (atau `WIFI Off`) sesuai centang `wifi_internal`, **What's new** (Inggris), **Pembaruan** (Indonesia, isi sama), pilihan centang persis, dan `SHA256SUMS`.
- Tiap run menerbitkan Release baru bertag unik; Release lama tetap tersimpan di GitHub; builder tidak pernah menghapus atau menimpa hasil apa pun, penghapusan hanya manual oleh pemilik repo.

## Nama kernel dan branding DzaWrt

Penjelasan untuk pemula: tulisan seperti `6.12.x-ophub` pada `uname -r` adalah versi kernel sebenarnya (utsrelease) yang sudah ter-compile di dalam kernel upstream ophub/Flippy, bukan label bebas. Akhiran itu terikat ke folder modul `/lib/modules/<versi-kernel>`, vermagic setiap modul `.ko` (termasuk driver WiFi RTL8189 hasil compile builder), dan dependensi package kmod. Mengganti akhiran menjadi `-dzawrt` hanya dengan mengganti nama folder/file akan membuat kernel tidak menemukan modulnya dan modul ditolak karena vermagic tidak cocok. Nama itu hanya bisa diganti dengan aman bila kernel di-compile sendiri dari source dengan `CONFIG_LOCALVERSION=-dzawrt` lalu semua modul dan package kmod dibangun ulang mengikuti kernel baru itu; builder ini memakai kernel upstream siap pakai, jadi akhiran upstream dipertahankan apa adanya agar boot, WiFi, modem, dan sysupgrade tetap aman. Branding DzaWrt tampil di tempat yang aman: nama file image `dzawrt-hg680p-...`, hostname `Dza-Wrt`, banner `DzaWrt`, SSID AP `DzaWrt`, panel DzaWrt, dan catatan Release.

## Cara kerja

1. Rootfs OpenWrt armsr/armv8 diminta dari ASU resmi OpenWrt melalui `scripts/build-hg680p-rootfs.py`, dengan paket dasar DzaWrt termasuk `dnsmasq-full`, `coreutils-base64`, dan `coreutils-timeout`, ditambah dependensi aplikasi terpilih saja (Nikki, OpenClash, Tomato, AdGuard Home, ModemManager) dan tanpa package WiFi/wwand bila pilihan itu mati.
2. Patch wifi-on ditanam hanya bila `wifi_internal` menyala: satu radio, AP SSID `DzaWrt` (open, channel 6) dijalankan hostapd langsung bypass netifd (jalur netifd/mac80211 mengunci driver 8189fs dan hang di HG680P pantat hitam, terbukti hardware 2026-12-25), config UCI wireless sengaja disabled dan menu Wireless bawaan disembunyikan — semua pengaturan WiFi ada di menu Network > WiFi DzaWrt: status AKTIF/NONAKTIF + tombol Enable/Disable manual (disable persisten sesudah reboot, mode tersimpan dinyalakan lagi saat enable), status AP/client (channel, daftar client + hostname/IP/sinyal), ganti SSID/channel/password AP (Terbuka/WPA-PSK/WPA2-PSK/WPA-WPA2 campuran/WPA3-SAE bila didukung/WEP), serta mode client (pindai SSID sekitar dengan channel+enkripsi terdeteksi, isi password + nama interface manual bawaan `wwan`, konfirmasi, client jalur sendiri bypass netifd seperti AP: sambung via wpa_supplicant langsung + udhcpc + NAT sendiri, interface UCI nama manual hanya data tampilan (proto none tanpa opsi device sama sekali, auto=0, dibuat sesudah client stabil, tanpa ifup/reload agar netifd tidak menyentuh wlan0 — cara lama hang di hardware; tanpa device dan proto none, reload network dari user, misalnya ganti IP LAN di LuCI, tidak memberi netifd referensi apa pun ke wlan0 untuk dievaluasi) tampil di Interfaces + zona wan, otomatis kembali ke mode AP dan interface client dihapus bila gagal tersambung dalam 60 detik; NAT masquerade + forwarding LAN disisipkan ke chain forward fw4, di mode client keluar wlan0 dan di mode AP keluar interface upstream apa pun yang memegang default route (modem, tethering USB HP, WAN kabel; hotplug iface memasang ulang bila upstream baru muncul) (zona wan bawaan hanya usb0/eth1; accept di chain nftables sendiri tidak menghentikan chain fw4), DNS Google 8.8.8.8/8.8.4.4 ditulis ke resolv.conf.auto dnsmasq dengan mode 644 (file 600 tidak terbaca dnsmasq ujail) lalu dnsmasq di-restart, dan bila subnet LAN sama dengan subnet WiFi tujuan kartu Status memberi peringatan agar user mengganti subnet LAN sendiri (tidak digeser otomatis); IP client wlan0 tampil di kartu Status dan tersimpan di data interface, halaman Interfaces tidak menampilkannya karena interface data tidak dijalankan netifd). Pengaturan tersimpan di `/etc/dzawrt/wifi.conf`. LED STB jadi indikator internet otomatis (`dzawrt-led`): kedip hijau/kuning bila ada internet, kedip merah bila tidak ada; DTB p212 tidak mengekspos `/sys/class/leds`, jadi LED depan HG680P dikendalikan lewat GPIO bank AO (GPIOAO_9 hijau/kuning, GPIOAO_5 merah; GPIOAO_4 adalah power USB dan tidak disentuh — mematikannya memutus tethering USB, terbukti hardware 2026-12-25; base chip dicari dari label `aobus-banks` karena bergeser antar kernel), aman bila LED tidak terdeteksi; bawaan tetap AP `DzaWrt` open channel 6. Stack umum `10-cfg80211` dimuat awal; driver rtl8xxxu/8189fs dipilih dari ID USB/SDIO sesudah enumerasi oleh pemilih procd, dengan penjaga hang-modprobe dan anti hang-loop AP.
3. Package DzaWrt terpilih (panel DzaWrt, JarvisWrt, Optimasi Starlink) diambil dari Release Builder Package OpenWrt per versi yang sama (Release Package terbaru per versi, tag `package-<versi>-<tanggal>-run<id>`; `.ipk` untuk 24.10.8, `.apk` untuk 25.12.7), diverifikasi SHA256, ditanam ke rootfs, dan terpasang offline saat boot pertama. Bila Release package belum ada, build tetap lanjut dengan peringatan di log.
- Package DzaWrt terpilih (panel/JarvisWrt/Optimasi Starlink) wajib tertanam: diunduh langsung dari halaman Release Builder Package tanpa GitHub API (tidak kena rate limit API), API bertoken workflow hanya cadangan dengan retry; bila tetap gagal unduh, build gagal jelas dan tidak menerbitkan image tanpa package terpilih.
4. Aplikasi terpilih (Nikki, OpenClash + core mihomo ke `/etc/openclash/core/clash_meta`, Tomato + xray) diunduh dari upstream dengan SHA256 terpaku, ditanam ke `/root/dzawrt-apps/`, dan terpasang offline saat boot pertama. AdGuard Home: inti masuk lewat ASU; LuCI cabang 25 resmi lewat ASU, cabang 24 LuCI AdGuard Home 24 buatan DzaWrt 1.0.2-r1 vendor .ipk tertanam dan terpasang offline saat boot pertama. modemdata selalu ikut pada cabang 25; wwand tertanam bila manajer modem `wwand`. Keduanya berasal dari package vendor base64 (`*.apk.b64` di repo) yang di-decode menjadi .apk dan diverifikasi SHA256-nya saat build sebelum ditanam.
5. Bila `wifi_internal` menyala, `scripts/build-8189.py` meng-compile driver RTL8189FS `8189fs.ko` dari source publik GPL-2.0 (branch rtl8189fs repo upstream jwrdegoede, commit + SHA256 archive terpaku) mengikuti header kernel sumber+cabang terpilih, dengan vermagic diverifikasi sama persis dengan modul bawaan kernel itu, EXPORT_SYMBOL dan CONFIG_CONCURRENT_MODE dinonaktifkan (satu radio), argumen build CONFIG_POWER_SAVING=n CONFIG_RTW_DEBUG=n CONFIG_80211W=y. Kernel 6.18 memakai 8189fs in-tree tanpa compile eksternal. Compile gagal = build gagal jelas, bukan image tanpa driver. Sesudah packaging, `scripts/inject-8189-image.py` menanam modul (atau mempostprocess in-tree), menghapus autoload modules.d pengganggu (8189fs/rtl8188fu/s9082c/ssv6051 dan sisa autoload driver saudara yang pernah memblokir registrasi 8189fs), menetralkan alias SDIO, meregenerasi indeks depmod, dan `scripts/patch-dtb-image.py` memasang DTB SDIO konservatif 50MHz.
6. Sebelum packaging, `scripts/cek-kernel.py` memastikan asset kernel sumber+cabang terpilih ada di Release ophub/kernel (tag `kernel_stable` untuk ophub, `kernel_flippy` untuk Flippy) dan mencatat nama file + SHA256 upstream ke log build; build gagal jelas bila asset tidak ada. Rootfs lalu dipaketkan untuk board HG680P `s905x` dengan kernel pilihan itu.
7. Image dan rootfs armsr/armv8 diverifikasi, dihitung SHA256-nya, lalu diterbitkan bersama ke Release baru bertag unik per versi OpenWrt persis + kernel + WIFI On/Off `hg680p-openwrt-<versi>-<sumber>-<cabang>-wifi-on/off-<tanggal>-run<id>` dan judul Release berformat sama `DzaWrt HG680P-OpenWrt <versi>-<sumber> kernel <versi-kernel> - WIFI On` bila `wifi_internal` dicentang, `WIFI Off` bila tidak (mis. `hg680p-openwrt-25.12.7-ophub-6.12-wifi-on-...`, `hg680p-openwrt-25.12.8-flippy-6.12-wifi-off-...` bila patch itu yang terdeteksi); build berikutnya tidak menghapus atau menimpa Release lama, dengan catatan Release berisi update perangkat, pilihan centang persis, dan SHA256SUMS.

## Cara pakai

1. Buka tab **Actions** → **Builder STB HG680P** → **Run workflow**.
2. Pilih versi OpenWrt, ukuran partisi, sumber kernel (ophub/Flippy), cabang kernel, WiFi internal, aplikasi (Nikki/OpenClash/Tomato/AdGuard Home/panel DzaWrt/JarvisWrt/Optimasi Starlink), dan manajer modem sesuai tabel pilihan di atas.
3. Tunggu build selesai (tanda hijau).
4. Unduh image dari **Releases** sesuai versi OpenWrt persis, kernel, dan tanggal build (`hg680p-openwrt-25.12.7-ophub-6.12-...`, dst.), verifikasi SHA256, lalu flash sesuai prosedur perangkat Anda.
5. Buka LuCI di `http://192.168.1.1`, login dengan user `root` dan password `root`, lalu **wajib langsung ganti password root** sebelum perangkat dipakai.

## Syarat dan langkah flash (pemula, langkah demi langkah)

Syarat: STB HG680P (Amlogic S905X), microSD kosong untuk uji pertama, kabel LAN, PC/HP untuk membuka LuCI, dan cadangan konfigurasi lama. Image ini khusus HG680P, jangan dipasang di STB lain.

Langkah berurutan:

1. Unduh image `.img.gz` dan `SHA256SUMS.txt` dari Release, cocokkan SHA256-nya.
2. Tulis image ke microSD dengan balenaEtcher atau Rufus.
3. Matikan STB, masukkan microSD, nyalakan. Tunggu beberapa menit pada boot pertama (aplikasi/package terpilih terpasang otomatis saat itu).
4. Sambungkan kabel LAN, buka `http://192.168.1.1` di browser.
5. Login user `root`, password `root`. **Wajib langsung ganti password root** di LuCI → System → Administration.
6. Cek internet, WiFi, dan modem sesuai pilihan build. Bila semua beres dan Anda yakin, baru pertimbangkan pasang ke eMMC. Bila gagal boot, cabut microSD dan STB kembali seperti semula.
7. Untuk remote jauh JarvisWrt (bila dipilih): pasang Tailscale di STB dan HP/PC dengan akun yang sama, lalu ikuti langkah JarvisWrt di repo Builder Package OpenWrt. Untuk lokal di rumah, Tailscale tidak wajib.

## Kelemahan / belum teruji

- Yang diflash hanya image `.img.gz` hasil packaging. Rootfs saja bukan image flash.
- Kernel Flippy adalah pilihan tambahan berdampingan dengan ophub, bukan pengganti: Flippy 6.12.123 terbukti boot dari microSD sampai LuCI di HG680P asli pada 2026-12-21 (boot pertama ditunggu beberapa menit). Cabang selain 6.12.y (termasuk 6.18.y terbaru dan cabang lama 5.15.y/5.10.y/5.4.y) belum terbukti boot di HG680P asli. Uji image-nya di microSD dulu, jangan langsung eMMC; bila gagal boot, cabut microSD dan build ulang dengan cabang 6.12.y.
- WiFi internal varian RTL8188FU: pemilih driver ID USB/SDIO tertanam bila `wifi_internal` menyala. Kernel ophub/Flippy sama-sama membawa `rtl8xxxu.ko`, tetapi tanpa entri modules.d phy tidak muncul dan menu Wireless LuCI hilang (terbukti Flippy 2026-12-21, sudah diperbaiki, hasil sesudah perbaikan belum teruji hardware). Varian RTL8189FS pantat hitam: modul 8189fs tidak ada di tarball kernel ophub/Flippy, jadi builder meng-compile-nya sendiri mengikuti kernel terpilih dan menanamnya ke image untuk dipilih sesuai ID SDIO 024c:f179. Compile modul terbukti di sandbox untuk ophub dan Flippy cabang 6.12 (vermagic sama persis); cabang lain di-compile dengan cara yang sama saat build dan build gagal jelas bila compile-nya gagal, tetapi belum terbukti compile maupun hardware. Varian RTL8189FS pantat hitam teruji hardware 2026-12-25 (ophub 6.12): boot, SSID DzaWrt menyala, client connect + DHCP + LuCI, reboot SSID kembali. Kernel lain belum teruji setara: uji microSD dulu, cek SSID DzaWrt dan menu Network > WiFi DzaWrt.
- Tiny File Manager adalah pilihan centang workflow (bawaan on; menu NAS > Tiny File Manager). Tidak dicentang berarti PHP dan file TinyFM tidak masuk rootfs, image lebih ringan. Auth Tiny File Manager mati bawaan (use_auth=0) sejak boot pertama, tanpa login admin/admin terpisah; menu LuCI tetap di balik login LuCI, tetapi akses langsung /tinyfilemanager/ dari LAN ikut terbuka tanpa login, jadi jangan buka port web router ke WAN. Daftar file root langsung tampil habis flash (root_path langsung '/.', scandir tanpa gerbang is_readable, stat baris file cast aman, cache translasi, php.ini memory_limit 16M + session.save_path /tmp + log error PHP /tmp/php-error.log).
- Package DzaWrt boot pertama dipasang satu-satu di latar belakang sesudah network dan LuCI naik (init S99, bukan tahap boot awal), diverifikasi, lalu rpcd/uhttpd di-reload agar objek ubus package LuCI (mis. Optimasi Starlink) terdaftar; pemasangan yang menggantung tidak menahan boot/LAN/LuCI, gagal pasang dicoba lagi boot berikutnya, log di `/root/dzawrt-packages/install.log`.
- Build yang sukses di GitHub bukan jaminan boot di semua unit. Boot, WiFi internal, modem, tethering, dan pemasangan aplikasi/package saat boot pertama tetap wajib diuji di perangkat asli sebelum dipakai harian (sisa installer di `/root` dibersihkan otomatis sesudah pemasangan sukses).
- Nikki/OpenClash ikut di 24 lewat .ipk upstream dan di 25 lewat .apk; modemdata dan wwand hanya cabang 25 (.apk), jadi pada 24.10.8 modemdata dilewati dan manajer modemnya ModemManager (pilihan wwand otomatis beralih).
- AdGuard Home perlu pengaturan port DNS/web UI agar tidak bentrok dengan dnsmasq-full (53) dan LuCI (80). Atur port DNS AdGuard Home ke 5353 pada wizard pertama. Selama wizard belum selesai, dnsmasq tetap memakai upstream WAN dan tidak diarahkan ke AdGuard Home. Sesudah wizard selesai dan AdGuard Home benar-benar menjawab, guard DzaWrt mengarahkan dnsmasq ke `127.0.0.1#5353` secara otomatis. Bila AdGuard Home mati atau dihapus, forwarding itu dilepas bersih dan DNS kembali ke upstream WAN.
- Password bawaan `root` hanya untuk login pertama. **Wajib ganti password root segera setelah login pertama** — jangan biarkan password bawaan terpasang, terutama bila perangkat terhubung ke jaringan yang tidak sepenuhnya Anda kendalikan.
- Flash firmware selalu berisiko. Cadangkan konfigurasi dan data Anda terlebih dahulu; segala risiko kerusakan perangkat menjadi tanggung jawab pengguna.

## Dukungan

Pertanyaan, laporan masalah, dan permintaan fitur silakan dibuka melalui tab **Issues** di repositori ini. Sertakan versi OpenWrt, sumber+cabang kernel, ukuran partisi, pilihan workflow, dan log yang relevan agar dapat ditindaklanjuti dengan cepat.

---

**DzaWrt** — OpenWrt builder & developer mandiri untuk STB Amlogic dan jaringan rumahan.


## Optimasi Starlink (dibuat oleh DzaWrt)

Package `optimasi-starlink` + `luci-app-optimasi-starlink` 1.0-r1, pilihan bawaan mati, saklar utama OFF. Setiap optimasi bisa ON/OFF sendiri: SQM cake, DNS Google + Quad9 (dilewati bila AdGuard Home aktif), rute dish siap bypass, MTU aman, pantau dish. Menu LuCI Services → Optimasi Starlink, bahasa Indonesia. Kelemahan: kecepatan SQM wajib disesuaikan paket Starlink; pantau dish hanya cek jangkauan 192.168.100.1, bukan telemetri resmi; belum terbukti di hardware Starlink asli.

JarvisWrt terpilih: package Tailscale terpasang otomatis, saklar Remote tetap OFF, login manual dengan `tailscale up`.
- DNS bawaan memakai dnsmasq-full meneruskan ke upstream WAN (atau AdGuard Home bila dipilih dan diaktifkan); https-dns-proxy tidak disertakan.
- Package aplikasi/utilitas disamakan dengan builder NanoPi R5S (paritas): LuCI + tema Material, ttyd, Attended Sysupgrade, php8 Tiny File Manager (pilihan centang, bawaan on), WiFi RTL8188FU/RTL8189FS, dnsmasq-full, nftables/iptables-nft/ip6tables-nft/iptables-mod-filter, ip-full, bash, yq, kmod tun/dummy/inet-diag/nft, coreutils, utilitas disk/filesystem (blkid, block-mount, fdisk, parted, lsblk, losetup, resize2fs, dosfstools, e2fsprogs, mkf2fs, kmod-fs-ext4/exfat/ntfs3, kmod-usb-storage-uas), tethering iPhone (kmod-usb-net-ipheth, usbmuxd, libimobiledevice), htop/nano/parted/e2fsprogs/fdisk/lsblk/resize2fs/dosfstools (satu pilihan centang alat tambahan, bawaan on), tar, wget-ssl, picocom, inotifywait, ppp/pppoe, zoneinfo-asia, dan aplikasi pilihan yang sama (Nikki/OpenClash/Tomato/AdGuard Home/JarvisWrt/panel DzaWrt/Optimasi Starlink/modemdata/wwand/ModemManager). Yang berbeda hanya package sistem/perangkat: kernel ophub/Flippy Amlogic S905X, modul rtl8xxxu bawaan kernel itu (di NanoPi berupa package kmod-rtl8xxxu), driver SDIO RTL8189 hasil compile mengikuti kernel, dan package base ASU armsr/armv8. https-dns-proxy tidak disertakan.
Deteksi versi otomatis: dropdown workflow GitHub bersifat statis (tidak bisa berubah sendiri), jadi dropdown menyebut patch persis terbaru saat ini — **25.12.7** (bawaan) / **24.10.8**. Nilai itu minimum, bukan terpaku: saat Run, builder memeriksa rilis resmi OpenWrt (sama seperti yang tampil di firmware-selector.openwrt.org / downloads.openwrt.org) dan memakai patch stabil terbaru yang ASU-nya benar tersedia — bila 25.12.8 sudah rilis, build otomatis memakai 25.12.8 walaupun dropdown masih tertulis 25.12.7, dan nama file image, tag/judul Release, serta catatan Release menyebut versi persis hasil deteksi itu (mis. `dzawrt-hg680p-openwrt-25.12.8-...`, tag `hg680p-openwrt-25.12.8-ophub-6.12-...`). Minimum tidak pernah di bawah 25.12.7 / 24.10.8. Bila deteksi gagal, build berhenti dengan pesan error jelas menyebut sumber yang gagal — tidak diam-diam memakai versi lama. Perbaiki lewat cek sumber resmi atau sumber cadangan `DZAWRT_VERSION_SOURCES`.
