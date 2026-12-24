#!/usr/bin/env python3
"""Federal-nexus screen: tier a project's federal connections and write FEDERAL-NEXUS.md.

  screen.py --point LAT LON [--point LAT LON ...] | --footprint site.geojson
            [--handles handles.csv] [--project NAME] [--applicant NAME]
            [--radius-mi 3] [--contact-mi 0.25] [--all] [--trigger TEXT] [--out FEDERAL-NEXUS.md]

Tier (a) is a federal decision the project needs (a handle). Tier (b) is a federal work near the
footprint, which widens or weights a handle's review. Tier (c) is federal money or a federal role
with no federal decision behind it. The directory rows come from federal_projects.py; the handles
(a Corps permit, a federal grant, a licence, a tax credit) come from the application and other
skills, in a CSV the user or the skill fills in, because no directory lists them.

Stdlib only. Distances from a footprint are edge to edge, sampled along its boundary.
"""
import argparse
import csv
import datetime
import importlib.util
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("federal_projects", os.path.join(HERE, "federal_projects.py"))
fp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fp)

MI = 1609.344
# A polygon this large is a basin or program boundary, not the works (Davis Pond's CIMS polygon is
# about 900,000 acres, the HSDRRS pump-station storm-proofing one 160,000); being inside or near one
# places a site in the mapped area, nothing more.
BASIN_SCALE_ACRES = 10000
SAMPLE_M = 100.0
HANDLE_FIELDS = ["connection", "agency", "authority", "kind", "status", "evidence", "source_date", "notes"]
KINDS = ("cwa404", "rha10", "408", "funding", "licence", "tax-credit", "other")
STATUSES = ("confirmed", "likely", "none")

FORUM = {
    "cwa404": "Corps district public notice (33 CFR 325.2): individual permit or discretionary authority "
              "over an NWP (330.4(e)(2)), scope of analysis (333.18(c)), hearing (327.4)",
    "rha10": "Corps district public notice: the same asks as a 404 permit; scope (333.18(c))",
    "408": "Corps district 408 review (EC 1165-2-220): scope reaches the project area "
           "(333.18(c)(3)(i)), the whole project only on the 333.18(c)(2) factors",
    "funding": "the funding agency's own NEPA review, if it controls the money's use (42 USC 4336e(10)(B)(iii))",
    "licence": "the licensing agency's docket and NEPA review (FERC, MARAD/USCG, FAA, PHMSA)",
    "tax-credit": "no federal review; leverage only (no agency action; see federal-hooks.md)",
    "other": "name the deciding agency and its NEPA procedures",
}
TIER_B_FORUM = ("in a handle's review, as an effect on Federal interests (333.18(c)(3)(i)); "
                "in state forums (CUP, LCRP, IT questions) as weight")
TIER_C_FORUM = "no federal review; leverage or context only"


# ---------------------------------------------------------------- footprint geometry

def read_footprint(path):
    """Polygon rings ([lon, lat] lists) from a GeoJSON Polygon, MultiPolygon, Feature or collection."""
    with open(path) as f:
        g = json.load(f)
    feats = g.get("features") if g.get("type") == "FeatureCollection" else [g]
    rings = []
    for ft in feats:
        geom = ft.get("geometry", ft)
        if geom["type"] == "Polygon":
            rings.extend(geom["coordinates"])
        elif geom["type"] == "MultiPolygon":
            for poly in geom["coordinates"]:
                rings.extend(poly)
    if not rings:
        raise ValueError(f"{path}: no Polygon or MultiPolygon geometry")
    return [[[float(p[0]), float(p[1])] for p in r] for r in rings]


def centroid(rings):
    pts = [p for r in rings for p in r]
    return (sum(p[1] for p in pts) / len(pts), sum(p[0] for p in pts) / len(pts))


def densify(rings, step_m=SAMPLE_M):
    """Boundary points no more than step_m apart, so an edge distance is off by at most step_m / 2."""
    lat0, lon0 = centroid(rings)
    loc = fp.Local(lat0, lon0)
    out = []
    for r in rings:
        for i in range(len(r) - 1):
            (x1, y1), (x2, y2) = r[i][:2], r[i + 1][:2]
            ax, ay = loc.xy(x1, y1)
            bx, by = loc.xy(x2, y2)
            n = max(1, int(math.ceil(math.hypot(bx - ax, by - ay) / step_m)))
            for k in range(n):
                t = k / n
                out.append((y1 + t * (y2 - y1), x1 + t * (x2 - x1)))
    return out


def reach_m(rings):
    lat0, lon0 = centroid(rings)
    return max(fp.distance_m(lat0, lon0, "point", [[p]]) for r in rings for p in r)


def edge_distance(samples, rings, kind, parts):
    """Metres between the footprint and a feature; 0 when they overlap."""
    for part in parts:
        for p in part:
            if fp.point_in_polygon(p[0], p[1], rings):
                return 0.0
    return min(fp.distance_m(lat, lon, kind, parts) for lat, lon in samples)


def feature_geometry(row, geoms_by_src, route_fetch=None):
    src = row["source"]
    if src == "nld":
        parts = (route_fetch or fp.nld_route)(row["id"])
        if parts:
            return "line", parts
        return None
    g = geoms_by_src.get(src, {}).get(row["id"])
    return (g["kind"], g["parts"]) if g else None


def footprint_rows(rings, radius_mi, sources, include_all, today, coastwide=False, route_fetch=None):
    """near() from the centroid with the radius widened by the footprint's reach, then exact edges."""
    route_fetch = route_fetch or fp.nld_route
    lat0, lon0 = centroid(rings)
    widen = reach_m(rings)
    cands = fp.near(lat0, lon0, radius_mi + widen / MI, sources, include_all, today,
                    route_fetch=route_fetch, coastwide=coastwide)
    samples = densify(rings)
    geoms = {s: fp.load_geoms(s) for s in sources if s != "nld"}
    radius_m = radius_mi * MI
    out = []
    for c in cands:
        g = feature_geometry(c, geoms, route_fetch)
        if g:
            d = edge_distance(samples, rings, *g)
            basis = "polygon-edge" if g[0] == "polygon" else "line"
        else:
            # No geometry: keep the centroid distance less the footprint's reach, a lower bound.
            d = max(0.0, float(c["distance_m"]) - widen)
            basis = c.get("geometry_basis") or "point"
        c = dict(c, distance_m=f"{d:.0f}", distance_mi=f"{d / MI:.2f}",
                 within_radius="yes" if d <= radius_m else "no", geometry_basis=basis)
        out.append(c)
    out.sort(key=lambda r: float(r["distance_m"]))
    # One negative per source when nothing of that source is in range.
    keep, seen_neg = [], set()
    for r in out:
        if r["within_radius"] == "yes":
            keep.append(r)
        elif r["source"] not in seen_neg and not any(k["source"] == r["source"] and k["within_radius"] == "yes"
                                                     for k in out):
            seen_neg.add(r["source"])
            keep.append(r)
    return keep


def point_rows(points, radius_mi, sources, include_all, today, route_fetch=None):
    """near() from each point, merged: the nearest distance per row, one negative per empty source."""
    best = {}
    for lat, lon in points:
        for r in fp.near(lat, lon, radius_mi, sources, include_all, today, route_fetch=route_fetch or fp.nld_route):
            key = (r["source"], r["id"])
            if key not in best or float(r["distance_m"]) < float(best[key]["distance_m"]):
                best[key] = r
    rows = sorted(best.values(), key=lambda r: float(r["distance_m"]))
    hit = {r["source"] for r in rows if r["within_radius"] == "yes"}
    out, neg = [], set()
    for r in rows:
        if r["within_radius"] == "yes":
            out.append(r)
        elif r["source"] not in hit and r["source"] not in neg:
            neg.add(r["source"])
            out.append(r)
    return out


# ---------------------------------------------------------------- tiers

def classify(row, contact_m):
    """Tier, connection, authority, forum, status and note for one directory row."""
    src, dist = row["source"], float(row.get("distance_m") or "inf")
    sponsor = (row.get("agency_or_sponsor") or "").upper()
    program = (row.get("program") or "").upper()
    name = row.get("name", "")
    acres = float(row.get("area_acres") or 0)
    d = {"tier": "b", "connection": name, "agency": row.get("agency_or_sponsor", ""),
         "authority": "Federal interest, 333.18(c)(3)(i)", "forum": TIER_B_FORUM, "status": "source row", "note": ""}
    if src == "nld":
        d["connection"] = f"Federally authorized levee system: {name}"
        d["agency"] = "USACE (" + (row.get("agency_or_sponsor") or "sponsor not listed") + ")"
        if dist <= contact_m:
            d.update(tier="a", status="likely, unverified",
                     authority="33 USC 408 permission if the work crosses, builds on or occupies the levee or its "
                               "right-of-way (EC 1165-2-220 para 6.b-c)",
                     forum=FORUM["408"],
                     note="within the contact distance; check the levee right-of-way and the site plan before "
                          "calling it a handle")
    elif src == "ncf":
        # The channel-area layer names the reach ("LOWER CHANNEL") but not the waterway; the
        # program field holds the district's channel code (FB, MR, ...), which the id repeats.
        code = row.get("program") or ""
        d["connection"] = f"Federal navigation channel {code}: {name}".replace("channel :", "channel:")
        d["agency"] = "USACE " + (row.get("agency_or_sponsor") or "")
        if dist <= contact_m:
            d.update(tier="a", status="likely, unverified",
                     authority="Section 10 (33 USC 403) for work in or over the channel; 33 USC 408 if it alters "
                               "or occupies the federal channel",
                     forum=FORUM["rha10"],
                     note="the site overlaps the channel area" if dist == 0 else "within the contact distance")
    elif src == "cims_cpra":
        d["connection"] = f"Coastal project {row['id']}: {name} ({program or 'program not listed'})"
        if "BOEM" in sponsor and "GOMESA" in program:
            d.update(tier="c", authority="GOMESA revenue sharing, 42 USC 4336e(10)(B)(ii)", forum=TIER_C_FORUM,
                     note="BOEM disburses GOMESA shares; not a federal handle or a federal work unless another "
                          "agency acts on it")
        elif row.get("federal_flag") != "yes":
            if "GOMESA" in program or "NFWF" in program:
                d.update(tier="c", authority="state-selected or private settlement money", forum=TIER_C_FORUM)
            elif "RESTORE" in program:
                d["note"] = ("RESTORE bucket unknown: bucket 2 approvals carry Council NEPA, buckets 1 and 3 don't; "
                             "look it up by hand in the dwh_project_tracker layer")
            elif "NRDA" in program:
                d["note"] = "NRDA restoration by federal trustees (15 CFR 990.23(a))"
            else:
                d.update(tier="", note="no federal sponsor or money; not a federal row")
        if acres >= BASIN_SCALE_ACRES:
            where = "inside" if dist == 0 else "near"
            d["note"] = (d["note"] + "; " if d["note"] else "") + (
                f"{where} a basin-scale polygon ({acres:,.0f} ac): the distance is to the mapped area, "
                "not to the works; weak")
        elif d["tier"] == "b" and "USACE" in sponsor and dist <= contact_m:
            d["note"] = (d["note"] + "; " if d["note"] else "") + \
                "if the work touches a Corps-built feature of this project, 408 applies; check"
    return d


def read_handles(path):
    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    out = []
    for i, r in enumerate(rows, 2):
        r = {k: (r.get(k) or "").strip() for k in HANDLE_FIELDS}
        kind, status = r["kind"].lower(), r["status"].lower()
        if not kind:
            kind = infer_kind(r["authority"] + " " + r["connection"])
        if kind not in KINDS:
            raise ValueError(f"{path} line {i}: kind {kind!r} not one of {', '.join(KINDS)}")
        if status not in STATUSES:
            raise ValueError(f"{path} line {i}: status {status!r} not one of {', '.join(STATUSES)}")
        r["kind"], r["status"] = kind, status
        out.append(r)
    return out


def infer_kind(text):
    t = text.upper()
    if "45Q" in t or "45V" in t or "TAX CREDIT" in t:
        return "tax-credit"
    if "408" in t:
        return "408"
    if "404" in t or "1344" in t:
        return "cwa404"
    if "SECTION 10" in t or "403" in t:
        return "rha10"
    if any(k in t for k in ("GRANT", "LOAN", "GUARANTEE", "FUNDING", "AWARD")):
        return "funding"
    if any(k in t for k in ("FERC", "MARAD", "FAA", "PHMSA", "LICENSE", "LICENCE")):
        return "licence"
    return "other"


def handle_entry(h):
    tier = "c" if h["kind"] == "tax-credit" else "a"
    status = {"confirmed": "confirmed", "likely": "likely, unverified", "none": "checked, none"}[h["status"]]
    return {"tier": tier if h["status"] != "none" else "none", "connection": h["connection"],
            "agency": h["agency"], "authority": h["authority"], "forum": FORUM[h["kind"]], "status": status,
            "evidence": h["evidence"] + (f" ({h['source_date']})" if h["source_date"] else ""),
            "age": "", "note": h["notes"]}


def handle_status(entries):
    a = [e for e in entries if e["tier"] == "a"]
    if any(e["status"] == "confirmed" for e in a):
        return "confirmed"
    if a:
        return "likely, unverified"
    return "none found"


# ---------------------------------------------------------------- output

def cell(s):
    return str(s).replace("|", "/").replace("\n", " ")


def evidence(row):
    bits = [f"{row['source']} {row['id']}"]
    if row.get("distance_mi") not in (None, ""):
        bits.append(f"{row['distance_mi']} mi ({row.get('geometry_basis', '')})")
    if row.get("area_acres"):
        bits.append(f"{float(row['area_acres']):,.0f} ac")
    bits.append(f"fetched {row.get('fetched_at', '')[:10]}")
    if row.get("source_url"):
        bits.append(row["source_url"])
    return "; ".join(bits)


def build(rows, handles, contact_m):
    entries = [handle_entry(h) for h in handles]
    negatives = []
    for r in rows:
        if r.get("within_radius") == "no":
            negatives.append(r)
            continue
        c = classify(r, contact_m)
        if not c["tier"]:
            continue
        c.update(evidence=evidence(r), age=r.get("age_days", ""))
        entries.append(c)
    return entries, negatives


def render(entries, negatives, meta):
    L = []
    title = meta.get("project") or "project"
    if meta.get("applicant"):
        title += f" ({meta['applicant']})"
    L.append(f"# Federal nexus: {title}\n")
    L.append(f"Screened {meta['today']} with `bayou:federal-nexus screen` from {meta['where']}. Radius "
             f"{meta['radius_mi']} mi; contact distance {meta['contact_mi']} mi (a screening distance, "
             "not a right-of-way). Distances are edge to edge from a footprint, or from the point given.\n")
    status = handle_status(entries)
    L.append(f"**Handle status: {status}.**\n")
    if status == "none found":
        trig = meta.get("trigger") or ("name the decision most likely to come, for example a Corps permit for "
                                       "fill in the wetlands a JD mapped, or a federal grant the applicant has "
                                       "applied for")
        L.append(f"No federal decision was found, so the `federal-review` posture doesn't apply yet. Likely "
                 f"future trigger: {trig}.\n")
    elif status == "likely, unverified":
        L.append("Every handle is unconfirmed. Write a pre-application letter, not a comment on a decision, "
                 "and say what would confirm the handle.\n")
    heads = {"a": "Tier (a): federal decisions the project needs (handles)",
             "b": "Tier (b): federal works near the footprint (scope and weight)",
             "c": "Tier (c): leverage only (no federal decision)"}
    cols = "| Connection | Agency | Authority | Status | Forum and what it can ask | Evidence | Age (days) | Note |"
    for t in ("a", "b", "c"):
        L.append(f"## {heads[t]}\n")
        rows = [e for e in entries if e["tier"] == t]
        if not rows:
            L.append("None.\n")
            continue
        L.append(cols)
        L.append("|" + "---|" * 8)
        for e in rows:
            L.append("| " + " | ".join(cell(e[k]) for k in ("connection", "agency", "authority", "status",
                                                              "forum", "evidence", "age", "note")) + " |")
        L.append("")
    L.append("## Checked, nothing found\n")
    none_handles = [e for e in entries if e["tier"] == "none"]
    if not negatives and not none_handles:
        L.append("None recorded.\n")
    for e in none_handles:
        # The note carries the search's limits (a name not searched, a source not covered).
        note = f" Limits: {e['note']}." if e["note"] else ""
        L.append(f"- {e['connection']} ({e['agency']}): checked, none. {e['evidence']}.{note}")
    for r in negatives:
        L.append(f"- No {r['source']} row within {meta['radius_mi']} mi. Nearest: {r['name']} ({r['id']}), "
                 f"{r['distance_mi']} mi, fetched {r.get('fetched_at', '')[:10]}.")
    L.append("")
    L.append("## Scope case (factual findings from the record, not conclusions)\n")
    for q in ("333.18(c)(2)(i): is the regulated activity merely a link in a corridor project?",
              "333.18(c)(2)(ii): do upland facilities next to the regulated activity set its location and "
              "configuration (access crossings, the building placed where the fill lands)?",
              "333.18(c)(2)(iii): what share of the site is mapped or potentially jurisdictional water? Cite the "
              "map and page.",
              "333.18(c)(2)(iv): which other federal agencies fund, license or approve part of the project?",
              "333.18(c)(4): on what scope does the application claim its benefits (jobs, tax revenue)?",
              "Is the project possible without the regulated activity? What share of its cost is federal money?"):
        L.append(f"- {q} _(to fill in)_")
    L.append("")
    L.append("## Consultations that follow from a tier (a) handle\n")
    L.append("- ESA section 7 and EFH: `bayou:la-species-cultural-review` Steps 2b and 2d, `bayou:la-fisheries`.")
    L.append("- Section 106: `bayou:la-species-cultural-review` Step 5 (5a uses this screen).")
    L.append("- Tribes: `bayou:tribal-context screen`.\n")
    L.append("## Not covered by this screen\n")
    L.append("- Parish-level federal money: `federal_projects.py in-parish \"<parish>\"` (FEMA HMA, USAspending).")
    L.append("- The directory's known gaps (WSLP levee alignment, Bonnet Carré structure, the river deepening's "
             "disposal areas): see `federal-nexus` SKILL.md.")
    L.append("- RESTORE and NRDA projects with no federal sponsor appear only with `--all`; look up a RESTORE "
             "project's bucket by hand.")
    L.append("- Federal money to the applicant: `bayou:financier-map usaspending` by recipient, entered as a "
             "handle row.\n")
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--point", nargs=2, type=float, action="append", metavar=("LAT", "LON"))
    g.add_argument("--footprint", help="GeoJSON polygon(s) of the site")
    ap.add_argument("--handles", help="CSV of federal decisions and money: " + ",".join(HANDLE_FIELDS))
    ap.add_argument("--project", default="")
    ap.add_argument("--applicant", default="")
    ap.add_argument("--radius-mi", type=float, default=3.0)
    ap.add_argument("--contact-mi", type=float, default=0.25,
                    help="a federal levee or channel this close makes a 408 or Section 10 handle 'likely'")
    ap.add_argument("--all", action="store_true", help="include CIMS rows with no federal sponsor (RESTORE, NRDA, ...)")
    ap.add_argument("--trigger", default="", help="the likely future federal decision, for a no-handle result")
    ap.add_argument("--out", default="FEDERAL-NEXUS.md")
    ap.add_argument("--today", help="YYYY-MM-DD; defaults to today")
    a = ap.parse_args(argv)
    today = fp.parse_date(a.today) if a.today else datetime.date.today()
    sources = list(fp.GEOM_SOURCES)
    try:
        handles = read_handles(a.handles) if a.handles else []
        if a.footprint:
            rings = read_footprint(a.footprint)
            rows = footprint_rows(rings, a.radius_mi, sources, a.all, today)
            where = f"the footprint `{os.path.basename(a.footprint)}`"
        else:
            rows = point_rows(a.point, a.radius_mi, sources, a.all, today)
            where = "point(s) " + "; ".join(f"{la}, {lo}" for la, lo in a.point)
    except (ValueError, OSError) as e:
        fp.log(str(e))
        return 2
    except fp.SourceError as e:
        fp.log(f"source error: {e}")
        return 5
    entries, negatives = build(rows, handles, a.contact_mi * MI)
    meta = {"project": a.project, "applicant": a.applicant, "today": today.isoformat(), "where": where,
            "radius_mi": a.radius_mi, "contact_mi": a.contact_mi, "trigger": a.trigger}
    text = render(entries, negatives, meta)
    with open(a.out, "w") as f:
        f.write(text)
    fp.log(f"wrote {a.out}: handle status {handle_status(entries)}; "
           f"{sum(e['tier'] == 'a' for e in entries)} tier (a), {sum(e['tier'] == 'b' for e in entries)} tier (b), "
           f"{sum(e['tier'] == 'c' for e in entries)} tier (c), {len(negatives)} negatives")
    return 0


if __name__ == "__main__":
    sys.exit(main())
