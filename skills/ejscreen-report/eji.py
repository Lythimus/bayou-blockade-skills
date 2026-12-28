#!/usr/bin/env python3
"""CDC/ATSDR Environmental Justice Index (EJI) 2024 for census tracts: the tract at a
point, every tract touching a radius, a ZIP code (ZCTA), a bounding box, or a GEOID
prefix (state 22, parish 22089). From CDC's public ArcGIS MapServer (no key).

Usage:
  eji.py --lat 29.967 --lon -90.365 [--radius-mi 1]
  eji.py --zcta 70047 [--csv | --json | --geojson]
  eji.py --geoid-prefix 22089 --csv
  eji.py --lat 29.967 --lon -90.365 --intervals   90% interval for the social and composite
                                                  ranks from ACS margins (rank_intervals.py)

Ranks are national percentile ranks from 0 to 1 among U.S. census tracts (2020
boundaries), except the Health Vulnerability Module, which is a flag count times 0.2
(see HVM below). CDC publishes -999 where a value could not be computed; it is
reported as null. Run under `uv run --no-project --with shapely python -I eji.py ...`
to add each tract's share of area inside a --zcta; plain python3 lists every tract
that touches the zip, including edge slivers.
Exit status: 0 checked, 2 a source failed, 4 nothing found (out of coverage).
"""
import argparse
import csv
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import arcgis_area as A  # noqa: E402
import rank_intervals as RI  # noqa: E402

SERVICE = "https://onemap.cdc.gov/onemapservices/rest/services/EJI/EJI_2024_Data_Service/MapServer/0"
VINTAGE = "EJI 2024 (2020 census tracts; ACS 2018-2022 and other inputs per the Technical Documentation)"
DOCS = "https://www.atsdr.cdc.gov/place-health/media/pdfs/2024/10/EJI_2024_Technical_Documentation.pdf"

# Domain names follow the indicators each RPL_*_DOMn field is built from in this
# service (e.g. CBM_DOM2 holds burn probability and smoke days), which is not the
# order the Technical Documentation lists the climate domains in.
MODULES = {
    "RPL_EJI": "Overall EJI (SVM + EBM + HVM)",
    "RPL_SER": "Social-Environmental Ranking (SVM + EBM)",
    "RPL_EJI_CBM": "EJI + Climate Burden",
    "RPL_SVM": "Social Vulnerability Module",
    "RPL_EBM": "Environmental Burden Module",
    "RPL_HVM": "Health Vulnerability Module",
    "RPL_CBM": "Climate Burden Module",
}
DOMAINS = {
    "RPL_SVM_DOM1": "SVM: racial and ethnic minority status",
    "RPL_SVM_DOM2": "SVM: socioeconomic status",
    "RPL_SVM_DOM3": "SVM: household characteristics",
    "RPL_SVM_DOM4": "SVM: housing type",
    "RPL_EBM_DOM1": "EBM: air pollution",
    "RPL_EBM_DOM2": "EBM: potentially hazardous and toxic sites",
    "RPL_EBM_DOM3": "EBM: built environment",
    "RPL_EBM_DOM4": "EBM: transportation infrastructure",
    "RPL_EBM_DOM5": "EBM: water pollution",
    "RPL_CBM_DOM1": "CBM: extreme heat",
    "RPL_CBM_DOM2": "CBM: wildfire",
    "RPL_CBM_DOM3": "CBM: extreme weather events",
}
# HVM flags mark a tract whose PLACES prevalence estimate is in the top third of U.S. tracts.
HVM_FLAGS = {"F_ASTHMA": "asthma", "F_CANCER": "cancer", "F_CHD": "coronary heart disease",
             "F_MHLTH": "poor mental health", "F_DIABETES": "diabetes"}
FIELDS = (("GEOID", "LOCATION", "COUNTY", "STATEABBR", "E_TOTPOP", "F_HVM")
          + tuple(MODULES) + tuple(DOMAINS) + tuple(HVM_FLAGS))
# Not a CDC category: a top-quartile reporting convention (also EJDAP's) for flagging.
HIGH = 0.75


def fetch(area, geometry=False, rings=None):
    """EJI rows for an area, cleaned of -999. For a zcta, rings is the zip polygon."""
    if area["kind"] == "prefix":
        params = {"where": f"GEOID LIKE '{area['prefix']}%'"}
    else:
        params = A.spatial_params(area, rings)
    params["outFields"] = ",".join(FIELDS)
    rows = A.query(SERVICE, params, geometry=geometry)
    for r in rows:
        r["attributes"] = A.clean(r["attributes"])
    rows.sort(key=lambda r: r["attributes"]["GEOID"])
    return rows


def hvm_text(a):
    n = a.get("F_HVM")
    if n is None:
        return "n/a"
    named = [label for k, label in HVM_FLAGS.items() if a.get(k) == 1]
    return f"{n} of 5 flags" + (f" ({', '.join(named)})" if named else "")


def rank(v):
    if v is None:
        return "n/a (-999)"
    return f"{v:.2f}" + ("  HIGH" if v >= HIGH else "")


def show(a, share=None, interval=None):
    spans = interval["ranks"] if interval else {}
    pop = a.get("E_TOTPOP")
    where = ""
    if share is not None:
        where = f", {share[0]:.0%} of the tract inside the zip, {share[1]:.0%} of the zip"
        if A.is_sliver(share):
            print(f"\n-- {a['LOCATION']} (GEOID {a['GEOID']}) only touches the zip edge{where}; not part of it")
            return
    print(f"\n== {a['LOCATION']} (GEOID {a['GEOID']}), population {pop:,.0f}{where}" if pop is not None
          else f"\n== {a['LOCATION']} (GEOID {a['GEOID']}){where}")
    for k, name in MODULES.items():
        if k == "RPL_HVM":
            print(f"  {name:<42} {hvm_text(a)}")
        else:
            print(f"  {name:<42} {rank(a.get(k))}{RI.text(spans.get(k))}")
    for line in RI.notes(interval) if interval else []:
        print(f"  {line}")
    hi = [f"{name} {a[k]:.2f}" for k, name in DOMAINS.items() if a.get(k) is not None and a[k] >= HIGH]
    if hi:
        print("  Domains at or above 0.75: " + "; ".join(hi))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    A.add_area_args(ap)
    ap.add_argument("--intervals", action="store_true",
                    help="90%% interval for the social and composite ranks from ACS margins")
    out = ap.add_mutually_exclusive_group()
    out.add_argument("--json", action="store_true")
    out.add_argument("--csv", action="store_true")
    out.add_argument("--geojson", action="store_true", help="tract polygons with EJI attributes")
    a = ap.parse_args()
    area = A.area_from_args(a)

    result = {"query": area, "retrieved": time.strftime("%Y-%m-%d"), "source": SERVICE,
              "vintage": VINTAGE, "documentation": DOCS,
              "ranking": "national percentile ranks among U.S. census tracts; HVM is flag count x 0.2"}
    status, rows, shares, zip_attrs = 0, [], None, None
    try:
        rings = None
        if area["kind"] == "zcta":
            z = A.zcta_feature(area["zcta"])
            rings, zip_attrs = z["rings"], z["attributes"]
        need_geom = a.geojson or area["kind"] == "zcta"
        rows = fetch(area, geometry=need_geom, rings=rings)
        if area["kind"] == "zcta":
            shares = A.area_shares(rows, rings)
        result["status"] = "found" if rows else "out_of_coverage"
        status = 0 if rows else 4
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
    spans, span_cols = {}, []
    if a.intervals and rows:
        try:
            spans = RI.eji_intervals([t["GEOID"] for t in tracts])
            result["intervals"] = {"method": RI.METHOD, "tracts": spans}
            for t in tracts:
                extra = RI.flat(spans[t["GEOID"]])
                span_cols += [c for c in extra if c not in span_cols]
                if a.csv or a.geojson:
                    t.update(extra)
        except A.SourceError as e:
            result["intervals"] = {"status": "source_failed", "error": str(e)}
            status = 2
            print(f"Intervals NOT COMPUTED ({e})", file=sys.stderr)
    result["tracts"] = tracts
    if zip_attrs:
        result["zcta"] = zip_attrs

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
        cols = list(FIELDS) + (["tract_share_in_zcta", "zcta_share_in_tract", "edge_sliver"]
                               if shares is not None else []) + span_cols
        w = csv.DictWriter(sys.stdout, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(tracts)
    else:
        print(f"CDC/ATSDR Environmental Justice Index 2024 (retrieved {result['retrieved']})")
        print("Ranks are national percentiles among U.S. tracts, 0 to 1; HIGH marks 0.75 and above.")
        if result["status"] == "source_failed":
            print(f"SOURCE FAILED, not checked ({result['error']})")
        elif result["status"] == "out_of_coverage":
            print(f"OUT OF COVERAGE: {result.get('error') or 'no EJI census tract in this area.'}")
        else:
            if zip_attrs:
                inside = sum(1 for s in shares or [] if not A.is_sliver(s))
                print(f"ZCTA {area['zcta']}: 2020 population {zip_attrs['POP100']:,}; "
                      f"{len(tracts)} tracts touch it" + (f", {inside} are part of it" if shares else ""))
                if shares is None:
                    print("  (shapely not installed: area shares not computed; edge slivers are included)")
            for i, t in enumerate(tracts):
                show(t, None if shares is None else shares[i], spans.get(t["GEOID"]))
            if spans:
                print(f"\nBrackets: {RI.METHOD}\nEnvironmental, health and climate ranks are held at their "
                      "published values, so the composite intervals leave out any error in them.")
    sys.exit(status)


if __name__ == "__main__":
    main()
