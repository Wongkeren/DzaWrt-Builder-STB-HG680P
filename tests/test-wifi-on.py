#!/usr/bin/env python3
"""Uji sandbox patch wifi-on K6: satu radio, config UCI disabled
(AP hostapd langsung bypass netifd), sta tak diubah, hotplug."""
import os, pathlib, subprocess, sys, tarfile, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
PATCH = ROOT / 'openwrt/hg680p/patch-wifi-on/usr/lib/dzawrt/wifi-on.sh'

FAKE_UCI = '''#!/usr/bin/env python3
import os, pathlib, sys
state = pathlib.Path(os.environ['FAKE_STATE'])
args = [a for a in sys.argv[1:] if a != '-q']
data = {}
if state.exists():
    for line in state.read_text().splitlines():
        if '=' in line:
            k, v = line.split('=', 1)
            data[k] = v
def save():
    state.write_text(''.join(f'{k}={v}\\n' for k, v in sorted(data.items())))
cmd = args[0] if args else ''
if cmd == 'show':
    if not any(k.startswith('wireless.') for k in data):
        sys.exit(1)
    for k in sorted(data):
        print(f'{k}={data[k]}')
elif cmd == 'get':
    if args[1] in data:
        print(data[args[1]])
    else:
        sys.exit(1)
elif cmd == 'set':
    k, v = args[1].split('=', 1)
    data[k] = v
    save()
elif cmd == 'delete':
    pref = args[1] + '.'
    data = {k: v for k, v in data.items() if k != args[1] and not k.startswith(pref)}
    save()
elif cmd == 'commit':
    pass
'''

FAKE_WIFI = '''#!/bin/sh
# wifi config tiruan: buat konfigurasi dari radio terdeteksi.
if [ "$1" = "config" ] && [ -n "$FAKE_RADIO" ]; then
    "$DZAWRT_WIFI_UCI" set "wireless.$FAKE_RADIO=wifi-device"
    "$DZAWRT_WIFI_UCI" set "wireless.$FAKE_RADIO.phy=phy0"
    "$DZAWRT_WIFI_UCI" set "wireless.$FAKE_RADIO.disabled=1"
    "$DZAWRT_WIFI_UCI" set "wireless.default_$FAKE_RADIO=wifi-iface"
    "$DZAWRT_WIFI_UCI" set "wireless.default_$FAKE_RADIO.device=$FAKE_RADIO"
    "$DZAWRT_WIFI_UCI" set "wireless.default_$FAKE_RADIO.mode=ap"
    "$DZAWRT_WIFI_UCI" set "wireless.default_$FAKE_RADIO.ssid=OpenWrt"
    "$DZAWRT_WIFI_UCI" set "wireless.default_$FAKE_RADIO.disabled=1"
fi
exit 0
'''


def run_case(name, initial, radio='', phy=True):
    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td)
        (td / 'tmp').mkdir()
        (td / 'sys/class/ieee80211/phy0').mkdir(parents=True) if phy else (td / 'sys/class/ieee80211').mkdir(parents=True)
        state = td / 'state'
        state.write_text(initial)
        uci = td / 'uci'; uci.write_text(FAKE_UCI); uci.chmod(0o755)
        wifi = td / 'wifi'; wifi.write_text(FAKE_WIFI); wifi.chmod(0o755)
        env = dict(os.environ, DZAWRT_WIFI_ROOT=str(td),
                   DZAWRT_WIFI_UCI=str(uci), DZAWRT_WIFI_BIN=str(wifi),
                   FAKE_STATE=str(state), FAKE_RADIO=radio)
        proc = subprocess.run(['sh', str(PATCH), 'firstboot'],
                              env=env, capture_output=True, text=True)
        assert proc.returncode == 0, f'{name}: rc={proc.returncode} {proc.stderr}'
        data = dict(line.split('=', 1) for line in
                    state.read_text().splitlines() if '=' in line)
        marker = (td / 'etc/dzawrt-wifi-on.done').exists()
        hotplug = (td / 'etc/hotplug.d/ieee80211/99-dzawrt-wifi-on').exists()
        print(f'PASS {name}')
        return data, marker, hotplug, td, env, state


def main():
    # 1. AP bawaan mati (kasus lama Build #8) -> aktif, SSID DzaWrt.
    data, marker, hotplug, *_ = run_case('ap-bawaan-mati', '''\
wireless.radio0=wifi-device
wireless.radio0.phy=phy0
wireless.radio0.disabled=1
wireless.default_radio0=wifi-iface
wireless.default_radio0.device=radio0
wireless.default_radio0.mode=ap
wireless.default_radio0.ssid=OpenWrt
wireless.default_radio0.disabled=1
''')
    assert data['wireless.radio0.disabled'] == '1'
    assert data['wireless.default_radio0.disabled'] == '1'
    assert data['wireless.default_radio0.ssid'] == 'DzaWrt'
    assert data['wireless.default_radio0.network'] == 'lan'
    assert marker and hotplug

    # 2. Radio ada, belum ada AP -> AP dibuat.
    data, marker, *_ = run_case('radio-tanpa-ap', '''\
wireless.radio1=wifi-device
wireless.radio1.phy=phy0
wireless.radio1.disabled=1
''')
    assert data['wireless.default_radio1.ssid'] == 'DzaWrt'
    assert data['wireless.default_radio1.disabled'] == '1'
    assert marker

    # 3. Interface sta (WAN WiFi) tidak diubah; AP tetap dibuat.
    data, marker, *_ = run_case('sta-tidak-diubah', '''\
wireless.radio0=wifi-device
wireless.radio0.phy=phy0
wireless.radio0.disabled=0
wireless.sta0=wifi-iface
wireless.sta0.device=radio0
wireless.sta0.mode=sta
wireless.sta0.ssid=WiFiTetangga
wireless.sta0.network=wan
''')
    assert data['wireless.sta0.ssid'] == 'WiFiTetangga'
    assert data['wireless.sta0.network'] == 'wan'
    assert data['wireless.default_radio0.ssid'] == 'DzaWrt'

    # 4. Radio belum ada -> tanpa error, hotplug menunggu, belum selesai.
    data, marker, hotplug, *_ = run_case('radio-belum-ada', '', phy=False)
    assert not marker and hotplug

    # 5. Konfigurasi belum ada, wifi config membuatnya -> AP aktif.
    data, marker, *_ = run_case('config-dibuat', '', radio='radio0')
    assert data['wireless.default_radio0.ssid'] == 'DzaWrt'
    assert data['wireless.default_radio0.disabled'] == '1'
    assert marker


    # 5b. Radio hantu Generic unknown dibersihkan, hanya radio asli AP DzaWrt.
    data, marker, *_ = run_case('radio-hantu-dibersihkan', """\
wireless.radio0=wifi-device
wireless.radio0.disabled=1
wireless.default_radio0=wifi-iface
wireless.default_radio0.device=radio0
wireless.default_radio0.mode=ap
wireless.default_radio0.ssid=DzaWrt
wireless.default_radio0.disabled=1
wireless.radio1=wifi-device
wireless.radio1.phy=phy0
wireless.radio1.disabled=1
wireless.default_radio1=wifi-iface
wireless.default_radio1.device=radio1
wireless.default_radio1.mode=ap
wireless.default_radio1.ssid=DzaWrt
wireless.default_radio1.disabled=1
wireless.radio2=wifi-device
wireless.radio2.disabled=1
wireless.default_radio2=wifi-iface
wireless.default_radio2.device=radio2
wireless.default_radio2.mode=ap
wireless.default_radio2.ssid=OpenWrt
wireless.default_radio2.disabled=1
""")
    assert not any(k.startswith(('wireless.radio0','wireless.default_radio0','wireless.radio2','wireless.default_radio2')) for k in data)
    assert data['wireless.radio1.disabled'] == '1'
    assert data['wireless.default_radio1.ssid'] == 'DzaWrt'
    assert data['wireless.default_radio1.disabled'] == '1'
    assert marker

    # 6. Penanda selesai tidak menghentikan pembersihan radio lain;
    #    config tetap disabled (netifd tidak menyentuh radio).
    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td)
        (td / 'tmp').mkdir(); (td / 'etc').mkdir()
        (td / 'etc/dzawrt-wifi-on.done').write_text('')
        state = td / 'state'
        state.write_text('wireless.radio0=wifi-device\n'
                         'wireless.radio0.disabled=1\n')
        uci = td / 'uci'; uci.write_text(FAKE_UCI); uci.chmod(0o755)
        env = dict(os.environ, DZAWRT_WIFI_ROOT=str(td),
                   DZAWRT_WIFI_UCI=str(uci), FAKE_STATE=str(state))
        proc = subprocess.run(['sh', str(PATCH)], env=env,
                              capture_output=True, text=True)
        assert proc.returncode == 0
        assert 'wireless.radio0.disabled=1' in state.read_text()
        print('PASS penanda-selesai')

    # 7. Penanaman ke rootfs tiruan + gerbang sandbox.
    with tempfile.TemporaryDirectory() as td:
        rootfs = pathlib.Path(td) / 'rootfs.tar.gz'
        with tarfile.open(rootfs, 'w:gz') as tar:
            info = tarfile.TarInfo('etc/banner')
            info.size = 7
            import io
            tar.addfile(info, io.BytesIO(b'DzaWrt\n'))
        proc = subprocess.run(
            [sys.executable, str(ROOT / 'scripts/inject-wifi-on.py'),
             str(rootfs)], capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr
        with tarfile.open(rootfs, 'r:gz') as tar:
            names = {m.name: m for m in tar.getmembers()}
        for name in ('etc/uci-defaults/99-zz-dzawrt-wifi-on',
                     'usr/lib/dzawrt/wifi-on.sh'):
            assert name in names and names[name].mode & 0o111
        # Driver selektif: stack umum saja di modules.d, pemilih ID
        # SDIO/USB terpasang dan aktif lewat rc.d.
        with tarfile.open(rootfs, 'r:gz') as tar:
            isi = tar.extractfile(
                names['etc/modules.d/10-cfg80211']).read().decode().split()
        assert isi == ['rfkill', 'cfg80211', 'mac80211']
        assert 'etc/modules.d/20-usb-wifi' not in names
        assert 'etc/modules.d/30-sdio-wifi' not in names
        assert names['etc/rc.d/S99dzawrt-wifi-driver'].issym()
        assert names['usr/lib/dzawrt/wifi-driver.sh'].mode & 0o111
        assert names['usr/lib/dzawrt/dzawrt-hostapd.sh'].mode & 0o111
        assert names['usr/libexec/rpcd/dzawrt-wifi'].mode & 0o111
        assert 'etc/dzawrt/hostapd.conf' in names
        assert 'www/luci-static/resources/view/dzawrt/wifi-status.js' in names
        print('PASS tanam-rootfs-gerbang')

    # Pemilih driver: hanya modul cocok ID yang dimuat.
    driver = ROOT / 'openwrt/hg680p/patch-wifi-on/usr/lib/dzawrt/wifi-driver.sh'
    for nama, bus, vendor, device, harap in (
            ('8189fs', 'sdio', '0x024c', '0xf179', '8189fs'),
            ('8188fu', 'usb', '0bda', 'f179', 'rtl8xxxu')):
        with tempfile.TemporaryDirectory() as td:
            td = pathlib.Path(td)
            dev = td / f'sys/bus/{bus}/devices/dev0'
            dev.mkdir(parents=True); (td / 'tmp').mkdir(); (td / 'etc').mkdir()
            if bus == 'sdio':
                (dev / 'vendor').write_text(vendor)
                (dev / 'device').write_text(device)
            else:
                (dev / 'idVendor').write_text(vendor)
                (dev / 'idProduct').write_text(device)
            log = td / 'modprobe.log'
            fake = td / 'modprobe'
            fake.write_text(f'#!/bin/sh\necho "$@" >> {log}\n')
            fake.chmod(0o755)
            env = dict(os.environ, DZAWRT_WIFI_ROOT=str(td),
                       DZAWRT_WIFI_MODPROBE=str(fake))
            proc = subprocess.run(['sh', str(driver)], env=env,
                                  capture_output=True, text=True)
            assert proc.returncode == 0, proc.stderr
            assert log.read_text().split()[0] == harap, (nama, log.read_text())
            print(f'PASS driver-selektif-{nama}')

    # ID SDIO saudara 024c:8179 tidak didukung: tidak ada modul dimuat.
    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td)
        dev = td / 'sys/bus/sdio/devices/dev0'
        dev.mkdir(parents=True); (td / 'tmp').mkdir(); (td / 'etc').mkdir()
        (dev / 'vendor').write_text('0x024c')
        (dev / 'device').write_text('0x8179')
        log = td / 'modprobe.log'
        fake = td / 'modprobe'
        fake.write_text(f'#!/bin/sh\necho "$@" >> {log}\n')
        fake.chmod(0o755)
        env = dict(os.environ, DZAWRT_WIFI_ROOT=str(td),
                   DZAWRT_WIFI_MODPROBE=str(fake))
        proc = subprocess.run(['sh', str(driver)], env=env,
                              capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr
        assert not log.exists() or not log.read_text().strip()
        print('PASS driver-saudara-tidak-dimuat')

    print('Semua uji sandbox wifi-on lulus')
    return 0


if __name__ == '__main__':
    sys.exit(main())
