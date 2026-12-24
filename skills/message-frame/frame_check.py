#!/usr/bin/env python3
"""Word swaps, swap-table lint and two-version test readout for bayou:message-frame.

Stdlib only. Commands:
  check <draft> [--swaps CSV ...] [--audience NAME] [--no-private] [--private-file PATH]
  abtest --a YES/N --b YES/N [--label-a TEXT] [--label-b TEXT]
  lint [CSV ...]                 (default: the shipped swaps.csv, plus the private file if present)
"""
import argparse
import csv
import math
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # the plugin folder may be a read-only snapshot
HERE = Path(__file__).resolve().parent
SHIPPED = HERE / "swaps.csv"
FRAMES = HERE / "frames.md"
PRIVATE = Path.home() / ".claude" / "bayou-message-swaps.csv"

COLUMNS = ["id", "avoid", "prefer", "audience", "use_when", "tier", "evidence", "checked", "note"]
TIERS = ("published", "lead", "private", "field")
MIN_N = 100       # people per version below which a test is too small to read
MIN_YES = 10      # responses per version below which a test is too small to read


# ---------- swap tables ----------

def read_table(path):
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = []
        for r in reader:
            rows.append({c: (r.get(c) or "").strip() for c in COLUMNS} | {"_file": str(path)})
        return reader.fieldnames or [], rows


def pattern(avoid):
    alts = [re.escape(a.strip()) for a in avoid.split("|") if a.strip()]
    if not alts:
        return None
    return re.compile(r"(?<![\w-])(" + "|".join(alts) + r")(?![\w-])", re.IGNORECASE)


def evidence_ids():
    if not FRAMES.is_file():
        return set()
    return set(re.findall(r"\*\*(E-\d+)\.", FRAMES.read_text(encoding="utf-8")))


def problems(header, rows, shipped=False, known_ids=None):
    """Return (errors, warnings) for one table."""
    errs, warns = [], []
    missing = [c for c in COLUMNS if c not in header]
    if missing:
        errs.append(f"missing columns: {', '.join(missing)}")
        return errs, warns
    seen = set()
    for r in rows:
        rid = r["id"] or "(no id)"
        if not r["id"]:
            errs.append("a row has no id")
        elif r["id"] in seen:
            errs.append(f"{rid}: duplicate id")
        seen.add(r["id"])
        if not r["avoid"] or pattern(r["avoid"]) is None:
            errs.append(f"{rid}: empty avoid")
        if not r["prefer"]:
            errs.append(f"{rid}: empty prefer")
        if r["tier"] not in TIERS:
            errs.append(f"{rid}: tier '{r['tier']}' not one of {', '.join(TIERS)}")
        if not r["evidence"]:
            errs.append(f"{rid}: no evidence; every swap says where its support comes from")
        if shipped and r["tier"] == "private":
            errs.append(f"{rid}: private findings never go in the shipped table")
        if shipped and r["tier"] == "field":
            warns.append(f"{rid}: field results belong in a project --swaps file, not the shipped table")
        if r["tier"] in ("published", "lead") and known_ids is not None:
            for eid in re.findall(r"E-\d+", r["evidence"]):
                if eid not in known_ids:
                    errs.append(f"{rid}: evidence {eid} is not in frames.md")
        if r["tier"] == "lead":
            warns.append(f"{rid}: lead only; read the source before quoting its numbers")
    return errs, warns


def load_tables(extra, use_private=True, private_file=None):
    paths = [SHIPPED]
    priv = Path(private_file) if private_file else PRIVATE
    if use_private and priv.is_file():
        paths.append(priv)
    paths += [Path(p) for p in extra]
    rows = []
    for p in paths:
        _, r = read_table(p)
        rows += r
    return paths, rows


def audience_ok(row, audience):
    if not audience:
        return True
    names = [a.strip().lower() for a in re.split(r"[;,]", row["audience"]) if a.strip()]
    return "all" in names or audience.lower() in names


# ---------- check ----------

def scan(text, rows, audience=None):
    """Yield (line_no, matched_text, row) for every swap match outside fenced code."""
    hits = []
    fenced = False
    compiled = [(r, pattern(r["avoid"])) for r in rows if audience_ok(r, audience)]
    for n, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("```"):
            fenced = not fenced
            continue
        if fenced:
            continue
        for r, pat in compiled:
            if pat is None:
                continue
            for m in pat.finditer(line):
                hits.append((n, m.group(0), r))
    return hits


def cmd_check(a):
    draft = Path(a.draft)
    if not draft.is_file():
        print(f"no such file: {draft}", file=sys.stderr)
        return 2
    paths, rows = load_tables(a.swaps, not a.no_private, a.private_file)
    hits = scan(draft.read_text(encoding="utf-8"), rows, a.audience)
    print(f"# Word swaps for {draft.name}")
    print(f"Tables: {', '.join(p.name if p != PRIVATE else '~/.claude/' + p.name for p in paths)}")
    if a.audience:
        print(f"Audience: {a.audience}")
    print()
    if not hits:
        print("No swaps suggested.")
        return 0
    private_hit = False
    for n, found, r in hits:
        print(f"- line {n}: \"{found}\" → {r['prefer']}  [{r['id']}, {r['tier']}, for {r['audience'] or 'all'}]")
        if r["use_when"]:
            print(f"    only when: {r['use_when']}")
        if r["tier"] == "private":
            private_hit = True
    print()
    print("Apply a swap only where the claim ledger supports the stronger wording.")
    if private_hit:
        print("Private-tier swaps steer wording only: never name or cite the unpublished survey.")
    return 0


# ---------- abtest ----------

def parse_count(s):
    m = re.fullmatch(r"\s*(\d+)\s*/\s*(\d+)\s*", s or "")
    if not m:
        raise ValueError(f"expected YES/N such as 34/500, got '{s}'")
    yes, n = int(m.group(1)), int(m.group(2))
    if n <= 0 or yes > n:
        raise ValueError(f"'{s}': need 0 <= yes <= n and n > 0")
    return yes, n


def compare(a, b):
    """Two-proportion comparison. Returns a dict with rates, difference (b - a), 95% CI, p, verdict."""
    (ya, na), (yb, nb) = a, b
    pa, pb = ya / na, yb / nb
    diff = pb - pa
    se = math.sqrt(pa * (1 - pa) / na + pb * (1 - pb) / nb)
    lo, hi = diff - 1.96 * se, diff + 1.96 * se
    pool = (ya + yb) / (na + nb)
    se0 = math.sqrt(pool * (1 - pool) * (1 / na + 1 / nb))
    p = math.erfc(abs(diff / se0) / math.sqrt(2)) if se0 > 0 else 1.0
    if min(na, nb) < MIN_N or min(ya, yb) < MIN_YES:
        verdict = "too small to read"
    elif lo > 0 or hi < 0:
        verdict = "real difference"
    else:
        verdict = "can't tell"
    return {"pa": pa, "pb": pb, "diff": diff, "lo": lo, "hi": hi, "p": p, "verdict": verdict}


def cmd_abtest(a):
    try:
        ca, cb = parse_count(a.a), parse_count(a.b)
    except ValueError as e:
        print(e, file=sys.stderr)
        return 2
    r = compare(ca, cb)
    la, lb = a.label_a or "A", a.label_b or "B"
    print(f"{la}: {ca[0]}/{ca[1]} = {r['pa']:.1%}")
    print(f"{lb}: {cb[0]}/{cb[1]} = {r['pb']:.1%}")
    print(f"Difference ({lb} minus {la}): {r['diff']:+.1%}, 95% interval {r['lo']:+.1%} to {r['hi']:+.1%}, p = {r['p']:.3f}")
    print(f"Verdict: {r['verdict']}")
    if r["verdict"] == "too small to read":
        print(f"Need at least {MIN_N} people and {MIN_YES} responses in each version.")
    elif r["verdict"] == "can't tell":
        print("The interval includes zero. Don't call either version the winner.")
    else:
        better = lb if r["diff"] > 0 else la
        print(f"{better} did better in this test. One test among one audience; record it in messaging/TESTS.md.")
    return 0


# ---------- lint ----------

def cmd_lint(a):
    targets = [Path(p) for p in a.files] if a.files else [SHIPPED] + ([PRIVATE] if PRIVATE.is_file() else [])
    known = evidence_ids()
    bad = False
    for t in targets:
        header, rows = read_table(t)
        errs, warns = problems(header, rows, shipped=(t.resolve() == SHIPPED.resolve()), known_ids=known)
        print(f"{t}: {len(rows)} rows, {len(errs)} errors, {len(warns)} warnings")
        for e in errs:
            print(f"  ERROR {e}")
        for w in warns:
            print(f"  warn  {w}")
        bad = bad or bool(errs)
    return 1 if bad else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="suggest word swaps in a draft")
    c.add_argument("draft")
    c.add_argument("--swaps", action="append", default=[], help="extra swap table (CSV)")
    c.add_argument("--audience")
    c.add_argument("--no-private", action="store_true", help="skip ~/.claude/bayou-message-swaps.csv")
    c.add_argument("--private-file", help=argparse.SUPPRESS)
    t = sub.add_parser("abtest", help="read out a two-version test")
    t.add_argument("--a", required=True)
    t.add_argument("--b", required=True)
    t.add_argument("--label-a")
    t.add_argument("--label-b")
    lnt = sub.add_parser("lint", help="validate swap tables")
    lnt.add_argument("files", nargs="*")
    a = ap.parse_args(argv)
    return {"check": cmd_check, "abtest": cmd_abtest, "lint": cmd_lint}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
