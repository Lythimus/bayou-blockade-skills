#!/usr/bin/env python3
"""Incident and evidence log for residents near industrial sites, with complaint routing.

One JSON file per incident in a log directory the user chooses (a campaign dossier, never this
repository). Each entry records what was observed, where and when, who observed it and how far the
account may be shared, and the photos with their SHA-256 hashes. `enrich` attaches the station
wind, satellite fire detections and reference/community air readings for the same window. `route`
and `draft` turn the entry into DRAFT complaints for the bodies in references/complaint-routing.md.
`followup` finds the agency's own record later (LDEQ EDMS by incident number, NRC reports).
Nothing is ever filed or sent: filing is the user's act.

Commands:
  init     <log>                                   create the log directory
  new      --log L --type T --start "YYYY-MM-DD HH:MM" (--lat/--lon | --address) --what "..."
  photos   --log L ID --add P [P ...] [--share-copy] [--max-mb 3] [--copy]
  enrich   --log L ID [--source-lat/--source-lon] [--no-firms] [--no-air]
  route    (--log L ID | --type T) [--coastal yes|no|unknown] [--emergency]
  draft    --log L ID --body BODY
  filed    --log L ID --body BODY --date YYYY-MM-DD [--ref T-NNNNNN] [--method phone|form|email|mail]
  followup --log L ID [--incident T-NNNNNN] [--days 60] [--nrc] [--nrc-yes]
  export   --log L --audience campaign|agency|public [--format md|csv]
  coc      --log L ID [--samples N]                chain-of-custody sheet
  verify   --log L [ID]                            re-hash original photos against the log
  list     --log L

Stdlib only (Python 3.9+). exiftool, if installed, reads and strips photo metadata; macOS `sips`
resizes. Credentials (FIRMS_MAP_KEY, AIRNOW_API_KEY, PURPLEAIR_API_KEY) come from the environment
or ~/.claude/bayou-credentials.md; a missing key skips that source and says so.
"""
import argparse
import csv
import datetime
import hashlib
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

# Stored keys come from scripts/bayou_creds.py: environment, then the OS keyring, then the file.
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "scripts"))
try:
    import bayou_creds
except ImportError:  # a claude.ai package carries only the skill folder, and no stored keys
    bayou_creds = None

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN_ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
ROUTING = os.path.join(HERE, "routing.json")
HAZMAT = os.path.join(PLUGIN_ROOT, "skills", "csb-nrc-hazmat", "hazmat.py")
TZ = ZoneInfo("America/Chicago")
UA = {"User-Agent": "bayou-incident-log/1.0 (research lookup)"}
EDMS_URL = "https://edms.deq.louisiana.gov/edmsv2/documentSearch/filter"
EDMS_FUNCS = ["Incidents - Non-Emergency", "Incidents - Emergency", "Single Point of Contact (SPOC)"]

# Linear: each scope allows everything the scopes before it allow.
SCOPES = ["private", "campaign", "agency", "public-anon", "public-named"]
TYPE_PHRASE = {
    "odor": "an odor", "smoke": "smoke", "flare": "flaring", "dust": "dust", "noise": "noise",
    "spill": "a spill", "sheen": "a sheen on the water", "release": "a release", "fish-kill": "dead fish",
    "water": "discoloured or foaming water", "fill": "fill being placed", "clearing": "land being cleared",
    "coastal": "work in the coastal zone", "oil-gas": "an oil or gas problem", "pipeline": "a pipeline problem",
    "radiological": "a possible radiological problem", "other": "an incident",
}
COMPASS = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]
CAMRA = ("Data source & limitations: PurpleAir readings come from community-operated low-cost sensors; the EPA "
         "correction (Barkjohn et al. 2021) was applied and the corrected values still carry meaningfully higher "
         "uncertainty than a reference monitor. These sensors are not EPA Federal Reference or Equivalent Method "
         "instruments under 40 CFR Parts 50/58. Under Louisiana's Community Air Monitoring Reliability Act "
         "(La. R.S. 30:2383.1 et seq.), data from non-FRM/FEM monitors cannot by itself demonstrate that a "
         "stationary source is in violation of environmental law or a permit, and is not offered here as such; it "
         "is offered to support a request for official monitoring or investigation.")


class SourceError(Exception):
    pass


# ---------------------------------------------------------------- small helpers

def die(msg, code=2):
    print("error: " + msg, file=sys.stderr)
    sys.exit(code)


def credential(name, path=None):
    """The environment variable, else the stored key; path reads that one file instead (tests)."""
    if os.environ.get(name):
        return os.environ[name].strip()
    if bayou_creds is None:
        return None
    return bayou_creds.file_values(path).get(name) if path else bayou_creds.get(name)


def http(url, params=None, data=None, headers=None, timeout=90):
    full = "%s?%s" % (url, urllib.parse.urlencode(params, doseq=True)) if params else url
    h = dict(UA)
    h.update(headers or {})
    req = urllib.request.Request(full, data=data, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read().decode("utf-8", "replace")
    except Exception as e:  # network failures become a per-source error, not a crash
        raise SourceError("%s: %s" % (url.split("?")[0], e))


def http_json(url, params=None, data=None, headers=None, timeout=90):
    txt = http(url, params, data, headers, timeout)
    try:
        return json.loads(txt)
    except ValueError:
        raise SourceError("%s: not JSON: %s" % (url, txt[:200]))


def load_routing(path=ROUTING):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def inside(child, parent):
    child, parent = os.path.realpath(child), os.path.realpath(parent)
    return child == parent or child.startswith(parent + os.sep)


def check_log_dir(log):
    # Logs hold names, home locations and photos; they belong in a campaign dossier, never in the plugin repo.
    if inside(log, PLUGIN_ROOT):
        die("the log directory %s is inside the plugin repository; use a campaign directory instead" % log)
    return log


def incident_path(log, iid):
    return os.path.join(log, "incidents", "%s.json" % iid)


def load_incident(log, iid):
    p = incident_path(log, iid)
    if not os.path.exists(p):
        die("no incident %s in %s" % (iid, log), 3)
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def save_incident(log, rec):
    p = incident_path(log, rec["id"])
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(rec, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    os.replace(tmp, p)


def all_incidents(log):
    d = os.path.join(log, "incidents")
    out = []
    for name in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        if name.endswith(".json"):
            with open(os.path.join(d, name), encoding="utf-8") as fh:
                out.append(json.load(fh))
    return out


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def today():
    return datetime.date.today().isoformat()


# ---------------------------------------------------------------- time and geometry

def parse_local(s):
    """'YYYY-MM-DD HH:MM' in Central time -> aware datetime. A trailing offset or Z is honoured."""
    s = s.strip().replace("T", " ")
    m = re.match(r"^(\d{4}-\d{2}-\d{2}) (\d{1,2}):(\d{2})(?::(\d{2}))?\s*(Z|[+-]\d{2}:?\d{2})?$", s)
    if not m:
        raise ValueError("time must look like 'YYYY-MM-DD HH:MM' (Central time): %r" % s)
    d = datetime.datetime.strptime("%s %s:%s:%s" % (m.group(1), m.group(2), m.group(3), m.group(4) or "00"),
                                   "%Y-%m-%d %H:%M:%S")
    off = m.group(5)
    if off == "Z":
        return d.replace(tzinfo=datetime.timezone.utc)
    if off:
        sign = 1 if off[0] == "+" else -1
        hh, mm = int(off[1:3]), int(off[-2:])
        return d.replace(tzinfo=datetime.timezone(sign * datetime.timedelta(hours=hh, minutes=mm)))
    return d.replace(tzinfo=TZ)


def utc(dt):
    return dt.astimezone(datetime.timezone.utc)


def iso(dt):
    return dt.isoformat(timespec="minutes")


def haversine_mi(lat1, lon1, lat2, lon2):
    r = 3958.8
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def bearing(lat1, lon1, lat2, lon2):
    p1, p2, dl = math.radians(lat1), math.radians(lat2), math.radians(lon2 - lon1)
    x = math.sin(dl) * math.cos(p2)
    y = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return math.degrees(math.atan2(x, y)) % 360


def angdiff(a, b):
    d = abs(a - b) % 360
    return min(d, 360 - d)


def compass(deg):
    return COMPASS[int((deg % 360) / 22.5 + 0.5) % 16]


def circular_mean(obs):
    """Speed-weighted mean wind direction (FROM), ignoring calms; plus the widest deviation from it."""
    s = c = 0.0
    dirs = []
    for d, kt in obs:
        if d is None or not kt:
            continue
        s += math.sin(math.radians(d)) * kt
        c += math.cos(math.radians(d)) * kt
        dirs.append(d)
    if not dirs:
        return None, None
    mean = math.degrees(math.atan2(s, c)) % 360
    return mean, max(angdiff(mean, d) for d in dirs)


# ---------------------------------------------------------------- T-numbers (LDEQ incident tracking)

T_RE = re.compile(r"(?<![A-Za-z0-9])T[\s#:\-]*(\d{6})(?!\d)", re.I)
INC_RE = re.compile(r"\bINC(?:IDENT)?\s*(?:#|No\.?|ID:?)?\s*:?\s*T?[\s\-]*(\d{6})(?!\d)", re.I)


def tnum_digits(ref):
    m = re.search(r"(\d{6})(?!\d)", ref or "")
    return m.group(1) if m else None


def tnums_in(desc):
    """Incident numbers written in an EDMS description, in any of the observed spellings."""
    found = set(T_RE.findall(desc or "")) | set(INC_RE.findall(desc or ""))
    return sorted(found)


def match_ref(desc, digits):
    """'tnum' when the description writes the number as an incident number, 'bare' when only the
    six digits appear on their own (certified-mail numbers are spaced in groups of four and can't
    produce a bare six-digit run), else None."""
    if digits in tnums_in(desc):
        return "tnum"
    if re.search(r"(?<![\d])%s(?![\d])" % digits, desc or ""):
        return "bare"
    return None


# ---------------------------------------------------------------- photos

def exif_read(path):
    """Capture time and GPS from the photo. exiftool first, then macOS Spotlight metadata."""
    out = {"tool": None}
    if shutil.which("exiftool"):
        try:
            r = subprocess.run(["exiftool", "-json", "-n", "-DateTimeOriginal", "-OffsetTimeOriginal",
                                "-GPSLatitude", "-GPSLongitude", "-Make", "-Model", "-ImageWidth",
                                "-ImageHeight", path], capture_output=True, text=True, timeout=60)
            d = json.loads(r.stdout or "[{}]")[0]
            out = parse_exiftool(d)
            out["tool"] = "exiftool"
            return out
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    if shutil.which("mdls"):
        try:
            r = subprocess.run(["mdls", "-name", "kMDItemContentCreationDate", "-name", "kMDItemLatitude",
                                "-name", "kMDItemLongitude", path], capture_output=True, text=True, timeout=30)
            kv = dict(re.findall(r"(\w+)\s*=\s*(.+)", r.stdout))
            lat, lon = kv.get("kMDItemLatitude"), kv.get("kMDItemLongitude")
            when = kv.get("kMDItemContentCreationDate", "(null)")
            out = {"tool": "mdls",
                   "taken": None if when == "(null)" else when.strip(),
                   "taken_offset": "UTC (Spotlight)" if when != "(null)" else None,
                   "lat": None if not lat or lat == "(null)" else float(lat),
                   "lon": None if not lon or lon == "(null)" else float(lon)}
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    return out


def parse_exiftool(d):
    taken = d.get("DateTimeOriginal")
    off = d.get("OffsetTimeOriginal")
    local = None
    if taken:
        m = re.match(r"(\d{4}):(\d{2}):(\d{2}) (\d{2}):(\d{2}):(\d{2})", str(taken))
        if m:
            local = "%s-%s-%s %s:%s:%s" % m.groups()
    return {"taken": local,
            # Most cameras write no offset; Central time is assumed and the record says so.
            "taken_offset": off or "assumed America/Chicago (no offset in EXIF)",
            "lat": d.get("GPSLatitude"), "lon": d.get("GPSLongitude"),
            "camera": " ".join(x for x in (d.get("Make"), d.get("Model")) if x) or None,
            "size": [d.get("ImageWidth"), d.get("ImageHeight")]}


def share_copy(src, dest_dir, max_mb=None):
    """A JPEG derivative with all metadata (including GPS) removed, resized under max_mb if asked.
    The original is never modified."""
    if not shutil.which("exiftool"):
        raise SourceError("exiftool is needed to strip metadata; install it (brew install exiftool)")
    os.makedirs(dest_dir, exist_ok=True)
    base = os.path.splitext(os.path.basename(src))[0]
    dest = os.path.join(dest_dir, "%s-%s.share.jpg" % (base, sha256(src)[:8]))
    if shutil.which("sips"):
        subprocess.run(["sips", "-s", "format", "jpeg", src, "--out", dest], capture_output=True, check=True)
        if max_mb:
            side = 4096
            while os.path.getsize(dest) > max_mb * 1e6 and side >= 640:
                subprocess.run(["sips", "-Z", str(side), dest], capture_output=True, check=True)
                side = int(side * 0.75)
    else:
        shutil.copyfile(src, dest)
    subprocess.run(["exiftool", "-q", "-overwrite_original", "-all=", dest], capture_output=True, check=True)
    left = exif_read(dest)
    if left.get("lat") is not None:
        raise SourceError("GPS still present in %s after stripping" % dest)
    return dest


# ---------------------------------------------------------------- enrichment sources

def census_parish(lat, lon):
    # geo.fcc.gov/api/census/area refused scripted requests with 403 (checked 2026-12-06).
    j = http_json("https://geocoding.geo.census.gov/geocoder/geographies/coordinates",
                  {"x": lon, "y": lat, "benchmark": "Public_AR_Current", "vintage": "Current_Current",
                   "layers": "Counties", "format": "json"})
    counties = ((j.get("result") or {}).get("geographies") or {}).get("Counties") or [{}]
    r = counties[0]
    return {"parish": r.get("NAME"), "fips": r.get("GEOID"), "state": r.get("STATE")}


def nominatim(address):
    j = http_json("https://nominatim.openstreetmap.org/search",
                  {"q": address, "format": "json", "limit": 1, "countrycodes": "us"})
    if not j:
        raise SourceError("address not found: %s" % address)
    return float(j[0]["lat"]), float(j[0]["lon"]), j[0].get("display_name")


def asos_stations():
    j = http_json("https://mesonet.agron.iastate.edu/geojson/network.php", {"network": "LA_ASOS"})
    return [(f["properties"]["sid"], f["properties"]["sname"], f["geometry"]["coordinates"][1],
             f["geometry"]["coordinates"][0]) for f in j["features"]]


def iem_params(sid, start_utc, end_utc):
    # day2 is exclusive in the IEM request, so the end date is pushed one day past the window.
    d2 = (end_utc + datetime.timedelta(days=1)).date()
    return {"station": sid, "data": ["drct", "sknt", "gust"], "year1": start_utc.year, "month1": start_utc.month,
            "day1": start_utc.day, "year2": d2.year, "month2": d2.month, "day2": d2.day, "tz": "UTC",
            "format": "onlycomma", "latlon": "no", "missing": "M", "trace": "T", "direct": "no",
            "report_type": [3, 4]}


def parse_iem(txt, start_utc, end_utc):
    rows = []
    for r in csv.DictReader(io.StringIO(txt)):
        try:
            t = datetime.datetime.strptime(r["valid"], "%Y-%m-%d %H:%M").replace(tzinfo=datetime.timezone.utc)
        except (KeyError, ValueError):
            continue
        if not (start_utc <= t <= end_utc):
            continue
        num = lambda v: None if v in ("M", "", None) else float(v)  # noqa: E731
        rows.append({"utc": iso(t), "local": iso(t.astimezone(TZ)), "drct": num(r.get("drct")),
                     "sknt": num(r.get("sknt")), "gust": num(r.get("gust"))})
    return rows


def wind_summary(rows, start_utc, src=None, rcp=None):
    mean, spread = circular_mean([(r["drct"], r["sknt"]) for r in rows])
    if not rows:
        return {"status": "no_observations"}
    nearest = min(rows, key=lambda r: abs(datetime.datetime.fromisoformat(r["utc"]) - start_utc))
    out = {"status": "ok", "observations": len(rows), "nearest_to_start": nearest,
           "mean_from": None if mean is None else round(mean), "spread_deg": None if spread is None else round(spread)}
    if mean is not None and src and rcp:
        b = bearing(src[0], src[1], rcp[0], rcp[1])
        toward = (mean + 180) % 360
        out["source_to_location_bearing"] = round(b)
        out["off_axis_deg"] = round(angdiff(toward, b))
        out["reading"] = ("consistent with transport from the source toward the location" if angdiff(toward, b) <= 45
                          else "not carrying air from the source toward the location")
    return out


def get_wind(lat, lon, start_utc, end_utc, src=None, at=None):
    stations = sorted(asos_stations(), key=lambda s: haversine_mi(lat, lon, s[2], s[3]))
    tried = []
    for sid, name, slat, slon in stations[:3]:
        rows = parse_iem(http("https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py",
                              iem_params(sid, start_utc, end_utc)), start_utc, end_utc)
        tried.append(sid)
        if rows:
            s = wind_summary(rows, at or start_utc, src, (lat, lon))
            s.update({"station": sid, "station_name": name, "station_distance_mi": round(haversine_mi(lat, lon, slat, slon), 1),
                      "window_utc": [iso(start_utc), iso(end_utc)], "rows": rows,
                      "source": "Iowa Environmental Mesonet ASOS/AWOS archive", "retrieved": today()})
            return s
    return {"status": "no_observations", "stations_tried": tried}


def firms_sources(event_date):
    age = (datetime.date.today() - event_date).days
    nrt = ["VIIRS_SNPP_NRT", "VIIRS_NOAA20_NRT", "VIIRS_NOAA21_NRT"]
    sp = ["VIIRS_SNPP_SP", "VIIRS_NOAA20_SP", "VIIRS_NOAA21_SP"]
    return nrt + sp if 50 <= age <= 70 else (nrt if age < 50 else sp)


def parse_firms(txt, bbox, start_utc, hours):
    lines = [l for l in txt.splitlines() if l.strip()]
    if not lines or not lines[0].lower().startswith("latitude"):
        return None
    out = []
    w, s, e, n = bbox
    for r in csv.DictReader(lines):
        lat, lon = float(r["latitude"]), float(r["longitude"])
        if not (s <= lat <= n and w <= lon <= e):
            continue
        t = datetime.datetime.strptime(r["acq_date"] + r["acq_time"].zfill(4), "%Y-%m-%d%H%M").replace(tzinfo=datetime.timezone.utc)
        off = (t - start_utc).total_seconds() / 3600
        if abs(off) <= hours:
            out.append({"utc": iso(t), "hours_from_start": round(off, 1), "satellite": r.get("satellite"),
                        "lat": lat, "lon": lon, "frp_mw": r.get("frp"), "confidence": r.get("confidence"),
                        "daynight": r.get("daynight")})
    return out


def get_firms(lat, lon, start_utc, key, half=0.05, hours=12):
    if not key:
        return {"status": "not_checked", "error": "FIRMS_MAP_KEY not set"}
    bbox = (lon - half, lat - half, lon + half, lat + half)
    day = (start_utc - datetime.timedelta(hours=hours)).date()
    dets, errors, used = [], [], []
    for src in firms_sources(start_utc.date()):
        url = "https://firms.modaps.eosdis.nasa.gov/api/area/csv/%s/%s/%s/2/%s" % (
            key, src, ",".join("%.4f" % v for v in bbox), day.isoformat())
        try:
            txt = http(url)
        except SourceError as e:
            errors.append(str(e).replace(key, "<key>"))
            continue
        rows = parse_firms(txt, bbox, start_utc, hours)
        if rows is None:
            errors.append("%s: %s" % (src, txt.strip()[:120]))
            continue
        used.append(src)
        dets.extend(rows)
    status = "ok" if used else "error"
    return {"status": status, "sources": used, "errors": errors, "box_deg": half, "hours_window": hours,
            "detections": sorted(dets, key=lambda d: d["utc"]), "retrieved": today(),
            "note": "A detection is a hot pixel (375 m), not an identified stack; no detection is not proof of no fire."}


def parse_airnow(rows, lat, lon):
    out = []
    for r in rows or []:
        out.append({"hour_utc": r.get("UTC"), "site": r.get("SiteName"), "agency": r.get("AgencyName"),
                    "aqs": r.get("FullAQSCode"), "parameter": r.get("Parameter"), "value": r.get("Value"),
                    "unit": r.get("Unit"), "aqi": r.get("AQI"), "category": r.get("Category"),
                    "distance_mi": round(haversine_mi(lat, lon, r["Latitude"], r["Longitude"]), 1)
                    if r.get("Latitude") is not None else None})
    return sorted(out, key=lambda r: (r["distance_mi"] if r["distance_mi"] is not None else 1e9, r["hour_utc"] or ""))


def get_airnow(lat, lon, start_utc, end_utc, key, half=0.25):
    # The lat/long observation services were retired on 2026-10-01; the monitoring-site service
    # takes a bounding box and an hour range in one call.
    if not key:
        return {"status": "not_checked", "error": "AIRNOW_API_KEY not set"}
    try:
        j = http_json("https://www.airnowapi.org/aq/data/", {
            "startDate": start_utc.strftime("%Y-%m-%dT%H"), "endDate": end_utc.strftime("%Y-%m-%dT%H"),
            "parameters": "OZONE,PM25,PM10,SO2,NO2,CO", "BBOX": "%.4f,%.4f,%.4f,%.4f" % (lon - half, lat - half, lon + half, lat + half),
            "dataType": "B", "format": "application/json", "verbose": 1, "monitorType": 0,
            "includerawconcentrations": 0, "API_KEY": key})
    except SourceError as e:
        return {"status": "error", "error": str(e).replace(key, "<key>")}
    if isinstance(j, dict):
        return {"status": "error", "error": json.dumps(j)[:300]}
    rows = parse_airnow(j, lat, lon)
    return {"status": "ok" if rows else "no_data", "rows": rows, "box_deg": half,
            "tier": "EPA reference (FRM/FEM), preliminary real-time data", "retrieved": today()}


def barkjohn(pm, rh):
    if pm is None or rh is None:
        return None
    if pm <= 343:
        return round(0.52 * pm - 0.086 * rh + 5.75, 1)
    return round(0.46 * pm + 0.000393 * pm ** 2 + 2.97, 1)


def get_purpleair(lat, lon, start_utc, end_utc, key, half=0.05, nmax=2):
    if not key:
        return {"status": "not_checked", "error": "PURPLEAIR_API_KEY not set"}
    hdr = {"X-API-Key": key}
    j = http_json("https://api.purpleair.com/v1/sensors", {
        "fields": "name,latitude,longitude,location_type", "location_type": 0,
        "nwlng": lon - half, "nwlat": lat + half, "selng": lon + half, "selat": lat - half}, headers=hdr)
    f = j.get("fields", [])
    sensors = []
    for row in j.get("data", []):
        d = dict(zip(f, row))
        d["distance_mi"] = round(haversine_mi(lat, lon, d["latitude"], d["longitude"]), 2)
        sensors.append(d)
    sensors.sort(key=lambda d: d["distance_mi"])
    out = []
    for s in sensors[:nmax]:
        h = http_json("https://api.purpleair.com/v1/sensors/%s/history" % s["sensor_index"], {
            "start_timestamp": int(start_utc.timestamp()), "end_timestamp": int(end_utc.timestamp()),
            "average": 10, "fields": "pm2.5_cf_1,humidity"}, headers=hdr)
        hf = h.get("fields", [])
        series = []
        for row in sorted(h.get("data", [])):
            d = dict(zip(hf, row))
            t = datetime.datetime.fromtimestamp(d["time_stamp"], datetime.timezone.utc)
            series.append({"utc": iso(t), "raw_cf1": d.get("pm2.5_cf_1"), "rh": d.get("humidity"),
                           "corrected": barkjohn(d.get("pm2.5_cf_1"), d.get("humidity"))})
        peak = max((x for x in series if x["corrected"] is not None), key=lambda x: x["corrected"], default=None)
        out.append({"sensor_index": s["sensor_index"], "name": s.get("name"), "distance_mi": s["distance_mi"],
                    "series": series, "peak": peak})
    return {"status": "ok" if out else "no_sensors", "sensors": out, "box_deg": half,
            "tier": "low-cost community sensor, EPA-corrected", "retrieved": today(), "camra": CAMRA,
            "note": "PM only: these sensors do not detect ammonia, SO2, H2S or VOCs."}


# ---------------------------------------------------------------- LDEQ EDMS and NRC follow-up

def edms_body(ai, start, end, rows, skip, funcs=EDMS_FUNCS):
    return {"filter": {"numberOfRecordsPerPage": rows, "skip": skip, "totalCount": 0, "filters": [], "keywords": [],
                       "keywordValues": [], "descriptionMode": "Exact", "contentSearchMode": "Exact",
                       "descriptionFuzzy": False,
                       "documentDateRange": {"start": start + "T00:00:00Z", "end": end + "T23:59:59Z"},
                       "entryDateRange": {"start": None, "end": None}, "aiInformation": str(ai or "")},
            "refinerFilter": {"documentDates": [], "functions": list(funcs), "medias": [], "documentTypes": [],
                              "documentSubtypes": [], "ais": [], "activities": [], "classifications": [], "pwsids": []},
            "start": skip, "rows": rows, "sort": "documentDate", "asc": True, "highlight": False}


def edms_all(ai, start, end, page=500, max_pages=20):
    docs, total, skip = [], None, 0
    while True:
        j = http_json(EDMS_URL, data=json.dumps(edms_body(ai, start, end, page, skip)).encode(),
                      headers={"content-type": "application/json", "accept": "application/json",
                               "user-agent": "Mozilla/5.0 (bayou-incident-log)"}, timeout=180)
        total = j.get("total", 0)
        docs.extend(j.get("data", []))
        skip += page
        if skip >= total or not j.get("data") or skip >= page * max_pages:
            break
    return docs, total


def edms_row(d):
    return {"id": d.get("id"), "date": (d.get("documentDate") or "")[:10], "function": d.get("function"),
            "subtype": d.get("documentSubtype"), "description": d.get("description"), "ais": d.get("aiNumbers"),
            "pages": d.get("pages"),
            "url": "https://edms.deq.louisiana.gov/edmsv2/document/%s" % d.get("docIDSecured")}


def nrc_near(parish, date, yes=False):
    """NRC reports for the parish within two days of the incident, via csb-nrc-hazmat."""
    if not parish:
        return {"status": "not_checked", "error": "parish unknown"}
    cmd = ["uv", "run", "-q", "--no-project", "--with", "openpyxl", "python", "-I", HAZMAT, "nrc", "--json",
           "--state", "LA", "--county", parish, "--years", str(date.year)] + (["--yes"] if yes else [])
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    except (OSError, subprocess.SubprocessError) as e:
        return {"status": "error", "error": str(e)}
    if r.returncode == 4:
        return {"status": "needs_download", "error": (r.stderr or r.stdout).strip()[-400:]}
    if r.returncode == 3:
        return {"status": "ok", "rows": []}
    if r.returncode != 0:
        return {"status": "error", "error": (r.stderr or r.stdout).strip()[-400:]}
    rows = []
    for x in json.loads(r.stdout).get("rows", []):
        when = (x.get("incident_date") or x.get("received") or "")[:10]
        try:
            gap = abs((datetime.date.fromisoformat(when) - date).days)
        except ValueError:
            continue
        if gap <= 2:
            rows.append({k: x.get(k) for k in ("seqnos", "received", "incident_date", "company", "type",
                                                "address", "city", "description", "state_agency_report",
                                                "distance_km")})
    return {"status": "ok", "rows": rows, "retrieved": today()}


# ---------------------------------------------------------------- routing and drafting

def route(rt, itype, coastal="unknown", emergency=False):
    t = rt["types"].get(itype) or rt["types"]["other"]
    primary, also = list(t["primary"]), list(t.get("also", []))
    notes = [t["note"]] if t.get("note") else []
    if coastal == "no":
        primary = [b for b in primary if b != "ocm"]
        also = [b for b in also if b != "ocm"]
    elif coastal == "unknown" and "ocm" in primary + also:
        notes.append("OCM applies only inside the Louisiana Coastal Zone; confirm the site is in it before filing there.")
    if coastal == "yes" and itype in ("fill", "clearing") and "ocm" in also:
        also.remove("ocm")
        primary.append("ocm")
    if emergency:
        primary = ["911"] + [b for b in primary if b != "911"]
        notes.insert(0, "Emergency: call 911 first. Logging and drafts come afterwards.")
    return {"type": itype, "primary": primary, "also": also, "notes": notes,
            "bodies": {b: rt["bodies"][b] for b in primary + also}}


def scope_allows(scope, audience):
    """Whether an entry may appear at all for an audience."""
    if scope not in SCOPES:
        return False  # 'unresolved' behaves as private for exports
    need = {"campaign": "campaign", "agency": "agency", "public": "public-anon"}[audience]
    return SCOPES.index(scope) >= SCOPES.index(need)


def name_visible(scope, audience):
    if audience == "campaign":
        return scope in SCOPES[1:]
    if audience == "agency":
        return scope in ("agency", "public-named")
    return scope == "public-named"


def public_coords(rec):
    lat, lon = rec["location"].get("lat"), rec["location"].get("lon")
    if lat is None:
        return None, None
    # Coarser rounding for a home: two decimals is about 1 km, three about 100 m.
    nd = 2 if rec["location"].get("home") else 3
    return round(lat, nd), round(lon, nd)


def fmt_local(s):
    d = datetime.datetime.fromisoformat(s).astimezone(TZ)
    return d.strftime("%B %-d, %Y at %-I:%M %p ") + d.tzname()


def hm_local(utc_str):
    """'2025-12-22T05:00' or '...+00:00' (UTC) -> '11:00 PM CST' for complaint text."""
    d = datetime.datetime.fromisoformat(utc_str)
    if d.tzinfo is None:
        d = d.replace(tzinfo=datetime.timezone.utc)
    d = d.astimezone(TZ)
    return d.strftime("%-I:%M %p ") + d.tzname()


def evidence_sentences(rec):
    out = []
    e = rec.get("enrichment", {})
    w = e.get("wind") or {}
    if w.get("status") == "ok":
        n = w["nearest_to_start"]
        at = hm_local(n["utc"])
        if not n["sknt"] or n["drct"] is None:
            s = "The %s weather station (%s, %s mi away) recorded calm or variable wind at %s" % (
                w["station"], w["station_name"], w["station_distance_mi"], at)
        else:
            s = "The %s weather station (%s, %s mi away) recorded wind from %s° (%s) at %s knots at %s" % (
                w["station"], w["station_name"], w["station_distance_mi"], int(n["drct"]), compass(n["drct"]),
                int(n["sknt"]), at)
        if w.get("off_axis_deg") is not None:
            s += ("; over the window the wind blew toward %s°, %s° off the bearing from %s to this location (%s°)"
                  % (round((w["mean_from"] + 180) % 360), w["off_axis_deg"], rec.get("facility", {}).get("name") or "the source",
                     w["source_to_location_bearing"]))
        out.append(s + ".")
    f = e.get("firms") or {}
    if f.get("status") == "ok" and f.get("detections"):
        d = f["detections"]
        out.append("NASA FIRMS recorded %d satellite heat detection(s) within %s° of the location within %d hours, "
                   "the nearest in time at %s." % (len(d), f["box_deg"], f["hours_window"],
                                                  hm_local(min(d, key=lambda x: abs(x["hours_from_start"]))["utc"])))
    a = e.get("airnow") or {}
    if a.get("status") == "ok":
        near = a["rows"][0]["site"]
        rows = [r for r in a["rows"] if r["site"] == near]
        worst = max(rows, key=lambda r: r.get("aqi") or -1)
        out.append("The nearest EPA AirNow reference monitor (%s, %s mi away) recorded %s at %s %s (AQI %s) at "
                   "%s, its highest AQI in the window." % (
                       near, worst["distance_mi"], worst["parameter"], worst["value"], worst["unit"].lower(), worst["aqi"],
                       hm_local(worst["hour_utc"])))
    p = e.get("purpleair") or {}
    if p.get("status") == "ok":
        for s in p["sensors"]:
            if s.get("peak"):
                out.append("A community PurpleAir sensor %s mi away read up to %s µg/m³ PM2.5 (EPA-corrected) at %s."
                           % (s["distance_mi"], s["peak"]["corrected"], hm_local(s["peak"]["utc"])))
    return out


def has_purpleair(rec):
    p = (rec.get("enrichment") or {}).get("purpleair") or {}
    return p.get("status") == "ok" and any(s.get("peak") for s in p.get("sensors", []))


def render_draft(rec, body_id, rt):
    b = rt["bodies"][body_id]
    obs = rec["observer"]
    scope = rec["sharing"]["scope"]
    named = name_visible(scope, "agency") and obs.get("name") and not obs.get("anonymous")
    loc = rec["location"]
    L = ["# DRAFT complaint to %s" % b["name"], "",
         "**DRAFT ONLY. Not filed.** Filing is the user's act: read it, correct it, and submit it yourself.", "",
         "- How to file: %s" % b["how"]]
    for k in ("phones", "emails", "urls"):
        if b.get(k):
            L.append("- %s: %s" % (k.capitalize(), ", ".join(b[k])))
    if b.get("hours"):
        L.append("- Hours: %s" % b["hours"])
    L += ["- Anonymous filing: %s" % b["anonymous"], "- Note: %s" % b["note"], ""]
    if rec.get("synthetic"):
        L += ["> SYNTHETIC TEST ENTRY. Do not file.", ""]
    if scope not in SCOPES:
        L += ["[Sharing scope unresolved: confirm use of this account in the %s complaint.]" % b["name"], ""]
    if body_id == "ldeq-form" and not named:
        L += ["> The LDEQ online form refuses anonymous complaints. To stay anonymous, phone SPOC (225-219-3640) "
              "and read the text below.", ""]
    start = fmt_local(rec["observed"]["start_local"])
    end = rec["observed"].get("end_local")
    who = "I" if named else "A resident"
    where = loc.get("address") or ("%.5f, %.5f" % (loc["lat"], loc["lon"]) if loc.get("lat") is not None else "[location]")
    text = "%s observed %s beginning %s%s at %s%s. %s" % (
        who, TYPE_PHRASE.get(rec["type"], "an incident"), start,
        (" and lasting until %s" % datetime.datetime.fromisoformat(end).strftime("%-I:%M %p")) if end else "",
        where, (" in %s" % loc["parish"]) if loc.get("parish") else "", rec["description"].strip())
    fac = rec.get("facility") or {}
    if fac.get("name"):
        text += " The apparent source was %s%s." % (fac["name"], (" (LDEQ AI %s)" % ", ".join(map(str, fac["ai"]))) if fac.get("ai") else "")
    ev = evidence_sentences(rec)
    if ev:
        text += " Records gathered afterwards: " + " ".join(ev)
    if rec.get("photos"):
        text += (" %d photo(s) are attached; the originals are kept unaltered, with SHA-256 hashes recorded at intake."
                 % len(rec["photos"]))
    if rec["type"] == "odor" and body_id.startswith("ldeq"):
        text += " I ask that an inspector take a sample under LAC 33:III.2901 (Method 41) if the odor recurs while it can be sampled."
    if body_id in ("ldeq-form", "ocm"):
        text += " I request a follow-up on the inspector's findings."
    if not named:
        text = text.replace(" I ask", " The resident asks").replace(" I request", " The resident requests")
    w = (rec.get("enrichment") or {}).get("wind") or {}
    if w.get("reading", "").startswith("not carrying"):
        # The station record argues against the resident's account here; the filer decides whether to keep it.
        L += ["> The station wind was %s° off the line from the source to this location. That sentence is in the text "
              "below; keep it, explain it (a single airport station, local eddies), or remove it before filing." % w["off_axis_deg"], ""]
    L += ["## Complaint text", "", text, ""]
    if has_purpleair(rec):
        L += ["## Disclosure (keep with any sensor number)", "", CAMRA, ""]
    L += field_map(rec, body_id, named)
    shares = [d["path"] for p in rec.get("photos", []) for d in p.get("derivatives", []) if d["kind"] == "share-copy"]
    if rec.get("photos"):
        L += ["## Attachments", ""]
        L += ["- %s" % s for s in shares] or ["- No GPS-stripped copies yet: run `photos --share-copy` before attaching."]
        L.append("")
    return "\n".join(L)


def field_map(rec, body_id, named):
    loc, obs = rec["location"], rec["observer"]
    start = datetime.datetime.fromisoformat(rec["observed"]["start_local"])
    end = rec["observed"].get("end_local")
    who = obs.get("name") if named else "[filer's name: the form requires it]"
    if body_id == "ldeq-form":
        rows = [("First/Last Name", who), ("Phone, Email", "[filer's]"),
                ("I request a follow-up on inspector findings", "Yes"),
                ("Alleged Violator", (rec.get("facility") or {}).get("name") or ""),
                ("Physical Location/Address", loc.get("address") or "%s, %s" % (loc.get("lat"), loc.get("lon"))),
                ("Parish of Occurrence", loc.get("parish") or ""), ("Date of Discharge", start.strftime("%m/%d/%Y")),
                ("Noticed Time Began", start.strftime("%I:%M %p")),
                ("Noticed Time Ended", datetime.datetime.fromisoformat(end).strftime("%I:%M %p") if end else ""),
                ("Media Affected", {"odor": "air", "smoke": "air", "flare": "air", "dust": "air", "spill": "soil/water",
                                    "sheen": "surface water", "fish-kill": "surface water", "water": "surface water"}.get(rec["type"], "")),
                ("Description of complaint", "the complaint text above"),
                ("Attachments", "up to five, 3 MB each (use `photos --share-copy --max-mb 3`)")]
    elif body_id == "ocm":
        def dms(v):
            v = abs(v)
            d = int(v)
            m = int((v - d) * 60)
            return "%d° %d' %.1f\"" % (d, m, ((v - d) * 60 - m) * 60)
        rows = [("Anonymous", "No" if named else "Yes"), ("Follow-up", "Yes"),
                ("Responsible Party", (rec.get("facility") or {}).get("name") or ""),
                ("Lat./Lon.", "%s N, %s W" % (dms(loc["lat"]), dms(loc["lon"])) if loc.get("lat") is not None else ""),
                ("Parish", loc.get("parish") or ""), ("Date/Time of Activity", start.strftime("%m/%d/%Y %I:%M %p")),
                ("Coastal Use Permit Number", "[if known: la-coastal-use-permits]")]
    elif body_id == "epa":
        rows = [("Suspected Violation Location", loc.get("address") or ""), ("Date of Incident", start.strftime("%m/%d/%Y")),
                ("Is this an emergency?", "No (an emergency goes to 911 and the NRC)"),
                ("Responsible Party", "Company" if (rec.get("facility") or {}).get("name") else "Unknown")]
    elif body_id == "usace":
        rows = [("Location", "attach a map; RRS needs a map or the landowner's/contractor's contact"),
                ("Anonymous", "RRS allows it without a login")]
    else:
        return []
    return ["## Form fields", "", "| Field | Value |", "|---|---|"] + ["| %s | %s |" % r for r in rows] + [""]


# ---------------------------------------------------------------- chain of custody

def render_coc(rec, samples):
    loc = rec["location"]
    L = ["# Chain-of-custody record", "",
         "Incident %s%s. One sheet per set of samples. Ink only; cross out errors with one line and initial them." % (
             rec["id"], " (SYNTHETIC)" if rec.get("synthetic") else ""), "",
         "Before sampling: pick a laboratory accredited for the analysis (`bayou:ldeq-lelap-labs`) and use its "
         "containers, preservation and hold times. At hand-off the laboratory's own custody form takes over; "
         "attach this sheet to it.", "",
         "| Item | Entry |", "|---|---|",
         "| Incident observed | %s |" % fmt_local(rec["observed"]["start_local"]),
         "| Location | %s |" % (loc.get("address") or "%s, %s" % (loc.get("lat"), loc.get("lon"))),
         "| Parish | %s |" % (loc.get("parish") or ""),
         "| Apparent source | %s |" % ((rec.get("facility") or {}).get("name") or ""),
         "| Collector (print, sign) | |", "| Witness (print, sign) | |", "| Laboratory | |", "",
         "## Samples", "",
         "| Sample ID | Date/time collected | Exact location (lat, lon) | Medium | Container / preservative | Analysis requested | Collector initials |",
         "|---|---|---|---|---|---|---|"]
    L += ["| %s-S%02d | | | | | | |" % (rec["id"], i + 1) for i in range(samples)]
    L += ["", "## Transfers", "",
          "| Relinquished by (print, sign) | Date/time | Received by (print, sign) | Date/time | Condition / seal intact? |",
          "|---|---|---|---|---|"] + ["| | | | | |"] * 4
    L += ["", "## Photos of the sampling", ""]
    L += ["- %s  sha256 %s" % (p["path"], p["sha256"]) for p in rec.get("photos", [])] or ["- (none logged)"]
    L += ["", "Keep samples in the collector's or witness's sight, or sealed and locked, at every moment until the "
          "laboratory signs for them. A gap in this record is the first thing an opposing expert looks for."]
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------- commands

def new_id(log, start_local, itype):
    base = "%s-%s" % (start_local.strftime("%Y%m%d-%H%M"), itype)
    n = 1
    while os.path.exists(incident_path(log, "%s-%d" % (base, n))):
        n += 1
    return "%s-%d" % (base, n)


def cmd_init(a):
    log = check_log_dir(a.log)
    for d in ("incidents", "evidence/originals", "evidence/share", "drafts"):
        os.makedirs(os.path.join(log, d), exist_ok=True)
    readme = os.path.join(log, "README.txt")
    if not os.path.exists(readme):
        with open(readme, "w", encoding="utf-8") as fh:
            fh.write("Incident log (bayou:incident-log). Holds names, home locations and photos: keep it private, "
                     "out of public repositories and shared drives that the observers did not agree to.\n")
    return {"log": os.path.abspath(log)}


def cmd_new(a):
    log = check_log_dir(a.log)
    if a.type not in TYPE_PHRASE:
        die("--type must be one of: %s" % ", ".join(TYPE_PHRASE))
    start = parse_local(a.start)
    end = parse_local(a.end) if a.end else None
    loc = {"lat": a.lat, "lon": a.lon, "address": a.address, "home": a.home, "source": "given"}
    if a.lat is None and a.address:
        if a.offline:
            die("--offline needs --lat/--lon")
        loc["lat"], loc["lon"], loc["geocoded_as"] = nominatim(a.address)
        loc["source"] = "geocoded (Nominatim)"
    if loc["lat"] is None:
        die("give --lat/--lon or --address")
    if not a.offline:
        try:
            p = census_parish(loc["lat"], loc["lon"])
            loc["parish"], loc["parish_fips"] = p["parish"], p["fips"]
        except SourceError as e:
            loc["parish_error"] = str(e)
    if a.parish:
        loc["parish"] = a.parish
    rec = {"id": new_id(log, start.astimezone(TZ), a.type), "synthetic": a.synthetic, "created": today(),
           "type": a.type, "emergency": a.emergency,
           "observed": {"start_local": iso(start.astimezone(TZ)), "end_local": iso(end.astimezone(TZ)) if end else None,
                        "start_utc": iso(utc(start)), "end_utc": iso(utc(end)) if end else None, "tz": "America/Chicago"},
           "location": loc, "description": a.what,
           "facility": {"name": a.facility, "ai": a.ai or [], "lat": a.source_lat, "lon": a.source_lon},
           "observer": {"name": None if a.anonymous else a.observer, "anonymous": a.anonymous or not a.observer},
           "sharing": {"scope": a.scope or "unresolved", "note": a.scope_note},
           "photos": [], "enrichment": {}, "filings": [], "followup": {}}
    save_incident(log, rec)
    out = {"id": rec["id"], "path": incident_path(log, rec["id"]), "parish": loc.get("parish")}
    if a.emergency:
        out["first"] = "Emergency: call 911 now if you have not."
    return out


def cmd_photos(a):
    log = check_log_dir(a.log)
    rec = load_incident(log, a.id)
    known = {p["sha256"] for p in rec["photos"]}
    for path in a.add or []:
        if not os.path.isfile(path):
            die("no such file: %s" % path)
        h = sha256(path)
        if h in known:
            continue
        entry = {"path": os.path.abspath(path), "sha256": h, "bytes": os.path.getsize(path),
                 "logged": datetime.datetime.now(TZ).isoformat(timespec="seconds"), "exif": exif_read(path),
                 "derivatives": []}
        if a.copy:
            dest = os.path.join(log, "evidence", "originals", "%s-%s" % (h[:12], os.path.basename(path)))
            if not os.path.exists(dest):
                shutil.copy2(path, dest)
                os.chmod(dest, 0o444)
            entry["copy"] = os.path.abspath(dest)
        rec["photos"].append(entry)
        known.add(h)
    if a.share_copy:
        for p in rec["photos"]:
            src = p.get("copy") or p["path"]
            if any(d["kind"] == "share-copy" for d in p["derivatives"]):
                continue
            dest = share_copy(src, os.path.join(log, "evidence", "share"), a.max_mb)
            p["derivatives"].append({"kind": "share-copy", "path": os.path.abspath(dest), "sha256": sha256(dest),
                                     "bytes": os.path.getsize(dest), "of": p["sha256"],
                                     "made": "metadata stripped (exiftool -all=)" + (", resized under %s MB" % a.max_mb if a.max_mb else "")})
    save_incident(log, rec)
    rows = []
    for p in rec["photos"]:
        ex = p["exif"]
        flag = None
        if ex.get("lat") is not None and rec["location"].get("lat") is not None:
            d = haversine_mi(ex["lat"], ex["lon"], rec["location"]["lat"], rec["location"]["lon"])
            if d > 0.5:
                flag = "photo GPS is %.1f mi from the logged location" % d
        rows.append({"path": p["path"], "sha256": p["sha256"], "taken": ex.get("taken"), "offset": ex.get("taken_offset"),
                     "gps": [ex.get("lat"), ex.get("lon")], "flag": flag,
                     "share_copies": [d["path"] for d in p["derivatives"] if d["kind"] == "share-copy"]})
    return {"id": rec["id"], "photos": rows}


def cmd_enrich(a):
    log = check_log_dir(a.log)
    rec = load_incident(log, a.id)
    lat, lon = rec["location"]["lat"], rec["location"]["lon"]
    fac = rec.setdefault("facility", {})
    if a.source_lat is not None:
        fac["lat"], fac["lon"] = a.source_lat, a.source_lon
    src = (fac["lat"], fac["lon"]) if fac.get("lat") is not None else None
    start = datetime.datetime.fromisoformat(rec["observed"]["start_utc"])
    end = datetime.datetime.fromisoformat(rec["observed"]["end_utc"]) if rec["observed"].get("end_utc") else start + datetime.timedelta(hours=1)
    w0, w1 = start - datetime.timedelta(hours=1), end + datetime.timedelta(hours=1)
    e = rec.setdefault("enrichment", {})
    status = {}

    def run(name, fn):
        try:
            e[name] = fn()
        except SourceError as ex:
            e[name] = {"status": "error", "error": str(ex)}
        status[name] = e[name].get("status")

    run("wind", lambda: get_wind(lat, lon, w0, w1, src, at=start))
    if not a.no_firms:
        run("firms", lambda: get_firms(src[0] if src else lat, src[1] if src else lon, start, credential("FIRMS_MAP_KEY")))
    if not a.no_air:
        run("airnow", lambda: get_airnow(lat, lon, w0, w1, credential("AIRNOW_API_KEY")))
        run("purpleair", lambda: get_purpleair(lat, lon, w0 - datetime.timedelta(hours=1), w1 + datetime.timedelta(hours=1),
                                               credential("PURPLEAIR_API_KEY")))
    e["checked"] = today()
    save_incident(log, rec)
    out = {"id": rec["id"], "status": status, "evidence": evidence_sentences(rec)}
    w = e.get("wind", {})
    if w.get("status") == "ok":
        out["wind"] = {k: w.get(k) for k in ("station", "station_name", "station_distance_mi", "observations",
                                             "nearest_to_start", "mean_from", "spread_deg",
                                             "source_to_location_bearing", "off_axis_deg", "reading")}
    if has_purpleair(rec):
        out["camra"] = CAMRA
    return out


def cmd_route(a):
    rt = load_routing()
    if a.log and a.id:
        rec = load_incident(a.log, a.id)
        itype, emergency = rec["type"], rec.get("emergency") or a.emergency
    elif a.type:
        itype, emergency = a.type, a.emergency
    else:
        die("give --log and an ID, or --type")
    return route(rt, itype, a.coastal, emergency)


def cmd_draft(a):
    log = check_log_dir(a.log)
    rec = load_incident(log, a.id)
    rt = load_routing()
    if a.body not in rt["bodies"] or a.body == "911":
        die("--body must be one of: %s" % ", ".join(b for b in rt["bodies"] if b != "911"))
    if rec["sharing"]["scope"] in ("private", "campaign"):
        die("sharing scope is '%s': this account was not cleared for an agency. Change it with the observer's "
            "agreement (edit sharing.scope) or file it yourself as your own observation." % rec["sharing"]["scope"])
    md = render_draft(rec, a.body, rt)
    p = os.path.join(log, "drafts", "%s.%s.md" % (rec["id"], a.body))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(md + "\n")
    return {"draft": p, "text": md}


def cmd_filed(a):
    log = check_log_dir(a.log)
    rec = load_incident(log, a.id)
    rec["filings"].append({"body": a.body, "date": a.date, "method": a.method, "reference": a.ref, "note": a.note})
    save_incident(log, rec)
    return {"id": rec["id"], "filings": rec["filings"]}


def cmd_followup(a):
    log = check_log_dir(a.log)
    rec = load_incident(log, a.id)
    refs = [r for r in ([f.get("reference") for f in rec["filings"]] + (a.incident or [])) if r and tnum_digits(r)]
    digits = sorted({tnum_digits(r) for r in refs})
    day0 = datetime.date.fromisoformat(rec["observed"]["start_local"][:10])
    until = min(datetime.date.today(), day0 + datetime.timedelta(days=a.days))
    fu = rec.setdefault("followup", {})
    seen = set(fu.get("seen_ids", []))
    found, errors, totals = {}, [], {}
    if digits:
        # A citizen complaint may be indexed under no AI, or one the complainant doesn't know: search statewide.
        try:
            docs, total = edms_all("", day0.isoformat(), until.isoformat())
            totals["statewide"] = total
            if len(docs) < total:
                errors.append("statewide EDMS search read %d of %d documents; shorten --days" % (len(docs), total))
            for d in docs:
                for g in digits:
                    m = match_ref(d.get("description"), g)
                    if m:
                        r = edms_row(d)
                        r["matched"] = "T-%s (%s)" % (g, m)
                        found[d["id"]] = r
        except SourceError as e:
            errors.append(str(e))
    for ai in (rec.get("facility") or {}).get("ai", []):
        try:
            docs, total = edms_all(ai, day0.isoformat(), min(datetime.date.today(), day0 + datetime.timedelta(days=max(21, a.days))).isoformat())
            totals["AI %s" % ai] = total
            for d in docs:
                r = found.get(d["id"]) or edms_row(d)
                r.setdefault("matched", None)
                for g in digits:
                    m = match_ref(d.get("description"), g)
                    if m:
                        r["matched"] = "T-%s (%s)" % (g, m)
                r.setdefault("via", [])
                r["via"] = sorted(set(r["via"]) | {"AI %s" % ai})
                r["incident_numbers"] = ["T-%s" % x for x in tnums_in(d.get("description"))]
                found[d["id"]] = r
        except SourceError as e:
            errors.append(str(e))
    new = [r for i, r in found.items() if i not in seen]
    fu.update({"checked": today(), "window": [day0.isoformat(), until.isoformat()], "refs": ["T-%s" % g for g in digits],
               "edms": sorted(found.values(), key=lambda r: r["date"]), "seen_ids": sorted(seen | set(found)),
               "edms_totals": totals, "errors": errors})
    if a.nrc:
        fu["nrc"] = nrc_near(rec["location"].get("parish"), day0, a.nrc_yes)
    save_incident(log, rec)
    return {"id": rec["id"], "refs": fu["refs"], "window": fu["window"], "totals": totals,
            "matched": [r for r in found.values() if r.get("matched")], "new_since_last": new,
            "nrc": fu.get("nrc"), "errors": errors}


def cmd_export(a):
    log = check_log_dir(a.log)
    rows = []
    for r in all_incidents(log):
        scope = r["sharing"]["scope"]
        if r.get("synthetic") and a.audience != "campaign":
            continue
        if not scope_allows(scope, a.audience):
            continue
        lat, lon = (public_coords(r) if a.audience == "public" else (r["location"].get("lat"), r["location"].get("lon")))
        rows.append({
            "id": r["id"], "type": r["type"], "start_local": r["observed"]["start_local"],
            "end_local": r["observed"].get("end_local") or "", "parish": r["location"].get("parish") or "",
            "lat": lat, "lon": lon,
            "address": r["location"].get("address") if a.audience != "public" else "",
            "observer": (r["observer"].get("name") or "anonymous") if name_visible(scope, a.audience) else "anonymous",
            "description": r["description"], "source": (r.get("facility") or {}).get("name") or "",
            "photos": len(r.get("photos", [])),
            "filed_with": "; ".join("%s %s %s" % (f["body"], f["date"], f.get("reference") or "") for f in r.get("filings", [])),
            "evidence": " ".join(evidence_sentences(r)), "synthetic": bool(r.get("synthetic"))})
    if a.format == "csv":
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=list(rows[0]) if rows else ["id"])
        w.writeheader()
        w.writerows(rows)
        return {"csv": buf.getvalue(), "count": len(rows), "audience": a.audience}
    md = ["# Incident log export (%s)" % a.audience, "",
          "%d entr%s. Entries whose sharing scope does not allow this audience are left out." % (len(rows), "y" if len(rows) == 1 else "ies"), ""]
    for r in rows:
        md += ["## %s: %s, %s" % (r["start_local"][:16].replace("T", " "), r["type"], r["parish"]), "",
               r["description"], "", "- Observer: %s" % r["observer"], "- Location: %s, %s%s" % (
                   r["lat"], r["lon"], " (rounded)" if a.audience == "public" else ""),
               "- Apparent source: %s" % (r["source"] or "not stated"), "- Filed with: %s" % (r["filed_with"] or "not yet")]
        if r["evidence"]:
            md.append("- Records: %s" % r["evidence"])
        md.append("")
    if any(has_purpleair(r) for r in all_incidents(log)):
        md += [CAMRA, ""]
    return {"markdown": "\n".join(md), "count": len(rows), "audience": a.audience}


def cmd_coc(a):
    log = check_log_dir(a.log)
    rec = load_incident(log, a.id)
    p = os.path.join(log, "drafts", "%s.chain-of-custody.md" % rec["id"])
    os.makedirs(os.path.dirname(p), exist_ok=True)
    txt = render_coc(rec, a.samples)
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(txt)
    return {"sheet": p, "text": txt}


def cmd_verify(a):
    log = check_log_dir(a.log)
    recs = [load_incident(log, a.id)] if a.id else all_incidents(log)
    out = []
    for r in recs:
        for p in r.get("photos", []):
            for path in filter(None, (p["path"], p.get("copy"))):
                ok = os.path.exists(path) and sha256(path) == p["sha256"]
                out.append({"id": r["id"], "path": path, "status": "ok" if ok else ("missing" if not os.path.exists(path) else "CHANGED")})
    return {"checked": len(out), "problems": [x for x in out if x["status"] != "ok"], "rows": out}


def cmd_list(a):
    log = check_log_dir(a.log)
    return {"incidents": [{"id": r["id"], "type": r["type"], "start": r["observed"]["start_local"],
                           "parish": r["location"].get("parish"), "scope": r["sharing"]["scope"],
                           "photos": len(r.get("photos", [])), "filed": [f["body"] for f in r.get("filings", [])],
                           "synthetic": r.get("synthetic", False)} for r in all_incidents(log)]}


# ---------------------------------------------------------------- output

def print_human(cmd, out):
    if cmd in ("draft", "coc"):
        print(out["text"])
        print("\nSaved: %s" % (out.get("draft") or out.get("sheet")))
        return
    if cmd == "export":
        print(out.get("markdown") or out.get("csv"))
        return
    if cmd == "route":
        if out["notes"]:
            for n in out["notes"]:
                print("NOTE: " + n)
        for label, ids in (("File with", out["primary"]), ("Also, or instead", out["also"])):
            for b in ids:
                d = out["bodies"][b]
                print("%-17s %s (%s)" % (label + ":", d["name"], b))
                print("%17s %s" % ("", d["how"]))
                for k in ("phones", "emails", "urls"):
                    if d.get(k):
                        print("%17s %s" % ("", ", ".join(d[k])))
                print("%17s anonymous: %s. %s" % ("", d["anonymous"], d["note"]))
                label = ""
        print("\nSource: references/complaint-routing.md (checked %s)" % load_routing()["checked"])
        return
    print(json.dumps(out, indent=1, ensure_ascii=False, default=str))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json", action="store_true", help="JSON output for every command")
    sp = ap.add_subparsers(dest="cmd", required=True)

    def logged(name, need_id=True):
        p = sp.add_parser(name)
        p.add_argument("--log", required=True, help="log directory (a campaign dossier, not this repo)")
        if need_id:
            p.add_argument("id")
        return p

    p = sp.add_parser("init")
    p.add_argument("log")
    p = logged("new", need_id=False)
    p.add_argument("--type", required=True, help=", ".join(TYPE_PHRASE))
    p.add_argument("--start", required=True, help="'YYYY-MM-DD HH:MM' Central time")
    p.add_argument("--end")
    p.add_argument("--lat", type=float)
    p.add_argument("--lon", type=float)
    p.add_argument("--address")
    p.add_argument("--parish", help="override the parish found from the coordinates")
    p.add_argument("--home", action="store_true", help="observed at the observer's home (public exports round coordinates more)")
    p.add_argument("--what", required=True, help="what was seen, smelled, heard, in the observer's words")
    p.add_argument("--observer", help="observer's name as they want it recorded")
    p.add_argument("--anonymous", action="store_true")
    p.add_argument("--scope", choices=SCOPES, help="how far the account may be shared; omitted = unresolved")
    p.add_argument("--scope-note")
    p.add_argument("--facility")
    p.add_argument("--ai", type=int, action="append", help="LDEQ AI of the apparent source (repeatable)")
    p.add_argument("--source-lat", type=float)
    p.add_argument("--source-lon", type=float)
    p.add_argument("--emergency", action="store_true")
    p.add_argument("--synthetic", action="store_true", help="test entry; never exported beyond the campaign, never filed")
    p.add_argument("--offline", action="store_true", help="skip geocoding and the parish lookup")
    p = logged("photos")
    p.add_argument("--add", nargs="+")
    p.add_argument("--share-copy", action="store_true", help="make GPS-stripped JPEG copies")
    p.add_argument("--max-mb", type=float, help="shrink share copies under this size (LDEQ form: 3)")
    p.add_argument("--copy", action="store_true", help="also keep a read-only copy of each original in the log")
    p = logged("enrich")
    p.add_argument("--source-lat", type=float)
    p.add_argument("--source-lon", type=float)
    p.add_argument("--no-firms", action="store_true")
    p.add_argument("--no-air", action="store_true")
    p = sp.add_parser("route")
    p.add_argument("--log")
    p.add_argument("id", nargs="?")
    p.add_argument("--type")
    p.add_argument("--coastal", choices=["yes", "no", "unknown"], default="unknown")
    p.add_argument("--emergency", action="store_true")
    p = logged("draft")
    p.add_argument("--body", required=True)
    p = logged("filed")
    p.add_argument("--body", required=True)
    p.add_argument("--date", required=True)
    p.add_argument("--method", choices=["phone", "form", "email", "mail", "rrs"])
    p.add_argument("--ref", help="the number the agency gave (LDEQ T-number, NRC report number)")
    p.add_argument("--note")
    p = logged("followup")
    p.add_argument("--incident", action="append", help="LDEQ incident number, e.g. T-230586 (repeatable)")
    p.add_argument("--days", type=int, default=60, help="EDMS window after the incident (default 60)")
    p.add_argument("--nrc", action="store_true", help="also list NRC reports in the parish within two days")
    p.add_argument("--nrc-yes", action="store_true", help="allow csb-nrc-hazmat to download a 10-18 MB NRC workbook")
    p = logged("export", need_id=False)
    p.add_argument("--audience", choices=["campaign", "agency", "public"], required=True)
    p.add_argument("--format", choices=["md", "csv"], default="md")
    p = logged("coc")
    p.add_argument("--samples", type=int, default=4)
    p = logged("verify", need_id=False)
    p.add_argument("id", nargs="?")
    logged("list", need_id=False)

    a = ap.parse_args(argv)
    try:
        out = globals()["cmd_" + a.cmd](a)
    except SourceError as e:
        die(str(e), 5)
    except ValueError as e:
        die(str(e))
    if a.json:
        print(json.dumps(out, indent=1, ensure_ascii=False, default=str))
    else:
        print_human(a.cmd, out)


if __name__ == "__main__":
    main()
