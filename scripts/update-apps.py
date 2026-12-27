#!/usr/bin/env python3
"""Cek rilis terbaru aplikasi terpaku dan terapkan ke katalog
inject-apps.py sebelum build (Tomato, OpenClash, core mihomo).
Hash dihitung dari unduhan asli. Gagal cek = katalog lama
dipakai, build tidak berhenti. Nikki/AdGuard/TinyFM mengikuti
feed OpenWrt / rilis upstream yang sudah terbaru."""
import hashlib, json, os, pathlib, re, sys, urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
TARGET = ROOT / 'scripts/inject-apps.py'
UA = {'User-Agent': 'DzaWrt-Builder/1.0'}
if os.environ.get('GH_TOKEN'):
    UA['Authorization'] = 'Bearer ' + os.environ['GH_TOKEN']

def latest(repo):
    req = urllib.request.Request(
        f'https://api.github.com/repos/{repo}/releases/latest', headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)['tag_name'].lstrip('v')

def sha256_url(url):
    h = hashlib.sha256()
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=300) as r:
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()

def ganti(s, pola, baru, label):
    s2, n = re.subn(pola, baru, s)
    print(label, 'diperbarui' if n else 'tidak ditemukan')
    return s2

def main():
    s = TARGET.read_text()
    try:
        v = latest('dudul19/luci-app-tomato-tunnel')
        base = ('https://github.com/dudul19/luci-app-tomato-tunnel/'
                f'releases/download/v{v}/')
        for ext in ('apk', 'ipk'):
            nama = f'luci-app-tomato-tunnel_{v}_aarch64_generic.{ext}'
            h = sha256_url(base + nama)
            s = re.sub(r"luci-app-tomato-tunnel_[\d.]+_aarch64_generic\." + ext,
                       nama, s)
            # hash baris sesudah nama file tomato utama
            s = re.sub(r"(" + re.escape(nama) + r"',\n\s+TOMATO_BASE \+ '" +
                       re.escape(nama) + r"',\n\s+')[0-9a-f]{64}(')",
                       r"\g<1>" + h + r"\g<2>", s)
        s = re.sub(r"releases/download/v[\d.]+/'\)\nTOMATO_XRAY_BASE",
                   f"releases/download/v{v}/')\nTOMATO_XRAY_BASE", s)
        print('Tomato', v)
    except Exception as e:
        print('Tomato cek gagal, pakai katalog lama:', e)
    try:
        v = latest('vernesong/OpenClash')
        for nama, pola in (
            (f'luci-app-openclash-{v}.apk',
             r"luci-app-openclash-[\d.]+\.apk"),
            (f'luci-app-openclash_{v}_all.ipk',
             r"luci-app-openclash_[\d.]+_all\.ipk")):
            url = ('https://github.com/vernesong/OpenClash/releases/'
                   f'download/v{v}/{nama}')
            h = sha256_url(url)
            lama = re.search(pola, s)
            if lama:
                s = s.replace(lama.group(0), nama)
            s = re.sub(r"(" + re.escape(nama) + r"[^']*',\n\s+')[0-9a-f]{64}(')",
                       r"\g<1>" + h + r"\g<2>", s, count=1)
            s = re.sub(r"(OPENCLASH_IPK = \('" + re.escape(nama) +
                       r"',\n\s+'[^']+',\n\s+')[0-9a-f]{64}(')",
                       r"\g<1>" + h + r"\g<2>", s)
        s = re.sub(r"download/v[\d.]+/luci-app-openclash-",
                   f"download/v{v}/luci-app-openclash-", s)
        s = re.sub(r"download/v[\d.]+/luci-app-openclash_",
                   f"download/v{v}/luci-app-openclash_", s)
        print('OpenClash', v)
    except Exception as e:
        print('OpenClash cek gagal, pakai katalog lama:', e)
    try:
        v = latest('MetaCubeX/mihomo')
        nama = f'mihomo-linux-arm64-v{v}.gz'
        url = ('https://github.com/MetaCubeX/mihomo/releases/'
               f'download/v{v}/{nama}')
        h = sha256_url(url)
        s = re.sub(r"mihomo-linux-arm64-v[\d.]+\.gz", nama, s)
        s = re.sub(r"download/v[\d.]+/mihomo-linux-arm64",
                   f"download/v{v}/mihomo-linux-arm64", s)
        s = re.sub(r"(OPENCLASH_CORE = \('" + re.escape(nama) +
                   r"', MIHOMO_GZ_URL,\n\s+')[0-9a-f]{64}(')",
                   r"\g<1>" + h + r"\g<2>", s)
        print('mihomo core', v)
    except Exception as e:
        print('mihomo cek gagal, pakai katalog lama:', e)
    TARGET.write_text(s)
    print('Katalog aplikasi siap.')

if __name__ == '__main__':
    main()
