#!/usr/bin/env python3
"""Was land cleared before its permits? A vegetation time series over named zones, set against permit dates.

Usage:
  clearing.py make --add W1=review-area.json#w1_lonlat --add control=forest.geojson --control control --out zones.geojson
  clearing.py zones zones.geojson
  clearing.py scenes  --zones zones.geojson --from 2024-01-01 --to 2026-12-05 [--collection s2|landsat]
  clearing.py series  --zones zones.geojson --from 2024-01-01 --to 2026-12-05 [--collection s2|landsat] --out series.csv
  clearing.py check   --series series.csv --zones zones.geojson [--control control] \
                      --event 2025-10-08:"Corps PJD" --event 2026-10-07:"CSW NOI dated" [--baseline-to 2026-06-30]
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

What it can and cannot show: canopy loss and bare ground at 10-30 m. It cannot show fill, grading depth, stump
removal or who did the work, and it does not decide whether a permit was needed. Exit status: 0 ran, 2 a source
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
# Sentinel-2 L2A scene classification. 0 is no data; 7 (unclassified) is often thin cloud, so not clear.
SCL_CLEAR = {4: "veg", 5: "bare", 6: "water"}
SCL_CLOUD = {3, 8, 9, 10}  # shadow, cloud medium, cloud high, cirrus
EARTH_R = 6371008.8
M2_PER_ACRE = 4046.8564224


class SourceError(Exception):
    pass


# ---------------------------------------------------------------- geometry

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


def load_geometry(spec):
    """FILE, FILE#key (a dict key holding a [lon, lat] list or GeoJSON) or FILE@n (the n-th feature)."""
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
    polygons(d)
    return d


def load_zones(path):
    with open(path) as fh:
        d = json.load(fh)
    zones = []
    for f in d.get("features", []):
        name = (f.get("properties") or {}).get("name")
        if not name:
            raise ValueError("every zone needs properties.name")
        zones.append({"name": name, "role": (f.get("properties") or {}).get("role", "target"),
                      "geometry": f["geometry"], "acres": area_acres(f["geometry"])})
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
    body = {"collections": [COLLECTIONS[coll]["id"]], "bbox": box,
            "datetime": "%sT00:00:00Z/%sT23:59:59Z" % (date_from, date_to),
            "query": {"eo:cloud_cover": {"lt": max_cloud}},
            "sortby": [{"field": "properties.datetime", "direction": "asc"}], "limit": 200}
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
    if coll == "s2":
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


def index_expressions(scene):
    k2 = 2 * offset_dn(scene)
    k = "%+.4f" % k2
    if scene["collection"] == "s2":
        return ["(B08-B04)/(B08+B04%s)" % k, "(B08-B12)/(B08+B12%s)" % k]
    return ["(nir08-red)/(nir08+red%s)" % k, "(nir08-swir22)/(nir08+swir22%s)" % k]


def stats_url(scene, params):
    q = [("collection", COLLECTIONS[scene["collection"]]["id"]), ("item", scene["item"])] + params
    return DATA + "/item/statistics?" + urllib.parse.urlencode(q)


def fetch_stats(scene, zone):
    """Index and class statistics for one scene and zone, from cache when present."""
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
    """Pixel counts by class name from a categorical histogram."""
    counts = {"veg": 0, "bare": 0, "water": 0, "cloud": 0, "other": 0}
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
            counts[SCL_CLEAR.get(v, "cloud" if v in SCL_CLOUD else "other")] += n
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


def summarize(scene, zone, raw):
    """One series row. usable=False rows stay in the series, with the reason, so gaps are visible."""
    res = COLLECTIONS[scene["collection"]]["class_res"]
    expected = zone["acres"] * M2_PER_ACRE / (res * res)
    row = {"date": scene["date"], "item": scene["item"], "platform": scene["platform"], "zone": zone["name"],
           "scene_cloud": scene.get("cloud"), "coverage": 0.0, "clear": 0.0, "veg": None, "bare_class": None,
           "water": None, "ndvi_mean": None, "ndvi_median": None, "ndvi_lt04": None, "ndvi_lt06": None,
           "nbr_mean": None, "usable": False, "reason": ""}
    counts = classify_histogram(scene["collection"], raw.get("classes"))
    valid = sum(counts.values())
    row["coverage"] = round(min(1.0, valid / expected), 3) if expected else 0.0
    if raw.get("outside"):
        row["reason"] = "zone outside or on the edge of the scene footprint"
        return row
    if not valid:
        row["reason"] = "no data over zone"
        return row
    clear = counts["veg"] + counts["bare"] + counts["water"]
    row["clear"] = round(clear / valid, 3)
    if scene["collection"] == "s2":
        row["veg"] = round(counts["veg"] / valid, 3)
        row["bare_class"] = round(counts["bare"] / valid, 3)
    row["water"] = round(counts["water"] / valid, 3)
    idx = raw.get("indices") or {}
    names = list(idx)
    if len(names) >= 2:
        nd, nb = idx[names[0]], idx[names[1]]
        row["ndvi_mean"] = round(nd["mean"], 4)
        row["ndvi_median"] = round(nd.get("median", nd["mean"]), 4)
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
    elif row["ndvi_mean"] is None:
        row["reason"] = "no index statistics"
    else:
        row["usable"] = True
    return row


FIELDS = ["date", "item", "platform", "zone", "usable", "reason", "coverage", "clear", "veg", "bare_class", "water",
          "ndvi_mean", "ndvi_median", "ndvi_lt04", "ndvi_lt06", "nbr_mean", "scene_cloud"]


def write_series(rows, path):
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS, extrasaction="ignore")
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


def baseline_band(points, when, control, baseline_to, window_days=45):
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
    for m in METRICS:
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
    raw = zlib.decompress(idat)
    stride = w * bpp
    rows, prev, i = [], bytearray(stride), 0
    for _ in range(h):
        ft = raw[i]
        line = bytearray(raw[i + 1:i + 1 + stride])
        i += 1 + stride
        for x in range(stride):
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
    feats = []
    for spec in a.add:
        if "=" not in spec:
            raise ValueError("--add wants NAME=FILE[#key|@n]")
        name, src = spec.split("=", 1)
        geom = load_geometry(src)
        role = "control" if name in (a.control or []) else "target"
        feats.append({"type": "Feature", "properties": {"name": name, "role": role, "source": src,
                                                        "acres": round(area_acres(geom), 1)}, "geometry": geom})
    out = {"type": "FeatureCollection", "features": feats}
    with open(a.out, "w") as fh:
        json.dump(out, fh)
    for f in feats:
        print("%-16s %-8s %8.1f ac  %s" % (f["properties"]["name"], f["properties"]["role"], f["properties"]["acres"],
                                           f["properties"]["source"]))
    print("wrote", a.out)


def cmd_zones(a):
    zones = load_zones(a.file)
    for z in zones:
        b = bbox(z["geometry"])
        print("%-16s %-8s %8.1f ac  bbox %.5f,%.5f,%.5f,%.5f  ~%d S2 px, ~%d Landsat px" % (
            z["name"], z["role"], z["acres"], b[0], b[1], b[2], b[3],
            z["acres"] * M2_PER_ACRE / 100, z["acres"] * M2_PER_ACRE / 900))
        if z["acres"] * M2_PER_ACRE / 900 < 20:
            print("  note: under 20 Landsat pixels; use --collection s2 or treat Landsat results as coarse")


def cmd_scenes(a):
    zones = load_zones(a.zones)
    box = union_bbox([bbox(z["geometry"]) for z in zones])
    scenes = search_scenes(a.collection, box, a.date_from, a.date_to, a.max_cloud)
    if a.json:
        print(json.dumps(scenes, indent=1))
        return
    for s in scenes:
        print("%s  %-10s cloud %5.1f  %s" % (s["date"], s["platform"], s["cloud"] or 0, s["item"]))
    print("%d scenes (%s, scene cloud < %s%%)" % (len(scenes), COLLECTIONS[a.collection]["id"], a.max_cloud))


def cmd_series(a):
    zones = load_zones(a.zones)
    box = union_bbox([bbox(z["geometry"]) for z in zones])
    scenes = search_scenes(a.collection, box, a.date_from, a.date_to, a.max_cloud)
    print("%d scenes to read for %d zones" % (len(scenes), len(zones)), file=sys.stderr)
    jobs = [(sc, z) for sc in scenes for z in zones]

    def one(job):
        sc, z = job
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


def cmd_check(a):
    rows = read_series(a.series)
    zones = {z["name"]: z for z in load_zones(a.zones)} if a.zones else {}
    control = a.control
    if control is None and not a.no_control:
        controls = [n for n, z in zones.items() if z["role"] == "control"]
        control = controls[0] if controls else None
    present = {r["zone"] for r in rows}
    if control and control not in present:
        raise ValueError("control zone %r is not in %s (zones: %s)" % (control, a.series, ", ".join(sorted(present))))
    names = sorted(present - {control} - {n for n, z in zones.items() if z["role"] == "control"})
    events = sorted(parse_event(e) for e in (a.event or []))
    usable_dates = sorted({r["date"] for r in rows if r["usable"]})
    if not usable_dates:
        print("No usable scenes in %s; nothing can be said." % a.series)
        return 0
    baseline_to = parse_date(a.baseline_to) if a.baseline_to else (
        min(e[0] for e in events) if events else parse_date(usable_dates[len(usable_dates) // 2]))
    report = {"series": a.series, "control": control, "baseline_to": baseline_to.isoformat(),
              "first_usable": usable_dates[0], "last_usable": usable_dates[-1], "zones": []}
    print("Series %s: usable scenes %s to %s. Baseline through %s. Control: %s." % (
        a.series, usable_dates[0], usable_dates[-1], baseline_to, control or "none (same season, earlier years)"))
    if events:
        print("Events: " + "; ".join("%s %s" % (d, l) for d, l in events))
    for name in names:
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
    m.add_argument("--out", required=True)
    z = sub.add_parser("zones")
    z.add_argument("file")
    for name in ("scenes", "series"):
        s = sub.add_parser(name)
        s.add_argument("--zones", required=True)
        s.add_argument("--from", dest="date_from", required=True)
        s.add_argument("--to", dest="date_to", default=datetime.date.today().isoformat())
        s.add_argument("--collection", choices=sorted(COLLECTIONS), default="s2")
        s.add_argument("--max-cloud", type=float, default=60)
        if name == "series":
            s.add_argument("--out", required=True)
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
                "check": cmd_check, "render": cmd_render, "pair": cmd_pair}[a.cmd](a) or 0
    except SourceError as e:
        print("source failed: %s" % e, file=sys.stderr)
        return 2
    except (ValueError, KeyError, OSError) as e:
        print("bad input: %s" % e, file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
