#!/usr/bin/env bash
# Kumpulkan image hasil packaging ophub ke dist/ + SHA256 + notes.
# Action ophub menulis output di luar workspace (openwrt/out di folder
# action) dan mengumumkannya lewat env PACKAGED_OUTPUTPATH.
set -euo pipefail

version="${1:-}"
kernel="${2:-}"
partition_mib="${3:-}"

mkdir -p dist
rm -f dist/*.img.gz dist/SHA256SUMS.txt dist/notes.md

candidates=()
[ -n "${PACKAGED_OUTPUTPATH:-}" ] && candidates+=("$PACKAGED_OUTPUTPATH")
candidates+=("openwrt/out" ".")

found=0
for dir in "${candidates[@]}"; do
    [ -d "$dir" ] || continue
    while IFS= read -r -d '' f; do
        cp -v "$f" dist/
        found=$((found + 1))
    done < <(find "$dir" -maxdepth 2 -type f -name '*.img.gz' \
        -not -path './dist/*' -print0 2>/dev/null)
    [ "$found" -gt 0 ] && break
done

if [ "$found" -eq 0 ]; then
    echo "ERROR: tidak ada *.img.gz ditemukan." >&2
    echo "PACKAGED_OUTPUTPATH=${PACKAGED_OUTPUTPATH:-<kosong>}" >&2
    for dir in "${candidates[@]}"; do
        echo "--- isi $dir ---" >&2
        ls -lh "$dir" >&2 2>/dev/null || echo "(tidak ada)" >&2
    done
    exit 1
fi

ls -lh dist
for f in dist/*.img.gz; do gzip -t "$f"; done
(cd dist && sha256sum *.img.gz > SHA256SUMS.txt)
printf 'Image HG680P OpenWrt %s, kernel %s, partisi %s MiB.\n\nLogin LuCI pertama: http://192.168.1.1 — user `root`, password `root`.\nWAJIB ganti password root segera setelah login pertama, sebelum perangkat dipakai.\n\nUji hardware tetap wajib.\n' \
    "$version" "$kernel" "$partition_mib" > dist/notes.md
echo "OK: $found image terkumpul di dist/"
