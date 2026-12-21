#!/usr/bin/env python3
"""Minta rootfs targz ke ASU resmi OpenWrt lalu unduh hasilnya.

Pilihan build sama dengan workflow dan builder DzaWrt: WiFi
internal, aplikasi Nikki/OpenClash/Tomato/AdGuard Home,
panel DzaWrt, JarvisWrt, Optimasi Starlink, Control Manager,
dan manajer modem
(wwand atau ModemManager, tidak pernah dua-duanya). modemdata
selalu ikut pada cabang 25. Pilihan benar-benar dihormati:
WiFi mati berarti tanpa package WiFi dan tanpa patch wifi-on,
aplikasi mati berarti tidak ditanam, dan package DzaWrt mati
berarti release package tidak diunduh. Nikki/OpenClash tersedia .apk cabang 25 dan .ipk upstream
cabang 24; wwand hanya .apk cabang 25 dan memilihnya pada
24 gagal jelas di sini, sebelum ASU dihubungi. Versi yang
didukung hanya 24.10.8 dan 25.12.6. Mode --dry-run mencetak rencana
JSON tanpa jaringan.

Catatan kegagalan run pertama (2026-12-20): ASU selesai membangun,
tetapi unduhan dari /store/ ditolak HTTP 403 karena urllib bawaan
Python tidak mengirim User-Agent. Semua permintaan di sini wajib
membawa User-Agent DzaWrt-Builder, unduhan dicoba ulang beberapa
kali, dan SHA256 hasil unduhan diverifikasi terhadap laporan ASU.
"""
import argparse, hashlib, json, pathlib, subprocess, sys, time
import urllib.error, urllib.request

UA = {'User-Agent': 'DzaWrt-Builder/1.0'}
ROOT = pathlib.Path(__file__).resolve().parents[1]
WIFI_PACKAGES = ('rtl8188fu-firmware', 'wpad-mbedtls', 'iw', 'wifi-scripts')
WWAND_DEPS = ('ucode-mod-struct', 'ucode-mod-digest', 'kmod-rmnet')
MODEMMANAGER_PACKAGES = ('modemmanager', 'luci-proto-modemmanager')
APP_DEPS = {
    'nikki': ('ip-full', 'kmod-dummy', 'kmod-inet-diag', 'kmod-nft-socket',
              'kmod-nft-tproxy', 'kmod-tun', 'yq'),
    'openclash': ('ip-full', 'kmod-tun', 'luci-compat', 'ruby', 'ruby-yaml',
                  'unzip', 'kmod-nft-tproxy', 'kmod-inet-diag'),
    'tomato': ('kmod-tun',),
    'adguard': ('adguardhome', 'luci-app-adguardhome'),
    'optimasi_starlink': ('sqm-scripts', 'kmod-sched-cake'),
    'jarviswrt': ('tailscale',),
    # Dependensi Control Manager (Makefile package-nya): sebagian
    # sudah di packages.txt dasar, dedup menjaga tidak dobel; daftar
    # ini memastikan lengkap hanya saat pilihan ini menyala.
    'control_manager': ('dnsmasq-full', 'nftables', 'https-dns-proxy',
                        'curl', 'ca-bundle', 'jsonfilter',
                        'coreutils-timeout'),
}
APPS = ('nikki', 'openclash', 'tomato', 'adguard',
        'panel_dzawrt', 'jarviswrt', 'optimasi_starlink',
        'control_manager')


def bool_arg(value):
    v = str(value).strip().lower()
    if v in ('true', '1', 'yes', 'on'):
        return True
    if v in ('false', '0', 'no', 'off', ''):
        return False
    raise argparse.ArgumentTypeError(f'nilai boolean tidak dikenal: {value}')


def parse_args(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument('--version', default='25.12.6')
    p.add_argument('--out', default='rootfs.tar.gz')
    p.add_argument('--wifi-internal', type=bool_arg, default=True)
    p.add_argument('--nikki', type=bool_arg, default=False)
    p.add_argument('--openclash', type=bool_arg, default=False)
    p.add_argument('--tomato', type=bool_arg, default=False)
    p.add_argument('--adguard', type=bool_arg, default=False)
    p.add_argument('--panel-dzawrt', type=bool_arg, default=True)
    p.add_argument('--jarviswrt', type=bool_arg, default=False)
    p.add_argument('--optimasi-starlink', type=bool_arg, default=False)
    p.add_argument('--control-manager', type=bool_arg, default=False)
    p.add_argument('--manajer-modem', choices=('wwand', 'modemmanager'),
                   default='wwand')
    p.add_argument('--dry-run', action='store_true',
                   help='cetak rencana JSON tanpa jaringan')
    return p.parse_args(argv)


def validate(a):
    """Gagal jelas sebelum ASU: versi tak didukung / wwand di 24."""
    if a.version not in ('24.10.8', '25.12.6'):
        sys.exit(f'Versi OpenWrt {a.version} tidak didukung. '
                 'Pilih 24.10.8 atau 25.12.6.')
    if a.version.startswith('25.'):
        return
    if a.manajer_modem == 'wwand':
        sys.exit('wwand hanya tersedia cabang 25 (.apk) dari feed '
                 f'resminya, tidak bisa untuk OpenWrt {a.version}. '
                 'Pilih manajer modem modemmanager, atau pakai 25.12.6. '
                 'Nikki/OpenClash tetap bisa di 24 lewat .ipk upstream.')


def asu_packages(a):
    packages = (ROOT / 'openwrt/hg680p/packages.txt').read_text().split()
    packages = list(dict.fromkeys(packages))
    if not a.wifi_internal:
        packages = [x for x in packages if x not in WIFI_PACKAGES]
    if a.manajer_modem == 'modemmanager':
        packages = [x for x in packages if x not in WWAND_DEPS]
        packages += MODEMMANAGER_PACKAGES
    else:
        packages += WWAND_DEPS
    for app in APP_DEPS:
        if getattr(a, app):
            packages += APP_DEPS[app]
    packages = list(dict.fromkeys(packages))
    # Konflik yang sudah terbukti: ip-full menang, dnsmasq-full menang.
    if 'ip-full' in packages:
        packages = [x for x in packages if x not in ('ip-tiny', 'ip-bridge', 'ip')]
    if 'dnsmasq-full' in packages:
        packages = [x for x in packages if x != 'dnsmasq']
    return packages


def pilih_package(a):
    pilih = []
    if a.panel_dzawrt:
        pilih.append('panel_dzawrt')
    if a.jarviswrt:
        pilih.append('jarviswrt')
    if a.optimasi_starlink:
        pilih.append('optimasi_starlink')
    if a.control_manager:
        pilih.append('control_manager')
    return pilih


def apps_plan(a):
    proc = subprocess.run(
        [sys.executable, str(ROOT / 'scripts/inject-apps.py'), a.version,
         '--dry-run', '--nikki', str(a.nikki).lower(),
         '--openclash', str(a.openclash).lower(),
         '--tomato', str(a.tomato).lower(),
         '--manajer-modem', a.manajer_modem],
        capture_output=True, text=True)
    if proc.returncode != 0:
        sys.exit(proc.stderr.strip() or proc.stdout.strip())
    return json.loads(proc.stdout)


def plan(a):
    validate(a)
    return {
        'version': a.version,
        'wifi_internal': a.wifi_internal,
        'patch_wifi_on': a.wifi_internal,
        'aplikasi': {app: getattr(a, app) for app in APPS},
        'manajer_modem': a.manajer_modem,
        'packages_asu': asu_packages(a),
        'package_tertanam': pilih_package(a),
        'tanam_aplikasi': apps_plan(a),
    }


def fetch_json(url, payload=None, timeout=60):
    headers = dict(UA)
    data = None
    if payload is not None:
        data = json.dumps(payload).encode()
        headers['Content-Type'] = 'application/json'
    req = urllib.request.Request(url, data=data, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        raw = e.read() or b'{}'
        try:
            return e.code, json.loads(raw)
        except json.JSONDecodeError:
            return e.code, {'detail': raw.decode(errors='replace')[:500]}


def download(url, out, sha256=None):
    last = None
    for attempt in range(1, 6):
        try:
            req = urllib.request.Request(url, headers=UA)
            h = hashlib.sha256()
            with urllib.request.urlopen(req, timeout=300) as r, \
                    open(out, 'wb') as f:
                while True:
                    chunk = r.read(1 << 20)
                    if not chunk:
                        break
                    h.update(chunk)
                    f.write(chunk)
            if sha256 and h.hexdigest() != sha256:
                raise ValueError(f'SHA256 tidak cocok: {h.hexdigest()} != {sha256}')
            print(f'Rootfs terunduh: {out} sha256={h.hexdigest()}')
            return
        except Exception as e:
            last = e
            print(f'Unduhan percobaan {attempt} gagal: {e}')
            time.sleep(10 * attempt)
    sys.exit(f'Gagal mengunduh rootfs dari {url}: {last}')


def run_step(label, cmd):
    print(label)
    if subprocess.run(cmd).returncode != 0:
        sys.exit(f'{label} gagal')


def main(argv=None):
    a = parse_args(argv)
    rencana = plan(a)  # validasi cabang 25 sebelum ASU
    if a.dry_run:
        print(json.dumps(rencana, indent=2))
        return 0
    print('Pilihan build:', json.dumps(
        {k: rencana[k] for k in ('version', 'wifi_internal', 'aplikasi',
                                 'manajer_modem')}, ensure_ascii=False))
    packages = rencana['packages_asu']
    # Workaround ASU 25.12.x openwrt:section.
    if a.version.startswith('25.12.'):
        packages = ['-libustream-mbedtls'] + [
            'libustream-mbedtls20201210' if x == 'libustream-mbedtls' else x
            for x in packages]
    defaults = (ROOT / 'openwrt/hg680p/uci-defaults.sh').read_text()
    assert len(defaults.encode()) <= 40960
    payload = {
        'distro': 'openwrt', 'version': a.version, 'target': 'armsr/armv8',
        'profile': 'generic', 'packages': packages, 'diff_packages': True,
        'defaults': defaults, 'filesystem': 'targz',
        'client': 'DzaWrt-Builder/1.0',
    }
    status, body = fetch_json('https://sysupgrade.openwrt.org/api/v1/build', payload)
    print('ASU HTTP', status, str(body.get('detail'))[:200])
    request_hash = body.get('request_hash') or body.get('requestHash')
    if not request_hash:
        sys.exit('ASU tidak memberi request_hash: ' + json.dumps(body)[:2000])
    for i in range(120):
        images = body.get('images') or []
        rootfs = next((x for x in images
                       if x.get('filesystem') == 'targz'
                       or str(x.get('name', '')).endswith('targz-rootfs.tar.gz')),
                      None)
        if rootfs and str(body.get('detail', '')).lower() == 'done':
            bin_dir = body.get('bin_dir', '')
            prefix = bin_dir if bin_dir.startswith('store/') else 'store/' + bin_dir
            url = rootfs.get('url') or (
                'https://sysupgrade.openwrt.org/' + prefix + '/' + rootfs['name'])
            print('Download rootfs', url)
            download(url, a.out, rootfs.get('sha256'))
            pathlib.Path(a.out + '.json').write_text(json.dumps(body, indent=2))
            if a.wifi_internal:
                run_step('Tanam patch wifi-on',
                         [sys.executable, str(ROOT / 'scripts/inject-wifi-on.py'),
                          a.out])
            else:
                print('WiFi internal mati: patch wifi-on tidak ditanam')
            run_step('Tanam Tiny File Manager',
                     [sys.executable, str(ROOT / 'scripts/inject-tinyfm.py'),
                      a.out])
            run_step('Tanam package DzaWrt terpilih',
                     [sys.executable, str(ROOT / 'scripts/inject-packages.py'),
                      a.version, a.out, '--pilih', ','.join(pilih_package(a))])
            run_step('Tanam aplikasi terpilih',
                     [sys.executable, str(ROOT / 'scripts/inject-apps.py'),
                      a.version, a.out, '--nikki', str(a.nikki).lower(),
                      '--openclash', str(a.openclash).lower(),
                      '--tomato', str(a.tomato).lower(),
                      '--manajer-modem', a.manajer_modem])
            return 0
        if str(body.get('detail', '')).lower() in ('failed', 'failure', 'error'):
            sys.exit('ASU gagal: ' + json.dumps(body)[:4000])
        print(i, body.get('detail'), body.get('queue_position'))
        time.sleep(20)
        status, body = fetch_json(
            f'https://sysupgrade.openwrt.org/api/v1/build/{request_hash}')
    sys.exit('Timeout menunggu ASU')


if __name__ == '__main__':
    sys.exit(main())
