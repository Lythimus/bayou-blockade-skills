#!/usr/bin/env python3
"""Who is behind a "citizens" group, an ad run or a wave of letters: bayou:front-group-trace.

Reads files the user saved (no network). Stdlib only. Shared people and addresses across groups
are found with ../shell-llc-unmask/unmask.py links.
Commands:
  npe      <organization.json ...>        IRS filings from a ProPublica Nonprofit Explorer API record
  search   <search.json>                  rows of a Nonprofit Explorer search
  rdap     <domain.json ...> [--anchor YYYY-MM-DD]   domain registration from an RDAP record
  copies   <text ...> [--n 8] [--min 2]   shared word runs across letters, op-eds or comments
  signals  <signals.csv>                  weigh the signs, with what each does and doesn't show
"""
import argparse
import csv
import json
import re
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

sys.dont_write_bytecode = True  # the plugin folder may be a read-only snapshot

FORMS = {0: "990", 1: "990-EZ", 2: "990-PF", 3: "990-N"}
SUBSECTIONS = {3: "501(c)(3) charity", 4: "501(c)(4) social welfare", 5: "501(c)(5) labor or agricultural",
               6: "501(c)(6) business league", 7: "501(c)(7) social club", 19: "501(c)(19) veterans",
               92: "4947(a)(1) trust"}


def parse_day(s):
    """A date from '2025-03-04', '2025-03-04T12:00:00Z' or a tax period like 202212 (first of month)."""
    s = str(s or "").strip()
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    m = re.fullmatch(r"(\d{4})(\d{2})", s)
    if m:
        return date(int(m.group(1)), int(m.group(2)), 1)
    return None


def money(v):
    return f"${v:,.0f}" if isinstance(v, (int, float)) else "–"


# ---------- ProPublica Nonprofit Explorer ----------

def org_summary(d):
    o = d.get("organization") or {}
    filings = sorted(d.get("filings_with_data") or [], key=lambda f: f.get("tax_prd") or 0)
    bare = sorted(d.get("filings_without_data") or [], key=lambda f: f.get("tax_prd") or 0)
    sub = o.get("subsection_code", o.get("subseccd"))
    try:
        sub = int(sub)
    except (TypeError, ValueError):
        pass
    flags = []
    ruling = parse_day(o.get("ruling_date"))
    if not filings and not bare:
        flags.append("no returns on file: new, tiny (990-N postcard only), a church, or not yet filed")
    revs = [(f.get("tax_prd_yr"), f.get("totrevenue")) for f in filings if isinstance(f.get("totrevenue"), (int, float))]
    for (y0, r0), (y1, r1) in zip(revs, revs[1:]):
        if r0 is not None and r1 and r1 >= max(5 * (r0 or 0), 100000):
            flags.append(f"revenue jumped from {money(r0)} ({y0}) to {money(r1)} ({y1}): find who paid")
    return {
        "ein": o.get("ein"), "name": o.get("name"), "city": o.get("city"), "state": o.get("state"),
        "address": o.get("address"), "zip": o.get("zipcode"),
        "subsection": SUBSECTIONS.get(sub, f"501(c)({sub})" if sub not in (None, "") else "unknown"),
        "ruling": ruling, "ntee": o.get("ntee_code"), "filings": filings, "bare": bare, "flags": flags,
        "careof": o.get("careofname"),
    }


def cmd_npe(a):
    for p in a.files:
        s = org_summary(json.loads(Path(p).read_text(encoding="utf-8")))
        print(f"# {s['name']} (EIN {s['ein']})")
        print(f"{s['subsection']} · {s['address'] or ''}, {s['city'] or ''} {s['state'] or ''} {s['zip'] or ''} · "
              f"IRS ruling {s['ruling'] or 'unknown'} · NTEE {s['ntee'] or 'none'}"
              + (f" · in care of {s['careof']}" if s['careof'] else ""))
        print("Source: IRS records as republished by ProPublica Nonprofit Explorer (measured).\n")
        print("| Tax year | Form | Revenue | Expenses | Assets at end | Officer pay share of expenses | Return |")
        print("|---|---|---|---|---|---|---|")
        rows = [(f.get("tax_prd") or 0, f, True) for f in s["filings"]] + [(f.get("tax_prd") or 0, f, False) for f in s["bare"]]
        for _, f, extracted in sorted(rows, key=lambda r: r[0]):
            form = FORMS.get(f.get("formtype"), f.get("formtype"))
            if not extracted:
                print(f"| {f.get('tax_prd_yr')} | {form} | (not extracted: read the return) | | | | {f.get('pdf_url') or ''} |")
                continue
            pct = f.get("pct_compnsatncurrofcr")
            print(f"| {f.get('tax_prd_yr')} | {form} | {money(f.get('totrevenue'))} | "
                  f"{money(f.get('totfuncexpns'))} | {money(f.get('totassetsend'))} | "
                  f"{f'{pct:.0%}' if isinstance(pct, (int, float)) else '–'} | {f.get('pdf_url') or '(no PDF linked)'} |")
        for fl in s["flags"]:
            print(f"\n- Flag: {fl}")
        print("\nDonor names on Schedule B are not public for most filers, and most groups other than "
              "501(c)(3)s no longer report them to the IRS. Grants *paid* appear on Schedule I of the payer's "
              "return: search the likely funders' returns for this EIN.\n")
    return 0


def cmd_search(a):
    d = json.loads(Path(a.file).read_text(encoding="utf-8"))
    orgs = d.get("organizations") or []
    pages = d.get("num_pages")
    print(f"# Nonprofit Explorer search: {d.get('total_results', len(orgs))} results, page {d.get('cur_page', 0) + 1}"
          + (f" of {pages}" if pages else "") + " (pages are numbered from 0 in the API's page= parameter)\n")
    print("| EIN | Name | City | State | Subsection | NTEE |")
    print("|---|---|---|---|---|---|")
    for o in orgs:
        sub = o.get("subseccd", o.get("subsection_code"))
        print(f"| {o.get('ein')} | {o.get('name')} | {o.get('city') or ''} | {o.get('state') or ''} | "
              f"{SUBSECTIONS.get(sub, sub)} | {o.get('ntee_code') or ''} |")
    return 0


# ---------- RDAP domain registration ----------

def rdap_summary(d):
    ev = {e.get("eventAction"): parse_day(e.get("eventDate")) for e in d.get("events") or []}
    registrar = ""
    for ent in d.get("entities") or []:
        if "registrar" in (ent.get("roles") or []):
            for item in (ent.get("vcardArray") or [None, []])[1]:
                if item and item[0] == "fn":
                    registrar = item[3]
    registrant = "redacted or not given"
    for ent in d.get("entities") or []:
        if "registrant" in (ent.get("roles") or []):
            for item in (ent.get("vcardArray") or [None, []])[1]:
                if item and item[0] in ("fn", "org") and item[3] and "redact" not in str(item[3]).lower():
                    registrant = item[3]
    return {"domain": (d.get("ldhName") or "").lower(), "registered": ev.get("registration"),
            "changed": ev.get("last changed"), "expires": ev.get("expiration"),
            "registrar": registrar, "registrant": registrant}


def cmd_rdap(a):
    anchor = parse_day(a.anchor) if a.anchor else None
    print("| Domain | Registered | Days from anchor | Last changed | Expires | Registrar | Registrant |")
    print("|---|---|---|---|---|---|---|")
    for p in a.files:
        s = rdap_summary(json.loads(Path(p).read_text(encoding="utf-8")))
        rel = ""
        if anchor and s["registered"]:
            days = (s["registered"] - anchor).days
            rel = f"{abs(days)} {'after' if days >= 0 else 'before'}"
        print(f"| {s['domain']} | {s['registered'] or '–'} | {rel} | {s['changed'] or '–'} | {s['expires'] or '–'} | "
              f"{s['registrar']} | {s['registrant']} |")
    return 0


# ---------- copied text across letters and op-eds ----------

def words(text):
    return re.findall(r"[a-z0-9']+", text.lower().replace("’", "'"))


def shared_passages(texts, n=8, min_docs=2):
    """[(docs, passage)] for every run of n or more identical words shared by min_docs or more documents.

    Pairs are matched with difflib; the same passage found in several pairs is merged."""
    from difflib import SequenceMatcher
    names = sorted(texts)
    ws = {k: words(texts[k]) for k in names}
    found = defaultdict(set)
    for i, x in enumerate(names):
        for y in names[i + 1:]:
            sm = SequenceMatcher(None, ws[x], ws[y], autojunk=False)
            for b in sm.get_matching_blocks():
                if b.size >= n:
                    found[" ".join(ws[x][b.a:b.a + b.size])].update((x, y))
    # a shorter passage inside a longer one with the same documents adds nothing
    out = []
    for p, docs in found.items():
        if len(docs) < min_docs:
            continue
        if any(p != q and p in q and docs <= found[q] for q in found):
            continue
        out.append((sorted(docs), p))
    return sorted(out, key=lambda x: (-len(x[0]), -len(x[1].split())))


def cmd_copies(a):
    texts = {Path(p).name: Path(p).read_text(encoding="utf-8", errors="replace") for p in a.files}
    passages = shared_passages(texts, a.n, a.min)
    print(f"# Passages of {a.n}+ identical words in {a.min}+ documents\n")
    print("Shared stock phrases and quotations also match: read each passage before calling it a template.\n")
    if not passages:
        print("None found.")
    for docs, text in passages[:a.top]:
        print(f"- **{len(docs)} documents** ({', '.join(docs)}): \"{text}\"")
    return 0


# ---------- weighing the signs ----------

SIGNALS = {
    "funded_by_applicant": ("documented", "A record shows the applicant, its trade group or its PR firm paid the group: a Schedule I grant, a lobbying report, a contract, an ad disclaimer naming the payer."),
    "run_by_applicant": ("documented", "An officer, director or registered agent of the group is the applicant's employee, contractor or PR firm, per a state or IRS record."),
    "ad_paid_by": ("documented", "An ad library's 'paid for by' disclaimer names the payer. Say who paid, not who believes it."),
    "shared_officer_or_address": ("indication", "The group shares a person, address, phone or domain with the applicant or its consultants (unmask.py links). Shared commercial agents don't count."),
    "formed_near_announcement": ("indication", "Formed, ruled exempt or registered its domain within months of the project's announcement or hearing."),
    "copied_text": ("indication", "Its letters or op-eds share long identical passages with others (front.py copies)."),
    "no_local_presence": ("indication", "No local address, officers outside the parish, no meetings or members anyone can find."),
    "no_irs_record": ("context", "No IRS record or 990s. Common for new or small groups; not by itself a sign of anything."),
    "pr_firm_contact": ("indication", "Press contact or website host is a PR or political consulting firm."),
}


def cmd_signals(a):
    with open(a.file, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    by = defaultdict(list)
    for r in rows:
        sig = (r.get("signal") or "").strip()
        if sig not in SIGNALS:
            raise ValueError(f"unknown signal {sig!r}; use one of {', '.join(SIGNALS)}")
        by[(r.get("group") or "").strip()].append(r)
    for g, rs in by.items():
        kinds = {SIGNALS[r["signal"].strip()][0] for r in rs}
        n_ind = len({r["signal"].strip() for r in rs if SIGNALS[r["signal"].strip()][0] == "indication"})
        if "documented" in kinds:
            verdict = "documented: a record shows who pays for or runs it. Say exactly what the record shows."
        elif n_ind >= 2:
            verdict = "indicated: several independent signs. Publish the signs with their sources and ask the group who funds it; don't call it a front."
        else:
            verdict = "unclear: not enough to say anything in public. Keep the leads on OPEN.md."
        print(f"# {g}\n\n**{verdict}**\n")
        print("| Signal | Weight | Evidence | Source | What it does and doesn't show |")
        print("|---|---|---|---|---|")
        for r in rs:
            w, meaning = SIGNALS[r["signal"].strip()]
            print(f"| {r['signal'].strip()} | {w} | {r.get('evidence', '').strip()} | {r.get('source', '').strip()} | {meaning} |")
        print()
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("npe", help="an organization's IRS filings from Nonprofit Explorer JSON")
    n.add_argument("files", nargs="+")
    s = sub.add_parser("search", help="a Nonprofit Explorer search result")
    s.add_argument("file")
    r = sub.add_parser("rdap", help="domain registration dates from RDAP JSON")
    r.add_argument("files", nargs="+")
    r.add_argument("--anchor", help="announcement or hearing date to measure from")
    c = sub.add_parser("copies", help="identical passages across documents")
    c.add_argument("files", nargs="+")
    c.add_argument("--n", type=int, default=8, help="words in a run (default 8)")
    c.add_argument("--min", type=int, default=2, help="documents that must share it (default 2)")
    c.add_argument("--top", type=int, default=25)
    g = sub.add_parser("signals", help="weigh the signs for each group")
    g.add_argument("file")
    a = ap.parse_args(argv)
    try:
        return {"npe": cmd_npe, "search": cmd_search, "rdap": cmd_rdap, "copies": cmd_copies,
                "signals": cmd_signals}[a.cmd](a)
    except (ValueError, OSError, json.JSONDecodeError) as err:
        print(err, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
