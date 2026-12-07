#!/usr/bin/env python3
"""Flaring and night lights at a site: EOG annual flare volumes and NASA Black Marble radiance, keyless.

Usage:
  nightlights.py files                                    # the EOG annual files, their sizes, whether cached
  nightlights.py flares --near 29.7712,-93.3346 [--radius-km 5] [--match-km 1.0] [--out flares.csv]
  nightlights.py layers                                   # GIBS Black Marble layers and their date ranges
  nightlights.py radiance (--zones zones.geojson | --near LAT,LON [--radius-km 1] [--ring 2,5] [--control-near LAT,LON])
                          --from 2019-01-01 [--to DATE] [--step-days 8] [--layer snpp|noaa20|noaa21] --out series.csv
  nightlights.py summary  --series series.csv [--by month|year] [--control NAME] [--event 2022-03-01:"first cargo"]

Flaring: the Earth Observation Group (Payne Institute, Colorado School of Mines) publishes one spreadsheet per
year (2012-2016 in one file) listing every flare site its VIIRS Nightfire processing found, with the year's flared
volume in billion cubic metres (BCM), detection frequency and clear-sky observations, split into upstream, refinery
and LNG / gas-processing sheets. Site IDs change from year to year, so `flares` follows a facility by distance:
rows within --match-km of one another (about one VIIRS M-band pixel and a half) are one site. A year in which no
row falls in a site is reported as "not in catalog", never as zero: below the detection limit, cloud, or a
catalog change all look the same. 2012-2016 used a different calibration slope (0.0298) from 2017-2024
(0.029353); the output marks the break. EOG's newer MYC25Q4 series (2012-2025) is upstream only and is a separate
series; do not splice it onto these numbers.

Night lights: NASA's Black Marble daily product (VNP46A2, gap-filled BRDF-corrected DNB radiance) as served by
GIBS, keyless. GIBS renders it as grey levels through a published 180-step colormap (0 to 38.2 nW/cm2/sr and a
top bin for everything brighter); `radiance` reverses that map, so each pixel is a radiance bin, not a value, and
pixels in the top bin are saturated (reported as >=38.2). The gap-filled layer repeats the last good retrieval
under cloud and the image carries no quality flag, so `summary` reports monthly or yearly medians, never a daily
change.

Caches everything under ~/.cache/bayou/night-lights/ (an image for a past date does not change).
Exit status: 0 ran, 2 a source failed, 3 bad input. Stdlib only.
"""
import argparse
import concurrent.futures
import csv
import datetime
import hashlib
import json
import math
import os
import re
import statistics
import struct
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
import zlib

UA = {"User-Agent": "bayou-night-lights"}
CACHE = os.path.join(os.path.expanduser("~"), ".cache", "bayou", "night-lights")
EARTH_R = 6371008.8
MMSCF_PER_BCM = 35314.6667  # 1e9 m3 x 35.3146667 ft3/m3 / 1e6

EOG_BASE = "https://eogdata.mines.edu/global_flare_data/"
EOG_PAGE = "https://eogdata.mines.edu/products/vnf/global_gas_flare.html"
# Legacy annual releases, as linked from EOG_PAGE (verified 2026-12-05). The "2024_v20240730" file was written
# 2025-07-30 (its docProps say so) and holds full-year 2024; the name's date is a typo upstream.
EOG_FILES = [
    ("2012-2016", "VIIRS_Global_flaring_d.7_slope_0.0298_2012-2016_web.xlsx"),
    ("2017", "VIIRS_Global_flaring_d.7_slope_0.029353_2017_web_v1.xlsx"),
    ("2018", "VIIRS_Global_flaring_d.7_slope_0.029353_2018_web.xlsx"),
    ("2019", "VIIRS_Global_flaring_d.7_slope_0.029353_2019_web_v20201114.xlsx"),
    ("2020", "VIIRS_Global_flaring_d.7_slope_0.029353_2020_web_v1.xlsx"),
    ("2021", "VIIRS_Global_flaring_d.7_slope_0.029353_2021_web.xlsx"),
    ("2022", "VIIRS_Global_flaring_d.7_slope_0.029353_2022_v20230526_web.xlsx"),
    ("2023", "VIIRS_Global_flaring_d.7_slope_0.029353_2023_v20230614_web_IDmatch.xlsx"),
    ("2024", "VIIRS_Global_flaring_d.7_slope_0.029353_2024_v20240730_web_IDmatch.xlsx"),
]
CREDIT = ("Source: VIIRS Nightfire, Colorado School of Mines (Earth Observation Group annual flare volumes). "
          "Cite Elvidge et al. 2016, Energies 9(1):14, doi:10.3390/en9010014.")

# EOG type codes across releases -> (type, class). The class comes from the type, never from the sheet name:
# 2019 put upstream-gas rows ("gas") on its downstream sheet, and 2017 called upstream oil flares "flare".
TYPES = {
    "upstream": ("upstream", "upstream"), "upstream oil": ("upstream oil", "upstream"), "flare": ("upstream oil", "upstream"),
    "gas": ("upstream gas", "upstream"), "upstream gas": ("upstream gas", "upstream"),
    "refinery": ("refinery", "downstream oil"), "opp": ("oil processing plant", "downstream oil"),
    "midstream": ("midstream", "midstream"),
    "lng": ("lng", "downstream gas"), "gpp": ("gas processing plant", "downstream gas"),
    "gas downstream": ("gas downstream", "downstream gas"),
}

GIBS_WMS = "https://gibs.earthdata.nasa.gov/wms/epsg4326/best/wms.cgi"
GIBS_CAPS = "https://gibs.earthdata.nasa.gov/wmts/epsg4326/best/wmts.cgi?SERVICE=WMTS&REQUEST=GetCapabilities"
GIBS_COLORMAP = "https://gibs.earthdata.nasa.gov/colormaps/v1.3/VIIRS_DayNightBand_At_Sensor_Radiance.xml"
LAYERS = {
    "snpp": "VIIRS_SNPP_GapFilled_BRDF_Corrected_DayNightBand_Radiance",
    "noaa20": "VIIRS_NOAA20_GapFilled_BRDF_Corrected_DayNightBand_Radiance",
    "noaa21": "VIIRS_NOAA21_GapFilled_BRDF_Corrected_DayNightBand_Radiance",
}
PX_PER_DEG = 240  # Black Marble's native grid is 15 arc-seconds
MAX_PX = 1200


class SourceError(Exception):
    pass


# ---------------------------------------------------------------- http and cache

def http_bytes(url, tries=3, timeout=120):
    last = None
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            last = "HTTP %s" % e.code
            if e.code < 500:
                break
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            last = str(e)
        time.sleep(2 ** attempt)
    raise SourceError("%s (%s)" % (last, url.split("?")[0]))


def http_head(url, timeout=60):
    req = urllib.request.Request(url, headers=UA, method="HEAD")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, int(r.headers.get("Content-Length") or 0), r.headers.get("Last-Modified")
    except urllib.error.HTTPError as e:
        return e.code, 0, None
    except (urllib.error.URLError, TimeoutError, OSError):
        return None, 0, None


def cached(kind, key, fetch, max_age_days=None, ext=".bin"):
    """Bytes for key from the cache, or from fetch() (then stored). max_age_days=None keeps them forever."""
    d = os.path.join(CACHE, kind)
    p = os.path.join(d, hashlib.sha256(key.encode()).hexdigest()[:32] + ext)
    if os.path.exists(p) and (max_age_days is None or time.time() - os.path.getmtime(p) < max_age_days * 86400):
        with open(p, "rb") as fh:
            return fh.read()
    data = fetch()
    os.makedirs(d, exist_ok=True)
    with open(p + ".tmp", "wb") as fh:
        fh.write(data)
    os.replace(p + ".tmp", p)
    return data


def eog_path(name):
    return os.path.join(CACHE, "eog", name)


def eog_fetch(name):
    p = eog_path(name)
    if not os.path.exists(p):
        os.makedirs(os.path.dirname(p), exist_ok=True)
        data = http_bytes(EOG_BASE + name)
        if data[:2] != b"PK":
            raise SourceError("%s is not an xlsx (EOG may have moved or gated it)" % name)
        with open(p + ".tmp", "wb") as fh:
            fh.write(data)
        os.replace(p + ".tmp", p)
    return p


# ---------------------------------------------------------------- geometry

def haversine_km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_R * math.asin(math.sqrt(h)) / 1000.0


def parse_latlon(s):
    try:
        lat, lon = (float(x) for x in s.split(","))
    except ValueError:
        raise ValueError("expected LAT,LON, got %r" % s)
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("LAT,LON out of range: %r (latitude first)" % s)
    return lat, lon


def circle(lat, lon, radius_km, n=48):
    ring = []
    for i in range(n):
        t = 2 * math.pi * i / n
        dlat = radius_km / 111.32 * math.sin(t)
        dlon = radius_km / (111.32 * math.cos(math.radians(lat))) * math.cos(t)
        ring.append([lon + dlon, lat + dlat])
    ring.append(ring[0])
    return {"type": "Polygon", "coordinates": [ring]}


def polygons(geom):
    if geom["type"] == "Polygon":
        return [geom["coordinates"]]
    if geom["type"] == "MultiPolygon":
        return list(geom["coordinates"])
    raise ValueError("zone geometry must be Polygon or MultiPolygon, got %s" % geom["type"])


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


def geom_bbox(geom):
    xs = [q[0] for poly in polygons(geom) for q in poly[0]]
    ys = [q[1] for poly in polygons(geom) for q in poly[0]]
    return [min(xs), min(ys), max(xs), max(ys)]


def load_zones(path):
    """premature-construction's zones.geojson (properties.name, properties.role target|control) also works here."""
    with open(path) as fh:
        d = json.load(fh)
    zones = []
    for f in d.get("features", []):
        props = f.get("properties") or {}
        if not props.get("name"):
            raise ValueError("every zone needs properties.name")
        polygons(f["geometry"])
        zones.append({"name": props["name"], "role": props.get("role", "target"), "geometry": f["geometry"]})
    if not zones:
        raise ValueError("%s has no zones" % path)
    return zones


# ---------------------------------------------------------------- xlsx (stdlib)

_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
       "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}


def _col(ref):
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group():
        n = n * 26 + ord(ch) - 64
    return n - 1


def _xml(z, part):
    # OOXML never needs a DTD; refusing one rules out entity-expansion tricks without a non-stdlib parser.
    raw = z.read(part)
    if b"<!DOCTYPE" in raw[:4096] or b"<!ENTITY" in raw[:4096]:
        raise ValueError("%s carries a DTD; not a plain xlsx" % part)
    return ET.fromstring(raw)


def read_xlsx(path):
    """{sheet name: [row lists of strings]} for every sheet. Enough of OOXML for EOG's files."""
    z = zipfile.ZipFile(path)
    names = set(z.namelist())
    shared = []
    if "xl/sharedStrings.xml" in names:
        for si in _xml(z, "xl/sharedStrings.xml").findall("m:si", _NS):
            shared.append("".join(t.text or "" for t in si.iter("{%s}t" % _NS["m"])))
    wb = _xml(z, "xl/workbook.xml")
    rels = {r.get("Id"): r.get("Target") for r in _xml(z, "xl/_rels/workbook.xml.rels")}
    out = {}
    for s in wb.find("m:sheets", _NS):
        target = rels[s.get("{%s}id" % _NS["r"])].lstrip("/")
        if not target.startswith("xl/"):
            target = "xl/" + target
        rows = []
        for row in _xml(z, target).iter("{%s}row" % _NS["m"]):
            vals = {}
            for c in row.findall("m:c", _NS):
                t, v = c.get("t"), c.find("m:v", _NS)
                if t == "inlineStr":
                    val = "".join(x.text or "" for x in c.iter("{%s}t" % _NS["m"]))
                elif v is None:
                    continue
                elif t == "s":
                    val = shared[int(v.text)]
                else:
                    val = v.text or ""
                vals[_col(c.get("r"))] = val
            if vals:
                rows.append([vals.get(i, "") for i in range(max(vals) + 1)])
        out[s.get("name")] = rows
    return out


# ---------------------------------------------------------------- EOG flare records

def flare_sheet(name):
    """True for a per-flare sheet. Skips country totals, world totals, definitions and 2019's duplicate 'all flares'."""
    n = name.lower()
    if n.startswith(("countr", "iso", "world")) or "all flares" in n or "definition" in n:
        return False
    return n.startswith("flare")


def _num(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def flare_records(sheets, source):
    """Normalized rows: one per site and year. 2012-2016 is a wide table and becomes five rows per site.

    Detection frequency is a fraction in 2017 and 2022-2024 but a percentage in 2012-2016 and 2018-2021; a sheet
    whose largest value exceeds 1 is read as percent, so every output is a fraction of clear overpasses.
    """
    out = []
    for name, rows in sheets.items():
        if not flare_sheet(name) or not rows:
            continue
        head = [h.strip().lower() for h in rows[0]]
        col, bcm_cols, det_cols, clear_cols = {}, [], {}, {}
        for i, h in enumerate(head):
            m = re.match(r"^bcm[ _]?(\d{4})$", h)
            y = re.search(r"(\d{4})$", h)
            if m:
                bcm_cols.append((i, int(m.group(1))))
            elif h.startswith("lat"):
                col["lat"] = i
            elif h.startswith("lon"):
                col["lon"] = i
            elif h.startswith("detection"):
                det_cols[int(y.group(1)) if y else None] = i
            elif h.startswith("clear"):
                clear_cols[int(y.group(1)) if y else None] = i
            elif "temp" in h:
                col["temp"] = i
            elif h == "type":
                col["type"] = i
            elif "id" not in col and re.match(r"^(id[ _#]|id$|id_key)", h):
                col["id"] = i
        if "lat" not in col or "lon" not in col or not bcm_cols:
            raise ValueError("%s / %s: no latitude, longitude or BCM column in %s" % (source, name, rows[0]))
        single = len(bcm_cols) == 1

        def year_col(cols, year):
            # A single-year sheet may name its column with or without the year; a wide sheet must match the year.
            if year in cols:
                return cols[year]
            return cols.get(None) if single else None
        dets = [_num(r[i]) for i in det_cols.values() for r in rows[1:] if i < len(r)]
        det_scale = 0.01 if max([d for d in dets if d is not None] or [0]) > 1.0 else 1.0
        slope = "0.0298" if any(y <= 2016 for _, y in bcm_cols) else "0.029353"
        for r in rows[1:]:
            def cell(i):
                return r[i] if i is not None and i < len(r) else ""
            lat, lon = _num(cell(col.get("lat"))), _num(cell(col.get("lon")))
            if lat is None or lon is None:
                continue
            raw = cell(col.get("type")).strip().lower()
            ftype, fclass = TYPES.get(raw, (raw or "unknown", "unknown"))
            for i, year in bcm_cols:
                bcm = _num(cell(i))
                if bcm is None:
                    continue
                det = _num(cell(year_col(det_cols, year)))
                out.append({"year": year, "lat": lat, "lon": lon, "bcm": bcm, "type": ftype, "class": fclass,
                            "det": None if det is None else det * det_scale,
                            "clear": _num(cell(year_col(clear_cols, year))), "temp_k": _num(cell(col.get("temp"))),
                            "id": cell(col.get("id")), "source": source, "slope": slope})
    return out


def cluster(rows, match_km):
    """Single-linkage groups: rows within match_km of any row already in a group join it."""
    groups = []
    for r in sorted(rows, key=lambda r: -r["bcm"]):
        hit = [g for g in groups if any(haversine_km(r["lat"], r["lon"], q["lat"], q["lon"]) <= match_km for q in g)]
        if not hit:
            groups.append([r])
            continue
        merged = [r]
        for g in hit:
            merged.extend(g)
            groups.remove(g)
        groups.append(merged)
    return groups


def site_table(rows, lat0, lon0, match_km, years):
    sites = []
    for g in cluster(rows, match_km):
        w = sum(max(r["bcm"], 1e-9) for r in g)
        lat = sum(r["lat"] * max(r["bcm"], 1e-9) for r in g) / w
        lon = sum(r["lon"] * max(r["bcm"], 1e-9) for r in g) / w
        by_year = {}
        for r in g:
            by_year.setdefault(r["year"], []).append(r)
        types = sorted({r["type"] for r in g})
        sites.append({"lat": lat, "lon": lon, "dist_km": haversine_km(lat0, lon0, lat, lon), "types": types,
                      "years": {y: by_year.get(y) for y in years}})
    sites.sort(key=lambda s: s["dist_km"])
    for i, s in enumerate(sites, 1):
        s["site"] = "S%d" % i
    return sites


def year_cell(rs):
    if not rs:
        return None
    dets = [r["det"] for r in rs if r["det"] is not None]
    clears = [r["clear"] for r in rs if r["clear"] is not None]
    return {"bcm": sum(r["bcm"] for r in rs), "rows": len(rs), "det": max(dets) if dets else None,
            "clear": max(clears) if clears else None, "ids": ";".join(str(r["id"]) for r in rs if r["id"]),
            "source": rs[0]["source"], "slope": rs[0]["slope"]}


# ---------------------------------------------------------------- PNG and colormap

def png_decode(data):
    """(width, height, rows of (r, g, b, a)) for 8-bit RGB, RGBA or paletted PNGs, non-interlaced."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise SourceError("not a PNG (GIBS may have returned an error page)")
    i, idat, plte, trns = 8, b"", None, b""
    w = h = ct = None
    while i < len(data):
        n, = struct.unpack(">I", data[i:i + 4])
        t, body = data[i + 4:i + 8], data[i + 8:i + 8 + n]
        if t == b"IHDR":
            w, h, bd, ct, _, _, il = struct.unpack(">IIBBBBB", body)
            if bd != 8 or ct not in (2, 3, 6) or il:
                raise SourceError("unsupported PNG (bit depth %s, colour type %s, interlace %s)" % (bd, ct, il))
        elif t == b"PLTE":
            plte = [tuple(body[k:k + 3]) for k in range(0, len(body), 3)]
        elif t == b"tRNS":
            trns = body
        elif t == b"IDAT":
            idat += body
        i += 12 + n
    bpp = {2: 3, 3: 1, 6: 4}[ct]
    raw = zlib.decompress(idat)
    stride, prev, p, rows = w * bpp, bytearray(w * bpp), 0, []
    for _ in range(h):
        f, line = raw[p], bytearray(raw[p + 1:p + 1 + stride])
        p += 1 + stride
        for x in range(stride):
            a = line[x - bpp] if x >= bpp else 0
            b = prev[x]
            c = prev[x - bpp] if x >= bpp else 0
            if f == 1:
                line[x] = (line[x] + a) & 255
            elif f == 2:
                line[x] = (line[x] + b) & 255
            elif f == 3:
                line[x] = (line[x] + ((a + b) >> 1)) & 255
            elif f == 4:
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                line[x] = (line[x] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        if ct == 3:
            rows.append([plte[k] + ((trns[k] if k < len(trns) else 255),) for k in line])
        elif ct == 2:
            rows.append([tuple(line[k:k + 3]) + (255,) for k in range(0, stride, 3)])
        else:
            rows.append([tuple(line[k:k + 4]) for k in range(0, stride, 4)])
        prev = line
    return w, h, rows


def png_encode(w, h, rows):
    """RGBA rows -> PNG bytes (used by the tests to build GIBS-like replies)."""
    raw = b"".join(b"\x00" + bytes(v for px in row for v in px) for row in rows)

    def chunk(t, body):
        return struct.pack(">I", len(body)) + t + body + struct.pack(">I", zlib.crc32(t + body) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def parse_colormap(xml):
    """{(r, g, b): (lo, hi, top)} for the radiance entries; top marks the open-ended brightest bin."""
    out = {}
    for m in re.finditer(r"<ColorMapEntry\b([^>]*)/>", xml):
        attrs = dict(re.findall(r'(\w+)="([^"]*)"', m.group(1)))
        if attrs.get("nodata") == "true" or attrs.get("transparent") == "true":
            continue
        v = re.match(r"[\[(]\s*([-\d.eE+]+)\s*,\s*([-\d.eE+]+)\s*[\])]", attrs.get("value", ""))
        if not v:
            continue
        lo, hi = float(v.group(1)), float(v.group(2))
        out[tuple(int(x) for x in attrs["rgb"].split(","))] = (lo, hi, hi >= 1e5)
    if len(out) < 50:
        raise SourceError("colormap has %d radiance entries; GIBS may have changed it" % len(out))
    return out


def colormap():
    return parse_colormap(cached("gibs", GIBS_COLORMAP, lambda: http_bytes(GIBS_COLORMAP), 30, ".xml").decode())


# ---------------------------------------------------------------- GIBS requests

def snap_bbox(box, pad_px=1):
    """Snap [minlon, minlat, maxlon, maxlat] outward to the 15-arc-second grid, plus pad_px pixels."""
    s = PX_PER_DEG
    minx = (math.floor(box[0] * s) - pad_px) / s
    miny = (math.floor(box[1] * s) - pad_px) / s
    maxx = (math.ceil(box[2] * s) + pad_px) / s
    maxy = (math.ceil(box[3] * s) + pad_px) / s
    w, h = int(round((maxx - minx) * s)), int(round((maxy - miny) * s))
    if w > MAX_PX or h > MAX_PX:
        raise ValueError("area is %dx%d pixels at 15 arc-seconds; keep zones within about 5 degrees" % (w, h))
    return [minx, miny, maxx, maxy], w, h


def wms_url(layer, date, box, w, h):
    # WMS 1.3.0 with EPSG:4326 takes the bounding box latitude first: minlat,minlon,maxlat,maxlon.
    q = {"SERVICE": "WMS", "REQUEST": "GetMap", "VERSION": "1.3.0", "LAYERS": layer, "STYLES": "",
         "CRS": "EPSG:4326", "BBOX": "%.6f,%.6f,%.6f,%.6f" % (box[1], box[0], box[3], box[2]),
         "WIDTH": str(w), "HEIGHT": str(h), "FORMAT": "image/png", "TIME": date}
    return GIBS_WMS + "?" + urllib.parse.urlencode(q)


def pixel_centres(box, w, h):
    return ([box[0] + (i + 0.5) / PX_PER_DEG for i in range(w)], [box[3] - (j + 0.5) / PX_PER_DEG for j in range(h)])


def zone_pixels(zones, box, w, h):
    """Per zone, the (row, col) of pixels whose centre lies inside it; a zone smaller than a pixel gets the one under
    its centroid, so it is never silently empty."""
    xs, ys = pixel_centres(box, w, h)
    out = {}
    for z in zones:
        b = geom_bbox(z["geometry"])
        px = [(j, i) for j, y in enumerate(ys) if b[1] <= y <= b[3] for i, x in enumerate(xs)
              if b[0] <= x <= b[2] and point_in_geom(x, y, z["geometry"])]
        if not px:
            cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
            px = [(min(h - 1, max(0, int((box[3] - cy) * PX_PER_DEG))), min(w - 1, max(0, int((cx - box[0]) * PX_PER_DEG))))]
        out[z["name"]] = px
    return out


def zone_stats(rows, pixels, cmap):
    bins, nodata, unknown = [], 0, 0
    for j, i in pixels:
        px = rows[j][i]
        if px[3] == 0:
            nodata += 1
            continue
        hit = cmap.get(tuple(px[:3]))
        if hit is None:
            unknown += 1
        else:
            bins.append(hit)
    rec = {"pixels": len(pixels), "nodata": nodata, "unmapped": unknown, "valid": len(bins),
           "saturated": sum(1 for b in bins if b[2])}
    if bins:
        los = sorted(b[0] for b in bins)
        his = sorted(b[1] if not b[2] else b[0] for b in bins)
        rec["median_lo"] = statistics.median(los)
        rec["median_hi"] = statistics.median(his)
        # A saturated pixel counts at its lower bound, so the mean is a floor whenever saturated > 0.
        rec["mean_mid"] = sum((b[0] + b[1]) / 2 if not b[2] else b[0] for b in bins) / len(bins)
    return rec


def dates(date_from, date_to, step):
    d, end = datetime.date.fromisoformat(date_from), datetime.date.fromisoformat(date_to)
    while d <= end:
        yield d.isoformat()
        d += datetime.timedelta(days=step)


# ---------------------------------------------------------------- commands

def cmd_files(a):
    total = 0
    for years, name in EOG_FILES:
        status, size, modified = http_head(EOG_BASE + name)
        total += size
        here = "cached" if os.path.exists(eog_path(name)) else ""
        print("%-10s %-4s %7.1f MB  %-30s %s %s" % (years, status, size / 1e6, modified or "", name, here))
    print("total %.1f MB; cache %s" % (total / 1e6, os.path.join(CACHE, "eog")))
    print("legacy releases from %s; no license is stated on the page or in the files. %s" % (EOG_PAGE, CREDIT))


def load_flares(only_years=None):
    rows = []
    for years, name in EOG_FILES:
        if only_years and not any(str(y) in years or (years == "2012-2016" and 2012 <= y <= 2016) for y in only_years):
            continue
        rows.extend(flare_records(read_xlsx(eog_fetch(name)), name))
    return rows


def cmd_flares(a):
    lat0, lon0 = parse_latlon(a.near)
    years = list(range(2012, 2025))
    missing = [n for _, n in EOG_FILES if not os.path.exists(eog_path(n))]
    if missing:
        print("downloading %d EOG annual files (about 1-4 MB each, 12 MB in all) to %s" % (len(missing),
              os.path.join(CACHE, "eog")), file=sys.stderr)
    rows = [r for r in load_flares() if haversine_km(lat0, lon0, r["lat"], r["lon"]) <= a.radius_km]
    sites = site_table(rows, lat0, lon0, a.match_km, years)
    print("EOG annual flare sites within %.1f km of %.5f,%.5f (rows within %.2f km of each other are one site)"
          % (a.radius_km, lat0, lon0, a.match_km))
    if not sites:
        print("none: no flare row in any year 2012-2024. Small or intermittent flares fall below EOG's detection limit;"
              " absence is not proof of no flaring.")
    for s in sites:
        print("\n%s  %.5f,%.5f  %.2f km  %s" % (s["site"], s["lat"], s["lon"], s["dist_km"], ", ".join(s["types"])))
        print("  year   BCM        MMscf     det.freq clear  rows  calibration")
        for y in years:
            c = year_cell(s["years"][y])
            if c is None:
                print("  %d   not in catalog" % y)
                continue
            if c["clear"] == 0:
                print("  %d   listed, no clear-sky observation (BCM %.5f is not a measurement)" % (y, c["bcm"]))
                continue
            print("  %d   %-9.5f  %-9.1f %-8s %-6s %-5d slope %s" % (
                y, c["bcm"], c["bcm"] * MMSCF_PER_BCM, "-" if c["det"] is None else "%.3f" % c["det"],
                "-" if c["clear"] is None else "%d" % c["clear"], c["rows"], c["slope"]))
    print("\n2012-2016 and 2017-2024 use different calibration slopes; a step at 2016/2017 can be method, not plant.")
    print("'not in catalog' is not zero. Detection frequency is the share of clear-sky overpasses with a detection.")
    print(CREDIT)
    if a.out:
        with open(a.out, "w", newline="") as fh:
            wr = csv.writer(fh)
            wr.writerow(["site", "site_lat", "site_lon", "dist_km", "types", "year", "status", "bcm", "mmscf",
                         "det_freq", "clear_obs", "rows", "eog_ids", "source_file", "calibration_slope"])
            for s in sites:
                for y in years:
                    c = year_cell(s["years"][y])
                    base = [s["site"], "%.6f" % s["lat"], "%.6f" % s["lon"], "%.3f" % s["dist_km"], ";".join(s["types"]), y]
                    if c is None or c["clear"] == 0:
                        wr.writerow(base + ["not in catalog" if c is None else "listed, no clear obs"] + [""] * 8)
                    else:
                        wr.writerow(base + ["detected", "%.6g" % c["bcm"], "%.2f" % (c["bcm"] * MMSCF_PER_BCM),
                                           "" if c["det"] is None else c["det"], "" if c["clear"] is None else int(c["clear"]),
                                           c["rows"], c["ids"], c["source"], c["slope"]])
        print("wrote %s" % a.out)


def cmd_layers(a):
    xml = cached("gibs", GIBS_CAPS, lambda: http_bytes(GIBS_CAPS), 1, ".xml").decode("utf-8", "replace")
    for key, layer in LAYERS.items():
        i = xml.find("<ows:Identifier>%s</ows:Identifier>" % layer)
        if i < 0:
            print("%-7s %s  NOT IN CAPABILITIES" % (key, layer))
            continue
        block = xml[xml.rfind("<Layer>", 0, i):xml.find("</Layer>", i)]
        vals = re.findall(r"<Value>([^<]+)</Value>", block)
        print("%-7s %s\n        %d date ranges, %s to %s" % (key, layer, len(vals), vals[0].split("/")[0] if vals else "?",
                                                            vals[-1].split("/")[1] if vals else "?"))
        gaps = [(vals[k].split("/")[1], vals[k + 1].split("/")[0]) for k in range(len(vals) - 1)]
        if gaps:
            print("        gaps: " + ", ".join("%s..%s" % g for g in gaps))


def radiance_zones(a):
    if a.zones:
        return load_zones(a.zones)
    if not a.near:
        raise ValueError("give --zones FILE or --near LAT,LON")
    lat, lon = parse_latlon(a.near)
    zones = [{"name": "site", "role": "target", "geometry": circle(lat, lon, a.radius_km)}]
    if a.ring:
        # The plant's own pixels saturate at 38.2; light spilling into the land around it does not.
        inner, outer = (float(x) for x in a.ring.split(","))
        if not 0 < inner < outer:
            raise ValueError("--ring INNER,OUTER in km, inner < outer")
        ring = {"type": "Polygon", "coordinates": [circle(lat, lon, outer)["coordinates"][0],
                                                     circle(lat, lon, inner)["coordinates"][0]]}
        zones.append({"name": "ring", "role": "target", "geometry": ring})
    if a.control_near:
        clat, clon = parse_latlon(a.control_near)
        zones.append({"name": "control", "role": "control", "geometry": circle(clat, clon, a.radius_km)})
    return zones


def cmd_radiance(a):
    zones = radiance_zones(a)
    layer = LAYERS[a.layer]
    allb = [geom_bbox(z["geometry"]) for z in zones]
    box, w, h = snap_bbox([min(b[0] for b in allb), min(b[1] for b in allb), max(b[2] for b in allb), max(b[3] for b in allb)])
    pix = zone_pixels(zones, box, w, h)
    cmap = colormap()
    todo = list(dates(a.date_from, a.date_to, a.step_days))
    print("%s: %d dates, %dx%d px (%.1f KB each, cached), zones %s" % (
        layer, len(todo), w, h, 4 * w * h / 1024 / 4, ", ".join("%s=%d px" % (k, len(v)) for k, v in pix.items())),
        file=sys.stderr)

    def one(d):
        url = wms_url(layer, d, box, w, h)
        return d, cached("wms", url, lambda: http_bytes(url))

    out = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, min(a.workers, 6))) as ex:
        for d, data in ex.map(one, todo):
            pw, ph, rows = png_decode(data)
            if (pw, ph) != (w, h):
                raise SourceError("GIBS returned %dx%d for a %dx%d request" % (pw, ph, w, h))
            for z in zones:
                rec = zone_stats(rows, pix[z["name"]], cmap)
                rec.update({"date": d, "layer": a.layer, "zone": z["name"], "role": z["role"]})
                out.append(rec)
    cols = ["date", "layer", "zone", "role", "pixels", "valid", "nodata", "unmapped", "saturated",
            "median_lo", "median_hi", "mean_mid"]
    with open(a.out, "w", newline="") as fh:
        wr = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        wr.writeheader()
        for r in out:
            wr.writerow({k: ("%.3f" % r[k] if isinstance(r.get(k), float) else r.get(k, "")) for k in cols})
    empty = sum(1 for r in out if not r["valid"])
    unm = sum(r["unmapped"] for r in out)
    print("wrote %s: %d rows, %d with no valid pixel (dates GIBS lacks, or water/fill)" % (a.out, len(out), empty))
    if unm:
        print("warning: %d pixels matched no colormap entry; GIBS may have changed its rendering" % unm)
    print("Radiance from NASA Black Marble VNP46A2 via GIBS, as 180 colormap bins; >=38.2 nW/cm2/sr is saturated.")


def period_key(date, by):
    return date[:7] if by == "month" else date[:4]


def cmd_summary(a):
    with open(a.series) as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        raise ValueError("%s is empty" % a.series)
    zones = []
    for r in rows:
        if r["zone"] not in zones:
            zones.append(r["zone"])
    control = a.control or next((r["zone"] for r in rows if r["role"] == "control"), None)
    agg = {}
    for r in rows:
        if not r["valid"] or int(r["valid"]) == 0 or int(r["valid"]) < int(r["pixels"]) / 2:
            continue
        k = (r["zone"], period_key(r["date"], a.by))
        e = agg.setdefault(k, {"mid": [], "sat": 0, "valid": 0, "n": 0})
        e["mid"].append(float(r["mean_mid"]))
        e["sat"] += int(r["saturated"])
        e["valid"] += int(r["valid"])
        e["n"] += 1
    periods = sorted({k[1] for k in agg})
    events = []
    for ev in a.event or []:
        d, _, label = ev.partition(":")
        datetime.date.fromisoformat(d)
        events.append((d, label or d))
    cw = max([14] + [len(z) + 2 for z in zones])
    ratio = "%s/%s" % (zones[0], control) if control and zones[0] != control else ""
    head = "%-8s" % a.by + "".join("%*s" % (cw, z) for z in zones) + ("%*s" % (max(14, len(ratio) + 2), ratio) if ratio else "")
    print("median of per-date zone means, nW/cm2/sr (bin midpoints; '+' = some pixels saturated at >=38.2)")
    print(head)
    for p in periods:
        line = "%-8s" % p
        for z in zones:
            e = agg.get((z, p))
            line += "%*s" % (cw, "-" if not e else "%.2f%s (%d)" % (statistics.median(e["mid"]), "+" if e["sat"] else "", e["n"]))
        if control and zones[0] != control and (zones[0], p) in agg and (control, p) in agg:
            c = statistics.median(agg[(control, p)]["mid"])
            line += "%*s" % (max(14, len(ratio) + 2), "%.2f" % (statistics.median(agg[(zones[0], p)]["mid"]) / c) if c > 0 else "-")
        marks = [lbl for d, lbl in events if period_key(d, a.by) == p]
        print(line + ("   <- " + "; ".join(marks) if marks else ""))
    for d, label in events:
        for z in zones:
            before = [statistics.median(agg[(z, p)]["mid"]) for p in periods if (z, p) in agg and p < period_key(d, a.by)]
            after = [statistics.median(agg[(z, p)]["mid"]) for p in periods if (z, p) in agg and p > period_key(d, a.by)]
            if before and after:
                b, f = statistics.median(before), statistics.median(after)
                print("%s %s: before %.2f (%d %ss), after %.2f (%d), x%.2f" % (
                    label, z, b, len(before), a.by, f, len(after), f / b if b > 0 else float("nan")))
    print("Gap-filled daily radiance repeats the last clear night under cloud: read periods, not days. A rise in"
          " the zone with none in the control is the site; a rise in both is regional (growth, moon, sensor).")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("files")
    f = sub.add_parser("flares")
    f.add_argument("--near", required=True, help="LAT,LON of the facility")
    f.add_argument("--radius-km", type=float, default=5.0)
    f.add_argument("--match-km", type=float, default=1.0, help="rows this close are one site (VIIRS M-band ~0.75 km)")
    f.add_argument("--out")
    sub.add_parser("layers")
    r = sub.add_parser("radiance")
    r.add_argument("--zones")
    r.add_argument("--near")
    r.add_argument("--control-near")
    r.add_argument("--radius-km", type=float, default=1.0)
    r.add_argument("--ring", help="INNER,OUTER km: also an annulus around --near (spill-over beyond the fenceline)")
    r.add_argument("--from", dest="date_from", required=True)
    r.add_argument("--to", dest="date_to", default=(datetime.date.today() - datetime.timedelta(days=3)).isoformat())
    r.add_argument("--step-days", type=int, default=8)
    r.add_argument("--layer", choices=sorted(LAYERS), default="snpp")
    r.add_argument("--workers", type=int, default=4)
    r.add_argument("--out", required=True)
    s = sub.add_parser("summary")
    s.add_argument("--series", required=True)
    s.add_argument("--by", choices=["month", "year"], default="year")
    s.add_argument("--control")
    s.add_argument("--event", action="append")
    a = p.parse_args(argv)
    try:
        return {"files": cmd_files, "flares": cmd_flares, "layers": cmd_layers, "radiance": cmd_radiance,
                "summary": cmd_summary}[a.cmd](a) or 0
    except SourceError as e:
        print("source failed: %s" % e, file=sys.stderr)
        return 2
    except (ValueError, KeyError, OSError, zipfile.BadZipFile) as e:
        print("bad input: %s" % e, file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
