#!/usr/bin/env python3
"""Place-keyed index of stories (oral histories, folklife essays, old newspapers, hearing
testimony) for one campaign. Schema and audience rules: references/schema.md.

Stdlib only. Commands: init, add, set, list, check, render, geojson, invite.
"""
import argparse
import csv
import io
import json
import math
import re
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # the plugin folder may be a read-only snapshot
HERE = Path(__file__).resolve().parent
PLUGIN_ROOT = HERE.parents[1]
DEFAULT_DIR = "stories"
DEFAULT_NAME = DEFAULT_DIR + "/stories.csv"

COLUMNS = ["id", "place", "parish", "lat", "lon", "precision", "theme", "period", "told",
           "narrator", "narrator_role", "narrator_status", "source_kind", "source", "citation",
           "public_citation", "url", "locator", "quote", "rights", "published", "scope", "consent", "burial", "invite",
           "retrieved", "note"]
PRECISIONS = ("point", "place", "parish")
THEMES = ("fishing", "hunting", "farming", "food", "faith", "burial", "flood", "land-loss", "health",
          "industry", "labor", "displacement", "recreation", "community", "other")
NARRATOR_STATUSES = ("deceased", "public-figure", "organization", "living-private", "unknown")
# Statuses whose name may appear in public output without the narrator's own consent.
NAMEABLE = ("deceased", "public-figure", "organization")
# Kinds of source that are, by nature, told in an intentionally findable public place; `add`
# fills published=yes for them. Anything else (a zine, a diary, a family recording, a story told
# to the campaign) was not meant for wider dissemination and is published=no.
PUBLISHED_KINDS = ("oral-history", "folklife", "newspaper", "book", "archive",
                   "hearing-transcript", "comment-letter", "press")
SOURCE_KINDS = ("oral-history", "folklife", "newspaper", "book", "archive", "hearing-transcript",
                "comment-letter", "press", "other")
RECORD_KINDS = ("hearing-transcript", "comment-letter")
RIGHTS = ("public-domain", "public-record", "narrator-retains", "publisher-copyright", "unknown")
SCOPES = ("private", "campaign", "public")
AUDIENCES = {"private": SCOPES, "campaign": ("campaign", "public"), "public": ("public",)}
YESNO = ("yes", "no")
REQUIRED = ("place", "parish", "precision", "theme", "narrator_status", "source_kind", "source",
            "citation", "rights", "published", "scope", "burial", "retrieved")
QUOTE_MAX_WORDS = 50
# Words in a narrator field that are not part of anyone's name.
NAME_STOP = {"and", "the", "of", "jr", "sr", "ii", "iii", "iv", "mr", "mrs", "ms", "dr", "rev"}
DATE_RE = re.compile(r"^\d{4}(-(0[1-9]|1[0-2])(-(0[1-9]|[12]\d|3[01]))?)?$")
DAY_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$")
# granted: may be quoted and named. anonymous: may be quoted, not named.
CONSENT_RE = re.compile(r"^(none|(asked|granted|anonymous|declined) (\d{4}-\d{2}-\d{2}))$")


# ---------- files ----------

def inside_plugin(p):
    r = Path(p).resolve()
    return r == PLUGIN_ROOT or PLUGIN_ROOT in r.parents


def in_git(path):
    d = Path(path)
    while not d.exists() and d != d.parent:
        d = d.parent
    try:
        r = subprocess.run(["git", "-C", str(d), "rev-parse", "--is-inside-work-tree"],
                           capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0 and r.stdout.strip() == "true"


def find_project_root(start):
    """Nearest folder at or above start, below $HOME, that holds PROJECT.md."""
    home = Path.home().resolve()
    p = Path(start).resolve()
    for d in [p, *p.parents]:
        if d == home or home not in d.parents:
            break
        if (d / "PROJECT.md").is_file():
            return d
    return None


def index_path(arg_file, cwd=None):
    if arg_file:
        path = Path(arg_file)
    else:
        root = find_project_root(cwd or Path.cwd())
        if root is None:
            sys.exit("No PROJECT.md found here or above. Pass --file <path>, or set the project up "
                     "with bayou:project init.")
        path = root / DEFAULT_NAME
    if inside_plugin(path):
        sys.exit("%s is inside the plugin. The index holds names and places from a campaign and "
                 "goes in the user's project folder." % path)
    return path


def read_rows(path):
    with open(path, newline="", encoding="utf-8") as f:
        rdr = csv.DictReader(f)
        missing = [c for c in COLUMNS if c not in (rdr.fieldnames or [])]
        if missing:
            sys.exit("%s lacks columns: %s" % (path, ", ".join(missing)))
        return [{c: (r.get(c) or "").strip() for c in COLUMNS} for r in rdr]


def write_rows(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        for r in rows:
            w.writerow({c: r.get(c, "") for c in COLUMNS})


def next_id(rows):
    n = 0
    for r in rows:
        m = re.match(r"^S(\d+)$", r["id"])
        if m:
            n = max(n, int(m.group(1)))
    return "S%03d" % (n + 1)


# ---------- rules ----------

def words(s):
    return len(s.split())


def num(s):
    try:
        return float(s)
    except ValueError:
        return None


def hides_name(r):
    """True when public output must not name this row's narrator (schema.md): a living or
    unknown narrator whose story was not published, unless they agreed to be named."""
    if r["narrator_status"] not in ("living-private", "unknown"):
        return False
    if r["published"] == "yes":
        return False
    return not r["consent"].startswith("granted")


def name_tokens(narrator):
    toks = re.findall(r"[A-Za-z\u00C0-\u017F'-]+", narrator)
    return [x for x in toks if len(x) >= 3 and x.lower().strip("'-") not in NAME_STOP]


def public_text(r):
    """Every field the public view prints for a row whose narrator is hidden."""
    return {c: r[c] for c in ("public_citation", "quote", "source", "place", "narrator_role")}


def problems(rows):
    """(errors, warnings) as lists of strings. Rules are in references/schema.md."""
    errs, warns = [], []
    seen = set()
    for r in rows:
        rid = r["id"] or "(no id)"
        if r["id"] in seen:
            errs.append("%s: duplicate id" % rid)
        seen.add(r["id"])
        for c in REQUIRED:
            if not r[c]:
                errs.append("%s: %s is empty" % (rid, c))
        for c, allowed in (("precision", PRECISIONS), ("theme", THEMES),
                           ("narrator_status", NARRATOR_STATUSES), ("source_kind", SOURCE_KINDS),
                           ("rights", RIGHTS), ("published", YESNO), ("scope", SCOPES),
                           ("burial", YESNO),
                           ("invite", YESNO)):
            if r[c] and r[c] not in allowed:
                errs.append("%s: %s %r is not one of %s" % (rid, c, r[c], ", ".join(allowed)))
        if not r["url"] and not r["locator"]:
            errs.append("%s: give a url or a locator" % rid)
        if r["quote"] and words(r["quote"]) > QUOTE_MAX_WORDS:
            errs.append("%s: quote is %d words; keep it to %d and link the source" %
                        (rid, words(r["quote"]), QUOTE_MAX_WORDS))
        if hides_name(r) and r["narrator"] and not r["narrator_role"]:
            errs.append("%s: an unpublished story's living or unknown narrator needs "
                        "narrator_role, which public output uses in place of the name" % rid)
        if r["published"] == "no" and r["scope"] == "public" and not (
                r["consent"].startswith("granted") or r["consent"].startswith("anonymous")):
            errs.append("%s: an unpublished story (zine, diary, family recording, told to us) "
                        "goes public only with the teller's permission: consent granted or "
                        "anonymous" % rid)
        if r["consent"] and not CONSENT_RE.match(r["consent"]):
            errs.append("%s: consent %r should be none, or asked/granted/declined YYYY-MM-DD" %
                        (rid, r["consent"]))
        for c in ("told",):
            if r[c] and not DATE_RE.match(r[c]):
                errs.append("%s: %s %r is not YYYY, YYYY-MM or YYYY-MM-DD" % (rid, c, r[c]))
        if r["retrieved"] and not DAY_RE.match(r["retrieved"]):
            errs.append("%s: retrieved %r is not YYYY-MM-DD" % (rid, r["retrieved"]))
        lat, lon = num(r["lat"]), num(r["lon"])
        if (r["lat"] or r["lon"]) and (lat is None or lon is None or not -90 <= lat <= 90
                                       or not -180 <= lon <= 180):
            errs.append("%s: lat/lon %r,%r are not decimal degrees" % (rid, r["lat"], r["lon"]))
        if r["precision"] == "parish" and (r["lat"] or r["lon"]):
            warns.append("%s: precision is parish but coordinates are set; they imply a finer "
                         "location than the source gives" % rid)
        if r["source_kind"] in RECORD_KINDS and r["rights"] and r["rights"] != "public-record":
            errs.append("%s: %s rows are public-record" % (rid, r["source_kind"]))
        if r["burial"] == "yes" and r["scope"] == "public" and (r["lat"] or r["lon"]):
            warns.append("%s: burial row is public and has coordinates; public output drops them "
                         "and shows the parish only" % rid)
        if r["burial"] == "yes" and r["theme"] != "burial":
            warns.append("%s: burial is yes but theme is %s" % (rid, r["theme"]))
        if r["scope"] == "public" and r["rights"] == "unknown":
            warns.append("%s: public row with unknown rights; read the item's rights statement" %
                         rid)
        if r["scope"] == "public" and hides_name(r):
            if not r["public_citation"]:
                errs.append("%s: public row whose narrator is not named needs public_citation, a "
                            "citation without their name (public output prints it in place of "
                            "citation)" % rid)
            for tok in name_tokens(r["narrator"]):
                pat = re.compile(r"(?<![A-Za-z])%s(?![A-Za-z])" % re.escape(tok), re.I)
                for c, val in public_text(r).items():
                    if pat.search(val):
                        errs.append("%s: %s contains %r from the narrator's name; public output "
                                    "would identify them" % (rid, c, tok))
        if r["burial"] == "yes" and r["scope"] == "public" and r["place"]:
            for c in ("citation", "public_citation"):
                if r["place"].lower() in r[c].lower():
                    warns.append("%s: burial row's %s repeats the place; public output withholds "
                                 "the place" % (rid, c))
        if r["consent"].startswith("declined") and r["invite"] == "yes":
            errs.append("%s: consent declined, so invite cannot be yes" % rid)
    return errs, warns


def name_shown(r):
    """The name public output may print for this row's narrator, or None."""
    if not r["narrator"]:
        return None
    if not hides_name(r):
        return r["narrator"]
    return None


def view(r, audience):
    """A copy of row r as the audience may see it (schema.md, 'How each audience sees a row')."""
    v = dict(r)
    if audience != "public":
        v["who"] = r["narrator"] or r["narrator_role"] or "unnamed"
        return v
    v["who"] = name_shown(r) or r["narrator_role"] or "unnamed"
    v["narrator"] = name_shown(r) or ""
    for c in ("consent", "invite", "note"):
        v[c] = ""
    if hides_name(r) or (r["burial"] == "yes" and r["public_citation"]):
        # The full citation and locator often carry the speaker's name or the place.
        v["citation"] = r["public_citation"]
        v["locator"] = ""
    if r["burial"] == "yes":
        v["place"] = "%s Parish (place withheld)" % r["parish"]
        v["lat"] = v["lon"] = ""
        v["precision"] = "parish"
        # A quote or locator can describe where the graves are.
        v["quote"] = v["locator"] = ""
    elif r["lat"] and r["lon"]:
        v["lat"] = "%.2f" % float(r["lat"])
        v["lon"] = "%.2f" % float(r["lon"])
    return v


def visible(rows, audience):
    return [view(r, audience) for r in rows if r["scope"] in AUDIENCES[audience]]


# ---------- geometry ----------

def haversine_km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371.0088 * math.asin(math.sqrt(a))


def load_rings(path):
    """Outer and inner rings of every polygon in a GeoJSON file, as lists of (lon, lat)."""
    g = json.loads(Path(path).read_text(encoding="utf-8"))
    geoms = []

    def walk(o):
        t = o.get("type")
        if t == "FeatureCollection":
            for f in o["features"]:
                walk(f)
        elif t == "Feature":
            walk(o["geometry"])
        elif t == "Polygon":
            geoms.append(o["coordinates"])
        elif t == "MultiPolygon":
            geoms.extend(o["coordinates"])
        elif t == "GeometryCollection":
            for x in o["geometries"]:
                walk(x)
    walk(g)
    if not geoms:
        sys.exit("%s holds no Polygon or MultiPolygon" % path)
    return geoms


def _inside(x, y, ring):
    c = False
    n = len(ring)
    for i in range(n):
        x1, y1 = ring[i][:2]
        x2, y2 = ring[(i + 1) % n][:2]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            c = not c
    return c


def footprint_km(lat, lon, polys):
    """Edge-to-point distance in km from a point to a footprint; 0 inside it.
    Local equirectangular projection: good to well under 1% at the scale of a parish."""
    kx = 111.32 * math.cos(math.radians(lat))
    ky = 110.57
    best = None
    for poly in polys:
        if _inside(lon, lat, poly[0]) and not any(_inside(lon, lat, h) for h in poly[1:]):
            return 0.0
        for ring in poly:
            for i in range(len(ring) - 1):
                ax, ay = (ring[i][0] - lon) * kx, (ring[i][1] - lat) * ky
                bx, by = (ring[i + 1][0] - lon) * kx, (ring[i + 1][1] - lat) * ky
                dx, dy = bx - ax, by - ay
                L = dx * dx + dy * dy
                t = 0.0 if L == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / L))
                d = math.hypot(ax + t * dx, ay + t * dy)
                best = d if best is None else min(best, d)
    return best


def distance_fn(a):
    if a.site and a.footprint:
        sys.exit("Give --site or --footprint, not both")
    if a.site:
        try:
            slat, slon = (float(x) for x in a.site.split(","))
        except ValueError:
            sys.exit("--site wants lat,lon")
        return lambda lat, lon: haversine_km(lat, lon, slat, slon), "from the site point"
    if a.footprint:
        polys = load_rings(a.footprint)
        return lambda lat, lon: footprint_km(lat, lon, polys), "from the site boundary"
    return None, ""


# ---------- commands ----------

def cmd_init(a):
    path = index_path(a.file)
    if path.exists():
        sys.exit("%s already exists" % path)
    write_rows(path, [])
    print("Created %s" % path)
    return 0


FIELD_ARGS = [c for c in COLUMNS if c != "id"]


def row_from_args(a, base=None):
    r = dict(base) if base else {c: "" for c in COLUMNS}
    for c in FIELD_ARGS:
        v = getattr(a, c, None)
        if v is not None:
            r[c] = v.strip()
    return r


def cmd_add(a):
    path = index_path(a.file)
    rows = read_rows(path) if path.exists() else []
    r = row_from_args(a)
    if not r["burial"]:
        r["burial"] = "no"
    if not r["published"] and r["source_kind"] in PUBLISHED_KINDS:
        r["published"] = "yes"
    if not r["precision"]:
        r["precision"] = "place" if r["lat"] else "parish"
    r["id"] = next_id(rows)
    errs, warns = problems(rows + [r])
    mine = [e for e in errs if e.startswith(r["id"] + ":")]
    if mine:
        sys.exit("Not added:\n  " + "\n  ".join(mine))
    rows.append(r)
    write_rows(path, rows)
    print("Added %s to %s" % (r["id"], path))
    for w in warns:
        if w.startswith(r["id"] + ":"):
            print("warning: " + w)
    return 0


def cmd_set(a):
    path = index_path(a.file)
    rows = read_rows(path)
    for i, r in enumerate(rows):
        if r["id"] == a.id:
            new = row_from_args(a, r)
            rank = {s: i for i, s in enumerate(SCOPES)}
            if rank.get(new["scope"], 0) > rank.get(r["scope"], 0) and not a.note:
                sys.exit("Widening scope from %s to %s needs --note saying why" %
                         (r["scope"], new["scope"]))
            rows[i] = new
            errs, _ = problems(rows)
            mine = [e for e in errs if e.startswith(a.id + ":")]
            if mine:
                sys.exit("Not changed:\n  " + "\n  ".join(mine))
            write_rows(path, rows)
            print("Updated %s" % a.id)
            return 0
    sys.exit("No row %s" % a.id)


def select(rows, a):
    out = rows
    if getattr(a, "theme", None):
        out = [r for r in out if r["theme"] == a.theme]
    if getattr(a, "parish", None):
        out = [r for r in out if r["parish"].lower() == a.parish.lower()]
    return out


def cmd_list(a):
    rows = select(read_rows(index_path(a.file)), a)
    w = csv.writer(sys.stdout)
    w.writerow(["id", "place", "parish", "theme", "narrator_status", "source_kind", "scope"])
    for r in rows:
        w.writerow([r[c] for c in ("id", "place", "parish", "theme", "narrator_status",
                                   "source_kind", "scope")])
    return 0


def md(s):
    return s.replace("|", "\\|").replace("\n", " ")


def with_distance(rows, fn):
    for r in rows:
        r["_km"] = None
        if fn and r["lat"] and r["lon"]:
            r["_km"] = fn(float(r["lat"]), float(r["lon"]))
    return rows


def render(rows, audience, fn=None, how=""):
    rows = with_distance(visible(rows, audience), fn)
    groups = {}
    for r in rows:
        groups.setdefault((r["place"], r["parish"]), []).append(r)

    def key(item):
        ks = [r["_km"] for r in item[1] if r["_km"] is not None]
        return (min(ks) if ks else float("inf"), item[0][1], item[0][0])

    title = {"private": "Story index (private: every row, names as written)",
             "campaign": "Story index (campaign view)",
             "public": "Story index (public view)"}[audience]
    out = io.StringIO()
    out.write("# %s\n\n" % title)
    out.write("%d %s about %d %s." % (len(rows), "passage" if len(rows) == 1 else "passages",
                                      len(groups), "place" if len(groups) == 1 else "places"))
    if fn:
        out.write(" Distances are %s." % how)
    out.write("\n\n")
    if audience == "public":
        out.write("Stories from personal sources appear only as their tellers allowed. "
                  "Burial places are given by parish only. Quotes are short; follow the link for "
                  "the whole source.\n\n")
    for (place, parish), rs in sorted(groups.items(), key=key):
        ks = [r["_km"] for r in rs if r["_km"] is not None]
        dist = " (%.1f km %s)" % (min(ks), how) if ks else ""
        out.write("## %s, %s Parish%s\n\n" % (place, parish, dist))
        for r in sorted(rs, key=lambda r: (r["period"] or r["told"], r["id"])):
            when = r["period"] or r["told"] or "date unknown"
            out.write("- **%s** · %s · %s, %s" % (r["id"], r["theme"], md(r["who"]), when))
            if r["quote"]:
                out.write(": \u201c%s\u201d" % md(r["quote"]))
            cite = md(r["citation"])
            if r["locator"]:
                cite += ", " + md(r["locator"])
            link = " [source](%s)" % r["url"] if r["url"] else ""
            out.write("\n  %s.%s Rights: %s. Retrieved %s.\n" % (cite, link, r["rights"],
                                                                 r["retrieved"]))
        out.write("\n")
    return out.getvalue()


def out_dir(a):
    if a.out:
        d = Path(a.out)
    else:
        d = index_path(a.file).parent
    if inside_plugin(d):
        sys.exit("%s is inside the plugin" % d)
    return d


def cmd_render(a):
    rows = read_rows(index_path(a.file))
    errs, _ = problems(rows)
    if errs:
        sys.exit("Fix these first (stories.py check):\n  " + "\n  ".join(errs))
    fn, how = distance_fn(a)
    text = render(rows, a.audience, fn, how)
    if a.stdout:
        sys.stdout.write(text)
        return 0
    name = {"private": "STORIES-private.md", "campaign": "STORIES.md",
            "public": "STORIES-public.md"}[a.audience]
    d = out_dir(a)
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_text(text, encoding="utf-8")
    print("Wrote %s" % (d / name))
    return 0


def geojson(rows, fn=None, how=""):
    feats = []
    for r in with_distance(visible(rows, "public"), fn):
        if not (r["lat"] and r["lon"]):
            continue
        props = {k: r[k] for k in ("id", "place", "parish", "theme", "period", "told", "who",
                                   "source_kind", "source", "citation", "url", "locator", "quote",
                                   "rights", "precision")}
        if r["_km"] is not None:
            props["km_" + ("boundary" if "boundary" in how else "site")] = round(r["_km"], 2)
        feats.append({"type": "Feature", "properties": props,
                      "geometry": {"type": "Point",
                                   "coordinates": [float(r["lon"]), float(r["lat"])]}})
    return {"type": "FeatureCollection", "features": feats}


def cmd_geojson(a):
    rows = read_rows(index_path(a.file))
    errs, _ = problems(rows)
    if errs:
        sys.exit("Fix these first (stories.py check):\n  " + "\n  ".join(errs))
    fn, how = distance_fn(a)
    d = out_dir(a)
    d.mkdir(parents=True, exist_ok=True)
    p = d / "stories-public.geojson"
    g = geojson(rows, fn, how)
    p.write_text(json.dumps(g, indent=1, ensure_ascii=False), encoding="utf-8")
    print("Wrote %s (%d points, public view)" % (p, len(g["features"])))
    return 0


INVITE_COLUMNS = ["id", "narrator", "narrator_role", "narrator_status", "place", "parish",
                  "source", "citation", "url", "consent", "note"]


def cmd_invite(a):
    rows = read_rows(index_path(a.file))
    d = out_dir(a)
    if in_git(d):
        sys.exit("%s is inside a git work tree. invite.csv is a list of named people; write it to "
                 "the campaign's private folder (--out)." % d)
    d.mkdir(parents=True, exist_ok=True)
    pick = [r for r in rows if r["invite"] == "yes" and not r["consent"].startswith("declined")]
    p = d / "invite.csv"
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=INVITE_COLUMNS)
        w.writeheader()
        for r in pick:
            w.writerow({c: r[c] for c in INVITE_COLUMNS})
    print("Wrote %s (%d people). Private: keep it out of shared folders, the site source and "
          "any public draft." % (p, len(pick)))
    return 0


def cmd_check(a):
    rows = read_rows(index_path(a.file))
    errs, warns = problems(rows)
    for e in errs:
        print("error: " + e)
    for w in warns:
        print("warning: " + w)
    print("%d rows, %d errors, %d warnings" % (len(rows), len(errs), len(warns)))
    return 1 if errs else 0


def build_parser():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    def with_file(p):
        p.add_argument("--file", help="index CSV (default: <project root>/%s)" % DEFAULT_NAME)
        return p

    def with_fields(p):
        for c in FIELD_ARGS:
            opt = "--" + c.replace("_", "-")
            choices = {"precision": PRECISIONS, "theme": THEMES,
                       "narrator_status": NARRATOR_STATUSES, "source_kind": SOURCE_KINDS,
                       "rights": RIGHTS, "published": YESNO, "scope": SCOPES,
                       "burial": YESNO, "invite": YESNO}.get(c)
            p.add_argument(opt, dest=c, choices=choices)
        return p

    def with_site(p):
        p.add_argument("--site", help="lat,lon of the site, for distances")
        p.add_argument("--footprint", help="site footprint GeoJSON (parish-assessor-gis), for "
                                           "edge distances")
        p.add_argument("--out", help="folder to write to (default: the index's folder)")
        return p

    p = with_file(sub.add_parser("init", help="create an empty index"))
    p.set_defaults(fn=cmd_init)
    with_fields(with_file(sub.add_parser("add", help="add a row"))).set_defaults(fn=cmd_add)
    p = with_fields(with_file(sub.add_parser("set", help="change fields of a row")))
    p.add_argument("id")
    p.set_defaults(fn=cmd_set)
    p = with_file(sub.add_parser("list", help="CSV summary"))
    p.add_argument("--theme", choices=THEMES)
    p.add_argument("--parish")
    p.set_defaults(fn=cmd_list)
    p = with_site(with_file(sub.add_parser("render", help="place-keyed Markdown index")))
    p.add_argument("--audience", choices=tuple(AUDIENCES), default="campaign")
    p.add_argument("--stdout", action="store_true")
    p.set_defaults(fn=cmd_render)
    p = with_site(with_file(sub.add_parser("geojson", help="public-view points")))
    p.set_defaults(fn=cmd_geojson)
    p = with_file(sub.add_parser("invite", help="private list of narrators to invite"))
    p.add_argument("--out", help="private folder (not a git work tree)")
    p.set_defaults(fn=cmd_invite)
    with_file(sub.add_parser("check", help="validate; exit 1 on errors")).set_defaults(fn=cmd_check)
    return ap


def main(argv=None):
    a = build_parser().parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
