#!/usr/bin/env python3
"""Minta rootfs targz ke ASU resmi OpenWrt lalu unduh hasilnya.

Catatan kegagalan run pertama (2026-12-20): ASU selesai membangun,
tetapi unduhan dari /store/ ditolak HTTP 403 karena urllib bawaan
Python tidak mengirim User-Agent. Semua permintaan di sini wajib
membawa User-Agent DzaWrt-Builder, unduhan dicoba ulang beberapa
kali, dan SHA256 hasil unduhan diverifikasi terhadap laporan ASU.
"""
import argparse, hashlib, json, pathlib, sys, time
import urllib.error, urllib.request

UA = {'User-Agent': 'DzaWrt-Builder/1.0'}


def fetch_json(url, payload=None, timeout=60):
    headers = dict(UA)
    data = None
    if payload is not None:
        data = json.dumps(payload).encode()
        headers['Content-Type'] = 'application/json'
    req = urllib.request.Request(url, data=data, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        raw = e.read() or b'{}'
        try:
            return e.code, json.loads(raw)
        except json.JSONDecodeError:
            return e.code, {'detail': raw.decode(errors='replace')[:500]}


def download(url, out, sha256=None):
    last = None
    for attempt in range(1, 6):
        try:
            req = urllib.request.Request(url, headers=UA)
            h = hashlib.sha256()
            with urllib.request.urlopen(req, timeout=300) as r, \
                    open(out, 'wb') as f:
                while True:
                    chunk = r.read(1 << 20)
                    if not chunk:
                        break
                    h.update(chunk)
                    f.write(chunk)
            if sha256 and h.hexdigest() != sha256:
                raise ValueError(
                    f'SHA256 tidak cocok: {h.hexdigest()} != {sha256}')
            print(f'Rootfs terunduh: {out} sha256={h.hexdigest()}')
            return
        except Exception as e:  # coba lagi, jaringan/ASU bisa sesaat gagal
            last = e
            print(f'Unduhan percobaan {attempt} gagal: {e}')
            time.sleep(10 * attempt)
    sys.exit(f'Gagal mengunduh rootfs dari {url}: {last}')


p = argparse.ArgumentParser()
p.add_argument('--version', default='25.12.6')
p.add_argument('--out', default='rootfs.tar.gz')
a = p.parse_args()
root = pathlib.Path(__file__).resolve().parents[1]
packages = (root / 'openwrt/hg680p/packages.txt').read_text().split()
# Dedupe, jaga urutan.
packages = list(dict.fromkeys(packages))
# Konflik yang sudah terbukti: ip-full menang, dnsmasq-full menang.
if 'ip-full' in packages:
    packages = [x for x in packages if x not in ('ip-tiny', 'ip-bridge', 'ip')]
if 'dnsmasq-full' in packages:
    packages = [x for x in packages if x != 'dnsmasq']
# Workaround ASU 25.12.x openwrt:section.
if a.version.startswith('25.12.'):
    packages = ['-libustream-mbedtls'] + [
        'libustream-mbedtls20201210' if x == 'libustream-mbedtls' else x
        for x in packages]
defaults = (root / 'openwrt/hg680p/uci-defaults.sh').read_text()
assert len(defaults.encode()) <= 40960
payload = {
    'distro': 'openwrt', 'version': a.version, 'target': 'armsr/armv8',
    'profile': 'generic', 'packages': packages, 'diff_packages': True,
    'defaults': defaults, 'filesystem': 'targz',
    'client': 'DzaWrt-Builder/1.0',
}
status, body = fetch_json('https://sysupgrade.openwrt.org/api/v1/build', payload)
print('ASU HTTP', status, str(body.get('detail'))[:200])
request_hash = body.get('request_hash') or body.get('requestHash')
if not request_hash:
    sys.exit('ASU tidak memberi request_hash: ' + json.dumps(body)[:2000])

for i in range(120):
    # Respons pertama bisa sudah "done" (hasil cache); jangan tidur dulu.
    images = body.get('images') or []
    rootfs = next((x for x in images
                   if x.get('filesystem') == 'targz'
                   or str(x.get('name', '')).endswith('targz-rootfs.tar.gz')),
                  None)
    if rootfs and str(body.get('detail', '')).lower() == 'done':
        bin_dir = body.get('bin_dir', '')
        prefix = bin_dir if bin_dir.startswith('store/') else 'store/' + bin_dir
        url = rootfs.get('url') or (
            'https://sysupgrade.openwrt.org/' + prefix + '/' + rootfs['name'])
        print('Download rootfs', url)
        download(url, a.out, rootfs.get('sha256'))
        pathlib.Path(a.out + '.json').write_text(json.dumps(body, indent=2))
        # Patch wifi-on DzaWrt selalu ditanam + gerbang sandbox,
        # apa pun keadaan release package.
        import subprocess
        rc = subprocess.run(
            [sys.executable,
             str(root / 'scripts/inject-wifi-on.py'), a.out]
        ).returncode
        if rc != 0:
            sys.exit('Penanaman patch wifi-on gagal (gerbang sandbox)')
        # Terhubung ke Builder Package: tanam package release per
        # versi yang sama (.ipk/.apk cocok) ke rootfs.
        rc = subprocess.run(
            [sys.executable,
             str(root / 'scripts/inject-packages.py'), a.version, a.out]
        ).returncode
        if rc != 0:
            sys.exit('Penanaman package DzaWrt gagal (mode wajib)')
        sys.exit(0)
    if str(body.get('detail', '')).lower() in ('failed', 'failure', 'error'):
        sys.exit('ASU gagal: ' + json.dumps(body)[:4000])
    print(i, body.get('detail'), body.get('queue_position'))
    time.sleep(20)
    status, body = fetch_json(
        f'https://sysupgrade.openwrt.org/api/v1/build/{request_hash}')
sys.exit('Timeout menunggu ASU')
