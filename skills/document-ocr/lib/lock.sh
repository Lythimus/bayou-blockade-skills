# Sourced by the scripts that run OCR into a WORK dir, not run directly.
#
# Two batches on one WORK dir run the same model on the same file at the same time, double the
# memory load, and overwrite each other's results. That happens easily: a relaunch while the
# first batch is hung, or a batch left running after the shell that started it went away.
#
# The lock is a directory, because mkdir is atomic on every local filesystem and needs no
# flock(1), which stock macOS lacks. It is never inherited across `exec`, so each script that
# does the work takes its own lock rather than the dispatcher taking one for it.

_work_lock_dir() {
  echo "$1/.lock"
}

# Usage: acquire_work_lock <WORK>. Exits 3 when another live OCR batch holds the lock.
# A lock whose holder is dead, or whose PID now belongs to some unrelated process (PIDs are
# reused), was left by a batch killed with -9 and is taken over.
acquire_work_lock() {
  local work="$1" dir holder cmd
  dir="$(_work_lock_dir "$work")"
  mkdir -p "$work"
  local attempt
  for attempt in 1 2 3; do
    if mkdir "$dir" 2>/dev/null; then
      echo "$$" >"$dir/pid"
      WORK_LOCK_HELD="$dir"
      return 0
    fi
    holder="$(cat "$dir/pid" 2>/dev/null)"
    if [ -z "$holder" ]; then
      # The holder may be between its mkdir and writing its pid.
      sleep 1
      holder="$(cat "$dir/pid" 2>/dev/null)"
    fi
    if [ "$holder" = "$$" ]; then
      WORK_LOCK_HELD="$dir"
      return 0
    fi
    if [ -n "$holder" ] && kill -0 "$holder" 2>/dev/null; then
      cmd="$(ps -o command= -p "$holder" 2>/dev/null)"
      case "$cmd" in
        *document-ocr*)
          echo "[OCR] FAIL setup: another OCR batch (pid $holder) is already using $work -- stop it (see SKILL.md \"Stopping a run\") or use a different WORK_DIR" >&2
          exit 3
          ;;
      esac
    fi
    echo "[OCR] note: taking over a stale lock on $work (holder ${holder:-unknown} is gone)" >&2
    rm -rf "$dir"
  done
  echo "[OCR] FAIL setup: could not lock $work (another batch took it at the same moment)" >&2
  exit 3
}

# Removes the lock only if this process holds it, so a batch that lost a race never deletes
# the winner's lock.
release_work_lock() {
  local dir="${WORK_LOCK_HELD:-}"
  [ -n "$dir" ] || return 0
  if [ "$(cat "$dir/pid" 2>/dev/null)" = "$$" ]; then
    rm -rf "$dir"
  fi
  WORK_LOCK_HELD=""
}
