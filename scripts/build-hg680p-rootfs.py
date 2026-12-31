#!/usr/bin/env python3
"""Susun rootfs targz armsr/armv8 otomatis: ASU resmi dulu,
gagal baru ImageBuilder resmi lokal. Tidak ada pilihan sumber manual saat Run.
Daftar package dan centang sama persis di kedua jalur. Hanya 24.10.8/25.12.7;
wwand khusus 25 (di 24 otomatis beralih ke ModemManager), modemdata selalu
ikut di 25, pilihan mati tidak ditanam.
Wajib User-Agent (tanpa itu unduhan kena 403), SHA256 diverifikasi."""
import argparse
import os, re, hashlib, json, pathlib, shutil, subprocess, sys, tempfile, time
import urllib.error, urllib.request

UA = {'User-Agent': 'DzaWrt-Builder/1.0'}
ROOT = pathlib.Path(__file__).resolve().parents[1]
WIFI_PACKAGES = ('kmod-rtl8xxxu', 'rtl8188fu-firmware', 'wpad-mbedtls',
                 'hostapd-utils', 'wpa-cli', 'iw', 'wifi-scripts')
WWAND_DEPS = ('ucode', 'ucode-mod-fs', 'ucode-mod-rtnl', 'ucode-mod-ubus',
              'ucode-mod-uci', 'ucode-mod-uloop', 'ucode-mod-struct',
              'ucode-mod-digest', 'kmod-rmnet')
MODEMMANAGER_PACKAGES = ('modemmanager', 'luci-proto-modemmanager')
APP_DEPS = {
    'dzatunnel': ('ca-bundle', 'curl', 'firewall4', 'ip-full', 'kmod-dummy',
                  'kmod-inet-diag', 'kmod-nft-socket', 'kmod-nft-tproxy',
                  'kmod-tun', 'yq'),
    'nikki': ('ip-full', 'kmod-dummy', 'kmod-inet-diag', 'kmod-nft-socket',
              'kmod-nft-tproxy', 'kmod-tun', 'yq'),
    'openclash': ('ip-full', 'kmod-tun', 'luci-compat', 'ruby', 'ruby-yaml',
                  'unzip', 'kmod-nft-tproxy', 'kmod-inet-diag'),
    'tomato': ('kmod-tun',),
    'optimasi_starlink': ('sqm-scripts', 'kmod-sched-cake'),
    'jarviswrt': ('tailscale',),
}
APPS = ('dzatunnel', 'nikki', 'openclash', 'tomato', 'adguard',
        'panel_dzawrt', 'jarviswrt', 'optimasi_starlink')
# Pilihan centang ringan: mati = benar-benar tidak masuk rootfs ASU.
PHP_PACKAGES = ('php8', 'php8-cgi', 'php8-fastcgi', 'php8-fpm',
                'php8-mod-session', 'php8-mod-ctype', 'php8-mod-fileinfo',
                'php8-mod-zip', 'php8-mod-iconv', 'php8-mod-mbstring')
ALAT_TAMBAHAN = ('htop', 'nano', 'parted', 'e2fsprogs', 'fdisk', 'lsblk',
                 'resize2fs', 'dosfstools')
ASU_TIMEOUT_MENIT = 75  # antrean ASU resmi bisa lama; dulu 40 menit kurang


def bool_arg(value):
    v = str(value).strip().lower()
    if v in ('true', '1', 'yes', 'on'):
        return True
    if v in ('false', '0', 'no', 'off', ''):
        return False
    raise argparse.ArgumentTypeError(f'nilai boolean tidak dikenal: {value}')


def parse_args(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument('--version', default='25.12.7')
    p.add_argument('--out', default='rootfs.tar.gz')
    p.add_argument('--wifi-internal', type=bool_arg, default=True)
    p.add_argument('--dzatunnel', type=bool_arg, default=False)
    p.add_argument('--nikki', type=bool_arg, default=False)
    p.add_argument('--openclash', type=bool_arg, default=False)
    p.add_argument('--tomato', type=bool_arg, default=False)
    p.add_argument('--adguard', type=bool_arg, default=False)
    p.add_argument('--panel-dzawrt', type=bool_arg, default=True)
    p.add_argument('--jarviswrt', type=bool_arg, default=False)
    p.add_argument('--optimasi-starlink', type=bool_arg, default=False)
    p.add_argument('--tinyfilemanager', type=bool_arg, default=True)
    p.add_argument('--alat-tambahan', type=bool_arg, default=True)
    p.add_argument('--tailscale', type=bool_arg, default=False)
    p.add_argument('--manajer-modem', choices=('wwand', 'modemmanager'),
                   default='wwand')
    # Argumen lama diterima agar workflow aktif versi sebelumnya tetap
    # jalan, tetapi nilainya diabaikan: sumber rootfs selalu otomatis.
    p.add_argument('--partition-mib', type=int, default=1536,
                   help='ukuran partisi rootfs MiB; rootfs lokal '
                        'mengikutinya agar ext4 perantara tidak kekecilan')
    p.add_argument('--sumber-rootfs', default='otomatis',
                   help='diabaikan; selalu otomatis ASU lalu ImageBuilder lokal')
    p.add_argument('--dry-run', action='store_true',
                   help='cetak rencana JSON tanpa jaringan')
    a = p.parse_args(argv)
    a.sumber_rootfs = 'otomatis'
    return a


def validate(a):
    """Versi tak didukung gagal jelas; wwand di 24 otomatis ModemManager.

    Pilihan workflow bersifat statis, jadi wwand tetap bisa terpilih di
    24.10.8. Daripada menggagalkan build, manajer efektif dialihkan ke
    ModemManager (satu-satunya manajer modem di cabang 24) beserta
    auto-fix-nya, sama seperti builder NanoPi R5S.
    """
    # Dropdown workflow statis menyebut patch persis terbaru saat ini
    # (25.12.7 / 24.10.8). Nilai itu minimum, bukan terpaku: saat Run
    # resolver mendeteksi patch stabil terbaru resmi OpenWrt (sama
    # seperti firmware-selector.openwrt.org) yang ASU-nya tersedia,
    # mis. 25.12.8 bila sudah rilis. Deteksi gagal = berhenti jelas,
    # tidak diam-diam memakai versi lama. Cabang polos (25.12/24.10)
    # tetap diterima dengan minimum yang sama.
    m = re.fullmatch(r'(24\.10|25\.12)(?:\.(\d+))?', a.version)
    if not m:
        sys.exit(f'Versi OpenWrt {a.version} tidak didukung. '
                 'Pilih 25.12.7 atau 24.10.8 (patch terbaru terdeteksi '
                 'otomatis saat Run).')
    branch = m.group(1)
    floor = '25.12.7' if branch == '25.12' else '24.10.8'
    minimum = a.version if m.group(2) and int(m.group(2)) > int(floor.split('.')[2]) else floor
    import os
    if getattr(a, 'dry_run', False) and not os.environ.get('DZAWRT_VERSION_LISTING_FILE'):
        a.version = minimum  # dry-run tanpa jaringan: tampilkan minimum
    else:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            'resolver', ROOT / 'scripts/resolve-openwrt-version.py')
        mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
        kind = 'imagebuilder'
        a.version = mod.resolve(branch, minimum, kind, 'armsr-armv8')
    a.manajer_modem_diminta = a.manajer_modem
    a.manajer_modem_otomatis = (
        not a.version.startswith('25.') and a.manajer_modem == 'wwand')
    if a.manajer_modem_otomatis:
        print(f'PERINGATAN: wwand hanya cabang 25; OpenWrt {a.version} '
              'otomatis pakai modemmanager.', file=sys.stderr)
        a.manajer_modem = 'modemmanager'
    return a


def asu_packages(a):
    packages = (ROOT / 'openwrt/hg680p/packages.txt').read_text().split()
    packages = list(dict.fromkeys(packages))
    if not a.wifi_internal:
        packages = [x for x in packages if x not in WIFI_PACKAGES]
    if not a.tinyfilemanager:
        packages = [x for x in packages if x not in PHP_PACKAGES]
    if not a.alat_tambahan:
        packages = [x for x in packages if x not in ALAT_TAMBAHAN]
    if a.manajer_modem == 'modemmanager':
        packages = [x for x in packages if x not in WWAND_DEPS]
        packages += MODEMMANAGER_PACKAGES
    else:
        packages += WWAND_DEPS
    for app in APP_DEPS:
        if getattr(a, app):
            packages += APP_DEPS[app]
    if a.tailscale or a.jarviswrt:
        packages += ('tailscale', 'luci-app-tailscale-community')
    if a.adguard:
        # LuCI AdGuard resmi hanya ada di feed cabang 25; cabang 24
        # memakai LuCI AdGuard Home 24 buatan DzaWrt 1.0.2-r1 tertanam.
        packages += ('adguardhome', 'luci-app-adguardhome') \
            if a.version.startswith('25.') else ('adguardhome',)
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
    return pilih


def apps_plan(a):
    proc = subprocess.run(
        [sys.executable, str(ROOT / 'scripts/inject-apps.py'), a.version,
         '--dry-run', '--dzatunnel', str(a.dzatunnel).lower(), '--nikki', str(a.nikki).lower(),
         '--openclash', str(a.openclash).lower(),
         '--tomato', str(a.tomato).lower(), '--adguard', str(a.adguard).lower(),
         '--manajer-modem', a.manajer_modem_diminta],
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
        'tinyfilemanager': a.tinyfilemanager,
        'alat_tambahan': a.alat_tambahan,
        'tailscale': a.tailscale,
        'manajer_modem': a.manajer_modem,
        'manajer_modem_diminta': a.manajer_modem_diminta,
        'manajer_modem_otomatis': a.manajer_modem_otomatis,
        'sumber_rootfs_rencana': 'asu',
        'sumber_rootfs_cadangan': 'imagebuilder',
        'partition_mib': a.partition_mib,
        'packages_rootfs': asu_packages(a),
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


def pasca_rootfs(a):
    """Tanam patch/package/aplikasi terpilih, sama di semua jalur."""
    if a.wifi_internal:
        run_step('Tanam patch wifi-on',
                 [sys.executable, str(ROOT / 'scripts/inject-wifi-on.py'), a.out])
    else:
        print('WiFi internal mati: patch wifi-on tidak ditanam')
    if a.tinyfilemanager:
        run_step('Tanam Tiny File Manager',
                 [sys.executable, str(ROOT / 'scripts/inject-tinyfm.py'), a.out])
    else:
        print('Tiny File Manager mati: PHP dan file TinyFM tidak ditanam.')
    run_step('Tanam package DzaWrt terpilih',
             [sys.executable, str(ROOT / 'scripts/inject-packages.py'),
              a.version, a.out, '--pilih', ','.join(pilih_package(a))])
    run_step('Tanam aplikasi terpilih',
             [sys.executable, str(ROOT / 'scripts/inject-apps.py'),
              a.version, a.out, '--dzatunnel', str(a.dzatunnel).lower(), '--nikki', str(a.nikki).lower(),
              '--openclash', str(a.openclash).lower(),
              '--tomato', str(a.tomato).lower(),
              '--adguard', str(a.adguard).lower(),
              '--manajer-modem', a.manajer_modem_diminta])


def rootfs_asu(a, packages):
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
    for i in range(ASU_TIMEOUT_MENIT * 3):  # cek tiap 20 detik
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
            print('Download rootfs ASU', url)
            download(url, a.out, rootfs.get('sha256'))
            pathlib.Path(a.out + '.json').write_text(json.dumps(body, indent=2))
            return
        if str(body.get('detail', '')).lower() in ('failed', 'failure', 'error'):
            sys.exit('ASU gagal: ' + json.dumps(body)[:4000])
        print(i, body.get('detail'), body.get('queue_position'))
        time.sleep(20)
        status, body = fetch_json(
            f'https://sysupgrade.openwrt.org/api/v1/build/{request_hash}')
    sys.exit(f'Timeout menunggu ASU {ASU_TIMEOUT_MENIT} menit: server '
             'ASU resmi belum selesai (antrean/build lama). Ini bukan '
             'kegagalan package; Run ulang saat ASU lebih sepi, atau '
             'Run ulang saat ASU lebih sepi.')


def rootfs_imagebuilder(a, packages):
    """Susun rootfs di runner dari ImageBuilder resmi armsr/armv8."""
    base = (f'https://downloads.openwrt.org/releases/{a.version}'
            '/targets/armsr/armv8')
    ib = f'openwrt-imagebuilder-{a.version}-armsr-armv8.Linux-x86_64.tar.zst'
    req = urllib.request.Request(base + '/sha256sums', headers=UA)
    with urllib.request.urlopen(req, timeout=120) as r:
        sums = r.read().decode()
    sha = next((line.split()[0] for line in sums.splitlines()
                if line.strip().endswith('*' + ib)
                or line.strip().endswith(' ' + ib)), None)
    if not sha:
        sys.exit(f'ImageBuilder {ib} tidak ada di {base}/sha256sums')
    work = pathlib.Path(tempfile.mkdtemp(prefix='dzawrt-ib-'))
    try:
        tarball = work / ib
        cache = os.environ.get('DZAWRT_IB_CACHE', '')
        cached = pathlib.Path(cache) / ib if cache else None
        if cached and cached.is_file() and \
                hashlib.sha256(cached.read_bytes()).hexdigest() == sha:
            print(f'ImageBuilder dari cache: {ib} (SHA256 resmi cocok)')
            shutil.copyfile(cached, tarball)
        else:
            download(f'{base}/{ib}', str(tarball), sha)
            if cached:
                cached.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(tarball, cached)
        if subprocess.run(['tar', '--no-same-owner', '--zstd', '-xf',
                           str(tarball), '-C', str(work)]).returncode != 0:
            sys.exit('Ekstrak ImageBuilder gagal')
        ibdir = next((d for d in work.iterdir()
                      if d.is_dir() and 'imagebuilder' in d.name), None)
        if not ibdir:
            sys.exit('Folder ImageBuilder tidak ditemukan')
        overlay = work / 'files'
        defaults = overlay / 'etc/uci-defaults/98-dzawrt-defaults'
        defaults.parent.mkdir(parents=True)
        defaults.write_text(
            (ROOT / 'openwrt/hg680p/uci-defaults.sh').read_text())
        defaults.chmod(0o755)
        # Kunci publik tanda tangan paket DzaWrt: apk (25.x) menerima
        # paket bertanda tangan kunci ini tanpa --allow-untrusted.
        # Di branch 24 (opkg) file ini tidak dipakai dan tidak
        # berbahaya.
        signing_key = overlay / 'etc/apk/keys/dzawrt-signing.pub'
        signing_key.parent.mkdir(parents=True)
        signing_key.write_text(
            (ROOT / 'openwrt/hg680p/dzawrt-signing.pub').read_text())
        signing_key.chmod(0o644)
        # Daftar package sama persis jalur ASU; awalan '-' hanya melepas
        # package bawaan profil generic yang bentrok dengan penggantinya.
        lepas = ['-dnsmasq', '-odhcpd', '-wpad-basic',
                 '-wpad-basic-mbedtls', '-wpad-basic-wolfssl']
        daftar = ' '.join(lepas + packages)
        print('PACKAGES ImageBuilder:', daftar)
        # Ukuran rootfs lokal mengikuti partisi tujuan (bawaan
        # 1536 MiB). Tanpa ini ImageBuilder memakai ukuran bawaan
        # profil generic (~104 MB) untuk ext4 perantara, padahal
        # yang dipakai hanya targz-nya; isi DzaWrt melewati 104 MB
        # sehingga pembuatan ext4 gagal di akhir.
        cfg = ibdir / '.config'
        if cfg.is_file():
            teks = cfg.read_text()
            teks = re.sub(r'^CONFIG_TARGET_ROOTFS_PARTSIZE=.*$',
                          f'CONFIG_TARGET_ROOTFS_PARTSIZE={a.partition_mib}',
                          teks, flags=re.M)
            if 'CONFIG_TARGET_ROOTFS_PARTSIZE=' not in teks:
                teks += f'\nCONFIG_TARGET_ROOTFS_PARTSIZE={a.partition_mib}\n'
            cfg.write_text(teks)
        print(f'Ukuran rootfs ImageBuilder: {a.partition_mib} MiB')
        proc = subprocess.run(
            ['make', '-C', str(ibdir), 'image', 'PROFILE=generic',
             f'PACKAGES={daftar}', f'FILES={overlay}'])
        if proc.returncode != 0:
            sys.exit('ImageBuilder gagal menyusun rootfs')
        hasil = sorted(ibdir.glob('bin/targets/armsr/armv8/*rootfs.tar.gz'))
        if not hasil:
            sys.exit('Rootfs targz ImageBuilder tidak terbentuk')
        shutil.copyfile(hasil[0], a.out)
        print(f'Rootfs ImageBuilder: {hasil[0].name} -> {a.out}')
    finally:
        shutil.rmtree(work, ignore_errors=True)


def bangun_rootfs(a, packages, ib_fn=None, asu_fn=None):
    """ASU dulu; ASU gagal baru ImageBuilder lokal. Kembalikan sumber."""
    ib_fn = ib_fn or rootfs_imagebuilder
    asu_fn = asu_fn or rootfs_asu
    try:
        asu_fn(a, packages)
        return 'asu'
    except (SystemExit, Exception) as e:
        print(f'ASU gagal ({e}); otomatis pindah ke ImageBuilder lokal.',
              file=sys.stderr)
        ib_fn(a, packages)
        return 'imagebuilder'


def main(argv=None):
    a = parse_args(argv)
    rencana = plan(a)
    print(f"Versi OpenWrt persis hasil deteksi otomatis: {a.version}",
          file=sys.stderr)
    if a.dry_run:
        print(json.dumps(rencana, indent=2))
        return 0
    pathlib.Path(a.out + '.version').write_text(a.version + '\n')
    print('Pilihan build:', json.dumps(
        {k: rencana[k] for k in ('version', 'wifi_internal', 'aplikasi',
                                 'tinyfilemanager', 'alat_tambahan',
                                 'manajer_modem', 'sumber_rootfs_rencana',
                                 'sumber_rootfs_cadangan')},
        ensure_ascii=False))
    dipakai = bangun_rootfs(a, rencana['packages_rootfs'])
    pathlib.Path(a.out + '.sumber').write_text(dipakai + '\n')
    print(f'Sumber rootfs yang dipakai: {dipakai}')
    pasca_rootfs(a)
    return 0


if __name__ == '__main__':
    sys.exit(main())
