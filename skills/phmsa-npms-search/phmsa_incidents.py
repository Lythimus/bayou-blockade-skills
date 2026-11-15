#!/usr/bin/env python3
"""Query PHMSA's bulk pipeline incident/accident files offline.

www.phmsa.dot.gov sits behind Akamai bot management, which answers 403 to every
non-browser client (curl, urllib, WebFetch). The zips can only be fetched by a
real browser, so this script never downloads anything: the user (or Claude
driving the user's Chrome, with permission) saves the zips, and this script
reads them in place from ~/Downloads or --dir.

Usage:
  phmsa_incidents.py files [--dir D]
  phmsa_incidents.py query [--dir D] [--types hl,gt,gd,lng,gravity,typer]
        [--state LA] [--county "St. Charles"] [--operator TEXT]
        [--near LAT,LON --radius-mi N] [--since YYYY] [--until YYYY]
        [--narrative] [--csv OUT.csv | --json]

Run with `python3 -I` so nothing next to the downloaded files is importable.
"""
import argparse
import csv
import glob
import io
import json
import math
import os
import re
import sys
import zipfile
from datetime import datetime

PAGE_URL = ("https://www.phmsa.dot.gov/data-and-statistics/pipeline/"
            "distribution-transmission-gathering-lng-and-liquid-accident-and-incident-data")
FILE_BASE = "https://www.phmsa.dot.gov/sites/phmsa.dot.gov/files/data_statistics/pipeline/"

# Approximate sizes as published on the PHMSA page (Nov 2026), for the
# download-permission prompt. Files are rebuilt monthly; sizes drift slightly.
KNOWN = {
    "accident_hazardous_liquid_jan2010_present": ("hl", 4.8),
    "accident_hazardous_liquid_jan2002_dec2009": ("hl", 1.9),
    "accident_hazardous_liquid_1986_jan2002": ("hl", 1.0),
    "accident_hazardous_liquid_pre1986": ("hl", 0.3),
    "incident_gas_transmission_gathering_jan2010_present": ("gt", 2.3),
    "incident_gas_transmission_gathering_2002_dec2009": ("gt", 1.2),
    "incident_gas_transmission_gathering_mid1984_2001": ("gt", 0.3),
    "incident_gas_transmission_gathering_1970_mid1984": ("gt", 0.5),
    "incident_gas_distribution_jan2010_present": ("gd", 1.6),
    "incident_gas_distribution_mar2004_dec2009": ("gd", 1.1),
    "incident_gas_distribution_mid1984_feb2004": ("gd", 0.7),
    "incident_gas_distribution_1970_mid1984": ("gd", 1.1),
    "incident_liquefied_natural_gas_jan2011_present": ("lng", 0.5),
    "accident_gravity_reporting_regulated_jul2020_present": ("gravity", 0.6),
    "incident_type_r_reporting_regulated_gas_gathering_may2022_present": ("typer", 0.5),
}
TYPE_LABEL = {
    "hl": "Hazardous liquid", "gt": "Gas transmission/gathering",
    "gd": "Gas distribution", "lng": "LNG", "gravity": "HL gravity/reg-only gathering",
    "typer": "Type R gas gathering",
}
# The default set answers "what has happened on transmission lines near X":
# the four eras of hazardous liquid and gas transmission/gathering.
DEFAULT_TYPES = ("hl", "gt")

# Each normalized field lists the column names PHMSA has used for it across
# form revisions (1970, 1984/1986, 2002/2004, 2010+). The first non-blank wins,
# so text columns are listed ahead of the code columns they explain.
FIELDS = {
    "id": ["REPORT_NUMBER", "RPTID", "REPORT_ID"],
    "date": ["LOCAL_DATETIME", "IDATE", "INCIDENT_DATE", "ACCIDENT_DATE"],
    "year": ["IYEAR"],
    "operator": ["NAME", "OPERATOR_NAME"],
    "operator_id": ["OPERATOR_ID", "OPID", "OPERATOR_CODE"],
    "state": ["ONSHORE_STATE_ABBREVIATION", "LOCATION_STATE_ABBREVIATION",
              "FACILITY_STATE", "ACSTATE", "ACCST", "INCIDENT_STATE", "ACCIDENT_STATE"],
    "offshore_state": ["OFFSHORE_STATE_ABBREVIATION"],
    "county": ["ONSHORE_COUNTY_NAME", "LOCATION_COUNTY_NAME", "ACCOUNTY", "ACCNT",
               "INCIDENT_COUNTY", "ACCIDENT_COUNTY", "OFFSHORE_COUNTY_NAME"],
    "city": ["ONSHORE_CITY_NAME", "LOCATION_CITY_NAME", "ACCITY", "ACCTY",
             "INCIDENT_CITY", "ACCIDENT_CITY"],
    "lat": ["LOCATION_LATITUDE", "FACILITY_LATITUDE", "LATITUDE"],
    "lon": ["LOCATION_LONGITUDE", "FACILITY_LONGITUDE", "LONGITUDE"],
    # Pre-2010 PNAME is the report preparer's name, not the pipeline's; never map it here.
    "facility": ["PIPE_FAC_NAME", "FACILITY_NAME"],
    "segment": ["SEGMENT_NAME"],
    # CLASS_TXT is the commodity class only on 2002-09 liquid forms; on gas forms
    # CLASS is the class location, which has no _TXT twin, so it is safe here.
    "commodity": ["COMMODITY_RELEASED_TYPE", "COMMODITY", "CLASS_TXT"],
    "commodity_detail": ["COMMODITY_DETAILS", "COMMODITY_SUBTYPE", "COMM"],
    "release": ["UNINTENTIONAL_RELEASE_BBLS", "UNINTENTIONAL_RELEASE", "LOSS", "LOSS_BBLS"],
    "cause": ["CAUSE_TXT", "CAUSE_TEXT", "GEN_CAUSE_TXT", "PRIMARY_CAUSE_TEXT",
              "CAUSE_IDENTIFIER", "CAUSE"],
    "cause_detail": ["CAUSE_DETAILS", "CAUSE_DETAILS_TEXT"],
    "fatal": ["FATAL", "FAT", "TOTAL_FATALITIES"],
    "injure": ["INJURE", "INJ", "TOTAL_INJURIES"],
    "damage": ["PRPTY", "TOTAL_PRPTY_DAMAGE"],
    "ignite": ["IGNITE_IND", "IGNITE", "GAS_IGNITED", "IS_FIRE", "FIRE"],
    "explode": ["EXPLODE_IND", "EXPLO", "EXPLOSION_OCCURED", "IS_EXPLOSION"],
    "nrc": ["NRC_RPT_NUM", "ADDITIONAL_NRC_REPORT_NUMBERS"],
    "report_type": ["REPORT_TYPE"],
    "narrative": ["NARRATIVE"],
}
# 1970-84 forms split deaths and injuries by employee status with no total.
SPLIT_TOTALS = {
    "fatal": ["EMPLOYEE_FATALITIES", "NON_EMPLOYEE_FATALITIES"],
    "injure": ["EMPLOYEE_INJURIES", "NON_EMPLOYEE_INJURIES"],
}


def find_zips(dirs, explicit):
    """Newest zip per known stem. Chrome saves repeats as 'name (1).zip'."""
    found = {}
    cands = list(explicit)
    for d in dirs:
        cands += glob.glob(os.path.join(os.path.expanduser(d), "*.zip"))
    for p in cands:
        base = os.path.basename(p)
        stem = re.sub(r"( \(\d+\))?\.zip$", "", base, flags=re.I)
        if stem not in KNOWN:
            continue
        if stem not in found or os.path.getmtime(p) > os.path.getmtime(found[stem]):
            found[stem] = p
    return found


def read_zip(path):
    """Yield (member_datetime, header, row-dicts) from the data .txt in a PHMSA zip."""
    csv.field_size_limit(sys.maxsize)
    with zipfile.ZipFile(path) as z:
        members = [i for i in z.infolist()
                   if i.filename.lower().endswith(".txt") and "fields" not in i.filename.lower()]
        if not members:
            raise ValueError(f"{path}: no data .txt inside")
        info = members[0]
        built = datetime(*info.date_time).strftime("%Y-%m-%d")
        with z.open(info) as fh:
            # Narratives are quoted and carry embedded newlines; newline='' lets
            # csv keep them inside one field. The files are Windows-1252/Latin-1.
            text = io.TextIOWrapper(fh, encoding="latin-1", newline="")
            reader = csv.DictReader(text, delimiter="\t")
            rows = list(reader)
        return built, reader.fieldnames or [], rows


def pick(row, names):
    for n in names:
        v = row.get(n)
        if v is not None and v.strip() not in ("", "NULL"):
            return v.strip()
    return ""


def to_num(s):
    try:
        return float(str(s).replace(",", "").replace("$", ""))
    except (TypeError, ValueError):
        return None


def norm_date(s):
    s = (s or "").strip()
    for fmt in ("%m/%d/%Y %H:%M", "%m/%d/%Y %H:%M:%S", "%m/%d/%Y", "%Y%m%d", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt).strftime("%Y-%m-%d")
        except ValueError:
            pass
    return s


def norm_county(s):
    s = (s or "").upper().replace(".", " ")
    s = re.sub(r"\b(PARISH|COUNTY|PAR)\b", " ", s)
    s = re.sub(r"\bSAINT\b", "ST", s)
    return re.sub(r"\s+", " ", s).strip()


_DOTTED = re.compile(r"^\D*(\d{1,3})\.(\d{1,2})\.(\d+(?:\.\d+)?)\D*$")


def parse_coord(raw, is_lon):
    """Parse the free-text coordinates of pre-2010 reports into decimal degrees.

    Handles decimal degrees, D M S, D M.mmm, D.M.S, degree/minute symbols and
    hemisphere letters. Returns None for anything ambiguous (packed digits like
    '2920015', UTM metres, minutes or seconds >= 60) rather than guessing.
    """
    s = (raw or "").strip().upper()
    if not s:
        return None
    neg = s.startswith("-") or "W" in s or "S" in s.replace("DEG", "")
    m = _DOTTED.match(s)
    if m:
        d, mi, third = m.groups()
        # '28.36.686' is degrees + decimal minutes; '28.23.12' is D.M.S.
        if len(third.split(".")[0]) >= 3:
            parts = [float(d), float(mi + "." + third.replace(".", ""))]
        else:
            parts = [float(d), float(mi), float(third)]
    else:
        parts = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", s)]
    if not parts:
        return None
    if len(parts) == 1:
        val = parts[0]
    elif len(parts) == 2:
        if parts[1] >= 60:
            return None
        val = parts[0] + parts[1] / 60
    elif len(parts) == 3:
        if parts[1] >= 60 or parts[2] >= 60:
            return None
        val = parts[0] + parts[1] / 60 + parts[2] / 3600
    else:
        return None
    if val == 0 or val > 180:
        return None
    return -val if neg else val


def clean_latlon(lat_raw, lon_raw, state):
    lat, lon = parse_coord(lat_raw, False), parse_coord(lon_raw, True)
    if lat is None or lon is None:
        return None, None
    if state in ("GU", "MP"):          # east of the antimeridian; signs as reported
        return lat, lon
    # Pre-2010 filers often dropped the west sign, and some swapped the pair.
    lat, lon = abs(lat), -abs(lon)
    if lat > 72 and abs(lon) < 72:
        lat, lon = abs(lon), -lat
    if not (15 <= lat <= 72 and 64 <= abs(lon) <= 180):
        return None, None
    return round(lat, 6), round(lon, 6)


def miles(lat1, lon1, lat2, lon2):
    r = 3958.8
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def unmapped(header):
    """FIELDS keys with no column in this file's header (so 'blank' means 'not on this form')."""
    cols = set(header)
    missing = []
    for k, names in FIELDS.items():
        if not cols.intersection(names) and not cols.intersection(SPLIT_TOTALS.get(k, [])):
            missing.append(k)
    return missing


# Counts that must read as "not reported" rather than zero when the form lacks them.
COUNT_FIELDS = ("fatal", "injure", "damage")


def normalize(row, stem, missing=()):
    out = {k: pick(row, names) for k, names in FIELDS.items()}
    for k, parts in SPLIT_TOTALS.items():
        if not out[k] and any(p in row for p in parts):
            out[k] = str(int(sum(to_num(row.get(p)) or 0 for p in parts)))
    for k in COUNT_FIELDS:
        if k in missing:
            out[k] = None
    # 2002-09 liquid forms let the filer report barrels or gallons per report.
    if pick(row, ["SPUNIT_TXT"]):
        out["release_unit"] = pick(row, ["SPUNIT_TXT"]).lower()
    elif pick(row, ["UNINTENTIONAL_RELEASE_BBLS", "LOSS_BBLS"]) or KNOWN[stem][0] in ("hl", "gravity"):
        out["release_unit"] = "bbl"
    elif pick(row, ["UNINTENTIONAL_RELEASE"]):
        out["release_unit"] = "MCF"
    else:
        out["release_unit"] = ""
    out["type"] = KNOWN[stem][0]
    out["file"] = stem
    out["date"] = norm_date(out["date"])
    if not out["year"] and out["date"][:4].isdigit():
        out["year"] = out["date"][:4]
    out["state"] = out["state"].upper()
    out["offshore_state"] = out["offshore_state"].upper()
    out["lat_raw"], out["lon_raw"] = out["lat"], out["lon"]
    out["lat"], out["lon"] = clean_latlon(out["lat"], out["lon"], out["state"])
    out["coords"] = ("none" if out["lat"] is None else
                     "reported" if stem.endswith("present") else "parsed")
    return out


def cmd_files(args):
    found = find_zips(args.dir, args.zip)
    print(f"Download page: {PAGE_URL}\n")
    for stem, (t, mb) in KNOWN.items():
        p = found.get(stem)
        if p:
            built, header, rows = read_zip(p)
            print(f"  ok       {t:7} {stem}.zip  rows={len(rows)} built={built}  {p}")
            gaps = [k for k in unmapped(header) if k not in ("offshore_state", "segment",
                                                              "report_type", "nrc")]
            if gaps:
                print(f"           no column for: {', '.join(gaps)}")
        else:
            print(f"  missing  {t:7} {stem}.zip  (~{mb} MB)  {FILE_BASE}{stem}.zip")


def cmd_query(args):
    types = set(args.types.split(",")) if args.types != "all" else set(TYPE_LABEL)
    found = find_zips(args.dir, args.zip)
    wanted = [s for s, (t, _) in KNOWN.items() if t in types]
    missing = [s for s in wanted if s not in found]
    if not any(s in found for s in wanted):
        sys.exit("No PHMSA incident zips found. Run `files` to see which to download "
                 "(in a browser; www.phmsa.dot.gov rejects scripted clients).")
    near = None
    if args.near:
        near = tuple(float(x) for x in args.near.split(","))
        if args.radius_mi is None:
            sys.exit("--near needs --radius-mi")
    want_state = (args.state or "").upper()
    want_county = norm_county(args.county) if args.county else None
    if want_county and not want_state:
        print(f"warning: --county without --state matches '{want_county}' in every state "
              "(e.g. St. Charles County, MO). Add --state.", file=sys.stderr)
    op = (args.operator or "").upper()

    hits, unlocated, sources = [], 0, []
    for stem in wanted:
        if stem not in found:
            continue
        built, header, rows = read_zip(found[stem])
        sources.append((stem, built, len(rows), found[stem]))
        missing_cols = unmapped(header)
        for raw in rows:
            r = normalize(raw, stem, missing_cols)
            yr = int(r["year"]) if r["year"].isdigit() else None
            if args.since and (yr is None or yr < args.since):
                continue
            if args.until and (yr is None or yr > args.until):
                continue
            if want_state and want_state not in (r["state"], r["offshore_state"]):
                continue
            if op and op not in r["operator"].upper():
                continue
            county_ok = want_county is None or norm_county(r["county"]) == want_county
            if near:
                # Radius governs located reports; --county only admits unlocated ones,
                # so incidents just across a parish line still count.
                if r["lat"] is not None:
                    d = miles(near[0], near[1], r["lat"], r["lon"])
                    if d > args.radius_mi:
                        continue
                    r["dist_mi"] = round(d, 2)
                elif want_county and county_ok:
                    r["dist_mi"] = None      # kept on the parish match alone
                else:
                    unlocated += 1
                    continue
            elif not county_ok:
                continue
            hits.append(r)

    hits.sort(key=lambda r: r["date"], reverse=True)
    if args.csv or args.json:
        cols = ["type", "id", "date", "operator", "operator_id", "state", "offshore_state",
                "county", "city", "lat", "lon", "coords", "lat_raw", "lon_raw", "dist_mi",
                "facility", "segment", "commodity", "commodity_detail", "release",
                "release_unit", "cause",
                "cause_detail", "fatal", "injure", "damage", "ignite", "explode", "nrc",
                "report_type", "file", "narrative"]
        if args.json:
            json.dump([{c: r.get(c) for c in cols} for r in hits], sys.stdout, indent=1)
            print()
        else:
            with open(args.csv, "w", newline="", encoding="utf-8") as fh:
                w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
                w.writeheader()
                w.writerows(hits)
            print(f"wrote {len(hits)} rows to {args.csv}", file=sys.stderr)
    else:
        print_table(hits, near, args.narrative)

    err = sys.stderr if (args.csv or args.json) else sys.stdout
    print("\nSources (PHMSA bulk files; 'built' is the date PHMSA generated the file):", file=err)
    for stem, built, n, p in sources:
        print(f"  {stem}.zip  built {built}  {n} rows", file=err)
    if missing:
        print("  not on disk (results exclude these): " + ", ".join(m + ".zip" for m in missing),
              file=err)
    if near and unlocated:
        scope = f" in {want_state}" if want_state else ""
        if want_county:
            print(f"\n  {unlocated} other reports{scope} outside {args.county} have no usable "
                  "coordinates and could not be placed relative to the radius. If the radius "
                  "crosses into a neighboring parish, rerun with that --county too.", file=err)
        else:
            print(f"\n  {unlocated} matching reports{scope} have no usable coordinates (all "
                  "pre-2002 reports, and many 2002-09 ones) and were left out of the radius "
                  "search. Add --county to include them on the parish match.", file=err)


def print_table(hits, near, narrative):
    if not hits:
        print("No matching reports.")
        return
    by_type = {}
    for r in hits:
        by_type[r["type"]] = by_type.get(r["type"], 0) + 1
    print(f"{len(hits)} reports: " + ", ".join(f"{TYPE_LABEL[t]} {n}" for t, n in by_type.items()))

    def total(k, fmt):
        vals = [r[k] for r in hits]
        s = fmt(sum(to_num(v) or 0 for v in vals if v is not None))
        gap = sum(1 for v in vals if v is None)
        return s + (f" (+{gap} reports whose form has no such field)" if gap else "")
    print(f"fatalities {total('fatal', lambda x: f'{x:.0f}')}, "
          f"injuries {total('injure', lambda x: f'{x:.0f}')}, "
          f"reported property damage {total('damage', lambda x: f'${x:,.0f}')}\n")
    for r in hits:
        loc = ", ".join(x for x in (r["city"], r["county"], r["state"] or r["offshore_state"]) if x)
        dist = ""
        if near:
            dist = (f"{r['dist_mi']:.1f} mi" if r.get("dist_mi") is not None
                    else "no coords (parish match)")
        dmg = to_num(r["damage"]) if r["damage"] is not None else None
        print(f"{r['date']}  [{r['type']}] {r['operator']}  #{r['id']}")
        print(f"    {loc}{'  | ' + dist if dist else ''}"
              f"{'  | ' + r['facility'] if r['facility'] else ''}")
        print(f"    {r['commodity'] or '?'}"
              f"{' (' + r['commodity_detail'] + ')' if r['commodity_detail'] else ''}"
              f" | cause: {r['cause'] or '?'}"
              f"{' / ' + r['cause_detail'] if r['cause_detail'] else ''}")
        nr = lambda v: "?" if v is None else (v or "0")
        print(f"    deaths {nr(r['fatal'])}, injuries {nr(r['injure'])}"
              f"{', damage $' + format(dmg, ',.0f') if dmg else ''}"
              f"{', ignited' if r['ignite'].upper() in ('YES', 'Y') else ''}"
              f"{', exploded' if r['explode'].upper() in ('YES', 'Y') else ''}"
              f"{', release ' + r['release'] + ' ' + r['release_unit'] if r['release'] else ''}")
        if narrative and r["narrative"]:
            print("    " + re.sub(r"\s+", " ", r["narrative"])[:1500])
        print()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("files", "query"):
        p = sub.add_parser(name)
        p.add_argument("--dir", action="append", default=None,
                       help="folder holding the downloaded zips (repeatable; default ~/Downloads)")
        p.add_argument("--zip", action="append", default=[], help="explicit zip path (repeatable)")
        if name == "query":
            p.add_argument("--types", default=",".join(DEFAULT_TYPES),
                           help="comma list of hl,gt,gd,lng,gravity,typer or 'all' (default hl,gt)")
            p.add_argument("--state", help="two-letter state; also matches offshore state waters")
            p.add_argument("--county", help="county/parish name; ST./SAINT/PARISH spellings are folded")
            p.add_argument("--operator", help="case-insensitive substring of operator name")
            p.add_argument("--near", help="LAT,LON in decimal degrees")
            p.add_argument("--radius-mi", type=float)
            p.add_argument("--since", type=int, help="first incident year")
            p.add_argument("--until", type=int, help="last incident year")
            p.add_argument("--narrative", action="store_true", help="print each report's narrative")
            p.add_argument("--csv", help="write all normalized fields to this CSV")
            p.add_argument("--json", action="store_true", help="print JSON instead of a table")
    args = ap.parse_args()
    if args.dir is None:
        args.dir = ["~/Downloads"]
    (cmd_files if args.cmd == "files" else cmd_query)(args)


if __name__ == "__main__":
    main()
