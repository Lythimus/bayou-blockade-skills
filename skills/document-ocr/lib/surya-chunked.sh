# Sourced after proc.sh by backend-local.sh and ocr-pipeline.sh, not run directly.
# Needs WORK, DOC_OCR_DIR and the SURYA_RUN prefix array (empty when surya_ocr is on PATH).
#
# Why chunks: surya_ocr (0.6.13, checked 2026-11-24) renders every page it is given at 96 and
# 192 DPI, keeps all of them in memory, and writes results.json only when the whole run ends.
# A 261-page scan on a 16 GB Mac swap-thrashed for hours with an empty log and nothing on disk.
# Run in chunks of pages sized by machine-profile.py, memory stays bounded, progress is visible
# after each chunk, and a stopped batch resumes from the last finished chunk.
#
# Progress line, printed to stdout after each chunk (a Monitor can watch it as a heartbeat):
#   [OCR] chunk <stem> pages <a>-<b>/<n> (<secs>s)

PAGECOUNT="$DOC_OCR_DIR/pdf-page-count.py"
JOIN_CHUNKS="$DOC_OCR_DIR/join-surya-chunks.py"
MACHINE_PROFILE="$DOC_OCR_DIR/machine-profile.py"

# Interpreter that can import Surya's own packages (pypdfium2, torch).
surya_python_init() {
  SURYA_PY=()
  if [ "${#SURYA_RUN[@]}" -gt 0 ]; then
    SURYA_PY=("${SURYA_RUN[@]}" python)
    return
  fi
  local exe line
  exe="$(command -v surya_ocr 2>/dev/null)"
  line="$(head -1 "$exe" 2>/dev/null)"
  case "$line" in
    '#!'*) read -r -a SURYA_PY <<<"${line#\#!}" ;;
  esac
  [ "${#SURYA_PY[@]}" -gt 0 ] || SURYA_PY=(python3)
}

# Once per batch: measure the machine and print the [OCR] machine: line.
ensure_machine_profile() {
  [ "${MACHINE_PROFILED:-0}" = 1 ] && return
  surya_python_init
  local device="${OCR_DEVICE:-}"
  if [ -z "$device" ]; then
    device="$(RUN_CHILD_TIMEOUT=180 RUN_CHILD_LABEL="torch device probe" run_child "${SURYA_PY[@]}" -c \
      "import torch; print('cuda' if torch.cuda.is_available() else 'mps' if torch.backends.mps.is_available() else 'cpu')" \
      2>/dev/null | tail -1)"
  fi
  case "$device" in cuda | mps | cpu) ;; *) device=cpu ;; esac
  python3 "$MACHINE_PROFILE" probe --work "$WORK" --device "$device"
  MACHINE_PROFILED=1
}

# Usage: machine_plan <doc pages> <pages remaining>. Sets P_<key> for each key machine-profile.py
# prints (P_chunk_pages, P_timeout, P_stall, P_max_mem_mb, P_recognition_batch, P_mps_ratio,
# P_mineru_window, P_mineru_timeout, P_mineru_max_mem_mb).
machine_plan() {
  local k v
  while IFS='=' read -r k v; do
    case "$k" in
      chunk_pages | timeout | stall | max_mem_mb | recognition_batch | mps_ratio | mineru_window | mineru_timeout | mineru_max_mem_mb)
        eval "P_$k=\"\$v\""
        ;;
    esac
  done < <(python3 "$MACHINE_PROFILE" plan --work "$WORK" --pages "${1:-0}" --remaining "${2:-0}")
}

_surya_results_in() {
  local dir="$1" alias_stem="$2" cand
  for cand in "$dir/$alias_stem/results.json" "$dir/surya/$alias_stem/results.json"; do
    [ -s "$cand" ] && { echo "$cand"; return 0; }
  done
  return 1
}

# Usage: _surya_run <surya_pdf> <out_dir> <log> <label> [surya_ocr range args...]
# Uses P_timeout / P_stall / P_max_mem_mb / P_recognition_batch / P_mps_ratio from machine_plan.
_surya_run() {
  local surya_pdf="$1" out_dir="$2" log="$3" label="$4"
  shift 4
  local envs=()
  [ -n "${P_mps_ratio:-}" ] && envs+=("PYTORCH_MPS_HIGH_WATERMARK_RATIO=$P_mps_ratio")
  [ -n "${P_recognition_batch:-}" ] && envs+=("RECOGNITION_BATCH_SIZE=$P_recognition_batch")
  [ "${SURYA_OFFLINE:-0}" = 1 ] && envs+=(HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1)
  RUN_CHILD_TIMEOUT="$P_timeout" RUN_CHILD_MAX_MEM_MB="$P_max_mem_mb" RUN_CHILD_LABEL="$label" \
    RUN_CHILD_STALL_SECS="${P_stall:-0}" RUN_CHILD_STALL_FILE="$log" \
    run_child env ${envs[@]+"${envs[@]}"} ${SURYA_RUN[@]+"${SURYA_RUN[@]}"} \
    surya_ocr "$surya_pdf" "$@" --results_dir "$out_dir" >>"$log" 2>&1
}

# huggingface_hub revalidates cached model files over the network on every run unless told not
# to. On a network path that intercepts TLS, that check fails even though the weights are cached,
# so an offline retry usually works -- and once it has, the rest of the batch stays offline.
_surya_tls_failure() {
  local log="$1" from="$2"
  tail -c +"$((from + 1))" "$log" 2>/dev/null \
    | grep -qE 'CERTIFICATE_VERIFY_FAILED|self-signed certificate|huggingface\.co'
}

# PyTorch raises a clean error when the accelerator's allocator hits its limit (on mps,
# PYTORCH_MPS_HIGH_WATERMARK_RATIO x the GPU's recommended working set). That is the same problem
# as the watchdog's memory stop, and a smaller chunk is the same answer.
_accel_oom() {
  local log="$1" from="$2"
  tail -c +"$((from + 1))" "$log" 2>/dev/null \
    | grep -qE 'MPS backend out of memory|CUDA out of memory|OutOfMemoryError'
}

SURYA_TLS_HINT="Hugging Face isn't reachable: surya_ocr needs to download or revalidate its model weights from huggingface.co, something on this network path is intercepting that HTTPS connection with a self-signed certificate, and an offline retry from the local cache also failed, so the weights are not fully cached yet. Give the Surya env's Python working HTTPS access to huggingface.co (trust the intercepting CA), then re-run -- finished files and chunks are kept"

# Usage: surya_chunked <pdf> <stem> <results_json> <log>
# Writes <results_json> as {"<stem>": [pages...]} with pages numbered 1..N. Prints [OCR] chunk
# lines as it goes and one [OCR] FAIL line (returning 1) when it gives up on the file.
surya_chunked() {
  local pdf="$1" stem="$2" results_json="$3" log="$4"
  ensure_machine_profile
  mkdir -p "$WORK/surya-in" "$(dirname "$results_json")" "$(dirname "$log")"

  # Surya names its output folder after the input filename up to the FIRST period, so a stem
  # like "Industrial Dev. Board_9_30" lands in Industrial Dev/ (and two such files collide).
  local alias_stem surya_pdf
  alias_stem="s$(printf '%s' "$stem" | md5 -q 2>/dev/null || printf '%s' "$stem" | md5sum | cut -d' ' -f1)"
  surya_pdf="$WORK/surya-in/$alias_stem.pdf"
  ln -sf "$pdf" "$surya_pdf"

  local total
  total="$(python3 "$PAGECOUNT" "$pdf" 2>/dev/null)"
  if [ "${total:-0}" -le 0 ] 2>/dev/null; then
    total="$("${SURYA_PY[@]}" "$PAGECOUNT" "$pdf" 2>/dev/null | tail -1)"
  fi
  case "$total" in '' | *[!0-9]*) total=0 ;; esac

  local cdir="$WORK/chunks/$stem"
  mkdir -p "$cdir"
  local specs=() rc from res

  if [ "$total" -eq 0 ]; then
    # Unknown length: one watched run over the whole document.
    machine_plan 0 0
    P_timeout="${SURYA_CHUNK_TIMEOUT:-14400}"
    local dir="$cdir/whole"
    if [ ! -f "$dir/.done" ]; then
      rm -rf "$dir"
      mkdir -p "$dir"
      from="$(wc -c 2>/dev/null <"$log" || echo 0)"
      _surya_run "$surya_pdf" "$dir" "$log" "surya_ocr $stem"
      rc=$?
      if [ "$rc" -ne 0 ] && [ "$rc" -lt 124 ] && [ "${SURYA_OFFLINE:-0}" != 1 ] && ! _accel_oom "$log" "$from" && _surya_tls_failure "$log" "$from"; then
        SURYA_OFFLINE=1
        _surya_run "$surya_pdf" "$dir" "$log" "surya_ocr $stem"
        rc=$?
      fi
      [ "$rc" -ne 0 ] && [ "$rc" -lt 124 ] && _accel_oom "$log" "$from" && rc=125
      if [ "$rc" -ne 0 ] || ! _surya_results_in "$dir" "$alias_stem" >/dev/null; then
        case "$rc" in
          124) echo "[OCR] FAIL $stem: surya_ocr (${RUN_CHILD_CAUSE:-timeout}; page count unknown, so it ran whole) -- see $log" ;;
          125) echo "[OCR] FAIL $stem: surya_ocr (memory; page count unknown, so it ran whole) -- see $log" ;;
          *) echo "[OCR] FAIL $stem: surya_ocr (see $log)" ;;
        esac
        return 1
      fi
      touch "$dir/.done"
    fi
    specs=("0:$(_surya_results_in "$dir" "$alias_stem")")
  else
    local start=0 size end dir name done_end next_start s e d retry_start=-1 forced=0 t0 secs oom
    while [ "$start" -lt "$total" ]; do
      # A finished chunk from an earlier run that starts here is reused as is.
      done_end=""
      for d in "$cdir"/p"$(printf '%05d' "$start")"-*; do
        [ -f "$d/.done" ] || continue
        res="$(_surya_results_in "$d" "$alias_stem")" || continue
        name="${d##*/}"
        done_end=$((10#${name##*-}))
        break
      done
      if [ -n "$done_end" ]; then
        specs+=("$start:$res")
        start=$done_end
        continue
      fi

      machine_plan "$total" "$((total - start))"
      size="$P_chunk_pages"
      [ "$forced" -gt 0 ] && [ "$forced" -lt "$size" ] && size=$forced
      # Stop short of the next finished chunk, so resumed runs never overlap old ones.
      next_start=$total
      for d in "$cdir"/p*-*; do
        [ -f "$d/.done" ] || continue
        name="${d##*/}"
        s="${name#p}"
        s=$((10#${s%%-*}))
        [ "$s" -gt "$start" ] && [ "$s" -lt "$next_start" ] && next_start=$s
      done
      [ $((start + size)) -gt "$next_start" ] && size=$((next_start - start))
      end=$((start + size))
      dir="$cdir/p$(printf '%05d' "$start")-$(printf '%05d' "$end")"
      rm -rf "$dir"
      mkdir -p "$dir"
      from="$(wc -c 2>/dev/null <"$log" || echo 0)"
      echo "--- surya_ocr pages $((start + 1))-$end of $total (limit ${P_timeout}s, ${P_max_mem_mb} MB) ---" >>"$log"
      t0=$SECONDS
      _surya_run "$surya_pdf" "$dir" "$log" "surya_ocr $stem pages $((start + 1))-$end" \
        --start_page "$start" --max "$size"
      rc=$?
      if [ "$rc" -ne 0 ] && [ "$rc" -lt 124 ] && [ "${SURYA_OFFLINE:-0}" != 1 ] && ! _accel_oom "$log" "$from" && _surya_tls_failure "$log" "$from"; then
        SURYA_OFFLINE=1
        echo "--- retrying offline from the local model cache ---" >>"$log"
        _surya_run "$surya_pdf" "$dir" "$log" "surya_ocr $stem pages $((start + 1))-$end" \
          --start_page "$start" --max "$size"
        rc=$?
        if [ "$rc" -ne 0 ] && [ "$rc" -lt 124 ]; then
          echo "[OCR] FAIL $stem: surya_ocr ($SURYA_TLS_HINT; see $log)"
          return 1
        fi
      fi
      secs=$((SECONDS - t0))
      oom=0
      if [ "$rc" -ne 0 ] && [ "$rc" -lt 124 ] && _accel_oom "$log" "$from"; then
        rc=125
        oom=1
      fi

      if [ "$rc" -eq 0 ] && res="$(_surya_results_in "$dir" "$alias_stem")"; then
        touch "$dir/.done"
        python3 "$MACHINE_PROFILE" record --work "$WORK" --pages "$size" \
          --peak-mb "${RUN_CHILD_PEAK_MB:-0}" --secs "$secs" --outcome ok
        echo "[OCR] chunk $stem pages $((start + 1))-$end/$total (${secs}s)"
        specs+=("$start:$res")
        start=$end
        forced=0
        continue
      fi

      if [ "$rc" -eq 124 ] || [ "$rc" -eq 125 ]; then
        local cause=timeout outcome
        [ "$rc" -eq 125 ] && cause=memory
        [ "$rc" -eq 124 ] && [ "${RUN_CHILD_CAUSE:-}" = stall ] && cause=stalled
        outcome=$cause
        [ "$outcome" = stalled ] && outcome=timeout
        python3 "$MACHINE_PROFILE" record --work "$WORK" --pages "$size" \
          --peak-mb "${RUN_CHILD_PEAK_MB:-0}" --secs "$secs" --outcome "$outcome"
        rm -rf "$dir"
        if [ "$retry_start" -ne "$start" ] && [ "$size" -gt 1 ]; then
          retry_start=$start
          forced=$(((size + 1) / 2))
          echo "[OCR] note: $stem pages $((start + 1))-$end stopped ($cause$([ "$oom" = 1 ] && echo ', accelerator out of memory')); retrying at $forced pages" >&2
          continue
        fi
        if [ "$oom" = 1 ] && [ "$size" -le 4 ]; then
          echo "[OCR] FAIL $stem: surya_ocr chunk $((start + 1))-$end (memory) -- the accelerator ran out of memory even on a ${size}-page chunk: free memory (quit Docker/OrbStack, VMs, browsers) or set a smaller RECOGNITION_BATCH_SIZE, then re-run; see $log; finished chunks are kept"
        elif [ "$cause" = memory ] && [ "$size" -le 4 ]; then
          echo "[OCR] FAIL $stem: surya_ocr chunk $((start + 1))-$end (memory) -- even a ${size}-page chunk passed the ${P_max_mem_mb} MB cap, so the cap is below what Surya needs here: free memory (quit Docker/OrbStack, VMs, browsers) or raise OCR_MAX_MEM_MB, then re-run; finished chunks are kept"
        else
          echo "[OCR] FAIL $stem: surya_ocr chunk $((start + 1))-$end ($cause) -- see $log; finished chunks are kept for a re-run"
        fi
        return 1
      fi

      echo "[OCR] FAIL $stem: surya_ocr chunk $((start + 1))-$end exited $rc -- see $log"
      return 1
    done
  fi

  if ! python3 "$JOIN_CHUNKS" --stem "$stem" --out "$results_json" --pages "$total" "${specs[@]}" >>"$log" 2>&1; then
    echo "[OCR] FAIL $stem: joining Surya chunks (see $log)"
    return 1
  fi
  rm -rf "$cdir"
  return 0
}
