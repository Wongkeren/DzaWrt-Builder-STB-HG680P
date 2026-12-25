#!/usr/bin/env python3
"""Uji sandbox driver RTL8189FS 8189fs, tanpa jaringan.

Membuktikan logika compile (pin source, penonaktifan EXPORT_SYMBOL,
penyesuaian header, baca vermagic), penanaman .ko ke partisi rootfs
image sintetis MBR+ext4 lewat debugfs beserta gerbang baca-kembali
dan idempotensi modules.dep/alias, kegagalan jelas collect-image
bila folder hasil compile tidak ada, dan workflow-siap memuat
langkah compile 8189 + pilihan AdGuard Home tanpa pilihan lama
yang sudah dihapus. Compile sungguhan terhadap header kernel
ophub/Flippy 6.12 dibuktikan terpisah di sandbox; tes ini tidak
mengklaim bukti hardware varian RTL8189FS.
"""
import gzip, importlib.util, json, os, pathlib, shutil, struct
import subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
UTS = '6.12.123-ophub'
VERMAGIC = UTS + ' SMP preempt mod_unload aarch64'


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def buat_image(td):
    """Image MBR sintetis: partisi boot dummy + rootfs ext4."""
    rootdir = td / 'rootdir'
    modul = rootdir / 'lib/modules' / UTS
    modul.mkdir(parents=True)
    (modul / 'modules.dep').write_text(
        'kernel/net/wireless/cfg80211.ko: kernel/net/rfkill/rfkill.ko\n')
    (modul / 'modules.alias').write_text('alias platform:contoh contoh\n')
    md = rootdir / 'etc/modules.d'
    md.mkdir(parents=True)
    for nama in ('8189es', '8189fs', 'rtl8188fu', 's9082c', 'ssv6051'):
        (md / nama).write_text(nama + '\n')
    partisi = td / 'rootfs.img'
    ukuran_partisi = 32 * 1024 * 1024
    with open(partisi, 'wb') as f:
        f.truncate(ukuran_partisi)
    proc = subprocess.run(
        ['mkfs.ext4', '-q', '-d', str(rootdir), str(partisi)],
        capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    offset = 1024 * 1024
    img = td / 'image.img'
    with open(img, 'wb') as f:
        f.truncate(offset + ukuran_partisi)
        f.seek(offset)
        f.write(partisi.read_bytes())
        mbr = bytearray(512)
        # Partisi 1: boot dummy 512KiB; partisi 2: rootfs ext4.
        for i, (tipe, mulai, sektor) in enumerate((
                (0x0c, 2048, 1024),
                (0x83, offset // 512, ukuran_partisi // 512))):
            entri = 446 + i * 16
            mbr[entri + 4] = tipe
            struct.pack_into('<II', mbr, entri + 8, mulai, sektor)
        mbr[510:512] = b'\x55\xaa'
        f.seek(0)
        f.write(mbr)
    gz = td / 'openwrt_amlogic_s905x_k6.12.123.img.gz'
    with open(img, 'rb') as src, gzip.open(gz, 'wb') as dst:
        shutil.copyfileobj(src, dst)
    return gz, offset, ukuran_partisi


def folder_modul(td):
    folder = td / 'wifi-8189'
    folder.mkdir()
    manifest = {'utsrelease': UTS, 'vermagic': VERMAGIC, 'modul': {}}
    for nama, alias in (('8189fs', 'sdio:c*v024CdF179*'),):
        # ELF asli dengan section .modinfo: depmod sungguhan harus
        # mengindeks alias-nya. ELF tiruan tidak terindeks depmod,
        # sehingga gerbang alias.bin lulus palsu di sandbox dan
        # baru gagal di runner (workflow run #38: alias dinetralkan
        # sebagian menyisakan 024CdF179 di modules.alias.bin).
        cc = shutil.which('cc') or shutil.which('gcc')
        if cc:
            sumber = td / f'{nama}-modinfo.c'
            sumber.write_text(
                '__attribute__((section(".modinfo"), used))\n'
                'static const char modinfo[] =\n'
                f'  "name={nama}\\0"\n'
                f'  "alias={alias}\\0"\n'
                f'  "vermagic={VERMAGIC}\\0"\n'
                '  "depends=cfg80211,rfkill\\0";\n'
                'int dummy;\n')
            proc = subprocess.run(
                [cc, '-c', str(sumber), '-o', str(folder / f'{nama}.ko')],
                capture_output=True, text=True)
            assert proc.returncode == 0, proc.stderr
        else:
            data = (b'\x7fELF tiruan\x00name=' + nama.encode() +
                    b'\x00alias=' + alias.encode() +
                    b'\x00vermagic=' + VERMAGIC.encode() + b'\x00')
            (folder / f'{nama}.ko').write_bytes(data)
        manifest['modul'][nama] = {'alias': alias}
    (folder / 'manifest.json').write_text(json.dumps(manifest))
    return folder


def main():
    build = load('build_8189', ROOT / 'scripts/build-8189.py')
    assert set(build.DRIVER) == {'8189fs'}
    assert build.DRIVER['8189fs']['alias'] == 'sdio:c*v024CdF179*'
    for info in build.DRIVER.values():
        assert len(info['commit']) == 40 and len(info['sha256']) == 64
        assert info['make'] == ('CONFIG_POWER_SAVING=n',
                                'CONFIG_RTW_DEBUG=n', 'CONFIG_80211W=y')
    assert build.vermagic_dari_ko(
        b'x\x00vermagic=' + VERMAGIC.encode() + b'\x00') == VERMAGIC
    print('PASS pin-driver-vermagic')

    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td)
        (td / 'a.c').write_text(
            'int rtw_x;\nEXPORT_SYMBOL(rtw_x);\n'
            'EXPORT_SYMBOL_GPL(rtw_y);\nint lain;\n')
        (td / 'Makefile').write_text(
            'EXTRA_CFLAGS += -DCONFIG_CONCURRENT_MODE\n')
        assert build.nonaktifkan_concurrent_mode(td) == 1
        assert '# EXTRA_CFLAGS += -DCONFIG_CONCURRENT_MODE' in \
            (td / 'Makefile').read_text()
        assert build.nonaktifkan_export_symbol(td) == 2
        isi = (td / 'a.c').read_text()
        assert 'EXPORT_SYMBOL(' not in isi and 'int lain;' in isi
        # Penyesuaian header: flag alignment mati, host tools terbangun.
        header = td / 'header'
        (header / 'include/config').mkdir(parents=True)
        (header / 'scripts/basic').mkdir(parents=True)
        (header / 'scripts/mod').mkdir(parents=True)
        for nama in ('.config', 'include/config/auto.conf'):
            (header / nama).write_text(
                'CONFIG_CC_HAS_MIN_FUNCTION_ALIGNMENT=y\n')
        (header / 'scripts/basic/fixdep.c').write_text(
            'int main(void){return 0;}\n')
        for nama in ('modpost', 'file2alias', 'sumversion', 'symsearch'):
            (header / f'scripts/mod/{nama}.c').write_text(
                'int main(void){return 0;}\n' if nama == 'modpost'
                else f'int x_{nama};\n')
        build.sesuaikan_header(header)
        assert 'CONFIG_CC_HAS_MIN_FUNCTION_ALIGNMENT=y' not in \
            (header / '.config').read_text()
        assert os.access(header / 'scripts/basic/fixdep', os.X_OK)
        assert os.access(header / 'scripts/mod/modpost', os.X_OK)
    print('PASS export-symbol-header')

    if shutil.which('debugfs') and shutil.which('mkfs.ext4'):
        with tempfile.TemporaryDirectory() as td:
            td = pathlib.Path(td)
            gz, offset, ukuran = buat_image(td)
            folder = folder_modul(td)
            for putaran in (1, 2):  # putaran 2: idempoten
                proc = subprocess.run(
                    [sys.executable,
                     str(ROOT / 'scripts/inject-8189-image.py'),
                     '--modules', str(folder), str(gz)],
                    capture_output=True, text=True)
                assert proc.returncode == 0, proc.stderr
            img = td / 'kembali.img'
            with gzip.open(gz, 'rb') as src, open(img, 'wb') as dst:
                shutil.copyfileobj(src, dst)
            partisi = td / 'partisi-kembali.img'
            with open(img, 'rb') as src, open(partisi, 'wb') as dst:
                src.seek(offset)
                dst.write(src.read(ukuran))
            for nama in ('8189fs',):
                kembali = td / f'{nama}.ko'
                jalur = (f'/lib/modules/{UTS}/kernel/drivers/net/'
                         f'wireless/realtek/8189/{nama}.ko')
                proc = subprocess.run(
                    ['debugfs', '-R', f'dump {jalur} {kembali}',
                     str(partisi)], capture_output=True, text=True)
                assert proc.returncode == 0 and kembali.exists()
                assert VERMAGIC.encode() in kembali.read_bytes()
            kembali = td / 'modules.dep'
            subprocess.run(
                ['debugfs', '-R',
                 f'dump /lib/modules/{UTS}/modules.dep {kembali}',
                 str(partisi)], capture_output=True, text=True)
            isi = kembali.read_text()
            assert '8189es.ko' not in isi, isi
            assert isi.count('8189fs.ko') == 1, isi
            # Alias SDIO dinetralkan seluruhnya: tidak ada sdio/F179
            # di modules.alias maupun modules.alias.bin hasil depmod
            # (regresi run #38), indeks .bin hasil depmod ada.
            kembali = td / 'modules.alias'
            subprocess.run(
                ['debugfs', '-R',
                 f'dump /lib/modules/{UTS}/modules.alias {kembali}',
                 str(partisi)], capture_output=True, text=True)
            isi_alias = kembali.read_text()
            assert 'sdio:' not in isi_alias, isi_alias
            assert 'F179' not in isi_alias, isi_alias
            for binf in ('modules.dep.bin', 'modules.alias.bin'):
                kembali = td / binf
                subprocess.run(
                    ['debugfs', '-R',
                     f'dump /lib/modules/{UTS}/{binf} {kembali}',
                     str(partisi)], capture_output=True, text=True)
                assert kembali.exists() and kembali.stat().st_size > 0
                assert b'F179' not in kembali.read_bytes(), binf
                assert b'f179' not in kembali.read_bytes(), binf
        print('PASS tanam-image-idempoten')
    else:
        print('LEWAT tanam-image: debugfs/mkfs.ext4 tidak ada')

    # Deteksi filesystem partisi: packaging ophub terkini rootfs
    # btrfs (bukan ext4), debugfs tidak bisa membacanya.
    inject = load('inject_8189', ROOT / 'scripts/inject-8189-image.py')
    # Regresi run #38: netralisasi alias harus menghapus ID
    # perangkatnya juga, panjang byte tetap.
    contoh = b'x\x00alias=sdio:c*v024CdF179*\x00depends=cfg80211\x00'
    netral = inject.lumpuhkan_alias(contoh)
    assert len(netral) == len(contoh)
    assert b'sdio' not in netral and b'F179' not in netral
    assert netral.endswith(b'\x00depends=cfg80211\x00')
    print('PASS netralisasi-alias-penuh')
    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td)
        palsu = td / 'btrfs.img'
        with open(palsu, 'wb') as f:
            f.truncate(1024 * 1024)
            f.seek(65600)
            f.write(b'_BHRfS_M')
        assert inject.deteksi_fs(palsu) == 'btrfs'
        palsu2 = td / 'ext.img'
        with open(palsu2, 'wb') as f:
            f.truncate(1024 * 1024)
            f.seek(1080)
            f.write(b'\x53\xef')
        assert inject.deteksi_fs(palsu2) == 'ext'
    print('PASS deteksi-fs-btrfs-ext')

    # Tanam ke image rootfs btrfs sintetis bila mkfs.btrfs ada dan
    # loop mount diizinkan (runner GitHub: sudo tanpa kata sandi).
    if shutil.which('mkfs.btrfs'):
        with tempfile.TemporaryDirectory() as td:
            td = pathlib.Path(td)
            rootdir = td / 'rootdir'
            modul = rootdir / 'lib/modules' / UTS
            modul.mkdir(parents=True)
            (modul / 'modules.dep').write_text(
                'kernel/net/wireless/cfg80211.ko: '
                'kernel/net/rfkill/rfkill.ko\n')
            (modul / 'modules.alias').write_text(
                'alias platform:contoh contoh\n')
            partisi = td / 'rootfs-btrfs.img'
            ukuran_partisi = 256 * 1024 * 1024
            with open(partisi, 'wb') as f:
                f.truncate(ukuran_partisi)
            proc = subprocess.run(
                ['mkfs.btrfs', '-q', '-r', str(rootdir), str(partisi)],
                capture_output=True, text=True)
            assert proc.returncode == 0, proc.stderr
            offset = 1024 * 1024
            img = td / 'image.img'
            with open(img, 'wb') as f:
                f.truncate(offset + ukuran_partisi)
                f.seek(offset)
                f.write(partisi.read_bytes())
                mbr = bytearray(512)
                for i, (tipe, mulai, sektor) in enumerate((
                        (0x0c, 2048, 1024),
                        (0x83, offset // 512, ukuran_partisi // 512))):
                    entri = 446 + i * 16
                    mbr[entri + 4] = tipe
                    struct.pack_into('<II', mbr, entri + 8, mulai, sektor)
                mbr[510:512] = b'\x55\xaa'
                f.seek(0)
                f.write(mbr)
            gz = td / 'openwrt_amlogic_s905x_k6.12.123.img.gz'
            with open(img, 'rb') as src, gzip.open(gz, 'wb') as dst:
                shutil.copyfileobj(src, dst)
            folder = folder_modul(td)
            proc = subprocess.run(
                [sys.executable,
                 str(ROOT / 'scripts/inject-8189-image.py'),
                 '--modules', str(folder), str(gz)],
                capture_output=True, text=True)
            if proc.returncode != 0 and 'loop-mount' in proc.stderr:
                print('LEWAT tanam-btrfs: loop mount tidak diizinkan '
                      'di lingkungan ini')
            else:
                assert proc.returncode == 0, proc.stderr
                assert 'btrfs' in proc.stdout
                print('PASS tanam-image-btrfs')
    else:
        print('LEWAT tanam-btrfs: mkfs.btrfs tidak ada')

    # collect-image: WiFi menyala tanpa folder hasil compile = gagal
    # jelas, bukan image tanpa driver RTL8189FS.
    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td)
        (td / 'openwrt/out').mkdir(parents=True)
        with gzip.open(td / 'openwrt/out/hg680p-test.img.gz', 'wb') as f:
            f.write(b'image-tiruan')
        proc = subprocess.run(
            ['bash', str(ROOT / 'scripts/collect-image.sh'),
             '25.12.7', '6.12.y', '1536', 'wifi_internal=true'],
            cwd=td, capture_output=True, text=True,
            env={**os.environ, 'DZA_SKIP_VERIFY_BOOT': '1'})
        assert proc.returncode != 0
        assert '8189' in (proc.stdout + proc.stderr)
    print('PASS collect-gagal-jelas')

    wf = (ROOT / 'workflow-siap/builder-hg680p.yml').read_text()
    assert 'scripts/build-8189.py' in wf
    assert 'gcc-aarch64-linux-gnu' in wf and 'e2fsprogs' in wf
    assert 'adguard:' in wf and 'AdGuard Home' in wf
    for terlarang in ('dzaparental', 'control_manager', 'control-manager'):
        assert terlarang not in wf.lower(), terlarang
    try:
        import yaml
    except ImportError:
        yaml = None
    if yaml is not None:
        dok = yaml.safe_load(wf)
        pemicu = dok.get(True) or dok.get('on')
        assert 'workflow_dispatch' in pemicu
    print('PASS workflow-siap')
    print('Semua uji sandbox 8189 lulus')
    return 0


if __name__ == '__main__':
    sys.exit(main())
