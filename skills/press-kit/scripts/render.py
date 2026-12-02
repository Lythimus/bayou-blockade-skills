#!/usr/bin/env python3
"""Render a press-kit flyer, door hanger or church-bulletin insert to print HTML and,
with Chrome installed, to PDF. Stdlib only.

Usage:
  render.py flyer.md [--out flyer.pdf] [--html-only] [--no-sources]

The page size follows the piece: flyer = US letter, door-hanger = 4.25 x 11 in with a
cut guide for the knob hole, church-bulletin = half letter. The "Facts used" lines
print small at the foot as "Sources", unless --no-sources.

Fonts are system fonts only, so nothing is fetched at print time. Arial and Helvetica
Neue carry the Vietnamese and Spanish diacritics on macOS and Windows; check a
translated proof by eye anyway.
"""
import argparse
import html
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kit_lint  # noqa: E402

TEMPLATE = os.path.join(HERE, "..", "templates", "print.html")
PAGES = {"flyer": "8.5in 11in", "door-hanger": "4.25in 11in", "church-bulletin": "5.5in 8.5in"}
CHROME = ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
          "google-chrome", "chromium", "chromium-browser"]


def inline(s):
    s = html.escape(s, quote=False)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", s)
    return s


def md_to_html(body):
    """The small subset pieces use: #/## headings, paragraphs, '- ' lists, hard line breaks."""
    out, para, items = [], [], []

    def flush():
        if para:
            out.append("<p>" + "<br>".join(inline(x) for x in para) + "</p>")
            para.clear()
        if items:
            out.append("<ul>" + "".join(f"<li>{inline(x)}</li>" for x in items) + "</ul>")
            items.clear()

    for line in body.strip().splitlines():
        s = line.strip()
        if not s:
            flush()
            continue
        h = re.match(r"(#{1,3})\s+(.*)", s)
        if h:
            flush()
            n = len(h.group(1))
            out.append(f"<h{n}>{inline(h.group(2))}</h{n}>")
        elif re.match(r"[-*]\s+", s):
            if para:
                flush()
            items.append(re.sub(r"^[-*]\s+", "", s))
        else:
            if items:
                flush()
            para.append(s)
    flush()
    return "\n".join(out)


def build(path, sources=True):
    meta, body, facts, _ = kit_lint.split_piece(kit_lint.read(path))
    kind = meta.get("piece", "flyer")
    if kind not in PAGES:
        raise SystemExit(f"{path}: render handles {', '.join(PAGES)}, not {kind!r}")
    lang = meta.get("lang", "en")
    src = ""
    if sources and facts:
        src = '<footer class="sources"><b>Sources:</b> ' + "; ".join(inline(f) for f in facts) + "</footer>"
    draft = "" if meta.get("reviewed_by") or lang == "en" else \
        '<div class="draft">DRAFT TRANSLATION — not yet checked by a fluent reader</div>'
    page = kit_lint.read(TEMPLATE)
    return (page.replace("{{lang}}", html.escape(lang)).replace("{{kind}}", kind)
            .replace("{{page}}", PAGES[kind]).replace("{{draft}}", draft)
            .replace("{{body}}", md_to_html(body)).replace("{{sources}}", src))


def chrome():
    for c in CHROME:
        p = c if os.path.isabs(c) else shutil.which(c)
        if p and os.path.exists(p):
            return p
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("piece")
    ap.add_argument("--out")
    ap.add_argument("--html-only", action="store_true")
    ap.add_argument("--no-sources", action="store_true")
    a = ap.parse_args(argv)
    page = build(a.piece, sources=not a.no_sources)
    stem = os.path.splitext(a.out or a.piece)[0]
    html_path = stem + ".html"
    with open(html_path, "w", encoding="utf-8") as fh:
        fh.write(page)
    print(html_path)
    if a.html_only:
        return 0
    exe = chrome()
    if not exe:
        print("Chrome not found: open the HTML and print to PDF", file=sys.stderr)
        return 0
    pdf = stem + ".pdf"
    with tempfile.TemporaryDirectory() as prof:
        r = subprocess.run([exe, "--headless", "--disable-gpu", f"--user-data-dir={prof}",
                            "--no-pdf-header-footer", f"--print-to-pdf={os.path.abspath(pdf)}",
                            "file://" + os.path.abspath(html_path)],
                           capture_output=True, text=True, timeout=120)
    if r.returncode != 0 or not os.path.exists(pdf):
        print(f"Chrome failed: {r.stderr[-400:]}", file=sys.stderr)
        return 2
    print(pdf)
    return 0


if __name__ == "__main__":
    sys.exit(main())
