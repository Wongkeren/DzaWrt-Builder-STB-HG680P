#!/usr/bin/env python3
"""Tanam patch wifi-on ke rootfs; gerbang sandbox memeriksa berkas ada,
executable, dan sintaks shell lulus. Gerbang gagal = build berhenti."""
import io, json, pathlib, subprocess, sys, tarfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
PATCH_DIR = ROOT / 'openwrt/hg680p/patch-wifi-on'
REQUIRED = (
    'etc/uci-defaults/99-zz-dzawrt-wifi-on',
    'etc/init.d/dzawrt-wifi-driver',
    'etc/init.d/dzawrt-led',
    'etc/hotplug.d/iface/99-dzawrt-wifi-ap',
    'etc/hotplug.d/firewall/99-dzawrt-wifi',
    'usr/lib/dzawrt/dzawrt-led.sh',
    'usr/lib/dzawrt/wifi-on.sh',
    'usr/lib/dzawrt/wifi-driver.sh',
    'usr/lib/dzawrt/dzawrt-hostapd.sh',
    'usr/lib/dzawrt/dzawrt-wifi.sh',
    'etc/dzawrt/hostapd.conf',
    'etc/dzawrt/wifi.conf',
    'usr/libexec/rpcd/dzawrt-wifi',
    'usr/share/luci/menu.d/luci-app-dzawrt-wifi.json',
    'usr/share/rpcd/acl.d/luci-app-dzawrt-wifi.json',
    'www/luci-static/resources/view/dzawrt/wifi-status.js',
    'www/luci-static/resources/view/status/include/60_wifi.js',
    'usr/lib/dzawrt/panel/60_dzav_wifi_49acf934.js',
    'usr/lib/dzawrt/panel-guard.sh',
    'usr/sbin/dzawrt-install-emmc',
)
# Berkas data (bukan executable): config hostapd + LuCI.
DATA_FILES = {
    'etc/dzawrt/hostapd.conf',
    'etc/dzawrt/wifi.conf',
    'usr/share/luci/menu.d/luci-app-dzawrt-wifi.json',
    'usr/share/rpcd/acl.d/luci-app-dzawrt-wifi.json',
    'www/luci-static/resources/view/dzawrt/wifi-status.js',
    'www/luci-static/resources/view/status/include/60_wifi.js',
    'usr/lib/dzawrt/panel/60_dzav_wifi_49acf934.js',
    'usr/lib/dzawrt/panel-guard.sh',
}
# Hanya stack nirkabel umum yang dimuat awal. Driver perangkat
# (rtl8xxxu/8189fs) dipilih wifi-driver.sh dari ID SDIO/USB
# sesudah enumerasi, supaya driver saudara yang tidak cocok tidak
# ikut probe dan memperlambat boot varian lain.
MODULES_D = {
    'etc/modules.d/10-cfg80211': ('rfkill', 'cfg80211', 'mac80211'),
}
RC_LINK = 'etc/rc.d/S99dzawrt-wifi-driver'
RC_TARGET = '../init.d/dzawrt-wifi-driver'
LED_LINK = 'etc/rc.d/S98dzawrt-led'
LED_TARGET = '../init.d/dzawrt-led'


def patch_files():
    files = []
    for path in sorted(PATCH_DIR.rglob('*')):
        if path.is_file():
            files.append((path.relative_to(PATCH_DIR).as_posix(),
                          path.read_bytes()))
    names = {name for name, _ in files}
    missing = [name for name in REQUIRED + tuple(MODULES_D) if name not in names]
    if missing:
        sys.exit(f'Patch wifi-on tidak lengkap, kurang: {missing}')
    return files


def inject(rootfs_path, files):
    rootfs_path = pathlib.Path(rootfs_path)
    replaced = {name for name, _ in files} | {RC_LINK, LED_LINK,
        'etc/rc.d/S19dzawrt-wifi-driver',
        'etc/modules.d/20-usb-wifi', 'etc/modules.d/30-sdio-wifi'}
    tmp = rootfs_path.with_suffix('.wifi.tmp.gz')
    with tarfile.open(rootfs_path, 'r:gz') as src, \
            tarfile.open(tmp, 'w:gz') as dst:
        for member in src:
            if member.name.lstrip('./') in replaced:
                continue
            f = src.extractfile(member) if member.isfile() else None
            # Hide the stock Wireless menu: UCI wireless is disabled
            # by design (netifd hangs the 8189fs driver) and the
            # disabled display only confuses users. WiFi DzaWrt is
            # the wireless menu in wifi-on images.
            if member.name.lstrip('./') == \
                    'usr/share/luci/menu.d/luci-mod-network.json' and f:
                try:
                    menu = json.loads(f.read().decode())
                except (ValueError, UnicodeDecodeError):
                    menu = None
                if isinstance(menu, dict) and \
                        'admin/network/wireless' in menu:
                    del menu['admin/network/wireless']
                    data = json.dumps(menu).encode()
                    info = tarfile.TarInfo(member.name)
                    info.size = len(data)
                    info.mode = member.mode
                    dst.addfile(info, io.BytesIO(data))
                    continue
                f.seek(0)
            dst.addfile(member, f)
        for name, data in files:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o644 if name in MODULES_D or name in DATA_FILES else 0o755
            dst.addfile(info, io.BytesIO(data))
        for link, target in ((RC_LINK, RC_TARGET),
                             (LED_LINK, LED_TARGET)):
            info = tarfile.TarInfo(link)
            info.type = tarfile.SYMTYPE
            info.linkname = target
            dst.addfile(info)
    tmp.replace(rootfs_path)


def gate(rootfs_path):
    """Gerbang sandbox: patch benar-benar ada dan sehat di rootfs."""
    with tarfile.open(rootfs_path, 'r:gz') as tar:
        members = {m.name.lstrip('./'): m for m in tar.getmembers()}
        for name in REQUIRED:
            member = members.get(name)
            if member is None:
                sys.exit(f'Gerbang wifi-on gagal: {name} tidak di rootfs')
            if name not in DATA_FILES and not member.mode & 0o111:
                sys.exit(f'Gerbang wifi-on gagal: {name} tidak executable')
            data = tar.extractfile(member).read()
            if name.endswith(('.sh', 'dzawrt-wifi-driver', 'dzawrt-led',
                              '99-zz-dzawrt-wifi-on', '99-dzawrt-wifi-ap',
                              '99-dzawrt-wifi', 'dzawrt-wifi')):
                check = subprocess.run(['sh', '-n'], input=data,
                                       capture_output=True)
                if check.returncode != 0:
                    sys.exit(f'Gerbang wifi-on gagal: sintaks {name}: '
                             f'{check.stderr.decode(errors="replace")}')
        for name, modules in MODULES_D.items():
            member = members.get(name)
            if member is None:
                sys.exit(f'Gerbang wifi-on gagal: {name} tidak di rootfs')
            lines = tar.extractfile(member).read().decode().split()
            if lines != list(modules):
                sys.exit(f'Gerbang wifi-on gagal: {name} isi {lines}, '
                         f'seharusnya {list(modules)}')
        overview = members.get(
            'www/luci-static/resources/view/status/include/60_wifi.js')
        if overview is None:
            sys.exit('Gerbang wifi-on gagal: overview Wireless DzaWrt tidak ada')
        js = tar.extractfile(overview).read().decode()
        if 'dzawrt-wifi' not in js or 'iwinfo' in js:
            sys.exit('Gerbang wifi-on gagal: overview Wireless tidak membaca dzawrt-wifi')
        stock = members.get('usr/share/luci/menu.d/luci-mod-network.json')
        if stock is not None:
            menu = json.loads(tar.extractfile(stock).read().decode())
            if 'admin/network/wireless' in menu:
                sys.exit('Gerbang wifi-on gagal: menu Wireless bawaan masih ada')
    for link_name, target in ((RC_LINK, RC_TARGET),
                              (LED_LINK, LED_TARGET)):
        link = members.get(link_name)
        if link is None or not link.issym() or link.linkname != target:
            sys.exit(f'Gerbang wifi-on gagal: symlink {link_name} salah')
    for name in ('etc/modules.d/20-usb-wifi', 'etc/modules.d/30-sdio-wifi'):
        if name in members:
            sys.exit(f'Gerbang wifi-on gagal: autoload lama {name} masih ada')
    print('Patch wifi-on hostapd/wpa_supplicant langsung + LuCI WiFi DzaWrt tertanam, gerbang lulus')


def main(argv):
    rootfs = argv[1]
    inject(rootfs, patch_files())
    gate(rootfs)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
