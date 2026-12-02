#!/usr/bin/env python3
"""Maintenance only: rebuild references/bpt-values.csv, references/scghg-2023.csv and
references/sources.json from EPA's own files. damages.py never downloads; it reads the archive,
because EPA stopped applying these values in January 2026 and the files may not stay up.

  uv run -q --no-project --with openpyxl python -I build_archive.py --src DIR [--download]

--download fetches every file into DIR first (about 3.5 MB of workbooks plus a 9 MB PDF).
The SC-GHG table is read with `pdftotext -layout` (poppler).
"""
import argparse
import csv
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
REF = os.path.join(os.path.dirname(HERE), "references")
UA = {"User-Agent": "Mozilla/5.0 (bayou health-damages archive)"}
USD = "https://gaftp.epa.gov/benmap/bpts/archives/2024%20bpts/"
INC = "https://gaftp.epa.gov/benmap/BPTs/archives/2023%20BPTs/"
SCGHG = "https://www.epa.gov/system/files/documents/2023-12/epa_scghg_2023_report_final.pdf"
YEARS = (2025, 2030, 2035, 2040)
# Per the 2024 BPT TSD (p. 7-8, Figure 2), each value is dollars per ton emitted in a region or
# state, with the health effects summed over the whole continental US. Louisiana is in the SOUTH
# region (R5-R7) for the regionally modeled sectors, and has its own row for the three
# state-modeled sectors (boilers, ICE, EGUs). Only those Louisiana-relevant rows are kept, beside
# the national values. EPA's climate-region "regional_results" sheets aggregate several states and
# are less specific than the LA row, so they are not archived.
REGION, STATE = "SOUTH", "LA"

SECTORS = {
    "brick": "brick-kilns", "cement kilns": "cement-kilns", "coke ovens": "coke-ovens",
    "electric arc furnaces and argonoxy.": "electric-arc-furnaces",
    "electric arc furnaces and argon-oxy.": "electric-arc-furnaces", "ferroalloys": "ferroalloys",
    "gasoline distribution bulk terminals": "gasoline-distribution", "boilers": "industrial-boilers",
    "integrated iron and steel": "integrated-iron-steel", "ice": "internal-combustion-engines",
    "iron and steel foundries": "iron-steel-foundries", "oil and natural gas": "oil-natural-gas",
    "oil and natural gas transmissions": "oil-natural-gas-transmission",
    "oil and natural gas transmission": "oil-natural-gas-transmission",
    "paint stripping": "paint-stripping", "paint stripping / misc surface coating": "paint-stripping",
    "primary copper smelting": "primary-copper-smelting",
    "pulp and paper": "pulp-paper", "refineries": "refineries",
    "residential woodstoves": "residential-woodstoves", "secondary lead smelters": "secondary-lead-smelters",
    "synthetic organic chemical": "synthetic-organic-chemical", "taconite mining": "taconite-mining",
    "eaf & iis (combined)": "eaf-iis-combined", "electrical generating unit": "electricity-generating-units",
}
POLLUTANTS = {"PM2.5": "PM2.5", "PM": "PM2.5", "NOX": "NOx", "SO2": "SO2", "NH3": "NH3", "VOC": "VOC"}


def sector_key(raw):
    k = re.sub(r"\s+", " ", str(raw).strip().lower())
    k = {"socmi": "synthetic organic chemical"}.get(k, k)
    if k not in SECTORS:
        raise SystemExit(f"unmapped sector name {raw!r}; add it to SECTORS")
    return SECTORS[k]


def pol(raw):
    return POLLUTANTS[str(raw).strip().upper()]


def endpoint(raw):
    # EGU incidence sheets append " per short ton" to the same endpoint names the other sectors use.
    e = re.sub(r"\s+", " ", str(raw)).strip()
    return re.sub(r" per short ton$", "", e)


def files():
    out = []
    for y in YEARS:
        out += [(USD, f"{y}_BPT_PM_results_newHIF.xlsx"), (USD, f"{y}_BPT_O3_results_newHIF.xlsx"),
                (USD, f"{y}_BPT_PM_results_newHIF_eaf.xlsx"), (USD, f"{y}_BPT_O3_results_newHIF_eaf.xlsx"),
                (USD, f"BPT_PM_results_EGU_{y}.xlsx"), (USD, f"BPT_O3MDA8_results_EGU_{y}.xlsx"),
                (INC, f"{y}_bpt_pm_incidence_results_newhif_wegu.xlsx"),
                (INC, f"{y}_bpt_o3_incidence_results_newhif_wegu.xlsx")]
    return out + [(SCGHG.rsplit("/", 1)[0] + "/", SCGHG.rsplit("/", 1)[1])]


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def sheets(path):
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    out = {}
    for name in wb.sheetnames:
        rows = list(wb[name].iter_rows(values_only=True))
        hdr = [str(h) for h in rows[0]]
        out[name] = [dict(zip(hdr, r)) for r in rows[1:] if any(v is not None for v in r)]
    return out


class Sink:
    """Collects rows; a key seen twice must carry the same value (EPA's sheets repeat some rows)."""

    def __init__(self):
        self.rows, self.seen = [], {}

    def add(self, fname, sheet, **r):
        key = tuple(r[k] for k in ("kind", "analysis_year", "metric", "scope", "sector", "pollutant",
                                   "endpoint", "discount_rate", "estimate"))
        if key in self.seen:
            if self.seen[key] != r["value"]:
                raise SystemExit(f"{fname}!{sheet}: conflicting duplicate {key}: "
                                 f"{self.seen[key]} vs {r['value']}")
            return
        self.seen[key] = r["value"]
        self.rows.append(dict(r, source_file=f"{fname}!{sheet}"))


def rate(d):
    return f"0.0{d}"


def usd_workbook(sink, path, y, metric, fname, fixed_sector=None):
    """Sector workbooks (and the EAF & IIS ones, which carry no sector column)."""
    for sh, rows in sheets(path).items():
        if sh.endswith("national_results") or sh.endswith("regional_results"):
            is_reg = sh.endswith("regional_results")
            for r in rows:
                scope = r.get("region") if is_reg else "national"
                if is_reg and (fixed_sector is None or scope != REGION):
                    continue
                sec = fixed_sector or sector_key(r["sectorname"])
                p = pol(r.get("pollutant_short") or r.get("pollutant"))
                for col, v in r.items():
                    m = re.fullmatch(r"BPT\.(\d)\.(lo|hi|short|long)(?:\.region)?", col or "")
                    if m and v is not None:
                        sink.add(fname, sh, kind="usd", analysis_year=y, metric=metric, scope=scope,
                                 sector=sec, pollutant=p, endpoint="", discount_rate=rate(m.group(1)),
                                 estimate=m.group(2), value=v)
            continue
        m = re.fullmatch(r"(most_sectors|boilers|ICE)_(low|high|short|long)_(\d)", sh)
        if not m:
            raise SystemExit(f"{fname}: unexpected sheet {sh!r}")
        est = {"low": "lo", "high": "hi"}.get(m.group(2), m.group(2))
        for r in rows:
            if m.group(1) == "most_sectors":
                sec_raw, _, scope = str(r["sectorname"]).rpartition(" - ")
                if scope != REGION:
                    continue
            else:
                sec_raw, scope = r["sectorname"], r["State"]
                if scope != STATE:
                    continue
            for col, v in r.items():
                if col.upper() in POLLUTANTS and v is not None:
                    sink.add(fname, sh, kind="usd", analysis_year=y, metric=metric, scope=scope,
                             sector=sector_key(sec_raw), pollutant=pol(col), endpoint="",
                             discount_rate=rate(m.group(3)), estimate=est, value=v)


def egu_usd_workbook(sink, path, y, metric, fname):
    for sh, rows in sheets(path).items():
        if sh.endswith("national_results"):
            for r in rows:
                p = pol(r.get("pollutant") or "NOX")
                for col, v in r.items():
                    m = re.fullmatch(r"BPT\.(\d)\.(lo|hi|short|long)", col or "")
                    # The ozone EGU sheet carries lo/hi beside short/long; short/long match every
                    # other sector's ozone convention, so lo/hi are skipped there.
                    if not m or v is None or (metric == "o3" and m.group(2) in ("lo", "hi")):
                        continue
                    sink.add(fname, sh, kind="usd", analysis_year=y, metric=metric, scope="national",
                             sector="electricity-generating-units", pollutant=p, endpoint="",
                             discount_rate=rate(m.group(1)), estimate=m.group(2), value=v)
            continue
        m = re.fullmatch(r"most_sectors_(low|high|short|long)_(\d)", sh)
        if not m:
            raise SystemExit(f"{fname}: unexpected sheet {sh!r}")
        # The sheet name, not the Benefits.* column label, carries the estimate: the ozone sheets
        # label short-term results "lo" and long-term results "hi".
        est = {"low": "lo", "high": "hi"}.get(m.group(1), m.group(1))
        for r in rows:
            if r["sectorname"] != STATE:
                continue
            for col, v in r.items():
                if col.upper() in POLLUTANTS and v is not None:
                    sink.add(fname, sh, kind="usd", analysis_year=y, metric=metric, scope=STATE,
                             sector="electricity-generating-units", pollutant=pol(col), endpoint="",
                             discount_rate=rate(m.group(2)), estimate=est, value=v)


def inc_workbook(sink, path, y, metric, fname):
    for sh, rows in sheets(path).items():
        if sh.endswith("national_results") or sh.endswith("regional_results"):
            is_reg = sh.endswith("regional_results")
            for r in rows:
                scope = r.get("region") if is_reg else "national"
                sec = sector_key(r["sectorname"])
                # Regional results here hold boilers/ICE by climate region (superseded by the LA
                # sheets) and EAF & IIS by NORTH/SOUTH/WEST (kept).
                if is_reg and not (sec == "eaf-iis-combined" and scope == REGION):
                    continue
                p = pol(r.get("pollutant_short") or r.get("pollutant"))
                for est in (("lo", "hi") if metric == "pm" else ("short", "long")):
                    v = r.get(f"BPT.{est}")
                    if v is not None:
                        sink.add(fname, sh, kind="incidence", analysis_year=y, metric=metric,
                                 scope=scope, sector=sec, pollutant=p, endpoint=endpoint(r["Endpoint"]),
                                 discount_rate="", estimate=est, value=v)
            continue
        m = re.fullmatch(r"(most_sectors|boilers|ICE|EGU)_(low|high|short|long)", sh)
        if not m:
            raise SystemExit(f"{fname}: unexpected sheet {sh!r}")
        est = {"low": "lo", "high": "hi"}.get(m.group(2), m.group(2))
        for r in rows:
            if m.group(1) == "most_sectors":
                sec_raw, _, scope = str(r["sectorname"]).rpartition(" - ")
                if scope != REGION:
                    continue
            else:
                sec_raw, scope = r["sectorname"], r.get("State") or r.get("State.Region")
                if scope != STATE:
                    continue
            for col, v in r.items():
                if col.upper() in POLLUTANTS and v is not None:
                    sink.add(fname, sh, kind="incidence", analysis_year=y, metric=metric, scope=scope,
                             sector=sector_key(sec_raw), pollutant=pol(col),
                             endpoint=endpoint(r["Endpoint"]), discount_rate="", estimate=est, value=v)


def scghg_rows(pdf):
    txt = subprocess.run(["pdftotext", "-layout", pdf, "-"], capture_output=True, text=True).stdout
    # The appendix heading, not the table-of-contents entry (which pads "A.5." with spaces).
    start = txt.index("A.5. Annual Unrounded SC-CO2")
    out, years = [], set()
    for line in txt[start:].splitlines():
        m = re.match(r"\s*(20[2-8]\d)\s+((?:[\d,]+\s+){8}[\d,]+)\s*$", line)
        if not m:
            continue
        y = int(m.group(1))
        if y in years:
            continue
        years.add(y)
        vals = [int(v.replace(",", "")) for v in m.group(2).split()]
        for i, gas in enumerate(("CO2", "CH4", "N2O")):
            for j, rate in enumerate(("0.025", "0.02", "0.015")):
                out.append(dict(emission_year=y, gas=gas, near_term_rate=rate,
                                usd2020_per_metric_ton=vals[i * 3 + j]))
        if y == 2080:
            break
    if sorted(years) != list(range(2020, 2081)):
        raise SystemExit(f"SC-GHG table incomplete: {len(years)} years parsed")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--download", action="store_true")
    a = ap.parse_args()
    os.makedirs(a.src, exist_ok=True)
    today = datetime.date.today().isoformat()
    sources, sink, broken = [], Sink(), []
    for base, name in files():
        path = os.path.join(a.src, name)
        if a.download and not os.path.exists(path):
            with urllib.request.urlopen(urllib.request.Request(base + name, headers=UA), timeout=120) as r, \
                    open(path, "wb") as f:
                f.write(r.read())
        entry = dict(file=name, url=base + name, retrieved=today, bytes=os.path.getsize(path),
                     sha256=sha(path))
        if name.endswith(".xlsx") and not zipfile.is_zipfile(path):
            entry["status"] = "corrupt as served (not a readable zip); no values taken"
            broken.append(name)
            sources.append(entry)
            continue
        sources.append(entry)
        if name.endswith(".pdf"):
            continue
        y = int(re.search(r"(20\d\d)", name).group(1))
        metric = "pm" if "_PM_" in name.upper() else "o3"
        if "incidence" in name:
            inc_workbook(sink, path, y, metric, name)
        elif "EGU" in name:
            egu_usd_workbook(sink, path, y, metric, name)
        elif name.endswith("_eaf.xlsx"):
            usd_workbook(sink, path, y, metric, name, fixed_sector="eaf-iis-combined")
        else:
            usd_workbook(sink, path, y, metric, name)
    bpt = sink.rows
    cols = ["kind", "analysis_year", "metric", "scope", "sector", "pollutant", "endpoint",
            "discount_rate", "estimate", "value", "source_file"]
    with open(os.path.join(REF, "bpt-values.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        w.writerows(bpt)
    sc = scghg_rows(os.path.join(a.src, SCGHG.rsplit("/", 1)[1]))
    with open(os.path.join(REF, "scghg-2023.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(sc[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(sc)
    with open(os.path.join(REF, "sources.json"), "w") as f:
        json.dump(sources, f, indent=1)
        f.write("\n")
    print(f"bpt-values.csv: {len(bpt)} rows; scghg-2023.csv: {len(sc)} rows; corrupt: {broken or 'none'}")


if __name__ == "__main__":
    sys.exit(main())
