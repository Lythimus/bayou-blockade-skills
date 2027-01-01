#!/usr/bin/env python3
"""Corps regulatory permits from the ORM-Public API: pending applications and issued permits.

  orm_permits.py pending [--org MVN] [--grep REGEX] [--json]
  orm_permits.py issued --since YYYY-MM-DD [--until YYYY-MM-DD] [--org MVN] [--grep REGEX] [--json]

Covers standard permits and letters of permission only; nationwide and general permit
verifications are not in the database. `notice_date` is the date of the district's public notice.
The API carries neither the notice's text nor its comment deadline: those are on the district's
notice page, which needs a browser (SKILL.md, "New Orleans District public notices").

The `applicant` field names contact people as well as companies. It is returned for matching;
don't store it or repeat a private person's name from it. Standard library only.
"""
import argparse, datetime as dt, json, re, sys
import urllib.parse, urllib.request

API = "https://permits.ops.usace.army.mil/orm-public-api"
PAGE = "https://permits.ops.usace.army.mil/orm-public"
UA = {"User-Agent": "Mozilla/5.0 (bayou-usace-permits)"}
MAX = 500

PARISHES = """Acadia, Allen, Ascension, Assumption, Avoyelles, Beauregard, Bienville, Bossier, Caddo, Calcasieu,
Caldwell, Cameron, Catahoula, Claiborne, Concordia, De Soto, East Baton Rouge, East Carroll, East Feliciana,
Evangeline, Franklin, Grant, Iberia, Iberville, Jackson, Jefferson, Jefferson Davis, Lafayette, Lafourche, LaSalle,
Lincoln, Livingston, Madison, Morehouse, Natchitoches, Orleans, Ouachita, Plaquemines, Pointe Coupee, Rapides,
Red River, Richland, Sabine, St. Bernard, St. Charles, St. Helena, St. James, St. John the Baptist, St. Landry,
St. Martin, St. Mary, St. Tammany, Tangipahoa, Tensas, Terrebonne, Union, Vermilion, Vernon, Washington, Webster,
West Baton Rouge, West Carroll, West Feliciana, Winn""".replace("\n", " ").split(", ")
# How project names abbreviate a parish, beyond a missing period in "St".
ALIAS = {"East Baton Rouge": r"\bEBR\b", "West Baton Rouge": r"\bWBR\b",
         "St. John the Baptist": r"\b(?:St\.?|Saint) John\b", "Orleans": r"(?<!New )\bOrleans\b",
         "Jefferson": r"\bJefferson\b(?! Davis)", "Vermilion": r"\bVermill?ion\b"}


def parish_regex(p):
    own = re.escape(p).replace(r"\ ", r"\s+").replace(r"St\.", r"(?:St\.?|Saint)")
    pats = [ALIAS[p]] if p in ALIAS else []
    if p not in ("Orleans", "Jefferson"):
        pats.append(r"\b" + own + r"\b")
    return re.compile("|".join(pats), re.I)


REGEX = {p: parish_regex(p) for p in PARISHES}


class ShortRead(Exception):
    """The API returned fewer records than its own total."""


def parishes_in(name):
    """Parishes a project name gives. The API has no parish field; by habit the name ends in "- <parish>".

    The last segment is read first, because towns and streets earlier in the name share parish
    names (Port Allen, Allen Lane, City of Franklin).
    """
    for text in (re.split(r"\s-|-\s", name or "")[-1], name or ""):
        hits = sorted(p for p, rx in REGEX.items() if rx.search(text))
        if hits:
            return hits
    return []


def iso(s):
    """'07-DEC-2026' or '11/30/2026' as ISO; '' for the API's 'N/A'."""
    s = (s or "").strip()
    if s in ("", "N/A"):
        return ""
    for f in ("%d-%b-%Y", "%m/%d/%Y"):
        try:
            return dt.datetime.strptime(s, f).date().isoformat()
        except ValueError:
            pass
    raise ValueError("unrecognized date %r from ORM-Public" % s)


def record(feature):
    p = feature["properties"]
    lon, lat = ((feature.get("geometry") or {}).get("coordinates") or [None, None])[:2]
    name = " ".join((p.get("projectName") or "").split())
    return {"da": p.get("daNumber") or p.get("identifier"), "status": p.get("vtype"), "type": p.get("permitType"),
            "project": name, "applicant": " ".join((p.get("applicant") or "").split()), "parishes": parishes_in(name),
            "received": iso(p.get("dateReceived")), "notice_date": iso(p.get("publicNoticeDate")),
            "decided": iso(p.get("displayDate")), "action": p.get("actionTaken") or "", "lat": lat, "lon": lon}


def query(status, org, since=None, until=None):
    q = "org:%s AND vtype:%s" % (org, status)
    if since:
        q += " AND vdate:[%s TO %s]" % (since.replace("-", ""), until.replace("-", ""))
    return q


def http_get(q, start):
    url = "%s/permits/search?%s" % (API, urllib.parse.urlencode(
        {"da": "false", "max": MAX, "start": start, "q": q, "bbox": "-180,-90,180,90"}))
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=90) as r:
        return json.loads(r.read())


def search(q, get=http_get):
    out = []
    while True:
        j = get(q, len(out))
        page = j["results"]["features"]
        out += page
        if len(out) >= j["total"]:
            return [record(f) for f in out]
        if not page:
            raise ShortRead("ORM-Public reported %d records and returned %d" % (j["total"], len(out)))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("status", choices=("pending", "issued"))
    ap.add_argument("--org", default="MVN", help="district code (default MVN, New Orleans)")
    ap.add_argument("--since", help="issued only: decided on or after, YYYY-MM-DD")
    ap.add_argument("--until", help="issued only: default today")
    ap.add_argument("--grep", help="regex on the project name and applicant")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    if a.status == "issued" and not a.since:
        ap.error("issued needs --since (the whole list runs to thousands of permits)")
    since = until = None
    if a.status == "issued":
        since = dt.date.fromisoformat(a.since).isoformat()
        until = dt.date.fromisoformat(a.until).isoformat() if a.until else dt.date.today().isoformat()
    try:
        rows = search(query(a.status, a.org.upper(), since, until))
    except (OSError, ShortRead, KeyError, ValueError) as e:
        sys.exit("ORM-Public not read: %s: %s" % (type(e).__name__, e))
    total = len(rows)
    if a.grep:
        rx = re.compile(a.grep, re.I)
        rows = [r for r in rows if rx.search("%s %s" % (r["project"], r["applicant"]))]
    rows.sort(key=lambda r: r["decided"] or r["notice_date"] or r["received"], reverse=True)
    if a.json:
        print(json.dumps({"org": a.org.upper(), "status": a.status, "total": total, "page": PAGE, "permits": rows}, indent=1))
        return
    for r in rows:
        when = "decided %s" % r["decided"] if r["decided"] else "notice %s" % (r["notice_date"] or "none")
        print("%s  %s  %s  %s" % (when, r["da"], r["type"], r["project"]))
    print("-- %d of %d %s permits, %s" % (len(rows), total, a.status, a.org.upper()))


if __name__ == "__main__":
    main()
