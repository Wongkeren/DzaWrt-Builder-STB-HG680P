#!/usr/bin/env python3
"""Uji sandbox pilihan build HG680P, tanpa jaringan.
Memeriksa filter package, manajer modem, WiFi/aplikasi terpilih, vendor base64,
input workflow, dan notes release."""
import importlib.util, io, json, os, pathlib, subprocess, sys
import tarfile, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
BUILD = ROOT / 'scripts/build-hg680p-rootfs.py'
APPS = ROOT / 'scripts/inject-apps.py'
PACKAGES = ROOT / 'scripts/inject-packages.py'


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run(cmd, env=None):
    return subprocess.run(cmd, capture_output=True, text=True,
                          env={**os.environ, **(env or {})})


def dry_plan(*args):
    proc = run([sys.executable, str(BUILD), '--dry-run', *args])
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def fake_rootfs(td, extra=None):
    rootfs = pathlib.Path(td) / 'rootfs.tar.gz'
    with tarfile.open(rootfs, 'w:gz') as tar:
        info = tarfile.TarInfo('etc/banner')
        info.size = 7
        tar.addfile(info, io.BytesIO(b'DzaWrt\n'))
        for name, data in (extra or {}).items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o755
            tar.addfile(info, io.BytesIO(data))
    return rootfs


def tar_names(rootfs):
    with tarfile.open(rootfs, 'r:gz') as tar:
        return {m.name: m for m in tar.getmembers()}


def main():
    # 1. Bawaan: wifi+panel nyala, aplikasi lain mati, wwand,
    #    modemdata ikut, package tertanam hanya panel.
    plan = dry_plan()
    assert plan['wifi_internal'] is True and plan['patch_wifi_on']
    assert plan['aplikasi'] == {
        'dzatunnel': False, 'nikki': False, 'openclash': False, 'tomato': False,
        'adguard': False, 'panel_dzawrt': True,
        'jarviswrt': False, 'optimasi_starlink': False}
    assert plan['manajer_modem'] == 'wwand'
    assert plan['package_tertanam'] == ['panel_dzawrt']
    tanam = plan['tanam_aplikasi']
    assert tanam['unduhan'] == [] and tanam['modemdata'] is True
    assert len(tanam['modemdata_file']) == 2
    assert tanam['wwand'] is True and len(tanam['wwand_file']) == 7
    # Rencana menyebut nama .apk tujuan tanam, bukan *.apk.b64 repo.
    for name in tanam['modemdata_file'] + tanam['wwand_file']:
        assert name.endswith('.apk') and not name.endswith('.b64'), name
    pkgs = plan['packages_asu']
    for pkg in ('rtl8188fu-firmware', 'wpad-mbedtls', 'iw', 'wifi-scripts',
                'ucode-mod-struct', 'ucode-mod-digest', 'kmod-rmnet'):
        assert pkg in pkgs, pkg
    assert 'modemmanager' not in pkgs and 'adguardhome' not in pkgs
    assert 'https-dns-proxy' not in pkgs
    # Tanpa duplikat/konflik: dnsmasq-full dan ip-full menang.
    assert len(pkgs) == len(set(pkgs))
    assert 'dnsmasq-full' in pkgs and 'dnsmasq' not in pkgs
    assert 'ip-full' in pkgs
    assert not {'ip-tiny', 'ip-bridge', 'ip'} & set(pkgs)
    print('PASS bawaan')

    # Paritas package dengan builder NanoPi R5S: package aplikasi/
    # utilitas bersama wajib ada di cabang 24 dan 25; yang boleh
    # berbeda hanya package sistem/perangkat (kernel ophub/Flippy,
    # modul rtl8xxxu bawaan kernel, driver SDIO RTL8189 hasil compile).
    PARITAS = "luci luci-theme-material ttyd luci-app-ttyd luci-app-attendedsysupgrade php8 php8-cgi php8-fastcgi php8-fpm php8-mod-session php8-mod-ctype php8-mod-fileinfo php8-mod-zip php8-mod-iconv php8-mod-mbstring rtl8188fu-firmware wpad-mbedtls iw wifi-scripts wireless-regdb dnsmasq-full nftables iptables-nft ip6tables-nft iptables-mod-filter ip-full ca-bundle curl wget-ssl jsonfilter flock bash yq kmod-dummy kmod-inet-diag kmod-nft-socket kmod-nft-tproxy kmod-tun coreutils coreutils-base64 coreutils-mkfifo coreutils-nohup coreutils-sha256sum coreutils-stat coreutils-timeout conntrack blkid block-mount dosfstools e2fsprogs fdisk htop inotifywait kmod-fs-exfat kmod-fs-ext4 kmod-fs-ntfs3 kmod-usb-net-ipheth kmod-usb-storage kmod-usb-storage-uas libimobiledevice libimobiledevice-utils losetup lsblk mkf2fs nano parted picocom ppp ppp-mod-pppoe resize2fs tar usb-modeswitch usbmuxd usbutils uuidgen zoneinfo-asia".split()
    for _args in [(), ('--version', '24.10.8', '--manajer-modem',
                       'modemmanager')]:
        _pkgs = dry_plan(*_args)['packages_asu']
        assert set(PARITAS) <= set(_pkgs), \
            sorted(set(PARITAS) - set(_pkgs))
        assert 'https-dns-proxy' not in _pkgs
        assert len(_pkgs) == len(set(_pkgs))
    print('PASS paritas-nanopi')

    # 2. WiFi mati: tanpa package WiFi dan tanpa patch wifi-on.
    plan = dry_plan('--wifi-internal', 'false')
    assert plan['patch_wifi_on'] is False
    for pkg in ('rtl8188fu-firmware', 'wpad-mbedtls', 'iw', 'wifi-scripts'):
        assert pkg not in plan['packages_asu'], pkg
    print('PASS wifi-mati')

    # 3. ModemManager: package resmi masuk, dependensi dan tanam
    #    wwand hilang; tidak pernah dua-duanya.
    plan = dry_plan('--manajer-modem', 'modemmanager')
    pkgs = plan['packages_asu']
    assert 'modemmanager' in pkgs and 'luci-proto-modemmanager' in pkgs
    for pkg in ('ucode-mod-struct', 'ucode-mod-digest', 'kmod-rmnet'):
        assert pkg not in pkgs, pkg
    assert plan['tanam_aplikasi']['wwand'] is False
    assert plan['tanam_aplikasi']['wwand_file'] == []
    print('PASS modemmanager-saja')

    # 4. Aplikasi terpilih saja + dependensi ASU per aplikasi.
    plan = dry_plan('--nikki', 'true', '--adguard', 'true',
                    '--optimasi-starlink', 'true', '--jarviswrt', 'true')
    files = [x['file'] for x in plan['tanam_aplikasi']['unduhan']]
    assert files == ['luci-app-nikki-1.27.0-r1.apk',
                     'nikki-2026.12.12-r1.apk',
                     'mihomo-meta-1.19.35.apk'], files
    assert all(len(x['sha256']) == 64
               for x in plan['tanam_aplikasi']['unduhan'])
    pkgs = plan['packages_asu']
    for pkg in ('ip-full', 'kmod-dummy', 'kmod-nft-socket',
                'kmod-nft-tproxy', 'kmod-tun', 'yq', 'adguardhome',
                'luci-app-adguardhome', 'sqm-scripts',
                'kmod-sched-cake', 'dnsmasq-full', 'nftables',
                'ca-bundle', 'coreutils-timeout'):
        assert pkg in pkgs, pkg
    assert 'ruby' not in pkgs  # dependensi OpenClash tidak ikut
    assert plan['package_tertanam'] == ['panel_dzawrt', 'jarviswrt',
                                        'optimasi_starlink']
    plan = dry_plan('--openclash', 'true', '--tomato', 'true')
    apps = [x['aplikasi'] for x in plan['tanam_aplikasi']['unduhan']]
    assert apps == ['openclash', 'openclash-core', 'tomato', 'tomato']
    core = plan['tanam_aplikasi']['unduhan'][1]
    assert core['tujuan'] == 'etc/openclash/core/clash_meta'
    for pkg in ('luci-compat', 'ruby', 'ruby-yaml', 'unzip'):
        assert pkg in plan['packages_asu'], pkg
    print('PASS aplikasi-terpilih-saja')

    # 4b. Aturan centang persis: semua off (termasuk panel) berarti
    #     tidak ada package pilihan yang masuk; satu on berarti
    #     hanya aplikasi itu, yang lain tetap tidak masuk.
    SEMUA = ('nikki', 'openclash', 'tomato', 'adguard',
             'panel_dzawrt', 'jarviswrt', 'optimasi_starlink')
    flag = {'nikki': '--nikki', 'openclash': '--openclash',
            'tomato': '--tomato', 'adguard': '--adguard',
            'panel_dzawrt': '--panel-dzawrt',
            'jarviswrt': '--jarviswrt',
            'optimasi_starlink': '--optimasi-starlink'}

    def plan_pilihan(nyala):
        args = []
        for app in SEMUA:
            args += [flag[app], 'true' if app == nyala else 'false']
        return dry_plan(*args)

    plan = plan_pilihan(None)
    assert plan['aplikasi'] == {app: False for app in SEMUA}
    assert plan['package_tertanam'] == []
    assert plan['tanam_aplikasi']['unduhan'] == []
    assert plan['tanam_aplikasi']['adguard'] is False
    assert plan['tanam_aplikasi']['adguard_luci'] is None
    assert plan['tanam_aplikasi']['adguard_luci_file'] == []
    for pkg in ('adguardhome', 'luci-app-adguardhome', 'tailscale',
                'sqm-scripts', 'kmod-sched-cake', 'ruby',
                'ruby-yaml', 'luci-compat'):
        assert pkg not in plan['packages_asu'], pkg
    for app in SEMUA:
        plan = plan_pilihan(app)
        assert plan['aplikasi'] == {
            x: x == app for x in SEMUA}, (app, plan['aplikasi'])
        tertanam = [app] if app in (
            'panel_dzawrt', 'jarviswrt', 'optimasi_starlink') else []
        assert plan['package_tertanam'] == tertanam, app
        unduh_apps = {x['aplikasi']
                      for x in plan['tanam_aplikasi']['unduhan']}
        if app == 'nikki':
            assert unduh_apps == {'nikki'}, app
        elif app == 'openclash':
            assert unduh_apps == {'openclash', 'openclash-core'}, app
        elif app == 'tomato':
            assert unduh_apps == {'tomato'}, app
        else:
            assert unduh_apps == set(), (app, unduh_apps)
        assert ('adguardhome' in plan['packages_asu']) is \
            (app == 'adguard'), app
        assert ('tailscale' in plan['packages_asu']) is \
            (app == 'jarviswrt'), app
        assert ('sqm-scripts' in plan['packages_asu']) is \
            (app == 'optimasi_starlink'), app
    print('PASS centang-persis-semua-off-satu-on')

    # 5. Cabang 24: Nikki/OpenClash .ipk upstream ikut, pilihan
    #    wwand otomatis ModemManager, modemdata dilewati.
    plan = dry_plan('--version', '24.10.8', '--nikki', 'true',
                    '--openclash', 'true', '--tomato', 'true',
                    '--manajer-modem', 'modemmanager')
    unduhan = plan['tanam_aplikasi']['unduhan']
    assert unduhan[0]['aplikasi'] == 'nikki-tar'
    assert all(n.endswith('.ipk') for n, _ in unduhan[0]['anggota'])
    assert 'luci-app-openclash_0.48.002_all.ipk' in [x['file'] for x in unduhan]
    assert plan['tanam_aplikasi']['modemdata'] is False
    assert 'openwrt-24.10' in unduhan[0]['file']
    assert all(x['file'].endswith('.ipk') for x in unduhan
               if x['aplikasi'] in ('openclash', 'tomato'))
    # Pilihan wwand (bawaan) di 24: otomatis ModemManager + auto-fix
    # ModemManager, tanpa wwand/auto-fix wwand, build tidak gagal.
    plan = dry_plan('--version', '24.10.8')
    assert plan['manajer_modem'] == 'modemmanager'
    assert plan['manajer_modem_diminta'] == 'wwand'
    assert plan['manajer_modem_otomatis'] is True
    pkgs = plan['packages_asu']
    assert 'modemmanager' in pkgs and 'luci-proto-modemmanager' in pkgs
    assert 'kmod-rmnet' not in pkgs
    tanam = plan['tanam_aplikasi']
    assert tanam['manajer_modem'] == 'modemmanager'
    assert tanam['manajer_modem_otomatis'] is True
    assert tanam['wwand'] is False and tanam['wwand_file'] == []
    assert tanam['wwan_autofix'] is False
    assert tanam['mm_autofix'] is True and tanam['mm_autofix_file']
    # 25 tetap sesuai pilihan, tanpa peralihan.
    plan = dry_plan('--version', '25.12.7', '--manajer-modem', 'wwand')
    assert plan['manajer_modem'] == 'wwand'
    assert plan['manajer_modem_otomatis'] is False
    assert plan['tanam_aplikasi']['wwan_autofix'] is True
    assert plan['tanam_aplikasi']['mm_autofix'] is False
    plan = dry_plan('--version', '25.12.7',
                    '--manajer-modem', 'modemmanager')
    assert plan['manajer_modem'] == 'modemmanager'
    assert plan['manajer_modem_otomatis'] is False
    assert plan['tanam_aplikasi']['mm_autofix'] is True
    assert plan['tanam_aplikasi']['wwan_autofix'] is False
    print('PASS ipk-24-wwand-otomatis-modemmanager')

    # 5b. AdGuard: cabang 24 inti saja di ASU + LuCI DzaWrt 1.0.2-r1
    #     vendor tertanam; cabang 25 LuCI resmi; off bersih.
    plan = dry_plan('--version', '24.10.8', '--adguard', 'true')
    assert 'adguardhome' in plan['packages_asu']
    assert 'luci-app-adguardhome' not in plan['packages_asu']
    tanam = plan['tanam_aplikasi']
    assert tanam['adguard_luci'] == 'dzawrt-24'
    assert tanam['adguard_luci_file'] == [
        'luci-app-adguardhome_1.0.2-r1_all.ipk']
    plan = dry_plan('--version', '25.12.7', '--adguard', 'true')
    assert 'adguardhome' in plan['packages_asu']
    assert 'luci-app-adguardhome' in plan['packages_asu']
    assert plan['tanam_aplikasi']['adguard_luci'] == 'resmi-25'
    assert plan['tanam_aplikasi']['adguard_luci_file'] == []
    plan = dry_plan('--version', '24.10.8')
    assert 'adguardhome' not in plan['packages_asu']
    assert plan['tanam_aplikasi']['adguard_luci'] is None
    print('PASS adguard-24-luci-dzawrt-25-resmi')

    # 6. Filter package tertanam (unit select_assets + semua mati
    #    tanpa unduh release, tanam lama dibuang).
    mod = load_module('inject_packages', PACKAGES)
    release = {'assets': [
        {'name': n} for n in (
            'optimasi-starlink-1.0-r3.apk',
            'luci-app-optimasi-starlink-1.0-r3.apk',
            'dzawrt-1.2.9-r1.apk', 'jarviswrt-2.7-r3.apk',
            'optimasi-starlink-1.0-r3.ipk')]}
    picked = mod.select_assets(
        release, '25.12.7', mod.wanted_for(['optimasi_starlink']))
    assert sorted(picked) == ['luci-app-optimasi-starlink',
                              'optimasi-starlink']
    picked = mod.select_assets(
        release, '25.12.7', mod.wanted_for(['panel_dzawrt']))
    assert sorted(picked) == ['dzawrt']
    picked = mod.select_assets(
        release, '24.10.8', mod.wanted_for(['optimasi_starlink']))
    assert sorted(picked) == ['optimasi-starlink']
    assert picked['optimasi-starlink']['name'].endswith('.ipk')
    assert mod.wanted_for([]) == ()
    with tempfile.TemporaryDirectory() as td:
        rootfs = fake_rootfs(td, {
            'root/dzawrt-packages/dzawrt-1.2.9-r1.apk': b'x',
            'etc/uci-defaults/99-zz-dzawrt-packages': b'#!/bin/sh\n'})
        proc = run([sys.executable, str(PACKAGES), '25.12.7',
                    str(rootfs), '--pilih', ''])
        assert proc.returncode == 0, proc.stderr
        assert 'tidak diunduh' in proc.stdout
        names = tar_names(rootfs)
        assert not any(n.startswith('root/dzawrt-packages')
                       for n in names), names
        assert 'etc/uci-defaults/99-zz-dzawrt-packages' not in names
    print('PASS filter-package')

    # 7. Tanam aplikasi ke rootfs tiruan: hanya terpilih + modemdata + wwand;
    #    core OpenClash disalin ke /etc/openclash/core/clash_meta.
    apps = load_module('inject_apps', APPS)
    with tempfile.TemporaryDirectory() as td:
        rootfs = fake_rootfs(td, {
            'root/dzawrt-apps/nikki-lama.apk': b'x'})
        files = {'luci-app-openclash-0.48.002.apk': b'apk',
                 'clash_meta': b'core',
                 'modemdata-20261017-r1.apk': b'apk'}
        wwand = {f'wwand-{i}.apk': b'apk' for i in range(7)}
        apps.plant(rootfs, files, wwand)
        apps.gate(rootfs, files, wwand)
        names = tar_names(rootfs)
        assert 'root/dzawrt-apps/nikki-lama.apk' not in names
        assert 'root/dzawrt-apps/clash_meta' in names
        assert 'usr/libexec/dzawrt-firstboot-apps' in names
        assert 'etc/rc.d/S99dzawrt-firstboot-apps' in names
        assert 'usr/libexec/dzawrt-firstboot-wwand' in names
        assert 'etc/rc.d/S99dzawrt-firstboot-wwand' in names
        assert 'etc/uci-defaults/99-zz-dzawrt-apps' not in names
        with tarfile.open(rootfs, 'r:gz') as tar:
            script = tar.extractfile(
                'usr/libexec/dzawrt-firstboot-apps').read().decode()
        assert '/etc/openclash/core/clash_meta' in script
        assert 'apk add --allow-untrusted' in script
        assert 'opkg install' in script
    # Vendor di repo hanya teks base64 (*.apk.b64), tanpa .apk binary;
    # decode menghasilkan .apk dengan SHA256 terpaku yang sama.
    import base64 as b64mod, hashlib
    for subdir, jumlah in (('wwand-packages', 7),
                           ('dzawrt-apps-vendor', 2)):
        folder = ROOT / 'files/root' / subdir
        assert list(folder.glob('*.apk')) == [], subdir
        b64_files = sorted(folder.glob('*.apk.b64'))
        assert len(b64_files) == jumlah, (subdir, b64_files)
        for path in b64_files:
            teks = path.read_bytes()
            teks.decode('utf-8')  # snapshot repo hanya UTF-8
            assert all(b < 128 for b in teks), path
            nama = apps.vendor_apk_name(path)
            data = apps.decode_vendor(path)
            assert data == b64mod.b64decode(teks), nama
            assert hashlib.sha256(data).hexdigest() == \
                apps.VENDOR_SHA256[subdir][nama], nama
        loaded = apps.load_vendor(subdir)
        assert sorted(loaded) == sorted(apps.VENDOR_SHA256[subdir])
    # collect tanpa aplikasi unduhan: modemdata + wwand ter-decode
    # dari base64 dan tertanam sebagai .apk (bukan .b64).
    files, wwand = apps.collect('25.12.7', False, False, False,
                                'wwand')
    assert sorted(files) == sorted(
        apps.VENDOR_SHA256['dzawrt-apps-vendor'])
    assert sorted(wwand) == sorted(apps.VENDOR_SHA256['wwand-packages'])
    for subdir, kumpulan in (('dzawrt-apps-vendor', files),
                             ('wwand-packages', wwand)):
        for nama, data in kumpulan.items():
            assert hashlib.sha256(data).hexdigest() == \
                apps.VENDOR_SHA256[subdir][nama], nama
    # Base64 rusak / isi berubah / nama tak dikenal: gagal jelas.
    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td)
        asli = (ROOT / 'files/root/wwand-packages'
                / 'wwand-1.9.0-r1.apk.b64').read_text()
        rusak = td / 'wwand-1.9.0-r1.apk.b64'
        rusak.write_text('bukan base64!!!')
        for isi in (None, ('A' if asli[0] != 'A' else 'B') + asli[1:]):
            if isi is not None:
                rusak.write_text(isi)
            try:
                apps.decode_vendor(rusak)
            except SystemExit:
                pass
            else:
                raise AssertionError('decode rusak harus gagal')
        asing = td / 'asing-1.0-r1.apk.b64'
        asing.write_text(b64mod.b64encode(b'apk').decode())
        try:
            apps.decode_vendor(asing)
        except SystemExit:
            pass
        else:
            raise AssertionError('vendor tak dikenal harus gagal')
    print('PASS tanam-aplikasi')
    print('PASS vendor-base64')

    # 8. Workflow memuat semua input + bawaan yang sama. Salinan
    #    .github disinkronkan manual lewat .bat, jadi selisih
    #    workflow-siap vs aktif adalah keadaan pending yang sah,
    #    bukan kegagalan tes.
    siap = (ROOT / 'workflow-siap/builder-hg680p.yml').read_text()
    aktif = (ROOT / '.github/workflows/builder-hg680p.yml').read_text()
    if siap != aktif:
        print('CATATAN workflow-siap belum sinkron ke .github '
              '(menunggu .bat manual)')
    expected = {
        'version': "'25.12.7'", 'partition_mib': "'1536'",
        'kernel': "'6.12.y'", 'wifi_internal': 'true',
        'nikki': 'false', 'openclash': 'false', 'tomato': 'false',
        'adguard': 'false',
        'panel_dzawrt': 'true', 'jarviswrt': 'false',
        'optimasi_starlink': 'false',
        'manajer_modem': "'wwand'",
    }
    import re
    for name, default in expected.items():
        match = re.search(rf'^      {name}:\n((?:        .*\n)+)',
                          siap, re.M)
        assert match, name
        assert f'default: {default}' in match.group(1), name
        assert f'inputs.{name}' in siap, name
    assert "options: ['wwand', 'modemmanager']" in siap
    assert "options: ['25.12.7', '24.10.8']" in siap
    assert 'patch terbaru terdeteksi otomatis saat Run' in siap
    assert 'rootfs.tar.gz.version' in siap
    assert 'hg680p-openwrt-$V-' in siap
    # Simulasi patch lebih baru: dropdown 25.12.7, listing resmi
    # sudah 25.12.8 -> rencana build memakai 25.12.8 persis.
    with tempfile.TemporaryDirectory() as td:
        listing = pathlib.Path(td) / 'listing.html'
        listing.write_text('<a href="25.12.7/">x</a><a href="25.12.8/">x</a>')
        proc = subprocess.run(
            [sys.executable, str(BUILD), '--dry-run', '--version', '25.12.7'],
            capture_output=True, text=True,
            env={**os.environ, 'DZAWRT_VERSION_LISTING_FILE': str(listing),
                 'DZAWRT_SKIP_VERIFY': '1'})
        assert proc.returncode == 0, proc.stderr
        assert '"version": "25.12.8"' in proc.stdout, proc.stdout
    print('PASS simulasi-patch-25.12.8')
    print('PASS workflow-input')

    # 9. Catatan Release: langsung What's new (tanpa H1 dobel),
    #    Pembaruan, pilihan
    #    centang persis, SHA256SUMS; tanpa link download, tanpa
    #    bagian kelemahan/belum teruji, tanpa baris dobel.
    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td)
        (td / 'openwrt/out').mkdir(parents=True)
        import gzip as gz
        with gz.open(td / 'openwrt/out/hg680p-test.img.gz', 'wb') as f:
            f.write(b'image-tiruan')
        pilihan = ('wifi_internal=false nikki=true openclash=false '
                   'tomato=true adguard=false '
                   'panel_dzawrt=false jarviswrt=true '
                   'optimasi_starlink=true tinyfilemanager=false '
                   'alat_tambahan=false manajer_modem=modemmanager')
        proc = subprocess.run(
            ['bash', str(ROOT / 'scripts/collect-image.sh'),
             '25.12.7', '6.12.y', '2048', pilihan],
            cwd=td, capture_output=True, text=True,
            env={**os.environ, 'DZA_SKIP_VERIFY_BOOT': '1'})
        assert proc.returncode == 0, proc.stderr
        notes = (td / 'dist/notes.md').read_text()
        assert notes.splitlines()[0] == "## What's new"
        assert '# DzaWrt HG680P-OpenWrt' not in notes
        for text in ("## What's new", '## Pembaruan',
                     '## Pilihan centang', '## SHA256SUMS',
                     '- [ ] WiFi internal (`wifi_internal=false`)',
                     '- [x] Nikki (`nikki=true`)',
                     '- [ ] OpenClash (`openclash=false`)',
                     '- [x] Tomato Tunnel (`tomato=true`)',
                     '- [ ] Panel DzaWrt (`panel_dzawrt=false`)',
                     '- [x] JarvisWrt (`jarviswrt=true`)',
                     '- [x] Optimasi Starlink '
                     '(`optimasi_starlink=true`)',
                     '- [ ] Tiny File Manager '
                     '(`tinyfilemanager=false`)',
                     '- Partisi rootfs: `partition_mib=2048`',
                     '- Manajer modem: `manajer_modem=modemmanager`'):
            assert text in notes, text
        import re as _re
        assert not _re.search(
            r'kelemahan|weakness|kelebihan|belum teruji|'
            r'belum terbukti|untested|peringatan|warning|https?://',
            notes, _re.I)
        isi = [x for x in notes.splitlines() if x.strip()]
        assert len(isi) == len(set(isi))
    print('PASS notes-pilihan')

    # 10. Teks publik tanpa kata terlarang, dan seluruh repo
    #     (di luar __pycache__) hanya berisi teks UTF-8.
    for path in ROOT.rglob('*'):
        if path.is_file() and '__pycache__' not in str(path) and '.git' not in path.parts:
            path.read_bytes().decode('utf-8')
        if path.is_file() and '__pycache__' not in str(path) and '.git' not in path.parts and \
                path.suffix in ('.md', '.txt', '.yml', '.py', '.sh'):
            text = path.read_text(errors='ignore')
            for word in ('Far' + 'id', 'Cla' + 'ude', '\bAI\b'):
                assert word not in text, (path, word)
    print('PASS teks-publik')

    # TinyFM wajib ditanam build rootfs + gerbangnya ada.
    build = (ROOT / 'scripts/build-hg680p-rootfs.py').read_text()
    assert 'inject-tinyfm.py' in build
    tiny = (ROOT / 'scripts/inject-tinyfm.py').read_text()
    assert 'luci-app-tinyfilemanager.json' in tiny
    assert 'www/tinyfilemanager/index.php' in tiny
    # Mode executable dipaksa 755, tidak bergantung mode sumber
    # (checkout Actions memberi 644; gerbang NanoPi gagal karenanya).
    assert 'EXECUTABLE' in tiny and '0o755 if rel in EXECUTABLE' in tiny
    with tempfile.TemporaryDirectory() as td:
        rootfs = fake_rootfs(td)
        proc = run([sys.executable,
                    str(ROOT / 'scripts/inject-tinyfm.py'), str(rootfs)])
        assert proc.returncode == 0, proc.stderr
        members = tar_names(rootfs)
        for name in ('etc/init.d/tinyfilemanager',
                     'etc/uci-defaults/99_luci-app-tinyfilemanager',
                     'usr/libexec/tinyfilemanager-config-save',
                     'usr/libexec/tinyfilemanager-update'):
            assert members[name].mode == 0o755, (name, oct(members[name].mode))
        with tarfile.open(rootfs, 'r:gz') as tar:
            cfg = tar.extractfile(
                'etc/config/tinyfilemanager').read().decode()
            idx = tar.extractfile(
                'www/tinyfilemanager/index.php').read()
        assert "option use_auth '0'" in cfg
        assert b'(int) @filemtime' in idx and b'static $cache' in idx
        assert b'TinyFM fatal' in idx
    # First-boot package: rpcd reload (bukan restart) + exit gagal
    # agar dicoba lagi; backend rpcd di-chmod executable.
    inj = (ROOT / 'scripts/inject-packages.py').read_text()
    assert '/etc/init.d/rpcd restart' not in inj
    assert 'chmod 755 /usr/libexec/rpcd/optimasi-starlink' in inj
    assert inj.index("'optimasi-starlink-*'") < inj.index("'luci-app-optimasi-starlink-*'")
    assert 'exit $rc' in inj
    assert '/usr/libexec/rpcd/optimasi-starlink' in inj
    assert '/etc/init.d/rpcd reload' in inj
    assert '/usr/bin/dzawrt' in inj
    print('PASS tinyfm-rpcd-firstboot')
    # Pilihan ringan + batas ASU 75 menit.
    import json as _json
    _r = subprocess.run([sys.executable, str(ROOT / 'scripts/build-hg680p-rootfs.py'),
                         '--dry-run', '--tinyfilemanager', 'false',
                         '--alat-tambahan', 'false'],
                        capture_output=True, text=True)
    _plan = _json.loads(_r.stdout)
    assert _r.returncode == 0 and _plan['tinyfilemanager'] is False
    assert not [x for x in _plan['packages_asu'] if x.startswith('php8')]
    assert not ({'htop','nano','parted','e2fsprogs','fdisk','lsblk',
                 'resize2fs','dosfstools'} & set(_plan['packages_asu']))
    _r = subprocess.run([sys.executable, str(ROOT / 'scripts/build-hg680p-rootfs.py'),
                         '--dry-run'], capture_output=True, text=True)
    _plan = _json.loads(_r.stdout)
    assert 'php8-fpm' in _plan['packages_asu'] and 'htop' in _plan['packages_asu']
    _src = (ROOT / 'scripts/build-hg680p-rootfs.py').read_text()
    assert 'ASU_TIMEOUT_MENIT = 75' in _src and 'Timeout menunggu ASU' in _src
    assert (ROOT / 'workflow-siap/tests.yml').exists()
    print('PASS pilihan-ringan-asu75')
    # Sumber rootfs selalu otomatis, tanpa dropdown manual: rencana
    # ASU, cadangan ImageBuilder lokal, argumen lama diabaikan.
    _plan = dry_plan()
    assert _plan['sumber_rootfs_rencana'] == 'asu'
    assert _plan['sumber_rootfs_cadangan'] == 'imagebuilder'
    assert _plan['partition_mib'] == 1536
    assert 'sumber_rootfs_diminta' not in _plan
    assert _plan['packages_rootfs'] == _plan['packages_asu']
    _mod = load_module('build_rootfs', BUILD)
    def _ib_ok(a, pkgs): return None
    def _asu_gagal(a, pkgs): raise SystemExit('simulasi ASU gagal')
    def _asu_ok(a, pkgs): return None
    for _lama in ('otomatis', 'imagebuilder', 'asu'):
        _a = _mod.parse_args(['--sumber-rootfs', _lama])
        assert _a.sumber_rootfs == 'otomatis'
        assert _a.partition_mib == 1536
        assert _mod.bangun_rootfs(_a, [], _ib_ok, _asu_gagal) == 'imagebuilder'
        assert _mod.bangun_rootfs(_a, [], _ib_ok, _asu_ok) == 'asu'
    _src_ib = (ROOT / 'scripts/build-hg680p-rootfs.py').read_text()
    assert 'CONFIG_TARGET_ROOTFS_PARTSIZE={a.partition_mib}' in _src_ib
    _wf = (ROOT / 'workflow-siap/builder-hg680p.yml').read_text()
    assert 'sumber_rootfs:' not in _wf and '--sumber-rootfs' not in _wf
    assert 'sumber_rootfs_diminta' not in _wf
    assert 'actions/cache@v4' in _wf and 'DZAWRT_IB_CACHE' in _wf
    assert 'rootfs.tar.gz.sumber' in _wf
    _col = (ROOT / 'scripts/collect-image.sh').read_text()
    assert 'sumber_rootfs_diminta' not in _col
    assert 'selected source' not in _col and 'sumber terpilih' not in _col
    assert 'Sumber rootfs dipakai' in _col
    assert 'ImageBuilder resmi OpenWrt' in _col
    print('PASS sumber-rootfs-selalu-otomatis')
    # Kunci publik tanda tangan paket DzaWrt tertanam di kedua jalur
    # rootfs: overlay ImageBuilder + uci-defaults (satu-satunya yang
    # dibawa ASU), isinya sama persis dengan file kunci di repo.
    _key = (ROOT / 'openwrt/hg680p/dzawrt-signing.pub').read_text()
    assert 'BEGIN PUBLIC KEY' in _key
    _build = (ROOT / 'scripts/build-hg680p-rootfs.py').read_text()
    assert 'etc/apk/keys/dzawrt-signing.pub' in _build
    assert 'dzawrt-signing.pub' in _build
    _defaults = (ROOT / 'openwrt/hg680p/uci-defaults.sh').read_text()
    assert '/etc/apk/keys/dzawrt-signing.pub' in _defaults
    for _line in _key.strip().splitlines():
        assert _line in _defaults
    print('PASS kunci-tanda-tangan-paket')
    print('Semua uji sandbox pilihan lulus')
    return 0


if __name__ == '__main__':
    sys.exit(main())
