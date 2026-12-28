#!/usr/bin/env python3
"""Convert an Azure Document Intelligence layout result into a Surya-format results.json, for a
document (or the pages of one) that only Azure read.

Every page block has the shape tesseract-to-results.py documents, with "engine": "azure", so
merge-canonical.py, render-txt.py, ocr-verify and ocr-validate take it unchanged. Pass the same
layout file to merge-canonical.py as --azure to attach table cells and checkboxes; the merge sees
the engine and does not let Azure vote on its own lines.

Geometry is scaled from inches into Surya's page frame (96 px per inch). Image input is reported
in pixels of unknown resolution, so it keeps its own pixel frame. Azure scores words, not lines, so
line confidence is the mean over the words inside the line's text spans, or null when it has none.

Page numbers are the ones in the layout file. For a result from an extracted PDF, run
renumber-azure-pages.py first. A page Azure never read is left out and reported, because an empty
page block means "read, and nothing there".

Usage: azure-to-results.py <stem.layout.json> [--stem STEM] [--page-count N] [--out results.json]
"""
import argparse
import json
import os
import sys

SURYA_DPI = 96
SCALE_BY_UNIT = {"inch": SURYA_DPI, "pixel": 1}
LAYOUT_SUFFIX = ".layout.json"


def line_confidence(line, words):
    spans = [(s["offset"], s["offset"] + s["length"]) for s in line.get("spans", [])]
    scores = [w["confidence"] for w in words
              if w.get("confidence") is not None
              and any(lo <= w["span"]["offset"] < hi for lo, hi in spans)]
    return round(sum(scores) / len(scores), 4) if scores else None


def page_block(page):
    number = page["pageNumber"]
    unit = page.get("unit")
    if unit not in SCALE_BY_UNIT:
        raise ValueError(f"page {number}: unknown unit {unit!r}")
    scale = SCALE_BY_UNIT[unit]
    words = page.get("words", [])
    text_lines = []
    for line in page.get("lines", []):
        points = [round(v * scale, 1) for v in line["polygon"]]
        xs, ys = points[0::2], points[1::2]
        text_lines.append({
            "polygon": [[x, y] for x, y in zip(xs, ys)],
            "bbox": [min(xs), min(ys), max(xs), max(ys)],
            "confidence": line_confidence(line, words),
            "text": line["content"],
        })
    return {
        "text_lines": text_lines,
        "languages": ["en"],
        "image_bbox": [0.0, 0.0, round(page["width"] * scale, 1), round(page["height"] * scale, 1)],
        "page": number,
        "engine": "azure",
    }


def blocks(data):
    """One page block per page Azure read, in page order."""
    pages = data.get("analyzeResult", data).get("pages") or []
    return [page_block(p) for p in sorted(pages, key=lambda p: p["pageNumber"])]


def page_spec(numbers):
    """Sorted page numbers as a spec azure-layout.py's --pages accepts, e.g. 1-25,27."""
    runs = []
    for n in numbers:
        if runs and n == runs[-1][1] + 1:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    return ",".join(str(a) if a == b else f"{a}-{b}" for a, b in runs)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("layout")
    ap.add_argument("--stem", help="default: the layout file's name without .layout.json")
    ap.add_argument("--page-count", type=int,
                    help="pages in the source PDF; without it, unread pages after the last one read go unreported")
    ap.add_argument("--out")
    args = ap.parse_args(argv)

    name = os.path.basename(args.layout)
    stem = args.stem or (name[:-len(LAYOUT_SUFFIX)] if name.endswith(LAYOUT_SUFFIX) else os.path.splitext(name)[0])
    with open(args.layout, encoding="utf-8") as f:
        data = json.load(f)
    try:
        pages = blocks(data)
    except ValueError as e:
        raise SystemExit(f"[OCR] FAIL {stem}: {e}")
    if not pages:
        raise SystemExit(f"[OCR] FAIL {stem}: no pages in {args.layout}")

    read = {b["page"] for b in pages}
    unread = [n for n in range(1, max(args.page_count or 0, max(read)) + 1) if n not in read]
    if unread:
        print(f"[OCR] WARN {stem}: Azure did not read pages {page_spec(unread)}; "
              "they are missing from the output, not blank", file=sys.stderr)

    text = json.dumps({stem: pages}, ensure_ascii=False)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
