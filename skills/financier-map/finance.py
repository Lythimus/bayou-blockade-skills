#!/usr/bin/env python3
"""Map the lenders, agents, federal awards and export-credit agencies behind a project.

    finance.py edgar <name> [--from YYYY] [--to YYYY] [--max 200]
    finance.py parties <exhibit-url|file> [--borrower NAME] [--append FINANCIERS.md [--source URL]]
    finance.py usaspending <search text> [--exact NAME ...] [--uei UEI ...] [--state LA]
    finance.py eca [--grep TERM ...] [--all] [--only exim|jbic|ksure]

Output is CSV on stdout (or --json); counts and caveats go to stderr. Standard library only.
The row schema these commands fill is in SKILL.md ("Row schema").
"""
import argparse
import csv
import datetime as dt
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

SEC_UA = "BayouResearch research@example.com"
BROWSER_UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/130.0 Safari/537.36")

EXIM_URL = "https://www.exim.gov/policies/exim-bank-and-environment/pending-transactions"
JBIC_URL = "https://www.jbic.go.jp/en/business-areas/environment/projects/project.html"
KSURE_URL = "https://ksure.or.kr/rh-en/bbs/i-681/list.do"
EFTS_URL = "https://efts.sec.gov/LATEST/search-index"
USAS_URL = "https://api.usaspending.gov/api/v2/search/spending_by_award/"

# EFTS ignores parentheses, so "X" ("A" OR "B") returns nothing: one query per phrase, merged.
EDGAR_PHRASES = ["Collateral Agent", "Administrative Agent", "Credit Agreement",
                 "Common Terms Agreement", "Indenture", "Lead Arranger"]


def log(*a):
    print(*a, file=sys.stderr)


def http(url, ua=BROWSER_UA, body=None, tries=3):
    data = None
    headers = {"User-Agent": ua}
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, data=data, headers=headers)
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            # EFTS returns an occasional transient 500; 4xx other than 429 is permanent.
            if e.code in (429, 500, 502, 503, 504) and i < tries - 1:
                last = e
                time.sleep(2 * (i + 1))
                continue
            if e.code == 400:
                raise SystemExit(f"HTTP 400 from {url}: {e.read()[:300]!r}")
            raise
        except urllib.error.URLError as e:
            last = e
            time.sleep(2 * (i + 1))
    raise SystemExit(f"request failed: {url}: {last}")


def decode(raw):
    """UTF-8 first: EDGAR exhibits rarely declare a charset, and a latin-1 read garbles
    names such as LANDESBANK BADEN-WÜRTTEMBERG into fragments the parser then clips."""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def flat(s):
    s = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", s)
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def emit(rows, fields, as_json):
    if as_json:
        json.dump(rows, sys.stdout, indent=1, ensure_ascii=False)
        print()
        return
    w = csv.DictWriter(sys.stdout, fieldnames=fields, extrasaction="ignore")
    w.writeheader()
    for r in rows:
        w.writerow(r)


# ---------------------------------------------------------------- edgar

def efts_query(name, phrase, start, end, size_cap):
    q = f'"{name}" "{phrase}"'
    hits, frm = [], 0
    while True:
        qs = urllib.parse.urlencode({"q": q, "dateRange": "custom", "startdt": start,
                                     "enddt": end, "from": frm})
        d = json.loads(http(f"{EFTS_URL}?{qs}", ua=SEC_UA))
        page = d.get("hits", {}).get("hits", [])
        hits += page
        total = d.get("hits", {}).get("total", {}).get("value", 0)
        frm += len(page)
        if not page or frm >= total or frm >= size_cap:
            return hits, total


def keep_hit(src):
    ft = (src.get("file_type") or "").upper()
    if ft.startswith("EX-10") or ft.startswith("EX-4"):
        return True
    items = src.get("items") or []
    return (src.get("form") or "").startswith("8-K") and any(i in ("1.01", "2.03") for i in items)


def hit_row(h, phrases):
    s = h["_source"]
    adsh, _, fname = h["_id"].partition(":")
    cik = (s.get("ciks") or ["0"])[0].lstrip("0") or "0"
    filer = re.sub(r"\s+\(CIK \d+\)$", "", (s.get("display_names") or [""])[0])
    filer = re.sub(r"\s+", " ", filer).strip()
    return {"file_date": s.get("file_date", ""), "form": s.get("form", ""),
            "exhibit": s.get("file_type", ""), "filer": filer, "cik": cik, "accession": adsh,
            "url": f"https://www.sec.gov/Archives/edgar/data/{cik}/{adsh.replace('-', '')}/{fname}",
            "phrases": "; ".join(sorted(phrases))}


def merge_hits(results):
    """results: list of (phrase, hits). Returns kept rows, one per document, newest first."""
    seen = {}
    for phrase, hits in results:
        for h in hits:
            if not keep_hit(h.get("_source", {})):
                continue
            seen.setdefault(h["_id"], [h, set()])[1].add(phrase)
    rows = [hit_row(h, ph) for h, ph in seen.values()]
    rows.sort(key=lambda r: (r["file_date"], r["accession"], r["exhibit"]), reverse=True)
    return rows


def cmd_edgar(a):
    start = f"{a.from_year}-01-01"
    end = f"{a.to_year}-12-31" if a.to_year else dt.date.today().isoformat()
    results = []
    for p in EDGAR_PHRASES:
        hits, total = efts_query(a.name, p, start, end, a.max)
        log(f'"{a.name}" + "{p}": {total} documents' + (f" (first {a.max} read)" if total > a.max else ""))
        results.append((p, hits))
    rows = merge_hits(results)
    log(f"{len(rows)} exhibits or 8-K Item 1.01/2.03 filings kept. Open consent amendments first: "
        "their signature pages carry the fullest lender roster.")
    emit(rows, ["file_date", "form", "exhibit", "filer", "cik", "accession", "url", "phrases"], a.json)


# ---------------------------------------------------------------- parties

ROLE_RE = re.compile(
    r",?\s+as\s+(?:the\s+|a\s+|an\s+|its\s+)?"
    r"(?P<role>(?:[A-Z][A-Za-z/\-]+\s+){0,4}?"
    r"(?:Agent|Arrangers?|Bookrunners?|Bank|Trustee|Lenders?|Depositary|Underwriters?|Purchasers?|"
    r"L/C\s+Issuer|Issuer))\b")

# Words that end a preceding clause; the institution's name starts after the last one.
BOUNDARY_RE = re.compile(
    r"\.\s+(?=[A-Z])|;\s+(?:and\s+)?|:\s+|\)\s*,?\s+|[”\"]\s*,?\s+|\bthereof,\s+|\bhereto,\s+|,\s+and\s+|"
    r"\bamong\s+|\bbetween\s+|\bwith\s+|\bby\s+|/s/\s+")
ABBREV_RE = re.compile(r"(?:^|\s)((?:[A-Z]\.)*[A-Z]|No|Co|St|Inc|Corp|Ltd|Bros)$")
TITLE_WORDS = re.compile(
    r"^(?:(?:Senior|Executive|Managing|Assistant|Vice|Deputy|General|Authorized|Authorised|Group|"
    r"Head|Director|President|Manager|Signatory|Officer|Treasurer|Secretary|Partner|Principal|"
    r"Associate|Attorney-in-Fact|of|and|Corporate|Banking|Agency|Services)[,\s]+)+")
GENERIC = re.compile(r"^(?:each|any|such|all|said|its|their|it|Borrower|Guarantor|Lenders?|"
                     r"Parties|Party|Required|Majority)\b", re.I)
# "the Borrower" is a defined term, but "THE BANK OF NOVA SCOTIA" is a bank: judge what follows "the".
LEADING_THE = re.compile(r"^the\s+", re.I)


def last_name(window):
    cut = 0
    for m in BOUNDARY_RE.finditer(window):
        if m.group(0).startswith("."):
            if ABBREV_RE.search(window[:m.start()]):
                continue
        cut = m.end()
    name = window[cut:].strip(" ,")
    name = TITLE_WORDS.sub("", name).strip(" ,")
    return re.sub(r"\s+,", ",", name)


def norm_role(raw):
    r = raw.lower()
    if "collateral" in r:
        return "collateral-agent"
    if "intercreditor" in r:
        return "intercreditor-agent"
    if re.search(r"arranger|bookrunner|syndication|documentation", r):
        return "arranger"
    if re.search(r"issuing|l/c", r):
        return "issuing-bank"
    if "depositary" in r or "account bank" in r:
        return "depositary"
    if "trustee" in r:
        return "trustee"
    if re.search(r"underwriter|purchaser", r):
        return "underwriter"
    if "agent" in r:
        return "administrative-agent"
    if "lender" in r:
        return "lender"
    return "other:" + raw.strip()


MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july",
                                      "august", "september", "october", "november", "december"], 1)}


def iso_date(text):
    m = re.search(r"([A-Z][a-z]+)\s+(\d{1,2}),\s+(\d{4})", text or "")
    if not m or m.group(1).lower() not in MONTHS:
        return ""
    return f"{int(m.group(3)):04d}-{MONTHS[m.group(1).lower()]:02d}-{int(m.group(2)):02d}"


def doc_meta(text):
    head = text[:3000]
    title = ""
    m = re.search(r"((?:[A-Z][A-Z&.,'\-]*\s+){0,12}?(?:AGREEMENT|INDENTURE|AMENDMENT)"
                  r"(?:\s+(?:NO\.\s*\d+|TO|THE|AND|OF|[A-Z][A-Z&\-]+)){0,10})", head)
    if m:
        title = re.sub(r"\s+", " ", m.group(1)).strip()
        title = re.sub(r"^(?:EX-[\d.]+\s+|EXHIBIT\s+[\d.]+\s+|EXECUTION\s+VERSION\s+)+", "", title, flags=re.I)
    dm = re.search(r"dated\s+as\s+of\s+([A-Z][a-z]+\s+\d{1,2},\s+\d{4})", head)
    return title, iso_date(dm.group(1)) if dm else ""


def extract_parties(text):
    out, seen = [], set()
    for m in ROLE_RE.finditer(text):
        raw_role = re.sub(r"\s+", " ", m.group("role"))
        name = last_name(text[max(0, m.start() - 160):m.start()])
        core = LEADING_THE.sub("", name)
        if not (3 <= len(name) <= 110) or not re.match(r"[A-Z0-9]", name) or GENERIC.match(core):
            continue
        if not re.search(r"[A-Za-z]{2}", name):
            continue
        role = norm_role(raw_role)
        key = (re.sub(r"[^A-Z0-9]", "", name.upper()), role)
        if key in seen:
            continue
        seen.add(key)
        out.append({"institution": name, "role": role, "role_as_written": raw_role})
    return out


def load_doc(src):
    if os.path.exists(src):
        with open(src, "rb") as f:
            return decode(f.read()), os.path.abspath(src)
    return decode(http(src, ua=SEC_UA)), src


def source_label(src):
    m = re.search(r"/Archives/edgar/data/\d+/(\d{10})(\d{2})(\d{6})/([^/?#]+)", src)
    if m:
        return f"EDGAR {m.group(1)}-{m.group(2)}-{m.group(3)} {m.group(4)}"
    return src


FIN_HEADER = ("| Institution | Role | Facility / instrument | Borrower | Amount | Document date | "
              "Source | Confirmed | EP signatory | Retrieved |\n|---|---|---|---|---|---|---|---|---|---|\n")


def append_financiers(path, rows):
    """Append rows; never rewrite existing ones. Duplicate = institution, role, source, date."""
    existing = set()
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for line in f:
                cells = [c.strip() for c in line.strip().strip("|").split("|")]
                if len(cells) >= 10 and cells[0] not in ("Institution", "---"):
                    existing.add((cells[0].upper(), cells[1], cells[6], cells[5]))
    new = [r for r in rows if (r["institution"].upper(), r["role"], r["source"], r["document_date"])
           not in existing]
    with open(path, "a", encoding="utf-8") as f:
        if not existing and (not os.path.exists(path) or os.path.getsize(path) == 0):
            f.write("# Financiers\n\n" + FIN_HEADER)
        for r in new:
            cells = [r["institution"], r["role"], r["facility"], r["borrower"], "", r["document_date"],
                     r["source"], "filing", "unknown", r["retrieved"]]
            f.write("| " + " | ".join(c.replace("|", "/") for c in cells) + " |\n")
    return len(new), len(rows) - len(new)


def cmd_parties(a):
    # A local path is not a citation, and it would leak the user's home directory into a shared case file.
    if a.append and os.path.exists(a.src) and not a.source:
        raise SystemExit("--append from a local file needs --source <EDGAR exhibit URL>: FINANCIERS.md rows "
                         "must cite the filing, not a path on this machine")
    raw, src = load_doc(a.src)
    text = flat(raw)
    title, date = doc_meta(text)
    rows = extract_parties(text)
    today = dt.date.today().isoformat()
    label = source_label(a.source or src)
    for r in rows:
        r.update(document=title, document_date=date, source=label, facility=title,
                 borrower=a.borrower or "", retrieved=today)
    log(f"document: {title or '(title not found)'}; dated as of {date or '(not found)'}; "
        f"{len(rows)} institution-role pairs. Parsed from text: read the preamble and signature pages "
        "before citing. The roster is true as of the document date only.")
    if a.append:
        added, dup = append_financiers(a.append, rows)
        log(f"appended {added} rows to {a.append} ({dup} already there)")
    emit(rows, ["institution", "role", "role_as_written", "document", "document_date", "source"], a.json)


# ---------------------------------------------------------------- usaspending

USAS_GROUPS = {
    "grants": (["02", "03", "04", "05"], "Award Amount"),
    "loans": (["07", "08"], "Loan Value"),
    "contracts": (["A", "B", "C", "D"], "Award Amount"),
    "direct": (["06", "10"], "Award Amount"),
}
USAS_FIELDS = {
    "loans": ["Award ID", "Recipient Name", "Recipient UEI", "Loan Value", "Subsidy Cost",
              "Awarding Agency", "Awarding Sub Agency", "Description", "Issued Date", "pop_state_code"],
    "other": ["Award ID", "Recipient Name", "Recipient UEI", "Award Amount", "Awarding Agency",
              "Awarding Sub Agency", "Description", "Start Date", "Place of Performance State Code"],
}
SUFFIX = re.compile(r"\b(?:L\s?L\s?C|INC|INCORPORATED|CORP|CORPORATION|CO|COMPANY|L\s?P|LTD|THE)\b")


def norm_name(s):
    s = re.sub(r"[^A-Z0-9 ]", " ", (s or "").upper())
    s = SUFFIX.sub(" ", s)
    return re.sub(r"\s+", " ", s).strip()


def usas_rows(group, results, exact, ueis):
    norms = {norm_name(e) for e in exact}
    keep, dropped = [], 0
    for r in results:
        uei = (r.get("Recipient UEI") or "").upper()
        if (ueis and uei in ueis) or norm_name(r.get("Recipient Name")) in norms:
            keep.append({
                "group": group, "award_id": r.get("Award ID", ""), "recipient": r.get("Recipient Name", ""),
                "uei": uei, "amount": r.get("Loan Value") if group == "loans" else r.get("Award Amount"),
                "agency": r.get("Awarding Agency", ""), "sub_agency": r.get("Awarding Sub Agency", ""),
                "date": r.get("Issued Date") or r.get("Start Date") or "",
                "state": r.get("pop_state_code") or r.get("Place of Performance State Code") or "",
                "description": (r.get("Description") or "")[:200],
                "url": f"https://www.usaspending.gov/award/{r.get('generated_internal_id', '')}"})
        else:
            dropped += 1
    return keep, dropped


def cmd_usaspending(a):
    exact = a.exact or [a.text]
    ueis = {u.upper() for u in (a.uei or [])}
    out = []
    for group, (codes, sort) in USAS_GROUPS.items():
        filters = {"recipient_search_text": [a.text], "award_type_codes": codes,
                   "time_period": [{"start_date": a.start, "end_date": a.end}]}
        if a.state:
            filters["place_of_performance_locations"] = [{"country": "USA", "state": a.state}]
        fields = USAS_FIELDS["loans" if group == "loans" else "other"]
        results = []
        for page in range(1, a.pages + 1):
            d = json.loads(http(USAS_URL, body={"filters": filters, "fields": fields, "limit": 100,
                                                "page": page, "sort": sort, "order": "desc"}))
            results += d.get("results", [])
            if not d.get("page_metadata", {}).get("hasNext"):
                break
        keep, dropped = usas_rows(group, results, exact, ueis)
        log(f"{group}: {len(results)} loose matches, {len(keep)} kept on exact name/UEI, {dropped} dropped")
        out += keep
    log("Dropped rows are other recipients that share words with the search text; never report them.")
    emit(out, ["group", "award_id", "recipient", "uei", "amount", "agency", "sub_agency", "date",
               "state", "description", "url"], a.json)


# ---------------------------------------------------------------- eca

class Tables(HTMLParser):
    """Collect every <table> as rows of cell text, with the text that came before it."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables, self.depth, self.row, self.cell = [], 0, None, None
        self.before = []

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.depth += 1
            if self.depth == 1:
                self.tables.append({"before": " ".join(self.before)[-600:], "rows": []})
        elif self.depth and tag == "tr":
            self.row = []
        elif self.depth and tag in ("td", "th"):
            self.cell = []
        elif self.cell is not None and tag == "br":
            self.cell.append(" ")

    def handle_endtag(self, tag):
        if tag == "table" and self.depth:
            self.depth -= 1
        elif self.depth and tag in ("td", "th") and self.cell is not None and self.row is not None:
            self.row.append(re.sub(r"\s+", " ", "".join(self.cell)).strip())
            self.cell = None
        elif self.depth and tag == "tr" and self.row is not None:
            if any(self.row):
                self.tables[-1]["rows"].append(self.row)
            self.row = None

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)
        elif not self.depth:
            t = data.strip()
            if t:
                self.before.append(t)


def tables_of(page):
    p = Tables()
    p.feed(page)
    return p.tables


def mdy(s):
    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", s or "")
    return f"{m.group(3)}-{int(m.group(1)):02d}-{int(m.group(2)):02d}" if m else ""


def parse_exim(page):
    rows = []
    for t in tables_of(page):
        before = t["before"].upper()
        sec = ("A" if "CATEGORY A" in before[-300:] else "B" if "CATEGORY B" in before[-300:] else "")
        hdr = [c.lower() for c in t["rows"][0]] if t["rows"] else []
        if not sec or not any("reference" in c for c in hdr):
            continue
        for r in t["rows"][1:]:
            if len(r) < 4:
                continue
            ref_i = next(i for i, c in enumerate(hdr) if "reference" in c)
            post_i = next((i for i, c in enumerate(hdr) if "posting" in c), None)
            esia_i = next((i for i, c in enumerate(hdr) if "esia" in c or "document" in c), None)
            esia_cell = r[esia_i] if esia_i is not None and esia_i < len(r) else ""
            esia = mdy(esia_cell)
            nb = ""
            if sec == "A" and esia:
                nb = (dt.date.fromisoformat(esia) + dt.timedelta(days=30)).isoformat()
            rows.append({
                "agency": "US EXIM", "section": f"pending Category {sec}",
                "date": mdy(r[post_i]) if post_i is not None and post_i < len(r) else "",
                "project": r[0], "location": r[1] if len(r) > 1 else "", "category": sec,
                "reference": r[ref_i] if ref_i < len(r) else "",
                "esia_date": esia or ("not yet available" if "not yet" in esia_cell.lower() else
                                      ("links, no date" if esia_cell else "")),
                "not_before": nb, "url": EXIM_URL})
    return rows


def parse_jbic(page):
    rows = []
    for t in tables_of(page):
        hdr = [c.lower() for c in t["rows"][0]] if t["rows"] else []
        if not any("reference" in c for c in hdr):
            continue
        before = t["before"].lower()[-300:]
        sec = ("documents not available at decision-making" if "not available" in before
               else "EIA already acquired" if "acquired" in before else "")
        for r in t["rows"][1:]:
            if len(r) < 5:
                continue
            rows.append({"agency": "JBIC", "section": sec, "date": iso_date(r[0]) or r[0],
                         "project": r[1], "location": r[2], "category": r[3], "reference": r[4],
                         "esia_date": "", "not_before": "", "url": JBIC_URL})
    return rows


def parse_ksure(page):
    rows = []
    for t in tables_of(page):
        hdr = [c.lower() for c in t["rows"][0]] if t["rows"] else []
        if not any("reference" in c for c in hdr):
            continue
        for r in t["rows"][1:]:
            if len(r) < 4:
                continue
            m = re.match(r"(\d{4})/(\d{2})/(\d{2})", r[0])
            rows.append({"agency": "K-SURE", "section": "review list (page 1)",
                         "date": "-".join(m.groups()) if m else r[0], "project": r[1],
                         "location": r[2], "category": "", "reference": r[3],
                         "esia_date": "on request", "not_before": "", "url": KSURE_URL})
    return rows


US_STATES = ("Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Georgia|"
             "Hawaii|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|"
             "Michigan|Minnesota|Mississippi|Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|"
             "New Mexico|New York|North Carolina|North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|"
             "Rhode Island|South Carolina|South Dakota|Tennessee|Texas|Utah|Vermont|Virginia|Washington|"
             "West Virginia|Wisconsin|Wyoming|Puerto Rico")
# EXIM often writes "Waller, Texas" with no country; Georgia is ambiguous but a false keep is
# cheaper than dropping a US project.
US_RE = re.compile(r"United States|U\.S\.A|\bUSA\b|,\s*LA\b|\b(?:" + US_STATES + r")\b", re.I)


def eca_filter(rows, greps, show_all):
    if show_all:
        return rows
    if greps:
        pats = [re.compile(re.escape(g), re.I) for g in greps]
        return [r for r in rows if any(p.search(r["project"] + " " + r["location"]) for p in pats)]
    return [r for r in rows if US_RE.search(r["project"] + " " + r["location"])]


def cmd_eca(a):
    sources = {"exim": (EXIM_URL, parse_exim), "jbic": (JBIC_URL, parse_jbic),
               "ksure": (KSURE_URL, parse_ksure)}
    rows = []
    for key, (url, parser) in sources.items():
        if a.only and key not in a.only:
            continue
        got = parser(decode(http(url)))
        if not got:
            raise SystemExit(f"{key}: no table rows parsed from {url} - layout changed; fix the parser, "
                             "never report 'no listings'")
        log(f"{key}: {len(got)} listings")
        rows += got
    kept = eca_filter(rows, a.grep, a.all)
    log(f"{len(kept)} kept ({'all' if a.all else 'grep: ' + ', '.join(a.grep) if a.grep else 'US/Louisiana'}). "
        "not_before = ESIA date + 30 days (EXIM Procedures para. 9; OECD Common Approaches para. 38): "
        "the earliest EXIM action date, so comment before it. Retrieved " + dt.date.today().isoformat())
    emit(kept, ["agency", "section", "date", "project", "location", "category", "reference",
                "esia_date", "not_before", "url"], a.json)


# ---------------------------------------------------------------- main

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)

    e = sub.add_parser("edgar", help="credit-agreement and indenture exhibits naming an entity")
    e.add_argument("name")
    e.add_argument("--from", dest="from_year", default="2001")
    e.add_argument("--to", dest="to_year")
    e.add_argument("--max", type=int, default=200, help="documents read per phrase")

    p = sub.add_parser("parties", help="institutions and roles in one exhibit")
    p.add_argument("src")
    p.add_argument("--borrower")
    p.add_argument("--append", help="FINANCIERS.md to append rows to")
    p.add_argument("--source", help="the exhibit's EDGAR URL, required with --append when src is a local file")

    u = sub.add_parser("usaspending", help="federal grants, loans, contracts by recipient")
    u.add_argument("text")
    u.add_argument("--exact", action="append", help="legal name to keep (repeat)")
    u.add_argument("--uei", action="append")
    u.add_argument("--state", help="place-of-performance state, e.g. LA")
    u.add_argument("--start", default="2008-10-01")
    u.add_argument("--end", default=dt.date.today().isoformat())
    u.add_argument("--pages", type=int, default=5)

    c = sub.add_parser("eca", help="EXIM, JBIC and K-SURE disclosure lists")
    c.add_argument("--grep", action="append", default=[])
    c.add_argument("--all", action="store_true")
    c.add_argument("--only", action="append", choices=["exim", "jbic", "ksure"])

    a = ap.parse_args(argv)
    {"edgar": cmd_edgar, "parties": cmd_parties, "usaspending": cmd_usaspending, "eca": cmd_eca}[a.cmd](a)


if __name__ == "__main__":
    main()
