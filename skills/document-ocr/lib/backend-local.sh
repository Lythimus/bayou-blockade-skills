#!/usr/bin/env bash
# Local OCR_BACKEND: Surya geometry + MinerU reader, both run on this machine. Same
# grid-plus-reader shape as the remote tier, with one reader (m=1) instead of two.
#
# Usage: backend-local.sh <IN_DIR_OR_PDF> <OUT_TXT> <WORK>
# Emits the same [OCR] skip|done|FAIL|ALL DONE vocabulary as ocr-pipeline.sh's own loop.
# The per-document work (Surya, MinerU, merge, render) is local_ocr_doc in local-doc.sh, which the
# tiered backend shares for the documents it reads in full.

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DOC_OCR_DIR="$(dirname "$SCRIPT_DIR")"
DETECT_TABLES="$DOC_OCR_DIR/detect-table-pages.py"
DETECT_MAPS="$DOC_OCR_DIR/detect-map-pages.py"
# shellcheck source=proc.sh
. "$SCRIPT_DIR/proc.sh"
# shellcheck source=lock.sh
. "$SCRIPT_DIR/lock.sh"
# shellcheck source=surya-chunked.sh
. "$SCRIPT_DIR/surya-chunked.sh"
# shellcheck source=local-doc.sh
. "$SCRIPT_DIR/local-doc.sh"

IN="${1:?Usage: backend-local.sh <IN_DIR_OR_PDF> <OUT_TXT> <WORK>}"
OUT_TXT="${2:?Usage: backend-local.sh <IN_DIR_OR_PDF> <OUT_TXT> <WORK>}"
WORK="${3:?Usage: backend-local.sh <IN_DIR_OR_PDF> <OUT_TXT> <WORK>}"

resolve_surya_run || exit 1
resolve_mineru_run || exit 1

mkdir -p "$OUT_TXT" "$WORK/results" "$WORK/canonical" "$WORK/mineru" "$WORK/logs"

FILELIST=""
cleanup() {
  [ -n "$FILELIST" ] && rm -f "$FILELIST"
  release_work_lock
}
trap cleanup EXIT
acquire_work_lock "$WORK"

# --- Work list -----------------------------------------------------------------------------
FILELIST="$(mktemp)"
if [ -f "$IN" ]; then
  printf '%s\0' "$IN" >"$FILELIST"
else
  find "$IN" -type f -iname '*.pdf' -print0 >"$FILELIST"
fi

TOTAL=$(tr -cd '\0' <"$FILELIST" | wc -c | tr -d ' ')
if [ "$TOTAL" -eq 0 ]; then
  echo "[OCR] no PDFs found under $IN"
  exit 0
fi

i=0
while IFS= read -r -d '' pdf; do
  i=$((i + 1))
  stem="$(basename "$pdf")"
  stem="${stem%.[Pp][Dd][Ff]}"

  if [ -s "$OUT_TXT/$stem.txt" ] && [ -n "$(canonical_backend "$WORK/canonical/$stem.json")" ]; then
    echo "[OCR] skip $stem"
    continue
  fi

  local_ocr_doc "$pdf" "$stem" || continue

  echo "[OCR] done $stem ($i/$TOTAL)"
  python3 "$DETECT_TABLES" "$WORK" --stem "$stem" || true
  # Runs after the table detector: it reads $WORK/tables/<stem>.json to tell table pages from maps.
  python3 "$DETECT_MAPS" "$WORK" --stem "$stem" || true
done <"$FILELIST"

echo "[OCR] ALL DONE ($TOTAL files) -> $OUT_TXT"
