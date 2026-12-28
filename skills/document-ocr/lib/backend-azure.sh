#!/usr/bin/env bash
# Azure OCR_BACKEND: the PDF's own text layer where it is good, Azure Document Intelligence for the
# rest. No model runs on this machine. azure-backend.py does the work and holds the spending rule.
#
# Usage: backend-azure.sh <IN_DIR_OR_PDF> <OUT_TXT> <WORK>
# Exits 4, with nothing submitted, when the batch needs more pages than OCR_AZURE_MAX_PAGES allows.

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=proc.sh
. "$SCRIPT_DIR/proc.sh"
# shellcheck source=lock.sh
. "$SCRIPT_DIR/lock.sh"

IN="${1:?Usage: backend-azure.sh <IN_DIR_OR_PDF> <OUT_TXT> <WORK>}"
OUT_TXT="${2:?Usage: backend-azure.sh <IN_DIR_OR_PDF> <OUT_TXT> <WORK>}"
WORK="${3:?Usage: backend-azure.sh <IN_DIR_OR_PDF> <OUT_TXT> <WORK>}"

mkdir -p "$OUT_TXT" "$WORK/results" "$WORK/canonical" "$WORK/azure" "$WORK/logs"
trap release_work_lock EXIT
acquire_work_lock "$WORK"

run_child python3 "$(dirname "$SCRIPT_DIR")/azure-backend.py" "$IN" "$OUT_TXT" "$WORK"
