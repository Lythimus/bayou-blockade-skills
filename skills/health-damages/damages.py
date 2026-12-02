#!/usr/bin/env python3
"""Health and climate damages of a facility's proposed emissions, from EPA's own published values.

PM2.5 and ozone: tons per year x EPA's sector benefit-per-ton (BPT) values, 2024 release, 2019
dollars, read from the frozen archive in references/bpt-values.csv. Climate: metric tons per year x
EPA's 2023 social cost of greenhouse gases (references/scghg-2023.csv), 2020 dollars.

Stdlib only; no network. The archive is rebuilt with scripts/build_archive.py.

  damages.py sectors [--year 2030]
  damages.py estimate --emissions proposed-emissions.csv --sector KEY --year 2030 --out DIR
                      [--ghg-year 2030] [--hours 8760] [--ledger it-ledger.csv]
"""
import argparse
import csv
import datetime
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REF = os.path.join(HERE, "references")
sys.path.insert(0, HERE)
import it_ledger  # noqa: E402

YEARS = (2025, 2030, 2035, 2040)
RATES = ("0.02", "0.03", "0.07")
GHG_RATES = ("0.025", "0.02", "0.015")
BPT_DOLLAR_YEAR = "2019"   # 2024 BPT TSD, Table 7 (currency year)
SCGHG_DOLLAR_YEAR = "2020"
SHORT_TO_METRIC = 0.90718474
# Most specific first. The state rows exist only for boilers, ICE and EGUs (modeled by state); the
# SOUTH rows for every other sector (modeled by NORTH/SOUTH/WEST region). TSD pp. 7-8.
SCOPES = ("LA", "SOUTH", "national")
SCOPE_LABEL = {"LA": "Louisiana (state-level)", "SOUTH": "SOUTH region (incl. Louisiana)",
               "national": "national"}
BPT_URL = "https://www.epa.gov/benmap/sector-based-pm25-and-ozone-benefit-ton-estimates"
TSD_URL = "https://www.epa.gov/system/files/documents/2024-06/source-apportionment-tsd-2024.pdf"
SCGHG_URL = "https://www.epa.gov/system/files/documents/2023-12/epa_scghg_2023_report_final.pdf"
EPA_2026 = ("EPA-452/R-26-002 (Jan. 2026) §4.1: \"the EPA is no longer monetizing benefits from "
            "PM2.5 and ozone but will continue to quantify the emissions\"")
EO_14154 = ("EO 14154 §6 (Jan. 20, 2025) disbanded the Interagency Working Group on the Social Cost "
            "of Greenhouse Gases and withdrew estimates based in whole or in part on its work")

SECTOR_NAMES = {
    "brick-kilns": "Brick kilns", "cement-kilns": "Cement kilns", "coke-ovens": "Coke ovens",
    "eaf-iis-combined": "EAF & IIS (combined)", "electric-arc-furnaces": "Electric arc furnaces",
    "electricity-generating-units": "Electricity generating units", "ferroalloys": "Ferroalloy facilities",
    "gasoline-distribution": "Gasoline distribution bulk terminals", "industrial-boilers": "Industrial boilers",
    "integrated-iron-steel": "Integrated iron & steel", "internal-combustion-engines": "Internal combustion engines",
    "iron-steel-foundries": "Iron and steel foundries", "oil-natural-gas": "Oil and natural gas",
    "oil-natural-gas-transmission": "Oil and natural gas transmission",
    "paint-stripping": "Paint stripping & misc. surface coating", "primary-copper-smelting": "Primary copper smelting",
    "pulp-paper": "Pulp and paper", "refineries": "Refineries", "residential-woodstoves": "Residential woodstoves",
    "secondary-lead-smelters": "Secondary lead smelters",
    "synthetic-organic-chemical": "Synthetic organic chemical manufacturing (SOCMI)",
    "taconite-mining": "Taconite mining",
}
# (metric, pollutant) pathways EPA values, and what each one is.
PATHWAYS = [
    ("pm", "PM2.5", "PM2.5 effects of directly emitted PM2.5"),
    ("pm", "SO2", "PM2.5 effects of SO2 (sulfate)"),
    ("pm", "NOx", "PM2.5 effects of NOx (nitrate)"),
    ("pm", "NH3", "PM2.5 effects of NH3 (ammonium)"),
    ("o3", "NOx", "Ozone effects of NOx"),
    ("o3", "VOC", "Ozone effects of VOC"),
]
EST = {"pm": ("lo", "hi"), "o3": ("short", "long")}
DEATHS = {"pm": "Mortality All Cause", "o3": "Mortality Respiratory"}

# Names and CAS numbers in proposed-emissions.csv that map to a valued pollutant. PM10, total PM and
# TSP are deliberately absent: they are not PM2.5 and are never substituted for it.
ALIASES = {
    "PM2.5": {"pm2.5", "pm 2.5", "pm-2.5", "pm25", "pm2.5 (filterable + condensable)", "fine particulate matter",
              "particulate matter 2.5", "pm2.5 total"},
    "SO2": {"so2", "sulfur dioxide", "sulphur dioxide"},
    "NOx": {"nox", "nitrogen oxides", "oxides of nitrogen", "nitrogen oxides (nox)"},
    "NH3": {"nh3", "ammonia"},
    "VOC": {"voc", "vocs", "volatile organic compounds", "volatile organic compound"},
    "CO2": {"co2", "carbon dioxide"},
    "CH4": {"ch4", "methane"},
    "N2O": {"n2o", "nitrous oxide"},
}
CAS = {"7446-09-5": "SO2", "7664-41-7": "NH3", "124-38-9": "CO2", "74-82-8": "CH4", "10024-97-2": "N2O"}
NOT_USED = {"pm10", "pm-10", "pm 10", "pm", "tsp", "total particulate", "particulate matter", "pm (total)",
            "co2e", "co2-e", "co2 equivalent", "ghg", "greenhouse gases", "co", "carbon monoxide"}
NOT_USED_WHY = {
    "co2e": "CO2e mixes gases with a GWP; the SC-GHG values are gas-specific (give CO2, CH4, N2O rows)",
    "pm10": "PM10 is not PM2.5; EPA's values are for PM2.5 only and it is never substituted",
    "co": "EPA publishes no benefit-per-ton value for CO",
}


def why_not(name):
    n = name.lower()
    if "co2" in n or "ghg" in n or "greenhouse" in n:
        return NOT_USED_WHY["co2e"]
    if n in ("co", "carbon monoxide"):
        return NOT_USED_WHY["co"]
    return NOT_USED_WHY["pm10"]


def classify(chemical, cas):
    n = re.sub(r"\s+", " ", chemical.strip().lower())
    if n in NOT_USED:
        return None
    for p, names in ALIASES.items():
        if n in names:
            return p
    return CAS.get(cas.strip())


def to_short_tpy(amount, unit, hours):
    u = re.sub(r"\s+", "", unit.strip().lower())
    if u in ("tpy", "tons/yr", "ton/yr", "tons/year", "tonsperyear", "tons/y", "stpy", "shorttons/yr"):
        return amount
    if u in ("lb/yr", "lbs/yr", "lb/year", "lbs/year", "lbsperyear"):
        return amount / 2000
    if u in ("metrictons/yr", "tonnes/yr", "tonne/yr", "metrictonnes/yr", "tonnes/year", "metrictpy"):
        return amount / SHORT_TO_METRIC
    if u in ("lb/hr", "lbs/hr", "lb/h"):
        if hours is None:
            raise SystemExit("an lb/hr row needs --hours (the permitted operating hours per year)")
        return amount * hours / 2000
    raise SystemExit(f"unrecognized unit {unit!r}; use tpy, lb/yr, lb/hr (with --hours) or tonnes/yr")


def read_emissions(path, hours):
    used, skipped = {}, []
    with open(path, newline="", encoding="utf-8-sig") as f:
        for i, r in enumerate(csv.DictReader(f), 2):
            chem = (r.get("chemical") or "").strip()
            if not chem:
                continue
            p = classify(chem, r.get("cas") or "")
            if p is None:
                n = chem.lower()
                if n in NOT_USED:
                    skipped.append((chem, why_not(n)))
                continue
            try:
                amt = float((r.get("amount") or "").replace(",", ""))
            except ValueError:
                raise SystemExit(f"{path} line {i}: amount {r.get('amount')!r} is not a number")
            tons = to_short_tpy(amt, r.get("unit") or "", hours)
            e = used.setdefault(p, dict(tpy=0.0, bases=set(), cites=[], unverified=0))
            e["tpy"] += tons
            e["bases"].add((r.get("basis") or "").strip() or "unstated")
            e["cites"].append(f"{(r.get('source_doc') or '').strip()} p. {(r.get('page') or '').strip()}")
            if (r.get("ocr_verified") or "").strip().lower() not in ("yes", "y", "true"):
                e["unverified"] += 1
    for p, e in used.items():
        if len(e["bases"]) > 1:
            raise SystemExit(f"{p}: rows mix bases {sorted(e['bases'])}; a PTE does not add to an actual. "
                             "Pass a CSV filtered to one basis.")
    return used, skipped


def load_bpt():
    with open(os.path.join(REF, "bpt-values.csv"), newline="") as f:
        return list(csv.DictReader(f))


def load_scghg():
    out = {}
    with open(os.path.join(REF, "scghg-2023.csv"), newline="") as f:
        for r in csv.DictReader(f):
            out[(int(r["emission_year"]), r["gas"], r["near_term_rate"])] = float(r["usd2020_per_metric_ton"])
    return out


def index(rows):
    ix = {}
    for r in rows:
        key = (r["kind"], int(r["analysis_year"]), r["metric"], r["scope"], r["sector"], r["pollutant"],
               r["endpoint"], r["discount_rate"], r["estimate"])
        ix[key] = (float(r["value"]), r["source_file"])
    return ix


def pick_usd_scope(ix, year, sector, metric, pol, scope):
    lo_e, hi_e = EST[metric]
    out = {}
    for dr in RATES:
        lo = ix.get(("usd", year, metric, scope, sector, pol, "", dr, lo_e))
        hi = ix.get(("usd", year, metric, scope, sector, pol, "", dr, hi_e))
        if lo and hi:
            out[dr] = (lo, hi)
    return out


def pick_usd(ix, year, sector, metric, pol):
    """Most specific scope with both estimates at every discount rate, or (None, {})."""
    for scope in SCOPES:
        got = pick_usd_scope(ix, year, sector, metric, pol, scope)
        if len(got) == len(RATES):
            return scope, got
    return None, {}


def incidence(ix, year, sector, metric, pol, scope):
    """{endpoint: ((lo, hi), source)} at the given scope."""
    lo_e, hi_e = EST[metric]
    eps = {k[6] for k in ix if k[0] == "incidence" and k[1] == year and k[2] == metric and k[3] == scope
           and k[4] == sector and k[5] == pol}
    out = {}
    for ep in sorted(eps):
        lo = ix.get(("incidence", year, metric, scope, sector, pol, ep, "", lo_e))
        hi = ix.get(("incidence", year, metric, scope, sector, pol, ep, "", hi_e))
        # Ozone morbidity endpoints have short-term values only; long-term covers mortality alone.
        if lo and hi:
            out[ep] = ((lo[0], hi[0]), f"{lo[1]}; {hi[1]}")
        elif lo:
            out[ep] = ((lo[0], None), lo[1])
    return out


def sig3(v):
    """Three significant figures: EPA publishes its per-ton values to three."""
    return float(f"{v:.3g}")


def fmt(v, money=False):
    if v is None:
        return "—"
    if money:
        v = sig3(v)
        if abs(v) >= 1e9:
            return f"${v / 1e9:.3g} billion"
        if abs(v) >= 1e6:
            return f"${v / 1e6:.3g} million"
        return f"${v:,.0f}"
    v = sig3(v)
    if abs(v) >= 100:
        return f"{v:,.0f}"
    if abs(v) >= 1:
        return f"{v:,.1f}"
    return f"{v:.2g}"


def rng(lo, hi, money=False):
    if hi is None or lo == hi:
        return fmt(lo, money)
    return f"{fmt(lo, money)}–{fmt(hi, money)}"


def corrupt_files():
    import json
    with open(os.path.join(REF, "sources.json")) as f:
        return [s["file"] for s in json.load(f) if s.get("status")]


def cmd_sectors(a):
    ix = index(load_bpt())
    year = a.year
    print(f"EPA sector benefit-per-ton values, analysis year {year}; scope Louisiana gets "
          "(LA = state row, SOUTH = region row, nat = national only, -- = none):\n")
    cols = [f"{m}:{p}" for m, p, _ in PATHWAYS]
    print(f"{'key':32} " + " ".join(f"{c:9}" for c in cols))
    for key in sorted(SECTOR_NAMES):
        cells = []
        for m, p, _ in PATHWAYS:
            scope, _ = pick_usd(ix, year, key, m, p)
            cells.append({"LA": "LA", "SOUTH": "SOUTH", "national": "nat", None: "--"}[scope])
        print(f"{key:32} " + " ".join(f"{c:9}" for c in cells))
    print("\nNames:")
    for key in sorted(SECTOR_NAMES):
        print(f"  {key:32} {SECTOR_NAMES[key]}")
    bad = corrupt_files()
    if bad:
        print(f"\nEPA files corrupt as served (no values): {', '.join(bad)}")
    print("\nNo sector fits ammonia, fertilizer, LNG liquefaction, hydrogen or plastics plants as such. Pick "
          "the sector whose processes match the emitting units, state why, or do not estimate.")


def ledger_row(**kw):
    row = {c: "" for c in it_ledger.COLUMNS}
    row.update({k: ("" if v is None else str(v)) for k, v in kw.items()})
    return row


def num(v):
    return f"{v:.6g}" if abs(v) < 1e6 else f"{v:.0f}"


def cmd_estimate(a):
    if a.year not in YEARS:
        raise SystemExit(f"--year must be one of {YEARS} (EPA's analysis years)")
    if a.sector not in SECTOR_NAMES:
        raise SystemExit(f"unknown --sector {a.sector!r}; run `damages.py sectors`")
    ghg_year = a.ghg_year or a.year
    if not 2020 <= ghg_year <= 2080:
        raise SystemExit("--ghg-year must be 2020-2080 (the range of EPA's 2023 table)")
    used, skipped = read_emissions(a.emissions, a.hours)
    ix = index(load_bpt())
    sc = load_scghg()
    today = datetime.date.today().isoformat()
    os.makedirs(a.out, exist_ok=True)
    detail, ledger, notes = [], [], []
    usd_tbl, death_tbl, morb_tbl, scope_tbl, missing = [], [], [], [], []

    for metric, pol, label in PATHWAYS:
        if pol not in used:
            continue
        e = used[pol]
        tpy = e["tpy"]
        basis = next(iter(e["bases"]))
        scope, vals = pick_usd(ix, a.year, a.sector, metric, pol)
        if scope is None:
            missing.append((label, pol))
            ledger.append(ledger_row(
                side="cost", category="health", item=f"{label}: no EPA value for this sector",
                party="national-public", unit="USD/yr", period="annual", basis="published-value",
                source=BPT_URL, pin=f"{a.sector}, {a.year}: no {metric.upper()} {pol} value at any scope",
                method=f"{num(tpy)} tpy {pol} ({basis}); EPA publishes no per-ton value to apply",
                limit="Not quantified: the absence of an EPA value is not a zero",
                written_by="health-damages", date=today))
            continue
        nat = pick_usd_scope(ix, a.year, a.sector, metric, pol, "national").get("0.03")
        scope_tbl.append((label, scope, nat))
        for dr in RATES:
            (lo, lo_src), (hi, hi_src) = vals[dr]
            usd_tbl.append((label, dr, tpy * lo, tpy * hi))
            detail.append(dict(kind="usd", pathway=label, pollutant=pol, metric=metric, scope=scope,
                               endpoint="all valued endpoints", discount_rate=dr, tpy=num(tpy),
                               per_ton_low=lo, per_ton_high=hi, low=round(tpy * lo), high=round(tpy * hi),
                               unit=f"USD{BPT_DOLLAR_YEAR}/yr", source=f"{lo_src}; {hi_src}"))
            ledger.append(ledger_row(
                side="cost", category="health", item=f"{label}: deaths and illnesses, valued",
                party="national-public", low=round(tpy * lo), high=round(tpy * hi), unit="USD/yr",
                dollar_year=BPT_DOLLAR_YEAR, discount_rate=dr, period="annual", basis="published-value",
                source=BPT_URL, pin=f"bpt-values.csv: {lo_src}; {hi_src}",
                method=(f"{num(tpy)} tpy {pol} ({basis}) x EPA 2024 BPT, {a.sector}, "
                        f"{SCOPE_LABEL[scope]}, analysis year {a.year}; low/high = EPA {'/'.join(EST[metric])}"),
                limit=("EPA stopped monetizing PM2.5/ozone benefits in Jan. 2026; sector-average value, "
                       "not modeled for this site; effects summed over the whole US"),
                written_by="health-damages", date=today))
        inc = incidence(ix, a.year, a.sector, metric, pol, scope)
        inc_scope = scope
        if not inc:
            inc = incidence(ix, a.year, a.sector, metric, pol, "national")
            inc_scope = "national"
            if inc:
                notes.append(f"{label}: incidence falls back to national values (no {scope} incidence rows)")
        for ep, ((lo, hi), src) in inc.items():
            row = dict(kind="incidence", pathway=label, pollutant=pol, metric=metric, scope=inc_scope,
                       endpoint=ep, discount_rate="", tpy=num(tpy), per_ton_low=lo,
                       per_ton_high="" if hi is None else hi, low=tpy * lo,
                       high="" if hi is None else tpy * hi, unit="cases/yr", source=src)
            detail.append(row)
            if ep == DEATHS[metric]:
                death_tbl.append((label, ep, tpy * lo, None if hi is None else tpy * hi))
                if hi is not None:
                    ledger.append(ledger_row(
                        side="cost", category="health", item=f"{label}: premature deaths ({ep.lower()})",
                        party="national-public", low=f"{tpy * lo:.4g}", high=f"{tpy * hi:.4g}", unit="deaths/yr",
                        period="annual", basis="published-value", source=BPT_URL, pin=f"bpt-values.csv: {src}",
                        method=(f"{num(tpy)} tpy {pol} ({basis}) x EPA incidence per ton, {a.sector}, "
                                f"{SCOPE_LABEL[inc_scope]}, {a.year}; low/high = EPA {'/'.join(EST[metric])}"),
                        limit="Statistical deaths summed over the whole US; sector-average, not site-modeled",
                        written_by="health-damages", date=today))
            else:
                morb_tbl.append((label, ep, tpy * lo, None if hi is None else tpy * hi))

    ghg_tbl = []
    for gas in ("CO2", "CH4", "N2O"):
        if gas not in used:
            continue
        e = used[gas]
        tonnes = e["tpy"] * SHORT_TO_METRIC
        basis = next(iter(e["bases"]))
        for dr in GHG_RATES:
            v = sc[(ghg_year, gas, dr)]
            ghg_tbl.append((gas, dr, tonnes, v, tonnes * v))
            detail.append(dict(kind="scghg", pathway=f"Climate damages of {gas}", pollutant=gas, metric="scghg",
                               scope="global", endpoint="", discount_rate=dr, tpy=num(e["tpy"]),
                               per_ton_low=v, per_ton_high=v, low=round(tonnes * v), high=round(tonnes * v),
                               unit=f"USD{SCGHG_DOLLAR_YEAR}/yr",
                               source=f"scghg-2023.csv: EPA 2023 SC-GHG Table A.5.1, {ghg_year}"))
            ledger.append(ledger_row(
                side="cost", category="environment", item=f"Climate damages of {gas} emissions (EPA 2023 SC-{gas})",
                party="global-public", low=round(tonnes * v), high=round(tonnes * v), unit="USD/yr",
                dollar_year=SCGHG_DOLLAR_YEAR, discount_rate=dr, period="annual", basis="published-value",
                source=SCGHG_URL, pin=f"Table A.5.1, emission year {ghg_year}",
                method=(f"{num(e['tpy'])} short tpy {gas} ({basis}) x 0.90718474 = {num(tonnes)} metric t x "
                        f"${v:,.0f}/t ({float(dr):.1%} near-term rate)"),
                limit=("EPA's last published estimate, withdrawn as federal policy by EO 14154 §6; "
                       "global damages, not Louisiana's"),
                written_by="health-damages", date=today))

    bad = corrupt_files()
    if a.sector == "electricity-generating-units" and (
            (a.year == 2025 and any("PM_results_EGU_2025" in b for b in bad)) or
            (a.year == 2040 and any("O3MDA8_results_EGU_2040" in b for b in bad))):
        notes.append(f"EPA's EGU workbook for {a.year} is corrupt as served; those pathways have no dollar value")

    write_csv(os.path.join(a.out, "damages.csv"), detail)
    write_ledger_rows(os.path.join(a.out, "ledger-rows.csv"), ledger)
    md = render(a, used, skipped, scope_tbl, usd_tbl, death_tbl, morb_tbl, ghg_tbl, missing, notes, ghg_year)
    with open(os.path.join(a.out, "DAMAGES.md"), "w", encoding="utf-8") as f:
        f.write(md)
    print(f"wrote {a.out}/DAMAGES.md, damages.csv, ledger-rows.csv ({len(ledger)} ledger rows)")
    if a.ledger:
        if not os.path.exists(a.ledger):
            it_ledger.write(a.ledger, [])
        it_ledger.cmd_add(argparse.Namespace(ledger=a.ledger, rows=os.path.join(a.out, "ledger-rows.csv")))


def write_csv(path, rows):
    cols = ["kind", "pathway", "pollutant", "metric", "scope", "endpoint", "discount_rate", "tpy",
            "per_ton_low", "per_ton_high", "low", "high", "unit", "source"]
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def write_ledger_rows(path, rows):
    errs = it_ledger.check_all(rows)
    if errs:
        raise SystemExit("internal: ledger rows fail validation:\n" + "\n".join(errs))
    it_ledger.write(path, rows)


def render(a, used, skipped, scope_tbl, usd_tbl, death_tbl, morb_tbl, ghg_tbl, missing, notes, ghg_year):
    L = [f"# Health and climate damages: {SECTOR_NAMES[a.sector]} sector values, analysis year {a.year}", ""]
    L += ["**Read first.**", "",
          f"- {EPA_2026}. These are EPA's last published per-ton values (2024 release, {BPT_DOLLAR_YEAR} "
          "dollars), still posted on EPA's BenMAP page. They are offered to show what the EAS leaves at zero, "
          "not as a forecast of what this facility will cost anyone.",
          "- Each value is EPA's average for the sector: what one ton emitted in Louisiana (state-modeled "
          "sectors) or in EPA's SOUTH region (all others) does to health, summed over everyone in the "
          "continental US who breathes the resulting PM2.5 and ozone. It is not the fenceline community's "
          "share, and nobody has modeled this facility's own stacks.",
          "- Ranges are EPA's own: PM2.5 low/high are two mortality studies; ozone low/high are the short-term "
          "and long-term exposure estimates (alternatives, never added). Three discount rates are shown "
          "because EPA publishes three. No midpoint is meaningful.",
          f"- Emissions are the CSV's figures as given ({', '.join(sorted({b for e in used.values() for b in e['bases']})) or 'none'}). "
          "A potential to emit is a permitted ceiling, not a forecast of actual emissions.", ""]
    L += ["## Inputs", "", "| Pollutant | tons/yr (short) | basis | rows not OCR-verified | cited at |", "|---|---|---|---|---|"]
    for p, e in used.items():
        L.append(f"| {p} | {fmt(e['tpy'])} | {', '.join(sorted(e['bases']))} | {e['unverified']} | "
                 f"{'; '.join(e['cites'][:3])}{' …' if len(e['cites']) > 3 else ''} |")
    if skipped:
        L += ["", "Rows not used:", ""] + [f"- {c}: {w}" for c, w in skipped]
    if not any(p in used for p in ("PM2.5", "SO2", "NOx", "NH3", "VOC", "CO2", "CH4", "N2O")):
        L += ["", "**No valued pollutant found in the CSV.**"]
    if "PM2.5" not in used and any(p in used for p in ("SO2", "NOx", "NH3")):
        L += ["", "No PM2.5 row: direct PM2.5 is usually the largest per-ton value. If the application lists "
              "only PM10 or total PM, ask for the PM2.5 fraction instead of substituting."]
    if scope_tbl:
        L += ["", "## Which EPA value applies", "",
              f"Sector: **{a.sector}** ({SECTOR_NAMES[a.sector]}). Confirm the sector matches the emitting "
              "units; the choice can change the result by a factor of two or more.", "",
              "| Pathway | value used | national value, 3% low (context only) |", "|---|---|---|"]
        for label, scope, nat in scope_tbl:
            L.append(f"| {label} | {SCOPE_LABEL[scope]} | {fmt(nat[0][0], True) + '/ton' if nat else '—'} |")
    if usd_tbl:
        L += ["", f"## Valued health effects, {BPT_DOLLAR_YEAR} dollars per year", "",
              "| Pathway | 2% | 3% | 7% |", "|---|---|---|---|"]
        by = {}
        for label, dr, lo, hi in usd_tbl:
            by.setdefault(label, {})[dr] = (lo, hi)
        for label, d in by.items():
            L.append(f"| {label} | " + " | ".join(rng(*d[dr], money=True) for dr in RATES) + " |")
        L.insert(len(L) - len(by) - 2, "Each pathway is a distinct effect (EPA assigns each case to one "
                 "precursor), so a column adds. The ozone low end is the short-term estimate and the high end "
                 "the long-term one; the total's range inherits that.\n")
        tot = {dr: (sum(d[dr][0] for d in by.values()), sum(d[dr][1] for d in by.values())) for dr in RATES}
        if len(by) > 1:
            L.append("| **All pathways** | " +
                     " | ".join(f"**{rng(*tot[dr], money=True)}**" for dr in RATES) + " |")
    if death_tbl:
        L += ["", "## Premature deaths per year", "", "| Pathway | endpoint | low–high |", "|---|---|---|"]
        for label, ep, lo, hi in death_tbl:
            L.append(f"| {label} | {ep} | {rng(lo, hi)} |")
        if len(death_tbl) > 1 and all(hi is not None for *_, hi in death_tbl):
            L.append(f"| **All pathways** | | **{rng(sum(r[2] for r in death_tbl), sum(r[3] for r in death_tbl))}** |")
        L += ["", "A fraction of a death per year is a statistical expectation across a large population, not a "
              "named person. Over a 30-year permit life multiply by the years only with that caveat."]
    for kind, title in (("PM2.5", "PM2.5-related"), ("Ozone", "Ozone-related")):
        mine = [r for r in morb_tbl if r[0].startswith(kind)]
        if not mine:
            continue
        # Precursors of the same pollutant add (EPA apportions each effect to one precursor); PM2.5 and
        # ozone counts are kept apart because EPA reports them from different studies.
        agg = {}
        for label, ep, lo, hi in mine:
            a_lo, a_hi = agg.get(ep, (0.0, 0.0))
            agg[ep] = (a_lo + lo, None if hi is None or a_hi is None else a_hi + hi)
        L += ["", f"## {title} illnesses and lost days per year, all precursors", "",
              "| EPA endpoint | low–high |", "|---|---|"]
        L += [f"| {ep} | {rng(lo, hi)} |" for ep, (lo, hi) in agg.items()]
    if ghg_tbl:
        L += ["", f"## Climate damages, {SCGHG_DOLLAR_YEAR} dollars per year (emission year {ghg_year})", "",
              f"{EO_14154}. The values below are EPA's last published estimates (2023 report, Table A.5.1), "
              "shown at all three of EPA's near-term discount rates. They measure global damages.", "",
              "| Gas | metric t/yr | 2.5% | 2.0% | 1.5% |", "|---|---|---|---|---|"]
        by = {}
        for gas, dr, t, v, d in ghg_tbl:
            by.setdefault(gas, {"t": t})[dr] = (v, d)
        for gas, d in by.items():
            L.append(f"| {gas} | {fmt(d['t'])} | " +
                     " | ".join(f"{fmt(d[dr][1], True)} (${d[dr][0]:,.0f}/t)" for dr in GHG_RATES) + " |")
    if missing:
        L += ["", "## Pollutants with no EPA value for this sector", ""]
        L += [f"- {label}: EPA publishes no per-ton value for {a.sector}. Not estimated; not zero." for label, _ in missing]
    if notes:
        L += ["", "## Notes", ""] + [f"- {n}" for n in notes]
    L += ["", "## Sources", "",
          f"- EPA, sector-based PM2.5 and ozone benefit-per-ton estimates (2024 release): {BPT_URL}",
          f"- EPA, Estimating the Benefit per Ton of Reducing Directly-Emitted PM2.5, PM2.5 Precursors and Ozone "
          f"Precursors from 21 Sectors (2024 TSD): {TSD_URL}",
          f"- EPA, Report on the Social Cost of Greenhouse Gases (Nov. 2023): {SCGHG_URL}",
          "- Archived workbook, sheet and SHA-256 for every value: skills/health-damages/references/sources.json", ""]
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sectors")
    s.add_argument("--year", type=int, default=2030, choices=YEARS)
    s.set_defaults(fn=cmd_sectors)
    e = sub.add_parser("estimate")
    e.add_argument("--emissions", required=True)
    e.add_argument("--sector", required=True)
    e.add_argument("--year", type=int, required=True)
    e.add_argument("--ghg-year", type=int)
    e.add_argument("--hours", type=float)
    e.add_argument("--ledger")
    e.add_argument("--out", required=True)
    e.set_defaults(fn=cmd_estimate)
    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
