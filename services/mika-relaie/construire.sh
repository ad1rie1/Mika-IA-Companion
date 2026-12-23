#!/usr/bin/env bash
# Construit mika-relaie : un seul fichier par système, sans rien à installer à côté. Dans dist/.
set -euo pipefail
cd "$(dirname "$0")"
version="${1:-$(git log -1 --format=%cd --date=format:%Y.%m.%d -- . 2>/dev/null || true)}"
version="${version:-dev}"
mkdir -p dist
for target in linux/amd64 linux/arm64 linux/arm windows/amd64 darwin/arm64 darwin/amd64; do
  os="${target%/*}" arch="${target#*/}" end=""
  [ "$os" = windows ] && end=".exe"
  out="dist/mika-relaie-$os-$arch$end"
  CGO_ENABLED=0 GOOS="$os" GOARCH="$arch" GOARM=7 go build -trimpath -ldflags "-s -w -X main.version=$version" -o "$out" .
  echo "$out ($(du -h "$out" | cut -f1))"
done
(cd dist && sha256sum mika-relaie-* > SHA256SUMS)
