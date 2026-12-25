#!/usr/bin/env python3
"""Tanam 8189fs.ko ke image hasil packaging.

Packaging mengganti lib/modules di rootfs dengan modul kernel
terpilih, jadi driver RTL8189FS hasil compile
(scripts/build-8189.py) ditanam sesudah packaging, langsung ke
partisi rootfs di dalam image .img.gz. Partisi ext4 ditulis
memakai debugfs (e2fsprogs) tanpa mount; partisi btrfs (hasil
packaging ophub terkini, mkfs.btrfs) ditulis lewat loop mount
(sudo bila bukan root, tersedia di runner). Yang ditanam:

- lib/modules/<utsrelease>/kernel/drivers/net/wireless/realtek/8189/
  8189fs.ko
- baris modules.dep (dependensi cfg80211 + rfkill) dan
  modules.alias (alias SDIO) bila belum ada

Pemilih driver di rootfs (wifi-driver.sh, patch wifi-on)
memuat hanya modul yang cocok ID SDIO sesudah enumerasi.
Autoload etc/modules.d/{8189es,8189fs,rtl8188fu,s9082c,ssv6051}
dihapus sesudah packaging (autoload 8189es pernah memblokir
registrasi 8189fs; s9082c/ssv6051 pengganggu SDIO), alias SDIO
di dalam .ko dinetralkan seluruhnya (alias=sdio:c*v024CdF179*
-> alias=xxxx..., panjang sama; mengganti awalan saja tidak
cukup karena depmod tetap mengindeks sisa ID perangkatnya dan
gerbang alias.bin menangkapnya, terbukti workflow run #38)
supaya depmod tidak menanam ulang alias autoload, lalu
indeks modul diregenerasi dengan depmod (menghapus .bin saja
membuat modprobe nama gagal, terbukti hardware 2026-12-24).
Mode --intree (kernel 6.18): driver 8189fs bawaan kernel dipakai,
tanpa compile/tanam eksternal; postprocess yang sama berlaku.
Gerbang akhir membaca kembali image. Gagal di sini menggagalkan
build dengan pesan jelas.
"""
import argparse, gzip, json, os, pathlib, re, shutil, struct
import subprocess, sys, tempfile

SUBDIR = 'kernel/drivers/net/wireless/realtek/8189'
DEP = 'kernel/net/wireless/cfg80211.ko kernel/net/rfkill/rfkill.ko'
AUTOLOAD_HAPUS = ('8189es', '8189fs', 'rtl8188fu', 's9082c', 'ssv6051')


def lumpuhkan_alias(data):
    # Netralkan seluruh nilai alias SDIO, bukan hanya awalannya:
    # depmod mengindeks alias=xxxx:c*v024CdF179* apa adanya ke
    # modules.alias.bin, jadi ID perangkatnya harus ikut hilang.
    # Panjang dipertahankan agar offset ELF tidak bergeser.
    return re.sub(rb'alias=sdio:[^\x00]*',
                  lambda m: b'alias=' + b'x' * (len(m.group()) - 6),
                  data)


def jalankan_depmod(basis, uts, sudo=False):
    if shutil.which('depmod') is None:
        gagal('depmod (paket kmod) tidak ditemukan di runner')
    cmd = (_sudo() if sudo else []) + ['depmod', '-b', str(basis), uts]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        gagal(f'depmod gagal untuk {uts}: '
              f'{(proc.stdout + proc.stderr).strip()[-300:]}')
    dasar = pathlib.Path(basis) / 'lib/modules' / uts
    for binf in ('modules.alias.bin', 'modules.dep.bin'):
        if not (dasar / binf).exists():
            gagal(f'{binf} tidak ada sesudah depmod')
    abin = (dasar / 'modules.alias.bin').read_bytes()
    for pola in (b'024Cd8179', b'024CdF179', b'024cd8179', b'024cdf179'):
        if pola in abin:
            gagal(f'alias SDIO 8189 {pola} masih di modules.alias.bin')
    dbin = (dasar / 'modules.dep.bin').read_bytes()
    if b'8189fs' not in dbin:
        gagal('8189fs tidak ada di modules.dep.bin sesudah depmod')


def gagal(pesan):
    sys.exit(f'ERROR tanam driver 8189fs ke image: {pesan}')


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


def postprocess_mnt(mnt, uts, folder, manifest, tulis):
    """Hapus autoload, netralkan alias, depmod. mnt = rootfs terpasang."""
    dasar = mnt / 'lib/modules' / uts
    for nama in AUTOLOAD_HAPUS:
        p = mnt / 'etc/modules.d' / nama
        if p.exists() or p.is_symlink():
            tulis(['rm', '-f', str(p)])
            print(f'hapus etc/modules.d/{nama} (autoload pengganggu)')
    if folder is not None:
        tujuan = dasar / SUBDIR
        tulis(['mkdir', '-p', str(tujuan)])
        for nama in ('8189fs',):
            data = lumpuhkan_alias((folder / f'{nama}.ko').read_bytes())
            lokal = tujuan.parent / f'{nama}.ko.tmp-dzawrt'
            # Tulis lewat tee sudo: partisi milik root di runner.
            tulis(['tee', str(tujuan / f'{nama}.ko')],
                  masukan=data.decode('latin1'))
            tulis(['ln', '-sf', f'{SUBDIR}/{nama}.ko',
                   str(dasar / f'{nama}.ko')])
    else:
        # In-tree 6.18: netralkan alias .ko bawaan kernel di tempat.
        ditemukan = []
        for ko in dasar.rglob('8189*.ko'):
            if ko.is_symlink():
                continue
            data = ko.read_bytes()
            if b'alias=sdio:' in data:
                tulis(['tee', str(ko)],
                      masukan=lumpuhkan_alias(data).decode('latin1'))
            ditemukan.append(ko.name)
        if '8189fs.ko' not in ditemukan:
            gagal(f'8189fs.ko in-tree tidak ditemukan di lib/modules/{uts}; '
                  'kernel ini tidak membawa driver in-tree')
        print(f'driver in-tree ditemukan: {sorted(ditemukan)}')
    jalankan_depmod(mnt, uts, sudo=True)
    # Gerbang baca kembali.
    for nama in AUTOLOAD_HAPUS:
        if (mnt / 'etc/modules.d' / nama).exists():
            gagal(f'etc/modules.d/{nama} masih ada sesudah postprocess')
    if folder is not None:
        for nama in ('8189fs',):
            data = (dasar / SUBDIR / f'{nama}.ko').read_bytes()
            if b'alias=sdio:' in data:
                gagal(f'alias SDIO {nama}.ko belum dinetralkan')
            m = re.search(rb'vermagic=([^\x00]+)', data)
            vermagic = (m.group(1).decode(errors='replace').strip()
                        if m else '')
            if vermagic != manifest['vermagic']:
                gagal(f'vermagic {nama}.ko di image {vermagic!r} != '
                      f"manifest {manifest['vermagic']!r}")
    dep = (dasar / 'modules.dep').read_text(errors='replace')
    if '8189fs.ko' not in dep:
        gagal('modules.dep tidak menyebut 8189fs.ko sesudah depmod')
    alias = (dasar / 'modules.alias').read_text(errors='replace')
    if re.search(r'alias\s+sdio:\S*\s+8189fs\s*$', alias, re.M):
        gagal('modules.alias masih memuat alias SDIO 8189')


def tanam_btrfs(partisi_file, folder, manifest, uts, kerja):
    """Postprocess partisi btrfs lewat loop mount.

    uts None (mode in-tree): utsrelease diambil dari satu-satunya
    folder lib/modules/<uts> di rootfs. Mengembalikan True bila
    partisi ini rootfs yang dicari, False bila bukan.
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
        # masukan str latin1 = byte mentah .ko lewat tee.
        data = masukan.encode('latin1') if isinstance(masukan, str) else masukan
        proc = subprocess.run(_sudo() + args, input=data,
                              capture_output=True)
        if proc.returncode != 0:
            gagal(f'gagal menulis ke partisi rootfs btrfs '
                  f'({" ".join(args)}): '
                  f'{(proc.stdout + proc.stderr).decode(errors="replace").strip()[-300:]}')

    try:
        if uts is None:
            modul_dir = mnt / 'lib/modules'
            calon = [d.name for d in modul_dir.iterdir() if d.is_dir()] \
                if modul_dir.is_dir() else []
            if len(calon) != 1:
                return False
            uts = calon[0]
        if not (mnt / 'lib/modules' / uts).is_dir():
            return False
        postprocess_mnt(mnt, uts, folder, manifest, tulis)
        subprocess.run(['sync'], capture_output=True)
        return True
    finally:
        proc = subprocess.run(_sudo() + ['umount', str(mnt)],
                              capture_output=True, text=True)
        if proc.returncode != 0:
            gagal('gagal umount partisi rootfs btrfs: '
                  f'{(proc.stdout + proc.stderr).strip()[-300:]}')


def postprocess_ext(partisi_file, uts, folder, manifest, kerja):
    """Postprocess rootfs ext lewat debugfs + depmod pohon terekstrak."""
    dasar = f'/lib/modules/{uts}'
    for nama in AUTOLOAD_HAPUS:
        debugfs(partisi_file, f'rm /etc/modules.d/{nama}', tulis=True)
    if folder is not None:
        jalur = dasar
        for bagian in SUBDIR.split('/'):
            jalur += '/' + bagian
            debugfs(partisi_file, f'mkdir {jalur}', tulis=True)
        for nama in ('8189fs',):
            lokal = kerja / f'{nama}-netral.ko'
            lokal.write_bytes(
                lumpuhkan_alias((folder / f'{nama}.ko').read_bytes()))
            tanam_satu(partisi_file, lokal, f'{dasar}/{SUBDIR}/{nama}.ko')
    # Ekstrak pohon modul, depmod di sana, tulis kembali indeksnya.
    pohon = kerja / 'pohon'
    (pohon / 'lib/modules').mkdir(parents=True)
    proc = debugfs(partisi_file,
                   f'rdump {dasar} {pohon}/lib/modules')
    if not (pohon / 'lib/modules' / uts).is_dir():
        gagal(f'pohon modul {dasar} gagal diekstrak dari rootfs ext: '
              f'{(proc.stdout + proc.stderr).strip()[-300:]}')
    if folder is None:
        ditemukan = []
        for ko in (pohon / 'lib/modules' / uts).rglob('8189*.ko'):
            if ko.is_symlink():
                continue
            data = ko.read_bytes()
            if b'alias=sdio:' in data:
                ko.write_bytes(lumpuhkan_alias(data))
                rel = ko.relative_to(pohon).as_posix()
                tanam_satu(partisi_file, ko, '/' + rel)
            ditemukan.append(ko.name)
        if '8189fs.ko' not in ditemukan:
            gagal(f'8189fs.ko in-tree tidak ditemukan di lib/modules/{uts}')
    jalankan_depmod(pohon, uts)
    for berkas in ('modules.dep', 'modules.alias', 'modules.dep.bin',
                   'modules.alias.bin', 'modules.symbols',
                   'modules.symbols.bin', 'modules.builtin.bin',
                   'modules.builtin.alias.bin', 'modules.devname',
                   'modules.softdep'):
        lokal = pohon / 'lib/modules' / uts / berkas
        if lokal.exists():
            tanam_satu(partisi_file, lokal, f'{dasar}/{berkas}')
    # Gerbang baca kembali.
    sisa = daftar(partisi_file, '/etc/modules.d')
    for nama in AUTOLOAD_HAPUS:
        if nama in sisa:
            gagal(f'etc/modules.d/{nama} masih ada sesudah postprocess')
    if folder is not None:
        for nama in ('8189fs',):
            kembali = kerja / f'{nama}-kembali.ko'
            if not ambil(partisi_file, f'{dasar}/{SUBDIR}/{nama}.ko',
                         kembali):
                gagal(f'{nama}.ko tidak terbaca kembali dari image')
            data = kembali.read_bytes()
            if b'alias=sdio:' in data:
                gagal(f'alias SDIO {nama}.ko belum dinetralkan')
            m = re.search(rb'vermagic=([^\x00]+)', data)
            vermagic = (m.group(1).decode(errors='replace').strip()
                        if m else '')
            if vermagic != manifest['vermagic']:
                gagal(f'vermagic {nama}.ko di image {vermagic!r} != '
                      f"manifest {manifest['vermagic']!r}")


def injeksi(image_gz, folder_modul, intree=False):
    if intree:
        folder, manifest, uts = None, None, None
    else:
        folder = pathlib.Path(folder_modul)
        manifest_file = folder / 'manifest.json'
        if not manifest_file.exists():
            gagal(f'{manifest_file} tidak ada; langkah compile driver '
                  '8189fs belum jalan atau gagal')
        manifest = json.loads(manifest_file.read_text())
        uts = manifest['utsrelease']
        for nama in ('8189fs',):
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
                if tanam_btrfs(calon, folder, manifest, uts, kerja):
                    rootfs = (offset, ukuran, calon)
                    break
                continue
            if fs == 'ext':
                modul = daftar(calon, '/lib/modules')
                if uts is not None and uts in modul:
                    rootfs = (offset, ukuran, calon)
                    break
                if uts is None and len(modul) == 1:
                    uts = modul[0]
                    rootfs = (offset, ukuran, calon)
                    break
        if rootfs is None:
            gagal('partisi rootfs dengan lib/modules'
                  + (f'/{uts}' if uts else '')
                  + ' tidak ditemukan di image')
        offset, ukuran, partisi_file = rootfs
        if deteksi_fs(partisi_file) == 'ext':
            postprocess_ext(partisi_file, uts, folder, manifest, kerja)
        with open(partisi_file, 'rb') as src, open(img, 'r+b') as dst:
            dst.seek(offset)
            shutil.copyfileobj(src, dst, 1 << 20)
        tmp_gz = kerja / 'image-baru.img.gz'
        with open(img, 'rb') as src, gzip.open(tmp_gz, 'wb') as dst:
            shutil.copyfileobj(src, dst, 1 << 20)
        shutil.move(tmp_gz, image_gz)
    mode = 'in-tree' if intree else 'eksternal noconcurrent'
    print(f'Driver 8189 {mode} terpostprocess di {image_gz} '
          f'(autoload pengganggu dihapus, alias dinetralkan, '
          f'depmod diregenerasi), gerbang image lulus')


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--modules', default='wifi-8189',
                    help='folder hasil scripts/build-8189.py')
    ap.add_argument('--intree', action='store_true',
                    help='kernel 6.18: pakai 8189fs in-tree, '
                         'tanpa compile/tanam eksternal')
    ap.add_argument('images', nargs='+', help='image .img.gz hasil packaging')
    args = ap.parse_args(argv)
    if shutil.which('debugfs') is None:
        gagal('debugfs (paket e2fsprogs) tidak ditemukan di runner')
    for image in args.images:
        injeksi(image, args.modules, intree=args.intree)
    return 0


if __name__ == '__main__':
    sys.exit(main())
