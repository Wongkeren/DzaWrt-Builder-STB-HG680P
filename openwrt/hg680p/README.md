# Builder STB HG680P

Rootfs OpenWrt armsr/armv8 dari ASU resmi, lalu dipaketkan ophub untuk HG680P S905X (`s905x`, DTB p212). Hasil `.img.gz` + SHA256 di Release baru bertag unik per kernel `hg680p-<sumber>-<cabang>-<tanggal>-run<id>` (Release lama tetap tersimpan, tidak dihapus).

Rootfs saja bukan image flash. Image final tetap perlu uji boot/WiFi/modem di perangkat asli.

Pilihan workflow (versi/partisi/kernel/WiFi internal/aplikasi
Nikki/OpenClash/Tomato/AdGuard Home/panel
DzaWrt/JarvisWrt/Optimasi Starlink/manajer modem
wwand-atau-ModemManager, modemdata
selalu ikut cabang 25) dihormati `scripts/build-hg680p-rootfs.py`;
lihat README utama untuk tabel pilihan, syarat, dan langkah pasang.
