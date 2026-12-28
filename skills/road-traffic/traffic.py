#!/usr/bin/env python3
"""Road traffic near a point: AADT and truck counts from FHWA's HPMS 2024 national layer (no key).

  traffic.py LAT LON [--radius-m 500] [--classes 1,2,3] [--json]

Exit codes: 2 bad arguments, 5 source unavailable or its answer could not be trusted.
"""
import argparse
import json
import math
import subprocess
import sys
import time
import urllib.parse

LAYER = ("https://services.arcgis.com/xOi1kZaI0eWDREZv/arcgis/rest/services/"
         "HPMS_National_2024_FullJoin_FHWA/FeatureServer/0")
FIELDS = ("OBJECTID,DATA_YEAR,STATE_ID,ROUTE_ID,RouteName,F_SYSTEM,FACILITY_TYPE,"
          "AADT,AADT_VT,AADT_SINGLE_UNIT,AADT_COMBINATION")
CLASSES = {1: "Interstate", 2: "Other freeway or expressway", 3: "Other principal arterial",
           4: "Minor arterial", 5: "Major collector", 6: "Minor collector", 7: "Local"}
RAMP, OPPOSITE = 4, 6
DIRECTION = {1: "one-way: count is one direction only", 2: "two-way: count is both directions together",
             4: "ramp: count is one direction only",
             5: "non-mainline: direction not stated",
             6: "opposite side of a divided road", 7: "planned or unbuilt"}
NOTE = ("AADT (annual average daily traffic) is a yearly average, not a count for a given day or hour. "
        "Every figure counts vehicles passing, so one truck arriving and leaving counts twice.")
MAX_RADIUS_M = 5000
PAGE = 2000
TRIES = 3


class SourceError(Exception):
    pass


def query(params):
    # curl, not urllib: it uses the system trust store, which some networks' TLS needs.
    url = LAYER + "/query?" + urllib.parse.urlencode({**params, "f": "json"})
    msg = ""
    for n in range(TRIES):
        if n:
            time.sleep(2 * n)
        try:
            r = subprocess.run(["curl", "-sS", "--compressed", "-m", "60", "-A", "bayou-road-traffic", url],
                               capture_output=True, text=True)
        except FileNotFoundError:
            raise SourceError("curl is not installed") from None
        try:
            d = json.loads(r.stdout)
        except ValueError:
            msg = r.stderr.strip() or r.stdout[:200]
            continue
        if "error" not in d:
            return d
        msg = str(d["error"])
    raise SourceError(f"HPMS query failed after {TRIES} tries: {msg}")


def metres_per_degree(lat):
    """(east-west, north-south) metres in a degree at this latitude, on the WGS84 ellipsoid."""
    p = math.radians(lat)
    return (111412.84 * math.cos(p) - 93.5 * math.cos(3 * p) + 0.118 * math.cos(5 * p),
            111132.92 - 559.82 * math.cos(2 * p) + 1.175 * math.cos(4 * p))


def segments(lat, lon, radius_m, classes=None):
    """Every segment touching the box that holds the circle. Pages until the server has no more."""
    kx, ky = metres_per_degree(lat)
    dx, dy = radius_m / kx, radius_m / ky
    q = {"where": f"F_SYSTEM IN ({','.join(map(str, classes))})" if classes else "1=1",
         "geometry": f"{lon - dx},{lat - dy},{lon + dx},{lat + dy}",
         "geometryType": "esriGeometryEnvelope", "inSR": 4326, "outSR": 4326,
         "spatialRel": "esriSpatialRelIntersects", "orderByFields": "OBJECTID", "outFields": FIELDS,
         "geometryPrecision": 6, "resultRecordCount": PAGE}
    out, seen = [], set()
    while True:
        d = query({**q, "resultOffset": len(out)})
        page = d.get("features")
        if page is None:
            raise SourceError("HPMS answered with no feature list")
        for f in page:
            oid = f["attributes"]["OBJECTID"]
            if oid in seen:
                raise SourceError("HPMS paging returned the same segment twice")
            seen.add(oid)
        out += page
        if not d.get("exceededTransferLimit"):
            return out
        if not page:
            raise SourceError("HPMS paging stalled: the server reported more segments but returned none")


def distance_m(geometry, lat, lon):
    """Metres from the point to the nearest part of the line, or None when there is no line."""
    kx, ky = metres_per_degree(lat)
    best = None
    for path in (geometry or {}).get("paths", []):
        pts = [((p[0] - lon) * kx, (p[1] - lat) * ky) for p in path]
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            dx, dy = bx - ax, by - ay
            sq = dx * dx + dy * dy
            t = 0.0 if sq == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / sq))
            d = math.hypot(ax + t * dx, ay + t * dy)
            if best is None or d < best:
                best = d
    return best


def road(group):
    """One row for a route's (distance, attributes) list; the nearest segment supplies the counts."""
    dist, a = min(group, key=lambda g: g[0])
    aadt, su, co = a["AADT"], a["AADT_SINGLE_UNIT"], a["AADT_COMBINATION"]
    trucks = su + co if su is not None and co is not None else None
    counts = [x["AADT"] for _, x in group if x["AADT"] is not None]
    return {"distance_m": round(dist, 1), "route_id": a["ROUTE_ID"], "name": a["RouteName"],
            "road_class": a["F_SYSTEM"], "road_class_name": CLASSES.get(a["F_SYSTEM"], "class not given"),
            "facility_type": a["FACILITY_TYPE"],
            "direction": DIRECTION.get(a["FACILITY_TYPE"], "direction unknown: facility type not given"),
            "data_year": a["DATA_YEAR"], "aadt": aadt, "aadt_code": a["AADT_VT"],
            "single_unit_trucks_and_buses": su, "combination_trucks": co, "trucks_and_buses": trucks,
            "light_vehicles": aadt - trucks if aadt is not None and trucks is not None else None,
            "aadt_min": min(counts, default=None), "aadt_max": max(counts, default=None),
            "segments": len(group), "uncounted_segments": len(group) - len(counts),
            "shared_count_routes": 1}


def build_report(lat, lon, radius_m, features):
    groups, opposite, unplaced = {}, 0, 0
    for f in features:
        a = f["attributes"]
        d = distance_m(f.get("geometry"), lat, lon)
        if d is None:
            unplaced += 1
            continue
        if d > radius_m:
            continue
        # The count for a divided road sits on its main record, so a blank here is not an uncounted road.
        if a["FACILITY_TYPE"] == OPPOSITE and a["AADT"] is None:
            opposite += 1
            continue
        route = a["ROUTE_ID"] or f"blank-{a['OBJECTID']}"
        groups.setdefault((a["STATE_ID"], route, a["FACILITY_TYPE"]), []).append((d, a))
    rows = sorted((road(g) for g in groups.values()), key=lambda r: r["distance_m"])
    same = {}
    for r in rows:
        if r["aadt"] is not None:
            key = (r["aadt"], r["single_unit_trucks_and_buses"], r["combination_trucks"])
            same.setdefault(key, []).append(r)
    for rs in same.values():
        n = len({r["route_id"] for r in rs})
        for r in rs:
            r["shared_count_routes"] = n
    return {"lat": lat, "lon": lon, "radius_m": radius_m, "source": LAYER, "note": NOTE,
            "data_years": sorted({r["data_year"] for r in rows if r["data_year"] is not None}),
            "roads": [r for r in rows if r["facility_type"] != RAMP],
            "ramps": [r for r in rows if r["facility_type"] == RAMP],
            "opposite_side_segments": opposite, "no_geometry_segments": unplaced}


def show(n):
    return "not counted" if n is None else f"{n:,}"


def print_road(r):
    label = r["name"] or "(no name in the source)"
    print(f"\n{r['distance_m']:,.0f} m  {label}  [route {r['route_id'] or 'ID not given'}]")
    print(f"  {r['road_class_name']} (class {r['road_class']}); {r['direction']}; data year {r['data_year']}")
    print(f"  All vehicles per day (AADT): {show(r['aadt'])}")
    print(f"  Single-unit trucks and buses: {show(r['single_unit_trucks_and_buses'])}; "
          f"combination trucks: {show(r['combination_trucks'])}")
    if r["light_vehicles"] is not None:
        print(f"  Cars and other light vehicles (AADT minus the two truck counts): {show(r['light_vehicles'])}")
    if r["aadt"] is None and r["aadt_max"] is not None:
        print(f"  The nearest segment has no count; elsewhere on this route within the radius: "
              f"{show(r['aadt_min'])} to {show(r['aadt_max'])}")
    elif r["aadt_min"] != r["aadt_max"]:
        print(f"  Range along this route within the radius: {show(r['aadt_min'])} to {show(r['aadt_max'])}")
    if r["aadt_code"]:
        print(f"  State's code for the count (AADT_VT, undefined by FHWA's 2016 manual): {r['aadt_code']}")
    if r["shared_count_routes"] > 1:
        print(f"  Caution: {r['shared_count_routes']} routes here share these exact figures, "
              "so this may be an estimate and not a count.")


def print_report(rep):
    years = ", ".join(map(str, rep["data_years"])) or "none returned"
    print(f"Roads within {rep['radius_m']:,.0f} m of {rep['lat']}, {rep['lon']}. FHWA HPMS, data year {years}.")
    print(rep["note"])
    if not rep["roads"] and not rep["ramps"]:
        print("\nNo road in the HPMS layer lies within the radius (and road classes) asked for. "
              "That does not mean no traffic; widen the radius or drop --classes.")
    for r in rep["roads"]:
        print_road(r)
    if rep["ramps"]:
        print("\nRAMPS: a ramp's count may be the adjoining freeway's. Do not quote one without checking.")
        for r in rep["ramps"]:
            print_road(r)
    if rep["opposite_side_segments"]:
        print(f"\n{rep['opposite_side_segments']} blank records for the opposite side of divided roads left out; "
              "any count should be on the road's main record.")
    if rep["no_geometry_segments"]:
        print(f"\n{rep['no_geometry_segments']} records had no line, so their distance is unknown.")
    print(f"\nSource: {rep['source']}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("lat", type=float)
    ap.add_argument("lon", type=float)
    ap.add_argument("--radius-m", type=float, default=500, help=f"default 500, at most {MAX_RADIUS_M}")
    ap.add_argument("--classes", help="road classes to keep, such as 1,2,3 (1 Interstate ... 7 local)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if not (-85 <= a.lat <= 85 and -180 <= a.lon <= 180):
        ap.error("give latitude first, then longitude, in decimal degrees")
    if not 0 < a.radius_m <= MAX_RADIUS_M:
        ap.error(f"--radius-m must be above 0 and at most {MAX_RADIUS_M}")
    classes = None
    if a.classes:
        try:
            classes = sorted({int(c) for c in a.classes.split(",")})
        except ValueError:
            ap.error("--classes takes numbers separated by commas")
        if not set(classes) <= set(CLASSES):
            ap.error("--classes takes 1 to 7")
    try:
        rep = build_report(a.lat, a.lon, a.radius_m, segments(a.lat, a.lon, a.radius_m, classes))
    except SourceError as e:
        print(f"error: {e}", file=sys.stderr)
        return 5
    rep["classes"] = classes
    if a.json:
        print(json.dumps(rep, indent=1))
    else:
        print_report(rep)
    return 0


if __name__ == "__main__":
    sys.exit(main())
