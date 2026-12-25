#!/usr/bin/env python3
"""Compile driver WiFi RTL8189ES/FS (8189es + 8189fs) mengikuti kernel.

Modul 8189es.ko/8189fs.ko (RTL8189ES/FS, SDIO) tidak ada di tarball
kernel ophub/Flippy, jadi builder meng-compile-nya sendiri dari
source publik berlisensi GPL-2.0 (jwrdegoede/rtl8189ES_linux: branch
master untuk 8189es, branch rtl8189fs untuk 8189fs, commit + SHA256
archive terpaku di bawah) terhadap header kernel yang sama persis
dengan kernel terpilih (sub-paket header-*.tar.gz di dalam tarball
kernel upstream). Hasilnya vermagic sama persis dengan modul bawaan
kernel itu; gerbang di sini membandingkannya dengan vermagic
cfg80211.ko dari tarball yang sama dan menggagalkan build dengan
pesan jelas bila tidak sama, alias SDIO salah, atau compile gagal.
Tidak ada image yang diterbitkan sambil mengklaim dukungan RTL8189ES/FS
didukung padahal drivernya tidak ikut.

Dua penyesuaian header yang terbukti perlu di runner x86_64:
- Host tools di header (scripts/basic/fixdep, scripts/mod/modpost)
  adalah binary aarch64, jadi dibangun ulang dari source-nya dengan
  compiler host.
- .config kernel membekukan CONFIG_CC_HAS_MIN_FUNCTION_ALIGNMENT=y
  (kernel dibangun GCC 15); compiler runner yang lebih tua tidak
  mengenal -fmin-function-alignment, jadi penanda itu dinonaktifkan
  di salinan header agar Makefile jatuh ke -falign-functions.
  Vermagic tidak berubah oleh penyesuaian ini.

CONFIG_CONCURRENT_MODE dinonaktifkan di Makefile kedua driver
sebelum compile: concurrent mode memunculkan dua PHY/interface
dari satu chip dan AP OpenWrt freeze di HG680P pantat hitam
(terbukti hardware 2026-12-25, K1b/K6 satu wlan0). Argumen
build asli dipertahankan persis: CONFIG_POWER_SAVING=n
CONFIG_RTW_DEBUG=n CONFIG_80211W=y (tanpa argumen ini driver
salah-compile power-saving ON dan tidak boot, K1).

EXPORT_SYMBOL di kedua driver dinonaktifkan sebelum compile: kedua
modul mengekspor simbol rtw_* yang sama dan tidak ada pemakai
eksternalnya, jadi menonaktifkannya mencegah bentrok bila kedua
modul termuat bersamaan; hanya chip yang benar-benar ada yang bind
lewat ID SDIO-nya.

Keluaran di folder --out: 8189es.ko, 8189fs.ko, manifest.json
(sumber/cabang/versi kernel, utsrelease, vermagic, SHA256 modul).
Penanaman ke image dilakukan scripts/inject-8189-image.py sesudah
packaging, karena packaging mengganti lib/modules.
"""
import argparse, hashlib, importlib.util, io, json, os, pathlib, re
import shutil, subprocess, sys, tarfile, urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
UA = {'User-Agent': 'DzaWrt-Builder-STB-HG680P'}
# Source driver publik GPL-2.0, commit + SHA256 archive terpaku.
DRIVER = {
    '8189es': {
        'commit': 'd4303dc9e9c7a61bf96dd3183645f365aedc8f0c',
        'sha256': '544933e991b5499ff09b720351d7a74bb63bf38accab9ccb'
                  '940c1f514be349bd',
        'alias': 'sdio:c*v024Cd8179*',
        'make': ('CONFIG_POWER_SAVING=n', 'CONFIG_RTW_DEBUG=n',
                 'CONFIG_80211W=y'),
    },
    '8189fs': {
        'commit': '13bbdbc750bfaa37ff47dff063edcc857fad0584',
        'sha256': '491dcdf85f1050fc75cf33058f5636bdf6d259852f8bd4c5'
                  '64aa7475cc207aea',
        'alias': 'sdio:c*v024CdF179*',
        'make': ('CONFIG_POWER_SAVING=n', 'CONFIG_RTW_DEBUG=n',
                 'CONFIG_80211W=y'),
    },
}
REPO_DRIVER = 'jwrdegoede/rtl8189ES_linux'


def gagal(pesan):
    sys.exit(f'ERROR driver 8189es/fs: {pesan}')


def unduh(url, tujuan, sha256=None):
    req = urllib.request.Request(url, headers=UA)
    h = hashlib.sha256()
    with urllib.request.urlopen(req, timeout=300) as r, \
            open(tujuan, 'wb') as f:
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
            f.write(chunk)
    if sha256 and h.hexdigest() != sha256:
        gagal(f'SHA256 {tujuan} tidak cocok: {h.hexdigest()} != {sha256}')
    return h.hexdigest()


def asset_kernel(sumber, cabang):
    """Asset tarball kernel terbaru cabang terpilih dari upstream."""
    spec = importlib.util.spec_from_file_location(
        'cek_kernel', ROOT / 'scripts/cek-kernel.py')
    cek = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cek)
    tag = cek.TAG[sumber]
    try:
        data = cek.baca_release(tag)
    except Exception as e:
        gagal(f'gagal membaca Release kernel {tag}: {e}')
    asset = cek.pilih_asset(data.get('assets', []), cabang)
    if asset is None:
        gagal(f'kernel {sumber} cabang {cabang} tidak ada di upstream; '
              'driver 8189es/fs tidak bisa di-compile mengikuti kernel '
              'yang tidak ada. Pilih cabang kernel lain.')
    return asset


def anggota_tar(tar, pola):
    for m in tar.getmembers():
        if re.search(pola, m.name):
            return m
    return None


def vermagic_dari_ko(data):
    m = re.search(rb'vermagic=([^\x00]+)', data)
    return m.group(1).decode(errors='replace').strip() if m else ''


def siapkan_header(tarball, kerja):
    """Ekstrak header kernel + vermagic cfg80211 bawaan dari tarball."""
    with tarfile.open(tarball, 'r:gz') as tar:
        header_m = anggota_tar(tar, r'/header-[^/]+\.tar\.gz$')
        modules_m = anggota_tar(tar, r'/modules-[^/]+\.tar\.gz$')
        if header_m is None:
            gagal('tarball kernel tidak membawa sub-paket header-*.tar.gz; '
                  'driver 8189es/fs tidak bisa di-compile mengikuti '
                  'kernel ini. Pilih sumber/cabang kernel lain.')
        if modules_m is None:
            gagal('tarball kernel tidak membawa sub-paket modules-*.tar.gz')
        header_tgz = kerja / 'header.tar.gz'
        header_tgz.write_bytes(tar.extractfile(header_m).read())
        modules_tgz = kerja / 'modules.tar.gz'
        modules_tgz.write_bytes(tar.extractfile(modules_m).read())
    header = kerja / 'header'
    header.mkdir()
    with tarfile.open(header_tgz, 'r:gz') as tar:
        tar.extractall(header, filter='data')
    uts = ''
    uts_file = header / 'include/generated/utsrelease.h'
    if uts_file.exists():
        m = re.search(r'UTS_RELEASE "([^"]+)"', uts_file.read_text())
        uts = m.group(1) if m else ''
    if not uts:
        gagal('utsrelease kernel tidak terbaca dari header')
    vermagic_bawaan = ''
    with tarfile.open(modules_tgz, 'r:gz') as tar:
        cfg = anggota_tar(tar, r'/cfg80211\.ko$')
        if cfg is not None:
            vermagic_bawaan = vermagic_dari_ko(tar.extractfile(cfg).read())
    if not vermagic_bawaan:
        gagal('vermagic cfg80211.ko bawaan kernel tidak terbaca')
    if not vermagic_bawaan.startswith(uts + ' '):
        gagal(f'vermagic bawaan {vermagic_bawaan!r} tidak diawali '
              f'utsrelease {uts!r}')
    return header, uts, vermagic_bawaan


def sesuaikan_header(header):
    """Host tools x86_64 + flag alignment yang dikenal compiler runner."""
    for nama in ('.config', 'include/config/auto.conf'):
        p = header / nama
        if p.exists():
            p.write_text(re.sub(
                r'^CONFIG_CC_HAS_MIN_FUNCTION_ALIGNMENT=y$',
                '# CONFIG_CC_HAS_MIN_FUNCTION_ALIGNMENT is not set',
                p.read_text(), flags=re.M))
    cc = os.environ.get('HOSTCC', 'cc')
    perintah = [
        [cc, '-O2', '-I', str(header / 'scripts/include'),
         '-o', str(header / 'scripts/basic/fixdep'),
         str(header / 'scripts/basic/fixdep.c')],
        [cc, '-O2', '-I', str(header / 'scripts/mod'),
         '-I', str(header / 'scripts/include'),
         '-o', str(header / 'scripts/mod/modpost'),
         str(header / 'scripts/mod/modpost.c'),
         str(header / 'scripts/mod/file2alias.c'),
         str(header / 'scripts/mod/sumversion.c'),
         str(header / 'scripts/mod/symsearch.c')],
    ]
    for cmd in perintah:
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            gagal('gagal membangun ulang host tools header: '
                  + (proc.stderr.strip()[-500:] or cmd[0]))


def nonaktifkan_export_symbol(folder):
    """Hapus baris EXPORT_SYMBOL* agar dua modul tidak bentrok simbol."""
    diubah = 0
    for path in folder.rglob('*'):
        if path.suffix not in ('.c', '.h') or not path.is_file():
            continue
        teks = path.read_text(errors='replace')
        baru, n = re.subn(r'(?m)^\s*EXPORT_SYMBOL(_GPL)?\([^;]*\);\s*$',
                          '/* EXPORT_SYMBOL dinonaktifkan DzaWrt */', teks)
        if n:
            path.write_text(baru)
            diubah += n
    return diubah


def nonaktifkan_concurrent_mode(folder):
    """Comment -DCONFIG_CONCURRENT_MODE di Makefile driver.

    Gagal jelas bila barisnya tidak ditemukan: image tidak boleh
    terbit dengan driver concurrent yang terbukti freeze.
    """
    diubah = 0
    for path in folder.rglob('Makefile*'):
        if not path.is_file():
            continue
        teks = path.read_text(errors='replace')
        baru, n = re.subn(
            r'(?m)^(\s*[^#\n]*-DCONFIG_CONCURRENT_MODE[^\n]*)$',
            r'# \1  # DzaWrt: concurrent mode OFF (satu radio)',
            teks)
        if n:
            path.write_text(baru)
            diubah += n
    if not diubah:
        gagal('baris -DCONFIG_CONCURRENT_MODE tidak ditemukan di '
              'Makefile driver; concurrent mode tidak bisa '
              'dinonaktifkan dengan pasti')
    return diubah


def compile_driver(nama, info, header, kerja, keluar):
    arsip = kerja / f'{nama}.tar.gz'
    url = (f'https://github.com/{REPO_DRIVER}/archive/'
           f"{info['commit']}.tar.gz")
    unduh(url, arsip, info['sha256'])
    sumber = kerja / nama
    sumber.mkdir()
    with tarfile.open(arsip, 'r:gz') as tar:
        for m in tar.getmembers():
            bagian = m.name.split('/', 1)
            if len(bagian) < 2 or not bagian[1]:
                continue
            m.name = bagian[1]
            tar.extract(m, sumber, filter='data')
    n = nonaktifkan_export_symbol(sumber)
    c = nonaktifkan_concurrent_mode(sumber)
    print(f'{nama}: source {info["commit"][:12]} SHA256 cocok, '
          f'{n} EXPORT_SYMBOL dinonaktifkan, '
          f'{c} baris CONFIG_CONCURRENT_MODE dinonaktifkan')
    cross = os.environ.get('CROSS_COMPILE', 'aarch64-linux-gnu-')
    if shutil.which(cross + 'gcc') is None:
        gagal(f'compiler {cross}gcc tidak ditemukan; pasang paket '
              'gcc-aarch64-linux-gnu dan bc di runner sebelum langkah ini')
    cmd = ['make', f'-j{os.cpu_count() or 2}', 'ARCH=arm64',
           f'CROSS_COMPILE={cross}', f'KSRC={header}', *info['make']]
    proc = subprocess.run(cmd, cwd=sumber, capture_output=True, text=True)
    ko = sumber / f'{nama}.ko'
    if proc.returncode != 0 or not ko.exists():
        ekor = '\n'.join((proc.stdout + proc.stderr).splitlines()[-25:])
        gagal(f'compile {nama} gagal untuk kernel ini. Ekor log:\n{ekor}')
    data = ko.read_bytes()
    if b'__ksymtab' in data:
        gagal(f'{nama}.ko masih mengekspor simbol (__ksymtab ada); '
              'risiko bentrok rtw_* antar modul')
    alias = re.findall(rb'alias=([^\x00]+)', data)
    alias = [a.decode(errors='replace') for a in alias]
    if info['alias'] not in alias:
        gagal(f"{nama}.ko alias SDIO {alias}, seharusnya {info['alias']}")
    tujuan = keluar / f'{nama}.ko'
    tujuan.write_bytes(data)
    return {'file': tujuan.name,
            'sha256': hashlib.sha256(data).hexdigest(),
            'vermagic': vermagic_dari_ko(data),
            'alias': info['alias'],
            'concurrent_mode': False,
            'make': list(info['make']),
            'commit': info['commit']}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--sumber', choices=('ophub', 'flippy'), default='ophub')
    ap.add_argument('--kernel', default='6.12.y')
    ap.add_argument('--out', default='wifi-8189')
    ap.add_argument('--work', default='.8189-work')
    args = ap.parse_args(argv)
    kerja = pathlib.Path(args.work).resolve()
    keluar = pathlib.Path(args.out).resolve()
    if kerja.exists():
        shutil.rmtree(kerja)
    kerja.mkdir(parents=True)
    keluar.mkdir(parents=True, exist_ok=True)
    asset = asset_kernel(args.sumber, args.kernel)
    digest = (asset.get('digest') or '').removeprefix('sha256:') or None
    print(f"Kernel {args.sumber} {args.kernel}: {asset['name']}")
    tarball = kerja / asset['name']
    sha = unduh(asset['browser_download_url'], tarball, digest)
    print(f'Tarball kernel SHA256={sha}')
    header, uts, vermagic_bawaan = siapkan_header(tarball, kerja)
    print(f'utsrelease={uts} vermagic bawaan={vermagic_bawaan}')
    sesuaikan_header(header)
    modul = {}
    for nama, info in DRIVER.items():
        hasil = compile_driver(nama, info, header, kerja, keluar)
        if hasil['vermagic'] != vermagic_bawaan:
            gagal(f"vermagic {nama}.ko {hasil['vermagic']!r} != vermagic "
                  f"kernel {vermagic_bawaan!r}; modul akan ditolak kernel")
        modul[nama] = hasil
        print(f"{nama}.ko OK vermagic={hasil['vermagic']} "
              f"sha256={hasil['sha256']}")
    manifest = {
        'sumber_kernel': args.sumber,
        'cabang_kernel': args.kernel,
        'file_kernel': asset['name'],
        'sha256_kernel': sha,
        'utsrelease': uts,
        'vermagic': vermagic_bawaan,
        'modul': modul,
    }
    (keluar / 'manifest.json').write_text(
        json.dumps(manifest, indent=2) + '\n')
    print(f'Driver 8189es/fs siap di {keluar} untuk kernel {uts}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
