#!/usr/bin/env python3
"""Tanam package DzaWrt terbaru ke rootfs HG680P.

Builder STB terhubung ke Builder Package: saat build, script ini
mengambil release package per versi OpenWrt yang sama dari repo
Builder Package (tag latest-package-<versi>), memilih format yang
cocok (.ipk untuk 24.10.8, .apk untuk 25.12.6), memverifikasi
SHA256 terhadap SHA256SUMS.txt release, lalu menanam file package ke
rootfs di /root/dzawrt-packages/ beserta skrip first-boot
/etc/uci-defaults/99-zz-dzawrt-packages yang memasangnya offline
saat boot pertama (dependensi sudah ikut di packages.txt rootfs).

Pilihan package diatur lewat --pilih panel_dzawrt,jarviswrt,
optimasi_starlink,control_manager atau env DZAWRT_PILIH_PACKAGE
dengan isi sama (panel_dzawrt = dzawrt, jarviswrt = jarviswrt,
optimasi_starlink = optimasi-starlink + luci-app-optimasi-starlink,
control_manager = control-manager + luci-app-control-manager).
Tanpa --pilih/env, semuanya ditanam (perilaku lama). Semua mati
(--pilih kosong) berarti
release tidak diunduh sama sekali dan tanam lama dibuang.

Bila release package belum ada, build STB tetap lanjut dengan
peringatan jelas di log, tanpa package tertanam. Set
DZAWRT_PACKAGES=wajib untuk menggagalkan build dalam keadaan itu,
atau DZAWRT_PACKAGES=off untuk mematikan penanaman.
"""
import hashlib, io, json, os, pathlib, re, sys, tarfile, tempfile
import urllib.error, urllib.request

UA = {'User-Agent': 'DzaWrt-Builder/1.0',
      'Accept': 'application/vnd.github+json'}
REPO = os.environ.get('DZAWRT_PACKAGE_REPO',
                      'Wongkeren/DzaWrt-Builder-Package-OpenWrt')
API = os.environ.get('DZAWRT_PACKAGE_API', 'https://api.github.com')
GROUPS = {
    'panel_dzawrt': ('dzawrt',),
    'jarviswrt': ('jarviswrt',),
    'optimasi_starlink': ('optimasi-starlink', 'luci-app-optimasi-starlink'),
    'control_manager': ('control-manager', 'luci-app-control-manager'),
}
WANTED = tuple(pkg for pkgs in GROUPS.values() for pkg in pkgs)


def wanted_for(pilih):
    """Daftar package dari pilihan grup; pilih None = semua."""
    if pilih is None:
        return WANTED
    unknown = [x for x in pilih if x not in GROUPS]
    if unknown:
        raise ValueError(f'pilihan package tidak dikenal: {unknown}')
    return tuple(pkg for grup in pilih for pkg in GROUPS[grup])


def parse_pilih(argv):
    """Ambil --pilih a,b,c dari argv; kembalikan (pilih, sisa argv).

    pilih None bila tidak disebut, [] bila disebut kosong.
    """
    pilih, rest, i = None, [], 0
    while i < len(argv):
        arg = argv[i]
        if arg == '--pilih':
            i += 1
            value = argv[i] if i < len(argv) else ''
            pilih = [x for x in value.split(',') if x]
        elif arg.startswith('--pilih='):
            pilih = [x for x in arg.split('=', 1)[1].split(',') if x]
        else:
            rest.append(arg)
        i += 1
    if pilih is None and 'DZAWRT_PILIH_PACKAGE' in os.environ:
        pilih = [x for x in os.environ['DZAWRT_PILIH_PACKAGE'].split(',')
                 if x]
    return pilih, rest

INSTALL_SCRIPT = '''#!/bin/sh
# Pasang package DzaWrt tertanam (offline, dependensi sudah di rootfs).
# Satu-satu per berkas: satu package gagal tidak menggagalkan yang lain.
# Sesudah pasang: cache LuCI dibersihkan dan rpcd/uhttpd di-restart agar
# objek ubus (mis. optimasi-starlink, controlmanager) terdaftar;
# tanpa itu LuCI tampil
# RPCError "Object not found" (terbukti Flippy 2026-12-21: postinst
# rpcd restart berjalan saat rpcd belum hidup di boot pertama).
# Gagal pasang/verifikasi -> exit 1, berkas uci-defaults ini TIDAK
# dihapus sistem dan dicoba lagi boot berikutnya (dulu selalu exit 0,
# kegagalan hilang diam-diam dan tidak pernah dicoba ulang).
LOG=/root/dzawrt-packages/install.log
mkdir -p /root/dzawrt-packages
rc=0
{
echo "== Pasang package DzaWrt $(date) =="
found=0
for f in /root/dzawrt-packages/*.apk /root/dzawrt-packages/*.ipk; do
  [ -f "$f" ] || continue
  found=1
  case "$f" in
    *.apk) apk add --allow-untrusted "$f" ;;
    *.ipk) opkg install "$f" ;;
  esac
  st=$?
  echo "pasang $f rc=$st"
  [ "$st" = 0 ] || rc=1
done
[ "$found" = 1 ] || { echo "tidak ada package tertanam"; rc=1; }
# Verifikasi hasil pasang sesuai berkas yang tertanam.
for f in /root/dzawrt-packages/luci-app-optimasi-starlink*; do
  [ -f "$f" ] || continue
  [ -x /usr/libexec/rpcd/optimasi-starlink ] && [ -x /usr/bin/optimasi-starlink ] || {
    echo "VERIFIKASI GAGAL: backend optimasi-starlink tidak terpasang"; rc=1; }
done
for f in /root/dzawrt-packages/luci-app-control-manager*; do
  [ -f "$f" ] || continue
  [ -x /usr/bin/controlmanager ] || {
    echo "VERIFIKASI GAGAL: backend control-manager tidak terpasang"; rc=1; }
done
for f in /root/dzawrt-packages/dzawrt-*; do
  [ -f "$f" ] || continue
  [ -x /usr/bin/dzawrt ] || { echo "VERIFIKASI GAGAL: panel dzawrt"; rc=1; }
done
for f in /root/dzawrt-packages/jarviswrt-*; do
  [ -f "$f" ] || continue
  command -v jarviswrt >/dev/null 2>&1 || {
    echo "VERIFIKASI GAGAL: jarviswrt"; rc=1; }
done
rm -f /tmp/luci-indexcache.*
rm -rf /tmp/luci-modulecache
/etc/init.d/rpcd restart 2>/dev/null || /etc/init.d/rpcd reload 2>/dev/null
/etc/init.d/uhttpd reload 2>/dev/null
echo "== Selesai rc=$rc =="
} >> "$LOG" 2>&1
exit $rc
'''


def ext_for(version):
    if version.startswith('25.'):
        return 'apk'
    if version.startswith('24.'):
        return 'ipk'
    raise ValueError(f'versi OpenWrt {version} tidak didukung, '
                     'pilih 24.10.8 atau 25.12.6')


def fetch(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


def select_assets(release, version, wanted=WANTED):
    """Pilih asset package format cocok dari JSON release GitHub."""
    ext = ext_for(version)
    picked = {}
    for asset in release.get('assets', []):
        name = asset.get('name', '')
        if not name.endswith('.' + ext):
            continue
        for pkg in wanted:
            # Cocok dari awal nama file: luci-app-optimasi-starlink
            # tidak tertukar dengan optimasi-starlink, begitu pula
            # luci-app-control-manager dengan control-manager.
            if re.match(rf'{re.escape(pkg)}[-_]', name):
                if pkg not in picked or name > picked[pkg]['name']:
                    picked[pkg] = asset
    return picked


def download_packages(version, dest, wanted=WANTED):
    """Unduh package release per versi; kembalikan daftar Path."""
    tag = f'latest-package-{version}'
    url = f'{API}/repos/{REPO}/releases/tags/{tag}'
    release = json.loads(fetch(url))
    picked = select_assets(release, version, wanted)
    if not picked:
        raise RuntimeError(f'release {tag} tidak berisi package '
                           f'.{ext_for(version)} yang dikenal')
    sums = {}
    for asset in release.get('assets', []):
        if asset.get('name') == 'SHA256SUMS.txt':
            text = fetch(asset['browser_download_url']).decode()
            for line in text.splitlines():
                parts = line.split()
                if len(parts) == 2:
                    sums[parts[1].lstrip('*')] = parts[0]
    files = []
    for pkg in wanted:
        asset = picked.get(pkg)
        if not asset:
            print(f'PERINGATAN: package {pkg} tidak ada di release {tag}')
            continue
        data = fetch(asset['browser_download_url'])
        digest = hashlib.sha256(data).hexdigest()
        expected = sums.get(asset['name'])
        if expected and digest != expected:
            raise RuntimeError(f'SHA256 {asset["name"]} tidak cocok')
        out = dest / asset['name']
        out.write_bytes(data)
        print(f'Package tertanam: {asset["name"]} sha256={digest}')
        files.append(out)
    return files


def inject(rootfs_path, package_files, with_script=True):
    """Tulis ulang rootfs.tar.gz dengan package + skrip first-boot."""
    rootfs_path = pathlib.Path(rootfs_path)
    tmp = rootfs_path.with_suffix('.tmp.gz')
    with tarfile.open(rootfs_path, 'r:gz') as src, \
            tarfile.open(tmp, 'w:gz') as dst:
        for member in src:
            if member.name.rstrip('/') in (
                    'root/dzawrt-packages',
                    'etc/uci-defaults/99-zz-dzawrt-packages') or \
                    member.name.startswith('root/dzawrt-packages/'):
                continue
            f = src.extractfile(member) if member.isfile() else None
            dst.addfile(member, f)
        for pf in package_files:
            data = pf.read_bytes()
            info = tarfile.TarInfo(f'root/dzawrt-packages/{pf.name}')
            info.size = len(data)
            info.mode = 0o644
            dst.addfile(info, io.BytesIO(data))
        if with_script:
            script = INSTALL_SCRIPT.encode()
            info = tarfile.TarInfo('etc/uci-defaults/99-zz-dzawrt-packages')
            info.size = len(script)
            info.mode = 0o755
            dst.addfile(info, io.BytesIO(script))
    tmp.replace(rootfs_path)


def main(argv):
    pilih, rest = parse_pilih(argv[1:])
    version, rootfs = rest[0], rest[1]
    wanted = wanted_for(pilih)
    if not wanted:
        print('Semua package DzaWrt mati: release tidak diunduh, '
              'tanam lama dibuang.')
        inject(rootfs, [], with_script=False)
        return 0
    print(f'Package DzaWrt terpilih: {", ".join(wanted)}')
    mode = os.environ.get('DZAWRT_PACKAGES', 'auto').lower()
    if mode == 'off':
        print('Penanaman package dimatikan (DZAWRT_PACKAGES=off)')
        return 0
    try:
        with tempfile.TemporaryDirectory() as td:
            files = download_packages(version, pathlib.Path(td), wanted)
            if not files:
                raise RuntimeError('tidak ada package terunduh')
            inject(rootfs, files)
        print(f'{len(files)} package DzaWrt tertanam di {rootfs}')
        return 0
    except Exception as e:
        msg = (f'PERINGATAN: package DzaWrt tidak tertanam '
               f'(release Builder Package {version}): {e}')
        if mode == 'wajib':
            print(msg)
            return 1
        print(msg)
        print('Build STB lanjut tanpa package tertanam.')
        return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
