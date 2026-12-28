"""Rank intervals for CDC/ATSDR SVI 2022 and EJI 2024 tract percentiles, used by
svi.py --intervals and eji.py --intervals.

Both indexes rank tracts on American Community Survey 2018-2022 estimates that carry 90%
margins of error. For each tract this redraws every surveyed indicator from a normal
distribution (standard error = margin / 1.645, limited to 0-100%), converts each draw to a
rank the way CDC does, and takes the 5th to 95th percentile of the resulting index ranks.

ACS gives an estimate of zero a margin too, and CDC's ranks jump at zero (0% in group quarters
ranks 0, 0.1% ranks 0.37), so the draws are run twice, with zeros held and with zeros varied.
The reported interval spans both. Tested on all U.S. tracts with a simulated survey
(2026-12-26), 90% intervals from either run alone held the true overall SVI rank 84-87% of the
time, missing on opposite sides; the span held it about 95% of the time.

The tract is moved against the published national distribution, which is held still. The
distribution arrives as grouped queries (one row per distinct rank), so no national file is
downloaded.

EJI publishes no margins. Twelve of its fourteen social indicators are the same ACS figures
SVI publishes with margins; below-200%-poverty and renter margins come from ACS tables S1701
and DP04. The environmental, health and climate modules are modeled or measured rather than
surveyed this way, and stay at their published ranks.

Stdlib only.
"""
import json
import os
import random
import sys
import urllib.parse
import urllib.request
from bisect import bisect_left
from concurrent.futures import ThreadPoolExecutor

import arcgis_area as A

# bayou_creds is absent from a claude.ai package, which carries only this folder.
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "scripts"))
try:
    import bayou_creds
except ImportError:
    bayou_creds = None

SVI = ("https://services3.arcgis.com/ZvidGQkLaDJxRSJ2/arcgis/rest/services/"
       "CDC_ATSDR_Social_Vulnerability_Index_2022_USA/FeatureServer/2")
EJI = "https://onemap.cdc.gov/onemapservices/rest/services/EJI/EJI_2024_Data_Service/MapServer/0"
DATA_CENSUS = "https://data.census.gov/api/access/data/table"
CENSUS_API = "https://api.census.gov/data/2022/acs/acs5"

SVI_THEMES = {
    "THEME1": ("POV150", "UNEMP", "HBURD", "NOHSDP", "UNINSUR"),
    "THEME2": ("AGE65", "AGE17", "DISABL", "SNGPNT", "LIMENG"),
    "THEME3": ("MINRTY",),
    "THEME4": ("MUNIT", "MOBILE", "CROWD", "NOVEH", "GROUPQ"),
}
EJI_DOMAINS = {
    "SVM_DOM1": ("MINRTY",),
    "SVM_DOM2": ("POV200", "NOHSDP", "UNEMP", "RENTER", "HOUBDN", "UNINSUR", "NOINT"),
    "SVM_DOM3": ("AGE65", "AGE17", "DISABL", "LIMENG"),
    "SVM_DOM4": ("MOBILE", "GROUPQ"),
}
# EJI adds module ranks, not scores, to build its composites.
EJI_COMPOSITES = {"SER": ("EBM",), "EJI": ("EBM", "HVM"), "EJI_CBM": ("EBM", "HVM", "CBM")}
FROM_SVI = {"HOUBDN": "HBURD"}
FROM_ACS = ("POV200", "RENTER")

DRAWS, SEED, MAX_TRACTS = 5000, 2022, 250
Z90 = 1.645
# Largest gap, in rank units, allowed between CDC's published rank and the one rebuilt here
# from unchanged estimates. Beyond it the ranking rule is not the one CDC used.
TOLERANCE = 0.0006


class Steps:
    """A published value-to-rank relation. Between two published values the rank is that of
    the next value up, because CDC's rank is the share of tracts strictly below."""

    def __init__(self, pairs):
        pairs = sorted(pairs, key=lambda p: (p[1], p[0]))
        self.ranks = [r for r, _ in pairs]
        self.tops = [top for _, top in pairs]

    def __call__(self, value):
        i = bisect_left(self.tops, value)
        return self.ranks[i] if i < len(self.ranks) else 1.0


def steps(layer, rank_field, value_field):
    """Paged by rank value: the EJI service answers grouped queries but refuses resultOffset on them."""
    pairs, last = [], None
    while True:
        body = A._request(f"{layer}/query", {
            "where": f"{rank_field}>=0" if last is None else f"{rank_field}>{last}",
            "groupByFieldsForStatistics": rank_field, "orderByFields": rank_field, "f": "json",
            "outStatistics": json.dumps([{"statisticType": "max", "onStatisticField": value_field,
                                          "outStatisticFieldName": "HIGHEST"}])}, post=True)
        if "error" in body or "features" not in body:
            raise A.SourceError(f"{layer}: {body.get('error', 'no features key in response')}")
        page = [(f["attributes"][rank_field], f["attributes"]["HIGHEST"]) for f in body["features"]]
        pairs += page
        if not body.get("exceededTransferLimit") or not page:
            break
        last = page[-1][0]
    if not pairs:
        raise A.SourceError(f"{layer}: no published distribution for {rank_field}")
    return Steps(pairs)


def distributions(layer, pairs):
    """{rank field: Steps}, four requests at a time."""
    with ThreadPoolExecutor(4) as pool:
        return dict(zip((r for r, _ in pairs), pool.map(lambda p: steps(layer, *p), pairs)))


def rows_by_id(layer, id_field, ids, fields):
    out = {}
    for i in range(0, len(ids), 100):
        where = f"{id_field} IN ({','.join(repr(str(g)) for g in ids[i:i + 100])})"
        for r in A.query(layer, {"where": where, "outFields": ",".join((id_field,) + tuple(fields))}):
            out[r["attributes"][id_field]] = A.clean(r["attributes"])
    return out


def redraw(indicators, rng, vary_zeros):
    """One simulated value per indicator: {name: (estimate, margin or None, decimals)}."""
    out = {}
    for name, (est, moe, places) in indicators.items():
        if not moe or (est == 0 and not vary_zeros):
            out[name] = est
        else:
            out[name] = round(min(100.0, max(0.0, rng.gauss(est, moe / Z90))), places)
    return out


def summarize(published, *runs):
    """The span of each run's 5th-95th percentile, and the smaller share of draws at or above a cut."""
    runs = [sorted(r) for r in runs]
    return {"published": published,
            "low": min(r[int(0.05 * len(r))] for r in runs),
            "high": max(r[min(len(r) - 1, int(0.95 * len(r)))] for r in runs),
            "share_ge_75": round(min(sum(v >= 0.75 for v in r) / len(r) for r in runs), 3),
            "share_ge_90": round(min(sum(v >= 0.90 for v in r) / len(r) for r in runs), 3)}


def intervals(geoid, indicators, score, published, draws=DRAWS, seed=SEED):
    """{rank field: summary} for one tract. score maps {indicator: value} to {rank field: rank}.
    A rank that cannot be rebuilt from CDC's own estimates gets no interval."""
    base = score({k: v[0] for k, v in indicators.items()})
    usable = [k for k in base if published.get(k) is not None and abs(base[k] - published[k]) <= TOLERANCE]
    out = {k: {"published": published.get(k), "low": None, "high": None,
               "error": f"published rank not reproduced (rebuilt {base[k]:.4f})"}
           for k in base if k not in usable}
    runs = []
    for vary_zeros in (False, True):
        # Seeding by tract keeps a tract's interval the same whichever area query returned it.
        rng = random.Random(f"{seed}:{geoid}")
        runs.append([score(redraw(indicators, rng, vary_zeros)) for _ in range(draws)])
    for k in usable:
        out[k] = summarize(published[k], *([d[k] for d in run] for run in runs))
    return out


METHOD = ("90% interval from ACS 2018-2022 margins of error: each surveyed indicator redrawn within its margin, "
          "ranked against the published national distribution. Not published by CDC.")


def text(s):
    """One rank's interval as a phrase for the text reports."""
    if s is None:
        return ""
    if s.get("low") is None:
        return f"  [no interval: {s['error']}]"
    out = f"  [{s['low']:.2f} to {s['high']:.2f}]"
    if s["published"] >= 0.75:
        out += f" at or above 0.75 in {s['share_ge_75']:.0%} of draws"
    return out


def flat(result):
    """Interval columns for CSV and GeoJSON rows."""
    out = {}
    for k, s in result["ranks"].items():
        out.update({f"{k}_LO": s["low"], f"{k}_HI": s["high"], f"{k}_GE75": s.get("share_ge_75")})
    return out


def notes(result):
    """Lines a reader needs beside one tract's intervals."""
    out = []
    if result.get("error"):
        out.append(f"No intervals: {result['error']}")
    if result.get("held_fixed"):
        out.append("No margin found, held at the estimate (intervals too narrow): " + ", ".join(result["held_fixed"]))
    if result.get("acs_error"):
        out.append(f"ACS margins NOT CHECKED ({result['acs_error']})")
    return out


def _check_size(ids):
    if len(ids) > MAX_TRACTS:
        raise SystemExit(f"--intervals handles up to {MAX_TRACTS} tracts at a time, got {len(ids)}; "
                         "narrow the area (a parish, zip or radius)")


def svi_intervals(fips, draws=DRAWS, seed=SEED):
    """{FIPS: {"ranks": {...}, "held_fixed": [...]}} for SVI's four themes and overall rank."""
    _check_size(fips)
    names = [n for group in SVI_THEMES.values() for n in group]
    ranks = [f"RPL_{t}" for t in SVI_THEMES] + ["RPL_THEMES"]
    tracts = rows_by_id(SVI, "FIPS", fips, [f"{p}_{n}" for n in names for p in ("EP", "MP")] + ranks)
    total = distributions(SVI, [(f"EPL_{n}", f"EP_{n}") for n in names]
                          + [(r, r.replace("RPL", "SPL")) for r in ranks])
    item = {n: total[f"EPL_{n}"] for n in names}

    def score(v):
        sums = {t: round(sum(item[n](v[n]) for n in group), 4) for t, group in SVI_THEMES.items()}
        out = {f"RPL_{t}": total[f"RPL_{t}"](s) for t, s in sums.items()}
        out["RPL_THEMES"] = total["RPL_THEMES"](round(sum(sums.values()), 4))
        return out

    result = {}
    for g in fips:
        a = tracts.get(g)
        if a is None or any(a[f"EP_{n}"] is None for n in names):
            result[g] = {"ranks": {}, "held_fixed": [], "error": "no complete SVI estimates for this tract"}
            continue
        ind = {n: (a[f"EP_{n}"], a[f"MP_{n}"], 1) for n in names}
        result[g] = {"ranks": intervals(g, ind, score, a, draws, seed),
                     "held_fixed": [n for n in names if a[f"MP_{n}"] is None]}
    return result


def _get_json(url, params):
    req = urllib.request.Request(f"{url}?{urllib.parse.urlencode(params)}", headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            return json.load(r)
    except (OSError, ValueError) as e:
        # The URL is left out because api.census.gov carries the key in its query string.
        raise A.SourceError(f"{url}: {type(e).__name__}") from None


def acs_county(table, county, columns):
    """{tract GEOID: {column: number}} from one ACS 2018-2022 table for every tract in a county."""
    key = bayou_creds.get("CENSUS_API_KEY") if bayou_creds else None
    if key:
        kind = "profile" if table.startswith("DP") else "subject"
        rows = _get_json(f"{CENSUS_API}/{kind}", {"get": ",".join(("GEO_ID",) + columns), "for": "tract:*",
                                                  "in": f"state:{county[:2]} county:{county[2:]}", "key": key})
    else:
        program = "ACSDP5Y2022" if table.startswith("DP") else "ACSST5Y2022"
        body = _get_json(DATA_CENSUS, {"id": f"{program}.{table}", "g": f"050XX00US{county}$1400000"})
        rows = (body.get("response") or {}).get("data") or []
    if not rows or "GEO_ID" not in rows[0]:
        raise A.SourceError(f"ACS {table}: no rows for county {county}")
    head, out = rows[0], {}
    for r in rows[1:]:
        rec = dict(zip(head, r))
        vals = {}
        for c in columns:
            try:
                vals[c] = float(rec.get(c))
            except (TypeError, ValueError):
                vals[c] = None
        out[rec["GEO_ID"].split("US")[-1]] = vals
    return out


def share_moe(part, part_moe, whole, whole_moe):
    """Percent and its margin from two counts, by the Census Bureau's formula for a proportion
    (the ratio formula where the proportion one would need the root of a negative number)."""
    p = part / whole
    inside = part_moe ** 2 - (p * whole_moe) ** 2
    if inside < 0:
        inside = part_moe ** 2 + (p * whole_moe) ** 2
    return 100 * p, 100 * inside ** 0.5 / whole


def acs_margins(geoids):
    """{GEOID: {"POV200": (percent, margin), "RENTER": (percent, margin)}}."""
    out = {g: {} for g in geoids}
    for county in sorted({g[:5] for g in geoids}):
        pov = acs_county("S1701", county, ("S1701_C01_001E", "S1701_C01_001M", "S1701_C01_042E", "S1701_C01_042M"))
        rent = acs_county("DP04", county, ("DP04_0047PE", "DP04_0047PM"))
        for g in (g for g in geoids if g[:5] == county):
            p = pov.get(g, {})
            # Census codes a margin it could not compute as a large negative number.
            if p.get("S1701_C01_001E") and all(v is not None and v >= 0 for v in p.values()):
                out[g]["POV200"] = share_moe(p["S1701_C01_042E"], p["S1701_C01_042M"],
                                             p["S1701_C01_001E"], p["S1701_C01_001M"])
            r = rent.get(g, {})
            if r and all(v is not None and v >= 0 for v in r.values()):
                out[g]["RENTER"] = (r["DP04_0047PE"], r["DP04_0047PM"])
    return out


def eji_intervals(geoids, draws=DRAWS, seed=SEED):
    """{GEOID: {"ranks": {...}, "held_fixed": [...]}} for EJI's social domains, the Social
    Vulnerability Module and the composites that contain it."""
    _check_size(geoids)
    names = [n for group in EJI_DOMAINS.values() for n in group]
    ranks = [f"RPL_{d}" for d in EJI_DOMAINS] + ["RPL_SVM"] + [f"RPL_{c}" for c in EJI_COMPOSITES]
    tracts = rows_by_id(EJI, "GEOID", geoids,
                        [f"E_{n}" for n in names] + ranks + ["RPL_EBM", "RPL_HVM", "RPL_CBM"])
    shared = [FROM_SVI.get(n, n) for n in names if n not in FROM_ACS]
    svi = rows_by_id(SVI, "FIPS", geoids, [f"{p}_{n}" for n in shared for p in ("EP", "MP")])
    try:
        acs, acs_error = acs_margins(geoids), None
    except A.SourceError as e:
        acs, acs_error = {}, str(e)
    total = distributions(EJI, [(f"EPL_{n}", f"E_{n}") for n in names]
                          + [(r, r.replace("RPL", "SPL")) for r in ranks])
    item = {n: total[f"EPL_{n}"] for n in names}

    def margin(g, name, est):
        if name in FROM_ACS:
            found, moe = acs.get(g, {}).get(name, (None, None))
        else:
            s, src = svi.get(g, {}), FROM_SVI.get(name, name)
            found, moe = s.get(f"EP_{src}"), s.get(f"MP_{src}")
        # A margin belongs to an estimate; one from a different estimate is not used.
        return moe if found is not None and abs(found - est) <= 0.11 else None

    result = {}
    for g in geoids:
        a = tracts.get(g)
        needed = [f"E_{n}" for n in names] + ["RPL_EBM", "RPL_HVM", "RPL_CBM"]
        if a is None or any(a[f] is None for f in needed):
            result[g] = {"ranks": {}, "held_fixed": [], "error": "no complete EJI estimates for this tract"}
            continue

        def score(v, a=a):
            sums = {d: round(sum(item[n](v[n]) for n in group), 4) for d, group in EJI_DOMAINS.items()}
            out = {f"RPL_{d}": total[f"RPL_{d}"](s) for d, s in sums.items()}
            svm = out["RPL_SVM"] = total["RPL_SVM"](round(sum(sums.values()), 4))
            for c, others in EJI_COMPOSITES.items():
                out[f"RPL_{c}"] = total[f"RPL_{c}"](round(svm + sum(a[f"RPL_{m}"] for m in others), 4))
            return out

        ind = {n: (a[f"E_{n}"], margin(g, n, a[f"E_{n}"]), 4 if n == "POV200" else 1) for n in names}
        result[g] = {"ranks": intervals(g, ind, score, a, draws, seed),
                     "held_fixed": [n for n in names if ind[n][1] is None]}
        if acs_error:
            result[g]["acs_error"] = acs_error
    return result
