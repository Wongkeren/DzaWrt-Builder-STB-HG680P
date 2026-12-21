#!/usr/bin/env python3
"""Tanam Tiny File Manager (luci-app-tinyfilemanager) ke rootfs HG680P.

Builder GitHub sebelumnya tidak menanam TinyFM sama sekali (hanya
packaging Space lama yang menanamnya), jadi menu NAS > Tiny File
Manager hilang di image GitHub (terbukti Flippy 2026-12-21).
Dependensi php8 + modulnya sudah ikut packages.txt rootfs ASU.
Berkas aplikasi ada di openwrt/hg680p/tinyfilemanager/ (root/ ->
rootfs, htdocs/ -> www/); index.tgz dan favicon disimpan .b64.
Sesudah penanaman rootfs dibuka lagi sebagai gerbang sandbox:
menu LuCI, init.d, config, dan www/tinyfilemanager/index.php
wajib ada, symlink rootfs -> / dan rc.d S99 wajib benar.
Login bawaan TinyFM admin/admin dan user/12345 (user read-only),
wajib diganti sesudah login pertama.
"""
import base64, io, pathlib, re, sys, tarfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / 'openwrt/hg680p/tinyfilemanager'
REQUIRED = (
    'etc/config/tinyfilemanager',
    'etc/init.d/tinyfilemanager',
    'usr/share/luci/menu.d/luci-app-tinyfilemanager.json',
    'usr/share/rpcd/acl.d/luci-app-tinyfilemanager.json',
    'www/luci-static/resources/view/tinyfilemanager/main.js',
    'www/tinyfilemanager/index.php',
)
PHP_INI = (('memory_limit', '16M'), ('post_max_size', '5G'),
           ('upload_max_filesize', '2G'), ('max_file_uploads', '200'))
# Berkas yang wajib executable di rootfs. Mode TIDAK boleh bergantung
# mode berkas sumber: push snapshot GitHub tidak membawa file mode,
# checkout Actions memberi 644 untuk semua berkas (terbukti build
# NanoPi 2026-12-21: Gerbang TinyFM gagal init.d tidak executable).
EXECUTABLE = (
    'etc/init.d/tinyfilemanager',
    'etc/uci-defaults/99_luci-app-tinyfilemanager',
    'usr/libexec/tinyfilemanager-config-save',
    'usr/libexec/tinyfilemanager-update',
)


def collect():
    """Kumpulkan (nama_di_rootfs, data, mode) dari pohon TinyFM."""
    files = {}
    for sub, prefix in (('root', ''), ('htdocs', 'www/')):
        base = SRC / sub
        for path in sorted(base.rglob('*')):
            if not path.is_file():
                continue
            rel = prefix + path.relative_to(base).as_posix()
            if rel.endswith('.b64'):
                data = base64.b64decode(path.read_text())
                rel = rel[:-4]
                if rel.endswith('index.tgz'):
                    # Isi index.tgz langsung di www/tinyfilemanager/.
                    with tarfile.open(fileobj=io.BytesIO(data)) as tf:
                        for m in tf.getmembers():
                            if m.isfile():
                                files['www/tinyfilemanager/' +
                                      m.name.lstrip('./')] = (
                                    tf.extractfile(m).read(), m.mode)
                    continue
                files[rel] = (data, 0o644)
            else:
                mode = 0o755 if rel in EXECUTABLE else 0o644
                files[rel] = (path.read_bytes(), mode)
    missing = [n for n in REQUIRED if n not in files]
    if missing:
        sys.exit(f'TinyFM tidak lengkap, kurang: {missing}')
    return files


def inject(rootfs_path, files):
    rootfs_path = pathlib.Path(rootfs_path)
    tmp = rootfs_path.with_suffix('.tinyfm.tmp.gz')
    with tarfile.open(rootfs_path, 'r:gz') as src, \
            tarfile.open(tmp, 'w:gz') as dst:
        for member in src:
            name = member.name.lstrip('./')
            if name in files or name in (
                    'www/tinyfilemanager/rootfs',
                    'etc/rc.d/S99tinyfilemanager'):
                continue
            if name == 'etc/php.ini' and member.isfile():
                txt = src.extractfile(member).read().decode(
                    errors='replace')
                for key, val in PHP_INI:
                    txt = re.sub(rf'^({key}) *=.*$', rf'\1 = {val}',
                                 txt, flags=re.M)
                data = txt.encode()
                info = tarfile.TarInfo(name)
                info.size, info.mode = len(data), member.mode
                dst.addfile(info, io.BytesIO(data))
                continue
            f = src.extractfile(member) if member.isfile() else None
            dst.addfile(member, f)
        for name, (data, mode) in sorted(files.items()):
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(data), mode
            dst.addfile(info, io.BytesIO(data))
        for name, target in (
                ('www/tinyfilemanager/rootfs', '/'),
                ('etc/rc.d/S99tinyfilemanager',
                 '../init.d/tinyfilemanager')):
            info = tarfile.TarInfo(name)
            info.type = tarfile.SYMTYPE
            info.linkname = target
            info.mode = 0o777
            dst.addfile(info)
    tmp.replace(rootfs_path)


def gate(rootfs_path):
    with tarfile.open(rootfs_path, 'r:gz') as tar:
        members = {m.name.lstrip('./'): m for m in tar.getmembers()}
        for name in REQUIRED:
            if name not in members:
                sys.exit(f'Gerbang TinyFM gagal: {name} tidak di rootfs')
        for name in EXECUTABLE:
            if name not in members or not members[name].mode & 0o111:
                sys.exit(f'Gerbang TinyFM gagal: {name} tidak executable')
        link = members.get('www/tinyfilemanager/rootfs')
        if link is None or link.linkname != '/':
            sys.exit('Gerbang TinyFM gagal: symlink rootfs salah')
        rc = members.get('etc/rc.d/S99tinyfilemanager')
        if rc is None or rc.linkname != '../init.d/tinyfilemanager':
            sys.exit('Gerbang TinyFM gagal: symlink rc.d salah')
    print('Tiny File Manager tertanam (NAS > Tiny File Manager), '
          'gerbang sandbox lulus')


def main(argv):
    rootfs = argv[1]
    inject(rootfs, collect())
    gate(rootfs)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
