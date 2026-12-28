#!/usr/bin/env python3
"""Read EPA ECHO's bulk download zips from ~/.cache/bayou/echo/ (standard library only).

  uninspected  Louisiana facilities with recorded noncompliance and no recorded inspection in N years,
               each checked against LDEQ's own inspection reports in EDMS
  rows         stream one member of a zip, filtered on a column
  fetch        download a zip (states its size and needs --yes)

Exit codes: 2 bad arguments, 4 a download needs confirmation, 5 source down.
"""
import argparse
import collections
import csv
import datetime as dt
import io
import json
import os
import re
import shutil
import sys
import urllib.error
import urllib.request
import zipfile
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

CACHE = os.path.expanduser("~/.cache/bayou/echo")
BASE = "https://echo.epa.gov/files/echodownloads/"
EDMS = "https://edms.deq.louisiana.gov/edmsv2/"
AIR, WATER = "ICIS-AIR_downloads.zip", "npdes_downloads.zip"

# Alphabetical order gives each parish its county FIPS code: 001, 003, ... 127.
PARISHES = ["Acadia", "Allen", "Ascension", "Assumption", "Avoyelles", "Beauregard", "Bienville", "Bossier",
            "Caddo", "Calcasieu", "Caldwell", "Cameron", "Catahoula", "Claiborne", "Concordia", "De Soto",
            "East Baton Rouge", "East Carroll", "East Feliciana", "Evangeline", "Franklin", "Grant", "Iberia",
            "Iberville", "Jackson", "Jefferson", "Jefferson Davis", "Lafayette", "Lafourche", "La Salle",
            "Lincoln", "Livingston", "Madison", "Morehouse", "Natchitoches", "Orleans", "Ouachita",
            "Plaquemines", "Pointe Coupee", "Rapides", "Red River", "Richland", "Sabine", "St. Bernard",
            "St. Charles", "St. Helena", "St. James", "St. John the Baptist", "St. Landry", "St. Martin",
            "St. Mary", "St. Tammany", "Tangipahoa", "Tensas", "Terrebonne", "Union", "Vermilion", "Vernon",
            "Washington", "Webster", "West Baton Rouge", "West Carroll", "West Feliciana", "Winn"]

SNC_EFFLUENT, SNC_SCHEDULE, NOT_REPORTED = {"E", "X"}, {"S", "T"}, {"D", "W"}
OFF_SITE_AIR = {"FFO", "PFF"}


class SourceError(Exception):
    pass


class NotCached(Exception):
    pass


# ---------------------------------------------------------------- bulk reader

def zip_path(zip_name, cache=None):
    path = os.path.join(cache or CACHE, zip_name)
    if not os.path.exists(path):
        raise NotCached(zip_name)
    return path


def read(zip_name, member, where, cache=None):
    """Rows of one member, as dicts, in which any column named in `where` holds one of its values.
    Members run to millions of rows, so a dict is built only for a match. ICIS_PERMITS holds NUL bytes,
    which the csv module rejects."""
    with zipfile.ZipFile(zip_path(zip_name, cache)) as z, z.open(member + ".csv") as fh:
        text = io.TextIOWrapper(fh, encoding="utf-8", newline="")
        table = csv.reader(line.replace("\0", "") for line in text)
        head = next(table)
        tests = [(head.index(c), values) for c, values in where.items()]
        for row in table:
            for i, values in tests:
                if row[i] in values:
                    yield dict(zip(head, row))
                    break


def built(zip_name, member, cache=None):
    """Date EPA built the member, read from inside the zip."""
    with zipfile.ZipFile(zip_path(zip_name, cache)) as z:
        return dt.date(*z.getinfo(member + ".csv").date_time[:3])


def _select(job):
    return list(read(*job))


def select(jobs):
    """Run several read() calls at once, one process each."""
    with ProcessPoolExecutor(min(len(jobs), 3)) as pool:
        return list(pool.map(_select, jobs))


# ---------------------------------------------------------------- dates

def iso(s):
    """MM/DD/YYYY or MM-DD-YYYY to YYYY-MM-DD; blank stays blank."""
    m = re.match(r"(\d\d)[/-](\d\d)[/-](\d{4})$", (s or "").strip())
    return "%s-%s-%s" % (m[3], m[1], m[2]) if m else ""


def quarter(yearqtr):
    """(first day, last day) of a YEARQTR. It is a federal fiscal quarter: 20261 is Oct-Dec 2025."""
    fy, q = int(yearqtr[:4]), int(yearqtr[4])
    y, m = (fy - 1, 10) if q == 1 else (fy, 3 * q - 5)
    nxt = dt.date(y + 1, 1, 1) if m == 10 else dt.date(y, m + 3, 1)
    return dt.date(y, m, 1), nxt - dt.timedelta(1)


def years_before(day, n):
    try:
        return day.replace(year=day.year - n)
    except ValueError:
        return day.replace(year=day.year - n, day=28)


# ---------------------------------------------------------------- the join

def fold(s):
    return re.sub(r"[^a-z]", "", s.lower().replace("saint ", "st "))


def parish_index(name):
    key = re.sub(r"parish$", "", fold(name))
    for i, p in enumerate(PARISHES):
        if key == fold(p) or (key == "stjohn" and p.startswith("St. John")):
            return i
    raise ValueError("not a Louisiana parish: %s" % name)


def num(s):
    return int(float(s or 0))


def quarter_kinds(r):
    """What a quarterly row records. Status codes P, Q, R, U and blank carry over an older problem or say
    nothing, so on their own they are not noncompliance in that quarter."""
    code, kinds = r["HLRNC"].strip(), set()
    if num(r["NUME90Q"]) or code in SNC_EFFLUENT:
        kinds.add("limit")
    if num(r["NUMCVDT"]) or num(r["NUMPSCH"]) or code in SNC_SCHEDULE:
        kinds.add("schedule")
    if num(r["NUMSVCD"]):
        kinds.add("event")
    if num(r["NUMD8090Q"]) or code in NOT_REPORTED:
        kinds.add("report")
    if not kinds and code in ("N", "V"):
        kinds.add("unspecified")
    return kinds


def last_visits(inspections, registry_of, day, id_col):
    """Latest inspection by registry ID, because one plant's visit may be filed under a sibling permit."""
    last = {}
    for r in inspections:
        d = day(r)
        key = registry_of.get(r[id_col]) or r[id_col]
        if d and d > last.get(key, {}).get("date", ""):
            last[key] = {"date": d, "agency": {"S": "state", "E": "EPA"}.get(r["STATE_EPA_FLAG"], "unknown"),
                         "type": r["COMP_MONITOR_TYPE_DESC"], "id": r[id_col]}
    return last


def water(indexes, years, cache=None):
    as_of = built(WATER, "NPDES_QNCR_HISTORY", cache)
    start = years_before(as_of, years)
    codes = {"LA%03d" % (2 * i + 1): PARISHES[i] for i in indexes}
    fac = {r["NPDES_ID"]: r for r in read(WATER, "ICIS_FACILITIES", {"COUNTY_CODE": codes}, cache)}
    registry = {k: r["FACILITY_UIN"] for k, r in fac.items()}
    ids, regs = set(fac), {v for v in registry.values() if v}
    permits, qncr, insp = select([
        (WATER, "ICIS_PERMITS", {"EXTERNAL_PERMIT_NMBR": ids}, cache),
        (WATER, "NPDES_QNCR_HISTORY", {"NPDES_ID": ids}, cache),
        (WATER, "NPDES_INSPECTIONS", {"NPDES_ID": ids, "REGISTRY_ID": regs}, cache)])
    for r in insp:
        registry.setdefault(r["NPDES_ID"], r["REGISTRY_ID"])
    permit = {}
    for r in permits:
        k = r["EXTERNAL_PERMIT_NMBR"]
        if k not in permit or num(r["VERSION_NMBR"]) > num(permit[k]["VERSION_NMBR"]):
            permit[k] = r
    last = last_visits(insp, registry,
                       lambda r: iso(r["ACTUAL_END_DATE"]) or iso(r["ACTUAL_BEGIN_DATE"]), "NPDES_ID")
    seen = collections.defaultdict(dict)
    for r in qncr:
        first, end = quarter(r["YEARQTR"])
        kinds = quarter_kinds(r)
        if kinds and first >= start and end < as_of:
            seen[r["NPDES_ID"]][end.isoformat()] = kinds
    out, n = [], collections.Counter()
    for k, quarters in seen.items():
        p, f = permit.get(k, {}), fac[k]
        if p.get("PERMIT_STATUS_CODE") not in ("EFF", "ADC"):
            n["inactive"] += 1
            continue
        n["noncompliant"] += 1
        visit = last.get(registry[k] or k)
        if visit and visit["date"] >= start.isoformat():
            continue
        count = collections.Counter(x for kinds in quarters.values() for x in kinds)
        out.append({"program": "water", "id": k, "registry_id": registry[k], "name": f["FACILITY_NAME"].strip(),
                    "city": f["CITY"], "parish": codes[f["COUNTY_CODE"]],
                    "class": {"M": "major", "N": "non-major"}.get(p["MAJOR_MINOR_STATUS_FLAG"], "unknown"),
                    "permit_since": iso(p["ORIGINAL_ISSUE_DATE"]),
                    "new_permit": iso(p["ORIGINAL_ISSUE_DATE"]) > start.isoformat(), "quarters": len(quarters),
                    "kinds": dict(count), "latest": max(quarters),
                    "reports_only": set(count) == {"report"}, "last_inspection": visit})
    return out, {"as_of": as_of.isoformat(), "start": start.isoformat(), **n}


def air(indexes, years, cache=None):
    as_of = built(AIR, "ICIS-AIR_VIOLATION_HISTORY", cache)
    start = years_before(as_of, years).isoformat()
    names = {fold(PARISHES[i]): PARISHES[i] for i in indexes}
    fac = {r["PGM_SYS_ID"]: r for r in read(AIR, "ICIS-AIR_FACILITIES", {"STATE": {"LA"}}, cache)
           if fold(r["COUNTY_NAME"]) in names}
    registry = {k: r["REGISTRY_ID"] for k, r in fac.items()}
    viol, evals = select([(AIR, "ICIS-AIR_VIOLATION_HISTORY", {"PGM_SYS_ID": set(fac)}, cache),
                          (AIR, "ICIS-AIR_FCES_PCES", {"PGM_SYS_ID": set(fac)}, cache)])
    last = last_visits([r for r in evals if r["COMP_MONITOR_TYPE_CODE"] not in OFF_SITE_AIR], registry,
                       lambda r: iso(r["ACTUAL_END_DATE"]), "PGM_SYS_ID")
    seen, undated, n = collections.defaultdict(list), set(), collections.Counter()
    for r in viol:
        k, kind = r["PGM_SYS_ID"], r["ENF_RESPONSE_POLICY_CODE"]
        if fac[k]["AIR_OPERATING_STATUS_CODE"] == "CLS":
            continue
        day = next((iso(r[c]) for c in ("HPV_DAYZERO_DATE", "EARLIEST_FRV_DETERM_DATE", "DSCV_PATHWAY_DATE",
                                        "NFTC_PATHWAY_DATE") if iso(r[c])), "")
        still_open = kind == "HPV" and not iso(r["HPV_RESOLVED_DATE"])
        if not day:
            undated.add(k)
        elif day >= start or still_open:
            seen[k].append((day, kind + (" (no resolved date)" if still_open else "")))
    out = []
    for k, events in seen.items():
        n["noncompliant"] += 1
        visit = last.get(registry[k] or k)
        if visit and visit["date"] >= start:
            continue
        f = fac[k]
        out.append({"program": "air", "id": k, "registry_id": registry[k], "name": f["FACILITY_NAME"].strip(),
                    "city": f["CITY"], "parish": names[fold(f["COUNTY_NAME"])],
                    "class": f["AIR_POLLUTANT_CLASS_DESC"] or "unknown", "permit_since": "", "new_permit": False,
                    "quarters": None, "kinds": dict(collections.Counter(e[1] for e in events)),
                    "latest": max(events)[0], "reports_only": False, "last_inspection": visit})
    n["undated"] = len(undated)
    return out, {"as_of": as_of.isoformat(), "start": start, **n}


# ---------------------------------------------------------------- LDEQ's own record

def post(url, body):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={
        "content-type": "application/json", "accept": "application/json",
        "user-agent": "Mozilla/5.0 (bayou-echo-search)"})
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (OSError, ValueError) as e:
        raise SourceError("EDMS: %s" % e)


STOP = {"llc", "inc", "lp", "co", "corp", "company", "the", "of", "and", "la", "louisiana", "plant", "facility"}


def words(s):
    return {w for w in re.findall(r"[a-z0-9]+", s.lower().replace("'", "")) if w not in STOP}


def find_ais(name, parish):
    """LDEQ AI records whose name and parish agree with an ECHO facility: [(AI, name)], at most three."""
    pieces = [p.strip() for p in re.split(r"\s*-+\s+|\s-+|:\s+", name) if len(p.strip()) > 5]
    for term in dict.fromkeys([name] + pieces[::-1]):
        hits = post(EDMS + "aiSearch/filter", {
            "filter": {"keywordSearchType": "Name", "fuzzyMatch": False, "keyword": '"%s"' % term.replace('"', "")},
            "refinerFilter": {"regions": [], "regionIds": [], "parishes": [], "cities": [], "typeNames": [],
                              "typeCodes": []},
            "start": 0, "rows": 100, "sort": "name", "asc": False, "highlight": False}).get("data") or []
        good = []
        for h in hits:
            a, b = words(name), words(h.get("name") or "")
            where = fold(h.get("parish") or "")
            if a & b and len(a & b) * 2 >= len(a) and where in (fold(parish), "multiparish", ""):
                good.append((str(h["id"]), h["name"]))
        if 0 < len(good) <= 3:
            return good
    return []


def edms_reports(ai, media, start, end):
    """Dates of LDEQ inspection reports for one AI and medium. The Inspections function also holds letters and
    lab-quality studies, so only the Inspection subtype counts."""
    dates, skip = set(), 0
    while True:
        j = post(EDMS + "documentSearch/filter", {
            "filter": {"numberOfRecordsPerPage": 500, "skip": skip, "totalCount": 0, "filters": [], "keywords": [],
                       "keywordValues": [], "descriptionMode": "Exact", "contentSearchMode": "Exact",
                       "descriptionFuzzy": False,
                       "documentDateRange": {"start": start + "T00:00:00Z", "end": end + "T23:59:59Z"},
                       "entryDateRange": {"start": None, "end": None}, "aiInformation": ai},
            "refinerFilter": {"documentDates": [], "functions": ["Inspections"], "medias": [], "documentTypes": [],
                              "documentSubtypes": [], "ais": [], "activities": [], "classifications": [],
                              "pwsids": []},
            "start": skip, "rows": 500, "sort": "documentDate", "asc": True, "highlight": False})
        docs = j.get("data") or []
        dates |= {(d.get("documentDate") or "")[:10] for d in docs
                  if d.get("documentSubtype") == "Inspection" and media in (d.get("media") or [])}
        skip += 500
        if not docs or skip >= j.get("total", 0):
            return sorted(dates - {""})


def check_ldeq(rows, start, end):
    """Label each row with what LDEQ's EDMS shows. ECHO misses many LDEQ inspections."""
    def one(r):
        try:
            r["ldeq_ai"] = find_ais(r["name"], r["parish"])
            if not r["ldeq_ai"]:
                r["ldeq"], r["ldeq_dates"] = "not matched", []
                return
            media = "Air Quality" if r["program"] == "air" else "Surface Water"
            r["ldeq_dates"] = sorted({d for ai, _ in r["ldeq_ai"] for d in edms_reports(ai, media, start, end)})
            r["ldeq"] = "inspected" if r["ldeq_dates"] else "none found"
        except SourceError as e:
            r["ldeq"], r["ldeq_dates"], r["ldeq_error"] = "check failed", [], str(e)
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(one, rows))


# ---------------------------------------------------------------- output

GROUPS = [("none found", "No inspection in ECHO, and no inspection report found in EDMS under the matched AI"),
          ("not matched", "No inspection in ECHO; no LDEQ AI matched, so look it up by hand before naming it"),
          ("check failed", "No inspection in ECHO; the EDMS check failed, so rerun before naming it"),
          ("unchecked", "No inspection in ECHO; EDMS not checked, so do not publish"),
          ("inspected", "REMOVED: LDEQ has an inspection report on file that ECHO lacks")]
KIND_TEXT = {"limit": "over a limit", "schedule": "missed schedule", "event": "single event",
             "report": "late or missing report", "unspecified": "type not given"}


def order(r):
    return (r["reports_only"], -(r["quarters"] or 0), r["name"])


def line(r):
    if r["program"] == "water":
        what = "%d quarters: %s" % (r["quarters"], ", ".join(
            "%s %d" % (KIND_TEXT[k], v) for k, v in sorted(r["kinds"].items(), key=lambda x: -x[1])))
        if r["reports_only"]:
            what += " (REPORTS ONLY)"
    else:
        what = ", ".join("%s x%d" % x for x in sorted(r["kinds"].items()))
    v = r["last_inspection"]
    seen = "%s (%s, %s)" % (v["date"], v["agency"], v["type"]) if v else "none ever recorded"
    text = "- %s | %s | %s, %s | %s%s\n    %s; latest %s\n    last in ECHO: %s" % (
        r["name"], r["id"], r["city"], r["parish"], r["class"],
        " | permit since " + r["permit_since"] + (" (NEWER THAN THE WINDOW)" if r["new_permit"] else "")
        if r["permit_since"] else "", what, r["latest"], seen)
    if r.get("ldeq_ai"):
        text += "\n    LDEQ AI %s" % "; ".join("%s %s" % x for x in r["ldeq_ai"])
    if r["ldeq_dates"]:
        text += "\n    LDEQ reports: %s" % ", ".join(r["ldeq_dates"])
    return text


def cmd_uninspected(a):
    try:
        indexes = range(len(PARISHES)) if a.statewide else [parish_index(p) for p in a.parish or []]
    except ValueError as e:
        sys.exit(str(e))
    if not indexes:
        print("give --parish NAME (repeatable) or --statewide", file=sys.stderr)
        return 2
    rows, scope = [], {}
    for name, fn in (("water", water), ("air", air)):
        if a.program in (name, "both"):
            found, scope[name] = fn(indexes, a.years)
            rows += found
    if a.statewide or a.no_edms:
        for r in rows:
            r["ldeq"], r["ldeq_dates"] = "unchecked", []
    else:
        for name in scope:
            check_ldeq([r for r in rows if r["program"] == name], scope[name]["start"],
                       dt.date.today().isoformat())
    rows.sort(key=order)
    if a.json:
        print(json.dumps({"scope": scope, "facilities": rows}, indent=1))
        return 0
    for name, s in scope.items():
        print("%s: ECHO file built %s; window from %s. %d active facilities with recorded noncompliance, "
              "%d with no recorded inspection." % (name.upper(), s["as_of"], s["start"], s.get("noncompliant", 0),
                                                    sum(r["program"] == name for r in rows)))
        if s.get("inactive"):
            print("  Left out: %d permits with noncompliance that are expired, terminated or retired." % s["inactive"])
        if s.get("undated"):
            print("  Left out: %d facilities whose violation records carry no date." % s["undated"])
    for key, title in GROUPS:
        part = [r for r in rows if r["ldeq"] == key]
        if part:
            print("\n%s (%d)" % (title, len(part)))
            print("\n".join(line(r) for r in part))
    return 0


def cmd_rows(a):
    w = None
    for r in read(a.zip, a.member, {a.column: set(a.values)}):
        if w is None:
            w = csv.DictWriter(sys.stdout, list(r))
            w.writeheader()
        w.writerow(r)
    return 0


def cmd_fetch(a):
    url, path = BASE + a.zip, os.path.join(CACHE, a.zip)
    os.makedirs(CACHE, exist_ok=True)
    try:
        with urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=60) as resp:
            size, changed = int(resp.headers["content-length"]), resp.headers["last-modified"]
        print("%s: %.0f MB, published %s; %.0f GB free on disk" % (
            a.zip, size / 1e6, changed, shutil.disk_usage(CACHE).free / 1e9))
        if not a.yes:
            print("Not downloaded. Confirm with the user, then rerun with --yes.")
            return 4
        with urllib.request.urlopen(url, timeout=120) as resp, open(path + ".part", "wb") as out:
            shutil.copyfileobj(resp, out, 1 << 20)
        if os.path.getsize(path + ".part") != size or not zipfile.is_zipfile(path + ".part"):
            raise SourceError("%s arrived incomplete; the cached copy was kept" % a.zip)
        os.replace(path + ".part", path)
    except OSError as e:
        raise SourceError("%s: %s" % (url, e))
    print("saved %s" % path)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("uninspected")
    p.add_argument("--parish", action="append")
    p.add_argument("--statewide", action="store_true", help="all parishes; never checked against EDMS")
    p.add_argument("--program", choices=["water", "air", "both"], default="both")
    p.add_argument("--years", type=int, default=5)
    p.add_argument("--no-edms", action="store_true")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_uninspected)
    p = sub.add_parser("rows")
    p.add_argument("zip")
    p.add_argument("member", help="without .csv")
    p.add_argument("column")
    p.add_argument("values", nargs="+")
    p.set_defaults(fn=cmd_rows)
    p = sub.add_parser("fetch")
    p.add_argument("zip")
    p.add_argument("--yes", action="store_true")
    p.set_defaults(fn=cmd_fetch)
    a = ap.parse_args(argv)
    try:
        return a.fn(a)
    except NotCached as e:
        print("%s is not cached. Run: echo_bulk.py fetch %s" % (e, e), file=sys.stderr)
        return 4
    except SourceError as e:
        print(e, file=sys.stderr)
        return 5


if __name__ == "__main__":
    sys.exit(main())
