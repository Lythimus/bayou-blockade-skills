#!/usr/bin/env python3
"""Every EPA GHGRP facility within a radius of a point (or inside a bounding box), with
its reported CO2e total for one year, from Envirofacts (no key).

Usage:
  ghgrp_area.py --lat 29.997 --lon -90.411 --radius-mi 5 [--state LA ...] [--year 2023] [--json]
  ghgrp_area.py --bbox -90.5,29.9,-90.3,30.05 --state LA --json > ghg.json

Totals come from PUB_FACTS_SUBP_GHG_EMISSION summed over subpart and gas rows, never from
the sector table (which overstates a facility several-fold). Facilities are deduplicated
on facility_id using the requested year's row. GHGRP lags about two years; when --year
is omitted the newest year with any rows for the first state is used.
Exit status: 0 checked, 2 a source failed, 4 no facility in the area.
"""
import argparse
import concurrent.futures as cf
import datetime as dt
import json
import math
import sys
import urllib.request

EF = "https://data.epa.gov/efservice"
UA = {"User-Agent": "bayou-ghgrp-area"}


class SourceError(Exception):
    pass


def get(path):
    try:
        with urllib.request.urlopen(urllib.request.Request(f"{EF}/{path}", headers=UA), timeout=90) as r:
            return json.load(r)
    except (OSError, ValueError) as e:
        raise SourceError(f"{EF}/{path}: {e}") from e


def miles(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
    return 3958.8 * 2 * math.asin(math.sqrt(a))


def latest_year(state):
    # Envirofacts answers an unpublished year with HTTP 200 and [], so probe downward.
    for y in range(dt.date.today().year - 1, dt.date.today().year - 6, -1):
        if get(f"PUB_DIM_FACILITY/STATE/{state}/YEAR/{y}/ROWS/0:0/JSON"):
            return y
    raise SourceError(f"no GHGRP facility rows for {state} in the last five years")


def co2e(fid, year):
    rows = get(f"PUB_FACTS_SUBP_GHG_EMISSION/FACILITY_ID/{fid}/YEAR/{year}/JSON")
    return sum(float(r["co2e_emission"] or 0) for r in rows) if rows else None


def search(states, year, inside):
    """Facilities for which inside(lat, lon) returns a distance (or 0), with CO2e."""
    facs = {}
    for st in states:
        for r in get(f"PUB_DIM_FACILITY/STATE/{st}/YEAR/{year}/JSON"):
            if r.get("latitude") is None or r.get("longitude") is None:
                continue
            d = inside(float(r["latitude"]), float(r["longitude"]))
            if d is None:
                continue
            facs[r["facility_id"]] = {
                "facility_id": r["facility_id"], "name": r["facility_name"],
                "parent": r.get("parent_company"), "city": r.get("city"), "state": r.get("state"),
                "lat": float(r["latitude"]), "lon": float(r["longitude"]),
                "distance_mi": None if d == 0 else round(d, 2), "year": year,
                "subparts": r.get("reported_subparts"), "frs_id": r.get("frs_id"),
                "facility_types": r.get("facility_types")}
    with cf.ThreadPoolExecutor(max_workers=6) as ex:
        for fid, total in zip(facs, ex.map(lambda f: co2e(f, year), list(facs))):
            facs[fid]["co2e_t"] = total
    return sorted(facs.values(), key=lambda f: -(f["co2e_t"] or 0))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lat", type=float)
    ap.add_argument("--lon", type=float)
    ap.add_argument("--radius-mi", type=float, default=3)
    ap.add_argument("--bbox", help="west,south,east,north")
    ap.add_argument("--state", action="append", help="two-letter state; repeat near a state line (default LA)")
    ap.add_argument("--year", type=int)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    states = [s.upper() for s in (a.state or ["LA"])]

    if a.bbox:
        w, s, e, n = (float(x) for x in a.bbox.split(","))
        def inside(lat, lon):
            return 0 if s <= lat <= n and w <= lon <= e else None
        query = {"bbox": [w, s, e, n]}
    elif a.lat is not None and a.lon is not None:
        def inside(lat, lon):
            d = miles(a.lat, a.lon, lat, lon)
            return d if d <= a.radius_mi else None
        query = {"lat": a.lat, "lon": a.lon, "radius_mi": a.radius_mi}
    else:
        raise SystemExit("give --lat and --lon (with --radius-mi) or --bbox")

    out = {"query": dict(query, states=states), "retrieved": dt.date.today().isoformat(),
           "source": f"{EF}/PUB_DIM_FACILITY + PUB_FACTS_SUBP_GHG_EMISSION", "unit": "metric tons CO2e"}
    status = 0
    try:
        year = a.year or latest_year(states[0])
        out["year"] = year
        out["facilities"] = search(states, year, inside)
        status = 0 if out["facilities"] else 4
    except SourceError as e:
        out.update(status="source_failed", error=str(e))
        status = 2

    if a.json:
        json.dump(out, sys.stdout, indent=1)
        print()
    elif status == 2:
        print(f"SOURCE FAILED, not checked ({out['error']})")
    else:
        facs = out["facilities"]
        print(f"GHGRP {out['year']}: {len(facs)} facilities in {query} (retrieved {out['retrieved']})")
        for f in facs:
            t = "no subpart rows" if f["co2e_t"] is None else f"{f['co2e_t']:,.0f} t CO2e"
            dist = f"{f['distance_mi']} mi, " if f["distance_mi"] is not None else ""
            print(f"  {f['facility_id']}  {f['name']} ({dist}{f['city']}): {t}")
        known = [f["co2e_t"] for f in facs if f["co2e_t"] is not None]
        if known:
            print(f"  Combined: {sum(known):,.0f} t CO2e")
    sys.exit(status)


if __name__ == "__main__":
    main()
