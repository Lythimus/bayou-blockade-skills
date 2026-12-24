#!/usr/bin/env python3
"""Tribal context at a point in Louisiana: which tribes to notify and why, with the
basis for listing each one. Stdlib only.

Usage:
  tribal_context.py screen --lat 29.93 --lon -90.41 [--radius-mi 10] [--json]
  tribal_context.py screen ... --parish-fips 22089 --no-acs --no-tdat
  tribal_context.py registry [--check]

screen gathers, for the point and its parish:
  - Census tribal areas (reservations, off-reservation trust land, State Designated
    Tribal Statistical Areas) containing the point or within --radius-mi, and those
    overlapping the parish (TIGERweb);
  - state- and federally recognized tribes the Governor's Office of Indian Affairs
    (GOIA) lists in the parish (tribes.json);
  - federally recognized tribes HUD TDAT lists for the parish, by calling the sibling
    la-species-cultural-review/section106.py --only tribes --json;
  - ACS 5-year American Indian and Alaska Native counts, alone or in combination, for
    the parish's tracts and for each tribal area found;
  - Native Land Digital territories at the point, only when NATIVE_LAND_API_KEY is set
    (environment, or a line in ~/.claude/bayou-credentials.md).
    Names and links are printed and nothing is stored (Native Land's Data Sovereignty
    Treaty forbids storing or redistributing its data).

Each check reports found, none_found, not_checked or source_failed; a failed check is
never folded into "none". Exit status: 0 checked, 2 a source failed.
"""
import argparse
import datetime
import html
import json
import math
import os
import re
import subprocess
import sys
import urllib.parse
import urllib.request

# Stored keys come from scripts/bayou_creds.py: environment, then the OS keyring, then the file.
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "scripts"))
try:
    import bayou_creds
except ImportError:  # a claude.ai package carries only the skill folder, and no stored keys
    bayou_creds = None

HERE = os.path.dirname(os.path.abspath(__file__))
REGISTRY = os.path.join(HERE, "tribes.json")
SECTION106 = os.path.join(HERE, "..", "la-species-cultural-review", "section106.py")

TIGER = "https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/tigerWMS_Current/MapServer"
TIGER_COUNTY = "https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/State_County/MapServer/1"
# Layers that hold Louisiana tribal areas; the other AIANNH layers (Alaska, Hawaii,
# Oklahoma, state reservations, TDSAs) have no Louisiana features (checked 2026-11-19).
AREA_LAYERS = {36: "reservation", 38: "off-reservation trust land", 48: "SDTSA"}
# geo.fcc.gov/api/census/area refused scripted requests with 403 (checked 2026-12-06).
GEOCODER = "https://geocoding.geo.census.gov/geocoder/geographies/coordinates"
DATA_CENSUS = "https://data.census.gov/api/access/data/table"
CENSUS_API = "https://api.census.gov/data"
ACS_YEAR = 2024
NATIVE_LAND = "https://native-land.ca/api/index.php"
GOIA_TRIBES = "https://gov.louisiana.gov/federal-and-state-recognized-tribes"
UA = {"User-Agent": "Mozilla/5.0 (bayou-tribal-context)"}


class SourceError(Exception):
    pass


def credential(name, path=None):
    """The environment variable, else the stored key; path reads that one file instead (tests)."""
    if os.environ.get(name):
        return os.environ[name].strip()
    if bayou_creds is None:
        return None
    return bayou_creds.file_values(path).get(name) if path else bayou_creds.get(name)


def http_json(url, params=None, data=None, timeout=90):
    full = f"{url}?{urllib.parse.urlencode(params)}" if params else url
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    req = urllib.request.Request(full, data=body, headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
    except OSError as e:
        raise SourceError(f"{url}: {e}") from e
    if not raw.strip():
        raise SourceError(f"{url}: empty response")
    try:
        return json.loads(raw)
    except ValueError as e:
        raise SourceError(f"{url}: not JSON ({raw[:120]!r})") from e


def arcgis_query(layer_url, params, post=False):
    """All features. ArcGIS reports errors as HTTP 200 with an {"error": ...} body."""
    out, offset = [], 0
    while True:
        p = dict(params, f="json", resultOffset=offset)
        body = http_json(f"{layer_url}/query", data=p) if post else http_json(f"{layer_url}/query", p)
        if "error" in body or "features" not in body:
            raise SourceError(f"{layer_url}: {body.get('error', 'no features key in response')}")
        out += body["features"]
        if not body.get("exceededTransferLimit") or not body["features"]:
            return out
        offset += len(body["features"])


# --- geometry: small distances, local equirectangular projection ---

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
    """Miles from the point to an Esri polygon's nearest edge; 0 inside; None without geometry."""
    rings = [[_xy(x, y, lat) for x, y in r] for r in (geom or {}).get("rings", []) if r]
    if not rings:
        return None
    p = _xy(lon, lat, lat)
    if sum(_inside(p, r) for r in rings) % 2 == 1:
        return 0.0
    return min(_seg(p, a, b) for r in rings for a, b in zip(r, r[1:] + r[:1]))


# --- registry ---

def load_registry(path=REGISTRY):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def norm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def parish_base(name):
    """'St. Charles Parish' -> 'St. Charles'."""
    return re.sub(r"\s+Parish$", "", (name or "").strip())


def registry_by_code(reg):
    return {t["aiannh"]: t for t in reg["tribes"] if t.get("aiannh")}


def registry_in_parish(reg, parish_name):
    p = norm(parish_base(parish_name))
    return [t for t in reg["tribes"] if p in {norm(x) for x in t["parishes"]}]


# --- checks ---

def parish_lookup(lat, lon):
    # Census2020 vintage: the ACS 5-year tables are tabulated on 2020 tracts.
    body = http_json(GEOCODER, {"x": lon, "y": lat, "benchmark": "Public_AR_Current",
                                "vintage": "Census2020_Current", "layers": "Counties,Census Tracts",
                                "format": "json"}, timeout=30)
    geo = (body.get("result") or {}).get("geographies") or {}
    counties = geo.get("Counties") or []
    if not counties:
        raise SourceError(f"{GEOCODER}: no county for {lat},{lon}")
    c = counties[0]
    tracts = geo.get("Census Tracts") or []
    st = c.get("STATE")
    return {"fips": c["GEOID"], "name": c["NAME"], "state": "LA" if st == "22" else f"state FIPS {st}",
            "tract": tracts[0].get("GEOID") if tracts else None}


def merge_areas(lat, lon, feats, by_code):
    """One row per AIANNH code: a reservation and its trust land share a code. Rows whose
    code is not in the Louisiana registry are returned separately, so an out-of-state
    area is reported as such instead of being attached to a Louisiana tribe."""
    rows = {}
    for kind, f in feats:
        a = f.get("attributes", {})
        code = a.get("AIANNH")
        d = distance_mi(lat, lon, f.get("geometry")) if lat is not None else None
        row = rows.setdefault(code, {"aiannh": code, "name": a.get("BASENAME"), "kinds": [], "distance_mi": None})
        if kind not in row["kinds"]:
            row["kinds"].append(kind)
        if d is not None and (row["distance_mi"] is None or d < row["distance_mi"]):
            row["distance_mi"] = round(d, 2)
    la, other = [], []
    for code, row in rows.items():
        t = by_code.get(code)
        if t:
            row["tribe"] = t["name"]
            row["census_name"] = t["tiger_name"]
            la.append(row)
        else:
            other.append(row)
    key = lambda r: (r["distance_mi"] is None, r["distance_mi"] or 0, r["name"] or "")
    return sorted(la, key=key), sorted(other, key=key)


def areas_near(lat, lon, radius_mi, by_code):
    feats = []
    params = {"geometry": f"{lon},{lat}", "geometryType": "esriGeometryPoint", "inSR": 4326,
              "spatialRel": "esriSpatialRelIntersects", "distance": radius_mi,
              "units": "esriSRUnit_StatuteMile", "outFields": "AIANNH,BASENAME,NAME",
              "returnGeometry": "true", "outSR": 4326, "maxAllowableOffset": 0.0005}
    try:
        for layer, kind in AREA_LAYERS.items():
            feats += [(kind, f) for f in arcgis_query(f"{TIGER}/{layer}", params)]
    except SourceError as e:
        return {"status": "source_failed", "error": str(e)}
    la, other = merge_areas(lat, lon, feats, by_code)
    return {"status": "found" if la or other else "none_found", "radius_mi": radius_mi,
            "areas": la, "other_areas": other}


def areas_in_parish(fips, by_code):
    try:
        cf = arcgis_query(TIGER_COUNTY, {"where": f"GEOID='{fips}'", "outFields": "GEOID,NAME",
                                         "returnGeometry": "true", "outSR": 4326,
                                         "maxAllowableOffset": 0.005})
        if not cf:
            raise SourceError(f"{TIGER_COUNTY}: no parish polygon for {fips}")
        geom = json.dumps({"rings": cf[0]["geometry"]["rings"], "spatialReference": {"wkid": 4326}})
        feats = []
        params = {"geometry": geom, "geometryType": "esriGeometryPolygon", "inSR": 4326,
                  "spatialRel": "esriSpatialRelIntersects", "outFields": "AIANNH,BASENAME,NAME",
                  "returnGeometry": "false"}
        for layer, kind in AREA_LAYERS.items():
            feats += [(kind, f) for f in arcgis_query(f"{TIGER}/{layer}", params, post=True)]
    except (SourceError, KeyError, IndexError) as e:
        return {"status": "source_failed", "error": str(e)}
    la, other = merge_areas(None, None, feats, by_code)
    # A parish polygon generalized at ~500 m can graze a neighbour's area; an area not in
    # the Louisiana registry is out of state and dropped here.
    return {"status": "found" if la else "none_found", "areas": la,
            "dropped_not_in_registry": [r["name"] for r in other]}


def tdat_tribes(fips, script=SECTION106):
    """Federally recognized tribes HUD TDAT lists for the parish, via the sibling skill's CLI."""
    try:
        p = subprocess.run([sys.executable, script, "--lat", "0", "--lon", "0", "--only", "tribes",
                            "--parish-fips", fips, "--json"], capture_output=True, text=True, timeout=180)
        body = json.loads(p.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired) as e:
        return {"status": "source_failed", "error": f"section106.py: {e}"}
    t = body.get("tribes") or {"status": "source_failed", "error": "no tribes block"}
    return t


# --- ACS ---

def _num(v):
    """ACS values arrive as strings; negative sentinels (-555555555 etc.) mean 'not computed'."""
    try:
        n = int(float(v))
    except (TypeError, ValueError):
        return None
    return n if n >= 0 else None


def _row(rec, var):
    est, moe = _num(rec.get(f"{var}E")), _num(rec.get(f"{var}M"))
    return {"estimate": est, "moe": moe,
            "unreliable": est is not None and moe is not None and (est == 0 or moe >= est)}


def api_ucgid(geo):
    """data.census.gov geography strings in the form api.census.gov accepts. The API
    returns 204 for data.census.gov's 050XX00US county prefix and 400 for a bare
    'parent$childlevel' set, which it only takes wrapped in pseudo()."""
    geo = re.sub(r"^050XX00US", "0500000US", geo)
    return f"pseudo({geo})" if "$" in geo and not geo.startswith("pseudo(") else geo


def acs_table(table, geo, year=ACS_YEAR, key=None):
    """Rows of one ACS 5-year table as dicts keyed by variable. Without a key this uses
    data.census.gov's table endpoint, which is what the data.census.gov site calls and
    is not a documented API; with CENSUS_API_KEY it uses api.census.gov."""
    if key:
        params = {"get": f"NAME,group({table})", "ucgid": api_ucgid(geo), "key": key}
        body = http_json(f"{CENSUS_API}/{year}/acs/acs5", params)
        hdr, rows = body[0], body[1:]
    else:
        body = http_json(DATA_CENSUS, {"id": f"ACSDT5Y{year}.{table}", "g": geo})
        data = (body.get("response") or {}).get("data")
        if not data:
            raise SourceError(f"{DATA_CENSUS}: no data for {table} {geo}")
        hdr, rows = data[0], data[1:]
    return [dict(zip(hdr, r)) for r in rows]


def parse_acs(b02010, b02001):
    """Join AIAN alone-or-in-combination (B02010) with total population and AIAN alone
    (B02001) by GEO_ID."""
    tot = {r["GEO_ID"]: r for r in b02001}
    out = []
    for r in b02010:
        g = r["GEO_ID"]
        t = tot.get(g, {})
        out.append({"geoid": g.split("US", 1)[-1], "name": r.get("NAME"),
                    "aian_alone_or_combo": _row(r, "B02010_001"),
                    "aian_alone": _row(t, "B02001_004"), "total_pop": _row(t, "B02001_001")})
    return out


def acs_check(fips, tract, area_codes, key=None):
    try:
        parish_g = f"050XX00US{fips}"
        tracts_g = f"050XX00US{fips}$1400000"
        tracts = parse_acs(acs_table("B02010", tracts_g, key=key), acs_table("B02001", tracts_g, key=key))
        parish = parse_acs(acs_table("B02010", parish_g, key=key), acs_table("B02001", parish_g, key=key))
        areas = []
        if area_codes:
            state_g = "0400000US22$2500000"
            allareas = parse_acs(acs_table("B02010", state_g, key=key), acs_table("B02001", state_g, key=key))
            areas = [a for a in allareas if a["geoid"] in area_codes]
    except SourceError as e:
        return {"status": "source_failed", "error": str(e)}
    tracts.sort(key=lambda r: -(r["aian_alone_or_combo"]["estimate"] or 0))
    point_tract = next((t for t in tracts if t["geoid"] == tract), None)
    return {"status": "found", "vintage": f"ACS {ACS_YEAR - 4}-{ACS_YEAR} 5-year",
            "parish": parish[0] if parish else None, "point_tract": point_tract,
            "top_tracts": tracts[:5], "tract_count": len(tracts), "areas": areas}


# --- Native Land ---

def parse_native_land(features):
    out = []
    for f in features or []:
        p = f.get("properties") or {}
        url = p.get("description") or ""
        m = re.search(r"/maps/([a-z]+)/", url)
        out.append({"name": p.get("Name"), "category": m.group(1) if m else None, "url": url or None})
    return sorted(out, key=lambda r: (r["category"] or "", r["name"] or ""))


def native_land_check(lat, lon, key):
    if not key:
        return {"status": "not_checked", "error": "NATIVE_LAND_API_KEY not set (environment or ~/.claude/bayou-credentials.md)"}
    try:
        body = http_json(NATIVE_LAND, {"maps": "territories,languages", "position": f"{lat},{lon}", "key": key})
    except SourceError as e:
        # The key travels in the URL; keep it out of the error text.
        return {"status": "source_failed", "error": str(e).replace(key, "<key>")}
    if isinstance(body, dict):
        return {"status": "source_failed", "error": str(body.get("error") or body)[:200]}
    rows = parse_native_land(body)
    return {"status": "found" if rows else "none_found", "features": rows}


# --- assembling the tribe list ---

def build_tribes(reg, parish_name, near, in_parish, tdat):
    """One row per tribe with every basis found for listing it. TDAT names are matched to
    registry names by a normalized prefix; unmatched TDAT tribes (mostly out-of-state
    federally recognized tribes with an ancestral interest) keep their own row."""
    rows = {}
    same = lambda a, b: a.startswith(b) or b.startswith(a)

    def row_for(name, recognition, entry=None):
        k = norm(name)
        if entry is None:
            entry = next((t for t in reg["tribes"] if same(norm(t["name"]), k)), None)
        if entry is not None:
            name, k = entry["name"], norm(entry["name"])
        for rk in rows:
            if same(rk, k):
                return rows[rk]
        rows[k] = {"tribe": name, "recognition": recognition, "bases": [], "contact": None,
                   "tdat_contacts": [], "registry": entry}
        return rows[k]

    for t in reg["tribes"]:
        if t in registry_in_parish(reg, parish_name or ""):
            r = row_for(t["name"], t["recognition"], t)
            r["bases"].append(f"GOIA lists the tribe in {parish_base(parish_name)} Parish")
    for a in (near or {}).get("areas", []):
        t = registry_by_code(reg)[a["aiannh"]]
        r = row_for(t["name"], t["recognition"], t)
        where = "contains the point" if a["distance_mi"] == 0 else f"is {a['distance_mi']} mi from the point"
        r["bases"].append(f"Census {', '.join(a['kinds'])} ({a['census_name']}) {where}")
    for a in (in_parish or {}).get("areas", []):
        t = registry_by_code(reg)[a["aiannh"]]
        r = row_for(t["name"], t["recognition"], t)
        b = f"Census {', '.join(a['kinds'])} ({a['census_name']}) overlaps the parish"
        if not any(a["census_name"] in x for x in r["bases"]):
            r["bases"].append(b)
    for tr in (tdat or {}).get("tribes", []):
        r = row_for(tr["tribe"], "federal")
        r["bases"].append("HUD TDAT lists a current or ancestral interest in the parish")
        r["tdat_contacts"] = tr.get("contacts", [])
    for r in rows.values():
        if r["registry"]:
            r["contact"] = r["registry"]["contact"]
            r["website"] = r["registry"].get("website")
            r["recognition"] = r["registry"]["recognition"]
            r["registry"] = True
        else:
            r["registry"] = False
    order = {"federal": 0, "state": 1}
    return sorted(rows.values(), key=lambda r: (not r["registry"], order.get(r["recognition"], 2), r["tribe"]))


# --- output ---

def _acs_line(label, r):
    a, t = r["aian_alone_or_combo"], r["total_pop"]
    flag = " (MOE >= estimate: unreliable)" if a["unreliable"] else ""
    pct = ""
    if a["estimate"] is not None and t["estimate"]:
        pct = f", {100 * a['estimate'] / t['estimate']:.1f}% of {t['estimate']:,}"
    return f"  {label}: {a['estimate']} ± {a['moe']}{pct}{flag}"


def print_report(r):
    print(f"Tribal context at {r['lat']}, {r['lon']} (retrieved {r['retrieved']})")
    if r.get("parish"):
        print(f"Parish: {r['parish']['name']} (FIPS {r['parish']['fips']}, tract {r['parish'].get('tract')})")
    for e in r["errors"]:
        print("ERROR:", e)
    print("\nTribes and the basis for listing each (no basis is a statement of the tribe's interest):")
    for t in r["tribes"]:
        print(f"  {t['tribe']} [{t['recognition']}{'' if t['registry'] else ', not on the GOIA list'}]")
        for b in t["bases"]:
            print(f"    - {b}")
        c = t.get("contact")
        if c:
            print(f"    GOIA contact: {c['leader']} | {c['address']} | {c.get('phone') or ''} | {c.get('email') or ''}")
        for c in t["tdat_contacts"][:3]:
            print(f"    TDAT contact: {c['name']}, {c['title']} | {c.get('email') or ''} | {c.get('phone') or ''} "
                  f"| THPO={'Y' if c.get('thpo') else 'N'} | updated {c.get('updated')}")
            if c.get("preferences"):
                print(f"      consultation preferences: {c['preferences']}")
    if not r["tribes"]:
        print("  none from the checks that ran")
    for k, label in (("areas_near", "Census tribal areas near the point"),
                     ("areas_in_parish", "Census tribal areas overlapping the parish"),
                     ("tdat", "HUD TDAT"), ("acs", "ACS"), ("native_land", "Native Land Digital")):
        c = r.get(k)
        if c and c["status"] in ("source_failed", "not_checked"):
            print(f"\n{label}: {c['status'].upper().replace('_', ' ')}: {c['error']}")
    n = r.get("areas_near")
    if n and n["status"] != "source_failed":
        print(f"\nCensus tribal areas within {n['radius_mi']} mi: "
              + (", ".join(f"{a['census_name']} {a['distance_mi']} mi" for a in n["areas"]) or "none"))
        if n["other_areas"]:
            print("  outside the Louisiana registry: " + ", ".join(f"{a['name']} {a['distance_mi']} mi" for a in n["other_areas"]))
    a = r.get("acs")
    if a and a["status"] == "found":
        print(f"\nAmerican Indian and Alaska Native, alone or in combination ({a['vintage']}; self-identified race, "
              "not tribal membership):")
        if a["parish"]:
            print(_acs_line("parish", a["parish"]))
        if a["point_tract"]:
            print(_acs_line(f"tract at the point ({a['point_tract']['name']})", a["point_tract"]))
        print(f"  top tracts of {a['tract_count']}:")
        for t in a["top_tracts"]:
            print(_acs_line(t["name"], t))
        for ar in a["areas"]:
            print(_acs_line(ar["name"], ar))
    nl = r.get("native_land")
    if nl and nl["status"] in ("found", "none_found"):
        print("\nNative Land Digital at the point (not authority; not official or legal boundaries; do not store):")
        for f in nl.get("features", []):
            print(f"  {f['category']}: {f['name']} {f['url'] or ''}")
        if nl["status"] == "none_found":
            print("  none")


def screen(a):
    reg = load_registry()
    by_code = registry_by_code(reg)
    r = {"lat": a.lat, "lon": a.lon, "retrieved": datetime.date.today().isoformat(),
         "registry_checked": reg["checked"], "errors": []}
    parish = None
    if a.parish_fips:
        parish = {"fips": a.parish_fips, "name": a.parish_name or "", "tract": None}
        if not a.parish_name:
            r["errors"].append("--parish-fips without --parish-name: GOIA parish match skipped")
    else:
        try:
            parish = parish_lookup(a.lat, a.lon)
            if parish.get("state") != "LA":
                r["errors"].append(f"point is in {parish.get('state')}, not Louisiana; registry checks are Louisiana-only")
        except SourceError as e:
            r["errors"].append(f"parish lookup failed, pass --parish-fips and --parish-name: {e}")
    r["parish"] = parish
    r["areas_near"] = areas_near(a.lat, a.lon, a.radius_mi, by_code)
    if parish:
        r["areas_in_parish"] = areas_in_parish(parish["fips"], by_code)
        r["tdat"] = ({"status": "not_checked", "error": "--no-tdat"} if a.no_tdat else tdat_tribes(parish["fips"]))
    if parish and not a.no_acs:
        codes = {x["aiannh"] for k in ("areas_near", "areas_in_parish") for x in r[k].get("areas", [])}
        r["acs"] = acs_check(parish["fips"], parish.get("tract"), codes, credential("CENSUS_API_KEY"))
    r["native_land"] = native_land_check(a.lat, a.lon, credential("NATIVE_LAND_API_KEY"))
    r["tribes"] = build_tribes(reg, parish and parish["name"], r["areas_near"], r.get("areas_in_parish"), r.get("tdat"))
    if a.json:
        json.dump(r, sys.stdout, indent=2)
        print()
    else:
        print_report(r)
    failed = [k for k in ("areas_near", "areas_in_parish", "tdat", "acs", "native_land")
              if (r.get(k) or {}).get("status") == "source_failed"]
    return 2 if failed or r["errors"] else 0


# --- registry check against the GOIA page ---

def goia_text(page_html):
    t = re.sub(r"(?s)<(script|style).*?</\1>", "", page_html)
    lines = [ln.strip() for ln in html.unescape(re.sub(r"<[^>]+>", "\n", t)).split("\n") if ln.strip()]
    try:
        start = lines.index("Federally Recognized Tribes")
    except ValueError:
        raise SourceError("GOIA page: 'Federally Recognized Tribes' heading not found; page layout changed")
    end = next((i for i, ln in enumerate(lines) if ln.startswith("Louisiana Office of the Governor") and i > start), len(lines))
    return lines[start:end]


def registry_diff(reg, lines):
    """Registry entries whose name, leader or phone no longer appear on the GOIA page, and
    page lines that look like a tribe's name but match no registry entry."""
    page = norm(" ".join(lines))
    problems = []
    for t in reg["tribes"]:
        k = norm(t["name"])
        if not any(norm(ln).startswith(k) or (k.startswith(norm(ln)) and len(norm(ln)) > 12) for ln in lines):
            problems.append(f"name not on page: {t['name']}")
        c = t["contact"]
        if norm(c["leader"]) not in page:
            problems.append(f"leader changed? {t['name']}: {c['leader']}")
        if c.get("phone") and norm(c["phone"].split(" ext")[0]) not in page:
            problems.append(f"phone changed? {t['name']}: {c['phone']}")
    names = [norm(t["name"]) for t in reg["tribes"]]
    tribe_word = re.compile(r"\b(Tribe|Nation|Band|Indians?|Cherokee|Caddo)\b")
    for ln in lines:
        n = norm(ln)
        if tribe_word.search(ln) and not ln.endswith("Tribes") and ln != "Tribe Website" and len(ln) < 80 and \
                not any(n.startswith(k) or k.startswith(n) for k in names):
            problems.append(f"page line not in registry: {ln}")
    return problems


def registry_cmd(a):
    reg = load_registry()
    if not a.check:
        print(f"Registry from GOIA, checked {reg['checked']}")
        for t in reg["tribes"]:
            print(f"  {t['name']} [{t['recognition']}] parishes: {', '.join(t['parishes'])} | "
                  f"Census area: {t.get('tiger_name') or 'none'}")
        return 0
    req = urllib.request.Request(GOIA_TRIBES, headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            lines = goia_text(resp.read().decode("utf-8", "replace"))
    except (OSError, SourceError) as e:
        print("SOURCE FAILED:", e)
        return 2
    problems = registry_diff(reg, lines)
    for p in problems:
        print(p)
    print("registry matches the GOIA page" if not problems else
          f"{len(problems)} difference(s): update tribes.json and its 'checked' date")
    return 1 if problems else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("screen")
    s.add_argument("--lat", type=float, required=True)
    s.add_argument("--lon", type=float, required=True)
    s.add_argument("--radius-mi", type=float, default=10.0, help="radius for Census tribal areas (default 10)")
    s.add_argument("--parish-fips", help="5-digit parish FIPS; skips the Census geocoder lookup (pass --parish-name too)")
    s.add_argument("--parish-name", help="parish name for the GOIA match when --parish-fips is given")
    s.add_argument("--no-acs", action="store_true")
    s.add_argument("--no-tdat", action="store_true")
    s.add_argument("--json", action="store_true")
    g = sub.add_parser("registry")
    g.add_argument("--check", action="store_true", help="compare tribes.json with the GOIA page")
    a = ap.parse_args()
    sys.exit(screen(a) if a.cmd == "screen" else registry_cmd(a))


if __name__ == "__main__":
    main()
