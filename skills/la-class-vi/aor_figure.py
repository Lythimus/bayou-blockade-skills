# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "pillow", "pyproj", "scipy", "scikit-image"]
# ///
"""Turn an area-of-review, pressure-front or plume outline drawn on a permit figure into GeoJSON,
check the fit against BLM PLSS lines, and test points (wells, intakes, homes) against it.

Class VI applications give the AoR as a map figure, not as a shapefile. This traces one coloured
outline from the figure's raster and georeferences it from what the figure itself prints: a point
with labelled coordinates (usually an injection well) plus the scale bar, or two labelled points.

    uv run -q --no-project python -I aor_figure.py digitize FIG.png --anchor PX PY LAT LON \
        --scale PX0 PX1 DIST [--units mi] --color R,G,B [--color R,G,B ...] [--tol 60] [--crs EPSG] \
        [--crop X0,Y0,X1,Y1] [--exclude X0,Y0,X1,Y1 ...] [--close 3] [--debug mask.png] \
        --label "final AoR" --out aor.geojson
    uv run -q --no-project python -I aor_figure.py overlay FIG.png aor.geojson [more.geojson ...] --out check.png
    uv run -q --no-project python -I aor_figure.py points aor.geojson POINTS.csv|POINTS.geojson [--label-field NAME]

Get FIG.png with `pdfimages -png -f N -l N app.pdf fig` (the embedded raster, at native resolution)
or `pdftoppm -r 300 -png -f N -l N`. Pixel positions are read off that same image.

Assumptions (state them with any result):
- The figure is north-up in the projected CRS it names (often "WGS 1984 UTM Zone 15N" = EPSG 32615,
  or a State Plane zone). With one anchor no rotation is fitted; with two anchors scale and
  rotation are fitted and the scale bar, if also given, is reported as a check.
- The traced edge is the outer edge of the drawn line, so the polygon is slightly larger than the
  line's centre (by half the line width, usually tens of metres).
- `overlay` draws BLM PLSS township and section lines (gis.blm.gov CadNSDI, verified 2026-12-15) on
  the figure. Matching the figure's own grid is the check on the fit; without it the polygon is a
  sketch. Louisiana's irregular sections (numbers above 36) are in the same layer.
"""
import argparse
import csv
import json
import math
import sys
import urllib.parse
import urllib.request

import numpy as np
from PIL import Image, ImageDraw
from pyproj import CRS, Transformer
from scipy import ndimage
from skimage import measure

UNITS_M = {"mi": 1609.347, "km": 1000.0, "ft": 0.3048006, "m": 1.0}
PLSS = "https://gis.blm.gov/arcgis/rest/services/Cadastral/BLM_Natl_PLSS_CadNSDI/MapServer/{layer}/query"


def box(s):
    v = [int(float(x)) for x in s.split(",")]
    if len(v) != 4:
        raise argparse.ArgumentTypeError("box is X0,Y0,X1,Y1")
    return v


def fit_transform(anchors, scale, units, crs):
    """Pixel (col,row) -> projected (E,N) as a similarity transform: E = e0 + a*dx - b*dy, N = n0 - b*dx - a*dy."""
    to_xy = Transformer.from_crs(4326, crs, always_xy=True)
    # Projected coordinates are in the CRS's own unit (US survey feet for State Plane ftUS and many
    # "US Ft." UTM figures), so the scale bar is converted to that unit, not left in metres.
    unit_m = CRS.from_epsg(crs).axis_info[0].unit_conversion_factor
    pts = [(px, py, *to_xy.transform(lon, lat)) for px, py, lat, lon in anchors]
    note = {"crs_unit_m": unit_m}
    bar = None
    if scale:
        px0, px1, dist = scale
        bar = dist * UNITS_M[units] / abs(px1 - px0) / unit_m
    if len(pts) >= 2:
        (x1, y1, e1, n1), (x2, y2, e2, n2) = pts[:2]
        # Solve for a, b from the vector between the two anchors (image y points down).
        dx, dy, de, dn = x2 - x1, y2 - y1, e2 - e1, n2 - n1
        den = dx * dx + dy * dy
        a = (de * dx - dn * dy) / den
        b = (-de * dy - dn * dx) / den
        note["metres_per_px_from_anchors"] = round(math.hypot(a, b) * unit_m, 4)
        note["rotation_deg"] = round(math.degrees(math.atan2(b, a)), 3)
        if bar:
            note["metres_per_px_from_scale_bar"] = round(bar * unit_m, 4)
            note["scale_disagreement_pct"] = round(100 * (math.hypot(a, b) / bar - 1), 2)
    elif bar:
        a, b = bar, 0.0
        note["metres_per_px_from_scale_bar"] = round(bar * unit_m, 4)
        note["rotation_deg"] = "assumed 0 (one anchor)"
    else:
        sys.exit("need --scale with one --anchor, or two --anchor")
    x0, y0, e0, n0 = pts[0]
    return {"crs": crs, "unit_m": unit_m, "x0": x0, "y0": y0, "e0": e0, "n0": n0, "a": a, "b": b}, note


def px_to_xy(t, x, y):
    dx, dy = np.asarray(x) - t["x0"], np.asarray(y) - t["y0"]
    return t["e0"] + t["a"] * dx - t["b"] * dy, t["n0"] - t["b"] * dx - t["a"] * dy


def xy_to_px(t, e, n):
    de, dn = np.asarray(e) - t["e0"], t["n0"] - np.asarray(n)
    s = t["a"] ** 2 + t["b"] ** 2
    return t["x0"] + (t["a"] * de - t["b"] * dn) / s, t["y0"] + (-t["b"] * de + t["a"] * dn) / s


def trace(img, colors, tol, crop, excludes, close=3, debug=None):
    im = np.asarray(Image.open(img).convert("RGB")).astype(float)
    # Several colours count as one outline: figures often draw the AoR and the pressure front on
    # the same edge, one over the other, so neither colour is continuous alone.
    mask = np.zeros(im.shape[:2], bool)
    for color in colors:
        mask |= np.sqrt(((im - np.array(color, float)) ** 2).sum(axis=2)) <= tol
    keep = np.zeros(mask.shape, bool)
    if crop:
        x0, y0, x1, y1 = crop
        keep[y0:y1, x0:x1] = True
    else:
        keep[:] = True
    for x0, y0, x1, y1 in excludes:
        keep[y0:y1, x0:x1] = False
    mask &= keep
    if not mask.any():
        sys.exit("no pixels matched --color within --tol; sample the line colour from the image")
    # Fill while the outline is thickened, so gaps where labels or other lines cross it are bridged,
    # then shrink back by the same amount. (Closing first and filling after can reopen a thin bridge.)
    grown = ndimage.binary_dilation(mask, iterations=close) if close else mask
    filled = ndimage.binary_fill_holes(grown)
    if close:
        filled = ndimage.binary_erosion(filled, iterations=close, border_value=0) | mask
    if debug:
        dbg = np.full(mask.shape + (3,), 255, np.uint8)
        dbg[filled] = (170, 190, 255)
        dbg[mask] = (0, 0, 0)
        Image.fromarray(dbg).save(debug)
    lab, n = ndimage.label(filled)
    sizes = ndimage.sum(filled, lab, range(1, n + 1))
    region = lab == (int(np.argmax(sizes)) + 1)
    if region.sum() <= mask.sum() * 1.5:
        sys.exit("outline did not close into an area: add the colour drawn over it (--color again), raise --close, "
                 "or look at --debug for the gap")
    contour = max(measure.find_contours(np.pad(region, 1).astype(float), 0.5), key=len) - 1
    return contour[:, 1], contour[:, 0], int(mask.sum()), int(region.sum())


def ring_lonlat(t, xs, ys):
    e, n = px_to_xy(t, xs, ys)
    lon, lat = Transformer.from_crs(t["crs"], 4326, always_xy=True).transform(e, n)
    ring = [[round(float(a), 7), round(float(b), 7)] for a, b in zip(lon, lat)]
    if ring[0] != ring[-1]:
        ring.append(ring[0])
    return ring, e, n


def cmd_digitize(args):
    t, note = fit_transform(args.anchor, args.scale, args.units, args.crs)
    xs, ys, line_px, area_px = trace(args.image, args.color, args.tol, args.crop, args.exclude or [],
                                     args.close, args.debug)
    ring, e, n = ring_lonlat(t, xs, ys)
    area_m2 = 0.5 * abs(np.dot(e, np.roll(n, 1)) - np.dot(n, np.roll(e, 1))) * t["unit_m"] ** 2
    props = {
        "label": args.label, "source_image": args.image, "color": args.color, "tol": args.tol,
        "acres": round(area_m2 / 4046.856, 1), "line_pixels": line_px, "filled_pixels": area_px,
        "transform": t, "fit": note,
        "caveat": "traced from a figure; outer edge of the drawn line; check with `overlay` against PLSS",
    }
    gj = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": props, "geometry": {"type": "Polygon", "coordinates": [ring]}}]}
    with open(args.out, "w") as f:
        json.dump(gj, f)
    print(json.dumps({k: props[k] for k in ("label", "acres", "fit")}, indent=1))
    print(f"wrote {args.out} ({len(ring)} vertices)")


def load_polys(paths):
    out = []
    for p in paths:
        for f in json.load(open(p))["features"]:
            out.append((f["properties"], f["geometry"]["coordinates"][0]))
    return out


def plss(bbox, layer):
    q = {"geometry": ",".join(map(str, bbox)), "geometryType": "esriGeometryEnvelope", "inSR": 4326,
         "spatialRel": "esriSpatialRelIntersects", "outFields": "*", "outSR": 4326, "f": "json"}
    url = PLSS.format(layer=layer) + "?" + urllib.parse.urlencode(q)
    req = urllib.request.Request(url, headers={"User-Agent": "bayou-la-class-vi/1.0 (public-records research)"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r).get("features", [])


def cmd_overlay(args):
    polys = load_polys(args.geojson)
    t = polys[0][0]["transform"]
    to_xy = Transformer.from_crs(4326, t["crs"], always_xy=True)
    to_ll = Transformer.from_crs(t["crs"], 4326, always_xy=True)
    im = Image.open(args.image).convert("RGB")
    w, h = im.size
    ce, cn = px_to_xy(t, [0, w, 0, w], [0, 0, h, h])
    lon, lat = to_ll.transform(ce, cn)
    bbox = (min(lon), min(lat), max(lon), max(lat))
    dr = ImageDraw.Draw(im)

    def draw(coords, fill, width):
        e, n = to_xy.transform([c[0] for c in coords], [c[1] for c in coords])
        x, y = xy_to_px(t, e, n)
        dr.line(list(zip(x.tolist(), y.tolist())), fill=fill, width=width)

    if not args.no_plss:
        for layer, colour, width in ((2, (0, 160, 255), 1), (1, (0, 0, 255), 3)):
            for f in plss(bbox, layer):
                for ring in f["geometry"]["rings"]:
                    draw(ring, colour, width)
    for props, ring in polys:
        draw(ring, (255, 0, 255), 2)
    im.save(args.out)
    print(f"wrote {args.out}: magenta = traced outline; blue = BLM townships (thick) and sections (thin).")
    print("The fit holds if the blue lines sit on the figure's own township and section lines.")


def read_points(path, label_field):
    pts = []
    if path.endswith((".geojson", ".json")):
        d = json.load(open(path))
        feats = d.get("features", [])
        for f in feats:
            g, p = f.get("geometry"), f.get("properties") or f.get("attributes") or {}
            if g and g.get("type") == "Point":
                lon, lat = g["coordinates"][:2]
            elif g and "x" in g:
                lon, lat = g["x"], g["y"]
            else:
                lat = p.get("lat") or p.get("SURFACE_LAT_DEC_DEG")
                lon = p.get("lon") or p.get("SURFACE_LONG_DEC_DEG")
            pts.append((str(p.get(label_field, len(pts) + 1)), float(lat), float(lon)))
    else:
        for row in csv.DictReader(open(path)):
            pts.append((row.get(label_field) or str(len(pts) + 1), float(row["lat"]), float(row["lon"])))
    return pts


def inside(px, py, xs, ys):
    c = False
    j = len(xs) - 1
    for i in range(len(xs)):
        if (ys[i] > py) != (ys[j] > py) and px < (xs[j] - xs[i]) * (py - ys[i]) / (ys[j] - ys[i]) + xs[i]:
            c = not c
        j = i
    return c


def edge_distance(px, py, xs, ys):
    ax, ay, bx, by = xs[:-1], ys[:-1], xs[1:], ys[1:]
    dx, dy = bx - ax, by - ay
    tt = np.clip(((px - ax) * dx + (py - ay) * dy) / np.maximum(dx * dx + dy * dy, 1e-12), 0, 1)
    return float(np.hypot(ax + tt * dx - px, ay + tt * dy - py).min())


def cmd_points(args):
    polys = load_polys([args.geojson])
    pts = read_points(args.points, args.label_field)
    for props, ring in polys:
        # Distances are measured in metres in the polygon's own UTM zone, whatever CRS the figure used.
        lon_c = sum(c[0] for c in ring) / len(ring)
        lat_c = sum(c[1] for c in ring) / len(ring)
        crs = (32600 if lat_c >= 0 else 32700) + int((lon_c + 180) // 6) + 1
        to_xy = Transformer.from_crs(4326, crs, always_xy=True)
        xs, ys = (np.array(v) for v in to_xy.transform([c[0] for c in ring], [c[1] for c in ring]))
        print(f"== {props.get('label', 'polygon')} ({props.get('acres', '?')} ac)")
        print("point\tinside\tmi_to_edge\tkm_to_edge")
        rows = []
        for lab, lat, lon in pts:
            e, n = to_xy.transform(lon, lat)
            d = edge_distance(e, n, xs, ys)
            rows.append((not inside(e, n, xs, ys), d, lab))
        for out, d, lab in sorted(rows):
            print(f"{lab}\t{'no' if out else 'YES'}\t{d / 1609.344:.2f}\t{d / 1000:.2f}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("digitize")
    d.add_argument("image")
    d.add_argument("--anchor", nargs=4, type=float, action="append", required=True,
                   metavar=("PX", "PY", "LAT", "LON"), help="pixel of a point the figure labels with coordinates")
    d.add_argument("--scale", nargs=3, type=float, metavar=("PX0", "PX1", "DIST"),
                   help="scale-bar tick pixels (x) and the distance between them")
    d.add_argument("--units", choices=UNITS_M, default="mi")
    d.add_argument("--color", type=lambda s: [int(v) for v in s.split(",")], action="append", required=True,
                   help="line colour; repeat to treat several colours as one outline")
    d.add_argument("--close", type=int, default=3, help="pixels of gap to bridge in the outline")
    d.add_argument("--debug", help="write the matched line (black) and filled area (blue) to this PNG")
    d.add_argument("--tol", type=float, default=60)
    d.add_argument("--crs", type=int, default=32615, help="EPSG of the figure's projection (default UTM 15N)")
    d.add_argument("--crop", type=box, help="map frame only, to drop the legend swatch")
    d.add_argument("--exclude", type=box, action="append")
    d.add_argument("--label", default="area of review")
    d.add_argument("--out", required=True)
    o = sub.add_parser("overlay")
    o.add_argument("image")
    o.add_argument("geojson", nargs="+")
    o.add_argument("--out", required=True)
    o.add_argument("--no-plss", action="store_true")
    p = sub.add_parser("points")
    p.add_argument("geojson")
    p.add_argument("points", help="CSV with lat,lon[,label] or GeoJSON/ArcGIS JSON points")
    p.add_argument("--label-field", default="label")
    args = ap.parse_args()
    {"digitize": cmd_digitize, "overlay": cmd_overlay, "points": cmd_points}[args.cmd](args)


if __name__ == "__main__":
    main()
