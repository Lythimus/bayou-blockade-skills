#!/usr/bin/env python3
"""Read a company's investor filings for what it says about a project.

  sections  pull 10-K / 10-Q / S-1 items and print every passage naming the project terms
  eightk    list 8-Ks by item code (1.01 agreements, 2.03 debt, 2.06 impairments, 7.01 Reg FD)
  letters   list SEC staff comment letters (UPLOAD) and the company's replies (CORRESP)

`sections` needs the edgartools package (Python 3.11+); run it through uv:
  uv run --no-project --python 3.12 --with edgartools python -I investor_filings.py sections ...
`eightk` and `letters` use only the standard library.
"""
import argparse
import json
import re
import sys
import time
import urllib.request

SEC_UA = "BayouResearch research@example.com"

DEFAULT_ITEMS = {
    "10-K": ["Item 1", "Item 1A", "Item 3", "Item 7"],
    "10-Q": ["Part I, Item 2", "Part II, Item 1", "Part II, Item 1A"],
}

EIGHTK_ITEMS = {
    "1.01": "material agreement",
    "1.02": "agreement terminated",
    "2.01": "acquisition or disposition",
    "2.02": "results of operations",
    "2.03": "new debt obligation",
    "2.05": "exit or disposal costs",
    "2.06": "material impairment",
    "3.02": "unregistered equity sale",
    "5.02": "officer or director change",
    "7.01": "Reg FD disclosure (investor slides, press)",
    "8.01": "other events",
    "9.01": "exhibits",
}


def find_hits(text, terms, width=320, max_hits=5):
    """Return (term, excerpt) pairs, one per non-overlapping window, in document order.

    Matching is case-insensitive. Hits that fall inside an earlier excerpt are folded into it, so
    a paragraph naming both "Louisiana" and "Plaquemine" prints once.
    """
    if not text or not terms:
        return []
    pattern = re.compile("|".join(re.escape(t) for t in terms), re.I)
    hits, last_end = [], -1
    for m in pattern.finditer(text):
        if m.start() < last_end:
            continue
        start = max(0, m.start() - width)
        end = min(len(text), m.end() + width)
        excerpt = re.sub(r"\s+", " ", text[start:end]).strip()
        hits.append((m.group(0), ("… " if start else "") + excerpt + (" …" if end < len(text) else "")))
        last_end = end
        if len(hits) >= max_hits:
            break
    return hits


def pad_cik(cik):
    return str(int(str(cik).lstrip("CIK") or 0)).zfill(10)


def http_json(url):
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": SEC_UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except Exception as e:  # EDGAR returns transient 500s; a third failure is real
            if attempt == 2:
                raise
            print(f"retrying after {e}", file=sys.stderr)
            time.sleep(2)


def submissions_rows(sub, forms, since=None, items=None):
    """Rows from a submissions-API document, newest first, filtered by form, date and 8-K item."""
    recent = sub.get("filings", {}).get("recent", {})
    cik = str(int(sub.get("cik", 0)))
    keys = ("form", "filingDate", "accessionNumber", "primaryDocument", "items")
    cols = [recent.get(k, []) for k in keys]
    rows = []
    for form, date, acc, doc, its in zip(*cols):
        if form not in forms or (since and date < since):
            continue
        codes = [c for c in (its or "").split(",") if c]
        if items and not set(codes) & set(items):
            continue
        url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/{doc}"
        rows.append({"form": form, "filed": date, "accession": acc, "items": codes, "url": url})
    return rows


def cmd_eightk(a):
    sub = http_json(f"https://data.sec.gov/submissions/CIK{pad_cik(a.cik)}.json")
    print(f"# {sub.get('name')} (CIK {int(sub.get('cik', 0))})")
    wanted = a.items.split(",") if a.items else None
    for r in submissions_rows(sub, {"8-K", "8-K/A"}, a.since, wanted):
        labels = "; ".join(f"{c} {EIGHTK_ITEMS.get(c, '')}".strip() for c in r["items"])
        print(f"{r['filed']} | {r['form']} | {labels} | {r['url']}")
    note_older(sub)


def cmd_letters(a):
    sub = http_json(f"https://data.sec.gov/submissions/CIK{pad_cik(a.cik)}.json")
    print(f"# {sub.get('name')} (CIK {int(sub.get('cik', 0))})")
    for r in submissions_rows(sub, {"UPLOAD", "CORRESP"}, a.since):
        who = "SEC staff letter" if r["form"] == "UPLOAD" else "company reply"
        print(f"{r['filed']} | {r['form']} ({who}) | {r['url']}")
    note_older(sub)


def note_older(sub):
    older = sub.get("filings", {}).get("files", [])
    if older:
        names = ", ".join(f["name"] for f in older)
        print(f"(older filings are in https://data.sec.gov/submissions/{{{names}}})", file=sys.stderr)


def cmd_sections(a):
    try:
        from edgar import Company, set_identity
    except ImportError:
        sys.exit("sections needs edgartools: uv run --no-project --python 3.12 --with edgartools "
                 "python -I investor_filings.py sections ...")
    set_identity(SEC_UA)
    company = Company(int(a.company) if a.company.isdigit() else a.company)
    print(f"# {company.name} (CIK {company.cik})")
    # amendments=False: a 10-K/A is often only Part III or one exhibit, and would hide the full report
    filings = company.get_filings(form=a.form, amendments=False)
    if a.since:
        filings = filings.filter(date=f"{a.since}:")
    if a.items is None:
        items = DEFAULT_ITEMS.get(a.form)
    else:
        items = [i.strip() for i in a.items.split(";") if i.strip()]
    chosen = list(filings.head(a.n)) if filings else []
    if not chosen:
        print(f"no {a.form} filed{' since ' + a.since if a.since else ''} (amendments excluded; "
              f"for an IPO try 424B4, the final prospectus)")
    for f in chosen:
        url = f"https://www.sec.gov/Archives/edgar/data/{company.cik}/{f.accession_no.replace('-', '')}/{f.primary_document}"
        print(f"\n## {f.form} filed {f.filing_date} | accession {f.accession_no} | {url}")
        searched_full = False
        obj = f.obj() if items else None
        for item in items or []:
            text = obj.get(item) if hasattr(obj, "get") else None
            if not text:
                print(f"### {item}: the parser did not find this item")
                searched_full = True
                continue
            hits = find_hits(text, a.terms, a.width, a.max)
            print(f"### {item} ({len(text):,} chars): {len(hits)} passage(s)")
            for term, excerpt in hits:
                print(f"- [{term}] {excerpt}")
        if searched_full or not items:
            hits = find_hits(f.text(), a.terms, a.width, a.max)
            print(f"### full text: {len(hits)} passage(s)")
            for term, excerpt in hits:
                print(f"- [{term}] {excerpt}")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sections", help="term passages in a filing's items")
    s.add_argument("company", help="ticker or CIK (a CIK for any filer without a ticker)")
    s.add_argument("terms", nargs="+", help="project, site, parish or program terms")
    s.add_argument("--form", default="10-K", help="10-K, 10-Q, S-1, 424B4, 20-F … (default 10-K)")
    s.add_argument("--n", type=int, default=1, help="how many of the newest filings (default 1)")
    s.add_argument("--since", help="YYYY-MM-DD")
    s.add_argument("--items", help='";"-separated item names; "" searches only the full text')
    s.add_argument("--width", type=int, default=320, help="characters of context each side")
    s.add_argument("--max", type=int, default=5, help="passages per item")
    s.set_defaults(fn=cmd_sections)
    for name, fn, hlp in (("eightk", cmd_eightk, "8-Ks with item codes"),
                          ("letters", cmd_letters, "SEC comment letters and replies")):
        e = sub.add_parser(name, help=hlp)
        e.add_argument("cik")
        e.add_argument("--since", help="YYYY-MM-DD")
        if name == "eightk":
            e.add_argument("--items", help="comma-separated item codes, e.g. 1.01,2.03,2.06")
        e.set_defaults(fn=fn)
    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
