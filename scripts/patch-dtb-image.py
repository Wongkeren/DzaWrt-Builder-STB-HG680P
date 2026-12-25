#!/usr/bin/env python3
"""DTB SDIO konservatif 50MHz untuk HG680P pantat hitam.

Node mmc@70000 (SDIO WiFi RTL8189FS) di DTB p212 hasil packaging:
hapus sd-uhs-sdr50 + sd-uhs-sdr104 (sisakan sdr12/sdr25 +
cap-sd-highspeed), max-frequency 100MHz -> 50MHz. Tanpa
cap-sdio-irq (25MHz+cap-sdio-irq terbukti tidak boot,
perbaikan5). DTB 50MHz ini yang dipakai K6 terbukti hardware
2026-12-25: AP DzaWrt menyala, connect, reboot SSID kembali.

DTB dibaca dari partisi FAT boot image .img.gz, diedit biner
FDT murni python (tanpa dtc), ditulis kembali dengan mtools
(mcopy/mdel). Gerbang: parse ulang hanya node mmc@70000 yang
berubah, max-frequency 50MHz, sdr50/sdr104 absen, tanpa
cap-sdio-irq. Gagal = build berhenti, bukan image diam-diam
dengan DTB lama.
"""
import argparse, gzip, pathlib, shutil, struct, subprocess, sys, tempfile

NODE = 'mmc@70000'
HAPUS = {'sd-uhs-sdr50', 'sd-uhs-sdr104'}
MAXFREQ_BARU = 50_000_000
DTB_PATH = 'dtb/amlogic/meson-gxl-s905x-p212.dtb'


def gagal(pesan):
    sys.exit(f'ERROR patch DTB 50MHz: {pesan}')


def parse(data):
    if len(data) < 40:
        gagal('DTB terlalu kecil')
    magic, total, off_struct, off_strings, off_rsv, ver, compat, \
        cpu, size_strings, size_struct = struct.unpack('>10I', data[:40])
    if magic != 0xD00DFEED:
        gagal(f'magic DTB salah: {magic:#x}')
    strings = data[off_strings:off_strings + size_strings]
    def s(off):
        end = strings.index(b'\x00', off)
        return strings[off:end].decode()
    pos, stack, root = off_struct, [], None
    while True:
        token, = struct.unpack('>I', data[pos:pos + 4]); pos += 4
        if token == 1:
            end = data.index(b'\x00', pos)
            nama = data[pos:end].decode()
            pos = (end + 4) & ~3
            node = {'nama': nama, 'props': [], 'anak': []}
            if stack:
                stack[-1]['anak'].append(node)
            else:
                root = node
            stack.append(node)
        elif token == 2:
            stack.pop()
        elif token == 3:
            length, nameoff = struct.unpack('>II', data[pos:pos + 8])
            pos += 8
            val = data[pos:pos + length]
            pos += (length + 3) & ~3
            stack[-1]['props'].append((s(nameoff), val))
        elif token == 4:
            continue
        elif token == 9:
            break
        else:
            raise ValueError(f'token FDT {token} di {pos}')
    return root, data[off_rsv:off_struct], strings, (ver, compat, cpu)


def cari(node, nama, jalur=''):
    if node['nama'] == nama:
        return jalur + '/' + nama, node
    for a in node['anak']:
        r = cari(a, nama, jalur + '/' + node['nama'])
        if r:
            return r
    return None


def serial(root, rsv, strings, hdr):
    def soff(nama):
        i = strings.find(nama.encode() + b'\x00')
        if i < 0:
            gagal(f'nama properti {nama} tidak ada di blok strings DTB')
        return i
    out = bytearray()
    def tulis(node):
        out.extend(struct.pack('>I', 1))
        nb = node['nama'].encode() + b'\x00'
        out.extend(nb + b'\x00' * ((-len(nb)) % 4))
        for nama, val in node['props']:
            out.extend(struct.pack('>III', 3, len(val), soff(nama)))
            out.extend(val + b'\x00' * ((-len(val)) % 4))
        for a in node['anak']:
            tulis(a)
        out.extend(struct.pack('>I', 2))
    tulis(root)
    out.extend(struct.pack('>I', 9))
    ver, compat, cpu = hdr
    off_rsv = 40
    off_struct = off_rsv + len(rsv)
    off_strings = off_struct + len(out)
    total = off_strings + len(strings)
    kepala = struct.pack('>10I', 0xD00DFEED, total, off_struct,
                         off_strings, off_rsv, ver, compat, cpu,
                         len(strings), len(out))
    return kepala + rsv + bytes(out) + strings


def patch_dtb(data):
    root, rsv, strings, hdr = parse(data)
    hasil_cari = cari(root, NODE)
    if not hasil_cari:
        gagal(f'node {NODE} tidak ditemukan di DTB p212')
    jalur, node = hasil_cari
    baru = []
    for nama, val in node['props']:
        if nama in HAPUS:
            continue
        if nama == 'max-frequency':
            val = struct.pack('>I', MAXFREQ_BARU)
        baru.append((nama, val))
    node['props'] = baru
    hasil = serial(root, rsv, strings, hdr)
    # Gerbang parse ulang: hanya node mmc@70000 berubah.
    root2, _, _, _ = parse(hasil)
    _, node2 = cari(root2, NODE)
    props2 = dict(node2['props'])
    if 'sd-uhs-sdr50' in props2 or 'sd-uhs-sdr104' in props2:
        gagal('sd-uhs-sdr50/sdr104 masih ada sesudah patch DTB')
    if struct.unpack('>I', props2['max-frequency'])[0] != MAXFREQ_BARU:
        gagal('max-frequency DTB bukan 50MHz sesudah patch')
    if 'cap-sdio-irq' in props2:
        gagal('cap-sdio-irq ada di DTB; terbukti tidak boot, jangan dipakai')
    root0, _, _, _ = parse(data)
    def datar(n, j=''):
        yield j + '/' + n['nama'], n['props']
        for a in n['anak']:
            yield from datar(a, j + '/' + n['nama'])
    d0, d2 = dict(datar(root0)), dict(datar(root2))
    if d0.keys() != d2.keys():
        gagal('struktur node DTB berubah sesudah patch')
    beda = [k for k in d0 if d0[k] != d2[k]]
    if len(beda) > 1 or (beda and not beda[0].endswith(NODE)):
        gagal(f'node DTB berubah di luar {NODE}: {beda}')
    print(f'DTB {jalur}: max-frequency 50MHz, sdr50/sdr104 dihapus, '
          f'{len(data)} -> {len(hasil)} byte')
    return hasil


def offset_boot(img):
    with open(img, 'rb') as f:
        mbr = f.read(512)
    if mbr[510:512] != b'\x55\xaa':
        gagal('image tidak punya MBR valid')
    entri = mbr[446:462]
    mulai, sektor = struct.unpack('<II', entri[8:16])
    if not sektor:
        gagal('partisi boot pertama kosong')
    return mulai * 512


def patch_image(image_gz):
    for alat in ('mcopy', 'mdel'):
        if shutil.which(alat) is None:
            gagal(f'{alat} (paket mtools) tidak ditemukan di runner')
    with tempfile.TemporaryDirectory() as td:
        kerja = pathlib.Path(td)
        img = kerja / 'image.img'
        with gzip.open(image_gz, 'rb') as src, open(img, 'wb') as dst:
            shutil.copyfileobj(src, dst, 1 << 20)
        off = offset_boot(img)
        dtb_lama = kerja / 'p212.dtb'
        proc = subprocess.run(
            ['mcopy', '-i', f'{img}@@{off}', f'::{DTB_PATH}',
             str(dtb_lama)], capture_output=True, text=True)
        if proc.returncode != 0 or not dtb_lama.exists():
            gagal(f'DTB {DTB_PATH} tidak terbaca dari partisi boot: '
                  f'{(proc.stdout + proc.stderr).strip()[-300:]}')
        dtb_baru = kerja / 'p212-50mhz.dtb'
        dtb_baru.write_bytes(patch_dtb(dtb_lama.read_bytes()))
        subprocess.run(['mdel', '-i', f'{img}@@{off}', f'::{DTB_PATH}'],
                       capture_output=True)
        proc = subprocess.run(
            ['mcopy', '-i', f'{img}@@{off}', str(dtb_baru),
             f'::{DTB_PATH}'], capture_output=True, text=True)
        if proc.returncode != 0:
            gagal(f'gagal menulis DTB 50MHz ke partisi boot: '
                  f'{(proc.stdout + proc.stderr).strip()[-300:]}')
        tmp_gz = kerja / 'image-baru.img.gz'
        with open(img, 'rb') as src, gzip.open(tmp_gz, 'wb') as dst:
            shutil.copyfileobj(src, dst, 1 << 20)
        shutil.move(tmp_gz, image_gz)
    print(f'DTB 50MHz tertanam di {image_gz}')


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('images', nargs='+')
    args = ap.parse_args(argv)
    for image in args.images:
        patch_image(image)
    return 0


if __name__ == '__main__':
    sys.exit(main())
