#!/usr/bin/env python3
"""Size local OCR runs to the machine they are on, then correct the sizes from measurement.

surya_ocr holds every page it is given in memory, twice (96 and 192 DPI), until the run ends,
so pages per run must fit what this machine has free *now*. No limit here is a fixed number: a
16 GB laptop with Docker running and a 64 GB GPU box get different chunk sizes, memory caps and
timeouts, and each chunk's measured peak memory and speed resize the next.

State lives in WORK/machine.json, so a resumed batch starts from the last batch's measurements.
Every value can be overridden by env var (see plan()).

Subcommands (all take --work WORK):
  probe [--device cuda|mps|cpu]      measure the machine, print the one-line [OCR] machine: summary
  plan --pages N [--remaining N]     print KEY=VALUE lines for the next Surya chunk and for MinerU
  record --pages N --peak-mb MB --secs S --outcome ok|timeout|memory
                                     fold one finished chunk's measurement into the profile
"""
import argparse
import json
import os
import platform
import re
import subprocess
import sys

# Starting estimates, used until a chunk on this machine has been measured. Peak memory is the
# process tree's phys_footprint on macOS (which counts MPS/Metal allocations) or RSS elsewhere.
# Measured 2026-11-24 with surya_ocr 0.6.13 on a 16 GB Apple Silicon Mac (mps), peak footprint
# from /usr/bin/time -l: the loaded models alone came to ~5.9 GB; 20 pages peaked at 8.6 GB with
# RECOGNITION_BATCH_SIZE=8 and at 12.0 GB with 16 (4 pages at 16: 9.9 GB), at about the same speed
# (199 s vs 189 s). cpu has not been measured and borrows the mps figures; on cuda the models
# live in GPU memory, so system memory holds less.
BASE_MB_EST = {"mps": 6000, "cpu": 6000, "cuda": 3000}  # models + python, at recognition batch 8
PER_REC_BATCH_MB = 425  # per recognition batch slot above (or below) 8: 16 vs 8 was +3.4 GB
MIN_BASE_MB = 3000
PER_PAGE_MB_EST = 140  # one page's 96 + 192 DPI images, detection maps and recognition crops
# The watchdog's cap sits this far above the chunk's expected peak, so a chunk sized to fit is
# not stopped for an estimate that was slightly low; the next chunk is resized from what it used.
CAP_HEADROOM = 1.25
MIN_CHUNK, MAX_CHUNK = 4, 64
# Until one chunk has been measured here, the per-page estimate is a guess; a 64-page first chunk
# on a guess is how a run ends up thrashing.
FIRST_CHUNK_MAX = 16
RESERVE_MB = 1024  # left for the OS and the batch itself
# The wall-clock limit is only a backstop; the watchdog's stall check (no log output for
# STALL_SECS) is what catches a hang. Time per page varies about fivefold with text density:
# on one 261-page scan, 20 pages took 178 s (60 recognition batches) and the next 26 took 745 s
# (288 batches) at the same speed per batch, so a limit sized from recent pages alone would stop
# the dense chunks. Surya prints a progress tick every few seconds while it works; model loading
# and page rendering print nothing for up to a minute or two on a loaded machine.
FIRST_TIMEOUT_FLOOR, FIRST_SECS_PER_PAGE = 900, 120
TIMEOUT_MARGIN = 4
STALL_SECS = 600


# --- probing -------------------------------------------------------------------------------

def _run(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def parse_vm_stat(text):
    """Available MB from macOS `vm_stat`: pages the kernel can hand out without swapping."""
    m = re.search(r"page size of (\d+) bytes", text)
    page = int(m.group(1)) if m else 4096
    counts = {}
    for line in text.splitlines():
        k, _, v = line.partition(":")
        v = v.strip().rstrip(".")
        if v.isdigit():
            counts[k.strip()] = int(v)
    pages = sum(counts.get(k, 0) for k in
                ("Pages free", "Pages inactive", "Pages speculative", "Pages purgeable"))
    return pages * page // (1024 * 1024)


def parse_meminfo(text):
    """(total MB, available MB) from Linux /proc/meminfo."""
    vals = {}
    for line in text.splitlines():
        k, _, v = line.partition(":")
        parts = v.split()
        if parts and parts[0].isdigit():
            vals[k.strip()] = int(parts[0]) // 1024  # kB -> MB
    total = vals.get("MemTotal", 0)
    avail = vals.get("MemAvailable", vals.get("MemFree", 0))
    return total, avail


def probe_memory():
    """(total MB, available MB) on this machine, or (0, 0) when neither probe works."""
    if platform.system() == "Darwin":
        total = _run(["sysctl", "-n", "hw.memsize"]).strip()
        total_mb = int(total) // (1024 * 1024) if total.isdigit() else 0
        return total_mb, parse_vm_stat(_run(["vm_stat"]))
    try:
        with open("/proc/meminfo") as f:
            return parse_meminfo(f.read())
    except OSError:
        return 0, 0


# --- sizing --------------------------------------------------------------------------------

def budget_mb(total_mb, avail_mb, base_mb, ppm=PER_PAGE_MB_EST):
    """Memory a chunk is sized to fit. Never below what one minimum chunk needs on a machine that
    has that much RAM at all: macOS counts little of its compressible memory as free, so a busy
    machine would otherwise fail every chunk instead of running slowly (the pressure check in
    the watchdog still stops a run that thrashes)."""
    b = min(avail_mb, int(total_mb * 0.6)) - RESERVE_MB
    floor = min(int(total_mb * 0.75), int(base_mb + MIN_CHUNK * ppm) + RESERVE_MB)
    return max(b, floor)


def rec_batch_for(total_mb, device, env):
    """RECOGNITION_BATCH_SIZE for surya_ocr ("" leaves Surya's default)."""
    if env.get("RECOGNITION_BATCH_SIZE"):
        return env["RECOGNITION_BATCH_SIZE"]
    if device == "cuda":
        return ""  # Surya's own CUDA default is sized for a GPU's memory, not system RAM
    # Batch 16 cost 3.4 GB more than 8 for 5% less time on a 16 GB Mac.
    return "4" if total_mb < 12288 else "8" if total_mb < 24576 else "16"


def base_estimate(device, rec_batch):
    base = BASE_MB_EST.get(device, BASE_MB_EST["cpu"])
    if device != "cuda" and rec_batch.isdigit():
        base += PER_REC_BATCH_MB * (int(rec_batch) - 8)
    return max(MIN_BASE_MB, base)


def fit_model(obs, base_est=BASE_MB_EST["mps"], ppm_est=PER_PAGE_MB_EST):
    """(base MB, MB per page) from successful (pages, peak MB) observations."""
    pts = [(n, p) for n, p in obs if n > 0 and p > 0]
    sizes = {n for n, _ in pts}
    if len(sizes) >= 2:
        k = len(pts)
        mx = sum(n for n, _ in pts) / k
        my = sum(p for _, p in pts) / k
        sxx = sum((n - mx) ** 2 for n, _ in pts)
        slope = sum((n - mx) * (p - my) for n, p in pts) / sxx
        ppm = max(2.0, slope)
        base = max(500.0, my - ppm * mx)
        return base, ppm
    if pts:
        n, p = max(pts)
        return max(500.0, p - ppm_est * n), float(ppm_est)
    return float(base_est), float(ppm_est)


def compute(profile, pages=None, remaining=None, env=None):
    """The settings for the next chunk, as a dict of strings (empty = leave unset)."""
    env = os.environ if env is None else env
    total, avail = profile["total_mb"], profile["avail_mb"]
    device = profile.get("device", "cpu")
    rec_batch = rec_batch_for(total, device, env)
    ok = [(c["pages"], c["peak_mb"]) for c in profile.get("chunks", []) if c["outcome"] == "ok"]
    base, ppm = fit_model(ok, base_estimate(device, rec_batch))
    budget = budget_mb(total, avail, base, ppm)
    cap_override = env.get("OCR_MAX_MEM_MB", "")
    if cap_override.isdigit():
        budget = int(cap_override)

    chunk = int((budget - base) / ppm) if budget > base else MIN_CHUNK
    chunk = max(MIN_CHUNK, min(MAX_CHUNK, chunk))
    if not ok:
        chunk = MIN_CHUNK if profile.get("under_pressure") else min(chunk, FIRST_CHUNK_MAX)
    else:
        # Never more than double the largest chunk that has actually finished here.
        chunk = min(chunk, 2 * max(n for n, _ in ok))
    # A size that was stopped in this batch caps the next ones at half, unless a chunk at least
    # that big has finished since. Below MIN_CHUNK each run is mostly model loading, and a
    # memory stop that small means the cap, not the chunk, is wrong.
    ceiling = None
    for c in profile.get("chunks", []):
        if c["outcome"] != "ok":
            half = max(MIN_CHUNK, c["pages"] // 2)
            ceiling = half if ceiling is None else min(ceiling, half)
        elif ceiling is not None and c["pages"] >= ceiling * 2:
            ceiling = None
    if ceiling is not None:
        chunk = min(chunk, ceiling)
    if env.get("SURYA_CHUNK_PAGES", "").isdigit() and int(env["SURYA_CHUNK_PAGES"]) > 0:
        chunk = int(env["SURYA_CHUNK_PAGES"])
    if remaining:
        chunk = min(chunk, remaining)

    secs = [c["secs"] / c["pages"] for c in profile.get("chunks", [])[-3:]
            if c["outcome"] == "ok" and c["pages"] > 0]
    timeout = max(FIRST_TIMEOUT_FLOOR, FIRST_SECS_PER_PAGE * chunk)
    if secs:
        timeout = max(timeout, int(TIMEOUT_MARGIN * max(secs) * chunk))
    if env.get("SURYA_CHUNK_TIMEOUT", "").isdigit():
        timeout = int(env["SURYA_CHUNK_TIMEOUT"])
    stall = STALL_SECS
    if env.get("SURYA_STALL_SECS", "").isdigit():
        stall = int(env["SURYA_STALL_SECS"])

    if cap_override.isdigit():
        cap = budget
    else:
        cap = max(budget, int(CAP_HEADROOM * (base + chunk * ppm)))

    window = 4 if total <= 16384 else 8 if total <= 32768 else 16
    if env.get("MINERU_PROCESSING_WINDOW_SIZE", "").isdigit():
        window = int(env["MINERU_PROCESSING_WINDOW_SIZE"])
    # MinerU's pipeline backend measured about 5 s/page on a 16 GB Apple Silicon Mac.
    mineru_timeout = max(1800, 20 * (pages or 0))
    if env.get("MINERU_TIMEOUT", "").isdigit():
        mineru_timeout = int(env["MINERU_TIMEOUT"])

    return {
        "chunk_pages": str(chunk),
        "timeout": str(timeout),
        "stall": str(stall),
        "max_mem_mb": str(cap),
        "recognition_batch": rec_batch,
        "mps_ratio": "1.6" if device == "mps" else "",
        "mineru_window": str(window),
        "mineru_timeout": str(mineru_timeout),
        # MinerU's window bounds its memory; this cap only stops a runaway.
        "mineru_max_mem_mb": str(budget if cap_override.isdigit() else max(budget, int(total * 0.75))),
    }


# --- state ---------------------------------------------------------------------------------

def _path(work):
    return os.path.join(work, "machine.json")


def load(work):
    try:
        with open(_path(work)) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def save(work, profile):
    os.makedirs(work, exist_ok=True)
    tmp = _path(work) + ".tmp"
    with open(tmp, "w") as f:
        json.dump(profile, f, indent=1)
    os.replace(tmp, _path(work))


def probe(work, device, total_mb=None, avail_mb=None, cpus=None):
    if total_mb is None:
        total_mb, avail_mb = probe_memory()
    if not total_mb:
        # Unknown machine: assume a small one rather than a large one.
        total_mb, avail_mb = 8192, 4096
    cpus = cpus or os.cpu_count() or 1
    old = load(work) or {}
    rec_batch = rec_batch_for(total_mb, device, os.environ)
    # Measurements only carry over to the same machine, accelerator and recognition batch.
    same = (old.get("total_mb") == total_mb and old.get("device") == device
            and old.get("rec_batch", "") == rec_batch)
    profile = {
        "total_mb": total_mb,
        "avail_mb": avail_mb,
        "cpus": cpus,
        "device": device,
        "rec_batch": rec_batch,
        # Successful measurements describe the machine; stops describe the last batch's
        # conditions (Docker running, a laptop asleep past a timeout) and are not carried over.
        "chunks": [c for c in old.get("chunks", []) if c.get("outcome") == "ok"] if same else [],
    }
    base, ppm = fit_model([(c["pages"], c["peak_mb"]) for c in profile["chunks"] if c["outcome"] == "ok"],
                          base_estimate(device, rec_batch))
    profile["under_pressure"] = avail_mb < base + MIN_CHUNK * ppm
    save(work, profile)
    s = compute(profile)
    line = (f"[OCR] machine: {total_mb / 1024:.0f} GB RAM, {avail_mb / 1024:.1f} GB free, {device}, "
            f"{cpus} cores -> chunk {s['chunk_pages']} pp, mem cap {int(s['max_mem_mb']) / 1024:.1f} GB, "
            f"recognition batch {s['recognition_batch'] or 'default'}, mineru window {s['mineru_window']}")
    warn = None
    if profile["under_pressure"]:
        warn = (f"[OCR] warning: only {avail_mb / 1024:.1f} GB free, about {(base + MIN_CHUNK * ppm) / 1024:.1f} GB "
                f"is needed for the smallest Surya chunk -- starting at {MIN_CHUNK} pages. Closing Docker/OrbStack, "
                f"browsers or other large apps will speed this up.")
    return profile, line, warn


def record(work, pages, peak_mb, secs, outcome):
    profile = load(work)
    if profile is None:
        return
    profile.setdefault("chunks", []).append(
        {"pages": pages, "peak_mb": peak_mb, "secs": secs, "outcome": outcome})
    # Recent history is what matters; a long batch should not grow the file without bound.
    profile["chunks"] = profile["chunks"][-50:]
    save(work, profile)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("probe")
    p.add_argument("--work", required=True)
    p.add_argument("--device", default="cpu", choices=["cuda", "mps", "cpu"])
    p = sub.add_parser("plan")
    p.add_argument("--work", required=True)
    p.add_argument("--pages", type=int, default=0)
    p.add_argument("--remaining", type=int, default=0)
    p = sub.add_parser("record")
    p.add_argument("--work", required=True)
    p.add_argument("--pages", type=int, required=True)
    p.add_argument("--peak-mb", type=int, required=True)
    p.add_argument("--secs", type=int, required=True)
    p.add_argument("--outcome", choices=["ok", "timeout", "memory"], required=True)
    a = ap.parse_args(argv)

    if a.cmd == "probe":
        _, line, warn = probe(a.work, a.device)
        print(line)
        if warn:
            print(warn, file=sys.stderr)
    elif a.cmd == "plan":
        profile = load(a.work)
        if profile is None:
            profile, _, _ = probe(a.work, "cpu")
        for k, v in compute(profile, a.pages, a.remaining).items():
            print(f"{k}={v}")
    else:
        record(a.work, a.pages, a.peak_mb, a.secs, a.outcome)
    return 0


if __name__ == "__main__":
    sys.exit(main())
