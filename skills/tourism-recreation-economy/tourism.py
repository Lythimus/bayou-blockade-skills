#!/usr/bin/env python3
"""Tourism and recreation facts for a Louisiana site or parish, from public sources (no key).

Usage:
  tourism.py places --lat 30.03 --lon -90.68 [--radius-mi 5] [--json]
  tourism.py jobs --parish "St. John the Baptist" [--year 2025] [--json]
  tourism.py spending --pdf <saved LOT parish tables PDF> [--parish "St. Charles"] [--json]
  tourism.py visits [--units JELA,POPO] [--years 2021-2025] [--json]
  tourism.py ledger --parish "St. Charles" [--pdf <LOT PDF>] [--year 2025] --out rows.csv

places    Protected and recreation areas near a point (USGS PAD-US 4.1: refuges, WMAs, state
          and local parks, state lands), the National Heritage Area the point sits in or near
          (NPS), and Louisiana Natural and Scenic Rivers near it (LDWF layer hosted by DOTD).
          Distances are edge to edge.
jobs      BLS QCEW annual employment, wages and establishments for leisure and hospitality
          (1026) and its parts (71, 712, 713, 72, 721, 722) in a parish, next to all private
          employment. Suppressed cells stay blank.
spending  The Louisiana Office of Tourism's parish tables (visitor spending by category,
          direct and total employment, payroll, state and local taxes) read from a PDF the
          user saved from explorelouisiana.com. The Office's estimates, not counts or receipts.
visits    National Park Service recreation visits for Louisiana units (IRMA).
ledger    IT-ledger rows (references/it-ledger.md columns) from spending and jobs. Every row is
          a value at risk, never a loss.

Exit status: 0 found, 1 the source answered and nothing matched, 2 a source failed or a
file could not be read. A failed check is never reported as "none". Stdlib only, plus
poppler's pdftotext for `spending`.
"""
import argparse
import csv
import datetime
import gzip
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
UA = {"User-Agent": "Mozilla/5.0 (bayou-tourism)", "Accept-Encoding": "gzip"}
PADUS = "https://services.arcgis.com/v01gqwM5QqNysAAi/arcgis/rest/services/Manager_Name_PADUS/FeatureServer/0"
NHA = "https://services1.arcgis.com/fBc8EJBxQRMcHlei/arcgis/rest/services/WASO_NHA_CRGIS_10292026/FeatureServer/0"
RIVERS = "https://maps.dotd.la.gov/topo/rest/services/OpenData/NHD/FeatureServer/17"
QCEW = "https://data.bls.gov/cew/data/api/{year}/a/area/{fips}.csv"
IRMA = "https://irmaservices.nps.gov/v3/rest/stats/visitation"
LOT_PAGE = "https://www.explorelouisiana.com/industry/research"
# geo.fcc.gov's area API answered 403 to scripts on 2026-12-06; the Census geocoder did not.
GEOCODER = "https://geocoding.geo.census.gov/geocoder/geographies/coordinates"
LA_BOX = (28.0, 33.1, -94.1, -88.5)
# Louisiana NPS units that report visits to IRMA (checked 2026-12-06). Poverty Point National
# Monument (POPO) returns no rows from IRMA.
NPS_UNITS = {"JELA": "Jean Lafitte National Historical Park and Preserve",
             "CARI": "Cane River Creole National Historical Park", "JAZZ": "New Orleans Jazz National Historical Park"}
# QCEW industry codes kept, in print order. 1026 is the BLS "Leisure and hospitality" supersector.
INDUSTRIES = [("10", "All industries, private"), ("1026", "Leisure and hospitality"),
              ("71", "Arts, entertainment, and recreation"), ("712", "Museums, historical sites, zoos, parks"),
              ("713", "Amusement, gambling, and recreation"), ("72", "Accommodation and food services"),
              ("721", "Accommodation"), ("722", "Food services and drinking places")]


class SourceError(Exception):
    pass


# --- network ---

def fetch(url, params=None, timeout=90, tries=3):
    full = url + ("?" + urllib.parse.urlencode(params) if params else "")
    err = None
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(full, headers=UA), timeout=timeout) as r:
                raw = r.read()
                return gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw
        except urllib.error.HTTPError as e:
            err = e
            if e.code == 404:
                raise SourceError(f"{url}: HTTP 404")
            if e.code < 500 and e.code != 429:
                break
        except OSError as e:
            err = e
        if attempt < tries - 1:
            time.sleep(3 * (attempt + 1))
    raise SourceError(f"{url}: {err}")


def get_json(url, params=None):
    try:
        body = json.loads(fetch(url, params).decode("utf-8", "replace"))
    except ValueError as e:
        raise SourceError(f"{url}: not JSON ({e})")
    if isinstance(body, dict) and "error" in body:
        raise SourceError(f"{url}: {body['error']}")
    return body


def arcgis_query(layer, params):
    """All pages. ArcGIS reports errors as HTTP 200 with an {"error": ...} body."""
    out, offset, seen = [], 0, set()
    while True:
        body = get_json(f"{layer}/query", dict(params, f="json", resultOffset=offset))
        if "features" not in body:
            raise SourceError(f"{layer}: no features key in response")
        feats = body["features"]
        first = json.dumps(feats[0], sort_keys=True) if feats else None
        if first in seen:
            raise SourceError(f"{layer}: paging repeated a page; results incomplete")
        seen.add(first)
        out += feats
        if not body.get("exceededTransferLimit") or not feats:
            return out
        offset += len(feats)


def near(lat, lon, radius_mi, fields):
    return {"geometry": f"{lon},{lat}", "geometryType": "esriGeometryPoint", "inSR": 4326, "outSR": 4326,
            "spatialRel": "esriSpatialRelIntersects", "distance": radius_mi, "units": "esriSRUnit_StatuteMile",
            "outFields": fields, "returnGeometry": "true", "where": "1=1", "maxAllowableOffset": 0.0002}


# --- geometry (short distances, so a local equirectangular projection is enough) ---

def _xy(lon, lat, lat0):
    return (lon * 69.172 * math.cos(math.radians(lat0)), lat * 69.0)


def _seg(p, a, b):
    (ax, ay), (bx, by), (px, py) = a, b, p
    dx, dy = bx - ax, by - ay
    if dx == dy == 0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _inside(p, ring):
    x, y = p
    hit = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            hit = not hit
    return hit


def distance_mi(lat, lon, geom):
    """Miles from the point to an Esri point, polyline or polygon (WGS84); 0 inside a polygon."""
    if not geom:
        return None
    p = _xy(lon, lat, lat)
    if "x" in geom:
        return math.dist(p, _xy(geom["x"], geom["y"], lat))
    rings = geom.get("rings")
    parts = [[_xy(v[0], v[1], lat) for v in r] for r in (rings or geom.get("paths") or []) if r]
    if not parts:
        return None
    if rings and sum(_inside(p, r) for r in parts) % 2 == 1:
        return 0.0
    segs = [_seg(p, a, b) for r in parts for a, b in zip(r, (r[1:] + r[:1]) if rings else r[1:])]
    return min(segs) if segs else None


def rnd(x, n=2):
    return None if x is None else round(x, n)


def clean(s):
    s = re.sub(r"\s+", " ", str(s)).strip() if s is not None else ""
    return s or None


# --- parishes ---

def _key(name):
    n = re.sub(r"[^a-z]", "", name.lower().replace("parish", ""))
    return n.replace("saint", "st")


def parishes():
    with open(os.path.join(HERE, "parishes.json")) as fh:
        return json.load(fh)["parishes"]


def resolve_parish(name):
    """(Parish name, FIPS) for 'St. John', 'st john the baptist', '22095'; SystemExit if unknown."""
    table = parishes()
    if re.fullmatch(r"22\d{3}", name.strip()):
        for n, f in table.items():
            if f == name.strip():
                return n, f
    k = _key(name)
    exact = [(n, f) for n, f in table.items() if _key(n) == k]
    if exact:
        return exact[0]
    loose = [(n, f) for n, f in table.items() if _key(n).startswith(k)]
    if len(loose) == 1:
        return loose[0]
    raise SystemExit(f"unknown or ambiguous parish {name!r}" + (f": {', '.join(n for n, _ in loose)}" if loose else ""))


def parish_at(lat, lon):
    body = get_json(GEOCODER, {"x": lon, "y": lat, "benchmark": "Public_AR_Current", "vintage": "Current_Current",
                               "layers": "Counties", "format": "json"})
    for r in body.get("result", {}).get("geographies", {}).get("Counties", []):
        if r.get("STATE") == "22":
            return r.get("NAME"), r.get("GEOID")
    return None, None


# --- places ---

def domains(meta):
    return {f["name"]: {c["code"]: c["name"] for c in f["domain"].get("codedValues", [])}
            for f in meta.get("fields", []) if f.get("domain") and f["domain"].get("type") == "codedValue"}


def summarize_padus(lat, lon, feats, dom):
    """One row per unit and manager. Acres are the largest single record's GIS acres, whole
    record, never summed: PAD-US layers fee, easement and designation records that overlap."""
    units = {}
    for ft in feats:
        a = ft.get("attributes", {})
        name = clean(a.get("Unit_Nm")) or "(unnamed)"
        mang = dom.get("Mang_Name", {}).get(a.get("Mang_Name"), a.get("Mang_Name"))
        key = (name, mang)
        d = distance_mi(lat, lon, ft.get("geometry"))
        u = units.setdefault(key, {"unit": name, "manager": mang,
                                   "manager_type": dom.get("Mang_Type", {}).get(a.get("Mang_Type"), a.get("Mang_Type")),
                                   "designation": dom.get("Des_Tp", {}).get(a.get("Des_Tp"), a.get("Des_Tp")),
                                   "local_designation": None, "public_access": set(), "feature_class": set(),
                                   "largest_record_acres": None, "miles": None, "records": 0})
        u["records"] += 1
        loc = clean(a.get("Loc_Ds"))
        if loc and not loc.isdigit() and loc != a.get("Des_Tp"):
            u["local_designation"] = loc
        u["public_access"].add(dom.get("Pub_Access", {}).get(a.get("Pub_Access"), a.get("Pub_Access")))
        u["feature_class"].add(a.get("FeatClass"))
        acres = a.get("GIS_Acres")
        if acres is not None and (u["largest_record_acres"] is None or acres > u["largest_record_acres"]):
            u["largest_record_acres"] = acres
        if d is not None and (u["miles"] is None or d < u["miles"]):
            u["miles"] = d
    rows = []
    for u in units.values():
        u["public_access"] = ", ".join(sorted(x for x in u["public_access"] if x))
        u["feature_class"] = ", ".join(sorted(x for x in u["feature_class"] if x))
        u["miles"] = rnd(u["miles"])
        rows.append(u)
    return sorted(rows, key=lambda r: (r["miles"] if r["miles"] is not None else 1e9, r["unit"]))


def summarize_rivers(lat, lon, feats):
    rivers = {}
    for ft in feats:
        a = ft.get("attributes", {})
        name = clean(a.get("NAME")) or "(unnamed)"
        d = distance_mi(lat, lon, ft.get("geometry"))
        r = rivers.setdefault(name, {"river": name, "parishes": clean(a.get("PARISHES")),
                                     "segment": clean(a.get("DESC1")), "miles": None})
        if d is not None and (r["miles"] is None or d < r["miles"]):
            r["miles"] = rnd(d)
    return sorted(rivers.values(), key=lambda r: (r["miles"] if r["miles"] is not None else 1e9))


def summarize_nha(lat, lon, feats):
    out = []
    for ft in feats:
        a = ft.get("attributes", {})
        out.append({"name": clean(a.get("name")) or clean(a.get("RESNAME")), "designated": clean(a.get("Year")),
                    "source": clean(a.get("SOURCE")), "miles": rnd(distance_mi(lat, lon, ft.get("geometry")))})
    return sorted(out, key=lambda r: (r["miles"] if r["miles"] is not None else 1e9))


def part(fn):
    try:
        return fn()
    except SourceError as e:
        return {"status": "source_failed", "error": str(e)}


def places(lat, lon, radius):
    out = {"point": [lat, lon], "radius_mi": radius, "checked": datetime.date.today().isoformat()}

    def padus():
        dom = domains(get_json(PADUS, {"f": "json"}))
        rows = summarize_padus(lat, lon, arcgis_query(PADUS, near(
            lat, lon, radius, "Unit_Nm,Mang_Name,Mang_Type,Des_Tp,Loc_Ds,Pub_Access,GIS_Acres,FeatClass")), dom)
        return {"status": "found" if rows else "none_found", "rows": rows}

    def nha():
        rows = summarize_nha(lat, lon, arcgis_query(NHA, near(lat, lon, max(radius, 25), "name,RESNAME,Year,SOURCE")))
        return {"status": "found" if rows else "none_found", "rows": rows}

    def rivers():
        rows = summarize_rivers(lat, lon, arcgis_query(RIVERS, near(lat, lon, radius, "NAME,PARISHES,DESC1")))
        return {"status": "found" if rows else "none_found", "rows": rows}

    def parish():
        n, f = parish_at(lat, lon)
        return {"status": "found" if f else "none_found", "name": n, "fips": f}

    out["parish"] = part(parish)
    out["protected_areas"] = part(padus)
    out["heritage_areas"] = part(nha)
    out["scenic_rivers"] = part(rivers)
    return out


def print_places(r):
    print(f"Point {r['point'][0]}, {r['point'][1]}; radius {r['radius_mi']} mi; checked {r['checked']}")
    p = r["parish"]
    print(f"Parish: {p.get('name')} ({p.get('fips')})" if p.get("status") == "found"
          else f"Parish: not resolved ({p.get('error', 'outside Louisiana')})")
    pa = r["protected_areas"]
    print("\nProtected and recreation areas (USGS PAD-US 4.1), edge to edge:")
    if pa["status"] == "source_failed":
        print(f"  NOT CHECKED: {pa['error']}")
    elif not pa["rows"]:
        print("  none within the radius")
    for u in pa.get("rows", []):
        acres = f"{u['largest_record_acres']:,.0f} ac (largest record)" if u["largest_record_acres"] else "acres n/a"
        des = u["local_designation"] or u["designation"]
        print(f"  {u['miles']:>5} mi  {u['unit']}  [{des}; {u['manager']}; access: {u['public_access']}; {acres}]")
    nh = r["heritage_areas"]
    print("\nNational Heritage Areas (NPS), within 25 mi or the radius:")
    if nh["status"] == "source_failed":
        print(f"  NOT CHECKED: {nh['error']}")
    elif not nh["rows"]:
        print("  none")
    for h in nh.get("rows", []):
        where = "point is inside" if h["miles"] == 0 else f"{h['miles']} mi"
        print(f"  {where}: {h['name']} (designated {h['designated']}); boundary source: {h['source']}")
    sr = r["scenic_rivers"]
    print("\nLouisiana Natural and Scenic Rivers (LDWF layer 'dated May 2012', via DOTD):")
    if sr["status"] == "source_failed":
        print(f"  NOT CHECKED: {sr['error']}")
    elif not sr["rows"]:
        print("  none within the radius (check R.S. 56:1847 for the statutory list)")
    for s in sr.get("rows", []):
        print(f"  {s['miles']:>5} mi  {s['river']} ({s['parishes']}): {s['segment']}")


# --- jobs (QCEW) ---

def num(s):
    s = (s or "").strip().strip('"')
    if s == "":
        return None
    try:
        return float(s) if "." in s else int(s)
    except ValueError:
        return None


def parse_qcew(text):
    """Rows for INDUSTRIES. 'All industries, private' is own_code 5 industry 10; all other
    codes are private (own_code 5) too. disclosure_code N means BLS suppressed the cell, so
    every number is None, not 0."""
    want = {c for c, _ in INDUSTRIES}
    out = {}
    for r in csv.DictReader(io.StringIO(text)):
        if r.get("own_code") != "5" or r.get("industry_code") not in want:
            continue
        sup = (r.get("disclosure_code") or "").strip() == "N"
        g = (lambda k: None) if sup else (lambda k: num(r.get(k)))
        out[r["industry_code"]] = {"industry_code": r["industry_code"], "suppressed": sup,
                                   "establishments": num(r.get("annual_avg_estabs")),
                                   "employment": g("annual_avg_emplvl"), "total_wages": g("total_annual_wages"),
                                   "avg_annual_pay": g("avg_annual_pay"), "location_quotient": g("lq_annual_avg_emplvl")}
    return out


def qcew(fips, year=None):
    years = [year] if year else [datetime.date.today().year - k for k in (1, 2)]
    last = None
    for y in years:
        try:
            text = fetch(QCEW.format(year=y, fips=fips)).decode("utf-8", "replace")
        except SourceError as e:
            last = e
            continue
        rows = parse_qcew(text)
        if rows:
            return y, rows
        last = SourceError(f"QCEW {y} {fips}: no private rows in file")
    raise last or SourceError("QCEW: nothing fetched")


def jobs(parish, year=None):
    name, fips = resolve_parish(parish)
    y, rows = qcew(fips, year)
    table = []
    for code, label in INDUSTRIES:
        r = rows.get(code) or {"industry_code": code, "suppressed": None, "establishments": None, "employment": None,
                               "total_wages": None, "avg_annual_pay": None, "location_quotient": None,
                               "absent": True}
        table.append(dict(r, label=label))
    total = rows.get("10", {}).get("employment")
    lh = rows.get("1026", {}).get("employment")
    return {"parish": name, "fips": fips, "year": y, "source": QCEW.format(year=y, fips=fips), "rows": table,
            "leisure_share_of_private": rnd(lh / total, 4) if total and lh is not None else None}


def print_jobs(r):
    print(f"{r['parish']} ({r['fips']}), {r['year']} annual averages, private ownership. BLS QCEW: {r['source']}")
    print(f"  {'industry':<42}{'estabs':>8}{'jobs':>9}{'wages $':>15}{'avg pay':>10}{'LQ':>6}")
    for x in r["rows"]:
        if x.get("absent"):
            print(f"  {x['label'][:41]:<42}{'not in file':>48}")
            continue
        if x["suppressed"]:
            print(f"  {x['label'][:41]:<42}{x['establishments'] or '':>8}{'suppressed by BLS':>40}")
            continue
        f = lambda v, w, d=0: f"{v:>{w},.{d}f}" if v is not None else f"{'':>{w}}"
        print(f"  {x['label'][:41]:<42}{f(x['establishments'], 8)}{f(x['employment'], 9)}{f(x['total_wages'], 15)}"
              f"{f(x['avg_annual_pay'], 10)}{f(x['location_quotient'], 6, 2)}")
    if r["leisure_share_of_private"] is not None:
        print(f"  Leisure and hospitality = {r['leisure_share_of_private']:.1%} of private employment.")
    print("  Limit: covered employment by workplace, every customer; restaurants serving residents count too.")


# --- spending (Office of Tourism PDF) ---

MONEY = r"\$?\s*(-?[\d,]+(?:\.\d+)?)"


def _n(s):
    return float(s.replace(",", "").replace("$", "")) if s is not None else None


def parse_lot(text):
    """Both tables of the Office of Tourism's parish PDF (2025 layout, checked 2026-12-06).
    Impacts: Direct/Total employment, share, personal income, state and local taxes, spending
    (millions). Spending: lodging, F&B, recreation, retail, transport, total (millions),
    growth, share."""
    year = None
    m = re.search(r"Louisiana (?:Economic Impacts|Visitor Spending)\s*-\s*(\d{4})", text)
    if m:
        year = int(m.group(1))
    impacts, spending = {}, {}
    # Lowercase words occur inside names ("St. John the Baptist Parish").
    name_re = r"^\s*([A-Z][\w.' ]*?(?:Parish|Total))\s+"
    imp = re.compile(name_re + r"([\d,]+)\s+([\d,]+)\s+([\d.]+)%" + (r"\s+" + MONEY) * 6 + r"\s*$")
    spd = re.compile(name_re + (MONEY + r"\s+") * 6 + r"(-?[\d.]+)%\s+([\d.]+)%\s*$")
    for line in text.splitlines():
        a = imp.match(line)
        if a:
            g = a.groups()
            impacts[g[0].strip()] = {"employment_direct": int(_n(g[1])), "employment_total": int(_n(g[2])),
                                     "share_of_state_employment_pct": float(g[3]),
                                     "personal_income_direct_musd": _n(g[4]), "personal_income_total_musd": _n(g[5]),
                                     "state_local_taxes_direct_musd": _n(g[6]), "state_local_taxes_total_musd": _n(g[7]),
                                     "spending_direct_musd": _n(g[8]), "spending_total_musd": _n(g[9])}
            continue
        b = spd.match(line)
        if b:
            g = b.groups()
            spending[g[0].strip()] = {"lodging_musd": _n(g[1]), "food_beverage_musd": _n(g[2]),
                                      "recreation_musd": _n(g[3]), "retail_musd": _n(g[4]),
                                      "transport_musd": _n(g[5]), "total_musd": _n(g[6]),
                                      "growth_pct": float(g[7]), "share_of_state_pct": float(g[8])}
    return {"year": year, "impacts": impacts, "spending": spending}


def reconcile(parse):
    """A layout change shows up as a missing row: every parish present, and parish rows summing
    to the printed state total within rounding (0.1% of the total)."""
    warn = []
    for table, col in (("impacts", "employment_direct"), ("spending", "total_musd")):
        rows = {k: v for k, v in parse[table].items() if k != "Louisiana Total"}
        if len(rows) != 64:
            warn.append(f"{table}: read {len(rows)} parishes, expected 64")
        total = parse[table].get("Louisiana Total", {}).get(col)
        if total is None:
            warn.append(f"{table}: no Louisiana Total row")
        elif abs(sum(v[col] for v in rows.values()) - total) > max(1.0, 0.001 * total):
            warn.append(f"{table}: parish rows sum to {sum(v[col] for v in rows.values()):,.1f}, total says {total:,.1f}")
    return warn


def pdf_text(path):
    if not shutil.which("pdftotext"):
        raise SourceError("pdftotext not found; install poppler (brew install poppler)")
    try:
        return subprocess.run(["pdftotext", "-layout", path, "-"], check=True, capture_output=True,
                              text=True, timeout=120).stdout
    except (subprocess.SubprocessError, OSError) as e:
        raise SourceError(f"{path}: {e}")


def lot_for(parse, parish):
    """Match a parish across the PDF's spelling ('DeSoto') and BLS's ('De Soto')."""
    k = _key(parish)
    for table in ("impacts", "spending"):
        for name in parse[table]:
            if _key(name) == k:
                return name
    return None


def spending(pdf, parish=None):
    parse = parse_lot(pdf_text(pdf))
    if not parse["impacts"] and not parse["spending"]:
        raise SourceError(f"{pdf}: no parish rows found; the layout may have changed. Read the table by hand.")
    out = {"pdf": pdf, "year": parse["year"], "page": LOT_PAGE,
           "parishes_read": {"impacts": len(parse["impacts"]) - ("Louisiana Total" in parse["impacts"]),
                             "spending": len(parse["spending"]) - ("Louisiana Total" in parse["spending"])},
           "warnings": reconcile(parse)}
    if parish:
        name, _ = resolve_parish(parish)
        row = lot_for(parse, name)
        out["parish"] = name
        out["impacts"] = parse["impacts"].get(row) if row else None
        out["spending"] = parse["spending"].get(row) if row else None
        out["state"] = {"impacts": parse["impacts"].get("Louisiana Total"),
                        "spending": parse["spending"].get("Louisiana Total")}
    else:
        out["impacts"], out["spending"] = parse["impacts"], parse["spending"]
    return out


def print_spending(r):
    print(f"Office of Tourism parish tables, {r['year']} ({r['pdf']}); parishes read: "
          f"{r['parishes_read']['impacts']} impacts, {r['parishes_read']['spending']} spending")
    for w in r["warnings"]:
        print(f"  WARNING: {w}. Check the row by hand before using it.")
    if "parish" not in r:
        for name, s in sorted(r["spending"].items(), key=lambda kv: -kv[1]["total_musd"]):
            print(f"  {name:<32} ${s['total_musd']:>9,.1f}M  {s['growth_pct']:>6}%  {s['share_of_state_pct']}% of state")
        return
    i, s = r["impacts"], r["spending"]
    if not i and not s:
        print(f"  {r['parish']}: no row in this PDF")
        return
    print(f"  {r['parish']}")
    if s:
        print(f"    Visitor spending ${s['total_musd']:,.1f}M (lodging {s['lodging_musd']}, F&B {s['food_beverage_musd']}, "
              f"recreation {s['recreation_musd']}, retail {s['retail_musd']}, transport {s['transport_musd']}); "
              f"growth {s['growth_pct']}%, {s['share_of_state_pct']}% of state")
    if i:
        print(f"    Employment direct {i['employment_direct']:,}, total {i['employment_total']:,}; "
              f"payroll direct ${i['personal_income_direct_musd']}M, total ${i['personal_income_total_musd']}M; "
              f"state+local taxes direct ${i['state_local_taxes_direct_musd']}M, total ${i['state_local_taxes_total_musd']}M")
    print("  Limit: Office of Tourism estimates, not counts or receipts. Lodging includes second homes.")


# --- visits (NPS) ---

def parse_irma(records):
    """{(unit, year): [recreation visits, months reported]} from IRMA's monthly JSON rows."""
    totals = {}
    for v in records:
        unit = (v.get("UnitCode") or "").strip()
        if not unit or v.get("Year") is None:
            continue
        months = totals.setdefault((unit, int(v["Year"])), [0, 0])
        months[0] += int(v.get("RecreationVisitors") or 0)
        months[1] += 1
    return totals


def visits(units, y0, y1):
    req = urllib.request.Request(IRMA + "?" + urllib.parse.urlencode(
        {"unitCodes": ",".join(units), "startMonth": 1, "startYear": y0, "endMonth": 12, "endYear": y1}),
        headers=dict(UA, Accept="application/json"))
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            raw = r.read()
        records = json.loads((gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw).decode("utf-8", "replace"))
    except (OSError, ValueError) as e:
        raise SourceError(f"IRMA: {e}")
    if not isinstance(records, list):
        raise SourceError("IRMA: expected a JSON list")
    totals = parse_irma(records)
    rows = [{"unit": u, "name": NPS_UNITS.get(u, u), "year": y, "recreation_visits": t[0], "months": t[1]}
            for (u, y), t in sorted(totals.items())]
    return {"source": IRMA, "rows": rows}


def print_visits(r):
    print(f"NPS recreation visits (IRMA): {r['source']}")
    for x in r["rows"]:
        note = "" if x["months"] == 12 else f"  ({x['months']} months reported)"
        print(f"  {x['year']}  {x['unit']}  {x['recreation_visits']:>10,}  {x['name']}{note}")


# --- ledger rows ---

LEDGER_COLS = ["id", "side", "category", "item", "party", "low", "high", "unit", "dollar_year", "discount_rate",
               "period", "basis", "source", "pin", "method", "limit", "written_by", "date"]


def ledger_rows(parish, lot=None, qc=None, pdf_name="Office of Tourism parish tables"):
    today = datetime.date.today().isoformat()
    # Same form as la-fisheries ("regional-public:Plaquemines"), so one parish reads alike in every row.
    party = "regional-public:" + re.sub(r"\s+Parish$", "", parish)
    rows = []

    def add(item, value, unit, year, basis, source, pin, method, limit, dollar=True):
        rows.append({"id": "", "side": "cost", "category": "tourism-recreation", "item": item, "party": party,
                     "low": value, "high": value, "unit": unit, "dollar_year": year if dollar else "",
                     "discount_rate": "", "period": "annual", "basis": basis, "source": source, "pin": pin,
                     "method": method, "limit": limit, "written_by": "tourism-recreation-economy", "date": today})

    if lot and lot.get("spending"):
        s, y = lot["spending"], lot["year"]
        add(f"Value at risk: visitor spending in {parish}, {y}", round(s["total_musd"] * 1e6), "USD/yr", y,
            "agency-estimate", f"{pdf_name} ({LOT_PAGE})", f"p. 2, Louisiana Visitor Spending - {y}, row {parish}",
            "Office of Tourism parish table, total of all visitor spending categories",
            "Office of Tourism parish-wide estimate; no part of it is attributed to the site; lodging includes second homes")
    if lot and lot.get("impacts"):
        i, y = lot["impacts"], lot["year"]
        add(f"Value at risk: direct travel-generated employment in {parish}, {y}", i["employment_direct"], "jobs", y,
            "agency-estimate", f"{pdf_name} ({LOT_PAGE})", f"p. 1, Louisiana Economic Impacts - {y}, row {parish}",
            "Office of Tourism parish table, direct employment",
            "Office of Tourism parish-wide estimate; jobs at risk, not jobs lost", dollar=False)
        # Taxes are paid out of the visitor spending above. As a USD/yr agency-estimate row they
        # would share its render group and be added to it, so they stay out of the ledger: quote
        # them in the comment's text instead.
    if qc:
        lh = next((x for x in qc["rows"] if x["industry_code"] == "1026"), None)
        if lh and lh.get("employment") is not None:
            add(f"Value at risk: leisure and hospitality employment in {parish}, {qc['year']}", lh["employment"], "jobs",
                qc["year"], "reported-actual", qc["source"], "own_code 5, industry_code 1026, annual_avg_emplvl",
                "BLS QCEW annual average, private",
                "Every leisure and hospitality job, including restaurants serving residents; not tourism alone",
                dollar=False)
        if lh and lh.get("total_wages") is not None:
            add(f"Value at risk: leisure and hospitality wages in {parish}, {qc['year']}", lh["total_wages"], "USD/yr",
                qc["year"], "reported-actual", qc["source"], "own_code 5, industry_code 1026, total_annual_wages",
                "BLS QCEW total annual wages, private",
                "Every leisure and hospitality job, including restaurants serving residents; not tourism alone")
    return rows


def write_rows(rows, path):
    if os.path.exists(path):
        raise SystemExit(f"{path} exists; choose a new file (rows go into the ledger with it_ledger.py add)")
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=LEDGER_COLS)
        w.writeheader()
        w.writerows(rows)


# --- CLI ---

def years(s):
    m = re.fullmatch(r"(\d{4})(?:-(\d{4}))?", s)
    if not m:
        raise argparse.ArgumentTypeError("years look like 2025 or 2021-2025")
    a, b = int(m.group(1)), int(m.group(2) or m.group(1))
    return (min(a, b), max(a, b))


def emit(result, as_json, printer):
    if as_json:
        print(json.dumps(result, indent=1, default=list))
    else:
        printer(result)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("places")
    p.add_argument("--lat", type=float, required=True)
    p.add_argument("--lon", type=float, required=True)
    p.add_argument("--radius-mi", type=float, default=5.0)
    j = sub.add_parser("jobs")
    j.add_argument("--parish", required=True)
    j.add_argument("--year", type=int)
    s = sub.add_parser("spending")
    s.add_argument("--pdf", required=True)
    s.add_argument("--parish")
    v = sub.add_parser("visits")
    v.add_argument("--units", default=",".join(NPS_UNITS))
    v.add_argument("--years", type=years, default=None)
    lg = sub.add_parser("ledger")
    lg.add_argument("--parish", required=True)
    lg.add_argument("--pdf")
    lg.add_argument("--year", type=int, help="QCEW year (default: latest published)")
    lg.add_argument("--no-qcew", action="store_true")
    lg.add_argument("--out", required=True)
    for x in (p, j, s, v):
        x.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "places":
            if not (LA_BOX[0] <= a.lat <= LA_BOX[1] and LA_BOX[2] <= a.lon <= LA_BOX[3]):
                print("point is outside Louisiana's bounding box", file=sys.stderr)
                return 4
            r = places(a.lat, a.lon, a.radius_mi)
            emit(r, a.json, print_places)
            checks = [r[k] for k in ("protected_areas", "heritage_areas", "scenic_rivers")]
            if any(c["status"] == "source_failed" for c in checks):
                return 2
            return 0 if any(c["status"] == "found" for c in checks) else 1
        if a.cmd == "jobs":
            emit(jobs(a.parish, a.year), a.json, print_jobs)
            return 0
        if a.cmd == "spending":
            r = spending(a.pdf, a.parish)
            emit(r, a.json, print_spending)
            return 1 if a.parish and not (r["impacts"] or r["spending"]) else 0
        if a.cmd == "visits":
            y = a.years or (datetime.date.today().year - 5, datetime.date.today().year - 1)
            r = visits([u.strip().upper() for u in a.units.split(",") if u.strip()], *y)
            emit(r, a.json, print_visits)
            return 0 if r["rows"] else 1
        if a.cmd == "ledger":
            name, _ = resolve_parish(a.parish)
            lot = spending(a.pdf, name) if a.pdf else None
            qc = None if a.no_qcew else jobs(name, a.year)
            rows = ledger_rows(name, lot, qc, os.path.basename(a.pdf) if a.pdf else "")
            if not rows:
                print("no rows: nothing quantified for this parish", file=sys.stderr)
                return 1
            write_rows(rows, a.out)
            print(f"wrote {len(rows)} rows to {a.out}; next: it_ledger.py add <ledger.csv> --rows {a.out}")
            return 0
    except SourceError as e:
        print(f"NOT CHECKED: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
