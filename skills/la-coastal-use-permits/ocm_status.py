#!/usr/bin/env python3
"""OCM coastal use permit status reports: index, download, text (OCR when scanned), rows, search.

  ocm_status.py index  [--json]
  ocm_status.py fetch  --from YYYY-MM-DD [--to YYYY-MM-DD] [--verify-ocr] [--yes]
  ocm_status.py search [--from ...] [--to ...] [--applicant REGEX ...] [--cup P20260831 ...]
                       [--parish NAME ...] [--section issued|not-required|withdrawn|local-concern ...]
                       [--offline] [--verify-ocr] [--yes] [--json]
  ocm_status.py probe  --from YYYY-MM-DD --to YYYY-MM-DD [--max 5] [--json]
  ocm_status.py parse  FILE.txt [--json]          (rows from one text file; for checking the parser)

The semi-monthly reports are listed on https://www.denr.louisiana.gov/page/status-report. Filenames
follow no fixed rule (SR_10_16_2026.pdf covers 1-15 October; SR_01_22_2024.pdf covers 1-15 January;
2021 uses two-digit years), so files are found from that page, never guessed. Each report's period is
read from its own header, then from the index label.

WHAT THE REPORTS LIST, and what they don't: rows appear only under four headings: coastal use permits
not required (exempt, or covered by a Corps general permit), permits issued with conditions, applications
withdrawn, and local-concern applications. A state-concern application that is under review, waiting for
information or fee, or moved to enforcement appears only as a count in the summary table. So a pending
state-concern CUP is in no report until it is decided, and a search can show only that no CUP was
DECIDED for a name, or acknowledged as local concern, in the periods read. Every result says so.

Text: pdftotext when the file has a text layer (2021-2025); otherwise pdftoppm at 170 dpi and tesseract
--psm 6 (2026 files are image-only "Microsoft: Print To PDF"). --verify-ocr adds a second pass at 300 dpi
--psm 4 and lists CUP numbers that only one pass read. Text files mark pages "=== PAGE n ===".

PROBE: some reports are still on the server but missing from the index (on 2026-12-04, SR_04_16_2024.pdf,
16-31 March 2024, answered while the index stopped at 15 March 2024). `probe` guesses filenames for the
half-months the index leaves out, at most --max requests per run (default 5), one second apart. It names
each guess for a date from the period's last day to two weeks after, and remembers both hits (found.json,
merged into the index from then on) and misses (probed.json, never retried), so repeated runs walk forward.

Cache: ~/.cache/bayou/ocm-status/ (index page for a day; PDFs and text kept, since issued reports do not
change). Downloads are sequential, one second apart. A fetch of more than 60 new files stops with exit 3
unless --yes (about 0.1-0.9 MB each; the whole archive is under 100 MB).
Exit codes: 0 done (zero rows is a real answer), 2 bad arguments, 3 size guard, 4 OCR tools missing for a
scanned file with nothing else readable, 5 index page unreadable. Standard library plus poppler and tesseract.
"""
import argparse
import calendar
import datetime as dt
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request

INDEX_URL = "https://www.denr.louisiana.gov/page/status-report"
BASE = "https://www.denr.louisiana.gov"
UA = "Mozilla/5.0 (bayou-la-coastal-use-permits)"
CACHE = os.path.expanduser(os.environ.get("BAYOU_OCM_STATUS_CACHE", "~/.cache/bayou/ocm-status"))
INDEX_TTL = 86400
MAX_NEW = 60

SCOPE = ("OCM status reports list only decided state-concern CUPs (issued with conditions, not required, "
         "withdrawn) and local-concern applications. State-concern applications under review, waiting for "
         "information or fee, or changed to enforcement appear only as counts, so a pending CUP is not listed "
         "until it is decided. A miss means no decision or local-concern acknowledgement for that name in the "
         "periods read, not that no application exists.")

MONTHS = {m.upper(): i for i, m in enumerate(calendar.month_abbr) if m}
MONTHS.update({m.upper(): i for i, m in enumerate(calendar.month_name) if m})
MONTHS["SEPT"] = 9

# All 64 parishes, since inland applicants (a Caddo produce firm, a West Baton Rouge barge line) also appear.
# "ST. JOHN THE" and "ST. JOHN" catch the name wrapped onto two lines; regex alternation is tried longest first.
PARISHES = sorted({
    "ACADIA", "ALLEN", "ASCENSION", "ASSUMPTION", "AVOYELLES", "BEAUREGARD", "BIENVILLE", "BOSSIER", "CADDO",
    "CALCASIEU", "CALDWELL", "CAMERON", "CATAHOULA", "CLAIBORNE", "CONCORDIA", "DE SOTO", "DESOTO",
    "EAST BATON ROUGE", "EAST CARROLL", "EAST FELICIANA", "EVANGELINE", "FRANKLIN", "GRANT", "IBERIA",
    "IBERVILLE", "JACKSON", "JEFFERSON", "JEFFERSON DAVIS", "LAFAYETTE", "LAFOURCHE", "LASALLE", "LA SALLE",
    "LINCOLN", "LIVINGSTON", "MADISON", "MOREHOUSE", "NATCHITOCHES", "ORLEANS", "OUACHITA", "PLAQUEMINES",
    "POINTE COUPEE", "RAPIDES", "RED RIVER", "RICHLAND", "SABINE", "ST. BERNARD", "ST. CHARLES", "ST. HELENA",
    "ST. JAMES", "ST. JOHN THE BAPTIST", "ST. JOHN THE", "ST. JOHN", "ST. LANDRY", "ST. MARTIN", "ST. MARY",
    "ST. TAMMANY", "TANGIPAHOA", "TENSAS", "TERREBONNE", "UNION", "VERMILION", "VERMILLION", "VERNON",
    "WASHINGTON", "WEBSTER", "WEST BATON ROUGE", "WEST CARROLL", "WEST FELICIANA", "WINN", "OFFSHORE",
    "STATEWIDE"}, key=len, reverse=True)


def parish_re():
    alts = []
    for p in PARISHES:
        # OCR drops the period after ST or doubles spaces; "ST" may also read "ST,".
        alts.append(r"\s+".join(re.escape(w).replace(r"ST\.", r"ST[.,]?") for w in p.split()))
    one = "(?:%s)" % "|".join(alts)
    return "%s(?:\\s*(?:&|/|,|AND)\\s*%s)*" % (one, one)


PARISH = parish_re()
# A CUP number: P, then 8 digits; OCR may split one digit off ("P2026081 1"), read O for 0 or l/I for 1,
# or drop the P ("20250603" in SR_02_16_2026's first pass; only accepted right after a parish name).
CUP_TOKEN = re.compile(r"\bP\s?((?:[0-9OoIlS]\s?){7}[0-9OoIlS])(?![0-9A-Za-z])")
BARE_CUP = re.compile(r"\b(?:19|20)\d{6}\b")
CORPS = re.compile(r"\b(MVN|MVK|SWG|SWF)\s*[-–—]?\s*(\d{2,4})\s*[-–—]?\s*(\d{2,5})\s*[-–—]?\s*([A-Z]{1,3})?\b")
DATE = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")
# OCR puts stray dashes, "=" or "~" between the parish and the CUP column. The applicant can be lost
# entirely (a row that starts with the parish); such a row is kept and reported as a gap.
ROW = re.compile(r"^\s*(?:(?P<name>.*?\S)\s+)?(?P<parish>%s)[\s\u2014\u2013=~+-]+"
                 r"(?P<cup>(?:P\s?)?[12](?:[0-9OoIlS]\s?){6}[0-9OoIlS])(?![0-9A-Za-z])(?P<rest>.*)$" % PARISH, re.I)

SECTIONS = [  # (key, pattern on a heading line with no digits)
    ("not-required", re.compile(r"PERMITS?\s+NOT\s+REQUIRED", re.I)),
    ("issued", re.compile(r"PERMITS?\s+ISSUED\s+WITH\s+CONDITIONS\s+TO", re.I)),
    ("withdrawn", re.compile(r"APPLICATIONS?\s+WITHDRAWN", re.I)),
    ("local-concern", re.compile(r"LOCAL\s+CONCERN\s+PERMIT\s+APPLICATIONS", re.I)),
    ("denied", re.compile(r"PERMITS?\s+(?:DENIED|REVOKED)", re.I)),
]
SECTION_LABEL = {"not-required": "CUP not required (exempt or Corps general permit)",
                 "issued": "permit issued with conditions", "withdrawn": "application withdrawn",
                 "local-concern": "local-concern application acknowledged", "denied": "permit denied or revoked"}
# Heading-like lines that are not section headings: the preamble and the summary table's column heads.
NOT_HEADING = re.compile(r"FOLLOWING\s+REPORT|STATUS\s+OF\s+APPLICATION|APPLICATIONS\s+ACKNOWLEDGED|AND/OR\s+CORPS", re.I)
SUMMARY_END = re.compile(r"TOTAL\s+APPLICATIONS\s+ASSIGNED|CHANGED\s+TO\s+ENFORCEMENT", re.I)
NOISE = re.compile(r"\bPAGE\b|DEPARTMENT\s+OF|OFFICE\s+OF|NAME\s+PARISH|\bCUP\s?NO\b|\bCOENO\b|"
                   r"(?:JANUARY|FEBRUARY|MARCH|APRIL|MAY|JUNE|JULY|AUGUST|SEPTEMBER|OCTOBER|NOVEMBER|DECEMBER)\s+\d", re.I)
PERIOD = re.compile(r"\b(\d{1,2})[\s-]*([A-Za-z]{3,9})[\s-]*(\d{2,4})\s*[-–—]\s*(\d{1,2})[\s-]*([A-Za-z]{3,9})[\s-]*(\d{2,4})\b")
REPORT_DATE = re.compile(r"DATE:?\s*([A-Z]+)\s+(\d{1,2}),?\s+(\d{4})", re.I)


def log(msg):
    print(msg, file=sys.stderr)


# ---------- dates ----------

def ymd(d, mon, y, hint_year=None):
    m = MONTHS.get(mon.upper()) or MONTHS.get(mon.upper()[:3])
    if not m:
        return None
    y = int(y)
    if y < 100:
        y += 2000
    if hint_year and abs(y - hint_year) > 1:  # index labels carry typos ("15 NOV 1021")
        y = hint_year
    try:
        return dt.date(y, m, int(d))
    except ValueError:
        return None


def period_from(text, hint_year=None):
    m = PERIOD.search(text or "")
    if not m:
        return None, None
    a = ymd(m.group(1), m.group(2), m.group(3), hint_year)
    b = ymd(m.group(4), m.group(5), m.group(6), hint_year)
    if a and b and a <= b and (b - a).days <= 20:
        return a, b
    return None, None


def half_months(start, end):
    """Every half-month period (1-15, 16-end) overlapping start..end."""
    out, d = [], dt.date(start.year, start.month, 1)
    while d <= end:
        last = calendar.monthrange(d.year, d.month)[1]
        for a, b in ((d, d.replace(day=15)), (d.replace(day=16), d.replace(day=last))):
            if b >= start and a <= end:
                out.append((a, b))
        d = (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    return out


# ---------- index and files ----------

def http(url, timeout=90):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.geturl(), r.read()


def read_index(offline=False):
    path = os.path.join(CACHE, "index.html")
    fresh = os.path.exists(path) and time.time() - os.path.getmtime(path) < INDEX_TTL
    if not fresh and not offline:
        try:
            _, raw = http(INDEX_URL)
            os.makedirs(CACHE, exist_ok=True)
            with open(path, "wb") as f:
                f.write(raw)
        except Exception as exc:
            if not os.path.exists(path):
                raise SystemExit5("status-report index unreadable: %s" % exc)
            log("index page unreadable (%s); using the cached copy from %s"
                % (exc, dt.datetime.fromtimestamp(os.path.getmtime(path)).date()))
    if not os.path.exists(path):
        raise SystemExit5("no cached index page; run without --offline once")
    idx = parse_index(open(path, encoding="utf-8", errors="replace").read())
    have = {(e["folder"], e["file"].lower()) for e in idx}
    for e in load_json(FOUND).values():
        if (e["folder"], e["file"].lower()) not in have:
            idx.append(e)
    return sorted(idx, key=lambda e: (e["start"] or "%d-99" % e["folder"], e["file"]))


FOUND = os.path.join(CACHE, "found.json")    # reports found by probe that the index doesn't list
PROBED = os.path.join(CACHE, "probed.json")  # guessed URLs that returned no PDF


def load_json(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(obj, f, indent=1, sort_keys=True)
    os.replace(tmp, path)


def candidates(a, b):
    """Filenames a report for half-month a..b might carry: dated from b to b + 14 days, likeliest first."""
    days = [1, 0] + list(range(2, 15))
    out = []
    for k in days:
        d = b + dt.timedelta(days=k)
        out.append("SR_%02d_%02d_%d.pdf" % (d.month, d.day, d.year))
        if a.year <= 2021:
            out.append("SR_%02d_%02d_%02d.pdf" % (d.month, d.day, d.year % 100))
    return out


def probe(lo, hi, max_requests):
    """Guess filenames for half-months with no indexed report; returns a summary dict."""
    idx = read_index()
    spans = [dict(e, method="index") for e in idx if e["start"] and e["end"]]
    holes = coverage(spans, lo, hi)["missing_periods"]
    found, tried = load_json(FOUND), load_json(PROBED)
    known = {(e["folder"], e["file"].lower()) for e in idx}
    hits, misses, sent = [], [], 0
    for hole in holes:
        a, b = (dt.date.fromisoformat(x) for x in hole.split(" to "))
        for name in candidates(a, b):
            folder = a.year
            url = "%s/assets/OCM/PublicNotices/SR_%d/%s" % (BASE.replace("://", "://www."), folder, name)
            if (folder, name.lower()) in known or url in tried:
                continue
            if sent >= max_requests:
                break
            if sent:
                time.sleep(1)
            sent += 1
            try:
                final, raw = http(url)
            except Exception as exc:
                final, raw = str(exc), b""
            if "404error" in final or not raw.startswith(b"%PDF"):
                tried[url] = dt.date.today().isoformat()
                misses.append(name)
                continue
            e = {"file": name, "folder": folder, "url": url, "label": "found by probe", "start": None, "end": None}
            d, pdf, txt, _ = local_paths(e)
            os.makedirs(d, exist_ok=True)
            with open(pdf, "wb") as f:
                f.write(raw)
            extract(e)
            p = parse_text(open(txt).read())
            e.update(start=p["start"], end=p["end"], found=dt.date.today().isoformat())
            found["%d/%s" % (folder, name)] = e
            known.add((folder, name.lower()))
            hits.append({"file": name, "url": url, "start": p["start"], "end": p["end"], "rows": len(p["rows"])})
            break  # this half-month is answered; move to the next one
        if sent >= max_requests:
            break
    save_json(FOUND, found)
    save_json(PROBED, tried)
    left = coverage([dict(e, method="index") for e in read_index() if e["start"] and e["end"]], lo, hi)["missing_periods"]
    return {"requests": sent, "found": hits, "misses": misses, "still_missing": left}


class SystemExit5(Exception):
    pass


def parse_index(h):
    """One entry per distinct PDF under PublicNotices/SR_yyyy/, with the index label's period."""
    seen = {}
    for m in re.finditer(r'<a[^>]*href="([^"]*PublicNotices/SR_\d{4}/[^"]+\.pdf)"[^>]*>(.*?)</a>', h, re.S | re.I):
        href = html.unescape(m.group(1))
        url = urllib.parse.urljoin(BASE + "/", href)
        label = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", m.group(2))).replace("\xa0", " ").split())
        folder = int(re.search(r"SR_(\d{4})/", href).group(1))
        name = url.rsplit("/", 1)[1]
        # The page links some files twice, once with and once without "www."; one file, one entry.
        e = seen.setdefault((folder, name.lower()), {"file": name, "folder": folder, "url": url, "label": "",
                                                     "start": None, "end": None})
        if label and not e["label"]:
            a, b = period_from(label, folder)
            e.update(label=label, start=a.isoformat() if a else None, end=b.isoformat() if b else None)
    return sorted(seen.values(), key=lambda e: (e["start"] or "%d-99" % e["folder"], e["file"]))


def local_paths(e):
    d = os.path.join(CACHE, "SR_%d" % e["folder"])
    stem = e["file"][:-4]
    return d, os.path.join(d, e["file"]), os.path.join(d, stem + ".txt"), os.path.join(d, stem + ".meta.json")


def pass2_path(txt):
    return txt[:-4] + ".pass2.txt"


def download(e):
    d, pdf, _, _ = local_paths(e)
    os.makedirs(d, exist_ok=True)
    final, raw = http(e["url"])
    if "404error" in final or not raw.startswith(b"%PDF"):
        why = "listed on the index, but the site returned an error page instead of a PDF on %s" % dt.date.today()
        with open(pdf[:-4] + ".missing", "w") as f:
            f.write(why + "\n")
        raise RuntimeError(why)
    if os.path.exists(pdf[:-4] + ".missing"):
        os.remove(pdf[:-4] + ".missing")
    tmp = pdf + ".part"
    with open(tmp, "wb") as f:
        f.write(raw)
    os.replace(tmp, pdf)
    return len(raw)


def tools_ok():
    return all(shutil.which(t) for t in ("pdftoppm", "tesseract"))


def ocr_pages(pdf, dpi, psm):
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["pdftoppm", "-r", str(dpi), "-png", pdf, os.path.join(tmp, "p")], check=True,
                       capture_output=True, timeout=600)
        pngs = sorted((f for f in os.listdir(tmp) if f.endswith(".png")),
                      key=lambda f: int(re.search(r"-(\d+)\.png$", f).group(1)))
        pages = []
        for f in pngs:
            p = subprocess.run(["tesseract", os.path.join(tmp, f), "-", "--psm", str(psm)], capture_output=True,
                               text=True, timeout=300)
            if p.returncode != 0:
                raise RuntimeError("tesseract failed on %s page %s" % (os.path.basename(pdf), f))
            pages.append(p.stdout)
        return pages


def text_layer(pdf):
    p = subprocess.run(["pdftotext", "-layout", pdf, "-"], capture_output=True, text=True, timeout=300)
    if p.returncode != 0:
        raise RuntimeError("pdftotext failed: %s" % p.stderr.strip()[:200])
    pages = p.stdout.split("\f")
    if pages and not pages[-1].strip():
        pages.pop()
    return pages


def join_pages(pages):
    return "".join("=== PAGE %d ===\n%s\n" % (i, t.rstrip("\n")) for i, t in enumerate(pages, 1))


def extract(e, verify=False):
    """Text for one cached PDF; writes .txt and .meta.json beside it. Returns meta."""
    _, pdf, txt, meta_path = local_paths(e)
    meta = json.load(open(meta_path)) if os.path.exists(meta_path) else {}
    if os.path.exists(txt) and meta and (not verify or meta.get("method") != "ocr" or os.path.exists(pass2_path(txt))):
        return meta
    if not (os.path.exists(txt) and meta):
        pages = text_layer(pdf)
        method = "text layer"
        if sum(len(p.strip()) for p in pages) < 200:
            if not tools_ok():
                raise RuntimeError("scanned and pdftoppm/tesseract are not installed")
            pages = ocr_pages(pdf, 170, 6)
            method = "ocr"
        with open(txt, "w") as f:
            f.write(join_pages(pages))
        meta = {"method": method, "pages": len(pages), "extracted": dt.date.today().isoformat()}
        if method == "ocr":
            v = subprocess.run(["tesseract", "--version"], capture_output=True, text=True).stdout.split("\n")[0]
            meta["ocr"] = "pdftoppm 170 dpi, %s --psm 6" % v.strip()
    if verify and meta.get("method") == "ocr" and not os.path.exists(pass2_path(txt)):
        with open(pass2_path(txt), "w") as f:
            f.write(join_pages(ocr_pages(pdf, 300, 4)))
        meta["pass2"] = "pdftoppm 300 dpi, tesseract --psm 4"
        meta.pop("verify", None)
    with open(meta_path, "w") as f:
        json.dump(meta, f, indent=1)
    return meta


# ---------- parsing ----------

def norm_cup(tok):
    s = re.sub(r"\s", "", tok)
    s = s[1:] if s[:1] in "Pp" else s
    s = s.translate(str.maketrans("OoIlS", "00115"))
    if len(s) != 8 or not s.isdigit() or s[:2] not in ("19", "20"):
        return None
    return "P" + s


def norm_parish(p):
    p = " ".join(p.upper().replace(",", ".").split())
    p = re.sub(r"\bST\.?\s", "ST. ", p)
    p = p.replace("VERMILLION", "VERMILION")
    if p == "ST. JOHN THE" or p == "ST. JOHN":
        p = "ST. JOHN THE BAPTIST"
    return p


def corps_of(rest):
    m = CORPS.search(rest)
    if not m:
        return ""
    s = "%s-%s-%s" % (m.group(1), m.group(2), m.group(3))
    return s + ("-" + m.group(4) if m.group(4) else "-")


def looks_continuation(line):
    s = line.strip()
    if len(s) < 2 or NOISE.search(s) or re.search(r"\d", s):
        return False
    letters = [c for c in s if c.isalpha()]
    return len(letters) >= 2 and sum(c.isupper() for c in letters) / len(letters) >= 0.85


def parse_text(text, source=None):
    """Rows and gaps from one report's text. Rows carry section, page, applicant, parish, cup, corps, date."""
    rows, gaps = [], []
    section, page, in_summary = None, 0, False
    last = None        # the row a following continuation line may extend
    conts = 0
    report_date, start, end = None, None, None
    head = "\n".join(text.splitlines()[:30])
    m = REPORT_DATE.search(head)
    if m:
        report_date = ymd(m.group(2), m.group(1), m.group(3))
    start, end = period_from(head)
    for raw in text.splitlines():
        pm = re.match(r"=== PAGE (\d+) ===", raw)
        if pm:
            page, last, in_summary = int(pm.group(1)), None, False  # the summary table never spans pages
            continue
        line = raw.rstrip()
        if not line.strip():
            continue
        if re.search(r"CUMULATIVE\s+SUMMARY", line, re.I):
            in_summary, last = True, None
            continue
        if in_summary:
            if SUMMARY_END.search(line):
                in_summary = False
            if not CUP_TOKEN.search(line):
                continue
            in_summary = False
        if not re.search(r"\d", line):
            hit = next((k for k, rx in SECTIONS if rx.search(line)), None)
            if hit:
                section, last = hit, None
                continue
            if (re.fullmatch(r"\s*[A-Z][A-Z/&,. -]{11,}", line) and re.search(r"PERMIT|APPLICATION", line)
                    and not NOT_HEADING.search(line)):
                # A heading this parser doesn't know: its rows must not inherit the previous status.
                section, last = "unknown", None
                gaps.append("p.%d unrecognised heading: %s" % (page, line.strip()[:100]))
                continue
        r = ROW.match(line)
        if r and norm_cup(r.group("cup")):
            rest = r.group("rest")
            d = DATE.search(rest)
            row = {"section": section or "", "page": page, "applicant": " ".join((r.group("name") or "").split()),
                   "parish": norm_parish(r.group("parish")), "cup": norm_cup(r.group("cup")),
                   "corps": corps_of(rest), "date": ""}
            if d:
                try:
                    row["date"] = dt.date(int(d.group(3)), int(d.group(1)), int(d.group(2))).isoformat()
                except ValueError:
                    pass
            if not section:
                gaps.append("p.%d row before any section heading: %s" % (page, line.strip()[:100]))
            if not row["applicant"]:
                gaps.append("p.%d applicant not read for %s" % (page, row["cup"]))
            rows.append(row)
            last, conts = row, 0
            continue
        if CUP_TOKEN.search(line) or BARE_CUP.search(line) or re.search(r"\bP\s?2\s?0\d", line):
            gaps.append("p.%d line with a CUP number did not parse: %s" % (page, line.strip()[:100]))
            last = None
            continue
        if last is not None and conts < 2 and looks_continuation(line):
            extend(last, line.strip())
            conts += 1
            continue
        last = None
    for r in rows:
        r["corps"] = r["corps"].rstrip("-")
    return {"report_date": report_date.isoformat() if report_date else None,
            "start": start.isoformat() if start else None, "end": end.isoformat() if end else None,
            "rows": rows, "gaps": gaps}


def extend(row, s):
    """Fold a wrapped line into the row above: parish tail, Corps suffix, or applicant name."""
    words = s.split()
    if words and words[0].upper() == "BAPTIST" and row["parish"].startswith("ST. JOHN"):
        row["parish"] = "ST. JOHN THE BAPTIST"
        words = words[1:]
    # A Corps number broken after its last hyphen continues with its 2-3 letter office code, which OCR
    # sometimes reads in mixed case ("WLs").
    if words and row["corps"].endswith("-") and re.fullmatch(r"[A-Za-z]{2,3}[.,]?", words[-1]):
        row["corps"] += words.pop().strip(".,").upper()
    if words:
        row["applicant"] = (row["applicant"] + " " + " ".join(words)).strip()


# ---------- reports in a window ----------

def in_window(e, lo, hi):
    if e["start"] and e["end"]:
        return e["end"] >= lo and e["start"] <= hi
    return lo[:4] <= str(e["folder"]) <= hi[:4]  # undated label: decide after reading its header


def load_reports(lo, hi, offline=False, verify=False, yes=False):
    """Download (unless offline), extract and parse every report overlapping lo..hi."""
    entries = [e for e in read_index(offline) if in_window(e, lo, hi)]
    gaps, soft = [], []

    def missing(e):
        m = local_paths(e)[1][:-4] + ".missing"
        return m if os.path.exists(m) else None

    def fail(e, why):
        # A link with no period label whose file is gone is usually a duplicate of a labelled one
        # (SR_06_16_2026 beside SR_06_15_2026); it is a gap only if some half-month lacks a report.
        (gaps if e["start"] else soft).append("%s: %s" % (e["file"], why))

    todo, recent_miss = [], []
    for e in entries:
        if os.path.exists(local_paths(e)[1]):
            continue
        m = missing(e)
        if m and time.time() - os.path.getmtime(m) < 7 * 86400:
            recent_miss.append(e)  # retried weekly, not on every run
        else:
            todo.append(e)
    for e in recent_miss:
        fail(e, open(missing(e)).read().strip())
    if todo and not offline:
        if len(todo) > MAX_NEW and not yes:
            print("size guard: %d reports to download (about %d MB at up to 0.9 MB each); rerun with --yes"
                  % (len(todo), round(len(todo) * 0.9)), file=sys.stderr)
            sys.exit(3)
        log("downloading %d report(s), one per second" % len(todo))
        for i, e in enumerate(todo):
            try:
                download(e)
            except Exception as exc:
                fail(e, exc)
            if i < len(todo) - 1:
                time.sleep(1)
    elif todo:
        for e in todo:
            fail(e, open(missing(e)).read().strip() if missing(e) else "not in the cache (offline)")
    reports, ocr_missing = [], 0
    for e in entries:
        _, pdf, txt, _ = local_paths(e)
        if not os.path.exists(pdf):
            continue
        try:
            meta = extract(e, verify)
        except RuntimeError as exc:
            if "not installed" in str(exc):
                ocr_missing += 1
            gaps.append("%s: %s" % (e["file"], exc))  # downloaded but unread: always a gap
            continue
        p = parse_text(open(txt).read())
        verify_out = None
        if meta.get("method") == "ocr" and os.path.exists(pass2_path(txt)):
            # Compared as parsed rows, so a CUP read without its P in one pass still counts as read.
            first = {r["cup"] for r in p["rows"]}
            second = {r["cup"] for r in parse_text(open(pass2_path(txt)).read())["rows"]}
            verify_out = {"only_pass1": sorted(first - second), "only_pass2": sorted(second - first),
                          "agree": len(first & second)}
            # A row only the second pass read is still a row: a search must not miss it.
            p["rows"] += [dict(r, pass2_only=True) for r in parse_text(open(pass2_path(txt)).read())["rows"]
                          if r["cup"] in second - first]
        start, end = p["start"] or e["start"], p["end"] or e["end"]
        if start and end and not (end >= lo and start <= hi):
            continue
        reports.append({"file": e["file"], "url": e["url"], "label": e["label"], "start": start, "end": end,
                        "report_date": p["report_date"], "method": meta.get("method"), "pages": meta.get("pages"),
                        "verify": verify_out, "rows": p["rows"], "gaps": p["gaps"], "txt": txt})
    # Two files can carry one period (SR_06_15_2026 and SR_06_16_2026); keep both, coverage counts it once.
    reports.sort(key=lambda r: (r["start"] or "", r["file"]))
    if ocr_missing and not reports:
        print("\n".join(gaps), file=sys.stderr)
        print("scanned reports need pdftoppm (poppler) and tesseract", file=sys.stderr)
        sys.exit(4)
    return reports, gaps, soft


def coverage(reports, lo, hi):
    lo_d, hi_d = dt.date.fromisoformat(lo), dt.date.fromisoformat(hi)
    today = dt.date.today()
    spans = [(dt.date.fromisoformat(r["start"]), dt.date.fromisoformat(r["end"])) for r in reports if r["start"] and r["end"]]
    missing = []
    for a, b in half_months(lo_d, min(hi_d, today)):
        if b >= today - dt.timedelta(days=3):  # the report for a period is issued after it closes
            continue
        if not any(min(b, y) >= max(a, x) and (min(b, y) - max(a, x)).days >= 6 for x, y in spans):
            missing.append("%s to %s" % (a, b))
    first = min((s for s, _ in spans), default=None)
    last = max((e for _, e in spans), default=None)
    methods = {}
    for r in reports:
        methods[r["method"]] = methods.get(r["method"], 0) + 1
    return {"reports": len(reports), "first_period_start": first.isoformat() if first else None,
            "last_period_end": last.isoformat() if last else None, "methods": methods,
            "missing_periods": missing}


def place_key(s):
    s = re.sub(r"\bPARISH\b", "", (s or "").upper())
    s = re.sub(r"\bSAINT\b", "ST.", s).replace("VERMILLION", "VERMILION")
    return re.sub(r"[^A-Z]", "", s)


def search(reports, applicants=(), cups=(), parishes=(), sections=()):
    app_rx = [re.compile(r"\s*".join(map(re.escape, a.split())) if not re.search(r"[\\^$*+?()\[\]|]", a) else a, re.I)
              for a in applicants]
    cups = {norm_cup(c) or c.upper() for c in cups}
    pk = {place_key(p) for p in parishes}
    out = []
    for r in reports:
        for row in r["rows"]:
            if sections and row["section"] not in sections:
                continue
            if pk and not any(k and k in place_key(row["parish"]) for k in pk):
                continue
            named = app_rx or cups
            if named and not (any(rx.search(row["applicant"]) for rx in app_rx) or row["cup"] in cups):
                continue
            out.append(dict(row, report=r["file"], url=r["url"], period_start=r["start"], period_end=r["end"],
                            report_date=r["report_date"], method=r["method"],
                            status=SECTION_LABEL.get(row["section"], row["section"] or "unknown section")))
    return out


def result(reports, gaps, lo, hi, matches, a, soft=()):
    unparsed = [("%s %s" % (r["file"], g)) for r in reports for g in r["gaps"]]
    disagree = [("%s: only pass 1 %s, only pass 2 %s" % (r["file"], r["verify"]["only_pass1"], r["verify"]["only_pass2"]))
                for r in reports if r.get("verify") and (r["verify"]["only_pass1"] or r["verify"]["only_pass2"])]
    ocr = [r for r in reports if r["method"] == "ocr"]
    out = {"source": INDEX_URL, "window": {"from": lo, "to": hi}, "scope": SCOPE,
           "query": {"applicant": a.applicant or [], "cup": a.cup or [], "parish": a.parish or [], "section": a.section or []},
           "coverage": coverage(reports, lo, hi), "rows": matches, "gaps": list(gaps) + unparsed,
           "ocr_check": {"ocr_reports": len(ocr), "second_pass": sum(1 for r in ocr if r.get("verify")),
                         "disagreements": disagree},
           "reports": [{k: r[k] for k in ("file", "url", "start", "end", "report_date", "method", "pages")}
                       | {"rows": len(r["rows"])} for r in reports]}
    notes = []
    if soft:
        if out["coverage"]["missing_periods"]:
            out["gaps"] += list(soft)
        else:
            notes.append("unlabelled index link(s) gave no PDF (%s); every half-month in the window has a report"
                         % "; ".join(x.split(":")[0] for x in soft))
    for c in sorted({norm_cup(x) or x for x in (a.cup or [])}):
        if not any(m["cup"] == c for m in matches):
            notes.append("%s is not in any report read: not decided and not local concern in %s to %s, or still "
                         "pending as a state-concern application (pending applications are never listed)."
                         % (c, out["coverage"]["first_period_start"], out["coverage"]["last_period_end"]))
    out["notes"] = notes
    return out


def print_result(out):
    c = out["coverage"]
    for m in out["rows"]:
        print("%-10s %-24s %-9s %-24s %-38s %s%s" % (m["cup"], m["parish"][:24], (m["period_end"] or "")[:10],
                                                   m["section"], m["applicant"][:38], m["corps"],
                                                   (" withdrawn " + m["date"]) if m["date"] else ""))
    if c["reports"]:
        print("\n%d row(s). %d report(s), periods %s to %s (%s)." % (
            len(out["rows"]), c["reports"], c["first_period_start"], c["last_period_end"],
            ", ".join("%d %s" % (n, k) for k, n in c["methods"].items())))
    else:
        print("\nNo report on the index covers %s to %s yet (each is issued after its half-month closes)."
              % (out["window"]["from"], out["window"]["to"]))
    if c["missing_periods"]:
        print("Periods with no report on the index or in the cache: %s" % "; ".join(c["missing_periods"]))
    oc = out["ocr_check"]
    if oc["ocr_reports"]:
        print("OCR: %d scanned report(s), %d with a second pass%s" % (
            oc["ocr_reports"], oc["second_pass"], (", disagreements: " + "; ".join(oc["disagreements"])) if oc["disagreements"] else ""))
    for g in out["gaps"]:
        print("gap: %s" % g)
    for n in out["notes"]:
        print("note: %s" % n)
    print("scope: %s" % out["scope"])


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("index")
    i.add_argument("--json", action="store_true")
    i.add_argument("--offline", action="store_true")
    for name in ("fetch", "search"):
        s = sub.add_parser(name)
        s.add_argument("--from", dest="lo", required=(name == "fetch"))
        s.add_argument("--to", dest="hi")
        s.add_argument("--verify-ocr", action="store_true")
        s.add_argument("--yes", action="store_true")
        s.add_argument("--offline", action="store_true")
        s.add_argument("--json", action="store_true")
        s.add_argument("--applicant", action="append")
        s.add_argument("--cup", action="append")
        s.add_argument("--parish", action="append")
        s.add_argument("--section", action="append", choices=sorted(SECTION_LABEL))
    pr = sub.add_parser("probe")
    pr.add_argument("--from", dest="lo", required=True)
    pr.add_argument("--to", dest="hi", required=True)
    pr.add_argument("--max", type=int, default=5)
    pr.add_argument("--json", action="store_true")
    p = sub.add_parser("parse")
    p.add_argument("file")
    p.add_argument("--json", action="store_true")
    a = ap.parse_args()
    try:
        if a.cmd == "index":
            idx = read_index(a.offline)
            if a.json:
                print(json.dumps({"source": INDEX_URL, "reports": idx}, indent=1))
            else:
                for e in idx:
                    print("%s  %s to %s  %s" % (e["file"], e["start"], e["end"], e["label"] or "(no label)"))
            return 0
        if a.cmd == "probe":
            out = probe(a.lo, a.hi, max(1, min(a.max, 10)))
            if a.json:
                print(json.dumps(out, indent=1))
            else:
                for h in out["found"]:
                    print("found %s: %s to %s, %d rows" % (h["file"], h["start"], h["end"], h["rows"]))
                print("%d request(s); misses: %s" % (out["requests"], ", ".join(out["misses"]) or "none"))
                print("still missing: %s" % ("; ".join(out["still_missing"]) or "none"))
            return 0
        if a.cmd == "parse":
            out = parse_text(open(a.file, encoding="utf-8", errors="replace").read())
            if a.json:
                print(json.dumps(out, indent=1))
            else:
                for r in out["rows"]:
                    print("%-14s p.%-2d %-10s %-22s %-40s %s %s" % (r["section"], r["page"], r["cup"], r["parish"],
                                                               r["applicant"][:40], r["corps"], r["date"]))
                for g in out["gaps"]:
                    print("gap: %s" % g)
            return 0
        today = dt.date.today().isoformat()
        lo = a.lo or (dt.date.today() - dt.timedelta(days=365)).isoformat()
        hi = a.hi or today
        for v in (lo, hi):
            dt.date.fromisoformat(v)
        reports, gaps, soft = load_reports(lo, hi, a.offline, a.verify_ocr, a.yes)
        # fetch only fills the cache and reports coverage; search also lists the matching rows.
        matches = search(reports, a.applicant or (), a.cup or (), a.parish or (), a.section or ()) if a.cmd == "search" else []
        out = result(reports, gaps, lo, hi, matches, a, soft)
        if a.json:
            print(json.dumps(out, indent=1))
        else:
            print_result(out)
        return 0
    except SystemExit5 as exc:
        print(str(exc), file=sys.stderr)
        return 5
    except ValueError as exc:
        print("bad argument: %s" % exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
