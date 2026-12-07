#!/usr/bin/env python3
"""Section 106 screen at a point: National Register properties and National Historic
Landmarks nearby (NPS), the parish (Census geocoder), and the federally recognized
tribes HUD's TDAT lists for that parish with their Section 106 contacts. No key.

Usage:
  section106.py --lat 30.03 --lon -90.67 [--radius-mi 3] [--nhl-radius-mi 10] [--json]
  section106.py ... --parish-fips 22095        # skip the geocoder lookup
  section106.py ... --only nrhp|tribes

NRHP points (layer 0) and polygons (layer 1) are both queried and merged by NRIS
reference number, because some properties exist in only one layer: Evergreen
Plantation and Homeplace Plantation House, both NHLs, have a polygon and no point.
Distances are to the nearest polygon edge (0 inside) or to the point, in miles,
from NPS geometry that NPS itself calls approximate.

Each check reports found, none_found or source_failed; a failed check is never
folded into "none". Exit status: 0 checked, 2 a source failed. Stdlib only.
"""
import argparse
import collections
import datetime
import json
import math
import sys
import urllib.parse
import urllib.request

NRHP = "https://mapservices.nps.gov/arcgis/rest/services/cultural_resources/nrhp_locations/MapServer"
TDAT = "https://egis.hud.gov/arcgis/rest/services/tdat/TDAT/MapServer/3"
# geo.fcc.gov/api/census/area refused scripted requests with 403 (checked 2026-12-06).
GEOCODER = "https://geocoding.geo.census.gov/geocoder/geographies/coordinates"
NRHP_FIELDS = "NRIS_Refnum,RESNAME,ResType,Address,City,County,State,CertDate,STATUS,Is_NHL,BND_TYPE,NARA_URL"
UA = {"User-Agent": "bayou-section106"}


class SourceError(Exception):
    pass


def get_json(url, params, timeout=90):
    req = urllib.request.Request(f"{url}?{urllib.parse.urlencode(params)}", headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except (OSError, ValueError) as e:
        raise SourceError(f"{url}: {e}") from e


def arcgis_query(layer_url, params):
    """All features (attributes + geometry). ArcGIS reports errors as HTTP 200 with
    an {"error": ...} body; treat that, or a body without "features", as a failure."""
    out, offset, first_ids = [], 0, set()
    while True:
        body = get_json(f"{layer_url}/query", dict(params, f="json", resultOffset=offset))
        if "error" in body or "features" not in body:
            raise SourceError(f"{layer_url}: {body.get('error', 'no features key in response')}")
        feats = body["features"]
        # A layer that ignores resultOffset would return the same page forever.
        first = json.dumps(feats[0].get("attributes"), sort_keys=True) if feats else None
        if first in first_ids:
            raise SourceError(f"{layer_url}: paging repeated a page; results incomplete")
        first_ids.add(first)
        out += feats
        if not body.get("exceededTransferLimit") or not feats:
            return out
        offset += len(feats)


# --- geometry (small distances, so a local equirectangular projection is enough) ---

def _xy(lon, lat, lat0):
    return (lon * 69.172 * math.cos(math.radians(lat0)), lat * 69.0)


def _seg_dist(p, a, b):
    ax, ay = a
    bx, by = b
    px, py = p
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
    """Miles from (lat, lon) to an Esri point or polygon geometry in WGS84; 0 inside.
    None when the feature has no geometry."""
    if not geom:
        return None
    p = _xy(lon, lat, lat)
    if "x" in geom:
        return math.dist(p, _xy(geom["x"], geom["y"], lat))
    rings = [[_xy(x, y, lat) for x, y in r] for r in geom.get("rings", []) if r]
    if not rings:
        return None
    # Esri rings: outer rings clockwise, holes counter-clockwise. Even-odd over all
    # rings treats a point in a hole as outside, which is what we want.
    inside = sum(_inside(p, r) for r in rings) % 2 == 1
    if inside:
        return 0.0
    return min(_seg_dist(p, a, b) for r in rings for a, b in zip(r, r[1:] + r[:1]))


# --- checks ---

def nrhp_features(lat, lon, radius_mi, where="1=1"):
    params = {"geometry": f"{lon},{lat}", "geometryType": "esriGeometryPoint", "inSR": 4326,
              "spatialRel": "esriSpatialRelIntersects", "distance": radius_mi,
              "units": "esriSRUnit_StatuteMile", "where": where, "outFields": NRHP_FIELDS,
              "returnGeometry": "true", "outSR": 4326}
    feats = []
    for layer, kind in ((0, "point"), (1, "polygon")):
        for f in arcgis_query(f"{NRHP}/{layer}", params):
            feats.append((kind, f))
    return feats


def merge_properties(lat, lon, feats):
    """One row per NRIS reference number. A district can carry many points (one per
    contributing building) and a polygon; keep the nearest distance, prefer the
    polygon's or district's name, and flag NHL if any record says so."""
    by_ref = collections.OrderedDict()
    for kind, f in feats:
        a = f.get("attributes", {})
        ref = a.get("NRIS_Refnum") or f"no-ref:{a.get('RESNAME')}"
        d = distance_mi(lat, lon, f.get("geometry"))
        row = by_ref.get(ref)
        if row is None:
            row = by_ref[ref] = {
                "nris_refnum": a.get("NRIS_Refnum"), "name": a.get("RESNAME"), "names": [],
                "type": a.get("ResType"), "address": a.get("Address"), "city": a.get("City"),
                "parish": a.get("County"), "listed": a.get("CertDate"), "status": a.get("STATUS"),
                "nhl": False, "layers": [], "distance_mi": None, "nara_url": a.get("NARA_URL")}
        if a.get("RESNAME") and a["RESNAME"] not in row["names"]:
            row["names"].append(a["RESNAME"])
        if kind == "polygon" or a.get("ResType") == "district":
            row["name"] = a.get("RESNAME") or row["name"]
            row["type"] = a.get("ResType") or row["type"]
        if kind not in row["layers"]:
            row["layers"].append(kind)
        row["nhl"] = row["nhl"] or a.get("Is_NHL") == "X"
        if a.get("STATUS") == "Removed":
            row["status"] = "Removed"
        if d is not None and (row["distance_mi"] is None or d < row["distance_mi"]):
            row["distance_mi"] = round(d, 2)
        row["nara_url"] = row["nara_url"] or a.get("NARA_URL")
    rows = list(by_ref.values())
    rows.sort(key=lambda r: (r["distance_mi"] is None, r["distance_mi"] or 0))
    return rows


def nrhp_check(lat, lon, radius_mi, nhl_radius_mi):
    try:
        props = merge_properties(lat, lon, nrhp_features(lat, lon, radius_mi))
        nhl_far = []
        if nhl_radius_mi > radius_mi:
            near = {p["nris_refnum"] for p in props}
            nhl_far = [p for p in merge_properties(lat, lon, nrhp_features(lat, lon, nhl_radius_mi, "Is_NHL='X'"))
                       if p["nris_refnum"] not in near]
    except SourceError as e:
        return {"status": "source_failed", "error": str(e)}
    nhls = [p for p in props if p["nhl"]] + nhl_far
    return {"status": "found" if props or nhl_far else "none_found", "radius_mi": radius_mi,
            "nhl_radius_mi": max(radius_mi, nhl_radius_mi), "properties": props, "nhls": nhls}


def parish_lookup(lat, lon):
    body = get_json(GEOCODER, {"x": lon, "y": lat, "benchmark": "Public_AR_Current",
                               "vintage": "Census2020_Current", "layers": "Counties", "format": "json"}, timeout=30)
    counties = ((body.get("result") or {}).get("geographies") or {}).get("Counties") or []
    if not counties:
        raise SourceError(f"{GEOCODER}: no county for {lat},{lon}")
    return counties[0]["GEOID"], counties[0]["NAME"]


def tribes_check(fips):
    try:
        feats = arcgis_query(TDAT, {"where": f"GEOID='{fips}'", "outFields": "*", "returnGeometry": "false"})
    except SourceError as e:
        return {"status": "source_failed", "error": str(e)}
    day = lambda ms: datetime.datetime.fromtimestamp(ms / 1000, datetime.timezone.utc).date().isoformat() if ms else None
    tribes = collections.defaultdict(list)
    for f in feats:
        c = f["attributes"]
        tribes[c.get("TRIBAL_NAME")].append({
            "name": " ".join(x for x in (c.get("FIRST_NAME"), c.get("LAST_NAME")) if x),
            "title": c.get("TITLE"), "email": c.get("EMAIL"), "phone": c.get("WORK_PHONE"),
            # An acting THPO carries THPO='N', so the title is checked too.
            "thpo": c.get("THPO") == "Y" or "THPO" in (c.get("TITLE") or ""),
            "updated": day(c.get("CNTCT_LAST_UPD_DTTM")),
            "preferences": {k: v for k, v in c.items()
                            if k.startswith("CNSLTTN_") and v not in (None, "") and not k.endswith("DTTM")}})
    out = []
    for name in sorted(tribes, key=lambda n: n or ""):
        contacts = sorted(tribes[name], key=lambda c: (not c["thpo"], c["name"]))
        seen, uniq = set(), []
        for c in contacts:
            key = (c["name"], c["title"], c["email"])
            if key not in seen:
                seen.add(key)
                uniq.append(c)
        out.append({"tribe": name, "contacts": uniq})
    return {"status": "found" if out else "none_found", "geoid": fips, "tribes": out}


# --- output ---

def print_report(r):
    print(f"Section 106 screen at {r['lat']}, {r['lon']} (retrieved {r['retrieved']})")
    if r.get("parish"):
        print(f"Parish: {r['parish']} (FIPS {r['parish_fips']})")
    n = r.get("nrhp")
    if n:
        print()
        if n["status"] == "source_failed":
            print("NRHP: SOURCE FAILED, not checked:", n["error"])
        else:
            print(f"NRHP within {n['radius_mi']} mi: {len(n['properties'])} properties (points and polygons merged)")
            for p in n["properties"]:
                flags = [x for x in ("NHL" if p["nhl"] else "", "REMOVED" if p["status"] == "Removed" else "",
                                     "polygon only" if p["layers"] == ["polygon"] else "") if x]
                print(f"  {p['distance_mi']:>5} mi  {p['name']} | {p['type']} | {p['city']}, {p['parish']} | "
                      f"NRIS {p['nris_refnum']} | listed {p['listed']}" + (f" | {', '.join(flags)}" if flags else ""))
            print(f"National Historic Landmarks within {n['nhl_radius_mi']} mi: "
                  + (", ".join(f"{p['name']} ({p['distance_mi']} mi, NRIS {p['nris_refnum']})" for p in n["nhls"])
                     or "none"))
    t = r.get("tribes")
    if t:
        print()
        if t["status"] == "source_failed":
            print("TDAT tribes: SOURCE FAILED, not checked:", t["error"])
        else:
            print(f"Federally recognized tribes with an interest in the parish (HUD TDAT): {len(t['tribes'])}")
            for tr in t["tribes"]:
                print(f"  {tr['tribe']}")
                for c in tr["contacts"]:
                    print(f"    {c['name']}, {c['title']} | {c['email'] or ''} | {c['phone'] or ''} | "
                          f"THPO={'Y' if c['thpo'] else 'N'} | updated {c['updated']}")
                    if c["preferences"]:
                        print("      consultation preferences:", c["preferences"])
    for e in r.get("errors", []):
        print("ERROR:", e, file=sys.stderr)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lat", type=float, required=True)
    ap.add_argument("--lon", type=float, required=True)
    ap.add_argument("--radius-mi", type=float, default=3.0, help="NRHP search radius (default 3)")
    ap.add_argument("--nhl-radius-mi", type=float, default=10.0,
                    help="wider radius searched for NHLs only (default 10)")
    ap.add_argument("--parish-fips", help="5-digit county/parish FIPS; skips the geocoder lookup")
    ap.add_argument("--only", choices=("nrhp", "tribes"))
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    r = {"lat": a.lat, "lon": a.lon, "retrieved": datetime.date.today().isoformat(), "errors": []}
    if a.only != "tribes":
        r["nrhp"] = nrhp_check(a.lat, a.lon, a.radius_mi, a.nhl_radius_mi)
    if a.only != "nrhp":
        fips = a.parish_fips
        if not fips:
            try:
                fips, r["parish"] = parish_lookup(a.lat, a.lon)
            except SourceError as e:
                r["errors"].append(f"parish lookup failed, pass --parish-fips: {e}")
        if fips:
            r["parish_fips"] = fips
            r["tribes"] = tribes_check(fips)
        else:
            r["tribes"] = {"status": "source_failed", "error": "no parish FIPS"}
    if a.json:
        json.dump(r, sys.stdout, indent=2)
        print()
    else:
        print_report(r)
    statuses = [r[k]["status"] for k in ("nrhp", "tribes") if k in r]
    sys.exit(2 if "source_failed" in statuses or r["errors"] else 0)


if __name__ == "__main__":
    main()
