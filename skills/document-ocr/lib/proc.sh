# Sourced by ocr-pipeline.sh and backend-local.sh, not run directly.
#
# Stopping a batch must stop everything it started. Killing only the batch script reparents its
# `conda run` -> python children to PID 1, where they keep running (and the machine stays slow)
# until they finish on their own.
#
# bash defers a trap until the current *foreground* child exits, which for surya_ocr or mineru
# can be minutes. run_child backgrounds the command and waits on it instead: `wait` returns as
# soon as a trapped signal arrives, so the trap runs immediately.

# Children are collected before their parent is killed: once a parent dies, its children are
# reparented to PID 1 and `pgrep -P` can no longer find them.
kill_tree() {
  local pid="$1" child
  for child in $(pgrep -P "$pid" 2>/dev/null); do
    kill_tree "$child"
  done
  kill -TERM "$pid" 2>/dev/null
}

# Kills only this script's descendants, never the process group: when run from a
# non-interactive shell, the group includes whatever launched the batch.
kill_descendants() {
  local child
  for child in $(pgrep -P $$ 2>/dev/null); do
    kill_tree "$child"
  done
}

# The trap usually fires inside run_child, whose stderr is redirected to a per-file log; fd 9
# keeps the batch's own stderr so the stop notice reaches whoever is watching the run.
exec 9>&2

on_stop_signal() {
  echo "[OCR] stopped by signal -- killing OCR child processes" >&9
  kill_descendants
  exit 143
}

trap on_stop_signal TERM INT HUP

# Prints the PIDs of a process and all its descendants, parents first.
tree_pids() {
  local pid="$1" child
  echo "$pid"
  for child in $(pgrep -P "$pid" 2>/dev/null); do
    tree_pids "$child"
  done
}

PROC_FOOTPRINT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/proc-footprint.py"

# Memory in use by a whole process tree, in MB. surya_ocr runs as env -> conda run -> bash ->
# python, so the direct child's own usage (a few MB) says nothing about the model. On macOS
# this is the physical footprint, not `ps` RSS, which leaves out MPS (GPU) allocations -- see
# proc-footprint.py.
tree_mem_mb() {
  local pids
  pids="$(tree_pids "$1")"
  [ -n "$pids" ] || { echo 0; return; }
  # shellcheck disable=SC2086
  python3 "$PROC_FOOTPRINT" $pids 2>/dev/null || echo 0
}

# True when the OS reports memory pressure severe enough that the machine is swap-thrashing.
# macOS: kern.memorystatus_vm_pressure_level is 1 normal, 2 warn, 4 critical.
# Linux: /proc/pressure/memory "full avg10" is the share of the last 10 s in which every
# runnable task was stalled on memory; 20% or more means little real work is getting done.
# With neither signal available this is always false and only the memory cap and timeout apply.
mem_pressure_critical() {
  local lvl full
  lvl="$(sysctl -n kern.memorystatus_vm_pressure_level 2>/dev/null)"
  if [ -n "$lvl" ]; then
    [ "$lvl" -ge 4 ] 2>/dev/null
    return
  fi
  if [ -r /proc/pressure/memory ]; then
    full="$(awk '/^full/ {for (i = 1; i <= NF; i++) if ($i ~ /^avg10=/) {sub("avg10=", "", $i); print int($i)}}' /proc/pressure/memory)"
    [ "${full:-0}" -ge 20 ]
    return
  fi
  return 1
}

# Polls in the background with `wait`, not a foreground sleep, so a TERM to the batch still
# runs on_stop_signal immediately (see the note at the top of this file).
_watch_note() {
  echo "$1" >&2
  echo "$1" >&9
}

_watch_sleep() {
  sleep "$1" &
  wait $!
}

# Usage: run_child <cmd> [args...]  (redirect the call itself; the child inherits it)
# Pass env vars as `run_child env VAR=value cmd ...`.
#
# Optional limits, read from the caller's environment for this one call:
#   RUN_CHILD_TIMEOUT=<seconds>     wall-clock limit
#   RUN_CHILD_MAX_MEM_MB=<MB>       limit on the memory in use by the child's whole tree
#   RUN_CHILD_LABEL=<name>          what the watchdog calls the child in its messages
#   RUN_CHILD_STALL_SECS=<seconds> with RUN_CHILD_STALL_FILE=<path>
#                                   stop the child when that file (its log) has not grown for
#                                   this long. A model that is working prints progress every few
#                                   seconds; one that is stuck prints nothing. This catches a
#                                   hang long before a wall-clock limit loose enough for the
#                                   densest pages would.
# A child that has driven the machine into critical memory pressure for RUN_CHILD_PRESSURE_SECS
# (default 60) is also stopped, since a swap-thrashing model makes almost no progress and can
# sit in uninterruptible page-in for hours. With no limit set it simply waits, as before.
#
# Returns the child's status, or 124 (timeout or stall) / 125 (memory) when the watchdog
# stopped it. Sets RUN_CHILD_PEAK_MB (highest sampled tree memory), RUN_CHILD_SECS and
# RUN_CHILD_CAUSE (timeout|stall|memory|empty) for callers that calibrate their next run from this one.
#
# RLIMIT_AS / `ulimit -v` would be simpler but Darwin does not enforce it, and PyTorch reserves
# hundreds of GB of virtual address space it never touches, so a virtual-memory limit is either
# ignored or kills every run.
run_child() {
  local timeout="${RUN_CHILD_TIMEOUT:-0}" max_rss="${RUN_CHILD_MAX_MEM_MB:-0}"
  local poll="${RUN_CHILD_POLL:-5}" pressure_secs="${RUN_CHILD_PRESSURE_SECS:-60}"
  local label="${RUN_CHILD_LABEL:-$1}"
  local stall="${RUN_CHILD_STALL_SECS:-0}" stall_file="${RUN_CHILD_STALL_FILE:-}"
  local pid start rss crit_since=0 cause="" now size last_size=-1 last_growth
  RUN_CHILD_PEAK_MB=0
  RUN_CHILD_SECS=0
  RUN_CHILD_CAUSE=""
  start=$SECONDS
  last_growth=$start
  "$@" &
  pid=$!
  if [ "${timeout:-0}" -le 0 ] && [ "${max_rss:-0}" -le 0 ]; then
    wait "$pid"
    local rc=$?
    RUN_CHILD_SECS=$((SECONDS - start))
    return $rc
  fi
  while kill -0 "$pid" 2>/dev/null; do
    _watch_sleep "$poll"
    kill -0 "$pid" 2>/dev/null || break
    now=$SECONDS
    rss="$(tree_mem_mb "$pid")"
    [ "${rss:-0}" -gt "$RUN_CHILD_PEAK_MB" ] && RUN_CHILD_PEAK_MB=$rss
    if [ "$timeout" -gt 0 ] && [ $((now - start)) -ge "$timeout" ]; then
      cause=timeout
      _watch_note "[OCR] watchdog: stopping $label after $((now - start))s (limit ${timeout}s, using ${rss} MB)"
      break
    fi
    if [ "$stall" -gt 0 ] && [ -n "$stall_file" ]; then
      size="$(wc -c 2>/dev/null <"$stall_file" || echo 0)"
      size="${size//[!0-9]/}"
      if [ "${size:-0}" -ne "$last_size" ]; then
        last_size=${size:-0}
        last_growth=$now
      elif [ $((now - last_growth)) -ge "$stall" ]; then
        cause=stall
        _watch_note "[OCR] watchdog: stopping $label -- no output for $((now - last_growth))s (limit ${stall}s, using ${rss} MB)"
        break
      fi
    fi
    if [ "$max_rss" -gt 0 ] && [ "${rss:-0}" -gt "$max_rss" ]; then
      cause=memory
      _watch_note "[OCR] watchdog: stopping $label at ${rss} MB in use (limit ${max_rss} MB)"
      break
    fi
    if mem_pressure_critical; then
      [ "$crit_since" -eq 0 ] && crit_since=$now
      if [ $((now - crit_since)) -ge "$pressure_secs" ]; then
        cause=memory
        _watch_note "[OCR] watchdog: stopping $label -- system memory pressure critical for $((now - crit_since))s (using ${rss} MB)"
        break
      fi
    else
      crit_since=0
    fi
  done
  if [ -n "$cause" ]; then
    # A thrashing python can take minutes to act on TERM, so the tree is listed before TERM
    # (afterwards its members are reparented and unfindable) and anything left gets KILL.
    local victims waited=0
    victims="$(tree_pids "$pid")"
    kill_tree "$pid"
    while kill -0 "$pid" 2>/dev/null && [ "$waited" -lt 10 ]; do
      _watch_sleep 1
      waited=$((waited + 1))
    done
    # shellcheck disable=SC2086
    kill -KILL $victims 2>/dev/null
    wait "$pid" 2>/dev/null
    RUN_CHILD_CAUSE=$cause
    RUN_CHILD_SECS=$((SECONDS - start))
    [ "$cause" = memory ] && return 125
    return 124
  fi
  wait "$pid"
  local rc=$?
  RUN_CHILD_SECS=$((SECONDS - start))
  return $rc
}
