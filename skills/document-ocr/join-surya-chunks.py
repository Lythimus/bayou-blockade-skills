#!/usr/bin/env python3
"""Join per-chunk Surya results.json files into one, under the document's real stem.

surya_ocr numbers pages from 1 within each run, so a chunk started at 0-based page S has its
first page labelled 1. render-txt.py, merge-canonical.py and both page detectors key on that
number, so each chunk's pages are renumbered to S + local page before they are concatenated.

Each chunk is passed as START:PATH, START being the chunk's 0-based first page. The chunks must
cover pages 1..N with no gap or overlap; anything else is an error, never a silently short file.

Usage: join-surya-chunks.py --stem STEM --out OUT.json [--pages N] START:PATH [START:PATH ...]
"""
import argparse
import json
import os
import sys


def load_pages(path):
    with open(path) as f:
        data = json.load(f)
    if not isinstance(data, dict) or len(data) != 1:
        raise ValueError(f"{path}: expected one document key, found {len(data) if isinstance(data, dict) else type(data).__name__}")
    (pages,) = data.values()
    if not isinstance(pages, list):
        raise ValueError(f"{path}: page list is {type(pages).__name__}")
    return pages


def join(chunks, expected_pages=None):
    """chunks: iterable of (start0, pages). Returns the joined, renumbered page list."""
    out = []
    for start, pages in sorted(chunks, key=lambda c: c[0]):
        if start != len(out):
            raise ValueError(f"chunk starting at page {start + 1} does not follow page {len(out)}")
        for local, page in enumerate(pages, 1):
            page = dict(page)
            page["page"] = start + int(page.get("page", local))
            out.append(page)
    if expected_pages and len(out) != expected_pages:
        raise ValueError(f"joined {len(out)} pages, the PDF has {expected_pages}")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stem", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--pages", type=int, default=0)
    ap.add_argument("chunks", nargs="+")
    args = ap.parse_args(argv)
    try:
        chunks = []
        for spec in args.chunks:
            start, _, path = spec.partition(":")
            chunks.append((int(start), load_pages(path)))
        pages = join(chunks, args.pages or None)
    except (OSError, ValueError) as e:
        print(f"join-surya-chunks: {e}", file=sys.stderr)
        return 1
    tmp = args.out + ".tmp"
    with open(tmp, "w") as f:
        json.dump({args.stem: pages}, f, ensure_ascii=False)
    os.replace(tmp, args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
