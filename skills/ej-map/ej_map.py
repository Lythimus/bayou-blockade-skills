"""Environmental-justice map: census tracts (or block groups) shaded by an EJ index
inside a ZIP code, a radius or around a site footprint, with TRI and GHGRP facilities
sized by emissions and the proposed site marked.

Usage:
  ej_map.py --zcta 70047 --layer ebm [--tri tri-out/summary.json] [--ghg fetch | --ghg ghg.json]
            [--proposed 29.99,-90.41,"Proposed plant"] [--formats social,print] --out DIR
  ej_map.py --at 29.99,-90.41 --radius 2 --layer cejst --out DIR
  ej_map.py --parcel footprint.geojson [--radius 1] --layer svi --out DIR

Layers: eji ser eji-cbm svm ebm cbm hvm (CDC/ATSDR EJI 2024, 2020 tracts), any EJI
RPL_* field via --field, svi (CDC/ATSDR SVI 2022), lowincome demog (EJScreen v2.32
block groups), cejst (CEJST v2.0 archive, 2010 tracts).

Writes DIR/ej-map-<layer>-<preset>.png (+ .pdf for print), DIR/tracts-<layer>.csv with
the value behind every shaded polygon, and DIR/MAP-<layer>.md with sources and vintages.
Run: uv run --no-project --with matplotlib,shapely python -I ej_map.py ...
"""
import argparse
import csv
import datetime as dt
import json
import math
import os
import sys
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SKILLS = os.path.dirname(HERE)
for sub in ("ejscreen-report", "tri-release-report/scripts", "epa-ghgrp-search"):
    sys.path.insert(0, os.path.join(SKILLS, sub))
import arcgis_area as A  # noqa: E402
import cejst  # noqa: E402
import eji  # noqa: E402
import svi  # noqa: E402
import tri_charts as TC  # noqa: E402  (also sets the shared matplotlib rcParams)

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.image as mpimg  # noqa: E402
import matplotlib.patheffects as pe  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.patches import PathPatch, Rectangle  # noqa: E402
from matplotlib.path import Path  # noqa: E402

EJSCREEN = ("https://services2.arcgis.com/w4yiQqB14ZaAGzJq/arcgis/rest/services/"
            "EJScreen_US_Percentiles_Block_Group_gdb_V_2.32_(Parent)_view/FeatureServer/0")
# USGS National Map topo basemap: federal and public domain, so a map built on it can go
# into a filed comment without a license question, and it needs no key.
TILE = "https://basemap.nationalmap.gov/arcgis/rest/services/USGSTopo/MapServer/tile/{z}/{y}/{x}"
TILE_CACHE = os.path.expanduser("~/.cache/bayou/tiles/usgs-topo")
TILE_PX = 256
BASEMAP_CREDIT = "Basemap: USGS The National Map"
R_EARTH = 6378137.0

# Ordinal blue steps from the dataviz reference ramp (250/400/550/700), validated with
# validate_palette.js --ordinal; the lightest step clears 2:1 on the light surface.
BINS4 = ["#86b6ef", "#3987e5", "#1c5cab", "#0d366b"]
BINS5 = ["#86b6ef", "#5598e7", "#256abf", "#184f95", "#0d366b"]
NODATA = "#e1e0d9"
TRI_COLOR = "#eb6834"  # slot 2; all-pairs separation from the blue fills validated
GHG_EDGE = TC.INK
FILL_ALPHA = 0.72

PCT_BINS = [(0, 0.25, "0–0.25"), (0.25, 0.5, "0.25–0.50"), (0.5, 0.75, "0.50–0.75"), (0.75, 1.0001, "0.75–1 (top quarter)")]

EJI_SRC = ("CDC/ATSDR Environmental Justice Index 2024", "2020 census tracts")
LAYERS = {
    "eji": ("RPL_EJI", "Environmental Justice Index", "overall EJI rank"),
    "ser": ("RPL_SER", "EJI Social-Environmental Ranking", "social + environmental rank"),
    "eji-cbm": ("RPL_EJI_CBM", "EJI + Climate Burden", "EJI with climate burden rank"),
    "svm": ("RPL_SVM", "Social vulnerability (EJI)", "Social Vulnerability Module rank"),
    "ebm": ("RPL_EBM", "Environmental burden (EJI)", "Environmental Burden Module rank"),
    "cbm": ("RPL_CBM", "Climate burden (EJI)", "Climate Burden Module rank"),
    "hvm": ("F_HVM", "Health vulnerability (EJI)", "health conditions in the top third nationally"),
    "svi": ("RPL_THEMES", "Social Vulnerability Index", "overall SVI rank"),
    "lowincome": ("P_LOWINCPCT", "Low-income residents", "share of residents with low income"),
    "demog": ("P_DEMOGIDX_2", "EJScreen demographic index", "people of color and low income combined"),
    "cejst": ("thresholds_exceeded", "CEJST disadvantaged communities", "burden thresholds exceeded"),
}


# ---------------------------------------------------------------- geometry

def merc(lon, lat):
    return (math.radians(lon) * R_EARTH,
            math.log(math.tan(math.pi / 4 + math.radians(max(-85, min(85, lat))) / 2)) * R_EARTH)


def unmerc(x, y):
    return math.degrees(x / R_EARTH), math.degrees(2 * math.atan(math.exp(y / R_EARTH)) - math.pi / 2)


def circle(lat, lon, miles, n=128):
    """Geodesic circle as one clockwise lon/lat ring, so it is exact at any latitude
    (a buffer drawn directly in Web Mercator would be ~13% short at 30°N)."""
    d = miles * 1609.344 / 6371008.8
    p1, l1 = math.radians(lat), math.radians(lon)
    ring = []
    for i in range(n + 1):
        b = 2 * math.pi * i / n
        p2 = math.asin(math.sin(p1) * math.cos(d) + math.cos(p1) * math.sin(d) * math.cos(b))
        l2 = l1 + math.atan2(math.sin(b) * math.sin(d) * math.cos(p1), math.cos(d) - math.sin(p1) * math.sin(p2))
        ring.append([math.degrees(l2), math.degrees(p2)])
    return [ring]


def parcel_aoi(path, miles):
    """Site footprint (GeoJSON from parish-assessor-gis) and its buffer, as lon/lat rings.
    Buffered in Web Mercator scaled by 1/cos(lat), exact to well under 1% over a few miles."""
    from shapely.geometry import shape, mapping
    from shapely.ops import transform, unary_union
    with open(path) as f:
        g = json.load(f)
    feats = g["features"] if g.get("type") == "FeatureCollection" else [g]
    geom = unary_union([shape(f["geometry"] if "geometry" in f else f) for f in feats])
    lat = geom.centroid.y
    m = transform(lambda x, y, z=None: tuple(zip(*[merc(a, b) for a, b in zip(x, y)])), geom)
    buf = m.buffer(miles * 1609.344 / math.cos(math.radians(lat))) if miles else m
    back = transform(lambda x, y, z=None: tuple(zip(*[unmerc(a, b) for a, b in zip(x, y)])), buf)

    def rings_of(gm):
        polys = getattr(gm, "geoms", [gm])
        # Esri wants clockwise outer rings; shapely exteriors are counter-clockwise.
        return [list(map(list, p.exterior.coords))[::-1] for p in polys]
    return rings_of(back), rings_of(geom)


def ring_path(rings):
    verts, codes = [], []
    for r in rings:
        pts = [merc(x, y) for x, y in r]
        verts += pts
        codes += [Path.MOVETO] + [Path.LINETO] * (len(pts) - 2) + [Path.CLOSEPOLY]
    return Path(verts, codes)


# ---------------------------------------------------------------- basemap

def tile_xy(x, y, z):
    n = 2 ** z
    return ((x + math.pi * R_EARTH) / (2 * math.pi * R_EARTH) * n,
            (math.pi * R_EARTH - y) / (2 * math.pi * R_EARTH) * n)


def fetch_tile(z, x, y):
    path = os.path.join(TILE_CACHE, str(z), str(x), f"{y}.jpg")
    if not os.path.exists(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        url = TILE.format(z=z, x=x, y=y)
        req = urllib.request.Request(url, headers={"User-Agent": "bayou-ej-map"})
        with urllib.request.urlopen(req, timeout=30) as r, open(path + ".part", "wb") as f:
            f.write(r.read())
        os.replace(path + ".part", path)
    img = mpimg.imread(path, format="jpg")
    return img[..., :3].astype(float) / (255.0 if img.dtype == np.uint8 else 1.0)


def basemap(ax, extent, px_wide):
    """Draw the basemap in light gray under the fills, so its own greens and blues never
    compete with the choropleth. The zoom is picked so one tile pixel is at most one
    output pixel, capped so a large area cannot pull hundreds of tiles."""
    x0, x1, y0, y1 = extent
    res = (x1 - x0) / px_wide
    z = max(1, min(18, math.ceil(math.log2(2 * math.pi * R_EARTH / TILE_PX / res))))
    while True:
        tx0, ty0 = tile_xy(x0, y1, z)
        tx1, ty1 = tile_xy(x1, y0, z)
        if (int(tx1) - int(tx0) + 1) * (int(ty1) - int(ty0) + 1) <= 64 or z == 1:
            break
        z -= 1
    xs, ys = range(int(tx0), int(tx1) + 1), range(int(ty0), int(ty1) + 1)
    try:
        rows = [np.concatenate([fetch_tile(z, x, y) for x in xs], axis=1) for y in ys]
    except OSError as e:
        print(f"warning: basemap tiles unavailable ({e}); drawing without a basemap", file=sys.stderr)
        return False
    img = np.concatenate(rows, axis=0)
    gray = img @ np.array([0.299, 0.587, 0.114])
    img = np.repeat((1 - (1 - gray) * 0.6)[..., None], 3, axis=2)
    span = 2 * math.pi * R_EARTH / 2 ** z
    left, top = -math.pi * R_EARTH + xs[0] * span, math.pi * R_EARTH - ys[0] * span
    ax.imshow(img, extent=(left, left + span * len(xs), top - span * len(ys), top),
              interpolation="lanczos", zorder=0)
    return True


# ---------------------------------------------------------------- data

def fetch_units(layer, field, aoi_rings):
    """(units, meta). Each unit: {id, value, rings, attrs}. meta: source/vintage/geography."""
    area = {"kind": "zcta"}  # spatial_params treats any polygon AOI the same way
    if layer == "cejst":
        rows = cejst.fetch(area, geometry=True, rings=aoi_rings)
        meta = {"source": "CEJST v2.0 (Dec. 2024), ArcGIS Living Atlas archive of the PEDP copy",
                "url": cejst.SERVICE, "geography": "2010 census tracts", "id": "GEOID10"}
    elif layer == "svi":
        p = A.spatial_params(area, aoi_rings)
        p["outFields"] = ",".join(svi.FIELDS)
        rows = A.query(svi.TRACTS, p, geometry=True)
        for r in rows:
            r["attributes"] = A.clean(r["attributes"])
        meta = {"source": "CDC/ATSDR Social Vulnerability Index 2022 (U.S. ranks)", "url": svi.SERVICE,
                "geography": "2020 census tracts", "id": "FIPS"}
    elif layer in ("lowincome", "demog"):
        p = A.spatial_params(area, aoi_rings)
        p["outFields"] = "ID,ACSTOTPOP,LOWINCPCT,P_LOWINCPCT,PEOPCOLORPCT,P_DEMOGIDX_2"
        rows = A.query(EJSCREEN, p, geometry=True)
        for r in rows:
            r["attributes"] = A.clean(r["attributes"])
        meta = {"source": "EPA EJScreen v2.32 via the community-hosted ArcGIS mirror (EPA's site is offline)",
                "url": EJSCREEN, "geography": "census block groups", "id": "ID"}
    else:
        rows = eji.fetch(area, geometry=True, rings=aoi_rings)
        meta = {"source": EJI_SRC[0], "url": eji.SERVICE, "geography": EJI_SRC[1], "id": "GEOID"}
    units = []
    for r in rows:
        a = r["attributes"]
        v = a.get(field)
        if v is not None and layer in ("lowincome", "demog"):
            v = v / 100.0
        units.append({"id": a[meta["id"]], "value": v, "rings": r["rings"] or [], "attrs": a})
    return units, meta


def classify(layer, v, attrs=None):
    """(color, legend label) for one value."""
    if layer == "hvm":
        if v is None:
            return NODATA, "no data"
        k = min(int(v), 4)
        return BINS5[k], ["0 conditions", "1", "2", "3", "4–5"][k]
    if layer == "cejst":
        if not (attrs or {}).get("disadvantaged"):
            return NODATA, "not identified"
        if not v:
            return BINS4[0], "identified (neighbors or v1.0)"
        k = 1 if v <= 3 else 2 if v <= 6 else 3
        return BINS4[k], ["", "1–3 thresholds", "4–6 thresholds", "7+ thresholds"][k]
    if v is None:
        return NODATA, "no data"
    for (lo, hi, lab), col in zip(PCT_BINS, BINS4):
        if lo <= v < hi:
            return col, lab
    return BINS4[-1], PCT_BINS[-1][2]


def legend_entries(layer):
    if layer == "hvm":
        return list(zip(BINS5, ["0 conditions", "1", "2", "3", "4–5"]))
    if layer == "cejst":
        return [(NODATA, "not identified"), (BINS4[0], "neighbors / v1.0"), (BINS4[1], "1–3 thresholds"),
                (BINS4[2], "4–6"), (BINS4[3], "7+")]
    return list(zip(BINS4, [b[2] for b in PCT_BINS]))


def load_tri(path):
    with open(path) as f:
        d = json.load(f)
    if d.get("mode") != "radius":
        raise SystemExit(f"{path}: --tri needs a tri_fetch.py radius summary.json")
    facs = [f for f in d["facilities"] if f.get("onsite_lb")]
    if facs and "lat" not in facs[0]:
        raise SystemExit(f"{path} predates facility coordinates; re-run tri_fetch.py radius "
                         "with the same --out (cached downloads are reused)")
    return [{"name": f["name"], "lat": f["lat"], "lon": f["lon"], "value": f["onsite_lb"],
             "id": f["trifd"]} for f in facs], d


def load_ghg(arg, bbox, states):
    if arg == "fetch":
        import ghgrp_area
        year = ghgrp_area.latest_year(states[0])
        w, s, e, n = bbox
        facs = ghgrp_area.search(states, year, lambda la, lo: 0 if s <= la <= n and w <= lo <= e else None)
        d = {"year": year, "retrieved": dt.date.today().isoformat(), "facilities": facs}
    else:
        with open(arg) as f:
            d = json.load(f)
    return [{"name": f["name"], "lat": f["lat"], "lon": f["lon"], "value": f["co2e_t"],
             "id": f["facility_id"]} for f in d["facilities"] if f.get("co2e_t")], d


# ---------------------------------------------------------------- drawing

def plural(r):
    return "mile" if r == 1 else "miles"


def nice_miles(span_mi):
    for m in (0.1, 0.25, 0.5, 1, 2, 5, 10, 20, 50):
        if m >= span_mi / 5:
            return m
    return 100


def draw(preset, layer, units, aoi_rings, site_rings, facs, proposed, extent, texts, out):
    p = dict(TC.PRESETS[preset])
    W = p["size"][0]
    H = 7.2 if preset == "print" else p["size"][1]
    social = preset != "print"
    bg = "#ffffff" if not social else TC.SURFACE
    fig = plt.figure(figsize=(W, H), dpi=p["dpi"], facecolor=bg)
    pad = (0.6 if social else 0.15) / W
    ytop = 1 - (0.55 if social else 0.12) / H
    title = TC.wrap(texts["title"], p["twrap"])
    fig.text(pad, ytop, title, fontsize=p["title"], weight="bold", color=TC.INK, va="top")
    y = ytop - (p["title"] * 1.6 / 72) / H * (title.count("\n") + 1)
    sub = TC.wrap(texts["subtitle"], p["wrap"])
    fig.text(pad, y, sub, fontsize=p["base"], color=TC.INK2, va="top")
    y -= (p["base"] * 1.5 / 72) / H * (sub.count("\n") + 1) + (0.15 if social else 0.06) / H

    foot = TC.wrap(texts["foot"], p["wrap"])
    fig.text(pad, (0.4 if social else 0.12) / H, foot, fontsize=p["foot"], color=TC.MUTED,
             va="bottom", linespacing=1.35)
    foot_h = (p["foot"] * 1.35 / 72) * (foot.count("\n") + 1) + (0.55 if social else 0.2)
    leg_rows = 1 + sum(1 for _, fl in facs if fl) + (1 if proposed else 0)
    leg_h = leg_rows * p["base"] * 2.0 / 72
    map_bottom = (foot_h + leg_h + (0.25 if social else 0.08)) / H
    ax = fig.add_axes([pad, map_bottom, 1 - 2 * pad, y - map_bottom])
    ax.set_axis_off()

    # Fit the extent to the axes' aspect so the map is never stretched.
    x0, x1, y0, y1 = extent
    bw, bh = ax.get_position().width * W, ax.get_position().height * H
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    sx, sy = x1 - x0, y1 - y0
    if sx / sy > bw / bh:
        sy = sx * bh / bw
    else:
        sx = sy * bw / bh
    x0, x1, y0, y1 = cx - sx / 2, cx + sx / 2, cy - sy / 2, cy + sy / 2
    ax.set_xlim(x0, x1)
    ax.set_ylim(y0, y1)
    px = bw * p["dpi"]
    basemap(ax, (x0, x1, y0, y1), px)

    lw = 0.6 if not social else 1.2
    for u in units:
        if u["skip"]:
            continue
        ax.add_patch(PathPatch(ring_path(u["rings"]), facecolor=u["color"], alpha=FILL_ALPHA,
                               edgecolor="none", zorder=2))
        ax.add_patch(PathPatch(ring_path(u["rings"]), facecolor="none", edgecolor="#ffffff",
                               lw=lw, zorder=3))
    ax.add_patch(PathPatch(ring_path(aoi_rings), facecolor="none", edgecolor=TC.INK,
                           lw=lw * 2.2, zorder=5))
    if site_rings:
        ax.add_patch(PathPatch(ring_path(site_rings), facecolor="none", edgecolor=TC.INK,
                               hatch="////", lw=lw, zorder=5))

    halo = [pe.withStroke(linewidth=3 if social else 1.6, foreground="#ffffff")]
    smax = (900 if social else 160)
    top_n = min(p["top_n"], texts["label_top"])
    for kind, fl in facs:
        if not fl:
            continue
        vmax = max(f["value"] for f in fl)
        for f in sorted(fl, key=lambda f: -f["value"]):
            fx, fy = merc(f["lon"], f["lat"])
            f["xy"] = (fx, fy)
            s = max(smax * 0.04, smax * f["value"] / vmax)
            if kind == "tri":
                ax.scatter(fx, fy, s=s, color=TRI_COLOR, alpha=0.85, edgecolor="#ffffff", lw=lw, zorder=6)
            else:
                ax.scatter(fx, fy, s=s, facecolor="none", edgecolor=GHG_EDGE, marker="D", lw=lw * 1.4, zorder=7)
    renderer = fig.canvas.get_renderer()
    placed, labelled = [], []

    def same_site(text, xy):
        # TRI and GHGRP geocode one plant to different points (often 0.5 km apart), so a
        # site is matched on its name's first word within 1.5 km, not on pixel distance.
        key = text.split()[0].lower()
        k = math.cos(math.radians(unmerc(*xy)[1]))
        return any(key == k2 and math.hypot(xy[0] - a, xy[1] - b) * k < 1500 for k2, a, b in labelled)

    def place(text, xy, size, weight="normal", z=8):
        """Try offsets around the point; keep the first that collides with no earlier
        label and stays inside the map, otherwise leave the point unlabelled."""
        if same_site(text, xy):
            return
        frame = ax.get_window_extent(renderer)
        for dx, dy, ha, va in ((7, 5, "left", "bottom"), (7, -5, "left", "top"), (-7, 5, "right", "bottom"),
                               (-7, -5, "right", "top"), (0, 9, "center", "bottom"), (0, -9, "center", "top")):
            t = ax.annotate(text, xy, xytext=(dx, dy), textcoords="offset points", ha=ha, va=va,
                            fontsize=size, weight=weight, color=TC.INK, path_effects=halo, zorder=z)
            bb = t.get_window_extent(renderer).expanded(1.05, 1.15)
            inside = (bb.x0 >= frame.x0 and bb.x1 <= frame.x1 and bb.y0 >= frame.y0 and bb.y1 <= frame.y1)
            if inside and not any(bb.overlaps(o) for o in placed):
                placed.append(bb)
                labelled.append((text.split()[0].lower(), xy[0], xy[1]))
                return
            t.remove()

    if proposed:
        plat, plon, plabel = proposed
        fx, fy = merc(plon, plat)
        ax.scatter(fx, fy, s=smax * 0.5, marker="*", color=TC.INK, edgecolor="#ffffff", lw=lw * 1.5, zorder=9)
        place(plabel, (fx, fy), p["base"] * 0.8, weight="bold", z=9)
    # Largest facilities first across both sets, so the biggest emitters win label space.
    ranked = []
    for kind, fl in facs:
        ranked += [(f["value"] / max(x["value"] for x in fl), f) for f in
                   sorted(fl, key=lambda f: -f["value"])[:top_n]]
    for _, f in sorted(ranked, key=lambda r: -r[0]):
        if x0 < f["xy"][0] < x1 and y0 < f["xy"][1] < y1:
            place(TC.short_name(f["name"], 28), f["xy"], p["base"] * 0.72)

    # Scale bar: Web Mercator stretches distance by 1/cos(lat).
    lat_c = unmerc(cx, cy)[1]
    k = math.cos(math.radians(lat_c))
    span_mi = (x1 - x0) * k / 1609.344
    m = nice_miles(span_mi)
    bar = m * 1609.344 / k
    bx, by = x0 + (x1 - x0) * 0.04, y0 + (y1 - y0) * 0.04
    ax.add_patch(Rectangle((bx, by), bar, (y1 - y0) * 0.005, color=TC.INK, zorder=9))
    ax.text(bx, by + (y1 - y0) * 0.018, f"{m:g} mi", fontsize=p["base"] * 0.75, color=TC.INK,
            path_effects=halo, zorder=9)
    nx, ny = x1 - (x1 - x0) * 0.05, y1 - (y1 - y0) * 0.1
    ax.annotate("N", xy=(nx, y1 - (y1 - y0) * 0.03), xytext=(nx, ny), ha="center", va="top",
                fontsize=p["base"] * 0.85, weight="bold", color=TC.INK, path_effects=halo, zorder=9,
                arrowprops=dict(arrowstyle="-|>", color=TC.INK, lw=lw * 1.5))
    ax.text(x1 - (x1 - x0) * 0.01, y0 + (y1 - y0) * 0.012, BASEMAP_CREDIT,
            ha="right", va="bottom", fontsize=p["foot"] * 0.75, color=TC.INK2, path_effects=halo, zorder=9)

    # Legend rows under the map, in figure inches so they scale with the preset.
    lx = pad
    ly = map_bottom - (0.12 if social else 0.05) / H - p["base"] * 1.2 / 72 / H
    sw = p["base"] * 1.1 / 72
    fig.text(lx, ly, texts["legend_title"] + ":", fontsize=p["base"] * 0.85, color=TC.INK2, va="center")
    x = lx + (len(texts["legend_title"]) + 2) * p["base"] * 0.55 / 72 / W
    for col, lab in legend_entries(layer):
        fig.patches.append(Rectangle((x, ly - sw / H / 2), sw / W, sw / H, transform=fig.transFigure,
                                     facecolor=col, alpha=FILL_ALPHA if col != NODATA else 1, edgecolor="none"))
        fig.text(x + sw * 1.3 / W, ly, lab, fontsize=p["base"] * 0.8, color=TC.INK2, va="center")
        x += (sw * 1.3 + (len(lab) + 2.5) * p["base"] * 0.5 / 72) / W
    if facs or proposed:
        ly2 = ly
        items = []
        for kind, fl in facs:
            if fl:
                big = max(fl, key=lambda f: f["value"])["value"]
                items.append((kind, texts[f"{kind}_legend"].format(big=TC.compact(big))))
        if proposed:
            items.append(("proposed", "proposed site"))
        for kind, lab in items:
            # One row per marker type: the long size captions don't fit side by side at 1080 px.
            ly2 -= p["base"] * 2.0 / 72 / H
            x = lx
            mk = dict(tri=dict(marker="o", color=TRI_COLOR), ghg=dict(marker="D", facecolor="none",
                      edgecolor=GHG_EDGE), proposed=dict(marker="*", color=TC.INK))[kind]
            fig.add_artist(plt.Line2D([x + sw / 2 / W], [ly2], transform=fig.transFigure, ls="none",
                                      markersize=p["base"] * 0.7, markeredgewidth=1.2,
                                      **{("markerfacecolor" if k == "facecolor" else "markeredgecolor" if k == "edgecolor"
                                          else k): v for k, v in mk.items()}))
            fig.text(x + sw * 1.4 / W, ly2, lab, fontsize=p["base"] * 0.8, color=TC.INK2, va="center")
            x += (sw * 1.4 + (len(lab) + 3) * p["base"] * 0.5 / 72) / W

    os.makedirs(out, exist_ok=True)
    base = os.path.join(out, f"ej-map-{layer}-{preset}")
    fig.savefig(base + ".png", facecolor=bg)
    paths = [base + ".png"]
    if preset == "print":
        fig.savefig(base + ".pdf", facecolor=bg)
        paths.append(base + ".pdf")
    plt.close(fig)
    return paths


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--zcta", help="five-digit ZIP Code Tabulation Area")
    g.add_argument("--at", help="lat,lon center (with --radius)")
    g.add_argument("--parcel", help="site footprint GeoJSON (parish-assessor-gis footprint --out)")
    ap.add_argument("--radius", type=float, help="miles: circle for --at (default 2), buffer for --parcel (default 1)")
    ap.add_argument("--layer", default="eji", choices=list(LAYERS))
    ap.add_argument("--field", help="any EJI RPL_* field (e.g. RPL_EBM_DOM2) in place of the layer's own")
    ap.add_argument("--tri", help="tri_fetch.py radius summary.json")
    ap.add_argument("--ghg", help="'fetch' to query GHGRP for the map area, or a ghgrp_area.py --json file")
    ap.add_argument("--state", action="append", help="states for --ghg fetch (default LA)")
    ap.add_argument("--proposed", help="lat,lon[,label] of the site being permitted")
    ap.add_argument("--label-top", type=int, default=5, help="label the N largest facilities per set")
    ap.add_argument("--title")
    ap.add_argument("--formats", default="social,print", help="comma-separated: social, print")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    if a.field and a.layer not in ("eji", "ser", "eji-cbm", "svm", "ebm", "cbm"):
        raise SystemExit("--field picks an EJI field; use it with an EJI layer")
    field = a.field or LAYERS[a.layer][0]
    site_rings = None
    try:
        if a.zcta:
            z = A.zcta_feature(a.zcta)
            aoi_rings, aoi_label = z["rings"], f"ZIP code {a.zcta}"
            aoi_title = aoi_label
        elif a.at:
            lat, lon = (float(x) for x in a.at.split(",")[:2])
            r = a.radius if a.radius is not None else 2
            aoi_rings, aoi_label = circle(lat, lon, r), f"{r:g} {plural(r)} of {lat:.4f}, {lon:.4f}"
            aoi_title = f"within {aoi_label}"
        else:
            r = a.radius if a.radius is not None else 1
            aoi_rings, site_rings = parcel_aoi(a.parcel, r)
            aoi_label = f"{r:g} {plural(r)} of the site" if r else "the site"
            aoi_title = f"within {aoi_label}" if r else "the site"
        units, meta = fetch_units(a.layer, field, aoi_rings)
    except A.SourceError as e:
        sys.exit(f"SOURCE FAILED: {e}")
    if not units:
        sys.exit(f"no {meta['geography']} found in {aoi_label}")

    shares = A.area_shares(units, aoi_rings)
    for u, s in zip(units, shares):
        u["share"] = s
        u["skip"] = A.is_sliver(s)
        u["color"], u["bin"] = classify(a.layer, u["value"], u["attrs"])

    xs, ys = zip(*[merc(x, y) for r in aoi_rings for x, y in r])
    padx, pady = (max(xs) - min(xs)) * 0.12, (max(ys) - min(ys)) * 0.12
    extent = (min(xs) - padx, max(xs) + padx, min(ys) - pady, max(ys) + pady)
    lon0, lat0 = unmerc(extent[0], extent[2])
    lon1, lat1 = unmerc(extent[1], extent[3])
    bbox = (lon0, lat0, lon1, lat1)

    facs, sources = [], []
    if a.tri:
        tri_facs, td = load_tri(a.tri)
        facs.append(("tri", [f for f in tri_facs if lon0 <= f["lon"] <= lon1 and lat0 <= f["lat"] <= lat1]))
        sources.append(f"TRI {td['year']} on-site releases, EPA TRI Basic Data Files (retrieved {td['retrieved']})")
        ty = td["year"]
    if a.ghg:
        ghg_facs, gd = load_ghg(a.ghg, bbox, [s.upper() for s in (a.state or ["LA"])])
        facs.append(("ghg", [f for f in ghg_facs if lon0 <= f["lon"] <= lon1 and lat0 <= f["lat"] <= lat1]))
        sources.append(f"GHGRP {gd['year']} CO2e, EPA Envirofacts (retrieved {gd['retrieved']})")
        gy = gd["year"]
    proposed = None
    if a.proposed:
        bits = a.proposed.split(",")
        proposed = (float(bits[0]), float(bits[1]), ",".join(bits[2:]).strip() or "Proposed site")

    kept = [u for u in units if not u["skip"]]
    name = LAYERS[a.layer][1] if not a.field else f"EJI {a.field}"
    retrieved = dt.date.today().isoformat()
    unit_word = "block groups" if "block" in meta["geography"] else "tracts"
    if a.layer == "hvm":
        sub = f"{meta['geography'].capitalize()} within {aoi_label}, by how many of five health conditions are in the top third of U.S. tracts."
    elif a.layer == "cejst":
        sub = (f"{meta['geography'].capitalize()} within {aoi_label}, by burden thresholds exceeded "
               "in CEJST 2.0 (offline as a federal tool since January 2025).")
    else:
        sub = (f"{meta['geography'].capitalize()} within {aoi_label}, by national percentile rank "
               f"({LAYERS[a.layer][2] if not a.field else a.field}). Darker means a higher rank.")
    foot = (f"Sources: {meta['source']}, {meta['geography']} (retrieved {retrieved})"
            + "".join(f"; {s}" for s in sources)
            + f". {unit_word.capitalize()} that only touch the area's edge are not shaded.")
    texts = {"title": a.title or f"{name}: {aoi_title}", "subtitle": sub, "foot": foot,
             "legend_title": {"hvm": "Health flags", "cejst": "CEJST"}.get(a.layer, "Percentile rank"),
             "label_top": a.label_top,
             "tri_legend": "TRI facility, sized by on-site release (largest {big} lb)",
             "ghg_legend": "GHGRP facility, sized by CO2e (largest {big} t)"}

    presets = {"social": ["social-square", "social-portrait"], "print": ["print"]}
    paths = []
    for fmt_ in a.formats.split(","):
        for preset in presets[fmt_.strip()]:
            paths += draw(preset, a.layer, units, aoi_rings, site_rings, facs, proposed, extent, texts, a.out)

    csv_path = os.path.join(a.out, f"tracts-{a.layer}.csv")
    with open(csv_path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["unit_id", "geography", "field", "value", "bin", "shaded", "unit_share_in_area",
                    "area_share_in_unit", "population", "name"])
        for u in units:
            at = u["attrs"]
            pop = at.get("E_TOTPOP", at.get("ACSTOTPOP", at.get("population")))
            loc = at.get("LOCATION") or at.get("county") or ""
            w.writerow([u["id"], meta["geography"], field, u["value"], u["bin"], not u["skip"],
                        None if u["share"] is None else round(u["share"][0], 4),
                        None if u["share"] is None else round(u["share"][1], 4), pop, loc])

    md = os.path.join(a.out, f"MAP-{a.layer}.md")
    with open(md, "w") as f:
        f.write(f"# {texts['title']}\n\nMade {retrieved} by bayou ej-map.\n\n## Layers\n\n")
        f.write(f"- **Shading:** {meta['source']}, field `{field}`, {meta['geography']}. "
                f"Service: {meta['url']}\n")
        if a.layer == "hvm":
            f.write("  - HVM is a count of five health flags (asthma, cancer, coronary heart disease, poor mental "
                    "health, diabetes), each set when the tract's CDC PLACES estimate is in the top third of U.S. "
                    "tracts. It is not a percentile.\n")
        elif a.layer == "cejst":
            f.write("  - CEJST was taken offline January 22, 2025 and is no longer a federal designation; this is "
                    "the v2.0 (December 2024) record. 2010 tract boundaries; do not join to 2020-tract indexes by GEOID.\n")
        else:
            f.write("  - Bins: 0–0.25, 0.25–0.50, 0.50–0.75, 0.75–1. The 0.75 cut is a top-quarter reporting "
                    "convention, not an agency threshold.\n")
        f.write(f"- **Area:** {aoi_label}" + (" (TIGERweb Census 2020 ZCTA)" if a.zcta else "") + ".\n")
        f.write(f"  - {len(units)} {unit_word} touch it; {len(kept)} are shaded. A unit is left unshaded when "
                "under 5% of it lies inside the area and it covers under 1% of the area (an edge sliver).\n")
        for s in sources:
            f.write(f"- **Facilities:** {s}. Markers are sized by area in proportion to the value.\n")
        f.write("- **Basemap:** USGS The National Map, USGSTopo tiles (public domain), shown in gray.\n\n")
        f.write(f"## Values ({csv_path.split(os.sep)[-1]})\n\n| {unit_word[:-1]} | value | bin | share of it inside | share of area |\n|---|---|---|---|---|\n")
        for u in sorted(kept, key=lambda u: -(u["value"] or -1)):
            s = u["share"]
            f.write(f"| {u['id']} | {u['value'] if u['value'] is not None else 'n/a'} | {u['bin']} | "
                    f"{'' if s is None else f'{s[0]:.0%}'} | {'' if s is None else f'{s[1]:.0%}'} |\n")
        for kind, fl in facs:
            if fl:
                unit = "lb" if kind == "tri" else "t CO2e"
                yr = ty if kind == "tri" else gy
                f.write(f"\n## {'TRI' if kind == 'tri' else 'GHGRP'} facilities on the map ({yr})\n\n"
                        f"| facility | id | {unit} |\n|---|---|---|\n")
                for x in sorted(fl, key=lambda x: -x["value"]):
                    f.write(f"| {x['name']} | {x['id']} | {x['value']:,.0f} |\n")
    for pth in paths + [csv_path, md]:
        print(pth)


if __name__ == "__main__":
    main()
