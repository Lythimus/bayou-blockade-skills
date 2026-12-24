#!/usr/bin/env python3
"""DOE natural gas import/export dockets: LNG export authorizations under NGA section 3.

DOE's Hydrocarbons and Geothermal Energy Office (HGEO, formerly FE and then FECM) keeps
two public records for every docket such as 21-131-LNG:

  1. The e-Docket database (https://hgeo.energy.gov/fergas-fe/#/docketOrderList), a React
     app over an anonymous JSON API at https://hgeo.energy.gov/fergas-api/ws/. Two of its
     endpoints answer without a login: dockets/getDocketOrderList (dockets, their orders,
     order status and PDF) and dockets/getDocketWithContacts (the official service list).
  2. A "Docket Index" web page on energy.gov listing every filing: the application, the
     Federal Register notice and its deadline, comments, protests, motions to intervene,
     answers, orders and rehearing requests. It is reached from a per-year applications page.

Usage:
  doe_lng.py search "Commonwealth"            # dockets whose order holders match a name
  doe_lng.py docket 21-131-LNG                 # orders, pending portions, parties, filings
  doe_lng.py filings 21-131-LNG --kind protest # the filing record, filtered
  doe_lng.py parties 21-131-LNG                # service list: organizations and roles only
  doe_lng.py pending                           # long-term LNG dockets with an undecided portion
  doe_lng.py year 2026 [--all-gas]             # applications filed that year
  doe_lng.py get 21-131-LNG --item 11 --out ./doe [--yes]

Exit status: 0 found, 2 bad arguments or a download over the size guard without --yes,
3 nothing matched (docket unknown, no docket index page found, filter empty),
5 a DOE source could not be read.
Stdlib only.
"""
import argparse
import datetime
import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

API = "https://hgeo.energy.gov/fergas-api/ws/dockets/"
EDOCKET_ROOM = "https://www.energy.gov/hgeo/articles/electronic-docket-room-e-docket-room"
CACHE_DIR = os.path.expanduser("~/.cache/bayou/doe-lng")
MAX_AGE = 24 * 3600
UA = "Mozilla/5.0 (compatible; bayou-doe-lng)"
GET_LIMIT_BYTES = 25 * 1024 * 1024
GET_LIMIT_FILES = 10
# Hosts DOE serves its docket files from; anything else in a docket page is not fetched.
ALLOWED_HOSTS = ("energy.gov", "doe.gov")

# Service-list roles as the e-Docket app groups them (its setData): AP/AA applicant and its
# attorney, IN/IA intervenor and its attorney, IP interested party.
ROLES = {"AP": "applicant", "AA": "applicant", "IN": "intervenor", "IA": "intervenor", "IP": "interested party"}
ROLE_ORDER = ("applicant", "intervenor", "interested party", "other")

# Filing kinds, tested against the docket index description. A filing can be several kinds
# at once ("Motion to Intervene and Protest"). A Federal Register notice names every kind of
# filing in its deadline sentence and an answer names what it answers, so classify() treats
# those two as exclusive; "order" counts only when DOE filed it.
KINDS = (
    ("rehearing", r"rehearing"),
    ("order", r"\bprocedural order|\border\s+(no\.\s*)?\d{3,4}|\border\s+(granting|denying|dismissing|amending|vacating|extending)|\bord\d{3,4}"),
    ("notice", r"federal register|\bF\.?\s?R\.?\s+notice|\b\d{2}\s?FR\s?\d{3,6}\b|notice of (application|procedures|intent|availability)"),
    ("intervention", r"interven"),
    ("protest", r"protest"),
    ("answer", r"^answer|\banswer of\b|\banswer to\b"),
    ("comment", r"comment|non-party submission"),
    ("off-the-record", r"off[- ]the[- ]record|\bOTR\b"),
    ("nepa", r"categorical exclusion|environmental (assessment|impact)|\bEIS\b|\bFONSI\b|record of decision|\bNEPA\b"),
    ("extension", r"extension|commencement"),
    ("ownership", r"change (in|of) (control|ownership)"),
    ("study", r"export study"),
    ("report", r"semi-?annual|status report"),
    ("application", r"\bapplication for\b|^application|supplement to (the )?application|amendment to (the )?application"),
)

MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
DEADLINE_RE = re.compile(r"no later than\s+(?:(\d{1,2}:\d{2}\s*[ap]\.?m\.?)[^,]*,\s*)?(?:[A-Za-z ]+time,\s*)?((?:%s)\s+\d{1,2},\s*\d{4})" % MONTHS, re.I)
DOCKET_RE = re.compile(r"(?:\bFE\s*(?:Dkt\.?|Docket)?\s*(?:No\.?)?\s*)?\b(\d{2}|\d{4})\s*-\s*0*(\d{1,4})\s*-\s*([A-Za-z]{2,3})\b", re.I)


class SourceError(Exception):
    pass


# ---------- docket numbers ----------

def parse_docket(text):
    """'21-131-LNG', 'FE Dkt. No. 21-131-LNG', '2021-131-lng', '16-015-LNG' -> ('21', '131', 'LNG').

    The API wants a two-digit year string: '2021' silently matches nothing.
    """
    m = DOCKET_RE.search(text or "")
    if not m:
        return None
    year, seq, gas = m.groups()
    return year[-2:], str(int(seq)), gas.upper()


def docket_name(year, seq, gas):
    return "%s-%s-%s" % (str(int(float(year)))[-2:], int(float(seq)), gas)


def fix_url(url):
    """cms.doe.gov is DOE's editing host and does not answer the public (checked 2026-12-08);
    the same paths are served from www.energy.gov."""
    if not url:
        return url
    return re.sub(r"^https?://cms\.doe\.gov/", "https://www.energy.gov/", url.strip())


# ---------- HTTP and cache ----------

def _cache_path(key):
    return os.path.join(CACHE_DIR, hashlib.sha1(key.encode()).hexdigest()[:20] + ".json")


def cached(key, fn, refresh=False):
    path = _cache_path(key)
    if not refresh and os.path.exists(path) and time.time() - os.path.getmtime(path) < MAX_AGE:
        with open(path) as f:
            return json.load(f)
    value = fn()
    os.makedirs(CACHE_DIR, exist_ok=True)
    with open(path + ".part", "w") as f:
        json.dump(value, f)
    os.replace(path + ".part", path)
    return value


def http(url, data=None, timeout=90, method=None):
    headers = {"User-Agent": UA, "Accept": "application/json, text/html;q=0.9, */*;q=0.5"}
    body = None
    if data is not None:
        body = json.dumps(data).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.geturl(), r.read(), r.headers


def api_post(endpoint, payload, refresh=False):
    def go():
        try:
            _, raw, _ = http(API + endpoint, payload)
        except urllib.error.HTTPError as e:
            raise SourceError("e-Docket %s returned HTTP %s for %s" % (endpoint, e.code, json.dumps(payload)))
        except OSError as e:
            raise SourceError("e-Docket %s unreachable: %s" % (endpoint, e))
        text = raw.decode("utf-8", "replace").strip()
        if not text:
            return None
        try:
            return json.loads(text)
        except ValueError:
            raise SourceError("e-Docket %s did not return JSON (got %r...)" % (endpoint, text[:80]))
    return cached(endpoint + json.dumps(payload, sort_keys=True), go, refresh)


def page(url, refresh=False):
    """(final_url, html) or (None, None) on 404."""
    def go():
        try:
            final, raw, _ = http(url, timeout=60)
        except urllib.error.HTTPError as e:
            if e.code in (403, 404, 410):
                return [None, None]
            raise SourceError("%s returned HTTP %s" % (url, e.code))
        except OSError as e:
            raise SourceError("%s unreachable: %s" % (url, e))
        text = raw.decode("utf-8", "replace")
        # energy.gov answers some missing pages with 200 and a "Page not found" body.
        if re.search(r"<h1[^>]*>\s*Page not found", text, re.I):
            return [None, None]
        return [final, text]
    final, text = cached("page:" + url, go, refresh)
    return final, text


# ---------- e-Docket orders ----------

def merge_rows(rows):
    """The API returns one row per order (CP2's docket came back five times). Merge by docket
    id and keep each order once, in issue-date order."""
    out = {}
    for row in rows or []:
        if not isinstance(row, dict) or "id" not in row:
            continue
        d = out.setdefault(row["id"], dict(row, orders=[]))
        seen = {o.get("id") for o in d["orders"]}
        for o in row.get("orders") or []:
            if o.get("id") not in seen:
                d["orders"].append(o)
                seen.add(o.get("id"))
        for k, v in row.items():
            if k != "orders" and v not in (None, "") and d.get(k) in (None, ""):
                d[k] = v
    for d in out.values():
        d["orders"].sort(key=lambda o: (o.get("issueDate") or "9999", str(o.get("amendSuffix") or "")))
    return sorted(out.values(), key=lambda d: (d.get("docketYear") or 0, d.get("docketSeq") or 0))


def is_pending(order):
    """An undecided portion of an application is carried as order number 0 with status
    Pending (or order type Pnd). Which portion (FTA or non-FTA) is not recorded here."""
    status = ((order.get("status") or {}).get("descrip") or "").lower()
    otype = ((order.get("orderType") or {}).get("typeValue") or "").lower()
    return status == "pending" or otype == "pnd"


def order_label(o):
    num = o.get("orderNum")
    if not num:
        return "no order number"
    suffix = o.get("amendSuffix") or ""
    suffix = "" if suffix in ("#", " ") else suffix
    return "Order %d%s" % (int(num), "-" + suffix if suffix else "")


def summarize_docket(d):
    orders = []
    for o in d.get("orders") or []:
        orders.append({
            "order": order_label(o),
            "pending": is_pending(o),
            "issued": o.get("issueDate"),
            "status": (o.get("status") or {}).get("descrip"),
            "type": (o.get("orderType") or {}).get("typeValue"),
            "actions": [a.get("descrip") or a.get("typeValue") for a in o.get("orderActions") or []],
            "holders": [c.get("name", "").strip() for c in o.get("companyInfos") or []],
            "expire": o.get("expireDate"),
            "pdf": fix_url(o.get("pdfLink")) or None,
        })
    return {
        "docket": docket_name(d["docketYear"], d["docketSeq"], d["gasType"]),
        "term": {"L": "long-term", "S": "short-term", "U": "unspecified"}.get(d.get("termType"), d.get("termType")),
        "activity": {"E": "export", "I": "import", "B": "import/export"}.get(d.get("authActivity"), d.get("authActivity")),
        "orders": orders,
        "pending": any(o["pending"] for o in orders),
        "document_link": fix_url(d.get("documentLink")) or None,
    }


def find_docket(dk, refresh=False):
    year, seq, gas = dk
    rows = api_post("getDocketOrderList", {"docketYear": year, "docketSeq": seq, "gasType": gas}, refresh)
    rows = [r for r in merge_rows(rows) if docket_name(r["docketYear"], r["docketSeq"], r["gasType"]) == "%s-%s-%s" % dk]
    return rows[0] if rows else None


# ---------- service list ----------

def parties(dwc):
    """Organizations on the service list grouped by role. Names, emails and phone numbers of
    individuals are deliberately dropped: the list is for service, not for republication."""
    groups = {}
    for c in (dwc or {}).get("docketContacts") or []:
        role = ROLES.get(((c.get("contactType") or {}).get("typeValue") or "").upper(), "other")
        org = ((c.get("company") or {}).get("name") or "").strip() or "(no organization listed)"
        g = groups.setdefault(role, {})
        g[org] = g.get(org, 0) + 1
    return {r: [{"organization": o, "service_contacts": n} for o, n in sorted(groups[r].items(), key=lambda x: x[0].lower())]
            for r in ROLE_ORDER if r in groups}


# ---------- HTML tables ----------

def _text(fragment):
    t = re.sub(r"<br\s*/?>|</p>", " ", fragment, flags=re.I)
    t = re.sub(r"<[^>]+>", "", t)
    return re.sub(r"\s+", " ", html.unescape(t)).strip()


def _links(fragment, base):
    """Links in a cell, once each: DOE often splits one link across two anchors."""
    out, seen = [], set()
    for href, label in re.findall(r"<a\b[^>]*?href=\"([^\"]+)\"[^>]*>(.*?)</a>", fragment, re.S | re.I):
        href = html.unescape(href).strip()
        if href.startswith(("mailto:", "#", "javascript:")):
            continue
        url = fix_url(urllib.parse.urljoin(base, href))
        if url in seen:
            continue
        seen.add(url)
        out.append({"text": _text(label), "url": url})
    return out


def table_rows(doc):
    doc = re.sub(r"<script.*?</script>|<style.*?</style>", "", doc or "", flags=re.S | re.I)
    for tr in re.findall(r"<tr\b.*?</tr>", doc, re.S | re.I):
        cells = re.findall(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", tr, re.S | re.I)
        if cells:
            yield cells


def parse_year_page(doc, base):
    """Rows of a per-year applications page: docket, filed date, import/export, country,
    applicant, docket index URL. Handles the 2013 (fossil.energy.gov), 2014-2019 and 2020+
    table layouts, which differ in markup and in zero-padding ('16-015-LNG')."""
    out = []
    for cells in table_rows(doc):
        dk = parse_docket(_text(cells[0]))
        if not dk:
            continue
        links = [l for c in cells for l in _links(c, base)]
        index = next((l["url"] for l in links if re.search(r"\bd(oc)?k?t\b|docket index", l["text"], re.I)), None)
        texts = [_text(c) for c in cells]
        out.append({"docket": "%s-%s-%s" % dk, "filed": texts[1] if len(texts) > 1 else "",
                    "direction": texts[2] if len(texts) > 2 else "", "countries": texts[3] if len(texts) > 3 else "",
                    "applicant": texts[4] if len(texts) > 4 else "", "index_url": index})
    return out


def parse_deadline(text):
    m = DEADLINE_RE.search(text or "")
    if not m:
        return None
    try:
        date = datetime.datetime.strptime(re.sub(r"\s+", " ", m.group(2)), "%B %d, %Y").date()
    except ValueError:
        return None
    return {"date": date.isoformat(), "time": (m.group(1) or "").strip() or None, "quote": m.group(0)}


def classify(description, filed_by=""):
    desc = description or ""
    hit = [k for k, rx in KINDS if re.search(rx, desc, re.I)]
    if "notice" in hit:
        return ["notice"] + [k for k in hit if k in ("extension", "ownership", "study", "nepa")]
    if "answer" in hit:
        return ["answer"]
    if "order" in hit and "department of energy" not in (filed_by or "").lower():
        hit.remove("order")
    return hit or ["other"]


def parse_index_page(doc, base):
    """Filings on a docket index page. Every era uses a four-column table: number, date,
    filed by, description (with the links). Rows without a number cell are skipped."""
    out = []
    for cells in table_rows(doc):
        if len(cells) < 4:
            continue
        num = _text(cells[0]).rstrip(".")
        if not num.isdigit():
            continue
        desc, filer = _text(cells[3]), _text(cells[2])
        out.append({"item": int(num), "date": _text(cells[1]), "filed_by": filer,
                    "description": desc, "kinds": classify(desc, filer), "deadline": parse_deadline(desc),
                    "files": _links(cells[3], base)})
    title = re.search(r"<h1[^>]*>(.*?)</h1>", doc or "", re.S | re.I)
    intro = None
    m = re.search(r"<p[^>]*>([^<]*(?:gives notice of receipt|notice of receipt).*?)</p>", doc or "", re.S | re.I)
    if m:
        intro = _text(m.group(1))
    return {"title": _text(title.group(1)) if title else None, "intro": intro, "filings": out}


# ---------- finding the docket index page ----------

def year_page_candidates(year, room_links=()):
    """URLs to try for a year's applications page. The e-Docket Room's own links are partly
    broken (checked 2026-12-08: its 2025 link ends in a '-0' slug that 404s, and its 2023 link
    points at cms.doe.gov), so each is also tried normalized to www.energy.gov/hgeo."""
    out = []

    def add(u):
        if u and u not in out:
            out.append(u)

    for u in room_links:
        n = re.sub(r"^https?://(cms\.doe\.gov|energy\.gov|www\.energy\.gov)/(fecm|fe|hgeo)/", "https://www.energy.gov/hgeo/", u)
        add(re.sub(r"-0/?$", "", n))
        add(n)
        add(u)
    y = int(year)
    add("https://www.energy.gov/hgeo/articles/%d-lng-export-compressed-natural-gas-cng-re-exports-long-term-natural-gas" % y)
    add("https://www.energy.gov/hgeo/%d-lng-export-compressed-natural-gas-cng-re-exports-long-term-natural-gas-applications" % y)
    if y <= 2013:
        add("https://fossil.energy.gov/ng_regulation/applications-%d-index" % y)
    return out


def room_year_links(doc, year):
    """The e-Docket Room lists applications by year first, then authorizations by year with
    the same labels; the first link labelled with the year is the applications page."""
    for href, label in re.findall(r"<a\b[^>]*?href=\"([^\"]+)\"[^>]*>(.*?)</a>", doc or "", re.S | re.I):
        if _text(label) == str(year):
            return [urllib.parse.urljoin(EDOCKET_ROOM, html.unescape(href))]
    return []


def year_listing(year, refresh=False):
    """(page_url, rows) for a year's applications page, or (None, [])."""
    def go():
        try:
            _, room = page(EDOCKET_ROOM, refresh)
        except SourceError:
            room = None
        errors = []
        for url in year_page_candidates(year, room_year_links(room, year)):
            try:
                final, doc = page(url, refresh)
            except SourceError as e:
                errors.append(str(e))
                continue
            if doc:
                rows = parse_year_page(doc, final)
                if rows:
                    return [final, rows]
        if errors:
            # Not cached as "no page": a timeout is not evidence the page is missing.
            raise SourceError("no %s applications page could be read; %s" % (year, "; ".join(errors)))
        return [None, []]
    final, rows = cached("year:%s" % year, go, refresh)
    return final, rows


def index_url_for(dk, docket=None, refresh=False):
    link = (docket or {}).get("documentLink") or ""
    if link and not link.lower().endswith(".pdf") and re.search(r"energy\.gov/", link):
        return fix_url(link).replace("http://", "https://"), "e-Docket documentLink"
    year = 2000 + int(dk[0]) if int(dk[0]) < 70 else 1900 + int(dk[0])
    page_url, rows = year_listing(year, refresh)
    name = "%s-%s-%s" % dk
    for r in rows:
        if r["docket"] == name and r["index_url"]:
            return r["index_url"], "%d applications page" % year
    return None, ("%d applications page %s" % (year, "has no row for " + name if page_url else "not found"))


def filing_record(dk, docket=None, url=None, refresh=False):
    source = "--url"
    if not url:
        url, source = index_url_for(dk, docket, refresh)
    if not url:
        return {"url": None, "source": source, "title": None, "intro": None, "filings": []}
    final, doc = page(url, refresh)
    if not doc:
        return {"url": url, "source": source + " (page not found)", "title": None, "intro": None, "filings": []}
    rec = parse_index_page(doc, final)
    rec.update(url=final, source=source)
    return rec


# ---------- output ----------

def emit_json(obj):
    json.dump(obj, sys.stdout, indent=1, default=str)
    print()


def print_orders(s):
    print("%s  %s %s" % (s["docket"], s["term"] or "", s["activity"] or ""))
    for o in s["orders"]:
        if o["pending"]:
            print("  PENDING  (an undecided portion; the notice or docket index says which)")
            continue
        acts = "; ".join(a for a in o["actions"] if a)
        print("  %s  %s  %s  [%s]%s" % (o["issued"] or "????-??-??", o["order"], o["status"] or "-", acts,
                                       "  expire " + o["expire"] if o["expire"] else ""))
        if o["pdf"]:
            print("      " + o["pdf"])
    holders = sorted({h for o in s["orders"] for h in o["holders"] if h})
    if holders:
        print("  holders: " + "; ".join(holders))


def print_parties(p):
    if not p:
        print("  (no service list returned)")
    for role in ROLE_ORDER:
        if role in p:
            print("  %s: %s" % (role, "; ".join(x["organization"] + (" (%d)" % x["service_contacts"] if x["service_contacts"] > 1 else "") for x in p[role])))


def print_filings(rec, today=None):
    today = today or datetime.date.today().isoformat()
    print("docket index: %s  (%s)" % (rec["url"] or "NOT FOUND", rec["source"]))
    if rec.get("intro"):
        print("  " + rec["intro"][:600] + ("..." if len(rec["intro"]) > 600 else ""))
    for f in rec["filings"]:
        print("  %3d. %-10s %-40.40s %s  [%s]" % (f["item"], f["date"], f["filed_by"], f["description"][:110], ",".join(f["kinds"])))
        if f["deadline"]:
            state = "OPEN" if f["deadline"]["date"] >= today else "closed"
            print("       deadline %s %s (%s): \"%s\"" % (f["deadline"]["date"], f["deadline"]["time"] or "", state, f["deadline"]["quote"]))
        for l in f["files"][:3]:
            print("       " + l["url"])
        if len(f["files"]) > 3:
            print("       ... %d more files (get --item %d)" % (len(f["files"]) - 3, f["item"]))


# ---------- commands ----------

def cmd_search(a):
    rows = merge_rows(api_post("getDocketOrderList", {"companyName": a.name}, a.refresh))
    if a.gas:
        rows = [r for r in rows if r.get("gasType") == a.gas.upper()]
    out = [summarize_docket(r) for r in rows]
    if a.json:
        emit_json(out)
    elif not out:
        print("no dockets for company name %r%s" % (a.name, " and gas type " + a.gas.upper() if a.gas else ""))
    else:
        print("%d docket(s) for %r (order holders matched by e-Docket's company search)" % (len(out), a.name))
        for s in out:
            print_orders(s)
    return 0 if out else 3


def need_docket(text):
    dk = parse_docket(text)
    if not dk:
        print("not a docket number: %r (expected like 21-131-LNG)" % text, file=sys.stderr)
        sys.exit(2)
    return dk


def cmd_docket(a):
    dk = need_docket(a.docket)
    d = find_docket(dk, a.refresh)
    if not d:
        print("e-Docket has no docket %s-%s-%s (queried docketYear=%r docketSeq=%r gasType=%r)" % (dk + dk), file=sys.stderr)
        return 3
    s = summarize_docket(d)
    p = parties(api_post("getDocketWithContacts", {"docketYear": dk[0], "docketSeq": dk[1], "gasType": dk[2]}, a.refresh))
    rec = filing_record(dk, d, a.url, a.refresh)
    if a.json:
        emit_json({"docket": s, "parties": p, "record": rec})
        return 0
    print_orders(s)
    print("service list (organizations only):")
    print_parties(p)
    print_filings(rec)
    return 0


def cmd_filings(a):
    dk = need_docket(a.docket)
    d = None if a.url else find_docket(dk, a.refresh)
    rec = filing_record(dk, d, a.url, a.refresh)
    if not rec["url"] or not rec["filings"]:
        print("no filing record for %s-%s-%s: %s. Pass --url with the docket index page." % (dk + (rec["source"],)), file=sys.stderr)
        return 3
    if a.kind:
        rec["filings"] = [f for f in rec["filings"] if a.kind in f["kinds"]]
    if a.json:
        emit_json(rec)
    else:
        print_filings(rec)
    return 0 if rec["filings"] else 3


def cmd_parties(a):
    dk = need_docket(a.docket)
    dwc = api_post("getDocketWithContacts", {"docketYear": dk[0], "docketSeq": dk[1], "gasType": dk[2]}, a.refresh)
    if not dwc:
        print("e-Docket has no service list for %s-%s-%s" % dk, file=sys.stderr)
        return 3
    p = parties(dwc)
    if a.json:
        emit_json(p)
    else:
        print("%s-%s-%s service list (organizations only; individuals' contact details are not printed)" % dk)
        print_parties(p)
    return 0


def cmd_pending(a):
    rows = merge_rows(api_post("getDocketOrderList", {"gasType": "LNG", "termType": "L"}, a.refresh))
    out = [summarize_docket(r) for r in rows]
    out = [s for s in out if s["pending"] and int(s["docket"].split("-")[0]) + 2000 >= a.since]
    if a.json:
        emit_json(out)
        return 0 if out else 3
    print("%d long-term LNG docket(s) since %d with an undecided portion (e-Docket 'Pending')" % (len(out), a.since))
    for s in out:
        print_orders(s)
    return 0 if out else 3


def cmd_year(a):
    url, rows = year_listing(a.year, a.refresh)
    if not a.all_gas:
        rows = [r for r in rows if r["docket"].endswith("-LNG")]
    if a.json:
        emit_json({"url": url, "applications": rows})
    elif not url:
        print("no applications page found for %d" % a.year, file=sys.stderr)
    else:
        print("%s\n%d application(s)%s" % (url, len(rows), "" if a.all_gas else " (LNG only; --all-gas for NG/CNG)"))
        for r in rows:
            print("  %-11s %-10s %-9s %-9s %s\n      %s" % (r["docket"], r["filed"], r["direction"], r["countries"], r["applicant"], r["index_url"] or "(no docket index link)"))
    return 0 if rows else 3


def allowed(url):
    host = urllib.parse.urlparse(url).hostname or ""
    return urllib.parse.urlparse(url).scheme in ("http", "https") and any(host == h or host.endswith("." + h) for h in ALLOWED_HOSTS)


def cmd_get(a):
    dk = need_docket(a.docket)
    d = None if a.url else find_docket(dk, a.refresh)
    rec = filing_record(dk, d, a.url, a.refresh)
    f = next((x for x in rec["filings"] if x["item"] == a.item), None)
    if not f:
        print("item %d is not on the docket index for %s-%s-%s (%s)" % ((a.item,) + dk + (rec["url"] or rec["source"],)), file=sys.stderr)
        return 3
    files = [l for l in f["files"] if allowed(l["url"])]
    skipped = [l for l in f["files"] if not allowed(l["url"])]
    sizes = []
    for l in files:
        try:
            _, _, h = http(l["url"], method="HEAD", timeout=60)
            sizes.append(int(h.get("Content-Length") or 0))
        except (OSError, ValueError):
            sizes.append(0)
    total = sum(sizes)
    print("item %d: %s, %s (%d file(s), %.1f MB%s)" % (a.item, f["filed_by"], f["description"][:90], len(files), total / 1e6,
                                                      "; some sizes unknown" if 0 in sizes else ""))
    for l, n in zip(files, sizes):
        print("  %8s  %s" % ("%.1f MB" % (n / 1e6) if n else "?", l["url"]))
    for l in skipped:
        print("  skipped (not a DOE host): " + l["url"])
    if (total > GET_LIMIT_BYTES or len(files) > GET_LIMIT_FILES) and not a.yes:
        print("over the %d MB / %d file guard: rerun with --yes" % (GET_LIMIT_BYTES // 2**20, GET_LIMIT_FILES), file=sys.stderr)
        return 2
    dest = os.path.join(a.out, "%s-%s-%s" % dk, "item-%02d" % a.item)
    os.makedirs(dest, exist_ok=True)
    for l in files:
        name = os.path.basename(urllib.parse.unquote(urllib.parse.urlparse(l["url"]).path)) or "file"
        name = re.sub(r"[^A-Za-z0-9._ ()-]+", "_", name)
        _, raw, _ = http(l["url"], timeout=300)
        with open(os.path.join(dest, name), "wb") as fh:
            fh.write(raw)
        print("  saved " + os.path.join(dest, name))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--refresh", action="store_true", help="ignore the one-day cache")
    sub = ap.add_subparsers(dest="cmd", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    common.add_argument("--refresh", action="store_true", default=argparse.SUPPRESS)
    p = sub.add_parser("search", parents=[common])
    p.add_argument("name")
    p.add_argument("--gas", help="LNG, NG or CNG")
    for name in ("docket", "filings", "get"):
        p = sub.add_parser(name, parents=[common])
        p.add_argument("docket")
        p.add_argument("--url", help="docket index page, when it cannot be found from the year page")
        if name == "filings":
            p.add_argument("--kind", choices=[k for k, _ in KINDS] + ["other"])
        if name == "get":
            p.add_argument("--item", type=int, required=True)
            p.add_argument("--out", default="./doe-lng")
            p.add_argument("--yes", action="store_true")
    p = sub.add_parser("parties", parents=[common])
    p.add_argument("docket")
    p = sub.add_parser("pending", parents=[common])
    p.add_argument("--since", type=int, default=datetime.date.today().year - 5)
    p = sub.add_parser("year", parents=[common])
    p.add_argument("year", type=int)
    p.add_argument("--all-gas", action="store_true")
    a = ap.parse_args(argv)
    try:
        return {"search": cmd_search, "docket": cmd_docket, "filings": cmd_filings, "parties": cmd_parties,
                "pending": cmd_pending, "year": cmd_year, "get": cmd_get}[a.cmd](a)
    except SourceError as e:
        print("DOE source unavailable: %s" % e, file=sys.stderr)
        return 5


if __name__ == "__main__":
    sys.exit(main())
