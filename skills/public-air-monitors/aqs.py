#!/usr/bin/env python3
"""EPA AQS reference monitor data (agency FRM/FEM and speciated samples), as published.

Two routes to the same records:

  1. AirData pre-generated files (https://aqs.epa.gov/aqsweb/airdata/download_files.html):
     keyless, national zips per year and parameter group, e.g. hourly_88101 (PM2.5 FRM/FEM),
     daily_SPEC (speciated PM2.5), hourly_VOCS and daily_VOCS (PAMS VOCs), daily_HAPS. EPA
     regenerates them twice a year, so the current year is partial and the newest months are
     missing. The page states the row count and size of each file; the hourly zips run to
     60-90 MB, so they are fetched only with --yes.
  2. The AQS Data Mart API (https://aqs.epa.gov/data/api): any parameter, scoped by site,
     county or box, but it needs a free email + key (AQS_EMAIL, AQS_KEY). Untested here: no
     key was on file when this was written.

Every row is written in the shared schema of references/reference-data-schema.md, which
skills/epa-webfire-reports/fenceline.js also writes. Values, units and flags are carried as
published; nothing is converted.

Usage:
  aqs.py files [--kind hourly|daily] [--year 2025]        # what AirData offers, with sizes
  aqs.py sites --file daily_VOCS --year 2025 --state LA   # sites and parameters in a file
  aqs.py airdata --file hourly_88101 --year 2025 --state LA --near 30.07,-90.55 --radius-km 15 \
      [--param 88101] [--from 2025-03-01 --to 2025-03-31] [--method-type FRM,FEM] \
      --out pm25.csv [--yes]
  aqs.py datamart --param 45201 --from 2025-01-01 --to 2025-12-31 \
      (--site 22-005-0004 | --county 22-033 | --box 29.8,-91.3,30.6,-89.9) --out benzene.csv
  aqs.py signup --email ADDRESS                          # only after the user agrees
  aqs.py --print-header

Exit status: 0 rows written or listed, 2 bad arguments or a download over the size guard
without --yes, 3 nothing matched, 5 an EPA source could not be read.
Stdlib only.
"""
import argparse
import csv
import datetime
import html
import io
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

# Stored keys come from scripts/bayou_creds.py: environment, then the OS keyring, then the file.
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "scripts"))
try:
    import bayou_creds
except ImportError:  # a claude.ai package carries only the skill folder, and no stored keys
    bayou_creds = None

AIRDATA = "https://aqs.epa.gov/aqsweb/airdata/"
DATAMART = "https://aqs.epa.gov/data/api/"
UA = "bayou-public-air-monitors/1.0 (research lookup)"
CACHE = os.path.expanduser("~/.cache/bayou/aqs-airdata")
SIZE_GUARD_KB = 25 * 1024

SCHEMA = [
    "source", "network", "site_id", "poc", "monitor_id", "site_name", "latitude", "longitude",
    "datum", "parameter_code", "parameter", "method_code", "method_type", "method_name",
    "sample_start_local", "sample_start_utc", "sample_end_local", "duration", "statistic",
    "value", "value_text", "unit", "mdl", "uncertainty", "qualifier", "validity", "event_type",
    "sample_type", "observation_count", "report_id", "frs_id", "date_of_last_change",
    "retrieved", "extra",
]

STATES = {
    "AL": "01", "AK": "02", "AZ": "04", "AR": "05", "CA": "06", "CO": "08", "CT": "09",
    "DE": "10", "DC": "11", "FL": "12", "GA": "13", "HI": "15", "ID": "16", "IL": "17",
    "IN": "18", "IA": "19", "KS": "20", "KY": "21", "LA": "22", "ME": "23", "MD": "24",
    "MA": "25", "MI": "26", "MN": "27", "MS": "28", "MO": "29", "MT": "30", "NE": "31",
    "NV": "32", "NH": "33", "NJ": "34", "NM": "35", "NY": "36", "NC": "37", "ND": "38",
    "OH": "39", "OK": "40", "OR": "41", "PA": "42", "RI": "44", "SC": "45", "SD": "46",
    "TN": "47", "TX": "48", "UT": "49", "VT": "50", "VA": "51", "WA": "53", "WV": "54",
    "WI": "55", "WY": "56", "PR": "72",
}


class SourceError(Exception):
    pass


def die(msg, code):
    print(msg, file=sys.stderr)
    sys.exit(code)


def today():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")


def credential(name, path=None):
    """The environment variable, else the stored key; path reads that one file instead (tests)."""
    if os.environ.get(name):
        return os.environ[name].strip()
    if bayou_creds is None:
        return None
    return bayou_creds.file_values(path).get(name) if path else bayou_creds.get(name)


def fetch(url, timeout=120):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except (urllib.error.URLError, OSError) as e:
        raise SourceError("%s: %s" % (url, e))


def state_code(s):
    if not s:
        return None
    s = s.strip().upper()
    if s.isdigit():
        return s.zfill(2)
    if s in STATES:
        return STATES[s]
    raise ValueError("unknown state %r: give a postal code (LA) or FIPS code (22)" % s)


# ---------------------------------------------------------------- AirData file catalog

CATALOG_RE = re.compile(
    r'href="(?P<name>(?:hourly|daily|annual)_[A-Za-z0-9_]+?)_(?P<year>\d{4})\.zip">[^<]*</a>'
    r'<BR>(?P<rows>[\d,]+) Rows<BR>(?P<kb>[\d,]+) KB<BR>As of (?P<asof>[\d-]+)', re.I)


def parse_catalog(page):
    """The download page's table: one entry per file with its stated rows, size and date."""
    out = []
    for m in CATALOG_RE.finditer(page):
        out.append({"file": m.group("name"), "year": int(m.group("year")),
                    "rows": int(m.group("rows").replace(",", "")),
                    "kb": int(m.group("kb").replace(",", "")), "as_of": m.group("asof")})
    return out


def catalog():
    page = fetch(AIRDATA + "download_files.html").decode("utf-8", "replace")
    cat = parse_catalog(page)
    if not cat:
        raise SourceError("AirData download page parsed to no files; its layout may have changed")
    return cat


def find_file(cat, name, year):
    for e in cat:
        if e["file"].lower() == name.lower() and e["year"] == year:
            return e
    return None


def open_airdata(name, year, yes, cache_dir=CACHE, refresh=False):
    """Path to the cached zip, downloading it when allowed by the size guard."""
    cat = catalog()
    entry = find_file(cat, name, year)
    if not entry:
        raise LookupError("AirData has no file %s_%d.zip (run `aqs.py files`)" % (name, year))
    os.makedirs(cache_dir, exist_ok=True)
    path = os.path.join(cache_dir, "%s_%d.zip" % (entry["file"], year))
    stamp = path + ".asof"
    cached_asof = open(stamp).read().strip() if os.path.exists(stamp) else None
    if os.path.exists(path) and not refresh and cached_asof == entry["as_of"]:
        print("using cached %s (as of %s)" % (path, entry["as_of"]), file=sys.stderr)
        return path, entry
    mb = entry["kb"] / 1024.0
    print("%s_%d.zip: %s rows, %.1f MB, as of %s (national file)" % (
        entry["file"], year, format(entry["rows"], ","), mb, entry["as_of"]), file=sys.stderr)
    if entry["kb"] > SIZE_GUARD_KB and not yes:
        die("not downloaded: %.1f MB is over the %d MB guard. Confirm with the user, then rerun "
            "with --yes." % (mb, SIZE_GUARD_KB // 1024), 2)
    data = fetch(AIRDATA + "%s_%d.zip" % (entry["file"], year), timeout=900)
    tmp = path + ".part"
    with open(tmp, "wb") as fh:
        fh.write(data)
    os.replace(tmp, path)
    with open(stamp, "w") as fh:
        fh.write(entry["as_of"])
    return path, entry


def iter_zip_csv(path):
    """Rows of the single CSV inside an AirData zip, read without extracting it."""
    with zipfile.ZipFile(path) as z:
        names = [n for n in z.namelist() if n.lower().endswith(".csv") and "/" not in n.strip("/")]
        if len(names) != 1:
            raise SourceError("%s: expected one CSV inside, found %r" % (path, z.namelist()))
        with z.open(names[0]) as raw:
            yield from csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8", errors="replace"))


# ---------------------------------------------------------------- normalizers

def _site_id(st, co, site):
    return "%s-%s-%s" % (st.zfill(2), co.zfill(3), site.zfill(4))


def _num(s):
    s = (s or "").strip().lstrip("<").strip()
    try:
        return repr(float(s)) if s else ""
    except ValueError:
        return ""


def _numtext(s):
    """A float rendered the way the source wrote it, so value_text round-trips."""
    return "" if s is None else str(s).strip()


def norm_airdata(row, retrieved):
    """One AirData CSV row (hourly or daily layout) in the shared schema."""
    sid = _site_id(row["State Code"], row["County Code"], row["Site Num"])
    hourly = "Time Local" in row
    out = dict.fromkeys(SCHEMA, "")
    out.update({
        "source": "aqs-airdata", "network": "AQS", "site_id": sid, "poc": row.get("POC", ""),
        "monitor_id": "%s-%s-%s" % (sid, row["Parameter Code"], row.get("POC", "")),
        "site_name": row.get("Local Site Name", ""), "latitude": row.get("Latitude", ""),
        "longitude": row.get("Longitude", ""), "datum": row.get("Datum", ""),
        "parameter_code": row["Parameter Code"], "parameter": row["Parameter Name"],
        "method_code": row.get("Method Code", ""), "method_type": row.get("Method Type", ""),
        "method_name": row.get("Method Name", ""), "unit": row.get("Units of Measure", ""),
        "date_of_last_change": row.get("Date of Last Change", ""), "retrieved": retrieved,
    })
    if hourly:
        v = row.get("Sample Measurement", "")
        out.update({
            "sample_start_local": "%sT%s" % (row["Date Local"], row["Time Local"]),
            "sample_start_utc": "%sT%s:00Z" % (row["Date GMT"], row["Time GMT"]),
            "duration": "1 HOUR", "statistic": "sample", "value": _num(v), "value_text": v,
            "mdl": row.get("MDL", ""), "uncertainty": row.get("Uncertainty", ""),
            "qualifier": row.get("Qualifier", ""), "observation_count": "1",
        })
    else:
        v = row.get("Arithmetic Mean", "")
        pct = row.get("Observation Percent", "")
        extra = {"pollutant_standard": row.get("Pollutant Standard", ""),
                 "first_max": row.get("1st Max Value", ""),
                 "first_max_hour": row.get("1st Max Hour", ""), "aqi": row.get("AQI", ""),
                 "obs_pct": pct}
        out.update({
            "sample_start_local": row["Date Local"], "duration": row.get("Sample Duration", ""),
            "statistic": "daily_mean", "value": _num(v), "value_text": v,
            "validity": ("obs_pct=%s" % pct) if pct else "", "event_type": row.get("Event Type", ""),
            "observation_count": row.get("Observation Count", ""),
            "extra": json.dumps({k: x for k, x in extra.items() if x not in ("", None)},
                                sort_keys=True),
        })
    return out


def norm_datamart(rec, retrieved):
    """One AQS Data Mart sampleData record (JSON) in the shared schema."""
    sid = _site_id(str(rec.get("state_code", "")), str(rec.get("county_code", "")),
                   str(rec.get("site_number", "")))
    v = rec.get("sample_measurement")
    out = dict.fromkeys(SCHEMA, "")
    utc = ""
    if rec.get("date_gmt") and rec.get("time_gmt"):
        utc = "%sT%s:00Z" % (rec["date_gmt"], rec["time_gmt"])
    out.update({
        "source": "aqs-datamart", "network": "AQS", "site_id": sid,
        "poc": _numtext(rec.get("poc")),
        "monitor_id": "%s-%s-%s" % (sid, rec.get("parameter_code", ""), _numtext(rec.get("poc"))),
        "site_name": rec.get("local_site_name") or "", "latitude": _numtext(rec.get("latitude")),
        "longitude": _numtext(rec.get("longitude")), "datum": rec.get("datum") or "",
        "parameter_code": str(rec.get("parameter_code", "")), "parameter": rec.get("parameter") or "",
        "method_code": _numtext(rec.get("method_code")), "method_type": rec.get("method_type") or "",
        "method_name": rec.get("method") or "",
        "sample_start_local": "%sT%s" % (rec.get("date_local", ""), rec.get("time_local", "")),
        "sample_start_utc": utc, "duration": rec.get("sample_duration") or "",
        "statistic": "sample", "value": "" if v is None else repr(float(v)),
        "value_text": "" if v is None else _numtext(v), "unit": rec.get("units_of_measure") or "",
        "mdl": _numtext(rec.get("detection_limit")), "uncertainty": _numtext(rec.get("uncertainty")),
        "qualifier": rec.get("qualifier") or "", "observation_count": "1",
        "date_of_last_change": rec.get("date_of_last_change") or "", "retrieved": retrieved,
        "extra": json.dumps({"sample_frequency": rec.get("sample_frequency")}, sort_keys=True)
        if rec.get("sample_frequency") else "",
    })
    return out


# ---------------------------------------------------------------- filters

def haversine_km(lat1, lon1, lat2, lon2):
    r = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def make_filter(args):
    st = state_code(args.state) if getattr(args, "state", None) else None
    county = (args.county or "").strip().lower() if getattr(args, "county", None) else None
    sites = {s.strip().zfill(4) for s in args.site.split(",")} if getattr(args, "site", None) else None
    params = {p.strip() for p in args.param.split(",")} if getattr(args, "param", None) else None
    mtypes = {m.strip().upper() for m in args.method_type.split(",")} if getattr(args, "method_type", None) else None
    near = None
    if getattr(args, "near", None):
        lat, lon = (float(x) for x in args.near.split(","))
        near = (lat, lon, args.radius_km)
    d0, d1 = getattr(args, "date_from", None), getattr(args, "date_to", None)

    def keep(row):
        if st and row["State Code"].zfill(2) != st:
            return False
        if county and county not in (row["County Code"].zfill(3), row.get("County Name", "").lower()):
            return False
        if sites and row["Site Num"].zfill(4) not in sites:
            return False
        if params and row["Parameter Code"] not in params:
            return False
        if mtypes and row.get("Method Type", "").upper() not in mtypes:
            return False
        if d0 and row["Date Local"] < d0:
            return False
        if d1 and row["Date Local"] > d1:
            return False
        if near:
            try:
                if haversine_km(near[0], near[1], float(row["Latitude"]), float(row["Longitude"])) > near[2]:
                    return False
            except ValueError:
                return False
        return True
    return keep


def write_rows(rows, out):
    fh = open(out, "w", newline="", encoding="utf-8") if out and out != "-" else sys.stdout
    try:
        w = csv.DictWriter(fh, fieldnames=SCHEMA, extrasaction="raise")
        w.writeheader()
        n = 0
        for r in rows:
            w.writerow(r)
            n += 1
        return n
    finally:
        if fh is not sys.stdout:
            fh.close()


# ---------------------------------------------------------------- commands

def cmd_files(args):
    cat = catalog()
    for e in cat:
        if args.kind and not e["file"].lower().startswith(args.kind):
            continue
        if args.year and e["year"] != args.year:
            continue
        print("%-28s %4d %12s rows %9.1f MB  as of %s" % (
            e["file"], e["year"], format(e["rows"], ","), e["kb"] / 1024.0, e["as_of"]))
    return 0


def cmd_sites(args):
    path, entry = open_airdata(args.file, args.year, args.yes, refresh=args.refresh)
    keep = make_filter(args)
    sites = {}
    for row in iter_zip_csv(path):
        if not keep(row):
            continue
        sid = _site_id(row["State Code"], row["County Code"], row["Site Num"])
        s = sites.setdefault(sid, {"name": row.get("Local Site Name", ""),
                                   "county": row.get("County Name", ""), "lat": row["Latitude"],
                                   "lon": row["Longitude"], "params": {}, "first": row["Date Local"],
                                   "last": row["Date Local"]})
        key = (row["Parameter Code"], row["Parameter Name"], row.get("Units of Measure", ""),
               row.get("Sample Duration", "1 HOUR"), row.get("Method Type", ""))
        s["params"][key] = s["params"].get(key, 0) + 1
        s["first"] = min(s["first"], row["Date Local"])
        s["last"] = max(s["last"], row["Date Local"])
    if not sites:
        print("no sites match in %s_%d (as of %s)" % (entry["file"], args.year, entry["as_of"]))
        return 3
    print("%s_%d, as of %s" % (entry["file"], args.year, entry["as_of"]))
    for sid, s in sorted(sites.items()):
        print("\n%s  %s (%s)  %s,%s  %s .. %s  %d parameters" % (
            sid, s["name"] or "-", s["county"], s["lat"], s["lon"], s["first"], s["last"],
            len(s["params"])))
        for (code, name, unit, dur, mtype), n in sorted(s["params"].items()):
            print("    %s %-40s %-28s %-9s %-8s %6d rows" % (code, name[:40], unit[:28], dur, mtype or "", n))
    return 0


def cmd_airdata(args):
    path, entry = open_airdata(args.file, args.year, args.yes, refresh=args.refresh)
    keep = make_filter(args)
    ret = today()
    n = write_rows((norm_airdata(r, ret) for r in iter_zip_csv(path) if keep(r)), args.out)
    print("%d rows from %s_%d (as of %s) -> %s" % (n, entry["file"], args.year, entry["as_of"],
                                                   args.out or "stdout"), file=sys.stderr)
    return 0 if n else 3


def datamart_calls(args):
    """One request per calendar year: the Data Mart refuses ranges that cross a year."""
    d0 = datetime.date.fromisoformat(args.date_from)
    d1 = datetime.date.fromisoformat(args.date_to)
    if d1 < d0:
        raise ValueError("--to is before --from")
    if args.site:
        st, co, si = args.site.split("-")
        service, scope = "sampleData/bySite", {"state": st.zfill(2), "county": co.zfill(3), "site": si.zfill(4)}
    elif args.county:
        st, co = args.county.split("-")
        service, scope = "sampleData/byCounty", {"state": st.zfill(2), "county": co.zfill(3)}
    elif args.box:
        a, b, c, d = (float(x) for x in args.box.split(","))
        service, scope = "sampleData/byBox", {"minlat": min(a, c), "maxlat": max(a, c),
                                               "minlon": min(b, d), "maxlon": max(b, d)}
    else:
        raise ValueError("give --site SS-CCC-NNNN, --county SS-CCC or --box lat,lon,lat,lon")
    params = [p.strip() for p in args.param.split(",") if p.strip()]
    if not 1 <= len(params) <= 5:
        raise ValueError("--param takes one to five AQS parameter codes")
    calls = []
    for y in range(d0.year, d1.year + 1):
        b = max(d0, datetime.date(y, 1, 1))
        e = min(d1, datetime.date(y, 12, 31))
        q = dict(scope, param=",".join(params), bdate=b.strftime("%Y%m%d"), edate=e.strftime("%Y%m%d"))
        calls.append((service, q))
    return calls


def cmd_datamart(args):
    email, key = credential("AQS_EMAIL"), credential("AQS_KEY")
    if not (email and key):
        die("AQS_EMAIL and AQS_KEY are not set (environment or ~/.claude/bayou-credentials.md). "
            "Signing up sends an email address to EPA: take the address from "
            "~/.claude/bayou-profile.md, ask the user, then run `aqs.py signup --email ADDRESS`. "
            "Until then, use `aqs.py airdata` (keyless).", 2)
    calls = datamart_calls(args)
    ret = today()
    rows = []
    for i, (service, q) in enumerate(calls):
        if i:
            time.sleep(6)
        url = DATAMART + service + "?" + urllib.parse.urlencode(dict(q, email=email, key=key))
        body = json.loads(fetch(url, timeout=300).decode("utf-8", "replace"))
        if isinstance(body, dict) and body.get("error"):
            raise SourceError("Data Mart: %s" % body["error"])
        head = (body.get("Header") or [{}])[0]
        status = str(head.get("status", ""))
        if status.lower() not in ("success", "no data matched your selection"):
            raise SourceError("Data Mart %s: %s %s" % (service, status, head.get("error", "")))
        rows.extend(norm_datamart(r, ret) for r in body.get("Data") or [])
    n = write_rows(rows, args.out)
    print("%d rows from the AQS Data Mart (%d request(s)) -> %s" % (n, len(calls), args.out or "stdout"),
          file=sys.stderr)
    return 0 if n else 3


def cmd_signup(args):
    """Ask EPA to email a Data Mart key; the address goes to EPA, so only after the user agrees."""
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", args.email or ""):
        raise ValueError("--email must be an email address")
    url = DATAMART + "signup?" + urllib.parse.urlencode({"email": args.email})
    body = json.loads(fetch(url).decode("utf-8", "replace"))
    head = (body.get("Header") or [{}])[0]
    status = str(head.get("status", ""))
    if status.lower() != "success":
        raise SourceError("signup: %s %s" % (status, head.get("error", "")))
    for line in body.get("Data") or []:
        print(line)
    print("EPA sends a confirmation link first and the key after it is clicked. Add AQS_EMAIL and "
          "AQS_KEY to ~/.claude/bayou-credentials.md as 'NAME: value' lines.")
    return 0


def build_parser():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--print-header", action="store_true", help="print the shared schema header and exit")
    sub = p.add_subparsers(dest="cmd")

    f = sub.add_parser("files", help="list AirData pre-generated files with sizes")
    f.add_argument("--kind", choices=["hourly", "daily", "annual"])
    f.add_argument("--year", type=int)

    def scoped(sp):
        sp.add_argument("--file", required=True, help="AirData file stem, e.g. hourly_88101, daily_VOCS")
        sp.add_argument("--year", type=int, required=True)
        sp.add_argument("--state", help="postal code or FIPS, e.g. LA or 22")
        sp.add_argument("--county", help="county FIPS (033) or name (East Baton Rouge)")
        sp.add_argument("--site", help="site number(s), e.g. 0009 or 0004,0009")
        sp.add_argument("--param", help="AQS parameter code(s), comma-separated")
        sp.add_argument("--method-type", help="FRM, FEM, Non-FRM (hourly files)")
        sp.add_argument("--near", help="lat,lon")
        sp.add_argument("--radius-km", type=float, default=15.0)
        sp.add_argument("--from", dest="date_from", help="YYYY-MM-DD (local date)")
        sp.add_argument("--to", dest="date_to", help="YYYY-MM-DD (local date)")
        sp.add_argument("--yes", action="store_true", help="allow a download over the size guard")
        sp.add_argument("--refresh", action="store_true", help="re-download even if cached")

    s = sub.add_parser("sites", help="sites and parameters present in a file")
    scoped(s)
    a = sub.add_parser("airdata", help="rows from an AirData file in the shared schema")
    scoped(a)
    a.add_argument("--out", help="CSV path (default stdout)")

    g = sub.add_parser("signup", help="request a Data Mart key by email (ask the user first)")
    g.add_argument("--email", required=True)

    d = sub.add_parser("datamart", help="sample data from the keyed AQS Data Mart API")
    d.add_argument("--param", required=True, help="one to five AQS parameter codes")
    d.add_argument("--from", dest="date_from", required=True, help="YYYY-MM-DD")
    d.add_argument("--to", dest="date_to", required=True, help="YYYY-MM-DD")
    d.add_argument("--site", help="SS-CCC-NNNN")
    d.add_argument("--county", help="SS-CCC")
    d.add_argument("--box", help="lat,lon,lat,lon (two corners)")
    d.add_argument("--out", help="CSV path (default stdout)")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.print_header:
        print(",".join(SCHEMA))
        return 0
    cmds = {"files": cmd_files, "sites": cmd_sites, "airdata": cmd_airdata, "datamart": cmd_datamart,
            "signup": cmd_signup}
    if args.cmd not in cmds:
        build_parser().print_help()
        return 2
    try:
        return cmds[args.cmd](args)
    except ValueError as e:
        die(str(e), 2)
    except LookupError as e:
        die(str(e), 3)
    except (SourceError, zipfile.BadZipFile) as e:
        die("EPA source error: %s" % e, 5)


if __name__ == "__main__":
    sys.exit(main())
