#!/usr/bin/env bash
# Download the two self-hosted typefaces (both SIL Open Font License) into
# src/assets/fonts/. Variable-weight latin subsets from Fontsource via jsDelivr.
set -euo pipefail
cd "$(dirname "$0")/src/assets/fonts"
base="https://cdn.jsdelivr.net/fontsource/fonts"
curl -fsSL -o overpass-latin.woff2              "$base/overpass:vf@latest/latin-wght-normal.woff2"
curl -fsSL -o source-serif-4-latin.woff2        "$base/source-serif-4:vf@latest/latin-wght-normal.woff2"
curl -fsSL -o source-serif-4-latin-italic.woff2 "$base/source-serif-4:vf@latest/latin-wght-italic.woff2"
ls -l
