#!/usr/bin/env python3
"""Cek asset kernel upstream (ophub kernel_stable / flippy kernel_flippy) ada
sebelum packaging; catat nama file + SHA256 ke log, tidak ada = gagal jelas."""
import argparse, json, os, re, sys, time, urllib.error, urllib.request

TAG = {"ophub": "kernel_stable", "flippy": "kernel_flippy"}
# Cabang yang ada sebagai asset di kedua Release upstream; bawaan 6.12.y.
CABANG = ("6.18.y", "6.12.y", "6.6.y", "6.1.y", "5.15.y", "5.10.y", "5.4.y")


def pilih_asset(assets, cabang):
    """Asset .tar.gz terbaru untuk cabang mis. '6.12.y' -> prefix '6.12.'."""
    prefix = cabang[:-1] if cabang.endswith("y") else cabang + "."
    cocok = []
    for a in assets:
        nama = a.get("name", "")
        if nama.startswith(prefix) and nama.endswith(".tar.gz"):
            versi = nama[:-len(".tar.gz")]
            try:
                kunci = tuple(int(x) for x in versi.split("."))
            except ValueError:
                continue
            cocok.append((kunci, a))
    if not cocok:
        return None
    return max(cocok, key=lambda t: t[0])[1]


def baca_release(tag):
    """Baca Release upstream; token workflow menghindari rate limit
    API tanpa autentikasi pada IP runner bersama (penyebab run #26)."""
    url = f"https://api.github.com/repos/ophub/kernel/releases/tags/{tag}"
    headers = {"User-Agent": "DzaWrt-Builder-STB-HG680P",
               "Accept": "application/vnd.github+json"}
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    terakhir = None
    for percobaan in range(3):
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            terakhir = e
            if e.code not in (403, 429, 500, 502, 503) or percobaan == 2:
                break
            time.sleep(2 * (percobaan + 1))
        except Exception as e:
            terakhir = e
            if percobaan == 2:
                break
            time.sleep(2 * (percobaan + 1))
    # API tetap gagal (rate limit): baca daftar asset halaman Release
    # tanpa API, nama + SHA256 tetap tercatat.
    try:
        return baca_release_web(tag)
    except Exception:
        raise terakhir


def baca_release_web(tag):
    url = (f"https://github.com/ophub/kernel/releases/"
           f"expanded_assets/{tag}")
    req = urllib.request.Request(
        url, headers={"User-Agent": "DzaWrt-Builder-STB-HG680P"})
    with urllib.request.urlopen(req, timeout=60) as r:
        html = r.read().decode("utf-8", "replace")
    assets = []
    pola = re.compile(
        r'href="(/ophub/kernel/releases/download/'
        + re.escape(tag) + r'/([^"/]+))"')
    for m in pola.finditer(html):
        ekor = html[m.end():m.end() + 4000]
        sha = re.search(r"sha256:([0-9a-f]{64})", ekor)
        assets.append({
            "name": m.group(2),
            "browser_download_url": "https://github.com" + m.group(1),
            "digest": f"sha256:{sha.group(1)}" if sha else "",
        })
    if not assets:
        raise RuntimeError(f"daftar asset web {tag} kosong")
    return {"assets": assets}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sumber", choices=sorted(TAG), default="ophub")
    ap.add_argument("--kernel", choices=CABANG, default="6.12.y")
    args = ap.parse_args()
    tag = TAG[args.sumber]
    try:
        data = baca_release(tag)
    except Exception as e:
        print(f"ERROR: gagal membaca Release {tag}: {e}", file=sys.stderr)
        return 1
    asset = pilih_asset(data.get("assets", []), args.kernel)
    if asset is None:
        print(f"ERROR: kernel {args.sumber} cabang {args.kernel} tidak ada "
              f"di Release ophub/kernel tag {tag}.", file=sys.stderr)
        return 1
    digest = asset.get("digest") or ""
    sha = digest.removeprefix("sha256:")
    print(f"Kernel sumber={args.sumber} tag={tag} cabang={args.kernel}")
    print(f"Kernel file={asset['name']}")
    print(f"Kernel SHA256={sha or '(digest tidak diterbitkan upstream)'}")
    print(f"Kernel URL={asset.get('browser_download_url', '')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
