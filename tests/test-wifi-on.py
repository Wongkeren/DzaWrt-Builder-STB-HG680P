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
        udhcpc = fake_bin(td, 'udhcpc', '#!/bin/sh\necho "$@" >> "$DZAWRT_WIFI_ROOT/udhcpc.log"\nexit 0\n')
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

    # AP internet sharing: upstream apa pun (tethering USB di
    # usb0) dibagikan ke client AP seperti mode client:
    # forwarding disisipkan ke chain fw4, NAT masquerade,
    # DNS Google mode 644 + restart dnsmasq.
    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td); env = manager_env(td, IW_AP)
        env['DZAWRT_IP_BIN'] = str(fake_bin(td, 'ip', """#!/bin/sh
echo "$@" >> "$DZAWRT_WIFI_ROOT/ip.log"
case "$*" in
  *"route show default"*) printf 'default via 10.233.255.29 dev wlan0 \ndefault via 10.166.227.214 dev usb0 proto static src 10.166.227.111 metric 20\n' ;;
  *"addr show"*) echo '    inet 192.168.1.1/24 brd 192.168.1.255 scope global br-lan' ;;
esac
exit 0
"""))
        env['DZAWRT_NFT_BIN'] = str(fake_bin(td, 'nft',
            '#!/bin/sh\necho "$@" >> "$DZAWRT_WIFI_ROOT/nft.log"\n'
            '[ "$1" = -f ] && cat >> "$DZAWRT_WIFI_ROOT/nft.log" 2>/dev/null\n'
            'exit 0\n'))
        (td / 'etc/init.d').mkdir(parents=True, exist_ok=True)
        dnsmasq_stub = td / 'etc/init.d/dnsmasq'
        dnsmasq_stub.write_text(
            '#!/bin/sh\n'
            'f="$DZAWRT_WIFI_ROOT/tmp/resolv.conf.d/resolv.conf.auto"\n'
            'm=$(stat -c %a "$f" 2>/dev/null || echo absent)\n'
            'echo "$1 mode=$m" >> "$DZAWRT_WIFI_ROOT/dnsmasq.log"\n')
        dnsmasq_stub.chmod(0o755)
        proc = subprocess.run(['sh', str(MANAGER), 'start'], env=env,
                              capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr
        nft_log = (td / 'nft.log').read_text()
        assert 'oifname "usb0" masquerade' in nft_log, nft_log
        assert 'insert rule inet fw4 forward iifname "br-lan" oifname "usb0" accept comment "dzawrt-wifi"' in nft_log, nft_log
        assert 'insert rule inet fw4 forward iifname "usb0" oifname "br-lan" ct state established,related accept comment "dzawrt-wifi"' in nft_log, nft_log
        resolv = (td / 'tmp/resolv.conf.d/resolv.conf.auto').read_text()
        assert 'nameserver 8.8.8.8' in resolv, resolv
        assert 'restart mode=644' in (td / 'dnsmasq.log').read_text()
        log = (td / 'tmp/dzawrt-wifi.log').read_text()
        # Default route sisa client via wlan0 (metric 0) tidak
        # boleh menang atas tethering usb0: dibersihkan dan
        # upstream dipilih yang bukan wlan0/br-lan.
        assert 'AP internet sharing via upstream usb0' in log, log
        ip_log = (td / 'ip.log').read_text()
        assert 'route del default dev wlan0' in ip_log, ip_log
        assert 'addr flush dev wlan0' in ip_log, ip_log
        # Hotplug iface memasang ulang saat upstream muncul.
        hotplug = (ROOT / 'openwrt/hg680p/patch-wifi-on/etc/'
                   'hotplug.d/iface/99-dzawrt-wifi-ap').read_text()
        assert 'ap-internet' in hotplug and 'ifup' in hotplug
        # Hotplug firewall memasang ulang forwarding sesudah
        # reload fw4 (Save & Apply halaman network/firewall/DHCP,
        # postinst package, restart fw4 manual).
        fw_hotplug = (ROOT / 'openwrt/hg680p/patch-wifi-on/etc/'
                      'hotplug.d/firewall/99-dzawrt-wifi').read_text()
        assert 'reapply' in fw_hotplug
        print('PASS manager-ap-internet-sharing-usb0')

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
        # HG680P: /sys/class/leds kosong, LED depan di GPIO AO
        # (base 512: gpio521 hijau/kuning, gpio517 merah;
        # gpio516 power USB tidak disentuh, mematikannya
        # memutus tethering, terbukti hardware 2026-12-25).
        gp = td / 'hg680p'; (gp / 'sys/class/leds').mkdir(parents=True)
        chip = gp / 'sys/class/gpio/gpiochip512'; chip.mkdir(parents=True)
        (chip / 'label').write_text('aobus-banks')
        (chip / 'base').write_text('512')
        (gp / 'sys/class/gpio/export').write_text('')
        for pin in (517, 521):
            d = gp / f'sys/class/gpio/gpio{pin}'; d.mkdir(parents=True)
            (d / 'direction').write_text('in')
            (d / 'value').write_text('0')
        genv = dict(env, DZAWRT_LED_ROOT=str(gp))
        r = subprocess.run(['sh', str(led_sh), 'once'],
            env=dict(genv, DZAWRT_LED_PING=str(ok)),
            capture_output=True, text=True)
        assert r.stdout.strip() == 'online', r.stdout + r.stderr
        assert (gp / 'sys/class/gpio/gpio521/value').read_text().strip() == '1'
        assert (gp / 'sys/class/gpio/gpio517/value').read_text().strip() == '0'
        assert (gp / 'sys/class/gpio/gpio521/direction').read_text().strip() == 'out'
        assert not (gp / 'sys/class/gpio/gpio516').exists()
        r = subprocess.run(['sh', str(led_sh), 'once'],
            env=dict(genv, DZAWRT_LED_PING=str(bad)),
            capture_output=True, text=True)
        assert r.stdout.strip() == 'offline', r.stdout + r.stderr
        assert (gp / 'sys/class/gpio/gpio521/value').read_text().strip() == '0'
        assert (gp / 'sys/class/gpio/gpio517/value').read_text().strip() == '1'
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

    # --- Mode client terbukti hardware tapi LuCI NONAKTIF/AP ---
    # Config sta, iw info managed+SSID tanpa channel, iw link
    # Connected, IP DHCP ada, socket hostapd basi ada: status
    # harus AKTIF/Client/SSID/channel/IP, hostapd_cli tidak
    # dipanggil, upstream AP tidak dihitung client.
    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td); env = rpcd_env(td)
        iw = fake_bin(td, 'iw', """#!/bin/sh
case "$*" in
  *info*) printf 'Interface wlan0\n\taddr 10:dc:4a:e8:3f:7d\n\tssid Toko Berkah\n\ttype managed\n\ttxpower 12.00 dBm\n' ;;
  *link*) printf 'Connected to aa:bb:cc:dd:ee:ff (on wlan0)\n\tSSID: Toko Berkah\n\tfreq: 2437\n\tsignal: -54 dBm\n' ;;
  *station*) printf 'Station aa:bb:cc:dd:ee:ff (on wlan0)\n\tsignal: \t-54 dBm\n' ;;
esac
""")
        ip = fake_bin(td, 'ip', """#!/bin/sh
echo '    inet 192.168.0.50/24 brd 192.168.0.255 scope global wlan0'
""")
        hcli = fake_bin(td, 'hostapd_cli',
            '#!/bin/sh\necho dipanggil >> "$DZAWRT_WIFI_ROOT/hcli.log"\nexit 1\n')
        ctrl = td / 'ctrl'; ctrl.mkdir(); (ctrl / 'wlan0').write_text('')
        (td / 'etc/dzawrt/wifi.conf').write_text(
            "enabled='1'\nmode='sta'\nsta_ssid='Toko Berkah'\n"
            "sta_encryption='psk2'\nsta_interface='wwan'\nsta_channel='6'\n")
        env.update(DZAWRT_IW_BIN=str(iw), DZAWRT_IP_BIN=str(ip),
                   DZAWRT_HOSTAPD_CLI=str(hcli),
                   DZAWRT_HOSTAPD_CTRL=str(ctrl))
        proc = subprocess.run(['sh', str(RPCD), 'call', 'status'],
                              env=env, capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr
        st = json.loads(proc.stdout)
        assert st['active'] is True and st['mode'] == 'sta', st
        assert st['ssid'] == 'Toko Berkah' and st['channel'] == '6', st
        assert st['clients'] == 0 and st['stations'] == [], st
        assert st['sta']['connected'] is True, st
        assert st['sta']['ip'] == '192.168.0.50', st
        assert st['sta']['interface'] == 'wwan', st
        assert st['config']['sta_interface'] == 'wwan', st
        assert not (td / 'hcli.log').exists(), 'hostapd_cli basi dipanggil'
        print('PASS rpcd-status-client-aktif')

    # Scan vendor: tanpa freq (DS Parameter), freq GHz, enkripsi
    # WPA/WPA2 campuran/SAE/transition/WEP terbaca akurat.
    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td); env = rpcd_env(td)
        iw = fake_bin(td, 'iw', """#!/bin/sh
cat <<'EOF'
BSS aa:aa:aa:aa:aa:01(on wlan0)
\tsignal: -54.00 dBm
\tSSID: Campuran
\tDS Parameter set: channel 6
\tRSN:\t * Version: 1
\t\t * Authentication suites: PSK
\tWPA:\t * Version: 1
\t\t * Authentication suites: PSK
BSS aa:aa:aa:aa:aa:02(on wlan0)
\tfreq: 2.412 GHz
\tsignal: -60.00 dBm
\tSSID: WPA3Saja
\tRSN:\t * Version: 1
\t\t * Authentication suites: SAE
BSS aa:aa:aa:aa:aa:03(on wlan0)
\tfreq: 2417
\tsignal: -65.00 dBm
\tSSID: Transisi
\tRSN:\t * Version: 1
\t\t * Authentication suites: PSK SAE
BSS aa:aa:aa:aa:aa:04(on wlan0)
\tfreq: 2422
\tsignal: -70.00 dBm
\tcapability: ESS Privacy ShortPreamble (0x0031)
\tSSID: LamaWEP
BSS aa:aa:aa:aa:aa:05(on wlan0)
\tfreq: 2427
\tsignal: -75.00 dBm
\tSSID: WPASaja
\tWPA:\t * Version: 1
\t\t * Authentication suites: PSK
EOF
""")
        env.update(DZAWRT_IW_BIN=str(iw))
        proc = subprocess.run(['sh', str(RPCD), 'call', 'scan'],
                              env=env, capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr
        nets = {n['ssid']: n for n in json.loads(proc.stdout)['networks']}
        assert nets['Campuran']['channel'] == '6', nets
        assert nets['Campuran']['encryption'] == 'psk-mixed', nets
        assert nets['WPA3Saja']['channel'] == '1', nets
        assert nets['WPA3Saja']['encryption'] == 'sae', nets
        assert nets['Transisi']['encryption'] == 'sae-mixed', nets
        assert nets['LamaWEP']['encryption'] == 'wep', nets
        assert nets['WPASaja']['encryption'] == 'psk', nets
        print('PASS rpcd-scan-channel-enkripsi')

    # Enkripsi diperbanyak + nama interface manual + validasi SAE.
    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td); env = rpcd_env(td)
        iw = fake_bin(td, 'iw', '#!/bin/sh\nexit 0\n')  # tanpa SAE
        uci = fake_bin(td, 'uci', """#!/bin/sh
case "$*" in
  *"get network.wwan.device"*) echo eth0 ;;
  *"get network.wwan"*) echo interface ;;
esac
exit 0
""")
        env.update(DZAWRT_IW_BIN=str(iw), DZAWRT_UCI_BIN=str(uci),
                   DZAWRT_HOSTAPD_BIN=str(td / 'tidak-ada'),
                   DZAWRT_WPA_BIN=str(td / 'tidak-ada'))
        for enc in ('psk', 'psk-mixed'):
            proc = subprocess.run(['sh', str(RPCD), 'call', 'set_ap'],
                env=env, input=json.dumps({'ssid': 'RumahKu', 'channel': 6,
                    'encryption': enc, 'key': 'rahasia123'}),
                capture_output=True, text=True)
            assert json.loads(proc.stdout)['ok'], (enc, proc.stdout)
        # SAE ditolak jelas bila tidak didukung.
        proc = subprocess.run(['sh', str(RPCD), 'call', 'set_ap'],
            env=env, input=json.dumps({'ssid': 'RumahKu', 'channel': 6,
                'encryption': 'sae', 'key': 'rahasia123'}),
            capture_output=True, text=True)
        assert 'WPA3-SAE tidak didukung' in json.loads(proc.stdout)['error']
        # Nama interface tidak valid / sudah dipakai ditolak.
        for iface in ('1wwan', 'nama iface', 'lan', 'wwan'):
            proc = subprocess.run(['sh', str(RPCD), 'call', 'set_sta'],
                env=env, input=json.dumps({'ssid': 'Toko Berkah',
                    'encryption': 'psk2', 'key': 'rahasia123',
                    'interface': iface, 'channel': 6}),
                capture_output=True, text=True)
            assert 'error' in json.loads(proc.stdout), (iface, proc.stdout)
        proc = subprocess.run(['sh', str(RPCD), 'call', 'set_sta'],
            env=env, input=json.dumps({'ssid': 'Toko Berkah',
                'encryption': 'psk-mixed', 'key': 'rahasia123',
                'interface': 'clientku', 'channel': 6}),
            capture_output=True, text=True)
        out = json.loads(proc.stdout)
        assert out['ok'] and out['interface'] == 'clientku', out
        conf = (td / 'etc/dzawrt/wifi.conf').read_text()
        assert "sta_interface='clientku'" in conf, conf
        assert "sta_channel='6'" in conf, conf
        assert "sta_encryption='psk-mixed'" in conf, conf
        print('PASS rpcd-enkripsi-interface-validasi')

    # SAE diterima bila iw phy mengiklankan SAE.
    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td); env = rpcd_env(td)
        iw = fake_bin(td, 'iw', """#!/bin/sh
case "$*" in *phy*) echo 'Supported commands: SAE' ;; esac
exit 0
""")
        env.update(DZAWRT_IW_BIN=str(iw))
        proc = subprocess.run(['sh', str(RPCD), 'call', 'set_sta'],
            env=env, input=json.dumps({'ssid': 'WPA3Saja',
                'encryption': 'sae', 'key': 'rahasia123',
                'interface': 'wwan', 'channel': 1}),
            capture_output=True, text=True)
        assert json.loads(proc.stdout)['ok'], proc.stdout
        print('PASS rpcd-sae-didukung')

    # Manager: interface UCI client dibuat (dhcp/wlan0, zona wan),
    # kembali AP menghapusnya bersih; enkripsi campuran/SAE di
    # config hostapd/wpa.
    def fake_uci(td):
        return fake_bin(td, 'uci', """#!/bin/sh
echo "$@" >> "$DZAWRT_WIFI_ROOT/uci.log"
case "$1" in
  -q)
    case "$2" in
      get)
        case "$3" in
          network.*.device)
            n=$(echo "$3" | cut -d. -f2)
            [ -f "$DZAWRT_WIFI_ROOT/uci-iface-$n" ] && echo wlan0 ;;
          network.*)
            n=$(echo "$3" | cut -d. -f2)
            [ -f "$DZAWRT_WIFI_ROOT/uci-iface-$n" ] && echo interface ;;
          "firewall.@zone[0].name") echo lan ;;
          "firewall.@zone[1].name") echo wan ;;
        esac ;;
      batch)
        while read -r line; do
          echo "batch: $line" >> "$DZAWRT_WIFI_ROOT/uci.log"
          case "$line" in
            set\\ network.*=interface)
              n=$(echo "$line" | cut -d. -f2 | cut -d= -f1)
              : > "$DZAWRT_WIFI_ROOT/uci-iface-$n" ;;
          esac
        done ;;
      delete)
        n=$(echo "$3" | cut -d. -f2)
        rm -f "$DZAWRT_WIFI_ROOT/uci-iface-$n" ;;
    esac ;;
esac
exit 0
""")

    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td); env = manager_env(td, IW_STA_OK)
        env['DZAWRT_UCI_BIN'] = str(fake_uci(td))
        (td / 'etc/dzawrt/wifi.conf').write_text(
            "mode='sta'\nsta_ssid='WiFiTetangga'\n"
            "sta_encryption='psk-mixed'\nsta_key='password-tetangga'\n"
            "sta_interface='clientku'\nsta_channel='6'\n")
        proc = subprocess.run(['sh', str(MANAGER), 'start'], env=env,
                              capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr
        uci_log = (td / 'uci.log').read_text()
        assert 'set network.clientku=interface' in uci_log, uci_log
        assert "set network.clientku.proto='none'" in uci_log, uci_log
        assert "delete network.clientku.device" in uci_log, uci_log
        assert "set network.clientku.dzawrt_device='wlan0'" in uci_log, uci_log
        assert "set network.clientku.device='wlan0'" not in uci_log, uci_log
        # Jalur sendiri seperti AP: interface hanya data tampilan
        # auto=0, dibuat sesudah wpa+udhcpc stabil, tanpa
        # ifup/ifdown/reload yang menyentuh wlan0 via netifd.
        assert "set network.clientku.auto='0'" in uci_log, uci_log
        assert '-i wlan0' in (td / 'udhcpc.log').read_text()
        assert (td / 'etc/dzawrt-wifi-sta-stabil').exists()
        assert (td / 'etc/dzawrt-wifi-sta-iface-stabil').exists()
        assert not (td / 'etc/dzawrt-wifi-sta-iface-dicoba').exists()
        mgr = MANAGER.read_text()
        for banned in ('\n        ifup ', '\n        ifdown ',
                       'firewall reload >>'):
            assert banned not in mgr, banned
        assert 'add_list firewall.@zone[1].network=clientku' in uci_log, uci_log
        assert (td / 'uci-iface-clientku').exists()
        wpa_conf = (td / 'tmp/dzawrt-wpa.conf').read_text()
        assert 'proto=WPA RSN' in wpa_conf, wpa_conf
        assert 'freq_list=2437' in wpa_conf, wpa_conf
        # Kembali ke AP: interface client dihapus bersih.
        proc = subprocess.run(['sh', str(MANAGER), 'ap'], env=env,
                              capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr
        assert not (td / 'uci-iface-clientku').exists()
        uci_log = (td / 'uci.log').read_text()
        assert 'delete network.clientku' in uci_log, uci_log
        assert 'del_list firewall.@zone[1].network=clientku' in uci_log, uci_log
        print('PASS manager-interface-client-uci')

    # Anti hang-loop pembuatan interface: marker dicoba tanpa
    # stabil -> interface dilewati, client tetap jalan via udhcpc.
    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td); env = manager_env(td, IW_STA_OK)
        env['DZAWRT_UCI_BIN'] = str(fake_uci(td))
        (td / 'etc/dzawrt/wifi.conf').write_text(
            "mode='sta'\nsta_ssid='WiFiTetangga'\n"
            "sta_encryption='psk2'\nsta_key='password-tetangga'\n"
            "sta_interface='clientku'\nsta_channel='6'\n")
        (td / 'etc/dzawrt-wifi-sta-iface-dicoba').write_text('')
        proc = subprocess.run(['sh', str(MANAGER), 'start'], env=env,
                              capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr
        assert (td / 'etc/dzawrt-wifi-sta-stabil').exists()
        assert not (td / 'uci-iface-clientku').exists()
        assert '-i wlan0' in (td / 'udhcpc.log').read_text()
        print('PASS manager-interface-anti-hang-loop')

    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td); env = manager_env(td, IW_AP)
        env['DZAWRT_UCI_BIN'] = str(fake_uci(td))
        (td / 'etc/dzawrt/wifi.conf').write_text(
            "mode='ap'\nap_ssid='RumahKu'\nap_channel='6'\n"
            "ap_encryption='sae-mixed'\nap_key='rahasia123'\n")
        proc = subprocess.run(['sh', str(MANAGER), 'start'], env=env,
                              capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr
        conf = (td / 'tmp/dzawrt-hostapd.conf').read_text()
        assert 'wpa_key_mgmt=WPA-PSK SAE' in conf, conf
        assert 'ieee80211w=1' in conf, conf
        assert 'sae_password=rahasia123' in conf, conf
        print('PASS manager-ap-sae-mixed')

    # LuCI: pilihan enkripsi lengkap, nama interface manual,
    # konfirmasi dua langkah menyebut SSID + interface.
    for want in ("'psk-mixed'", "'sae'", "'sae-mixed'", "'wep'",
                 'Nama interface', 'staIface', 'Konfirmasi sambungkan',
                 'Konfirmasi: mode AP dimatikan', 'staSsid.value',
                 'encLabel(staEnc.value)'):
        assert want in js, want
    assert 'jalur sendiri bypass netifd seperti AP' in js
    assert 'Nama interface (data)' in js
    assert 'Client jalur sendiri' in js
    assert 'proto dhcp' not in js
    print('PASS luci-client-interface-konfirmasi')

    # Tombol lihat/sembunyikan password AP + Client.
    for want in ('passwordField(apKey)', 'passwordField(staKey)',
                 'Lihat/sembunyikan password', "input.type = show ? 'text' : 'password'"):
        assert want in js, want
    print('PASS luci-password-eye')


    # Internet client (run #44): subnet LAN = upstream hanya
    # peringatan (user ganti LAN sendiri), NAT nftables, DNS.
    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td); env = manager_env(td, IW_STA_OK)
        env['DZAWRT_UCI_BIN'] = str(fake_bin(td, 'uci', """#!/bin/sh
echo "$@" >> "$DZAWRT_WIFI_ROOT/uci.log"
case "$*" in
  *get*network.lan.ipaddr*) cat "$DZAWRT_WIFI_ROOT/lan-ip" 2>/dev/null || echo 192.168.1.1 ;;
  *get*network.lan.netmask*) echo 255.255.255.0 ;;
  *get*firewall.@zone\[0\].name*) echo lan ;;
  *get*firewall.@zone\[1\].name*) echo wan ;;
  *set*network.lan.ipaddr=*) echo "$*" | sed 's/.*ipaddr=//' > "$DZAWRT_WIFI_ROOT/lan-ip" ;;
  *batch*) while read -r line; do echo "batch: $line" >> "$DZAWRT_WIFI_ROOT/uci.log"; done ;;
esac
exit 0
"""))
        env['DZAWRT_IP_BIN'] = str(fake_bin(td, 'ip', """#!/bin/sh
echo "$@" >> "$DZAWRT_WIFI_ROOT/ip.log"
case "$*" in
  *"addr show dev wlan0"*) echo '    inet 192.168.1.216/24 brd 192.168.1.255 scope global wlan0' ;;
  *"addr show dev br-lan"*) echo '    inet 192.168.1.1/24 brd 192.168.1.255 scope global br-lan' ;;
esac
exit 0
"""))
        # nft stub: -a list chain mengembalikan rule bertanda
        # dzawrt-wifi + handle, untuk uji cleanup by handle.
        env['DZAWRT_NFT_BIN'] = str(fake_bin(td, 'nft',
            '#!/bin/sh\necho "$@" >> "$DZAWRT_WIFI_ROOT/nft.log"\n'
            '[ "$1" = -f ] && cat >> "$DZAWRT_WIFI_ROOT/nft.log" 2>/dev/null\n'
            'if [ "$1" = -a ]; then\n'
            'echo \'iifname "br-lan" oifname "wlan0" accept comment "dzawrt-wifi" # handle 41\'\n'
            'echo \'iifname "wlan0" oifname "br-lan" ct state established,related accept comment "dzawrt-wifi" # handle 42\'\n'
            'fi\nexit 0\n'))
        # dnsmasq stub: catat argumen + mode resolv.conf.auto
        # saat dipanggil, membuktikan chmod 644 sebelum restart
        # (ujail dnsmasq tidak bisa baca file 600 -> REFUSED,
        # terbukti hardware 2026-12-25).
        (td / 'etc/init.d').mkdir(parents=True, exist_ok=True)
        dnsmasq_stub = td / 'etc/init.d/dnsmasq'
        dnsmasq_stub.write_text(
            '#!/bin/sh\n'
            'f="$DZAWRT_WIFI_ROOT/tmp/resolv.conf.d/resolv.conf.auto"\n'
            'm=$(stat -c %a "$f" 2>/dev/null || echo absent)\n'
            'echo "$1 mode=$m" >> "$DZAWRT_WIFI_ROOT/dnsmasq.log"\n')
        dnsmasq_stub.chmod(0o755)
        # File lama mode 600 isi sudah benar: harus diperbaiki
        # jadi 644, bukan dipertahankan.
        (td / 'tmp/resolv.conf.d').mkdir(parents=True, exist_ok=True)
        old_resolv = td / 'tmp/resolv.conf.d/resolv.conf.auto'
        old_resolv.write_text('# dzawrt-wifi Google DNS for client mode\n'
                              'nameserver 8.8.8.8\nnameserver 8.8.4.4\n')
        old_resolv.chmod(0o600)
        (td / 'tmp/dzawrt-sta-lease').write_text(
            'ip=192.168.1.216\nmask=255.255.255.0\n'
            'router=192.168.1.1\ndns=192.168.1.1 8.8.8.8\n')
        (td / 'etc/dzawrt/wifi.conf').write_text(
            "mode='sta'\nsta_ssid='TokoBerkah'\n"
            "sta_encryption='psk2'\nsta_key='password-toko'\n"
            "sta_interface='wwan'\nsta_channel='4'\n")
        # umask ketat 077 seperti di hardware: file DNS tetap
        # harus 644.
        proc = subprocess.run(
            ['sh', '-c', 'umask 077; exec sh "$1" start', 'sh',
             str(MANAGER)], env=env, capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr
        uci_log = (td / 'uci.log').read_text()
        # Konflik subnet hanya peringatan, LAN tidak digeser.
        assert 'set network.lan.ipaddr' not in uci_log, uci_log
        log = (td / 'tmp/dzawrt-wifi.log').read_text()
        assert 'WARNING subnet conflict' in log, log
        # NAT nftables masquerade keluar wlan0.
        nft_log = (td / 'nft.log').read_text()
        assert 'masquerade' in nft_log and 'wlan0' in nft_log, nft_log
        # Forwarding LAN->wlan0 harus disisipkan ke chain
        # forward fw4 sendiri: accept di base chain sendiri
        # (priority -10 sekalipun) tidak menghentikan chain
        # fw4, jadi fw4 tetap reject (hardware 2026-12-25: PC
        # ping dapat Destination port unreachable dari STB).
        assert 'insert rule inet fw4 forward iifname "br-lan" oifname "wlan0" accept comment "dzawrt-wifi"' in nft_log, nft_log
        assert 'insert rule inet fw4 forward iifname "wlan0" oifname "br-lan" ct state established,related accept comment "dzawrt-wifi"' in nft_log, nft_log
        assert 'hook forward priority -10' not in nft_log, nft_log
        # DNS upstream masuk resolvfile dnsmasq.
        resolv = (td / 'tmp/resolv.conf.d/resolv.conf.auto').read_text()
        assert 'nameserver 8.8.8.8' in resolv, resolv
        assert 'nameserver 8.8.4.4' in resolv, resolv
        assert 'nameserver 192.168.1.1' not in resolv, resolv
        # Mode 644 (file lama 600 + umask 077) dan dnsmasq
        # di-restart (bukan reload/HUP) sesudah chmod.
        resolv_mode = oct((td / 'tmp/resolv.conf.d/resolv.conf.auto')
                          .stat().st_mode & 0o777)
        assert resolv_mode == '0o644', resolv_mode
        dnsmasq_log = (td / 'dnsmasq.log').read_text()
        assert 'restart mode=644' in dnsmasq_log, dnsmasq_log
        assert 'reload' not in dnsmasq_log, dnsmasq_log
        # IP wlan0 tersimpan di data interface wwan.
        assert "set network.wwan.ipaddr='192.168.1.216'" in uci_log, uci_log
        assert "set network.wwan.dzawrt_ip='192.168.1.216'" in uci_log, uci_log
        # Kembali AP: NAT/DNS dibersihkan, LAN tidak disentuh.
        proc = subprocess.run(['sh', str(MANAGER), 'ap'], env=env,
                              capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr
        uci_log = (td / 'uci.log').read_text()
        assert 'set network.lan.ipaddr' not in uci_log, uci_log
        assert not (td / 'tmp/resolv.conf.d/resolv.conf.auto').exists()
        nft_log = (td / 'nft.log').read_text()
        assert 'delete table ip dzawrt_wifi' in nft_log, nft_log
        # Rule forwarding bertanda dzawrt-wifi di chain fw4
        # dihapus by handle saat kembali AP.
        assert 'delete rule inet fw4 forward handle 41' in nft_log, nft_log
        assert 'delete rule inet fw4 forward handle 42' in nft_log, nft_log
        # Cleanup AP: dnsmasq di-restart lagi sesudah file DNS
        # client dihapus.
        dnsmasq_log = (td / 'dnsmasq.log').read_text()
        assert 'restart mode=absent' in dnsmasq_log, dnsmasq_log
        print('PASS manager-client-internet-subnet-nat-dns')


    # Script udhcpc menulis DNS upstream ke resolv.conf.auto
    # (dnsmasq REFUSED bila kosong, terbukti hardware hotspot).
    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td)
        script = ROOT / 'openwrt/hg680p/patch-wifi-on/usr/lib/dzawrt/udhcpc.script'
        env = dict(os.environ, DZAWRT_WIFI_ROOT=str(td),
                   interface='wlan0', ip='192.168.43.50',
                   mask='255.255.255.0', router='192.168.43.1',
                   dns='192.168.43.1 8.8.8.8', broadcast='', domain='')
        # dnsmasq stub + file lama 600 isi sudah benar, umask
        # 077: mode harus jadi 644 lalu dnsmasq restart (ujail
        # tidak bisa baca 600 -> REFUSED, hardware 2026-12-25).
        (td / 'etc/init.d').mkdir(parents=True, exist_ok=True)
        dnsmasq_stub = td / 'etc/init.d/dnsmasq'
        dnsmasq_stub.write_text(
            '#!/bin/sh\n'
            'f="$DZAWRT_WIFI_ROOT/tmp/resolv.conf.d/resolv.conf.auto"\n'
            'm=$(stat -c %a "$f" 2>/dev/null || echo absent)\n'
            'echo "$1 mode=$m" >> "$DZAWRT_WIFI_ROOT/dnsmasq.log"\n')
        dnsmasq_stub.chmod(0o755)
        (td / 'tmp/resolv.conf.d').mkdir(parents=True, exist_ok=True)
        old_resolv = td / 'tmp/resolv.conf.d/resolv.conf.auto'
        old_resolv.write_text('# dzawrt-wifi Google DNS for client mode\n'
                              'nameserver 8.8.8.8\nnameserver 8.8.4.4\n')
        old_resolv.chmod(0o600)
        proc = subprocess.run(
            ['sh', '-c', 'umask 077; exec sh "$1" bound', 'sh',
             str(script)], env=env, capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr
        resolv = (td / 'tmp/resolv.conf.d/resolv.conf.auto').read_text()
        assert 'nameserver 8.8.8.8' in resolv, resolv
        assert 'nameserver 8.8.4.4' in resolv, resolv
        assert 'nameserver 192.168.43.1' not in resolv, resolv
        resolv_mode = oct(old_resolv.stat().st_mode & 0o777)
        assert resolv_mode == '0o644', resolv_mode
        dnsmasq_log = (td / 'dnsmasq.log').read_text()
        assert 'restart mode=644' in dnsmasq_log, dnsmasq_log
        assert 'reload' not in dnsmasq_log, dnsmasq_log
        lease = (td / 'tmp/dzawrt-sta-lease').read_text()
        assert 'dns=192.168.43.1 8.8.8.8' in lease, lease
        # deconfig: file DNS client dihapus + dnsmasq restart.
        proc = subprocess.run(['sh', str(script), 'deconfig'], env=env,
                              capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr
        assert not old_resolv.exists()
        dnsmasq_log = (td / 'dnsmasq.log').read_text()
        assert 'restart mode=absent' in dnsmasq_log, dnsmasq_log
        print('PASS udhcpc-script-dns-upstream')

    print('Semua uji sandbox wifi-on lulus')
    return 0


if __name__ == '__main__':
    sys.exit(main())
