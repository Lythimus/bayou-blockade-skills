#!/usr/bin/env python3
"""Parcel, owner, zoning, footprint and receptor lookups against parish ArcGIS REST layers.

Standard library only. Layer URLs and field maps live in parishes.json next to this file.
HTTP responses are cached for a day under ~/.cache/bayou/parish-assessor-gis/.

  parcels.py at <lat> <lon>                      parcel, owner, zoning at a point
  parcels.py address "<street, city, LA>"        geocode, then `at`
  parcels.py parcel <pin> --parish <key>         look up by parcel number
  parcels.py owner "<A|B>" --near <lat> <lon>    parcels whose owner matches
  parcels.py footprint --owner "<A|B>" --near <lat> <lon> --out fp.geojson
  parcels.py receptors --footprint fp.geojson --radius-mi 1
  parcels.py adjoining --footprint fp.geojson --within-ft 50
  parcels.py plss 17S 1E 14,23 --out secs.geojson    section polygons as a footprint
  parcels.py overlap --zones z.geojson --pins A,B    zone coverage by the applicant; neighbours' spill
  parcels.py lots --subdivision "NAME" --parish <key> lots of a plantation, with co-ownership flags
  parcels.py homes --footprint fp.geojson --radius-mi 0.5   one row per home, nearest first (private)
  parcels.py health [parish]
"""
import argparse
import collections
import datetime
import hashlib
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
UA = "Mozilla/5.0 (bayou-parish-assessor-gis)"
CACHE = os.path.expanduser("~/.cache/bayou/parish-assessor-gis")
CACHE_TTL = 24 * 3600
BLM_PLSS = "https://gis.blm.gov/arcgis/rest/services/Cadastral/BLM_Natl_PLSS_CadNSDI/MapServer"
TIGER_COUNTIES = "https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/State_County/MapServer/1"
CENSUS_GEOCODER = "https://geocoding.geo.census.gov/geocoder/locations/onelineaddress"
M_PER_MI = 1609.344
FT_PER_M = 3.28084
SQM_PER_ACRE = 4046.8564224
# Request bodies above this go by POST; polygon geometries and long objectId lists overflow GET limits.
MAX_GET = 1800
SHAPE_FIELDS = re.compile(r"^(shape|st_area|st_length|shape__|shape\.)", re.I)


class SourceDown(Exception):
    pass


def die(msg, code=2):
    print(msg, file=sys.stderr)
    sys.exit(code)


with open(os.path.join(HERE, "parishes.json")) as _fh:
    REG = json.load(_fh)


# ---------------------------------------------------------------- HTTP

def _http(url, body):
    if len(body) > MAX_GET:
        req = urllib.request.Request(url, data=body, headers={
            "User-Agent": UA, "Content-Type": "application/x-www-form-urlencoded"})
    else:
        req = urllib.request.Request(url + "?" + body.decode(), headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=90) as resp:
        return resp.read()


def get_json(url, params=None, cache=True):
    params = dict(params or {})
    params.setdefault("f", "json")
    body = urllib.parse.urlencode(params).encode()
    path = os.path.join(CACHE, "http", hashlib.sha1(url.encode() + b"?" + body).hexdigest() + ".json")
    if cache and os.path.exists(path) and time.time() - os.path.getmtime(path) < CACHE_TTL:
        with open(path) as fh:
            return json.load(fh)
    err = None
    for attempt in range(2):
        if attempt:
            time.sleep(2)
        try:
            raw = _http(url, body)
        except urllib.error.HTTPError as e:
            err = "HTTP %d" % e.code
            if e.code < 500:
                break
            continue
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            err = "unreachable (%s)" % getattr(e, "reason", e)
            continue
        text = raw.lstrip()
        # ArcGIS Web Adaptors (geo.apgov.us) answer an outage with HTTP 200 and an HTML page.
        if text[:1] == b"<":
            m = re.search(rb"(Could not access any server machines[^<]*|<title>([^<]*))", raw, re.I)
            err = "HTML error page: %s" % (m.group(0).decode(errors="replace") if m else "no JSON")
            continue
        try:
            data = json.loads(raw)
        except ValueError:
            err = "unparseable response"
            continue
        if isinstance(data, dict) and "error" in data:
            e = data["error"]
            err = "ArcGIS error %s: %s %s" % (e.get("code"), e.get("message"), "; ".join(e.get("details") or []))
            if (e.get("code") or 0) >= 500:
                continue
            break
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".part", "w") as fh:
            json.dump(data, fh)
        os.replace(path + ".part", path)
        return data
    raise SourceDown("%s -> %s" % (url, err))


def layer_info(url, cache=True):
    return get_json(url, {}, cache=cache)


def field_types(url):
    return {f["name"]: f["type"] for f in layer_info(url).get("fields") or []}


def oid_field_of(url):
    # Older MapServer layers omit objectIdField from their metadata; the field list still types it.
    info = layer_info(url)
    return info.get("objectIdField") or next(
        (f["name"] for f in info.get("fields") or [] if f["type"] == "esriFieldTypeOID"), "OBJECTID")


def vintage(url):
    try:
        info = layer_info(url)
    except SourceDown:
        return "layer metadata unavailable"
    ed = info.get("editingInfo") or {}
    ms = ed.get("dataLastEditDate") or ed.get("lastEditDate")
    return "layer data last edited %s" % iso(ms) if ms else "layer publishes no edit date"


def roll_currency(spec):
    """The layer's newest edit date from its own records, when the registry says how to read it.

    Republishing resets the service's edit date, so for a title check the records' own maximum is the
    better statement of how current the owners are.
    """
    vc = spec.get("vintage_check") or {}
    if vc.get("method") != "max_date":
        return None
    st = json.dumps([{"statisticType": "max", "onStatisticField": vc["field"], "outStatisticFieldName": "m"}])
    try:
        r = get_json(spec["url"] + "/query", {"where": scoped(spec), "outStatistics": st})
    except SourceDown:
        return None
    m = (r.get("features") or [{}])[0].get("attributes", {}).get("m")
    return ("max %s = %s" % (vc["field"], iso(m) if isinstance(m, (int, float)) else m)) if m else None


def iso(ms):
    return datetime.datetime.fromtimestamp(ms / 1000, datetime.timezone.utc).date().isoformat()


def sql_lit(value, ftype):
    if ftype in ("esriFieldTypeInteger", "esriFieldTypeSmallInteger", "esriFieldTypeBigInteger",
                 "esriFieldTypeDouble", "esriFieldTypeSingle", "esriFieldTypeOID"):
        return str(int(value)) if re.fullmatch(r"-?\d+", str(value)) else str(float(value))
    return "'%s'" % str(value).replace("'", "''")


def point_filter(lat, lon):
    return {"geometry": "%r,%r" % (lon, lat), "geometryType": "esriGeometryPoint", "inSR": 4326,
            "spatialRel": "esriSpatialRelIntersects"}


def envelope_filter(bbox):
    xmin, ymin, xmax, ymax = bbox
    return {"geometry": "%r,%r,%r,%r" % (xmin, ymin, xmax, ymax), "geometryType": "esriGeometryEnvelope",
            "inSR": 4326, "spatialRel": "esriSpatialRelIntersects"}


def polygon_filter(rings):
    return {"geometry": json.dumps({"rings": rings, "spatialReference": {"wkid": 4326}}),
            "geometryType": "esriGeometryPolygon", "inSR": 4326, "spatialRel": "esriSpatialRelIntersects"}


def query(url, where="1=1", spatial=None, fields="*", geometry=True, max_records=1000):
    """All matching features, however many pages that takes.

    Fetching objectIds first and then pulling them in chunks works on every server version,
    including MapServers that do not advertise supportsPagination.
    """
    # No outSR here: maps.scpgis.com silently drops ~10% of envelope matches when outSR accompanies
    # a spatial filter. The id list needs no output reference anyway.
    base = {"where": where}
    base.update(spatial or {})
    ids = get_json(url + "/query", dict(base, returnIdsOnly="true"))
    oids = sorted(ids.get("objectIds") or [])
    chunk = max(1, min(max_records, 500))
    feats = []
    for i in range(0, len(oids), chunk):
        part = oids[i:i + chunk]
        r = get_json(url + "/query", {"objectIds": ",".join(map(str, part)), "outFields": fields,
                                      "returnGeometry": "true" if geometry else "false", "outSR": 4326})
        feats.extend(r.get("features") or [])
    return feats


def scoped(spec, where="1=1"):
    """AND a layer's registry base_where onto a query.

    Some public copies hold more than one parish (the Vermilion copy also carries Lafayette), so
    every query against them must be fenced to the parish or results leak across the line.
    """
    bw = spec.get("base_where")
    return "(%s) AND (%s)" % (bw, where) if bw else where


def count(url, where="1=1", spatial=None, cache=True):
    p = {"where": where, "returnCountOnly": "true"}
    p.update(spatial or {})
    return get_json(url + "/query", p, cache=cache).get("count")


# ---------------------------------------------------------------- registry

def parish(key):
    p = REG["parishes"].get(key)
    if p is None:
        die("unknown parish %r; registry keys: %s" % (key, ", ".join(REG["parishes"])))
    if p.get("status") == "unprobed":
        die("%s is in the registry but its layers have not been probed yet. See 'Adding a parish' in "
            "SKILL.md: search ArcGIS Online for the parish org, unwrap the parish viewer's app config, "
            "or fall back to the assessor's site and a public-records request.%s"
            % (p["name"], ("\nHint: " + p["hint"]) if p.get("hint") else ""), 4)
    p["key"] = key
    return p


def detect_parish(lat, lon):
    feats = get_json(TIGER_COUNTIES + "/query", dict(point_filter(lat, lon), outFields="GEOID,NAME",
                                                     returnGeometry="false")).get("features") or []
    if not feats:
        die("no parish contains %s, %s (offshore or a bad coordinate?)" % (lat, lon))
    a = feats[0]["attributes"]
    for key, p in REG["parishes"].items():
        if p.get("fips") == a["GEOID"]:
            return key
    die("%s (FIPS %s) is not in the registry" % (a["NAME"], a["GEOID"]), 4)


def owner_layer(p):
    """(layer spec, field map, url of the geometry-of-record layer when it differs)."""
    if "owner" in p["parcels"]["field_map"]:
        return p["parcels"], p["parcels"]["field_map"], None
    for src in p.get("owner_sources") or []:
        if (src.get("field_map") or {}).get("owner"):
            return src, src["field_map"], p["parcels"]["url"]
    die("%s has no owner source with a field map" % p["name"])


# ---------------------------------------------------------------- attributes

def fmtv(v, ftype):
    if v is None:
        return None
    if ftype == "esriFieldTypeDate" and isinstance(v, (int, float)):
        return iso(v)
    if isinstance(v, str):
        return " ".join(v.split()) or None
    # Parcel numbers stored as Double (Ascension PARCEL_NO) must stringify the same as text copies.
    if isinstance(v, float) and v.is_integer():
        return int(v)
    return v


def canon(attrs, fmap, types):
    out = {}
    for k, spec in (fmap or {}).items():
        if isinstance(spec, list):
            vals = []
            for n in spec:
                v = fmtv(attrs.get(n), types.get(n))
                if v not in (None, "") and str(v) not in vals:
                    vals.append(str(v))
            out[k] = ("; " if k == "owner" else ", ").join(vals) or None
        else:
            out[k] = fmtv(attrs.get(spec), types.get(spec))
    return out


def raw_attrs(attrs, types):
    return {k: fmtv(v, types.get(k)) for k, v in attrs.items()
            if not SHAPE_FIELDS.match(k) and v not in (None, "")}


# ---------------------------------------------------------------- geometry

class Proj:
    """Local equirectangular projection in metres; accurate to well under 1% across a parish."""

    def __init__(self, lat0, lon0):
        r = math.radians(lat0)
        self.ky = 111132.954 - 559.822 * math.cos(2 * r) + 1.175 * math.cos(4 * r)
        self.kx = 111412.84 * math.cos(r) - 93.5 * math.cos(3 * r)
        self.lat0, self.lon0 = lat0, lon0

    def xy(self, lon, lat):
        return ((lon - self.lon0) * self.kx, (lat - self.lat0) * self.ky)

    def rings(self, rings):
        return [[self.xy(pt[0], pt[1]) for pt in r] for r in rings]

    def pad(self, bbox, metres):
        dx, dy = metres / self.kx, metres / self.ky
        return (bbox[0] - dx, bbox[1] - dy, bbox[2] + dx, bbox[3] + dy)


def bbox_of(rings):
    xs = [p[0] for r in rings for p in r]
    ys = [p[1] for r in rings for p in r]
    return (min(xs), min(ys), max(xs), max(ys))


def bbox_union(bbs):
    return (min(b[0] for b in bbs), min(b[1] for b in bbs), max(b[2] for b in bbs), max(b[3] for b in bbs))


def edges(r):
    return zip(r, r[1:] + r[:1])


def signed_area(r):
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in edges(r)) / 2.0


def inside(p, rings):
    """Even-odd test across all rings, so holes in Esri polygons come out right without classifying them."""
    x, y = p[0], p[1]
    c = False
    for r in rings:
        for a, b in edges(r):
            if (a[1] > y) != (b[1] > y) and x < (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) + a[0]:
                c = not c
    return c


def seg_d2(p, a, b):
    ax, ay = a[0], a[1]
    dx, dy = b[0] - ax, b[1] - ay
    L = dx * dx + dy * dy
    t = 0.0 if L == 0 else max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / L))
    ex, ey = ax + t * dx - p[0], ay + t * dy - p[1]
    return ex * ex + ey * ey


def area_m2(xy_rings):
    # Esri winds outer rings clockwise and holes counter-clockwise, so the signed sum nets out holes.
    return abs(sum(signed_area(r) for r in xy_rings))


class Shape:
    """Polygons in local metres with grid indexes over edges and vertices for nearest-edge queries."""

    def __init__(self, polys):
        self.polys = [(bbox_of(rs), rs) for rs in polys if rs and any(rs)]
        if not self.polys:
            raise ValueError("empty geometry")
        self.bbox = bbox_union([b for b, _ in self.polys])
        w, h = self.bbox[2] - self.bbox[0], self.bbox[3] - self.bbox[1]
        self.cs = max(5.0, max(w, h) / 64.0)
        self.nx = int(w / self.cs) + 1
        self.ny = int(h / self.cs) + 1
        self.grid = collections.defaultdict(list)
        self.vgrid = collections.defaultdict(list)
        for _, rs in self.polys:
            for r in rs:
                for a, b in edges(r):
                    if a == b:
                        continue
                    self.vgrid[self.cell(a)].append(a)
                    for c in self._cells_on(a, b):
                        self.grid[c].append((a, b))

    def cell(self, p):
        return (int((p[0] - self.bbox[0]) // self.cs), int((p[1] - self.bbox[1]) // self.cs))

    def _cells_on(self, a, b):
        n = int(math.hypot(b[0] - a[0], b[1] - a[1]) / (self.cs / 2)) + 1
        out, prev = set(), None
        for k in range(n + 1):
            c = self.cell((a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n))
            out.add(c)
            # A step that changes both indices can cut a corner cell; include both neighbours.
            if prev and prev[0] != c[0] and prev[1] != c[1]:
                out.add((prev[0], c[1]))
                out.add((c[0], prev[1]))
            prev = c
        return out

    def _ring(self, cx, cy, r):
        if r == 0:
            if 0 <= cx < self.nx and 0 <= cy < self.ny:
                yield (cx, cy)
            return
        for i in range(max(cx - r, 0), min(cx + r, self.nx - 1) + 1):
            for j in (cy - r, cy + r):
                if 0 <= j < self.ny:
                    yield (i, j)
        for j in range(max(cy - r + 1, 0), min(cy + r - 1, self.ny - 1) + 1):
            for i in (cx - r, cx + r):
                if 0 <= i < self.nx:
                    yield (i, j)

    def contains(self, p):
        return any(b[0] <= p[0] <= b[2] and b[1] <= p[1] <= b[3] and inside(p, rs) for b, rs in self.polys)

    def nearest_edge(self, p, cap=math.inf):
        """Distance in metres from p to the nearest edge, or inf if beyond cap."""
        cx, cy = self.cell(p)
        r = max(0, -cx, cx - (self.nx - 1), -cy, cy - (self.ny - 1))
        rmax = r + max(self.nx, self.ny) + 1
        best = math.inf
        while r <= rmax:
            # p lies inside cell (cx, cy), so every edge in ring r is at least (r-1) cells away.
            floor = max(0, r - 1) * self.cs
            if floor * floor >= best or floor > cap:
                break
            for c in self._ring(cx, cy, r):
                for a, b in self.grid.get(c, ()):
                    d = seg_d2(p, a, b)
                    if d < best:
                        best = d
            r += 1
        return math.sqrt(best)

    def vertices_in(self, bb):
        i0, j0 = self.cell((bb[0], bb[1]))
        i1, j1 = self.cell((bb[2], bb[3]))
        for i in range(max(i0, 0), min(i1, self.nx - 1) + 1):
            for j in range(max(j0, 0), min(j1, self.ny - 1) + 1):
                for v in self.vgrid.get((i, j), ()):
                    if bb[0] <= v[0] <= bb[2] and bb[1] <= v[1] <= bb[3]:
                        yield v

    def distance_to(self, geom, cap=math.inf):
        """Edge-to-edge distance in metres from this shape to a point (x, y) or a list of xy rings."""
        if isinstance(geom, tuple):
            return 0.0 if self.contains(geom) else self.nearest_edge(geom, cap)
        verts = [v for r in geom for v in r]
        if any(self.contains(v) for v in verts):
            return 0.0
        d1 = min(self.nearest_edge(v, cap) for v in verts)
        # Our own vertices can still lie within cap of the other shape's edges when its vertices do not.
        pad = min(d1, cap)
        bb = bbox_of(geom)
        near = list(self.vertices_in((bb[0] - pad, bb[1] - pad, bb[2] + pad, bb[3] + pad)))
        if any(inside(v, geom) for v in near):
            return 0.0
        best = d1 * d1
        for v in near:
            for r in geom:
                for a, b in edges(r):
                    best = min(best, seg_d2(v, a, b))
        return math.sqrt(best)


def interior_point(rings):
    """A point (lon, lat) inside the polygon; the centroid when it falls inside, else a sampled point."""
    outer = max(rings, key=lambda r: abs(signed_area(r)))
    a = signed_area(outer)
    if a:
        cx = sum((p[0] + q[0]) * (p[0] * q[1] - q[0] * p[1]) for p, q in edges(outer)) / (6 * a)
        cy = sum((p[1] + q[1]) * (p[0] * q[1] - q[0] * p[1]) for p, q in edges(outer)) / (6 * a)
        if inside((cx, cy), rings):
            return (cx, cy)
    pts = sample_points(rings, 400)
    return pts[len(pts) // 2] if pts else tuple(outer[0][:2])


def sample_points(rings, target=900):
    """Grid of points inside the polygon, about `target` across its bounding box, shaped to its aspect."""
    x0, y0, x1, y1 = bbox_of(rings)
    w, h = max(x1 - x0, 1e-12), max(y1 - y0, 1e-12)
    nx = max(3, min(target, int(math.sqrt(target * w / h))))
    ny = max(3, min(target, target // nx))
    pts = []
    for i in range(nx):
        for j in range(ny):
            p = (x0 + w * (i + 0.5) / nx, y0 + h * (j + 0.5) / ny)
            if inside(p, rings):
                pts.append(p)
    return pts


def esri_to_geojson_polys(rings):
    """Split an Esri ring list into GeoJSON polygon coordinate arrays (outer CCW, holes CW)."""
    outers, holes = [], []
    for r in rings:
        r = [[p[0], p[1]] for p in r]
        if r[0] != r[-1]:
            r.append(r[0])
        (outers if signed_area(r) < 0 else holes).append(r)
    if not outers:
        outers, holes = holes, []
    polys = [[o[::-1]] for o in outers]
    for hl in holes:
        for poly, o in zip(polys, outers):
            if inside(hl[0], [o]):
                poly.append(hl[::-1])
                break
    return polys


def geojson_rings(path):
    """Every ring in a GeoJSON file, flattened, plus the properties of its first feature."""
    with open(path) as fh:
        g = json.load(fh)
    feats = g["features"] if g.get("type") == "FeatureCollection" else [g if g.get("type") == "Feature" else {"geometry": g}]
    rings, props = [], (feats[0].get("properties") or {}) if feats else {}
    for f in feats:
        geom = f["geometry"]
        if geom["type"] == "Polygon":
            rings.append(geom["coordinates"])
        elif geom["type"] == "MultiPolygon":
            rings.extend(geom["coordinates"])
        elif geom["type"] == "Point":
            rings.append([[geom["coordinates"]]])
    return rings, props


# ---------------------------------------------------------------- parcel description

def describe(p, feat, types, with_zoning=True):
    pl = p["parcels"]
    rings = feat["geometry"]["rings"]
    a = canon(feat["attributes"], pl["field_map"], types)
    ip = interior_point(rings)
    proj = Proj(ip[1], ip[0])
    row = {
        "pin": a.get("pin"),
        "acres": round(area_m2(proj.rings(rings)) / SQM_PER_ACRE, 2),
        "source_url": pl["url"], "authority": pl["authority"], "vintage": vintage(pl["url"]),
        "attributes": {k: v for k, v in a.items() if k != "pin" and v not in (None, "")},
        "polygons": feat.get("parts", 1),
        "interior_point": [round(ip[1], 6), round(ip[0], 6)],
        "rings": rings,
    }
    row["owner"] = owner_for(p, a, rings, ip)
    if p.get("assessor_link") and a.get("pin"):
        row["assessor_link"] = p["assessor_link"].format(pin=urllib.parse.quote(str(a["pin"])))
    if with_zoning:
        row["zoning"], row["zoning_notes"] = zoning_for(p, rings)
    return row


def merge_parts(pl, feats, types):
    """One feature per parcel number, with the rings of every feature that shares it.

    Parish layers split multipart parcels into separate features, so the polygon under a point
    can be only part of the parcel (SCP 160100000930 and Ascension 2026400 both are).
    """
    f = pl["field_map"]["pin"]
    out, seen = [], set()
    for x in feats:
        pin = fmtv(x["attributes"].get(f), types.get(f))
        if pin in (None, "") or pin in seen:
            if pin in (None, ""):
                out.append(x)
            continue
        seen.add(pin)
        parts = query(pl["url"], scoped(pl, "%s = %s" % (f, sql_lit(pin, types.get(f)))), max_records=pl["max_records"])
        rings = [r for y in parts for r in (y.get("geometry") or {}).get("rings") or []]
        out.append(dict(x, geometry={"rings": rings or x["geometry"]["rings"]}, parts=max(1, len(parts))))
    return out


def owner_for(p, a, rings, ip):
    pl = p["parcels"]
    if "owner" in pl["field_map"]:
        out = {"name": a.get("owner"), "mail": a.get("owner_mail"), "source_url": pl["url"],
               "authority": pl["authority"], "vintage": vintage(pl["url"])}
        if pl.get("stale"):
            out["stale"] = pl["stale"]
        if not a.get("owner"):
            out["note"] = p.get("null_owner_note") or "owner not in this copy"
        return out
    notes = []
    for src in p.get("owner_sources") or []:
        try:
            types = field_types(src["url"])
            if src["match"] == "join":
                j = src["join"]
                key = a.get("pin")
                if key in (None, ""):
                    notes.append("no parcel number to join on")
                    continue
                where = "%s = %s" % (j["to"], sql_lit(key, types.get(j["to"])))
                feats = query(src["url"], where, geometry=False)
            else:
                feats = query(src["url"], spatial=point_filter(ip[1], ip[0]), geometry=False)
        except (SourceDown, ValueError) as e:
            notes.append("%s: %s" % (src["authority"], e))
            continue
        if not feats:
            notes.append("%s %s: no record for this parcel" % (src["authority"], src["url"]))
            continue
        attrs = feats[0]["attributes"]
        out = {"source_url": src["url"], "authority": src["authority"], "vintage": vintage(src["url"])}
        if src.get("field_map"):
            c = canon(attrs, src["field_map"], types)
            out.update(name=c.get("owner"), mail=c.get("owner_mail"),
                       extra={k: v for k, v in c.items() if k not in ("owner", "owner_mail") and v not in (None, "")})
        else:
            out.update(name=None, raw=raw_attrs(attrs, types),
                       note="field names unverified; read the owner from the raw attributes")
        if src.get("stale"):
            out["stale"] = src["stale"]
        if notes:
            out["skipped"] = notes
        return out
    return {"name": None, "skipped": notes, "note": "no owner source answered"}


def zoning_for(p, rings):
    """Every zoning district intersecting the parcel, with the share of parcel area it covers."""
    out, notes = [], []
    pts = sample_points(rings)
    for z in p.get("zoning") or []:
        try:
            feats = query(z["url"], spatial=polygon_filter(rings))
        except SourceDown as e:
            notes.append("%s unavailable: %s" % (z["label"], e))
            continue
        types = field_types(z["url"])
        for f in feats:
            at = f["attributes"]
            zr = (f.get("geometry") or {}).get("rings") or []
            share = sum(1 for q in pts if inside(q, zr)) / len(pts) if pts else None
            row = {"label": z["label"], "authority": z["authority"], "source_url": z["url"],
                   "code": fmtv(at.get(z["code_field"]), None) if z.get("code_field") else "overlay",
                   "share": round(share, 3) if share is not None else None}
            if z.get("desc_field"):
                row["desc"] = fmtv(at.get(z["desc_field"]), None)
            extra = {k: fmtv(at.get(k), types.get(k)) for k in z.get("extra_fields") or []}
            row["extra"] = {k: v for k, v in extra.items() if v not in (None, "")}
            if share == 0:
                row["note"] = "touches the parcel edge or covers a sliver below sampling resolution (~0.1%)"
            out.append(row)
        if z.get("note"):
            notes.append("%s: %s" % (z["label"], z["note"]))
    if p.get("zoning_gap"):
        notes.insert(0, p["zoning_gap"])
    # Zoning layers are often split into many polygons per district; report one row per district.
    merged = {}
    for r in out:
        k = (r["source_url"], r["code"], r.get("desc"), json.dumps(r["extra"], sort_keys=True, default=str))
        if k in merged:
            m = merged[k]
            m["share"] = round((m["share"] or 0) + (r["share"] or 0), 3)
            m["polygons"] += 1
        else:
            merged[k] = dict(r, polygons=1)
    out = list(merged.values())
    for r in out:
        if r["share"]:
            r.pop("note", None)
    out.sort(key=lambda r: -(r["share"] or 0))
    return out, notes


# ---------------------------------------------------------------- commands

def cmd_at(args, lat=None, lon=None):
    lat = args.lat if lat is None else lat
    lon = args.lon if lon is None else lon
    key = args.parish or detect_parish(lat, lon)
    p = parish(key)
    pl = p["parcels"]
    feats = query(pl["url"], scoped(pl), spatial=point_filter(lat, lon), max_records=pl["max_records"])
    types = field_types(pl["url"])
    rows = [describe(p, f, types) for f in merge_parts(pl, feats, types)]
    if pl["field_map"].get("parcel_zoning_attr"):
        for r in rows:
            r["parcel_zoning_attr"] = r["attributes"].pop("parcel_zoning_attr", None)
    res = {"parish": key, "parish_name": p["name"], "point": [lat, lon], "parcels": rows}
    if not rows:
        res["note"] = "no parcel polygon contains this point (water, road right-of-way, or a gap in the layer)"
    write_parcels_geojson(args, res, rows)
    return res


def write_parcels_geojson(args, res, rows):
    if getattr(args, "out", None) and rows:
        props = {"parish": res["parish"], "pins": list(dict.fromkeys(r["pin"] for r in rows)),
                 "owners": sorted({(r["owner"] or {}).get("name") or "" for r in rows} - {""}),
                 "acres": round(sum(r["acres"] for r in rows), 2),
                 "source_url": rows[0]["source_url"], "generated": datetime.date.today().isoformat()}
        save_geojson(args.out, [r["rings"] for r in rows], props)
        res["wrote"] = args.out


def cmd_address(args):
    r = get_json(CENSUS_GEOCODER, {"address": args.address, "benchmark": "Public_AR_Current", "format": "json"})
    matches = (r.get("result") or {}).get("addressMatches") or []
    if not matches:
        die("Census geocoder found no match for %r; pass coordinates to `at` instead" % args.address, 3)
    m = matches[0]
    lat, lon = m["coordinates"]["y"], m["coordinates"]["x"]
    key = args.parish or detect_parish(lat, lon)
    p = parish(key)
    geo = {"input": args.address, "census_match": m["matchedAddress"], "census_point": [lat, lon],
           "note": "Census points are interpolated along the street segment and can sit on a neighbour's lot."}
    ad = p.get("addresses") or {}
    num = re.match(r"\s*(\d+)", m["matchedAddress"])
    if ad.get("number_field") and num:
        try:
            types = field_types(ad["url"])
            proj = Proj(lat, lon)
            bb = proj.pad((lon, lat, lon, lat), 400)
            where = "%s = %s" % (ad["number_field"], sql_lit(num.group(1), types.get(ad["number_field"])))
            pts = query(ad["url"], where, envelope_filter(bb))
            best = None
            for f in pts:
                g = f.get("geometry") or {}
                if "x" not in g:
                    continue
                d = math.dist(proj.xy(g["x"], g["y"]), (0, 0))
                if best is None or d < best[0]:
                    best = (d, g, f["attributes"].get(ad["full_field"]))
            if best:
                lat, lon = best[1]["y"], best[1]["x"]
                geo.update(parish_address_point=[lat, lon], parish_address=best[2],
                           census_offset_ft=round(best[0] * FT_PER_M), used="parish address point")
            else:
                geo["used"] = "census point (no parish address point with that number within 400 m)"
        except SourceDown as e:
            geo["used"] = "census point (address layer down: %s)" % e
    else:
        geo["used"] = "census point (this parish has no address-number field registered)"
    args.parish = key
    res = cmd_at(args, lat, lon)
    res["geocode"] = geo
    return res


def cmd_parcel(args):
    p = parish(args.parish)
    pl = p["parcels"]
    types = field_types(pl["url"])
    f = pl["field_map"]["pin"]
    feats = query(pl["url"], scoped(pl, "%s = %s" % (f, sql_lit(args.pin, types.get(f)))), max_records=pl["max_records"])
    rows = [describe(p, x, types) for x in merge_parts(pl, feats, types)]
    res = {"parish": args.parish, "parish_name": p["name"], "pin": args.pin, "parcels": rows}
    if not rows:
        res["note"] = "no parcel with %s = %s in %s" % (f, args.pin, pl["url"])
        if p.get("assessor_link"):
            res["assessor_link"] = p["assessor_link"].format(pin=urllib.parse.quote(args.pin))
    write_parcels_geojson(args, res, rows)
    return res


def owner_where(pattern, fields):
    fields = fields if isinstance(fields, list) else [fields]
    pats = [s.strip().upper().replace("'", "''") for s in pattern.split("|") if s.strip()]
    return "(" + " OR ".join("UPPER(%s) LIKE '%%%s%%'" % (f, s) for s in pats for f in fields) + ")"


def owner_parcels(args):
    """Parcels whose owner matches, as dicts with pin, owner, situs, rings (current geometry where possible)."""
    if args.near:
        lat, lon = args.near
        key = args.parish or detect_parish(lat, lon)
    elif args.parish:
        key = args.parish
    else:
        die("give --near <lat> <lon> or --parish")
    p = parish(key)
    src, fmap, geom_url = owner_layer(p)
    spatial = None
    if args.near:
        proj = Proj(lat, lon)
        spatial = envelope_filter(proj.pad((lon, lat, lon, lat), args.radius_mi * M_PER_MI))
    elif args.bbox:
        spatial = envelope_filter(tuple(args.bbox))
    types = field_types(src["url"])
    feats = query(src["url"], scoped(src, owner_where(args.pattern, fmap["owner"])), spatial, max_records=src.get("max_records", 1000))
    rows = []
    for f in feats:
        if not (f.get("geometry") or {}).get("rings"):
            continue
        c = canon(f["attributes"], fmap, types)
        rows.append({"pin": c.get("pin"), "owner": c.get("owner"), "situs": c.get("situs"),
                     "rings": f["geometry"]["rings"], "geometry_source": src["url"]})
    if geom_url and rows:
        # Owner copy may be years old; take parcel shapes from the current parish layer by parcel number.
        pf = p["parcels"]["field_map"]["pin"]
        gt = field_types(geom_url)
        current = {}
        pins = [r["pin"] for r in rows if r["pin"] not in (None, "")]
        for i in range(0, len(pins), 200):
            where = "%s IN (%s)" % (pf, ",".join(sql_lit(x, gt.get(pf)) for x in pins[i:i + 200]))
            for f in query(geom_url, scoped(p["parcels"], where), max_records=p["parcels"]["max_records"]):
                # One parcel number can span several features (multipart parcels split on publish).
                current.setdefault(str(fmtv(f["attributes"].get(pf), None)), []).extend(f["geometry"]["rings"])
        for r in rows:
            if str(r["pin"]) in current:
                r["rings"], r["geometry_source"] = current[str(r["pin"])], geom_url
            else:
                r["geometry_note"] = "parcel number not in the current parish layer (split, merged or renumbered); 2016 shape used"
    meta = {"parish": key, "parish_name": p["name"], "owner_source": src["url"], "authority": src["authority"],
            "vintage": vintage(src["url"]), "stale": src.get("stale")}
    return p, meta, rows


def cmd_owner(args):
    p, meta, rows = owner_parcels(args)
    for r in rows:
        ip = interior_point(r["rings"])
        proj = Proj(ip[1], ip[0])
        r["acres"] = round(area_m2(proj.rings(r["rings"])) / SQM_PER_ACRE, 2)
        if args.near:
            pr = Proj(args.near[0], args.near[1])
            r["miles_from_near"] = round(Shape([pr.rings(r["rings"])]).distance_to((0.0, 0.0)) / M_PER_MI, 2)
        del r["rings"]
    rows.sort(key=lambda r: r.get("miles_from_near", 0))
    meta.update(pattern=args.pattern, count=len(rows), parcels=rows,
                total_acres=round(sum(r["acres"] for r in rows), 1))
    return meta


def cmd_footprint(args):
    if args.pins:
        if not args.parish:
            die("--pins needs --parish")
        p = parish(args.parish)
        pl = p["parcels"]
        types = field_types(pl["url"])
        f = pl["field_map"]["pin"]
        pins = [s.strip() for s in args.pins.split(",") if s.strip()]
        feats = query(pl["url"], scoped(pl, "%s IN (%s)" % (f, ",".join(sql_lit(x, types.get(f)) for x in pins))),
                      max_records=pl["max_records"])
        rows = []
        for x in feats:
            d = describe(p, x, types, with_zoning=False)
            rows.append({"pin": d["pin"], "owner": (d["owner"] or {}).get("name"), "rings": d["rings"]})
        missing = sorted(set(pins) - {str(r["pin"]) for r in rows})
        meta = {"parish": args.parish, "parish_name": p["name"], "selection": "pins", "missing_pins": missing}
    else:
        if not (args.owner and args.near):
            die("give --pins (with --parish) or --owner with --near")
        args.pattern = args.owner
        p, meta, rows = owner_parcels(args)
        meta["selection"] = "owner %r within %.1f mi of %s" % (args.owner, args.radius_mi, args.near)
    if not rows:
        die("no parcels selected", 3)
    lat0 = sum(interior_point(r["rings"])[1] for r in rows) / len(rows)
    lon0 = sum(interior_point(r["rings"])[0] for r in rows) / len(rows)
    proj = Proj(lat0, lon0)
    xy = [proj.rings(r["rings"]) for r in rows]
    clusters = cluster(xy, args.gap_ft / FT_PER_M)
    if args.near and not args.all_clusters:
        q = proj.xy(args.near[1], args.near[0])
        keep = min(clusters, key=lambda c: Shape([xy[i] for i in c]).distance_to(q))
        # Clusters are built from polygons, and a multipart parcel can straddle two of them;
        # listing a parcel number while dropping some of its polygons would understate the site.
        if not args.polygons_only:
            kept_pins = {rows[i]["pin"] for i in keep}
            added = [i for i in range(len(rows)) if rows[i]["pin"] in kept_pins and i not in keep]
            if added:
                core = Shape([xy[i] for i in keep])
                meta["detached_parts"] = ["%s: %.1f ac, %d ft from the rest" % (
                    rows[i]["pin"], area_m2(xy[i]) / SQM_PER_ACRE, core.distance_to(xy[i]) * FT_PER_M) for i in added]
                meta["detached_rule"] = ("kept because the parcel number is in the site; rerun with --polygons-only "
                                         "if these tracts are not part of the facility")
            keep = sorted(set(keep) | set(added))
        dropped = len(rows) - len(keep)
        rows = [rows[i] for i in keep]
        xy = [xy[i] for i in keep]
        meta["clusters_found"] = len(clusters)
        meta["parcels_dropped"] = dropped
        meta["cluster_rule"] = ("kept the group of parcels within %g ft of each other that contains or is nearest "
                                "the --near point; --all-clusters keeps every group" % args.gap_ft)
    acres = sum(area_m2(r) for r in xy) / SQM_PER_ACRE
    props = {"parish": meta["parish"], "pins": list(dict.fromkeys(r["pin"] for r in rows)),
             "owners": sorted({r["owner"] or "" for r in rows} - {""}), "acres": round(acres, 2),
             "selection": meta["selection"], "gap_ft": args.gap_ft,
             "geometry_sources": sorted({r.get("geometry_source", p["parcels"]["url"]) for r in rows}),
             "generated": datetime.date.today().isoformat(),
             "note": "MultiPolygon of member parcels, not dissolved; shared parcel lines remain inside."}
    save_geojson(args.out, [r["rings"] for r in rows], props)
    meta.update(wrote=args.out, parcels=len(rows), acres=round(acres, 1), pins=props["pins"], owners=props["owners"])
    notes = [r["geometry_note"] for r in rows if r.get("geometry_note")]
    if notes:
        meta["geometry_notes"] = "%d parcel(s): %s" % (len(notes), notes[0])
    return meta


def cluster(xy, gap_m):
    n = len(xy)
    shapes = [Shape([rs]) for rs in xy]
    bbs = [s.bbox for s in shapes]
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i in range(n):
        for j in range(i + 1, n):
            a, b = bbs[i], bbs[j]
            if a[0] - gap_m > b[2] or b[0] - gap_m > a[2] or a[1] - gap_m > b[3] or b[1] - gap_m > a[3]:
                continue
            if find(i) != find(j) and shapes[i].distance_to(xy[j], gap_m) <= gap_m:
                parent[find(i)] = find(j)
    groups = collections.defaultdict(list)
    for i in range(n):
        groups[find(i)].append(i)
    return list(groups.values())


def save_geojson(path, ring_lists, props):
    coords = [poly for rings in ring_lists for poly in esri_to_geojson_polys(rings)]
    fc = {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": props,
                                                     "geometry": {"type": "MultiPolygon", "coordinates": coords}}]}
    with open(path, "w") as fh:
        json.dump(fc, fh)


BANDS_MI = [0.25, 0.5, 1, 2, 3, 5, 10]


def summarize(dists_m, radius_mi):
    inside_n = sum(1 for d in dists_m if d == 0)
    within = sorted(d for d in dists_m if 0 < d <= radius_mi * M_PER_MI)
    bands, lo = [], 0
    for hi in BANDS_MI + [math.inf]:
        top = min(hi, radius_mi)
        n = sum(1 for d in within if lo * M_PER_MI < d <= top * M_PER_MI)
        bands.append({"from_mi": lo, "to_mi": top, "count": n})
        if hi >= radius_mi:
            break
        lo = hi
    return {"inside_footprint": inside_n, "within_radius": len(within), "bands": bands,
            "nearest_ft": [round(d * FT_PER_M) for d in within[:5]]}


def cmd_receptors(args):
    if args.footprint:
        lonlat_polys, props = geojson_rings(args.footprint)
        if not lonlat_polys:
            die("no geometry in %s" % args.footprint)
        bb = bbox_union([bbox_of(r) for r in lonlat_polys])
        lat0, lon0 = (bb[1] + bb[3]) / 2, (bb[0] + bb[2]) / 2
        pins = {str(x) for x in props.get("pins") or []}
        origin = "footprint %s (%s acres, %d parcel(s))" % (args.footprint, props.get("acres", "?"), len(pins))
    elif args.point:
        lat0, lon0 = args.point
        lonlat_polys, pins, props = None, set(), {}
        bb = (lon0, lat0, lon0, lat0)
        origin = "point %s, %s (point distance; pass --footprint for edge-to-edge)" % (lat0, lon0)
    else:
        die("give --footprint FILE or --point LAT LON")
    key = args.parish or props.get("parish") or detect_parish(lat0, lon0)
    p = parish(key)
    proj = Proj(lat0, lon0)
    if lonlat_polys:
        fp = Shape([proj.rings(rs) for rs in lonlat_polys])
    else:
        fp = Shape([[[(0.0, 0.0), (0.01, 0.0), (0.0, 0.01)]]])
    radius_m = args.radius_mi * M_PER_MI
    env = envelope_filter(proj.pad(bb, radius_m))
    # Tax agents ("RYAN, LLC - C/O") appear on many unrelated parcels, so they are not owner matches.
    own = [o.strip().upper() for x in props.get("owners") or [] for o in x.split(";")
           if o.strip() and "C/O" not in o.upper() and len(o.strip()) >= 6]
    res = {"parish": key, "parish_name": p["name"], "origin": origin, "radius_mi": args.radius_mi,
           "occupied_structures": [], "residential_zoning": [], "notes": []}

    def dist(geom):
        if "x" in geom:
            return fp.distance_to(proj.xy(geom["x"], geom["y"]), radius_m)
        return fp.distance_to(proj.rings(geom["rings"]), radius_m)

    zones, industrial, commercial = [], set(), set()
    if any(s.get("owner_field") for s in p.get("structures") or []):
        zones, industrial, commercial = load_workplace_zones(p, env, res)
    zone_idx = shape_index(zones)

    for s in p.get("structures") or []:
        try:
            oid_field = oid_field_of(s["url"])
            fields = [oid_field, s.get("owner_field")] + (s.get("private_fields") or [] if args.private else [])
            feats = query(s["url"], s["base_where"], env, fields=",".join(dict.fromkeys(x for x in fields if x)))
            res_ids = set(get_json(s["url"] + "/query", dict(env, where="(%s) AND (%s)" % (s["base_where"], s["residential_where"]),
                                                              returnIdsOnly="true")).get("objectIds") or [])
        except SourceDown as e:
            res["notes"].append("%s unavailable: %s" % (s["label"], e))
            continue
        resid, other, near = [], [], []
        facility_owned = 0
        workplaces = collections.Counter()
        if zone_idx and not s.get("owner_field"):
            res["notes"].append("%s names no owner, so its likely dwellings were not screened for workplaces" % s["label"])
        for f in feats:
            g = f.get("geometry")
            if not g:
                continue
            d = dist(g)
            oid = f["attributes"].get(oid_field)
            # Small buildings owned by the facility itself are guard shacks and outbuildings, not homes.
            if oid in res_ids and own and s.get("owner_field"):
                bo = (f["attributes"].get(s["owner_field"]) or "").upper()
                if any(o in bo for o in own):
                    res_ids.discard(oid)
                    facility_owned += 1
            # A small building on a business-park lot, a utility's land or a company's industrial
            # tract is a workplace; counting it as a home overstates who lives near the site.
            if oid in res_ids and zone_idx and s.get("owner_field") and d <= radius_m:
                rp = (g["x"], g["y"]) if "x" in g else interior_point(g["rings"])
                why = workplace_reason(find_in(zone_idx, rp), fmtv(f["attributes"].get(s["owner_field"]), None),
                                       industrial, commercial)
                if why:
                    res_ids.discard(oid)
                    workplaces[why] += 1
            (resid if oid in res_ids else other).append(d)
            if not args.private:
                f["attributes"].pop(s.get("owner_field"), None)
            if args.private and oid in res_ids and d <= radius_m:
                near.append((d, {k: fmtv(v, None) for k, v in f["attributes"].items() if k != oid_field and fmtv(v, None) not in (None, "")}))
        row = {"label": s["label"], "source_url": s["url"], "authority": s["authority"], "vintage": vintage(s["url"]),
               "basis": s["residential_basis"], "residential": summarize(resid, args.radius_mi),
               "other_within_radius": sum(1 for d in other if 0 < d <= radius_m),
               "other_inside_footprint": sum(1 for d in other if d == 0),
               "facility_owned_small_buildings": facility_owned,
               "workplaces_set_aside": dict(workplaces)}
        if args.private:
            row["nearest_private"] = [dict(a, ft=round(d * FT_PER_M)) for d, a in sorted(near, key=lambda t: t[0])[:args.top]]
        res["occupied_structures"].append(row)

    pl = p["parcels"]
    zsrc = [z for z in p.get("zoning") or [] if z.get("residential_codes")]
    parcels_cache = None
    for z in zsrc:
        try:
            ztypes = field_types(z["url"])
            where = "%s IN (%s)" % (z["code_field"], ",".join(sql_lit(c, ztypes.get(z["code_field"])) for c in z["residential_codes"]))
            zones = [(fmtv(f["attributes"].get(z["code_field"]), None), f["geometry"]["rings"])
                     for f in query(z["url"], where, env) if (f.get("geometry") or {}).get("rings")]
            if parcels_cache is None:
                ptypes = field_types(pl["url"])
                pfields = list(dict.fromkeys(sum(([v] if isinstance(v, str) else v for k, v in pl["field_map"].items()
                                                  if k in ("pin", "owner", "situs")), [])))
                parcels_cache = [(canon(f["attributes"], pl["field_map"], ptypes), f["geometry"]["rings"])
                                 for f in query(pl["url"], scoped(pl), spatial=env, fields=",".join(pfields), max_records=pl["max_records"])
                                 if (f.get("geometry") or {}).get("rings")]
        except SourceDown as e:
            res["notes"].append("%s unavailable: %s" % (z["label"], e))
            continue
        zone_d = [dist({"rings": zr}) for _, zr in zones]
        zbb = [bbox_of(zr) for _, zr in zones]
        dists, near = [], []
        for a, rings in parcels_cache:
            if str(a.get("pin")) in pins:
                continue
            ip = interior_point(rings)
            code = next((zones[i][0] for i in range(len(zones))
                         if zbb[i][0] <= ip[0] <= zbb[i][2] and zbb[i][1] <= ip[1] <= zbb[i][3] and inside(ip, zones[i][1])), None)
            if code is None:
                continue
            d = dist({"rings": rings})
            dists.append(d)
            if args.private and d <= radius_m:
                near.append((d, {"pin": a.get("pin"), "owner": a.get("owner"), "situs": a.get("situs"), "zone": code}))
        row = {"label": z["label"], "source_url": z["url"], "authority": z["authority"], "vintage": vintage(z["url"]),
               "residential_codes": z["residential_codes"], "parcels": summarize(dists, args.radius_mi),
               "nearest_residential_district_ft": round(min(zone_d) * FT_PER_M) if zone_d else None,
               "parcel_source": pl["url"]}
        if zone_d and min(zone_d) == 0:
            row["note"] = "a residential zoning district touches or overlaps the footprint"
        if args.private:
            row["nearest_private"] = [dict(a, ft=round(d * FT_PER_M)) for d, a in sorted(near, key=lambda t: t[0])[:args.top]]
        res["residential_zoning"].append(row)
    if p.get("zoning_gap"):
        res["notes"].append(p["zoning_gap"])
    if not p.get("structures") and p.get("structures_gap"):
        res["notes"].insert(0, p["structures_gap"])
    return res


def cmd_adjoining(args):
    """Owners of record of the parcels touching or near a footprint (or a point), nearest first."""
    if args.footprint:
        lonlat_polys, props = geojson_rings(args.footprint)
        if not lonlat_polys:
            die("no geometry in %s" % args.footprint)
        bb = bbox_union([bbox_of(r) for r in lonlat_polys])
        origin = "footprint %s (%s acres)" % (args.footprint, props.get("acres", "?"))
    elif args.point:
        lat, lon = args.point
        lonlat_polys, props, bb = None, {}, (lon, lat, lon, lat)
        origin = "point %s, %s" % (lat, lon)
    else:
        die("give --footprint FILE or --point LAT LON")
    lat0, lon0 = (bb[1] + bb[3]) / 2, (bb[0] + bb[2]) / 2
    key = args.parish or props.get("parish") or detect_parish(lat0, lon0)
    p = parish(key)
    pl = p["parcels"]
    proj = Proj(lat0, lon0)
    fp = Shape([proj.rings(rs) for rs in lonlat_polys]) if lonlat_polys else None
    q0 = proj.xy(bb[0], bb[1])
    within_m = args.within_ft / FT_PER_M
    own_pins = {str(x) for x in props.get("pins") or []}
    types = field_types(pl["url"])
    feats = query(pl["url"], scoped(pl), envelope_filter(proj.pad(bb, within_m + 30)), max_records=pl["max_records"])
    by_pin, ownerless = {}, []
    for f in feats:
        rings = (f.get("geometry") or {}).get("rings")
        if not rings:
            continue
        xy = proj.rings(rings)
        d = fp.distance_to(xy, within_m) if fp else Shape([xy]).distance_to(q0, within_m)
        if d > within_m:
            continue
        a = canon(f["attributes"], pl["field_map"], types)
        pin = a.get("pin")
        if pin not in (None, "") and str(pin) in own_pins:
            continue
        ac = area_m2(xy) / SQM_PER_ACRE
        # Whole-polygon acres overstate what lies in the footprint (one touching polygon can be miles long).
        if fp and d == 0:
            pts = sample_points(xy, 400)
            in_ac = ac * sum(1 for q in pts if fp.contains(q)) / len(pts) if pts else 0.0
        else:
            in_ac = 0.0 if fp else None
        if pin in (None, ""):
            ownerless.append({"ft": round(d * FT_PER_M), "acres": ac, "in": in_ac})
            continue
        r = by_pin.get(str(pin))
        if r:
            r["ft"] = min(r["ft"], round(d * FT_PER_M))
            r["parcel_acres"] = round(r["parcel_acres"] + ac, 1)
            if in_ac is not None:
                r["acres_in_footprint"] = round(r["acres_in_footprint"] + in_ac, 1)
            r["polygons"] += 1
            continue
        ip = interior_point(rings)
        o = owner_for(p, a, rings, ip)
        r = {"pin": pin, "owner": o.get("name"), "ft": round(d * FT_PER_M), "parcel_acres": round(ac, 1),
             "acres_in_footprint": round(in_ac, 1) if in_ac is not None else None, "polygons": 1,
             "legal": a.get("legal"), "owner_authority": o.get("authority")}
        if args.mail:
            r["mail"] = o.get("mail")
        by_pin[str(pin)] = r
    rows = sorted(by_pin.values(), key=lambda r: (r["ft"], str(r["owner"])))
    owners = collections.OrderedDict()
    for r in rows:
        owners.setdefault(r["owner"] or "(no owner in source)", []).append(r["pin"])
    res = {"parish": key, "parish_name": p["name"], "origin": origin, "within_ft": args.within_ft,
           "excluded_footprint_pins": sorted(own_pins), "source_url": pl["url"], "authority": pl["authority"],
           "vintage": vintage(pl["url"]), "stale": pl.get("stale"), "parcels": rows,
           "owners": [{"owner": k, "pins": v} for k, v in owners.items()],
           "footprint_acres": props.get("acres"),
           "acres_note": ("parcel_acres is each parcel's whole area as drawn in the layer (only the polygons within "
                          "range); acres_in_footprint is the part inside the footprint, sampled on a grid"),
           "ownerless_polygons": {"count": len(ownerless), "nearest_ft": sorted(x["ft"] for x in ownerless)[:5],
                                  "parcel_acres": round(sum(x["acres"] for x in ownerless), 1),
                                  "acres_in_footprint": round(sum(x["in"] for x in ownerless), 1) if fp else None}}
    if ownerless:
        res["ownerless_note"] = p.get("null_owner_note") or ("polygons with no parcel number or owner in this layer; "
                                                             "check bayou:la-state-lands, then the assessor or Clerk")
    return res


# ---------------------------------------------------------------- homes (one row per door)

# Address-point unit types that mark a home in a building too big to pass the small-footprint test
# (apartments, trailer lots), and the ones that mark a business or a meter.
RES_UNIT_TYPES = {"APT", "UNIT", "TRLR", "LOT", "REAR", "FRNT"}
NONRES_UNIT_TYPES = {"STE", "STOR", "UTIL", "PS"}


def norm_addr(s):
    return " ".join(re.sub(r"[^A-Z0-9 ]", " ", (s or "").upper()).split())


def door_key(address, unit):
    return norm_addr(address) + ("#" + norm_addr(unit) if norm_addr(unit) else "")


def same_house(mail, address):
    """True when the owner's mailing text contains the door's house number and first street word.

    Mailing lines carry suffix and spelling noise ("603 LAC VERRET DR" vs "603 LAC VERRET DRIVE.") and
    sometimes a care-of name in front ("SMITH, JO 14075 RIVER RD."), so the pair is searched anywhere.
    """
    t = norm_addr(address).split()
    if len(t) < 2 or not t[0].isdigit():
        return False
    return (" %s %s " % (t[0], t[1])) in (" %s " % norm_addr(mail))


# "14075 RIVER RD, LULING LA 70070" as some building layers store it.
ADDR_TAIL = re.compile(r"^\s*(.*?)\s*,\s*([A-Z .']+?)\s+LA\s+(\d{5})", re.I)
PUBLIC_OWNER = re.compile(r"\b(DOTD|DEPT\.? OF TRANSP|STATE OF LOUISIANA|SCHOOL BOARD|PARISH (COUNCIL|GOVERNMENT)|LEVEE|DRAINAGE)\b", re.I)
# A small building on a utility's land is a substation house or a meter shed, not a home.
UTILITY_OWNER = re.compile(r"\b(ENTERGY|CLECO|SWEPCO|ATMOS|CENTERPOINT|RAILROAD|RAILWAY|RAIL ROAD|PIPE ?LINE|TELEPHONE|"
                           r"BELLSOUTH|ELECTRIC (CO|COOP|MEMBERSHIP)|POWER (CO|COMPANY)|GAS (CO|COMPANY)|WATERWORKS)\b", re.I)
# Entity owners. In a commercial district a small building owned by one is a shop or an office;
# in a residential district it is usually a rental home, so the test is applied only there.
BUSINESS_OWNER = re.compile(r"\b(L\.? ?L\.? ?C|INC|INCORPORATED|CORP|CORPORATION|COMPANY|CO|L\.? ?P|LTD|ENTERPRISES|"
                            r"INDUSTRIES|HOLDINGS|PARTNERSHIP|BANK)\b\.?", re.I)
# Public bodies and investment vehicles that the two patterns above miss ("ST. CHARLES PARISH",
# "... LAW ENFORCEMENT DISTRICT", "... DST").
OTHER_NONPERSON = re.compile(r"\b(PARISH|DISTRICT|AUTHORITY|COUNCIL|ASSOCIATION|DST|EXEMPT?)\b", re.I)


def person_owner(owner):
    """True when the owner of record reads as one or more people rather than a company or public body."""
    return bool(owner) and not (BUSINESS_OWNER.search(owner) or PUBLIC_OWNER.search(owner) or OTHER_NONPERSON.search(owner))


def workplace_reason(zone, owner, industrial, commercial):
    """Why a small building is a workplace rather than a home, or None.

    People do live inside industrial districts (fenceline towns), and they are the ones to reach, so a
    building there counts as a workplace only when a company or public body owns it, or no owner is known.
    """
    if owner and UTILITY_OWNER.search(owner):
        return "utility, railroad or pipeline owner"
    if zone in industrial and not person_owner(owner):
        return "not person-owned, in an industrial zoning district"
    if zone in commercial and owner and BUSINESS_OWNER.search(owner):
        return "business owner in a commercial zoning district"
    return None


def shape_index(pairs):
    """[(value, rings)] -> a list find_in() can search, with each polygon's bounding box."""
    return [(bbox_of(r), v, r) for v, r in pairs]


def find_in(index, pt):
    for bb, v, r in index:
        if bb[0] <= pt[0] <= bb[2] and bb[1] <= pt[1] <= bb[3] and inside(pt, r):
            return v
    return None


def load_workplace_zones(p, env, res, proj=None):
    """Zoning polygons of the districts a parish entry marks industrial_codes or commercial_codes.

    Returns (zones [(code, rings)], industrial codes, commercial codes); rings are lon/lat, or local
    metres when proj is given. Adds the layer to res["sources"], or a note when there is none.
    """
    zones, industrial, commercial = [], set(), set()
    for z in p.get("zoning") or []:
        if z.get("overlay") or not z.get("code_field") or not (z.get("industrial_codes") or z.get("commercial_codes")):
            continue
        try:
            for f in query(z["url"], "1=1", env, fields=z["code_field"]):
                rings = (f.get("geometry") or {}).get("rings")
                if rings:
                    code = (fmtv(f["attributes"].get(z["code_field"]), None) or "").strip().upper()
                    zones.append((code, proj.rings(rings) if proj else rings))
        except SourceDown as e:
            res["notes"].append("%s unavailable, so workplaces were not set aside by zoning: %s" % (z["label"], e))
            continue
        industrial |= {c.upper() for c in z.get("industrial_codes") or ()}
        commercial |= {c.upper() for c in z.get("commercial_codes") or ()}
        res.setdefault("sources", []).append({"label": z["label"] + " (to set aside workplaces)", "source_url": z["url"],
                                              "authority": z["authority"], "vintage": vintage(z["url"])})
    if not zones:
        res["notes"].append("no industrial or commercial district from a registered zoning layer (one with industrial_codes "
                            "or commercial_codes) covers this area, so no small buildings were set aside as workplaces")
    return zones, industrial, commercial


def split_tail(address):
    m = ADDR_TAIL.match(address or "")
    return (m.group(1), m.group(2).strip().upper(), m.group(3)) if m else (address, None, None)


def split_street(address):
    t = norm_addr(address).split()
    if t and t[0].isdigit():
        return int(t[0]), " ".join(t[1:])
    return None, " ".join(t)


def homes_core(whole, parts, structs, points, parcels, radius_m, exclude=(), keep_unbuilt=True,
               res_units=RES_UNIT_TYPES, nonres_units=NONRES_UNIT_TYPES, zones=(), industrial=frozenset(),
               commercial=frozenset(), parcel_shapes=None, aside=None):
    """Doors within radius_m of `whole`, each with its distance to the whole and to each named part.

    structs: [{"geom": xy point or xy rings, "residential": bool, "owner", "address", "pin", "sqft"}]
    points:  [{"xy", "address", "unit_type", "unit", "city", "zip", "pin", "lonlat"}]  (address points)
    parcels: {pin: {"owner", "mail", "situs"}}
    zones:   [(district code, xy rings)]; doors in an `industrial` district not owned by a person, and
             business-owned doors in a `commercial` one, are set aside, because a mailing or a knock there
             reaches a workplace.
    parcel_shapes: [(pin, xy rings)] or None. When given, an address point with no pin takes the pin of
             the parcel under it, and one with neither a building nor a parcel (a highway or a
             right-of-way address) is set aside.
    aside:   a list to receive the set-aside doors (address, unit, pin, ft, zone, reason) for review.
    Returns (rows, excluded counts). Pure: no network, so tests can feed it fixtures.
    """
    excl = collections.Counter()
    zone_bb = shape_index(zones)
    parcel_bb = shape_index(parcel_shapes or ())
    find = find_in

    def rep_point(geom):
        return interior_point(geom) if isinstance(geom, list) else geom

    def screen(geom, owner, built, pin):
        """Why a door is not a home, or None; and the zoning district it sits in."""
        z = find(zone_bb, rep_point(geom)) if zone_bb else None
        if not built and parcel_shapes is not None and pin in (None, ""):
            return "no building and no parcel (highway, right-of-way or water)", z
        return workplace_reason(z, owner, industrial, commercial), z

    aside_keys = set()

    def set_aside(reason, address, unit, pin, d, z):
        key = door_key(address, unit)
        if key in aside_keys:
            excl["duplicate address"] += 1
            return
        aside_keys.add(key)
        excl[reason] += 1
        if aside is not None:
            aside.append({"address": address, "unit": unit, "pin": pin, "ft": round(d * FT_PER_M), "zone": z, "reason": reason})
    poly_idx = collections.defaultdict(list)
    CELL = 50.0
    for i, s in enumerate(structs):
        if isinstance(s["geom"], list):
            bb = bbox_of(s["geom"])
            s["_bb"] = bb
            for gx in range(int(bb[0] // CELL), int(bb[2] // CELL) + 1):
                for gy in range(int(bb[1] // CELL), int(bb[3] // CELL) + 1):
                    poly_idx[(gx, gy)].append(i)

    def containing(xy):
        for i in poly_idx.get((int(xy[0] // CELL), int(xy[1] // CELL)), ()):
            bb = structs[i]["_bb"]
            if bb[0] <= xy[0] <= bb[2] and bb[1] <= xy[1] <= bb[3] and inside(xy, structs[i]["geom"]):
                return i
        return None

    by_pin = collections.defaultdict(list)
    for i, s in enumerate(structs):
        if s["residential"] and s.get("pin") not in (None, ""):
            by_pin[str(s["pin"])].append(i)

    def same_parcel(xy, pin, address):
        """Nearest likely dwelling on the point's own parcel, within 100 m: points placed at a parcel
        centroid or a driveway miss the building they belong to. A building that carries a different
        address of its own is another door on the same lot, so it is skipped."""
        best, bi = 100.0, None
        for i in by_pin.get(str(pin), ()) if pin not in (None, "") else ():
            own = structs[i].get("address")
            if own and door_key(split_tail(own)[0], None) != door_key(address, None):
                continue
            d = Shape([structs[i]["geom"]]).distance_to(xy) if isinstance(structs[i]["geom"], list) else math.dist(xy, structs[i]["geom"])
            if d < best:
                best, bi = d, i
        return bi

    pats = [x.strip().upper() for x in exclude if x.strip()]

    def owner_of(pin, s=None):
        o = (parcels.get(str(pin)) or {}).get("owner") if pin not in (None, "") else None
        return o or (s or {}).get("owner")

    def excluded_owner(o):
        return bool(o and pats and any(p in o.upper() for p in pats))

    doors, used = {}, set()

    def add(key, row):
        if key in doors and doors[key]["_d"] <= row["_d"]:
            excl["duplicate address"] += 1
            return
        if key in doors:
            excl["duplicate address"] += 1
        doors[key] = row

    for pt in points:
        if not pt.get("address"):
            excl["address point with no address"] += 1
            continue
        if whole.distance_to(pt["xy"], radius_m + 200) > radius_m + 200:
            continue
        ut = norm_addr(pt.get("unit_type"))
        if ut in nonres_units:
            excl["business or utility unit type (%s)" % ut] += 1
            continue
        pin = pt.get("pin")
        if pin in (None, "") and parcel_bb:
            pin = find(parcel_bb, pt["xy"])
        si = containing(pt["xy"])
        if si is None:
            si = same_parcel(pt["xy"], pin, pt["address"])
        s = structs[si] if si is not None else None
        if s is not None:
            used.add(si)
        if s is not None and s["residential"]:
            kind = "house"
        elif s is not None and ut in res_units:
            kind = "unit in a large building"
        elif s is not None:
            excl["in a building outside the dwelling test (large, or a public owner)"] += 1
            continue
        elif PUBLIC_OWNER.search("%s %s" % (pin or "", owner_of(pin) or "")):
            excl["no building, on a public owner's parcel (road, levee, school)"] += 1
            continue
        elif ut in res_units:
            kind = "unit, no building mapped"
        elif keep_unbuilt:
            kind = "no building mapped"
        else:
            excl["no building mapped"] += 1
            continue
        o = owner_of(pin, s)
        if excluded_owner(o):
            excl["owner excluded (%s)" % ", ".join(pats)] += 1
            continue
        geom = s["geom"] if s is not None else pt["xy"]
        d = whole.distance_to(geom, radius_m)
        if d > radius_m:
            continue
        unit = " ".join(x for x in (pt.get("unit_type"), pt.get("unit")) if norm_addr(x)) or None
        why, z = screen(geom, o, s is not None, pin)
        if why:
            set_aside(why, pt["address"], unit, pin, d, z)
            continue
        add(door_key(pt["address"], pt.get("unit")), {
            "_d": d, "_geom": geom, "address": pt["address"], "unit": unit,
            "city": pt.get("city"), "state": pt.get("state"), "zip": pt.get("zip"), "pin": pin, "kind": kind,
            "lonlat": pt.get("lonlat"), "zone": z, "_owner": o})

    unaddressed = 0
    for i, s in enumerate(structs):
        if i in used or not s["residential"]:
            continue
        if whole.distance_to(s["geom"], radius_m) > radius_m:
            continue
        addr, city, zipc = split_tail(s.get("address") or (parcels.get(str(s.get("pin"))) or {}).get("situs"))
        if not addr or not split_street(addr)[0]:
            unaddressed += 1
            continue
        o = owner_of(s.get("pin"), s)
        if excluded_owner(o):
            excl["owner excluded (%s)" % ", ".join(pats)] += 1
            continue
        d = whole.distance_to(s["geom"], radius_m)
        why, z = screen(s["geom"], o, True, s.get("pin"))
        if why:
            set_aside(why, addr, None, s.get("pin"), d, z)
            continue
        add(door_key(addr, None), {
            "_d": d, "_geom": s["geom"], "address": addr, "unit": None,
            "city": s.get("city") or city, "zip": s.get("zip") or zipc, "pin": s.get("pin"), "lonlat": s.get("lonlat"),
            "kind": "house (address from the building or parcel layer)" if points else "house", "zone": z, "_owner": o})
    if unaddressed:
        excl["likely dwelling with no address of its own (sheds, garages, second buildings)"] += unaddressed

    rows = []
    for r in doors.values():
        d, g = r.pop("_d"), r.pop("_geom")
        o = r.pop("_owner")
        r["ft"] = round(d * FT_PER_M)
        r["part_ft"] = {name: round(sh.distance_to(g) * FT_PER_M) for name, sh in parts}
        if parts:
            r["nearest_part"] = min(r["part_ft"], key=r["part_ft"].get)
        par = parcels.get(str(r.get("pin"))) or {}
        mail = par.get("mail") or ""
        r["owner_occupied"] = same_house(mail, r["address"]) if mail else None
        r["_owner"], r["_mail"] = o, par.get("mail")
        n, st = split_street(r["address"])
        r["number"], r["street"] = n, st
        rows.append(r)
    rows.sort(key=lambda r: (r["ft"], r["street"], r["number"] or 0, r["unit"] or ""))
    return rows, excl


def read_address_file(path):
    """Address points from a CSV (lat, lon, address[, unit, city, state, zip]) or a GeoJSON of Points.

    For places with no registered layer: a parish 911 address-point export obtained by records
    request, a county GIS download, or a list the organizers keep themselves.
    """
    out = []
    if path.lower().endswith((".geojson", ".json")):
        with open(path) as fh:
            g = json.load(fh)
        for f in g.get("features") or []:
            geom, pr = f.get("geometry") or {}, {k.lower(): v for k, v in (f.get("properties") or {}).items()}
            if geom.get("type") == "Point":
                out.append(dict(pr, lon=geom["coordinates"][0], lat=geom["coordinates"][1]))
    else:
        import csv
        with open(path, newline="") as fh:
            for r in csv.DictReader(fh):
                out.append({k.strip().lower(): (v or "").strip() for k, v in r.items() if k})
    rows = []
    for r in out:
        try:
            lat, lon = float(r.get("lat") or r.get("latitude")), float(r.get("lon") or r.get("lng") or r.get("longitude"))
        except (TypeError, ValueError):
            continue
        rows.append({"lat": lat, "lon": lon, "address": r.get("address") or r.get("fulladdr"), "unit": r.get("unit") or None,
                     "city": r.get("city") or None, "state": r.get("state") or None, "zip": r.get("zip") or None,
                     "pin": r.get("pin") or r.get("parcel") or None})
    if not rows:
        die("no usable rows in %s (need lat, lon and address columns, or GeoJSON Points with an address property)" % path)
    return rows


def cmd_homes(args):
    """Every home within a radius of a footprint, one row per address, nearest first (household-only output)."""
    lonlat_polys, props = geojson_rings(args.footprint)
    if not lonlat_polys:
        die("no geometry in %s" % args.footprint)
    with open(args.footprint) as fh:
        g = json.load(fh)
    feats = g["features"] if g.get("type") == "FeatureCollection" else [g]
    bb = bbox_union([bbox_of(r) for r in lonlat_polys])
    lat0, lon0 = (bb[1] + bb[3]) / 2, (bb[0] + bb[2]) / 2
    if args.addresses:
        key, p = args.parish or "address-file", {"name": "address file %s" % args.addresses}
    else:
        key = args.parish or props.get("parish") or detect_parish(lat0, lon0)
        p = parish(key)
    proj = Proj(lat0, lon0)
    whole = Shape([proj.rings(rs) for rs in lonlat_polys])
    parts = collections.OrderedDict()
    if args.part_field:
        for f in feats:
            name = (f.get("properties") or {}).get(args.part_field)
            geom = f.get("geometry") or {}
            polys = [geom["coordinates"]] if geom.get("type") == "Polygon" else geom.get("coordinates") or []
            if name not in (None, ""):
                parts.setdefault(str(name), []).extend(proj.rings(rs) for rs in polys)
        if not parts:
            die("no feature in %s has a %r property" % (args.footprint, args.part_field))
    parts = [(k, Shape(v)) for k, v in parts.items()]
    radius_m = args.radius_mi * M_PER_MI
    env = envelope_filter(proj.pad(bb, radius_m + 60))
    exclude = [x for x in (args.exclude_owner or "").split("|") if x.strip()]
    exclude += [o.strip() for x in props.get("owners") or [] for o in x.split(";")
                if o.strip() and "C/O" not in o.upper() and len(o.strip()) >= 6]
    res = {"parish": key, "parish_name": p["name"], "origin": "footprint %s" % args.footprint,
           "radius_mi": args.radius_mi, "parts": [k for k, _ in parts], "excluded_owners": exclude,
           "privacy": ("HOUSEHOLD/ORGANIZER-ONLY: home addresses. Keep out of git, campaign sites, email tools and "
                       "shared drives; see canvass-lists SKILL.md."), "sources": [], "notes": []}
    if args.addresses:
        pts = [{"xy": proj.xy(r["lon"], r["lat"]), "lonlat": [r["lon"], r["lat"]], "address": r["address"], "unit_type": None,
                "unit": r["unit"], "city": r["city"], "zip": r["zip"], "pin": r["pin"], "state": r["state"]} for r in read_address_file(args.addresses)]
        if args.exclude_owner:
            res["notes"].append("--exclude-owner ignored: an address file carries no owners; remove the applicant's addresses from the file")
        rows, excl = homes_core(whole, parts, [], pts, {}, radius_m, [], keep_unbuilt=True)
        for r in rows:
            r.pop("_owner"), r.pop("_mail")
            r["kind"] = "address from file"
        res.update(homes=rows, top=args.top, excluded=dict(excl), kinds={"address from file": len(rows)},
                   summary=summarize([r["ft"] / FT_PER_M for r in rows], args.radius_mi),
                   method="one row per address in the supplied file, distance edge to edge from the point to the footprint; "
                          "duplicates keep the nearest; every row is taken as a home, so the file's own selection decides that")
        res["sources"].append({"label": "address file (user-supplied)", "source_url": os.path.abspath(args.addresses),
                               "authority": "user-supplied", "vintage": "as supplied"})
        return res
    if not p.get("structures"):
        res["notes"].append(p.get("structures_gap") or "no structures layer registered for this parish")
        res["homes"], res["excluded"] = [], {}
        return res

    pl = p["parcels"]
    fmap = pl["field_map"]
    parcels, parcel_shapes = {}, None
    if "owner" in fmap:
        ptypes = field_types(pl["url"])
        pf = list(dict.fromkeys(sum(([v] if isinstance(v, str) else v for k, v in fmap.items()
                                     if k in ("pin", "owner", "owner_mail", "situs")), [])))
        parcel_shapes = []
        for f in query(pl["url"], scoped(pl), spatial=env, fields=",".join(pf), max_records=pl["max_records"]):
            a = canon(f["attributes"], fmap, ptypes)
            if a.get("pin") not in (None, ""):
                parcels[str(a["pin"])] = {"owner": a.get("owner"), "mail": a.get("owner_mail"), "situs": a.get("situs")}
                if (f.get("geometry") or {}).get("rings"):
                    parcel_shapes.append((str(a["pin"]), proj.rings(f["geometry"]["rings"])))
        res["sources"].append({"label": "parcels (owner, mailing address, situs)", "source_url": pl["url"],
                               "authority": pl["authority"], "vintage": vintage(pl["url"]), "stale": pl.get("stale")})
    else:
        res["notes"].append("parcel layer has no owner field here, so owner-occupied and --exclude-owner by parcel are unavailable")

    structs, pts = [], []
    for s in p["structures"]:
        oid_field = oid_field_of(s["url"])
        fields = [oid_field, s.get("owner_field"), s.get("address_field"), s.get("pin_field"), s.get("city_field"), s.get("zip_field")]
        feats_s = query(s["url"], s["base_where"], env, fields=",".join(dict.fromkeys(x for x in fields if x)))
        res_ids = set(get_json(s["url"] + "/query", dict(env, where="(%s) AND (%s)" % (s["base_where"], s["residential_where"]),
                                                          returnIdsOnly="true")).get("objectIds") or [])
        for f in feats_s:
            geom = f.get("geometry") or {}
            at = f["attributes"]
            if "x" in geom:
                xy = proj.xy(geom["x"], geom["y"])
                lonlat = [round(geom["x"], 6), round(geom["y"], 6)]
            elif geom.get("rings"):
                xy = proj.rings(geom["rings"])
                ip = interior_point(geom["rings"])
                lonlat = [round(ip[0], 6), round(ip[1], 6)]
            else:
                continue
            structs.append({"geom": xy, "residential": at.get(oid_field) in res_ids,
                            "owner": fmtv(at.get(s.get("owner_field")), None) if s.get("owner_field") else None,
                            "address": fmtv(at.get(s.get("address_field")), None) if s.get("address_field") else None,
                            "pin": fmtv(at.get(s.get("pin_field")), None) if s.get("pin_field") else None,
                            "city": fmtv(at.get(s.get("city_field")), None) if s.get("city_field") else None,
                            "zip": fmtv(at.get(s.get("zip_field")), None) if s.get("zip_field") else None,
                            "lonlat": lonlat})
        res["sources"].append({"label": s["label"], "source_url": s["url"], "authority": s["authority"],
                               "vintage": vintage(s["url"]), "basis": s["residential_basis"]})

    ad = p.get("addresses") or {}
    if ad.get("full_field") and ad.get("doors") and ad["url"] not in {s["url"] for s in p["structures"]}:
        aliases = ad.get("city_aliases") or {}
        fl = [ad["full_field"], ad.get("unit_type_field"), ad.get("unit_field"), ad.get("city_field"), ad.get("zip_field"), ad.get("pin_field")]
        for f in query(ad["url"], ad.get("base_where") or "1=1", env, fields=",".join(dict.fromkeys(x for x in fl if x))):
            geom = f.get("geometry") or {}
            if "x" not in geom:
                continue
            at = f["attributes"]
            city = fmtv(at.get(ad.get("city_field")), None) if ad.get("city_field") else None
            pts.append({"xy": proj.xy(geom["x"], geom["y"]), "lonlat": [round(geom["x"], 6), round(geom["y"], 6)],
                        "address": fmtv(at.get(ad["full_field"]), None),
                        "unit_type": fmtv(at.get(ad.get("unit_type_field")), None) if ad.get("unit_type_field") else None,
                        "unit": fmtv(at.get(ad.get("unit_field")), None) if ad.get("unit_field") else None,
                        "city": aliases.get(city, city), "zip": fmtv(at.get(ad.get("zip_field")), None) if ad.get("zip_field") else None,
                        "pin": fmtv(at.get(ad.get("pin_field")), None) if ad.get("pin_field") else None})
        res["sources"].append({"label": "address points (the doors)", "source_url": ad["url"], "authority": ad["authority"],
                               "vintage": vintage(ad["url"])})

    zones, industrial, commercial = load_workplace_zones(p, env, res, proj)
    aside = []
    rows, excl = homes_core(whole, parts, structs, pts, parcels, radius_m, exclude, keep_unbuilt=not args.require_building,
                            res_units={u.upper() for u in ad.get("res_unit_types") or RES_UNIT_TYPES},
                            nonres_units={u.upper() for u in ad.get("nonres_unit_types") or NONRES_UNIT_TYPES},
                            zones=zones, industrial=industrial, commercial=commercial,
                            parcel_shapes=parcel_shapes, aside=aside)
    res["set_aside"] = sorted(aside, key=lambda r: r["ft"])
    for r in rows:
        o, m = r.pop("_owner"), r.pop("_mail")
        if args.owner_names:
            r["owner"] = o
        if args.owner_mail:
            r["owner_mail"] = m
    res["homes"] = rows
    res["top"] = args.top
    res["excluded"] = dict(excl)
    res["kinds"] = dict(collections.Counter(r["kind"] for r in rows))
    res["summary"] = summarize([r["ft"] / FT_PER_M for r in rows], args.radius_mi)
    res["method"] = ("one row per address: address points matched to the building that contains them, distance edge to edge "
                     "from that building (or the point when none is mapped) to the footprint; likely dwellings with no address "
                     "point take the building's or parcel's address; duplicates keep the nearest; doors in an industrial "
                     "zoning district not owned by a person, business-owned doors in a commercial one, utility-owned doors and address points with "
                     "neither a building nor a parcel are set aside (listed under set_aside for review)")
    if pl.get("stale"):
        res["notes"].append("owner data STALE: %s" % pl["stale"])
    return res


def cmd_plss(args):
    """BLM CadNSDI section polygons as a GeoJSON origin for `adjoining` or `receptors`."""
    m = re.fullmatch(r"\s*(\d+)\s*([NS])\s*", args.township.upper())
    n = re.fullmatch(r"\s*(\d+)\s*([EW])\s*", args.range.upper())
    if not (m and n):
        die("give township like 17S and range like 1E")
    where = ("STATEABBR = 'LA' AND TWNSHPNO = '%03d' AND TWNSHPDIR = '%s' AND RANGENO = '%03d' AND RANGEDIR = '%s'"
             % (int(m.group(1)), m.group(2), int(n.group(1)), n.group(2)))
    towns = get_json(BLM_PLSS + "/1/query", {"where": where, "outFields": "PLSSID,PRINMER,TWNSHPLAB",
                                             "returnGeometry": "false"}).get("features") or []
    if args.meridian:
        towns = [t for t in towns if args.meridian.lower() in (t["attributes"]["PRINMER"] or "").lower()]
    if not towns:
        die("no Louisiana township %s %s in the BLM PLSS layer" % (args.township, args.range), 3)
    if len(towns) > 1:
        die("%s %s exists under more than one meridian (%s); pass --meridian"
            % (args.township, args.range, ", ".join(t["attributes"]["PRINMER"] for t in towns)))
    t = towns[0]["attributes"]
    secs = [str(int(x)) for x in args.sections.split(",") if x.strip()]
    feats = query(BLM_PLSS + "/2", "PLSSID = '%s' AND FRSTDIVNO IN (%s)" % (t["PLSSID"], ",".join("'%s'" % x for x in secs)))
    found = sorted({f["attributes"]["FRSTDIVNO"] for f in feats}, key=int)
    if not feats:
        die("no sections %s in %s" % (args.sections, t["PLSSID"]), 3)
    rings = [f["geometry"]["rings"] for f in feats]
    key = args.parish
    if not key:
        ip = interior_point(rings[0])
        key = detect_parish(ip[1], ip[0])
    acres = sum(area_m2(Proj(interior_point(r)[1], interior_point(r)[0]).rings(r)) for r in rings) / SQM_PER_ACRE
    props = {"parish": key, "pins": [], "plss": "%s %s (%s), sections %s" % (args.township.upper(), args.range.upper(),
             t["PRINMER"], ", ".join(found)), "acres": round(acres, 1), "source_url": BLM_PLSS + "/2",
             "generated": datetime.date.today().isoformat(),
             "note": "BLM CadNSDI section lines, a survey index and not a title boundary; check against the plat."}
    save_geojson(args.out, rings, props)
    return {"wrote": args.out, "plss": props["plss"], "plssid": t["PLSSID"], "acres": props["acres"], "parish": key,
            "missing_sections": sorted(set(secs) - set(found), key=int), "source_url": props["source_url"]}


# ---------------------------------------------------------------- overlap and lots (title checks)

def scan_intervals(rings, y0, dy, n):
    """Inside-intervals of one polygon (or one parcel's polygons) on n horizontal scanlines.

    Line i sits at y0 + (i + 0.5) * dy. Returns {i: [(x0, x1), ...]} by the even-odd rule, so holes
    come out right. Exact along x, so a strip a few metres wide is measured at any orientation
    where a count-based sample grid would step over it.
    """
    lines = collections.defaultdict(list)
    for r in rings:
        for a, b in edges(r):
            if a[1] == b[1]:
                continue
            lo, hi = (a[1], b[1]) if a[1] < b[1] else (b[1], a[1])
            # Half-open [lo, hi) so a line through a shared vertex is crossed once, not twice.
            i0 = max(0, math.ceil((lo - y0) / dy - 0.5))
            i1 = min(n - 1, math.ceil((hi - y0) / dy - 0.5) - 1)
            k = (b[0] - a[0]) / (b[1] - a[1])
            for i in range(i0, i1 + 1):
                lines[i].append(a[0] + (y0 + (i + 0.5) * dy - a[1]) * k)
    out = {}
    for i, xs in lines.items():
        xs.sort()
        out[i] = [(xs[j], xs[j + 1]) for j in range(0, len(xs) - 1, 2) if xs[j + 1] > xs[j]]
    return out


def iv_union(lists):
    allv = sorted(v for lst in lists for v in lst)
    out = []
    for a, b in allv:
        if out and a <= out[-1][1]:
            if b > out[-1][1]:
                out[-1] = (out[-1][0], b)
        else:
            out.append((a, b))
    return out


def iv_intersect(p, q):
    out, i, j = [], 0, 0
    while i < len(p) and j < len(q):
        a, b = max(p[i][0], q[j][0]), min(p[i][1], q[j][1])
        if b > a:
            out.append((a, b))
        if p[i][1] < q[j][1]:
            i += 1
        else:
            j += 1
    return out


def iv_len(v):
    return sum(b - a for a, b in v)


def overlap_core(zone_polys, applicant, neighbors, edge_m=30 / FT_PER_M, step_m=1.0, walk_m=3.0):
    """Zone coverage by the applicant's parcels and each neighbour's spill into the zones, in metres.

    zone_polys: list of xy polygons (each a ring list). applicant / neighbors: {pin: list of xy polygons}.
    Returns a dict of square metres and metres; no network, so tests can drive it from fixtures.

    The control: a neighbour's area inside the zones is divided by the length of the applicant's outer
    boundary lying within edge_m of that neighbour. Tax-map slop spreads a thin, similar depth along
    every neighbour; a neighbour whose depth stands far above the others along the same boundary is
    the one to take to the conveyance record.
    """
    zb = bbox_union([bbox_of(rs) for rs in zone_polys])
    n = int(math.ceil((zb[3] - zb[1]) / step_m)) + 1
    y0 = zb[1]

    def iv_of(polys):
        per = [scan_intervals(rs, y0, step_m, n) for rs in polys]
        return {i: iv_union([d.get(i, []) for d in per]) for i in set().union(*per)} if per else {}

    zone = iv_of(zone_polys)
    app_iv = {pin: iv_of(polys) for pin, polys in applicant.items()}
    app_union = {i: iv_union([d.get(i, []) for d in app_iv.values()]) for i in zone}

    def in_zone(iv):
        return step_m * sum(iv_len(iv_intersect(iv.get(i, []), zone[i])) for i in zone)

    zone_m2 = step_m * sum(iv_len(v) for v in zone.values())
    covered_m2 = in_zone(app_union)
    app_rows = {pin: in_zone(iv) for pin, iv in app_iv.items()}

    # Walk the applicant's outer boundary. Lot lines between two applicant parcels are internal: a short
    # perpendicular offset lands inside an applicant parcel on both sides.
    app_shapes = [Shape(polys) for polys in applicant.values()]

    def in_app(p):
        return any(s.contains(p) for s in app_shapes)
    samples = []
    for polys in applicant.values():
        for rs in polys:
            for r in rs:
                for a, b in edges(r):
                    L = math.hypot(b[0] - a[0], b[1] - a[1])
                    if L == 0:
                        continue
                    k = max(1, int(math.ceil(L / walk_m)))
                    ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
                    for j in range(k):
                        t = (j + 0.5) / k
                        p = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
                        if in_app((p[0] - uy * 0.5, p[1] + ux * 0.5)) and in_app((p[0] + uy * 0.5, p[1] - ux * 0.5)):
                            continue
                        samples.append((p, L / k))
    outer_m = sum(w for _, w in samples)

    rows, nb_union = {}, []
    for pin, polys in neighbors.items():
        iv = iv_of(polys)
        nb_union.append(iv)
        sh = Shape(polys)
        bb = sh.bbox
        edge = 0.0
        for p, w in samples:
            if bb[0] - edge_m <= p[0] <= bb[2] + edge_m and bb[1] - edge_m <= p[1] <= bb[3] + edge_m:
                if sh.contains(p) or sh.nearest_edge(p, edge_m) <= edge_m:
                    edge += w
        rows[pin] = {"in_zone_m2": in_zone(iv), "edge_m": edge}
    nbu = {i: iv_union([d.get(i, []) for d in nb_union]) for i in zone}
    uncovered = {i: iv_subtract(zone[i], app_union[i]) for i in zone}
    left_m2 = step_m * sum(iv_len(v) for v in uncovered.values())
    left_unparcelled = step_m * sum(iv_len(iv_subtract(uncovered[i], nbu[i])) for i in zone)
    return {"zone_m2": zone_m2, "covered_m2": covered_m2, "uncovered_m2": left_m2,
            "uncovered_unparcelled_m2": left_unparcelled, "applicant": app_rows, "neighbors": rows,
            "outer_boundary_m": outer_m}


def iv_subtract(p, q):
    out = []
    for a, b in p:
        cur = a
        for c, d in q:
            if d <= cur or c >= b:
                continue
            if c > cur:
                out.append((cur, c))
            cur = max(cur, d)
            if cur >= b:
                break
        if cur < b:
            out.append((cur, b))
    return out


def lonlat_check(polys, path):
    for rs in polys:
        for r in rs:
            for pt in r:
                if not (-180 <= pt[0] <= 180 and -90 <= pt[1] <= 90):
                    die("%s has coordinates like %s, which are not longitude/latitude. Reproject it to "
                        "EPSG:4326 first (GeoJSON is lon/lat by spec), e.g. ogr2ogr -t_srs EPSG:4326 out.geojson %s"
                        % (path, pt[:2], path))


def parcels_file(path):
    """{pin: {"owner": str, "polys": [lon/lat polygons]}} from a GeoJSON whose features carry pin and owner."""
    with open(path) as fh:
        g = json.load(fh)
    out = collections.OrderedDict()
    for f in g.get("features") or []:
        pr = f.get("properties") or {}
        geom = f.get("geometry") or {}
        polys = [geom["coordinates"]] if geom.get("type") == "Polygon" else geom.get("coordinates") or []
        pin = str(pr.get("pin") or (pr.get("pins") or ["(no parcel number)"])[0])
        e = out.setdefault(pin, {"owner": pr.get("owner") or "; ".join(pr.get("owners") or []) or None, "polys": []})
        e["polys"].extend(polys)
    return out


def cmd_overlap(args):
    """How much of a rezoning (or permit) area the applicant's parcels cover, and who owns the rest."""
    zone_ll, zprops = geojson_rings(args.zones)
    zone_ll = [rs for rs in zone_ll if rs and len(rs[0]) > 2]
    if not zone_ll:
        die("no polygons in %s" % args.zones)
    lonlat_check(zone_ll, args.zones)
    pins = [s.strip() for s in (args.pins or "").split(",") if s.strip()]
    if not pins:
        die("give --pins: the parcels the applicant says it owns")
    bb = bbox_union([bbox_of(rs) for rs in zone_ll])
    lat0, lon0 = (bb[1] + bb[3]) / 2, (bb[0] + bb[2]) / 2
    proj = Proj(lat0, lon0)
    edge_m = args.edge_ft / FT_PER_M
    meta = {"zones": args.zones, "pins": pins, "edge_ft": args.edge_ft}
    if args.parcels_file:
        allp = parcels_file(args.parcels_file)
        for e in allp.values():
            lonlat_check(e["polys"], args.parcels_file)
        meta.update(source=args.parcels_file, authority="file")
    else:
        key = args.parish or detect_parish(lat0, lon0)
        p = parish(key)
        pl = p["parcels"]
        types = field_types(pl["url"])
        f = pl["field_map"]["pin"]
        feats = query(pl["url"], scoped(pl), envelope_filter(proj.pad(bb, edge_m + 30)), max_records=pl["max_records"])
        feats += query(pl["url"], scoped(pl, "%s IN (%s)" % (f, ",".join(sql_lit(x, types.get(f)) for x in pins))),
                       max_records=pl["max_records"])
        oidf = oid_field_of(pl["url"])
        allp, seen = collections.OrderedDict(), set()
        for x in feats:
            rings = (x.get("geometry") or {}).get("rings")
            # The envelope and the pin query both return the applicant's own polygons.
            oid = x["attributes"].get(oidf)
            if not rings or (oid is not None and oid in seen):
                continue
            seen.add(oid)
            a = canon(x["attributes"], pl["field_map"], types)
            pin = str(a.get("pin")) if a.get("pin") not in (None, "") else "(no parcel number)"
            e = allp.get(pin)
            if e is None:
                o = owner_for(p, a, rings, interior_point(rings))
                e = allp[pin] = {"owner": o.get("name"), "polys": [], "legal": a.get("legal"),
                                 "last_transfer": a.get("last_transfer")}
            e["polys"].append(rings)
        meta.update(parish=key, parish_name=p["name"], source=pl["url"], authority=pl["authority"],
                    vintage=vintage(pl["url"]), currency=roll_currency(pl), stale=pl.get("stale"))
    missing = [x for x in pins if x not in allp]
    if missing:
        meta["missing_pins"] = missing
    xy = {pin: [proj.rings(rs) for rs in e["polys"]] for pin, e in allp.items()}
    app = {pin: xy[pin] for pin in pins if pin in xy}
    if not app:
        die("none of the --pins were found", 3)
    zone_xy = [proj.rings(rs) for rs in zone_ll]
    zb = bbox_union([bbox_of(rs) for rs in zone_xy])
    pad = edge_m + 1
    nb = {}
    for pin, polys in xy.items():
        if pin in app:
            continue
        b = bbox_union([bbox_of(rs) for rs in polys])
        if b[0] > zb[2] + pad or b[2] < zb[0] - pad or b[1] > zb[3] + pad or b[3] < zb[1] - pad:
            continue
        nb[pin] = polys
    r = overlap_core(zone_xy, app, nb, edge_m=edge_m, step_m=args.step_ft / FT_PER_M)
    ac = lambda m2: round(m2 / SQM_PER_ACRE, 2)
    rows = []
    for pin, v in r["neighbors"].items():
        ift, iac = v["edge_m"] * FT_PER_M, v["in_zone_m2"] / SQM_PER_ACRE
        if ift < args.min_edge_ft and iac < 0.05:
            continue
        whole = sum(area_m2(rs) for rs in nb[pin])
        share = v["in_zone_m2"] / whole if whole else 0.0
        row = {"pin": pin, "owner": allp[pin].get("owner"), "acres_in_zones": round(iac, 2),
               "share_of_parcel_in_zones": round(share, 3),
               "shared_edge_ft": round(ift), "acres_per_1000ft": round(1000 * iac / ift, 2) if ift else None,
               "mean_depth_ft": round(v["in_zone_m2"] * FT_PER_M ** 2 / ift, 1) if ift else None}
        # A whole lot inside the zones is a different signal from a strip along the boundary, and the
        # clearer one; it can share no edge with the applicant at all (a lot across a road).
        if share >= 0.5:
            row["flag"] = "lot mostly inside the zones"
        elif iac >= 0.05 and not ift:
            row["flag"] = "in the zones but shares no edge with the applicant"
        for k in ("legal", "last_transfer"):
            if allp[pin].get(k):
                row[k] = allp[pin][k]
        rows.append(row)
    rows.sort(key=lambda x: ("flag" not in x, -(x["acres_per_1000ft"] or 0), -x["acres_in_zones"]))
    ratios = sorted(x["acres_per_1000ft"] for x in rows if x["acres_per_1000ft"] is not None
                    and x["shared_edge_ft"] >= args.min_edge_ft)
    meta.update(
        zone_acres=ac(r["zone_m2"]), covered_acres=ac(r["covered_m2"]), uncovered_acres=ac(r["uncovered_m2"]),
        uncovered_unparcelled_acres=ac(r["uncovered_unparcelled_m2"]),
        applicant=[{"pin": pin, "owner": allp[pin].get("owner"), "acres_in_zones": ac(m2)} for pin, m2 in r["applicant"].items()],
        neighbors=rows, applicant_outer_boundary_ft=round(r["outer_boundary_m"] * FT_PER_M),
        median_acres_per_1000ft=ratios[len(ratios) // 2] if ratios else None,
        slop_reference=("a uniform tax-map offset of 25 ft along a shared edge gives 0.57 ac per 1,000 ft; 50 ft gives 1.15. "
                        "Read each neighbour against the others on the same boundary, not against a fixed cut-off."),
        method=("areas by horizontal scanlines %g ft apart, exact along each line; shared edge = the applicant's outer "
                "boundary (lot lines between its own parcels left out) within %g ft of the neighbour, walked in 3 m steps"
                % (args.step_ft, args.edge_ft)))
    return meta


def cmd_lots(args):
    """Every parcel in a subdivision (an old plantation, a tract), with owner and last transfer."""
    if not args.parish:
        die("lots needs --parish")
    p = parish(args.parish)
    pl = p["parcels"]
    fld = pl.get("subdivision_field")
    if not fld:
        die("%s's registry entry has no subdivision_field; search by owner, or read the legal description "
            "with `adjoining` around the tract instead" % p["name"], 4)
    types = field_types(pl["url"])
    pat = args.subdivision.strip().upper().replace("'", "''")
    feats = query(pl["url"], scoped(pl, "UPPER(%s) LIKE '%%%s%%'" % (fld, pat)), max_records=pl["max_records"])
    by_pin = collections.OrderedDict()
    for x in feats:
        rings = (x.get("geometry") or {}).get("rings") or []
        a = canon(x["attributes"], pl["field_map"], types)
        pin = str(a.get("pin"))
        ac = area_m2(Proj(interior_point(rings)[1], interior_point(rings)[0]).rings(rings)) / SQM_PER_ACRE if rings else 0
        if pin in by_pin:
            by_pin[pin]["acres"] = round(by_pin[pin]["acres"] + ac, 1)
            by_pin[pin]["polygons"] += 1
            continue
        own = a.get("owner") or ""
        flags = coown_flags(own)
        by_pin[pin] = {"pin": pin, "owner": own or None, "legal": a.get("legal"), "acres": round(ac, 1),
                       "last_transfer": a.get("last_transfer"), "polygons": 1, "flags": flags}
    rows = sorted(by_pin.values(), key=lambda r: (str(r["legal"] or ""), r["pin"]))
    return {"parish": args.parish, "parish_name": p["name"], "subdivision": args.subdivision, "parcels": rows,
            "source_url": pl["url"], "authority": pl["authority"], "vintage": vintage(pl["url"]),
            "currency": roll_currency(pl), "stale": pl.get("stale"),
            "flag_note": ("ET ALS and heirs/succession mark land that may be held in indivision; a sale by some of "
                          "those owners may not carry the others' shares. '2nd owner line' is weaker: it is often a "
                          "spouse or a care-of agent, sometimes a co-owner. Each is a lead for the conveyance record, "
                          "not a finding."),
            "roll_note": ("owner and last transfer are the assessment roll's, which can trail the conveyance record "
                          "by months; check recent acts in eclerks-land-index before relying on who owns a lot now")}


# ---------------------------------------------------------------- route (parcels along a line)

# Small-scale national layers (EIA/BTS pipelines) draw a 160-mile line with a couple of dozen
# vertices; a corridor drawn from them can sit hundreds of feet to miles off the real alignment.
COARSE_MIN_WIDTH_FT = 2000
COARSE_SOURCE = re.compile(r"\b(BTS|EIA|NPMS)\b|CrudeOil_Pipelines|NaturalGas_Pipelines|HGL_Pipelines", re.I)
# Bayou Bridge in the BTS layer averages ~36,000 ft per segment; an imagery-traced HIFLD line ~680 ft.
COARSE_MEAN_SEGMENT_FT = 5000
PUBLIC_BODY = re.compile(r"\b(DOTD|DEPT\.? OF|DEPARTMENT OF|STATE OF LOUISIANA|UNITED STATES|U\.? ?S\.? ?A|SCHOOL BOARD|"
                         r"PARISH|POLICE JURY|LEVEE|DRAINAGE|DISTRICT|AUTHORITY|COUNCIL|CITY OF|TOWN OF|VILLAGE OF|"
                         r"PORT OF|COMMISSION)\b", re.I)


def coown_flags(owner):
    """Marks on an owner-of-record line that the land may be held in indivision (La. C.C. arts. 797-818)."""
    own = owner or ""
    flags = []
    if re.search(r"\bET\s*AL", own, re.I):
        flags.append("ET ALS")
    if ";" in own or " & " in own:
        flags.append("2nd owner line")
    if re.search(r"\b(HEIRS?|SUCC(ESSION)?|ESTATE)\b", own, re.I):
        flags.append("heirs/succession")
    return flags


def owner_kind(owner):
    if not owner:
        return "unknown"
    if UTILITY_OWNER.search(owner):
        return "utility, railroad or pipeline"
    if PUBLIC_BODY.search(owner):
        return "public body"
    if BUSINESS_OWNER.search(owner) or OTHER_NONPERSON.search(owner):
        return "company or other entity"
    return "person or family"


def geojson_lines(path):
    """Every LineString part in a GeoJSON file (lon/lat), plus the first feature's properties.

    Polygons are refused rather than read as lines: a corridor already drawn as a polygon is a
    footprint, and `adjoining --footprint` is the command for it.
    """
    with open(path) as fh:
        g = json.load(fh)
    feats = g["features"] if g.get("type") == "FeatureCollection" else [g if g.get("type") == "Feature" else {"geometry": g}]
    lines, kinds = [], set()
    for f in feats:
        geom = f.get("geometry") or {}
        kinds.add(geom.get("type"))
        if geom.get("type") == "LineString":
            lines.append(geom["coordinates"])
        elif geom.get("type") == "MultiLineString":
            lines.extend(geom["coordinates"])
    if not lines:
        die("%s holds no LineString (found %s). Draw the route's centreline as a line; for a corridor "
            "already drawn as a polygon use `adjoining --footprint`." % (path, ", ".join(sorted(map(str, kinds)))))
    for ln in lines:
        for pt in ln:
            if not (-180 <= pt[0] <= 180 and -90 <= pt[1] <= 90):
                die("%s has coordinates like %s, which are not longitude/latitude; reproject it to EPSG:4326"
                    % (path, pt[:2]))
    return lines, (feats[0].get("properties") or {}) if feats else {}


def densify(lines_xy, step_m):
    """Points every ~step_m along each line: (x, y, nx, ny, weight_m), weight being the length each stands for."""
    pts = []
    for ln in lines_xy:
        for a, b in zip(ln, ln[1:]):
            L = math.hypot(b[0] - a[0], b[1] - a[1])
            if L == 0:
                continue
            n = max(1, int(math.ceil(L / step_m)))
            ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
            for k in range(n):
                t = (k + 0.5) / n
                pts.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, -uy, ux, L / n))
    return pts


class PointIndex:
    def __init__(self, pts, cs=50.0):
        self.cs, self.pts, self.grid = cs, pts, collections.defaultdict(list)
        for i, p in enumerate(pts):
            self.grid[(int(p[0] // cs), int(p[1] // cs))].append(i)

    def within_bbox(self, bb):
        cs = self.cs
        for i in range(int(bb[0] // cs), int(bb[2] // cs) + 1):
            for j in range(int(bb[1] // cs), int(bb[3] // cs) + 1):
                for k in self.grid.get((i, j), ()):
                    p = self.pts[k]
                    if bb[0] <= p[0] <= bb[2] and bb[1] <= p[1] <= bb[3]:
                        yield k


def route_core(pts, parcels, half_m, within_m, across_step_m=1.5):
    """Measure each parcel against a densified centreline.

    parcels: {pin: [xy polygon ring lists]}. Returns ({pin: {crossing_m, corridor_m2, dist_m, along_m}}, covered).
    A parcel is measured by points, not vertex-to-edge distance, because one long route segment can cross
    a narrow lot with no route vertex anywhere near it. Also returns the indices of points inside any parcel.
    """
    idx = PointIndex(pts)
    reach = max(half_m, within_m)
    n_x = min(40, max(2, int(math.ceil(2 * half_m / across_step_m)))) if half_m > 0 else 0
    offs = [(-half_m + 2 * half_m * (j + 0.5) / n_x) for j in range(n_x)]
    covered = set()
    out = {}
    for pin, polys in parcels.items():
        crossing = area = 0.0
        best, first = math.inf, None
        for rs in polys:
            if not rs or not any(rs):
                continue
            bb = bbox_of(rs)
            cand = list(idx.within_bbox((bb[0] - reach, bb[1] - reach, bb[2] + reach, bb[3] + reach)))
            if not cand:
                continue
            shp = Shape([rs])
            for k in cand:
                x, y, nx, ny, w = pts[k]
                if inside((x, y), rs):
                    crossing += w
                    covered.add(k)
                    d = 0.0
                else:
                    d = shp.nearest_edge((x, y), reach)
                if d <= reach and (first is None or k < first):
                    first = k
                best = min(best, d)
                if d <= half_m and n_x:
                    hits = sum(1 for o in offs if inside((x + nx * o, y + ny * o), rs))
                    area += hits * w * (2 * half_m / n_x)
        if best <= within_m or crossing > 0 or area > 0:
            out[pin] = {"crossing_m": crossing, "corridor_m2": area, "dist_m": best,
                        "along_m": sum(p[4] for p in pts[:first]) if first is not None else None}
    return out, covered


def corridor_polys(lines_xy, half_m, sides=12):
    """The corridor as overlapping per-segment rectangles plus a polygon at each joint (xy rings).

    Overlap is harmless to edge-to-edge distance from outside: an inner edge is never nearer than the boundary.
    """
    polys = []
    for ln in lines_xy:
        for a, b in zip(ln, ln[1:]):
            L = math.hypot(b[0] - a[0], b[1] - a[1])
            if L == 0:
                continue
            nx, ny = -(b[1] - a[1]) / L * half_m, (b[0] - a[0]) / L * half_m
            r = [(a[0] + nx, a[1] + ny), (b[0] + nx, b[1] + ny), (b[0] - nx, b[1] - ny), (a[0] - nx, a[1] - ny)]
            polys.append([r + [r[0]]])
        for v in ln[1:-1]:
            r = [(v[0] + half_m * math.cos(2 * math.pi * k / sides), v[1] + half_m * math.sin(2 * math.pi * k / sides))
                 for k in range(sides)]
            polys.append([r + [r[0]]])
    return polys


def county_shapes(bb):
    """TIGERweb counties meeting a lon/lat bbox, as (geoid, name, lon/lat rings), generalized to ~20 m."""
    feats = get_json(TIGER_COUNTIES + "/query", dict(envelope_filter(bb), outFields="GEOID,NAME", returnGeometry="true",
                                                     outSR=4326, maxAllowableOffset=0.0002)).get("features") or []
    return [(f["attributes"]["GEOID"], f["attributes"]["NAME"], (f.get("geometry") or {}).get("rings") or [])
            for f in feats]


def parishes_in_reach(tile_pts, county_shapes_xy, own, reach_m, every=5):
    """Other counties whose boundary lies within reach of a tile's centreline points.

    Rivers and bayous are parish lines and routes follow them, so a corridor whose centreline stays in
    one parish can still cover tracts in the next. Returns [(geoid, name)] excluding `own`.
    """
    out = []
    sample = tile_pts[::every] + tile_pts[-1:]
    for g, n, shp in county_shapes_xy:
        if shp is None or (g, n) == own:
            continue
        if any(shp.contains(p) or shp.nearest_edge(p, reach_m) <= reach_m for p in sample):
            out.append((g, n))
    return out


def registry_by_fips():
    return {p.get("fips"): k for k, p in REG["parishes"].items() if p.get("fips")}


def cmd_route(args):
    """Owners of record of every parcel a route centreline crosses or passes within reach of."""
    lines_ll, props = geojson_lines(args.route)
    if args.width_ft <= 0:
        die("--width-ft must be positive")
    coarse = bool(args.coarse)
    if coarse and args.width_ft < COARSE_MIN_WIDTH_FT:
        die("--coarse marks a line from a small-scale national layer (EIA/BTS, 'not intended to be viewed beyond "
            "1:1,000,000'); its true alignment can be hundreds of feet to miles away. Use --width-ft %d or more, and "
            "treat the result as a search area, not a landowner list." % COARSE_MIN_WIDTH_FT)
    half_m = args.width_ft / 2 / FT_PER_M
    within_m = max(half_m, args.within_ft / FT_PER_M) if args.within_ft is not None else half_m + 50 / FT_PER_M
    bb = bbox_union([bbox_of([ln]) for ln in lines_ll])
    proj = Proj((bb[1] + bb[3]) / 2, (bb[0] + bb[2]) / 2)
    lines_xy = [[proj.xy(p[0], p[1]) for p in ln] for ln in lines_ll]
    if args.step_ft is None:
        args.step_ft = max(10.0, args.width_ft / 20)
    pts = densify(lines_xy, args.step_ft / FT_PER_M)
    total_m = sum(p[4] for p in pts)
    segs = sum(max(0, len(ln) - 1) for ln in lines_xy) or 1
    mean_seg_ft = total_m * FT_PER_M / segs
    src = " ".join(str(props.get(k) or "") for k in ("source", "name"))
    if not coarse and not args.trust_line and (COARSE_SOURCE.search(src) or mean_seg_ft > COARSE_MEAN_SEGMENT_FT):
        die("this line looks too coarse for a landowner list (%s; mean segment %.0f ft). Lines from the national "
            "pipeline layers are drawn for 1:1,000,000. Trace the alignment from the applicant's plats or alignment "
            "sheets; or rerun with --coarse --width-ft %d for a search area; or pass --trust-line if you drew it "
            "yourself and its long straight runs are real."
            % ("source: " + src.strip() if COARSE_SOURCE.search(src) else "sparse vertices", mean_seg_ft, COARSE_MIN_WIDTH_FT))
    exclude = [s.strip().upper() for s in (args.exclude_owner or "").split("|") if s.strip()]

    def unproj(x, y):
        return (proj.lon0 + x / proj.kx, proj.lat0 + y / proj.ky)

    parcels_xy, meta, coverage, gaps = {}, {}, collections.OrderedDict(), []
    read = set(range(len(pts)))  # points in a stretch whose parcels were read
    if args.parcels_file:
        for pin, e in parcels_file(args.parcels_file).items():
            lonlat_check(e["polys"], args.parcels_file)
            parcels_xy[pin] = [proj.rings(rs) for rs in e["polys"]]
            meta[pin] = {"parish": args.parish or props.get("parish"), "owner": e["owner"], "authority": "user file",
                         "source_url": args.parcels_file}
        coverage["parcels file"] = {"route_ft": round(total_m * FT_PER_M)}
    else:
        counties = county_shapes(proj.pad(bb, within_m))
        reg = registry_by_fips()
        cxy = [(g, n, Shape([proj.rings(rs)]) if rs else None) for g, n, rs in counties]

        def county_at(k):
            x, y = pts[k][0], pts[k][1]
            return next(((g, n) for g, n, s in cxy if s and s.contains((x, y))), (None, "outside every parish"))

        # County polygons have thousands of vertices, so test every 20th point and fill in point by
        # point only where two samples disagree; a boundary still lands on the exact point.
        S = 20
        samples = {k: county_at(k) for k in list(range(0, len(pts), S)) + [len(pts) - 1]}
        where = [None] * len(pts)
        keys = sorted(samples)
        for a, b in zip(keys, keys[1:] + [None]):
            if b is None:
                where[a] = samples[a]
                continue
            same = samples[a] == samples[b]
            for k in range(a, b):
                where[k] = samples[a] if same else (samples[k] if k in samples else county_at(k))
        runs = []  # consecutive points in one parish, cut into ~2 km tiles for envelope queries
        for k, (g, n) in enumerate(where):
            if runs and runs[-1][0] == g and runs[-1][3] < 2000:
                runs[-1][2].append(k)
                runs[-1] = (g, n, runs[-1][2], runs[-1][3] + pts[k][4])
            else:
                runs.append((g, n, [k], pts[k][4]))
        seen, spill = {}, collections.OrderedDict()

        def usable(g):
            key = reg.get(g)
            p = REG["parishes"].get(key) if key else None
            if not p or p.get("status") == "unprobed":
                return None, ("registry stub, not probed" if p else ("not in the registry" if g else "no parish"))
            return key, None

        for g, n, ks, length in runs:
            key, why = usable(g)
            c = coverage.setdefault(n, {"fips": g, "registry": reg.get(g), "route_m": 0.0})
            c["route_m"] += length
            if why:
                c["status"] = why
                read.difference_update(ks)
            xs = [pts[k][0] for k in ks]
            ys = [pts[k][1] for k in ks]
            lo, hi = unproj(min(xs) - within_m - 30, min(ys) - within_m - 30), unproj(max(xs) + within_m + 30, max(ys) + within_m + 30)
            # The ~20 m allows for the generalized county lines.
            near = parishes_in_reach([pts[k][:2] for k in ks], cxy, (g, n), within_m + 20)
            for g2, n2 in near:
                k2, why2 = usable(g2)
                spill.setdefault(n2, {"fips": g2, "registry": reg.get(g2), "status": why2 or "corridor reaches it; parcels read"})
            for qkey in ([key] if key else []) + [usable(g2)[0] for g2, _ in near if usable(g2)[0]]:
                pl = parish(qkey)["parcels"]
                types = seen.setdefault(qkey, (field_types(pl["url"]), {}))
                for f in query(pl["url"], scoped(pl), envelope_filter((lo[0], lo[1], hi[0], hi[1])), max_records=pl["max_records"]):
                    oid = f["attributes"].get(oid_field_of(pl["url"]))
                    if oid not in types[1]:
                        types[1][oid] = f
        for key, (types, feats) in seen.items():
            p = parish(key)
            pl = p["parcels"]
            for oid, f in feats.items():
                rings = (f.get("geometry") or {}).get("rings")
                if not rings:
                    continue
                a = canon(f["attributes"], pl["field_map"], types)
                pin = a.get("pin")
                pk = "%s:%s" % (key, pin if pin not in (None, "") else "oid%s" % oid)
                parcels_xy.setdefault(pk, []).append(proj.rings(rings))
                meta.setdefault(pk, {"parish": key, "pin": pin, "attrs": a, "rings": rings, "unnumbered": pin in (None, "")})
        for n, c in coverage.items():
            c["route_ft"] = round(c.pop("route_m") * FT_PER_M)
            if c.get("status"):
                gaps.append({"parish": n, "route_ft": c["route_ft"], "status": c["status"]})
        for n, c in spill.items():
            if n in coverage:
                continue
            coverage[n] = dict(c, route_ft=0)
            if c["status"] != "corridor reaches it; parcels read":
                gaps.append({"parish": n, "route_ft": 0, "status": "corridor reaches it, but " + c["status"]})

    measured, covered = route_core(pts, parcels_xy, half_m, within_m)
    on_none = sum(pts[k][4] for k in read - covered)
    rows, unnumbered = [], []
    for pk, mres in measured.items():
        m = meta[pk]
        if args.parcels_file:
            owner = {"name": m["owner"], "authority": m["authority"], "source_url": m["source_url"]}
            pin, legal = pk, None
        elif m.get("unnumbered"):
            unnumbered.append({"parish": m["parish"], "crossing_ft": round(mres["crossing_m"] * FT_PER_M),
                               "dist_ft": round(mres["dist_m"] * FT_PER_M)})
            continue
        else:
            p = parish(m["parish"])
            owner = owner_for(p, m["attrs"], m["rings"], interior_point(m["rings"]))
            pin, legal = m["pin"], m["attrs"].get("legal")
        name = owner.get("name")
        if name and any(s in name.upper() for s in exclude):
            continue
        ac = sum(area_m2(rs) for rs in parcels_xy[pk]) / SQM_PER_ACRE
        r = {"parish": m["parish"], "pin": pin, "owner": name, "kind": owner_kind(name), "flags": coown_flags(name),
             "crossing_ft": round(mres["crossing_m"] * FT_PER_M), "acres_in_corridor": round(mres["corridor_m2"] / SQM_PER_ACRE, 2),
             "dist_ft": round(mres["dist_m"] * FT_PER_M),
             "along_ft": round(mres["along_m"] * FT_PER_M) if mres["along_m"] is not None else None,
             "parcel_acres": round(ac, 1), "legal": legal,
             "owner_authority": owner.get("authority"), "owner_source": owner.get("source_url")}
        if owner.get("stale"):
            r["stale"] = owner["stale"]
        if args.mail:
            r["mail"] = owner.get("mail")
        if not args.parcels_file:
            r["last_transfer"] = m["attrs"].get("last_transfer")
        rows.append(r)
    # Station order: where each parcel first comes within reach of the line, so the list reads like alignment sheets.
    rows.sort(key=lambda r: (r["along_ft"] if r["along_ft"] is not None else math.inf, r["dist_ft"]))
    owners = collections.OrderedDict()
    for r in rows:
        o = owners.setdefault((r["owner"] or "(no owner in source)"), {"owner": r["owner"], "kind": r["kind"],
                                                                     "pins": [], "crossing_ft": 0, "acres_in_corridor": 0.0,
                                                                     "flags": []})
        o["pins"].append(r["pin"])
        o["crossing_ft"] += r["crossing_ft"]
        o["acres_in_corridor"] = round(o["acres_in_corridor"] + r["acres_in_corridor"], 2)
        o["flags"] = sorted(set(o["flags"]) | set(r["flags"]))
    crossed = [r for r in rows if r["crossing_ft"] > 0]
    res = {"route": args.route, "route_ft": round(total_m * FT_PER_M), "route_mi": round(total_m / M_PER_MI, 2),
           "width_ft": args.width_ft, "within_ft": round(within_m * FT_PER_M), "coarse": coarse,
           "route_source": props.get("source") or props.get("name"), "coverage": coverage, "gaps": gaps,
           "on_no_parcel_ft": round(on_none * FT_PER_M), "parcels": rows,
           "owners": list(owners.values()),
           "counts": {"parcels_crossed": len(crossed), "parcels_near": len(rows) - len(crossed),
                      "owners_crossed": len({r["owner"] for r in crossed}),
                      "co_owned_crossed": sum(1 for r in crossed if set(r["flags"]) & {"ET ALS", "heirs/succession"}),
                      "by_kind": dict(collections.Counter(r["kind"] for r in crossed))},
           "unnumbered_polygons": unnumbered,
           "method": ("centreline densified every %s ft; a parcel is crossed when a point lies inside it, crossing_ft "
                      "sums those points' spacing; acres_in_corridor samples transects %s ft wide at each point within "
                      "half the width of the parcel; dist_ft is the nearest centreline point to the parcel edge"
                      % (args.step_ft, args.width_ft)),
           "honesty": ["a parcel layer is not a survey: tax-map lines are off by tens of feet, so parcels within that of "
                       "the corridor edge are listed as near, not crossed",
                       "the corridor width is yours; the applicant's permanent servitude and temporary workspace widths "
                       "come from its plats (R.S. 19:2.2(C)(5)) or alignment sheets",
                       "owners are the assessment roll's, not title; co-owners in indivision are usually not all on the roll"]}
    if coarse:
        res["honesty"].insert(0, "COARSE ROUTE: the line came from a small-scale layer; this is a search area, not a list "
                                 "of the landowners on the route. Do not mail anyone from it")
    if args.out:
        polys = corridor_polys(lines_xy, half_m)
        ll = [[[list(unproj(x, y)) for x, y in r] for r in rs] for rs in polys]
        with open(args.out, "w") as fh:
            json.dump({"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {
                "kind": "route corridor", "width_ft": args.width_ft, "route": args.route,
                "acres": round(total_m * 2 * half_m / SQM_PER_ACRE, 1),
                "owners": [s for s in exclude]}, "geometry": {"type": "MultiPolygon", "coordinates": ll}}]}, fh)
        res["corridor_file"] = args.out
    return res


def cmd_health(args):
    keys = [args.parish] if args.parish else [k for k, v in REG["parishes"].items() if v.get("status") != "unprobed"]
    out = []
    for key in keys:
        p = parish(key)
        layers = [("parcels", p["parcels"])]
        layers += [("owner", s) for s in p.get("owner_sources") or []]
        if p.get("owner_fallback"):
            layers.append(("owner-fallback", p["owner_fallback"]))
        layers += [("zoning", z) for z in p.get("zoning") or []]
        layers += [("structures", s) for s in p.get("structures") or []]
        if p.get("addresses"):
            layers.append(("addresses", p["addresses"]))
        for role, spec in layers:
            row = {"parish": key, "role": role, "source_url": spec["url"], "authority": spec["authority"]}
            try:
                info = layer_info(spec["url"], cache=False)
                row["name"] = info.get("name")
                row["max_records"] = info.get("maxRecordCount")
                row["count"] = count(spec["url"], scoped(spec), cache=False)
                row["vintage"] = vintage(spec["url"])
                row["status"] = "ok"
                vc = spec.get("vintage_check")
                if vc and vc["method"] == "max_date":
                    st = json.dumps([{"statisticType": "max", "onStatisticField": vc["field"], "outStatisticFieldName": "m"}])
                    r = get_json(spec["url"] + "/query", {"where": scoped(spec), "outStatistics": st}, cache=False)
                    m = (r.get("features") or [{}])[0].get("attributes", {}).get("m")
                    if m:
                        row["currency"] = "max %s = %s" % (vc["field"], iso(m) if isinstance(m, (int, float)) else m)
                elif vc and vc["method"] == "recent_count":
                    since = (datetime.date.today() - datetime.timedelta(days=vc["days"])).isoformat()
                    n = None
                    for form in ("%s >= DATE '%s'", "%s >= TIMESTAMP '%s 00:00:00'"):
                        try:
                            n = count(spec["url"], scoped(spec, form % (vc["field"], since)), cache=False)
                            break
                        except SourceDown:
                            continue
                    row["currency"] = "%s parcels with %s since %s" % (n, vc["field"], since)
                if spec.get("stale"):
                    row["status"] = "stale"
                    row["stale"] = spec["stale"]
            except SourceDown as e:
                row["status"] = "DOWN"
                row["error"] = str(e)
            out.append(row)
    return {"layers": out}


# ---------------------------------------------------------------- text output

def show_parcel(r):
    print("Parcel %s  (%s acres%s)" % (r["pin"], r["acres"], ", %d polygons" % r["polygons"] if r.get("polygons", 1) > 1 else ""))
    print("  source: %s [%s; %s]" % (r["source_url"], r["authority"], r["vintage"]))
    for k, v in r["attributes"].items():
        print("  %-14s %s" % (k, v))
    o = r.get("owner") or {}
    print("  OWNER: %s" % (o.get("name") or "(not in source)"))
    if o.get("mail"):
        print("  owner mail:    %s" % o["mail"])
    if o.get("source_url"):
        print("    from %s [%s; %s]" % (o["source_url"], o["authority"], o["vintage"]))
    if o.get("stale"):
        print("    STALE: %s" % o["stale"])
    if o.get("note"):
        print("    note: %s" % o["note"])
    for k, v in (o.get("extra") or {}).items():
        print("    %-12s %s" % (k, v))
    for k, v in (o.get("raw") or {}).items():
        print("    %-12s %s" % (k, v))
    for s in o.get("skipped") or []:
        print("    skipped: %s" % s)
    if r.get("assessor_link"):
        print("  assessor: %s" % r["assessor_link"])
    if "zoning" in r:
        if r.get("parcel_zoning_attr") is not None or "parcel_zoning_attr" in r:
            print("  parcel-layer zoning attribute: %s (not authoritative; see districts below)" % (r.get("parcel_zoning_attr") or "blank"))
        if r["zoning"]:
            print("  ZONING (districts intersecting the parcel):")
            for z in r["zoning"]:
                share = ("%.0f%%" % (100 * z["share"]) if z["share"] >= 0.005 else "<1%") if z["share"] else "edge"
                desc = (" - " + z["desc"]) if z.get("desc") else ""
                extra = (" " + json.dumps(z["extra"])) if z["extra"] else ""
                print("    %-6s %s%s%s  [%s, %s]" % (share, z["code"], desc, extra, z["label"], z["authority"]))
        else:
            print("  ZONING: no district in the registered layers")
        for n in r.get("zoning_notes") or []:
            print("    note: %s" % n)


def show_route(res, top):
    print("route %s: %.2f mi; corridor %s ft wide; listing parcels within %s ft of the centreline"
          % (res["route"], res["route_mi"], res["width_ft"], res["within_ft"]))
    for h in res["honesty"][:1] if res["coarse"] else []:
        print("!! " + h)
    for n, c in res["coverage"].items():
        print("  %-28s %8s ft  %s" % (n, c["route_ft"], c.get("status") or "parcels read"))
    print("  on no parcel where parcels were read (roads, water, gaps in the layer): %s ft" % res["on_no_parcel_ft"])
    k = res["counts"]
    print("crossed: %d parcels, %d owners, %d flagged as possibly co-owned; near: %d"
          % (k["parcels_crossed"], k["owners_crossed"], k["co_owned_crossed"], k["parcels_near"]))
    print("crossed by kind: %s" % "; ".join("%s %d" % kv for kv in sorted(k["by_kind"].items())))
    print("\n  %-9s %-14s %7s %7s %6s  %-34s %s" % ("station", "parcel", "cross", "dist", "ac", "owner of record", "flags"))
    for r in res["parcels"][:top]:
        print("  %9s %-14s %7s %7s %6.2f  %-34.34s %s%s" % (r["along_ft"], r["pin"], r["crossing_ft"], r["dist_ft"],
              r["acres_in_corridor"], r["owner"] or "", ", ".join(r["flags"]), "  STALE" if r.get("stale") else ""))
    if len(res["parcels"]) > top:
        print("  ... %d more (--top, or --json)" % (len(res["parcels"]) - top))
    if res["unnumbered_polygons"]:
        print("polygons with no parcel number on the route: %d (not unowned; check la-state-lands, then the assessor)"
              % len(res["unnumbered_polygons"]))
    for g in res["gaps"]:
        print("GAP: %s, %s ft of route: %s" % (g["parish"], g["route_ft"], g["status"]))
    for h in res["honesty"]:
        print("note: " + h)
    if res.get("corridor_file"):
        print("wrote corridor: %s" % res["corridor_file"])


def show(cmd, res):
    if cmd == "route":
        return show_route(res, 25)
    if cmd in ("at", "address", "parcel"):
        print("%s  %s" % (res["parish_name"], res.get("point") or res.get("pin")))
        g = res.get("geocode")
        if g:
            print("geocode: %s -> %s; used %s" % (g["input"], g["census_match"], g["used"]))
            if g.get("parish_address"):
                print("  parish address point: %s (%s ft from the Census point)" % (g["parish_address"], g["census_offset_ft"]))
        for r in res["parcels"]:
            print()
            show_parcel(r)
        for k in ("note", "assessor_link", "wrote"):
            if res.get(k):
                print("%s: %s" % (k, res[k]))
    elif cmd == "owner":
        print("%s: %d parcel(s), %.1f acres, owner matching %r" % (res["parish_name"], res["count"], res["total_acres"], res["pattern"]))
        print("owner source: %s [%s; %s]" % (res["owner_source"], res["authority"], res["vintage"]))
        if res.get("stale"):
            print("STALE: %s" % res["stale"])
        for r in res["parcels"]:
            print("  %-14s %-40.40s %8.2f ac  %s%s" % (r["pin"], r["owner"] or "", r["acres"],
                  ("%.2f mi  " % r["miles_from_near"]) if "miles_from_near" in r else "", r.get("situs") or ""))
    elif cmd == "footprint":
        print("wrote %s: %d polygon(s), %d parcel number(s), %.1f acres" % (res["wrote"], res["parcels"], len(res["pins"]), res["acres"]))
        print("selection: %s" % res["selection"])
        print("owners: %s" % "; ".join(res["owners"]))
        print("pins: %s" % ", ".join(map(str, res["pins"])))
        for k in ("cluster_rule", "clusters_found", "parcels_dropped", "missing_pins", "detached_parts", "detached_rule", "owner_source", "vintage", "stale", "geometry_notes"):
            if res.get(k) not in (None, [], ""):
                print("%s: %s" % (k, res[k]))
    elif cmd == "receptors":
        print("%s - receptors within %s mi of %s" % (res["parish_name"], res["radius_mi"], res["origin"]))
        print("\n(a) OCCUPIED RESIDENTIAL STRUCTURES (whatever the zoning)")
        for s in res["occupied_structures"]:
            show_summary(s, s["residential"])
            print("    other buildings within radius: %d; other buildings inside footprint: %d; "
                  "small buildings owned by the footprint owner (moved to other): %d"
                  % (s["other_within_radius"], s["other_inside_footprint"], s["facility_owned_small_buildings"]))
            if s.get("workplaces_set_aside"):
                print("    small buildings set aside as workplaces (moved to other): %s"
                      % "; ".join("%s %d" % kv for kv in s["workplaces_set_aside"].items()))
            print("    basis: %s" % s["basis"])
            show_private(s)
        print("\n(b) RESIDENTIALLY ZONED PARCELS")
        if not res["residential_zoning"]:
            print("  none available from the registered layers")
        for z in res["residential_zoning"]:
            show_summary(z, z["parcels"])
            nd = z["nearest_residential_district_ft"]
            print("    residential codes: %s; nearest residential district edge: %s%s"
                  % (", ".join(z["residential_codes"]), "%d ft" % nd if nd is not None else "none in search area",
                     ("  (" + z["note"] + ")") if z.get("note") else ""))
            show_private(z)
        for n in res["notes"]:
            print("note: %s" % n)
    elif cmd == "adjoining":
        print("%s - parcels within %g ft of %s" % (res["parish_name"], res["within_ft"], res["origin"]))
        print("source: %s [%s; %s]" % (res["source_url"], res["authority"], res["vintage"]))
        if res.get("stale"):
            print("STALE: %s" % res["stale"])
        if res["excluded_footprint_pins"]:
            print("excluded (the footprint's own parcels): %s" % ", ".join(res["excluded_footprint_pins"]))
        print("  %6s     %-14s %-40s %10s %10s" % ("dist", "parcel", "owner of record", "parcel ac", "in fp ac"))
        for r in res["parcels"]:
            inf = "%10.1f" % r["acres_in_footprint"] if r["acres_in_footprint"] is not None else "%10s" % "-"
            print("  %6d ft  %-14s %-40.40s %10.1f %s%s" % (r["ft"], r["pin"], r["owner"] or "(no owner in source)",
                  r["parcel_acres"], inf, ("  [%d polygons]" % r["polygons"]) if r["polygons"] > 1 else ""))
            if r.get("legal"):
                print("            legal: %.160s" % r["legal"])
            if r.get("mail"):
                print("            mail: %s" % r["mail"])
        print("%d owner(s) across %d parcel(s); %s" % (len(res["owners"]), len(res["parcels"]), res["acres_note"]))
        ol = res["ownerless_polygons"]
        if ol["count"]:
            print("ownerless polygons: %d (%.1f ac as drawn%s), nearest %s ft - %s"
                  % (ol["count"], ol["parcel_acres"], (", %.1f ac inside the footprint" % ol["acres_in_footprint"])
                     if ol["acres_in_footprint"] is not None else "", ol["nearest_ft"], res["ownerless_note"]))
    elif cmd == "plss":
        print("wrote %s: %s, %.1f acres (%s), parish %s" % (res["wrote"], res["plss"], res["acres"], res["plssid"], res["parish"]))
        print("source: %s" % res["source_url"])
        if res["missing_sections"]:
            print("missing sections: %s" % ", ".join(res["missing_sections"]))
    elif cmd == "overlap":
        print("%s - %s" % (res.get("parish_name") or "parcels file", res["zones"]))
        print("source: %s [%s%s%s]" % (res["source"], res["authority"], ("; " + res["vintage"]) if res.get("vintage") else "",
              ("; " + res["currency"]) if res.get("currency") else ""))
        if res.get("stale"):
            print("STALE: %s" % res["stale"])
        if res.get("missing_pins"):
            print("NOT FOUND: %s" % ", ".join(res["missing_pins"]))
        print("zones %.1f ac; covered by the applicant's parcels %.1f ac; not covered %.1f ac (%.1f ac of it in no parcel)"
              % (res["zone_acres"], res["covered_acres"], res["uncovered_acres"], res["uncovered_unparcelled_acres"]))
        for a in res["applicant"]:
            print("  applicant %-14s %-40.40s %8.1f ac in zones" % (a["pin"], a["owner"] or "", a["acres_in_zones"]))
        print("neighbours along the applicant's outer boundary (%d ft):" % res["applicant_outer_boundary_ft"])
        print("  %-14s %-34s %9s %6s %10s %9s %9s" % ("parcel", "owner of record", "in zones", "share", "shared ft", "ac/1000ft", "depth ft"))
        for r in res["neighbors"]:
            print("  %-14s %-34.34s %9.2f %5.0f%% %10d %9s %9s%s" % (r["pin"], r["owner"] or "", r["acres_in_zones"],
                  100 * r["share_of_parcel_in_zones"], r["shared_edge_ft"],
                  "%.2f" % r["acres_per_1000ft"] if r["acres_per_1000ft"] is not None else "-",
                  "%.0f" % r["mean_depth_ft"] if r["mean_depth_ft"] is not None else "-",
                  ("  <- " + r["flag"]) if r.get("flag") else ""))
        print("median ac/1000ft among neighbours: %s" % res["median_acres_per_1000ft"])
        print("reading: %s" % res["slop_reference"])
        print("method: %s" % res["method"])
    elif cmd == "homes":
        print("%s - homes within %g mi of %s" % (res["parish_name"], res["radius_mi"], res["origin"]))
        print(res["privacy"])
        for src in res["sources"]:
            print("source: %s [%s; %s]  %s" % (src["label"], src["authority"], src["vintage"], src["source_url"]))
            if src.get("stale"):
                print("  STALE: %s" % src["stale"])
        for n in res["notes"]:
            print("note: %s" % n)
        if not res["homes"]:
            return
        sm = res["summary"]
        print("%d address(es): inside %d; %s" % (len(res["homes"]), sm["inside_footprint"],
              "; ".join("%g-%g mi: %d" % (b["from_mi"], b["to_mi"], b["count"]) for b in sm["bands"])))
        print("kinds: %s" % "; ".join("%s %d" % kv for kv in res["kinds"].items()))
        print("left out: %s" % ("; ".join("%s %d" % kv for kv in res["excluded"].items()) or "none"))
        for r in (res.get("set_aside") or [])[:res.get("top", 15)]:
            print("  set aside %6d ft  %-34.34s %-8s %-6s %s" % (r["ft"], r["address"], r["unit"] or "", r["zone"] or "", r["reason"]))
        for r in res["homes"][:res.get("top", 15)]:
            parts = "  ".join("%s %d" % kv for kv in r["part_ft"].items())
            print("  %6d ft  %-34.34s %-8s %-12.12s %s  %s" % (r["ft"], r["address"], r["unit"] or "", r["city"] or "",
                  parts, "" if r["owner_occupied"] is None else ("owner-occupied" if r["owner_occupied"] else "owner mails elsewhere")))
        print("method: %s" % res["method"])
    elif cmd == "lots":
        print("%s - %d parcel(s) in subdivisions matching %r" % (res["parish_name"], len(res["parcels"]), res["subdivision"]))
        print("source: %s [%s; %s%s]" % (res["source_url"], res["authority"], res["vintage"],
              ("; " + res["currency"]) if res.get("currency") else ""))
        if res.get("stale"):
            print("STALE: %s" % res["stale"])
        for r in res["parcels"]:
            print("  %-14s %-40.40s %8.1f ac  %-10s %s" % (r["pin"], r["owner"] or "(no owner in source)", r["acres"],
                  r["last_transfer"] or "", ("[" + ", ".join(r["flags"]) + "]") if r["flags"] else ""))
            if r.get("legal"):
                print("                 legal: %.140s" % r["legal"])
        print("flags: %s" % res["flag_note"])
        print("roll: %s" % res["roll_note"])
    elif cmd == "health":
        for r in res["layers"]:
            print("%-11s %-15s %-6s %-15s %s" % (r["parish"], r["role"], r["status"], r["authority"], r["source_url"]))
            if r["status"] == "DOWN":
                print("    %s" % r["error"])
                continue
            print("    %s: %s records (max %s/request); %s%s" % (r.get("name"), r.get("count"), r.get("max_records"),
                  r.get("vintage"), ("; " + r["currency"]) if r.get("currency") else ""))
            if r.get("stale"):
                print("    STALE: %s" % r["stale"])


def show_summary(s, summ):
    print("  %s  [%s; %s]" % (s["label"], s["authority"], s["vintage"]))
    print("    %s" % s["source_url"])
    print("    inside footprint: %d; within radius: %d" % (summ["inside_footprint"], summ["within_radius"]))
    print("    " + "; ".join("%g-%g mi: %d" % (b["from_mi"], b["to_mi"], b["count"]) for b in summ["bands"]))
    if summ["nearest_ft"]:
        print("    nearest (edge to edge): %s" % ", ".join("%d ft (%.2f mi)" % (f, f / 5280) for f in summ["nearest_ft"]))


def show_private(s):
    for r in s.get("nearest_private") or []:
        print("      %6d ft  %s" % (r["ft"], ", ".join("%s=%s" % (k, v) for k, v in r.items() if k != "ft")))


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument("--parish", help="registry key (st-charles, ascension, st-james, ...); default: detect from the point")
    # Repeat the globals on each subcommand so they work on either side of it.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    common.add_argument("--parish", default=argparse.SUPPRESS)
    sub = ap.add_subparsers(dest="cmd", required=True)
    _add = sub.add_parser
    sub.add_parser = lambda *a, **k: _add(*a, parents=[common], **k)

    s = sub.add_parser("at", help="parcel, owner and zoning at a point")
    s.add_argument("lat", type=float)
    s.add_argument("lon", type=float)
    s.add_argument("--out", help="also write the parcel polygon as GeoJSON")

    s = sub.add_parser("address", help="geocode an address, then `at`")
    s.add_argument("address")
    s.add_argument("--out")

    s = sub.add_parser("parcel", help="look up by parcel number (needs --parish)")
    s.add_argument("pin")
    s.add_argument("--out")

    for name in ("owner", "footprint"):
        s = sub.add_parser(name, help="parcels by owner name" if name == "owner" else "merge an owner's or listed parcels into GeoJSON")
        if name == "owner":
            s.add_argument("pattern", help="substring(s) of the owner name, '|' separated, case-insensitive")
        else:
            s.add_argument("--owner", help="owner substring(s), '|' separated")
            s.add_argument("--pins", help="comma-separated parcel numbers (needs --parish)")
            s.add_argument("--out", default="footprint.geojson")
            s.add_argument("--gap-ft", type=float, default=150, help="parcels this close count as one site (roads, ditches)")
            s.add_argument("--all-clusters", action="store_true")
            s.add_argument("--polygons-only", action="store_true",
                           help="keep only the clustered polygons, even when that splits a parcel number")
        s.add_argument("--near", nargs=2, type=float, metavar=("LAT", "LON"))
        s.add_argument("--radius-mi", type=float, default=2.0)
        s.add_argument("--bbox", nargs=4, type=float, metavar=("XMIN", "YMIN", "XMAX", "YMAX"))

    s = sub.add_parser("receptors", help="nearest homes and residentially zoned parcels")
    s.add_argument("--footprint", help="GeoJSON from `footprint` or `at --out`")
    s.add_argument("--point", nargs=2, type=float, metavar=("LAT", "LON"))
    s.add_argument("--radius-mi", type=float, default=1.0)
    s.add_argument("--private", action="store_true", help="include addresses and names (household use only)")
    s.add_argument("--top", type=int, default=10)

    s = sub.add_parser("adjoining", help="owners of parcels touching or near a footprint (adjoining-landowner checks)")
    s.add_argument("--footprint", help="GeoJSON from `footprint` or `at --out`; its own parcels are excluded")
    s.add_argument("--point", nargs=2, type=float, metavar=("LAT", "LON"))
    s.add_argument("--within-ft", type=float, default=50, help="edge-to-edge distance that counts as adjoining (tax-map slop)")
    s.add_argument("--mail", action="store_true", help="include owner mailing addresses")

    s = sub.add_parser("homes", help="every home within a radius, one row per address, with distances (household-only output)")
    s.add_argument("--footprint", required=True, help="GeoJSON (lon/lat) of the site; every feature counts toward the boundary")
    s.add_argument("--part-field", help="feature property naming parts (e.g. zone), to also report the distance to each part")
    s.add_argument("--radius-mi", type=float, default=0.5)
    s.add_argument("--exclude-owner", help="owner substring(s), '|' separated, whose buildings are not homes to reach (the applicant)")
    s.add_argument("--require-building", action="store_true", help="drop address points that sit in no mapped building")
    s.add_argument("--addresses", help="CSV (lat,lon,address[,unit,city,state,zip]) or GeoJSON Points to use instead of the parish layers")
    s.add_argument("--owner-names", action="store_true", help="add the owner of record (not necessarily the occupant)")
    s.add_argument("--owner-mail", action="store_true", help="add the owner's mailing address")
    s.add_argument("--top", type=int, default=15)

    s = sub.add_parser("plss", help="write PLSS section polygons (BLM CadNSDI) as GeoJSON")
    s.add_argument("township", help="e.g. 17S")
    s.add_argument("range", help="e.g. 1E")
    s.add_argument("sections", help="comma-separated, e.g. 14,23")
    s.add_argument("--meridian", help="Louisiana or St. Helena, when the township exists under both")
    s.add_argument("--out", default="plss.geojson")

    s = sub.add_parser("overlap", help="how much of a zone the applicant's parcels cover, and each neighbour's spill into it")
    s.add_argument("--zones", required=True, help="GeoJSON (lon/lat) of the area applied for: rezoning districts, permit area")
    s.add_argument("--pins", required=True, help="comma-separated parcel numbers the applicant says it owns")
    s.add_argument("--parcels-file", help="GeoJSON of parcels with pin and owner properties, instead of the parish layer")
    s.add_argument("--edge-ft", type=float, default=30, help="how close the applicant's boundary must run to a neighbour to count as shared")
    s.add_argument("--step-ft", type=float, default=3, help="scanline spacing for areas")
    s.add_argument("--min-edge-ft", type=float, default=200, help="neighbours with less shared edge and no area in the zones are not listed")

    s = sub.add_parser("lots", help="every parcel in a subdivision or old plantation, with co-ownership flags")
    s.add_argument("--subdivision", required=True, help="substring of the subdivision name, e.g. 'ESPERANZA PLTN'")

    s = sub.add_parser("route", help="owners of every parcel a pipeline or line route crosses (landowner outreach)")
    s.add_argument("--route", required=True, help="GeoJSON (lon/lat) LineString or MultiLineString of the centreline")
    s.add_argument("--width-ft", type=float, default=50, help="corridor width, centred on the line (the applicant's servitude width)")
    s.add_argument("--within-ft", type=float, help="also list parcels this far from the centreline (default half the width + 50)")
    s.add_argument("--step-ft", type=float, help="spacing of points along the centreline (default 10, or width/20 if larger)")
    s.add_argument("--coarse", action="store_true", help="the line is from a small-scale layer (EIA/BTS); needs --width-ft 2000+")
    s.add_argument("--trust-line", action="store_true", help="accept a line with long straight segments as drawn (your own trace)")
    s.add_argument("--exclude-owner", help="owner substring(s), '|' separated, to leave out (the pipeline company itself)")
    s.add_argument("--parcels-file", help="GeoJSON of parcels with pin and owner properties, instead of the parish layers")
    s.add_argument("--mail", action="store_true", help="include owner mailing addresses (private output)")
    s.add_argument("--out", help="write the corridor as a GeoJSON footprint (for canvass-lists or receptors)")

    s = sub.add_parser("health", help="reachability, counts and currency of every registered layer")
    s.add_argument("which", nargs="?", metavar="parish")

    args = ap.parse_args()
    if args.cmd == "health" and args.which:
        args.parish = args.which
    fn = {"at": cmd_at, "address": cmd_address, "parcel": cmd_parcel, "owner": cmd_owner,
          "footprint": cmd_footprint, "receptors": cmd_receptors, "adjoining": cmd_adjoining,
          "plss": cmd_plss, "overlap": cmd_overlap, "lots": cmd_lots, "health": cmd_health, "homes": cmd_homes, "route": cmd_route}[args.cmd]
    if args.cmd == "parcel" and not args.parish:
        die("parcel needs --parish")
    try:
        res = fn(args)
    except SourceDown as e:
        die("source unavailable: %s" % e, 5)
    if args.json:
        if "parcels" in res and isinstance(res["parcels"], list):
            for r in res["parcels"]:
                if isinstance(r, dict):
                    r.pop("rings", None)
        json.dump(res, sys.stdout, indent=1, default=str)
        print()
    else:
        show(args.cmd, res)


if __name__ == "__main__":
    main()
