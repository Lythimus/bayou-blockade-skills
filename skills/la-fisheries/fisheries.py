#!/usr/bin/env python3
"""Fisheries facts around a point in Louisiana, from public services (no key).

Usage:
  fisheries.py --lat 29.775 --lon -93.345 [--radius-mi 3] [--json]
  fisheries.py ... --only oysters,shellfish,advisories,ais
  fisheries.py ... --ais-compare 29.264,-89.948,"Barataria Pass"
  fisheries.py ... --shellfish-webmap <32-hex item id>    # when season discovery fails
  fisheries.py --landings 2021-2025 [--json]              # statewide, no point needed

Checks:
  oysters     LDWF oyster leases, public seed grounds, cultch plants and alternative
              oyster culture (AOC) permits; LDH's newer copy of the lease layer
  shellfish   LDH harvest area, the year-round Prohibited polygons, and the distance to
              this season's open/closed line. It cannot say open or closed.
  advisories  LDEQ/LDH fish-consumption and swimming advisories
  ais         NOAA vessel-transit counts at the point and around it
  landings    NOAA FOSS statewide landings by species (only with --landings)

Each check reports found, none_found, out_of_coverage or source_failed; a failed check
is never folded into "none". Lessee and permittee names and addresses are in the state's
layers and are never requested: private people hold most leases.
Exit status: 0 checked, 2 a source failed, 4 a check was out of coverage. Stdlib only.
"""
import argparse
import collections
import datetime
import gzip
import json
import math
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

LDWF = "https://gis.wlf.la.gov/arcgis/rest/services/Oyster_Lease_Web_Map/MapServer"
LDH = "https://services5.arcgis.com/O5K6bb5dZVZcTo5M/arcgis/rest/services"
LDH_ORG = "O5K6bb5dZVZcTo5M"
AGOL = "https://www.arcgis.com/sharing/rest"
ADVISORY_MAP = "776b3b1410f349b6a35d92f90b7ff845"
AIS = "https://coast.noaa.gov/arcgis/rest/services/MarineCadastre/AISVesselTransitCounts{year}/MapServer"
FOSS = "https://apps-st.fisheries.noaa.gov/ods/foss/landings/"
UA = {"User-Agent": "bayou-fisheries", "Accept-Encoding": "gzip"}
CHECKS = ("oysters", "shellfish", "advisories", "ais")
LA_BOX = (28.0, 33.1, -94.1, -88.5)
# Before 2025 the AIS service returns the legend class, not the count.
AIS_CLASSES = {1: "1-25", 2: "26-50", 3: "51-75", 4: "76-100", 5: "101-250", 6: "251-500", 7: "501-750",
               8: "751-1,500", 9: "1,501+"}
MONTHS = {m: i for i, m in enumerate(
    "january february march april may june july august september october november december".split(), 1)}
# Two-letter forms LDH uses in layer names are ambiguous ("Ma"), so titles must carry the month words.
TITLE_MONTH = re.compile(r"\b(" + "|".join(MONTHS) + r")\b", re.I)


class SourceError(Exception):
    pass


def decode(raw):
    """Some hosts gzip unasked, so look at the bytes, not only the header."""
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    return json.loads(raw.decode("utf-8", "replace"))


def get_json(url, params=None, timeout=90, tries=3):
    full = url + ("?" + urllib.parse.urlencode(params) if params else "")
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(full, headers=UA), timeout=timeout) as r:
                return decode(r.read())
        except urllib.error.HTTPError as e:
            err = e
            if e.code < 500 and e.code != 429:
                break
        except (OSError, ValueError, EOFError) as e:
            err = e
        if attempt < tries - 1:
            time.sleep(3 * (attempt + 1))
    raise SourceError(f"{url}: {err}")


def arcgis_query(layer_url, params):
    """All features (attributes + geometry). ArcGIS reports errors as HTTP 200 with an
    {"error": ...} body; treat that, or a body without "features", as a failure."""
    out, offset, seen = [], 0, set()
    while True:
        body = get_json(f"{layer_url}/query", dict(params, f="json", resultOffset=offset))
        if "error" in body or "features" not in body:
            raise SourceError(f"{layer_url}: {body.get('error', 'no features key in response')}")
        feats = body["features"]
        # A layer that ignores resultOffset would return the same page forever.
        first = json.dumps(feats[0], sort_keys=True) if feats else None
        if first in seen:
            raise SourceError(f"{layer_url}: paging repeated a page; results incomplete")
        seen.add(first)
        out += feats
        if not body.get("exceededTransferLimit") or not feats:
            return out
        offset += len(feats)


def layer_meta(layer_url):
    body = get_json(layer_url, {"f": "json"})
    if "error" in body:
        raise SourceError(f"{layer_url}: {body['error']}")
    return body


def near(lat, lon, fields, radius_mi, oid="OBJECTID"):
    return {"geometry": f"{lon},{lat}", "geometryType": "esriGeometryPoint", "inSR": 4326, "outSR": 4326,
            "spatialRel": "esriSpatialRelIntersects", "distance": radius_mi, "units": "esriSRUnit_StatuteMile",
            "outFields": fields, "returnGeometry": "true", "where": "1=1", "orderByFields": oid}


def everything(fields):
    return {"where": "1=1", "outFields": fields, "returnGeometry": "true", "outSR": 4326}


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
    """Miles from (lat, lon) to an Esri point, polyline or polygon in WGS84; 0 inside a
    polygon. None when the feature has no geometry."""
    if not geom:
        return None
    p = _xy(lon, lat, lat)
    if "x" in geom:
        return math.dist(p, _xy(geom["x"], geom["y"], lat))
    parts = [[_xy(v[0], v[1], lat) for v in r] for r in (geom.get("rings") or geom.get("paths") or []) if r]
    if not parts:
        return None
    # Even-odd over all rings, so a point in a hole counts as outside.
    if geom.get("rings") and sum(_inside(p, r) for r in parts) % 2 == 1:
        return 0.0
    segs = [_seg_dist(p, a, b) for r in parts for a, b in zip(r, r[1:] + r[:1] if geom.get("rings") else r[1:])]
    return min(segs) if segs else None


def rnd(x, n=2):
    return None if x is None else round(x, n)


def clean(s):
    """Public layers carry " " and "0" as blanks."""
    s = re.sub(r"\s+", " ", str(s)).strip() if s is not None else ""
    return s if s not in ("", "0", "0.0", "None") else None


def esri_date(ms):
    if ms is None:
        return None
    return (datetime.datetime(1970, 1, 1) + datetime.timedelta(milliseconds=ms)).date().isoformat()


# --- oysters ---

LEASE_FIELDS = "OBJECTID,LEASE_NUMB,IDNUMBER,ACRES,LOCATION,PARISH,EXPIRES"


def newest_lease_service(names):
    """LDH names each copy OysterLease_MMDDYY. Return (service name, ISO date) or None."""
    best = None
    for n in names:
        m = re.fullmatch(r"(?i)OysterLease_(\d{2})(\d{2})(\d{2})", n.split("/")[-1])
        if not m:
            continue
        mo, da, yr = map(int, m.groups())
        try:
            d = datetime.date(2000 + yr, mo, da).isoformat()
        except ValueError:
            continue
        if best is None or d > best[1]:
            best = (n, d)
    return best


def summarize_leases(lat, lon, feats, today):
    rows = []
    holders = set()
    for f in feats:
        a = f["attributes"]
        if clean(a.get("IDNUMBER")):
            holders.add(clean(a["IDNUMBER"]))
        exp = esri_date(a.get("EXPIRES"))
        rows.append({"lease": clean(a.get("LEASE_NUMB")), "acres": rnd(a.get("ACRES"), 1),
                     "location": clean(a.get("LOCATION")), "parish": clean(a.get("PARISH")), "expires": exp,
                     "expired": bool(exp and exp < today), "distance_mi": rnd(distance_mi(lat, lon, f.get("geometry")))})
    rows.sort(key=lambda r: (r["distance_mi"] is None, r["distance_mi"]))
    return {"status": "found" if rows else "none_found", "leases": len(rows), "distinct_lessees": len(holders),
            "whole_lease_acres": round(sum(r["acres"] or 0 for r in rows), 1),
            "expired_but_still_shown": sum(r["expired"] for r in rows),
            "nearest_mi": rows[0]["distance_mi"] if rows else None, "rows": rows}


def part(fn):
    try:
        return fn()
    except SourceError as e:
        return {"status": "source_failed", "error": str(e)}


def nearest_list(lat, lon, feats, build):
    rows = []
    for f in feats:
        r = build(f["attributes"])
        r["distance_mi"] = rnd(distance_mi(lat, lon, f.get("geometry")))
        rows.append(r)
    rows.sort(key=lambda r: (r["distance_mi"] is None, r["distance_mi"]))
    return rows


def oysters_check(lat, lon, radius, today):
    def ldwf():
        r = summarize_leases(lat, lon, arcgis_query(f"{LDWF}/14", near(lat, lon, LEASE_FIELDS, radius)), today)
        r["source"] = f"{LDWF}/14"
        return r

    def ldh():
        body = get_json(LDH, {"f": "json"})
        if "services" not in body:
            raise SourceError(f"{LDH}: {body.get('error', 'no services key')}")
        best = newest_lease_service([s["name"] for s in body["services"]])
        if not best:
            raise SourceError(f"{LDH}: no OysterLease_MMDDYY service listed")
        url = f"{LDH}/{best[0]}/FeatureServer/0"
        r = summarize_leases(lat, lon, arcgis_query(url, near(lat, lon, LEASE_FIELDS, radius, "FID")), today)
        r.update(source=url, copy_dated=best[1])
        return r

    def seed():
        rows = nearest_list(lat, lon, arcgis_query(f"{LDWF}/12", everything("OBJECTID,Name,Acres,Designator,Designat_1")),
                            lambda a: {"name": clean(a["Name"]), "acres": rnd(a["Acres"], 0),
                                       "designated_by": clean(a["Designator"]), "designated": clean(a["Designat_1"])})
        inside = [r for r in rows if r["distance_mi"] is not None and r["distance_mi"] <= radius]
        return {"status": "found" if inside else "none_found", "within_radius": inside,
                "nearest": rows[0] if rows else None, "source": f"{LDWF}/12"}

    def cultch():
        rows = nearest_list(lat, lon, arcgis_query(f"{LDWF}/10", near(
            lat, lon, "OBJECTID,ACRES,LOCATION,YEAR,CULTCH_TYP,STATUS", radius)),
            lambda a: {"location": clean(a["LOCATION"]), "year": clean(a["YEAR"]), "acres": a["ACRES"] or None,
                       "material": clean(a["CULTCH_TYP"]), "state": clean(a["STATUS"]), "geometry": "polygon"})
        rows += nearest_list(lat, lon, arcgis_query(f"{LDWF}/5", near(
            lat, lon, "OBJECTID,LOCATION,YEAR,CULTCH_TYP", radius)),
            lambda a: {"location": clean(a["LOCATION"]), "year": clean(a["YEAR"]), "acres": None,
                       "material": clean(a["CULTCH_TYP"]), "state": None, "geometry": "waypoint"})
        return {"status": "found" if rows else "none_found", "rows": rows, "source": f"{LDWF}/10 and /5"}

    def aoc():
        rows = nearest_list(lat, lon, arcgis_query(f"{LDWF}/6", near(
            lat, lon, "OBJECTID,PERMIT_NUM,LEASE_NUMB,LOCATION,PARISH,AOC_ACRES,EXPIRES,GEAR_CNT", radius)),
            lambda a: {"permit": clean(a["PERMIT_NUM"]), "lease": clean(a["LEASE_NUMB"]), "location": clean(a["LOCATION"]),
                       "parish": clean(a["PARISH"]), "acres": a["AOC_ACRES"], "expires": esri_date(a["EXPIRES"]),
                       "gear_count": a["GEAR_CNT"]})
        return {"status": "found" if rows else "none_found", "rows": rows, "source": f"{LDWF}/6"}

    parts = {"leases_ldwf": part(ldwf), "leases_ldh_copy": part(ldh), "public_seed_grounds": part(seed),
             "cultch_plants": part(cultch), "aoc_permits": part(aoc)}
    parts["radius_mi"] = radius
    parts["status"] = roll_up(parts)
    return parts


def roll_up(parts):
    st = [v["status"] for v in parts.values() if isinstance(v, dict) and "status" in v]
    return "source_failed" if "source_failed" in st else "found" if "found" in st else "none_found"


# --- shellfish ---

def season_window(title):
    """(start, end) dates from an LDH experience title such as "November February 2027";
    the year is the closing month's. None when the title isn't a season."""
    months = [MONTHS[m.lower()] for m in TITLE_MONTH.findall(title)]
    year = re.search(r"\b(20\d\d)\b", title)
    if len(months) != 2 or not year:
        return None
    first, last, y = months[0], months[1], int(year.group(1))
    start = datetime.date(y - 1 if first > last else y, first, 1)
    nxt = datetime.date(y + (last == 12), last % 12 + 1, 1)
    return start, nxt - datetime.timedelta(days=1)


def pick_season(results, today):
    """The newest experience whose title's window covers today. LDH posts the next
    season's map before it starts, so newest alone is wrong."""
    live = []
    for r in results:
        w = season_window(r.get("title", ""))
        if w and w[0] <= today <= w[1]:
            live.append((r.get("modified", 0), r))
    return max(live, key=lambda x: x[0])[1] if live else None


def visible_layers(layers, parent_visible=True):
    """Feature-layer (title, url) pairs a web map draws by default. ArcGIS omits
    "visibility" when a layer is on."""
    out = []
    for l in layers or []:
        on = parent_visible and l.get("visibility", True) is not False
        if l.get("url") and on:
            out.append((l.get("title", ""), l["url"]))
        out += visible_layers(l.get("layers"), on)
    return out


def web_map_layers(item):
    body = get_json(f"{AGOL}/content/items/{item}/data", {"f": "json"})
    if "operationalLayers" not in body:
        raise SourceError(f"web map {item}: {body.get('error', 'no operationalLayers')}")
    return visible_layers(body["operationalLayers"])


def shellfish_check(lat, lon, today, webmap=None):
    def area():
        rows = arcgis_query(f"{LDWF}/9", near(lat, lon, "OBJECTID,HAG_ID", 0.01))
        ids = sorted({f["attributes"]["HAG_ID"] for f in rows if distance_mi(lat, lon, f.get("geometry")) == 0})
        return {"status": "found" if ids else "none_found", "harvest_area": ids, "source": f"{LDWF}/9"}

    def season():
        title, item = None, webmap
        if not item:
            res = get_json(f"{AGOL}/search", {"q": f'orgid:{LDH_ORG} AND type:"Web Experience"', "f": "json", "num": 100,
                                              "sortField": "modified", "sortOrder": "desc"})
            if "results" not in res:
                raise SourceError(f"AGOL search: {res.get('error', 'no results key')}")
            exp = pick_season(res["results"], today)
            if not exp:
                raise SourceError("no LDH experience title covers today; titles seen: "
                                  + "; ".join(r["title"] for r in res["results"][:8])
                                  + ". Open ldh.la.gov's molluscan shellfish page in a browser and pass --shellfish-webmap")
            title = exp["title"]
            data = get_json(f"{AGOL}/content/items/{exp['id']}/data", {"f": "json"})
            maps = [d.get("itemId") for d in (data.get("dataSources") or {}).values() if d.get("type") == "WEB_MAP"]
            if len(maps) != 1:
                raise SourceError(f"experience {exp['id']} ({title}) lists {len(maps)} web maps, expected 1")
            item = maps[0]
        prohibited = line = line_url = None
        for name, url in web_map_layers(item):
            if not url.startswith(LDH) or re.match(r"(?i)OysterLease", name):
                continue
            kind = layer_meta(url).get("geometryType")
            if kind == "esriGeometryPolygon" and name.lower().startswith("prohib"):
                prohibited = (url, arcgis_query(url, everything("FID")))
            elif kind == "esriGeometryPolyline":
                line_url, line = url, arcgis_query(url, everything("FID"))
        if not prohibited or not prohibited[1]:
            raise SourceError(f"web map {item}: no Prohibited polygon layer with features")
        d = [x for x in (distance_mi(lat, lon, f.get("geometry")) for f in prohibited[1]) if x is not None]
        ld = [x for x in (distance_mi(lat, lon, f.get("geometry")) for f in line or []) if x is not None]
        inside = min(d) == 0
        return {"status": "found", "prohibited_here": inside, "nearest_prohibited_mi": rnd(min(d)),
                "season_line_mi": rnd(min(ld)) if ld else None, "season_title": title, "web_map": item,
                "source": prohibited[0], "line_source": line_url}

    parts = {"harvest_area": part(area), "season_map": part(season)}
    parts["status"] = "source_failed" if "source_failed" in (p["status"] for p in parts.values()) else "found"
    parts["open_or_closed"] = "not determined: LDH publishes the season boundary as a line, not as open and closed areas"
    return parts


# --- advisories ---

ADV_FIELDS = {"waterbody": ("Waterbody_", "Waterbody_Name_1"), "index": ("GIS_Map_In", "GIS_Map_Index_1"),
              "pollutants": ("Causative_", "Causative_Pollutants"), "dates": ("Date_Estab", "Date_Established_1"),
              "type": ("Advisory_T", "Advisory_Type_1"), "subsegments": ("Subsegment", "Subsegments_1"),
              "recommendation": ("AdvisoryRec", "Advisory_Recommendations"), "fish": ("Fish_Affected",),
              "category": ("Icon_Category",), "parishes": ("Parishes",)}


def adv_row(a):
    row = {k: next((clean(a[n]) for n in names if n in a), None) for k, names in ADV_FIELDS.items()}
    row["edited"] = esri_date(a.get("EditDate"))
    return row


def merge_advisories(lat, lon, polys, points, radius):
    """Polygons give location; points carry the fish named and the fuller text. They share
    a map index, except that one large polygon (the Gulf) has several point icons."""
    by_index = collections.OrderedDict()
    for f in polys:
        r = adv_row(f["attributes"])
        r.update(distance_mi=rnd(distance_mi(lat, lon, f.get("geometry"))), mapped_as="polygon")
        by_index[r["index"]] = r
    for f in points:
        r = adv_row(f["attributes"])
        old = by_index.get(r["index"])
        if old:
            for k in ("fish", "category", "recommendation", "type", "dates"):
                old[k] = r[k] or old[k]
            continue
        r.update(distance_mi=rnd(distance_mi(lat, lon, f.get("geometry"))), mapped_as="point only")
        by_index[r["index"]] = r
    rows = sorted(by_index.values(), key=lambda r: (r["distance_mi"] is None, r["distance_mi"]))
    drawn = {r["waterbody"] for r in rows if r["mapped_as"] == "polygon"}
    return {"here": [r for r in rows if r["mapped_as"] == "polygon" and r["distance_mi"] is not None
                     and r["distance_mi"] <= radius],
            "no_polygon": [r for r in rows if r["mapped_as"] == "point only" and r["waterbody"] not in drawn],
            "total": len(rows)}


def advisories_check(lat, lon, radius):
    try:
        polys, points, used = [], [], []
        for _, url in web_map_layers(ADVISORY_MAP):
            meta = layer_meta(url)
            have = {f["name"] for f in meta.get("fields", [])}
            want = [n for names in ADV_FIELDS.values() for n in names if n in have] + (["EditDate"] if "EditDate" in have else [])
            feats = arcgis_query(url, everything(",".join(want)))
            used.append(url)
            if meta.get("geometryType") == "esriGeometryPolygon":
                polys += feats
            else:
                points += feats
        if not polys:
            raise SourceError(f"web map {ADVISORY_MAP}: no visible advisory polygon layer with features")
    except SourceError as e:
        return {"status": "source_failed", "error": str(e)}
    m = merge_advisories(lat, lon, polys, points, radius)
    return dict(m, status="found" if m["here"] else "none_found", radius_mi=radius, sources=used, web_map=ADVISORY_MAP)


# --- AIS ---

def ais_value(body):
    """(kind, value) from an identify response. NoData means no AIS transit recorded in
    that cell, which is not the same as no boats."""
    if "error" in body:
        raise SourceError(f"AIS: {body['error']}")
    if "results" not in body:
        raise SourceError("AIS: no results key in response")
    for r in body["results"]:
        for k, v in r.get("attributes", {}).items():
            if not k.endswith("Pixel Value"):
                continue
            if str(v).lower() in ("nodata", "null", ""):
                return ("nodata", None)
            n = int(float(v))
            return ("count", n) if k.startswith("Classify") else ("class", AIS_CLASSES.get(n, f"class {n}"))
    return ("nodata", None)


def ais_at(year, lat, lon):
    d = 0.05
    return ais_value(get_json(AIS.format(year=year) + "/identify", {
        "geometry": f"{lon},{lat}", "geometryType": "esriGeometryPoint", "sr": 4326, "layers": "all", "tolerance": 1,
        "mapExtent": f"{lon - d},{lat - d},{lon + d},{lat + d}", "imageDisplay": "400,400,96",
        "returnGeometry": "false", "f": "json"}))


def ring(lat, lon, miles):
    out = []
    for k in range(8):
        t = math.radians(45 * k)
        out.append((lat + miles * math.cos(t) / 69.0,
                    lon + miles * math.sin(t) / (69.172 * math.cos(math.radians(lat)))))
    return out


def ais_check(lat, lon, year, offset_mi, compare):
    try:
        point = ais_at(year, lat, lon)
        around = [ais_at(year, a, b) for a, b in ring(lat, lon, offset_mi)]
        comp = [{"name": n, "lat": a, "lon": b, "reading": list(ais_at(year, a, b))} for a, b, n in compare]
    except SourceError as e:
        return {"status": "source_failed", "error": str(e)}
    counts = [v for k, v in around + [point] if k == "count"]
    any_data = any(k != "nodata" for k, _ in around + [point])
    return {"status": "found" if any_data else "none_found", "year": year, "at_point": list(point),
            "around_mi": offset_mi, "around": [list(x) for x in around],
            "highest_count": max(counts) if counts else None, "compare": comp, "source": AIS.format(year=year)}


# --- landings ---

def summarize_landings(rows):
    """Sum only published dollars. Null pounds or dollars are confidential or unreported, not zero, and
    EXCEPTIONS rows come from a different source than trip tickets, so they're split out."""
    com = [r for r in rows if r.get("collection") == "Commercial"]
    pub = [r for r in com if r.get("dollars") is not None]
    by_source = collections.Counter()
    for r in pub:
        by_source[r.get("source") or "?"] += r["dollars"]
    top = sorted(pub, key=lambda r: -r["dollars"])[:10]
    return {"rows": len(com), "rows_without_dollars": len(com) - len(pub),
            "dollars_by_source": {k: round(v) for k, v in by_source.items()},
            "top": [{"species": clean(r.get("ts_afs_name")), "pounds": rnd(r.get("pounds"), 0),
                     "dollars": rnd(r["dollars"], 0), "source": r.get("source")} for r in top]}


def landings_check(years):
    out = {"scope": "statewide, every Louisiana commercial landing including inland species such as crawfish; "
                    "no parish, port or waterbody breakdown", "source": FOSS, "years": {}}
    for y in years:
        try:
            rows, off = [], 0
            while True:
                body = get_json(FOSS, {"q": json.dumps({"state_name": "LOUISIANA", "year": y, "collection": "Commercial"}),
                                       "limit": 500, "offset": off}, tries=4)
                if "items" not in body:
                    raise SourceError(f"FOSS {y}: no items key")
                rows += body["items"]
                if not body.get("hasMore"):
                    break
                off += 500
            out["years"][y] = dict(summarize_landings(rows), status="found" if rows else "none_found")
        except SourceError as e:
            out["years"][y] = {"status": "source_failed", "error": str(e)}
    out["status"] = roll_up(out["years"])
    return out


# --- output ---

def failed(r):
    if r.get("status") == "source_failed":
        print(f"  SOURCE FAILED, not checked ({r['error']})")
        return True
    if r.get("status") == "out_of_coverage":
        print(f"  OUT OF COVERAGE, not checked: {r['detail']}")
        return True
    return False


def print_leases(label, r, top):
    print(f"{label}:")
    if failed(r):
        return
    if not r["leases"]:
        print("  none")
        return
    print(f"  {r['leases']} leases held by {r['distinct_lessees']} distinct lessees; {r['whole_lease_acres']:,.1f} acres "
          f"(whole leases, not the part inside the radius); nearest {r['nearest_mi']} mi")
    if r["expired_but_still_shown"]:
        print(f"  {r['expired_but_still_shown']} of them show an expiration date already past: this copy isn't current")
    for x in r["rows"][:top]:
        print(f"    lease {x['lease']} | {x['acres']} ac | {x['location']} | {x['parish']} | expires {x['expires']}"
              f"{' (PAST)' if x['expired'] else ''} | {x['distance_mi']} mi")
    if len(r["rows"]) > top:
        print(f"    … {len(r['rows']) - top} more (--json lists all)")


def print_oysters(r, top):
    print(f"\n== OYSTERS (within {r['radius_mi']:g} mi)" if "radius_mi" in r else "\n== OYSTERS")
    # A result with its parts carries a rolled-up status but no error of its own: each failed part
    # reports itself below. Only a check that failed before any part ran is reported here.
    if "leases_ldwf" not in r:
        failed(r)
        return
    print_leases("Leases, LDWF layer", r["leases_ldwf"], top)
    ldh = r["leases_ldh_copy"]
    print_leases(f"Leases, LDH copy dated {ldh.get('copy_dated', '?')}", ldh, top)
    s = r["public_seed_grounds"]
    print("Public seed grounds and reservations:")
    if not failed(s):
        for x in s["within_radius"]:
            print(f"  {x['name']} | {x['acres']:,.0f} ac | {x['designated_by']} {x['designated'] or ''} | {x['distance_mi']} mi")
        if not s["within_radius"] and s["nearest"]:
            print(f"  none within the radius; nearest is {s['nearest']['name']}, {s['nearest']['distance_mi']} mi")
    c = r["cultch_plants"]
    print("Cultch plants (state reef-building):")
    if not failed(c):
        groups = collections.OrderedDict()
        for x in c["rows"]:
            g = groups.setdefault((x["location"] or "unnamed", x["year"] or "no year", x["geometry"]), [])
            g.append(x)
        for (loc, year, kind), g in groups.items():
            print(f"  {loc} | {year} | {len(g)} {kind}{'s' if len(g) > 1 else ''} | nearest {g[0]['distance_mi']} mi")
        if not c["rows"]:
            print("  none")
    a = r["aoc_permits"]
    print("Alternative oyster culture permits (cages, bags):")
    if not failed(a):
        for x in a["rows"]:
            print(f"  {x['permit']} | {x['location']} | {x['parish']} | {x['acres']} ac | {x['gear_count']} gear | "
                  f"expires {x['expires']} | {x['distance_mi']} mi")
        if not a["rows"]:
            print("  none")


def print_shellfish(r):
    print("\n== SHELLFISH HARVEST AREA (LDH)")
    if "harvest_area" not in r:
        failed(r)
        return
    h, s = r["harvest_area"], r["season_map"]
    if not failed(h):
        print("  Harvest area: " + (", ".join(map(str, h["harvest_area"])) or
              "none at the point, so the classification below describes other water; move the point into the receiving bay"))
    if not failed(s):
        print(f"  Season map used: {s['season_title'] or '(given on the command line)'} (web map {s['web_map']})")
        if s["prohibited_here"]:
            print("  PROHIBITED here: inside a Prohibited polygon")
        else:
            print(f"  Not inside a Prohibited polygon; nearest is {s['nearest_prohibited_mi']} mi")
        print(f"  Distance to the season's open/closed line: {s['season_line_mi']} mi")
    print(f"  Open or closed: {r['open_or_closed']}. Read the map or call LDH.")


def print_advisories(r):
    print("\n== FISH AND SWIMMING ADVISORIES (LDEQ/LDH map)")
    if failed(r):
        return
    print(f"  {r['total']} map records statewide. Waterbodies drawn within {r['radius_mi']:g} mi: {len(r['here'])}")
    for x in r["here"]:
        print(f"  - {x['waterbody']} | {x['distance_mi']} mi | {x['pollutants']} | {x['dates']}")
        print(f"      {x['type']} | fish: {x['fish']} | subsegments: {x['subsegments']}")
        print(f"      {x['recommendation']}")
    if r["no_polygon"]:
        print("  Mapped as a point only, so distance means nothing; read whether they apply: "
              + "; ".join(sorted({x["waterbody"] for x in r["no_polygon"]})))


def fmt_ais(v):
    return {"nodata": "NoData", "count": f"{v[1]:,} transits" if v[0] == "count" else "", "class": f"{v[1]} (class)"}[v[0]]


def print_ais(r):
    print("\n== VESSEL TRANSITS (NOAA AIS)")
    if failed(r):
        return
    print(f"  {r['year']}, the point's grid cell: {fmt_ais(r['at_point'])}")
    print(f"  Eight cells {r['around_mi']:g} mi out: " + ", ".join(fmt_ais(v) for v in r["around"]))
    for c in r["compare"]:
        print(f"  Compare {c['name']} ({c['lat']}, {c['lon']}): {fmt_ais(c['reading'])}")
    print("  Counts are all vessel types. NoData isn't zero boats: most small fishing boats carry no AIS.")


def print_landings(r):
    print(f"\n== LANDINGS (NOAA FOSS)\n  Scope: {r['scope']}")
    for y, v in r["years"].items():
        print(f"  {y}:")
        if failed(v):
            continue
        if not v["rows"]:
            print("    no rows")
            continue
        print("    published dollars by source: " + "; ".join(f"{k} ${n:,}" for k, n in v["dollars_by_source"].items())
              + f"; {v['rows_without_dollars']} of {v['rows']} rows have no published dollars (confidential or unreported, not zero)")
        for t in v["top"]:
            lb = "pounds not published" if t["pounds"] is None else f"{t['pounds']:,.0f} lb"
            print(f"      {t['species']} | {lb} | ${t['dollars']:,.0f} | {t['source']}")


def parse_compare(s):
    try:
        lat, lon, *name = s.split(",", 2)
        return float(lat), float(lon), (name[0] if name else "comparison point")
    except ValueError:
        raise argparse.ArgumentTypeError("use LAT,LON,NAME")


def parse_years(s):
    m = re.fullmatch(r"(\d{4})(?:-(\d{4}))?", s)
    if not m:
        raise argparse.ArgumentTypeError("use YYYY or YYYY-YYYY")
    a, b = int(m.group(1)), int(m.group(2) or m.group(1))
    return list(range(min(a, b), max(a, b) + 1))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lat", type=float)
    ap.add_argument("--lon", type=float)
    ap.add_argument("--radius-mi", type=float, default=3)
    ap.add_argument("--only", help="comma-separated: " + ",".join(CHECKS))
    ap.add_argument("--ais-year", type=int, default=2025)
    ap.add_argument("--ais-offset-mi", type=float, default=0.25)
    ap.add_argument("--ais-compare", type=parse_compare, action="append", default=[])
    ap.add_argument("--shellfish-webmap")
    ap.add_argument("--landings", type=parse_years, metavar="YYYY[-YYYY]")
    ap.add_argument("--top", type=int, default=10, help="lease rows to print")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    has_point = a.lat is not None and a.lon is not None
    if not has_point and not a.landings:
        ap.error("give --lat and --lon, or --landings")
    only = tuple(a.only.split(",")) if a.only else CHECKS
    bad = set(only) - set(CHECKS)
    if bad:
        ap.error(f"unknown check: {', '.join(sorted(bad))}")

    today = datetime.date.today()
    result = {"query": {"lat": a.lat, "lon": a.lon}, "retrieved": today.isoformat()}
    if has_point:
        s, n, w, e = LA_BOX
        covered = s <= a.lat <= n and w <= a.lon <= e
        outside = {"status": "out_of_coverage", "detail": "the point is outside Louisiana and its offshore waters"}
        run = {"oysters": lambda: oysters_check(a.lat, a.lon, a.radius_mi, today.isoformat()),
               "shellfish": lambda: shellfish_check(a.lat, a.lon, today, a.shellfish_webmap),
               "advisories": lambda: advisories_check(a.lat, a.lon, a.radius_mi),
               "ais": lambda: ais_check(a.lat, a.lon, a.ais_year, a.ais_offset_mi, a.ais_compare)}
        for c in CHECKS:
            if c in only:
                result[c] = run[c]() if covered else outside
    if a.landings:
        result["landings"] = landings_check(a.landings)

    if a.json:
        json.dump(result, sys.stdout, indent=2)
        print()
    else:
        if has_point:
            print(f"Fisheries at {a.lat}, {a.lon} (retrieved {result['retrieved']})")
        for c, fn in (("oysters", lambda r: print_oysters(r, a.top)), ("shellfish", print_shellfish),
                      ("advisories", print_advisories), ("ais", print_ais), ("landings", print_landings)):
            if c in result:
                fn(result[c])
    st = [result[c]["status"] for c in CHECKS + ("landings",) if c in result]
    sys.exit(2 if "source_failed" in st else 4 if "out_of_coverage" in st else 0)


if __name__ == "__main__":
    main()
