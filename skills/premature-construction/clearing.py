#!/usr/bin/env python3
"""Was land cleared before its permits? A vegetation time series over named zones, set against permit dates.

Usage:
  clearing.py make --add W1=review-area.json#w1_lonlat --add control=forest.geojson --control control --out zones.geojson
  clearing.py make --add tract=tract.geojson --add road=line.geojson --add ctl=marsh.geojson --control ctl \
                   --marsh tract --marsh road --marsh ctl --corridor road=60 --out zones.geojson
  clearing.py zones zones.geojson
  clearing.py scenes  --zones zones.geojson --from 2024-01-01 --to 2026-12-05 [--collection s2|landsat]
  clearing.py series  --zones zones.geojson --from 2024-01-01 --to 2026-12-05 [--collection s2|landsat|sentinel-1-rtc] --out series.csv
  clearing.py check   --series series.csv --zones zones.geojson [--control control] \
                      --event 2025-10-08:"Corps PJD" --event 2026-10-07:"CSW NOI dated" [--baseline-to 2026-06-30]
  clearing.py alerts  --zones zones.geojson --from 2024-01-01 [--to DATE] [--event DATE:LABEL ...]
  clearing.py render  --zones zones.geojson --item <scene id> [--collection s2|landsat] --out scene.png
  clearing.py pair    --zones zones.geojson --before <id> --after <id> [--collection ...] --out pair.png

Source: Microsoft Planetary Computer (keyless). Its STAC API finds Sentinel-2 L2A (10 m, 2017-) or Landsat
Collection 2 Level-2 (30 m, 1982-) scenes; its data API returns zonal statistics for a polygon and true-color crops.
Per scene and zone the series keeps the scene-classification or QA mix (clear, vegetation, bare, water, cloud),
NDVI and NBR, and the share of pixels in fixed NDVI bins. Statistics are cached forever: a scene does not change.

`check` compares each zone with a control zone on the same scene (same sun, haze and season: leaf-off and
hurricane defoliation cancel out), or, with no control, with the same months of earlier years. A change is a run of
at least --persist usable scenes, spanning at least --min-days, that sit below the baseline band. It reports the
window in which the change began and where that window falls among the permit dates.

Marsh zones (Sentinel-2 only, always against a control marsh) are read instead for the share of open water and of
dry, bright mineral surface, and flag new open water, a fill-like surface, or water turned to land; all three flags
are unvalidated.

Sentinel-1 radar (sentinel-1-rtc, forest zones only) sees through cloud. It keeps one orbit track and follows the
VH/VV ratio of each zone against the control on the same pass.

`alerts` is a second, independent reading: NASA's OPERA DIST-ALERT vegetation status (30 m, daily tiles from 2023),
fetched keyless from NASA GIBS. It gives the first day by which confirmed heavy loss covered a tenth of a zone, or
confirmed loss of any size covered half of it. Unvalidated: a pointer for a check by eye, never a finding.

What it can and cannot show: canopy loss and bare ground at 10-30 m, and in marsh a fill-like surface, new open
water or lost water. It cannot prove fill, measure grading depth or stump removal, or say who did the work, and it does not decide
whether a permit was needed. Exit status: 0 ran, 2 a source
failed, 3 bad input. Stdlib only.
"""
import argparse
import concurrent.futures
import csv
import datetime
import hashlib
import json
import math
import os
import struct
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib

STAC = "https://planetarycomputer.microsoft.com/api/stac/v1/search"
DATA = "https://planetarycomputer.microsoft.com/api/data/v1"
UA = {"User-Agent": "bayou-premature-construction"}
CACHE = os.path.join(os.path.expanduser("~"), ".cache", "bayou", "premature-construction")
BINS = [-1.0, 0.2, 0.4, 0.5, 0.6, 0.7, 0.8, 1.0]
COLLECTIONS = {
    # class_res is the classification band's pixel size; coverage is counted in those pixels (SCL is 20 m).
    "s2": {"id": "sentinel-2-l2a", "res": 10.0, "class_res": 20.0, "classes": "SCL", "since": "2017"},
    "landsat": {"id": "landsat-c2-l2", "res": 30.0, "class_res": 30.0, "classes": "qa_pixel", "since": "1982"},
}
# Radar has no classes, cloud or indices, so it takes its own path and stays out of the optical table.
RADAR = "sentinel-1-rtc"
RADAR_RES = 10.0
# Sentinel-2 L2A scene classification. 0 is no data; 7 (unclassified) is often thin cloud, so not clear.
SCL_CLEAR = {4: "veg", 5: "bare", 6: "water"}
SCL_CLOUD = {3, 8, 9, 10}  # shadow, cloud medium, cloud high, cirrus
# "Dark features" (formerly topographic shadow). On flat coastal marsh it is wet marsh and dark water, a fifth or more
# of the pixels on clear days, so marsh zones count it as clear; on forest it stays unclear.
SCL_DARK = 2
EARTH_R = 6371008.8
M2_PER_ACRE = 4046.8564224
ZONE_TYPES = ("forest", "marsh")
# A 10 m pixel strip narrower than this is mostly edge pixels; bare-soil and water mixing then swamps the signal.
MIN_MARSH_WIDTH_M = 60


# OPERA DIST-ALERT vegetation status as GIBS serves it: 512-pixel palette tiles, one layer date per satellite pass.
DIST_URL = ("https://gibs.earthdata.nasa.gov/wmts/epsg4326/best/OPERA_L3_DIST-ALERT-HLS_Color_Index/default/"
            "%s/31.25m/11/%d/%d.png")
DIST_TILE = 512
DIST_PX = 360.0 / (2560 * DIST_TILE)  # degrees, from (-180, 90)
DIST_START = "2023-01-01"
# The class is read from the color, not the palette index: an all-empty tile puts "no data" at index 0 and moves
# every class up by one. Colors: gibs.earthdata.nasa.gov/colormaps/v1.3/OPERA_Vegetation_Disturbance_Status.xml
DIST_COLORS = {(18, 18, 18): 0, (0, 85, 85): 1, (137, 127, 78): 2, (222, 224, 67): 3, (0, 136, 136): 4,
               (228, 135, 39): 5, (224, 27, 7): 6, (119, 119, 119): 7, (221, 221, 221): 8, (0, 0, 0): None}
# Two readings, {name: (classes, least share of the zone)}. Heavy loss alone misses clearings that the product files
# as under half the vegetation; loss of any size over a small share picks up ordinary field and canopy change.
DIST_READINGS = {"heavy": (("6", "8"), 0.10), "any": (("3", "6", "7", "8"), 0.50)}
DIST_WORDS = {"heavy": "confirmed heavy loss", "any": "confirmed loss, mostly under half the vegetation,"}
DIST_VALIDATION = "unvalidated"
DIST_MIN_PIXELS = 9
DIST_SETTLED_DAYS = 30  # a pass can reach the layer more than a week late, so newer days are read again


class SourceError(Exception):
    pass


# ---------------------------------------------------------------- geometry

class NoTile(SourceError):
    """The server has nothing at this address (HTTP 404)."""


def polygons(geom):
    """Every polygon of a Polygon or MultiPolygon as a list of rings."""
    if geom["type"] == "Polygon":
        return [geom["coordinates"]]
    if geom["type"] == "MultiPolygon":
        return list(geom["coordinates"])
    raise ValueError("zone geometry must be Polygon or MultiPolygon, got %s" % geom["type"])


def ring_area_m2(ring, lat0):
    """Planar area of a lon/lat ring on a local equirectangular projection (good to well under 1% at site scale)."""
    kx = math.radians(1) * EARTH_R * math.cos(math.radians(lat0))
    ky = math.radians(1) * EARTH_R
    s = 0.0
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        s += (x1 * kx) * (y2 * ky) - (x2 * kx) * (y1 * ky)
    return abs(s) / 2.0


def area_acres(geom):
    lat0 = bbox(geom)[1]
    total = 0.0
    for poly in polygons(geom):
        rings = [[tuple(p[:2]) for p in r] for r in poly]
        total += ring_area_m2(rings[0], lat0) - sum(ring_area_m2(h, lat0) for h in rings[1:])
    return total / M2_PER_ACRE


def bbox(geom):
    xs, ys = [], []
    for poly in polygons(geom):
        for p in poly[0]:
            xs.append(p[0])
            ys.append(p[1])
    return [min(xs), min(ys), max(xs), max(ys)]


def point_in_ring(x, y, ring):
    inside = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return inside


def point_in_geom(x, y, geom):
    for poly in polygons(geom):
        rings = [[tuple(q[:2]) for q in r] for r in poly]
        if point_in_ring(x, y, rings[0]) and not any(point_in_ring(x, y, h) for h in rings[1:]):
            return True
    return False


def zone_in_footprint(zone, footprint, every=False):
    """False only when no vertex of the zone lies inside the scene's data footprint.

    Sentinel-2 granules on an orbit's swath edge hold data over part of the tile only. A zone wholly in the empty
    part makes the statistics service fail with HTTP 500 rather than return zero pixels, so it is skipped here.
    """
    if not footprint or footprint.get("type") not in ("Polygon", "MultiPolygon"):
        return True
    hits = [point_in_geom(q[0], q[1], footprint) for poly in polygons(zone["geometry"]) for q in poly[0]]
    return all(hits) if every else any(hits)


def union_bbox(boxes):
    return [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]


def close_ring(ring):
    ring = [list(p[:2]) for p in ring]
    return ring if ring[0] == ring[-1] else ring + [ring[0]]


def load_geometry(spec, allow_line=False):
    """FILE, FILE#key (a dict key holding a [lon, lat] list or GeoJSON) or FILE@n (the n-th feature).

    Lines are returned only with allow_line; they are the centerline of a corridor zone, not a zone themselves.
    """
    path, key, index = spec, None, None
    if "#" in spec:
        path, key = spec.split("#", 1)
    elif "@" in spec and spec.rsplit("@", 1)[1].isdigit():
        path, index = spec.rsplit("@", 1)
        index = int(index)
    with open(path) as fh:
        d = json.load(fh)
    if key is not None:
        d = d[key]
    if isinstance(d, list):
        return {"type": "Polygon", "coordinates": [close_ring(d)]}
    if d.get("type") == "FeatureCollection":
        feats = d["features"]
        if index is None and len(feats) != 1:
            raise ValueError("%s has %d features; pick one with %s@n" % (path, len(feats), path))
        d = feats[index or 0]
    if d.get("type") == "Feature":
        d = d["geometry"]
    if allow_line and d.get("type") in ("LineString", "MultiLineString"):
        return d
    polygons(d)
    return d


def line_parts(geom):
    if geom["type"] == "LineString":
        return [geom["coordinates"]]
    if geom["type"] == "MultiLineString":
        return list(geom["coordinates"])
    raise ValueError("a corridor needs a LineString or MultiLineString, got %s" % geom["type"])


def corridor_geometry(line, width_m):
    """Buffer a centerline into a MultiPolygon: a rectangle per segment, an octagon at each interior vertex.

    Joining rectangles and octagons without a union keeps this standard-library only; the parts overlap at joints,
    which the point-in-polygon and rasterising consumers treat as a union. Returns (multipolygon, length_m).
    """
    parts = line_parts(line)
    lat0 = sum(p[1] for part in parts for p in part) / sum(len(part) for part in parts)
    kx = math.radians(1) * EARTH_R * math.cos(math.radians(lat0))
    ky = math.radians(1) * EARTH_R
    half = width_m / 2.0
    polys, length = [], 0.0

    def back(x, y):
        return [x / kx, y / ky]

    for part in parts:
        pts = []
        for p in part:
            q = (p[0] * kx, p[1] * ky)
            if not pts or q != pts[-1]:  # a repeated vertex has no direction and would give a degenerate rectangle
                pts.append(q)
        for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
            seg = math.hypot(x2 - x1, y2 - y1)
            length += seg
            nx, ny = -(y2 - y1) / seg * half, (x2 - x1) / seg * half
            ring = [back(x1 + nx, y1 + ny), back(x2 + nx, y2 + ny), back(x2 - nx, y2 - ny), back(x1 - nx, y1 - ny)]
            polys.append([ring + [ring[0]]])
        for x, y in pts[1:-1]:
            ring = [back(x + half * math.cos(k * math.pi / 4), y + half * math.sin(k * math.pi / 4))
                    for k in range(8)]
            polys.append([ring + [ring[0]]])
    if not polys:
        raise ValueError("corridor line has no length")
    return {"type": "MultiPolygon", "coordinates": polys}, length


def ring_length_m(ring, lat0):
    kx = math.radians(1) * EARTH_R * math.cos(math.radians(lat0))
    ky = math.radians(1) * EARTH_R
    pts = [tuple(p[:2]) for p in ring]
    if pts[0] != pts[-1]:
        pts.append(pts[0])
    return sum(math.hypot((x2 - x1) * kx, (y2 - y1) * ky) for (x1, y1), (x2, y2) in zip(pts, pts[1:]))


def zone_perimeter_m(zone):
    """Outer plus hole ring lengths; a corridor's is that of its centerline rectangle, since its parts overlap."""
    cor = zone.get("corridor")
    if cor:
        return 2.0 * (cor["length_m"] + cor["width_m"])
    lat0 = bbox(zone["geometry"])[1]
    return sum(ring_length_m(r, lat0) for poly in polygons(zone["geometry"]) for r in poly)


def outside_share_bound(zone):
    """Worst-case share of 10 m pixels lying outside the zone but counted in it.

    A pixel is kept when its centre is inside, so the zone edge can pass at most about 0.75 pixel (a 45 degree
    cut across a pixel) beyond the true boundary; the excess area is that depth along the perimeter.
    """
    area = zone["acres"] * M2_PER_ACRE
    e = 0.75 * zone_perimeter_m(zone) / 10.0
    return e / (area / 100.0 + e)


def equivalent_width_m(area_m2, perimeter_m):
    """Width of the rectangle with this area and perimeter (the shorter side)."""
    half = perimeter_m / 2.0
    return (half - math.sqrt(max(0.0, half * half - 4.0 * area_m2))) / 2.0


def load_zones(path):
    with open(path) as fh:
        d = json.load(fh)
    zones = []
    for f in d.get("features", []):
        props = f.get("properties") or {}
        name = props.get("name")
        if not name:
            raise ValueError("every zone needs properties.name")
        ztype = props.get("type", "forest")
        if ztype not in ZONE_TYPES:
            raise ValueError("zone %s has type %r; use one of %s" % (name, ztype, ", ".join(ZONE_TYPES)))
        cor = props.get("corridor")
        if cor and ztype != "marsh":
            raise ValueError("zone %s has a corridor but type %r; corridors are marsh-only" % (name, ztype))
        if cor:
            if not isinstance(cor, dict) or "length_m" not in cor or "width_m" not in cor:
                raise ValueError("zone %s corridor needs length_m and width_m" % name)
            vals = {}
            for field in ("length_m", "width_m"):
                try:
                    v = float(cor[field])
                except (TypeError, ValueError):
                    v = None
                # NaN, zero and negative sizes would give a corridor with nonsense acres and coverage.
                if v is None or not math.isfinite(v) or v <= 0:
                    raise ValueError("zone %s corridor %s must be a positive number, got %r" % (
                        name, field, cor[field]))
                vals[field] = v
            if vals["width_m"] < MIN_MARSH_WIDTH_M:
                raise ValueError("zone %s corridor width_m %.0f is below the %d m floor" % (
                    name, vals["width_m"], MIN_MARSH_WIDTH_M))
            cor = vals
            # Overlapping joint parts would be counted twice by area_acres.
            acres = cor["length_m"] * cor["width_m"] / M2_PER_ACRE
        else:
            cor, acres = None, area_acres(f["geometry"])
        zones.append({"name": name, "role": props.get("role", "target"), "type": ztype, "corridor": cor,
                      "geometry": f["geometry"], "acres": acres})
    if not zones:
        raise ValueError("%s has no zones" % path)
    return zones


def zone_feature(zone):
    return {"type": "Feature", "properties": {"name": zone["name"]}, "geometry": zone["geometry"]}


# ---------------------------------------------------------------- http and cache

def http_json(url, body=None, tries=3, timeout=120):
    data = json.dumps(body).encode() if body is not None else None
    headers = dict(UA)
    if data is not None:
        headers["Content-Type"] = "application/json"
    last = None
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, data=data, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
            try:
                return json.loads(raw)
            except ValueError:
                raise SourceError("non-JSON reply from %s" % url.split("?")[0])
        except urllib.error.HTTPError as e:
            detail = e.read()[:300].decode("utf-8", "replace")
            # A request whose every pixel is masked fails server-side; that is "no data here", not an outage.
            if e.code in (400, 404, 422) or (e.code == 500 and "valid" in detail.lower()):
                return {"_error": e.code, "_detail": detail}
            last = "HTTP %s from %s: %s" % (e.code, url.split("?")[0], detail)
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            last = "%s: %s" % (url.split("?")[0], e)
        time.sleep(2 ** attempt)
    raise SourceError(last)


def http_bytes(url, tries=3, timeout=120):
    last = None
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            last = "HTTP %s: %s" % (e.code, e.read()[:300].decode("utf-8", "replace"))
            if e.code == 404:
                raise NoTile("%s (%s)" % (last, url.split("?")[0]))
            if e.code < 500:
                break
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            last = str(e)
        time.sleep(2 ** attempt)
    raise SourceError("%s (%s)" % (last, url.split("?")[0]))


def cache_get(kind, key):
    p = os.path.join(CACHE, kind, hashlib.sha256(key.encode()).hexdigest()[:32] + ".json")
    if os.path.exists(p):
        with open(p) as fh:
            return json.load(fh)
    return None


def cache_put(kind, key, value):
    d = os.path.join(CACHE, kind)
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, hashlib.sha256(key.encode()).hexdigest()[:32] + ".json")
    with open(p + ".tmp", "w") as fh:
        json.dump(value, fh)
    os.replace(p + ".tmp", p)


# ---------------------------------------------------------------- scenes

def search_scenes(coll, box, date_from, date_to, max_cloud):
    """All scenes over the box, oldest first, paging through the STAC API."""
    body = {"collections": [RADAR if coll == RADAR else COLLECTIONS[coll]["id"]], "bbox": box,
            "datetime": "%sT00:00:00Z/%sT23:59:59Z" % (date_from, date_to),
            "sortby": [{"field": "properties.datetime", "direction": "asc"}], "limit": 200}
    if coll != RADAR:
        body["query"] = {"eo:cloud_cover": {"lt": max_cloud}}
    if coll == "landsat":
        # Landsat 7 after May 2003 has scan-line gaps across every scene; leave it out.
        body["query"]["platform"] = {"in": ["landsat-4", "landsat-5", "landsat-8", "landsat-9"]}
    scenes, url = [], STAC
    while url:
        d = http_json(url, body)
        if "_error" in d:
            raise SourceError("STAC search refused: %s" % d["_detail"])
        for f in d.get("features", []):
            scenes.append(scene_record(coll, f))
        nxt = [l for l in d.get("links", []) if l.get("rel") == "next"]
        url, body = (nxt[0]["href"], nxt[0].get("body", body)) if nxt else (None, None)
    return dedupe_scenes(scenes)


def scene_record(coll, f):
    p = f["properties"]
    rec = {"item": f["id"], "date": p["datetime"][:10], "datetime": p["datetime"], "platform": p.get("platform", ""),
           "cloud": p.get("eo:cloud_cover"), "collection": coll, "footprint": f.get("geometry")}
    if coll == RADAR:
        rec["orbit"] = "%s:%s" % (p["sat:orbit_state"], p["sat:relative_orbit"])
    elif coll == "s2":
        rec["baseline"] = p.get("s2:processing_baseline", "")
        rec["nodata_pct"] = p.get("s2:nodata_pixel_percentage")
    else:
        band = (f["assets"].get("red", {}).get("raster:bands") or [{}])[0]
        rec["scale"] = band.get("scale", 2.75e-05)
        rec["offset"] = band.get("offset", -0.2)
    return rec


def dedupe_scenes(scenes):
    """One record per item id (the same Sentinel-2 granule can be reprocessed under a new id; keep both, they are
    separate items, but drop exact repeats a paging glitch can return)."""
    seen, out = set(), []
    for s in scenes:
        if s["item"] not in seen:
            seen.add(s["item"])
            out.append(s)
    return out


# ---------------------------------------------------------------- statistics

def offset_dn(scene):
    """The value added to raw digital numbers to undo the reflectance offset, in DN units.

    Sentinel-2 L2A from processing baseline 04.00 (January 2022) on stores reflectance as DN/10000 - 0.1, so DN must
    drop by 1000; earlier baselines have no offset. Landsat Collection 2 L2 stores reflectance as DN*scale + offset.
    NDVI = (N - R) / (N + R + 2*k) with k = offset/scale, so getting k wrong biases every value (0.47 against 0.85 on
    one forest scene), and a series that crosses the baseline change would show a false step.
    """
    if scene["collection"] == "s2":
        try:
            return -1000.0 if float(scene.get("baseline") or 0) >= 4.0 else 0.0
        except ValueError:
            return -1000.0
    return scene["offset"] / scene["scale"]


def guarded_ratio(a, b, k2):
    """(a-b)/(a+b) for two offset bands, where k2 is the doubled offset as a signed string.

    Over dark water the offset can take a band below zero, the denominator reaches zero, and the server then fails
    the call or returns a mean near 1e304. |a-b| < a+b holds whenever both reflectances are positive, so there the
    ratio is exact; elsewhere it takes the sign of a-b, which keeps it inside [-1, 1].
    """
    d = "%s+%s%s" % (a, b, k2)
    return "where(abs(%s-%s)<%s,(%s-%s)/(%s),where(%s<%s,-1,where(%s>%s,1,0)))" % (a, b, d, a, b, d, a, b, a, b)


def index_expressions(scene):
    k = "%+.4f" % (2 * offset_dn(scene))
    if scene["collection"] == "s2":
        return [guarded_ratio("B08", "B04", k), guarded_ratio("B08", "B12", k)]
    return [guarded_ratio("nir08", "red", k), guarded_ratio("nir08", "swir22", k)]


# Marsh tuning constants, frozen 2026-12-21 from tuning scenes only (no validation case after its baseline).
# The open-water cut stays at 0: the best MNDWI threshold varies by scene (Reis et al. 2021), but the detector
# compares a zone with its own baseline and a control, so a biased cut largely cancels.
MARSH_WATER_MNDWI = 0.0   # open water where (green - SWIR1) / (green + SWIR1) exceeds this
# Dormant Gulf-coast marsh is high in SWIR and in the bare-soil index from December to March, so a bare-soil test
# marks it as fill, and bright shell and limestone pads score low on that index because they are bright in blue and
# NIR too. The tillage index NDTI = (SWIR1 - SWIR2) / (SWIR1 + SWIR2) separates dead plant material (high) from
# soil and rock (low); 0.10 is the general threshold of Dai et al. (2018), not a value fitted here. The red floor
# drops burn char and the SWIR1 floor drops turbid water and wet mud, which also means wet hydraulic fill shows only
# once it dries.
MARSH_FILL_NDTI = 0.10    # NDTI below this
MARSH_FILL_RED = 0.10     # red reflectance above this
MARSH_FILL_B11 = 0.20     # SWIR1 reflectance above this


def marsh_expressions(scene):
    """The guarded NDVI and NBR of index_expressions, then 0/1 indicators for open water and fill, as one multi-expression call.

    The indicator's mean over the zone is the pixel share, so no histogram is needed. Sentinel-2 only: the band
    names and the reflectance offset follow offset_dn. A sum or difference of two offset bands carries the offset
    twice or not at all, hence the 2k term in the ratios and the single k on a lone band.
    """
    k1 = offset_dn(scene)
    k, k2 = ("%+.4f" % (m * k1) for m in (1, 2))
    water = "where((B03-B11)/(B03+B11%s)>%s,1,0)" % (k2, MARSH_WATER_MNDWI)
    fill = "((B11-B12)/(B11+B12%s)<%s)&((B04%s)>%s)&((B11%s)>%s)" % (
        k2, MARSH_FILL_NDTI, k, MARSH_FILL_RED * 10000, k, MARSH_FILL_B11 * 10000)
    return index_expressions(scene) + [water, "where(" + fill + ",1,0)"]


def stats_url(scene, params):
    q = [("collection", COLLECTIONS[scene["collection"]]["id"]), ("item", scene["item"])] + params
    return DATA + "/item/statistics?" + urllib.parse.urlencode(q)


def fetch_marsh_stats(scene, zone):
    """Class statistics plus the marsh expressions' means for one scene and zone, from cache when present.

    No histogram is requested: the water and fill indicators are 0/1, so their means are the pixel shares.
    """
    if scene["collection"] != "s2":
        raise ValueError("marsh zones need --collection s2")
    exprs = marsh_expressions(scene)
    classes = COLLECTIONS["s2"]["classes"]
    gkey = json.dumps(zone["geometry"], sort_keys=True)
    key = "marsh|" + "|".join([scene["collection"], scene["item"], ";".join(exprs), classes, gkey])
    hit = cache_get("stats", key)
    if hit is not None:
        return hit
    if not zone_in_footprint(zone, scene.get("footprint")):
        return {"classes": None, "indices": None, "outside": True}
    feature = zone_feature(zone)
    try:
        cls = http_json(stats_url(scene, [("assets", classes), ("categorical", "true"), ("nodata", "0")]),
                        feature, tries=2)
    except SourceError:
        if zone_in_footprint(zone, scene.get("footprint"), every=True):
            raise
        out = {"classes": None, "indices": None, "outside": True}
        cache_put("stats", key, out)
        return out
    out = {"classes": None, "indices": None}
    if "_error" not in cls:
        out["classes"] = (cls.get("properties") or {}).get("statistics")
        valid = sum(classify_histogram(scene["collection"], out["classes"]).values()) if out["classes"] else 0
        if valid:
            idx = http_json(stats_url(scene, [("expression", ";".join(exprs)), ("asset_as_band", "true"),
                                              ("nodata", "0")]), feature)
            if "_error" not in idx:
                out["indices"] = (idx.get("properties") or {}).get("statistics")
    cache_put("stats", key, out)
    time.sleep(0.2)
    return out


def fetch_stats(scene, zone):
    """Index and class statistics for one scene and zone, from cache when present."""
    if zone.get("type") == "marsh":
        return fetch_marsh_stats(scene, zone)
    exprs = index_expressions(scene)
    classes = COLLECTIONS[scene["collection"]]["classes"]
    gkey = json.dumps(zone["geometry"], sort_keys=True)
    key = "|".join([scene["collection"], scene["item"], ";".join(exprs), classes, gkey, json.dumps(BINS)])
    hit = cache_get("stats", key)
    if hit is not None:
        return hit
    if not zone_in_footprint(zone, scene.get("footprint")):
        return {"classes": None, "indices": None, "outside": True}
    feature = zone_feature(zone)
    nodata = "0" if scene["collection"] == "s2" else "1"
    try:
        cls = http_json(stats_url(scene, [("assets", classes), ("categorical", "true"), ("nodata", nodata)]),
                        feature, tries=2)
    except SourceError:
        if zone_in_footprint(zone, scene.get("footprint"), every=True):
            raise
        # A zone straddling the swath edge with no valid pixel fails the same way as one wholly outside it.
        out = {"classes": None, "indices": None, "outside": True}
        cache_put("stats", key, out)
        return out
    out = {"classes": None, "indices": None}
    if "_error" not in cls:
        out["classes"] = (cls.get("properties") or {}).get("statistics")
        valid = sum(classify_histogram(scene["collection"], out["classes"]).values()) if out["classes"] else 0
        if valid:
            idx = http_json(stats_url(scene, [("expression", ";".join(exprs)), ("asset_as_band", "true"),
                                              ("nodata", "0"), ("histogram_bins", ",".join(str(b) for b in BINS))]),
                            feature)
            if "_error" not in idx:
                out["indices"] = (idx.get("properties") or {}).get("statistics")
    cache_put("stats", key, out)
    time.sleep(0.2)
    return out


def classify_histogram(coll, class_stats):
    """Pixel counts by class name from a categorical histogram. Sentinel-2 SCL 2 is kept apart as "dark"."""
    counts = {"veg": 0, "bare": 0, "water": 0, "dark": 0, "cloud": 0, "other": 0}
    if not class_stats:
        return counts
    band = next(iter(class_stats.values()))
    hist = band.get("histogram") or [[], []]
    for n, v in zip(hist[0], hist[1]):
        v = int(round(v))
        n = int(n)
        if coll == "s2":
            if v == 0:
                continue
            counts[SCL_CLEAR.get(v, "cloud" if v in SCL_CLOUD else "dark" if v == SCL_DARK else "other")] += n
        else:
            counts[qa_class(v)] += n
    return counts


def qa_class(v):
    """Landsat C2 QA_PIXEL bits: 0 fill, 1 dilated cloud, 2 cirrus, 3 cloud, 4 shadow, 5 snow, 6 clear, 7 water."""
    if v & 1:
        return "other"
    if v & (1 << 1) or v & (1 << 2) or v & (1 << 3) or v & (1 << 4):
        return "cloud"
    if v & (1 << 7):
        return "water"
    if v & (1 << 6):
        return "veg"  # clear land: vegetation or bare is decided by NDVI, not by QA
    return "other"


def bin_fraction(index_stats, upper):
    """Share of valid pixels in bins whose upper edge is <= upper (BINS edges, so upper must be one of them)."""
    hist = index_stats.get("histogram") or [[], []]
    counts, edges = hist[0], hist[1]
    total = sum(counts)
    if not total:
        return None
    below = sum(c for c, hi in zip(counts, edges[1:]) if hi <= upper + 1e-9)
    return below / total


def index_mean(stat):
    """An index statistic's mean, or None when the zone had no valid pixels (null or non-finite mean, zero count)."""
    m = stat.get("mean")
    if m is None or stat.get("count") == 0 or not math.isfinite(m):
        return None
    return m


def summarize(scene, zone, raw):
    """One series row. usable=False rows stay in the series, with the reason, so gaps are visible."""
    res = COLLECTIONS[scene["collection"]]["class_res"]
    marsh = zone.get("type") == "marsh"
    expected = zone["acres"] * M2_PER_ACRE / (res * res)
    if marsh:
        # A pixel is kept when its centre is inside the zone, which over-counts about a quarter of a pixel along an
        # axis-aligned edge; without the perimeter term a whole thin corridor would read above 1.
        expected += 0.25 * zone_perimeter_m(zone) / res
    row = {"date": scene["date"], "item": scene["item"], "platform": scene["platform"], "zone": zone["name"],
           "scene_cloud": scene.get("cloud"), "coverage": 0.0, "clear": 0.0, "veg": None, "bare_class": None,
           "water": None, "ndvi_mean": None, "ndvi_median": None, "ndvi_lt04": None, "ndvi_lt06": None,
           "nbr_mean": None, "usable": False, "reason": ""}
    if marsh:
        row.update({"water_share": None, "fill_share": None})
    counts = classify_histogram(scene["collection"], raw.get("classes"))
    valid = sum(counts.values())
    row["coverage"] = round(min(1.0, valid / expected), 3) if expected else 0.0
    if raw.get("outside"):
        row["reason"] = "zone outside or on the edge of the scene footprint"
        return row
    if not valid:
        row["reason"] = "no data over zone"
        return row
    clear = counts["veg"] + counts["bare"] + counts["water"] + (counts["dark"] if marsh else 0)
    row["clear"] = round(clear / valid, 3)
    if scene["collection"] == "s2":
        row["veg"] = round(counts["veg"] / valid, 3)
        row["bare_class"] = round(counts["bare"] / valid, 3)
    row["water"] = round(counts["water"] / valid, 3)
    idx = raw.get("indices") or {}
    names = list(idx)
    if marsh:
        # The indicators are reported only with both indices; gate() treats a marsh row missing any as unusable.
        if len(names) >= 4 and all(index_mean(idx[n]) is not None for n in names[:4]):
            row["ndvi_mean"] = round(idx[names[0]]["mean"], 4)
            row["nbr_mean"] = round(idx[names[1]]["mean"], 4)
            row["water_share"] = round(idx[names[2]]["mean"], 4)
            row["fill_share"] = round(idx[names[3]]["mean"], 4)
        return row
    # A scene can return class pixels but no valid index pixels over the zone; leave the index
    # fields empty so gate() marks the row unusable instead of failing on a null mean.
    if len(names) >= 2 and index_mean(idx[names[0]]) is not None and index_mean(idx[names[1]]) is not None:
        nd, nb = idx[names[0]], idx[names[1]]
        row["ndvi_mean"] = round(nd["mean"], 4)
        # The median can be null when the scene has too few pixels; the mean stands in for it.
        median = nd.get("median")
        row["ndvi_median"] = round(nd["mean"] if median is None else median, 4)
        lt04, lt06 = bin_fraction(nd, 0.4), bin_fraction(nd, 0.6)
        row["ndvi_lt04"] = None if lt04 is None else round(lt04, 4)
        row["ndvi_lt06"] = None if lt06 is None else round(lt06, 4)
        row["nbr_mean"] = round(nb["mean"], 4)
    return row


def gate(row, min_coverage, min_clear):
    if row["reason"]:
        return row
    if row["coverage"] < min_coverage:
        row["reason"] = "covers %.0f%% of zone" % (100 * row["coverage"])
    elif row["clear"] < min_clear:
        row["reason"] = "%.0f%% clear" % (100 * row["clear"])
    # lt06 comes from the histogram, which can be empty while the mean is present; paired()
    # subtracts it, so such a row must not pass as usable. Marsh rows carry no lt06 by design and
    # are recognised by their indicator columns.
    elif any(row[k] is None for k in (("ndvi_mean", "nbr_mean", "water_share", "fill_share") if "water_share" in row
                                      else ("ndvi_mean", "ndvi_lt06"))):
        row["reason"] = "no index statistics"
    else:
        row["usable"] = True
    return row


FIELDS = ["date", "item", "platform", "zone", "usable", "reason", "coverage", "clear", "veg", "bare_class", "water",
          "ndvi_mean", "ndvi_median", "ndvi_lt04", "ndvi_lt06", "nbr_mean", "scene_cloud"]


MARSH_FIELDS = FIELDS + ["water_share", "fill_share"]


RADAR_FIELDS = ["date", "item", "platform", "orbit", "zone", "usable", "reason", "coverage", "vv", "vh", "vv_db",
                "vh_db"]


def write_series(rows, path):
    # Forest-only series keep their original columns so older files and readers see no change.
    fields = MARSH_FIELDS if any("water_share" in r for r in rows) else FIELDS
    if any("vh_db" in r for r in rows):
        fields = RADAR_FIELDS
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)


def read_series(path):
    rows = []
    with open(path) as fh:
        for r in csv.DictReader(fh):
            r["usable"] = r["usable"] in ("True", "true", "1")
            for k in ("coverage", "clear", "veg", "bare_class", "water", "ndvi_mean", "ndvi_median", "ndvi_lt04",
                      "ndvi_lt06", "nbr_mean"):
                r[k] = float(r[k]) if r.get(k) not in (None, "") else None
            for k in ("water_share", "fill_share", "vv", "vh", "vv_db", "vh_db"):
                if k in r:
                    r[k] = float(r[k]) if r[k] not in (None, "") else None
            rows.append(r)
    return rows


# ---------------------------------------------------------------- change detection

def parse_date(s):
    return datetime.date.fromisoformat(s[:10])


def median(xs):
    xs = sorted(xs)
    n = len(xs)
    if not n:
        return None
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2


def mad_sigma(xs):
    m = median(xs)
    return 1.4826 * median([abs(x - m) for x in xs]) if xs else None


METRICS = ("ndvi_mean", "ndvi_lt06")


def paired(rows, zone, control):
    """Per usable scene date: the zone's metrics, minus the control's where a control is given."""
    by = {}
    for r in rows:
        if r["usable"]:
            by.setdefault(r["date"], {})[r["zone"]] = r
    out = []
    for d in sorted(by):
        z = by[d].get(zone)
        if not z:
            continue
        if control:
            c = by[d].get(control)
            if not c:
                continue
            out.append({"date": d, "ndvi_mean": z["ndvi_mean"] - c["ndvi_mean"],
                        "ndvi_lt06": z["ndvi_lt06"] - c["ndvi_lt06"], "raw_ndvi": z["ndvi_mean"]})
        else:
            out.append({"date": d, "ndvi_mean": z["ndvi_mean"], "ndvi_lt06": z["ndvi_lt06"],
                        "raw_ndvi": z["ndvi_mean"]})
    return out


def baseline_band(points, when, control, baseline_to, window_days=45, metrics=METRICS):
    """Median and spread of each metric to compare a point against.

    With a control the series is a difference that should hold steady in every season, so the band is every point up
    to baseline_to. Without one, the band is points from earlier years within window_days of the same day of year,
    so winter leaf-off is compared with earlier winters, never with summer.
    """
    d = parse_date(when)

    def near_season(pd, days):
        return abs((pd.timetuple().tm_yday - d.timetuple().tm_yday + 183) % 366 - 183) <= days

    if control:
        pool = [p for p in points if parse_date(p["date"]) <= baseline_to]
        # Two forests rarely drop their leaves equally (cypress goes barer than mixed hardwood), so the difference
        # still swings in late fall; compare with the same season when the baseline has enough scenes for it.
        seasonal = [p for p in pool if near_season(parse_date(p["date"]), 60)]
        if len(seasonal) >= 6:
            pool = seasonal
    else:
        pool = []
        for p in points:
            pd = parse_date(p["date"])
            if pd <= baseline_to and pd.year < d.year and near_season(pd, window_days):
                pool.append(p)
    if len(pool) < 4:
        return None
    band = {}
    for m in metrics:
        xs = [p[m] for p in pool]
        band[m] = (median(xs), mad_sigma(xs), len(xs))
    return band


def flag_point(p, band, k, floors):
    """(flag, excess share, inside).

    flag: NDVI sits below the band and the low-NDVI share above it, both beyond k spreads (with floors).
    inside: both metrics within half of those thresholds, so the scene shows no departure at all. A scene can be
    neither (departing but below the flag); such a scene must not be reported as the last normal one.
    """
    m, s, _ = band["ndvi_mean"]
    t1 = k * max(s, floors["ndvi_mean"])
    drop = m - p["ndvi_mean"]
    m2, s2, _ = band["ndvi_lt06"]
    t2 = k * max(s2, floors["ndvi_lt06"])
    excess = p["ndvi_lt06"] - m2
    return drop > t1 and excess > t2, excess, drop <= t1 / 2 and excess <= t2 / 2


def runs_from_marks(marks, insides, persist, min_days):
    """Events from (point, flag, excess) marks; flag None means untested. Each gives an onset window."""
    runs, cur, last_ok, last_inside = [], [], None, None
    for p, f, excess in marks:
        if f is None:
            continue
        if f:
            cur.append((p, excess))
            continue
        if cur:
            runs.append((last_inside, last_ok, cur))
            cur = []
        last_ok = p["date"]
        if insides.get(p["date"]):
            last_inside = p["date"]
    if cur:
        runs.append((last_inside, last_ok, cur))
    events = []
    for i, (inside_before, before, run) in enumerate(runs):
        span = (parse_date(run[-1][0]["date"]) - parse_date(run[0][0]["date"])).days
        if len(run) >= persist and span >= min_days:
            events.append({"onset_after": inside_before, "last_unflagged": before,
                           "first_seen": run[0][0]["date"], "last_seen": run[-1][0]["date"],
                           "scenes": len(run), "ongoing": i == len(runs) - 1 and cur != [],
                           "excess_share": median([e for _, e in run])})
    return events


def detect(points, control, baseline_to, k=3.0, persist=2, min_days=10,
           floors=None):
    """Runs of flagged points. Each run gives an onset window: (last unflagged usable date, first flagged date]."""
    floors = floors or {"ndvi_mean": 0.03, "ndvi_lt06": 0.04}
    marks = []
    insides = {}
    for p in points:
        band = baseline_band(points, p["date"], control, baseline_to)
        if band is None:
            marks.append((p, None, None))
            continue
        f, excess, inside = flag_point(p, band, k, floors)
        insides[p["date"]] = inside
        marks.append((p, f, excess))
    events = runs_from_marks(marks, insides, persist, min_days)
    tested = sum(1 for _, f, _ in marks if f is not None)
    return {"events": events, "tested": tested, "untested": len(marks) - tested, "marks": marks}


CLEARED_NDVI = 0.2


def min_detectable(points, control, baseline_to, acres, k=3.0, floors=None):
    """Smallest cleared area both tests would catch, scene by scene, from the band actually in force.

    The share test needs the cleared fraction to exceed its threshold. The mean test needs the zone's mean NDVI to
    drop by its threshold; clearing a fraction f of a canopy at NDVI n to bare ground (about 0.2) drops the mean by
    f * (n - 0.2), so f must reach threshold / (n - 0.2). The larger fraction binds. Leaf-off scenes (lower n,
    wider bands) need more. Returns (acres at the last tested scene, its date, smallest, largest) or None.
    """
    floors = floors or {"ndvi_mean": 0.03, "ndvi_lt06": 0.04}
    out = []
    for p in points:
        band = baseline_band(points, p["date"], control, baseline_to)
        if band is None:
            continue
        f_share = k * max(band["ndvi_lt06"][1], floors["ndvi_lt06"])
        lever = max(p["raw_ndvi"] - CLEARED_NDVI, 0.05)
        f_mean = k * max(band["ndvi_mean"][1], floors["ndvi_mean"]) / lever
        out.append((p["date"], min(1.0, max(f_share, f_mean)) * acres))
    if not out:
        return None
    sizes = [a for _, a in out]
    return out[-1][1], out[-1][0], min(sizes), max(sizes)


MARSH_METRICS = ("water_share", "water", "fill_share", "bare_class", "nbr_mean")
# Frozen 2026-12-21. Each floor is the 75th percentile of the band sigma on quiet marsh pairs and baseline pairs,
# except fill_share: quiet marsh reads exactly 0 there, so its sigma is 0 and 0.02 (the quiet-marsh ceiling the
# fill rule was held to) stands in as the floor.
MARSH_FLOORS = {"water_share": 0.0414, "water": 0.0222, "fill_share": 0.02, "bare_class": 0.0808, "nbr_mean": 0.0937}
# Fill must persist past the longest burn-driven fill departure plus 15 days; dated burns gave none.
# Land (water lost against the control) takes fill's rule: placed sediment is its usual cause, and a low tide
# or a dry spell the control misses should not outlast it.
MARSH_PERSIST = {"water": (2, 10), "fill": (3, 15), "land": (3, 15)}  # (scenes, days)
MARSH_VALIDATION = {"water": "unvalidated", "fill": "unvalidated", "land": "unvalidated"}
MARSH_KINDS = ("fill", "water", "land")
# The band also carries the zone's own water share, so water and land can require the zone itself to move.
MARSH_BAND_METRICS = MARSH_METRICS + ("raw_water",)
MARSH_KIND_METRICS = {"fill": ("fill_share", "bare_class"), "water": ("water_share", "water"),
                      "land": ("water_share", "water")}


def paired_marsh(rows, zone, control):
    """Per date where zone and control are both usable with every marsh metric: zone minus control.

    Rows of forest zones in a mixed series carry None marsh values and are skipped, as are dates where
    either side lacks one. raw_fill and raw_water keep the zone's own fill and water shares, which the control
    subtraction hides.
    """
    by = {}
    for r in rows:
        if r["usable"] and all(r.get(m) is not None for m in MARSH_METRICS):
            by.setdefault(r["date"], {})[r["zone"]] = r
    out = []
    for d in sorted(by):
        z, c = by[d].get(zone), by[d].get(control)
        if not z or not c:
            continue
        pt = {m: z[m] - c[m] for m in MARSH_METRICS}
        pt.update(date=d, raw_fill=z["fill_share"], raw_water=z["water_share"])
        out.append(pt)
    return out


def marsh_flag_point(p, band, k, floors):
    """Flags for one point against its band, each metric tested at t = k * max(sigma, floor).

    Water needs the water share and the water class both up; land needs both down; fill needs the fill
    share and the bare class both up. Water and land also need the zone's own water share (raw_water) to move
    the same way by more than the water-share threshold: a control that floods (or drains) moves the paired
    difference while the zone stands still, and only the raw share tells the two apart. A burn drops NBR without fill, so burn_like is an NBR drop that fill
    does not explain.
    inside: the four share excesses all within t/2, so the scene shows no upward departure. inside_land also
    needs both water metrics within t/2 below the median, because a falling water share is land's departure.
    """
    ex, t = {}, {}
    for m in MARSH_METRICS:
        med, sigma, _ = band[m]
        t[m] = k * max(sigma, floors[m])
        ex[m] = (med - p[m]) if m == "nbr_mean" else (p[m] - med)
    raw = p["raw_water"] - band["raw_water"][0]
    water = ex["water_share"] > t["water_share"] and ex["water"] > t["water"] and raw > t["water_share"]
    fill = ex["fill_share"] > t["fill_share"] and ex["bare_class"] > t["bare_class"]
    land = ex["water_share"] < -t["water_share"] and ex["water"] < -t["water"] and raw < -t["water_share"]
    inside = all(ex[m] <= t[m] / 2 for m in MARSH_METRICS if m != "nbr_mean")
    inside_land = inside and all(ex[m] >= -t[m] / 2 for m in ("water_share", "water"))
    return {"water": water, "fill": fill, "land": land,
            "burn_like": ex["nbr_mean"] > t["nbr_mean"] and not fill,
            "inside": inside, "inside_land": inside_land,
            "water_excess": ex["water_share"], "fill_excess": ex["fill_share"], "land_excess": -ex["water_share"]}


def detect_marsh(points, control, baseline_to, k=3.0, floors=None, persist=None):
    """Fill, water and land events, plus burn-like runs of any length, over paired marsh points."""
    floors = floors or MARSH_FLOORS
    persist = persist or MARSH_PERSIST
    marks, insides, insides_land = [], {}, {}
    for p in points:
        band = baseline_band(points, p["date"], control, baseline_to, metrics=MARSH_BAND_METRICS)
        if band is None:
            marks.append((p, None))
            continue
        fl = marsh_flag_point(p, band, k, floors)
        insides[p["date"]] = fl["inside"]
        insides_land[p["date"]] = fl["inside_land"]
        marks.append((p, fl))
    out = {}
    for kind in MARSH_KINDS:
        km = [(p, None if fl is None else fl[kind], None if fl is None else fl[kind + "_excess"])
              for p, fl in marks]
        scenes, days = persist[kind]
        ins = insides_land if kind == "land" else insides
        out[kind] = {"events": runs_from_marks(km, ins, scenes, days), "validation": MARSH_VALIDATION[kind]}
    bm = [(p, None if fl is None else fl["burn_like"], 0.0) for p, fl in marks]
    out["burn_like"] = [{"first_seen": e["first_seen"], "last_seen": e["last_seen"], "scenes": e["scenes"]}
                        for e in runs_from_marks(bm, insides, 1, 0)]
    tested = sum(1 for _, fl in marks if fl is not None)
    out.update(tested=tested, untested=len(marks) - tested, marks=marks)
    return out


def min_detectable_marsh(points, control, baseline_to, acres, kind, k=3.0, floors=None):
    """Smallest fill, water or land area both of the kind's tests would catch, from the band in force each scene.

    Both metrics must pass, so the larger threshold binds; each is read as a fraction of the zone.
    Returns (acres at the last tested scene, its date, smallest, largest) or None.
    """
    floors = floors or MARSH_FLOORS
    m_share, m_scl = MARSH_KIND_METRICS[kind]
    out = []
    for p in points:
        band = baseline_band(points, p["date"], control, baseline_to, metrics=MARSH_METRICS)
        if band is None:
            continue
        f = max(k * max(band[m_share][1], floors[m_share]), k * max(band[m_scl][1], floors[m_scl]))
        out.append((p["date"], min(1.0, f) * acres))
    if not out:
        return None
    sizes = [a for _, a in out]
    return out[-1][1], out[-1][0], min(sizes), max(sizes)


# ---------------------------------------------------------------- radar (Sentinel-1 RTC, forest zones)

# Frozen 2026-12-24 from tuning cells only (Vernon Parish pine, dated by Sentinel-2).
# VH comes mostly from volume scattering in a canopy, but slash and rough soil keep it up for months after a clearing
# while VV rises at once, so the test is on their ratio (VH minus VV in dB). Water under standing trees also raises VV,
# which is why flooded forest is this rule's likeliest false alarm.
RADAR_MIN_ACRES = 10.0  # about 400 pixels, near 0.2 dB of speckle in a zone mean at 4.4 looks
RADAR_FLOOR_DB = 0.2
RADAR_PERSIST = (3, 24)  # (scenes, days)
RADAR_VALIDATION = "unvalidated"


def choose_track(scenes, zones, orbit=None):
    """(track, its scenes, passes per track), keeping one orbit direction and relative orbit.

    Backscatter depends on the viewing angle, so passes from two tracks are not comparable. Passes are counted by
    date: one pass can be cut into slices, and two slices over a zone are still one look.
    """
    dates = {}
    for s in scenes:
        if all(zone_in_footprint(z, s.get("footprint")) for z in zones):
            dates.setdefault(s["orbit"], set()).add(s["date"])
    counts = {k: len(v) for k, v in dates.items()}
    if not counts:
        raise ValueError("no Sentinel-1 pass covers every zone")
    if orbit and orbit not in counts:
        raise ValueError("no pass on orbit %s covers every zone (found: %s)" % (orbit, ", ".join(sorted(counts))))
    track = orbit or min(counts, key=lambda k: (-counts[k], k))
    return track, [s for s in scenes if s["orbit"] == track], counts


def fetch_radar_stats(scene, zone):
    """VV and VH statistics for one scene and zone, from cache when present; None when the scene misses the zone."""
    key = "|".join([RADAR, scene["item"], "vv,vh", json.dumps(zone["geometry"], sort_keys=True)])
    hit = cache_get("stats", key)
    if hit is not None:
        return hit
    if not zone_in_footprint(zone, scene.get("footprint")):
        return None
    url = DATA + "/item/statistics?" + urllib.parse.urlencode(
        [("collection", RADAR), ("item", scene["item"]), ("assets", "vv"), ("assets", "vh")])
    d = http_json(url, zone_feature(zone))
    if "_error" in d:
        raise SourceError("statistics refused (%s): %s" % (d["_error"], d["_detail"]))
    out = (d.get("properties") or {}).get("statistics") or {}
    cache_put("stats", key, out)
    time.sleep(0.2)
    return out


def summarize_radar(scene, zone, raw, min_coverage=0.9):
    """One radar series row. The service averages linear power; decibels are taken from that mean, because the mean
    of per-pixel decibels is biased low by speckle."""
    row = {"date": scene["date"], "item": scene["item"], "platform": scene["platform"], "orbit": scene["orbit"],
           "zone": zone["name"], "usable": False, "reason": "", "coverage": 0.0, "vv": None, "vh": None,
           "vv_db": None, "vh_db": None}
    if raw is None:
        row["reason"] = "zone outside the scene footprint"
        return row
    bands = {name: next((v for k, v in raw.items() if k.split("_")[0] == name), {}) for name in ("vv", "vh")}
    valid = min(b.get("valid_pixels") or 0 for b in bands.values())
    row["coverage"] = round(min(1.0, valid / (zone["acres"] * M2_PER_ACRE / RADAR_RES ** 2)), 3)
    if not valid:
        row["reason"] = "no data over zone"
        return row
    means = {name: index_mean(b) for name, b in bands.items()}
    # Thermal-noise removal can leave a very dark zone at or below zero, which has no decibel value.
    if any(m is None or m <= 0 for m in means.values()):
        row["reason"] = "no positive backscatter"
        return row
    for name, m in means.items():
        row[name] = round(m, 6)
        row[name + "_db"] = round(10 * math.log10(m), 4)
    if row["coverage"] < min_coverage:
        row["reason"] = "covers %.0f%% of zone" % (100 * row["coverage"])
    else:
        row["usable"] = True
    return row


def paired_radar(rows, zone, control):
    """Per pass where both are usable: zone minus control, in dB. Of two slices, the better covered one counts."""
    by = {}
    for r in rows:
        if r["usable"]:
            day = by.setdefault(r["date"], {})
            if r["zone"] not in day or r["coverage"] > day[r["zone"]]["coverage"]:
                day[r["zone"]] = r
    out = []
    for d in sorted(by):
        if zone in by[d] and control in by[d]:
            vh, vv = (by[d][zone][m] - by[d][control][m] for m in ("vh_db", "vv_db"))
            out.append({"date": d, "vh_db": vh, "vv_db": vv, "ratio_db": vh - vv})
    return out


def detect_radar(points, baseline_to, k=3.0, floor=None, persist=None):
    """Runs of passes whose VH/VV ratio, against the control, sits below the baseline band. excess_share holds the drop in dB."""
    floor = RADAR_FLOOR_DB if floor is None else floor
    scenes, days = persist or RADAR_PERSIST
    marks, insides, last = [], {}, None
    for p in points:
        band = baseline_band(points, p["date"], True, baseline_to, metrics=("ratio_db",))
        if band is None:
            marks.append((p, None, None))
            continue
        med, sigma, _ = band["ratio_db"]
        t = k * max(sigma, floor)
        drop = med - p["ratio_db"]
        insides[p["date"]] = drop <= t / 2
        marks.append((p, drop > t, drop))
        last = t
    return {"events": runs_from_marks(marks, insides, scenes, days), "marks": marks, "threshold_db": last,
            "tested": sum(1 for _, f, _ in marks if f is not None)}


def place_radar(first_seen, events):
    """Where a radar flag falls among dated events. A flag can come months after the clearing it answers to, so its
    date is only a latest date: it can put a change before an event, never after one."""
    hi = parse_date(first_seen)
    return ["before %s (%s)" % (label, when) if hi < when else
            "does not show whether the change came before or after %s (%s)" % (label, when)
            for when, label in events]


def cmd_check_radar(a, rows):
    if a.no_control:
        raise ValueError("radar needs a control zone on the same passes (no --no-control): rain moves backscatter")
    if not a.zones:
        raise ValueError("radar series need --zones")
    zones = {z["name"]: z for z in load_zones(a.zones)}
    present = {r["zone"] for r in rows}
    marsh = sorted(n for n in present if zones.get(n, {}).get("type") == "marsh")
    if marsh:
        raise ValueError("radar reads forest zones only; marsh: %s" % ", ".join(marsh))
    orbits = {r["orbit"] for r in rows}
    if len(orbits) != 1:
        raise ValueError("series mixes orbits (%s); read one track" % ", ".join(sorted(orbits)))
    roles = [n for n, z in zones.items() if z["role"] == "control"]
    control = a.control or next((n for n in roles if n in present), None)
    if control not in present:
        raise ValueError("no control zone in %s" % a.series)
    dates = sorted({r["date"] for r in rows if r["usable"]})
    if not dates:
        print("No usable passes in %s; nothing can be said." % a.series)
        return 0
    events = sorted(parse_event(e) for e in (a.event or []))
    baseline_to = parse_date(a.baseline_to) if a.baseline_to else (
        events[0][0] if events else parse_date(dates[len(dates) // 2]))
    orbit = orbits.pop()
    report = {"series": a.series, "collection": RADAR, "orbit": orbit, "control": control,
              "baseline_to": baseline_to.isoformat(), "first_usable": dates[0], "last_usable": dates[-1], "zones": []}
    print("Radar series %s: %d passes %s to %s (UTC), orbit %s. Baseline through %s. Control: %s." % (
        a.series, len(dates), dates[0], dates[-1], orbit, baseline_to, control))
    if events:
        print("Events: " + "; ".join("%s %s" % e for e in events))
    for name in sorted(present - {control} - set(roles)):
        pts = paired_radar(rows, name, control)
        res = detect_radar(pts, baseline_to, k=a.k)
        print("\n== %s (radar): %d paired passes, %d tested against a baseline" % (name, len(pts), res["tested"]))
        if RADAR_VALIDATION == "unvalidated":
            print("   UNVALIDATED (radar flag): not a finding")
        if res["tested"]:
            print("   A flag needs VH/VV to fall more than %.1f dB against the control, on %d passes over %d days." % (
                (res["threshold_db"],) + RADAR_PERSIST))
        else:
            print("   Not enough baseline passes to test anything (need 4 in the band).")
        found = []
        for ev in res["events"]:
            ev = {"by": ev["first_seen"], "last_seen": ev["last_seen"], "scenes": ev["scenes"],
                  "ongoing": ev["ongoing"], "drop_db": round(ev["excess_share"], 2),
                  "placement": place_radar(ev["first_seen"], events)}
            print("   RADAR CHANGE: VH/VV fell about %.1f dB by %s (the change itself may be months older); flagged on "
                  "%d passes to %s%s." % (ev["drop_db"], ev["by"], ev["scenes"], ev["last_seen"],
                                          " (still flagged on the last usable pass)" if ev["ongoing"] else ""))
            for line in ev["placement"]:
                print("   - " + line)
            found.append(ev)
        if res["tested"] and not found:
            print("   No persistent radar change detected through %s. Radar misses real clearings: this is not evidence "
                  "that nothing was cleared." % pts[-1]["date"])
        if a.verbose:
            for p, f, _ in res["marks"]:
                print("     %s vh/vv %+.2f vh %+.2f vv %+.2f dB %s" % (p["date"], p["ratio_db"], p["vh_db"], p["vv_db"],
                                                          "FLAG" if f else "-" if f is None else ""))
        report["zones"].append({"zone": name, "acres": zones.get(name, {}).get("acres"), "points": len(pts),
                                "tested": res["tested"], "threshold_db": res["threshold_db"],
                                "validation": RADAR_VALIDATION, "events": found})
    if a.json_out:
        with open(a.json_out, "w") as fh:
            json.dump(report, fh, indent=1)
        print("\nwrote", a.json_out)
    return 0


def place_among_events(det_event, events):
    """Where an onset window falls among dated permit events."""
    lo = parse_date(det_event["onset_after"]) if det_event["onset_after"] else None
    hi = parse_date(det_event["first_seen"])
    lines = []
    for when, label in events:
        if hi < when:
            lines.append("before %s (%s)" % (label, when.isoformat()))
        elif lo and lo >= when:
            lines.append("after %s (%s)" % (label, when.isoformat()))
        else:
            lines.append("possibly straddling %s (%s): onset window contains it" % (label, when.isoformat()))
    return lines


def parse_event(s):
    if ":" not in s:
        raise ValueError("--event wants DATE:LABEL, got %r" % s)
    d, label = s.split(":", 1)
    return parse_date(d.strip()), label.strip()


# ---------------------------------------------------------------- png (decode, outline, compose)

def png_unfilter(raw, stride, h, bpp):
    rows, prev, i = [], bytearray(stride), 0
    for _ in range(h):
        ft = raw[i]
        line = bytearray(raw[i + 1:i + 1 + stride])
        i += 1 + stride
        for x in range(stride) if ft else ():
            a = line[x - bpp] if x >= bpp else 0
            b = prev[x]
            c = prev[x - bpp] if x >= bpp else 0
            if ft == 1:
                line[x] = (line[x] + a) & 255
            elif ft == 2:
                line[x] = (line[x] + b) & 255
            elif ft == 3:
                line[x] = (line[x] + (a + b) // 2) & 255
            elif ft == 4:
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                line[x] = (line[x] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        rows.append(line)
        prev = line
    return rows


def png_decode(data):
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    pos, idat, w = 8, b"", None
    while pos < len(data):
        n, typ = struct.unpack(">I4s", data[pos:pos + 8])
        chunk = data[pos + 8:pos + 8 + n]
        if typ == b"IHDR":
            w, h, depth, ctype, _, _, interlace = struct.unpack(">IIBBBBB", chunk)
            if depth != 8 or ctype not in (2, 6) or interlace:
                raise ValueError("only 8-bit RGB/RGBA non-interlaced PNG is handled")
        elif typ == b"IDAT":
            idat += chunk
        pos += 12 + n
    bpp = 3 if ctype == 2 else 4
    rows = png_unfilter(zlib.decompress(idat), w * bpp, h, bpp)
    if bpp == 4:
        rows = [bytearray(b for j in range(0, len(r), 4) for b in r[j:j + 3]) for r in rows]
    return w, h, rows


def png_encode(w, h, rows):
    raw = b"".join(b"\x00" + bytes(r) for r in rows)

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def draw_line(rows, w, h, x0, y0, x1, y1, color, width=2):
    n = int(max(abs(x1 - x0), abs(y1 - y0))) + 1
    for i in range(n + 1):
        t = i / n
        x, y = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
        for dx in range(-(width // 2), width - width // 2):
            for dy in range(-(width // 2), width - width // 2):
                xi, yi = int(round(x)) + dx, int(round(y)) + dy
                if 0 <= xi < w and 0 <= yi < h:
                    rows[yi][3 * xi:3 * xi + 3] = bytes(color)


PALETTE = [(255, 230, 0), (0, 230, 255), (255, 80, 200), (120, 255, 90), (255, 140, 0)]


def outline_zones(rows, w, h, box, zones):
    minx, miny, maxx, maxy = box
    for i, z in enumerate(zones):
        color = (255, 255, 255) if z["role"] == "control" else PALETTE[i % len(PALETTE)]
        for poly in polygons(z["geometry"]):
            ring = poly[0]
            pts = [((p[0] - minx) / (maxx - minx) * (w - 1), (maxy - p[1]) / (maxy - miny) * (h - 1)) for p in ring]
            for a, b in zip(pts, pts[1:]):
                draw_line(rows, w, h, a[0], a[1], b[0], b[1], color)


def padded_box(zones, pad):
    b = union_bbox([bbox(z["geometry"]) for z in zones])
    dx, dy = (b[2] - b[0]) * pad, (b[3] - b[1]) * pad
    return [b[0] - dx, b[1] - dy, b[2] + dx, b[3] + dy]


def render_scene(coll, item, box, width):
    lat0 = (box[1] + box[3]) / 2
    height = max(64, int(round(width * (box[3] - box[1]) / ((box[2] - box[0]) * math.cos(math.radians(lat0))))))
    path = "/item/bbox/%.6f,%.6f,%.6f,%.6f/%dx%d.png" % (box[0], box[1], box[2], box[3], width, height)
    q = [("collection", COLLECTIONS[coll]["id"]), ("item", item)]
    if coll == "s2":
        q += [("assets", "visual"), ("asset_bidx", "visual|1,2,3")]
    else:
        # Reflectance 0-0.3 in Collection 2 DN (scale 2.75e-5, offset -0.2).
        q += [("assets", "red"), ("assets", "green"), ("assets", "blue"), ("rescale", "7273,18182")]
    return http_bytes(DATA + path + "?" + urllib.parse.urlencode(q))


# ---------------------------------------------------------------- commands

def cmd_make(a):
    marsh = set(a.marsh or [])
    added = {spec.split("=", 1)[0] for spec in a.add}
    widths = {}
    for spec in a.corridor or []:
        if "=" not in spec:
            raise ValueError("--corridor wants NAME=WIDTH_M")
        name, w = spec.split("=", 1)
        widths[name] = float(w)
        if not math.isfinite(widths[name]) or widths[name] <= 0:
            raise ValueError("--corridor %s: width must be a positive number of metres, got %s" % (name, w))
        if name not in marsh:
            raise ValueError("corridor zones are marsh-only; add --marsh %s" % name)
    # A misspelt name would otherwise leave a marsh zone silently written as forest.
    for name in sorted((marsh | set(widths)) - added):
        raise ValueError("--marsh/--corridor name %s matches no --add zone" % name)
    feats = []
    for spec in a.add:
        if "=" not in spec:
            raise ValueError("--add wants NAME=FILE[#key|@n]")
        name, src = spec.split("=", 1)
        role = "control" if name in (a.control or []) else "target"
        props = {"name": name, "role": role, "source": src}
        if name in widths:
            width = widths[name]
            if width < MIN_MARSH_WIDTH_M:
                print("note: %s corridor width %g m raised to %d m (narrower strips are mostly edge pixels)" % (
                    name, width, MIN_MARSH_WIDTH_M))
                width = MIN_MARSH_WIDTH_M
            geom, length = corridor_geometry(load_geometry(src, allow_line=True), width)
            props.update(type="marsh", corridor={"length_m": round(length, 1), "width_m": width},
                         acres=round(length * width / M2_PER_ACRE, 1))
        else:
            geom = load_geometry(src)
            props["acres"] = round(area_acres(geom), 1)
            if name in marsh:
                props["type"] = "marsh"
                w = equivalent_width_m(area_acres(geom) * M2_PER_ACRE, zone_perimeter_m({"geometry": geom}))
                if w < MIN_MARSH_WIDTH_M - 1e-6:
                    raise ValueError("marsh zone %s is %.0f m wide (equivalent width), under %d m; draw it as a "
                                     "corridor (--corridor) or widen it" % (name, w, MIN_MARSH_WIDTH_M))
        feats.append({"type": "Feature", "properties": props, "geometry": geom})
    out = {"type": "FeatureCollection", "features": feats}
    with open(a.out, "w") as fh:
        json.dump(out, fh)
    for f in feats:
        print("%-16s %-8s %8.1f ac  %s" % (f["properties"]["name"], f["properties"]["role"], f["properties"]["acres"],
                                           f["properties"]["source"]))
    print("wrote", a.out)


# ---------------------------------------------------------------- DIST-ALERT status tiles

def dist_today():
    return datetime.date.today()


def dist_classes(data):
    """Rows of disturbance classes 0-8, None where the product has no data, from one palette PNG tile."""
    try:
        return read_dist_tile(data)
    except (struct.error, zlib.error, IndexError, UnboundLocalError) as e:
        raise SourceError("GIBS tile is damaged or cut short: %s" % e)


def read_dist_tile(data):
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise SourceError("GIBS reply is not a PNG")
    pos, idat, plte = 8, b"", b""
    while pos < len(data):
        n, typ = struct.unpack(">I4s", data[pos:pos + 8])
        chunk = data[pos + 8:pos + 8 + n]
        if typ == b"IHDR":
            w, h, depth, ctype, _, _, interlace = struct.unpack(">IIBBBBB", chunk)
            if (depth, ctype, interlace) != (8, 3, 0):
                raise SourceError("GIBS tile is no longer an 8-bit palette PNG")
        elif typ == b"PLTE":
            plte = chunk
        elif typ == b"IDAT":
            idat += chunk
        pos += 12 + n
    rows = png_unfilter(zlib.decompress(idat), w, h, 1)
    classes = {}
    for i in set().union(*rows):
        color = tuple(plte[3 * i:3 * i + 3])
        if color not in DIST_COLORS:
            raise SourceError("GIBS tile has a color outside the DIST-ALERT legend: %s" % (color,))
        classes[i] = DIST_COLORS[color]
    return [[classes[i] for i in r] for r in rows]


def dist_pixels(zone):
    """{(tile row, tile column): [(y, x), ...]} for the pixels whose centers the zone holds."""
    geom = zone["geometry"]
    x0, y0, x1, y1 = bbox(geom)
    out = {}
    for r in range(int((90 - y1) / DIST_PX), int((90 - y0) / DIST_PX) + 1):
        for k in range(int((x0 + 180) / DIST_PX), int((x1 + 180) / DIST_PX) + 1):
            if point_in_geom(-180 + (k + 0.5) * DIST_PX, 90 - (r + 0.5) * DIST_PX, geom):
                out.setdefault((r // DIST_TILE, k // DIST_TILE), []).append((r % DIST_TILE, k % DIST_TILE))
    return out


def dist_day(day, pixels):
    """{zone: {class: pixels}} for one day, reading each tile once. Class "none" is no data."""
    want = {name: "|".join([day, json.dumps(sorted(px.items()))]) for name, px in pixels.items()}
    out = {name: cache_get("dist", key) for name, key in want.items()}
    todo = [n for n, v in out.items() if v is None]
    tiles = {}
    for t in sorted({t for n in todo for t in pixels[n]}):
        try:
            tiles[t] = dist_classes(http_bytes(DIST_URL % ((day,) + t)))
        except NoTile:
            tiles[t] = None
    settled = (dist_today() - parse_date(day)).days > DIST_SETTLED_DAYS
    for n in todo:
        counts = {}
        for t, px in pixels[n].items():
            for y, x in px:
                v = tiles[t][y][x] if tiles[t] else None
                key = "none" if v is None else str(v)
                counts[key] = counts.get(key, 0) + 1
        out[n] = counts
        if settled:
            cache_put("dist", want[n], counts)
    return out


def dist_confirmed(counts, reading):
    return sum(counts.get(k, 0) for k in DIST_READINGS[reading][0])


def dist_first_alert(days, total):
    """(date, reading) for the first day either reading covers enough of the zone; days is [(date, counts)], oldest
    first. Heavy loss is named when both apply on that day."""
    for d, counts in days:
        for reading, (_, share) in DIST_READINGS.items():
            if dist_confirmed(counts, reading) >= max(DIST_MIN_PIXELS, share * total):
                return d, reading
    return None


def cmd_alerts(a):
    lo, hi = parse_date(a.date_from), parse_date(a.date_to)
    if lo < parse_date(DIST_START):
        raise ValueError("DIST-ALERT starts %s; use --from on or after it" % DIST_START)
    if hi < lo:
        raise ValueError("--to is before --from")
    zones = load_zones(a.zones)
    events = sorted(parse_event(e) for e in (a.event or []))
    pixels = {z["name"]: dist_pixels(z) for z in zones}
    total = {n: sum(len(v) for v in px.values()) for n, px in pixels.items()}
    dates = [(lo + datetime.timedelta(i)).isoformat() for i in range((hi - lo).days + 1)]
    failed, series = {}, {z["name"]: [] for z in zones}

    def one(day):
        try:
            return day, dist_day(day, pixels)
        except SourceError as e:
            failed[day] = str(e)
            return day, None

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, a.workers)) as pool:
        for n, (day, got) in enumerate(pool.map(one, dates), 1):
            for name, counts in (got or {}).items():
                if set(counts) - {"none"}:
                    series[name].append((day, counts))
            if n % 200 == 0:
                print("  %d/%d days (%s)" % (n, len(dates), day), file=sys.stderr)

    control = next((z["name"] for z in zones if z["role"] == "control"), None)
    ctl_alert = dist_first_alert(series[control], total[control]) if control else None
    ctl_days = dict(series[control]) if control else {}
    report = {"source": "OPERA DIST-ALERT vegetation status via NASA GIBS", "from": a.date_from, "to": a.date_to,
              "control": control, "control_alerted_by": ctl_alert and ctl_alert[0], "failed_days": sorted(failed), "zones": []}
    print("OPERA DIST-ALERT vegetation status, %s to %s. Control: %s." % (a.date_from, a.date_to, control or "none"))
    if DIST_VALIDATION == "unvalidated":
        print("UNVALIDATED: a pointer, not a finding. Check every reading by eye with `pair` before using it.")
    if events:
        print("Events: " + "; ".join("%s %s" % (d, label) for d, label in events))
    for z in zones:
        name, days, n = z["name"], series[z["name"]], total[z["name"]]
        if z["role"] == "control":
            continue
        first = dist_first_alert(days, n)
        row = {"zone": name, "acres": z["acres"], "pixels": n, "days_with_data": len(days), "alerted_by": first and first[0],
               "reading": first and first[1], "validation": DIST_VALIDATION, "share": None, "control_share": None, "at_start": False, "placement": []}
        print("\n== %s: %d pixels of 30 m; %d of %d days have data" % (name, n, len(days), len(dates)))
        if z["type"] == "marsh":
            print("   UNVALIDATED here: this reading was not tested in marsh.")
        if n < DIST_MIN_PIXELS:
            print("   The zone is too small to alert: %d pixels, and %d are needed." % (n, DIST_MIN_PIXELS))
        elif first:
            when, reading = first
            row.update(share=dist_confirmed(dict(days)[when], reading) / n, at_start=when == days[0][0],
                       placement=place_radar(when, events))
            line = "   ALERT: %s on %.0f%% of the zone by %s" % (DIST_WORDS[reading], 100 * row["share"], when)
            if when in ctl_days:
                row["control_share"] = dist_confirmed(ctl_days[when], reading) / total[control]
                line += " (control %.0f%%)" % (100 * row["control_share"])
            print(line + ".")
            print("   The loss itself is older: confirmation takes several passes.")
            if row["at_start"]:
                print("   It was already alerted on the first day read, so it may predate %s." % a.date_from)
            if ctl_alert:
                print("   Caution: the control is alerted too (by %s): look for a storm, fire or drought." % ctl_alert[0])
            for line in row["placement"]:
                print("   - " + line)
            print("   Latest reading %s: confirmed heavy loss on %.0f%%, any confirmed loss on %.0f%%." % (
                (days[-1][0],) + tuple(100 * dist_confirmed(days[-1][1], r) / n for r in ("heavy", "any"))))
        elif days:
            print("   No confirmed alert through %s. This is not evidence that nothing was cleared." % days[-1][0])
        else:
            print("   No data; nothing can be said.")
        if a.verbose:
            prev = None
            for d, counts in days:
                if counts != prev:
                    print("     %s %s" % (d, " ".join("%s:%d" % kv for kv in sorted(counts.items()))))
                prev = counts
        report["zones"].append(row)
    if a.json_out:
        with open(a.json_out, "w") as fh:
            json.dump(report, fh, indent=1)
        print("\nwrote", a.json_out)
    if failed:
        print("\n%d day%s failed at the source (%s); rerun the same command to retry only those." % (
            len(failed), "" if len(failed) == 1 else "s", sorted(failed.items())[0][1][:120]))
        return 2


def cmd_zones(a):
    zones = load_zones(a.file)
    for z in zones:
        b = bbox(z["geometry"])
        print("%-16s %-8s %-6s %8.1f ac  bbox %.5f,%.5f,%.5f,%.5f  ~%d S2 px, ~%d Landsat px" % (
            z["name"], z["role"], z["type"], z["acres"], b[0], b[1], b[2], b[3],
            z["acres"] * M2_PER_ACRE / 100, z["acres"] * M2_PER_ACRE / 900))
        if z["type"] == "marsh":
            print("  outside \u2264 %.0f%%" % (100 * outside_share_bound(z)))
        if z["acres"] * M2_PER_ACRE / 900 < 20:
            print("  note: under 20 Landsat pixels; use --collection s2 or treat Landsat results as coarse")


def cmd_scenes(a):
    zones = load_zones(a.zones)
    box = union_bbox([bbox(z["geometry"]) for z in zones])
    scenes = search_scenes(a.collection, box, a.date_from, a.date_to, a.max_cloud)
    if a.json:
        print(json.dumps(scenes, indent=1))
        return
    if a.collection == RADAR:
        for s in scenes:
            print("%s  %-11s %-14s %s" % (s["date"], s["platform"], s["orbit"], s["item"]))
        print("%d scenes (%s)" % (len(scenes), RADAR))
        return
    for s in scenes:
        print("%s  %-10s cloud %5.1f  %s" % (s["date"], s["platform"], s["cloud"] or 0, s["item"]))
    print("%d scenes (%s, scene cloud < %s%%)" % (len(scenes), COLLECTIONS[a.collection]["id"], a.max_cloud))


def cmd_series(a):
    zones = load_zones(a.zones)
    radar = a.collection == RADAR
    if radar:
        if any(z["type"] == "marsh" for z in zones):
            raise ValueError("radar reads forest zones only: in marsh, water level moves backscatter too")
        small = [z["name"] for z in zones if z["acres"] < RADAR_MIN_ACRES]
        zones = [z for z in zones if z["acres"] >= RADAR_MIN_ACRES]
        if small:
            print("skipped, under %.0f ac (speckle does not average out): %s" % (RADAR_MIN_ACRES, ", ".join(small)),
                  file=sys.stderr)
        if not zones:
            raise ValueError("no zone is large enough for radar")
    elif a.collection != "s2" and any(z["type"] == "marsh" for z in zones):
        # The marsh indicators are written for Sentinel-2 band names and its 10 m pixels.
        raise ValueError("marsh zones need --collection s2")
    box = union_bbox([bbox(z["geometry"]) for z in zones])
    scenes = search_scenes(a.collection, box, a.date_from, a.date_to, a.max_cloud)
    if radar:
        track, scenes, counts = choose_track(scenes, zones, a.orbit)
        print("orbit %s (passes per orbit: %s)" % (track, ", ".join("%s %d" % kv for kv in sorted(counts.items()))))
    elif a.orbit:
        raise ValueError("--orbit applies to %s only" % RADAR)
    print("%d scenes to read for %d zones" % (len(scenes), len(zones)), file=sys.stderr)
    jobs = [(sc, z) for sc in scenes for z in zones]

    def one(job):
        sc, z = job
        if radar:
            try:
                return summarize_radar(sc, z, fetch_radar_stats(sc, z), a.min_coverage), False
            except SourceError as e:
                return dict(summarize_radar(sc, z, None), reason="source failed: %s" % str(e)[:120]), True
        try:
            return gate(summarize(sc, z, fetch_stats(sc, z)), a.min_coverage, a.min_clear), False
        except SourceError as e:
            # One bad scene must not end a run of hundreds; it is left uncached, so a rerun retries it.
            row = summarize(sc, z, {})
            row["reason"] = "source failed: %s" % str(e)[:120]
            return row, True

    rows, failed = [], 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, a.workers)) as pool:
        for n, (row, bad) in enumerate(pool.map(one, jobs), 1):
            rows.append(row)
            failed += bad
            if n % (10 * len(zones)) == 0:
                print("  %d/%d scenes (%s)" % (n // len(zones), len(scenes), row["date"]), file=sys.stderr)
    write_series(rows, a.out)
    usable = {}
    for r in rows:
        usable.setdefault(r["zone"], [0, 0])
        usable[r["zone"]][1] += 1
        usable[r["zone"]][0] += r["usable"]
    for z, (u, n) in usable.items():
        print("%-16s %d usable of %d scenes" % (z, u, n))
    print("wrote", a.out)
    if failed:
        print("%d scene-zone reads failed at the source; rerun the same command to retry only those." % failed)
        return 2


def smallest_line(label, mda):
    return ("   Smallest %s both tests would catch: about %.0f ac on the last tested scene (%s); "
            "%.0f-%.0f ac across tested scenes." % ((label,) + (mda[0], mda[1], mda[2], mda[3])))


def check_marsh_zone(a, rows, name, zone, control, baseline_to, events):
    """Print one marsh zone's block and return its JSON entry.

    The marsh persistence rules are frozen in MARSH_PERSIST, so --persist and --min-days do not apply.
    """
    acres = zone["acres"]
    pts = paired_marsh(rows, name, control)
    res = detect_marsh(pts, control, baseline_to, k=a.k)
    zr = {"zone": name, "type": "marsh", "acres": acres, "control": control, "points": len(pts),
          "tested": res["tested"]}
    print()
    print("== %s (marsh, %.1f ac): %d paired scenes, %d tested against a baseline" % (
        name, acres, len(pts), res["tested"]))
    # Neither marsh flag is validated, so each type says so under the heading, event or no event.
    unvalidated = [kind for kind in MARSH_KINDS if res[kind]["validation"] != "exploratory"]
    for kind in unvalidated:
        print("   UNVALIDATED (%s flag): not a finding" % kind)
    zr["unvalidated"] = unvalidated
    mda = {k: min_detectable_marsh(pts, control, baseline_to, acres, k, k=a.k) for k in MARSH_KINDS}
    for kind, label in (("fill", "fill"), ("water", "new open water"), ("land", "new land (water loss)")):
        if mda[kind] is not None:
            print(smallest_line(label, mda[kind]))
    zr["min_detectable_acres"] = {k: None if v is None else {
        "last": round(v[0], 1), "last_date": v[1], "range": [round(v[2], 1), round(v[3], 1)]}
        for k, v in mda.items()}
    if res["tested"] == 0:
        print("   Not enough baseline scenes to test anything (need 4 in the band).")
    for kind, headline, noun in (("fill", "FILL-LIKE CHANGE", "fill"), ("water", "NEW OPEN WATER", "open water"),
                                 ("land", "NEW LAND (water loss)", "land where the baseline had water")):
        block = res[kind]
        for i, ev in enumerate(block["events"]):
            est = ev["excess_share"] * acres
            where = place_among_events(ev, events)
            print("   %s: began after %s (last scene inside the baseline band) and by %s; flagged on %d scenes "
                  "to %s%s." % (headline, ev["onset_after"] or "the start of the series", ev["first_seen"],
                                ev["scenes"], ev["last_seen"],
                                " (still flagged on the last usable scene)" if ev["ongoing"] else ""))
            if ev["last_unflagged"] and ev["last_unflagged"] != ev["onset_after"]:
                print("   %s was already departing from the band but below the flag." % ev["last_unflagged"])
            print("   Roughly %.0f ac (%.0f%% of the zone) read as %s beyond the baseline." % (
                est, 100 * ev["excess_share"], noun))
            for line in where:
                print("   - " + line)
            block["events"][i] = dict(ev, acres_est=est, placement=where)
        zr[kind] = {"events": block["events"], "validation": block["validation"]}
    for b in res["burn_like"]:
        print("   burn-like departure (NBR drop without SWIR-bright bare) %s to %s, %d %s: not flagged" % (
            b["first_seen"], b["last_seen"], b["scenes"], "scene" if b["scenes"] == 1 else "scenes"))
    zr["burn_like"] = res["burn_like"]
    if not any(res[kind]["events"] for kind in MARSH_KINDS) and res["tested"]:
        print("   No persistent fill, open-water or land change detected through %s." % (
            pts[-1]["date"] if pts else "-"))
    if a.verbose:
        for p, fl in res["marks"]:
            print("     %s fill %+.3f water %+.3f %s" % (p["date"], p["fill_share"], p["water_share"],
                  "-" if fl is None else " ".join(k.upper() for k in MARSH_KINDS if fl[k])))
    return zr


def check_zone_types(rows, zones, used):
    """Refuse a series whose zones were read under a different zone type than --zones now gives them."""
    has_column = bool(rows) and "water_share" in rows[0]
    for name in used:
        mine = [r for r in rows if r["zone"] == name]
        series_marsh = any(r.get("water_share") is not None for r in mine)
        # Marsh rows never carry the lt06 histogram share, so it marks a forest row.
        series_forest = any(r.get("ndvi_lt06") is not None for r in mine)
        is_marsh = zones.get(name, {}).get("type") == "marsh"
        # A marsh zone masked on every scene has no marsh values; it counts as marsh unless the series
        # shows forest rows or has no marsh columns at all.
        if (series_marsh and not is_marsh) or (is_marsh and not series_marsh and (series_forest or not has_column)):
            raise ValueError("zone %s: series and --zones disagree on its type; rerun series with this zones file"
                             % name)


def cmd_check(a):
    rows = read_series(a.series)
    if rows and "vh_db" in rows[0]:
        return cmd_check_radar(a, rows)
    if not a.zones and rows and "water_share" in rows[0]:
        raise ValueError("marsh series need --zones")
    zones = {z["name"]: z for z in load_zones(a.zones)} if a.zones else {}
    role_controls = {n for n, z in zones.items() if z["role"] == "control"}
    # One control per zone type: a named control serves its own type, and each other type takes its first
    # control. A marsh zone is never differenced against a forest control or the reverse.
    controls = {}
    for ztype in ZONE_TYPES:
        if a.control and zones.get(a.control, {"type": "forest"})["type"] == ztype:
            controls[ztype] = a.control
        elif not a.no_control:
            firsts = [n for n, z in zones.items() if z["role"] == "control" and z["type"] == ztype]
            controls[ztype] = firsts[0] if firsts else None
        else:
            controls[ztype] = None
    present = {r["zone"] for r in rows}
    names = sorted(present - {v for v in controls.values() if v} - role_controls)
    marsh_names = [n for n in names if zones.get(n, {}).get("type") == "marsh"]
    if marsh_names and len(marsh_names) == len(names):
        # A marsh-only run is never differenced against a forest control, so none is resolved or reported.
        controls["forest"] = None
    if marsh_names and (a.no_control or not controls["marsh"]):
        raise ValueError("marsh zones need a control marsh on the same scenes (no --no-control)")
    if a.zones:
        check_zone_types(rows, zones, [n for n in names + sorted(v for v in controls.values() if v) if n in present])
    control = controls["forest"]
    for ztype in ("forest", "marsh"):
        cn = controls[ztype]
        # A control of a type with no targets in the series is not required to be in it.
        needed = len(marsh_names) < len(names) or not names if ztype == "forest" else bool(marsh_names)
        if cn and cn not in present and (needed or cn == a.control):
            raise ValueError("control zone %r is not in %s (zones: %s)" % (cn, a.series, ", ".join(sorted(present))))
    events = sorted(parse_event(e) for e in (a.event or []))
    usable_dates = sorted({r["date"] for r in rows if r["usable"]})
    if not usable_dates:
        print("No usable scenes in %s; nothing can be said." % a.series)
        return 0
    baseline_to = parse_date(a.baseline_to) if a.baseline_to else (
        min(e[0] for e in events) if events else parse_date(usable_dates[len(usable_dates) // 2]))
    report = {"series": a.series, "control": control,
              "baseline_to": baseline_to.isoformat(),
              "first_usable": usable_dates[0], "last_usable": usable_dates[-1], "zones": []}
    if marsh_names:
        if len(marsh_names) == len(names):
            print("Series %s: usable scenes %s to %s. Baseline through %s. Controls: marsh %s." % (
                a.series, usable_dates[0], usable_dates[-1], baseline_to, controls["marsh"]))
        else:
            print("Series %s: usable scenes %s to %s. Baseline through %s. Controls: forest %s, marsh %s." % (
                a.series, usable_dates[0], usable_dates[-1], baseline_to,
                control or "none (same season, earlier years)", controls["marsh"]))
    else:
        print("Series %s: usable scenes %s to %s. Baseline through %s. Control: %s." % (
            a.series, usable_dates[0], usable_dates[-1], baseline_to, control or "none (same season, earlier years)"))
    if events:
        print("Events: " + "; ".join("%s %s" % (d, l) for d, l in events))
    for name in names:
        if name in marsh_names:
            report["zones"].append(check_marsh_zone(a, rows, name, zones[name], controls["marsh"], baseline_to,
                                                    events))
            continue
        pts = paired(rows, name, control)
        res = detect(pts, control, baseline_to, k=a.k, persist=a.persist, min_days=a.min_days)
        acres = zones.get(name, {}).get("acres")
        mda = min_detectable(pts, control, baseline_to, acres, k=a.k) if acres else None
        zr = {"zone": name, "acres": acres, "points": len(pts), "tested": res["tested"], "events": []}
        print()
        print("== %s%s: %d paired scenes, %d tested against a baseline" % (
            name, " (%.1f ac)" % acres if acres else "", len(pts), res["tested"]))
        if mda is not None:
            print("   Smallest clearing both tests would catch: about %.0f ac on the last tested scene (%s); "
                  "%.0f-%.0f ac across tested scenes (leaf-off needs more)." % mda)
            zr["min_detectable_acres"] = {"last": round(mda[0], 1), "last_date": mda[1],
                                          "range": [round(mda[2], 1), round(mda[3], 1)]}
        if res["tested"] == 0:
            print("   Not enough baseline scenes to test anything (need 4 in the band).")
        for ev in res["events"]:
            est = ev["excess_share"] * acres if acres else None
            where = place_among_events(ev, events)
            print("   CHANGE: began after %s (last scene inside the baseline band) and by %s; flagged on %d scenes "
                  "to %s%s." % (ev["onset_after"] or "the start of the series", ev["first_seen"], ev["scenes"],
                                ev["last_seen"], " (still flagged on the last usable scene)" if ev["ongoing"] else ""))
            if ev["last_unflagged"] and ev["last_unflagged"] != ev["onset_after"]:
                print("   %s was already departing from the band but below the flag." % ev["last_unflagged"])
            if est is not None:
                print("   Roughly %.0f ac (%.0f%% of the zone) read as low-NDVI beyond the baseline." % (
                    est, 100 * ev["excess_share"]))
            for line in where:
                print("   - " + line)
            zr["events"].append(dict(ev, acres_est=est, placement=where))
        if not res["events"] and res["tested"]:
            print("   No persistent change detected through %s." % (pts[-1]["date"] if pts else "-"))
        if a.verbose:
            for p, f, excess in res["marks"]:
                print("     %s ndvi %+.3f lt06 %+.3f %s" % (p["date"], p["ndvi_mean"], p["ndvi_lt06"],
                                                         "FLAG" if f else ("-" if f is None else "")))
        report["zones"].append(zr)
    if a.json_out:
        with open(a.json_out, "w") as fh:
            json.dump(report, fh, indent=1, default=str)
        print("\nwrote", a.json_out)
    return 0


def cmd_render(a):
    zones = load_zones(a.zones)
    box = padded_box(zones, a.pad)
    png = render_scene(a.collection, a.item, box, a.width)
    w, h, rows = png_decode(png)
    outline_zones(rows, w, h, box, zones)
    with open(a.out, "wb") as fh:
        fh.write(png_encode(w, h, rows))
    print("wrote %s (%dx%d, bbox %.5f,%.5f,%.5f,%.5f; outlines: %s; control in white)" % (
        a.out, w, h, box[0], box[1], box[2], box[3], ", ".join(z["name"] for z in zones)))


def cmd_pair(a):
    zones = load_zones(a.zones)
    box = padded_box(zones, a.pad)
    panels = []
    for item in (a.before, a.after):
        w, h, rows = png_decode(render_scene(a.collection, item, box, a.width))
        outline_zones(rows, w, h, box, zones)
        panels.append((w, h, rows))
    gap = 12
    W = panels[0][0] + gap + panels[1][0]
    H = max(panels[0][1], panels[1][1])
    out = []
    for y in range(H):
        line = bytearray()
        for j, (w, h, rows) in enumerate(panels):
            line += rows[y] if y < h else bytearray(3 * w)
            if j == 0:
                line += bytearray(b"\xff" * 3 * gap)
        out.append(line)
    with open(a.out, "wb") as fh:
        fh.write(png_encode(W, H, out))
    print("wrote %s: left %s, right %s" % (a.out, a.before, a.after))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("make")
    m.add_argument("--add", action="append", required=True)
    m.add_argument("--control", action="append")
    m.add_argument("--marsh", action="append", metavar="NAME", help="zone is marsh (repeatable)")
    m.add_argument("--corridor", action="append", metavar="NAME=WIDTH_M",
                   help="buffer NAME's line into a marsh corridor (repeatable)")
    m.add_argument("--out", required=True)
    z = sub.add_parser("zones")
    z.add_argument("file")
    for name in ("scenes", "series"):
        s = sub.add_parser(name)
        s.add_argument("--zones", required=True)
        s.add_argument("--from", dest="date_from", required=True)
        s.add_argument("--to", dest="date_to", default=datetime.date.today().isoformat())
        s.add_argument("--collection", choices=sorted(COLLECTIONS) + [RADAR], default="s2")
        s.add_argument("--max-cloud", type=float, default=60)
        if name == "series":
            s.add_argument("--out", required=True)
            s.add_argument("--orbit", metavar="DIRECTION:N",
                           help="Sentinel-1 track, e.g. ascending:165 (default: the one with most passes)")
            s.add_argument("--min-coverage", type=float, default=0.9)
            s.add_argument("--min-clear", type=float, default=0.9)
            s.add_argument("--workers", type=int, default=6, help="parallel requests (be polite: 6 or fewer)")
        else:
            s.add_argument("--json", action="store_true")
    c = sub.add_parser("check")
    c.add_argument("--series", required=True)
    c.add_argument("--zones")
    c.add_argument("--control")
    c.add_argument("--no-control", action="store_true", help="compare with the same season of earlier years instead")
    c.add_argument("--event", action="append")
    c.add_argument("--baseline-to")
    c.add_argument("--k", type=float, default=3.0)
    c.add_argument("--persist", type=int, default=2)
    c.add_argument("--min-days", type=int, default=10)
    c.add_argument("--json-out")
    c.add_argument("--verbose", action="store_true")
    d = sub.add_parser("alerts")
    d.add_argument("--zones", required=True)
    d.add_argument("--from", dest="date_from", default=DIST_START)
    d.add_argument("--to", dest="date_to", default=datetime.date.today().isoformat())
    d.add_argument("--event", action="append")
    d.add_argument("--workers", type=int, default=6, help="parallel requests (be polite: 6 or fewer)")
    d.add_argument("--json-out")
    d.add_argument("--verbose", action="store_true", help="print the class counts each time they change")
    for name in ("render", "pair"):
        r = sub.add_parser(name)
        r.add_argument("--zones", required=True)
        r.add_argument("--collection", choices=sorted(COLLECTIONS), default="s2")
        r.add_argument("--out", required=True)
        r.add_argument("--pad", type=float, default=0.25)
        r.add_argument("--width", type=int, default=900)
        if name == "render":
            r.add_argument("--item", required=True)
        else:
            r.add_argument("--before", required=True)
            r.add_argument("--after", required=True)
    a = p.parse_args(argv)
    try:
        return {"make": cmd_make, "zones": cmd_zones, "scenes": cmd_scenes, "series": cmd_series,
                "check": cmd_check, "alerts": cmd_alerts, "render": cmd_render, "pair": cmd_pair}[a.cmd](a) or 0
    except SourceError as e:
        print("source failed: %s" % e, file=sys.stderr)
        return 2
    except (ValueError, KeyError, OSError) as e:
        print("bad input: %s" % e, file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
