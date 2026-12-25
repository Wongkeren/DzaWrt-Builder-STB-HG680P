#!/usr/bin/env python3
"""Uji sandbox patch wifi-on K6: satu radio, config UCI disabled
(AP hostapd langsung bypass netifd), sta tak diubah, hotplug."""
import io, json, os, pathlib, subprocess, sys, tarfile, tempfile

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
            tar.addfile(info, io.BytesIO(b'DzaWrt\n'))
            menu = json.dumps({
                'admin/network/interfaces': {'title': 'Interfaces'},
                'admin/network/wireless': {'title': 'Wireless'},
            }).encode()
            info = tarfile.TarInfo(
                'usr/share/luci/menu.d/luci-mod-network.json')
            info.size = len(menu)
            tar.addfile(info, io.BytesIO(menu))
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
        assert 'etc/dzawrt/wifi.conf' in names
        assert names['usr/lib/dzawrt/dzawrt-wifi.sh'].mode & 0o111
        with tarfile.open(rootfs, 'r:gz') as tar:
            stock = json.loads(tar.extractfile(
                'usr/share/luci/menu.d/luci-mod-network.json').read())
        assert 'admin/network/wireless' not in stock, stock
        assert 'admin/network/interfaces' in stock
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

    # --- Backend rpcd dzawrt-wifi: status/scan/set_* ---
    RPCD = ROOT / 'openwrt/hg680p/patch-wifi-on/usr/libexec/rpcd/dzawrt-wifi'
    MANAGER = ROOT / 'openwrt/hg680p/patch-wifi-on/usr/lib/dzawrt/dzawrt-wifi.sh'

    def fake_bin(td, name, body):
        f = td / name; f.write_text(body); f.chmod(0o755); return f

    def rpcd_env(td):
        (td / 'tmp').mkdir(exist_ok=True)
        (td / 'etc/dzawrt').mkdir(parents=True, exist_ok=True)
        (td / 'usr/lib/dzawrt').mkdir(parents=True, exist_ok=True)
        # Manager tiruan: catat panggilan, jangan sentuh radio.
        fake_bin(td / 'usr/lib/dzawrt', 'dzawrt-wifi.sh',
                 '#!/bin/sh\necho "$@" >> "$DZAWRT_WIFI_ROOT/manager.log"\n')
        # jsonfilter tiruan: baca JSON stdin, cetak @.field.
        fake_bin(td, 'jsonfilter', """#!/usr/bin/env python3
import json, sys
data = json.load(sys.stdin)
print(data.get(sys.argv[2][2:], ''))
""")
        env = dict(os.environ, DZAWRT_WIFI_ROOT=str(td),
                   PATH=f"{td}:{os.environ['PATH']}")
        return env

    # Status AP: iw info vendor tanpa channel, client dari station
    # dump + leases (kasus screenshot hardware: Oppo terhubung).
    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td); env = rpcd_env(td)
        iw = fake_bin(td, 'iw', """#!/bin/sh
case "$*" in
  *info*) printf 'Interface wlan0\n\tssid DzaWrt\n\ttype AP\n\ttxpower 12.00 dBm\n' ;;
  *station*) printf 'Station e6:aa:e7:11:54:ab (on wlan0)\n\tsignal: \t-63 dBm\n' ;;
  *link*) echo 'Not connected.' ;;
esac
""")
        ip = fake_bin(td, 'ip', '#!/bin/sh\nexit 0\n')
        (td / 'tmp/dhcp.leases').write_text(
            '1798223784 e6:aa:e7:11:54:ab 192.168.1.229 OPPO-Reno5-5G 01:e6\n')
        env.update(DZAWRT_IW_BIN=str(iw), DZAWRT_IP_BIN=str(ip),
                   DZAWRT_HOSTAPD_CLI=str(td / 'tidak-ada'))
        proc = subprocess.run(['sh', str(RPCD), 'call', 'status'],
                              env=env, capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr
        st = json.loads(proc.stdout)
        assert st['active'] and st['ssid'] == 'DzaWrt', st
        assert st['channel'] == '6', st  # fallback config, bukan "-"
        assert st['clients'] == 1, st
        assert st['stations'][0]['hostname'] == 'OPPO-Reno5-5G', st
        assert st['stations'][0]['ip'] == '192.168.1.229', st
        assert st['stations'][0]['signal'] == '-63', st
        assert st['config']['ap_ssid'] == 'DzaWrt'
        print('PASS rpcd-status-client-channel')

    # Scan: parsing SSID/channel/sinyal/enkripsi.
    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td); env = rpcd_env(td)
        iw = fake_bin(td, 'iw', """#!/bin/sh
cat <<'EOF'
BSS aa:bb:cc:dd:ee:ff(on wlan0)
\tfreq: 2437
\tsignal: -50.00 dBm
\tSSID: WiFiTetangga
\tRSN:\t * Version: 1
BSS 11:22:33:44:55:66(on wlan0)
\tfreq: 2412
\tsignal: -80.00 dBm
\tSSID: Terbuka
EOF
""")
        env.update(DZAWRT_IW_BIN=str(iw))
        proc = subprocess.run(['sh', str(RPCD), 'call', 'scan'],
                              env=env, capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr
        nets = json.loads(proc.stdout)['networks']
        assert nets[0]['ssid'] == 'WiFiTetangga', nets
        assert nets[0]['channel'] == '6' and nets[0]['encryption'] == 'psk2'
        assert nets[1]['ssid'] == 'Terbuka' and nets[1]['encryption'] == 'none'
        print('PASS rpcd-scan')

    # set_ap/set_sta: validasi + config tersimpan + manager dipanggil.
    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td); env = rpcd_env(td)
        proc = subprocess.run(['sh', str(RPCD), 'call', 'set_ap'], env=env,
            input=json.dumps({'ssid': 'RumahKu', 'channel': 11,
                              'encryption': 'psk2', 'key': 'rahasia123'}),
            capture_output=True, text=True)
        assert json.loads(proc.stdout)['ok'], proc.stdout
        conf = (td / 'etc/dzawrt/wifi.conf').read_text()
        assert "ap_ssid='RumahKu'" in conf and "ap_channel='11'" in conf
        assert "mode='ap'" in conf
        proc = subprocess.run(['sh', str(RPCD), 'call', 'set_ap'], env=env,
            input=json.dumps({'ssid': 'X', 'channel': 99,
                              'encryption': 'none', 'key': ''}),
            capture_output=True, text=True)
        assert 'error' in json.loads(proc.stdout)
        proc = subprocess.run(['sh', str(RPCD), 'call', 'set_sta'], env=env,
            input=json.dumps({'ssid': 'WiFiTetangga', 'encryption': 'psk2',
                              'key': 'pendek'}),
            capture_output=True, text=True)
        assert 'error' in json.loads(proc.stdout)  # password < 8
        proc = subprocess.run(['sh', str(RPCD), 'call', 'set_sta'], env=env,
            input=json.dumps({'ssid': 'WiFiTetangga', 'encryption': 'psk2',
                              'key': 'password-tetangga'}),
            capture_output=True, text=True)
        assert json.loads(proc.stdout)['ok'], proc.stdout
        conf = (td / 'etc/dzawrt/wifi.conf').read_text()
        assert "mode='sta'" in conf and "sta_ssid='WiFiTetangga'" in conf
        print('PASS rpcd-set-ap-sta')

    # --- Manager dzawrt-wifi.sh ---
    def manager_env(td, iw_body):
        (td / 'tmp').mkdir(exist_ok=True)
        (td / 'etc/dzawrt').mkdir(parents=True, exist_ok=True)
        (td / 'sys/class/net/wlan0').mkdir(parents=True, exist_ok=True)
        (td / 'sys/class/net/br-lan').mkdir(parents=True, exist_ok=True)
        hostapd = fake_bin(td, 'hostapd',
            '#!/bin/sh\necho "$@" >> "$DZAWRT_WIFI_ROOT/hostapd.log"\n'
            'sleep 5 & echo $! > "$DZAWRT_WIFI_ROOT/tmp/dzawrt-hostapd.pid"\n')
        wpa = fake_bin(td, 'wpa_supplicant',
            '#!/bin/sh\necho "$@" >> "$DZAWRT_WIFI_ROOT/wpa.log"\n'
            'sleep 5 & echo $! > "$DZAWRT_WIFI_ROOT/tmp/dzawrt-wpa.pid"\n')
        iw = fake_bin(td, 'iw', iw_body)
        ip = fake_bin(td, 'ip', """#!/bin/sh
echo "$@" >> "$DZAWRT_WIFI_ROOT/ip.log"
case "$*" in
  *"addr show"*) echo '    inet 192.168.0.50/24 brd 192.168.0.255 scope global wlan0' ;;
esac
exit 0
""")
        udhcpc = fake_bin(td, 'udhcpc', '#!/bin/sh\nexit 0\n')
        iptables = fake_bin(td, 'iptables', '#!/bin/sh\nexit 0\n')
        return dict(os.environ, DZAWRT_WIFI_ROOT=str(td),
                    DZAWRT_HOSTAPD_BIN=str(hostapd), DZAWRT_WPA_BIN=str(wpa),
                    DZAWRT_IW_BIN=str(iw), DZAWRT_IP_BIN=str(ip),
                    DZAWRT_UDHCPC_BIN=str(udhcpc),
                    DZAWRT_IPTABLES_BIN=str(iptables),
                    DZAWRT_WIFI_PANTAU='0', DZAWRT_WIFI_STA_TIMEOUT='4')

    IW_AP = """#!/bin/sh
case "$*" in *info*) printf '\tssid DzaWrt\n\ttype AP\n' ;; esac
exit 0
"""
    # AP default terbukti: DzaWrt open ch6 bridge, stabil + backup.
    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td); env = manager_env(td, IW_AP)
        proc = subprocess.run(['sh', str(MANAGER), 'start'], env=env,
                              capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr
        conf = (td / 'tmp/dzawrt-hostapd.conf').read_text()
        for want in ('ssid=DzaWrt', 'channel=6', 'wpa=0', 'bridge=br-lan',
                     'hw_mode=g', 'ieee80211n=0'):
            assert want in conf, (want, conf)
        assert (td / 'etc/dzawrt-wifi-ap-stabil').exists()
        assert not (td / 'etc/dzawrt-wifi-ap-dicoba').exists()
        print('PASS manager-ap-default')

    # AP WPA2 dari config.
    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td); env = manager_env(td, IW_AP)
        (td / 'etc/dzawrt/wifi.conf').write_text(
            "mode='ap'\nap_ssid='RumahKu'\nap_channel='11'\n"
            "ap_encryption='psk2'\nap_key='rahasia123'\n")
        proc = subprocess.run(['sh', str(MANAGER), 'start'], env=env,
                              capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr
        conf = (td / 'tmp/dzawrt-hostapd.conf').read_text()
        assert 'ssid=RumahKu' in conf and 'channel=11' in conf
        assert 'wpa=2' in conf and 'wpa_passphrase=rahasia123' in conf
        print('PASS manager-ap-wpa2')

    # Anti hang-loop AP tanpa backup: hostapd tidak dijalankan.
    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td); env = manager_env(td, IW_AP)
        (td / 'etc/dzawrt-wifi-ap-dicoba').write_text('')
        proc = subprocess.run(['sh', str(MANAGER), 'start'], env=env,
                              capture_output=True, text=True)
        assert proc.returncode == 0
        assert not (td / 'hostapd.log').exists()
        print('PASS manager-anti-hang-loop')

    # Client sukses: wpa + DHCP, stabil.
    IW_STA_OK = """#!/bin/sh
case "$*" in
  *link*) printf 'Connected to aa:bb:cc:dd:ee:ff (on wlan0)\n\tSSID: WiFiTetangga\n\tfreq: 2437\n\tsignal: -50 dBm\n' ;;
  *info*) printf '\ttype managed\n' ;;
esac
exit 0
"""
    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td); env = manager_env(td, IW_STA_OK)
        (td / 'etc/dzawrt/wifi.conf').write_text(
            "mode='sta'\nsta_ssid='WiFiTetangga'\n"
            "sta_encryption='psk2'\nsta_key='password-tetangga'\n")
        proc = subprocess.run(['sh', str(MANAGER), 'start'], env=env,
                              capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr
        assert (td / 'wpa.log').exists()
        wpa_conf = (td / 'tmp/dzawrt-wpa.conf').read_text()
        assert 'ssid="WiFiTetangga"' in wpa_conf
        assert 'psk="password-tetangga"' in wpa_conf
        assert (td / 'etc/dzawrt-wifi-sta-stabil').exists()
        print('PASS manager-sta-sukses')

    # Client gagal: kembali AP otomatis (anti terkunci).
    IW_STA_GAGAL = """#!/bin/sh
case "$*" in
  *link*) echo 'Not connected.' ;;
  *info*) printf '\tssid DzaWrt\n\ttype AP\n' ;;
esac
exit 0
"""
    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td); env = manager_env(td, IW_STA_GAGAL)
        env['DZAWRT_WIFI_STA_TIMEOUT'] = '2'
        (td / 'etc/dzawrt/wifi.conf').write_text(
            "mode='sta'\nsta_ssid='WiFiTetangga'\nsta_encryption='none'\n")
        proc = subprocess.run(['sh', str(MANAGER), 'start'], env=env,
                              capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr
        assert (td / 'hostapd.log').exists(), 'fallback AP tidak jalan'
        assert "mode='ap'" in (td / 'etc/dzawrt/wifi.conf').read_text()
        print('PASS manager-sta-fallback-ap')


    # --- Enable/Disable manual: status AKTIF, persisten reboot ---
    # Tampilan: cukup AKTIF/NONAKTIF, tombol Enable/Disable.
    js = (ROOT / 'openwrt/hg680p/patch-wifi-on/www/luci-static/'
          'resources/view/dzawrt/wifi-status.js').read_text()
    assert "'AKTIF'" in js and "'NONAKTIF'" in js
    assert 'hostapd langsung' not in js
    assert 'Enable WiFi' in js and 'Disable WiFi' in js
    assert 'set_enabled' in js
    acl = (ROOT / 'openwrt/hg680p/patch-wifi-on/usr/share/rpcd/acl.d/'
           'luci-app-dzawrt-wifi.json').read_text()
    assert 'set_enabled' in acl
    print('PASS luci-aktif-enable-disable')

    # Overview Wireless: override include membaca dzawrt-wifi,
    # bukan netifd/iwinfo (UCI disabled by design).
    ov = (ROOT / 'openwrt/hg680p/patch-wifi-on/www/luci-static/'
          'resources/view/status/include/60_wifi.js').read_text()
    assert "object: 'dzawrt-wifi'" in ov
    assert 'AKTIF' in ov and 'Associated stations' in ov
    assert 'hostname' in ov and 'channel' in ov and 'bssid' in ov
    # Auto-deteksi varian: FS = data langsung, FU = data bawaan.
    assert "st.chip === 'rtl8188fu'" in ov
    assert 'getWifiDevices' in ov and 'renderStock' in ov
    rpcd = (ROOT / 'openwrt/hg680p/patch-wifi-on/usr/libexec/rpcd/'
            'dzawrt-wifi').read_text()
    assert 'detect_chip' in rpcd and '0x024c:0xf179' in rpcd
    assert '0bda:f179' in rpcd and '"chip"' in rpcd
    inj = (ROOT / 'scripts/inject-wifi-on.py').read_text()
    assert 'view/status/include/60_wifi.js' in inj
    print('PASS overview-wireless-dzawrt')

    # LED indikator internet: kuning kedip online, merah offline.
    led_sh = ROOT / 'openwrt/hg680p/patch-wifi-on/usr/lib/dzawrt/dzawrt-led.sh'
    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td)
        for name in ('red:power', 'yellow:net', 'green:lan'):
            d = td / 'sys/class/leds' / name; d.mkdir(parents=True)
            for f in ('trigger', 'brightness', 'delay_on', 'delay_off'):
                (d / f).write_text('')
            (d / 'max_brightness').write_text('255')
        ok = td / 'ping-ok'; ok.write_text('#!/bin/sh\nexit 0\n')
        bad = td / 'ping-bad'; bad.write_text('#!/bin/sh\nexit 1\n')
        ok.chmod(0o755); bad.chmod(0o755)
        env = dict(os.environ, DZAWRT_LED_ROOT=str(td))
        r = subprocess.run(['sh', str(led_sh), 'once'],
            env=dict(env, DZAWRT_LED_PING=str(ok)),
            capture_output=True, text=True)
        assert r.stdout.strip() == 'online', r.stdout + r.stderr
        y = td / 'sys/class/leds/yellow:net'
        assert (y / 'trigger').read_text().strip() == 'timer'
        assert (y / 'brightness').read_text().strip() == '255'
        assert (td / 'sys/class/leds/red:power/brightness').read_text().strip() == '0'
        r = subprocess.run(['sh', str(led_sh), 'once'],
            env=dict(env, DZAWRT_LED_PING=str(bad)),
            capture_output=True, text=True)
        assert r.stdout.strip() == 'offline', r.stdout + r.stderr
        assert (td / 'sys/class/leds/red:power/trigger').read_text().strip() == 'timer'
        assert (y / 'brightness').read_text().strip() == '0'
        # Tanpa LED: aman, tidak error.
        kosong = td / 'kosong'; kosong.mkdir()
        r = subprocess.run(['sh', str(led_sh), 'once'],
            env=dict(env, DZAWRT_LED_ROOT=str(kosong),
                     DZAWRT_LED_PING=str(ok)),
            capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
    print('PASS led-indikator-internet')
    # Kontras eksplisit + kolom IP client hanya mode sta.
    assert '.dz-card, .dz-card * { color: #10243e !important; }' in js
    assert 'background: #ffffff !important' in js
    assert "'IP client mode'" in js

    # rpcd set_enabled: config persisten + manager dipanggil;
    # status saat disabled tidak pernah active.
    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td); env = rpcd_env(td)
        iw = fake_bin(td, 'iw', """#!/bin/sh
case "$*" in
  *info*) printf 'Interface wlan0\n\tssid DzaWrt\n\ttype AP\n' ;;
  *link*) echo 'Not connected.' ;;
esac
""")
        ip = fake_bin(td, 'ip', '#!/bin/sh\nexit 0\n')
        env.update(DZAWRT_IW_BIN=str(iw), DZAWRT_IP_BIN=str(ip),
                   DZAWRT_HOSTAPD_CLI=str(td / 'tidak-ada'))
        proc = subprocess.run(['sh', str(RPCD), 'call', 'set_enabled'],
            env=env, input=json.dumps({'enabled': False}),
            capture_output=True, text=True)
        out = json.loads(proc.stdout)
        assert out['ok'] and out['enabled'] is False, out
        conf = (td / 'etc/dzawrt/wifi.conf').read_text()
        assert "enabled='0'" in conf, conf
        assert 'disable' in (td / 'manager.log').read_text()
        proc = subprocess.run(['sh', str(RPCD), 'call', 'status'],
                              env=env, capture_output=True, text=True)
        st = json.loads(proc.stdout)
        assert st['enabled'] is False and st['active'] is False, st
        assert st['config']['enabled'] is False, st
        proc = subprocess.run(['sh', str(RPCD), 'call', 'set_enabled'],
            env=env, input=json.dumps({'enabled': True}),
            capture_output=True, text=True)
        out = json.loads(proc.stdout)
        assert out['ok'] and out['enabled'] is True, out
        assert "enabled='1'" in (td / 'etc/dzawrt/wifi.conf').read_text()
        assert 'enable' in (td / 'manager.log').read_text()
        proc = subprocess.run(['sh', str(RPCD), 'list'],
                              env=env, capture_output=True, text=True)
        assert 'set_enabled' in json.loads(proc.stdout)
        print('PASS rpcd-set-enabled')

    # Manager disable: hostapd berhenti, radio down, reboot tetap
    # mati; enable menyalakan mode tersimpan lagi.
    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td); env = manager_env(td, IW_AP)
        proc = subprocess.run(['sh', str(MANAGER), 'disable'], env=env,
                              capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr
        assert "enabled='0'" in (td / 'etc/dzawrt/wifi.conf').read_text()
        assert 'link set wlan0 down' in (td / 'ip.log').read_text()
        # Simulasi reboot: start tidak menyalakan apa pun.
        proc = subprocess.run(['sh', str(MANAGER), 'start'], env=env,
                              capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr
        assert not (td / 'hostapd.log').exists(), 'WiFi menyala padahal disabled'
        assert not (td / 'wpa.log').exists()
        # Enable manual: mode AP tersimpan jalan lagi.
        proc = subprocess.run(['sh', str(MANAGER), 'enable'], env=env,
                              capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr
        assert "enabled='1'" in (td / 'etc/dzawrt/wifi.conf').read_text()
        assert (td / 'hostapd.log').exists()
        assert (td / 'etc/dzawrt-wifi-ap-stabil').exists()
        print('PASS manager-disable-persisten-enable')

    # Enable manual adalah retry eksplisit: marker anti hang-loop
    # lama dibersihkan, AP dicoba lagi dengan penjaga yang sama.
    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td); env = manager_env(td, IW_AP)
        (td / 'etc/dzawrt/wifi.conf').write_text(
            "enabled='0'\nmode='ap'\n")
        (td / 'etc/dzawrt-wifi-ap-dicoba').write_text('')
        (td / 'etc/dzawrt-wifi-ap-dimatikan').write_text('')
        proc = subprocess.run(['sh', str(MANAGER), 'enable'], env=env,
                              capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr
        assert (td / 'hostapd.log').exists()
        assert not (td / 'etc/dzawrt-wifi-ap-dicoba').exists()
        assert not (td / 'etc/dzawrt-wifi-ap-dimatikan').exists()
        print('PASS manager-enable-retry-manual')

    # Disable juga menghentikan mode client tersimpan; reboot
    # tidak menyambung lagi.
    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td); env = manager_env(td, IW_STA_OK)
        (td / 'etc/dzawrt/wifi.conf').write_text(
            "enabled='0'\nmode='sta'\nsta_ssid='WiFiTetangga'\n"
            "sta_encryption='none'\n")
        proc = subprocess.run(['sh', str(MANAGER), 'start'], env=env,
                              capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr
        assert not (td / 'wpa.log').exists(), 'client menyala padahal disabled'
        assert 'link set wlan0 down' in (td / 'ip.log').read_text()
        print('PASS manager-disabled-mode-client')

    print('Semua uji sandbox wifi-on lulus')
    return 0


if __name__ == '__main__':
    sys.exit(main())
