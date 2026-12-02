#!/usr/bin/env python3
"""Per-violation ledger for Clean Air Act § 304, Clean Water Act § 505 and La. R.S. 30:2026 citizen
enforcement, and for comments on LDEQ penalty settlements. Stdlib only.

The law each rule here encodes is quoted in skills/public-comment/references/federal-hooks.md
("Citizen enforcement") and louisiana-hooks.md (R.S. 30:2026, 30:2050.7). This file never decides
that a violation is barred; it flags "possible bar — for counsel".
"""
import argparse
import calendar
import csv
import datetime as dt
import html
import io
import json
import os
import re
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(HERE, "templates", "notice-60day.md")
CACHE = os.path.expanduser("~/.cache/bayou/echo")
UA = {"User-Agent": "bayou-violation-ledger/1.0 (research lookup)"}

COLUMNS = ["row_id", "statute", "standard_cited", "standard_type", "parameter", "point", "statistical_base",
           "limit", "value", "units", "date_start", "date_end", "activity", "responsible_entity", "location",
           "source_doc", "days_min", "days_ceiling", "perceptible", "declarant_roles", "possible_bar",
           "link_status", "notes"]
# The elements 40 CFR 54.3(b) and 135.3(a) require a notice to identify.
REQUIRED = ["statute", "standard_cited", "standard_type", "date_start", "date_end", "activity",
            "responsible_entity", "location", "source_doc"]
STATUTES = ("caa", "cwa", "state")
TYPES = ("zero", "numeric", "reportable-quantity", "monitoring", "reporting")
PERCEPTIBLE = ("flaring", "smoke", "haze", "odor", "irritation", "none", "")
CEILING_LABEL = ("days_ceiling uses the per-day reading of average limits adopted outside the Fifth Circuit "
                 "(Tyson, 11th Cir.); not established here")
# 40 CFR 19.4 (penalties assessed on or after 2025-01-08) and R.S. 30:2026(A)(2).
MAX_PER_DAY = {"caa": 124426, "cwa": 68445, "state": 10000}
MAX_SOURCE = {"caa": "40 CFR 19.4, 42 U.S.C. 7413(b)", "cwa": "40 CFR 19.4, 33 U.S.C. 1319(d)",
              "state": "La. R.S. 30:2026(A)(2)"}
WAIT_DAYS = {"caa": 60, "cwa": 60, "state": 30}

ECHO_EFF = "https://echodata.epa.gov/echo/eff_rest_services.download_effluent_chart"
EDMS_URL = "https://edms.deq.louisiana.gov/edmsv2/documentSearch/filter"
LDEQ = "https://www.deq.louisiana.gov"
XLSX_URL = LDEQ + "/assets/docs/About_LDEQ/Enforcement_Actions/{y}/{month}{y}.xlsx"
SETTLEMENT_URLS = [LDEQ + "/about-ldeq/settlement-agreements-{y}", LDEQ + "/page/settlement-agreements-{y}"]


class SourceError(Exception):
    pass


def die(msg, code=2):
    print("error: " + msg, file=sys.stderr)
    sys.exit(code)


def http(url, params=None, data=None, headers=None, timeout=120, binary=False):
    full = "%s?%s" % (url, urllib.parse.urlencode(params)) if params else url
    h = dict(UA)
    h.update(headers or {})
    try:
        with urllib.request.urlopen(urllib.request.Request(full, data=data, headers=h), timeout=timeout) as r:
            body = r.read()
    except Exception as e:  # a failed source is reported per source, never as "nothing found"
        raise SourceError("%s: %s" % (url, e))
    return body if binary else body.decode("utf-8", "replace")


# ---------------------------------------------------------------- dates

def iso(s):
    """MM/DD/YYYY or MM-DD-YYYY (ECHO) or ISO to ISO; '' if blank."""
    s = (s or "").strip()
    if not s:
        return ""
    m = re.match(r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})", s)
    if m:
        return "%04d-%02d-%02d" % (int(m.group(3)), int(m.group(1)), int(m.group(2)))
    return dt.date.fromisoformat(s[:10]).isoformat()


def d(s):
    return dt.date.fromisoformat(s)


def excel_date(serial):
    return (dt.date(1899, 12, 30) + dt.timedelta(days=int(float(serial)))).isoformat()


def add_months(day, n):
    y, m = divmod(day.month - 1 + n, 12)
    y, m = day.year + y, m + 1
    return dt.date(y, m, min(day.day, calendar.monthrange(y, m)[1]))


def years_back(day, n):
    try:
        return day.replace(year=day.year - n)
    except ValueError:  # Feb 29 in a non-leap target year
        return day.replace(year=day.year - n, day=28)


# ---------------------------------------------------------------- ledger file

def read_ledger(path):
    if not path or not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8") as fh:
        return [{c: r.get(c, "") or "" for c in COLUMNS} for r in csv.DictReader(fh)]


def write_ledger(path, rows):
    tmp = path + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS)
        w.writeheader()
        for r in rows:
            w.writerow({c: r.get(c, "") for c in COLUMNS})
    os.replace(tmp, path)


def next_ids(rows, n):
    nums = [int(r["row_id"][1:]) for r in rows if re.fullmatch(r"V\d+", r.get("row_id", ""))]
    start = max(nums, default=0) + 1
    return ["V%04d" % i for i in range(start, start + n)]


def echo_ids(row):
    m = re.search(r"ECHO:([\d;]+)", row.get("source_doc", ""))
    return [x for x in m.group(1).split(";") if x] if m else []


def validate(row):
    errs = ["missing %s" % c for c in REQUIRED if not str(row.get(c, "")).strip()]
    if row.get("statute") and row["statute"] not in STATUTES:
        errs.append("statute must be one of %s" % ", ".join(STATUTES))
    if row.get("standard_type") and row["standard_type"] not in TYPES:
        errs.append("standard_type must be one of %s" % ", ".join(TYPES))
    if row.get("perceptible", "") not in PERCEPTIBLE:
        errs.append("perceptible must be one of %s" % ", ".join(p for p in PERCEPTIBLE if p))
    try:
        if row.get("date_start") and row.get("date_end") and d(row["date_end"]) < d(row["date_start"]):
            errs.append("date_end is before date_start")
    except ValueError:
        errs.append("dates must be YYYY-MM-DD")
    return errs


# ---------------------------------------------------------------- dmr (ECHO effluent chart)

def fetch_effluent(npdes, start, end):
    txt = http(ECHO_EFF, {"p_id": npdes, "start_date": d(start).strftime("%m/%d/%Y"),
                          "end_date": d(end).strftime("%m/%d/%Y")}, timeout=300)
    if not txt.lstrip().startswith("activity_id") and "npdes_id" not in txt[:2000]:
        raise SourceError("ECHO effluent chart: unexpected response: %s" % txt[:200])
    return list(csv.DictReader(io.StringIO(txt)))


def kind(r):
    """numeric | monitoring | late | nonreceipt, from ECHO's violation code, NODI and days late."""
    code = r.get("violation_code", "")
    if code.startswith("E"):
        return "numeric"
    if r.get("nodi_code") == "E":  # "Failed to Sample/Required Analysis Not Conducted"
        return "monitoring"
    late = r.get("days_late", "").strip()
    if r.get("dmr_value_nmbr", "").strip() and late and float(late) > 0:
        return "late"
    return "nonreceipt"


def period(r):
    """(start, end) of the DMR monitoring period. nmbr_of_submission is the months the DMR covers
    (1 monthly, 3 quarterly, 6 semiannual, 12 annual)."""
    end = d(iso(r["monitoring_period_end_date"]))
    try:
        months = max(1, int(r.get("nmbr_of_submission") or 1))
    except ValueError:
        months = 1
    start = add_months(end.replace(day=1), -(months - 1))
    return start, end


def ceiling_days(r, start, end):
    """1 unless the limit is an average; an average spans its own averaging window."""
    if r.get("statistical_base_type_code") != "AVG":
        return 1
    desc = (r.get("statistical_base_short_desc") or "").upper()
    if "WK" in desc or "WEEK" in desc or "7" in desc:
        return 7
    if "MO" in desc:
        return calendar.monthrange(end.year, end.month)[1]
    return (end - start).days + 1


ACTIVITY = {"numeric": "Reported {value} {units} against a {base} limit of {op} {limit} {units}",
            "monitoring": "Failed to sample or analyze (NODI E) for the monitoring period",
            "late": "DMR for the period submitted {late} days late",
            "nonreceipt": "DMR value for the period not received"}


def dmr_rows(echo, npdes, entity, location):
    """ECHO effluent rows -> ledger rows. Numeric exceedances stay one per limit; failures to sample and
    missing or late reports collapse to one per (outfall, monitoring location, parameter, period, kind),
    because ECHO logs one violation per limit and a parameter with a daily maximum and a monthly average
    shows one missed sample as two violations."""
    groups, order = {}, []
    for r in echo:
        if not r.get("violation_code") or not r.get("npdes_violation_id"):
            continue
        k = kind(r)
        key = (r["npdes_violation_id"],) if k == "numeric" else (
            r["perm_feature_nmbr"], r.get("monitoring_location_code"), r["parameter_code"],
            r["monitoring_period_end_date"], k)
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(r)
    out = []
    for key in order:
        rs = groups[key]
        r = rs[0]
        k = kind(r)
        start, end = period(r)
        ids = sorted({x["npdes_violation_id"] for x in rs})
        loc = (r.get("monitoring_location_desc") or "").strip()
        base = r.get("statistical_base_short_desc", "").strip()
        if k == "numeric":
            std = "%s Outfall %s %s %s %s %s %s" % (npdes, r["perm_feature_nmbr"], r["parameter_desc"], base,
                                                     r.get("limit_value_qualifier_code", ""),
                                                     r.get("limit_value_nmbr", ""), r.get("limit_unit_desc", ""))
        else:
            std = "%s Outfall %s %s: %s" % (npdes, r["perm_feature_nmbr"], r["parameter_desc"],
                                            "monitoring requirement" if k == "monitoring" else "DMR reporting")
        bases = sorted({x.get("statistical_base_short_desc", "").strip() for x in rs} - {""})
        out.append({
            "statute": "cwa",
            "standard_cited": re.sub(r"\s+", " ", std).strip(),
            "standard_type": "numeric" if k == "numeric" else ("monitoring" if k == "monitoring" else "reporting"),
            "parameter": r["parameter_desc"],
            "point": "Outfall %s%s" % (r["perm_feature_nmbr"], " (%s)" % loc if loc else ""),
            "statistical_base": base if k == "numeric" else "; ".join(bases),
            "limit": r.get("limit_value_nmbr", "") if k == "numeric" else "",
            "value": r.get("dmr_value_nmbr", "") if k == "numeric" else "",
            "units": r.get("limit_unit_desc", "") if k == "numeric" else "",
            "date_start": start.isoformat(),
            "date_end": end.isoformat(),
            "activity": ACTIVITY[k].format(value=r.get("dmr_value_nmbr", ""), units=r.get("limit_unit_desc", ""),
                                           base=base, op=r.get("limit_value_qualifier_code", ""),
                                           limit=r.get("limit_value_nmbr", ""), late=r.get("days_late", "")),
            "responsible_entity": entity or "",
            "location": location or "",
            "source_doc": "ECHO:%s" % ";".join(ids),
            "days_min": "1",
            "days_ceiling": str(ceiling_days(r, start, end) if k == "numeric" else 1),
            "notes": "; ".join(sorted({"%s %s%s" % (x["violation_code"], x.get("violation_desc", ""),
                                                    " (RNC %s)" % x["rnc_detection_code"]
                                                    if x.get("rnc_detection_code") else "") for x in rs}))
                     + "; pair with the EDMS DMR document before citing",
        })
    return out


def merge(ledger, new):
    """Append rows whose ECHO ids are not already in the ledger; returns (rows, added)."""
    have = {i for r in ledger for i in echo_ids(r)}
    fresh = [r for r in new if not set(echo_ids(r)) & have]
    for r, rid in zip(fresh, next_ids(ledger, len(fresh))):
        r["row_id"] = rid
    return ledger + fresh, fresh


# ---------------------------------------------------------------- enforcement identifiers

ID_RE = re.compile(r"\b(SA-[A-Z]{2,3}-\d{2}-\d{4}[A-Z]?|(?:AE|WE|SE|HE|RE|UE|MM)-(?:CN|C|N|PP|P|XP|AOA|AO|RCO|L)"
                   r"-\d{2}-\d{4,5}(?:/?[A-Z])?)(?![\w-])")
CIVIL_RE = re.compile(r"\b(?:No\.\s*|Civil Action\s*(?:No\.)?\s*)?(\d{1,2}:\d{2}-cv-\d{3,5})\b", re.I)
# LDEQ enforcement type codes, from the ID's middle segment or the monthly lists' "Enf Type Cd".
LDEQ_TYPES = {
    "CN": ("CONOPP (consolidated compliance order and notice of potential penalty)", "order", "potential"),
    "C": ("compliance order", "order", ""),
    "AO": ("administrative order", "order", ""),
    "AOA": ("AOA (LDEQ code; expansion not verified)", "order", ""),
    "N": ("notice of violation", "notice", ""),
    "PP": ("notice of potential penalty", "notice", "potential"),
    "P": ("penalty assessment", "order", "penalty"),
    "XP": ("expedited penalty", "agreement", "penalty"),
    "SA": ("settlement agreement", "agreement", "penalty"),
    "RCO": ("RCO (LDEQ code; expansion not verified)", "order", ""),
    "L": ("warning letter", "informal", ""),
}
XLSX_TYPE = {"CONOPP": "CN", "CO": "C", "NOV": "N", "NOPP": "PP", "PA": "P", "XP": "XP", "AOA": "AOA",
             "ACO": "AO", "AO": "AO"}


def norm_id(s):
    """One comparable form for LDEQ numbers as LDEQ and ECHO write them:
    'WE-CN-23-00770' and 'LA-WECN2300770' -> 'WECN2300770'; 'LA-SAWE210012 Part 2' -> 'SAWE210012'."""
    s = (s or "").upper().strip()
    s = re.sub(r"^LA-", "", s)
    s = re.sub(r"\s*PART\s*\d+$", "", s)
    return re.sub(r"[^A-Z0-9]", "", s)


def id_type(s):
    n = norm_id(s)
    if n.startswith("SA"):
        return "SA"
    if n.startswith("XP"):
        return "XP"
    m = re.match(r"(?:AE|WE|SE|HE|RE|UE|MM|AWE)([A-Z]+)\d", n)
    return m.group(1) if m else ""


def id_media(s):
    n = norm_id(s)
    n = n[2:] if n.startswith(("SA", "XP")) else n
    return n[:2]


def ids_in(text):
    return [m.group(1) for m in ID_RE.finditer(text or "")]


# ---------------------------------------------------------------- bulk cache readers

def cache_date(zip_name, member):
    path = os.path.join(CACHE, zip_name)
    if not os.path.exists(path):
        return None
    try:
        info = zipfile.ZipFile(path).getinfo(member)
        return dt.date(*info.date_time[:3]).isoformat()
    except (KeyError, zipfile.BadZipFile):
        return None


def zip_rows(zip_name, member, keep):
    path = os.path.join(CACHE, zip_name)
    if not os.path.exists(path):
        raise SourceError("%s not cached in %s (bayou:epa-echo-search, bulk downloads; ask before fetching)"
                          % (zip_name, CACHE))
    with zipfile.ZipFile(path) as z, z.open(member) as f:
        return [r for r in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8", errors="replace")) if keep(r)]


def air_leads(air_id):
    rows = zip_rows("ICIS-AIR_downloads.zip", "ICIS-AIR_VIOLATION_HISTORY.csv", lambda r: r["PGM_SYS_ID"] == air_id)
    out = []
    for r in rows:
        out.append({"type": r.get("ENF_RESPONSE_POLICY_CODE"), "program": r.get("PROGRAM_DESCS"),
                    "pollutant": r.get("POLLUTANT_DESCS"),
                    "frv_date": iso(r.get("EARLIEST_FRV_DETERM_DATE")), "hpv_day_zero": iso(r.get("HPV_DAYZERO_DATE")),
                    "hpv_resolved": iso(r.get("HPV_RESOLVED_DATE")), "agency": r.get("AGENCY_TYPE_DESC"),
                    "look_for": "the Title V semiannual deviation report or ADVF covering this date "
                                "(candidates --ai), then record each deviation with add"})
    return sorted(out, key=lambda x: x["hpv_day_zero"] or x["frv_date"] or "")


def echo_actions(npdes=None, air_id=None, violation_ids=()):
    """Formal and informal actions in the bulk cache, plus the per-violation link table (NPDES only)."""
    acts, links = [], {}
    ids = set(violation_ids)
    if npdes:
        if ids:
            for r in zip_rows("npdes_downloads.zip", "NPDES_VIOLATION_ENFORCEMENTS.csv",
                              lambda r: r["NPDES_VIOLATION_ID"] in ids):
                links.setdefault(r["NPDES_VIOLATION_ID"], []).append(r)
        for r in zip_rows("npdes_downloads.zip", "NPDES_FORMAL_ENFORCEMENT_ACTIONS.csv",
                          lambda r: r["NPDES_ID"] == npdes):
            acts.append(echo_formal(r, "cwa"))
        for r in zip_rows("npdes_downloads.zip", "NPDES_INFORMAL_ENFORCEMENT_ACTIONS.csv",
                          lambda r: r["NPDES_ID"] == npdes):
            acts.append({"id": r["ENF_IDENTIFIER"], "norm": norm_id(r["ENF_IDENTIFIER"]), "medium": "cwa",
                         "type": r.get("ENF_TYPE_DESC", ""), "class": "informal", "penalty": "",
                         "date": iso(r.get("ACHIEVED_DATE")), "judicial": False, "source": "ECHO informal"})
    if air_id:
        for r in zip_rows("ICIS-AIR_downloads.zip", "ICIS-AIR_FORMAL_ACTIONS.csv", lambda r: r["PGM_SYS_ID"] == air_id):
            acts.append(echo_formal(r, "caa"))
    return acts, links


def echo_formal(r, medium):
    pen = r.get("PENALTY_AMOUNT") or r.get("STATE_LOCAL_PENALTY_AMT") or r.get("FED_PENALTY_ASSESSED_AMT") or ""
    desc = r.get("ENF_TYPE_DESC", "")
    judicial = r.get("ACTIVITY_TYPE_CODE") == "JDC"
    has_pen = bool(pen and float(pen or 0) > 0) or ("penalty" in desc.lower() and "non penalty" not in desc.lower())
    t = id_type(r["ENF_IDENTIFIER"])
    potential = LDEQ_TYPES.get(t, ("", "", ""))[2] == "potential"
    return {"id": r["ENF_IDENTIFIER"], "norm": norm_id(r["ENF_IDENTIFIER"]), "medium": medium,
            "type": desc, "class": "judicial" if judicial else "order",
            "penalty": pen, "penalty_kind": "penalty" if has_pen else ("potential" if potential else ""),
            "date": iso(r.get("SETTLEMENT_ENTERED_DATE")), "judicial": judicial, "source": "ECHO formal"}


# ---------------------------------------------------------------- LDEQ monthly lists and settlements

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def xlsx_rows(data):
    """First worksheet of an .xlsx as a list of dicts keyed by the header row."""
    z = zipfile.ZipFile(io.BytesIO(data))
    parts = [n for n in z.namelist() if n.startswith("xl/") and n.endswith(".xml")]
    # Spreadsheet XML never needs a DTD; refusing one keeps entity-expansion payloads out of the stdlib parser.
    if any(b"<!DOCTYPE" in z.read(n)[:4096].upper() for n in parts):
        raise ET.ParseError("DOCTYPE in spreadsheet XML")
    ss = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).iter(NS + "si"):
            ss.append("".join(t.text or "" for t in si.iter(NS + "t")))
    sheet = sorted(n for n in z.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", n))[0]
    grid = []
    for row in ET.fromstring(z.read(sheet)).iter(NS + "row"):
        cells = {}
        for c in row.findall(NS + "c"):
            col = re.match(r"[A-Z]+", c.get("r")).group(0)
            v, t = c.find(NS + "v"), c.get("t")
            if t == "inlineStr":
                val = "".join(x.text or "" for x in c.iter(NS + "t"))
            elif v is None:
                val = ""
            elif t == "s":
                val = ss[int(v.text)]
            else:
                val = v.text or ""
            cells[col] = val.strip()
        grid.append(cells)
    if not grid:
        return []
    head = grid[0]
    return [{head[k]: v for k, v in r.items() if k in head} for r in grid[1:] if any(r.values())]


def ldeq_month_actions(data, ai=None):
    out = []
    for r in xlsx_rows(data):
        if ai and str(r.get("AI ID", "")).split(".")[0] != str(ai):
            continue
        no = r.get("Enf Action No", "")
        code = XLSX_TYPE.get(r.get("Enf Type Cd", "").upper(), id_type(no))
        desc, cls, pen = LDEQ_TYPES.get(code, (r.get("Enf Type Cd", ""), "order", ""))
        issued = r.get("Issued Date", "")
        out.append({"id": no, "norm": norm_id(no), "medium": media_statute(id_media(no)),
                    "type": "%s (%s)" % (desc, r.get("Enf Type Cd", "")), "class": cls,
                    "penalty": r.get("Penalty Amount", ""), "penalty_kind": pen,
                    "date": excel_date(issued) if re.fullmatch(r"\d+(\.0+)?", issued) else iso(issued),
                    "judicial": False, "ai": r.get("AI ID", ""), "name": r.get("AI Name", ""),
                    "source": "LDEQ enforcement actions list"})
    return out


def media_statute(m):
    return {"AE": "caa", "WE": "cwa", "MM": "any"}.get(m, "other")


def fetch_months(ai, months, today=None):
    today = today or dt.date.today()
    acts, missing = [], []
    for i in range(months):
        day = add_months(today.replace(day=1), -i)
        url = XLSX_URL.format(y=day.year, month=day.strftime("%B"))
        try:
            acts += ldeq_month_actions(http(url, binary=True, timeout=60), ai)
        except (SourceError, zipfile.BadZipFile, IndexError, ET.ParseError):
            missing.append(day.strftime("%B %Y"))
    return acts, missing


def parse_settlements(page, year=None):
    i = page.find("<table")
    out = []
    for tr in re.findall(r"<tr.*?</tr>", page[i:page.find("</table>", i)], re.S):
        tds = re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)
        if len(tds) < 9:
            continue
        txt = [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t))).strip() for t in tds]
        href = re.search(r'href="([^"]+)"', tds[2])
        ai, _, sa = txt[1].partition("/")
        to_ag, final = txt[7], txt[8]
        to_ag_iso = iso(to_ag) if to_ag else ""
        out.append({"company": txt[0], "ai": ai.strip(), "ais": re.findall(r"\d+", ai), "settlement": sa.strip(),
                    "enforcement_nos": [x for x in ids_in(txt[3]) if not x.startswith("SA-")],
                    "summary": txt[3], "cash": txt[4], "beps": txt[5], "injunctive": txt[6],
                    "date_to_ag": to_ag_iso, "finalized": iso(final) if final else "",
                    "comment_by": (d(to_ag_iso) + dt.timedelta(days=45)).isoformat() if to_ag_iso else "",
                    "link": urllib.parse.urljoin(LDEQ, html.unescape(href.group(1))) if href else "",
                    "year": year})
    return out


def fetch_settlements(years):
    out, errs = [], []
    for y in years:
        for u in SETTLEMENT_URLS:
            try:
                page = http(u.format(y=y), timeout=60)
            except SourceError as e:
                errs.append(str(e))
                continue
            rows = parse_settlements(page, y)
            if rows:
                out += rows
                break
        else:
            errs.append("no settlements table found for %s" % y)
    return out, errs


# ---------------------------------------------------------------- enforcement screen

def money(v):
    v = str(v).strip()
    return v if v.startswith("$") else "$" + v


def settlement_actions(sets, ai, acts):
    """Settlement rows for the AI as actions. Each takes the date of the order it resolves when another
    source has it, because coverage runs from the order; Date To AG stays in the description."""
    issued = {}
    for a in acts:
        if a.get("date"):
            issued[a["norm"]] = min(issued.get(a["norm"], a["date"]), a["date"])
    out = []
    for s in sets:
        if str(ai) not in s["ais"]:
            continue
        nos = s["enforcement_nos"]
        sa_date = min((issued[norm_id(n)] for n in nos if norm_id(n) in issued), default=s["date_to_ag"])
        for no in nos + [s["settlement"]]:
            out.append({"id": no, "norm": norm_id(no), "medium": media_statute(id_media(no)),
                        "type": "resolved by settlement %s (Date To AG %s, comment by %s, finalized %s)"
                                % (s["settlement"], s["date_to_ag"], s["comment_by"], s["finalized"] or "pending"),
                        "class": "agreement", "penalty": s["cash"], "penalty_kind": "penalty",
                        "date": issued.get(norm_id(no), sa_date), "judicial": False, "source": "LDEQ settlements"})
    return out


def bar_for(statute, acts):
    """Text for one statute's possible bar, from actions that could cover the row. Never 'barred'."""
    if statute == "caa":
        hits = [a for a in acts if a.get("judicial")]
        why = "court action (7604(b)(1)(B))"
    elif statute == "cwa":
        hits = [a for a in acts if a.get("judicial") or a.get("penalty_kind") in ("penalty", "potential")]
        why = "court action or state administrative penalty action (1365(b)(1)(B), 1319(g)(6); Lockett)"
    else:
        hits = [a for a in acts if a.get("judicial") or a.get("class") in ("order", "agreement")]
        why = "any order on the same violation, or an LDEQ court action (R.S. 30:2026(B)(2), (B)(4))"
    if not hits:
        return "%s: none found in sources checked" % statute
    desc = ", ".join("%s %s %s%s" % (a["id"], a["type"], a["date"] or "date ?",
                                     " penalty %s" % money(a["penalty"]) if a.get("penalty") else "") for a in hits)
    note = ""
    if statute == "cwa" and not any(a.get("judicial") or a.get("penalty_kind") == "penalty" for a in hits):
        note = " [notice of potential penalty only: whether 'commenced' under 309(g)(6) is open, V56]"
    return "%s: possible bar — for counsel: %s; test: %s%s" % (statute, desc, why, note)


def screen(rows, acts, links, cache_day):
    """Fill possible_bar and link_status. An action can only cover violations that predate it; a row with
    no ECHO link is checked by date and medium and labelled the weaker screen."""
    by_norm = {}
    for a in acts:
        by_norm.setdefault(a["norm"], []).append(a)
    for r in rows:
        ids = echo_ids(r)
        linked = [l for i in ids for l in links.get(i, [])]
        covering = []
        if linked:
            r["link_status"] = "linked"
            for l in linked:
                found = by_norm.get(norm_id(l["ENF_IDENTIFIER"]))
                if found:
                    covering += found
                else:
                    covering.append({"id": l["ENF_IDENTIFIER"], "type": l.get("ACTIVITY_TYPE_DESC", ""),
                                     "class": "informal" if l.get("ACTIVITY_TYPE_CODE") == "AIF" else "order",
                                     "date": "", "judicial": l.get("ACTIVITY_TYPE_CODE") == "JDC", "penalty": "",
                                     "penalty_kind": ""})
            screen_kind = "ECHO per-violation link"
            first = min((a["date"] for a in covering if a.get("date") and a.get("class") != "informal"
                         and "settlement" not in a.get("type", "")), default="")
            if first and r["date_end"] > first:
                screen_kind += ("; this row postdates the linked action (%s): check for an amended order or the "
                                "settlement's coverage before treating it as covered" % first)
        else:
            if ids and cache_day and r["date_end"] > cache_day:
                r["link_status"] = "link unknown (cache %s)" % cache_day
            elif ids:
                r["link_status"] = "unlinked" if cache_day else "link unknown (no cache)"
            else:
                r["link_status"] = "n/a (not an ECHO row)"
            meds = {"cwa": ("cwa", "any"), "caa": ("caa", "any"), "state": ("caa", "cwa", "any", "other")}
            covering = [a for a in acts if a.get("date") and a["date"] >= r["date_end"]
                        and a.get("medium") in meds[r["statute"]]]
            screen_kind = "date and medium screen (weaker: an action after the row's date may not cover it)"
        dedup = {}
        for a in covering:  # one entry per source description, so a settlement isn't hidden behind its order
            dedup.setdefault((norm_id(a["id"]), a.get("type", "")), a)
        covering = list(dedup.values())
        statutes = {"cwa": ("cwa", "state"), "caa": ("caa", "state"), "state": ("state",)}[r["statute"]]
        r["possible_bar"] = " | ".join(bar_for(s, covering) for s in statutes) + " (%s)" % screen_kind
    return rows


# ---------------------------------------------------------------- summarize and notice

def summarize(rows, filing, statute=None, today=None):
    today = today or dt.date.today()
    f = d(filing)
    start = years_back(f, 5)
    rows = [r for r in rows if not statute or r["statute"] == statute]
    inside = [r for r in rows if d(r["date_end"]) >= start]
    out = {"filing_date": filing, "window_start": start.isoformat(),
           "window_rule": "28 U.S.C. 2462: five years back from the planned filing date",
           "in_window": len(inside), "outside_window": [r["row_id"] for r in rows if d(r["date_end"]) < start],
           "warnings": [], "by_statute": {}}
    for s in sorted({r["statute"] for r in inside}):
        rs = [r for r in inside if r["statute"] == s]
        if f < today + dt.timedelta(days=WAIT_DAYS[s]):
            out["warnings"].append("%s: a filing date before %s cannot follow a notice sent today (%d-day wait)"
                                   % (s, (today + dt.timedelta(days=WAIT_DAYS[s])).isoformat(), WAIT_DAYS[s]))
        dmin = sum(int(r["days_min"] or 1) for r in rs)
        dmax = sum(int(r["days_ceiling"] or r["days_min"] or 1) for r in rs)
        block = {"rows": len(rs), "days_min": dmin, "days_ceiling": dmax,
                 "ceiling_min_usd": dmin * MAX_PER_DAY[s], "ceiling_max_usd": dmax * MAX_PER_DAY[s],
                 "per_day_max": MAX_PER_DAY[s], "per_day_source": MAX_SOURCE[s],
                 "ceiling_label": "statutory ceiling, not an expected penalty; " + CEILING_LABEL,
                 "by_type": {}}
        for r in rs:
            block["by_type"][r["standard_type"]] = block["by_type"].get(r["standard_type"], 0) + 1
        if s == "caa":
            groups = {}
            for r in rs:
                groups.setdefault(r["standard_cited"], []).append(r["row_id"])
            block["standards"] = [{"standard": k, "rows": v, "fewer_than_two": len(v) < 2}
                                  for k, v in sorted(groups.items())]
            block["repeated_rule"] = ("Fifth Circuit: a past CAA violation needs evidence it was repeated, "
                                      "at least two of the same standard (Exxon II, citing Env't Tex., 824 F.3d 507)")
        if s == "cwa":
            groups = {}
            for r in rs:
                groups.setdefault((r["point"], r["parameter"]), []).append(r)
            year_ago = add_months(f, -12)
            block["recurrence"] = [{"point": k[0], "parameter": k[1], "rows": len(v),
                                    "most_recent": max(x["date_end"] for x in v),
                                    "periods_last_12_months": len({x["date_end"] for x in v
                                                                   if d(x["date_end"]) >= year_ago})}
                                   for k, v in sorted(groups.items())]
            block["ongoing_rule"] = ("Gwaltney: § 505 needs a good-faith allegation of continuous or "
                                     "intermittent violation; recency and recurrence shown, no threshold stated")
        if s == "state":
            block["fee_warning"] = ("R.S. 30:2026(A)(3): fees go to the prevailing party, so a citizen who "
                                    "loses can be ordered to pay the facility's fees")
        out["by_statute"][s] = block
    return out


RECIPIENTS = {
    "caa": ["Administrator, U.S. EPA (1200 Pennsylvania Ave. NW, Washington, DC 20460), certified mail "
            "(40 CFR 54.2(a))",
            "Regional Administrator, EPA Region 6, copy (54.2(a))",
            "Secretary, Louisiana Department of Environmental Quality (the state air agency), certified mail, "
            "with a copy to the Governor (54.2(b))",
            "Owner or managing agent of the facility, certified mail or personal service; for a corporation, a "
            "copy by certified mail to its registered agent in Louisiana (54.2(c))"],
    "cwa": ["Owner or managing agent of the facility, certified mail or personal service; copy to the "
            "registered agent (40 CFR 135.2(a)(1))",
            "Administrator, U.S. EPA, copy by mail (135.2(a)(1))",
            "Regional Administrator, EPA Region 6, copy by mail (135.2(a)(1))",
            "Secretary, Louisiana Department of Environmental Quality (chief administrative officer of the state "
            "water pollution control agency), copy by mail (135.2(a)(1))"],
    "state": ["Secretary, Louisiana Department of Environmental Quality, certified mail, return receipt "
              "requested (R.S. 30:2026(B)(1))",
              "The alleged violator, certified mail, return receipt requested (R.S. 30:2026(B)(1))"],
}
AUTHORITY = {"caa": "Clean Air Act § 304(b)(1)(A), 42 U.S.C. 7604(b)(1)(A), and 40 CFR Part 54",
             "cwa": "Clean Water Act § 505(b)(1)(A), 33 U.S.C. 1365(b)(1)(A), and 40 CFR Part 135, Subpart A",
             "state": "La. R.S. 30:2026(B)(1)"}
WARNINGS = {
    "caa": "",
    "cwa": ("> **Counsel: the 120-day race.** If LDEQ commences a comparable administrative penalty action after "
            "this notice, the citizen penalty claim survives only if the suit is filed before the 120th day "
            "after notice (33 U.S.C. 1319(g)(6)(B)(ii); *Lockett*, 319 F.3d 678). Be ready to file between "
            "day 61 and day 119 before this goes out.\n"),
    "state": ("> **Fee risk.** R.S. 30:2026(A)(3) awards fees to the prevailing party. A citizen who loses can be "
              "ordered to pay the facility's fees. Any LDEQ order on the same violation bars the suit "
              "((B)(4)(a)). Prefer a federal route with counsel.\n"),
}


def render_notice(rows, statute, summary, template_text):
    rs = [r for r in rows if r["statute"] == statute and r["row_id"] not in summary["outside_window"]]
    table = ["| Row | Standard | Type | Point | Dates | Activity | Source |", "|---|---|---|---|---|---|---|"]
    for r in rs:
        dates = r["date_start"] if r["date_start"] == r["date_end"] else "%s to %s" % (r["date_start"], r["date_end"])
        table.append("| %s | %s | %s | %s | %s | %s | %s |" % (
            r["row_id"], r["standard_cited"].replace("|", "/"), r["standard_type"], r["point"], dates,
            r["activity"].replace("|", "/"), r["source_doc"].replace("|", "/")))
    entities = sorted({r["responsible_entity"] for r in rs if r["responsible_entity"]})
    locations = sorted({r["location"] for r in rs if r["location"]})
    fill = {"statute_name": {"caa": "Clean Air Act", "cwa": "Clean Water Act",
                             "state": "Louisiana Environmental Quality Act"}[statute],
            "authority": AUTHORITY[statute], "wait_days": str(WAIT_DAYS[statute]),
            "warning": WARNINGS[statute], "recipients": "\n".join("- " + x for x in RECIPIENTS[statute]),
            "entities": "; ".join(entities) or "[RESPONSIBLE ENTITY]",
            "locations": "; ".join(locations) or "[LOCATION]",
            "violation_table": "\n".join(table), "row_count": str(len(rs)),
            "window_start": summary["window_start"], "filing_date": summary["filing_date"],
            "counsel_line": "" if statute == "caa" else "Counsel: [NAME, ADDRESS, TELEPHONE] (40 CFR 135.3(c))"
            if statute == "cwa" else "Counsel: [NAME, ADDRESS, TELEPHONE]"}
    out = template_text
    for k, v in fill.items():
        out = out.replace("{{%s}}" % k, v)
    return out


# ---------------------------------------------------------------- EDMS candidates

CAND_SUBTYPES = ["ADVF", "Emission Event", "Semi-Annual"]
CAND_FUNCS = ["Incidents - Non-Emergency", "Incidents - Emergency", "Single Point of Contact (SPOC)"]
T_RE = re.compile(r"(?<![A-Za-z0-9])T[\s#:\-]*(\d{6})(?!\d)", re.I)


def edms_body(ai, start, end, rows, skip, funcs=(), subtypes=()):
    return {"filter": {"numberOfRecordsPerPage": rows, "skip": skip, "totalCount": 0, "filters": [], "keywords": [],
                       "keywordValues": [], "descriptionMode": "Exact", "contentSearchMode": "Exact",
                       "descriptionFuzzy": False,
                       "documentDateRange": {"start": start + "T00:00:00Z", "end": end + "T23:59:59Z"},
                       "entryDateRange": {"start": None, "end": None}, "aiInformation": str(ai or "")},
            "refinerFilter": {"documentDates": [], "functions": list(funcs), "medias": [], "documentTypes": [],
                              "documentSubtypes": list(subtypes), "ais": [], "activities": [],
                              "classifications": [], "pwsids": []},
            "start": skip, "rows": rows, "sort": "documentDate", "asc": True, "highlight": False}


def edms_all(ai, start, end, funcs=(), subtypes=(), page=500, max_pages=20):
    docs, skip = [], 0
    while True:
        txt = http(EDMS_URL, data=json.dumps(edms_body(ai, start, end, page, skip, funcs, subtypes)).encode(),
                   headers={"content-type": "application/json", "accept": "application/json",
                            "user-agent": "Mozilla/5.0 (bayou-violation-ledger)"}, timeout=180)
        try:
            j = json.loads(txt)
        except ValueError:
            raise SourceError("EDMS: not JSON: %s" % txt[:200])
        docs += j.get("data", [])
        skip += page
        if skip >= j.get("total", 0) or not j.get("data") or skip >= page * max_pages:
            return docs


def edms_row(doc):
    desc = doc.get("description") or ""
    return {"id": doc.get("id"), "date": (doc.get("documentDate") or "")[:10], "function": doc.get("function"),
            "subtype": doc.get("documentSubtype"), "description": desc,
            "t_numbers": ["T-%s" % t for t in T_RE.findall(desc)], "enforcement_ids": ids_in(desc),
            "url": "https://edms.deq.louisiana.gov/edmsv2/document/%s" % doc.get("docIDSecured")}


# ---------------------------------------------------------------- commands

def emit(a, obj, text):
    print(json.dumps(obj, indent=2) if a.json else text)


def cmd_dmr(a):
    try:
        echo = fetch_effluent(a.npdes, a.start, a.end)
    except SourceError as e:
        die(str(e))
    new = dmr_rows(echo, a.npdes, a.entity, a.location)
    ledger = read_ledger(a.ledger)
    rows, fresh = merge(ledger, new)
    if a.ledger:
        write_ledger(a.ledger, rows)
    counts = {}
    for r in fresh:
        counts[r["standard_type"]] = counts.get(r["standard_type"], 0) + 1
    raw = sum(1 for r in echo if r.get("violation_code"))
    emit(a, {"echo_violation_records": raw, "rows_added": len(fresh), "by_type": counts, "rows": fresh},
         "ECHO violation records: %d -> ledger rows added: %d %s%s\nECHO is EPA's copy; pair each row with the "
         "EDMS DMR document before it goes in a notice." % (
             raw, len(fresh), json.dumps(counts), "" if a.ledger else " (no --ledger: not saved)"))


def cmd_air(a):
    day = cache_date("ICIS-AIR_downloads.zip", "ICIS-AIR_VIOLATION_HISTORY.csv")
    try:
        leads = air_leads(a.air_id)
    except SourceError as e:
        die(str(e))
    lines = ["ICIS-Air violation leads for %s (cache %s; leads, not ledger rows):" % (a.air_id, day)]
    for x in leads:
        lines.append("- %s %s | %s | day zero %s | resolved %s | FRV %s" % (
            x["type"], x["pollutant"], x["program"], x["hpv_day_zero"] or "-", x["hpv_resolved"] or "-",
            x["frv_date"] or "-"))
    if not leads:
        lines.append("(none in the cache; that is not proof of compliance)")
    emit(a, {"cache_date": day, "leads": leads}, "\n".join(lines))


def cmd_candidates(a):
    try:
        docs = edms_all(a.ai, a.start, a.end, subtypes=CAND_SUBTYPES)
        docs += edms_all(a.ai, a.start, a.end, funcs=CAND_FUNCS)
    except SourceError as e:
        die(str(e))
    seen, out = set(), []
    for doc in docs:
        if doc.get("id") in seen:
            continue
        seen.add(doc.get("id"))
        out.append(edms_row(doc))
    out.sort(key=lambda x: x["date"])
    lines = ["%d EDMS documents to read and turn into rows with add:" % len(out)]
    for x in out:
        lines.append("- %s %s/%s %s %s %s" % (x["date"], x["function"], x["subtype"], x["description"][:90],
                                               " ".join(x["t_numbers"]), x["url"]))
    emit(a, {"documents": out}, "\n".join(lines))


def cmd_add(a):
    row = {c: "" for c in COLUMNS}
    for c in COLUMNS:
        v = getattr(a, c, None)
        if v is not None:
            row[c] = v
    row["days_min"] = row["days_min"] or "1"
    row["days_ceiling"] = row["days_ceiling"] or row["days_min"]
    errs = validate(row)
    if errs:
        die("; ".join(errs), 1)
    ledger = read_ledger(a.ledger)
    row["row_id"] = next_ids(ledger, 1)[0]
    write_ledger(a.ledger, ledger + [row])
    emit(a, row, "added %s" % row["row_id"])


def cmd_enforcement(a):
    rows = read_ledger(a.ledger)
    if not rows:
        die("ledger is empty or missing", 1)
    errors, acts, links = [], [], {}
    day = cache_date("npdes_downloads.zip", "NPDES_VIOLATION_ENFORCEMENTS.csv") if a.npdes else None
    try:
        e_acts, links = echo_actions(a.npdes, a.air_id, {i for r in rows for i in echo_ids(r)})
        acts += e_acts
    except SourceError as e:
        errors.append(str(e))
    if a.ai:
        m_acts, missing = fetch_months(a.ai, a.months)
        acts += m_acts
        if missing:
            errors.append("LDEQ monthly lists not read (often posted as PDF): " + ", ".join(missing))
        today = dt.date.today()
        sets, errs = fetch_settlements(range(today.year, today.year - 3, -1))
        errors += errs
        acts += settlement_actions(sets, a.ai, acts)
    screen(rows, acts, links, day)
    write_ledger(a.ledger, rows)
    civil = sorted({c for x in acts for c in CIVIL_RE.findall(x.get("type", ""))})
    summary = {}
    for r in rows:
        summary[r["link_status"]] = summary.get(r["link_status"], 0) + 1
    obj = {"cache_date": day, "actions": acts, "link_status": summary, "errors": errors,
           "civil_actions_for_pacer": civil}
    lines = ["Actions found: %d (cache %s). Link status: %s" % (len(acts), day, json.dumps(summary))]
    shown = set()
    for x in sorted(acts, key=lambda x: x.get("date") or ""):
        k = (x["norm"], x["type"], x.get("source"))
        if k in shown:
            continue
        shown.add(k)
        lines.append("- %s %s | %s | %s%s" % (x.get("date") or "?", x["id"], x["type"], x.get("source", ""),
                                              " | %s" % money(x["penalty"]) if x.get("penalty") else ""))
    for e in errors:
        lines.append("source problem: " + e)
    lines.append("possible_bar written to each row. It is a flag for counsel, never a finding.")
    emit(a, obj, "\n".join(lines))
    if errors and not acts:
        sys.exit(2)


def cmd_settlements(a):
    years = [a.year] if a.year else [dt.date.today().year, dt.date.today().year - 1]
    sets, errs = fetch_settlements(years)
    if a.ai:
        sets = [s for s in sets if str(a.ai) in s["ais"]]
    if a.open:
        sets = [s for s in sets if not s["finalized"]]
    lines = []
    for s in sets:
        lines.append("- %s %s (AI %s) | resolves %s | cash %s | BEPs %s | to AG %s | comment by %s | %s | %s" % (
            s["settlement"], s["company"], s["ai"], ", ".join(s["enforcement_nos"]) or "?", s["cash"], s["beps"],
            s["date_to_ag"] or "?", s["comment_by"] or "?", "finalized " + s["finalized"] if s["finalized"]
            else "open", s["link"]))
    lines.append("comment-by = Date To AG + 45 days (R.S. 30:2050.7(B)); put it on the calendar with "
                 "bayou:decision-clock --rule ldeq-settlement-comment")
    for e in errs:
        lines.append("source problem: " + e)
    emit(a, {"settlements": sets, "errors": errs}, "\n".join(lines))
    if errs and not sets:
        sys.exit(2)


def cmd_summarize(a):
    rows = read_ledger(a.ledger)
    s = summarize(rows, a.filing_date, a.statute)
    lines = ["Window: %s to %s (%s). In window: %d. Outside (kept, not counted): %s" % (
        s["window_start"], s["filing_date"], s["window_rule"], s["in_window"], ", ".join(s["outside_window"]) or "none")]
    for w in s["warnings"]:
        lines.append("WARNING: " + w)
    for st, b in s["by_statute"].items():
        lines.append("\n%s: %d rows %s; days %d to %d; ceiling $%s to $%s at $%s/day (%s). %s" % (
            st.upper(), b["rows"], json.dumps(b["by_type"]), b["days_min"], b["days_ceiling"],
            format(b["ceiling_min_usd"], ","), format(b["ceiling_max_usd"], ","), format(b["per_day_max"], ","),
            b["per_day_source"], b["ceiling_label"]))
        for x in b.get("standards", []):
            if x["fewer_than_two"]:
                lines.append("  fewer than two violations of: %s (%s)" % (x["standard"], ", ".join(x["rows"])))
        if "repeated_rule" in b:
            lines.append("  " + b["repeated_rule"])
        for x in b.get("recurrence", []):
            lines.append("  %s %s: %d rows, latest %s, %d periods in last 12 months" % (
                x["point"], x["parameter"], x["rows"], x["most_recent"], x["periods_last_12_months"]))
        if "ongoing_rule" in b:
            lines.append("  " + b["ongoing_rule"])
        if "fee_warning" in b:
            lines.append("  " + b["fee_warning"])
    emit(a, s, "\n".join(lines))


def cmd_notice(a):
    rows = read_ledger(a.ledger)
    filing = a.filing_date or (dt.date.today() + dt.timedelta(days=WAIT_DAYS[a.statute] + 14)).isoformat()
    s = summarize(rows, filing, a.statute)
    with open(TEMPLATE, encoding="utf-8") as fh:
        text = render_notice(rows, a.statute, s, fh.read())
    if a.out:
        with open(a.out, "w", encoding="utf-8") as fh:
            fh.write(text)
        print("DRAFT written to %s (%d rows). Not sent. Counsel reviews and serves it." % (
            a.out, text.count("\n| V")))
    else:
        print(text)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)

    def sp(name, fn):
        s = sub.add_parser(name)
        s.add_argument("--json", action="store_true")
        s.set_defaults(fn=fn)
        return s

    s = sp("dmr", cmd_dmr)
    s.add_argument("--npdes", required=True)
    s.add_argument("--start", required=True)
    s.add_argument("--end", required=True)
    s.add_argument("--ledger")
    s.add_argument("--entity", default="")
    s.add_argument("--location", default="")
    s = sp("air", cmd_air)
    s.add_argument("--air-id", required=True)
    s = sp("candidates", cmd_candidates)
    s.add_argument("--ai", required=True)
    s.add_argument("--start", required=True)
    s.add_argument("--end", required=True)
    s = sp("add", cmd_add)
    s.add_argument("--ledger", required=True)
    for c in COLUMNS:
        if c not in ("row_id", "possible_bar", "link_status"):
            s.add_argument("--" + c.replace("_", "-"), dest=c)
    s = sp("enforcement", cmd_enforcement)
    s.add_argument("--ledger", required=True)
    s.add_argument("--ai")
    s.add_argument("--npdes")
    s.add_argument("--air-id")
    s.add_argument("--months", type=int, default=24)
    s = sp("settlements", cmd_settlements)
    s.add_argument("--ai")
    s.add_argument("--open", action="store_true")
    s.add_argument("--year", type=int)
    s = sp("summarize", cmd_summarize)
    s.add_argument("--ledger", required=True)
    s.add_argument("--filing-date", required=True)
    s.add_argument("--statute", choices=STATUTES)
    s = sp("notice", cmd_notice)
    s.add_argument("--ledger", required=True)
    s.add_argument("--statute", required=True, choices=STATUTES)
    s.add_argument("--filing-date")
    s.add_argument("--out")
    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
