#!/usr/bin/env bash
set -euo pipefail
# Cara pakai: publish-latest.sh <base-tag> <title> <notes-file> <artifact-prefix> <asset...>
# Tiap run menerbitkan Release baru bertag unik (tanggal WIB + run id).
# Release lama tidak pernah dihapus/ditimpa; penghapusan hanya manual pemilik repo.
# Badan catatan diterbitkan apa adanya, tanpa link download tambahan.
BASE="${1#latest-}"; TITLE="$2"; NOTES="$3"; shift 4
[ "$#" -gt 0 ] || { echo "Tidak ada asset"; exit 1; }
stamp="$(TZ=Asia/Jakarta date +%Y%m%d-%H%M%S)"
suffix="$stamp"
if [ -n "${GITHUB_RUN_ID:-}" ]; then
  suffix="$suffix-run${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT:-1}"
fi
TAG="$BASE-$suffix"
n=2
while gh release view "$TAG" >/dev/null 2>&1; do
  TAG="$BASE-$suffix-$n"; n=$((n + 1))
done
gh release create "$TAG" "$@" --title "$TITLE ($stamp WIB)" \
  --notes-file "$NOTES" --latest=false
echo "Release baru terbit: $TAG"
echo "Release lama tetap tersimpan, tidak dihapus."
