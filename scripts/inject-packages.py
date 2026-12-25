#!/usr/bin/env python3
"""Tanam package DzaWrt terbaru (release Builder Package per versi) ke rootfs, dipasang offline saat boot pertama.
.ipk 24.10.8 / .apk 25.12.7, SHA256 diverifikasi; pilihan lewat --pilih/env DZAWRT_PILIH_PACKAGE.
Package terpilih wajib tertanam: gagal unduh = build gagal jelas (DZAWRT_PACKAGES=longgar peringatan saja, =off mematikan)."""
import hashlib, io, json, os, pathlib, re, sys, tarfile, tempfile, time
import urllib.parse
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
# Sesudah pasang rpcd di-reload agar objek ubus terdaftar (tanpa itu LuCI RPCError).
# Gagal -> exit 1, penanda .installed tidak ditulis, dicoba lagi
# boot berikutnya oleh init S99.
LOG=/root/dzawrt-packages/install.log
mkdir -p /root/dzawrt-packages
rc=0
{
echo "== Pasang package DzaWrt $(date) =="
found=0
# Urutan dependensi dulu: mesin optimasi-starlink sebelum LuCI-nya,
# agar pasang offline satu-satu tidak gagal dependensi di boot pertama.
files=""
for pat in 'dzawrt-*' 'jarviswrt-*' 'optimasi-starlink-*' \
           'luci-app-optimasi-starlink-*' '*.apk' '*.ipk'; do
  for f in /root/dzawrt-packages/$pat; do
    [ -f "$f" ] || continue
    case " $files " in *" $f "*) ;; *) files="$files $f" ;; esac
  done
done
for f in $files; do
  found=1
  case "$f" in
    # Timeout + stdin tertutup wajib: install/postinst yang
    # menggantung tidak boleh menahan installer tanpa batas.
    *.apk) timeout 300 apk add --allow-untrusted --force-non-repository "$f" </dev/null ;;
    *.ipk) timeout 300 opkg install "$f" </dev/null ;;
  esac
  st=$?
  echo "pasang $f rc=$st"
  [ "$st" = 0 ] || rc=1
done
[ "$found" = 1 ] || { echo "tidak ada package tertanam"; rc=1; }
[ -f /usr/libexec/rpcd/optimasi-starlink ] && \
  chmod 755 /usr/libexec/rpcd/optimasi-starlink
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
# Backend rpcd wajib executable; mode 644 membuat rpcd melewati
# plugin dan LuCI RPCError Object not found.
[ -f /usr/libexec/rpcd/optimasi-starlink ] && \
  chmod 755 /usr/libexec/rpcd/optimasi-starlink
rm -f /tmp/luci-indexcache.*
rm -rf /tmp/luci-modulecache
# rpcd cukup reload/SIGHUP, JANGAN restart (mematikan ubus/sesi).
# Di uci-defaults rpcd biasanya belum jalan; ia memindai plugin
# saat start sesudahnya. Verifikasi objek hanya bila rpcd hidup.
pidof rpcd >/dev/null 2>&1 && timeout 10 /etc/init.d/rpcd reload </dev/null 2>/dev/null
for f in /root/dzawrt-packages/luci-app-optimasi-starlink*; do
  [ -f "$f" ] || continue
  if pidof rpcd >/dev/null 2>&1 && \
     ! timeout 5 ubus list optimasi-starlink </dev/null >/dev/null 2>&1; then
    for p in $(pidof rpcd 2>/dev/null); do kill -HUP "$p" 2>/dev/null; done
    sleep 1
    timeout 5 ubus list optimasi-starlink </dev/null >/dev/null 2>&1 || {
      echo "VERIFIKASI GAGAL: objek ubus optimasi-starlink"; rc=1; }
  fi
done
pidof uhttpd >/dev/null 2>&1 && timeout 10 /etc/init.d/uhttpd reload </dev/null 2>/dev/null
echo "== Selesai rc=$rc =="
} >> "$LOG" 2>&1
exit $rc
'''

# Installer TIDAK jalan di uci-defaults/S10boot: tahap itu sebelum
# network (S20) dan LuCI (S50), satu postinst menggantung membuat
# LAN/LuCI tidak pernah naik (terbukti NanoPi run #16/#17). Installer
# jalan sebagai init S99 di latar belakang sesudah network/LuCI,
# boot selesai tanpa menunggu; gagal dicoba lagi boot berikutnya.
# flock berbatas waktu (flock -w, cadangan flock -n bila -w tidak
# didukung): antrean installer tidak menunggu tanpa batas. fd 9
# ditutup untuk installer (9>&-) agar daemon anak postinst tidak
# mewarisi kunci flock. Timeout keras installer tetap 900 detik.
# Gagal: dicatat di log, penanda tidak ditulis, exit jujur dari
# subshell latar belakang, dicoba lagi boot berikutnya; start()
# sendiri selalu kembali 0 agar boot/LuCI tidak tertahan.
INIT = """#!/bin/sh /etc/rc.common
START=99
STOP=10
start() {
  [ -f /etc/dzawrt-firstboot/packages.installed ] && return 0
  (
    exec 9>/tmp/dzawrt-firstboot.lock
    if ! flock -w "${DZAWRT_FLOCK_WAIT:-2700}" 9 2>/dev/null && \\
       ! flock -n 9 2>/dev/null; then
      mkdir -p /root/dzawrt-packages
      echo "$(date) GAGAL ambil flock installer, dicoba lagi boot berikutnya" >> /root/dzawrt-packages/install.log
      exit 1
    fi
    [ -f /etc/dzawrt-firstboot/packages.installed ] && exit 0
    sleep "${DZAWRT_INSTALL_DELAY:-20}"; nice -n 10 timeout "${DZAWRT_INSTALL_TIMEOUT:-900}" /usr/libexec/dzawrt-firstboot-packages </dev/null 9>&-
    rc=$?
    if [ "$rc" = 0 ]; then
      mkdir -p /etc/dzawrt-firstboot
      touch /etc/dzawrt-firstboot/packages.installed
      # Bersihkan sisa installer di /root sesudah sukses.
      # dzawrt.sh dipertahankan: penyelamat lewat SSH bila LuCI error.
      rm -rf /root/dzawrt-packages
    else
      mkdir -p /root/dzawrt-packages
      echo "$(date) GAGAL pasang package rc=$rc, penanda tidak ditulis, dicoba lagi boot berikutnya" >> /root/dzawrt-packages/install.log
    fi
    exit $rc
  ) </dev/null >/dev/null 2>&1 &
  return 0
}
"""


def ext_for(version):
    if version.startswith('25.'):
        return 'apk'
    if version.startswith('24.'):
        return 'ipk'
    raise ValueError(f'versi OpenWrt {version} tidak didukung, '
                     'pilih 24.10.8 atau 25.12.7')


TOKEN = os.environ.get('GH_TOKEN') or os.environ.get('GITHUB_TOKEN') or ''
WEB = os.environ.get('DZAWRT_PACKAGE_WEB', 'https://github.com')
SLEEP = time.sleep


def fetch(url):
    """Unduh dengan retry/backoff; token workflow hanya ke API GitHub.

    Rate limit API tanpa token (403) tidak boleh menghilangkan package:
    jalur utama halaman Release web, API hanya cadangan bertoken.
    """
    headers = {'User-Agent': UA['User-Agent']}
    if url.startswith(API):
        headers['Accept'] = UA['Accept']
        if TOKEN:
            headers['Authorization'] = f'Bearer {TOKEN}'
    retries = int(os.environ.get('DZAWRT_FETCH_RETRIES', '4'))
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code not in (403, 429, 500, 502, 503, 504) \
                    or attempt >= retries:
                raise
            ra = e.headers.get('Retry-After')
            wait = min(60, int(ra)) if ra is not None else \
                (2, 5, 10, 20)[min(attempt, 3)]
            print(f'Unduh {url} HTTP {e.code}, coba lagi '
                  f'{attempt + 1}/{retries} sesudah {wait} detik')
            SLEEP(wait)
        except urllib.error.URLError:
            if attempt >= retries:
                raise
            SLEEP((2, 5, 10, 20)[min(attempt, 3)])


def releases_via_web(version):
    """Daftar Release package dari halaman web + expanded_assets.

    Tanpa GitHub API, jadi tidak kena rate limit API. Tag unik
    package-<versi>-<tanggal>-run<id> diurutkan terbaru dulu,
    tag latest lama terakhir.
    """
    html = fetch(f'{WEB}/{REPO}/releases').decode('utf-8', 'replace')
    tags = sorted(set(re.findall(
        rf'package-{re.escape(version)}-[0-9]{{8}}-[0-9]{{6}}-run[0-9]+-[0-9]+',
        html)), reverse=True)
    if f'latest-package-{version}' in html:
        tags.append(f'latest-package-{version}')
    releases = []
    for tag in tags:
        page = fetch(f'{WEB}/{REPO}/releases/expanded_assets/{tag}') \
            .decode('utf-8', 'replace')
        assets = []
        for href in re.findall(r'href="([^"]*/releases/download/[^"]+)"',
                               page):
            name = urllib.parse.unquote(href.rsplit('/', 1)[-1])
            url = href if href.startswith('http') else WEB + href
            if all(a['name'] != name for a in assets):
                assets.append({'name': name,
                               'browser_download_url': url})
        if assets:
            releases.append({'tag_name': tag, 'assets': assets,
                             'draft': False, 'published_at': ''})
    return releases


def list_releases(version=None):
    """Release package: halaman web dulu, API bertoken cadangan."""
    if version:
        try:
            releases = releases_via_web(version)
            if release_candidates(releases, version):
                return releases
            print('Halaman Release web kosong untuk versi ini, '
                  'coba GitHub API')
        except Exception as e:
            print(f'Halaman Release web gagal ({e}), coba GitHub API')
    releases = []
    for page in range(1, 11):
        batch = json.loads(fetch(
            f'{API}/repos/{REPO}/releases?per_page=100&page={page}'))
        if not batch:
            break
        releases.extend(batch)
        if len(batch) < 100:
            break
    return releases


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
                  key=lambda r: (r.get('tag_name', '').startswith(prefix),
                                 r.get('published_at') or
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
    releases = list_releases(version)
    if not release_candidates(releases, version):
        raise RuntimeError(
            f'belum ada Release package-{version}-<tanggal>-run<id> '
            f'atau latest-package-{version}; jalankan Builder '
            'Package dulu sampai hijau')
    files = []
    for pkg in wanted:
        release, asset = newest_asset(releases, version, pkg, ext)
        if asset is None:
            raise RuntimeError(
                f'package {pkg} tidak ada di Release package '
                f'{version} mana pun')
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
                    'etc/uci-defaults/99-zz-dzawrt-packages',
                    'usr/libexec/dzawrt-firstboot-packages',
                    'etc/init.d/dzawrt-firstboot-packages',
                    'etc/rc.d/S99dzawrt-firstboot-packages') or \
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
            for name, text in (
                    ('usr/libexec/dzawrt-firstboot-packages',
                     INSTALL_SCRIPT),
                    ('etc/init.d/dzawrt-firstboot-packages', INIT)):
                data = text.encode()
                info = tarfile.TarInfo(name)
                info.size = len(data)
                info.mode = 0o755
                dst.addfile(info, io.BytesIO(data))
            info = tarfile.TarInfo(
                'etc/rc.d/S99dzawrt-firstboot-packages')
            info.type = tarfile.SYMTYPE
            info.linkname = '../init.d/dzawrt-firstboot-packages'
            info.mode = 0o777
            dst.addfile(info)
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
    mode = os.environ.get('DZAWRT_PACKAGES', 'wajib').lower()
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
        if mode != 'longgar':
            print(msg)
            return 1
        print(msg)
        print('Build STB lanjut tanpa package tertanam.')
        return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
