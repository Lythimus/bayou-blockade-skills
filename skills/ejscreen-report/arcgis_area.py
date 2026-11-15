"""Shared ArcGIS REST plumbing for the tract-level EJ indexes (eji.py, cejst.py) and
for bayou:ej-map, which imports this module from here.

An "area" is one of:
  point   {"kind": "point", "lat", "lon", "radius_mi"}   radius 0 means the tract at the point
  zcta    {"kind": "zcta", "zcta": "70047"}             Census 2020 ZIP Code Tabulation Area
  prefix  {"kind": "prefix", "prefix": "22089"}         state, parish or tract GEOID prefix
  bbox    {"kind": "bbox", "west", "south", "east", "north"}

Stdlib only, so ejscreen-report keeps running under plain python3.
"""
import json
import urllib.parse
import urllib.request

UA = {"User-Agent": "bayou-ej-index"}
TIGER_ZCTA = "https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/PUMA_TAD_TAZ_UGA_ZCTA/MapServer"
# TIGERweb renumbers layers whenever a new vintage group is added to the service, so the
# ZCTA layer is found by its group and name rather than pinned to a layer id.
ZCTA_GROUP, ZCTA_NAME = "Census 2020", "ZIP Code Tabulation Areas"


class SourceError(Exception):
    pass


class NotFound(SourceError):
    """The source answered, and the requested zip or area does not exist in it."""


def _request(url, params, post):
    data = urllib.parse.urlencode(params).encode()
    req = (urllib.request.Request(url, data=data, headers=UA) if post
           else urllib.request.Request(f"{url}?{data.decode()}", headers=UA))
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            return json.load(r)
    except (OSError, ValueError) as e:
        raise SourceError(f"{url}: {e}") from e


def query(layer_url, params, geometry=False):
    """Every feature matching params, following resultOffset pages. POST, because a
    zip-code polygon in the geometry parameter overflows a GET URL. ArcGIS reports
    errors as HTTP 200 with an {"error": ...} body, so that is checked explicitly.
    Returns [{"attributes": {...}, "rings": [[[lon, lat], ...], ...] or None}]."""
    out, offset = [], 0
    while True:
        q = dict(params, f="json", outSR=4326, resultOffset=offset,
                 returnGeometry="true" if geometry else "false")
        body = _request(f"{layer_url}/query", q, post=True)
        if "error" in body or "features" not in body:
            raise SourceError(f"{layer_url}: {body.get('error', 'no features key in response')}")
        for f in body["features"]:
            out.append({"attributes": f["attributes"],
                        "rings": (f.get("geometry") or {}).get("rings") if geometry else None})
        if not body.get("exceededTransferLimit") or not body["features"]:
            return out
        offset += len(body["features"])


def clean(attrs):
    """CDC and CEQ publish -999 where a value could not be computed; it is not a rank."""
    return {k: (None if isinstance(v, (int, float)) and v == -999 else v) for k, v in attrs.items()}


def zcta_layer():
    meta = _request(f"{TIGER_ZCTA}/layers", {"f": "json"}, post=False)
    for layer in meta.get("layers", []):
        if layer["name"] == ZCTA_NAME and (layer.get("parentLayer") or {}).get("name") == ZCTA_GROUP:
            return f"{TIGER_ZCTA}/{layer['id']}"
    raise SourceError(f"{TIGER_ZCTA}: no '{ZCTA_NAME}' layer under '{ZCTA_GROUP}'")


def zcta_feature(zcta):
    """The ZCTA polygon and its 2020 Census population/land area, or SourceError."""
    if not (zcta.isdigit() and len(zcta) == 5):
        raise NotFound(f"ZCTA must be five digits, got {zcta!r}")
    rows = query(zcta_layer(), {"where": f"ZCTA5='{zcta}'",
                                "outFields": "ZCTA5,NAME,POP100,AREALAND,AREAWATER"}, geometry=True)
    if not rows:
        raise NotFound(f"ZCTA {zcta} not found in TIGERweb Census 2020 ZCTAs (PO-box-only zips have no ZCTA)")
    return rows[0]


def spatial_params(area, rings=None):
    """Query parameters selecting every feature that intersects the area. For a zcta,
    pass the rings from zcta_feature() so the polygon is fetched once per run."""
    k = area["kind"]
    if k == "point":
        p = {"geometry": f"{area['lon']},{area['lat']}", "geometryType": "esriGeometryPoint"}
        if area.get("radius_mi"):
            p.update(distance=area["radius_mi"], units="esriSRUnit_StatuteMile")
    elif k == "zcta":
        p = {"geometry": json.dumps({"rings": rings, "spatialReference": {"wkid": 4326}}),
             "geometryType": "esriGeometryPolygon"}
    elif k == "bbox":
        p = {"geometry": f"{area['west']},{area['south']},{area['east']},{area['north']}",
             "geometryType": "esriGeometryEnvelope"}
    else:
        raise ValueError(f"spatial_params does not handle {k!r}; use a where clause")
    return dict(p, inSR=4326, spatialRel="esriSpatialRelIntersects")


def area_from_args(a):
    """Build an area dict from the --lat/--lon/--radius-mi/--zcta/--geoid-prefix/--bbox
    options that eji.py and cejst.py share."""
    if a.zcta:
        return {"kind": "zcta", "zcta": a.zcta}
    if a.geoid_prefix:
        if not a.geoid_prefix.isdigit():
            raise SystemExit("--geoid-prefix must be digits (state 22, parish 22089, ...)")
        return {"kind": "prefix", "prefix": a.geoid_prefix}
    if a.bbox:
        w, s, e, n = (float(x) for x in a.bbox.split(","))
        return {"kind": "bbox", "west": w, "south": s, "east": e, "north": n}
    if a.lat is None or a.lon is None:
        raise SystemExit("give --lat and --lon, --zcta, --geoid-prefix or --bbox")
    return {"kind": "point", "lat": a.lat, "lon": a.lon, "radius_mi": a.radius_mi}


def add_area_args(ap):
    ap.add_argument("--lat", type=float)
    ap.add_argument("--lon", type=float)
    ap.add_argument("--radius-mi", type=float, default=0, help="every tract touching this radius")
    ap.add_argument("--zcta", help="five-digit ZIP Code Tabulation Area, e.g. 70047")
    ap.add_argument("--geoid-prefix", help="state (22), parish (22089) or tract GEOID prefix")
    ap.add_argument("--bbox", help="west,south,east,north in decimal degrees")


def area_shares(features, aoi_rings):
    """For each feature, (share of the feature inside the AOI, share of the AOI inside
    the feature), or None when shapely is not installed. A tract that only touches a
    zip boundary still 'intersects' it, so a listing without shares can include slivers
    that hold almost none of the zip. Both shares are needed: a large rural tract can
    hold the whole zip while only a small part of the tract lies inside it.
    Ratios are taken in Web Mercator: over one zip code its scale factor is constant to
    well under 1%, so area ratios are unaffected even though absolute areas are not."""
    try:
        from shapely.geometry import Polygon
        from shapely.ops import unary_union
    except ImportError:
        return None
    from math import log, radians, tan, pi

    def merc(ring):
        return [(radians(x) * 6378137.0, log(tan(pi / 4 + radians(y) / 2)) * 6378137.0) for x, y in ring]

    def poly(rings):
        # Esri rings: clockwise outer rings, counter-clockwise holes. Taking the
        # symmetric difference of every ring reproduces holes without classifying them.
        shape = None
        for r in rings:
            p = Polygon(merc(r)).buffer(0)
            shape = p if shape is None else shape.symmetric_difference(p)
        return shape

    aoi = unary_union([poly(aoi_rings)])
    out = []
    for f in features:
        g = poly(f["rings"] or [])
        if g is None or g.area == 0 or aoi.area == 0:
            out.append(None)
            continue
        inter = g.intersection(aoi).area
        out.append((inter / g.area, inter / aoi.area))
    return out


def is_sliver(share):
    """A tract counts as part of the area unless it holds under 5% of its own area
    inside it and covers under 1% of the area. Unknown shares are kept."""
    return share is not None and share[0] < 0.05 and share[1] < 0.01
