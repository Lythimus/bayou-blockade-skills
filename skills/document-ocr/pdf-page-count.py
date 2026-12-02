#!/usr/bin/env python3
"""Print a PDF's page count, or 0 when it can't be determined.

Tries, in order: pypdfium2 (a Surya dependency, present when run with the Surya env's python),
poppler's pdfinfo, then a raw count of /Type /Page objects. The raw count misses pages kept in
compressed object streams, so it is only a last resort; a caller treats 0 as "unknown" and runs
the document whole rather than guessing chunk boundaries.

Usage: pdf-page-count.py <file.pdf>
"""
import re
import shutil
import subprocess
import sys


def count_pypdfium2(path):
    try:
        import pypdfium2
    except ImportError:
        return 0
    try:
        doc = pypdfium2.PdfDocument(path)
        try:
            return len(doc)
        finally:
            doc.close()
    except Exception:
        return 0


def count_pdfinfo(path):
    exe = shutil.which("pdfinfo")
    if not exe:
        return 0
    try:
        out = subprocess.run([exe, path], capture_output=True, text=True, timeout=60).stdout
    except (OSError, subprocess.SubprocessError):
        return 0
    m = re.search(r"^Pages:\s+(\d+)", out, re.MULTILINE)
    return int(m.group(1)) if m else 0


def count_raw(path):
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return 0
    # /Type /Pages is the page tree, not a page.
    return len(re.findall(rb"/Type\s*/Page(?![a-zA-Z])", data))


def page_count(path):
    for fn in (count_pypdfium2, count_pdfinfo, count_raw):
        n = fn(path)
        if n > 0:
            return n
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    print(page_count(sys.argv[1]))
