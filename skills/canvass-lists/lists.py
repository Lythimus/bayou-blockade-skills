#!/usr/bin/env python3
"""Walk and mailing lists of the homes near a site, ranked by distance to its boundary.

Standard library only. The homes come from parish-assessor-gis (`parcels.py homes`), either run
here or read from a saved `--json` file. Every file written holds home addresses and is for the
organizers' own use; summary.md alone has counts and no addresses.

  lists.py build --footprint site.geojson --part-field zone --radius-mi 1 --walk-mi 0.5 \\
                 --exclude-owner "APPLICANT LLC" --out ~/campaign/outreach/2026-12
  lists.py build --homes homes.json --out DIR          from a saved `parcels.py --json homes` run
  lists.py dnc --from DIR/walk-*.csv --file DIR/do-not-contact.txt
  lists.py route --route line.geojson --width-ft 50 --exclude-owner "PIPELINE LLC" \\
                 --servitudes index-rows.csv --company "PIPELINE LLC" --out ~/campaign/route-2026-12
"""
import argparse
import collections
import csv
import datetime
import importlib.util
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PARCELS = os.path.join(HERE, "..", "parish-assessor-gis", "parcels.py")
FT_PER_MI = 5280
DNC_CODES = {"DNC", "NS", "POSTED"}
RESULT_CODES = ("T = talked; NH = not home, piece left at the door; DNC = asked not to return; "
                "NS = 'no soliciting' sign; POSTED = posted land or purple paint. DNC, NS and POSTED go to "
                "do-not-contact.txt with `lists.py dnc` and drop out of every later list.")
PRIVATE_NOTE = """PRIVATE: home addresses for the organizers' own canvass and mailing.

- Keep this folder out of git, the campaign site, email and social tools, and shared drives.
- Sending a CSV to a print or mail vendor discloses it to that vendor: send only the mailing file.
- No resident names, views or descriptions go on a walk sheet. Someone who wants to help signs up on a
  separate sheet with their own contact details and consent.
- Honour do-not-contact.txt. Delete this folder when the campaign ends.
- summary.md has counts and no addresses; it is the only file here that can be shared.
"""


def load_parcels():
    spec = importlib.util.spec_from_file_location("bayou_parcels", PARCELS)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


P = load_parcels()


def die(msg, code=2):
    print("lists.py: " + msg, file=sys.stderr)
    sys.exit(code)


def in_git(path):
    try:
        r = subprocess.run(["git", "-C", path, "rev-parse", "--is-inside-work-tree"],
                           capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0 and r.stdout.strip() == "true"


def band_of(ft, bands):
    lo = 0
    for hi in bands:
        if ft <= hi * FT_PER_MI:
            return "%g-%g mi" % (lo, hi) if ft > 0 else "inside"
        lo = hi
    return ">%g mi" % lo


def read_dnc(path):
    keys = set()
    if path and os.path.exists(path):
        with open(path) as fh:
            for line in fh:
                line = line.split("#", 1)[0].strip()
                if line:
                    addr, _, unit = line.partition("|")
                    keys.add(P.door_key(addr, unit))
    return keys


def turfs(rows, size):
    """Per street (and city), in house-number order, cut into turfs of at most `size` doors.

    Within a turf the order walks up the odd side and back down the even side. Turfs are ranked by
    their nearest door, so the first turfs are the homes closest to the site.
    """
    streets = collections.defaultdict(list)
    for r in rows:
        streets[(r["street"], r.get("city") or "")].append(r)
    out = []
    for (street, city), rs in streets.items():
        rs.sort(key=lambda r: (r["number"] is None, r["number"] or 0, r["unit"] or ""))
        for i in range(0, len(rs), size):
            chunk = rs[i:i + size]
            odd = [r for r in chunk if r["number"] and r["number"] % 2]
            even = [r for r in chunk if r["number"] and not r["number"] % 2]
            none = [r for r in chunk if not r["number"]]
            order = odd + even[::-1] + none
            nums = [r["number"] for r in chunk if r["number"]]
            out.append({"street": street, "city": city, "doors": order,
                        "from": min(nums) if nums else None, "to": max(nums) if nums else None,
                        "nearest_ft": min(r["ft"] for r in chunk), "farthest_ft": max(r["ft"] for r in chunk)})
    out.sort(key=lambda t: (t["nearest_ft"], t["street"]))
    for n, t in enumerate(out, 1):
        t["id"] = "T%02d" % n
    return out


def run_homes(a):
    cmd = [sys.executable, PARCELS, "--json", "homes", "--footprint", a.footprint, "--radius-mi", str(a.radius_mi)]
    for flag, val in (("--part-field", a.part_field), ("--exclude-owner", a.exclude_owner), ("--parish", a.parish),
                      ("--addresses", a.addresses)):
        if val:
            cmd += [flag, val]
    for flag, on in (("--require-building", a.require_building), ("--owner-mail", a.owner_mail),
                     ("--owner-names", a.owner_names)):
        if on:
            cmd.append(flag)
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        die("parcels.py homes failed:\n" + r.stderr.strip(), r.returncode)
    return json.loads(r.stdout)


def cmd_build(a):
    if not a.homes and not a.footprint:
        die("give --footprint FILE (runs parcels.py homes) or --homes FILE (its saved --json output)")
    out = private_out(a)
    if a.homes:
        with open(a.homes) as fh:
            res = json.load(fh)
    else:
        res = run_homes(a)
    homes = res.get("homes") or []
    if not homes:
        die("no homes returned: %s" % "; ".join(res.get("notes") or ["empty result"]), 3)
    bands = sorted(float(x) for x in a.bands.split(","))
    radius_mi = res.get("radius_mi") or max(r["ft"] for r in homes) / FT_PER_MI
    walk_mi = min(a.walk_mi or radius_mi, radius_mi)
    parts = res.get("parts") or []
    dnc = read_dnc(a.suppress or os.path.join(out, "do-not-contact.txt"))
    kept, suppressed = [], 0
    for r in homes:
        if P.door_key(r["address"], r.get("unit")) in dnc or P.door_key(r["address"], None) in dnc:
            suppressed += 1
            continue
        r["band"] = band_of(r["ft"], bands)
        kept.append(r)
    stamp = a.date or datetime.date.today().isoformat()
    written = []

    def path(name):
        p = os.path.join(out, name)
        written.append(p)
        return p

    with open(path("README-PRIVATE.txt"), "w") as fh:
        fh.write(PRIVATE_NOTE)
    snap = dict(res, homes=homes)
    with open(path("homes-%s.json" % stamp), "w") as fh:
        json.dump(snap, fh, indent=1)

    walk = [r for r in kept if r["ft"] <= walk_mi * FT_PER_MI]
    ts = turfs(walk, a.turf_size)
    part_cols = ["ft_to_%s" % p for p in parts]
    with open(path("walk-%s.csv" % stamp), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["turf", "stop", "address", "unit", "city", "zip", "ft_to_site", "band"]
                   + (["nearest_part"] if parts else []) + part_cols + ["kind", "owner_occupied", "date", "result"])
        for t in ts:
            for n, r in enumerate(t["doors"], 1):
                w.writerow([t["id"], n, r["address"], r.get("unit") or "", r.get("city") or "", r.get("zip") or "",
                            r["ft"], r["band"]] + ([r.get("nearest_part")] if parts else [])
                           + [r["part_ft"].get(p) for p in parts]
                           + [r["kind"], {True: "yes", False: "no"}.get(r.get("owner_occupied"), ""), "", ""])

    with open(path("walk-sheets-%s.md" % stamp), "w") as fh:
        fh.write("# Walk sheets%s (%s)\n\n" % (" - " + a.label if a.label else "", stamp))
        fh.write("PRIVATE. Home addresses; organizers only. %d doors within %g mi of the site boundary, in %d turfs of "
                 "up to %d doors, nearest first.\n\n" % (len(walk), walk_mi, len(ts), a.turf_size))
        fh.write("Before you go: stay on the sidewalk and the front walk; skip any door with a 'no soliciting' or "
                 "'no trespassing' sign or purple paint, and mark it NS or POSTED; leave when asked; pieces go on the door "
                 "or under the mat, never in or on a mailbox. Results: %s\n\n" % RESULT_CODES)
        for t in ts:
            rng = ("%s-%s " % (t["from"], t["to"])) if t["from"] is not None else ""
            fh.write("## %s  %s%s%s  (%d doors, %d-%d ft from the site)\n\n" % (
                t["id"], rng, t["street"], (", " + t["city"]) if t["city"] else "", len(t["doors"]),
                t["nearest_ft"], t["farthest_ft"]))
            fh.write("| # | Address | Unit | ft | Kind | Result |\n|---|---|---|---|---|---|\n")
            for n, r in enumerate(t["doors"], 1):
                fh.write("| %d | %s | %s | %d | %s |  |\n" % (n, r["address"], r.get("unit") or "", r["ft"], r["kind"]))
            fh.write("\n")

    with open(path("mail-resident-%s.csv" % stamp), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["name", "address_line1", "address_line2", "city", "state", "zip", "ft_to_site", "band"])
        for r in kept:
            w.writerow(["Current Resident", r["address"], r.get("unit") or "", r.get("city") or "", r.get("state") or a.state,
                        r.get("zip") or "", r["ft"], r["band"]])

    aside = res.get("set_aside") or []
    if aside:
        with open(path("set-aside-%s.csv" % stamp), "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["address", "unit", "ft_to_site", "zoning", "reason", "pin"])
            for r in aside:
                w.writerow([r["address"], r.get("unit") or "", r["ft"], r.get("zone") or "", r["reason"], r.get("pin") or ""])

    absentee = 0
    if a.owner_mail and any("owner_mail" in r for r in kept):
        seen = collections.OrderedDict()
        for r in kept:
            m = r.get("owner_mail")
            if r.get("owner_occupied") is False and m:
                k = P.norm_addr(m)
                if k not in seen:
                    seen[k] = r
        absentee = len(seen)
        with open(path("mail-owners-%s.csv" % stamp), "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["name", "mailing_address_as_on_roll", "property_address", "ft_to_site", "band"])
            for r in seen.values():
                w.writerow([r.get("owner") if a.owner_names and r.get("owner") else "Property Owner",
                            r["owner_mail"], r["address"], r["ft"], r["band"]])

    def tally(key, rows):
        return collections.Counter(key(r) for r in rows)

    with open(path("summary-%s.md" % stamp), "w") as fh:
        fh.write("# Homes near the site: counts%s (%s)\n\n" % (" - " + a.label if a.label else "", stamp))
        fh.write("No addresses in this file. Public wording: \"about N homes within a quarter mile of the site "
                 "boundary (parish GIS, our count)\".\n\n")
        fh.write("- Origin: %s, %s\n- Radius: %g mi; walk list: %g mi\n" % (res.get("origin"), res.get("parish_name"), radius_mi, walk_mi))
        fh.write("- Addresses: %d (%d on do-not-contact left out)\n" % (len(kept), suppressed))
        fh.write("- Walk list: %d doors in %d turfs\n" % (len(walk), len(ts)))
        if aside:
            fh.write("- Set aside as workplaces or non-addresses (not mailed or walked; see the private set-aside file): %d\n" % len(aside))
        if absentee:
            fh.write("- Owners who mail elsewhere (one piece each, deduplicated): %d\n" % absentee)
        fh.write("\n## By distance band\n\n")
        first = {}
        for r in kept:
            first[r["band"]] = min(first.get(r["band"], r["ft"]), r["ft"])
        for k, v in sorted(tally(lambda r: r["band"], kept).items(), key=lambda kv: first[kv[0]]):
            fh.write("- %s: %d\n" % (k, v))
        if parts:
            fh.write("\n## Nearest part of the site\n\n")
            for k, v in tally(lambda r: r.get("nearest_part"), kept).most_common():
                fh.write("- %s: %d\n" % (k, v))
            for p in parts:
                fh.write("- within 0.25 mi of %s: %d\n" % (p, sum(1 for r in kept if r["part_ft"].get(p, 1e9) <= 0.25 * FT_PER_MI)))
        fh.write("\n## By ZIP (mailing pieces)\n\n")
        for k, v in sorted(tally(lambda r: str(r.get("zip") or "?"), kept).items()):
            fh.write("- %s: %d\n" % (k, v))
        fh.write("\n## What counts as a home\n\n")
        for k, v in tally(lambda r: r["kind"], kept).most_common():
            fh.write("- %s: %d\n" % (k, v))
        fh.write("\nLeft out by the source rules: %s\n" % ("; ".join("%s %d" % kv for kv in (res.get("excluded") or {}).items()) or "none"))
        fh.write("\n## Sources\n\n")
        for s in res.get("sources") or []:
            fh.write("- %s: %s [%s; %s]\n" % (s["label"], s["source_url"], s["authority"], s["vintage"]))
        for n in res.get("notes") or []:
            fh.write("- Note: %s\n" % n)
        fh.write("\nMethod: %s. Distances are edge to edge and carry tax-map error of tens of feet; say \"about\". "
                 "\"No building mapped\" rows are address points with no footprint: trailers, new homes, or a lot with "
                 "no home; the canvasser confirms at the door.\n" % res.get("method", ""))

    print("wrote %d files to %s" % (len(written), out))
    for p in written:
        print("  " + os.path.basename(p))
    print("%d addresses (%d left out on do-not-contact); walk list %d doors in %d turfs within %g mi%s"
          % (len(kept), suppressed, len(walk), len(ts), walk_mi, ("; %d absentee owners" % absentee) if absentee else ""))
    print("PRIVATE: see README-PRIVATE.txt. summary-%s.md is the only shareable file." % stamp)


def cmd_dnc(a):
    keys = read_dnc(a.file)
    added = 0
    with open(a.file, "a") as out:
        for src in a.src:
            with open(src, newline="") as fh:
                for r in csv.DictReader(fh):
                    if (r.get("result") or "").strip().upper() in DNC_CODES:
                        k = P.door_key(r["address"], r.get("unit"))
                        if k not in keys:
                            keys.add(k)
                            out.write("%s|%s  # %s %s\n" % (r["address"], r.get("unit") or "",
                                                           r["result"].strip().upper(), r.get("date") or ""))
                            added += 1
    print("added %d address(es) to %s (%d total)" % (added, a.file, len(keys)))


# ---------------------------------------------------------------- route landowners

ROUTE_NOTE = """PRIVATE: owners of record of land on a proposed route, with mailing addresses from the assessment roll.

- Keep this folder out of git, the campaign site, email and social tools, and shared drives.
- Owners who are private people are named here only so a letter can reach them. Never name them in a
  comment, post, press piece or hearing statement; write "N privately held tracts on the route".
  Heirs and co-owners in particular stay out of anything public.
- The letter informs; it never tells anyone to refuse, sign, or go onto or block the right of way.
- A letter to a mail vendor discloses names and addresses to that vendor: send only the mailing file.
- Honour do-not-contact.txt (one owner name or parish:parcel per line). Delete this folder when the campaign ends.
- summary.md has counts and no names; it is the only file here that can be shared.
"""
SERVITUDE_TYPES = re.compile(r"SERVITUDE|RIGHT[ -]OF[ -]WAY|R/W|EASEMENT|OPTION", re.I)
NOT_MAILED_KINDS = {"public body", "utility, railroad or pipeline"}
INDEX_COLS = {"date": ("date", "recorded", "recordeddate"), "instrument": ("instrument", "registry", "registrynumber"),
              "type": ("type", "doctype"), "party1": ("party 1", "party1", "grantor"),
              "party2": ("party 2", "party2", "grantee"), "description": ("description", "desc")}


def read_index_rows(path):
    """Clerk index rows exported by hand: a CSV, or the markdown table eclerks-land-index writes."""
    with open(path, newline="") as fh:
        text = fh.read()
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if lines and lines[0].lstrip().startswith("|"):
        cells = [[c.strip() for c in ln.strip().strip("|").split("|")] for ln in lines
                 if not re.match(r"^\s*\|?\s*:?-{2,}", ln)]
        header, body = [h.lower() for h in cells[0]], cells[1:]
    else:
        rows = list(csv.reader(lines))
        header, body = [h.strip().lower() for h in rows[0]], rows[1:]
    col = {}
    for k, names in INDEX_COLS.items():
        for i, h in enumerate(header):
            if h in names or h.replace("_", " ") in names:
                col[k] = i
                break
    if "party1" not in col and "party2" not in col:
        die("%s: no party columns (want 'party 1'/'party 2', as eclerks-land-index writes them)" % path)
    out = []
    for r in body:
        out.append({k: (r[i].strip() if i < len(r) else "") for k, i in col.items()})
    return out


def owner_keys(owner):
    """Search keys for an owner line: the surname for a person ("LANDRY, KEVIN" -> LANDRY), the first two words otherwise."""
    if not owner:
        return []
    keys = []
    for part in re.split(r";| & ", owner):
        part = part.strip().upper()
        if not part:
            continue
        if "," in part:
            keys.append(part.split(",", 1)[0].strip())
        else:
            keys.append(" ".join(part.split()[:2]))
    return [k for k in keys if len(k) >= 3]


def index_hits(owner, rows, company):
    """Index rows naming the company on one side and the owner's key on the other. Leads, not findings."""
    cre = re.compile(company, re.I) if company else None
    keys = owner_keys(owner)
    hits = []
    for r in rows:
        p1, p2 = r.get("party1", "").upper(), r.get("party2", "").upper()
        for a, b in ((p1, p2), (p2, p1)):
            if cre and not cre.search(a):
                continue
            if any(re.search(r"\b%s\b" % re.escape(k), b) for k in keys):
                hits.append(r)
                break
    return hits


def read_owner_dnc(path):
    keys = set()
    if path and os.path.exists(path):
        with open(path) as fh:
            for line in fh:
                line = line.split("#", 1)[0].strip()
                if line:
                    keys.add(" ".join(line.upper().split()))
    return keys


def private_out(a):
    out = os.path.abspath(os.path.expanduser(a.out))
    probe = out
    while not os.path.isdir(probe) and os.path.dirname(probe) != probe:
        probe = os.path.dirname(probe)
    if in_git(probe) and not a.allow_git:
        die("%s is inside a git work tree; lists of homes, owners and addresses stay out of git. Choose a private folder "
            "(or pass --allow-git if the folder is git-ignored and never pushed)." % out)
    os.makedirs(out, exist_ok=True)
    return out


def run_route(a):
    cmd = [sys.executable, PARCELS, "--json", "route", "--route", a.route, "--width-ft", str(a.width_ft), "--mail"]
    for flag, val in (("--within-ft", a.within_ft), ("--exclude-owner", a.exclude_owner), ("--parish", a.parish),
                      ("--parcels-file", a.parcels_file)):
        if val is not None:
            cmd += [flag, str(val)]
    for flag, on in (("--coarse", a.coarse), ("--trust-line", a.trust_line)):
        if on:
            cmd.append(flag)
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        die("parcels.py route failed:\n" + r.stderr.strip(), r.returncode)
    return json.loads(r.stdout)


def cmd_route(a):
    if not a.route and not a.saved:
        die("give --route FILE (runs parcels.py route) or --saved FILE (its saved --json output)")
    out = private_out(a)
    if a.saved:
        with open(a.saved) as fh:
            res = json.load(fh)
    else:
        res = run_route(a)
    stamp = a.date or datetime.date.today().isoformat()
    written = []

    def path(name):
        p = os.path.join(out, name)
        written.append(p)
        return p

    with open(path("README-PRIVATE.txt"), "w") as fh:
        fh.write(ROUTE_NOTE)
    with open(path("route-%s.json" % stamp), "w") as fh:
        json.dump(res, fh, indent=1)
    if a.servitudes and not a.company:
        die("--servitudes needs --company (the line owner's names): matching on surnames alone turns every act "
            "by a Landry or a Hebert into a lead")
    index = read_index_rows(a.servitudes) if a.servitudes else None
    if index and any(r.get("type") for r in index):
        index = [r for r in index if SERVITUDE_TYPES.search(r.get("type") or "")]
    dnc = read_owner_dnc(a.suppress or os.path.join(out, "do-not-contact.txt"))
    rows = [r for r in res.get("parcels") or [] if a.include_near or r["crossing_ft"] > 0]

    def dnc_hit(r):
        return (" ".join((r.get("owner") or "").upper().split()) in dnc
                or ("%s:%s" % (r.get("parish"), r.get("pin"))).upper() in dnc)

    suppressed = [r for r in rows if dnc_hit(r)]
    rows = [r for r in rows if not dnc_hit(r)]
    with open(path("parcels-%s.csv" % stamp), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["station_ft", "parish", "parcel", "owner_of_record", "kind", "flags", "crossing_ft", "acres_in_corridor",
                    "dist_ft", "parcel_acres", "last_transfer", "owner_source", "stale", "legal"])
        for r in rows:
            w.writerow([r.get("along_ft"), r.get("parish"), r.get("pin"), r.get("owner") or "", r["kind"], "; ".join(r["flags"]),
                        r["crossing_ft"], r["acres_in_corridor"], r["dist_ft"], r.get("parcel_acres"), r.get("last_transfer") or "",
                        r.get("owner_authority") or "", "yes" if r.get("stale") else "", r.get("legal") or ""])

    letters = collections.OrderedDict()
    for r in rows:
        key = (r.get("owner") or "(no owner in source)", P.norm_addr(r.get("mail") or ""))
        e = letters.setdefault(key, {"owner": r.get("owner"), "mail": r.get("mail"), "kind": r["kind"], "parcels": [],
                                     "crossing_ft": 0, "acres": 0.0, "flags": set(), "stale": False, "parishes": set()})
        e["parcels"].append("%s:%s" % (r.get("parish"), r.get("pin")))
        e["crossing_ft"] += r["crossing_ft"]
        e["acres"] += r["acres_in_corridor"]
        e["flags"] |= set(r["flags"])
        e["stale"] = e["stale"] or bool(r.get("stale"))
        e["parishes"].add(r.get("parish"))
    mailable = 0
    if res.get("coarse"):
        print("COARSE route: no landowner file written. The line is from a small-scale layer, so this is a search "
              "area; trace the alignment from the applicant's plats or alignment sheets and rerun.", file=sys.stderr)
    else:
        with open(path("landowners-%s.csv" % stamp), "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["owner_of_record", "mailing_address_as_on_roll", "kind", "mail_by_default", "parcels", "crossing_ft",
                        "acres_in_corridor", "co_ownership_flags", "owner_roll_stale", "clerk_index_rows", "notes"])
            for e in letters.values():
                send = e["kind"] not in NOT_MAILED_KINDS and bool(e["mail"]) and bool(e["owner"])
                mailable += send
                notes = []
                if e["stale"]:
                    notes.append("owner roll is a dated copy: confirm the owner before mailing")
                if set(e["flags"]) & {"ET ALS", "heirs/succession"}:
                    notes.append("possibly held in indivision: co-owners not on the roll need the Clerk's record")
                if not e["mail"]:
                    notes.append("no mailing address on the roll")
                hits = ""
                if index is not None:
                    hs = index_hits(e["owner"], index, a.company)
                    hits = "; ".join("%s %s %s" % (h.get("date", ""), h.get("type", ""), h.get("instrument", "")) for h in hs) \
                        or "none in the rows supplied"
                w.writerow([e["owner"] or "", e["mail"] or "", e["kind"], "yes" if send else "no", " ".join(e["parcels"]),
                            e["crossing_ft"], round(e["acres"], 2), "; ".join(sorted(e["flags"])),
                            "yes" if e["stale"] else "", hits, "; ".join(notes)])
        tpl = os.path.join(HERE, "templates", "landowner-letter.md")
        with open(tpl) as fh, open(path("letter-draft-%s.md" % stamp), "w") as dst:
            dst.write(fh.read().replace("{{label}}", a.label or "[project]").replace("{{date}}", stamp))

    counts = res.get("counts") or {}
    with open(path("summary-%s.md" % stamp), "w") as fh:
        fh.write("# Land on the route: counts%s (%s)\n\n" % (" - " + a.label if a.label else "", stamp))
        fh.write("No names or addresses in this file. Public wording: \"the route as drawn crosses about N privately "
                 "held tracts (parish assessor GIS, our count)\".\n\n")
        if res.get("coarse"):
            fh.write("**COARSE ROUTE.** The line came from a small-scale national layer. These are tracts within a "
                     "search area %s ft wide, not the tracts on the route.\n\n" % res.get("width_ft"))
        fh.write("- Route: %s mi (%s); corridor %s ft wide\n" % (res.get("route_mi"), res.get("route_source") or res.get("route"),
                                                               res.get("width_ft")))
        fh.write("- Tracts crossed: %s; owners: %s; flagged as possibly co-owned (ET ALS, heirs or succession): %s\n"
                 % (counts.get("parcels_crossed"), counts.get("owners_crossed"), counts.get("co_owned_crossed")))
        fh.write("- Near the corridor, not crossed: %s%s\n" % (counts.get("parcels_near"),
                                                           " (included in the private files)" if a.include_near else ""))
        if not res.get("coarse"):
            fh.write("- Letters by default: %d (public bodies, utilities and owners with no mailing address left out); "
                     "on do-not-contact: %d tract(s)\n" % (mailable, len(suppressed)))
        fh.write("\n## Crossed tracts by owner kind\n\n")
        for k, v in sorted((counts.get("by_kind") or {}).items()):
            fh.write("- %s: %d\n" % (k, v))
        fh.write("\n## Route length by parish\n\n")
        for n, c in (res.get("coverage") or {}).items():
            fh.write("- %s: %s ft, %s\n" % (n, c.get("route_ft"), c.get("status") or "parcels read"))
        fh.write("- On no parcel where parcels were read: %s ft\n" % res.get("on_no_parcel_ft"))
        if res.get("unnumbered_polygons"):
            fh.write("- Polygons with no parcel number on the route: %d (not unowned; check la-state-lands)\n"
                     % len(res["unnumbered_polygons"]))
        if index is not None:
            fh.write("\nClerk index rows used (servitude, right-of-way and option acts naming the company): %d. A landowner with no matching row is \"none in the rows supplied\", "
                     "never \"has not signed\": servitudes go unrecorded for months, and names in the index vary.\n" % len(index))
        fh.write("\n## Method and limits\n\n%s.\n\n" % res.get("method", ""))
        for h in res.get("honesty") or []:
            fh.write("- %s\n" % h)

    print("wrote %d files to %s" % (len(written), out))
    for p in written:
        print("  " + os.path.basename(p))
    print("%s tracts crossed, %s owners; %d letters by default" % (counts.get("parcels_crossed"), counts.get("owners_crossed"), mailable))
    print("PRIVATE: see README-PRIVATE.txt. summary-%s.md is the only shareable file." % stamp)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="walk sheets, walk CSV, mailing CSVs and a count summary")
    b.add_argument("--footprint", help="site GeoJSON (lon/lat); runs parcels.py homes")
    b.add_argument("--homes", help="saved `parcels.py --json homes` output instead of a live run")
    b.add_argument("--part-field", help="feature property naming the site's parts (e.g. zone)")
    b.add_argument("--radius-mi", type=float, default=1.0, help="mailing radius (default 1)")
    b.add_argument("--walk-mi", type=float, help="walk-list radius (default: the mailing radius)")
    b.add_argument("--exclude-owner", help="'|'-separated owner substrings whose buildings to leave out (the applicant)")
    b.add_argument("--parish")
    b.add_argument("--addresses", help="address file (CSV lat,lon,address[,unit,city,state,zip] or GeoJSON Points) "
                                       "for places with no registered parish layer")
    b.add_argument("--state", default="LA", help="state for mailing rows that carry none (default LA)")
    b.add_argument("--require-building", action="store_true")
    b.add_argument("--owner-mail", action="store_true", help="also write mail-owners (absentee owners at their mailing address)")
    b.add_argument("--owner-names", action="store_true", help="address mail-owners by owner of record instead of 'Property Owner'")
    b.add_argument("--out", required=True, help="private folder for the lists (refused inside a git work tree)")
    b.add_argument("--allow-git", action="store_true")
    b.add_argument("--suppress", help="do-not-contact file (default: OUT/do-not-contact.txt)")
    b.add_argument("--turf-size", type=int, default=40)
    b.add_argument("--bands", default="0.25,0.5,1", help="distance bands in miles")
    b.add_argument("--label", help="title for the sheets, e.g. 'Council hearing 12/21'")
    b.add_argument("--date", help="date stamp for file names (default today)")
    r = sub.add_parser("route", help="landowners on a pipeline or line route: private owner list, letter draft, count summary")
    r.add_argument("--route", help="centreline GeoJSON (lon/lat); runs parcels.py route")
    r.add_argument("--saved", help="saved `parcels.py --json route --mail` output instead of a live run")
    r.add_argument("--width-ft", type=float, default=50, help="corridor width (the applicant's servitude width)")
    r.add_argument("--within-ft", type=float)
    r.add_argument("--coarse", action="store_true", help="line from a small-scale layer: counts only, no owner list")
    r.add_argument("--trust-line", action="store_true", help="accept a line with long straight segments (your own trace)")
    r.add_argument("--exclude-owner", help="'|'-separated owner substrings to leave out (the pipeline company)")
    r.add_argument("--parish")
    r.add_argument("--parcels-file", help="GeoJSON of parcels with pin and owner, instead of the parish layers")
    r.add_argument("--servitudes", help="Clerk index rows exported by hand (CSV, or eclerks-land-index's markdown table)")
    r.add_argument("--company", help="regex for the company's names in those rows, e.g. 'BAYOU BRIDGE|ENERGY TRANSFER'")
    r.add_argument("--include-near", action="store_true", help="also list tracts near the corridor that it does not cross")
    r.add_argument("--out", required=True)
    r.add_argument("--allow-git", action="store_true")
    r.add_argument("--suppress", help="do-not-contact file (default: OUT/do-not-contact.txt)")
    r.add_argument("--label", help="project name for the letter and summary")
    r.add_argument("--date")
    d = sub.add_parser("dnc", help="copy DNC/NS/POSTED results from walk CSVs into the do-not-contact file")
    d.add_argument("--from", dest="src", nargs="+", required=True)
    d.add_argument("--file", required=True)
    a = ap.parse_args()
    {"build": cmd_build, "dnc": cmd_dnc, "route": cmd_route}[a.cmd](a)


if __name__ == "__main__":
    main()
