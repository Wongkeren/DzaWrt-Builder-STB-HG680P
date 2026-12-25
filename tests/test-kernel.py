#!/usr/bin/env python3
"""Uji sandbox pilihan kernel ophub/Flippy, tanpa jaringan.
Memeriksa pilih_asset, input workflow, dan format catatan Release."""
import gzip, importlib.util, os, pathlib, subprocess, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def notes(pilihan, kernel="6.12.y"):
    with tempfile.TemporaryDirectory() as td:
        img = pathlib.Path(td) / "openwrt_amlogic_s905x_k6.12.123.img.gz"
        with gzip.open(img, "wb") as f:
            f.write(b"DzaWrt")
        with gzip.open(pathlib.Path(td) / "rootfs.tar.gz", "wb") as f:
            f.write(b"rootfs-tiruan")
        env = {**os.environ, "PACKAGED_OUTPUTPATH": td,
               "DZA_SKIP_VERIFY_BOOT": "1", "DZA_SKIP_8189": "1"}
        proc = subprocess.run(
            ["bash", str(ROOT / "scripts/collect-image.sh"),
             "25.12.7", kernel, "1536", pilihan],
            capture_output=True, text=True, cwd=td, env=env)
        assert proc.returncode == 0, proc.stderr
        # Rootfs dibagikan sekalian: salinan bernama jelas di dist/
        # dan tercantum di SHA256SUMS bersama image.
        rootfs = (pathlib.Path(td) /
                  "dist/dzawrt-hg680p-openwrt-25.12.7-rootfs.tar.gz")
        assert rootfs.is_file(), list((pathlib.Path(td) / "dist").iterdir())
        sums = (pathlib.Path(td) / "dist/SHA256SUMS.txt").read_text()
        assert rootfs.name in sums and ".img.gz" in sums, sums
        # Nama asset image ikut WIFI On/Off sesuai centang, rootfs
        # tetap tanpa label WiFi.
        slug = ("wifi-off" if "wifi_internal=false" in pilihan
                else "wifi-on")
        lawan = "wifi-on" if slug == "wifi-off" else "wifi-off"
        gambar = [p.name for p in
                  (pathlib.Path(td) / "dist").glob("*.img.gz")]
        assert len(gambar) == 1, gambar
        assert gambar[0].endswith(f"-{slug}.img.gz"), gambar
        assert gambar[0] in sums and f"-{lawan}.img.gz" not in sums, sums
        assert "wifi-on" not in rootfs.name
        assert "wifi-off" not in rootfs.name
        return (pathlib.Path(td) / "dist/notes.md").read_text()


def main():
    cek = load("cek_kernel", ROOT / "scripts/cek-kernel.py")
    assets = [{"name": n} for n in (
        "6.18.65.tar.gz", "6.18.69.tar.gz", "deb-6.18.69.tar.gz",
        "6.12.118.tar.gz", "6.12.123.tar.gz", "6.12.99.tar.gz",
        "6.6.124.tar.gz", "6.1.163.tar.gz", "5.15.227.tar.gz",
        "5.10.276.tar.gz", "5.4.302.tar.gz", "lain.txt")]
    assert cek.pilih_asset(assets, "6.18.y")["name"] == "6.18.69.tar.gz"
    assert cek.pilih_asset(assets, "6.12.y")["name"] == "6.12.123.tar.gz"
    assert cek.pilih_asset(assets, "6.6.y")["name"] == "6.6.124.tar.gz"
    assert cek.pilih_asset(assets, "6.1.y")["name"] == "6.1.163.tar.gz"
    assert cek.pilih_asset(assets, "5.15.y")["name"] == "5.15.227.tar.gz"
    assert cek.pilih_asset(assets, "5.10.y")["name"] == "5.10.276.tar.gz"
    assert cek.pilih_asset(assets, "5.4.y")["name"] == "5.4.302.tar.gz"
    assert cek.CABANG == ("6.18.y", "6.12.y", "6.6.y", "6.1.y",
                          "5.15.y", "5.10.y", "5.4.y")
    assert cek.TAG == {"ophub": "kernel_stable", "flippy": "kernel_flippy"}

    wf = (ROOT / "workflow-siap/builder-hg680p.yml").read_text()
    for wajib in ("sumber_kernel:", "default: 'ophub'",
                  "options: ['ophub', 'flippy']",
                  "options: ['6.18.y', '6.12.y', '6.6.y', '6.1.y', "
                  "'5.15.y', '5.10.y', '5.4.y']",
                  "default: '6.12.y'",
                  "scripts/cek-kernel.py --sumber",
                  "kernel_usage: ${{ inputs.sumber_kernel == 'flippy' "
                  "&& 'flippy' || 'stable' }}",
                  "sumber_kernel=${{ inputs.sumber_kernel }}",
                  "DZA_ROOTFS=rootfs.tar.gz",
                  "dist/*.img.gz dist/*-rootfs.tar.gz "
                  "dist/SHA256SUMS.txt"):
        assert wajib in wf, wajib

    # Workflow wajib YAML valid: ${{ }} tanpa kutip di flow mapping
    # merusak parse dan tombol Run workflow hilang.
    import yaml
    for salinan in ("workflow-siap/builder-hg680p.yml",
                    ".github/workflows/builder-hg680p.yml"):
        dok = yaml.safe_load((ROOT / salinan).read_text())
        pemicu = dok.get(True) or dok.get("on")
        assert "workflow_dispatch" in pemicu, salinan

    # Catatan Release: langsung What's new (tanpa H1 dobel judul
    # Release workflow), Pembaruan, pilihan centang, SHA256SUMS;
    # download, tanpa bagian kelemahan/belum teruji, tanpa baris dobel.
    import re as _re
    _terlarang = _re.compile(
        r"kelemahan|weakness|kelebihan|belum teruji|belum terbukti|"
        r"untested|peringatan|warning|https?://", _re.I)

    def cek_format(n, judul):
        assert n.splitlines()[0] == "## What's new", n.splitlines()[0]
        assert judul not in n, judul
        urutan = [n.index(h) for h in (
            "## What's new", "## Pembaruan",
            "## Pilihan centang", "## SHA256SUMS")]
        assert urutan == sorted(urutan)
        assert not _terlarang.search(n), _terlarang.search(n).group(0)
        isi = [x for x in n.splitlines() if x.strip()]
        assert len(isi) == len(set(isi))

    n = notes("sumber_kernel=flippy wifi_internal=true")
    cek_format(n, "# DzaWrt HG680P-OpenWrt 25.12.7"
                  "-Flippy kernel 6.12.123 - WIFI On")
    assert "- Sumber kernel: `sumber_kernel=flippy`" in n
    assert "- Cabang kernel: `kernel=6.12.y`" in n
    assert "- [x] WiFi internal (`wifi_internal=true`)" in n
    assert "RTL8188FU and RTL8189FS" in n
    assert "armsr/armv8 rootfs" in n
    assert "dzawrt-hg680p-openwrt-25.12.7-rootfs.tar.gz" in n

    n = notes("sumber_kernel=ophub wifi_internal=true")
    cek_format(n, "# DzaWrt HG680P-OpenWrt 25.12.7"
                  "-ophub kernel 6.12.123 - WIFI On")
    assert "- Sumber kernel: `sumber_kernel=ophub`" in n

    # Cabang lain tetap format yang sama.
    n = notes("sumber_kernel=ophub wifi_internal=true", kernel="6.18.y")
    cek_format(n, "# DzaWrt HG680P-OpenWrt 25.12.7"
                  "-ophub kernel 6.12.123 - WIFI On")
    assert "ophub 6.18.y kernel" in n
    assert "- Cabang kernel: `kernel=6.18.y`" in n

    n = notes("sumber_kernel=flippy wifi_internal=true", kernel="5.4.y")
    cek_format(n, "# DzaWrt HG680P-OpenWrt 25.12.7"
                  "-Flippy kernel 6.12.123 - WIFI On")
    assert "- Cabang kernel: `kernel=5.4.y`" in n

    # Tanpa pilihan sumber_kernel: bawaan ophub.
    n = notes("wifi_internal=true")
    assert "- Sumber kernel: `sumber_kernel=ophub`" in n

    # WiFi tidak dicentang: asset -wifi-off.img.gz
    # (diperiksa di notes()).
    n = notes("sumber_kernel=ophub wifi_internal=false")
    cek_format(n, "# DzaWrt HG680P-OpenWrt 25.12.7"
                  "-ophub kernel 6.12.123 - WIFI Off")
    assert "- [ ] WiFi internal (`wifi_internal=false`)" in n

    # Run #26: API tanpa token kena rate limit IP runner bersama.
    cek_src = (ROOT / "scripts/cek-kernel.py").read_text()
    assert "GH_TOKEN" in cek_src and "Authorization" in cek_src
    assert "baca_release" in cek_src
    assert "cek.baca_release(tag)" in (
        ROOT / "scripts/build-8189.py").read_text()
    assert wf.count("GH_TOKEN: ${{ github.token }}") >= 2

    readme = (ROOT / "README.md").read_text()
    assert "sumber_kernel" in readme and "Flippy" in readme
    for cabang in cek.CABANG:
        assert cabang in readme, cabang
    print("test-kernel: semua lulus")


if __name__ == "__main__":
    main()
