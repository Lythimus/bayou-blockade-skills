#!/usr/bin/env python3
"""RIBITS mitigation banks, ILF programs and credit ledgers at a point.

Two subcommands:

  point   Banks and ILF programs whose service areas cover one or more points, from EPA's NEPAssist
          copy of RIBITS (no consent banner, no key). It carries no credit figures.
  ledger  Parse the text of a RIBITS "Find Credits" result page (saved after a person accepted the
          RIBITS banner) into one row per bank and credit classification, with totals by habitat.

Standard library only. Exit codes: 0 ok; 2 a source failed; 3 the ledger had rows it could not parse.
"""
import argparse
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

# EPA republishes the RIBITS GeoJSON feed nightly for NEPAssist. The ejscreen host serves the same
# MapServer; it did not respond on 2026-12-04, so it is only a fallback.
MIRRORS = [
    "https://geopub.epa.gov/ArcGIS/rest/services/NEPAssist/RIBITS/MapServer",
    "https://ejscreen.epa.gov/ArcGIS/rest/services/NEPAssist/RIBITS/MapServer",
]
BANK_SA_LAYER = 6
BANK_STATUS_LAYERS = (2, 3, 4)  # approved; pending; sold-out, suspended, terminated or withdrawn
ILF_LAYERS = (9, 10, 11)        # same three statuses, as service-area polygons
WBD_HUC8 = "https://hydro.nationalmap.gov/arcgis/rest/services/wbd/MapServer/4/query"
RANKS = ("Primary", "Secondary", "Tertiary")
UA = "bayou-ribits/1.0 (public-records research)"


class SourceError(Exception):
    pass


def http_json(url, params, timeout=60):
    full = url + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(full, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.load(r)
    except (urllib.error.URLError, TimeoutError, ValueError, OSError) as e:
        raise SourceError(f"{url}: {e}") from e
    if isinstance(data, dict) and "error" in data:
        raise SourceError(f"{url}: {data['error']}")
    return data


def mirror_query(layer, params):
    errors = []
    for base in MIRRORS:
        try:
            return http_json(f"{base}/{layer}/query", {**params, "f": "json"}), base
        except SourceError as e:
            errors.append(str(e))
    raise SourceError("; ".join(errors))


def point_params(lat, lon, fields):
    return {"geometry": f"{lon},{lat}", "geometryType": "esriGeometryPoint", "inSR": 4326,
            "spatialRel": "esriSpatialRelIntersects", "outFields": fields, "returnGeometry": "false"}


def rank_of(sa_name):
    first = (sa_name or "").split(" ", 1)[0]
    return first if first in RANKS else "unstated"


def huc8_at(lat, lon):
    try:
        d = http_json(WBD_HUC8, {**point_params(lat, lon, "huc8,name"), "f": "json"})
    except SourceError:
        return None
    feats = d.get("features") or []
    return feats[0]["attributes"] if feats else None


def point_report(lat, lon):
    sa, base = mirror_query(BANK_SA_LAYER, point_params(lat, lon, "SRV_ARA_NM,BANK_ID"))
    by_bank = {}
    for f in sa.get("features", []):
        a = f["attributes"]
        by_bank.setdefault(a["BANK_ID"], []).append(a["SRV_ARA_NM"])
    banks = {}
    if by_bank:
        ids = ",".join(str(i) for i in sorted(by_bank))
        for layer in BANK_STATUS_LAYERS:
            d, _ = mirror_query(layer, {"where": f"BANK_ID IN ({ids})", "returnGeometry": "false",
                                        "outFields": "BANK_ID,BANK_NAME,BANK_STATUS,BANK_TYPE,KIND_OF_BANK,RIBITS_URL_TO_BANK"})
            for f in d.get("features", []):
                a = f["attributes"]
                banks[a["BANK_ID"]] = {"bank_id": a["BANK_ID"], "name": a["BANK_NAME"], "status": a["BANK_STATUS"],
                                       "bank_type": a["BANK_TYPE"], "kind": a["KIND_OF_BANK"],
                                       "url": a["RIBITS_URL_TO_BANK"]}
    out_banks, unresolved = [], []
    for bid, names in sorted(by_bank.items()):
        sas = [{"name": n, "rank": rank_of(n)} for n in sorted(set(names))]
        if bid in banks:
            out_banks.append({**banks[bid], "service_areas": sas})
        else:
            # A service-area polygon whose bank has no point record in any status layer: report it
            # rather than let the status join drop it.
            unresolved.append({"bank_id": bid, "service_areas": sas})
    ilf = []
    for layer in ILF_LAYERS:
        d, _ = mirror_query(layer, point_params(
            lat, lon, "PROGRAM_ID,PROGRAM_NAME,SERVICE_AREA_NAME,PROGRAM_STATUS,PROGRAM_TYPE,RIBITS_URL_TO_PROGRAM"))
        for f in d.get("features", []):
            a = f["attributes"]
            ilf.append({"program_id": a["PROGRAM_ID"], "name": a["PROGRAM_NAME"],
                        "service_area": a["SERVICE_AREA_NAME"], "status": a["PROGRAM_STATUS"],
                        "program_type": a["PROGRAM_TYPE"], "url": a["RIBITS_URL_TO_PROGRAM"]})
    return {"lat": lat, "lon": lon, "huc8": huc8_at(lat, lon), "mirror": base,
            "banks": out_banks, "unresolved_bank_ids": unresolved, "ilf_programs": ilf}


def approved_names(rep):
    return sorted({b["name"] for b in rep["banks"] if b["status"] == "Approved"})


def print_point(reports):
    print("No credit figures: the EPA copy of RIBITS lists who serves a point, not what they have to sell.")
    print("A bank with zero credits looks the same here as one with hundreds. Use Find Credits + `ledger`.")
    print(f"Source: {reports[0]['mirror']} (EPA's nightly copy; it can lag RIBITS)\n")
    for rep in reports:
        h = rep["huc8"]
        print(f"== {rep['lat']}, {rep['lon']}  HUC-8 {h['huc8']} {h['name']}" if h else
              f"== {rep['lat']}, {rep['lon']}  HUC-8 not checked (WBD failed)")
        appr = [b for b in rep["banks"] if b["status"] == "Approved"]
        other = [b for b in rep["banks"] if b["status"] != "Approved"]
        print(f"  Approved banks: {len(appr)}")
        for b in appr:
            sas = "; ".join(s["name"] for s in b["service_areas"])
            print(f"    {b['name']} [{b['bank_id']}] {b['bank_type']}, {b['kind']} | {sas}")
        if other:
            print(f"  Not approved: {len(other)}")
            for b in other:
                print(f"    {b['name']} [{b['bank_id']}] {b['status']} | "
                      + "; ".join(s["name"] for s in b["service_areas"]))
        if rep["unresolved_bank_ids"]:
            print("  Service area with no bank record in the copy (status unknown; check on RIBITS):")
            for u in rep["unresolved_bank_ids"]:
                print(f"    bank id {u['bank_id']} | " + "; ".join(s["name"] for s in u["service_areas"]))
        print(f"  ILF programs: {len(rep['ilf_programs'])}")
        for p in rep["ilf_programs"]:
            print(f"    {p['name']} [{p['program_id']}] {p['service_area']} | {p['status']}")
        print()
    if len(reports) > 1:
        sets = [(tuple(approved_names(r)), tuple(sorted({p['name'] + ' / ' + p['service_area']
                                                          for p in r['ilf_programs']}))) for r in reports]
        if all(s == sets[0] for s in sets):
            print("Same approved banks and ILF programs at every point.")
        else:
            print("The approved bank or ILF sets DIFFER between points; run Find Credits at each.")


# ---------------------------------------------------------------- ledger parsing

NUM = r"-?(?:\d[\d,]*(?:\.\d+)?|\.\d+)"
CREDIT_TYPES = ("Wetland", "Stream", "Species", "Group", "NRDA", "Buffer", "Water Quality", "Other")
ROW_TYPES = ("ILF Program", "ILF Site", "Bank", "Umbrella Site", "NRDA Site", "BLM Site")
JURISDICTIONS = ("Federal and State", "Federal", "State", "Tribal")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE = re.compile(r"\(?\b\d{3}\)?[ .-]?\d{3}[ .-]\d{4}\b")
HEADER_FIELDS = {
    "Latitude": "lat", "Longitude": "lon", "State": "state", "County": "county",
    "8-digit Hydrologic Unit Code": "huc8", "USACE District": "usace_district",
}


def results_lines(text):
    """The Available Credits table and the header above it. Everything from the contact table on is
    dropped, so sponsor names, emails and phone numbers never reach the output."""
    # Any one marker ends the table, so a renamed heading alone doesn't let contact rows through.
    # The download link above the results also says "Contact Information"; it is not a whole line.
    cuts = [m.start() for m in (re.search(r"^\s*Contact Information\s*$", text, re.M),
                                re.search(r"^\s*Type Name Sponsor\b", text, re.M)) if m]
    if cuts:
        text = text[:min(cuts)]
    return [ln.strip() for ln in text.splitlines()]


def parse_header(lines):
    head = {"timestamp": None, "criteria": []}
    in_criteria = False
    for ln in lines:
        if ln.startswith("Type Name Service Area"):
            break
        m = re.match(r"^(\d{1,2}/\d{1,2}/\d{4}, \d{1,2}:\d{2}:\d{2} [AP]M)$", ln)
        if m:
            head["timestamp"] = m.group(1)
        if ":" in ln:
            k, v = ln.split(":", 1)
            if k.strip() in HEADER_FIELDS and v.strip():
                head[HEADER_FIELDS[k.strip()]] = v.strip()
        if ln.startswith("Search Criteria for"):
            in_criteria = True
            continue
        if in_criteria and ln and ln != "Available Credits":
            head["criteria"].append(ln)
    return head


def _match_prefix(s, options):
    for o in sorted(options, key=len, reverse=True):
        if s == o or s.startswith(o + " "):
            return o, s[len(o):].lstrip()
    return None, s


def _heuristic_service_area(rest):
    """Service area when the mirror gave no names: 'Primary (…)' to the matching paren, or a rank
    phrase up to the credit-type word."""
    if not rest.split(" ", 1)[0] in RANKS:
        return None, rest
    if rest.split(" ", 1)[1:2] and rest.split(" ", 1)[1].startswith("("):
        depth = 0
        for i, ch in enumerate(rest):
            depth += ch == "("
            depth -= ch == ")"
            if ch == ")" and depth == 0:
                return rest[:i + 1], rest[i + 1:].lstrip()
        return None, rest
    m = re.match(r"^(.*?) (%s)( |$)" % "|".join(map(re.escape, CREDIT_TYPES)), rest)
    return (m.group(1), rest[len(m.group(1)):].lstrip()) if m else (None, rest)


def parse_row(line, names, service_areas):
    rtype, rest = _match_prefix(line, ROW_TYPES)
    if not rtype:
        return None
    name, rest = _match_prefix(rest, names)
    if not name and rtype == "Bank":
        m = re.match(r"^(.*?) (?=(?:%s)\b)" % "|".join(RANKS), rest)
        if m:
            name, rest = m.group(1), rest[len(m.group(1)):].lstrip()
    if not name:
        return {"unparsed": line}
    sa, rest2 = _match_prefix(rest, service_areas.get(name, ()))
    if not sa:
        sa, rest2 = _heuristic_service_area(rest)
    if not sa:
        return {"unparsed": line}
    ctype, rest3 = _match_prefix(rest2, CREDIT_TYPES)
    if not ctype:
        return {"unparsed": line}
    # The classification runs to the first numeric token. A classification that itself contains a
    # number would be split there; none seen so far, and the raw figure list shows it if one appears.
    m = re.match(r"^(?P<cls>.*?)\s+(?P<nums>%s(?:\s+%s)*)(?:\s+(?P<tail>\S.*))?$" % (NUM, NUM), rest3)
    if m:
        cls, nums, tail = m.group("cls"), m.group("nums"), (m.group("tail") or "")
    else:
        # No figure (an ILF program with no advance credits shown): split at a jurisdiction word.
        cls, nums, tail = rest3, "", ""
        jm = re.search(r"\s(%s)(\s|$)" % "|".join(map(re.escape, JURISDICTIONS)), rest3)
        if jm:
            cls, tail = rest3[:jm.start()], rest3[jm.start():].strip()
    figures = [float(n.replace(",", "")) for n in nums.split()] if nums else []
    jur, method = None, tail
    for j in JURISDICTIONS:
        if tail == j or tail.startswith(j + " "):
            jur, method = j, tail[len(j):].lstrip()
            break
    return {"type": rtype, "name": name, "service_area": sa, "credit_type": ctype,
            "classification": cls, "figures": figures, "jurisdiction": jur, "method": method or None}


def habitat_key(label):
    """'Fresh Marsh - LDENR - Non EFH' and 'Fresh Marsh - DCE - Non-EFH' -> ('fresh marsh', True).
    The flag says only that the label carries LDENR/DCE. Such rows can still show jurisdiction
    "Federal", so it is not read as "state credits"."""
    parts = [p.strip() for p in label.split(" - ")]
    state = any(p in ("LDENR", "DCE", "LDNR", "DNR") for p in parts)
    core = [p for p in parts if p not in ("LDENR", "DCE", "LDNR", "DNR", "EFH", "Non EFH", "Non-EFH")]
    return " - ".join(core).casefold(), state


def sa_habitat(sa):
    m = re.match(r"^\w+ \((.*)\)$", sa)
    return habitat_key(m.group(1)) if m else None


def coverage_flag(classification, sas):
    """How the service areas covering the point relate to a credit classification.
    generic: a plain service area ('Primary Service Area') covers the point.
    matched: a habitat service area with the same habitat and the same LDENR/DCE marking.
    habitat-only: same habitat, the other marking. no-match: no covering area names this habitat.
    RIBITS prints every ledger row under every covering area; whether it scopes sales by these
    names is not established, so this is a flag to report, never a filter."""
    keys = [sa_habitat(s) for s in sas]
    if any(k is None for k in keys):
        return "generic"
    hab, state = habitat_key(classification)
    if (hab, state) in keys:
        return "matched"
    if any(k[0] == hab for k in keys):
        return "habitat-only"
    return "no-match"


def figure_of(row):
    return row["figures"][0] if row["figures"] else None


def build_ledger(text, names, service_areas):
    lines = results_lines(text)
    head = parse_header(lines)
    rows, unparsed = [], []
    started = False
    for ln in lines:
        if ln.startswith("Type Name Service Area"):
            started = True
            continue
        if not started or not ln:
            continue
        if ln.startswith("*"):  # the footnote under the table; contacts follow it
            break
        r = parse_row(ln, names, service_areas)
        if r is None:
            continue
        if "unparsed" in r:
            unparsed.append(PHONE.sub("[phone removed]", EMAIL.sub("[email removed]", r["unparsed"])))
        else:
            rows.append(r)
    sas_by_name = {}
    for r in rows:
        sas_by_name.setdefault((r["type"], r["name"]), set()).add(r["service_area"])
    dedup = {}
    for r in rows:
        k = (r["type"], r["name"], r["credit_type"], r["classification"])
        d = dedup.setdefault(k, {**{x: r[x] for x in ("type", "name", "credit_type", "classification",
                                                         "jurisdiction", "method")},
                                 "figure_set": set(), "raw_rows": 0, "multi_figure": False})
        d["raw_rows"] += 1
        d["figure_set"].add(figure_of(r))
        d["multi_figure"] |= len(r["figures"]) > 1
    out = []
    for (rtype, name, _, cls), d in sorted(dedup.items()):
        figs = d.pop("figure_set")
        d["figure"] = figs.pop() if len(figs) == 1 else None
        d["conflict"] = sorted(f for f in figs if f is not None) if figs else None
        d["service_areas"] = sorted(sas_by_name[(rtype, name)])
        d["coverage"] = coverage_flag(cls, d["service_areas"]) if rtype == "Bank" else None
        out.append(d)
    return {"header": head, "rows": out, "raw_row_count": len(rows), "unparsed": unparsed, "table_found": started}


def rollup(ledger):
    """Bank credits by habitat (LDENR/DCE-labelled classifications apart), and by coverage flag."""
    agg = {}
    for r in ledger["rows"]:
        if r["type"] != "Bank" or r["credit_type"] != "Wetland":
            continue
        hab, state = habitat_key(r["classification"])
        a = agg.setdefault((hab, state), {"total": 0.0, "banks": set(), "banks_with_credits": set(),
                                          "by_coverage": {}, "no_figure": 0})
        a["banks"].add(r["name"])
        if r["figure"] is None:
            a["no_figure"] += 1
            continue
        a["total"] += r["figure"]
        if r["figure"] > 0:
            a["banks_with_credits"].add(r["name"])
            a["by_coverage"][r["coverage"]] = a["by_coverage"].get(r["coverage"], 0.0) + r["figure"]
    return agg


def fmt(x):
    return f"{x:,.1f}".rstrip("0").rstrip(".") if x is not None else "-"


def print_ledger(led, mirror_banks):
    h = led["header"]
    print(f"Find Credits snapshot {h.get('timestamp') or '(no timestamp found)'} at {h.get('lat')}, {h.get('lon')}"
          f"  HUC-8 {h.get('huc8')}  {h.get('county')}  {h.get('usace_district')} District")
    print("Totals exclude credit reservations and pending transactions. Credits are functional units under the")
    print("assessment method shown, not acres: never divide them into impact acres.")
    crit = " | ".join(h["criteria"])
    if "excluding single client" in crit:
        print("WARN this run excluded single-client banks; rerun with them ticked before saying none exist.")
    if "with more than zero" in crit or "greater than zero" in crit:
        print("WARN this run hid zero-credit ledgers; zero rows show which habitats a bank was approved for.")
    print(f"\nRows on page: {led['raw_row_count']}; after dedupe (type + name + classification): {len(led['rows'])}")
    for r in led["rows"]:
        if r["multi_figure"]:
            print(f"WARN {r['name']} / {r['classification']}: more than one number in the row; the first was taken. "
                  "Check for a number inside the classification or both ILF site and advance credits.")
    conflicts = [r for r in led["rows"] if r["conflict"]]
    for r in conflicts:
        print(f"WARN {r['name']} / {r['classification']}: different figures under different service areas "
              f"{r['conflict']}")
    print("\nDeduped ledger (coverage: how the service areas covering the point name this habitat; a flag, not a filter)")
    for r in led["rows"]:
        cov = f" [{r['coverage']}]" if r["coverage"] else ""
        print(f"  {r['type']} | {r['name']} | {r['credit_type']} | {r['classification']} | {fmt(r['figure'])}"
              f" | {r['jurisdiction'] or '-'} | {r['method'] or '-'}{cov}")
    print("\nBank wetland credits by habitat (our roll-up; 'DCE' = classification labelled LDENR/DCE)")
    for (hab, state), a in sorted(rollup(led).items()):
        cov = ", ".join(f"{k} {fmt(v)}" for k, v in sorted(a["by_coverage"].items()))
        print(f"  {hab}{' (DCE)' if state else ''}: {fmt(a['total'])} across {len(a['banks_with_credits'])} of "
              f"{len(a['banks'])} banks listing it" + (f"  [{cov}]" if cov else ""))
    ilf = [r for r in led["rows"] if r["type"].startswith("ILF")]
    if ilf:
        print("\nILF (program advance credits carry no habitat beyond the credit type shown)")
        for r in ilf:
            print(f"  {r['type']} | {r['name']} | {r['credit_type']} | {r['classification']} | {fmt(r['figure'])}")
    if mirror_banks is not None:
        page = {r["name"] for r in led["rows"] if r["type"] == "Bank"}
        only_m, only_p = sorted(mirror_banks - page), sorted(page - mirror_banks)
        print("\nCross-check against the EPA copy (approved banks covering the point):")
        print("  same set" if not (only_m or only_p) else
              f"  in copy, not on page: {only_m or 'none'}\n  on page, not in copy: {only_p or 'none'}")
    if led["unparsed"]:
        print(f"\nWARN {len(led['unparsed'])} rows could not be parsed; read them by hand:")
        for u in led["unparsed"]:
            print(f"  {u}")


def names_from_mirror(lat, lon):
    rep = point_report(lat, lon)
    names = {b["name"] for b in rep["banks"]} | {p["name"] for p in rep["ilf_programs"]}
    sas = {}
    for b in rep["banks"]:
        sas.setdefault(b["name"], set()).update(s["name"] for s in b["service_areas"])
    for p in rep["ilf_programs"]:
        sas.setdefault(p["name"], set()).add(p["service_area"])
    return names, sas, set(approved_names(rep))


def jsonable(o):
    if isinstance(o, set):
        return sorted(o)
    raise TypeError(type(o))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("point", help="banks and ILF programs serving one or more points (no credits)")
    p.add_argument("points", nargs="+", help="lat,lon (decimal degrees), one or more")
    p.add_argument("--json", action="store_true")
    q = sub.add_parser("ledger", help="parse saved Find Credits page text")
    q.add_argument("--page-text", required=True, help="file holding the Find Credits result page text")
    q.add_argument("--no-mirror", action="store_true", help="parse without the EPA copy (bank rows only)")
    q.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)

    if a.cmd == "point":
        try:
            pts = [tuple(float(v) for v in s.split(",")) for s in a.points]
        except ValueError:
            ap.error("points are lat,lon")
        try:
            reps = [point_report(lat, lon) for lat, lon in pts]
        except SourceError as e:
            print(f"source failed: {e}\nNot checked. Do not report this as 'no banks'.", file=sys.stderr)
            return 2
        if a.json:
            print(json.dumps(reps, indent=1))
        else:
            print_point(reps)
        return 0

    text = open(a.page_text, encoding="utf-8").read()
    head = parse_header(results_lines(text))
    names, sas, mirror_banks = set(), {}, None
    rc = 0
    if not a.no_mirror:
        if not (head.get("lat") and head.get("lon")):
            print("WARN no Latitude/Longitude in the page text; parsing without the EPA copy", file=sys.stderr)
        else:
            try:
                names, sas, mirror_banks = names_from_mirror(float(head["lat"]), float(head["lon"]))
            except SourceError as e:
                print(f"WARN EPA copy failed ({e}); parsing bank rows by pattern only", file=sys.stderr)
                rc = 2
    led = build_ledger(text, names, sas)
    if not led["table_found"]:
        print("No Available Credits table in that text (expected a line starting 'Type Name Service Area').\n"
              "Save the Find Credits result page after it finishes loading, not the search form.", file=sys.stderr)
        return 3
    if a.json:
        print(json.dumps({"ledger": led, "rollup": {f"{k[0]}{' (DCE)' if k[1] else ''}": v
                                                     for k, v in rollup(led).items()}},
                         indent=1, default=jsonable))
    else:
        print_ledger(led, mirror_banks)
    if led["unparsed"]:
        rc = 3
    return rc


if __name__ == "__main__":
    sys.exit(main())
