#!/usr/bin/env python3
"""Convert one page of `tesseract ... tsv` output into a page block in Surya's results.json format.

The tiered backend reads most pages with tesseract and only some with Surya. Every page block has
the same shape whichever engine read it, so merge-canonical.py, render-txt.py and both page
detectors take a mixed document unchanged:

  {"text_lines": [{"polygon", "bbox", "confidence", "text"}], "languages", "image_bbox", "page",
   "engine": "tesseract"}

Geometry is scaled from the render's pixels into Surya's own page frame (96 px per inch, so a
letter page is 816 x 1056), which keeps `bbox` comparable with Surya pages of the same document.
Words are grouped into lines by tesseract's own (block, paragraph, line) numbering, in its reading
order. Line confidence is the mean word confidence on a 0-1 scale; tesseract's -1 rows are layout
rows, not words, and are dropped.

Usage: tesseract-to-results.py <page.tsv> --page N [--dpi 300] [--out page.json]
"""
import argparse
import json
import sys

SURYA_DPI = 96


def parse_tsv(text):
    """Returns (image_width_px, image_height_px, words). Each word is a dict with block, par, line,
    left, top, width, height, conf (0-100) and text."""
    width = height = 0
    words = []
    for i, row in enumerate(text.splitlines()):
        cols = row.split("\t")
        if i == 0 and cols and cols[0] == "level":
            continue
        if len(cols) < 11:
            continue
        try:
            level = int(cols[0])
            left, top, w, h = (int(c) for c in cols[6:10])
            conf = float(cols[10])
        except ValueError:
            continue
        if level == 1:
            width, height = max(width, left + w), max(height, top + h)
            continue
        if level != 5:
            continue
        word = cols[11] if len(cols) > 11 else ""
        if conf < 0 or not word.strip():
            continue
        words.append({
            "block": int(cols[2]), "par": int(cols[3]), "line": int(cols[4]),
            "left": left, "top": top, "width": w, "height": h, "conf": conf, "text": word.strip(),
        })
    return width, height, words


def words_to_lines(words, scale):
    lines, order = {}, []
    for w in words:
        key = (w["block"], w["par"], w["line"])
        if key not in lines:
            lines[key] = []
            order.append(key)
        lines[key].append(w)
    out = []
    for key in order:
        ws = lines[key]
        x0 = min(w["left"] for w in ws) * scale
        y0 = min(w["top"] for w in ws) * scale
        x1 = max(w["left"] + w["width"] for w in ws) * scale
        y1 = max(w["top"] + w["height"] for w in ws) * scale
        bbox = [round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1)]
        out.append({
            "polygon": [[bbox[0], bbox[1]], [bbox[2], bbox[1]], [bbox[2], bbox[3]], [bbox[0], bbox[3]]],
            "bbox": bbox,
            "confidence": round(sum(w["conf"] for w in ws) / len(ws) / 100.0, 4),
            "text": " ".join(w["text"] for w in ws),
        })
    return out


def page_block(tsv_text, page, dpi):
    width, height, words = parse_tsv(tsv_text)
    scale = SURYA_DPI / float(dpi)
    return {
        "text_lines": words_to_lines(words, scale),
        "languages": ["en"],
        "image_bbox": [0.0, 0.0, round(width * scale, 1), round(height * scale, 1)],
        "page": page,
        "engine": "tesseract",
    }, words


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("tsv")
    ap.add_argument("--page", type=int, required=True)
    ap.add_argument("--dpi", type=int, default=300)
    ap.add_argument("--out")
    args = ap.parse_args(argv)
    with open(args.tsv, encoding="utf-8", errors="replace") as f:
        block, _ = page_block(f.read(), args.page, args.dpi)
    text = json.dumps(block, ensure_ascii=False)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
