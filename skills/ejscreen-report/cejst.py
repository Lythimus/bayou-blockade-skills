#!/usr/bin/env python3
"""Climate and Economic Justice Screening Tool (CEJST) version 2.0 for census tracts at a
point, around a radius, in a ZIP code (ZCTA), a bounding box or a GEOID prefix: whether
each tract was identified as disadvantaged, how many burden thresholds it exceeds, and
which ones. From the ArcGIS Living Atlas archive of the v2.0 data (no key).

Usage:
  cejst.py --lat 29.967 --lon -90.365 [--radius-mi 1]
  cejst.py --zcta 70047 [--csv | --json | --geojson]

CEJST was taken offline by the federal government on January 22, 2025 and no longer
designates anything; it is cited as the record of what v2.0 (December 2024) found.
Tracts are 2010 census tracts, so GEOIDs and boundaries can differ from the 2020 tracts
used by EJI and SVI: never join the two by GEOID. A threshold counts only where the
burden is at or above the 90th percentile AND the tract meets CEJST's socioeconomic
test (low income, or low high-school attainment for the workforce criteria).
Exit status: 0 checked, 2 a source failed, 4 nothing found (out of coverage).
"""
import argparse
import csv
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import arcgis_area as A  # noqa: E402

SERVICE = "https://services.arcgis.com/jIL9msH9OI208GCb/arcgis/rest/services/CEJST_v2/FeatureServer/0"
VINTAGE = "CEJST v2.0 (December 2024; 2010 census tracts), Living Atlas archive of the PEDP copy"
BASE = {
    "GEOID10": "GEOID10",
    "County_Name": "county",
    "State_Territory": "state",
    "Total_population": "population",
    "Identified_as_disadvantaged": "disadvantaged",
    "Identified_as_disadvantaged_wit": "disadvantaged_without_neighbors",
    "Identified_as_disadvantaged_bas": "disadvantaged_via_neighbors",
    "Identified_as_disadvantaged_due": "disadvantaged_via_tribal_overlap",
    "Identified_as_disadvantaged_in_": "disadvantaged_in_v1",
    "Identified_as_disadvantaged_sol": "grandfathered_from_v1",
    "Percentage_of_tract_that_is_dis": "pct_tract_disadvantaged_by_area",
    "Total_threshold_criteria_exceed": "thresholds_exceeded",
    "Total_categories_exceeded": "categories_exceeded",
    "Is_low_income_": "low_income",
    "Adjusted_percent_of_individuals": "pct_below_200pct_fpl_percentile",
}
# The service's field names are truncated past recognition (Greater_than_or_equal_to_th_107),
# so the criterion columns are found by their aliases. These are the combined
# burden-AND-socioeconomic tests that Total_threshold_criteria_exceed counts; the bare
# "at or above the 90th percentile" columns without the income test are not criteria.
CRITERION = re.compile(r"(and is low income\?|and has low HS (attainment|education)|"
                       r"and the tract is low income|and remains low income)", re.I)
ISLAND = re.compile(r"island areas", re.I)


def label(alias):
    m = re.search(r"percentile for (.+?) and (is low income|has low HS)", alias, re.I)
    if m:
        return m.group(1).replace("expected ", "").strip()
    if "abandoned mine" in alias:
        return "abandoned mine"
    if "Formerly Used Defense Site" in alias:
        return "Formerly Used Defense Site"
    if "historic underinvestment" in alias:
        return "historic underinvestment (redlining)"
    return alias


def criteria():
    meta = A._request(SERVICE, {"f": "json"}, post=False)
    if "fields" not in meta:
        raise A.SourceError(f"{SERVICE}: {meta.get('error', 'no field list')}")
    return {f["name"]: label(f["alias"]) for f in meta["fields"]
            if CRITERION.search(f.get("alias") or "") and not ISLAND.search(f["alias"])}


def fetch(area, geometry=False, rings=None):
    """CEJST rows for an area, renamed to readable keys, each with a 'thresholds' list."""
    crit = criteria()
    if area["kind"] == "prefix":
        params = {"where": f"GEOID10 LIKE '{area['prefix']}%'"}
    else:
        params = A.spatial_params(area, rings)
    params["outFields"] = ",".join(list(BASE) + list(crit))
    rows = A.query(SERVICE, params, geometry=geometry)
    for r in rows:
        raw = A.clean(r["attributes"])
        a = {new: raw.get(old) for old, new in BASE.items()}
        a["thresholds"] = [lab for k, lab in crit.items() if raw.get(k) == 1]
        r["attributes"] = a
    rows.sort(key=lambda r: r["attributes"]["GEOID10"])
    return rows


def yes(v):
    return {1: "yes", 0: "no", None: "n/a"}.get(v, str(v))


def show(a, share=None):
    where = ""
    if share is not None:
        where = f", {share[0]:.0%} of the tract inside the zip, {share[1]:.0%} of the zip"
        if A.is_sliver(share):
            print(f"\n-- 2010 tract {a['GEOID10']} only touches the zip edge{where}; not part of it")
            return
    pop = f", population {a['population']:,}" if a.get("population") is not None else ""
    print(f"\n== 2010 tract {a['GEOID10']}, {a['county']}{pop}{where}")
    print(f"  Identified as disadvantaged: {yes(a['disadvantaged'])}"
          f" (v1.0: {yes(a['disadvantaged_in_v1'])}; grandfathered from v1.0: {yes(a['grandfathered_from_v1'])};"
          f" via neighbors: {yes(a['disadvantaged_via_neighbors'])})")
    print(f"  Thresholds exceeded: {a['thresholds_exceeded']} in {a['categories_exceeded']} categories;"
          f" low income: {yes(a['low_income'])}")
    if a["thresholds"]:
        print("  " + "; ".join(a["thresholds"]))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    A.add_area_args(ap)
    out = ap.add_mutually_exclusive_group()
    out.add_argument("--json", action="store_true")
    out.add_argument("--csv", action="store_true")
    out.add_argument("--geojson", action="store_true", help="2010 tract polygons with CEJST attributes")
    a = ap.parse_args()
    area = A.area_from_args(a)

    result = {"query": area, "retrieved": time.strftime("%Y-%m-%d"), "source": SERVICE, "vintage": VINTAGE,
              "status_note": "CEJST was taken offline January 22, 2025; not a current federal designation"}
    status, rows, shares = 0, [], None
    try:
        rings = None
        if area["kind"] == "zcta":
            rings = A.zcta_feature(area["zcta"])["rings"]
        rows = fetch(area, geometry=a.geojson or area["kind"] == "zcta", rings=rings)
        if area["kind"] == "zcta":
            shares = A.area_shares(rows, rings)
        result["status"], status = ("found", 0) if rows else ("out_of_coverage", 4)
    except A.NotFound as e:
        result.update(status="out_of_coverage", error=str(e))
        status = 4
    except A.SourceError as e:
        result.update(status="source_failed", error=str(e))
        status = 2

    for i, r in enumerate(rows):
        if shares is not None:
            s = shares[i]
            r["attributes"]["tract_share_in_zcta"] = None if s is None else round(s[0], 4)
            r["attributes"]["zcta_share_in_tract"] = None if s is None else round(s[1], 4)
            r["attributes"]["edge_sliver"] = A.is_sliver(s)
    tracts = [r["attributes"] for r in rows]
    result["tracts"] = tracts

    if a.geojson:
        feats = [{"type": "Feature", "properties": r["attributes"],
                  "geometry": {"type": "Polygon", "coordinates": r["rings"]}} for r in rows if r["rings"]]
        json.dump({"type": "FeatureCollection", "features": feats,
                   "properties": {k: v for k, v in result.items() if k != "tracts"}}, sys.stdout)
        print()
    elif a.json:
        json.dump(result, sys.stdout, indent=2)
        print()
    elif a.csv:
        cols = list(BASE.values()) + ["thresholds"] + (
            ["tract_share_in_zcta", "zcta_share_in_tract", "edge_sliver"] if shares is not None else [])
        w = csv.DictWriter(sys.stdout, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for t in tracts:
            w.writerow(dict(t, thresholds="; ".join(t["thresholds"])))
    else:
        print(f"CEJST v2.0 archive (retrieved {result['retrieved']}); offline as a federal tool since 2025-01-22")
        if status == 2:
            print(f"SOURCE FAILED, not checked ({result['error']})")
        elif status == 4:
            print(f"OUT OF COVERAGE: {result.get('error') or 'no CEJST tract in this area.'}")
        else:
            if shares is None and area["kind"] == "zcta":
                print("  (shapely not installed: area shares not computed; edge slivers are included)")
            for i, t in enumerate(tracts):
                show(t, None if shares is None else shares[i])
    sys.exit(status)


if __name__ == "__main__":
    main()
