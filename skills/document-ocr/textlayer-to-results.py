#!/usr/bin/env python3
"""Convert a PDF's own text layer (`pdftotext -bbox-layout` output) into page blocks in Surya's
results.json format, one per page, with "engine": "textlayer".

A born-digital page needs no OCR: its text layer is the exact text. A scanned page often has a
text layer too, written by the scanner's OCR or stamped on later (a Bates number, "Page 3 of 40"),
so the tiered backend never takes a text layer on trust; page-quality.py decides per page whether
it is usable.

Coordinates are converted from PDF points into Surya's page frame (96 px per inch). Lines keep
pdftotext's flow/block order, which is the page's reading order. A text layer carries no
recognition confidence, so `confidence` is null.

Usage: textlayer-to-results.py <bbox-layout.html> [--out pages.json]
"""
import argparse
import html
import json
import re
import sys

SURYA_DPI = 96
PT_PER_INCH = 72.0

PAGE_RE = re.compile(r'<page\s+width="([\d.]+)"\s+height="([\d.]+)"\s*>(.*?)</page>', re.S)
LINE_RE = re.compile(r"<line\b[^>]*>(.*?)</line>", re.S)
WORD_RE = re.compile(
    r'<word\s+xMin="([-\d.]+)"\s+yMin="([-\d.]+)"\s+xMax="([-\d.]+)"\s+yMax="([-\d.]+)"\s*>(.*?)</word>', re.S)


def parse(text):
    """Returns a list of pages, one per PDF page in order: (width_pt, height_pt, lines), where each
    line is a list of words (x0, y0, x1, y1, text) in points."""
    pages = []
    for m in PAGE_RE.finditer(text):
        lines = []
        for lm in LINE_RE.finditer(m.group(3)):
            words = []
            for wm in WORD_RE.finditer(lm.group(1)):
                t = html.unescape(wm.group(5)).strip()
                if t:
                    words.append((float(wm.group(1)), float(wm.group(2)), float(wm.group(3)),
                                  float(wm.group(4)), t))
            if words:
                lines.append(words)
        pages.append((float(m.group(1)), float(m.group(2)), lines))
    return pages


def page_block(width_pt, height_pt, lines, page):
    scale = SURYA_DPI / PT_PER_INCH
    text_lines = []
    for words in lines:
        bbox = [round(min(w[0] for w in words) * scale, 1), round(min(w[1] for w in words) * scale, 1),
                round(max(w[2] for w in words) * scale, 1), round(max(w[3] for w in words) * scale, 1)]
        text_lines.append({
            "polygon": [[bbox[0], bbox[1]], [bbox[2], bbox[1]], [bbox[2], bbox[3]], [bbox[0], bbox[3]]],
            "bbox": bbox,
            "confidence": None,
            "text": " ".join(w[4] for w in words),
        })
    return {
        "text_lines": text_lines,
        "languages": ["en"],
        "image_bbox": [0.0, 0.0, round(width_pt * scale, 1), round(height_pt * scale, 1)],
        "page": page,
        "engine": "textlayer",
    }


def blocks(text):
    """[(page_block, words)] for every page; words are plain strings, for page-quality.py."""
    out = []
    for i, (w, h, lines) in enumerate(parse(text), 1):
        out.append((page_block(w, h, lines, i), [wd[4] for line in lines for wd in line]))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("bbox_html")
    ap.add_argument("--out")
    args = ap.parse_args(argv)
    with open(args.bbox_html, encoding="utf-8", errors="replace") as f:
        pages = [b for b, _ in blocks(f.read())]
    text = json.dumps(pages, ensure_ascii=False)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
