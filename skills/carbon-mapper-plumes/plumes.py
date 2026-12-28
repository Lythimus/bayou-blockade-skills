#!/usr/bin/env python3
"""Methane and CO2 plumes Carbon Mapper has published near a point, and the clear looks with none (no key).

  plumes.py LAT LON [--radius-m 1000] [--start YYYY-MM-DD] [--end YYYY-MM-DD] [--json] [--csv FILE]

Exit codes: 2 bad arguments, 5 source unavailable or its answer could not be trusted.
"""
import argparse
import csv
import datetime as dt
import json
import math
import subprocess
import sys
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

API = "https://api.carbonmapper.org/api/v1/catalog/"
FRS = "https://geodata.epa.gov/arcgis/rest/services/OEI/FRS_INTERESTS/MapServer/"
PLANT_LAYERS = {3: "major air source", 23: "Toxics Release Inventory"}
INSTRUMENTS = {"GAO": "Global Airborne Observatory (aircraft)", "ang": "AVIRIS-NG (aircraft)",
               "av3": "AVIRIS-3 (aircraft)", "emi": "EMIT (space station)", "tan": "Tanager (satellite)"}
SATELLITES = {"emi", "tan"}
GASES = ("CH4", "CO2")
CREDIT = ("Data by Carbon Mapper (carbonmapper.org/terms): non-commercial use only; anything published "
          "with it must carry this credit and the same terms.")
OPEN = {"OPERATING", "ACTIVE", "OPEN"}
MAX_RADIUS_M = 5000
WIDER = 3
PAGE = 500
TRIES = 3


class SourceError(Exception):
    pass


def get_json(url, params):
    # curl, not urllib: it uses the system trust store, which some networks' TLS needs.
    full = url + "?" + urllib.parse.urlencode(params, doseq=True)
    msg = ""
    for n in range(TRIES):
        if n:
            time.sleep(2 * n)
        try:
            r = subprocess.run(["curl", "-sS", "--compressed", "-m", "60", "-A", "bayou-carbon-mapper-plumes", full],
                               capture_output=True, text=True)
        except FileNotFoundError:
            raise SourceError("curl is not installed") from None
        try:
            d = json.loads(r.stdout)
        except ValueError:
            msg = r.stderr.strip() or r.stdout[:200]
            continue
        if isinstance(d, dict) and ("items" in d or "features" in d):
            return d
        msg = str(d)[:200]
    raise SourceError(f"{urllib.parse.urlsplit(url).netloc} failed after {TRIES} tries: {msg}")


def fetch_all(path, params, count_key):
    """Every record for a query, checked against the total the server states."""
    out, seen = [], set()
    while True:
        d = get_json(API + path, {**params, "limit": PAGE, "offset": len(out)})
        for i in d["items"]:
            if i["id"] in seen:
                raise SourceError(f"{path}: paging returned the same record twice")
            seen.add(i["id"])
        out += d["items"]
        total = d.get(count_key)
        if total is None:
            raise SourceError(f"{path}: the answer has no {count_key}, so completeness can't be checked")
        if len(out) == total:
            return out
        if len(out) > total or not d["items"]:
            raise SourceError(f"{path}: got {len(out)} records where the server counts {total}")


def metres_per_degree(lat):
    """(east-west, north-south) metres in a degree at this latitude, on the WGS84 ellipsoid."""
    p = math.radians(lat)
    return (111412.84 * math.cos(p) - 93.5 * math.cos(3 * p) + 0.118 * math.cos(5 * p),
            111132.92 - 559.82 * math.cos(2 * p) + 1.175 * math.cos(4 * p))


def offset(lat, lon, plat, plon):
    """(distance in metres, compass direction) from the search point."""
    kx, ky = metres_per_degree(lat)
    x, y = (plon - lon) * kx, (plat - lat) * ky
    names = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
    return math.hypot(x, y), names[round(math.degrees(math.atan2(x, y)) / 45) % 8]


def window(start, end):
    if not start and not end:
        return None
    return (f"{start}T00:00:00Z" if start else "..") + "/" + (f"{end}T23:59:59Z" if end else "..")


def fetch_scenes(lat, lon, radius_m, when):
    """(scenes whose image covers the point, ids of those that don't reach the whole search circle).

    The server tests a point against the image's real, tilted outline; the `bounds` field is only the
    rectangle around it, so coverage must never be judged from `bounds`.
    """
    kx, ky = metres_per_degree(lat)
    dx, dy = radius_m / kx, radius_m / ky
    points = [(lon, lat), (lon + dx, lat), (lon - dx, lat), (lon, lat + dy), (lon, lat - dy)]

    def at(p):
        q = {"intersects": json.dumps({"type": "Point", "coordinates": list(p)})}
        if when:
            q["datetime"] = when
        return fetch_all("scenes/annotated", q, "count")
    with ThreadPoolExecutor(3) as ex:
        centre, *rim = ex.map(at, points)
    whole = set.intersection(*({s["id"] for s in r} for r in rim))
    return centre, {s["id"] for s in centre} - whole


def fetch_plumes(lat, lon, radius_m, when):
    """Every plume in the box around the circle WIDER times the radius, so near misses can be reported."""
    radius_m *= WIDER
    kx, ky = metres_per_degree(lat)
    dx, dy = radius_m / kx, radius_m / ky
    q = {"bbox": [lon - dx, lat - dy, lon + dx, lat + dy]}
    if when:
        q["datetime"] = when
    return fetch_all("plumes/annotated", q, "bbox_count")


def fetch_plants(lat, lon, radius_m):
    """EPA-registered major air sources and TRI reporters, one row per site, nearest first."""
    sites = {}
    for layer in PLANT_LAYERS:
        d = get_json(f"{FRS}{layer}/query",
                     {"geometry": f"{lon},{lat}", "geometryType": "esriGeometryPoint", "inSR": 4326, "outSR": 4326,
                      "distance": radius_m, "units": "esriSRUnit_Meter", "spatialRel": "esriSpatialRelIntersects",
                      "outFields": "REGISTRY_ID,PRIMARY_NAME,ACTIVE_STATUS", "returnGeometry": "true", "f": "json"})
        if d.get("exceededTransferLimit"):
            raise SourceError("EPA returned only part of the plant list")
        for f in d["features"]:
            a, g = f["attributes"], f["geometry"]
            dist, way = offset(lat, lon, g["y"], g["x"])
            s = sites.setdefault(a["REGISTRY_ID"], {"name": a["PRIMARY_NAME"], "registry_id": a["REGISTRY_ID"],
                                                    "distance_m": round(dist), "direction": way, "status": None})
            # A site has a record per permit; one open record means the site isn't closed.
            if s["status"] not in OPEN:
                s["status"] = a["ACTIVE_STATUS"] or s["status"]
    return sorted(sites.values(), key=lambda s: s["distance_m"])


def build_report(lat, lon, radius_m, scenes, edge, plumes, plants):
    rows, outside = [], []
    for p in plumes:
        plon, plat = p["geometry_json"]["coordinates"][:2]
        dist, way = offset(lat, lon, plat, plon)
        if dist > radius_m:
            if dist <= WIDER * radius_m:
                outside.append(dist)
            continue
        hidden = bool(p.get("hide_emission")) or p.get("emission_auto") is None
        rows.append({"time_utc": p["scene_timestamp"], "gas": p["gas"], "instrument": p["instrument"],
                     "rate_kg_h": None if hidden else p["emission_auto"],
                     "uncertainty_kg_h": None if hidden else p.get("emission_uncertainty_auto"),
                     "distance_m": round(dist), "direction": way, "lat": plat, "lon": plon,
                     "sector": p.get("sector"), "plume_id": p["plume_id"], "scene_id": p["scene_id"],
                     "record_url": f"{API}plume/{p['plume_id']}"})
    rows.sort(key=lambda r: (r["time_utc"], r["plume_id"]), reverse=True)

    summary = []
    for inst in sorted({s["instrument"] for s in scenes} | {r["instrument"] for r in rows}):
        mine = [s for s in scenes if s["instrument"] == inst]
        clear = [s for s in mine if s["not_cloudy"] is True and s["id"] not in edge]
        clear_days = {s["timestamp"][:10] for s in clear}
        for gas in GASES:
            hits = [r for r in rows if (r["instrument"], r["gas"]) == (inst, gas)]
            days = {r["time_utc"][:10] for r in hits}
            summary.append({"instrument": inst, "gas": gas, "passes": len(mine),
                            "edge_passes": sum(s["id"] in edge for s in mine),
                            "cloudy_passes": sum(s["not_cloudy"] is not True and s["id"] not in edge for s in mine),
                            "clear_passes": len(clear), "clear_days": len(clear_days),
                            "plumes": len(hits), "plumes_without_rate": sum(r["rate_kg_h"] is None for r in hits),
                            "days_with_plume": len(days), "clear_days_no_plume": len(clear_days - days),
                            "empty_dates": sorted(clear_days - days)})
    return {"lat": lat, "lon": lon, "radius_m": radius_m, "credit": CREDIT, "summary": summary, "plumes": rows,
            "plants": plants, "plumes_just_outside": len(outside),
            "nearest_outside_m": round(min(outside)) if outside else None, "passes": len(scenes),
            "clear_passes": sum(s["not_cloudy"] is True and s["id"] not in edge for s in scenes),
            "portal": f"https://data.carbonmapper.org/#14/{lat}/{lon}"}


def rate_text(r):
    if r["rate_kg_h"] is None:
        return "rate not published"
    unc = r["uncertainty_kg_h"]
    return f"{r['rate_kg_h']:,.0f} " + (f"+/- {unc:,.0f} kg/h" if unc is not None else "kg/h (no uncertainty given)")


def print_report(rep):
    print(f"Carbon Mapper, within {rep['radius_m']:,.0f} m of {rep['lat']}, {rep['lon']}"
          + (f", {rep['window']}" if rep.get("window") else "") + ". Dates are UTC.")
    print(CREDIT)
    if not rep["passes"] and not rep["plumes"]:
        print("\nNEVER LOOKED AT: Carbon Mapper lists no image covering this point"
              + (" in these dates" if rep.get("window") else "") + ". This says nothing about emissions.")
        return
    if not rep["clear_passes"]:
        print(f"\nNO CLEAR LOOK: {rep['passes']} image(s) cover the point, none both clear and covering the "
              "whole circle.")
    print("\nBY INSTRUMENT AND GAS")
    for s in rep["summary"]:
        print(f"  {INSTRUMENTS.get(s['instrument'], s['instrument'])}, {s['gas']}: "
              f"{s['clear_days']} clear day(s) looked ({s['clear_passes']} clear passes); "
              f"{s['plumes']} plume(s) on {s['days_with_plume']} day(s); "
              f"{s['clear_days_no_plume']} clear day(s) with none published here"
              + (f" [{', '.join(s['empty_dates'])}]" if s["empty_dates"] else ""))
        if s["cloudy_passes"] or s["edge_passes"]:
            print(f"    left out of clear days: {s['cloudy_passes']} cloudy or cloud unknown, "
                  f"{s['edge_passes']} that miss part of the circle")
    print("  Carbon Mapper doesn't say whether every image was searched for both gases, so a day with none may "
          "be a day that gas wasn't looked for. None published doesn't mean nothing was emitted.")
    if any(s["instrument"] in SATELLITES and s["empty_dates"] for s in rep["summary"]):
        print("  Empty EMIT and Tanager days are weak evidence: Carbon Mapper leaves most such passes out of its own "
              "null detects. Don't add them to the aircraft days.")
    if rep["plumes_just_outside"]:
        print(f"\nJUST OUTSIDE THE CIRCLE: {rep['plumes_just_outside']} more plume(s) within "
              f"{WIDER * rep['radius_m']:,.0f} m, the nearest at {rep['nearest_outside_m']:,} m. A registry's point can "
              "sit far from a large plant's stacks: check the point on a map before reporting none.")
    if rep["plumes"]:
        print("\nPLUMES (rate is for the moment of the pass; distance is from the search point)")
        for r in rep["plumes"]:
            print(f"  {r['time_utc'][:16].replace('T', ' ')}  {r['gas']}  {rate_text(r):<28} {r['instrument']}  "
                  f"{r['distance_m']:,} m {r['direction']}  {r['plume_id']}")
        print(f"  One plume's record, with image links that work for about an hour: {API}plume/<plume id>")
        print("\nPLANTS NEARBY (EPA registry; distance does not show which one emitted a plume)")
        if rep["plants"] is None:
            print("  The plant list could not be read. Check for neighbours before linking a plume to any plant.")
        elif not rep["plants"]:
            print("  No major air source or TRI reporter registered. Smaller sites, wells, pipelines and "
                  "landfills may be missing.")
        for p in rep["plants"] or []:
            print(f"  {p['distance_m']:>6,} m {p.get('direction', ''):<2}  {p['name']}  "
                  f"[{p['status'] or 'status not given'}]")
    print(f"\nMap: {rep['portal']}")


def write_csv(rep, path):
    fields = ["time_utc", "gas", "instrument", "rate_kg_h", "uncertainty_kg_h", "distance_m", "direction",
              "lat", "lon", "sector", "plume_id", "scene_id", "record_url", "credit"]
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fields)
        w.writeheader()
        w.writerows({**r, "credit": CREDIT} for r in rep["plumes"])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("lat", type=float)
    ap.add_argument("lon", type=float)
    ap.add_argument("--radius-m", type=float, default=1000, help=f"default 1000, at most {MAX_RADIUS_M}")
    ap.add_argument("--start", type=dt.date.fromisoformat, help="first day, UTC")
    ap.add_argument("--end", type=dt.date.fromisoformat, help="last day, UTC")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--csv", metavar="FILE", help="also write the plume table")
    a = ap.parse_args(argv)
    if not (-85 <= a.lat <= 85 and -180 <= a.lon <= 180):
        ap.error("give latitude first, then longitude, in decimal degrees")
    if not 0 < a.radius_m <= MAX_RADIUS_M:
        ap.error(f"--radius-m must be above 0 and at most {MAX_RADIUS_M}")
    if a.start and a.end and a.start > a.end:
        ap.error("--start is after --end")
    when = window(a.start, a.end)
    try:
        scenes, edge = fetch_scenes(a.lat, a.lon, a.radius_m, when)
        plumes = fetch_plumes(a.lat, a.lon, a.radius_m, when)
    except SourceError as e:
        print(f"error: {e}", file=sys.stderr)
        return 5
    try:
        # Twice the radius, because a plume near the rim may come from a plant just outside it.
        plants = fetch_plants(a.lat, a.lon, 2 * a.radius_m)
    except SourceError as e:
        print(f"warning: {e}", file=sys.stderr)
        plants = None
    rep = build_report(a.lat, a.lon, a.radius_m, scenes, edge, plumes, plants)
    rep["window"] = when
    if a.csv:
        write_csv(rep, a.csv)
    if a.json:
        print(json.dumps(rep, indent=1))
    else:
        print_report(rep)
    return 0


if __name__ == "__main__":
    sys.exit(main())
