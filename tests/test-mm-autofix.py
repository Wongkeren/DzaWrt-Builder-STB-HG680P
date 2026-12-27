#!/usr/bin/env python3
"""Auto-fix ModemManager tertanam hanya untuk manajer modem modemmanager."""
import importlib.util, io, json, os, pathlib, subprocess, tarfile, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    'apps', ROOT / 'scripts/inject-apps.py')
apps = importlib.util.module_from_spec(spec)
spec.loader.exec_module(apps)

import os, pathlib, subprocess, tempfile

SYSFS = '/sys/devices/platform/soc/usb1/1-1'

def make_env(td, ports, state):
    td = pathlib.Path(td); root = td/'root'; stub = td/'stub'
    (root/'etc/config').mkdir(parents=True); (root/'tmp').mkdir(parents=True)
    (root/'etc/config/network').write_text('config interface\n')
    stub.mkdir()
    statefile = td/'uci-state'; statefile.write_text(state)
    (stub/'uci').write_text(f'''#!/bin/sh
S="{statefile}"
case "$1" in
 -q) shift; exec "$0" "$@" ;;
 show) while IFS='=' read -r k v; do [ -n "$k" ] && echo "$k='$v'"; done < "$S" ;;
 get) v=$(sed -n "s|^$2=||p" "$S" | head -n1); [ -n "$v" ] && echo "$v" || exit 1 ;;
 set) k="${{2%%=*}}"; v="${{2#*=}}"; grep -v "^$k=" "$S" > "$S.tmp" || true; echo "$k=$v" >> "$S.tmp"; mv "$S.tmp" "$S" ;;
 delete) grep -v "^$2=" "$S" > "$S.tmp" || true; mv "$S.tmp" "$S" ;;
 add_list) echo "$2" >> "$S" ;;
 commit|changes) ;;
 *) ;;
esac
exit 0
''')
    (stub/'mmcli').write_text(f'''#!/bin/sh
case "$1" in
 -L) echo "    /org/freedesktop/ModemManager1/Modem/0 [DzaWrt] Adapter" ;;
 -m) printf '%s\n' "  System | device: {SYSFS}" "  Status | state: registered" "  Ports  | ports: {ports}" ;;
esac
''')
    (stub/'pidof').write_text('#!/bin/sh\n[ "$1" = ModemManager ] && echo 123 && exit 0\nexit 1\n')
    for name in ('modprobe','ubus','logger','ifup','ifstatus'):
        (stub/name).write_text('#!/bin/sh\nexit 0\n')
    for f in stub.iterdir(): f.chmod(0o755)
    env = dict(os.environ, PATH=f"{stub}:{os.environ['PATH']}",
               DZAWRT_MM_ROOT=str(root), DZAWRT_MM_SLEEP='0', DZAWRT_MM_TRIES='2')
    return root, statefile, env

def run_worker(worker, ports, state):
    with tempfile.TemporaryDirectory() as td:
        root, statefile, env = make_env(td, ports, state)
        proc = subprocess.run(['sh', str(worker)], env=env,
                              capture_output=True, text=True)
        assert proc.returncode == 0, (proc.stdout, proc.stderr)
        log = (root/'root/.dzawrt-files/modemmanager/autofix.log').read_text()
        return statefile.read_text(), log

def check_worker(worker):
    # PPP/3G -> ModemManager bila ada port net QMI/MBIM/NCM, APN dipertahankan.
    st, log = run_worker(worker, 'wwan0 (net), cdc-wdm0 (qmi), ttyUSB2 (at)',
        "network.wwan.proto=3g\nnetwork.wwan.device=/dev/ttyUSB0\nnetwork.wwan.apn=internet\nnetwork.wwan.service=umts\n")
    assert 'network.wwan.proto=modemmanager' in st, st
    assert f'network.wwan.device={SYSFS}' in st, st
    assert 'network.wwan.apn=internet' in st, st
    assert 'service' not in st, st
    print('PASS ppp-ke-modemmanager-qmi')
    # Interface ModemManager dengan device /dev diperbaiki ke sysfs path.
    st, log = run_worker(worker, 'wwan0 (net), cdc-wdm0 (mbim)',
        "network.wwan.proto=modemmanager\nnetwork.wwan.device=/dev/cdc-wdm0\n")
    assert f'network.wwan.device={SYSFS}' in st, st
    print('PASS device-sysfs-diperbaiki')
    # Belum ada interface modem: dibuat wwan proto modemmanager.
    st, log = run_worker(worker, 'wwan0 (net), ttyUSB1 (at)',
        "network.lan.proto=static\nfirewall.@zone[1].name=wan\n")
    assert 'network.wwan.proto=modemmanager' in st, st
    assert f'network.wwan.device={SYSFS}' in st, st
    print('PASS interface-wwan-dibuat')
    # Hanya serial/AT: PPP cadangan terakhir, tidak dipaksa.
    st, log = run_worker(worker, 'ttyUSB0 (at), ttyUSB1 (ppp)',
        "network.wwan.proto=3g\nnetwork.wwan.device=/dev/ttyUSB0\n")
    assert 'network.wwan.proto=3g' in st, st
    assert 'cadangan terakhir' in log, log
    print('PASS ppp-cadangan-terakhir')
    # Idempotent: jalan kedua tidak mengubah lagi.
    st, log = run_worker(worker, 'wwan0 (net), cdc-wdm0 (qmi)',
        f"network.wwan.proto=modemmanager\nnetwork.wwan.device={SYSFS}\nnetwork.wwan.iptype=ipv4v6\nnetwork.wwan.force_connection=1\n")
    assert 'sudah benar' in log, log
    print('PASS idempotent')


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
    plan = apps.plan('25.12.7', False, False, False, 'modemmanager')
    assert plan['mm_autofix'] is True
    assert plan['mm_autofix_file'] == list(apps.MM_AUTOFIX_FILES)
    assert plan['wwan_autofix'] is False
    plan = apps.plan('24.10.8', False, False, False, 'modemmanager')
    assert plan['mm_autofix'] is True
    plan = apps.plan('25.12.7', False, False, False, 'wwand')
    assert plan['mm_autofix'] is False
    assert plan['mm_autofix_file'] == []
    print('PASS rencana-modemmanager-saja')

    with tempfile.TemporaryDirectory() as td:
        rootfs = pathlib.Path(td) / 'rootfs.tar.gz'
        fake_rootfs(rootfs)
        apps.plant(rootfs, {}, {}, mm_autofix=True)
        apps.gate(rootfs, {}, {}, mm_autofix=True)
        got = names(rootfs)
        for rel in apps.MM_AUTOFIX_FILES:
            assert rel in got and got[rel].mode & 0o111, rel
        assert 'etc/uci-defaults/97-dzawrt-mm-autofix' in got
        for rel in apps.AUTOFIX_FILES:
            assert rel not in got, rel
        apps.plant(rootfs, {}, {}, mm_autofix=True)
        with tarfile.open(rootfs, 'r:gz') as tar:
            all_names = [m.name.lstrip('./') for m in tar.getmembers()]
        assert len(all_names) == len(set(all_names)), all_names
        # Ganti ke wwand: auto-fix ModemManager hilang bersih.
        wwand = {f'wwand-{i}.apk': b'apk' for i in range(7)}
        apps.plant(rootfs, {}, wwand)
        apps.gate(rootfs, {}, wwand)
        got = names(rootfs)
        for rel in apps.MM_AUTOFIX_FILES:
            assert rel not in got, rel
        assert 'etc/uci-defaults/97-dzawrt-mm-autofix' not in got
    print('PASS tanam-modemmanager-bersih-wwand')

    for rel in apps.MM_AUTOFIX_FILES:
        data = (apps.MM_AUTOFIX_DIR / rel).read_bytes()
        assert b'rpcd restart' not in data, rel
        assert subprocess.run(['sh', '-n'], input=data).returncode == 0
    assert subprocess.run(
        ['sh', '-n'], input=apps.MM_AUTOFIX_SETUP.encode()).returncode == 0
    print('PASS sintaks-tanpa-rpcd-restart')

    with tempfile.TemporaryDirectory() as td:
        r = pathlib.Path(td)
        for rel in apps.MM_AUTOFIX_FILES:
            dst = r / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes((apps.MM_AUTOFIX_DIR / rel).read_bytes())
        (r / 'etc').mkdir(exist_ok=True)
        (r / 'etc/usb-mode.json').write_text(json.dumps({
            '12d1:15c1': {'*': {'msg': [], 'config': 0}},
            '413c:81d7': {'*': {'msg': [], 'config': 0}},
            '1234:5678': {'*': {'msg': [0]}},
            '1199:901f': {'*': {'msg': [], 'config': 1}},
        }, indent=1))
        env = dict(os.environ, DZAWRT_ROOT=str(r))
        for _ in range(2):
            proc = subprocess.run(['sh', '-c', apps.MM_AUTOFIX_SETUP],
                                  env=env, capture_output=True, text=True)
            assert proc.returncode == 0, proc.stderr
        conf = (r / 'etc/sysupgrade.conf').read_text().splitlines()
        assert len(conf) == len(set(conf)) == 7, conf
        assert (r / 'etc/rc.d/S99dzawrt-mm-autofix').is_symlink()
        cleaned = (r / 'etc/usb-mode.json').read_text()
        assert '12d1:15c1' not in cleaned
        assert '413c:81d7' not in cleaned
        assert '1234:5678' in cleaned
        assert '1199:901f' in cleaned
    print('PASS setup-idempotent-usbmode')

    check_worker(apps.MM_AUTOFIX_DIR / 'usr/sbin/dzawrt-mm-autofix')
    print('ALL PASS')


if __name__ == '__main__':
    main()
