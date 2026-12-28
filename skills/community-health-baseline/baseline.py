#!/usr/bin/env python3
"""Baseline health of the census tracts around a facility: Louisiana Tumor Registry tract cancer
incidence (Vol. 9, 2013-2022, 2010 tracts, frozen in references/), CDC PLACES 2025 model-based
prevalence (2020 tracts, live), and the CDC/ATSDR EJI 2024 health-vulnerability flags and
AirToxScreen 2019 cancer risk (2020 tracts, live). Describes; does not attribute.

  baseline.py sites  --chemicals "benzene; 1,3-butadiene; formaldehyde"
  baseline.py report --tracts 22089062200,22089062400 --sites leukemia,lung [--measures all]
                     --out DIR

`sites` picks the cancer types to look at from the facility's chemicals, before any rate is seen.
`report` writes BASELINE.md and baseline.csv. Stdlib only.
"""
import argparse
import csv
import json
import os
import re
import statistics
import sys
import time
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
REF = os.path.join(HERE, "references")
PLACES_TRACT = "https://data.cdc.gov/resource/cwsq-ngmh.json"
PLACES_COUNTY = "https://data.cdc.gov/resource/swc5-untb.json"
PLACES_VINTAGE = "CDC PLACES 2025 release (BRFSS 2022/2023, 2020 census tracts)"
# CDC's EJI_2024_Data_Service layer held only 121 Oklahoma tracts when checked on 2026-11-21. This
# published module layer has every tract, with U.S. percentile ranks but no raw values or flag fields.
EJI_SERVICE = ("https://onemap.cdc.gov/onemapservices/rest/services/EJI/"
               "OverallEnvironmentalJusticeIndex_2024/MapServer/0")
EJI_FIELDS = ("GEOID", "RPL_HVM", "EPL_ASTHMA", "EPL_CANCER", "EPL_CHD", "EPL_MHLTH", "EPL_DIABETES",
              "EPL_TOTCR", "EPL_DSLPM")
HVM = {"EPL_ASTHMA": "asthma", "EPL_CANCER": "cancer", "EPL_CHD": "coronary heart disease",
       "EPL_MHLTH": "poor mental health", "EPL_DIABETES": "diabetes"}
DEFAULT_CATEGORIES = ("HLTHOUT", "HLTHSTAT")
LTR_SITES = {
    "all": "all types combined", "prostate": "prostate", "breast": "female breast",
    "lung": "lung and bronchus", "colorectal": "colon and rectum", "kidney": "kidney and renal pelvis",
    "nhl": "non-Hodgkin lymphoma", "bladder": "urinary bladder", "melanoma": "melanoma of the skin",
    "pancreas": "pancreas", "leukemia": "leukemia", "oral": "oral cavity and pharynx",
    "thyroid": "thyroid", "uterus": "corpus uterus", "liver": "liver and intrahepatic bile duct",
    "myeloma": "myeloma", "stomach": "stomach",
}
LTR_SOURCE = ("Louisiana Tumor Registry, Cancer Incidence in Louisiana by Census Tract, Vol. 9 "
              "(2013-2022), March 2026, Appendix A")
# Below this share of a 2020 tract's land, an overlapping 2010 tract is a boundary sliver; the same
# 5% rule ejscreen-report's arcgis_area.is_sliver uses.
SLIVER = 0.05
# Chemical names people write that IARC's list spells differently.
ALIASES = {
    "hexavalent chromium": "chromium(vi)", "chromium vi": "chromium(vi)", "cr(vi)": "chromium(vi)",
    "perchloroethylene": "tetrachloroethylene", "perc": "tetrachloroethylene",
    "methylene chloride": "dichloromethane", "tce": "trichloroethylene", "eto": "ethylene oxide",
    "pm2.5": "outdoor air pollution, particulate matter", "fine particulate matter":
    "outdoor air pollution, particulate matter", "diesel exhaust": "engine exhaust, diesel",
    "diesel particulate matter": "engine exhaust, diesel", "dioxin": "tetrachlorodibenzo-para-dioxin",
    "tcdd": "tetrachlorodibenzo-para-dioxin", "butadiene": "1,3-butadiene",
}


def ltr_site_for(iarc_site):
    """The Tumor Registry table that covers an IARC cancer site, with a note where the match is
    partial, or (None, reason) when LTR publishes no tract table for it."""
    s = iarc_site.lower()
    exact = {"lung": "lung", "kidney": "kidney", "urinary bladder": "bladder", "breast": "breast",
             "prostate": "prostate", "colon": "colorectal", "rectum": "colorectal", "pancreas": "pancreas",
             "stomach": "stomach", "thyroid": "thyroid", "skin (melanoma)": "melanoma",
             "endometrium": "uterus", "liver": "liver", "multiple myeloma": "myeloma",
             "all cancer sites (combined)": "all", "oral cavity": "oral", "lip": "oral",
             "salivary gland": "oral"}
    if s in exact:
        return exact[s], ""
    if s == "renal pelvis and ureter":
        return "kidney", "LTR's table covers kidney and renal pelvis, not ureter"
    if s == "bile duct":
        return "liver", "LTR's table covers intrahepatic bile duct only"
    if s.startswith("childhood liver"):
        return "liver", "all ages in LTR's table"
    if s.startswith("pharynx"):
        return "oral", "LTR's table combines oral cavity and pharynx"
    if s.startswith("upper aerodigestive"):
        return "oral", "LTR's oral cavity and pharynx table covers only part of this site"
    if "leukaemia" in s:
        return "leukemia", "" if s.startswith("leukaemia: all") else "LTR's table is all leukemia types and ages"
    if s.startswith("non-hodgkin"):
        return "nhl", "" if s.endswith("all combined") else "LTR's table is all non-Hodgkin lymphoma"
    if s.startswith("lymphoma: all"):
        return "nhl", "IARC's site includes Hodgkin lymphoma; LTR's table is non-Hodgkin only"
    return None, "LTR publishes no tract table for this site"


def read_csv(name):
    with open(os.path.join(REF, name), newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def load_ltr():
    return {(r["site"], r["geoid10"]): r for r in read_csv("ltr-vol9-tracts.csv")}


def load_rel():
    rel = {}
    for r in read_csv("tract-rel-2020-2010-la.csv"):
        rel.setdefault(r["geoid20"], []).append(r)
    return rel


def match_chemicals(names, iarc):
    out, unmatched = [], []
    for raw in names:
        name = raw.strip()
        if not name:
            continue
        key = ALIASES.get(name.lower(), name.lower())
        pat = re.compile(r"(?<![\w-])" + re.escape(key) + r"(?!\w)", re.I)
        hits = [r for r in iarc if pat.search(r["agent"])]
        if not hits:
            unmatched.append(name)
        for r in hits:
            ltr, note = ltr_site_for(r["site"])
            out.append(dict(chemical=name, agent=r["agent"], iarc_site=r["site"], evidence=r["evidence"],
                            ltr_site=ltr or "", note=note))
    return out, unmatched


def cmd_sites(a):
    hits, unmatched = match_chemicals(re.split(r"[;\n]", a.chemicals), read_csv("iarc-sites.csv"))
    print("| chemical | IARC agent | site (IARC) | evidence in humans | LTR table | note |")
    print("|---|---|---|---|---|---|")
    for h in sorted(hits, key=lambda h: (h["chemical"], h["evidence"] != "sufficient", h["iarc_site"])):
        print(f"| {h['chemical']} | {h['agent']} | {h['iarc_site']} | {h['evidence']} | "
              f"{h['ltr_site'] or '-'} | {h['note']} |")
    strong = sorted({h["ltr_site"] for h in hits if h["ltr_site"] and h["evidence"] == "sufficient"})
    every = sorted({h["ltr_site"] for h in hits if h["ltr_site"]})
    print(f"\nSufficient evidence only:    --sites {','.join(strong) or 'none'}")
    print(f"Sufficient or limited:       --sites {','.join(every) or 'none'}")
    if unmatched:
        print("\nNot in IARC's list of sites with sufficient or limited evidence in humans: "
              + "; ".join(unmatched) + ". That is not a finding of no cancer risk: IARC may not have "
              "evaluated the chemical, may have classified it on animal or mechanistic evidence "
              "alone, or the name may be spelled differently in the list (check references/iarc-sites.csv).")


def overlaps(geoid20, rel):
    """The 2010 tracts a 2020 tract overlaps, by land area. A rate is never apportioned between
    them: each overlapping 2010 tract's published row is shown as it is."""
    if geoid20 not in rel:
        raise SystemExit(f"{geoid20} is not a 2020 Louisiana tract in the Census relationship file")
    out = []
    for r in rel[geoid20]:
        part, l20, l10 = (int(r[k]) for k in ("land_part", "land20", "land10"))
        out.append(dict(geoid10=r["geoid10"], share_of_2020=part / l20 if l20 else 0.0,
                        share_of_2010=part / l10 if l10 else 0.0))
    out.sort(key=lambda o: -o["share_of_2020"])
    for o in out:
        o["sliver"] = o["share_of_2020"] < SLIVER
    return out


def ltr_call(row):
    if not row or not row["rr"]:
        return ""
    p, rr = float(row["p"]), float(row["rr"])
    if p < 0.05:
        return "higher than Louisiana" if rr > 1 else "lower than Louisiana"
    return "not significantly different"


# ---------------------------------------------------------------- live sources

def http_json(url, params, post=False):
    data = urllib.parse.urlencode(params)
    req = (urllib.request.Request(url, data=data.encode(), method="POST") if post
           else urllib.request.Request(f"{url}?{data}"))
    req.add_header("User-Agent", "bayou community-health-baseline")
    last = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.load(r)
        except Exception as e:  # network or HTTP error: retry, then report which source failed
            last = e
            time.sleep(2 * (attempt + 1))
    raise SystemExit(f"{url}: {last}")


def quoted(values):
    return ",".join("'" + v.replace("'", "''") + "'" for v in values)


def fetch_live(tracts, categories):
    cat = "" if categories is None else f" AND categoryid in ({quoted(categories)})"
    tract_rows = http_json(PLACES_TRACT, {"$where": f"locationname in ({quoted(tracts)}){cat}",
                                          "$limit": 50000})
    counties = sorted({t[:5] for t in tracts})
    county_rows = http_json(PLACES_COUNTY, {"$where": f"locationid in ({quoted(counties)}) AND "
                                                      f"datavaluetypeid='CrdPrv'{cat}", "$limit": 50000})
    state_rows = http_json(PLACES_TRACT, {"$select": "locationname,measureid,data_value",
                                          "$where": f"stateabbr='LA'{cat}", "$limit": 100000})
    eji = http_json(EJI_SERVICE + "/query", {"where": f"GEOID in ({quoted(tracts)})",
                                             "outFields": ",".join(EJI_FIELDS), "returnGeometry": "false",
                                             "f": "json"}, post=True)
    if "error" in eji:
        raise SystemExit(f"EJI service: {eji['error']}")
    return dict(places_tract=tract_rows, places_county=county_rows, places_state=state_rows,
                eji=[f["attributes"] for f in eji.get("features", [])],
                retrieved=time.strftime("%Y-%m-%d"))


# ---------------------------------------------------------------- assembly

def num(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return None if x == -999 else x


def percentile(v, values):
    """Share of Louisiana tracts at or below v, as a whole percent."""
    return round(100 * sum(1 for x in values if x <= v) / len(values))


def assemble(tracts, sites, live, ltr, rel):
    """Everything the report shows, as plain data, so it can be tested without the network."""
    sites = ["all"] + [s for s in sites if s != "all"]
    dist = {}
    for r in live["places_state"]:
        v = num(r.get("data_value"))
        if v is not None:
            dist.setdefault(r["measureid"], []).append(v)
    county = {(r["locationid"], r["measureid"]): r for r in live["places_county"]}
    places, suppressed, measures = {}, [], {}
    for r in live["places_tract"]:
        measures[r["measureid"]] = (r["measure"], r["categoryid"], r["year"])
        v = num(r.get("data_value"))
        if v is None:
            suppressed.append((r["locationname"], r["measureid"]))
            continue
        places[(r["locationname"], r["measureid"])] = r
    missing_places = [t for t in tracts if not any(k[0] == t for k in places)]
    places_rows = []
    for mid in sorted(measures, key=lambda m: (measures[m][1], m)):
        label, catid, year = measures[mid]
        vals = dist.get(mid, [])
        row = dict(measure=mid, label=label, category=catid, year=year,
                   la_median=statistics.median(vals) if vals else None, la_n=len(vals), tracts={})
        for t in tracts:
            p = places.get((t, mid))
            c = county.get((t[:5], mid))
            if p:
                v = float(p["data_value"])
                row["tracts"][t] = dict(value=v, lo=num(p["low_confidence_limit"]),
                                        hi=num(p["high_confidence_limit"]),
                                        pct=percentile(v, vals) if vals else None,
                                        parish=num(c["data_value"]) if c else None,
                                        parish_name=c["locationname"] if c else "")
        places_rows.append(row)

    eji = {a["GEOID"]: {k: num(v) if k != "GEOID" else v for k, v in a.items()} for a in live["eji"]}

    cancer = []
    for t in tracts:
        for o in overlaps(t, rel):
            entry = dict(geoid20=t, **o, sites={})
            if not o["geoid10"].startswith("22"):
                entry["out_of_state"] = True
            for s in sites:
                entry["sites"][s] = ltr.get((s, o["geoid10"]))
            others = [ltr.get((s, o["geoid10"])) for s in LTR_SITES if s not in sites]
            others = [r for r in others if r]
            entry["others_published"] = len(others)
            entry["others_higher"] = sum(1 for r in others if ltr_call(r) == "higher than Louisiana")
            cancer.append(entry)
    state = {s: ltr.get((s, "22")) for s in sites}
    return dict(tracts=tracts, sites=sites, places=places_rows, suppressed=suppressed,
                missing_places=missing_places, eji=eji, cancer=cancer, state=state,
                retrieved=live.get("retrieved", ""))


# ---------------------------------------------------------------- output

LIMITS = """## Read first

1. **A baseline, not a cause.** These numbers describe the people who live here now. They do not
   show that any facility caused any illness. The Tumor Registry says its data "alone cannot be used
   to ascertain the cause of cancer" (Vol. 9, Discussion, p. 65).
2. **Many comparisons.** LTR found that 30.7% of Louisiana tracts had a statistically significantly
   higher rate than the state for all cancers combined or at least one cancer type (Vol. 9,
   Discussion, p. 65). With 17 cancer types per tract, some "higher" results are expected by chance.
   That is why the cancer types were chosen from the facility's chemicals before the rates were read.
3. **Not published is not zero.** LTR publishes a tract only if the 10-year population exceeds 20,000
   and the case count is at least 16. A missing row means the tract fell below those criteria.
4. **Two tract vintages.** LTR uses 2010 census tracts; PLACES and EJI use 2020 tracts. Each 2020
   tract is matched to the 2010 tracts it overlaps by land area (Census relationship file). The LTR
   rate is shown as published, never split or averaged across tracts.
5. **PLACES are modeled estimates, not counts.** CDC estimates each tract from BRFSS survey answers
   and the tract's population makeup (age, sex, race and ethnicity, county), so tract differences
   largely reflect who lives there. Tract values are crude prevalence and are compared only with the
   parish's crude prevalence. PLACES `CANCER` is adults who report ever being told they had cancer
   (excluding non-melanoma skin cancer): prevalence, not incidence. Never set it beside LTR rates.
6. **The EJI health flags are built from PLACES** (top third of U.S. tracts, earlier PLACES release),
   so they are not a second, independent source. AirToxScreen cancer risk is EPA's 2019 model of
   lifetime inhalation risk from air toxics, moved by CDC to 2020 tracts and rounded to one
   significant figure.
"""


def f1(v):
    return "" if v is None else f"{v:.1f}"


def ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def ltr_cell(row):
    if not row:
        return "not published"
    return (f"{row['rate']} ({row['rate_lo']}–{row['rate_hi']}); RR {row['rr']} ({row['rr_lo']}–"
            f"{row['rr_hi']}), p={row['p']}; {row['cases_per_yr']} cases/yr")


def render(d):
    t, out = d["tracts"], ["# Community health baseline", ""]
    out += [f"Tracts (2020): {', '.join(t)}. Cancer types chosen: "
            f"{', '.join(LTR_SITES[s] for s in d['sites'])}. Live sources retrieved {d['retrieved']}.", ""]
    out += [LIMITS, "## Cancer incidence (Louisiana Tumor Registry)", "",
            f"{LTR_SOURCE}. Rates per 100,000 per year, age-adjusted to the 2000 U.S. standard; RR is "
            "the tract rate over the Louisiana rate, with LTR's 95% interval and p-value. "
            "Nothing here is recomputed.", ""]
    out += ["| cancer type | Louisiana rate (95% CI) | Louisiana cases/yr |", "|---|---|---|"]
    for s in d["sites"]:
        r = d["state"][s]
        out.append(f"| {LTR_SITES[s]} | {r['rate']} ({r['rate_lo']}–{r['rate_hi']}) | {r['cases_per_yr']} |")
    out.append("")
    slivers = []
    for e in d["cancer"]:
        if e["sliver"]:
            slivers.append(e)
            continue
        head = (f"### 2020 tract {e['geoid20']} → 2010 tract {e['geoid10']} "
                f"({e['share_of_2020']:.0%} of the 2020 tract's land; {e['share_of_2010']:.0%} of the 2010 tract's)")
        out += [head, ""]
        if e.get("out_of_state"):
            out += ["Outside Louisiana; LTR covers Louisiana residents only.", ""]
            continue
        mil = next((r["military"] for r in e["sites"].values() if r and r["military"]), "")
        if mil:
            out += [f"Contains a military area ({mil}); LTR notes incidence may be underestimated there "
                    "(Vol. 9, Methods; Appendix B).", ""]
        out += ["| cancer type | tract rate (95% CI); rate ratio; p; cases | LTR's comparison |", "|---|---|---|"]
        for s, r in e["sites"].items():
            out.append(f"| {LTR_SITES[s]} | {ltr_cell(r)} | {ltr_call(r) or '—'} |")
        out += ["", f"Other cancer types published for this tract: {e['others_published']}; "
                    f"significantly higher than Louisiana: {e['others_higher']}. Not chosen in advance, so "
                    "not reported individually (see Read first, item 2).", ""]
    if slivers:
        out += ["Boundary slivers (under 5% of the 2020 tract's land), not shown: "
                + "; ".join(f"{e['geoid10']} in {e['geoid20']} ({e['share_of_2020']:.1%})" for e in slivers), ""]

    out += ["## Chronic disease estimates (CDC PLACES)", "",
            f"{PLACES_VINTAGE}. Adults, crude prevalence, percent. Each tract cell is the estimate (95% "
            "interval) and its rank among Louisiana tracts (percent of tracts at or below it). The "
            "Louisiana column is the median of Louisiana tracts, not the state prevalence.", ""]
    head = "| measure | year | parish | LA tract median | " + " | ".join(t) + " |"
    out += [head, "|" + "---|" * (4 + len(t))]
    for r in d["places"]:
        cells = []
        parish = ""
        for g in t:
            c = r["tracts"].get(g)
            if not c:
                cells.append("—")
                continue
            parish = parish or (f"{f1(c['parish'])}" if c["parish"] is not None else "")
            pct = f", {ordinal(c['pct'])}" if c["pct"] is not None else ""
            cells.append(f"{f1(c['value'])} ({f1(c['lo'])}–{f1(c['hi'])}){pct}")
        out.append(f"| {r['label']} | {r['year']} | {parish} | {f1(r['la_median'])} | " + " | ".join(cells) + " |")
    if len({g[:5] for g in t}) > 1:
        out += ["", "The tracts are in more than one parish; the parish column shows the first tract's parish. "
                    "baseline.csv has each tract's own parish value."]
    if d["missing_places"]:
        out += ["", f"No PLACES rows for: {', '.join(d['missing_places'])} (PLACES omits some tracts with "
                    "very small populations)."]
    if d["suppressed"]:
        out += ["", "Suppressed estimates: " + ", ".join(f"{a} {b}" for a, b in d["suppressed"])]
    out.append("")

    out += ["## Health vulnerability and air toxics (CDC/ATSDR EJI 2024)", "",
            "U.S. percentile ranks among census tracts (100% = highest). The health-flag count is EJI's "
            "Health Vulnerability Module score divided by 0.2: one flag for each condition whose PLACES "
            "estimate is in the top third of U.S. tracts (EJI 2024 Technical Documentation, pp. 21, 26).", "",
            "| tract | health flags (of 5) | " + " | ".join(HVM.values())
            + " | AirToxScreen 2019 cancer risk | diesel PM |", "|" + "---|" * (4 + len(HVM))]

    def pct(v):
        return "" if v is None else f"{v:.0%}"

    for g in t:
        a = d["eji"].get(g)
        if not a:
            out.append(f"| {g} | not in EJI |" + " |" * (2 + len(HVM)))
            continue
        flags = "" if a.get("RPL_HVM") is None else str(round(a["RPL_HVM"] / 0.2))
        out.append(f"| {g} | {flags} | " + " | ".join(pct(a.get(k)) for k in HVM)
                   + f" | {pct(a.get('EPL_TOTCR'))} | {pct(a.get('EPL_DSLPM'))} |")
    out += ["", "## Sources", "",
            f"- {LTR_SOURCE}: https://publichealth.lsuhsc.edu/louisiana-tumor-registry/ (archive: "
            "references/ltr-vol9-tracts.csv, hashes in references/sources.json)",
            "- U.S. Census Bureau, 2020 to 2010 census tract relationship file, Louisiana",
            f"- CDC PLACES tract data: {PLACES_TRACT}; county data: {PLACES_COUNTY}",
            f"- CDC/ATSDR Environmental Justice Index 2024: {EJI_SERVICE}",
            "- EJI 2024 Technical Documentation (AirToxScreen 2019 indicators, pp. 64-66; health "
            "vulnerability flags, pp. 21, 26): https://www.atsdr.cdc.gov/place-health/media/pdfs/2024/10/"
            "EJI_2024_Technical_Documentation.pdf", ""]
    return "\n".join(out)


def csv_rows(d):
    rows = []
    for e in d["cancer"]:
        for s, r in e["sites"].items():
            rows.append(dict(source="LTR Vol 9", geoid20=e["geoid20"], geoid10=e["geoid10"],
                             overlap_share_2020=f"{e['share_of_2020']:.4f}", sliver=e["sliver"], measure=s,
                             value=r["rate"] if r else "", lo=r["rate_lo"] if r else "",
                             hi=r["rate_hi"] if r else "", ratio=r["rr"] if r else "",
                             p=r["p"] if r else "", comparison=ltr_call(r) if r else "not published",
                             year="2013-2022", parish_value="", la_tract_median="",
                             la_tract_rank_pct="", page=f"pdf p. {r['pdf_page']}" if r else ""))
    for m in d["places"]:
        for g, c in m["tracts"].items():
            rows.append(dict(source="PLACES 2025", geoid20=g, geoid10="", overlap_share_2020="", sliver="",
                             measure=m["measure"], value=c["value"], lo=c["lo"], hi=c["hi"], ratio="", p="",
                             comparison="", year=m["year"], parish_value=c["parish"],
                             la_tract_median=m["la_median"], la_tract_rank_pct=c["pct"], page=""))
    for g, a in d["eji"].items():
        for k in EJI_FIELDS[1:]:
            rows.append(dict(source="EJI 2024", geoid20=g, geoid10="", overlap_share_2020="", sliver="",
                             measure=k, value="" if a.get(k) is None else a[k], lo="", hi="", ratio="", p="",
                             comparison="", year="", parish_value="", la_tract_median="",
                             la_tract_rank_pct="", page=""))
    return rows


def cmd_report(a):
    tracts = [t.strip() for t in a.tracts.split(",") if t.strip()]
    bad = [t for t in tracts if not re.fullmatch(r"22\d{9}", t)]
    if bad:
        raise SystemExit(f"not 11-digit Louisiana tract GEOIDs: {bad}")
    sites = [] if a.sites == "none" else [s.strip() for s in a.sites.split(",") if s.strip()]
    unknown = [s for s in sites if s not in LTR_SITES]
    if unknown:
        raise SystemExit(f"unknown --sites {unknown}; choose from {', '.join(LTR_SITES)}")
    rel = load_rel()
    for t in tracts:
        overlaps(t, rel)
    if a.fixture:
        with open(a.fixture, encoding="utf-8") as f:
            live = json.load(f)
    else:
        live = fetch_live(tracts, None if a.measures == "all" else DEFAULT_CATEGORIES)
    d = assemble(tracts, sites, live, load_ltr(), rel)
    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, "BASELINE.md"), "w", encoding="utf-8") as f:
        f.write(render(d) + "\n")
    rows = csv_rows(d)
    with open(os.path.join(a.out, "baseline.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {a.out}/BASELINE.md and baseline.csv ({len(rows)} rows)")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("sites", help="cancer types linked to the facility's chemicals (IARC)")
    p.add_argument("--chemicals", required=True, help="names separated by ';'")
    p.set_defaults(fn=cmd_sites)
    p = sub.add_parser("report", help="write BASELINE.md and baseline.csv")
    p.add_argument("--tracts", required=True, help="2020 tract GEOIDs, comma-separated")
    p.add_argument("--sites", required=True, help=f"comma-separated from: {', '.join(LTR_SITES)}; or none")
    p.add_argument("--measures", choices=("default", "all"), default="default",
                   help="default: PLACES health outcomes and health status; all: all 40 measures")
    p.add_argument("--fixture", help=argparse.SUPPRESS)
    p.add_argument("--out", required=True)
    p.set_defaults(fn=cmd_report)
    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
