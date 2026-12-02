# Sourced by backend-local.sh and backend-tiered.sh, not run directly. Needs proc.sh,
# surya-chunked.sh, WORK and DOC_OCR_DIR. Sourced rather than run as a child script because the
# tiered backend already holds the WORK lock, which a second script would refuse to share.
#
# MinerU backend enum confirmed against a real `mineru --help` on this machine (2026-08-23):
#   pipeline | vlm-engine | hybrid-engine | vlm-http-client | hybrid-http-client
# (CLI default is hybrid-engine.) MINERU_BACKEND defaults to "pipeline": the hybrid/vlm engines are
# VLM-backed and unconfirmed on laptop-class hardware, whereas "pipeline" was confirmed end-to-end
# on Apple Silicon (MPS, no dedicated GPU) -- see references/backends.md.
#
# Output directory layout confirmed by that same real run:
#   <OUT>/<stem>/<method>/<stem>_middle.json  (+ _content_list.json, _model.json, .md, ...)
# <method> comes from -m/--method (default "auto"), independent of -b/--backend, so callers glob for
# it rather than hardcoding "auto".

RENDERTXT="${RENDERTXT:-$DOC_OCR_DIR/render-txt.py}"
MERGE="$DOC_OCR_DIR/merge-canonical.py"
TIERED="$DOC_OCR_DIR/tiered.py"
MINERU_BACKEND="${MINERU_BACKEND:-pipeline}"
SURYA_ENV="${SURYA_ENV:-surya}"
MINERU_ENV="${MINERU_ENV:-mineru}"

find_conda() {
  if [ -n "${CONDA:-}" ]; then
    echo "$CONDA"
    return
  fi
  if [ -n "${CONDA_EXE:-}" ] && [ -x "$CONDA_EXE" ]; then
    echo "$CONDA_EXE"
    return
  fi
  local c
  c="$(command -v conda 2>/dev/null)"
  if [ -n "$c" ]; then
    echo "$c"
    return
  fi
  for c in "$HOME/miniforge3/condabin/conda" "$HOME/miniconda3/condabin/conda" \
           "$HOME/anaconda3/condabin/conda" "$HOME/mambaforge/condabin/conda" \
           /opt/homebrew/Caskroom/miniforge/base/condabin/conda /opt/conda/condabin/conda; do
    [ -x "$c" ] && { echo "$c"; return; }
  done
}

# --no-capture-output: by default `conda run` holds the child's output until it exits, so a run the
# watchdog stops (or one that hangs) leaves an empty log with no clue where it got to.

# Sets SURYA_RUN (empty when surya_ocr is on PATH). Returns 1, with the reason on stderr, if Surya
# can't be found.
resolve_surya_run() {
  SURYA_RUN=()
  command -v surya_ocr >/dev/null 2>&1 && return 0
  local conda_bin
  conda_bin="$(find_conda)"
  if [ -z "$conda_bin" ]; then
    echo "[OCR] FAIL setup: surya_ocr not on PATH and no conda found." >&2
    echo "[OCR]   Activate the surya env, or set CONDA=/path/to/conda (env: \$SURYA_ENV, default 'surya')." >&2
    return 1
  fi
  SURYA_RUN=("$conda_bin" run --no-capture-output -n "$SURYA_ENV")
}

# Sets MINERU_RUN the same way. Returns 1 with the install hint on stderr if MinerU can't be found.
resolve_mineru_run() {
  MINERU_RUN=()
  command -v mineru >/dev/null 2>&1 && return 0
  local conda_bin
  conda_bin="$(find_conda)"
  if [ -z "$conda_bin" ]; then
    echo "[OCR] FAIL setup: mineru not on PATH and no conda found." >&2
    echo "[OCR]   Install it (e.g. \`conda create -n mineru python=3.12 && conda run -n mineru pip install 'mineru[core]'\`)," >&2
    echo "[OCR]   or set CONDA=/path/to/conda (env: \$MINERU_ENV, default 'mineru'), or re-run with OCR_BACKEND=surya-only." >&2
    return 1
  fi
  MINERU_RUN=("$conda_bin" run --no-capture-output -n "$MINERU_ENV")
}

# Usage: mineru_watched <pdf> <out_dir> <log> <stem>. MinerU under the watchdog. Prints one FAIL
# line on stderr and returns non-zero when it doesn't finish; callers carry on without the reader.
mineru_watched() {
  local pdf="$1" out="$2" log="$3" stem="$4" pages rc cause
  ensure_machine_profile
  mkdir -p "$(dirname "$log")"
  # The processing window bounds MinerU's memory at any document length (about 2.7 GB at 4 on a
  # 16 GB Mac); its default of 64 pages was killed under memory pressure at 10 pages.
  pages="$(python3 "$PAGECOUNT" "$pdf" 2>/dev/null)"
  machine_plan "${pages:-0}" 0
  RUN_CHILD_TIMEOUT="$P_mineru_timeout" RUN_CHILD_MAX_MEM_MB="$P_mineru_max_mem_mb" \
    RUN_CHILD_LABEL="mineru $stem" \
    run_child env MINERU_PROCESSING_WINDOW_SIZE="$P_mineru_window" \
      MINERU_FORMULA_ENABLE="${MINERU_FORMULA_ENABLE:-false}" \
      ${MINERU_RUN[@]+"${MINERU_RUN[@]}"} mineru -p "$pdf" -o "$out" \
      -b "$MINERU_BACKEND" >"$log" 2>&1
  rc=$?
  if [ "$rc" -ne 0 ]; then
    cause="exit $rc"
    [ "$rc" -eq 124 ] && cause=timeout
    [ "$rc" -eq 125 ] && cause=memory
    echo "[OCR] FAIL $stem: mineru (reader, $cause) -- continuing with Surya geometry only, see $log" >&2
  fi
  return "$rc"
}

# A results.json that some pages of came from tesseract or a text layer (a tiered run) is not a
# Surya witness for the whole document. Moved aside, so the caller's Surya run replaces it.
# Usage: surya_results_guard <results_json>
surya_results_guard() {
  local results_json="$1"
  [ -s "$results_json" ] || return 0
  python3 "$TIERED" is-surya "$results_json" && return 0
  mv -f "$results_json" "$results_json.tiered"
  echo "[OCR] note: $(basename "$(dirname "$results_json")"): earlier results.json was a tiered run (not all Surya); kept as results.json.tiered and re-reading with Surya" >&2
}

# Usage: local_ocr_doc <pdf> <stem>. Surya over every page, MinerU over every page as the reader,
# merge (canonical backend "local") and render to $OUT_TXT/<stem>.txt. MINERU_AVAILABLE=0 skips
# MinerU. Prints FAIL lines; returns 1 on failure. The caller prints the done line.
local_ocr_doc() {
  local pdf="$1" stem="$2"
  local out_file="$OUT_TXT/$stem.txt" canonical_json="$WORK/canonical/$stem.json"
  local results_json="$WORK/results/$stem/results.json"
  mkdir -p "$WORK/results" "$WORK/canonical" "$WORK/mineru" "$WORK/logs"

  surya_results_guard "$results_json"
  if [ ! -s "$results_json" ]; then
    surya_chunked "$pdf" "$stem" "$results_json" "$WORK/logs/$stem.surya.log" || return 1
  fi
  if [ ! -s "$results_json" ]; then
    echo "[OCR] FAIL $stem: surya_ocr produced no results.json"
    return 1
  fi

  local mineru_out="$WORK/mineru/$stem" reader_args=() mineru_json=""
  # A tiered run's remapped MinerU output lives in tiered/; it covers only some pages.
  rm -rf "$mineru_out/tiered"
  if [ "${MINERU_AVAILABLE:-1}" = 1 ]; then
    mineru_watched "$pdf" "$mineru_out" "$WORK/logs/$stem.mineru.log" "$stem"
    mineru_json="$(find "$mineru_out" -name "${stem}_middle.json" -print -quit 2>/dev/null)"
  fi
  [ -n "$mineru_json" ] && reader_args=(--reader "mineru=$mineru_json")
  LOCAL_DOC_MINERU=0
  [ -n "$mineru_json" ] && LOCAL_DOC_MINERU=1

  if ! run_child python3 "$MERGE" "$results_json" "$canonical_json" --stem "$stem" --backend local \
      ${reader_args[@]+"${reader_args[@]}"}; then
    echo "[OCR] FAIL $stem: merge-canonical"
    return 1
  fi
  if ! run_child python3 "$RENDERTXT" "$results_json" "$out_file" "$canonical_json" >/dev/null 2>&1; then
    echo "[OCR] FAIL $stem: render-txt"
    return 1
  fi
  return 0
}

# Usage: canonical_backend <canonical_json>. Prints the backend a finished canonical was merged
# with; prints nothing (and returns 1) when the file is missing or unreadable.
canonical_backend() {
  python3 -c "import json,sys; print(json.load(open(sys.argv[1])).get('backend') or '')" "$1" 2>/dev/null
}
