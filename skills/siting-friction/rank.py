#!/usr/bin/env python3
"""Rank candidate sites by regulatory critical path from a gates CSV.

A gate is one approval, consultation, hearing or legal clock a project must clear at a site.
Speed is set by the slowest chain of dependent gates, not by how many gates there are, so the
rank is the longest path through each site's gate graph. A weighted sum of points would look
more precise than the duration evidence behind it.

CSV columns (header required; extra columns are ignored):
  site        site label, or * for a common-mode gate that applies to every site equally
  archetype   project type, e.g. grid-fed or onsite-gen; * applies the row to every archetype
  track       federal | state | parish | community
  gate        short unique name within a site and archetype
  need        required | likely | conditional | no
  kind        ministerial | discretionary
  months_low  rule-of-thumb or sourced low duration, months
  months_high high duration, months
  after       gates (same site and archetype) that must finish first, separated by ';'
  contest     none | low | med | high : the chance the gate is fought (comment, hearing, suit)
  public_hook yes | no : whether the public gets a comment, hearing or appeal at this gate
  evidence    source or basis (free text)

Common-mode rows (site *) are reported once and kept out of the ranking: they do not
separate sites. Conditional rows are reported with what they would add, not counted.
"""
import argparse
import csv
import sys
from collections import defaultdict

TRACKS = ("federal", "state", "parish", "community")
# Opposition is scored as each gate's contest level; the community track holds only gates of its own
# (a live suit, a challenge window), so its column reads 0 where no such gate exists.
TRACK_LABEL = {"community": "community (suits, challenge windows)"}
NEEDS = ("required", "likely", "conditional", "no")
KINDS = ("ministerial", "discretionary")
# Contest stretches only the high end of a discretionary gate. The factors are judgment, stated so
# a reader can change them: a fought gate rarely moves faster, and a hearing request, a second
# public notice or a suit usually adds a cycle rather than doubling the whole review.
CONTEST = {"none": 1.0, "low": 1.0, "med": 1.25, "high": 1.5}


class GateError(ValueError):
    pass


def load(path):
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    out = []
    for i, r in enumerate(rows, start=2):
        r = {k.strip(): (v or "").strip() for k, v in r.items() if k}
        if not r.get("site") or r["site"].startswith("#"):
            continue
        for k, allowed in (("track", TRACKS), ("need", NEEDS), ("kind", KINDS), ("contest", tuple(CONTEST))):
            if r.get(k, "").lower() not in allowed:
                raise GateError(f"line {i}: {k}={r.get(k)!r} not in {allowed}")
            r[k] = r[k].lower()
        try:
            r["lo"], r["hi"] = float(r["months_low"]), float(r["months_high"])
        except (KeyError, ValueError):
            raise GateError(f"line {i}: months_low/months_high must be numbers")
        if r["lo"] > r["hi"]:
            raise GateError(f"line {i}: months_low > months_high")
        r["deps"] = [d.strip() for d in r.get("after", "").split(";") if d.strip()]
        r["hook"] = r.get("public_hook", "").lower() in ("yes", "y", "true", "1")
        r["archetype"] = r.get("archetype") or "*"
        out.append(r)
    return out


def contested_high(g):
    return g["hi"] * (CONTEST[g["contest"]] if g["kind"] == "discretionary" else 1.0)


def longest_path(gates, key):
    """Longest path through the gate graph; returns (months, chain of gate names)."""
    by = {g["gate"]: g for g in gates}
    memo, onstack = {}, set()

    def finish(name):
        if name in memo:
            return memo[name]
        if name in onstack:
            raise GateError(f"dependency cycle at gate {name!r}")
        onstack.add(name)
        g = by[name]
        best, chain = 0.0, []
        for d in g["deps"]:
            if d not in by:
                continue  # dependency excluded (conditional or not needed): no wait on it
            t, c = finish(d)
            if t > best:
                best, chain = t, c
        onstack.discard(name)
        memo[name] = (best + key(g), chain + [name])
        return memo[name]

    if not gates:
        return 0.0, []
    return max((finish(n) for n in by), key=lambda x: x[0])


def check_deps(rows):
    names = defaultdict(set)
    for r in rows:
        names[(r["site"], r["archetype"])].add(r["gate"])
    for r in rows:
        for d in r["deps"]:
            pool = names[(r["site"], r["archetype"])] | names[(r["site"], "*")]
            if d not in pool:
                raise GateError(f"{r['site']} / {r['archetype']} / {r['gate']}: unknown dependency {d!r}")


def expand(rows):
    """Copy archetype-* rows into each named archetype of the same site."""
    arches = sorted({r["archetype"] for r in rows if r["archetype"] != "*"}) or ["*"]
    out = []
    for r in rows:
        for a in (arches if r["archetype"] == "*" else [r["archetype"]]):
            out.append(dict(r, archetype=a))
    return out, arches


def score(rows):
    check_deps(rows)
    rows, arches = expand(rows)
    common = [r for r in rows if r["site"] == "*"]
    sites = sorted({r["site"] for r in rows if r["site"] != "*"})
    results = []
    for a in arches:
        for s in sites:
            gs = [r for r in rows if r["site"] == s and r["archetype"] == a]
            if not gs:
                continue
            live = [g for g in gs if g["need"] in ("required", "likely")]
            cond = [g for g in gs if g["need"] == "conditional"]
            lo, chain_lo = longest_path(live, lambda g: g["lo"])
            hi, chain_hi = longest_path(live, lambda g: g["hi"])
            ch, chain_ch = longest_path(live, contested_high)
            track = {t: max([g["hi"] for g in live if g["track"] == t] or [0]) for t in TRACKS}
            results.append({
                "archetype": a, "site": s, "low": lo, "high": hi, "contested": ch,
                "chain": chain_ch, "chain_high": chain_hi,
                "chokepoints": sum(g["kind"] == "discretionary" for g in live),
                "hooks": sum(g["hook"] for g in live),
                "fought": sum(g["kind"] == "discretionary" and g["contest"] in ("med", "high") for g in live),
                "track": track, "conditional": cond, "live": live,
            })
    for a in arches:
        ranked = sorted((r for r in results if r["archetype"] == a),
                        key=lambda r: (r["high"], r["contested"], r["chokepoints"], r["site"]))
        for i, r in enumerate(ranked, 1):
            r["rank"] = i
    return results, common, arches


def fmt(x):
    return f"{x:g}"


def report(results, common, arches, title):
    L = [f"# {title}", "",
         "Rank = longest chain of dependent gates (months), fastest first. Ties break on the contested",
         "path, then on the count of discretionary chokepoints. Durations are the CSV's; contested",
         f"stretches the high end of discretionary gates by {CONTEST['med']}x (med) or {CONTEST['high']}x (high).", ""]
    for a in arches:
        rs = sorted((r for r in results if r["archetype"] == a), key=lambda r: r["rank"])
        L += [f"## {a}", "",
              "| Rank | Site | Critical path, months (unopposed) | If fought | Discretionary gates | Public hooks | Gates likely fought | Slowest chain (if fought) |",
              "|---|---|---|---|---|---|---|---|"]
        for r in rs:
            L.append(f"| {r['rank']} | {r['site']} | {fmt(r['low'])}–{fmt(r['high'])} | {fmt(r['contested'])} | "
                     f"{r['chokepoints']} | {r['hooks']} | {r['fought']} | {' → '.join(r['chain'])} |")
        L += ["", "Longest single gate by track (high months):", "",
              "| Site | " + " | ".join(TRACK_LABEL.get(t, t) for t in TRACKS) + " |", "|---|" + "---|" * len(TRACKS)]
        for r in rs:
            L.append(f"| {r['site']} | " + " | ".join(fmt(r["track"][t]) for t in TRACKS) + " |")
        conds = [(r["site"], g) for r in rs for g in r["conditional"]]
        if conds:
            L += ["", "Conditional gates (not counted; would apply only if the design triggers them):", ""]
            L += [f"- {s}: {g['gate']} ({g['track']}, {g['kind']}, {fmt(g['lo'])}–{fmt(g['hi'])} mo). {g.get('evidence', '')}"
                  for s, g in conds]
        L.append("")
    seen, cm = set(), []
    for g in common:
        if g["gate"] not in seen:
            seen.add(g["gate"])
            cm.append(g)
    if cm:
        L += ["## Common to every site (not ranked)", ""]
        L += [f"- {g['gate']} ({g['track']}, {g['kind']}, {fmt(g['lo'])}–{fmt(g['hi'])} mo). {g.get('evidence', '')}" for g in cm]
        L.append("")
    return "\n".join(L)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("gates", help="gates CSV")
    p.add_argument("--title", default="Siting friction")
    p.add_argument("--out", help="write markdown here instead of stdout")
    a = p.parse_args(argv)
    try:
        results, common, arches = score(load(a.gates))
    except GateError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    md = report(results, common, arches, a.title)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(md + "\n")
    else:
        print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
