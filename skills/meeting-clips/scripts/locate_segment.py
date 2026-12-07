#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "scipy"]
# ///
"""Find where a cut-out segment sits in the full meeting recording, by cross-correlating audio.

    uv run locate_segment.py SEGMENT.mp4 FULL.mp4 [--near SECONDS] [--search 900]

Prints the show time (seconds into FULL) of the segment's first sample, so a spec's
`show_offset` and every official-recording link can be given in show time. Hand-read offsets
have been off by minutes; this is exact to the sample rate.

It correlates a probe from near the start of the segment, then checks a second probe from near
the end. If the two disagree, the segment is not one continuous piece of the full recording
(an edit, a dropped stretch or a different encode speed), and each part needs its own offset.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys

import numpy as np
from scipy.signal import fftconvolve

RATE = 2000  # speech envelope survives at 2 kHz and the full meeting stays small in memory


def load(path: str, start: float = 0.0, dur: float | None = None) -> np.ndarray:
    ffmpeg = os.environ.get("FFMPEG") or shutil.which("ffmpeg")
    if not ffmpeg:
        sys.exit("ffmpeg not found; set $FFMPEG")
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-ss", f"{start:.3f}"]
    if dur:
        cmd += ["-t", f"{dur:.3f}"]
    cmd += ["-i", path, "-vn", "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-"]
    x = np.frombuffer(subprocess.run(cmd, capture_output=True, check=True).stdout, dtype=np.float32)
    return x - x.mean() if x.size else x


def best_match(probe: np.ndarray, hay: np.ndarray) -> tuple[int, float, float]:
    """(sample offset of probe in hay, normalised correlation, ratio of best to next-best peak)."""
    corr = fftconvolve(hay, probe[::-1], mode="valid")
    # Normalise by the local energy of the haystack so loud stretches don't win by volume alone.
    energy = np.sqrt(np.maximum(fftconvolve(hay ** 2, np.ones(len(probe)), mode="valid"), 1e-12))
    score = corr / (energy * np.linalg.norm(probe) + 1e-12)
    i = int(np.argmax(score))
    guard = RATE  # ignore the peak's own shoulders (one second either side)
    rest = np.concatenate([score[: max(0, i - guard)], score[i + guard:]])
    second = float(rest.max()) if rest.size else 0.0
    return i, float(score[i]), float(score[i]) / second if second > 0 else float("inf")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("segment")
    ap.add_argument("full")
    ap.add_argument("--near", type=float, help="rough show time of the segment start, to search around")
    ap.add_argument("--search", type=float, default=900, help="seconds either side of --near to search")
    ap.add_argument("--probe", type=float, default=20, help="probe length in seconds")
    ap.add_argument("--skip", type=float, default=5, help="seconds into the segment where the first probe starts")
    a = ap.parse_args()

    seg = load(a.segment)
    seg_len = len(seg) / RATE
    if seg_len < a.probe + a.skip:
        sys.exit(f"segment is only {seg_len:.1f}s; shorten --probe or --skip")
    h0 = max(0.0, a.near - a.search) if a.near is not None else 0.0
    hay = load(a.full, h0, 2 * a.search + seg_len if a.near is not None else None)

    results = []
    for at in (a.skip, max(a.skip, seg_len - a.probe - a.skip)):
        probe = seg[int(at * RATE): int((at + a.probe) * RATE)]
        i, score, ratio = best_match(probe, hay)
        results.append((at, h0 + i / RATE - at, score, ratio))
    for at, off, score, ratio in results:
        print(f"probe at segment {at:8.2f}s -> segment starts at show {off:10.3f}s  "
              f"(correlation {score:.3f}, peak/next {ratio:.2f})")
    (_, o1, s1, r1), (_, o2, _, _) = results
    print(f"show_offset: {o1:.3f}")
    if abs(o1 - o2) > 2 / RATE * 10:
        print(f"WARNING: the end probe disagrees by {o2 - o1:+.3f}s; the segment isn't one continuous "
              "piece of the full recording. Locate each part separately.")
    if s1 < 0.5 or r1 < 1.5:
        print("WARNING: weak match; widen --search, move --skip off silence, or check it is the same meeting.")


if __name__ == "__main__":
    main()
