#!/usr/bin/env python3
"""Outage history and shared-equipment screen for bayou:grid-reliability.

Works on files the user downloads (no network). Stdlib only; reading .xlsx needs openpyxl.
Commands:
  eaglei  <csv ...> --fips F [F ...] [--total N] [--since YYYY-MM-DD] [--until ...] [--min-out N] [--top K]
  eia861  <reliability .xlsx|.csv> [--state LA] [--utility TEXT]
  nearest --home LAT,LON [--site LAT,LON] --substations GEOJSON [--lines GEOJSON] [--buffer-km K] [--top N]
"""
import argparse
import csv
import json
import math
import re
import statistics
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

sys.dont_write_bytecode = True  # the plugin folder may be a read-only snapshot
STEP = timedelta(minutes=15)    # EAGLE-I's reporting interval
GAP = timedelta(minutes=30)     # a missing interval or two doesn't split an event


# ---------- EAGLE-I county outage records ----------

FIPS_COLS = ("fips_code", "fips", "county_fips")
OUT_COLS = ("customers_out", "sum", "customers_without_power")
TIME_COLS = ("run_start_time", "timestamp", "datetime")
TOTAL_COLS = ("total_customers", "customers_total", "customers")


def pick(header, options):
    low = {h.strip().lower(): h for h in header}
    for o in options:
        if o in low:
            return low[o]
    return None


def parse_time(s):
    s = s.strip().replace("T", " ").rstrip("Z")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%m/%d/%Y %H:%M", "%m/%d/%Y %H:%M:%S"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            pass
    raise ValueError(f"unrecognized timestamp: {s!r}")


def norm_fips(s):
    s = re.sub(r"\D", "", str(s))
    return s.zfill(5) if s else ""


def read_eaglei(paths, fips, since=None, until=None):
    """Return ({fips: [(time, customers_out), ...] sorted}, {fips: total or None}, {fips: county name})."""
    want = {norm_fips(f) for f in fips}
    series, totals, names = defaultdict(dict), {}, {}
    for p in paths:
        with open(p, newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            h = reader.fieldnames or []
            fc, oc, tc = pick(h, FIPS_COLS), pick(h, OUT_COLS), pick(h, TIME_COLS)
            if not (fc and oc and tc):
                raise ValueError(f"{p}: need FIPS, customers-out and time columns; found {h}")
            totc, namec = pick(h, TOTAL_COLS), pick(h, ("county",))
            for r in reader:
                fp = norm_fips(r[fc])
                if fp not in want:
                    continue
                t = parse_time(r[tc])
                if (since and t < since) or (until and t >= until):
                    continue
                raw = (r[oc] or "").strip()
                if not raw:
                    continue  # blank means no reading, not zero customers out
                try:
                    out = int(float(raw))
                except ValueError:
                    continue
                series[fp][t] = max(out, series[fp].get(t, 0))  # duplicate rows: keep the larger
                if totc and r.get(totc):
                    try:
                        totals[fp] = int(float(r[totc]))
                    except ValueError:
                        pass
                if namec and r.get(namec):
                    names[fp] = r[namec]
    return {k: sorted(v.items()) for k, v in series.items()}, totals, names


def events(points, min_out):
    """Group 15-minute readings at or above min_out into outage events."""
    evs, cur = [], None
    for t, out in points:
        if out < min_out:
            if cur:
                evs.append(cur)
                cur = None
            continue
        if cur and t - cur["last"] <= GAP:
            cur["last"] = t
            cur["peak"] = max(cur["peak"], out)
            cur["cust_hours"] += out * 0.25
            if out == cur["peak"]:
                cur["peak_at"] = t
        else:
            if cur:
                evs.append(cur)
            cur = {"start": t, "last": t, "peak": out, "peak_at": t, "cust_hours": out * 0.25}
    if cur:
        evs.append(cur)
    for e in evs:
        e["hours"] = (e["last"] + STEP - e["start"]).total_seconds() / 3600
    return evs


def summarize(points, total, min_out):
    by_year = defaultdict(lambda: {"cust_hours": 0.0, "events": 0, "peak": 0, "readings": 0})
    for t, out in points:
        y = by_year[t.year]
        y["cust_hours"] += out * 0.25
        y["peak"] = max(y["peak"], out)
        y["readings"] += 1
    evs = events(points, min_out)
    for e in evs:
        by_year[e["start"].year]["events"] += 1
    for y in by_year.values():
        y["hours_per_customer"] = y["cust_hours"] / total if total else None
    return dict(sorted(by_year.items())), evs


def read_mcc(path):
    """EAGLE-I's modeled customer count file: County_FIPS,Customers (FIPS not zero-padded)."""
    out = {}
    with open(path, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            fp, n = norm_fips(r.get("County_FIPS", "")), r.get("Customers", "")
            if fp and n.strip():
                out[fp] = int(float(n))
    return out


def cmd_eaglei(a):
    since = datetime.fromisoformat(a.since) if a.since else None
    until = datetime.fromisoformat(a.until) if a.until else None
    series, totals, names = read_eaglei(a.csv, a.fips, since, until)
    manual = read_mcc(a.mcc) if a.mcc else {}
    for spec in a.total or []:
        k, _, v = spec.partition("=")
        if v:
            manual[norm_fips(k)] = int(v)
        elif len(a.fips) == 1:
            manual[norm_fips(a.fips[0])] = int(k)
    print("# Outage history from EAGLE-I county records")
    print("Measured: customers out, every 15 minutes, as scraped from utilities' public outage maps.")
    print("A missing interval means no outage was listed or no data was collected; the file can't say which.\n")
    for f in a.fips:
        fp = norm_fips(f)
        pts = series.get(fp, [])
        total = manual.get(fp) or totals.get(fp)
        min_out = a.min_out if a.min_out is not None else (max(1, round(total * 0.01)) if total else 100)
        print(f"## {names.get(fp, 'County')} ({fp})")
        if not pts:
            print("No rows for this FIPS in the files given.\n")
            continue
        years, evs = summarize(pts, total, min_out)
        print(f"Customers served: {total:,}" if total else "Customers served: unknown (pass --total FIPS=N for hours per customer)")
        print(f"Event threshold: {min_out:,} customers out\n")
        print("| Year | Customer-hours out | Hours per customer | Events | Peak customers out |")
        print("|---|---|---|---|---|")
        for yr, y in years.items():
            hpc = f"{y['hours_per_customer']:.1f}" if y["hours_per_customer"] is not None else "–"
            print(f"| {yr} | {y['cust_hours']:,.0f} | {hpc} | {y['events']} | {y['peak']:,} |")
        print(f"\nWorst {a.top} events by customer-hours:\n")
        print("| Start | Hours | Peak out | Peak share | Customer-hours |")
        print("|---|---|---|---|---|")
        for e in sorted(evs, key=lambda e: -e["cust_hours"])[: a.top]:
            share = f"{e['peak'] / total:.0%}" if total else "–"
            print(f"| {e['start']:%Y-%m-%d %H:%M} | {e['hours']:.1f} | {e['peak']:,} | {share} | {e['cust_hours']:,.0f} |")
        print()
    return 0


# ---------- EIA-861 utility reliability ----------

def read_rows(path):
    p = Path(path)
    if p.suffix.lower() in (".xlsx", ".xlsm"):
        try:
            import openpyxl
        except ImportError:
            raise SystemExit("reading .xlsx needs openpyxl (pip install openpyxl), or save the sheet as CSV")
        wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
        ws = wb.worksheets[0]
        return [["" if c is None else str(c) for c in row] for row in ws.iter_rows(values_only=True)]
    with open(p, newline="", encoding="utf-8-sig") as f:
        return [row for row in csv.reader(f)]


def eia_columns(rows):
    """Find the header row (it holds 'Utility Name') and merge it with the group row above it."""
    for i, row in enumerate(rows[:15]):
        if any(c.strip().lower() == "utility name" for c in row):
            above = rows[i - 1] if i > 0 else []
            group, names = "", []
            for j, c in enumerate(row):
                g = above[j].strip() if j < len(above) else ""
                group = g or group
                names.append(f"{group} {c}".strip() if group and "with" in group.lower() else c.strip())
            return i, names
    raise ValueError("no header row with 'Utility Name' in the first 15 rows")


def metric_col(names, metric, with_med):
    for j, n in enumerate(names):
        low = n.lower()
        if metric in low and ("without" in low) != with_med and ("with" in low):
            return j
    return None


def num(s):
    try:
        return float(str(s).replace(",", ""))
    except ValueError:
        return None


def cmd_eia861(a):
    rows = read_rows(a.file)
    hi, names = eia_columns(rows)
    col = {n.lower(): j for j, n in enumerate(names)}
    ui, si = col.get("utility name"), col.get("state")
    cols = {k: metric_col(names, m, w) for k, (m, w) in {
        "SAIDI with MED": ("saidi", True), "SAIDI without MED": ("saidi", False),
        "SAIFI with MED": ("saifi", True), "SAIFI without MED": ("saifi", False)}.items()}
    if cols["SAIDI with MED"] is None:
        raise SystemExit(f"no SAIDI columns found; headers were {names}")
    data = [r for r in rows[hi + 1:] if ui is not None and ui < len(r) and r[ui].strip()]

    def val(r, k):
        j = cols[k]
        return num(r[j]) if j is not None and j < len(r) else None

    def median(rs, k):
        v = [x for x in (val(r, k) for r in rs) if x is not None]
        return statistics.median(v) if v else None

    sel = data
    if a.state:
        sel = [r for r in sel if si is not None and r[si].strip().upper() == a.state.upper()]
    if a.utility:
        sel = [r for r in sel if a.utility.lower() in r[ui].lower()]
    keys = [k for k, j in cols.items() if j is not None]
    print("# Utility reliability from EIA-861")
    print("SAIDI is minutes without power per customer per year; SAIFI is interruptions per customer.")
    print("'With MED' counts major event days such as hurricanes; 'without MED' is everyday reliability.\n")
    print("| Utility | State | " + " | ".join(keys) + " |")
    print("|---|---|" + "---|" * len(keys))
    for r in sel:
        cells = [f"{val(r, k):,.1f}" if val(r, k) is not None else "–" for k in keys]
        print(f"| {r[ui]} | {r[si] if si is not None else ''} | " + " | ".join(cells) + " |")
    for label, rs in ((f"{a.state.upper()} median" if a.state else None, [r for r in data if a.state and si is not None and r[si].strip().upper() == a.state.upper()]),
                      ("All utilities in file, median", data)):
        if label and rs:
            cells = [f"{median(rs, k):,.1f}" if median(rs, k) is not None else "–" for k in keys]
            print(f"| {label} | | " + " | ".join(cells) + " |")
    return 0


# ---------- nearest substations and shared lines ----------

def latlon(s):
    try:
        lat, lon = (float(x) for x in s.split(","))
    except ValueError:
        raise argparse.ArgumentTypeError("expected LAT,LON")
    return lat, lon


def haversine_km(a, b):
    (la1, lo1), (la2, lo2) = a, b
    p1, p2 = math.radians(la1), math.radians(la2)
    dp, dl = p2 - p1, math.radians(lo2 - lo1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371.0088 * math.asin(math.sqrt(h))


def point_segment_km(p, a, b):
    """Distance from p to segment ab, on a local flat projection (fine at the scale of a parish)."""
    lat0 = math.radians(p[0])
    def xy(q):
        return (math.radians(q[1]) * math.cos(lat0) * 6371.0088, math.radians(q[0]) * 6371.0088)
    (px, py), (ax, ay), (bx, by) = xy(p), xy(a), xy(b)
    dx, dy = bx - ax, by - ay
    t = 0 if dx == dy == 0 else max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def label(props):
    keys = ("NAME", "name", "OWNER", "owner", "operator", "MAX_VOLT", "VOLTAGE", "voltage", "SUB_1", "SUB_2")
    parts = [f"{k}={props[k]}" for k in keys if props.get(k) not in (None, "", "NOT AVAILABLE")]
    return ", ".join(parts) or "(no name)"


def feature_point(geom):
    t, c = geom.get("type"), geom.get("coordinates")
    if t == "Point":
        return c[1], c[0]
    if t in ("Polygon", "MultiPolygon"):
        ring = c[0] if t == "Polygon" else c[0][0]
        return sum(p[1] for p in ring) / len(ring), sum(p[0] for p in ring) / len(ring)
    return None


def line_parts(geom):
    t, c = geom.get("type"), geom.get("coordinates")
    if t == "LineString":
        return [c]
    if t == "MultiLineString":
        return c
    return []


UNNAMED = re.compile(r"^(TAP|UNKNOWN|NOT AVAILABLE)", re.IGNORECASE)


def endpoint_substations(lines):
    """Substation points from HIFLD line ends: SUB_1 at the first vertex, SUB_2 at the last.

    Taps and unnamed ends are skipped. Points are approximate: a line ends at the substation fence,
    not its center, and a name can appear at several line ends; the first one seen is kept.
    """
    seen = {}
    for ft in lines:
        props, parts = ft.get("properties") or {}, line_parts(ft.get("geometry") or {})
        if not parts:
            continue
        ends = {"SUB_1": parts[0][0], "SUB_2": parts[-1][-1]}
        for key, (lon, lat) in ends.items():
            name = str(props.get(key) or "").strip()
            if name and not UNNAMED.match(name) and name not in seen:
                seen[name] = {"type": "Feature", "properties": {"NAME": name, "source": "HIFLD line end"},
                              "geometry": {"type": "Point", "coordinates": [lon, lat]}}
    return list(seen.values())


def load_features(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f).get("features", [])


def nearest_substations(feats, where, n):
    pts = [(haversine_km(where, pt), label(ft.get("properties") or {}))
           for ft in feats if ft.get("geometry") and (pt := feature_point(ft["geometry"]))]
    return sorted(pts)[:n]


def line_distance(geom, where):
    best = math.inf
    for part in line_parts(geom):
        for a, b in zip(part, part[1:]):
            best = min(best, point_segment_km(where, (a[1], a[0]), (b[1], b[0])))
    return best


def cmd_nearest(a):
    if not (a.substations or a.lines):
        raise ValueError("give --substations, --lines, or both")
    subs = load_features(a.substations) if a.substations else endpoint_substations(load_features(a.lines))
    places = [("Neighborhood", a.home)] + ([("Project site", a.site)] if a.site else [])
    print("# Substations and lines near the neighborhood and the site")
    print("Inferred, not measured: the nearest substation is not necessarily the one that serves a home.")
    print("The utility's feeder maps settle that; see the records request in the skill.")
    if not a.substations:
        print("Substations located from the named ends of HIFLD transmission lines (approximate).")
    print()
    nearest = {}
    for name, where in places:
        rows = nearest_substations(subs, where, a.top)
        nearest[name] = rows[0][1] if rows else None
        print(f"## {name} ({where[0]:.5f}, {where[1]:.5f})\n")
        print("| km | Substation |")
        print("|---|---|")
        for d, lab in rows:
            print(f"| {d:.2f} | {lab} |")
        print()
    if a.site and nearest["Neighborhood"] and nearest["Neighborhood"] == nearest["Project site"]:
        print(f"**Same nearest substation:** {nearest['Neighborhood']}\n")
    if a.lines:
        lines = load_features(a.lines)
        print(f"## Transmission lines within {a.buffer_km} km\n")
        print("| Line | km from neighborhood | km from site | Near both |")
        print("|---|---|---|---|")
        shown = 0
        for ft in lines:
            g = ft.get("geometry") or {}
            dh = line_distance(g, a.home)
            ds = line_distance(g, a.site) if a.site else math.inf
            if min(dh, ds) <= a.buffer_km:
                both = "yes" if dh <= a.buffer_km and ds <= a.buffer_km else ""
                fs = f"{ds:.2f}" if a.site else "–"
                print(f"| {label(ft.get('properties') or {})} | {dh:.2f} | {fs} | {both} |")
                shown += 1
        if not shown:
            print("| none in range | | | |")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("eaglei", help="county outage history from EAGLE-I CSVs")
    e.add_argument("csv", nargs="+")
    e.add_argument("--fips", nargs="+", required=True, help="5-digit county FIPS, e.g. 22089")
    e.add_argument("--total", action="append", help="customers served: N, or FIPS=N per county")
    e.add_argument("--mcc", help="EAGLE-I MCC.csv (modeled customers per county) for hours per customer")
    e.add_argument("--since")
    e.add_argument("--until")
    e.add_argument("--min-out", type=int, help="customers out to count as an event (default 1%% of total, else 100)")
    e.add_argument("--top", type=int, default=10)
    r = sub.add_parser("eia861", help="utility SAIDI/SAIFI from the EIA-861 reliability file")
    r.add_argument("file")
    r.add_argument("--state")
    r.add_argument("--utility")
    n = sub.add_parser("nearest", help="nearest substations and shared lines")
    n.add_argument("--home", type=latlon, required=True)
    n.add_argument("--site", type=latlon)
    n.add_argument("--substations", help="substation GeoJSON; without it, substations come from --lines ends")
    n.add_argument("--lines")
    n.add_argument("--buffer-km", type=float, default=2.0)
    n.add_argument("--top", type=int, default=3)
    a = ap.parse_args(argv)
    try:
        return {"eaglei": cmd_eaglei, "eia861": cmd_eia861, "nearest": cmd_nearest}[a.cmd](a)
    except (ValueError, OSError) as err:
        print(err, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
