#!/usr/bin/env python3
"""Uji format catatan Release HG680P, tanpa jaringan.

Format wajib: langsung What's new (judul Release workflow sudah
menyebut perangkat/versi/kernel/WIFI On-Off, catatan tidak
mengulang H1 yang sama), Pembaruan (Indonesia, isi sama),
pilihan centang persis,
SHA256SUMS. Tanpa bagian kelemahan/kelebihan/belum teruji, tanpa
link download di badan catatan, tanpa baris berulang.
"""
import gzip, os, pathlib, re, subprocess, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
FORBIDDEN = re.compile(
    r"kelemahan|weakness|kelebihan|belum teruji|belum terbukti|"
    r"untested|peringatan|warning|download\s*:|https?://|"
    r"github\.com/\S+/releases", re.I)


def notes(version, kernel, partition, pilihan, extra_env=None):
    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td)
        img = td / "openwrt_amlogic_s905x_k6.12.123.img.gz"
        with gzip.open(img, "wb") as f:
            f.write(b"DzaWrt")
        env = {**os.environ, "PACKAGED_OUTPUTPATH": str(td),
               "DZA_SKIP_VERIFY_BOOT": "1", "DZA_SKIP_8189": "1",
               **(extra_env or {})}
        proc = subprocess.run(
            ["bash", str(ROOT / "scripts/collect-image.sh"),
             version, kernel, partition, pilihan],
            capture_output=True, text=True, cwd=td, env=env)
        assert proc.returncode == 0, proc.stderr
        text = (td / "dist/notes.md").read_text()
        sums = (td / "dist/SHA256SUMS.txt").read_text().strip()
        return text, sums


def check(text, sums, title):
    lines = text.splitlines()
    # No duplicate H1: notes start directly with What's new; the
    # workflow release title already carries `title` (without #).
    assert lines[0] == "## What's new", lines[0]
    assert title not in text, title
    order = [text.index(h) for h in
             ("## What's new", "## Pembaruan", "## What's Changed",
              "## Bug & Fix", "## Pilihan centang", "## SHA256SUMS")]
    assert order == sorted(order), order
    tanpa_link_jarvis = text.replace(
        "https://github.com/Wongkeren/DzaWrt-Build-Android-Universal/releases", "")
    assert not FORBIDDEN.search(tanpa_link_jarvis), FORBIDDEN.search(tanpa_link_jarvis).group(0)
    nonempty = [line for line in lines if line.strip()]
    assert len(nonempty) == len(set(nonempty)), [
        line for line in nonempty if nonempty.count(line) > 1]
    # What's new dan Pembaruan memuat jumlah update yang sama.
    en = text.split("## What's new")[1].split("## Pembaruan")[0]
    idn = text.split("## Pembaruan")[1].split("## What's Changed")[0]
    assert en.count("\n- ") == idn.count("\n- ") >= 3
    assert "## First boot" in text and "## Boot pertama" in text
    # SHA256SUMS di badan catatan sama persis dengan file checksum.
    assert f"    {sums}" in text


def main():
    # Bawaan ophub.
    text, sums = notes(
        "25.12.7", "6.12.y", "1536",
        "sumber_kernel=ophub wifi_internal=true nikki=false "
        "openclash=false tomato=false adguard=false panel_dzawrt=true "
        "jarviswrt=false optimasi_starlink=false tinyfilemanager=true "
        "alat_tambahan=true manajer_modem=wwand")
    check(text, sums,
          "# DzaWrt HG680P-OpenWrt 25.12.7-ophub kernel 6.12.123 - WIFI On")
    # Nama asset image ikut wifi-on saat dicentang.
    assert "-wifi-on-" in sums, sums
    assert "-wifi-off-" not in sums, sums
    for line in ("- [x] WiFi internal (`wifi_internal=true`)",
                 "- [ ] Nikki (`nikki=false`)",
                 "- [x] Panel DzaWrt (`panel_dzawrt=true`)",
                 "- [ ] JarvisWrt (`jarviswrt=false`)",
                 "- Sumber kernel: `sumber_kernel=ophub`",
                 "- Cabang kernel: `kernel=6.12.y`",
                 "- Partisi rootfs: `partition_mib=1536`",
                 "- Manajer modem: `manajer_modem=wwand`"):
        assert line in text, line

    # Flippy, semua aplikasi menyala.
    text, sums = notes(
        "25.12.7", "6.12.y", "2048",
        "sumber_kernel=flippy wifi_internal=true dzatunnel=true nikki=true "
        "openclash=true tomato=true adguard=true panel_dzawrt=true "
        "jarviswrt=true optimasi_starlink=true tinyfilemanager=true "
        "alat_tambahan=true manajer_modem=modemmanager")
    check(text, sums,
          "# DzaWrt HG680P-OpenWrt 25.12.7-Flippy kernel 6.12.123 - WIFI On")
    assert text.count("- [x]") == 11
    assert "- [ ]" not in text
    assert "DzaTunnel, Nikki, OpenClash, Tomato Tunnel, AdGuard Home" in text

    # Cabang 24: pilihan wwand efektif ModemManager, semua mati.
    text, sums = notes(
        "24.10.8", "6.12.y", "1024",
        "sumber_kernel=ophub wifi_internal=false nikki=false "
        "openclash=false tomato=false adguard=false panel_dzawrt=false "
        "jarviswrt=false optimasi_starlink=false tinyfilemanager=false "
        "alat_tambahan=false manajer_modem=wwand")
    check(text, sums,
          "# DzaWrt HG680P-OpenWrt 24.10.8-ophub kernel 6.12.123 - WIFI Off")
    # Nama asset image ikut wifi-off saat tidak dicentang.
    assert "-wifi-off-" in sums, sums
    assert "-wifi-on-" not in sums, sums
    assert text.count("- [ ]") == 11
    assert "- [x]" not in text
    assert ("- Manajer modem: `manajer_modem=wwand`; "
            "efektif: `modemmanager`") in text
    assert "modemdata" not in text

    # DzaTunnel dicentang: versi DzaTunnel + mihomo-meta disebut.
    text, sums = notes(
        "25.12.7", "6.12.y", "1536",
        "sumber_kernel=flippy wifi_internal=true dzatunnel=true "
        "nikki=false openclash=false tomato=false adguard=false "
        "panel_dzawrt=true jarviswrt=false optimasi_starlink=false "
        "tinyfilemanager=true alat_tambahan=true "
        "manajer_modem=modemmanager",
        {"DZATUNNEL_VERSION": "1.56.0-r1",
         "MIHOMO_META_VERSION": "1.19.36-r1"})
    check(text, sums,
          "# DzaWrt HG680P-OpenWrt 25.12.7-Flippy kernel 6.12.123 - WIFI On")
    assert "DzaTunnel 1.56.0-r1, mihomo-meta 1.19.36-r1" in text, text
    assert "- [x] DzaTunnel (`dzatunnel=true`)" in text, text
    assert "## What's Changed" in text and "## Bug & Fix" in text

    # Penerbit Release tidak menyisipkan link ke badan catatan.
    # Judul + tag Release menyebut WIFI On/Off sesuai centang.
    for salinan in (".github/workflows/builder-hg680p.yml",):
        wf = (ROOT / salinan).read_text()
        assert "wifi_label='WIFI On'" in wf, salinan
        assert "wifi_label='WIFI Off'" in wf, salinan
        assert "wifi_tag='wifi-on'" in wf, salinan
        assert "wifi_tag='wifi-off'" in wf, salinan
        assert '$wifi_label - $manajer"' in wf, salinan
        assert '-$wifi_tag-$manajer"' in wf, salinan
        # Judul Release workflow format persis, versi kernel dari
        # nama file image; catatan tidak mengulang judul itu.
        assert ('judul="DzaWrt HG680P-OpenWrt $V-'
                '${{ inputs.sumber_kernel }} kernel $kver '
                '- $wifi_label - $manajer"') in wf, salinan
    publish = (ROOT / "scripts/publish-latest.sh").read_text()
    assert "releases/tag" not in publish
    assert '--notes-file "$NOTES"' in publish
    print("test-release-notes: semua lulus")


if __name__ == "__main__":
    main()
