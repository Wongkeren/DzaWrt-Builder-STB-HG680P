#!/usr/bin/env python3
"""Tanam Tiny File Manager ke rootfs HG680P; dependensi php8 ikut rootfs ASU.
Sesudah tanam gerbang sandbox memeriksa menu/init.d/config/index.php + symlink + rc.d.
Daftar file root wajib tampil habis flash: root_path langsung '/.' (init.d,
bukan lewat symlink rootfs; '/' saja dipangkas rtrim index.php jadi
kosong), scandir tanpa gerbang is_readable, php.ini dipatch (memory_limit 16M, session.save_path
/tmp, log error PHP). Auth TinyFM mati bawaan (use_auth=0, tanpa login admin/admin terpisah); akses langsung /tinyfilemanager/ di LAN ikut terbuka tanpa login LuCI, jangan buka port web ke WAN."""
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
           ('upload_max_filesize', '2G'), ('max_file_uploads', '200'),
           ('session.save_path', '"/tmp"'), ('log_errors', 'On'),
           ('error_log', '/tmp/php-error.log'))
# Mode executable dipaksa: checkout Actions memberi 644 untuk semua
# berkas, jadi mode tidak boleh bergantung berkas sumber.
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
    # Daftar kosong tanpa error: gerbang is_readable pada symlink rootfs
    # bisa membuat objects kosong diam-diam di php-cgi. scandir langsung,
    # kegagalan dicatat ke log PHP agar terlihat, bukan blank senyap.
    _idx, _mode = files['www/tinyfilemanager/index.php']
    _old = b"$objects = is_readable($path) ? scandir($path) : array();"
    _new = (b"$objects = @scandir($path); if ($objects === false) { "
            b"error_log('TinyFM scandir gagal: ' . $path); "
            b"$objects = array(); }")
    if _old not in _idx:
        sys.exit('TinyFM index.php: baris scandir tidak ditemukan')
    _idx = _idx.replace(_old, _new)
    # Render berhenti sesudah </thead> di perangkat: baris pertama
    # memanggil filemtime/date/decoct(fileperms)/posix_*. Di PHP 8
    # date()/decoct() melempar TypeError bila stat mengembalikan false,
    # dan lng() memuat ulang translation.json (118 KB) tiap panggilan.
    # Cast aman + cache translasi + log shutdown agar tidak blank senyap.
    for _a, _b in (
            (b"$modif_raw = filemtime($path . '/' . $f);",
             b"$modif_raw = (int) @filemtime($path . '/' . $f);"),
            (b"$perms = substr(decoct(fileperms($path . '/' . $f)), -4);",
             b"$perms = substr(decoct((int) @fileperms($path . '/' . $f)), -4);"),
            (b"posix_getpwuid(fileowner($path . '/' . $f))",
             b"posix_getpwuid((int) @fileowner($path . '/' . $f))"),
            (b"posix_getgrgid(filegroup($path . '/' . $f))",
             b"posix_getgrgid((int) @filegroup($path . '/' . $f))")):
        if _a not in _idx:
            sys.exit(f'TinyFM index.php: pola tidak ditemukan: {_a!r}')
        _idx = _idx.replace(_a, _b)
    _a = b"function fm_get_translations($tr)\n{\n    try {"
    _b = (b"function fm_get_translations($tr)\n{\n"
          b"    static $cache = null;\n"
          b"    if ($cache !== null) return $cache;\n    try {")
    if _a not in _idx:
        sys.exit('TinyFM index.php: fm_get_translations tidak ditemukan')
    _idx = _idx.replace(_a, _b)
    _idx = _idx.replace(b"            return $tr;",
                        b"            return $cache = $tr;")
    _a = b"define('VERSION', '2.6');"
    _b = (_a + b"\nregister_shutdown_function(function () { "
          b"$e = error_get_last(); if ($e && ($e['type'] & "
          b"(E_ERROR | E_PARSE | E_CORE_ERROR | E_COMPILE_ERROR))) "
          b"error_log('TinyFM fatal: ' . $e['message'] . ' di ' . "
          b"$e['file'] . ':' . $e['line']); });")
    if _a not in _idx:
        sys.exit('TinyFM index.php: VERSION tidak ditemukan')
    _idx = _idx.replace(_a, _b, 1)
    files['www/tinyfilemanager/index.php'] = (_idx, _mode)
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
                    if re.search(rf'^{re.escape(key)} *=', txt, flags=re.M):
                        txt = re.sub(rf'^({re.escape(key)}) *=.*$',
                                     rf'\1 = {val}', txt, flags=re.M)
                    else:
                        txt += f'{key} = {val}\n'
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
        idx = members.get('www/tinyfilemanager/index.php')
        data = tar.extractfile(idx).read() if idx else b''
        if b'TinyFM scandir gagal' not in data or b'is_readable($path)' in data or b'TinyFM fatal' not in data or b'(int) @filemtime' not in data or b'static $cache' not in data:
            sys.exit('Gerbang TinyFM gagal: fallback scandir tidak ada')
        cfgm = members.get('etc/config/tinyfilemanager')
        cfg = tar.extractfile(cfgm).read().decode() if cfgm else ''
        if "option use_auth '0'" not in cfg:
            sys.exit('Gerbang TinyFM gagal: use_auth bawaan bukan 0')
        initm = members.get('etc/init.d/tinyfilemanager')
        init = tar.extractfile(initm).read().decode() if initm else ''
        if r"\1 '/.';" not in init:
            sys.exit('Gerbang TinyFM gagal: root_path langsung /. tidak ada')
    print('Tiny File Manager tertanam (NAS > Tiny File Manager), '
          'gerbang sandbox lulus')


def main(argv):
    rootfs = argv[1]
    inject(rootfs, collect())
    gate(rootfs)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
