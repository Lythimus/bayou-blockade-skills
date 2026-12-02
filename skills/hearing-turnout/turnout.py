#!/usr/bin/env python3
"""Languages spoken at home in a Louisiana parish and its tracts, for deciding which
languages a hearing notice, flyer or interpreter request should cover. Stdlib only.

Usage:
  turnout.py languages --parish "St. Charles" [--json]
  turnout.py languages --lat 29.93 --lon -90.41 [--json]
  turnout.py languages --parish Plaquemines --min-count 50 --min-share 0.02

Source: ACS 5-year table C16001, "Language Spoken at Home for the Population 5 Years
and Over" (the collapsed table; B16001's detailed languages are not published for
tracts). Without CENSUS_API_KEY it uses data.census.gov's table endpoint, through
tribal-context's acs_table.

A language is flagged when its "speak English less than 'very well'" count passes
--min-count in the parish (with a reliable estimate) or --min-share of the population 5+ in any tract whose
estimate is reliable. Those cutoffs are this plugin's planning heuristic for "consider
a translated notice or an interpreter", not a legal threshold. Exit: 0 checked, 2 the
source failed.
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "tribal-context"))
import tribal_context as tc  # noqa: E402

TABLE = "C16001"
# (label, total var, "very well" var, less-than-"very well" var), from
# api.census.gov/data/2024/acs/acs5/groups/C16001.json.
GROUPS = [
    ("Spanish", 3, 4, 5),
    ("French, Haitian, or Cajun", 6, 7, 8),
    ("German or other West Germanic", 9, 10, 11),
    ("Russian, Polish, or other Slavic", 12, 13, 14),
    ("Other Indo-European", 15, 16, 17),
    ("Korean", 18, 19, 20),
    ("Chinese (incl. Mandarin, Cantonese)", 21, 22, 23),
    ("Vietnamese", 24, 25, 26),
    ("Tagalog (incl. Filipino)", 27, 28, 29),
    ("Other Asian and Pacific Island", 30, 31, 32),
    ("Arabic", 33, 34, 35),
    ("Other and unspecified", 36, 37, 38),
]

LIMITS = [
    "C16001 groups French, Haitian Creole and Cajun French in one line, so Haitian Creole "
    "speakers can't be separated from Louisiana French speakers.",
    "Most Louisiana French speakers also report speaking English 'very well', so their "
    "less-than-'very well' count is small even where French is common.",
    "'Other Asian and Pacific Island' hides Khmer, Lao, Thai and others. Ask local churches, "
    "temples and schools which languages they use.",
    "Tract estimates carry large margins of error; a flag on one tract is a reason to ask, "
    "not a count to quote.",
    "The table counts people 5 and older by language at home. It says nothing about reading "
    "ability in that language; a spoken announcement may reach people a printed one won't.",
]


def v(n, suffix="E"):
    return f"{TABLE}_{n:03d}{suffix}"


def parse_row(rec):
    """One geography's C16001 row as total, English-only and per-language counts."""
    def cell(n):
        return tc._row(rec, f"{TABLE}_{n:03d}")
    langs = []
    for label, tot, _vw, lep in GROUPS:
        langs.append({"language": label, "speakers": cell(tot), "less_than_very_well": cell(lep)})
    return {"geoid": rec.get("GEO_ID", "").split("US", 1)[-1], "name": rec.get("NAME"),
            "pop_5plus": cell(1), "english_only": cell(2), "languages": langs}


def norm_parish(s):
    s = re.sub(r"(?i)\bparish\b|,\s*louisiana$", "", s or "").strip().lower()
    return re.sub(r"\bsaint\b", "st.", s).replace("st ", "st. ").replace("..", ".")


def pick_parish(rows, name=None, fips=None):
    for r in rows:
        if fips and r["geoid"] == fips:
            return r
        if name and norm_parish(r["name"].split(",")[0]) == norm_parish(name):
            return r
    return None


def flag(parish, tracts, min_count, min_share):
    """Languages that pass either cutoff, with the tracts that pass the share cutoff."""
    out = []
    for i, (label, *_rest) in enumerate(GROUPS):
        p = parish["languages"][i]["less_than_very_well"]
        hits = []
        for t in tracts:
            lep = t["languages"][i]["less_than_very_well"]
            pop = t["pop_5plus"]["estimate"]
            if lep["unreliable"] or not lep["estimate"] or not pop:
                continue
            share = lep["estimate"] / pop
            if share >= min_share:
                hits.append({"tract": t["geoid"], "name": t["name"], "lep": lep["estimate"],
                             "moe": lep["moe"], "share": round(share, 4)})
        parish_hit = not p["unreliable"] and (p["estimate"] or 0) >= min_count
        if parish_hit or hits:
            hits.sort(key=lambda h: -h["share"])
            out.append({"language": label, "parish_lep": p["estimate"], "parish_moe": p["moe"],
                        "parish_hit": parish_hit, "tracts": hits})
    out.sort(key=lambda f: -(f["parish_lep"] or 0))
    return out


def languages(a, fetch=tc.acs_table):
    key = tc.credential("CENSUS_API_KEY")
    point_tract = None
    fips = None
    if a.lat is not None:
        loc = tc.parish_lookup(a.lat, a.lon)
        fips, point_tract = loc["fips"], loc["tract"]
    parishes = [parse_row(r) for r in fetch(TABLE, "0400000US22$0500000", key=key)]
    parish = pick_parish(parishes, name=a.parish, fips=fips)
    if not parish:
        raise tc.SourceError(f"no Louisiana parish matched {a.parish or fips!r}")
    tracts = [parse_row(r) for r in fetch(TABLE, f"0500000US{parish['geoid']}$1400000", key=key)]
    flags = flag(parish, tracts, a.min_count, a.min_share)
    return {"vintage": f"ACS {tc.ACS_YEAR - 4}-{tc.ACS_YEAR} 5-year, table {TABLE}",
            "parish": parish, "tract_count": len(tracts), "point_tract": point_tract,
            "point": next((t for t in tracts if t["geoid"] == point_tract), None),
            "heuristic": {"min_count": a.min_count, "min_share": a.min_share},
            "flags": flags, "limits": LIMITS}


def _n(x):
    return "n/a" if x is None else f"{x:,}"


def print_report(r):
    p = r["parish"]
    print(f"{p['name']}: {r['vintage']}; {r['tract_count']} tracts")
    print(f"  Population 5+: {_n(p['pop_5plus']['estimate'])}; English only: "
          f"{_n(p['english_only']['estimate'])}")
    print("  Language at home (speakers / speak English less than 'very well', ± MOE):")
    for lang in sorted(p["languages"], key=lambda x: -(x["speakers"]["estimate"] or 0)):
        s, l = lang["speakers"], lang["less_than_very_well"]
        if not s["estimate"]:
            continue
        mark = "  (unreliable)" if l["unreliable"] else ""
        print(f"    {lang['language']}: {_n(s['estimate'])} / {_n(l['estimate'])} ± {_n(l['moe'])}{mark}")
    if r["point"]:
        print(f"  Point's tract {r['point_tract']}: population 5+ {_n(r['point']['pop_5plus']['estimate'])}")
        for lang in r["point"]["languages"]:
            l = lang["less_than_very_well"]
            if l["estimate"]:
                mark = "  (unreliable)" if l["unreliable"] else ""
                print(f"    {lang['language']}: {_n(l['estimate'])} ± {_n(l['moe'])} less than 'very well'{mark}")
    h = r["heuristic"]
    print(f"\nFlagged (plugin heuristic: parish count >= {h['min_count']} or tract share >= "
          f"{h['min_share']:.0%} with a reliable estimate; not a legal threshold):")
    if not r["flags"]:
        print("  none")
    for f in r["flags"]:
        why = "parish count" if f["parish_hit"] else "tract share only"
        print(f"  {f['language']}: parish {_n(f['parish_lep'])} ± {_n(f['parish_moe'])} ({why})")
        for t in f["tracts"][:5]:
            print(f"    tract {t['tract']}: {t['lep']} ± {_n(t['moe'])}, {t['share']:.1%}")
    print("\nLimits:")
    for x in r["limits"]:
        print(f"  - {x}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    lg = sub.add_parser("languages", help="language spoken at home, parish and tracts")
    where = lg.add_mutually_exclusive_group(required=True)
    where.add_argument("--parish", help="parish name, e.g. 'St. Charles'")
    where.add_argument("--lat", type=float)
    lg.add_argument("--lon", type=float)
    lg.add_argument("--min-count", type=int, default=100)
    lg.add_argument("--min-share", type=float, default=0.03)
    lg.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.lat is not None and a.lon is None:
        ap.error("--lat needs --lon")
    try:
        r = languages(a)
    except tc.SourceError as e:
        print(f"source_failed: {e}", file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps(r, indent=2))
    else:
        print_report(r)
    return 0


if __name__ == "__main__":
    sys.exit(main())
