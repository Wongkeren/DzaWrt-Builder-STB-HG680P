#!/usr/bin/env python3
"""Uji sandbox pilihan sumber kernel ophub/Flippy, tanpa jaringan.

Membuktikan: pilih_asset memilih versi terbaru per cabang, workflow
memuat input sumber_kernel (bawaan ophub) + pemetaan kernel_usage
flippy/stable + langkah cek-kernel, dan catatan release menyebut
sumber kernel terpilih beserta peringatan boot Flippy belum terbukti.
"""
import gzip, importlib.util, os, pathlib, subprocess, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def notes(pilihan):
    with tempfile.TemporaryDirectory() as td:
        img = pathlib.Path(td) / "openwrt_amlogic_s905x_k6.12.123.img.gz"
        with gzip.open(img, "wb") as f:
            f.write(b"DzaWrt")
        env = {**os.environ, "PACKAGED_OUTPUTPATH": td}
        proc = subprocess.run(
            ["bash", str(ROOT / "scripts/collect-image.sh"),
             "25.12.6", "6.12.y", "1536", pilihan],
            capture_output=True, text=True, cwd=td, env=env)
        assert proc.returncode == 0, proc.stderr
        return (pathlib.Path(td) / "dist/notes.md").read_text()


def main():
    cek = load("cek_kernel", ROOT / "scripts/cek-kernel.py")
    assets = [{"name": n} for n in (
        "6.12.118.tar.gz", "6.12.123.tar.gz", "6.12.99.tar.gz",
        "6.6.124.tar.gz", "6.1.163.tar.gz", "lain.txt")]
    assert cek.pilih_asset(assets, "6.12.y")["name"] == "6.12.123.tar.gz"
    assert cek.pilih_asset(assets, "6.6.y")["name"] == "6.6.124.tar.gz"
    assert cek.pilih_asset(assets, "6.1.y")["name"] == "6.1.163.tar.gz"
    assert cek.pilih_asset(assets, "5.15.y") is None
    assert cek.TAG == {"ophub": "kernel_stable", "flippy": "kernel_flippy"}

    wf = (ROOT / "workflow-siap/builder-hg680p.yml").read_text()
    for wajib in ("sumber_kernel:", "default: 'ophub'",
                  "options: ['ophub', 'flippy']",
                  "scripts/cek-kernel.py --sumber",
                  "kernel_usage: ${{ inputs.sumber_kernel == 'flippy' "
                  "&& 'flippy' || 'stable' }}",
                  "sumber_kernel=${{ inputs.sumber_kernel }}"):
        assert wajib in wf, wajib

    n = notes("sumber_kernel=flippy wifi_internal=true")
    assert "kernel flippy 6.12.y" in n
    assert "kernel_flippy" in n and "SHA256" in n
    assert "belum terbukti boot di HG680P asli" in n
    assert "microSD" in n

    n = notes("sumber_kernel=ophub wifi_internal=true")
    assert "kernel ophub 6.12.y" in n and "kernel_stable" in n
    assert "belum terbukti boot di HG680P asli" not in n

    # Tanpa pilihan sumber_kernel: bawaan ophub, perilaku lama utuh.
    n = notes("wifi_internal=true")
    assert "sumber kernel: ophub" in n

    readme = (ROOT / "README.md").read_text()
    assert "sumber_kernel" in readme and "Flippy" in readme
    print("test-kernel: semua lulus")


if __name__ == "__main__":
    main()
