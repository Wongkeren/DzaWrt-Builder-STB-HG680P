#!/usr/bin/env python3
"""Tanam patch wifi-on ke rootfs; gerbang sandbox memeriksa berkas ada,
executable, dan sintaks shell lulus. Gerbang gagal = build berhenti."""
import io, pathlib, subprocess, sys, tarfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
PATCH_DIR = ROOT / 'openwrt/hg680p/patch-wifi-on'
REQUIRED = (
    'etc/uci-defaults/99-zz-dzawrt-wifi-on',
    'usr/lib/dzawrt/wifi-on.sh',
)
# Autoload rtl8xxxu (RTL8188FU putih): tanpa entri modules.d ini phy/menu Wireless hilang.
# Modul 8189es/fs (hitam, SDIO) di-compile mengikuti kernel terpilih
# (scripts/build-8189.py), ditanam ke image sesudah packaging.
# Urutan: 10-cfg80211, 20-usb-wifi (putih), 30-sdio-wifi (hitam).
MODULES_D = {
    'etc/modules.d/10-cfg80211': ('rfkill', 'cfg80211', 'mac80211'),
    'etc/modules.d/20-usb-wifi': ('rtl8xxxu',),
    'etc/modules.d/30-sdio-wifi': ('8189es', '8189fs'),
}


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
    replaced = {name for name, _ in files}
    tmp = rootfs_path.with_suffix('.wifi.tmp.gz')
    with tarfile.open(rootfs_path, 'r:gz') as src, \
            tarfile.open(tmp, 'w:gz') as dst:
        for member in src:
            if member.name.lstrip('./') in replaced:
                continue
            f = src.extractfile(member) if member.isfile() else None
            dst.addfile(member, f)
        for name, data in files:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o644 if name in MODULES_D else 0o755
            dst.addfile(info, io.BytesIO(data))
    tmp.replace(rootfs_path)


def gate(rootfs_path):
    """Gerbang sandbox: patch benar-benar ada dan sehat di rootfs."""
    with tarfile.open(rootfs_path, 'r:gz') as tar:
        members = {m.name.lstrip('./'): m for m in tar.getmembers()}
        for name in REQUIRED:
            member = members.get(name)
            if member is None:
                sys.exit(f'Gerbang wifi-on gagal: {name} tidak di rootfs')
            if not member.mode & 0o111:
                sys.exit(f'Gerbang wifi-on gagal: {name} tidak executable')
            data = tar.extractfile(member).read()
            if b'DzaWrt' not in data:
                sys.exit(f'Gerbang wifi-on gagal: {name} tanpa SSID DzaWrt')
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
    print('Patch wifi-on + autoload rtl8xxxu/8189es/8189fs tertanam, gerbang lulus')


def main(argv):
    rootfs = argv[1]
    inject(rootfs, patch_files())
    gate(rootfs)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
