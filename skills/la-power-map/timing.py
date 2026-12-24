#!/usr/bin/env python3
"""Set the timing of a giver's Louisiana contributions around an event against its own history.

    timing.py --contributions FILE.csv [FILE.csv ...] --giver REGEX --window LABEL=START:END [--window ...]
              [--baseline 2016:2025] [--incidents FILE] [--receipts DIR] [--no-sessions]

FILE.csv is `ethics_search.py contributions` output. Dates are MM/DD/YYYY or YYYY-MM-DD.
Text report on stdout. Standard library only; --receipts also needs pdftotext (poppler).
"""
import argparse
import collections
import csv
import datetime as dt
import html
import json
import os
import re
import subprocess
import sys
import urllib.request

UA = {"User-Agent": "Mozilla/5.0"}
SESSION_URL = "https://legis.la.gov/legis/SessionInfo/SessionInfo_%s.aspx"
REPORT_URL = "https://eap.ethics.la.gov/cfsearch/%s.pdf"
# Days either side of a gift in which the recipient's other receipts are listed.
NEARBY = 3

Gift = collections.namedtuple("Gift", "date amount recipient report")


def parse_date(text):
    text = text.strip()
    return dt.datetime.strptime(text, "%Y-%m-%d" if "-" in text else "%m/%d/%Y").date()


def parse_window(text):
    label, sep, span = text.rpartition("=")
    start, colon, end = span.partition(":")
    if not (sep and colon):
        raise ValueError("expected LABEL=START:END, got %r" % text)
    start, end = parse_date(start), parse_date(end)
    if end < start:
        raise ValueError("window %r ends before it starts" % text)
    return label, start, end


def money(text):
    return float(re.sub(r"[^\d.]", "", text) or 0)


def load_gifts(paths, giver):
    """(gifts sorted by date, {"counted": names, "not counted": names}). Recipients spell one giver many
    ways, so names left out that share the first word of a counted name are returned for a person to read."""
    keep = re.compile(giver, re.I)
    found, names = {}, {"counted": collections.Counter(), "not counted": collections.Counter()}
    for index, path in enumerate(paths):
        with open(path, newline="", encoding="utf-8-sig", errors="replace") as fh:
            for row in csv.DictReader(fh):
                name = " ".join(html.unescape(row.get("ContributorName") or "").upper().split())
                if row.get("ContributionType") != "CONTRIB" or not row.get("ContributionDate"):
                    continue
                if not keep.search(name):
                    names["not counted"][name] += 1
                    continue
                names["counted"][name] += 1
                who = " ".join(html.unescape(row.get("FilerFirstName", "") + " " + row.get("FilerLastName", "")).split())
                gift = Gift(parse_date(row["ContributionDate"]), money(row["ContributionAmt"]), who,
                            row.get("ReportNumber", ""))
                election = (row.get("ContributionDesignatedElectionAdditionInfo") or "").strip().lower()
                found.setdefault((gift.date, gift.amount, who.upper(), election), {}).setdefault(
                    (index, gift.report), []).append(gift)
    leads = set()
    for name in names["counted"]:
        words = [w for w in re.findall(r"\w+", name) if w != "THE"]
        leads.update(words[:1])
    names["not counted"] = collections.Counter(
        {name: n for name, n in names["not counted"].items() if leads & set(re.findall(r"\w+", name))})
    # A recipient lists a gift again in later and supplemental reports, while equal rows inside one report
    # are separate gifts, so each key keeps the report that lists it most often.
    return sorted(g for reports in found.values() for g in max(reports.values(), key=len)), names


def total(gifts, start, end):
    inside = [g.amount for g in gifts if start <= g.date <= end]
    return sum(inside), len(inside)


def placebo(gifts, length, observed, first, last):
    """(windows holding at least `observed` dollars, windows tried) over every start date."""
    starts = (last - first).days - length + 2
    hits = sum(total(gifts, first + dt.timedelta(i), first + dt.timedelta(i + length - 1))[0] >= observed
               for i in range(starts))
    return hits, starts


def shift(start, end, year):
    """The same calendar dates, with the start moved to `year`."""
    def move(day, to):
        return day.replace(year=to, day=28 if (day.month, day.day) == (2, 29) else day.day)

    return move(start, year), move(end, year + end.year - start.year)


def incident_dates(path):
    """Distinct dates from an EDMS index JSON (incident documents) or a text file, one date a line."""
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    if text.lstrip()[:1] in "[{":
        data = json.loads(text)
        docs = data if isinstance(data, list) else next(v for v in data.values() if isinstance(v, list))
        days = [d["documentDate"][:10] for d in docs
                if d.get("documentSubtype") == "Incident" or str(d.get("function", "")).startswith("Incidents")]
    else:
        days = [line for line in text.splitlines() if line.strip() and not line.startswith("#")]
    return sorted({parse_date(d) for d in days})


def within(days, first_year, last_year):
    return [d for d in days if first_year <= d.year <= last_year]


def after_incidents(gifts, incidents, length, observed):
    """Apply the window to every incident, so the one that was noticed is not the only one tested."""
    first, last = dt.date(incidents[0].year, 1, 1), dt.date(incidents[-1].year, 12, 31)
    spans = [(i, i + dt.timedelta(length - 1)) for i in incidents]
    covered = {a + dt.timedelta(n) for a, b in spans for n in range(length) if a + dt.timedelta(n) <= last}
    gift_days = {g.date for g in gifts if first <= g.date <= last}
    return {"incidents": len(incidents),
            "windows at least as large": sum(total(gifts, a, b)[0] >= observed for a, b in spans),
            "gift days": len(gift_days),
            "gift days in a window": len(gift_days & covered),
            "share of all days in a window": len(covered) / ((last - first).days + 1)}


def parse_session(page):
    text = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", page)).split())
    found = re.search(r"Convened on \w+, (\w+ \d+, \d{4}).{0,20}?Final Adjournment on \w+, (\w+ \d+, \d{4})", text)
    return tuple(dt.datetime.strptime(d, "%B %d, %Y").date() for d in found.groups()) if found else None


def sessions(years):
    """[(code, dates or None)] for each regular and extraordinary session page that exists."""
    out = []
    for year in sorted(years):
        for kind in ("RS", "1ES", "2ES", "3ES"):
            code = "%02d%s" % (year % 100, kind)
            url = SESSION_URL % code
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as resp:
                    # A session that never happened redirects elsewhere instead of returning 404.
                    if code.lower() in resp.geturl().lower():
                        out.append((code, parse_session(resp.read().decode("utf-8", "replace"))))
            except OSError as e:
                print("session %s not read: %s" % (code, e), file=sys.stderr)
    return out


def receipts(text, start, end):
    """[(date, amount)] on the contribution schedule (A-1) of a report's `pdftotext -layout` output,
    or None when the text has no such schedule."""
    schedule, seen, out = "", False, []
    for line in text.splitlines():
        head = re.match(r"\s*SCHEDULE ([A-F](?:-\d)?)\b", line)
        if head:
            schedule = head.group(1)
            seen = seen or schedule == "A-1"
            continue
        entry = re.search(r"(\d{1,2}/\d{1,2}/\d{4})\s+\$\s*([\d,]+\.\d\d)", line)
        if schedule == "A-1" and entry and start <= parse_date(entry.group(1)) <= end:
            out.append((parse_date(entry.group(1)), money(entry.group(2))))
    return out if seen else None


def report_text(report, folder):
    """Download one e-filed report and return its text."""
    pdf = os.path.join(folder, report + ".pdf")
    if not os.path.exists(pdf):
        with urllib.request.urlopen(urllib.request.Request(REPORT_URL % report, headers=UA), timeout=180) as resp:
            body = resp.read()
        if not body.startswith(b"%PDF"):
            raise OSError("not a PDF: " + REPORT_URL % report)
        with open(pdf, "wb") as fh:
            fh.write(body)
    return subprocess.run(["pdftotext", "-layout", pdf, "-"], check=True, capture_output=True).stdout.decode(
        "utf-8", "replace")


def show_receipts(gifts, folder):
    os.makedirs(folder, exist_ok=True)
    print("\nRecipients' other receipts within %d days of each gift (Schedule A-1)" % NEARBY)
    for gift in gifts:
        head = "%s %s $%s (%s)" % (gift.date, gift.recipient, format(gift.amount, ",.0f"), gift.report)
        try:
            found = receipts(report_text(gift.report, folder), gift.date - dt.timedelta(NEARBY),
                             gift.date + dt.timedelta(NEARBY))
        except (OSError, subprocess.CalledProcessError) as e:
            print("  %s: report not read: %s" % (head, e))
            continue
        if not found:
            print("  %s: no receipts parsed; read the PDF" % head)
            continue
        per_day = collections.Counter(day for day, _ in found)
        large = collections.Counter(day for day, amount in found if amount >= gift.amount)
        print("  " + head)
        for day in sorted(per_day):
            print("    %s: %d receipts, %d of them this large or larger" % (day, per_day[day], large[day]))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--contributions", nargs="+", required=True)
    ap.add_argument("--giver", required=True, help="regex on the upper-cased contributor name")
    ap.add_argument("--window", action="append", required=True, type=parse_window, metavar="LABEL=START:END")
    last_full = dt.date.today().year - 1
    ap.add_argument("--baseline", default="%d:%d" % (last_full - 9, last_full), metavar="FIRST:LAST",
                    help="calendar years the windows are compared with (default: last ten full years)")
    ap.add_argument("--incidents", help="EDMS index JSON or a list of dates, to apply each window to every incident")
    ap.add_argument("--receipts", metavar="DIR", help="save recipients' reports here and count nearby receipts")
    ap.add_argument("--no-sessions", action="store_true", help="skip the legislative session check (network)")
    args = ap.parse_args()

    gifts, names = load_gifts(args.contributions, args.giver)
    for kind, counted in names.items():
        print("Names %s (%d):" % (kind, len(counted)))
        for name, n in counted.most_common():
            print("  %4d  %s" % (n, name))
    if not gifts:
        sys.exit("no contribution matches --giver")
    first_year, last_year = (int(y) for y in args.baseline.split(":"))
    years = range(first_year, last_year + 1)
    annual = collections.Counter()
    for g in gifts:
        annual[g.date.year] += g.amount
    print("\nAnnual totals: " + ", ".join("%d $%s" % (y, format(annual[y], ",.0f")) for y in sorted(annual)
                                          if y >= first_year))
    incidents = within(incident_dates(args.incidents), first_year, last_year) if args.incidents else []

    for label, start, end in args.window:
        length = (end - start).days + 1
        observed, count = total(gifts, start, end)
        print("\n== %s: %s to %s (%d days): $%s in %d gifts" % (label, start, end, length,
                                                              format(observed, ",.0f"), count))
        for g in gifts:
            if start <= g.date <= end:
                print("  %s  $%s  %s  %s" % (g.date, format(g.amount, ",.0f"), g.recipient, g.report))
        if not observed:
            continue
        hits, tried = placebo(gifts, length, observed, dt.date(first_year, 1, 1), dt.date(last_year, 12, 31))
        print("  Windows this long in %s holding at least as much: %d of %d (%.1f%%)"
              % (args.baseline, hits, tried, 100 * hits / tried))
        print("  Same dates by year: " + ", ".join(
            "%d $%s" % (y, format(total(gifts, *shift(start, end, y))[0], ",.0f")) for y in years))
        if incidents:
            print("  Applied to every incident: " + ", ".join(
                "%s %s" % (k, format(v, ".3f") if isinstance(v, float) else v)
                for k, v in after_incidents(gifts, incidents, length, observed).items()))

    if not args.no_sessions:
        print("\nLegislative sessions overlapping a window, or the same window a year either side")
        spans = [(label, shift(start, end, start.year + off)) for label, start, end in args.window
                 for off in (-1, 0, 1)]
        found = sessions({d.year for _, span in spans for d in span})
        dateless = [code for code, dates in found if not dates]
        if dateless:
            print("  No convening dates on the pages for %s; some may never have been called. Check any "
                  "near a window by hand." % ", ".join(dateless))
        for code, dates in found:
            if not dates:
                continue
            for label, (start, end) in spans:
                if dates[0] <= end and start <= dates[1]:
                    print("  %s (%s to %s) overlaps %s %s to %s" % (code, dates[0], dates[1], label, start, end))

    if args.receipts:
        show_receipts([g for g in gifts if any(a <= g.date <= b for _, a, b in args.window)], args.receipts)

    print("\nThese are descriptive shares, not p-values: start dates overlap, giving is seasonal and "
          "election-driven, and a window picked after seeing the dates looks rarer than it is. "
          "Nothing here shows intent.")


if __name__ == "__main__":
    main()
