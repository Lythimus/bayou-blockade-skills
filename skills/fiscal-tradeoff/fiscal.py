#!/usr/bin/env python3
"""What a property tax exemption costs each local taxing body, in terms people can picture: bayou:fiscal-tradeoff.

Reads numbers the user gives and files the user saved (no network). Stdlib only.
Commands:
  exempt       (--millage m.csv | --fastlane-rate 0.1024) (--taxes X | --assessed X | --market X [--ratio 0.15])
               [--rate 0.8] [--years 10] [--decline 0] [--start-year Y]
                                    each body's taxes forgone, by year and over the term
  equivalents  --amount X --costs costs.csv     how many of each local cost the amount would pay for
  per-job      --forgone X --jobs N [--reported N]   forgone taxes per promised and per reported job
  check        --taxes X --rate 0.8 --years 10 --stated Y    check a stated "estimated benefit"

Assessed value = fair market value x the class percentage (La. Const. art. VII, §18(B): 15% for
"other property", which covers industrial buildings and machinery; 10% for land). One mill is $1 of
tax per $1,000 of assessed value.
"""
import argparse
import csv
import re
import sys

sys.dont_write_bytecode = True  # the plugin folder may be a read-only snapshot


def dollars(s):
    """'3.2B', '$550M', '1,234,567', '75k' -> float."""
    t = str(s).strip().replace("$", "").replace(",", "").lower()
    mult = {"k": 1e3, "m": 1e6, "b": 1e9}.get(t[-1:], 1)
    if t[-1:] in "kmb":
        t = t[:-1]
    if not t:
        raise ValueError(f"not an amount: {s!r}")
    return float(t) * mult


def fraction(s):
    t = str(s).strip().rstrip("%")
    v = float(t)
    if "%" in str(s) or v > 1:
        v /= 100
    if not 0 <= v <= 1:
        raise ValueError(f"not a fraction: {s!r}")
    return v


def money(v):
    return f"${v:,.0f}"


def read_csv(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        return [{k.strip(): (v or "").strip() for k, v in r.items() if k} for r in csv.DictReader(f)]


def millages(path):
    rows = []
    for r in read_csv(path):
        rows.append({"body": r["body"], "mills": float(r["mills"]), "source": r.get("source", "")})
    if not rows:
        raise ValueError("no millages")
    return rows


def forgone(mills, rate, years, taxes=None, assessed=None, decline=0.0):
    """{'total_mills', 'years': [(i, taxes_before, forgone)], 'bodies': [(body, mills, share, per_year_first, over_term)]}"""
    total = sum(m["mills"] for m in mills)
    if total <= 0:
        raise ValueError("total millage must be positive")
    if taxes is None:
        taxes = assessed * total / 1000
    out_years = []
    for i in range(years):
        before = taxes * (1 - decline) ** i
        out_years.append((i + 1, before, before * rate))
    term = sum(y[2] for y in out_years)
    bodies = [(m["body"], m["mills"], m["mills"] / total, out_years[0][2] * m["mills"] / total,
               term * m["mills"] / total, m["source"]) for m in mills]
    return {"total_mills": total, "years": out_years, "term": term, "bodies": bodies, "taxes": taxes}


def cmd_exempt(a):
    if a.millage and a.fastlane_rate:
        raise ValueError("give --millage or --fastlane-rate, not both")
    if a.millage:
        mills = millages(a.millage)
    elif a.fastlane_rate:
        # FastLane's millage_rate is a fraction of assessed value: 0.1024 means 102.4 mills.
        rate_f = float(a.fastlane_rate)
        if not 0 < rate_f < 1:
            raise ValueError("--fastlane-rate is FastLane's millage_rate as a fraction, e.g. 0.1024 for 102.4 mills")
        mills = [{"body": "All bodies (FastLane millage_rate; no split by body)", "mills": rate_f * 1000,
                  "source": "FastLane application"}]
    else:
        raise ValueError("give --millage or --fastlane-rate")
    rate = fraction(a.rate)
    assessed = None
    basis = ""
    if a.taxes:
        taxes = dollars(a.taxes)
        basis = f"annual taxes before the exemption of {money(taxes)} (as given)"
    else:
        taxes = None
        if a.assessed:
            assessed = dollars(a.assessed)
            basis = f"assessed value {money(assessed)} (as given)"
        elif a.market:
            ratio = fraction(a.ratio)
            assessed = dollars(a.market) * ratio
            basis = f"fair market value {money(dollars(a.market))} x {ratio:.0%} = assessed {money(assessed)}"
        else:
            raise ValueError("give --taxes, --assessed or --market")
    decline = fraction(a.decline) if a.decline else 0.0
    r = forgone(mills, rate, a.years, taxes, assessed, decline)
    print(f"# Taxes forgone: {rate:.0%} exemption for {a.years} years\n")
    print(f"Basis: {basis}; total millage {r['total_mills']:.2f} -> {money(r['taxes'])} a year before the exemption"
          + (f", falling {decline:.0%} a year" if decline else ", held flat") + ". All figures are estimates (inferred) from the inputs above.\n")
    print("| Taxing body | Mills | Share | Forgone, first year | Forgone, whole term | Millage source |")
    print("|---|---|---|---|---|---|")
    for body, m, share, first, term, src in r["bodies"]:
        print(f"| {body} | {m:.2f} | {share:.1%} | {money(first)} | {money(term)} | {src} |")
    print(f"| **All bodies** | {r['total_mills']:.2f} | 100% | {money(r['years'][0][2])} | {money(r['term'])} | |")
    if a.start_year:
        print("\n| Year | Taxes before exemption | Forgone | Company pays |")
        print("|---|---|---|---|")
        for i, before, f in r["years"]:
            print(f"| {a.start_year + i - 1} | {money(before)} | {money(f)} | {money(before - f)} |")
    print("\nNot counted: what a project costs the same bodies (roads, deputies, drainage, schools for new families), "
          "and any payment in lieu of taxes or other agreement that replaces part of the exempted tax.")
    return 0


def cmd_equivalents(a):
    amount = dollars(a.amount)
    print(f"# What {money(amount)} a year would pay for\n")
    print("| Cost | Each | How many | Source |")
    print("|---|---|---|---|")
    for r in read_csv(a.costs):
        each = dollars(r["cost"])
        if each <= 0:
            raise ValueError(f"cost must be positive: {r}")
        print(f"| {r['label']} | {money(each)} | {amount / each:,.1f} | {r.get('source', '')} |")
    print("\nThe money isn't earmarked: it would go to each body's general budget. Say \"as much as\", not \"would pay for\".")
    return 0


def cmd_per_job(a):
    f = dollars(a.forgone)
    print("| Jobs | Count | Forgone taxes per job per year |")
    print("|---|---|---|")
    if a.jobs:
        print(f"| promised new jobs | {a.jobs:,} | {money(f / a.jobs)} |")
    if a.reported is not None:
        print(f"| reported jobs | {a.reported:,} | {money(f / a.reported) if a.reported else 'no jobs reported'} |")
    if not a.jobs and a.reported is None:
        print("| none promised | 0 | not defined: the application promises no jobs. Check its rule set: 2025-rules applications have no jobs section, and older contracts can drop the jobs term |")
    return 0


def cmd_check(a):
    taxes, rate, stated = dollars(a.taxes), fraction(a.rate), dollars(a.stated)
    calc = taxes * rate * a.years
    diff = stated - calc
    print(f"Annual taxes {money(taxes)} x {rate:.0%} x {a.years} years = {money(calc)}; stated {money(stated)}; "
          f"difference {money(diff)} ({diff / calc:+.1%}).")
    if abs(diff) > 0.01 * calc:
        print("The stated figure doesn't follow from these inputs: ask how it was computed before quoting either.")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("exempt", help="taxes forgone by each taxing body")
    e.add_argument("--millage", help="CSV of body,mills,source (gives the split by taxing body)")
    e.add_argument("--fastlane-rate", help="FastLane's millage_rate as a fraction, e.g. 0.1024 = 102.4 mills (one total, no split)")
    e.add_argument("--taxes", help="annual taxes before the exemption")
    e.add_argument("--assessed", help="assessed value")
    e.add_argument("--market", help="fair market value (cost) of the exempted property")
    e.add_argument("--ratio", default="15%", help="assessment ratio (default 15%%, art. VII §18(B) other property)")
    e.add_argument("--rate", default="80%", help="exemption rate (default 80%%)")
    e.add_argument("--years", type=int, default=10)
    e.add_argument("--decline", help="yearly fall in value from depreciation, e.g. 5%%")
    e.add_argument("--start-year", type=int)
    q = sub.add_parser("equivalents", help="the amount in local costs")
    q.add_argument("--amount", required=True)
    q.add_argument("--costs", required=True, help="label,cost,source")
    j = sub.add_parser("per-job", help="forgone taxes per job")
    j.add_argument("--forgone", required=True, help="taxes forgone per year")
    j.add_argument("--jobs", type=int, help="new jobs promised")
    j.add_argument("--reported", type=int, help="jobs reported at renewal")
    c = sub.add_parser("check", help="check a stated estimated benefit")
    c.add_argument("--taxes", required=True)
    c.add_argument("--rate", default="80%")
    c.add_argument("--years", type=int, default=10)
    c.add_argument("--stated", required=True)
    a = ap.parse_args(argv)
    try:
        return {"exempt": cmd_exempt, "equivalents": cmd_equivalents, "per-job": cmd_per_job,
                "check": cmd_check}[a.cmd](a)
    except (ValueError, OSError, KeyError, ZeroDivisionError) as err:
        print(f"error: {err}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
