#!/usr/bin/env python3
"""IT cost-benefit ledger: one CSV per campaign, shared by every skill that prices a cost or a
benefit. The schema and the reasons behind each rule are in references/it-ledger.md at the
plugin root; this file enforces them.

Stdlib only, so any skill can call it with plain python3.

  it_ledger.py init   LEDGER.csv
  it_ledger.py add    LEDGER.csv --rows ROWS.csv
  it_ledger.py check  LEDGER.csv
  it_ledger.py render LEDGER.csv [--out LEDGER.md]
"""
import argparse
import csv
import os
import re
import sys

COLUMNS = ["id", "side", "category", "item", "party", "low", "high", "unit", "dollar_year",
           "discount_rate", "period", "basis", "source", "pin", "method", "limit",
           "written_by", "date"]
SIDES = {"cost", "benefit"}
CATEGORIES = {"health", "environment", "fisheries", "tourism-recreation", "property",
              "public-infrastructure", "emergency-services", "jobs", "payroll", "tax-revenue",
              "tax-abatement", "other"}
PARTIES = {"residents-near-site", "parish-public", "state-public", "national-public", "global-public",
           "parish-government", "school-board", "sheriff", "state-treasury", "applicant",
           "customers", "workers"}
BASES = {"permitted-maximum", "applicant-claim", "reported-actual", "agency-estimate",
         "published-value", "modeled"}
REQUIRED = ["side", "category", "item", "party", "unit", "period", "basis", "source", "pin",
            "method", "limit", "written_by", "date"]
# Rows are added together only when every one of these matches; see rule 1 in it-ledger.md.
# category and party are in the key so unlike things never total together: a parish's wages, a
# tourist commission's tax receipts and statewide landings can share every other field.
GROUP_KEY = ("side", "category", "party", "unit", "dollar_year", "discount_rate", "period", "basis")


def _num(v):
    return float(v.replace(",", "")) if v not in ("", None) else None


def validate(row, n):
    """Return a list of error strings for one row (n is its 1-based data line)."""
    errs = []
    where = f"row {n} ({row.get('id') or 'no id'})"
    for c in REQUIRED:
        if not (row.get(c) or "").strip():
            errs.append(f"{where}: {c} is empty")
    if row.get("side") and row["side"] not in SIDES:
        errs.append(f"{where}: side must be cost or benefit, not {row['side']!r}")
    if row.get("category") and row["category"] not in CATEGORIES:
        errs.append(f"{where}: unknown category {row['category']!r}")
    p = row.get("party", "")
    if p and p not in PARTIES and not re.fullmatch(r"regional-public:.+", p):
        errs.append(f"{where}: unknown party {p!r}")
    if row.get("basis") and row["basis"] not in BASES:
        errs.append(f"{where}: unknown basis {row['basis']!r}")
    per = row.get("period", "")
    if per and not re.fullmatch(r"annual|one-time|term:\d+|pv:\d{4}-\d{4}", per):
        errs.append(f"{where}: period must be annual, one-time, term:<years> or pv:<start>-<end>")
    try:
        lo, hi = _num(row.get("low", "")), _num(row.get("high", ""))
    except ValueError:
        errs.append(f"{where}: low/high must be numbers")
        lo = hi = None
    if (lo is None) != (hi is None):
        errs.append(f"{where}: give both low and high, or neither (not quantified)")
    if lo is not None and hi is not None and lo > hi:
        errs.append(f"{where}: low {lo} is above high {hi}")
    if row.get("unit", "").startswith("USD") and lo is not None and not row.get("dollar_year"):
        errs.append(f"{where}: a USD figure needs dollar_year")
    dr = row.get("discount_rate", "")
    if dr:
        try:
            if not 0 < float(dr) < 1:
                raise ValueError
        except ValueError:
            errs.append(f"{where}: discount_rate is a fraction such as 0.03, not {dr!r}")
    if row.get("date") and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", row["date"]):
        errs.append(f"{where}: date must be YYYY-MM-DD")
    return errs


def read(path):
    with open(path, newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        if r.fieldnames != COLUMNS:
            raise SystemExit(f"{path}: header must be exactly:\n{','.join(COLUMNS)}")
        return list(r)


def write(path, rows):
    tmp = path + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, path)


def check_all(rows):
    errs, seen = [], set()
    for i, row in enumerate(rows, 1):
        errs += validate(row, i)
        if row.get("id"):
            if row["id"] in seen:
                errs.append(f"row {i}: duplicate id {row['id']}")
            seen.add(row["id"])
    return errs


def next_id(rows):
    nums = [int(m.group(1)) for r in rows if (m := re.fullmatch(r"L(\d+)", r.get("id", "")))]
    return (max(nums) if nums else 0) + 1


def cmd_init(a):
    if os.path.exists(a.ledger):
        raise SystemExit(f"{a.ledger} exists; not overwriting")
    write(a.ledger, [])
    print(f"wrote header to {a.ledger}")


def cmd_add(a):
    rows = read(a.ledger)
    new = read(a.rows)
    n = next_id(rows)
    ids = {r["id"] for r in rows}
    for r in new:
        if not r["id"]:
            r["id"] = f"L{n:03d}"
            n += 1
        elif r["id"] in ids:
            raise SystemExit(f"id {r['id']} already in {a.ledger}")
        ids.add(r["id"])
    errs = check_all(rows + new)
    if errs:
        print("\n".join(errs), file=sys.stderr)
        raise SystemExit(f"{len(errs)} error(s); nothing appended")
    write(a.ledger, rows + new)
    print(f"appended {len(new)} row(s) to {a.ledger}: {', '.join(r['id'] for r in new)}")


def cmd_check(a):
    errs = check_all(read(a.ledger))
    if errs:
        print("\n".join(errs))
        sys.exit(1)
    print("ok")


def fmt(v):
    if v is None:
        return ""
    if abs(v) >= 100:
        return f"{v:,.0f}"
    return f"{v:,.3g}"


def rng(r):
    lo, hi = _num(r["low"]), _num(r["high"])
    if lo is None:
        return "not quantified"
    return fmt(lo) if lo == hi else f"{fmt(lo)}–{fmt(hi)}"


def group_label(k):
    side, category, party, unit, dy, dr, per, basis = k
    bits = [category, party, unit]
    if dy:
        bits.append(f"{dy} dollars")
    if dr:
        bits.append(f"{float(dr):.0%} discount")
    bits += [per, basis]
    return ", ".join(bits)


def render(rows):
    out = ["# IT cost-benefit ledger", "",
           "Rows are totaled only inside a group that shares side, category, party, unit, dollar "
           "year, discount rate, period and basis. Costs are never netted against benefits. Each range is "
           "low–high as the source gives it; no midpoint is implied.", ""]
    for side, title in (("cost", "Costs"), ("benefit", "Benefits")):
        mine = [r for r in rows if r["side"] == side]
        quant = [r for r in mine if r["low"] != ""]
        groups = {}
        for r in quant:
            groups.setdefault(tuple(r[c] for c in GROUP_KEY), []).append(r)
        out += [f"## {title}", ""]
        if not mine:
            out += ["None recorded.", ""]
        for k, rs in groups.items():
            out += [f"### {group_label(k)}", "",
                    "| id | item | borne by / accrues to | range | source | limit |",
                    "|---|---|---|---|---|---|"]
            for r in rs:
                out.append(f"| {r['id']} | {r['item']} | {r['party']} | {rng(r)} | "
                           f"{r['source']} ({r['pin']}) | {r['limit']} |")
            if len(rs) > 1:
                lo = sum(_num(r["low"]) for r in rs)
                hi = sum(_num(r["high"]) for r in rs)
                out.append(f"| | **group total** | | **{fmt(lo)}–{fmt(hi)}** | | only if "
                           "these rows are distinct effects, not alternatives |")
            out.append("")
        blank = [r for r in mine if r["low"] == ""]
        if blank:
            out += [f"### {title} with no number", "",
                    "| id | item | borne by / accrues to | source | limit |", "|---|---|---|---|---|"]
            out += [f"| {r['id']} | {r['item']} | {r['party']} | {r['source']} ({r['pin']}) | "
                    f"{r['limit']} |" for r in blank]
            out.append("")
    pairs = {}
    for r in rows:
        if r["basis"] in ("applicant-claim", "reported-actual"):
            pairs.setdefault((r["category"], r["unit"]), {}).setdefault(r["basis"], []).append(r)
    both = {k: v for k, v in pairs.items() if len(v) == 2}
    if both:
        out += ["## Claimed against reported", "",
                "| category | unit | claimed | reported |", "|---|---|---|---|"]
        for (cat, unit), v in both.items():
            c = "; ".join(f"{rng(r)} ({r['id']})" for r in v["applicant-claim"])
            a = "; ".join(f"{rng(r)} ({r['id']})" for r in v["reported-actual"])
            out.append(f"| {cat} | {unit} | {c} | {a} |")
        out.append("")
    return "\n".join(out)


def cmd_render(a):
    rows = read(a.ledger)
    errs = check_all(rows)
    if errs:
        print("\n".join(errs), file=sys.stderr)
        raise SystemExit("ledger has errors; run check")
    text = render(rows)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(text + "\n")
        print(f"wrote {a.out}")
    else:
        print(text)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in (("init", cmd_init), ("add", cmd_add), ("check", cmd_check), ("render", cmd_render)):
        p = sub.add_parser(name)
        p.add_argument("ledger")
        p.set_defaults(fn=fn)
        if name == "add":
            p.add_argument("--rows", required=True, help="CSV with the ledger header")
        if name == "render":
            p.add_argument("--out")
    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
