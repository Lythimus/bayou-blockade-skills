#!/usr/bin/env python3
"""Print the total memory, in MB, that a set of processes is using.

On macOS this is each process's phys_footprint, the number Activity Monitor shows as Memory.
`ps` RSS is not usable there: memory PyTorch allocates on the MPS (Metal) device is counted in
the footprint but not in RSS. A surya_ocr run measured 2026-11-24 had a 5.9 GB footprint, 4.5 GB
of it graphics memory, while `ps` reported 211 MB resident. Elsewhere, and if the macOS call
fails, it falls back to resident set size from /proc or `ps`.

Usage: proc-footprint.py PID [PID ...]
"""
import ctypes
import ctypes.util
import os
import platform
import subprocess
import sys

RUSAGE_INFO_V2 = 2
# struct rusage_info_v2: 16-byte uuid, then 18 uint64 fields; ri_phys_footprint is the 8th.
_FIELDS = 18
_PHYS_FOOTPRINT = 7


def _darwin_footprints(pids):
    lib = ctypes.CDLL(ctypes.util.find_library("proc") or "/usr/lib/libproc.dylib", use_errno=True)

    class RusageInfoV2(ctypes.Structure):
        _fields_ = [("uuid", ctypes.c_uint8 * 16), ("vals", ctypes.c_uint64 * _FIELDS)]

    total = 0
    for pid in pids:
        buf = RusageInfoV2()
        if lib.proc_pid_rusage(int(pid), RUSAGE_INFO_V2, ctypes.byref(buf)) == 0:
            total += buf.vals[_PHYS_FOOTPRINT]
    return total


def _linux_rss(pids):
    total = 0
    for pid in pids:
        try:
            with open(f"/proc/{pid}/status") as f:
                for line in f:
                    if line.startswith("VmRSS:"):
                        total += int(line.split()[1]) * 1024
                        break
        except (OSError, ValueError):
            pass
    return total


def _ps_rss(pids):
    try:
        out = subprocess.run(["ps", "-o", "rss=", "-p", ",".join(pids)],
                             capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return 0
    return sum(int(x) for x in out.split() if x.isdigit()) * 1024


def total_bytes(pids):
    if platform.system() == "Darwin":
        try:
            return _darwin_footprints(pids)
        except (OSError, AttributeError):
            return _ps_rss(pids)
    if os.path.isdir("/proc"):
        return _linux_rss(pids)
    return _ps_rss(pids)


if __name__ == "__main__":
    pids = [p for p in sys.argv[1:] if p.isdigit()]
    print(total_bytes(pids) // (1024 * 1024) if pids else 0)
