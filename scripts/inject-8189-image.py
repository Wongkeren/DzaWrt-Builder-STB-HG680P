#!/usr/bin/env python3
"""Tanam 8189es.ko + 8189fs.ko ke image hasil packaging.

Packaging mengganti lib/modules di rootfs dengan modul kernel
terpilih, jadi driver RTL8189ES/FS hasil compile
(scripts/build-8189.py) ditanam sesudah packaging, langsung ke
partisi rootfs di dalam image .img.gz. Partisi ext4 ditulis
memakai debugfs (e2fsprogs) tanpa mount; partisi btrfs (hasil
packaging ophub terkini, mkfs.btrfs) ditulis lewat loop mount
(sudo bila bukan root, tersedia di runner). Yang ditanam:

- lib/modules/<utsrelease>/kernel/drivers/net/wireless/realtek/8189/
  8189es.ko dan 8189fs.ko
- baris modules.dep (dependensi cfg80211 + rfkill) dan
  modules.alias (alias SDIO) bila belum ada

Autoload-nya sendiri sudah ada di rootfs lewat
etc/modules.d/30-sdio-wifi (patch wifi-on), sesudah
10-cfg80211 dan 20-usb-wifi. Gerbang akhir membaca kembali image:
kedua .ko wajib ada di partisi rootfs, vermagic-nya wajib sama
dengan manifest hasil compile, dan modules.dep/alias wajib
menyebut keduanya. Gagal di sini menggagalkan build dengan pesan
jelas, bukan menerbitkan image tanpa driver RTL8189ES/FS.
"""
import argparse, gzip, json, os, pathlib, re, shutil, struct
import subprocess, sys, tempfile

SUBDIR = 'kernel/drivers/net/wireless/realtek/8189'
DEP = 'kernel/net/wireless/cfg80211.ko kernel/net/rfkill/rfkill.ko'


def gagal(pesan):
    sys.exit(f'ERROR tanam driver 8189es/fs ke image: {pesan}')


def partisi(img):
    """Daftar (offset, ukuran) partisi MBR/GPT dari file image."""
    with open(img, 'rb') as f:
        mbr = f.read(512)
        if len(mbr) < 512 or mbr[510:512] != b'\x55\xaa':
            gagal('image tidak punya tabel partisi MBR/GPT yang dikenal')
        hasil = []
        gpt = False
        for i in range(4):
            entri = mbr[446 + i * 16:446 + (i + 1) * 16]
            tipe = entri[4]
            mulai, sektor = struct.unpack('<II', entri[8:16])
            if tipe == 0xEE:
                gpt = True
            elif tipe and sektor:
                hasil.append((mulai * 512, sektor * 512))
        if gpt:
            f.seek(512)
            kepala = f.read(512)
            if kepala[:8] != b'EFI PART':
                gagal('tabel GPT image tidak terbaca')
            entri_lba, jumlah, ukuran = struct.unpack('<QII', kepala[72:88])
            f.seek(entri_lba * 512)
            for _ in range(jumlah):
                entri = f.read(ukuran)
                if len(entri) < 56 or entri[:16] == b'\x00' * 16:
                    continue
                awal, akhir = struct.unpack('<QQ', entri[32:48])
                if akhir >= awal:
                    hasil.append((awal * 512, (akhir - awal + 1) * 512))
        if not hasil:
            gagal('tidak ada partisi di image')
        return sorted(hasil, key=lambda x: -x[1])


def debugfs(partisi_file, perintah, tulis=False):
    cmd = ['debugfs']
    if tulis:
        cmd.append('-w')
    cmd += ['-R', perintah, str(partisi_file)]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    return proc


def daftar(partisi_file, jalur):
    proc = debugfs(partisi_file, f'ls -p {jalur}')
    nama = []
    for baris in proc.stdout.splitlines():
        bagian = baris.split('/')
        if len(bagian) >= 6 and bagian[5] not in ('', '.', '..'):
            nama.append(bagian[5])
    return nama


def ambil(partisi_file, jalur, tujuan):
    proc = debugfs(partisi_file, f'dump {jalur} {tujuan}')
    return proc.returncode == 0 and pathlib.Path(tujuan).exists()


def tanam_satu(partisi_file, lokal, jalur):
    debugfs(partisi_file, f'rm {jalur}', tulis=True)
    proc = debugfs(partisi_file, f'write {lokal} {jalur}', tulis=True)
    if proc.returncode != 0 or 'Allocated inode' not in proc.stdout:
        gagal(f'gagal menulis {jalur} ke partisi rootfs: '
              f'{(proc.stdout + proc.stderr).strip()[-300:]}')


def perbarui_teks(partisi_file, jalur, baris_baru, kerja):
    lokal = kerja / pathlib.Path(jalur).name
    isi = ''
    if ambil(partisi_file, jalur, lokal):
        isi = lokal.read_text(errors='replace')
    tambah = [b for b in baris_baru if b not in isi]
    if not tambah:
        return
    if isi and not isi.endswith('\n'):
        isi += '\n'
    isi += '\n'.join(tambah) + '\n'
    lokal.write_text(isi)
    tanam_satu(partisi_file, lokal, jalur)


def deteksi_fs(partisi_file):
    """'ext' untuk ext2/3/4, 'btrfs' untuk btrfs, selain itu ''."""
    with open(partisi_file, 'rb') as f:
        f.seek(1080)
        if f.read(2) == b'\x53\xef':
            return 'ext'
        f.seek(65600)
        if f.read(8) == b'_BHRfS_M':
            return 'btrfs'
    return ''


def _sudo():
    return [] if os.geteuid() == 0 else ['sudo', '-n']


def tanam_btrfs(partisi_file, folder, manifest, uts, kerja):
    """Tanam driver ke partisi btrfs lewat loop mount.

    Mengembalikan True bila partisi ini rootfs yang dicari
    (lib/modules/<uts> ada) dan penanaman + gerbang lulus,
    False bila bukan rootfs itu. Gagal tanam = gagal jelas.
    """
    mnt = kerja / 'mnt-rootfs'
    mnt.mkdir(exist_ok=True)
    proc = subprocess.run(
        _sudo() + ['mount', '-o', 'loop', '-t', 'btrfs',
                   str(partisi_file), str(mnt)],
        capture_output=True, text=True)
    if proc.returncode != 0:
        gagal('gagal loop-mount partisi rootfs btrfs: '
              f'{(proc.stdout + proc.stderr).strip()[-300:]}')
    def tulis(args, masukan=None):
        # Partisi terpasang milik root; di runner pengguna biasa
        # menulis lewat sudo, sama seperti mount-nya.
        proc = subprocess.run(_sudo() + args, input=masukan,
                              capture_output=True, text=True)
        if proc.returncode != 0:
            gagal(f'gagal menulis ke partisi rootfs btrfs '
                  f'({" ".join(args)}): '
                  f'{(proc.stdout + proc.stderr).strip()[-300:]}')

    try:
        dasar = mnt / 'lib/modules' / uts
        if not dasar.is_dir():
            return False
        tujuan = dasar / SUBDIR
        tulis(['mkdir', '-p', str(tujuan)])
        for nama in ('8189es', '8189fs'):
            tulis(['cp', '-f', str(folder / f'{nama}.ko'),
                   str(tujuan / f'{nama}.ko')])
            # Packaging menautkan semua .ko ke folder modul teratas.
            tulis(['ln', '-sf', f'{SUBDIR}/{nama}.ko',
                   str(dasar / f'{nama}.ko')])
        for berkas, baris in (
                ('modules.dep',
                 [f'{SUBDIR}/{nama}.ko: {DEP}'
                  for nama in ('8189es', '8189fs')]),
                ('modules.alias',
                 [f"alias {manifest['modul'][nama]['alias']} {nama}"
                  for nama in ('8189es', '8189fs')])):
            lokal = dasar / berkas
            isi = (lokal.read_text(errors='replace')
                   if lokal.exists() else '')
            tambah = [b for b in baris if b not in isi]
            if tambah:
                if isi and not isi.endswith('\n'):
                    isi += '\n'
                tulis(['tee', str(lokal)],
                      masukan=isi + '\n'.join(tambah) + '\n')
        # Gerbang: baca kembali dari partisi terpasang.
        for nama in ('8189es', '8189fs'):
            data = (tujuan / f'{nama}.ko').read_bytes()
            m = re.search(rb'vermagic=([^\x00]+)', data)
            vermagic = (m.group(1).decode(errors='replace').strip()
                        if m else '')
            if vermagic != manifest['vermagic']:
                gagal(f'vermagic {nama}.ko di image {vermagic!r} != '
                      f"manifest {manifest['vermagic']!r}")
        for berkas, wajib in (
                ('modules.dep', ('8189es.ko', '8189fs.ko')),
                ('modules.alias', ('8189es', '8189fs'))):
            isi = (dasar / berkas).read_text(errors='replace')
            for kata in wajib:
                if kata not in isi:
                    gagal(f'{berkas} di image tidak menyebut {kata}')
        subprocess.run(['sync'], capture_output=True)
        return True
    finally:
        proc = subprocess.run(_sudo() + ['umount', str(mnt)],
                              capture_output=True, text=True)
        if proc.returncode != 0:
            gagal('gagal umount partisi rootfs btrfs: '
                  f'{(proc.stdout + proc.stderr).strip()[-300:]}')


def injeksi(image_gz, folder_modul):
    folder = pathlib.Path(folder_modul)
    manifest_file = folder / 'manifest.json'
    if not manifest_file.exists():
        gagal(f'{manifest_file} tidak ada; langkah compile driver '
              '8189es/fs belum jalan atau gagal')
    manifest = json.loads(manifest_file.read_text())
    uts = manifest['utsrelease']
    for nama in ('8189es', '8189fs'):
        if not (folder / f'{nama}.ko').exists():
            gagal(f'{nama}.ko tidak ada di {folder}')
    with tempfile.TemporaryDirectory() as td:
        kerja = pathlib.Path(td)
        img = kerja / 'image.img'
        with gzip.open(image_gz, 'rb') as src, open(img, 'wb') as dst:
            shutil.copyfileobj(src, dst, 1 << 20)
        rootfs = None
        for offset, ukuran in partisi(img):
            calon = kerja / 'partisi.img'
            with open(img, 'rb') as src, open(calon, 'wb') as dst:
                src.seek(offset)
                sisa = ukuran
                while sisa > 0:
                    chunk = src.read(min(1 << 20, sisa))
                    if not chunk:
                        break
                    dst.write(chunk)
                    sisa -= len(chunk)
            fs = deteksi_fs(calon)
            if fs == 'btrfs':
                # Packaging ophub terkini: rootfs btrfs, debugfs
                # tidak bisa membacanya; tanam lewat loop mount.
                if tanam_btrfs(calon, folder, manifest, uts, kerja):
                    rootfs = (offset, ukuran, calon)
                    break
                continue
            if fs == 'ext' and uts in daftar(calon, '/lib/modules'):
                rootfs = (offset, ukuran, calon)
                break
        if rootfs is None:
            gagal(f'partisi rootfs dengan lib/modules/{uts} tidak '
                  'ditemukan di image; kernel image tidak sama dengan '
                  'kernel hasil compile driver')
        offset, ukuran, partisi_file = rootfs
        if deteksi_fs(partisi_file) == 'btrfs':
            with open(partisi_file, 'rb') as src, \
                    open(img, 'r+b') as dst:
                dst.seek(offset)
                shutil.copyfileobj(src, dst, 1 << 20)
            tmp_gz = kerja / 'image-baru.img.gz'
            with open(img, 'rb') as src, gzip.open(tmp_gz, 'wb') as dst:
                shutil.copyfileobj(src, dst, 1 << 20)
            shutil.move(tmp_gz, image_gz)
            print(f'Driver 8189es/fs tertanam di {image_gz} '
                  f'(lib/modules/{uts}/{SUBDIR}/, partisi btrfs), '
                  'gerbang image lulus')
            return
        dasar = f'/lib/modules/{uts}'
        jalur = dasar
        for bagian in SUBDIR.split('/'):
            jalur += '/' + bagian
            debugfs(partisi_file, f'mkdir {jalur}', tulis=True)
        for nama in ('8189es', '8189fs'):
            tanam_satu(partisi_file, folder / f'{nama}.ko',
                       f'{dasar}/{SUBDIR}/{nama}.ko')
        perbarui_teks(
            partisi_file, f'{dasar}/modules.dep',
            [f'{SUBDIR}/{nama}.ko: {DEP}' for nama in ('8189es', '8189fs')],
            kerja)
        perbarui_teks(
            partisi_file, f'{dasar}/modules.alias',
            [f"alias {manifest['modul'][nama]['alias']} {nama}"
             for nama in ('8189es', '8189fs')], kerja)
        # Gerbang: baca kembali dari partisi, bukan dari folder compile.
        for nama in ('8189es', '8189fs'):
            kembali = kerja / f'{nama}-kembali.ko'
            if not ambil(partisi_file, f'{dasar}/{SUBDIR}/{nama}.ko',
                         kembali):
                gagal(f'{nama}.ko tidak terbaca kembali dari image')
            data = kembali.read_bytes()
            m = re.search(rb'vermagic=([^\x00]+)', data)
            vermagic = m.group(1).decode(errors='replace').strip() if m else ''
            if vermagic != manifest['vermagic']:
                gagal(f'vermagic {nama}.ko di image {vermagic!r} != '
                      f"manifest {manifest['vermagic']!r}")
        for berkas, wajib in (
                ('modules.dep', ('8189es.ko', '8189fs.ko')),
                ('modules.alias', ('8189es', '8189fs'))):
            lokal = kerja / berkas
            if not ambil(partisi_file, f'{dasar}/{berkas}', lokal):
                gagal(f'{berkas} tidak terbaca kembali dari image')
            isi = lokal.read_text(errors='replace')
            for kata in wajib:
                if kata not in isi:
                    gagal(f'{berkas} di image tidak menyebut {kata}')
        with open(partisi_file, 'rb') as src, open(img, 'r+b') as dst:
            dst.seek(offset)
            shutil.copyfileobj(src, dst, 1 << 20)
        tmp_gz = kerja / 'image-baru.img.gz'
        with open(img, 'rb') as src, gzip.open(tmp_gz, 'wb') as dst:
            shutil.copyfileobj(src, dst, 1 << 20)
        shutil.move(tmp_gz, image_gz)
    print(f'Driver 8189es/fs tertanam di {image_gz} '
          f'(lib/modules/{uts}/{SUBDIR}/), gerbang image lulus')


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--modules', default='wifi-8189',
                    help='folder hasil scripts/build-8189.py')
    ap.add_argument('images', nargs='+', help='image .img.gz hasil packaging')
    args = ap.parse_args(argv)
    if shutil.which('debugfs') is None:
        gagal('debugfs (paket e2fsprogs) tidak ditemukan di runner')
    for image in args.images:
        injeksi(image, args.modules)
    return 0


if __name__ == '__main__':
    sys.exit(main())
