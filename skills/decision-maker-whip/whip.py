#!/usr/bin/env python3
"""Count the votes before a council, parish board, LPSC or committee vote: bayou:decision-maker-whip.

Reads files the user saved or another skill wrote (no network). Stdlib only.
Commands:
  import-legis <vote.json> --motion NAME --with-us Yea|Nay   rows for votes.csv from la-legislature `vote --json`
  margin       <results.csv>                                 winner, margin and turnout per race
  grid         --members m.csv [--votes v.csv] [--statements s.csv] [--reach r.csv] [--needed N] [--as-of DATE]

The grid's lean is the campaign's own read of the public record, shown with its reasons. It is not a
prediction and is never published as a fact about a member.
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

SUFFIXES = {"jr", "sr", "ii", "iii", "iv"}


def key(name):
    """'Geymann, Brett F.' and 'Brett F. Geymann' -> 'geymann b'. Same key = same member."""
    n = re.sub(r"[^\w, ]", " ", str(name or "")).lower()
    if "," in n:
        last, first = n.split(",", 1)
        last_t = last.split()
        first_t = [t for t in first.split() if t not in SUFFIXES]
    else:
        toks = [t for t in n.split() if t not in SUFFIXES]
        last_t, first_t = toks[-1:], toks[:-1]
    first_t = [t for t in first_t if len(t) > 1] or first_t
    return " ".join(last_t) + (" " + first_t[0][0] if first_t else "")


def read_csv(path):
    if not path:
        return []
    with open(path, newline="", encoding="utf-8-sig") as f:
        return [{k.strip(): (v or "").strip() for k, v in r.items() if k} for r in csv.DictReader(f)]


def parse_date(s):
    m = re.match(r"(\d{4})-(\d{1,2})-(\d{1,2})", s or "")
    if m:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", s or "")
    if m:
        return date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
    return None


def pct(s):
    s = str(s or "").strip().rstrip("%").strip()
    if not s:
        return None
    v = float(s)
    return v * 100 if v <= 1 and "." in s else v


# ---------- import a la-legislature committee vote ----------

def import_legis(v, motion, with_us):
    ms = [m for m in v.get("motions") or [] if m.get("motion", "").lower() == motion.lower()]
    if not ms:
        names = ", ".join(sorted({m.get("motion", "") for m in v.get("motions") or []}))
        raise ValueError(f"no motion {motion!r} on this page; motions: {names}")
    m = ms[-1]
    other = {"yea": "nay", "nay": "yea"}[with_us.lower()]
    when = parse_date(m.get("when") or "") or parse_date(v.get("date") or "")
    item = f"{m.get('instrument')} {m.get('motion')} ({m.get('tally')})"
    rows = []
    for x in m.get("votes") or []:
        vote = (x.get("vote") or "").strip()
        side = "y" if vote.lower() == with_us.lower() else "n" if vote.lower() == other else ""
        rows.append({"member": x.get("member"), "date": when.isoformat() if when else "", "item": item,
                     "vote": vote, "with_us": side, "source": v.get("url", "")})
    return rows


def cmd_import(a):
    rows = import_legis(json.loads(Path(a.file).read_text(encoding="utf-8")), a.motion, a.with_us)
    w = csv.DictWriter(sys.stdout, fieldnames=["member", "date", "item", "vote", "with_us", "source"], lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return 0


# ---------- election margins ----------

def margins(rows):
    races = defaultdict(list)
    for r in rows:
        races[r["race"]].append((r["candidate"], int(re.sub(r"[^\d]", "", r["votes"]) or 0), r.get("source", "")))
    out = []
    for race, cands in races.items():
        cands.sort(key=lambda c: -c[1])
        total = sum(c[1] for c in cands)
        lead = cands[0]
        second = cands[1][1] if len(cands) > 1 else 0
        out.append({"race": race, "winner": lead[0], "votes": lead[1], "total": total,
                    "share": 100 * lead[1] / total if total else 0,
                    "margin": 100 * (lead[1] - second) / total if total and len(cands) > 1 else None,
                    "unopposed": len(cands) == 1, "source": lead[2]})
    return out


def cmd_margin(a):
    print("| Race | Leader | Votes | Share | Margin over second | Total votes | Source |")
    print("|---|---|---|---|---|---|---|")
    for m in margins(read_csv(a.file)):
        mg = "unopposed on this sheet" if m["unopposed"] else f"{m['margin']:.1f} points"
        print(f"| {m['race']} | {m['winner']} | {m['votes']:,} | {m['share']:.1f}% | {mg} | {m['total']:,} | {m['source']} |")
    print("\nA race that went to a runoff needs both rounds; the leader of a primary is not the winner.")
    return 0


# ---------- the whip grid ----------

LEANS = ["with us", "leans with us", "persuadable", "leans against", "against", "no record"]


def lean(votes, statements):
    """(lean, reasons) from related votes and public statements. Statements count double."""
    score, reasons = 0, []
    missed = sum(1 for v in votes if v["with_us"] not in ("y", "n"))
    votes = [v for v in votes if v["with_us"] in ("y", "n")]
    y = sum(1 for v in votes if v["with_us"] == "y")
    n = sum(1 for v in votes if v["with_us"] == "n")
    if votes:
        reasons.append(f"{y} of {y + n} related votes with us")
    score += y - n
    st = [s["stance"].lower() for s in statements]
    for s in statements:
        reasons.append(f"said ({s.get('date') or 'undated'}): {s['stance'].lower()}")
    score += 2 * st.count("with") - 2 * st.count("against")
    if missed:
        reasons.append(f"absent or not voting on {missed} related vote{'s' if missed > 1 else ''}")
    if not votes and not statements:
        return "no record", reasons[-1:] or ["no related vote or public statement found"]
    if "with" in st and not n and "against" not in st:
        return "with us", reasons
    if "against" in st and not y and "with" not in st:
        return "against", reasons
    if score > 0:
        return "leans with us", reasons
    if score < 0:
        return "leans against", reasons
    return "persuadable", reasons


def grid(members, votes, statements, reach, as_of, needed=None):
    vk, sk, rk = defaultdict(list), defaultdict(list), {}
    for v in votes:
        vk[key(v["member"])].append(v)
    for s in statements:
        if s.get("stance", "").lower() not in ("with", "against", "mixed"):
            raise ValueError(f"stance must be with, against or mixed: {s}")
        sk[key(s["member"])].append(s)
    for r in reach:
        rk[key(r["member"])] = r
    rows = []
    for m in members:
        k = key(m["member"])
        ln, why = lean(vk.get(k, []), sk.get(k, []))
        exposure = []
        mg = pct(m.get("last_margin"))
        if mg is not None and mg < 10:
            exposure.append(f"won by {mg:.1f} points")
        nxt = parse_date(m.get("next_election", ""))
        if nxt and as_of and 0 <= (nxt - as_of).days <= 548:
            exposure.append(f"on the ballot {nxt.isoformat()}")
        r = rk.get(k)
        if r and r.get("affected_voters"):
            try:
                av = int(re.sub(r"[^\d]", "", r["affected_voters"]))
                tv = int(re.sub(r"[^\d]", "", r.get("total_voters") or "0") or 0)
                exposure.append(f"{av:,} affected voters" + (f" ({100 * av / tv:.0f}% of district)" if tv else ""))
                if mg is not None and tv and av / tv * 100 > mg:
                    exposure.append("affected voters exceed last margin")
            except ValueError:
                pass
        rows.append({"member": m["member"], "district": m.get("district", ""), "lean": ln, "why": why,
                     "exposure": exposure, "next": m.get("next_election", ""), "margin": m.get("last_margin", "")})
    rows.sort(key=lambda r: (LEANS.index(r["lean"]), -len(r["exposure"])))
    seats = len(members)
    need = needed or seats // 2 + 1
    count = {l: sum(1 for r in rows if r["lean"] == l) for l in LEANS}
    return rows, need, count


def cmd_grid(a):
    as_of = parse_date(a.as_of) if a.as_of else date.today()
    rows, need, count = grid(read_csv(a.members), read_csv(a.votes), read_csv(a.statements), read_csv(a.reach), as_of, a.needed)
    firm = count["with us"] + count["leans with us"]
    print(f"# Whip count: {firm} with us or leaning, {need} needed of {len(rows)}\n")
    print("The lean is the campaign's read of the public record below. Keep it inside the campaign: "
          "never publish it as a fact about a member.\n")
    print(" · ".join(f"{l}: {count[l]}" for l in LEANS) + "\n")
    print("| Member | District | Lean | Why | Electoral exposure | Next election | Last margin |")
    print("|---|---|---|---|---|---|---|")
    for r in rows:
        print(f"| {r['member']} | {r['district']} | {r['lean']} | {'; '.join(r['why'])} | "
              f"{'; '.join(r['exposure']) or '–'} | {r['next'] or '?'} | {r['margin'] or '?'} |")
    gap = need - firm
    if gap > 0:
        targets = [r for r in rows if r["lean"] in ("persuadable", "no record", "leans against")]
        print(f"\nShort by {gap}. Work first on: " + (", ".join(r["member"] for r in targets[:gap + 2]) or "nobody left to move")
              + " (persuadable and unknown first, most exposed first).")
    else:
        print(f"\nEnough on paper. Hold them: a lean is not a vote until it's cast.")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("import-legis", help="votes.csv rows from la-legislature `vote MOI --json`")
    i.add_argument("file")
    i.add_argument("--motion", required=True, help="the motion's name as the vote page gives it")
    i.add_argument("--with-us", required=True, choices=["Yea", "Nay"], help="which vote on that motion was the campaign's side")
    m = sub.add_parser("margin", help="margins from results.csv (race,candidate,votes,source)")
    m.add_argument("file")
    g = sub.add_parser("grid", help="the whip grid")
    g.add_argument("--members", required=True, help="member,district,party,next_election,last_margin,source")
    g.add_argument("--votes", help="member,date,item,vote,with_us(y/n),source")
    g.add_argument("--statements", help="member,date,stance(with/against/mixed),quote,source")
    g.add_argument("--reach", help="member,affected_voters,total_voters,source")
    g.add_argument("--needed", type=int, help="votes needed (default: a majority of members)")
    g.add_argument("--as-of", help="date to count the next election from (default today)")
    a = ap.parse_args(argv)
    try:
        return {"import-legis": cmd_import, "margin": cmd_margin, "grid": cmd_grid}[a.cmd](a)
    except (ValueError, OSError, KeyError, json.JSONDecodeError) as err:
        print(f"error: {err}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
