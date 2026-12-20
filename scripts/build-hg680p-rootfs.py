#!/usr/bin/env python3
import argparse, json, pathlib, sys, time, urllib.request

p = argparse.ArgumentParser()
p.add_argument('--version', default='25.12.6')
p.add_argument('--out', default='rootfs.tar.gz')
a = p.parse_args()
root = pathlib.Path(__file__).resolve().parents[1]
packages = (root/'openwrt/hg680p/packages.txt').read_text().split()
# Dedupe, jaga urutan.
packages = list(dict.fromkeys(packages))
# Konflik yang sudah terbukti: ip-full menang, dnsmasq-full menang.
if 'ip-full' in packages:
    packages = [x for x in packages if x not in ('ip-tiny','ip-bridge','ip')]
if 'dnsmasq-full' in packages:
    packages = [x for x in packages if x != 'dnsmasq']
# Workaround ASU 25.12.x openwrt:section.
if a.version.startswith('25.12.'):
    packages = ['-libustream-mbedtls'] + [
        'libustream-mbedtls20201210' if x == 'libustream-mbedtls' else x
        for x in packages]
defaults = (root/'openwrt/hg680p/uci-defaults.sh').read_text()
assert len(defaults.encode()) <= 40960
payload = {
    'distro': 'openwrt', 'version': a.version, 'target': 'armsr/armv8',
    'profile': 'generic', 'packages': packages, 'diff_packages': True,
    'defaults': defaults, 'filesystem': 'targz',
    'client': 'DzaWrt-Claude-Builder/1.0',
}
req = urllib.request.Request(
    'https://sysupgrade.openwrt.org/api/v1/build',
    data=json.dumps(payload).encode(),
    headers={'Content-Type': 'application/json'})
try:
    with urllib.request.urlopen(req, timeout=60) as r:
        body = json.load(r); status = r.status
except urllib.error.HTTPError as e:
    body = json.loads(e.read() or b'{}'); status = e.code
print('ASU HTTP', status, json.dumps(body)[:1000])
request_hash = body.get('request_hash') or body.get('requestHash')
if not request_hash:
    sys.exit('ASU tidak memberi request_hash')
for i in range(90):
    time.sleep(20)
    with urllib.request.urlopen(
            f'https://sysupgrade.openwrt.org/api/v1/build/{request_hash}',
            timeout=60) as r:
        body = json.load(r)
    print(i, body.get('status'), body.get('queue_position'))
    images = body.get('images') or []
    rootfs = next((x for x in images if x.get('type') == 'targz' or
                   str(x.get('name','')).endswith('rootfs.tar.gz')), None)
    if rootfs:
        bin_dir = body.get('bin_dir','')
        prefix = bin_dir if bin_dir.startswith('store/') else 'store/' + bin_dir
        url = rootfs.get('url') or ('https://sysupgrade.openwrt.org/' + prefix + '/' + rootfs['name'])
        print('Download rootfs', url)
        urllib.request.urlretrieve(url, a.out)
        pathlib.Path(a.out + '.json').write_text(json.dumps(body, indent=2))
        sys.exit(0)
    if str(body.get('status','')).lower() in ('failed','failure','error'):
        sys.exit(json.dumps(body)[:4000])
sys.exit('Timeout menunggu ASU')
