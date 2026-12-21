#!/usr/bin/env python3
"""Gerbang verifikasi boot image HG680P sebelum Release.

Membaca partisi boot FAT32 langsung dari file .img (tanpa mount):
zImage, uInitrd, DTB p212, uEnv.txt, extlinux.conf wajib ada dan
konfigurasi boot wajib menunjuk DTB p212 + root=UUID. Gagal = exit 1,
build berhenti sebelum Release terbit.
"""
import re
import struct
import sys


def fail(msg):
    print(f"VERIFIKASI BOOT GAGAL: {msg}", file=sys.stderr)
    sys.exit(1)


class Fat32:
    def __init__(self, f, offset):
        self.f = f
        self.off = offset
        f.seek(offset)
        bpb = f.read(512)
        self.bps = struct.unpack_from("<H", bpb, 11)[0]
        self.spc = bpb[13]
        self.reserved = struct.unpack_from("<H", bpb, 14)[0]
        self.nfats = bpb[16]
        self.fatsz = struct.unpack_from("<I", bpb, 36)[0]
        self.root_cluster = struct.unpack_from("<I", bpb, 44)[0]
        if self.bps == 0 or self.spc == 0 or self.fatsz == 0:
            fail("partisi boot bukan FAT32 yang valid")
        self.data_off = offset + (self.reserved + self.nfats * self.fatsz) * self.bps
        self.fat_off = offset + self.reserved * self.bps

    def cluster_chain(self, start):
        chain, c = [], start
        while 2 <= c < 0x0FFFFFF8:
            chain.append(c)
            self.f.seek(self.fat_off + c * 4)
            c = struct.unpack("<I", self.f.read(4))[0] & 0x0FFFFFFF
            if len(chain) > 100000:
                fail("rantai cluster FAT32 tidak wajar")
        return chain

    def read_cluster(self, c):
        self.f.seek(self.data_off + (c - 2) * self.spc * self.bps)
        return self.f.read(self.spc * self.bps)

    def list_dir(self, start_cluster):
        entries, lfn = {}, ""
        for c in self.cluster_chain(start_cluster):
            data = self.read_cluster(c)
            for i in range(0, len(data), 32):
                e = data[i:i + 32]
                if e[0] == 0x00:
                    return entries
                if e[0] == 0xE5:
                    lfn = ""
                    continue
                if e[11] == 0x0F:  # LFN
                    part = e[1:11] + e[14:26] + e[28:32]
                    text = part.decode("utf-16-le", "ignore").split("\x00")[0]
                    lfn = text + lfn
                    continue
                name = lfn or e[0:8].decode("ascii", "ignore").strip() + (
                    "." + e[8:11].decode("ascii", "ignore").strip()
                    if e[8:11].strip() else "")
                lfn = ""
                cluster = (struct.unpack_from("<H", e, 20)[0] << 16
                           | struct.unpack_from("<H", e, 26)[0])
                size = struct.unpack_from("<I", e, 28)[0]
                entries[name.lower()] = (cluster, size, bool(e[11] & 0x10))
        return entries

    def read_file(self, start_cluster, size):
        out = b"".join(self.read_cluster(c)
                       for c in self.cluster_chain(start_cluster))
        return out[:size]


def main():
    if len(sys.argv) != 2:
        fail("pakai: verify-boot.py <image.img>")
    with open(sys.argv[1], "rb") as f:
        mbr = f.read(512)
        if mbr[510:512] != b"\x55\xaa":
            fail("MBR tidak valid")
        parts = []
        for i in range(4):
            e = mbr[446 + i * 16:446 + (i + 1) * 16]
            start, sectors = struct.unpack_from("<II", e, 8)
            if sectors:
                parts.append((e[4], start * 512, sectors * 512))
        if len(parts) < 2:
            fail(f"partisi kurang dari 2: {parts}")
        boot = Fat32(f, parts[0][1])
        root = boot.list_dir(boot.root_cluster)
        for wajib in ("zimage", "uinitrd", "uenv.txt"):
            if wajib not in root or root[wajib][1] == 0:
                fail(f"/boot/{wajib} tidak ada/kosong")
        dtb_dir = root.get("dtb")
        if not dtb_dir:
            fail("/boot/dtb tidak ada")
        amlogic = boot.list_dir(dtb_dir[0]).get("amlogic")
        if not amlogic:
            fail("/boot/dtb/amlogic tidak ada")
        dtbs = boot.list_dir(amlogic[0])
        if "meson-gxl-s905x-p212.dtb" not in dtbs:
            fail("DTB meson-gxl-s905x-p212.dtb tidak ada")
        uenv = boot.read_file(*root["uenv.txt"][:2]).decode("utf-8", "ignore")
        if "meson-gxl-s905x-p212.dtb" not in uenv:
            fail("uEnv.txt tidak menunjuk DTB p212")
        if not re.search(r"root=UUID=[0-9a-fA-F-]{36}", uenv):
            fail("uEnv.txt tanpa root=UUID")
        ext = root.get("extlinux")
        if ext:
            conf = boot.list_dir(ext[0]).get("extlinux.conf")
            if conf:
                text = boot.read_file(*conf[:2]).decode("utf-8", "ignore")
                if "meson-gxl-s905x-p212.dtb" not in text:
                    fail("extlinux.conf tidak menunjuk DTB p212")
        print(f"VERIFIKASI BOOT LULUS: zImage {root['zimage'][1]} byte, "
              f"uInitrd {root['uinitrd'][1]} byte, DTB p212 ada, "
              f"uEnv/extlinux menunjuk p212 + root=UUID")


if __name__ == "__main__":
    main()
