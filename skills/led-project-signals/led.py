#!/usr/bin/env python3
"""Louisiana Economic Development's public footprint: Certified Sites and their due-diligence
files, documents LED posts on its board and program pages, news releases, and LED contracts on
LaTrac.

  led.py sites    [--parish P ...] [--details] [--json]
  led.py site     ID [--json]
  led.py docs     [--json]
  led.py news     [--since D] [--until D] [--match TEXT ...] [--json]
  led.py contracts [--json]

Unauthenticated, linked pages and their own JSON calls only. Listings are copied through an
allowlist of fields; nothing else from a record is printed. Files are listed, never downloaded.
Standard library only, Python 3.9+.
"""
import argparse
import datetime as dt
import html
import json
import re
import sys
import time
import urllib.parse
import urllib.request

UA = "Mozilla/5.0 (bayou-led-project-signals)"
SITES = "https://louisianasiteselection.com"
DETAIL = SITES + "/led/Property/Detail/%s"
FILE = SITES + "/api/Upload/FileOpen?guid=%s"
LED = "https://www.opportunitylouisiana.gov"
# Pages where LED posts board packets, grant rules, site documents and reports. Each is about
# 400 KB of HTML, so the list is kept to the pages that carry project-level documents.
DOC_PAGES = {
    "LEDC board": "/about-led/advisory-boards/louisiana-economic-development-corporation-ledc-board",
    "BCI board": "/about-led/advisory-boards/louisiana-board-of-commerce-and-industry",
    "FastSites": "/fastsites",
    "Certified Sites": "/why-louisiana/certified-sites/certified-industrial-sites",
    "Reports": "/public-information/reports",
    "ITEP rules": "/public-information/rules/industrial-tax-exemptions",
    "Site investment fund rules": "/site-investment-and-infrastructure-improvement-fund-rules",
}
NEWS_SITEMAPS = ("/sitemap.xml?sitemap=post-sitemap.xml", "/sitemap.xml?sitemap=post-sitemap2.xml")
LATRAC = "https://checkbook.la.gov/contracts/searchResults.cfm"
LATRAC_DEPTS = ("LA Economic Development", "La Dept of Economic Development")
DOC_EXT = re.compile(r"\.(pdf|xlsx?|docx?|pptx?|zip|kmz|csv)(\?|$)", re.I)


def get(url, data=None, headers=None, timeout=90):
    h = {"User-Agent": UA}
    h.update(headers or {})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=h), timeout=timeout) as r:
                return r.read()
        except Exception:
            if attempt == 2:
                raise
            time.sleep(2 * (attempt + 1))


def ms_date(s):
    m = re.search(r"\((-?\d+)\)", s or "")
    return dt.datetime.utcfromtimestamp(int(m.group(1)) / 1000).date().isoformat() if m else None


# ---------- Certified Sites ----------

def site_list():
    """Every LED Certified Site in Louisiana. The search also returns Arkansas and Mississippi sites."""
    body = json.dumps({"Filters": {"null": None, "proptype": "l", "certified": True}}).encode()
    j = json.loads(get(SITES + "/api/Property/Search", body, {"Content-Type": "application/json",
                                                              "Referer": SITES + "/led/Search/?t=s&cert=1"}))
    if not j.get("Success"):
        raise RuntimeError("site search failed: %s" % j.get("Msg"))
    out = []
    for loc in j.get("Data") or []:
        if loc.get("AddressState") != "LA":
            continue
        for lst in loc.get("Listings") or []:
            out.append({"id": lst.get("id"), "name": lst.get("nm"), "parish": loc.get("County"),
                        "city": loc.get("AddressCity"), "acres": lst.get("sz"), "certified": lst.get("cs"),
                        "centroid": loc.get("Centroid"), "url": DETAIL % lst.get("id")})
    if not out:
        raise RuntimeError("site search returned no Louisiana sites; the API may have changed")
    return out


def site_detail(sid):
    j = json.loads(get(SITES + "/api/Property/GetPropertyListing?Id=%s" % sid))
    d = j.get("Data") or {}
    if not d:
        raise RuntimeError("no listing for site %s" % sid)
    a = d.get("Attributes") or {}
    files = [{"name": f.get("Title") or f.get("FileName"), "size_kb": round((f.get("Size") or 0) / 1024),
              "posted": ms_date(f.get("CreatedDate")), "url": FILE % f.get("guid")}
             for f in d.get("Files") or [] if f.get("Approved")]
    return {"id": d.get("Id"), "name": a.get("Name"), "available": d.get("Available"),
            "certified": str(a.get("SiteCertification")) == "1", "created": ms_date(d.get("CreatedDate")),
            "modified": ms_date(d.get("ModifiedDate")), "comment": a.get("Comment"),
            "classification": (a.get("Classification") or "").strip("|").replace("|", ", "),
            # The API sends these flags as the strings "1" and "0".
            "for_sale": str(a.get("IsForSale")) == "1", "for_lease": str(a.get("IsForLease")) == "1",
            "sale_price": a.get("SalePrice"), "acres_available": a.get("AcreageAvailable"),
            "electric": a.get("ElectricProvider"), "water": a.get("WaterProvider"), "sewer": a.get("SewerProvider"),
            "gas": a.get("NaturalGasProvider"), "files": sorted(files, key=lambda f: f["name"] or ""),
            "url": DETAIL % d.get("Id")}


def cmd_sites(a):
    rows = site_list()
    if a.parish:
        want = {p.lower().replace(" parish", "") for p in a.parish}
        rows = [r for r in rows if (r["parish"] or "").lower() in want]
    if a.details:
        for r in rows:
            r.update(site_detail(r["id"]))
            time.sleep(0.3)
    if a.json:
        return json.dump(rows, sys.stdout, indent=1)
    for r in sorted(rows, key=lambda r: (r["parish"] or "", r["name"] or "")):
        print("%-6s %-40.40s %-16s %6s ac  %s" % (r["id"], r["name"], r["parish"], r["acres"], r["url"]))
        if a.details:
            print("       available %s, modified %s, %d files. %s" % (r["available"], r["modified"], len(r["files"]),
                                                                       (r["comment"] or "")[:120]))
    print("%d Louisiana Certified Sites" % len(rows), file=sys.stderr)


def cmd_site(a):
    d = site_detail(a.id)
    if a.json:
        return json.dump(d, sys.stdout, indent=1)
    for k, v in d.items():
        if k != "files":
            print("%-16s %s" % (k, v))
    total = sum(f["size_kb"] for f in d["files"])
    print("\n%d files, about %.0f MB in all (listed, not downloaded):" % (len(d["files"]), total / 1024))
    for f in d["files"]:
        print("  %s  %6d KB  %s\n      %s" % (f["posted"], f["size_kb"], f["name"], f["url"]))


# ---------- documents on LED pages ----------

def page_docs():
    out, gaps = [], []
    for label, path in DOC_PAGES.items():
        try:
            page = get(LED + path).decode("utf-8", "replace")
        except Exception as e:
            gaps.append("%s page not read: %s" % (label, e))
            continue
        links = {html.unescape(h) for h in re.findall(r'href="([^"]+)"', page) if DOC_EXT.search(h)}
        for h in sorted(links):
            url = urllib.parse.urljoin(LED + "/", h)
            m = re.search(r"/uploads/(\d{4})/(\d{2})/", url)
            out.append({"page": label, "url": url, "file": urllib.parse.unquote(url.rsplit("/", 1)[-1]),
                        "uploaded": "%s-%s" % m.groups() if m else None})
    return out, gaps


def cmd_docs(a):
    docs, gaps = page_docs()
    if a.json:
        return json.dump({"docs": docs, "gaps": gaps}, sys.stdout, indent=1)
    for d in sorted(docs, key=lambda d: (d["uploaded"] or "", d["page"]), reverse=True):
        print("%-8s %-26s %s" % (d["uploaded"] or "-", d["page"], d["url"]))
    for g in gaps:
        print("Gap: " + g, file=sys.stderr)


# ---------- news ----------

def news(since, until):
    out = []
    for path in NEWS_SITEMAPS:
        xml = get(LED + path).decode("utf-8", "replace")
        for url, mod in re.findall(r"<url>\s*<loc>([^<]+)</loc>\s*(?:<lastmod>([^<]+)</lastmod>)?", xml):
            day = (mod or "")[:10]
            if "/news/" not in url or url.rstrip("/").endswith("/news") or "/category/" in url:
                continue
            if since and day and day < since.isoformat() or until and day and day > until.isoformat():
                continue
            out.append({"url": url, "lastmod": day, "title": url.rstrip("/").rsplit("/", 1)[-1].replace("-", " ")})
    if not out and not since:
        raise RuntimeError("news sitemap returned no entries; its layout may have changed")
    return out


def cmd_news(a):
    rows = news(a.since, a.until)
    if a.match:
        keys = [re.sub(r"[^a-z0-9]+", "-", m.lower()).strip("-") for m in a.match]
        rows = [r for r in rows if any(k in r["url"].lower() for k in keys)]
    if a.json:
        return json.dump(rows, sys.stdout, indent=1)
    for r in sorted(rows, key=lambda r: r["lastmod"], reverse=True):
        print("%s  %s\n    %s" % (r["lastmod"], r["title"], r["url"]))


# ---------- LaTrac contracts ----------

def contracts():
    out = []
    for dept in LATRAC_DEPTS:
        data = urllib.parse.urlencode({"contractNumber": "", "department": dept, "agency": "", "contractMin": "",
                                       "contractMax": "", "beginDate": "", "endDate": "", "contractor": "",
                                       "service": "", "descriptionSearch": "", "discretionary": "",
                                       "ngeServiceType": "", "ngeFlag": ""}).encode()
        page = get(LATRAC, data, {"Content-Type": "application/x-www-form-urlencoded",
                                  "Referer": "https://checkbook.la.gov/contracts/contractSearch.cfm"}).decode("utf-8", "replace")
        if "Contractor Name" not in page:
            raise RuntimeError("LaTrac results page for %r has no results table; the form may have changed" % dept)
        for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", page, re.S):
            cells = [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", td))).strip()
                     for td in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
            if len(cells) >= 6:
                out.append({"department": dept, "agency": cells[0], "contractor": cells[1], "begin": cells[2],
                            "end": cells[3], "type": cells[4], "amount": cells[5]})
    return out


def cmd_contracts(a):
    rows = contracts()
    if a.json:
        return json.dump(rows, sys.stdout, indent=1)
    for r in rows:
        print("%-10s %-10s %-14s %-40.40s %-22s %s" % (r["begin"], r["end"], r["amount"], r["contractor"], r["type"], r["agency"]))
    print("%d LED contracts on LaTrac (https://checkbook.la.gov/contracts/contractSearch.cfm)" % len(rows), file=sys.stderr)


def arg_date(s):
    return dt.date.fromisoformat(s)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true")
    p = sp.add_parser("sites", parents=[common])
    p.add_argument("--parish", action="append", help="parish name as LED writes it, e.g. 'St. James'")
    p.add_argument("--details", action="store_true", help="also read each listing (availability, comment, file list)")
    p.set_defaults(fn=cmd_sites)
    p = sp.add_parser("site", parents=[common])
    p.add_argument("id")
    p.set_defaults(fn=cmd_site)
    p = sp.add_parser("docs", parents=[common])
    p.set_defaults(fn=cmd_docs)
    p = sp.add_parser("news", parents=[common])
    p.add_argument("--since", type=arg_date)
    p.add_argument("--until", type=arg_date)
    p.add_argument("--match", action="append", help="keep releases whose URL slug contains this (company, parish)")
    p.set_defaults(fn=cmd_news)
    p = sp.add_parser("contracts", parents=[common])
    p.set_defaults(fn=cmd_contracts)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
