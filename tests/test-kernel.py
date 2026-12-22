#!/usr/bin/env python3
"""Uji sandbox pilihan kernel ophub/Flippy, tanpa jaringan.
Memeriksa pilih_asset, input workflow, dan notes release sumber kernel."""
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
        env = {**os.environ, "PACKAGED_OUTPUTPATH": td,
               "DZA_SKIP_VERIFY_BOOT": "1", "DZA_SKIP_8189": "1"}
        proc = subprocess.run(
            ["bash", str(ROOT / "scripts/collect-image.sh"),
             "25.12.7", kernel, "1536", pilihan],
            capture_output=True, text=True, cwd=td, env=env)
        assert proc.returncode == 0, proc.stderr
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
                  "sumber_kernel=${{ inputs.sumber_kernel }}"):
        assert wajib in wf, wajib

    # Workflow wajib YAML valid: ${{ }} tanpa kutip di flow mapping
    # merusak parse dan tombol Run workflow hilang.
    import yaml
    for salinan in ("workflow-siap/builder-hg680p.yml",
                    ".github/workflows/builder-hg680p.yml"):
        dok = yaml.safe_load((ROOT / salinan).read_text())
        pemicu = dok.get(True) or dok.get("on")
        assert "workflow_dispatch" in pemicu, salinan

    n = notes("sumber_kernel=flippy wifi_internal=true")
    assert "kernel flippy 6.12.y" in n
    assert "kernel_flippy" in n and "SHA256" in n
    assert "Flippy 6.12.123 terbukti boot" in n
    assert "Tiny File Manager tertanam" in n and "rtl8xxxu" in n
    assert "8189es" in n and "30-sdio-wifi" in n
    assert n.startswith("Download: https://github.com/")
    assert "releases/tag/hg680p-openwrt-25.12.7-flippy-6.12" in n.splitlines()[0]
    assert "Versi OpenWrt persis hasil deteksi otomatis saat Run: 25.12.7" in n
    assert "microSD" in n
    # Uraian Flippy: karakter, beda dengan ophub, versi persis,
    # status boot terbukti 2026-12-21, rencana kernel berbeda.
    assert "## Kernel build ini: Flippy cabang 6.12.y" in n
    assert "Karakter Flippy:" in n and "Beda dengan ophub:" in n
    assert "Versi kernel persis pada image: 6.12.123" in n
    assert "Status boot: TERBUKTI boot di HG680P asli" in n
    assert "Rencana kernel berbeda:" in n

    n = notes("sumber_kernel=ophub wifi_internal=true")
    assert "kernel ophub 6.12.y" in n and "kernel_stable" in n
    # Build ophub 6.12.y sendiri terbukti; frasa belum-terbukti hanya
    # boleh muncul untuk Flippy pada uraian perbandingan.
    assert "Kernel ophub cabang 6.12.y belum terbukti" not in n
    assert "Status boot: BELUM TERBUKTI" not in n
    # Uraian ophub sama lengkapnya: karakter, beda dengan Flippy,
    # versi persis, status boot terbukti, rencana kernel berbeda.
    assert "## Kernel build ini: ophub cabang 6.12.y" in n
    assert "Karakter ophub:" in n and "Beda dengan Flippy:" in n
    assert "Versi kernel persis pada image: 6.12.123" in n
    assert "Status boot: TERBUKTI boot di HG680P asli" in n
    assert "Rencana kernel berbeda:" in n

    # Cabang baru 6.18 ophub: notes jujur belum terbukti boot, microSD dulu.
    n = notes("sumber_kernel=ophub wifi_internal=true", kernel="6.18.y")
    assert "kernel ophub 6.18.y" in n
    assert "belum terbukti boot di HG680P asli" in n and "microSD" in n
    assert "## Kernel build ini: ophub cabang 6.18.y" in n
    assert "cabang paling baru" in n
    assert "Status boot: BELUM TERBUKTI" in n

    # Cabang lama Flippy: karakter legacy ikut terurai.
    n = notes("sumber_kernel=flippy wifi_internal=true", kernel="5.4.y")
    assert "## Kernel build ini: Flippy cabang 5.4.y" in n
    assert "legacy" in n and "Status boot: BELUM TERBUKTI" in n

    # Tanpa pilihan sumber_kernel: bawaan ophub, perilaku lama utuh.
    n = notes("wifi_internal=true")
    assert "sumber kernel: ophub" in n

    readme = (ROOT / "README.md").read_text()
    assert "sumber_kernel" in readme and "Flippy" in readme
    for cabang in cek.CABANG:
        assert cabang in readme, cabang
    print("test-kernel: semua lulus")


if __name__ == "__main__":
    main()
