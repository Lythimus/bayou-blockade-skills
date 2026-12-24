#!/usr/bin/env python3
"""Link a project LLC to whoever stands behind it, and grade how well the record shows it.

For bayou:shell-llc-unmask (also used by bayou:front-group-trace). Works on a CSV of observations
the user and other skills collected; no network. Stdlib only.
Commands:
  links    <observations.csv> [--min-entities 2]      shared people, addresses, agents across entities
  grade    <observations.csv> --target NAME --owner NAME
  timeline <events.csv> [--announce YYYY-MM-DD]

observations.csv columns: entity, kind, value, layer, source, date
  kind:  registered_agent | organizer | officer | manager | member | address | attorney | notary |
         signer | email | phone | domain | parent | claim | ... (any word; these are the ones scored)
  layer: owner (the owner's own filing or statement) | state (an agency's own record: SOS, LDEQ,
         LPSC, assessor, Clerk) | registry (GLEIF, SEC) | filing (someone else's testimony or
         application in an agency docket) | mirror (OpenCorporates and the like) | press | lead
  A `claim` row says "entity is controlled by <value>"; its layer says who is saying it.
events.csv columns: date, entity, event, source
"""
import argparse
import csv
import re
import sys
from collections import defaultdict
from datetime import date

sys.dont_write_bytecode = True  # the plugin folder may be a read-only snapshot

# Commercial registered agents and their addresses serve hundreds of thousands of companies.
# Sharing one says nothing about who owns either company.
MASS_AGENTS = [
    "ct corporation", "c t corporation", "corporation service company", "csc lawyers incorporating",
    "csc global", "national registered agents", "registered agent solutions", "cogency global",
    "incorp services", "northwest registered agent", "united agent group", "capitol services",
    "the corporation trust company", "corporation trust center", "legalinc", "harbor compliance",
    "registered agents inc", "a registered agent inc", "business filings incorporated", "vcorp services",
    "wolters kluwer", "zenbusiness", "legalzoom", "republic registered agent", "sundoc filings",
]
MASS_ADDRESSES = [
    "1209 orange st", "251 little falls dr", "3500 s dupont hwy", "8 the green", "2711 centerville rd",
    "3867 plaza tower dr", "501 louisiana ave", "1013 centre rd", "16192 coastal hwy",
]
LINKING_KINDS = {"registered_agent", "organizer", "officer", "manager", "member", "address", "attorney",
                 "notary", "signer", "email", "phone", "domain", "parent", "incorporator", "mailing_address"}
PERSON_KINDS = {"organizer", "officer", "manager", "member", "attorney", "notary", "signer", "incorporator"}
STRONG_LAYERS = {"owner", "state", "registry"}
SUFFIX = re.compile(r"\b(llc|inc|incorporated|corp|corporation|co|company|ltd|lp|llp|plc|lllp)\b", re.I)


def name_norm(v):
    """Company or person name: case, dots, punctuation and legal suffixes folded away."""
    v = (v or "").lower().replace(".", "")
    v = re.sub(r"[,#'\"&()/]", " ", v)
    v = SUFFIX.sub(" ", v)
    return " ".join(v.split())


def norm(kind, v):
    raw = (v or "").strip().lower()
    if kind == "phone":
        return re.sub(r"\D", "", raw)[-10:]
    if kind in ("domain", "email"):
        raw = raw.split("@")[-1] if kind == "email" else raw
        return re.sub(r"^(https?://)?(www\.)?", "", raw).split("/")[0].strip()
    if kind in ("parent", "claim") or kind in PERSON_KINDS:
        return name_norm(raw)
    v = re.sub(r"[.,#'\"]", " ", raw)
    if kind == "registered_agent":
        v = re.sub(r"\b(\w) (?=\w\b)", r"\1", v)  # "C T Corporation" and "CT Corporation" match
    if kind in ("address", "mailing_address"):
        v = re.sub(r"\b(suite|ste|unit|floor|fl|room|rm)\s*\w+", " ", v)
        for a, b in (("street", "st"), ("avenue", "ave"), ("drive", "dr"), ("road", "rd"),
                     ("boulevard", "blvd"), ("highway", "hwy"), ("parkway", "pkwy")):
            v = re.sub(rf"\b{a}\b", b, v)
    return " ".join(v.split())


def is_generic(kind, value_norm):
    """value_norm is norm(kind, value). Commercial agents and their addresses, and free mail domains."""
    if kind == "registered_agent":
        return any(m in value_norm for m in MASS_AGENTS)
    if kind in ("address", "mailing_address"):
        return any(m in value_norm for m in MASS_ADDRESSES)
    if kind == "email":
        return value_norm in ("gmail.com", "yahoo.com", "outlook.com", "hotmail.com", "icloud.com", "aol.com", "proton.me")
    return False


def read_obs(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        missing = [k for k in ("entity", "kind", "value") if not (r.get(k) or "").strip()]
        if missing:
            raise ValueError(f"{path}: a row is missing {', '.join(missing)}: {r}")
        r["kind"] = r["kind"].strip().lower()
        r["layer"] = (r.get("layer") or "lead").strip().lower()
        r["norm"] = norm(r["kind"], r["value"])
        r["generic"] = is_generic(r["kind"], r["norm"])
    return rows


def shared_values(rows):
    """{(kind, norm): {entity: [rows]}} for linking kinds seen on two or more entities."""
    by = defaultdict(lambda: defaultdict(list))
    for r in rows:
        if r["kind"] in LINKING_KINDS and r["norm"]:
            k = "person" if r["kind"] in PERSON_KINDS else r["kind"]
            by[(k, r["norm"])][r["entity"].strip()].append(r)
    return {k: v for k, v in by.items() if len(v) >= 2}


def clusters(rows):
    shared = shared_values(rows)
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for (kind, val), ents in shared.items():
        if any(r["generic"] for rs in ents.values() for r in rs):
            continue
        es = sorted(ents)
        for e in es[1:]:
            parent[find(e)] = find(es[0])
    groups = defaultdict(set)
    for e in parent:
        groups[find(e)].add(e)
    return [sorted(g) for g in groups.values() if len(g) > 1], shared


def cmd_links(a):
    rows = read_obs(a.file)
    groups, shared = clusters(rows)
    print("# Shared people, addresses and agents across entities")
    print("A shared value is a lead to read, not proof of common control. Commercial registered agents "
          "and their addresses are listed but never link entities.\n")
    print("| Kind | Value | Entities | Layers | Sources |")
    print("|---|---|---|---|---|")
    for (kind, val), ents in sorted(shared.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        if len(ents) < a.min_entities:
            continue
        rs = [r for v in ents.values() for r in v]
        shown = rs[0]["value"].strip() + (" (commercial agent: no signal)" if any(r["generic"] for r in rs) else "")
        layers = ", ".join(sorted({r["layer"] for r in rs}))
        srcs = "; ".join(sorted({(r.get("source") or "").strip() for r in rs if (r.get("source") or "").strip()}))[:200]
        print(f"| {kind} | {shown} | {', '.join(sorted(ents))} | {layers} | {srcs} |")
    print("\n## Groups linked by at least one non-generic shared value\n")
    if not groups:
        print("None.")
    for i, g in enumerate(groups, 1):
        print(f"{i}. " + "; ".join(g))
    return 0


# ---------- grading an attribution ----------

GRADES = ["none", "suggestive", "reported", "strong", "confirmed"]


def grade(rows, target, owner):
    t, o = name_norm(target), name_norm(owner)
    reasons, level = [], "none"

    def bump(new, why):
        nonlocal level
        reasons.append(f"{new}: {why}")
        if GRADES.index(new) > GRADES.index(level):
            level = new

    def names(e):
        return name_norm(e)

    for r in rows:
        ent, val = names(r["entity"]), r["norm"]
        if r["kind"] in ("claim", "parent") and ((ent == t and o in val) or (o in ent and t in val)):
            where = f"{r['layer']} — {r.get('source', '').strip()} {r.get('date', '').strip()}".strip()
            if r["layer"] in STRONG_LAYERS:
                bump("confirmed", f"{r['kind']} '{r['value'].strip()}' on {where}")
            elif r["layer"] in ("press", "filing"):
                bump("reported", f"{'press report' if r['layer'] == 'press' else 'third-party filing'}: {where}")
            else:
                bump("suggestive", f"{r['layer']} only: {where}")
    # independent non-generic ties between the target and the owner (or the owner's known entities)
    owner_side = {names(r["entity"]) for r in rows if o in names(r["entity"])}
    shared = shared_values(rows)
    ties = []
    for (kind, val), ents in shared.items():
        en = {names(e) for e in ents}
        if t in en and en & owner_side:
            rs = [r for v in ents.values() for r in v]
            if any(r["generic"] for r in rs):
                reasons.append(f"ignored: shared commercial {kind} '{rs[0]['value'].strip()}'")
                continue
            ties.append((kind, rs[0]["value"].strip(), {r["layer"] for r in rs}))
    record_ties = [x for x in ties if x[2] <= STRONG_LAYERS | {"mirror"} and x[2] & STRONG_LAYERS]
    kinds = {k for k, _, _ in record_ties}
    if len(kinds) >= 2:
        bump("strong", "independent ties in agency or registry records: " +
             "; ".join(f"{k} '{v}'" for k, v, _ in record_ties))
    elif ties:
        bump("suggestive", "one kind of tie: " + "; ".join(f"{k} '{v}' ({', '.join(sorted(l))})" for k, v, l in ties))
    return level, reasons


WHAT_YOU_MAY_SAY = {
    "confirmed": "State it as fact, with the record: \"<LLC> is <owner>'s company, per <record>.\"",
    "strong": "State the ties, not the conclusion: \"<LLC> shares its manager and office with <owner>'s "
              "subsidiary, per the Secretary of State.\" Ask the owner or the public body to confirm.",
    "reported": "Attribute it: \"<outlet or witness> said on <date>, in <record>, that <LLC> is <owner>'s.\" "
                "Never as your own finding.",
    "suggestive": "Don't say it in public. Keep digging; put the question on OPEN.md.",
    "none": "Nothing links them. Don't say it.",
}


def cmd_grade(a):
    rows = read_obs(a.file)
    level, reasons = grade(rows, a.target, a.owner)
    print(f"# Who stands behind {a.target}? Tested: {a.owner}\n")
    print(f"**Grade: {level}**\n")
    for r in reasons:
        print(f"- {r}")
    print(f"\nWhat the campaign may say: {WHAT_YOU_MAY_SAY[level]}")
    return 0


# ---------- timeline ----------

def parse_date(s):
    s = s.strip()
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%Y-%m", "%Y"):
        try:
            from datetime import datetime
            d = datetime.strptime(s, fmt).date()
            return d
        except ValueError:
            pass
    raise ValueError(f"unrecognized date: {s!r}")


def cmd_timeline(a):
    with open(a.file, newline="", encoding="utf-8-sig") as f:
        ev = [r for r in csv.DictReader(f) if (r.get("date") or "").strip()]
    for r in ev:
        r["d"] = parse_date(r["date"])
    ev.sort(key=lambda r: r["d"])
    ann = parse_date(a.announce) if a.announce else None
    print("# Timeline\n")
    print("| Date | Entity | Event | Days before announcement | Source |")
    print("|---|---|---|---|---|")
    for r in ev:
        before = (ann - r["d"]).days if ann else None
        b = f"{before:,}" if before is not None and before > 0 else ("after" if before is not None and before < 0 else "")
        print(f"| {r['d']} | {r['entity']} | {r['event']} | {b} | {r.get('source', '')} |")
    if ann and ev and ev[0]["d"] < ann:
        print(f"\nThe first recorded act came {(ann - ev[0]['d']).days:,} days before the public announcement ({ann}).")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    l = sub.add_parser("links", help="values shared by two or more entities")
    l.add_argument("file")
    l.add_argument("--min-entities", type=int, default=2)
    g = sub.add_parser("grade", help="how well the record ties the target to an owner")
    g.add_argument("file")
    g.add_argument("--target", required=True)
    g.add_argument("--owner", required=True)
    t = sub.add_parser("timeline", help="dated acts in order, against the announcement")
    t.add_argument("file")
    t.add_argument("--announce", help="date the project or owner was made public, YYYY-MM-DD")
    a = ap.parse_args(argv)
    try:
        return {"links": cmd_links, "grade": cmd_grade, "timeline": cmd_timeline}[a.cmd](a)
    except (ValueError, OSError, KeyError) as err:
        print(err, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
