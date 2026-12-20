#!/usr/bin/env python3
"""Cek kernel upstream sebelum packaging HG680P.

Sumber kernel yang didukung:
- ophub  -> Release ophub/kernel tag kernel_stable (bawaan)
- flippy -> Release ophub/kernel tag kernel_flippy (kernel seri Flippy)

Memastikan asset kernel cabang terpilih (mis. 6.12.y) benar-benar ada
di upstream dan mencatat nama file + SHA256 (digest dari GitHub) ke
log build. Action packaging mengunduh kernel-nya sendiri; cek ini
gagal jelas sebelum packaging bila asset tidak ada, dan SHA256 yang
tercatat adalah digest upstream saat build dimulai.
"""
import argparse, json, sys, urllib.request

TAG = {"ophub": "kernel_stable", "flippy": "kernel_flippy"}
# Cabang yang benar-benar ada sebagai asset di kedua Release upstream
# (dicek 2026-12-21: kernel_stable dan kernel_flippy sama-sama punya
# 6.18/6.12/6.6/6.1/5.15/5.10/5.4). Bawaan workflow tetap 6.12.y.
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sumber", choices=sorted(TAG), default="ophub")
    ap.add_argument("--kernel", choices=CABANG, default="6.12.y")
    args = ap.parse_args()
    tag = TAG[args.sumber]
    url = f"https://api.github.com/repos/ophub/kernel/releases/tags/{tag}"
    req = urllib.request.Request(url, headers={
        "User-Agent": "DzaWrt-Builder-STB-HG680P",
        "Accept": "application/vnd.github+json",
    })
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            data = json.load(r)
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
