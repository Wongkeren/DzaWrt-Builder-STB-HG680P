#!/usr/bin/env bash
set -euo pipefail
# Cara pakai: publish-latest.sh <tag> <title> <notes-file> <artifact-prefix> <asset...>
TAG="$1"; TITLE="$2"; NOTES="$3"; PREFIX="$4"; shift 4
[ "$#" -gt 0 ] || { echo "Tidak ada asset"; exit 1; }
# Ganti release latest yang sama: lama terhapus, terbaru saja yang tinggal.
gh release delete "$TAG" --yes --cleanup-tag >/dev/null 2>&1 || true
gh release create "$TAG" "$@" --title "$TITLE" --notes-file "$NOTES" --latest=false
# Bersihkan artifact lama berawalan sama, sisakan run sekarang.
if [ -n "${GITHUB_RUN_ID:-}" ]; then
  gh api "repos/${GITHUB_REPOSITORY}/actions/artifacts?per_page=100" \
    --jq ".artifacts[] | select(.name | startswith(\"${PREFIX}\")) | select(.workflow_run.id != ${GITHUB_RUN_ID}) | .id" |
  while read -r id; do
    [ -n "$id" ] && gh api -X DELETE "repos/${GITHUB_REPOSITORY}/actions/artifacts/$id" >/dev/null 2>&1 || true
  done
fi
