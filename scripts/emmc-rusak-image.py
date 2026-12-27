#!/usr/bin/env python3
"""Varian eMMC rusak/bootloop: tambah baris ke uEnv.txt partisi
boot agar u-boot boot hanya dari microSD, abaikan eMMC."""
import gzip, struct, sys

def main():
    for path in sys.argv[1:]:
        data = bytearray(gzip.open(path, 'rb').read())
        parts = []
        for i in range(4):
            e = data[446 + i*16:446 + (i+1)*16]
            start, sectors = struct.unpack_from('<II', e, 8)
            if sectors: parts.append(start*512)
        off = parts[0]
        bps = struct.unpack_from('<H', data, off+11)[0]
        spc = data[off+13]
        reserved = struct.unpack_from('<H', data, off+14)[0]
        nfats = data[off+16]
        fatsz = struct.unpack_from('<I', data, off+36)[0]
        root_cluster = struct.unpack_from('<I', data, off+44)[0]
        fat_off = off + reserved*bps
        data_off = off + (reserved + nfats*fatsz)*bps
        def chain(start):
            out, c = [], start
            while 2 <= c < 0x0FFFFFF8:
                out.append(c)
                c = struct.unpack_from('<I', data, fat_off + c*4)[0] & 0x0FFFFFFF
            return out
        def coff(c): return data_off + (c-2)*spc*bps
        entry_off = None; lfn = ''
        for c in chain(root_cluster):
            for i in range(0, spc*bps, 32):
                eoff = coff(c) + i
                e = data[eoff:eoff+32]
                if e[0] == 0: break
                if e[0] == 0xE5: lfn=''; continue
                if e[11] == 0x0F:
                    part = e[1:11]+e[14:26]+e[28:32]
                    lfn = part.decode('utf-16-le','ignore').split('\x00')[0] + lfn
                    continue
                name = (lfn or e[0:8].decode('ascii','ignore').strip() + '.' + e[8:11].decode('ascii','ignore').strip()).lower()
                lfn = ''
                if name == 'uenv.txt':
                    entry_off = eoff
        if entry_off is None: sys.exit('uEnv.txt tidak ditemukan')
        e = data[entry_off:entry_off+32]
        cluster = (struct.unpack_from('<H', e, 20)[0] << 16) | struct.unpack_from('<H', e, 26)[0]
        size = struct.unpack_from('<I', e, 28)[0]
        clusters = chain(cluster)
        capacity = len(clusters)*spc*bps
        isi = b''.join(data[coff(c):coff(c)+spc*bps] for c in clusters)[:size]
        tambah = (b'\n# DzaWrt eMMC rusak: boot hanya dari microSD\n'
                  b'bootcmd=mmc dev 1; run distro_bootcmd\n')
        if b'DzaWrt eMMC rusak' in isi:
            print(f'{path}: sudah varian eMMC rusak'); continue
        baru = isi.rstrip(b'\n') + tambah
        if len(baru) > capacity: sys.exit('uEnv.txt tidak muat ditambah')
        pos = 0
        for c in clusters:
            chunk = baru[pos:pos+spc*bps].ljust(spc*bps, b'\x00')
            data[coff(c):coff(c)+spc*bps] = chunk
            pos += spc*bps
        struct.pack_into('<I', data, entry_off+28, len(baru))
        with gzip.open(path, 'wb', compresslevel=6) as f: f.write(data)
        print(f'{path}: uEnv eMMC-rusak ditanam ({len(baru)} byte)')
if __name__ == '__main__': main()
