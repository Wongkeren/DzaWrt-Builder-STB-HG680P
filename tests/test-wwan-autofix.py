#!/usr/bin/env python3
"""Auto-fix wwand tertanam hanya untuk manajer modem wwand."""
import importlib.util, io, json, os, pathlib, subprocess, tarfile, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    'apps', ROOT / 'scripts/inject-apps.py')
apps = importlib.util.module_from_spec(spec)
spec.loader.exec_module(apps)


def fake_rootfs(path):
    with tarfile.open(path, 'w:gz') as tar:
        for name, data in (('etc/config/network', b'config interface\n'),
                           ('etc/usb-mode.json', b'{\n}\n')):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))


def names(path):
    with tarfile.open(path, 'r:gz') as tar:
        return {m.name.lstrip('./'): m for m in tar.getmembers()}


def main():
    plan = apps.plan('25.12.7', False, False, False, 'wwand')
    assert plan['wwan_autofix'] is True
    assert plan['wwan_autofix_file'] == list(apps.AUTOFIX_FILES)
    plan = apps.plan('25.12.7', False, False, False, 'modemmanager')
    assert plan['wwan_autofix'] is False
    assert plan['wwan_autofix_file'] == []
    print('PASS rencana-wwand-saja')

    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td)
        rootfs = td / 'rootfs.tar.gz'
        fake_rootfs(rootfs)
        wwand = {f'wwand-{i}.apk': b'apk' for i in range(7)}
        apps.plant(rootfs, {}, wwand)
        apps.gate(rootfs, {}, wwand)
        got = names(rootfs)
        for rel in apps.AUTOFIX_FILES:
            assert rel in got and got[rel].mode & 0o111, rel
        assert 'etc/uci-defaults/97-dzawrt-wwan-autofix' in got
        # Tanam ulang (idempotent): tidak ada duplikat.
        apps.plant(rootfs, {}, wwand)
        with tarfile.open(rootfs, 'r:gz') as tar:
            all_names = [m.name.lstrip('./') for m in tar.getmembers()]
        assert len(all_names) == len(set(all_names)), all_names
        # Ganti ke ModemManager: auto-fix harus hilang bersih.
        apps.plant(rootfs, {}, {})
        apps.gate(rootfs, {}, {})
        got = names(rootfs)
        for rel in apps.AUTOFIX_FILES:
            assert rel not in got, rel
        assert 'etc/uci-defaults/97-dzawrt-wwan-autofix' not in got
    print('PASS tanam-wwand-bersih-modemmanager')

    # Sintaks shell + tidak ada restart loop/rpcd restart.
    for rel in apps.AUTOFIX_FILES:
        data = (apps.AUTOFIX_DIR / rel).read_bytes()
        assert b'rpcd restart' not in data, rel
        assert subprocess.run(['sh', '-n'], input=data).returncode == 0
    assert subprocess.run(
        ['sh', '-n'], input=apps.AUTOFIX_SETUP.encode()).returncode == 0
    print('PASS sintaks-tanpa-rpcd-restart')

    # Setup boot pertama idempotent di rootfs tiruan.
    with tempfile.TemporaryDirectory() as td:
        r = pathlib.Path(td)
        for rel in apps.AUTOFIX_FILES:
            dst = r / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes((apps.AUTOFIX_DIR / rel).read_bytes())
        (r / 'etc').mkdir(exist_ok=True)
        (r / 'etc/usb-mode.json').write_text(json.dumps({
            '12d1:15c1': {'*': {'msg': [], 'config': 0}},
            '413c:81d7': {'*': {'msg': [], 'config': 0}},
            '1234:5678': {'*': {'msg': [0]}},
            '1199:901f': {'*': {'msg': [], 'config': 1}},
        }, indent=1))
        env = dict(os.environ, DZAWRT_ROOT=str(r))
        for _ in range(2):
            proc = subprocess.run(['sh', '-c', apps.AUTOFIX_SETUP],
                                  env=env, capture_output=True, text=True)
            assert proc.returncode == 0, proc.stderr
        conf = (r / 'etc/sysupgrade.conf').read_text().splitlines()
        assert len(conf) == len(set(conf)) == 8, conf
        assert (r / 'etc/rc.d/S99dzawrt-wwan-autofix').is_symlink()
        assert (r / 'etc/hotplug.d/net/99-dzawrt-wwan').is_symlink()
        cleaned = (r / 'etc/usb-mode.json').read_text()
        assert '12d1:15c1' not in cleaned
        assert '413c:81d7' not in cleaned
        assert '1234:5678' in cleaned
        assert '1199:901f' in cleaned
    print('PASS setup-idempotent-usbmode')
    print('ALL PASS')


if __name__ == '__main__':
    main()
