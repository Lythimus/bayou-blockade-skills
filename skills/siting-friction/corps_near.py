#!/usr/bin/env python3
"""Corps actions (ORM-Public) near one or more site footprints.

ORM-Public's search API ignores its bbox, so this pulls a whole district once (cached for a day)
and measures each action's stated point to each footprint, edge to edge. The point is the
action's stated centre, not its boundary: use a radius of a kilometre or two, then read the
action (an AJD's basis form gives the review-area centre and acreage) before saying it covers
the site. Nationwide permit verifications are not in ORM-Public.

  corps_near.py site-a.geojson site-b.geojson [--district MVN] [--radius-m 1500] [--refresh]
"""
import argparse
import json
import math
import os
import sys
import time
import urllib.request

API = "https://permits.ops.usace.army.mil/orm-public-api/permits/search"
CACHE = os.path.expanduser("~/.cache/bayou/orm")
PAGE = 500


def fetch_district(district, refresh=False):
    os.makedirs(CACHE, exist_ok=True)
    path = os.path.join(CACHE, f"{district}.json")
    if not refresh and os.path.exists(path) and time.time() - os.path.getmtime(path) < 86400:
        with open(path) as f:
            return json.load(f)
    feats, start, total = [], 0, None
    while total is None or start < total:
        url = f"{API}?da=false&max={PAGE}&start={start}&q=org:{district}&bbox=-180,-90,180,90"
        req = urllib.request.Request(url, headers={"User-Agent": "bayou-siting-friction"})
        with urllib.request.urlopen(req, timeout=120) as r:
            raw = r.read().decode("utf-8", "replace")
        try:
            d = json.loads(raw)
        except json.JSONDecodeError:
            break  # the API returns malformed JSON for a page past the end
        total = d.get("total", 0)
        page = (d.get("results") or {}).get("features") or []
        if not page:
            break
        feats += page
        start += PAGE
    with open(path, "w") as f:
        json.dump(feats, f)
    return feats


def rings(geom):
    t, c = geom["type"], geom["coordinates"]
    polys = [c] if t == "Polygon" else c if t == "MultiPolygon" else []
    return [p for p in polys]


def load_footprint(path):
    with open(path) as f:
        g = json.load(f)
    feats = g["features"] if g.get("type") == "FeatureCollection" else [g if g.get("type") == "Feature" else {"geometry": g}]
    polys = []
    for ft in feats:
        polys += rings(ft["geometry"])
    if not polys:
        raise ValueError(f"{path}: no Polygon or MultiPolygon")
    return polys


def to_m(lon, lat, lat0):
    return (lon * 111320 * math.cos(math.radians(lat0)), lat * 110540)


def inside(pt, ring):
    x, y, n, hit = pt[0], pt[1], len(ring), False
    for i in range(n):
        (x1, y1), (x2, y2) = ring[i], ring[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            hit = not hit
    return hit


def seg_dist(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    if dx == dy == 0:
        return math.hypot(p[0] - a[0], p[1] - a[1])
    t = max(0, min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy)))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def distance_m(lon, lat, polys):
    lat0 = polys[0][0][0][1]
    p = to_m(lon, lat, lat0)
    best = float("inf")
    for poly in polys:
        rs = [[to_m(c[0], c[1], lat0) for c in r] for r in poly]
        if inside(p, rs[0]) and not any(inside(p, h) for h in rs[1:]):
            return 0.0
        for r in rs:
            for i in range(len(r)):
                best = min(best, seg_dist(p, r[i], r[(i + 1) % len(r)]))
    return best


def near(feats, polys, radius):
    out = []
    for ft in feats:
        g = ft.get("geometry")
        if not g or g.get("type") != "Point":
            continue
        lon, lat = g["coordinates"][:2]
        d = distance_m(lon, lat, polys)
        if d <= radius:
            out.append((d, ft["properties"], (lat, lon)))
    return sorted(out, key=lambda r: r[0])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("footprints", nargs="+")
    ap.add_argument("--district", default="MVN")
    ap.add_argument("--radius-m", type=float, default=1500)
    ap.add_argument("--refresh", action="store_true")
    a = ap.parse_args(argv)
    try:
        feats = fetch_district(a.district, a.refresh)
    except OSError as e:
        print(f"ORM-Public unreachable: {e}", file=sys.stderr)
        return 2
    print(f"ORM-Public {a.district}: {len(feats)} actions (cache {CACHE}); radius {a.radius_m:g} m, edge to edge")
    for fp in a.footprints:
        rows = near(feats, load_footprint(fp), a.radius_m)
        print(f"\n## {os.path.basename(fp)}: {len(rows)} action(s)")
        print("| m | DA number | type | date | project | point |\n|---|---|---|---|---|---|")
        for d, p, (lat, lon) in rows:
            name = p.get("projectName") or p.get("requestName") or ""
            extra = f" ({p['jdType']})" if p.get("jdType") else f" ({p['status']})" if p.get("status") else ""
            print(f"| {d:.0f} | {p.get('daNumber') or '-'} | {p.get('vtype')}{extra} | {p.get('displayDate') or '-'} | "
                  f"{name.strip()} | {lat:.5f}, {lon:.5f} |")
    return 0


if __name__ == "__main__":
    sys.exit(main())
