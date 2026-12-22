#!/usr/bin/env python3
"""Tanam package DzaWrt terbaru (release Builder Package per versi) ke rootfs, dipasang offline saat boot pertama.
.ipk 24.10.8 / .apk 25.12.6, SHA256 diverifikasi; pilihan lewat --pilih/env DZAWRT_PILIH_PACKAGE.
Release belum ada: build lanjut dengan peringatan (DZAWRT_PACKAGES=wajib menggagalkan, =off mematikan)."""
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
    """Ambil --pilih a,b,c; pilih None bila tak disebut, [] bila kosong."""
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
# Pasang package DzaWrt tertanam satu-satu (offline); satu gagal tidak menggagalkan yang lain.
# Sesudah pasang restart rpcd/uhttpd agar objek ubus terdaftar (tanpa itu LuCI RPCError).
# Gagal -> exit 1 agar uci-defaults ini dicoba lagi boot berikutnya.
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
            # tidak tertukar dengan optimasi-starlink.
            if re.match(rf'{re.escape(pkg)}[-_]', name):
                if pkg not in picked or name > picked[pkg]['name']:
                    picked[pkg] = asset
    return picked


def list_releases():
    """Semua Release Builder Package (halaman API sampai habis)."""
    releases = []
    for page in range(1, 11):
        url = f'{API}/repos/{REPO}/releases?per_page=100&page={page}'
        batch = json.loads(fetch(url))
        if not batch:
            break
        releases.extend(batch)
        if len(batch) < 100:
            break
    return releases


def release_candidates(releases, version):
    """Release package versi ini: tag unik baru + tag latest lama.

    Urut terbaru dulu menurut tanggal terbit.
    """
    prefix = f'package-{version}-'
    legacy = f'latest-package-{version}'
    picked = [r for r in releases
              if not r.get('draft')
              and (r.get('tag_name', '').startswith(prefix)
                   or r.get('tag_name') == legacy)]
    return sorted(picked,
                  key=lambda r: (r.get('published_at') or
                                 r.get('created_at') or '',
                                 r.get('tag_name', '')),
                  reverse=True)


def newest_asset(releases, version, pkg, ext):
    """Asset package dari Release terbaru yang memuatnya."""
    for release in release_candidates(releases, version):
        best = None
        for asset in release.get('assets', []):
            name = asset.get('name', '')
            if name.endswith('.' + ext) and \
                    re.match(rf'{re.escape(pkg)}[-_]', name):
                if best is None or name > best['name']:
                    best = asset
        if best is not None:
            return release, best
    return None, None


def release_sums(release):
    sums = {}
    for asset in release.get('assets', []):
        if asset.get('name') == 'SHA256SUMS.txt':
            text = fetch(asset['browser_download_url']).decode()
            for line in text.splitlines():
                parts = line.split()
                if len(parts) == 2:
                    sums[parts[1].lstrip('*')] = parts[0]
    return sums


def download_packages(version, dest, wanted=WANTED):
    """Unduh package terbaru per versi dari Release bertag unik.

    Tiap package diambil dari Release terbaru yang memuatnya, jadi
    run package tunggal tidak menutupi package lain. SHA256 wajib
    cocok dengan SHA256SUMS.txt Release asal.
    """
    ext = ext_for(version)
    releases = list_releases()
    if not release_candidates(releases, version):
        raise RuntimeError(
            f'belum ada Release package-{version}-<tanggal>-run<id> '
            f'atau latest-package-{version}; jalankan Builder '
            'Package dulu sampai hijau')
    files = []
    for pkg in wanted:
        release, asset = newest_asset(releases, version, pkg, ext)
        if asset is None:
            print(f'PERINGATAN: package {pkg} tidak ada di Release '
                  f'package {version} mana pun')
            continue
        data = fetch(asset['browser_download_url'])
        digest = hashlib.sha256(data).hexdigest()
        expected = release_sums(release).get(asset['name'])
        if not expected:
            raise RuntimeError(
                f'SHA256SUMS.txt Release {release["tag_name"]} '
                f'tidak memuat {asset["name"]}')
        if digest != expected:
            raise RuntimeError(f'SHA256 {asset["name"]} tidak cocok')
        out = dest / asset['name']
        out.write_bytes(data)
        print(f'Package tertanam: {asset["name"]} '
              f'dari Release {release["tag_name"]} sha256={digest}')
        files.append(out)
    return files


def inject(rootfs_path, package_files, with_script=True):
    """Tulis ulang rootfs.tar.gz dengan package + skrip boot pertama."""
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
