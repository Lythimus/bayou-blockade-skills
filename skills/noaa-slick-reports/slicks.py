#!/usr/bin/env python3
"""NOAA Marine Pollution Surveillance Reports: possible oil slicks that NOAA analysts marked in satellite images of
the Gulf, March 2018 to date. No key, standard library only.

  slicks.py search --near LAT LON --radius-km N [--start YYYY-MM-DD] [--end YYYY-MM-DD] [--csv FILE]
  slicks.py search --block "ship shoal 331" | "MC20" | "main pass"      (lease block, or a whole lease area)
  slicks.py search --start YYYY-MM-DD [--end YYYY-MM-DD]
  slicks.py report 20260108_2358_RADARSAT2
  slicks.py health

--json and --refresh work with every command. Dates are the image's, in UTC.
Source: one list a year and one small text file a report, https://www.ospo.noaa.gov/products/ocean/marinepollution/
Cache: ~/.cache/bayou/noaa-slick-reports/ (lists: a day for this year and last, 30 days for older; reports: kept).
Exit codes: 2 bad arguments, 3 nothing found, 5 source down or its layout changed.
"""
import argparse
import collections
import csv
import datetime
import html
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

CACHE = os.path.expanduser("~/.cache/bayou/noaa-slick-reports")
SITE = "https://www.ospo.noaa.gov"
DATA = "/data/ocean/marinepollution/"
HOME = SITE + "/products/ocean/marinepollution/"
UA = "Mozilla/5.0 (bayou-noaa-slick-reports)"
FIRST_YEAR = 2018
DAY = 86400
# The written position can be the suspected source and the map point the slick's centre; they were up to 64 km apart
# in 2018-2026, so reports this far outside the circle are still read.
MARGIN_KM = 70
SPOT_KM = 5
NOTE = ("Every report is a POSSIBLE slick that an analyst saw in an image, unconfirmed as oil. NOAA sends its reports "
        "to the National Response Center, so an NRC report of the same slick is not a second source. One slick can "
        "have several reports.")
NONE_NOTE = ("No report is not evidence of clean water: NOAA's analysts do not look at every place every day, and "
             "wind, cloud and small size hide slicks. The reports cover the Gulf and its bays; none in Louisiana is north of "
             "29.85 N (2018-2026), so this source says nothing about river "
             "plants.")
AREAS = {"AC": "ALAMINOS CANYON", "AT": "ATWATER VALLEY", "BM": "BAY MARCHAND", "BS": "BRETON SOUND",
         "CS": "CHANDELEUR SOUND", "EB": "EAST BREAKS", "EC": "EAST CAMERON", "EI": "EUGENE ISLAND", "EW": "EWING BANK",
         "GA": "GALVESTON", "GB": "GARDEN BANKS", "GC": "GREEN CANYON", "GI": "GRAND ISLE", "HI": "HIGH ISLAND",
         "KC": "KEATHLEY CANYON", "PL": "SOUTH PELTO", "WR": "WALKER RIDGE",
         "MC": "MISSISSIPPI CANYON", "MO": "MOBILE", "MP": "MAIN PASS", "SM": "SOUTH MARSH", "SP": "SOUTH PASS",
         "SS": "SHIP SHOAL", "ST": "SOUTH TIMBALIER", "VK": "VIOSCA KNOLL", "VR": "VERMILION", "WC": "WEST CAMERON",
         "WD": "WEST DELTA"}
SOURCE_RE = re.compile(r"TAYLOR|\bSEEP|EMANAT|ORIGINAT|POINT SOURCE|REPEAT LEAK|LEAK SOURCE|ASSOCIATED WITH|"
                       r"RELATED TO|\bNRC\b|PLATFORM|PIPELINE|WRECK|WELL ?HEAD|OIL WELL", re.I)


class SourceDown(Exception):
    pass


def die(msg, code=2):
    print(msg, file=sys.stderr)
    sys.exit(code)


def note(msg):
    print(msg, file=sys.stderr)


# ---------------------------------------------------------------- fetching

def get(url):
    """Bytes, or None on a 404."""
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            err = "HTTP %s" % e.code
            if e.code not in (429, 500, 502, 503, 504):
                break
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            err = str(e)
        if attempt < 3:
            time.sleep(1 + 2 * attempt)
    raise SourceDown("%s: %s" % (url, err))


def cached(name, url, ttl, refresh=False):
    """Bytes from the cache while younger than ttl seconds (None: any age), else from the site."""
    path = os.path.join(CACHE, name)
    have = os.path.exists(path)
    if have and not refresh and (ttl is None or time.time() - os.path.getmtime(path) < ttl):
        with open(path, "rb") as fh:
            return fh.read()
    try:
        body = get(url)
    except SourceDown as e:
        if not have:
            raise
        note("note: %s; using the cached copy of %s" % (e, time.strftime("%Y-%m-%d",
                                                                         time.localtime(os.path.getmtime(path)))))
        with open(path, "rb") as fh:
            return fh.read()
    if body is None:
        return None
    os.makedirs(os.path.dirname(path), exist_ok=True)
    part = "%s.%d.part" % (path, os.getpid())
    with open(part, "wb") as fh:
        fh.write(body)
    os.replace(part, path)
    return body


def list_years():
    return list(range(FIRST_YEAR, datetime.date.today().year + 1))


def list_page(year, refresh=False):
    """One year's list as text, or None when the site has none."""
    names = ["gulfofamerica", "gulfofmexico"] if year >= 2025 else ["gulfofmexico"]
    ttl = DAY if year >= datetime.date.today().year - 1 else 30 * DAY
    for n in names:
        b = cached("lists/%d_%s.htm" % (year, n), "%s%s%d/%s.htm" % (SITE, DATA, year, n), ttl, refresh)
        if b is not None:
            return b.decode("utf8", "replace")
    return None


def report_path(path):
    return os.path.join(CACHE, "reports", path.rsplit("/", 1)[-1])


def report_bytes(path, refresh=False):
    b = cached(report_path(path), SITE + path, None, refresh)
    if b is None:
        raise SourceDown("%s%s: listed, but not on the site" % (SITE, path))
    return b


# ---------------------------------------------------------------- parsing

def iso(s):
    """'12-23-2026 1626 UTC' -> '2026-12-23 16:26'; the time is optional."""
    m = re.search(r"(\d\d)-(\d\d)-(\d{4})(?:\s+(\d\d)(\d\d))?", s or "")
    if not m:
        return None
    # NOAA writes 9999 for a time it does not know.
    return "%s-%s-%s" % (m[3], m[1], m[2]) + (" %s:%s" % (m[4], m[5]) if m[4] and m[4] < "24" else "")


def image_time(rid, written, issued):
    """(image time, the time as written if it was wrong). A few list rows have a mistyped image date; the date in the
    report's id is the better one when the two are days apart and the id's fits the issue date."""
    def day(s):
        try:
            return datetime.date.fromisoformat(s[:10])
        except (TypeError, ValueError):
            return None
    by_id, by_row, out = day("%s-%s-%s" % (rid[:4], rid[4:6], rid[6:8])), day(written), day(issued)
    if by_id and out and -1 <= (out - by_id).days <= 31 and (not by_row or abs((by_row - by_id).days) > 2):
        return by_id.isoformat() + written[10:], written
    return written, None


def image_label(r):
    return r["image"] + (" UTC" if len(r["image"]) > 10 else ", time not given")


def number(s):
    m = re.search(r"\d[\d,]*\.?\d*|\.\d+", s or "")
    return float(m[0].replace(",", "")) if m else None


def parse_list(text, year):
    out = {}
    for row in re.split(r"<tr\b", text, flags=re.I)[1:]:
        cells = [" ".join(html.unescape(re.sub(r"<[^>]+>", " ", c)).split())
                 for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S | re.I)]
        m = re.search(r'href="(%s[\w/-]+_OIL\w*\.(txt|html))"' % re.escape(DATA), row, re.I)
        if not m:
            if cells and iso(cells[0]):
                raise SourceDown("the %d list has a report row without a readable link; its layout has changed: %s"
                                 % (year, " | ".join(cells)[:120]))
            continue
        if len(cells) < 6 or not iso(cells[3]):
            raise SourceDown("the %d list's columns have changed: %s" % (year, " | ".join(cells)[:120]))
        p = re.search(r"[&;]x=(-?[\d.]+)&(?:amp;)?y=(-?[\d.]+)", row)
        pos = (float(p[2]), float(p[1])) if p else None
        rid = re.sub(r"_OIL.*", "", m[1].rsplit("/", 1)[-1], flags=re.I)
        issued = (iso(cells[0]) or "")[:10] or None
        image, as_written = image_time(rid, iso(cells[3]), issued)
        out.setdefault(rid, {
            "id": rid, "issued": issued, "satellite": cells[1].upper().replace(" ", ""),
            "image": image, "image_as_written": as_written, "area_km2": number(cells[4]),
            "confidence": cells[5] or None,
            "map": None if pos and abs(pos[0]) < 1 and abs(pos[1]) < 1 else pos, "path": m[1], "url": SITE + m[1]})
    return list(out.values())


def field(text, label):
    m = re.search(r"^[ \t]*(?:%s)[ \t]*:[ \t]*(.*)$" % label, text, re.I | re.M)
    return " ".join(m[1].split()) or None if m else None


def prose(s):
    """Free text up to the contact details and disclaimers that follow it."""
    return " ".join(re.split(r"^[ \t]*(?:ANALYST|ERMA|REPORT MAP)\b|Maps and shapefiles|If you would like to share|"
                             r"For further information|While NESDIS|Due to licensing|</", s,
                             flags=re.I | re.M)[0].split())


def parse_report(body, is_html):
    try:
        t = body.decode("utf8")
    except UnicodeDecodeError:
        t = body.decode("cp1252", "replace")
    if is_html:
        t = html.unescape(re.sub(r"<[^>]+>", "", t))
    t = re.sub("[\u200b\ufeff]", "", t.replace("\r\n", "\n").replace("\r", "\n"))
    p = re.search(r"(\d+)\D+(\d+)\D+([\d.]+)\D*?([NS])\W+(\d+)\D+(\d+)\D+([\d.]+)\D*?([EW])",
                  field(t, "LOCATION") or "")
    lat = lon = None
    if p:
        lat = (int(p[1]) + int(p[2]) / 60 + float(p[3]) / 3600) * (1 if p[4] == "N" else -1)
        lon = (int(p[5]) + int(p[6]) / 60 + float(p[7]) / 3600) * (1 if p[8] == "E" else -1)
    block = field(t, "AREA/BLOCK")
    m = re.search(r"^[ \t]*UNCERTAIN\w*[ \t]*:", t, re.I | re.M)
    before, after = (t[:m.start()], t[m.end():]) if m else (t, None)
    # A few reports leave out the REMARKS label, so the text follows the last labelled line.
    m = (re.search(r"^[ \t]*REMARKS[ \t]*:", before, re.I | re.M)
         or re.search(r"^[ \t]*CONFIDENCE[ \t]*:.*\n(?:[ \t]*REPORT MAP.*\n)?", before, re.I | re.M))
    remarks = prose(before[m.end():]) if m else ""
    uncertain = prose(after) if after is not None else ""
    both = remarks + " " + uncertain
    nrc = []
    for c in re.findall(r"\bNRC\b\D{0,30}\d{7}(?:\D{1,12}\d{7})*", both, re.I):
        nrc += [int(n) for n in re.findall(r"\d{7}", c) if int(n) not in nrc]
    return {"lat": round(lat, 5) if p else None, "lon": round(lon, 5) if p else None,
            "block": None if (block or "N/A").upper() in ("N/A", "NA", "NONE") else block,
            "text_area_km2": number(field(t, "(?:COVERAGE )?AREA")), "mode": field(t, "MODE"),
            "resolution": field(t, "RESOLUTION"), "remarks": remarks,
            "uncertainties": uncertain or None,
            "taylor": bool(re.search(r"\bTAYLOR\b", both, re.I)), "nrc_cited": nrc,
            "source_sentences": [s for s in re.split(r"(?<=[.!?])\s+(?=[A-Z*#])", remarks) if SOURCE_RE.search(s)]}


def split_block(s):
    """'MAIN PASS MP0041' -> ('MAIN PASS', '41'); 'MC20' -> ('MISSISSIPPI CANYON', '20')."""
    s = " ".join((s or "").upper().replace("VERMILLION", "VERMILION").replace("#", " ").split())
    m = re.match(r"(.*?)\s*(?:\b([A-Z]{2}))?\s*0*(\d+[A-Z]?)$", s)
    area, num = ((m[1] or m[2] or ""), m[3]) if m else (s, None)
    first, _, rest = area.partition(" ")
    if first in AREAS and len(rest) < 2:
        area = (AREAS[first] + " " + rest).strip()
    return area.replace("SOUTH MARSH ISLAND", "SOUTH MARSH"), num


def block_match(wanted, block):
    if not block:
        return False
    (wa, wn), (a, n) = split_block(wanted), split_block(block)
    return wa == a and wn == n if wn else a == wa or a.startswith(wa + " ")


def km(a, b):
    p = math.pi / 180
    h = (math.sin((b[0] - a[0]) * p / 2) ** 2
         + math.cos(a[0] * p) * math.cos(b[0] * p) * math.sin((b[1] - a[1]) * p / 2) ** 2)
    return 12742 * math.asin(math.sqrt(h))


# ---------------------------------------------------------------- search

def read_reports(rows, refresh):
    """Adds each report's text fields to its row; returns the rows that could not be read."""
    unread = []

    def one(r):
        try:
            return parse_report(report_bytes(r["path"], refresh), r["path"].lower().endswith("html"))
        except SourceDown as e:
            return str(e)
    new = len(rows) if refresh else sum(not os.path.exists(report_path(r["path"])) for r in rows)
    if new > 50:
        note("reading %d reports of about 2 KB each, roughly %d seconds; they are then kept in the cache"
             % (new, new / 12))
    with ThreadPoolExecutor(4) as pool:
        for r, got in zip(rows, pool.map(one, rows)):
            r["read"] = isinstance(got, dict) and got["lat"] is not None
            if isinstance(got, dict):
                r.update(got)
            if not r["read"]:
                r["error"] = got if isinstance(got, str) else "no position found in the report"
                unread.append(r)
    return unread


def position(r):
    return (r["lat"], r["lon"]) if r.get("lat") is not None else r["map"]


def make_spots(rows):
    """Reports within SPOT_KM of the earliest one at a place, whatever their dates."""
    spots = []
    for r in sorted(rows, key=lambda r: r["image"]):
        pos = position(r)
        if not pos:
            continue
        near = [(km(pos, s["at"]), i) for i, s in enumerate(spots)]
        if near and min(near)[0] <= SPOT_KM:
            spots[min(near)[1]]["rows"].append(r)
        else:
            spots.append({"at": pos, "rows": [r]})
    out = []
    for s in spots:
        rs = s["rows"]
        blocks = collections.Counter(" ".join(r["block"].split()) for r in rs if r.get("block"))
        out.append({"lat": round(s["at"][0], 4), "lon": round(s["at"][1], 4), "reports": len(rs),
                    "days": len({r["image"][:10] for r in rs}), "first": rs[0]["image"][:10],
                    "last": rs[-1]["image"][:10], "block": blocks.most_common(1)[0][0] if blocks else None,
                    "taylor": sum(bool(r.get("taylor")) for r in rs)})
    return sorted(out, key=lambda s: (-s["reports"], s["first"]))


def search(near=None, radius_km=None, block=None, start=None, end=None, refresh=False):
    years = list_years()
    # A late-December image can be listed the next year.
    want = [y for y in years if (not start or y >= int(start[:4])) and (not end or y <= int(end[:4]) + 1)]
    warnings, listed, got = [], [], []
    for y in want:
        text = list_page(y, refresh)
        if text is None:
            if y != max(years):
                raise SourceDown("no list for %d at %s" % (y, HOME))
            warnings.append("NOAA has no %d list yet" % y)
            continue
        rows = parse_list(text, y)
        if not rows and y != max(years):
            raise SourceDown("the %d list has no readable rows; its layout may have changed" % y)
        if not rows:
            warnings.append("the %d list is empty" % y)
        got.append(y)
        listed += rows
    rows = [r for r in listed if (not start or r["image"][:10] >= start) and (not end or r["image"][:10] <= end)]
    if near:
        cand = [r for r in rows if not r["map"] or km(near, r["map"]) <= radius_km + MARGIN_KM]
    else:
        cand = rows
    unread = read_reports(cand, refresh)
    nearest = None
    if near:
        for r in rows:
            d = [km(near, p) for p in ((r["lat"], r["lon"]) if r.get("lat") is not None else None, r["map"]) if p]
            if d:
                nearest = min(d + ([nearest] if nearest is not None else []))
        for r in cand:
            r["distance_km"] = round(km(near, (r["lat"], r["lon"])), 2) if r.get("lat") is not None else None
            r["map_distance_km"] = round(km(near, r["map"]), 2) if r["map"] else None
        hits = [r for r in cand if any(d is not None and d <= radius_km
                                       for d in (r["distance_km"], r["map_distance_km"]))]
    else:
        hits = cand
    if block:
        hits = [r for r in hits if block_match(block, r.get("block"))]
        none = sum(1 for r in cand if r["read"] and not r["block"])
        if none:
            warnings.append("%d of the %d reports searched name no lease block; use --near to include them"
                            % (none, len(cand)))
    if unread:
        ids = {r["id"] for r in hits}
        lost = [r["id"] for r in unread if r["id"] not in ids]
        warnings.append("%d reports could not be read%s; run again before relying on this list"
                        % (len(unread), " and may be missing here (%s)" % ", ".join(lost[:5]) if lost else ""))
    if start and start < "2018-03-01" or not start:
        warnings.append("covers March 2018 on; 2011 to February 2018 exist only as yearly zip files, 127 MB to 3 GB, "
                        "linked from " + HOME + "archive.html")
    hits.sort(key=lambda r: r["image"], reverse=True)
    return {"rows": hits, "spots": make_spots(hits), "unread": unread, "warnings": warnings,
            "nearest_km": round(nearest, 1) if nearest is not None else None, "years": got,
            "listed": len(listed), "newest": max((r["image"] for r in listed), default=None),
            "retrieved": datetime.date.today().isoformat()}


def find_report(rid, refresh):
    rid = re.sub(r"(_OIL.*|\.(txt|html))$", "", rid.rstrip("/").rsplit("/", 1)[-1], flags=re.I)
    if not re.match(r"20\d\d\d{4}_\d{4}", rid):
        die("a report id looks like 20260108_2358_RADARSAT2 (image date, UTC time, satellite)")
    for y in (int(rid[:4]), int(rid[:4]) + 1):
        text = list_page(y, refresh) if y in list_years() else None
        for r in parse_list(text, y) if text else []:
            if r["id"].upper() == rid.upper():
                if read_reports([r], refresh):
                    raise SourceDown(r["error"])
                return r
    die("no report %s in the Gulf lists" % rid, 3)


# ---------------------------------------------------------------- output

def show_row(r, full=False):
    pos = position(r)
    print("%s  %s  %s" % (image_label(r), r["satellite"], r["id"]))
    if r.get("image_as_written"):
        print("  NOAA's list says %s, which does not fit the report's id and issue date; the id's date is used"
              % r["image_as_written"])
    print("  possible oil, %s km2, NOAA confidence %s; issued %s"
          % (r["area_km2"] if r["area_km2"] is not None else "area not given", r["confidence"] or "not given",
             r["issued"]))
    where = "%.4f, %.4f" % pos if pos else "position unknown"
    if r.get("block"):
        where += "  %s" % " ".join(r["block"].split())
    if r.get("distance_km") is not None:
        where += "  %.1f km away" % r["distance_km"]
    if r.get("map_distance_km") is not None:
        where += "%s (centre of the mapped outline %.1f km)" % ("" if r.get("distance_km") is not None else " ",
                                                                r["map_distance_km"])
    print("  " + where)
    if not r.get("read", True):
        print("  REPORT TEXT NOT READ: " + r["error"])
    if r.get("taylor"):
        print("  names the Taylor Energy site (Mississippi Canyon 20, wrecked by a 2004 hurricane)")
    if r.get("nrc_cited"):
        print("  cites NRC report%s %s" % ("s" if len(r["nrc_cited"]) > 1 else "",
                                           ", ".join(map(str, r["nrc_cited"]))))
    if full:
        a, b = r["area_km2"], r["text_area_km2"]
        if a and b and abs(a - b) > 0.02 * a:
            print("  the report's text says %s km2; the area above is from NOAA's list" % b)
        print("  mode %s, resolution %s" % (r["mode"], r["resolution"]))
        print("\nRemarks: %s\n\nUncertainties: %s" % (r["remarks"] or "(none)", r["uncertainties"] or "(none)"))
    else:
        for s in (r.get("source_sentences") or [])[:2]:
            print('  NOAA: "%s"' % (s if len(s) < 260 else s[:260] + " ..."))
    print("  " + r["url"])


def show_search(r, what, limit):
    for w in r["warnings"]:
        print("NOTE: " + w)
    if not r["rows"]:
        print("No NOAA slick report: %s." % what)
        if r["nearest_km"] is not None:
            print("Nearest report in the dates searched: %s km away." % r["nearest_km"])
        print(NONE_NOTE)
    else:
        days = len({x["image"][:10] for x in r["rows"]})
        print("%d NOAA report%s of possible oil, %s: on %d day%s, at %d spot%s"
              % (len(r["rows"]), "s"[:len(r["rows"]) != 1], what, days, "s"[:days != 1], len(r["spots"]),
                 "s"[:len(r["spots"]) != 1]))
        print("NOAA confidence: " + ", ".join("%s %d" % c for c in collections.Counter(
            x["confidence"] or "not given" for x in r["rows"]).most_common()))
        taylor = sum(bool(x.get("taylor")) for x in r["rows"])
        if taylor:
            print("%d name the Taylor Energy site" % taylor)
        print("\nSpots (reports within %d km of the first one there, any date):" % SPOT_KM)
        for s in r["spots"][:10]:
            print("  %8.4f, %9.4f  %3d report%s on %3d day%s  %s to %s  %s%s"
                  % (s["lat"], s["lon"], s["reports"], "s" if s["reports"] != 1 else " ", s["days"],
                     "s" if s["days"] != 1 else " ", s["first"], s["last"], s["block"] or "",
                     "  (Taylor Energy named in %d)" % s["taylor"] if s["taylor"] else ""))
        if len(r["spots"]) > 10:
            print("  ... and %d more spots" % (len(r["spots"]) - 10))
        print()
        for x in r["rows"][:limit]:
            show_row(x)
            print()
        if len(r["rows"]) > limit:
            print("... %d older reports not shown; use --limit, --csv or --json\n" % (len(r["rows"]) - limit))
        print(NOTE)
    print("\nSource: NOAA NESDIS Marine Pollution Surveillance Reports, %s (%d Gulf reports listed for %s, newest "
          "image %s UTC; retrieved %s)" % (HOME, r["listed"], "%d-%d" % (min(r["years"]), max(r["years"]))
                                           if r["years"] else "no year", r["newest"], r["retrieved"]))


def write_csv(path, rows):
    cols = ["id", "image", "image_as_written", "issued", "satellite", "area_km2", "confidence", "lat", "lon", "block",
            "distance_km", "map_distance_km", "taylor", "nrc_cited", "remarks", "uncertainties", "url"]
    with open(path, "w", newline="", encoding="utf8") as fh:
        w = csv.writer(fh)
        w.writerow(cols)
        for r in rows:
            w.writerow([" ".join(map(str, r.get(c) or [])) if c == "nrc_cited" else r.get(c) for c in cols])


def cmd_health(refresh):
    y = datetime.date.today().year
    text = list_page(y, True)
    if text is None:
        print("no %d list yet; checking %d" % (y, y - 1))
        y -= 1
        text = list_page(y, True)
    rows = parse_list(text or "", y)
    if not rows:
        raise SourceDown("the %d list has no readable rows" % y)
    r = max(rows, key=lambda r: r["image"])
    bad = read_reports([r], True)
    print("%d list: OK, %d reports, newest image %s, issued %s" % (y, len(rows), image_label(r), r["issued"]))
    print("report text: %s" % ("FAIL, " + r["error"] if bad else "OK, %s at %s, %s" % (r["id"], r["lat"], r["lon"])))
    return 5 if bad else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true")
    common.add_argument("--refresh", action="store_true", help="re-read from NOAA")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search", parents=[common], help="reports by place, lease block or date")
    s.add_argument("--near", nargs=2, type=float, metavar=("LAT", "LON"))
    s.add_argument("--radius-km", type=float)
    s.add_argument("--block", help="'ship shoal 331', 'MC20', or an area alone: 'main pass'")
    s.add_argument("--start", help="first image date, YYYY-MM-DD")
    s.add_argument("--end", help="last image date, YYYY-MM-DD")
    s.add_argument("--limit", type=int, default=20, help="reports to print (default 20)")
    s.add_argument("--csv")
    s = sub.add_parser("report", parents=[common], help="one report in full")
    s.add_argument("id")
    sub.add_parser("health", parents=[common], help="is the source up and readable")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "health":
            return cmd_health(a.refresh)
        if a.cmd == "report":
            r = find_report(a.id, a.refresh)
            if a.json:
                print(json.dumps(r, indent=1))
            else:
                show_row(r, full=True)
                print("\n" + NOTE)
            return 0
        for d in (a.start, a.end):
            try:
                d and datetime.datetime.strptime(d, "%Y-%m-%d")
            except ValueError:
                die("dates are YYYY-MM-DD, not %s" % d)
        if not (a.near or a.block or a.start or a.end):
            die("give --near LAT LON --radius-km N, --block, or --start/--end")
        if bool(a.near) != (a.radius_km is not None) or a.near and a.radius_km <= 0:
            die("--near and --radius-km go together, and the radius is above 0")
        if a.near and a.near[1] > 0:
            die("Gulf longitudes are negative: --near %g -%g" % tuple(a.near))
        if a.start and a.end and a.start > a.end:
            die("--start is after --end")
        if a.end and a.end < "2018-03-01":
            die("the lists start in March 2018; earlier years exist only as large zip files at %sarchive.html" % HOME)
        res = search(near=tuple(a.near) if a.near else None, radius_km=a.radius_km, block=a.block, start=a.start,
                     end=a.end, refresh=a.refresh)
    except SourceDown as e:
        die("source unavailable or changed: %s" % e, 5)
    what = " and ".join(filter(None, (
        "within %g km of %g, %g" % (a.radius_km, a.near[0], a.near[1]) if a.near else None,
        "block or area %s" % a.block if a.block else None,
        "images %s to %s" % (a.start or "2018-03", a.end or "today") if a.start or a.end else None)))
    if a.csv:
        write_csv(a.csv, res["rows"])
        note("CSV written: %s (%d reports)" % (a.csv, len(res["rows"])))
    if a.json:
        print(json.dumps(dict(res, query=what, note=NOTE if res["rows"] else NONE_NOTE), indent=1))
    else:
        show_search(res, what, a.limit)
    return 0 if res["rows"] else 3


if __name__ == "__main__":
    sys.exit(main())
