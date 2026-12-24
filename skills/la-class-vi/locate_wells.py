#!/usr/bin/env python3
"""Find Class V stratigraphic test wells and Class VI wells near a place, including the ones the state
lists without a serial number or location, and gather public evidence of where an unlocated one is.

    python3 -I locate_wells.py area --near LAT LON --radius-mi R [--parish NAME ...] [--html dce.html] [--out area.json]
    python3 -I locate_wells.py area --bbox WEST SOUTH EAST NORTH [...]
    python3 -I locate_wells.py locate [--name "WELL NAME"] [--operator "OPERATOR"] [--stem WORD]
        [--point LAT LON --point-source "where the point came from"] [--lease lease.geojson]
        [--points wells.csv] [--footprint footprint.geojson ...] [--radius-m 500] [--out DIR]

`area` reads the Class V table on the DCE Class VI page (or a saved copy, --html), looks every serial up
in the SONRIS GIS well layer, and also asks that layer for every strat-test (type 30) and Class VI well
in the area. A pending well with no serial has no public location, so it is listed as UNLOCATED for
every parish the area touches; it is never dropped.

`locate` gathers evidence for one well:
  1. the SONRIS well layer, by well name and by operator (strat-test and Class VI wells only);
  2. OCM Fastlands (layer 32) whose NAME contains the operator's stem word, and OCM permit lines
     (layer 6) whose COMPANY does. A fastland NAME is sometimes the developer ("OnStream" in 2025);
  3. a point and lease polygon you supply (--point, --lease), e.g. read off a third-party tracker in your
     own browser. They are labelled third-party and unverified in every output;
  4. at each candidate location: the fastland it sits in and the coastal use permits mapped within
     --radius-m (OCM layers 0 and 16);
  5. distances from each candidate to your wells (--points) and footprint polygons (--footprint),
     with inside/outside.

Every request goes through curl: the SONRIS GIS server refuses Python's default client. Nothing here
touches sonlite.dnr.state.la.us. A source that fails, or answers with an HTML error page instead of
JSON, is reported as NOT CHECKED and the exit status is 3.
"""
import argparse
import html as htmllib
import json
import math
import re
import subprocess
import sys
import time

UA = "bayou-la-class-vi/1.0 (public-records research)"
DCE_PAGE = "https://www.dce.louisiana.gov/page/class-vi-permits-and-applications"
OC_WELLS = "https://sonris-gis.dnr.la.gov/arcgis/rest/services/DNRSvc/OC/MapServer/0"
OCM = "https://sonris-gis.dnr.la.gov/arcgis/rest/services/DNRSvc/OCM/MapServer"
OCM_POINTS, OCM_LINES, OCM_POLYGONS, OCM_FASTLANDS = 0, 6, 16, 32
# Strat-test wells are type 30 (classification V); Class VI wells are type 33.
STORAGE_WHERE = "(WELL_CLASS_TYPE_CODE='30' OR CLASSIFICATION='VI')"
WELL_FIELDS = ("WELL_SERIAL_NUM,WELL_NAME,WELL_NUM,ORG_OPER_NAME,PARISH_NAME,CLASSIFICATION,"
               "WELL_CLASS_TYPE_CODE,LEGEND_DESC,PERMIT_DATE,SURFACE_LAT_DEC_DEG,SURFACE_LONG_DEC_DEG,MEASURED_DEPTH")
THIRD_PARTY = "third-party, unverified"
MAX_NAME_HITS = 10  # past this, a stem is too generic to be worth a spatial check per hit
STOPWORDS = {"LLC", "LC", "LP", "LLP", "INC", "CORP", "CORPORATION", "CO", "COMPANY", "CO2", "THE", "OF", "LA",
             "LOUISIANA", "ENERGY", "OPERATING", "DEVELOPMENT", "HOLDINGS", "LOW", "CARBON", "SOLUTIONS",
             "ONSHORE", "STORAGE", "SEQUESTRATION", "CCS", "US", "USA"}


class SourceError(Exception):
    pass


# ---------------------------------------------------------------- fetching

def curl(url, params=None):
    cmd = ["curl", "-sS", "--max-time", "90", "-A", UA, url]
    if params:
        # A polygon outline can be too long for a URL; the ArcGIS query endpoint takes the same form by POST.
        if sum(len(str(v)) for v in params.values()) < 1500:
            cmd[-1:-1] = ["-G"]
        for k, v in params.items():
            cmd += ["--data-urlencode", f"{k}={v}"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise SourceError(f"curl exit {r.returncode}: {r.stderr.strip()[:200]}")
    return r.stdout


def parse_json(text, what):
    body = text.lstrip()
    if not body or body[0] not in "{[":
        raise SourceError(f"{what}: answered with HTML or text, not JSON ({body[:80]!r})")
    try:
        d = json.loads(body)
    except ValueError as e:
        raise SourceError(f"{what}: unreadable JSON ({e})")
    if isinstance(d, dict) and "error" in d:
        err = d["error"]
        raise SourceError(f"{what}: {err.get('message') or ''} {err.get('details') or ''} (code {err.get('code')})")
    return d


def arcgis(layer_url, **params):
    params.setdefault("f", "json")
    params.setdefault("outSR", 4326)
    what = layer_url.rsplit("/services/", 1)[-1]
    # The server sometimes returns its HTML error page once and then answers the same query.
    for attempt in range(2):
        try:
            return parse_json(FETCH(layer_url + "/query", params), what)
        except SourceError:
            if attempt:
                raise
            time.sleep(SLEEP)


FETCH = curl
SLEEP = 5


def sql_quote(s):
    return s.replace("'", "''")


# ---------------------------------------------------------------- DCE table

def parse_dce(page):
    """Class V rows and the site-ID list from the DCE Class VI page."""
    rows = []
    m = re.search(r"<h4>\s*Class V\s*</h4>(.*?)</table>", page, re.S)
    if not m:
        raise SourceError("DCE page: Class V table not found (layout changed?)")
    heads = [clean(h) for h in re.findall(r"<th[^>]*>(.*?)</th>", m.group(1), re.S)]
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", m.group(1), re.S):
        cells = [clean(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
        if cells:
            rows.append(dict(zip(heads, cells)))
    sites = {k: clean(v) for k, v in re.findall(r"<li>\s*(80\d\d)\s*-\s*(.*?)</li>", page, re.S)}
    up = re.search(r"Class V Stratigraphic Test Wells.*?Last updated\s*([\d/]+)", clean(page))
    return {"rows": rows, "sites": sites, "last_updated": up.group(1) if up else None}


def clean(s):
    return re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def serial(row):
    s = row.get("Serial No.", "").strip()
    return s if s.isdigit() else None


def norm_parish(p):
    p = re.sub(r"[^A-Z ]", " ", (p or "").upper())
    p = re.sub(r"\b(PARISH|THE)\b", " ", p)
    p = " ".join(p.split())
    return {"VERMILLION": "VERMILION"}.get(p, p)


def stem(operator):
    words = [w for w in re.sub(r"[^A-Z0-9 ]", " ", operator.upper()).split() if w not in STOPWORDS]
    return words[0] if words else None


# ---------------------------------------------------------------- geometry (local plane, metres)

def to_xy(lon, lat, lat0):
    return lon * 111320.0 * math.cos(math.radians(lat0)), lat * 110574.0


def seg_dist(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / ((dx * dx + dy * dy) or 1e-12)))
    return math.hypot(a[0] + t * dx - p[0], a[1] + t * dy - p[1])


def in_rings(p, rings):
    c = False
    for r in rings:
        for a, b in zip(r, r[1:] + r[:1]):
            if (a[1] > p[1]) != (b[1] > p[1]) and p[0] < (b[0] - a[0]) * (p[1] - a[1]) / (b[1] - a[1]) + a[0]:
                c = not c
    return c


def segs(rings):
    for r in rings:
        yield from zip(r, r[1:] + r[:1])


def crosses(a, b, c, d):
    def o(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    return o(a, b, c) * o(a, b, d) < 0 and o(c, d, a) * o(c, d, b) < 0


class Geom:
    """A point or polygon in lon/lat, measured on a local plane: fine for the few-mile distances here."""

    def __init__(self, label, source, point=None, rings=None, props=None):
        self.label, self.source, self.point, self.rings, self.props = label, source, point, rings, props or {}

    def xy(self, lat0):
        if self.point:
            return [to_xy(*self.point, lat0)], None
        rings = [[to_xy(x, y, lat0) for x, y in r] for r in self.rings]
        return [p for r in rings for p in r], rings

    def centre(self):
        if self.point:
            return self.point
        pts = [p for r in self.rings for p in r]
        return sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)


def distance_m(g1, g2):
    """0 when one touches or lies inside the other."""
    lat0 = g1.centre()[1]
    p1, r1 = g1.xy(lat0)
    p2, r2 = g2.xy(lat0)
    if r1 and any(in_rings(p, r1) for p in p2) or r2 and any(in_rings(p, r2) for p in p1):
        return 0.0
    if r1 and r2 and any(crosses(a, b, c, d) for a, b in segs(r1) for c, d in segs(r2)):
        return 0.0
    best = math.inf
    for pts, rings in ((p1, r2), (p2, r1)):
        if rings:
            best = min([best] + [seg_dist(p, a, b) for p in pts for a, b in segs(rings)])
    if not r1 and not r2:
        best = math.hypot(p1[0][0] - p2[0][0], p1[0][1] - p2[0][1])
    return best


def rings_of(geom):
    """Rings from a GeoJSON Polygon/MultiPolygon or ArcGIS polygon geometry."""
    if "rings" in geom:
        return [[tuple(p[:2]) for p in r] for r in geom["rings"]]
    polys = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]
    # GeoJSON winds outer rings counter-clockwise; ArcGIS reads that as a hole and rejects the query.
    out = []
    for poly in polys:
        for i, r in enumerate(poly):
            r = [tuple(p[:2]) for p in r]
            ccw = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(r, r[1:] + r[:1])) > 0
            out.append(r[::-1] if ccw == (i == 0) else r)
    return out


def load_polygons(path, source):
    out = []
    d = read_json(path)
    feats = d.get("features") or [d]
    for i, f in enumerate(feats):
        g = f.get("geometry", f)
        if g and (g.get("type") in ("Polygon", "MultiPolygon") or "rings" in g):
            props = f.get("properties") or f.get("attributes") or {}
            label = props.get("label") or props.get("name") or props.get("CUPNO") or f"{path}#{i + 1}"
            out.append(Geom(str(label), source, rings=rings_of(g), props=props))
    return out


def load_points(path, source):
    out = []
    if path.endswith((".json", ".geojson")):
        for i, f in enumerate(read_json(path).get("features", [])):
            g, p = f.get("geometry") or {}, f.get("properties") or f.get("attributes") or {}
            if g.get("type") == "Point":
                lon, lat = g["coordinates"][:2]
            elif "x" in g:
                lon, lat = g["x"], g["y"]
            else:
                lat, lon = p.get("lat") or p.get("SURFACE_LAT_DEC_DEG"), p.get("lon") or p.get("SURFACE_LONG_DEC_DEG")
            label = p.get("label") or p.get("WELL_SERIAL_NUM") or i + 1
            out.append(Geom(str(label), source, point=(float(lon), float(lat))))
    else:
        import csv
        with open(path, newline="") as f:
            for i, row in enumerate(csv.DictReader(f)):
                out.append(Geom(row.get("label") or str(i + 1), source, point=(float(row["lon"]), float(row["lat"]))))
    return out


def read_text(path):
    with open(path) as f:
        return f.read()


def read_json(path):
    with open(path) as f:
        return json.load(f)


def write_json(obj, path, **kw):
    with open(path, "w") as f:
        json.dump(obj, f, **kw)


def miles(m):
    return round(m / 1609.344, 2)


# ---------------------------------------------------------------- area

def area_geometry(a):
    if a.near:
        lat, lon = a.near
        return {"geometry": f"{lon},{lat}", "geometryType": "esriGeometryPoint", "inSR": 4326,
                "distance": a.radius_mi, "units": "esriSRUnit_StatuteMile", "spatialRel": "esriSpatialRelIntersects"}
    w, s, e, n = a.bbox
    return {"geometry": f"{w},{s},{e},{n}", "geometryType": "esriGeometryEnvelope", "inSR": 4326,
            "spatialRel": "esriSpatialRelIntersects"}


def well_row(attrs):
    return {k: attrs.get(k) for k in WELL_FIELDS.split(",")}


def build_area(table, geo, near, parishes_given, not_checked):
    """Merge the DCE table with what SONRIS has in the area. Pure apart from arcgis() calls."""
    found, parishes = {}, set(norm_parish(p) for p in parishes_given)
    try:
        for f in arcgis(OC_WELLS, where=STORAGE_WHERE, outFields=WELL_FIELDS, returnGeometry="false", **geo)["features"]:
            found[str(f["attributes"]["WELL_SERIAL_NUM"])] = well_row(f["attributes"])
    except SourceError as e:
        not_checked.append(f"SONRIS well layer, storage wells in the area: {e}")
    try:
        d = arcgis(OC_WELLS, where="1=1", outFields="PARISH_NAME", returnDistinctValues="true",
                   returnGeometry="false", **geo)
        parishes |= {norm_parish(f["attributes"]["PARISH_NAME"]) for f in d["features"]}
    except SourceError as e:
        not_checked.append(f"SONRIS well layer, parishes in the area: {e}")
    serials = [s for s in (serial(r) for r in table["rows"]) if s]
    statewide = {}  # None once the lookup has failed
    if serials:
        try:
            d = arcgis(OC_WELLS, where=f"WELL_SERIAL_NUM IN ({','.join(serials)})", outFields=WELL_FIELDS,
                       returnGeometry="false")
            statewide = {str(f["attributes"]["WELL_SERIAL_NUM"]): well_row(f["attributes"]) for f in d["features"]}
        except SourceError as e:
            not_checked.append(f"SONRIS well layer, DCE serials: {e}")
            statewide = None
    out = []
    for r in table["rows"]:
        s = serial(r)
        base = {"serial": s, "well": r.get("Well Name"), "no": r.get("Well No."), "operator": r.get("Operator"),
                "parish": r.get("Parish"), "dce_status": r.get("Permit Status")}
        if s and s in found:
            out.append({**base, "where": "located", **loc(found.pop(s), near)})
        elif s and statewide and s in statewide:
            continue  # located, and outside the area
        elif norm_parish(r.get("Parish")) in parishes:
            what = "UNLOCATED (no serial)" if not s else "serial not checked" if statewide is None else "serial not in GIS layer"
            out.append({**base, "where": what})
    for s, w in found.items():
        out.append({"serial": s, "well": w["WELL_NAME"], "no": w["WELL_NUM"], "operator": w["ORG_OPER_NAME"],
                    "parish": w["PARISH_NAME"], "dce_status": None, "where": "in SONRIS, not on DCE Class V table",
                    **loc(w, near)})
    return out, sorted(parishes)


def loc(w, near):
    lat, lon = w.get("SURFACE_LAT_DEC_DEG"), w.get("SURFACE_LONG_DEC_DEG")
    d = {"lat": lat, "lon": lon, "sonris": w.get("LEGEND_DESC"), "class": w.get("CLASSIFICATION")}
    if near and lat is not None:
        d["mi"] = miles(distance_m(Geom("", "", point=(near[1], near[0])), Geom("", "", point=(lon, lat))))
    return d


def cmd_area(a):
    not_checked = []
    try:
        page = read_text(a.html) if a.html else curl(DCE_PAGE)
        table = parse_dce(page)
    except (SourceError, OSError) as e:
        print(f"NOT CHECKED: DCE Class V table: {e}")
        return 3
    rows, parishes = build_area(table, area_geometry(a), a.near, a.parish or [], not_checked)
    print(f"DCE Class V table last updated {table['last_updated'] or '(stamp not found)'}; "
          f"{len(table['rows'])} rows, {sum(1 for r in table['rows'] if not serial(r))} without a serial.")
    print(f"Parishes in the area: {', '.join(parishes) or '(none found)'}")
    print(f"Class VI applications are listed by site ID only ({len(table['sites'])} IDs, no locations); "
          "check them with Step 2 of the skill.\n")
    print("where\tserial\twell\tno\toperator\tparish\tDCE status\tSONRIS status\tlat\tlon\tmi")
    for r in sorted(rows, key=lambda r: (r.get("mi") is None, r.get("mi") or 0)):
        print("\t".join(str(r.get(k) if r.get(k) is not None else "") for k in
                        ("where", "serial", "well", "no", "operator", "parish", "dce_status", "sonris", "lat", "lon", "mi")))
    if any(r["where"].startswith("UNLOCATED") for r in rows):
        print("\nUNLOCATED rows have no public location. They may be inside the area: run `locate` on each.")
    for n in not_checked:
        print(f"NOT CHECKED: {n}")
    if a.out:
        write_json({"table_last_updated": table["last_updated"], "parishes": parishes, "rows": rows,
                   "class_vi_sites": table["sites"],
                   "not_checked": not_checked}, a.out, indent=1)
    return 3 if not_checked else 0


# ---------------------------------------------------------------- locate

def like(field, text):
    return f"UPPER({field}) LIKE '%{sql_quote(text.upper())}%'"


def whole_word(word, text):
    # LIKE is a substring match, so a stem such as AIR would also hit FAIRVIEW and PRAIRIE.
    return re.search(rf"\b{re.escape(word.upper())}\b", (text or "").upper()) is not None


def gather(a, not_checked):
    cands, notes = [], []
    word = a.stem or (stem(a.operator) if a.operator else None)
    clauses = []
    if a.name:
        clauses.append(like("WELL_NAME", a.name))
    if word:
        clauses.append(like("ORG_OPER_NAME", word))
    if clauses:
        try:
            d = arcgis(OC_WELLS, where=f"{STORAGE_WHERE} AND ({' OR '.join(clauses)})", outFields=WELL_FIELDS,
                       returnGeometry="false")
            for f in d["features"]:
                w = f["attributes"]
                if w.get("SURFACE_LAT_DEC_DEG") is not None:
                    cands.append(Geom(f"SN {w['WELL_SERIAL_NUM']} {w['WELL_NAME']}", "SONRIS well layer (state)",
                                      point=(w["SURFACE_LONG_DEC_DEG"], w["SURFACE_LAT_DEC_DEG"]), props=well_row(w)))
            if not d["features"]:
                notes.append("SONRIS well layer: no strat-test or Class VI well matches; a pending well with no "
                             "serial is not in this layer yet.")
        except SourceError as e:
            not_checked.append(f"SONRIS well layer: {e}")
    if word:
        try:
            d = arcgis(f"{OCM}/{OCM_FASTLANDS}", where=like("NAME", word), outFields="NAME,PARISH,DATE_,STATUS",
                       returnGeometry="true")
            hits = [f for f in d["features"] if whole_word(word, f["attributes"].get("NAME"))]
            for f in hits:
                p = f["attributes"]
                cands.append(Geom(f"fastland {p['NAME']} ({p['PARISH']}, {date(p.get('DATE_'))})",
                                  "OCM Fastlands layer 32 (state)", rings=rings_of(f["geometry"]),
                                  props={**p, "skip": len(hits) > MAX_NAME_HITS}))
            if len(hits) > MAX_NAME_HITS:
                notes.append(f"OCM Fastlands: {len(hits)} names contain {word!r}; too many to check each. Listed "
                             "without surroundings: narrow with --stem.")
            if not hits:
                notes.append(f"OCM Fastlands: no NAME contains the word {word!r}. Most fastland names are places, "
                             "not companies, so this proves nothing.")
        except SourceError as e:
            not_checked.append(f"OCM Fastlands by name: {e}")
        try:
            d = arcgis(f"{OCM}/{OCM_LINES}", where=like("COMPANY", word), outFields="DOCNO,COMPANY,PERMIT_STATUS",
                       returnGeometry="false")
            for f in [f for f in d["features"] if whole_word(word, f["attributes"].get("COMPANY"))][:MAX_NAME_HITS]:
                notes.append(f"OCM permit line {f['attributes']['DOCNO']}: {f['attributes']['COMPANY']} "
                             f"({f['attributes']['PERMIT_STATUS']})")
        except SourceError as e:
            not_checked.append(f"OCM permit lines by company: {e}")
    if a.point:
        lat, lon = a.point
        cands.append(Geom("supplied point", f"{THIRD_PARTY}: {a.point_source}", point=(lon, lat)))
    if a.lease:
        for g in load_polygons(a.lease, f"{THIRD_PARTY}: {a.point_source or a.lease}"):
            g.label = "supplied lease"
            cands.append(g)
    return cands, notes, word


def date(ms):
    return time.strftime("%Y-%m-%d", time.gmtime(ms / 1000)) if ms else "no date"


def surroundings(g, radius_m, not_checked):
    if g.point:
        geo = {"geometry": f"{g.point[0]},{g.point[1]}", "geometryType": "esriGeometryPoint"}
    else:
        geo = {"geometry": json.dumps({"rings": [[list(p) for p in r] for r in g.rings],
                                       "spatialReference": {"wkid": 4326}}),
               "geometryType": "esriGeometryPolygon"}
    geo.update(inSR=4326, spatialRel="esriSpatialRelIntersects", returnGeometry="false")
    out = {}
    try:
        out["fastland"] = [f["attributes"] for f in arcgis(f"{OCM}/{OCM_FASTLANDS}", outFields="NAME,PARISH,DATE_",
                                                           **geo)["features"]]
    except SourceError as e:
        not_checked.append(f"OCM Fastlands at {g.label}: {e}")
    near = {**geo, "distance": radius_m, "units": "esriSRUnit_Meter"}
    permits = set()
    for layer in (OCM_POINTS, OCM_POLYGONS):
        try:
            permits |= {f["attributes"]["CUPNO"] for f in arcgis(f"{OCM}/{layer}", outFields="CUPNO", **near)["features"]}
        except SourceError as e:
            not_checked.append(f"OCM permits layer {layer} near {g.label}: {e}")
    out["permits"] = sorted(p for p in permits if p)
    return out


def cmd_locate(a):
    if not (a.name or a.operator or a.stem or a.point or a.lease):
        sys.exit("give --name, --operator, --point or --lease")
    if (a.point or a.lease) and not a.point_source:
        sys.exit("--point and --lease need --point-source: say where the location came from")
    not_checked = []
    cands, notes, word = gather(a, not_checked)
    targets = []
    for p in a.points or []:
        targets += load_points(p, p)
    for p in a.footprint or []:
        targets += load_polygons(p, p)
    print(f"Search: name {a.name!r}, operator stem {word!r}\n")
    for n in notes:
        print(f"- {n}")
    report = []
    for g in cands:
        lon, lat = g.centre()
        kind = "point" if g.point else "polygon centre"
        print(f"\n== {g.label}\n   source: {g.source}\n   {kind}: {lat:.6f}, {lon:.6f}")
        s = {} if g.props.get("skip") else surroundings(g, a.radius_m, not_checked)
        for f in s.get("fastland", []):
            print(f"   {'in' if g.point else 'touches'} fastland: {f.get('NAME')} ({f.get('PARISH')}, {date(f.get('DATE_'))})")
        if "permits" in s:
            print(f"   coastal use permits mapped within {a.radius_m:g} m{'' if g.point else ' of the outline'}: {', '.join(s['permits']) or 'none'}")
        dists = sorted(((distance_m(g, t), t) for t in targets), key=lambda x: x[0])
        for d, t in dists[:a.show]:
            print(f"   {'INSIDE/TOUCHES' if d == 0 else 'outside'} {t.label}: {miles(d)} mi")
        if targets:
            print(f"   nearest of {len(targets)} targets: {dists[0][1].label}, {miles(dists[0][0])} mi")
        report.append({"label": g.label, "source": g.source, "lat": lat, "lon": lon, "props": g.props, **s,
                       "distances_mi": {t.label: miles(d) for d, t in dists}})
    if not cands:
        print("\nNo candidate location found. Say so; it does not mean the well is not near.")
    if any(THIRD_PARTY in g.source for g in cands):
        print(f"\nSupplied locations are {THIRD_PARTY}. Report them only next to the state's status, and any "
              "conflict between them.")
    for n in not_checked:
        print(f"NOT CHECKED: {n}")
    if a.out:
        write_evidence(a.out, cands, report, notes, not_checked)
    return 3 if not_checked else 0


def write_evidence(path, cands, report, notes, not_checked):
    import os
    os.makedirs(path, exist_ok=True)
    feats = []
    for g in cands:
        geom = ({"type": "Point", "coordinates": list(g.point)} if g.point else
                {"type": "Polygon", "coordinates": [[list(p) for p in r] for r in g.rings]})
        feats.append({"type": "Feature", "geometry": geom, "properties": {"label": g.label, "source": g.source}})
    write_json({"type": "FeatureCollection", "features": feats}, os.path.join(path, "evidence.geojson"))
    write_json({"retrieved": time.strftime("%Y-%m-%d"), "candidates": report, "notes": notes,
                "not_checked": not_checked}, os.path.join(path, "evidence.json"), indent=1, default=str)
    print(f"\nwrote {path}/evidence.geojson and evidence.json")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    ar = sub.add_parser("area")
    g = ar.add_mutually_exclusive_group(required=True)
    g.add_argument("--near", nargs=2, type=float, metavar=("LAT", "LON"))
    g.add_argument("--bbox", nargs=4, type=float, metavar=("WEST", "SOUTH", "EAST", "NORTH"))
    ar.add_argument("--radius-mi", type=float, default=5)
    ar.add_argument("--parish", action="append", help="also list unlocated rows in this parish")
    ar.add_argument("--html", help="saved copy of the DCE page, instead of fetching it")
    ar.add_argument("--out")
    lo = sub.add_parser("locate")
    lo.add_argument("--name", help="well name, or a distinctive part of it")
    lo.add_argument("--operator", help="operator as the DCE table gives it")
    lo.add_argument("--stem", help="word to search for in fastland and company names (default: from --operator)")
    lo.add_argument("--point", nargs=2, type=float, metavar=("LAT", "LON"))
    lo.add_argument("--point-source", help="where --point/--lease came from, e.g. a tracker page and its date")
    lo.add_argument("--lease", help="lease or project polygon, GeoJSON")
    lo.add_argument("--points", action="append", help="your wells: CSV lat,lon,label or GeoJSON/ArcGIS points")
    lo.add_argument("--footprint", action="append", help="your footprint polygons: GeoJSON or ArcGIS JSON")
    lo.add_argument("--radius-m", type=float, default=500)
    lo.add_argument("--show", type=int, default=5, help="nearest targets to list per candidate")
    lo.add_argument("--out", help="directory for evidence.geojson and evidence.json")
    a = ap.parse_args(argv)
    return {"area": cmd_area, "locate": cmd_locate}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
