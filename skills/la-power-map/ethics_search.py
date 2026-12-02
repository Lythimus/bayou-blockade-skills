#!/usr/bin/env python3
"""Search the Louisiana Ethics Administration's lobbyist and campaign-finance portals.

    ethics_search.py lobbyists [<company>] [--lobbyist <last name>] [--past]
    ethics_search.py contributions <contributor-name> [--from MM/DD/YYYY] [--to MM/DD/YYYY]
    ethics_search.py officials [--contributions FILE.csv] [--section REGEX] [--roster FILE.md]
    ethics_search.py pfd --office TEXT [--match WORDS] [--last NAME] [--first NAME] [--reports] [--download DIR [--latest]]

Output is CSV on stdout. Standard library only.
"""
import argparse
import csv
import datetime
import glob
import html
import http.cookiejar
import os
import re
import sys
import unicodedata
import urllib.parse
import urllib.request

UA = {"User-Agent": "Mozilla/5.0"}
LOBBY = "https://ethics.la.gov/LobbyistData/SearchByCompRep.aspx"
CF_BASE = "https://www.ethics.la.gov/CampaignFinanceSearch/"
P = "ctl00$ContentPlaceHolder1$"


def session():
    jar = http.cookiejar.CookieJar()
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))


def fetch(opener, url, data=None, referer=None, timeout=180):
    headers = dict(UA)
    if referer:
        headers["Referer"] = referer
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    resp = opener.open(urllib.request.Request(url, data=body, headers=headers), timeout=timeout)
    return resp.read().decode("utf-8", "replace")


def hidden_fields(page):
    fields = {}
    for tag in re.findall(r'<input[^>]*type="hidden"[^>]*>', page):
        name = re.search(r'name="([^"]*)"', tag)
        value = re.search(r'value="([^"]*)"', tag)
        if name:
            fields[name.group(1)] = html.unescape(value.group(1)) if value else ""
    return fields


def table_rows(page, min_cells):
    rows = []
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", page, re.S):
        cells = [
            re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", c))).strip()
            for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row, re.S)
        ]
        if len(cells) >= min_cells and any(cells):
            rows.append(cells)
    return rows


def lobbyist_page(company_op, company, include_past, lobbyist):
    """One search; returns (rows, number of result pages)."""
    opener = session()
    form = fetch(opener, LOBBY)
    data = hidden_fields(form)
    data.update({
        P + "LastNameTextBox": lobbyist,
        P + "RepNameDropDownList": company_op,
        P + "RepNameTextBox": company,
        P + "PaidDropDownList": "Select...",
        P + "SubjMatterDropDownList": "All Subject Matters",
        P + "CurrentDropDownList": "Include Past Representations" if include_past else "Currently Representing Only",
        P + "BrDropDownList": "Contains",
        P + "BranchDropDownList": "Select...",
        P + "AndOrRadioButtonList": "AND",
        # 100 is the largest page the form offers.
        P + "PageSizeDropDownList": "100",
        P + "OrderByDropDownList": "[Rep_Name]",
        P + "SearchButton": "Find Records",
    })
    page = fetch(opener, LOBBY, data, referer=LOBBY)
    pages = re.search(r'CurrentPageLabel"[^>]*>\s*of\s*(\d+)', page)
    total = int(pages.group(1)) if pages else 1
    # An unfiltered result set means the search parameters were dropped (the results
    # page falls back to every registration on file when it has no session state).
    if total >= 100:
        sys.exit("lobbyist search returned the unfiltered list; the form fields may have changed")
    rows = []
    for cells in table_rows(page, 5):
        if len(cells) != 5 or cells[1] == "Paid?":
            continue
        # The header row is merged into the first cell of the grid's caption row.
        if cells[0].startswith("Results by Company Representation"):
            continue
        rows.append(cells)
    return rows, total


def lobbyists(company, include_past, lobbyist=""):
    """With only `lobbyist` (a last name), lists every client that lobbyist registered for;
    the script-rendered LobbyistDetail page cannot be read without a browser."""
    header = [["company", "paid", "branch", "lobbyist", "dates_represented"]]
    rows, pages = lobbyist_page("Contains", company, include_past, lobbyist)
    if pages == 1:
        return header + rows
    if company:
        sys.exit("more than 100 registrations; use a longer company name or add --lobbyist")
    # The grid's Next button posts back into a reset search, so a long client list is
    # fetched as one search per first character of the company name instead.
    buckets = [("Less Than", "A")] + [("Begins With", c) for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"] + [("Greater Than", "ZZZZZZZZ")]
    seen, out = set(), []
    for op, value in buckets:
        part, pages = lobbyist_page(op, value, include_past, lobbyist)
        if pages > 1:
            sys.exit("more than 100 registrations starting with %r; narrow by lobbyist name" % value)
        for r in part:
            if tuple(r) not in seen:
                seen.add(tuple(r))
                out.append(r)
    return header + sorted(out, key=lambda r: r[0].lower())


def contributions(name, date_from, date_to):
    search_page = "SearchEfilingContributors.aspx"
    results_page = "SearchResultsByContributions.aspx"
    name_field = "ContNameTextBox"
    opener = session()
    url = CF_BASE + search_page
    form = fetch(opener, url)
    if (P + name_field) not in form:
        sys.exit("field %s not found on %s; the form has changed" % (name_field, search_page))
    data = hidden_fields(form)
    data.update({
        "__EVENTTARGET": P + "PerformSearchLinkButton",
        "__EVENTARGUMENT": "",
        P + name_field: name,
    })
    # The POST answers with a frameset that redirects; the results live in the session,
    # so the results page has to be requested on the same cookie jar.
    fetch(opener, url, data, referer=url)
    page = fetch(opener, CF_BASE + results_page, referer=url)
    count = re.search(r'id="ctl00_ContentPlaceHolder1_CountLabel"[^>]*>([^<]*)', page)
    print(count.group(1).strip() if count else "no record count on results page", file=sys.stderr)
    export = hidden_fields(page)
    export.update({"__EVENTTARGET": P + "ExportToCSVLinkButton", "__EVENTARGUMENT": ""})
    body = fetch(opener, CF_BASE + results_page, export, referer=CF_BASE + results_page)
    if body.lstrip().startswith("<"):
        sys.exit("CSV export returned HTML; fall back to the results grid at " + CF_BASE + results_page)
    rows = [[c.strip() for c in r] for r in csv.reader(body.splitlines())]
    if not (date_from or date_to) or not rows:
        return rows
    # The form's date boxes are Telerik widgets whose state is built in the browser, and a
    # plain POST of the date text is ignored, so the range is applied to the export here.
    col = rows[0].index("ContributionDate")
    parse = lambda s: datetime.datetime.strptime(s, "%m/%d/%Y").date()
    lo = parse(date_from) if date_from else datetime.date.min
    hi = parse(date_to) if date_to else datetime.date.max
    kept = [r for r in rows[1:] if len(r) > col and r[col] and lo <= parse(r[col]) <= hi]
    print("%d records in the requested date range." % len(kept), file=sys.stderr)
    return [rows[0]] + kept


ROSTER_PATH = os.path.join("skills", "scp-meeting-record", "references", "officials.md")
SUFFIX = re.compile(r"[,\s]+(jr|sr|ii|iii|iv|v)\.?$", re.I)


def find_roster(given=None):
    """The optional scp-civics officials roster. Checks a sibling checkout, then the home plugin
    folder, then installed plugin copies, so bayou never depends on where scp-civics lives, or on having it."""
    if given:
        return given if os.path.isfile(given) else None
    here = os.path.dirname(os.path.abspath(__file__))
    plugins = os.path.expanduser(os.path.join("~", ".claude", "plugins"))
    spots = [os.path.join(here, "..", "..", "..", "scp-civics", ROSTER_PATH),
             os.path.join(plugins, "scp-civics", ROSTER_PATH)]
    spots += sorted(glob.glob(os.path.join(plugins, "cache", "*", "scp-civics", "*", ROSTER_PATH)), reverse=True)
    return next((os.path.normpath(p) for p in spots if os.path.isfile(p)), None)


def read_roster(path):
    """(generated date or '', [(name, section)]). The first table column is the name; a parenthetical is a seat."""
    generated, section, people = "", "", []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            m = re.search(r"Generated by .*? on (\d{4}-\d{2}-\d{2})", line)
            if m:
                generated = m.group(1)
            if line.startswith("## "):
                section = line[3:].strip()
            elif line.startswith("|") and not re.match(r"\|\s*(-+|Name)\s*\|", line):
                name = re.sub(r"\s*\(.*?\)", "", line.split("|")[1]).strip()
                if name:
                    people.append((name, section))
    return generated, people


def fold(text):
    plain = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z]", "", plain.lower())


def surname(name):
    parts = SUFFIX.sub("", name.strip()).split()
    return fold(parts[-1]) if parts else ""


def match_filers(path, people):
    """Contribution rows whose filer shares a surname with someone on the roster. Filers have separate name
    fields; a matching first name is labeled, because a surname alone is often someone else."""
    by_last = {}
    for name, section in people:
        by_last.setdefault(surname(name), []).append((name, section))
    out = [["match", "official", "section", "filer", "report", "contributor", "date", "amount"]]
    with open(path, newline="", encoding="utf-8", errors="replace") as fh:
        for r in csv.DictReader(fh):
            last, first = r.get("FilerLastName") or "", r.get("FilerFirstName") or ""
            for name, section in by_last.get(surname(last), []):
                given = fold(name.split()[0])
                full = bool(fold(first)) and (given.startswith(fold(first)) or fold(first).startswith(given))
                out.append(["first and last" if full else "last name only", name, section, (first + " " + last).strip(),
                            r.get("ReportNumber", ""), r.get("ContributorName", ""), r.get("ContributionDate", ""),
                            r.get("ContributionAmt", "")])
    return out


def officials(args):
    path = find_roster(args.roster)
    if not path:
        print("no officials roster found (it comes from the optional scp-civics plugin); give officials of "
              "interest by name instead. Nothing was checked against a roster.", file=sys.stderr)
        return 3
    generated, people = read_roster(path)
    if args.section:
        people = [p for p in people if re.search(args.section, p[1], re.I)]
    what = ("Roster %s" % path) if args.roster else "St. Charles Parish roster (scp-civics)"
    print("%s generated %s, %d names. It lists the officials it names as of that date; a name match is a lead, "
          "not an identification." % (what, generated or "on an unknown date", len(people)), file=sys.stderr)
    rows = match_filers(args.contributions, people) if args.contributions else [["official", "section"]] + people
    csv.writer(sys.stdout).writerows(rows)
    return 0


PFD_SEARCH = "https://ethics.la.gov/PFDisclosure/SearchByOffice.aspx"
PFD_BASE = "https://ethics.la.gov/PFDisclosure/"


def pfd_search(office, last="", first=""):
    """Filers whose office contains `office`. Returns (opener, results url, results page, rows)."""
    opener = session()
    form = fetch(opener, PFD_SEARCH)
    data = hidden_fields(form)
    data.update({
        P + "TypeDropDownList": "Select one...", P + "ElectYearDropDownList": "2026",
        P + "ElectionDateDropDownList": "Select One...", P + "CalendarDropDownList": "Select One...",
        P + "ExtFiledDropDownList": "Select One...",
        P + "OfficeDropDownList": "Contains", P + "OfficeTextBox": office,
        P + "FirstNameDropDownList": "Contains", P + "FirstNameTextBox": first,
        P + "LastNameDropDownList": "Contains", P + "LastNameTextBox": last,
        P + "AndOrRadioButtonList": "AND", P + "OrderByDropDownList": "LastName,FirstName",
        P + "PageSizeDropDownList": "100", P + "SearchButton": "Find Records",
    })
    resp = opener.open(urllib.request.Request(PFD_SEARCH, urllib.parse.urlencode(data).encode(),
                                              dict(UA, Referer=PFD_SEARCH)), timeout=180)
    url, page = resp.geturl(), resp.read().decode("utf-8", "replace")
    if "SearchResultsByOffice" not in url:
        sys.exit("disclosure search did not reach its results page; the form may have changed")
    rows = parse_pfd_results(page)
    if re.search(r"GridView1\$ctl\d+\$ctl\d+','Page\$", page):
        print("more than 100 filers; only the first page was read. Narrow --office or add --last.", file=sys.stderr)
    return opener, url, page, rows


def parse_pfd_results(page):
    rows = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", page, re.S):
        btn = re.search(r"__doPostBack\('([^']*LinkButton\d)'", tr)
        cells = [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", c))).strip()
                 for c in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
        if btn and len(cells) >= 3:
            rows.append({"name": cells[0], "office": cells[1], "tier": cells[2],
                         "extension": cells[3] if len(cells) > 3 else "", "target": btn.group(1)})
    return rows


def pfd_reports(opener, results_url, results_page, target):
    """The report list on a filer's Details page; reached only by the results page's postback,
    because Details.aspx fetched directly comes back without rows."""
    data = hidden_fields(results_page)
    data.update({"__EVENTTARGET": target, "__EVENTARGUMENT": ""})
    resp = opener.open(urllib.request.Request(results_url, urllib.parse.urlencode(data).encode(),
                                              dict(UA, Referer=results_url)), timeout=180)
    return resp.geturl(), parse_pfd_details(resp.read().decode("utf-8", "replace"))


def parse_pfd_details(page):
    out = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", page, re.S):
        link = re.search(r'href="(PFD\d+/[^"]+)"[^>]*>(.*?)</a>', tr, re.S)
        cells = [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", c))).strip()
                 for c in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
        if link and len(cells) >= 5:
            out.append({"report": re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", link.group(2)))).strip(),
                        "report_id": link.group(1).split("/")[0], "type": cells[1], "tier": cells[2],
                        "filed": cells[3], "offices": cells[4], "url": PFD_BASE + link.group(1)})
    return out


def report_sort_key(r):
    year = re.match(r"(\d{4})", r["report"])
    try:
        filed = datetime.datetime.strptime(r["filed"], "%m/%d/%Y").date()
    except ValueError:
        filed = datetime.date.min
    return (int(year.group(1)) if year else 0, filed)


# Filers type their own office text on each report, so one seat appears as "St. Charles Parish
# Council / District 6", "Councilman / District 2 / St. Charles" and "Council Member, at Large".
OFFICE_FILLER = {"parish", "of", "the", "and", "member", "members"}


def office_words(text):
    plain = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return re.findall(r"[a-z0-9]+", plain)


def office_matches(query, offices):
    """Every non-filler query word starts some word of the report's office text."""
    have = office_words(offices)
    need = [w for w in office_words(query) if w not in OFFICE_FILLER]
    return all(any(h.startswith(w) for h in have) for w in need)


def pfd(args):
    opener, url, page, filers = pfd_search(args.office, args.last or "", args.first or "")
    print("%d filer rows for office containing %r. Search page: %s" % (len(filers), args.office, url), file=sys.stderr)
    if not (args.reports or args.download):
        out = [["name", "office", "tier", "extension"]] + [[f["name"], f["office"], f["tier"], f["extension"]] for f in filers]
        csv.writer(sys.stdout).writerows(out)
        return 0
    header = ["name", "report", "report_id", "type", "tier", "filed", "offices", "url", "saved"]
    out, seen, scans = [header], set(), []
    for f in filers:
        if f["name"] in seen:  # one Details page per person; the search lists a row per office held
            continue
        seen.add(f["name"])
        try:
            _, reports = pfd_reports(opener, url, page, f["target"])
        except OSError as e:
            print("reports not read for %s: %s" % (f["name"], e), file=sys.stderr)
            continue
        # Details is keyed by the name string alone, so a namesake's reports can sit on the same page.
        want = args.match or args.office
        mine = reports if args.all_offices else [r for r in reports if office_matches(want, r["offices"])]
        if reports and not mine:
            print("%s: no report's office matches %r (offices on file: %s); rerun with --last and --all-offices to see them"
                  % (f["name"], want, "; ".join(sorted({r["offices"] for r in reports}))), file=sys.stderr)
        if args.latest:
            annual = [r for r in mine if r["type"].lower().startswith("annual")] or mine
            mine = sorted(annual, key=report_sort_key)[-1:]
        for r in mine:
            saved = ""
            if args.download:
                os.makedirs(args.download, exist_ok=True)
                safe = re.sub(r"[^A-Za-z0-9]+", "_", f["name"]).strip("_")
                saved = os.path.join(args.download, "%s_%s_%s.pdf" % (safe, re.sub(r"\W+", "", r["report"])[:20], r["report_id"]))
                if not os.path.exists(saved):
                    body = opener.open(urllib.request.Request(r["url"], headers=UA), timeout=180).read()
                    if not body.startswith(b"%PDF"):
                        print("not a PDF: %s" % r["url"], file=sys.stderr)
                        continue
                    with open(saved, "wb") as fh:
                        fh.write(body)
                # E-filed reports carry a text layer; paper filings are page scans with no fonts at all.
                with open(saved, "rb") as fh:
                    if b"/Font" not in fh.read():
                        scans.append(saved)
            out.append([f["name"], r["report"], r["report_id"], r["type"], r["tier"], r["filed"], r["offices"], r["url"], saved])
    csv.writer(sys.stdout).writerows(out)
    if args.download:
        print("Reports saved under %s." % args.download, file=sys.stderr)
        for path in scans:
            print("no text layer (paper filing): OCR with bayou:document-ocr: %s" % path, file=sys.stderr)
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    lob = sub.add_parser("lobbyists")
    lob.add_argument("company", nargs="?", default="")
    lob.add_argument("--lobbyist", default="", help="lobbyist last name; alone, lists all of that lobbyist's clients")
    lob.add_argument("--past", action="store_true", help="include ended representations")
    cf = sub.add_parser("contributions")
    cf.add_argument("name")
    cf.add_argument("--from", dest="date_from")
    cf.add_argument("--to", dest="date_to")
    of = sub.add_parser("officials", help="optional: the scp-civics roster, or a contributions CSV checked against it")
    of.add_argument("--contributions", help="CSV saved from the contributions command")
    of.add_argument("--section", help="regex on the roster section, such as 'Parish Council|Planning'")
    of.add_argument("--roster", help="roster file; found automatically if scp-civics is installed")
    pf = sub.add_parser("pfd", help="personal financial disclosure filers and reports, by office")
    pf.add_argument("--office", required=True,
                    help="text the Ethics site matches inside the filer's own office wording; the jurisdiction "
                         "('St. Charles') is safest, since one seat is typed several ways")
    pf.add_argument("--match", help="words every kept report's office must start, such as 'council' "
                                    "(matches Councilman, Council Member); default: the --office words")
    pf.add_argument("--last", help="filer last name (contains)")
    pf.add_argument("--first", help="filer first name (contains)")
    pf.add_argument("--reports", action="store_true", help="list each filer's reports")
    pf.add_argument("--latest", action="store_true", help="keep only each filer's latest annual report")
    pf.add_argument("--download", metavar="DIR", help="save the report PDFs here (implies --reports)")
    pf.add_argument("--all-offices", action="store_true", help="keep reports filed for other offices too")
    args = ap.parse_args()
    if args.cmd == "pfd":
        sys.exit(pfd(args))
    if args.cmd == "officials":
        sys.exit(officials(args))
    if args.cmd == "lobbyists":
        if not (args.company or args.lobbyist):
            ap.error("give a company name, --lobbyist, or both")
        rows = lobbyists(args.company, args.past, args.lobbyist)
    else:
        rows = contributions(args.name, args.date_from, args.date_to)
    csv.writer(sys.stdout).writerows(rows)


if __name__ == "__main__":
    main()
