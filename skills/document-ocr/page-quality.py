#!/usr/bin/env python3
"""Per-page quality gate for the tiered backend: is a page's cheap reading (its own text layer, or
tesseract) good enough to keep, or should Surya read it?

Inputs per page: the words the cheap reader returned (with tesseract's 0-100 confidence, or none
for a text layer) and, for rendered pages, ink statistics from the page image. Metrics:

  n_words     words read
  mean_conf   mean tesseract word confidence (0-100)
  low_share   share of words under LOW_WORD_CONF
  real_ratio  share of alphabetic tokens of 3+ letters that are real words (/usr/share/dict/words
              with simple suffix stripping; a shape heuristic when no word list is installed)
  ink         share of dark pixels on the page
  solid       share of those dark pixels that sit in fully dark tiles (a redaction bar or a
              blacked-out page is solid; text, line art and photos are not)

Verdicts: ok | below | redacted | blank, with the reasons that decided it. The thresholds were set
from pages that Surya had already read; how is in references/backends.md ("Tiered backend").

Usage (for checking one page by hand):
  page-quality.py <page.tsv> [--pgm page.pgm]
"""
import argparse
import json
import os
import re
import sys

# Gate thresholds -- see references/backends.md for how they were chosen and what they cost.
LOW_WORD_CONF = 60
MIN_MEAN_CONF = 88.0
MAX_LOW_SHARE = 0.10
MIN_REAL_RATIO = 0.60
MIN_ALPHA_FOR_RATIO = 8  # fewer alphabetic tokens than this and real_ratio is too noisy to use
MAX_UNCOVERED = 0.40
IMAGE_HEAVY_INK = 0.12
IMAGE_HEAVY_MAX_WORDS = 40
BLANK_INK = 0.003
REDACTED_INK = 0.95
REDACTED_SOLID = 0.95
REDACTED_MAX_WORDS = 60
# Text layers: a scanner's OCR layer or a stamped overlay sits on top of a full-page image.
FULL_PAGE_IMAGE_AREA = 0.5
TEXTLAYER_MIN_WORDS = 3
TEXTLAYER_VS_TESS_WORDS = 0.8
# A text layer that leaves more than this share of the page's ink outside its word boxes is
# missing text (outlined or vector lettering, a header stamped over a drawing). Ruled tables push
# the share up too, so this is looser than MAX_UNCOVERED.
TEXTLAYER_MAX_UNCOVERED = 0.5

DARK = 128
SUBSAMPLE = 4  # every 4th pixel of a 300 dpi render: 75 dpi is plenty for ink statistics
TILE = 8  # subsampled pixels, about a tenth of an inch
SOLID_TILE = 0.95

WORDS_PATH = "/usr/share/dict/words"
_DICT = None
TOKEN_RE = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)?")
VOWEL_RE = re.compile(r"[aeiouyAEIOUY]")


def dictionary():
    global _DICT
    if _DICT is None:
        words = set()
        if os.path.exists(WORDS_PATH):
            with open(WORDS_PATH, encoding="utf-8", errors="replace") as f:
                words = {w.strip().lower() for w in f if w.strip()}
        _DICT = words
    return _DICT


def _stems(t):
    yield t
    if t.endswith("'s"):
        t = t[:-2]
        yield t
    if t.endswith("ies"):
        yield t[:-3] + "y"
    if t.endswith("es"):
        yield t[:-2]
    if t.endswith("s"):
        yield t[:-1]
    if t.endswith("ed"):
        yield t[:-2]
        yield t[:-1]
        if len(t) > 4 and t[-3] == t[-4]:
            yield t[:-3]
    if t.endswith("ing"):
        yield t[:-3]
        yield t[:-3] + "e"
        if len(t) > 5 and t[-4] == t[-5]:
            yield t[:-4]
    for suf in ("ly", "er", "est", "al", "ment", "ness", "tion", "ation", "ity"):
        if t.endswith(suf) and len(t) > len(suf) + 2:
            yield t[: -len(suf)]
            yield t[: -len(suf)] + "e"


def shape_ok(tok):
    """Fallback when no word list exists: looks like a word (vowel, sane case, no long runs)."""
    if not VOWEL_RE.search(tok):
        return False
    if not (tok.islower() or tok.isupper() or tok.istitle()):
        return False
    if re.search(r"(.)\1\1", tok.lower()) or re.search(r"[^aeiouy]{5,}", tok.lower()):
        return False
    return True


def is_real_word(tok, words=None):
    words = dictionary() if words is None else words
    if not words:
        return shape_ok(tok)
    t = tok.lower()
    return any(s in words for s in _stems(t))


def text_metrics(words, confs=None):
    """words: list of strings; confs: matching 0-100 confidences, or None for a text layer."""
    alpha = [m.group(0) for w in words for m in TOKEN_RE.finditer(w)]
    alpha = [a for a in alpha if len(a) >= 3]
    real = sum(1 for a in alpha if is_real_word(a))
    m = {
        "n_words": len(words),
        "n_alpha": len(alpha),
        "real_ratio": round(real / len(alpha), 3) if alpha else None,
        "mean_conf": None,
        "low_share": None,
    }
    if confs:
        m["mean_conf"] = round(sum(confs) / len(confs), 1)
        m["low_share"] = round(sum(1 for c in confs if c < LOW_WORD_CONF) / len(confs), 3)
    return m


def read_pgm(path):
    with open(path, "rb") as f:
        data = f.read()
    if not data.startswith(b"P5"):
        raise ValueError(f"{path}: not a binary PGM")
    # Header: P5 <ws> width <ws> height <ws> maxval <single ws> pixels; comments are not emitted by
    # pdftoppm, so a plain token split is enough.
    fields, pos = [], 2
    while len(fields) < 3:
        while data[pos:pos + 1].isspace():
            pos += 1
        start = pos
        while not data[pos:pos + 1].isspace():
            pos += 1
        fields.append(int(data[start:pos]))
    width, height, _maxval = fields
    return width, height, data[pos + 1: pos + 1 + width * height]


_DARK_TABLE = bytes(1 if i < DARK else 0 for i in range(256))


def ink_metrics(pgm_path, boxes=None, subsample=SUBSAMPLE):
    """Ink statistics for a rendered page. boxes: word boxes [x0, y0, x1, y1] in the render's own
    pixels; with them, `uncovered` is the share of ink lying outside every word box (text the
    reader skipped, such as table cells, margin numbers or map labels, as well as rules and
    drawings). Solid tiles (redaction bars) are left out of it."""
    width, height, px = read_pgm(pgm_path)
    rows = [px[r * width:(r + 1) * width:subsample].translate(_DARK_TABLE)
            for r in range(0, height, subsample)]
    total = sum(len(r) for r in rows) or 1
    dark = sum(r.count(1) for r in rows)
    sw = len(rows[0]) if rows else 0
    ntx, nty = sw // TILE, len(rows) // TILE
    covered = None
    if boxes is not None:
        covered = [bytearray(ntx) for _ in range(nty)]
        span = subsample * TILE
        for x0, y0, x1, y1 in boxes:
            for ty in range(max(0, int(y0 // span)), min(nty, int(y1 // span) + 1)):
                row = covered[ty]
                for tx in range(max(0, int(x0 // span)), min(ntx, int(x1 // span) + 1)):
                    row[tx] = 1
    solid_dark = uncovered = 0
    full = TILE * TILE
    for ty in range(nty):
        band = rows[ty * TILE:(ty + 1) * TILE]
        for tx in range(ntx):
            n = sum(r[tx * TILE:(tx + 1) * TILE].count(1) for r in band)
            if not n:
                continue
            if n >= SOLID_TILE * full:
                solid_dark += n
            elif covered is not None and not covered[ty][tx]:
                uncovered += n
    out = {"ink": round(dark / total, 4), "solid": round(solid_dark / dark, 3) if dark else 0.0}
    if covered is not None:
        free = dark - solid_dark
        out["uncovered"] = round(uncovered / free, 3) if free > 0 else 0.0
    return out


def verdict(m, ink=None):
    """m: text_metrics(); ink: ink_metrics() or None. Returns (status, reasons)."""
    reasons = []
    n = m["n_words"]
    if ink is not None:
        if ink["ink"] < BLANK_INK and n <= 2:
            return "blank", ["no ink"]
        if ink["ink"] >= REDACTED_INK and ink["solid"] >= REDACTED_SOLID and n < REDACTED_MAX_WORDS:
            return "redacted", [f"solid dark area (ink {ink['ink']:.2f}, solid {ink['solid']:.2f})"]
        if ink["ink"] >= IMAGE_HEAVY_INK and n < IMAGE_HEAVY_MAX_WORDS:
            reasons.append(f"mostly ink, little text (ink {ink['ink']:.2f}, {n} words)")
        if ink.get("uncovered") is not None and ink["uncovered"] > MAX_UNCOVERED:
            reasons.append(f"{ink['uncovered']:.0%} of the ink is outside every word read")
    if n == 0:
        reasons.append("no words read")
    if m["mean_conf"] is not None and n and m["mean_conf"] < MIN_MEAN_CONF:
        reasons.append(f"mean confidence {m['mean_conf']:.0f}")
    if m["low_share"] is not None and n and m["low_share"] > MAX_LOW_SHARE:
        reasons.append(f"{m['low_share']:.0%} of words under {LOW_WORD_CONF}")
    if m["real_ratio"] is not None and m["n_alpha"] >= MIN_ALPHA_FOR_RATIO and m["real_ratio"] < MIN_REAL_RATIO:
        reasons.append(f"real-word ratio {m['real_ratio']:.2f}")
    return ("below" if reasons else "ok"), reasons


def textlayer_usable(tl, full_page_image, tess=None, ink=None):
    """Whether a page's own text layer can stand in for OCR. tl/tess: text_metrics() results.

    Without a full-page image the page is born-digital and its text layer is the text. Over a
    full-page image the layer came from a scanner or a stamp, so it is kept only when it reads
    about as much text as tesseract does and as many real words. ink: ink_metrics() of a render
    measured against the text layer's own word boxes."""
    if not full_page_image:
        if tl["n_words"] == 0:
            return False, "no text layer"
        if ink is not None and ink.get("uncovered", 0) > TEXTLAYER_MAX_UNCOVERED:
            return False, f"{ink['uncovered']:.0%} of the ink is outside the text layer"
        if tl["real_ratio"] is not None and tl["n_alpha"] >= MIN_ALPHA_FOR_RATIO and tl["real_ratio"] < MIN_REAL_RATIO:
            return False, f"text layer real-word ratio {tl['real_ratio']:.2f}"
        return True, "born-digital"
    if tess is None:
        return False, "scanned page; tesseract needed for comparison"
    if tl["n_words"] < TEXTLAYER_MIN_WORDS:
        return False, "text layer is only an overlay"
    if tl["n_words"] < TEXTLAYER_VS_TESS_WORDS * tess["n_words"]:
        return False, f"text layer has {tl['n_words']} words, tesseract {tess['n_words']}"
    tr, sr = tl["real_ratio"], tess["real_ratio"]
    if tr is not None and sr is not None and tr + 0.02 < sr:
        return False, f"text layer real-word ratio {tr:.2f} < tesseract {sr:.2f}"
    if tr is not None and tl["n_alpha"] >= MIN_ALPHA_FOR_RATIO and tr < MIN_REAL_RATIO:
        return False, f"text layer real-word ratio {tr:.2f}"
    return True, "scanner text layer agrees with tesseract"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("tsv")
    ap.add_argument("--pgm")
    args = ap.parse_args(argv)
    import importlib.util
    here = os.path.dirname(os.path.abspath(__file__))
    spec = importlib.util.spec_from_file_location("t2r", os.path.join(here, "tesseract-to-results.py"))
    t2r = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(t2r)
    with open(args.tsv, encoding="utf-8", errors="replace") as f:
        _, _, words = t2r.parse_tsv(f.read())
    m = text_metrics([w["text"] for w in words], [w["conf"] for w in words])
    ink = ink_metrics(args.pgm) if args.pgm else None
    status, reasons = verdict(m, ink)
    print(json.dumps({"metrics": m, "ink": ink, "status": status, "reasons": reasons}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
