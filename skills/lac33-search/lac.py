#!/usr/bin/env python3
"""Louisiana Administrative Code lookups from the Office of the State Register's DOCX compilations.

Standard library only. Covers Title 33 (Environmental Quality) and Title 43 (Natural Resources,
including the coastal use permit rules at LAC 43:I.Chapter 7). Downloads are cached under
~/.cache/bayou/lac/ and the State Register page is re-read once a day, because the media URLs carry
a hash that changes on every re-upload.

  lac.py volumes [33|43]                    compilations, their Parts and edition labels
  lac.py section 43:I.723.C.6               one section, or one subsection path inside it
  lac.py search 43:I "beneficial use"       keyword hits, each with its section and subsection path
  lac.py section 33:I.317                   any title and Part the page lists works the same way
"""

import argparse
import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.request
import zipfile

OSR_PAGE = "https://www.doa.la.gov/doa/osr/louisiana-administrative-code/"
BASE = "https://www.doa.la.gov"
CACHE = os.path.expanduser("~/.cache/bayou/lac")
PAGE_TTL = 24 * 3600
UA = {"User-Agent": "Mozilla/5.0 (bayou lac lookup)"}

# Subsection depth by the compilation's own paragraph styles. Labels are read from the text;
# the style only decides depth, because unlabeled continuation paragraphs share these styles.
DEPTH = {"A": 1, "1": 2, "a0": 3, "a1": 3, "i0": 4, "i": 4}
LABEL = re.compile(r"^(\(?[A-Za-z0-9]{1,5}\)?)\.\s*")
ROMAN = re.compile(r"^[ivxlc]+$")


def die(msg, code=2):
    print("error: %s" % msg, file=sys.stderr)
    sys.exit(code)


def fetch(url, timeout=90):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def osr_page():
    os.makedirs(CACHE, exist_ok=True)
    path = os.path.join(CACHE, "osr-page.html")
    if not os.path.exists(path) or time.time() - os.path.getmtime(path) > PAGE_TTL:
        data = fetch(OSR_PAGE)
        with open(path, "wb") as fh:
            fh.write(data)
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def volumes(title=None):
    """Rows of the State Register table: label, parts covered, edition label, absolute DOCX URL."""
    out = []
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", osr_page(), re.S):
        m = re.search(r'href="(/media/[^"]+/((\d+)v[^"/]*)\.docx)"', row)
        if not m:
            continue
        cells = [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", c))).strip()
                 for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
        cells = [c for c in cells if c]
        label = cells[0] if cells else m.group(2)
        edition = next((c for c in cells[1:] if re.search(r"(19|20)\d\d", c)), "")
        t = int(m.group(3))
        if title and t != int(title):
            continue
        pm = re.match(r"Title\s+\d+\s*:\s*([IVXLC,\s]+?)(?:,?\s+[A-Z][a-z]|$)", label)
        parts = [p.strip() for p in pm.group(1).split(",") if p.strip()] if pm else []
        out.append({"title": t, "file": m.group(2), "label": label, "parts": parts, "edition": edition,
                    "url": BASE + m.group(1)})
    return out


def volume_for(title, part):
    vols = volumes(title)
    for v in vols:
        if part in v["parts"]:
            return v
    die("no compilation on the State Register page lists LAC %s:%s; run `volumes %s`" % (title, part, title), 3)


def load_docx(v):
    os.makedirs(CACHE, exist_ok=True)
    key = hashlib.sha1(v["url"].encode()).hexdigest()[:10]
    path = os.path.join(CACHE, "%s-%s.docx" % (v["file"], key))
    if not os.path.exists(path):
        print("downloading %s (%s) ..." % (v["file"], v["url"]), file=sys.stderr)
        data = fetch(v["url"], timeout=180)
        with open(path, "wb") as fh:
            fh.write(data)
    return path


def paragraphs(path):
    """(style, text) for each body paragraph, with field codes (PAGEREF, XE index entries) removed."""
    xml = zipfile.ZipFile(path).read("word/document.xml").decode("utf-8", "replace")
    out = []
    for p in re.findall(r"<w:p[ >].*?</w:p>", xml, re.S):
        st = re.search(r'<w:pStyle w:val="([^"]+)"', p)
        st = st.group(1) if st else ""
        if st.startswith("TOC"):
            continue
        p = re.sub(r"<w:instrText[^>]*>.*?</w:instrText>", "", p, flags=re.S)
        p = re.sub(r"<w:tab/>", " ", p)
        t = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", p))).strip()
        if t:
            out.append((st, t))
    return out


def sections(paras):
    """Index of body sections: {(part, number): [list of (style, text)]}, scoped by the latest Part heading.

    Section numbers repeat across Parts bundled in one compilation (43v01-06 has a 723 in Part I and
    another in Part V), so the Part heading that precedes a section is part of its key.
    """
    idx, part, cur = {}, None, None
    for st, t in paras:
        body_style = st in DEPTH or st in ("AuthorityNote", "HistoricalNote")
        pm = re.match(r"^Part\s+([IVXLC]+)\b", t)
        heading = not body_style and (
            st.startswith(("Part", "Title", "Chapter", "Subchapter", "Subpart"))
            or re.match(r"^(Part\s+[IVXLC]+\b|Chapter\s+\d+|Subchapter\s+[A-Z]\b|Subpart\s+\d+)", t))
        if heading:
            if pm:
                part = pm.group(1)
            cur = None
            continue
        sm = re.match(r"^§\s*(\d+(?:\.\d+)?)(?:\.|\s)", t)
        if sm and not body_style:
            cur = idx.setdefault((part, sm.group(1)), [])
            if cur:
                # A second body section with the same Part and number: keep both, marked.
                cur.append(("Section", "[duplicate heading in compilation] " + t))
            else:
                cur.append((st, t))
            continue
        if cur is not None:
            cur.append((st, t))
    return idx


def label_of(st, t):
    """(depth, [labels]) for a labelled paragraph, else None.

    The first item of a nested list is printed with both labels ("a.i. An application ..."), so a
    second label directly after the first opens the next level in the same paragraph.
    """
    m = LABEL.match(t)
    if not m or st not in DEPTH:
        return None
    raw = m.group(1)
    labs = [raw.strip("()")]
    d = DEPTH[st]
    # A paragraph styled as a letter level but labelled "ii." is a roman item, one level down.
    if d == 3 and ROMAN.match(labs[0]) and len(labs[0]) > 1:
        d = 4
    # LAC nesting runs A. > 1. > a. > i. > (a) > (i); the parenthesized levels reuse the a./i. styles.
    if raw.startswith("("):
        d = 6 if ROMAN.match(labs[0]) and len(labs[0]) > 1 else 5
        labs = ["(%s)" % labs[0]]
    m2 = LABEL.match(t[m.end():])
    if m2 and len(m2.group(1)) <= 4 and (ROMAN.match(m2.group(1)) if d == 3 else m2.group(1).isalpha() if d == 2 else False):
        labs.append(m2.group(1))
    return d, labs


def with_paths(body):
    """Attach the subsection path (e.g. C.6.a) to each paragraph after the heading."""
    stack, out = [], []
    for st, t in body[1:]:
        lv = label_of(st, t)
        if lv:
            d, labs = lv
            stack = stack[:d - 1] + labs
        if st in ("AuthorityNote", "HistoricalNote"):
            stack = []
        out.append((".".join(stack), st, t))
    return out


def parse_cite(cite):
    m = re.fullmatch(r"\s*(?:LAC\s*)?(\d+)\s*:\s*([IVXLC]+)(?:\s*\.\s*(\d+(?:\.\d+)?(?:\.\(?[A-Za-z0-9]+\)?)*))?\s*", cite, re.I)
    if not m:
        die("cite like 43:I.723.C.6 or 33:III.501 (got %r)" % cite)
    title, part, rest = int(m.group(1)), m.group(2).upper(), m.group(3)
    sec, sub = None, []
    if rest:
        bits = rest.split(".")
        sec = bits[0]
        # "1101.1" may be a decimal section or section 1101, paragraph 1; cmd_section decides by lookup.
        sub = bits[1:]
    return title, part, sec, sub


def load(title, part):
    v = volume_for(title, part)
    return v, sections(paragraphs(load_docx(v)))


def cmd_volumes(args):
    rows = volumes(args.title)
    if args.json:
        json.dump(rows, sys.stdout, indent=1)
        print()
        return
    for v in rows:
        print("%-10s %-14s parts %-22s %s" % (v["file"], v["edition"], ",".join(v["parts"]) or "?", v["url"]))
        print("           %s" % v["label"])


def cmd_section(args):
    title, part, sec, sub = parse_cite(args.cite)
    if not sec:
        die("give a section number, e.g. %d:%s.723" % (title, part))
    v, idx = load(title, part)
    body = idx.get((part, sec))
    if body is None and sub and re.fullmatch(r"\d+", sub[0]) and (part, sec + "." + sub[0]) in idx:
        sec, sub = sec + "." + sub[0], sub[1:]
        body = idx[(part, sec)]
    if body is None:
        near = sorted((s for p, s in idx if p == part), key=lambda s: float(s))
        die("LAC %d:%s.%s not found in %s; Part %s sections run %s to %s"
            % (title, part, sec, v["file"], part, near[0] if near else "?", near[-1] if near else "?"), 3)
    rows = with_paths(body)
    want = ".".join(sub)
    if want:
        keep = [r for r in rows if r[0] == want or r[0].startswith(want + ".")]
        if not keep:
            labels = sorted({r[0].split(".")[0] for r in rows if r[0]})
            die("no subsection %s in LAC %d:%s.%s (top-level labels: %s)" % (want, title, part, sec, ", ".join(labels)), 3)
        notes = [r for r in rows if r[1] in ("AuthorityNote", "HistoricalNote")]
        rows = keep + notes
    cite = "LAC %d:%s.%s%s" % (title, part, sec, ("." + want) if want else "")
    res = {"cite": cite, "heading": body[0][1], "compilation": v["file"], "edition": v["edition"], "url": v["url"],
           "paragraphs": [{"path": p, "text": t} for p, _, t in rows]}
    if args.json:
        json.dump(res, sys.stdout, indent=1)
        print()
        return
    print("%s  (%s edition, %s)" % (cite, v["edition"] or "?", v["url"]))
    print(body[0][1])
    for p, st, t in rows:
        print(("  [%s] " % p if p and LABEL.match(t) else "  ") + t)


def cmd_search(args):
    title, part, sec, _ = parse_cite(args.scope)
    v, idx = load(title, part)
    pat = re.compile(re.escape(args.text), re.I) if not args.regex else re.compile(args.text, re.I)
    hits = []
    for (p, s), body in idx.items():
        if p != part or (sec and s != sec):
            continue
        if pat.search(body[0][1]):
            hits.append(("LAC %d:%s.%s" % (title, p, s), body[0][1], body[0][1]))
        for path, st, t in with_paths(body):
            if pat.search(t):
                hits.append(("LAC %d:%s.%s%s" % (title, p, s, ("." + path) if path else ""), body[0][1], t))
    hits.sort(key=lambda h: [float(x) if re.fullmatch(r"\d+(\.\d+)?", x) else 0 for x in [h[0].split(".")[1]]])
    if args.json:
        json.dump({"scope": args.scope, "text": args.text, "compilation": v["file"], "edition": v["edition"],
                   "url": v["url"], "hits": [{"cite": c, "section": h, "text": t} for c, h, t in hits]}, sys.stdout, indent=1)
        print()
        return
    print("%d hit(s) for %r in LAC %d:%s%s (%s, %s edition)" % (len(hits), args.text, title, part, ("." + sec) if sec else "",
                                                             v["file"], v["edition"] or "?"))
    for c, h, t in hits[:args.limit]:
        m = pat.search(t)
        a, b = max(0, m.start() - 140), min(len(t), m.end() + 140)
        print("  %-24s %s%s%s" % (c, "…" if a else "", t[a:b], "…" if b < len(t) else ""))
    if len(hits) > args.limit:
        print("  … %d more; raise --limit%s" % (len(hits) - args.limit,
              "" if sec else " or narrow the scope to one section (e.g. %d:%s.723)" % (title, part)))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("volumes")
    s.add_argument("title", nargs="?", type=int)
    s = sub.add_parser("section")
    s.add_argument("cite", help="e.g. 43:I.723.C.6, 33:I.317")
    s = sub.add_parser("search")
    s.add_argument("scope", help="title:part, or title:part.section to search one section (43:I, 43:I.723)")
    s.add_argument("text")
    s.add_argument("--regex", action="store_true")
    s.add_argument("--limit", type=int, default=40)
    for p in sub.choices.values():
        p.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    args = ap.parse_args()
    {"volumes": cmd_volumes, "section": cmd_section, "search": cmd_search}[args.cmd](args)


if __name__ == "__main__":
    main()
