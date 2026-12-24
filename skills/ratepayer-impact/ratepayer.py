#!/usr/bin/env python3
"""Who pays for the power: bill arithmetic for bayou:ratepayer-impact.

Works on files the user downloads and numbers read from filings (no network). Stdlib only;
reading .xlsx needs openpyxl. Every output line carries its label: measured, reported or inferred.
Commands:
  eia861   <Sales_Ult_Cust_YYYY.xlsx|.csv> [--state LA] [--utility TEXT]
  revreq   --capital $ --life N --rate R [--om $/yr] [--years A-B]
  bill     --annual $ (--res-share S | --res-share-range LO,HI) --customers N [--kwh K] [--years Y]
  stranded --capital $ --life N --rate R --contract-years M [--om $/yr] [--exit-fee $]
           [--res-share S] [--customers N]
  terms    <filing.txt ...>
"""
import argparse
import csv
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # the plugin folder may be a read-only snapshot


def money(x):
    return f"${x:,.0f}" if abs(x) >= 100 or x == 0 else f"${x:,.2f}"


def num(s):
    try:
        return float(str(s).replace(",", "").replace("$", "").strip())
    except ValueError:
        return None


def dollars(s):
    """Accept 3.2e9, 3200000000, 3.2B, 550M, $1,234."""
    t = str(s).strip().replace(",", "").replace("$", "").upper()
    mult = {"K": 1e3, "M": 1e6, "B": 1e9}.get(t[-1:], 1)
    if t[-1:] in "KMB":
        t = t[:-1]
    try:
        return float(t) * mult
    except ValueError:
        raise argparse.ArgumentTypeError(f"not an amount: {s!r}")


def fraction(s):
    v = float(str(s).rstrip("%"))
    v = v / 100 if str(s).endswith("%") or v > 1 else v
    if not 0 <= v <= 1:
        raise argparse.ArgumentTypeError(f"share must be between 0 and 1 (or a percent): {s!r}")
    return v


# ---------- EIA-861 sales to ultimate customers (measured) ----------

def read_rows(path):
    p = Path(path)
    if p.suffix.lower() in (".xlsx", ".xlsm"):
        try:
            import openpyxl
        except ImportError:
            raise SystemExit("reading .xlsx needs openpyxl (pip install openpyxl), or save the sheet as CSV")
        wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
        ws = wb.worksheets[0]
        return [["" if c is None else str(c) for c in row] for row in ws.iter_rows(values_only=True)]
    with open(p, newline="", encoding="utf-8-sig") as f:
        return [row for row in csv.reader(f)]


CLASSES = ("RESIDENTIAL", "COMMERCIAL", "INDUSTRIAL", "TRANSPORTATION", "TOTAL")


MEASURES = (("revenues", ("revenue", "thousand dollars", "thousands dollars")),
            ("sales", ("sales", "megawatthours", "mwh")),
            ("customers", ("customers", "count")))


def sales_columns(rows):
    """EIA's sales file labels each class (RESIDENTIAL, ...) once, above a run of measure columns
    whose names or units (Revenues / Thousand Dollars, Sales / Megawatthours, Customers / Count)
    sit in the rows below it. Return (header row index, {name: col}) with names such as
    'residential customers'. The header row is the one that holds 'Utility Name'."""
    for i, row in enumerate(rows[:15]):
        if not any(c.strip().lower() == "utility name" for c in row):
            continue
        cols = {c.strip().lower(): j for j, c in enumerate(row) if c.strip()}
        block = rows[max(0, i - 3):i + 1]
        width = max(len(r) for r in block)
        group = ""
        for j in range(width):
            cells = [r[j].strip() for r in block if j < len(r) and r[j].strip()]
            for c in cells:
                if c.upper() in CLASSES:
                    group = c.upper()
            text = " ".join(cells).lower()
            for name, keys in MEASURES:
                if group and any(k in text for k in keys):
                    cols.setdefault(f"{group.lower()} {name}", j)
                    break
        return i, cols
    raise ValueError("no header row with 'Utility Name' in the first 15 rows")


def cmd_eia861(a):
    rows = read_rows(a.file)
    hi, cols = sales_columns(rows)
    need = ("residential revenues", "residential sales", "residential customers")
    if not all(k in cols for k in need):
        raise SystemExit(f"no RESIDENTIAL Revenues/Sales/Customers columns; found {sorted(cols)}")
    ui, si = cols.get("utility name"), cols.get("state")
    part = cols.get("part")
    own, num_i = cols.get("ownership"), cols.get("utility number")
    dtype = next((j for k, j in cols.items() if k.startswith("data type")), None)
    cell = lambda r, j: r[j].strip() if j is not None and j < len(r) else ""
    out = []
    for r in rows[hi + 1:]:
        if ui is None or ui >= len(r) or not r[ui].strip():
            continue
        if a.state and (si is None or r[si].strip().upper() != a.state.upper()):
            continue
        if a.utility and a.utility.lower() not in r[ui].lower():
            continue
        g = lambda k: num(r[cols[k]]) if k in cols and cols[k] < len(r) else None
        rev, mwh, cust = g("residential revenues"), g("residential sales"), g("residential customers")
        if not cust:
            continue
        tot = {c: g(f"{c} sales") for c in ("residential", "commercial", "industrial", "transportation")}
        all_mwh = sum(v for v in tot.values() if v)
        name = r[ui].strip()
        # EIA adds an imputed row per state and balancing authority (utility number 99999) for
        # utilities that didn't report. It isn't a utility; say so rather than list it as one.
        if cell(r, num_i) == "99999" or name.lower().startswith("adjustment"):
            name += " (EIA estimate for non-reporting utilities, not a utility)"
        elif cell(r, dtype).upper() == "I":
            name += " (imputed by EIA)"
        out.append({
            "utility": name, "part": cell(r, part), "ownership": cell(r, own),
            "customers": cust, "mwh": mwh, "rev_k": rev,
            "bill": rev * 1000 / cust / 12 if rev else None,
            "kwh_month": mwh * 1000 / cust / 12 if mwh else None,
            "cents": rev * 1000 / (mwh * 1000) * 100 if rev and mwh else None,
            "res_share_sales": mwh / all_mwh if mwh and all_mwh else None,
        })
    print("# Residential customers and bills, EIA-861 sales to ultimate customers (measured)")
    print("Average bill = residential revenue / customers / 12. It includes fuel and riders, not taxes.")
    print("Residential share of sales is a proxy allocator only; a cost-of-service study governs.\n")
    print("| Utility | Ownership | Part | Res. customers | Avg kWh/month | Avg bill/month | ¢/kWh | Res. share of MWh |")
    print("|---|---|---|---|---|---|---|---|")
    f = lambda v, fmt: fmt.format(v) if v is not None else "–"
    for o in out:
        print(f"| {o['utility']} | {o['ownership']} | {o['part']} | {o['customers']:,.0f} | {f(o['kwh_month'], '{:,.0f}')} | "
              f"{f(o['bill'], '${:,.2f}')} | {f(o['cents'], '{:.2f}')} | {f(o['res_share_sales'], '{:.1%}')} |")
    if not out:
        print("| (no rows matched) | | | | | | | |")
    elif a.state and not a.utility and len(out) > 1:
        cust = sum(o["customers"] for o in out)
        rev = sum(o["rev_k"] or 0 for o in out)
        mwh = sum(o["mwh"] or 0 for o in out)
        print(f"| **All rows above** | | | {cust:,.0f} | {mwh * 1000 / cust / 12:,.0f} | "
              f"${rev * 1000 / cust / 12:,.2f} | {rev / mwh * 100:.2f} | |")
        print("\nCheck the total against EIA's own state figure in Average_Bill_YYYY.xlsx (same zip). They should"
              " match; if not, a row was skipped or the file layout changed.")
    return 0


# ---------- revenue requirement (inferred from reported inputs) ----------

def schedule(capital, life, rate, om=0.0):
    """Year-by-year revenue requirement for a straight-line depreciated asset earning `rate`
    (pre-tax) on its net book value at the start of each year, plus fixed O&M."""
    dep = capital / life
    rows = []
    for t in range(1, life + 1):
        nbv = capital - dep * (t - 1)
        rows.append({"year": t, "nbv": nbv, "return": nbv * rate, "dep": dep, "om": om,
                     "rr": nbv * rate + dep + om})
    return rows


def crf(rate, n):
    return rate / n if rate == 0 else rate * (1 + rate) ** n / ((1 + rate) ** n - 1)


def span(s, life):
    m = re.fullmatch(r"(\d+)-(\d+)", s or "")
    if not m:
        return 1, life
    a, b = int(m.group(1)), int(m.group(2))
    if not 1 <= a <= b <= life:
        raise SystemExit(f"--years must fall within 1-{life}")
    return a, b


def cmd_revreq(a):
    rows = schedule(a.capital, a.life, a.rate, a.om)
    y0, y1 = span(a.years, a.life)
    sel = rows[y0 - 1:y1]
    total = sum(r["rr"] for r in rows)
    part = sum(r["rr"] for r in sel)
    lev = a.capital * crf(a.rate, a.life) + a.om
    print("# Revenue requirement (inferred: arithmetic on the inputs below)")
    print(f"Inputs: capital {money(a.capital)}, life {a.life} years straight-line, pre-tax return {a.rate:.2%}, "
          f"fixed O&M {money(a.om)}/yr. Replace each with the filing's own figure and cite it.\n")
    print(f"- Year-1 revenue requirement: {money(rows[0]['rr'])}")
    print(f"- Levelized annual (capital recovery factor {crf(a.rate, a.life):.4f}): {money(lev)}")
    print(f"- Lifetime total, years 1-{a.life}: {money(total)}")
    if (y0, y1) != (1, a.life):
        print(f"- Years {y0}-{y1}: {money(part)} ({part / total:.1%} of the lifetime total)")
    return 0


# ---------- per-customer bill (inferred) ----------

def per_customer(annual, share, customers, kwh=None):
    month = annual * share / customers / 12
    cents = month / kwh * 100 if kwh else None
    return month, cents


def cmd_bill(a):
    shares = [a.res_share] if a.res_share is not None else list(a.res_share_range)
    print("# Per-customer cost (inferred)")
    print(f"Annual amount to recover: {money(a.annual)}. Residential customers: {a.customers:,.0f}.")
    print("The residential share is the assumption that moves the answer most: cite the cost-of-service "
          "allocation if the filing has one, otherwise say it is a proxy.\n")
    print("| Residential share | Per customer per month | Per year | ¢/kWh at " +
          (f"{a.kwh:,.0f} kWh/mo" if a.kwh else "– kWh") + (f" | Over {a.years} years" if a.years else "") + " |")
    print("|---|---|---|---|" + ("---|" if a.years else ""))
    for s in shares:
        m, c = per_customer(a.annual, s, a.customers, a.kwh)
        row = f"| {s:.1%} | ${m:,.2f} | ${m * 12:,.2f} | {f'{c:.3f}' if c is not None else '–'} |"
        if a.years:
            row += f" ${m * 12 * a.years:,.0f} |"
        print(row)
    return 0


# ---------- stranded cost if the large customer leaves (inferred) ----------

def stranded(capital, life, rate, contract, om=0.0, exit_fee=0.0):
    rows = schedule(capital, life, rate, om)
    if not 0 < contract < life:
        raise ValueError("--contract-years must be between 1 and life - 1")
    after = rows[contract:]
    return {
        "undepreciated": rows[contract]["nbv"],
        "rr_after": sum(r["rr"] for r in after),
        "rr_total": sum(r["rr"] for r in rows),
        "years_after": len(after),
        "exit_fee": exit_fee,
    }


def cmd_stranded(a):
    s = stranded(a.capital, a.life, a.rate, a.contract_years, a.om, a.exit_fee)
    left = max(s["rr_after"] - s["exit_fee"], 0)
    print("# If the customer leaves when its contract ends (inferred)")
    print(f"Inputs: capital {money(a.capital)}, {a.life}-year life, {a.rate:.2%} pre-tax return, "
          f"fixed O&M {money(a.om)}/yr, contract {a.contract_years} years, exit fee {money(a.exit_fee)}.\n")
    print(f"- Undepreciated balance at the end of year {a.contract_years}: {money(s['undepreciated'])} "
          f"({s['undepreciated'] / a.capital:.0%} of the capital cost)")
    print(f"- Revenue requirement for years {a.contract_years + 1}-{a.life}: {money(s['rr_after'])}, "
          f"{s['rr_after'] / s['rr_total']:.1%} of the lifetime {money(s['rr_total'])}")
    print(f"- Left for other customers after the exit fee: {money(left)} over {s['years_after']} years")
    if a.res_share is not None and a.customers:
        m = left * a.res_share / a.customers / (s["years_after"] * 12)
        print(f"- Residential share {a.res_share:.1%} across {a.customers:,.0f} customers: "
              f"${m:,.2f} a month for {s['years_after']} years (${m * 12 * s['years_after']:,.0f} each in all)")
    print("\nThis assumes the plant stays in rates and nobody else buys its output. If the utility says the "
          "capacity will be needed anyway, that claim is *reported*; quote it with its docket and page.")
    return 0


# ---------- contract terms in a filing's text (reported) ----------

TERMS = [
    ("Contract term and extensions", r"\b(initial term|term of (?:this|the) (?:agreement|esa)|\d+[- ]year (?:term|agreement|contract)|extensions?)\b"),
    ("Minimum bill or minimum charge", r"\bminimum (?:monthly |annual )?(?:bills?|charges?|payments?|demand)\b"),
    ("Exit or termination payment", r"\b(?:(?:early )?termination (?:fees?|payments?|charges?)|exit fees?"
                                    r"|terminat\w* (?:of )?(?:the|its|this) (?:ESA|contract|agreement|service agreement)"
                                    r"|exit (?:the|its|this) (?:ESA|contract|agreement))\b"),
    ("Collateral or credit support", r"\b(?:collateral|credit support|letter of credit|parent guarant(?:y|ee)|security deposit)\b"),
    ("Contribution in aid of construction (customer pays up front)", r"\b(?:CIAC|contribution in aid of construction)\b"),
    ("Who bears stranded cost", r"\bstranded\b"),
    ("Cost allocation to other customers", r"\b(?:allocat\w+ to (?:all|other|retail) customers|jurisdictional (?:share|allocation)|cost of service study)\b"),
    ("Billing demand, ratchet or take-or-pay", r"\b(?:ratchet|take[- ]or[- ]pay|contract demand|billing demand)\b"),
    ("Ramp schedule", r"\bramp(?:-up| up|ing)?\b"),
    ("Riders and fuel pass-through", r"\b(?:rider|fuel adjustment|fuel adjustment clause|FAC)\b"),
    ("Firm or interruptible service", r"\b(?:interruptible|curtail\w*|firm service|load shed\w*)\b"),
    ("Redacted or confidential", r"\b(?:redacted|highly sensitive|confidential(?:ity)?|HSPM)\b"),
]


GARBLED = re.compile(r"[\u00bf\u00b6]")  # glyphs left by a PDF font without a usable text map


def scan_terms(paths):
    found = {name: [] for name, _ in TERMS}
    found["_garbled"] = []
    for p in paths:
        page = None
        with open(p, encoding="utf-8", errors="replace") as f:
            for n, line in enumerate(f, 1):
                m = re.search(r"(?:^|\f)\s*(?:page|p\.)\s*(\d+)\b", line, re.I)
                if "\f" in line:
                    page = (page or 1) + line.count("\f")
                if m and len(line.strip()) < 30:
                    page = int(m.group(1))
                if GARBLED.search(line):
                    found["_garbled"].append((Path(p).name, n, page, " ".join(line.split())[:80]))
                for name, rx in TERMS:
                    if re.search(rx, line, re.I):
                        found[name].append((Path(p).name, n, page, " ".join(line.split())[:160]))
    return found


def cmd_terms(a):
    found = scan_terms(a.files)
    print("# Large-load contract terms found in the filing text (reported, once read in context)")
    print("A hit is a place to read, not a finding. Quote the sentence with its page; a term marked "
          "'not found' may be redacted or in an exhibit that wasn't extracted.\n")
    print("| Term | Hits | First places to read |")
    print("|---|---|---|")
    for name, _ in TERMS:
        hits = found[name]
        where = "; ".join(f"{f}:{n}" + (f" (p. {pg})" if pg else "") for f, n, pg, _ in hits[:3])
        print(f"| {name} | {len(hits) or 'not found'} | {where} |")
    bad = found["_garbled"]
    if len(bad) >= 3:
        f, n, pg, text = bad[0]
        print(f"\n{len(bad)} lines came out of the PDF in a broken font encoding (first at {f}:{n}"
              + (f", p. {pg}" if pg else "") + f": \"{text}\"). Words on those lines can't match, so a "
              "'not found' above may be wrong: OCR those pages with bayou:document-ocr and run terms again.")
    if a.show:
        for name, _ in TERMS:
            for f, n, pg, text in found[name][:a.show]:
                print(f"\n[{name}] {f}:{n}" + (f" p. {pg}" if pg else "") + f"\n  {text}")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("eia861", help="residential customers, usage and bills from EIA-861 sales file")
    e.add_argument("file")
    e.add_argument("--state")
    e.add_argument("--utility")
    r = sub.add_parser("revreq", help="revenue requirement of a capital project")
    r.add_argument("--capital", type=dollars, required=True)
    r.add_argument("--life", type=int, required=True, help="depreciable life in years")
    r.add_argument("--rate", type=fraction, required=True, help="pre-tax return on rate base, e.g. 0.09 or 9%%")
    r.add_argument("--om", type=dollars, default=0.0, help="fixed O&M per year")
    r.add_argument("--years", help="a span such as 16-30 to total")
    b = sub.add_parser("bill", help="annual cost turned into a per-customer monthly amount")
    b.add_argument("--annual", type=dollars, required=True)
    g = b.add_mutually_exclusive_group(required=True)
    g.add_argument("--res-share", type=fraction)
    g.add_argument("--res-share-range", type=lambda s: [fraction(x) for x in s.split(",")])
    b.add_argument("--customers", type=float, required=True)
    b.add_argument("--kwh", type=float, help="residential kWh per month, for ¢/kWh")
    b.add_argument("--years", type=int)
    s = sub.add_parser("stranded", help="what is left for other customers if the large customer leaves")
    s.add_argument("--capital", type=dollars, required=True)
    s.add_argument("--life", type=int, required=True)
    s.add_argument("--rate", type=fraction, required=True)
    s.add_argument("--contract-years", type=int, required=True)
    s.add_argument("--om", type=dollars, default=0.0)
    s.add_argument("--exit-fee", type=dollars, default=0.0)
    s.add_argument("--res-share", type=fraction)
    s.add_argument("--customers", type=float)
    t = sub.add_parser("terms", help="find large-load contract terms in extracted filing text")
    t.add_argument("files", nargs="+")
    t.add_argument("--show", type=int, default=0, help="print up to N lines of context per term")
    a = ap.parse_args(argv)
    try:
        return {"eia861": cmd_eia861, "revreq": cmd_revreq, "bill": cmd_bill,
                "stranded": cmd_stranded, "terms": cmd_terms}[a.cmd](a)
    except (ValueError, OSError) as err:
        print(err, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
