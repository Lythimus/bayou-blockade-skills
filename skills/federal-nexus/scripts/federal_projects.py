#!/usr/bin/env python3
"""Statewide directory of federal works and federally funded projects in Louisiana.

Built from directories that agencies already publish (sources.csv lists each one, its
endpoint, cadence and status) instead of a hand-kept list. Each cached row carries the
time it was fetched and a link back to its source, so every answer says how old it is.

  federal_projects.py refresh <source|all> [--yes]
  federal_projects.py near <lat> <lon> [--radius-mi 3] [--all] [--source S ...] [--format table|csv|json]
  federal_projects.py in-parish "<parish>" [--all] [--source S ...] [--no-awards] [--format ...]
  federal_projects.py stale [--today YYYY-MM-DD]
  federal_projects.py --print-header

Sources with geometry (nld, cims_cpra, ncf) answer `near`. FEMA HMA and USAspending
carry no coordinates, so they answer only `in-parish`; `near` never gives them a distance.

The cache lives outside the plugin (the installed plugin is a versioned copy):
~/.cache/bayou/federal-nexus, or $FEDERAL_NEXUS_CACHE. A full refresh downloads about 8 MB
and writes about 12 MB; each levee route fetched by `near` adds up to 1 MB.

Exit status: 0 rows printed (for `near` that includes a negative, where every row has
within_radius = no), 2 bad arguments or a download over the size guard without --yes, 3 no
rows at all (empty cache, or no parish rows), 5 a source could not be read.
Stdlib only.
"""
import argparse
import csv
import datetime
import io
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCES_CSV = os.path.join(HERE, "..", "sources.csv")
UA = "bayou-federal-nexus/1.0 (public-interest research)"
SIZE_GUARD = 25 * 1024 * 1024
# Rows whose sponsor field names one of these count as federal (federal_flag = yes) in CIMS.
# The rule is a text match on CPRA's own Federal_Sponsor field; no program is mapped to an
# agency here, so RESTORE, NRDA, GOMESA and NFWF rows with sponsor "N/A" stay unflagged.
FEDERAL_AGENCIES = {"USACE", "USFWS", "NRCS", "NMFS", "EPA", "HUD", "FEMA", "USGS", "BOEM",
                    "FHA", "NOAA", "FHWA", "DOT", "DOE", "USDA"}
LA_ENVELOPE = "-94.05,28.85,-88.75,33.02"
NLD_API = "https://levees.sec.usace.army.mil/api-local/"
CIMS_LAYER = ("http://cimsgeo3.coastal.louisiana.gov/arcgis/rest/services/prot_rest/"
              "CPRA_Projects/MapServer/0")
NCF_LAYER = ("https://services7.arcgis.com/n1YM8pTrFmm7L4hs/arcgis/rest/services/"
             "National_Channel_Framework/FeatureServer/1")
TIGER_COUNTIES = ("https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/"
                  "State_County/MapServer/1")
HMA_API = "https://www.fema.gov/api/open/v2/HmaSubapplications"
USAS_API = "https://api.usaspending.gov/api/v2/search/spending_by_award/"
# Titles checked against USAspending's assistance-listing autocomplete on 2026-12-08.
USAS_LISTINGS = {
    "97.039": "Hazard Mitigation Grant",
    "97.047": "BRIC: Building Resilient Infrastructure and Communities",
    "97.029": "Flood Mitigation Assistance",
    "97.036": "Disaster Grants - Public Assistance",
    "14.228": "CDBG State's program (includes CDBG-DR and CDBG-MIT)",
    "14.218": "CDBG Entitlement Grants",
    "20.205": "Highway Planning and Construction",
    "20.106": "Airport Improvement Program",
    "20.933": "National Infrastructure Investments",
    "20.823": "Port Infrastructure Development Program",
    "66.458": "Clean Water State Revolving Fund",
    "66.468": "Drinking Water State Revolving Fund",
    "15.435": "GoMESA",
    "15.614": "Coastal Wetlands Planning, Protection and Restoration",
    "15.668": "Coastal Impact Assistance",
    "87.051": "RESTORE Council Comprehensive Plan Component",
    "87.052": "RESTORE Council Oil Spill Impact Program",
    "81.254": "Grid Infrastructure Deployment and Resilience",
}

INDEX_FIELDS = ["source", "id", "name", "agency_or_sponsor", "program", "authorization", "status",
                "parish", "federal_flag", "lat", "lon", "bbox", "length_mi", "area_acres", "amount",
                "geometry_basis", "fetched_at", "source_url", "extra"]
OUT_FIELDS = ["source", "id", "name", "agency_or_sponsor", "program", "authorization", "status",
              "parish", "federal_flag", "area_acres", "length_mi", "amount", "distance_m",
              "distance_mi", "within_radius",
              "geometry_basis", "fetched_at", "age_days", "source_url"]
GEOM_SOURCES = ("nld", "cims_cpra", "ncf")
PARISH_ONLY_SOURCES = ("openfema_hma", "usaspending", "usaspending_sub")


def log(*a):
    print(*a, file=sys.stderr)


def cache_dir():
    return os.environ.get("FEDERAL_NEXUS_CACHE") or os.path.expanduser("~/.cache/bayou/federal-nexus")


def index_path(source, ext="csv"):
    return os.path.join(cache_dir(), "index", f"{source}.{ext}")


def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


# ---------------------------------------------------------------- http

class SourceError(Exception):
    pass


def http(url, body=None, headers=None, tries=3, allow_big=False):
    hdrs = {"User-Agent": UA, "Accept": "application/json"}
    hdrs.update(headers or {})
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        hdrs["Content-Type"] = "application/json"
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, data=data, headers=hdrs)
            with urllib.request.urlopen(req, timeout=120) as r:
                size = int(r.headers.get("Content-Length") or 0)
                if size > SIZE_GUARD and not allow_big:
                    raise SizeGuard(url, size)
                return r.read()
        except SizeGuard:
            raise
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code} from {url}"
            if e.code < 500:
                break
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            last = f"{e} from {url}"
        time.sleep(2 * (i + 1))
    raise SourceError(last)


class SizeGuard(Exception):
    def __init__(self, url, size):
        super().__init__(f"{url} is {size / 1048576:.0f} MB, over the {SIZE_GUARD // 1048576} MB guard; "
                         "rerun with --yes")


def get_json(url, params=None, **kw):
    if params:
        url = url + ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    raw = http(url, **kw)
    try:
        return json.loads(raw)
    except ValueError:
        raise SourceError(f"not JSON from {url}: {raw[:120]!r}")


def arcgis_query(layer, params, page_size=1000):
    """All features from an ArcGIS layer query, following exceededTransferLimit paging."""
    out, offset = [], 0
    while True:
        p = dict(params, f="json", resultOffset=offset, resultRecordCount=page_size)
        d = get_json(layer + "/query", p)
        if "error" in d:
            raise SourceError(f"{layer}: {d['error']}")
        feats = d.get("features", [])
        out.extend(feats)
        if not d.get("exceededTransferLimit") or not feats:
            return out
        offset += len(feats)


# ---------------------------------------------------------------- geometry

def norm_parish(s):
    s = (s or "").lower().replace("parish", "").replace("saint ", "st ").replace("st.", "st ")
    return re.sub(r"[^a-z]+", " ", s).strip()


def parish_list(text):
    return [p.strip() for p in re.split(r"[;,]", text or "") if p.strip()]


def bbox_of(parts):
    xs = [p[0] for part in parts for p in part]
    ys = [p[1] for part in parts for p in part]
    return [min(xs), min(ys), max(xs), max(ys)] if xs else None


def bbox_overlap(a, b):
    return a and b and a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def point_in_ring(x, y, ring):
    inside = False
    n = len(ring)
    for i in range(n):
        x1, y1 = ring[i][:2]
        x2, y2 = ring[(i + 1) % n][:2]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def point_in_polygon(x, y, rings):
    # Even-odd over all rings handles holes and multipart polygons as ArcGIS writes them.
    return sum(point_in_ring(x, y, r) for r in rings) % 2 == 1


class Local:
    """Equirectangular metres around a point; accurate to well under 1% within 100 km."""

    def __init__(self, lat, lon):
        self.lat0, self.lon0 = lat, lon
        self.kx = 111320.0 * math.cos(math.radians(lat))
        self.ky = 110540.0

    def xy(self, lon, lat):
        return ((lon - self.lon0) * self.kx, (lat - self.lat0) * self.ky)


def seg_dist(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    if dx == dy == 0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - ax - t * dx, py - ay - t * dy)


def distance_m(lat, lon, kind, parts):
    """Metres from the point to a geometry; 0 inside a polygon."""
    if kind == "polygon" and point_in_polygon(lon, lat, parts):
        return 0.0
    loc = Local(lat, lon)
    best = math.inf
    for part in parts:
        pts = [loc.xy(p[0], p[1]) for p in part]
        if len(pts) == 1:
            best = min(best, math.hypot(*pts[0]))
            continue
        closed = kind == "polygon"
        rng = range(len(pts)) if closed else range(len(pts) - 1)
        for i in rng:
            a, b = pts[i], pts[(i + 1) % len(pts)]
            best = min(best, seg_dist(0.0, 0.0, a[0], a[1], b[0], b[1]))
    return best


def area_acres(parts):
    """Net area of polygon rings; ArcGIS winds outer rings and holes oppositely, so signs cancel."""
    total = 0.0
    for ring in parts:
        if len(ring) < 3:
            continue
        loc = Local(ring[0][1], ring[0][0])
        pts = [loc.xy(p[0], p[1]) for p in ring]
        total += sum(pts[i][0] * pts[i - 1][1] - pts[i - 1][0] * pts[i][1] for i in range(len(pts))) / 2
    return abs(total) / 4046.8564224


def is_coastwide(row):
    # CPRA tags program-wide footprints (monitoring, research grants, matching programs) with
    # Basin "Coastwide"; their polygons cover the whole coastal zone and say nothing about a site.
    if row.get("source") != "cims_cpra":
        return False
    try:
        return (json.loads(row.get("extra") or "{}").get("Basin") or "") == "Coastwide"
    except ValueError:
        return False


def merc_to_lonlat(x, y):
    lon = x / 6378137.0 * 180.0 / math.pi
    lat = math.degrees(2 * math.atan(math.exp(y / 6378137.0)) - math.pi / 2)
    return lon, lat


def topojson_lines(topo):
    """Arcs of a TopoJSON object as lists of [x, y], undoing quantization when present."""
    tr = topo.get("transform")
    arcs = []
    for arc in topo.get("arcs", []):
        if tr:
            (sx, sy), (tx, ty) = tr["scale"], tr["translate"]
            x = y = 0
            pts = []
            for p in arc:
                x += p[0]
                y += p[1]
                pts.append([x * sx + tx, y * sy + ty])
            arcs.append(pts)
        else:
            arcs.append([[p[0], p[1]] for p in arc])
    return arcs


def thin(points, min_m=25.0):
    """Drop vertices closer than min_m to the last kept one; keeps both ends."""
    if len(points) < 3:
        return points
    loc = Local(points[0][1], points[0][0])
    kept = [points[0]]
    lx, ly = loc.xy(*points[0])
    for p in points[1:-1]:
        x, y = loc.xy(*p)
        if math.hypot(x - lx, y - ly) >= min_m:
            kept.append(p)
            lx, ly = x, y
    kept.append(points[-1])
    return kept


def nld_route_parts(payload):
    geom = payload.get("geometry", payload)
    parts = []
    for arc in topojson_lines(geom):
        lonlat = [list(merc_to_lonlat(x, y)) for x, y in arc] if arc and abs(arc[0][0]) > 360 else arc
        parts.append([[round(a, 6), round(b, 6)] for a, b in thin(lonlat)])
    return parts


# ---------------------------------------------------------------- parishes

def load_parishes():
    path = index_path("parishes", "geom.json")
    if not os.path.exists(path):
        refresh("parishes")
    with open(path) as f:
        return json.load(f)


def parishes_touching(parts, kind, parishes):
    """Names of parishes a geometry falls in: any vertex inside, or a parish vertex inside it."""
    bb = bbox_of(parts)
    hits = []
    for geoid, p in parishes.items():
        if not bbox_overlap(bb, p["bbox"]):
            continue
        rings = p["rings"]
        found = any(point_in_polygon(pt[0], pt[1], rings) for part in parts for pt in part[::3] or part)
        if not found and kind == "polygon":
            found = any(point_in_polygon(pt[0], pt[1], parts) for r in rings for pt in r[::5])
        if not found:
            found = any(point_in_polygon(pt[0], pt[1], rings) for part in parts for pt in part)
        if found:
            hits.append(p["name"])
    return sorted(hits)


def parish_of_point(lat, lon, parishes):
    for p in parishes.values():
        if p["bbox"][0] <= lon <= p["bbox"][2] and p["bbox"][1] <= lat <= p["bbox"][3] \
                and point_in_polygon(lon, lat, p["rings"]):
            return p
    return None


def find_parish(name, parishes):
    want = norm_parish(name)
    for geoid, p in parishes.items():
        if norm_parish(p["name"]) == want:
            return geoid, p
    return None, None


# ---------------------------------------------------------------- refreshers

def write_index(source, rows, geoms=None, endpoint=""):
    os.makedirs(os.path.dirname(index_path(source)), exist_ok=True)
    with open(index_path(source), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=INDEX_FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in INDEX_FIELDS})
    if geoms is not None:
        with open(index_path(source, "geom.json"), "w") as f:
            json.dump(geoms, f, separators=(",", ":"))
    meta = {"source": source, "fetched_at": rows[0]["fetched_at"] if rows else now_iso(),
            "rows": len(rows), "endpoint": endpoint}
    with open(index_path(source, "meta.json"), "w") as f:
        json.dump(meta, f, indent=1)
    return meta


def esri_parts(geom):
    if not geom:
        return None, []
    if "rings" in geom:
        return "polygon", geom["rings"]
    if "paths" in geom:
        return "line", geom["paths"]
    if "x" in geom:
        return "point", [[[geom["x"], geom["y"]]]]
    return None, []


def refresh_parishes(fetched):
    feats = arcgis_query(TIGER_COUNTIES, {"where": "STATE='22'", "outFields": "NAME,GEOID",
                                          "outSR": 4326, "maxAllowableOffset": 0.002,
                                          "geometryPrecision": 5})
    if len(feats) != 64:
        raise SourceError(f"TIGERweb returned {len(feats)} Louisiana parishes, expected 64")
    geoms, rows = {}, []
    for f in feats:
        a = f["attributes"]
        rings = f["geometry"]["rings"]
        geoms[a["GEOID"]] = {"name": a["NAME"], "bbox": bbox_of(rings), "rings": rings}
        rows.append({"source": "parishes", "id": a["GEOID"], "name": a["NAME"],
                     "agency_or_sponsor": "Census Bureau", "geometry_basis": "polygon",
                     "fetched_at": fetched, "bbox": json.dumps(bbox_of(rings)),
                     "source_url": f"{TIGER_COUNTIES}/query?where=GEOID%3D%27{a['GEOID']}%27"})
    return rows, geoms, TIGER_COUNTIES


def nld_row(r, fetched):
    lon, lat = (float(v) for v in r["coords"].split(","))
    auth = r.get("systemAuthorization") or ""
    extra = {k: r.get(k) for k in ("floodSource", "sponsorRoles", "usaceDistrict", "segmentCount",
                                   "peopleAtRisk", "structuresAtRisk", "leveedAreaSquareMiles",
                                   "primaryPurpose", "systemType", "isUsace")}
    return {"source": "nld", "id": str(r["systemId"]), "name": r.get("name", ""),
            "agency_or_sponsor": r.get("sponsors") or "", "program": r.get("primaryPurpose") or "",
            "authorization": auth, "status": r.get("ripStatus") or "",
            "parish": "; ".join(parish_list(r.get("counties"))),
            "federal_flag": "yes" if auth.startswith("USACE Federally Authorized") else "no",
            "lat": f"{lat:.6f}", "lon": f"{lon:.6f}", "length_mi": r.get("lengthInMiles") or "",
            "geometry_basis": "point", "fetched_at": fetched,
            "source_url": f"https://levees.sec.usace.army.mil/levees/{r['systemId']}",
            "extra": json.dumps(extra, separators=(",", ":"))}


def refresh_nld(fetched):
    url = NLD_API + "systems/query?in=" + urllib.parse.quote("@STATE:Louisiana", safe="@:")
    data = get_json(url)
    if not isinstance(data, list) or not data:
        raise SourceError(f"NLD systems query returned no list: {str(data)[:120]}")
    return [nld_row(r, fetched) for r in data if r.get("coords")], None, url


def cims_rows(feats, fetched, parishes):
    """One row per CPRA project; CIMS has one feature per polygon, so polygons are merged."""
    by_id = {}
    for f in feats:
        a = {k.split(".", 1)[-1]: v for k, v in f["attributes"].items()}
        pid = a.get("Project_ID") or a.get("STATE_ID")
        if not pid:
            continue
        kind, parts = esri_parts(f.get("geometry"))
        g = by_id.setdefault(pid, {"a": a, "parts": []})
        g["parts"].extend(parts)
    rows, geoms = [], {}
    for pid, g in by_id.items():
        a, parts = g["a"], g["parts"]
        sponsor = a.get("Federal_Sponsor") or ""
        bb = bbox_of(parts)
        lat = lon = ""
        if bb:
            lon, lat = f"{(bb[0] + bb[2]) / 2:.6f}", f"{(bb[1] + bb[3]) / 2:.6f}"
        extra = {k: a.get(k) for k in ("STATE_ID", "CUP_STATUS", "Basin", "PPL", "ACRES",
                                       "CPRA_Project_Type", "MP_2023_ID")}
        rows.append({"source": "cims_cpra", "id": pid, "name": a.get("Project_Name") or "",
                     "agency_or_sponsor": sponsor, "program": a.get("CPRA_Program") or "",
                     "status": a.get("CPRA_Project_Phase") or "",
                     "parish": "; ".join(parishes_touching(parts, "polygon", parishes)) if parts else "",
                     "federal_flag": "yes" if sponsor.upper() in FEDERAL_AGENCIES else "no",
                     "lat": lat, "lon": lon, "bbox": json.dumps(bb) if bb else "",
                     "area_acres": f"{area_acres(parts):.0f}" if parts else "",
                     "geometry_basis": "polygon-edge" if parts else "none", "fetched_at": fetched,
                     "source_url": "https://cims.coastal.louisiana.gov/outreach/projects/ProjectView?projID="
                                   + urllib.parse.quote(pid),
                     "extra": json.dumps(extra, separators=(",", ":"))})
        if parts:
            geoms[pid] = {"kind": "polygon", "parts": parts}
    return rows, geoms


def refresh_cims(fetched):
    # About 10 m: coarser tolerances shrank narrow polygons (the 5th-percentile area fell to
    # 64% of CIMS's own ACRES at 50 m; at 10 m it is 95%).
    feats = arcgis_query(CIMS_LAYER, {"where": "1=1", "outFields": "*", "outSR": 4326,
                                      "maxAllowableOffset": 0.0001, "geometryPrecision": 6})
    rows, geoms = cims_rows(feats, fetched, load_parishes())
    return rows, geoms, CIMS_LAYER


def ncf_rows(feats, fetched, parishes):
    rows, geoms = [], {}
    for f in feats:
        a = f["attributes"]
        cid = a.get("channelareaidpk")
        kind, parts = esri_parts(f.get("geometry"))
        if not cid or not parts:
            continue
        bb = bbox_of(parts)
        tokens = cid.split("_")
        extra = {k: a.get(k) for k in ("channelcategory", "mediaidfk", "sourceagency")}
        if a.get("dateuploaded"):
            extra["dateuploaded"] = datetime.datetime.fromtimestamp(
                a["dateuploaded"] / 1000, datetime.timezone.utc).date().isoformat()
        rows.append({"source": "ncf", "id": cid, "name": a.get("sdsfeaturename") or "",
                     "agency_or_sponsor": a.get("usacedistrictcode") or "",
                     "program": tokens[1] if len(tokens) > 2 else "",
                     "authorization": "federal navigation channel (USACE National Channel Framework)",
                     "parish": "; ".join(parishes_touching(parts, "polygon", parishes)),
                     "federal_flag": "yes",
                     "lat": f"{(bb[1] + bb[3]) / 2:.6f}", "lon": f"{(bb[0] + bb[2]) / 2:.6f}",
                     "bbox": json.dumps(bb), "area_acres": f"{area_acres(parts):.1f}",
                     "geometry_basis": "polygon-edge", "fetched_at": fetched,
                     "source_url": f"{NCF_LAYER}/query?where=channelareaidpk%3D%27{urllib.parse.quote(cid)}%27"
                                   "&outFields=*&f=html",
                     "extra": json.dumps(extra, separators=(",", ":"))})
        geoms[cid] = {"kind": "polygon", "parts": parts}
    return rows, geoms


def refresh_ncf(fetched):
    feats = arcgis_query(NCF_LAYER, {"where": "1=1", "geometry": LA_ENVELOPE,
                                     "geometryType": "esriGeometryEnvelope", "inSR": 4326,
                                     "spatialRel": "esriSpatialRelIntersects", "outSR": 4326,
                                     # About 5 m: channel areas are strips a few hundred feet
                                     # wide, and a 50 m tolerance halved their area.
                                     "maxAllowableOffset": 0.00005, "geometryPrecision": 6,
                                     "outFields": "channelareaidpk,sdsfeaturename,usacedistrictcode,"
                                                  "channelcategory,mediaidfk,sourceagency,dateuploaded"})
    rows, geoms = ncf_rows(feats, fetched, load_parishes())
    return rows, geoms, NCF_LAYER


def hma_row(r, fetched):
    title = r.get("subapplicationTitle") or " - ".join(
        x for x in (r.get("primaryActivity"), r.get("subapplicantName")) if x)
    amount = r.get("totalObligatedAmount")
    if amount is None:
        amount = r.get("federalShareAmount")
    extra = {k: r.get(k) for k in ("fiscalYear", "disasterNumber", "subapplicantName",
                                   "primaryActivity", "federalShareAmount", "subapplicationType")}
    sid = r.get("subapplicationIdentifier") or r.get("id")
    return {"source": "openfema_hma", "id": sid, "name": title, "agency_or_sponsor": "FEMA",
            "program": r.get("program") or "", "status": r.get("status") or "",
            "parish": r.get("benefitingCounties") or "", "federal_flag": "yes",
            "amount": "" if amount is None else f"{amount:.2f}", "geometry_basis": "parish-only",
            "fetched_at": fetched,
            "source_url": HMA_API + "?" + urllib.parse.urlencode(
                {"$filter": f"subapplicationIdentifier eq '{sid}'"}),
            "extra": json.dumps(extra, separators=(",", ":"))}


def refresh_hma(fetched):
    rows, skip = [], 0
    while True:
        d = get_json(HMA_API, {"$filter": "subapplicantStateAbbreviation eq 'LA'", "$top": 1000,
                               "$skip": skip, "$inlinecount": "allpages"})
        batch = d.get("HmaSubapplications", [])
        rows.extend(hma_row(r, fetched) for r in batch)
        total = d.get("metadata", {}).get("count", 0)
        skip += len(batch)
        if not batch or skip >= total:
            break
    return rows, None, HMA_API


REFRESHERS = {"parishes": refresh_parishes, "nld": refresh_nld, "cims_cpra": refresh_cims,
              "ncf": refresh_ncf, "openfema_hma": refresh_hma}


def refresh(source):
    fetched = now_iso()
    rows, geoms, endpoint = REFRESHERS[source](fetched)
    if not rows:
        raise SourceError(f"{source}: the source answered but returned no rows; cache left as it was")
    meta = write_index(source, rows, geoms, endpoint)
    log(f"refreshed {source}: {meta['rows']} rows at {meta['fetched_at']}")
    return meta


# ---------------------------------------------------------------- reading the cache

def read_sources():
    with open(SOURCES_CSV, newline="") as f:
        return {r["source"]: r for r in csv.DictReader(f)}


def cadence_months(text):
    m = re.fullmatch(r"(\d+)m", (text or "").strip())
    if m:
        return int(m.group(1))
    m = re.fullmatch(r"(\d+)y", (text or "").strip())
    return int(m.group(1)) * 12 if m else None


def add_months(d, months):
    y, m = divmod(d.month - 1 + months, 12)
    year, month = d.year + y, m + 1
    last = [31, 29 if year % 4 == 0 and (year % 100 or year % 400 == 0) else 28, 31, 30, 31, 30,
            31, 31, 30, 31, 30, 31][month - 1]
    return datetime.date(year, month, min(d.day, last))


def parse_date(s):
    return datetime.date.fromisoformat(s[:10]) if s and s[:4].isdigit() else None


def read_meta(source):
    try:
        with open(index_path(source, "meta.json")) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def stale_report(today, sources=None):
    """One row per source: when it was last verified and fetched, and what is overdue."""
    sources = sources or read_sources()
    out = []
    for name, s in sources.items():
        months = cadence_months(s["refresh_cadence"])
        verified = parse_date(s["last_verified"])
        flags = []
        verify_due = add_months(verified, months) if verified and months else None
        if verify_due and today > verify_due:
            flags.append(f"re-verify endpoint (due {verify_due})")
        meta = read_meta(name) if name in REFRESHERS else None
        fetched = parse_date(meta["fetched_at"]) if meta else None
        cache_due = add_months(fetched, months) if fetched and months else None
        if name in REFRESHERS:
            if not meta:
                flags.append("no cache: run refresh")
            elif cache_due and today > cache_due:
                flags.append(f"cache stale (due {cache_due})")
        out.append({"source": name, "status": s["status"], "cadence": s["refresh_cadence"],
                    "last_verified": s["last_verified"], "fetched_at": meta["fetched_at"] if meta else "",
                    "rows": meta["rows"] if meta else "", "age_days": (today - fetched).days if fetched else "",
                    "flags": "; ".join(flags) or "ok"})
    return out


def load_rows(source, today, auto_refresh=True):
    path = index_path(source)
    if not os.path.exists(path):
        if not auto_refresh:
            return []
        log(f"no {source} cache; fetching it now (small, under 3 MB)")
        refresh(source)
    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    meta = read_meta(source)
    months = cadence_months(read_sources().get(source, {}).get("refresh_cadence"))
    fetched = parse_date(meta["fetched_at"]) if meta else None
    if fetched and months and today > add_months(fetched, months):
        log(f"warning: {source} cache was fetched {meta['fetched_at'][:10]}, older than its "
            f"{months}-month cadence; run: federal_projects.py refresh {source}")
    return rows


def load_geoms(source):
    path = index_path(source, "geom.json")
    if not os.path.exists(path):
        return {}
    with open(path) as f:
        return json.load(f)


def nld_route(system_id):
    """Alignment of one levee system, cached; None when the NLD will not serve it."""
    path = os.path.join(cache_dir(), "routes", "nld", f"{system_id}.json")
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)["parts"]
    try:
        payload = get_json(f"{NLD_API}system/{system_id}/route")
    except SourceError as e:
        log(f"warning: NLD route for {system_id} unavailable ({e}); using its representative point")
        return None
    parts = nld_route_parts(payload)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump({"system_id": system_id, "fetched_at": now_iso(), "parts": parts}, f,
                  separators=(",", ":"))
    return parts


def age_days(row, today):
    d = parse_date(row.get("fetched_at"))
    # fetched_at is UTC and today is local, so a row fetched this evening can look a day ahead.
    return max(0, (today - d).days) if d else ""


def out_row(r, today, dist=None, radius_m=None):
    o = {k: r.get(k, "") for k in OUT_FIELDS}
    if dist is not None:
        o["distance_m"] = f"{dist:.0f}"
        o["distance_mi"] = f"{dist / 1609.344:.2f}"
        o["within_radius"] = "yes" if dist <= radius_m else "no"
    o["age_days"] = age_days(r, today)
    return o


# ---------------------------------------------------------------- commands

def near(lat, lon, radius_mi, sources, include_all, today, route_fetch=nld_route, coastwide=False):
    """Rows within the radius, nearest first, plus the nearest row of each source when none is."""
    radius_m = radius_mi * 1609.344
    hits, nearest = [], {}
    for src in sources:
        rows = load_rows(src, today)
        geoms = load_geoms(src)
        if src == "nld":
            # Nearest-possible first, so most far systems are ruled out without fetching a route.
            rows.sort(key=lambda r: distance_m(lat, lon, "point", [[[float(r["lon"]), float(r["lat"])]]])
                      - float(r.get("length_mi") or 0) * 1609.344)
        for r in rows:
            if not include_all and r.get("federal_flag") != "yes":
                continue
            if not coastwide and is_coastwide(r):
                continue
            if src == "nld":
                rep = distance_m(lat, lon, "point", [[[float(r["lon"]), float(r["lat"])]]])
                # No vertex of a levee lies farther from its representative point than the
                # levee's length (on 19 routes checked 2026-12-08 the farthest was 0.37 x length),
                # so a system whose point is beyond radius + length cannot reach the radius.
                reach = float(r.get("length_mi") or 0) * 1609.344
                if rep - reach > radius_m and rep - reach > nearest.get(src, (math.inf,))[0]:
                    d, basis = rep, "point"
                else:
                    parts = route_fetch(r["id"])
                    if parts:
                        d, basis = distance_m(lat, lon, "line", parts), "line"
                    else:
                        d, basis = rep, "point"
                r = dict(r, geometry_basis=basis)
            else:
                g = geoms.get(r["id"])
                if not g:
                    continue
                d = distance_m(lat, lon, g["kind"], g["parts"])
            if d <= radius_m:
                hits.append((d, r))
            if d < nearest.get(src, (math.inf,))[0]:
                nearest[src] = (d, r)
    hits.sort(key=lambda t: t[0])
    out = [out_row(r, today, d, radius_m) for d, r in hits]
    for src in sources:
        if src in nearest and not any(o["source"] == src for o in out):
            d, r = nearest[src]
            out.append(out_row(r, today, d, radius_m))
    return out


def _usas_body(fips, cfda, fields, sort, per_listing, subawards):
    body = {"filters": {"place_of_performance_locations": [{"country": "USA", "state": "LA",
                                                            "county": fips[-3:]}],
                        "award_type_codes": ["02", "03", "04", "05"], "program_numbers": [cfda]},
            "fields": fields, "sort": sort, "order": "desc", "limit": per_listing, "page": 1}
    if subawards:
        body["subawards"] = True
    return body


def usaspending_rows(fips, today, per_listing=10, listings=None):
    """Largest grants per assistance listing whose place of performance is the parish.

    One query per listing, so a parish's highway money does not crowd out its mitigation and
    coastal awards. Loans are left out: by place they are mostly small-business and home loans,
    and a project's own federal loans are found by recipient (financier-map usaspending).
    """
    fetched = now_iso()
    out = []
    fields = ["Award ID", "Recipient Name", "Award Amount", "Awarding Agency", "Awarding Sub Agency",
              "Description", "Start Date", "End Date", "generated_internal_id"]
    for cfda in sorted(listings or USAS_LISTINGS):
        d = get_json(USAS_API, body=_usas_body(fips, cfda, fields, "Award Amount", per_listing, False))
        for r in d.get("results", []):
            amount = r.get("Award Amount")
            out.append({"source": "usaspending", "id": r.get("Award ID") or "",
                        "name": (r.get("Description") or "")[:160],
                        "agency_or_sponsor": r.get("Awarding Sub Agency") or r.get("Awarding Agency") or "",
                        "program": f"{cfda} {USAS_LISTINGS.get(cfda, '')}".strip(),
                        "authorization": r.get("Recipient Name") or "",
                        "status": f"{r.get('Start Date') or '?'} to {r.get('End Date') or '?'}",
                        "parish": "", "federal_flag": "yes",
                        "amount": "" if amount is None else f"{float(amount):.2f}",
                        "geometry_basis": "parish-only", "fetched_at": fetched,
                        "source_url": f"https://www.usaspending.gov/award/{r.get('generated_internal_id', '')}"})
    return out


def usaspending_sub_rows(fips, today, per_listing=10, listings=None):
    """Largest subawards per assistance listing whose place of performance is the parish.

    Louisiana's HMGP, FMA and CDBG-DR/MIT money is awarded to GOHSEP or the Division of
    Administration with a Baton Rouge or statewide place of performance, so a parish filter on
    prime awards misses it; the subaward a state agency reports to a parish does carry the
    parish. Subawards are self-reported by the prime recipient under FFATA (only above the
    reporting threshold, and not for every year), so a missing subaward is not a negative.
    The id is the prime award's: FFATA subaward numbers are not unique and are often blank.
    """
    fetched = now_iso()
    out = []
    fields = ["Sub-Award ID", "Sub-Awardee Name", "Sub-Award Amount", "Sub-Award Date",
              "Sub-Award Description", "Prime Award ID", "Prime Recipient Name", "Awarding Agency",
              "Awarding Sub Agency", "prime_award_generated_internal_id"]
    seen = set()
    for cfda in sorted(listings or USAS_LISTINGS):
        d = get_json(USAS_API, body=_usas_body(fips, cfda, fields, "Sub-Award Amount", per_listing, True))
        for r in d.get("results", []):
            amount = r.get("Sub-Award Amount")
            sub_id = (r.get("Sub-Award ID") or "").strip()
            # States re-file the same subaward report; an exact repeat would double the parish's total.
            key = (r.get("Prime Award ID"), sub_id, r.get("Sub-Award Date"), amount,
                   r.get("Sub-Award Description"))
            if key in seen:
                continue
            seen.add(key)
            out.append({"source": "usaspending_sub", "id": r.get("Prime Award ID") or "",
                        "name": " ".join((r.get("Sub-Award Description") or "").split())[:160],
                        "agency_or_sponsor": r.get("Awarding Sub Agency") or r.get("Awarding Agency") or "",
                        "program": f"{cfda} {USAS_LISTINGS.get(cfda, '')}".strip(),
                        "authorization": f"{r.get('Sub-Awardee Name') or '?'} via {r.get('Prime Recipient Name') or '?'}"
                                         + (f" (subaward {sub_id})" if sub_id else ""),
                        "status": f"subaward {r.get('Sub-Award Date') or '?'}",
                        "parish": "", "federal_flag": "yes",
                        "amount": "" if amount is None else f"{float(amount):.2f}",
                        "geometry_basis": "parish-only", "fetched_at": fetched,
                        "source_url": "https://www.usaspending.gov/award/"
                                      f"{r.get('prime_award_generated_internal_id', '')}"})
    return out


def in_parish(name, sources, include_all, awards, today, coastwide=False):
    parishes = load_parishes()
    geoid, p = find_parish(name, parishes)
    if not geoid:
        raise SystemExit(f"no Louisiana parish named {name!r}")
    want = norm_parish(p["name"])
    out = []
    for src in sources:
        if src in ("usaspending", "usaspending_sub"):
            continue
        for r in load_rows(src, today):
            if not include_all and r.get("federal_flag") != "yes":
                continue
            if not coastwide and is_coastwide(r):
                continue
            names = [norm_parish(x) for x in parish_list(r.get("parish"))]
            # FEMA's benefitingCounties is free text ("ST. CHARLES PARISH", "Statewide"), so a
            # whole-word contains-match is used for it.
            if want in names or (src == "openfema_hma" and re.search(
                    rf"\b{re.escape(want)}\b", norm_parish(r.get("parish")))):
                out.append(dict(out_row(r, today), parish=r.get("parish")))
    for src, fetch in (("usaspending", usaspending_rows), ("usaspending_sub", usaspending_sub_rows)):
        if not (awards and src in sources):
            continue
        try:
            for r in fetch(geoid, today):
                out.append(dict(out_row(r, today), parish=p["name"]))
        except SourceError as e:
            log(f"warning: USAspending {'subawards ' if src.endswith('sub') else ''}not read ({e})")
    return p, out


def emit(rows, fmt, fields=OUT_FIELDS):
    if fmt == "json":
        print(json.dumps(rows, indent=1))
        return
    if fmt == "csv":
        w = csv.DictWriter(sys.stdout, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
        return
    shown = fields if fields is not OUT_FIELDS else (
        "source", "id", "name", "agency_or_sponsor", "program", "status", "parish", "area_acres",
        "distance_mi", "within_radius", "amount", "geometry_basis", "age_days")
    cols = [c for c in shown if any(r.get(c) not in ("", None) for r in rows)]
    print("| " + " | ".join(cols) + " |")
    print("|" + "---|" * len(cols))
    for r in rows:
        print("| " + " | ".join(str(r.get(c, "")).replace("|", "/")[:70] for c in cols) + " |")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--print-header", action="store_true", help="print the output columns and exit")
    sub = ap.add_subparsers(dest="cmd")
    r = sub.add_parser("refresh")
    r.add_argument("source", choices=list(REFRESHERS) + ["all"])
    r.add_argument("--yes", action="store_true", help="allow downloads over the size guard")
    n = sub.add_parser("near")
    n.add_argument("lat", type=float)
    n.add_argument("lon", type=float)
    n.add_argument("--radius-mi", type=float, default=3.0)
    n.add_argument("--all", action="store_true", help="include rows not flagged federal")
    n.add_argument("--coastwide", action="store_true", help="include CPRA programs whose Basin is Coastwide")
    n.add_argument("--source", nargs="+", choices=GEOM_SOURCES, default=list(GEOM_SOURCES))
    n.add_argument("--format", choices=("table", "csv", "json"), default="table")
    p = sub.add_parser("in-parish")
    p.add_argument("parish")
    p.add_argument("--all", action="store_true", help="include rows not flagged federal")
    p.add_argument("--coastwide", action="store_true", help="include CPRA programs whose Basin is Coastwide")
    p.add_argument("--source", nargs="+", choices=GEOM_SOURCES + PARISH_ONLY_SOURCES,
                   default=list(GEOM_SOURCES + PARISH_ONLY_SOURCES))
    p.add_argument("--no-awards", action="store_true", help="skip the live USAspending queries (prime awards and subawards)")
    p.add_argument("--format", choices=("table", "csv", "json"), default="table")
    s = sub.add_parser("stale")
    s.add_argument("--today", help="YYYY-MM-DD; defaults to today")
    a = ap.parse_args(argv)
    if a.print_header:
        print(",".join(OUT_FIELDS))
        return 0
    today = datetime.date.today()
    global SIZE_GUARD
    try:
        if a.cmd == "refresh":
            if a.yes:
                SIZE_GUARD = 1 << 62
            order = ["parishes"] + [x for x in REFRESHERS if x != "parishes"]
            for src in (order if a.source == "all" else [a.source]):
                refresh(src)
            return 0
        if a.cmd == "near":
            if not (28.0 <= a.lat <= 33.5 and -94.5 <= a.lon <= -88.0):
                log("that point is outside Louisiana; check lat/lon order (lat first)")
                return 2
            parishes = load_parishes()
            where = parish_of_point(a.lat, a.lon, parishes)
            log(f"point {a.lat}, {a.lon} is in {where['name'] if where else 'no Louisiana parish (water?)'}; "
                f"radius {a.radius_mi} mi; {'all rows' if a.all else 'federal rows only (--all for the rest)'}")
            rows = near(a.lat, a.lon, a.radius_mi, a.source, a.all, today, coastwide=a.coastwide)
            emit(rows, a.format)
            if not any(r["within_radius"] == "yes" for r in rows):
                log(f"no row within {a.radius_mi} mi; the rows shown are the nearest of each source")
            log("FEMA HMA and USAspending have no coordinates: run in-parish "
                f"\"{where['name'] if where else '<parish>'}\" for them")
            return 0 if rows else 3
        if a.cmd == "in-parish":
            p, rows = in_parish(a.parish, a.source, a.all, not a.no_awards, today, coastwide=a.coastwide)
            log(f"{p['name']}: {len(rows)} rows; "
                f"{'all rows' if a.all else 'federal rows only (--all for the rest)'}")
            emit(rows, a.format)
            return 0 if rows else 3
        if a.cmd == "stale":
            t = parse_date(a.today) if a.today else today
            emit(stale_report(t), "table",
                 fields=["source", "status", "cadence", "last_verified", "fetched_at", "rows",
                         "age_days", "flags"])
            return 0
        ap.print_help()
        return 2
    except SizeGuard as e:
        log(str(e))
        return 2
    except SourceError as e:
        log(f"source error: {e}")
        return 5


if __name__ == "__main__":
    sys.exit(main())
