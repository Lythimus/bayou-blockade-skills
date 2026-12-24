#!/usr/bin/env python3
"""Find the local organizations a campaign hasn't asked yet: bayou:unlikely-allies.

Reads the IRS Exempt Organizations Business Master File extract for the state (eo_la.csv, saved by
the user) and any list the campaign keeps of groups the IRS file leaves out (most congregations,
businesses, informal clubs). No network. Stdlib only.
Commands:
  find   <eo_xx.csv> --zips 70057,70079 [--extra extra.csv] [--types church,outdoors,...] [--csv out.csv]
  types  the ally types, how each is recognized, the suggested ask and the frame

Output keeps the organization's name, city and ZIP, never its street address: the address on file is
often a volunteer's home.
"""
import argparse
import csv
import re
import sys
from collections import defaultdict

sys.dont_write_bytecode = True  # the plugin folder may be a read-only snapshot

# type: (label, NTEE prefixes, IRS subsections, name words, ask, message-frame audience)
TYPES = {
    "church": ("Congregations and faith groups", ("X",), (), r"church|baptist|methodist|catholic|ministr|temple|mosque|masjid|synagogue|congregation|fellowship|tabernacle|apostolic|pentecostal|holiness|episcopal|lutheran|presbyterian|ame zion|baptist association|knights of columbus",
               "Host a listening session or a speaker; a statement on care for neighbors and creation; members at the hearing", "Churchgoer"),
    "outdoors": ("Hunting, fishing and conservation", ("N61", "D3", "C0", "C2", "C3", "C6"), (), r"\brod\b|\bgun\b|hunt|fish|sportsm|\bducks?\b|outdoor|ducks unlimited|coastal conservation|wildlife|rodeo|boat|anglers|trappers|bass club|marsh",
                 "A letter on water, access or habitat; members who hunt or fish the area as speakers", "Hunter, Fisherman, Agricultural Worker"),
    "farm": ("Farm and agriculture", ("K2",), (5,), r"farm bureau|cattlemen|cane grower|sugar|4-h|\bffa\b|farmers|agricultur|soybean|rice grower|crawfish",
             "Concerns about water, drainage, land and power costs on the record", "Hunter, Fisherman, Agricultural Worker"),
    "homeowners": ("Homeowners and civic associations", ("S2",), (), r"homeowner|property owner|civic assoc|neighborhood|subdivision|estates assoc",
                   "A board resolution; a meeting presentation; turnout from the nearest streets", "Home Owner, Renter"),
    "business": ("Chambers, business and service clubs", ("S4", "S8"), (6,), r"chamber of commerce|business assoc|merchants|rotary|lions club|kiwanis|jaycees|small business",
                 "Questions on power bills, water and the tax exemption; a member who runs a local business as a speaker", "Fiscal Conservative, Small Business Owner"),
    "veterans": ("Veterans", ("W3",), (19,), r"veteran|american legion|\bvfw\b|amvets|vietnam vets|disabled american",
                 "A statement on local control and honest dealing; a respected local messenger", "Patriot, Community Leader"),
    "responders": ("Volunteer fire and first responders", ("M2",), (), r"volunteer fire|fire company|fire department|rescue squad|emergency",
                   "Questions about emergency plans, water supply for firefighting, and hazards at the site", "Parent, Grandparent, Senior Citizen"),
    "schools": ("Parents, schools and youth", ("B94", "B11", "B12", "O", "N6"), (), r"\bpta\b|\bpto\b|parent|booster|school foundation|scout|youth|softball|baseball|fastpitch|little league|\bathletic",
                "Questions about distance to schools and bus routes; parents at the hearing (sports leagues: check that the league is a youth one)", "Parent, Grandparent, Senior Citizen"),
    "heritage": ("Heritage, garden and historical", ("A8", "A5", "C4"), (), r"historical|heritage|preservation|garden club|museum|cemetery|descendants|genealog",
                 "History of the land and who is buried there (bayou:unmarked-burial-screen); a statement on what would be lost", "Patriot, Community Leader"),
}
ORDER = list(TYPES)


def classify(name, ntee, subsection):
    """The first matching type: a name word wins over a code, since NTEE codes are often missing or coarse."""
    n = (name or "").lower()
    for t in ORDER:
        if re.search(TYPES[t][3], n):
            return t
    code = (ntee or "").upper()
    for t in ORDER:
        if code and any(code.startswith(p) for p in TYPES[t][1]):
            return t
    for t in ORDER:
        if subsection in TYPES[t][2]:
            return t
    return None


def sub_int(s):
    try:
        return int(str(s).strip())
    except ValueError:
        return None


def bmf_rows(path, zips):
    with open(path, newline="", encoding="utf-8-sig", errors="replace") as f:
        r = csv.DictReader(f)
        missing = {"EIN", "NAME", "CITY", "ZIP", "SUBSECTION", "NTEE_CD"} - set(r.fieldnames or [])
        if missing:
            raise ValueError(f"not an EO BMF extract; missing columns {sorted(missing)}")
        for row in r:
            z = (row.get("ZIP") or "")[:5]
            if z in zips:
                yield {"name": row["NAME"].strip(), "city": row["CITY"].strip().title(), "zip": z,
                       "ntee": (row.get("NTEE_CD") or "").strip(), "subsection": sub_int(row.get("SUBSECTION")),
                       "revenue": row.get("REVENUE_AMT", "").strip(), "ein": row["EIN"].strip(),
                       "source": "IRS EO BMF"}


def extra_rows(path, zips):
    with open(path, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            z = (row.get("zip") or "")[:5]
            if not zips or z in zips:
                yield {"name": row.get("name", "").strip(), "city": row.get("city", "").strip(), "zip": z,
                       "ntee": "", "subsection": None, "revenue": "", "ein": "",
                       "source": row.get("source", "campaign list").strip(), "type": row.get("type", "").strip()}


def find(bmf, zips, extra=None, types=None):
    groups = defaultdict(list)
    rows = list(bmf_rows(bmf, zips)) + (list(extra_rows(extra, zips)) if extra else [])
    seen = set()
    for r in rows:
        k = re.sub(r"[^a-z0-9]", "", r["name"].lower())
        if k in seen:
            continue
        seen.add(k)
        t = r.get("type") or classify(r["name"], r["ntee"], r["subsection"])
        if t and t not in TYPES:
            raise ValueError(f"unknown type {t!r} for {r['name']}; use one of {', '.join(ORDER)}")
        if t and (not types or t in types):
            groups[t].append(r)
    return groups


def cmd_find(a):
    zips = {z.strip()[:5] for z in a.zips.split(",") if z.strip()}
    types = {t.strip() for t in a.types.split(",")} if a.types else None
    if types and types - set(TYPES):
        raise ValueError(f"unknown types {sorted(types - set(TYPES))}")
    groups = find(a.bmf, zips, a.extra, types)
    total = sum(len(v) for v in groups.values())
    print(f"# Possible allies in ZIP {', '.join(sorted(zips))}: {total} organizations\n")
    print("The IRS file leaves out most congregations (they aren't required to apply) and every business and "
          "informal club: add those to --extra. A listing is not a contact: reach each group through its "
          "public channel or someone who belongs to it.\n")
    out = []
    for t in ORDER:
        if not groups.get(t):
            continue
        label, _, _, _, ask, audience = TYPES[t]
        print(f"## {label} ({len(groups[t])})\n\nAsk: {ask}. Frame: {audience} (bayou:message-frame).\n")
        print("| Organization | City | ZIP | NTEE | Revenue | Source |")
        print("|---|---|---|---|---|---|")
        for r in sorted(groups[t], key=lambda r: r["name"]):
            rev = f"${int(r['revenue']):,}" if r["revenue"].isdigit() else ""
            print(f"| {r['name']} | {r['city']} | {r['zip']} | {r['ntee']} | {rev} | {r['source']} |")
            out.append({"type": t, "name": r["name"], "city": r["city"], "zip": r["zip"], "ntee": r["ntee"],
                        "ein": r["ein"], "ask": ask, "frame": audience, "source": r["source"],
                        "status": "", "contact_via": "", "notes": ""})
        print()
    if a.csv:
        with open(a.csv, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(out[0]) if out else ["type", "name"])
            w.writeheader()
            w.writerows(out)
        print(f"wrote {len(out)} rows to {a.csv} (a tracking sheet: status, contact_via, notes)", file=sys.stderr)
    return 0


def cmd_types(a):
    print("| Type | Label | Recognized by | Ask | Frame |")
    print("|---|---|---|---|---|")
    for t in ORDER:
        label, ntee, subs, words, ask, aud = TYPES[t]
        how = f"NTEE {', '.join(ntee)}" + (f"; subsection {', '.join(map(str, subs))}" if subs else "") + "; name words"
        print(f"| {t} | {label} | {how} | {ask} | {aud} |")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("find", help="organizations near the site, by ally type")
    f.add_argument("bmf", help="the IRS EO BMF extract for the state, e.g. eo_la.csv")
    f.add_argument("--zips", required=True, help="comma-separated ZIP codes around the site")
    f.add_argument("--extra", help="name,type,city,zip,source for groups the IRS file leaves out")
    f.add_argument("--types", help="only these types, comma-separated")
    f.add_argument("--csv", help="write a tracking sheet")
    sub.add_parser("types", help="the ally types and their asks")
    a = ap.parse_args(argv)
    try:
        return {"find": cmd_find, "types": cmd_types}[a.cmd](a)
    except (ValueError, OSError) as err:
        print(f"error: {err}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
