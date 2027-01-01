#!/usr/bin/env python3
"""Standing early-warning watch across several Louisiana sources, reporting only what changed.

  watch.py add  --dir DIR [--name N] [--term T ...] [--parish P ...] [--ai N ...]
                [--bill HB5 | 27RS:HB5 ...] [--docket LPSC_DOCKET_ID ...] [--source S ...] [--since YYYY-MM-DD]
  watch.py run  --dir DIR [--source S ...] [--until YYYY-MM-DD] [--replay]
  watch.py show --dir DIR
  watch.py sources

DIR holds watch.json (configuration plus one snapshot per source) and reports/. It belongs
in the user's project folder, never in the plugin, because the terms show what someone is
following. Each source is a module in adapters/; the contract is in SKILL.md, "Adding a source".

Standard library only, Python 3.9+.
"""
import argparse
import datetime as dt
import hashlib
import json
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # the plugin folder may be a read-only snapshot
HERE = Path(__file__).resolve().parent
PLUGIN_ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
import adapters  # noqa: E402

DEFAULT_LOOKBACK = 90
# A rerun reads back this far before the last run, because agencies index late: EDMS entry
# dates trail by days, and FastLane received dates are set when a filing is accepted.
RERUN_OVERLAP = 30
DEADLINE_SOON = 21
BASELINE_LIST = 25  # a first run lists what it baselined when the source holds this few items
CONFIG_LISTS = ("terms", "parishes", "ais", "bills", "dockets", "sources")


def state_path(d):
    return Path(d) / "watch.json"


def check_dir(d):
    p = Path(d).resolve()
    if p == PLUGIN_ROOT or PLUGIN_ROOT in p.parents:
        sys.exit("%s is inside the plugin. A watch holds case terms and goes in the user's project folder." % d)


def load(d):
    p = state_path(d)
    if not p.exists():
        sys.exit("No watch at %s. Start one with: watch.py add --dir %s --term ..." % (d, d))
    return json.loads(p.read_text())


def save(d, state):
    # Written last and atomically, so a run that dies early reports its items again next time.
    p = state_path(d)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=1, sort_keys=True))
    tmp.replace(p)


def fingerprint(track):
    return hashlib.sha1(json.dumps(track, sort_keys=True, default=str).encode()).hexdigest()[:16]


def window(state, mod, until, replay):
    """The (since, until) a source reads on this run."""
    since = dt.date.fromisoformat(state["since"])
    last = (state.get("last_ok") or {}).get(mod.NAME)
    if last and not replay:
        since = max(since, dt.date.fromisoformat(last) - dt.timedelta(days=RERUN_OVERLAP))
    return since, until


def diff(items, snapshot, complete, baseline):
    """Compare a source's items with its snapshot.

    Returns (new, changed, gone, updated snapshot). On a baseline run nothing is new. Items
    missing from the fetch count as gone only for a complete source; a windowed source's older
    items just fell out of the window, so they stay in the snapshot.
    """
    new, changed, updated = [], [], dict(snapshot)
    seen = set()
    for it in items:
        key = str(it["key"])
        if key in seen:
            continue
        seen.add(key)
        fp = fingerprint(it["track"])
        before = snapshot.get(key)
        record = {"fp": fp, "track": it["track"], "date": it.get("date", ""), "title": it["title"],
                  "url": it.get("url", "")}
        if it.get("deadline"):
            # Kept with the snapshot so a deadline is still listed after its item leaves the read window.
            record["deadline"] = it["deadline"]
        if before is None:
            if not baseline:
                new.append(it)
        elif before["fp"] != fp:
            fields = {k: (before["track"].get(k), it["track"].get(k)) for k in
                      sorted(set(before["track"]) | set(it["track"]))
                      if before["track"].get(k) != it["track"].get(k)}
            changed.append((it, fields))
        updated[key] = record
    gone = []
    if complete:
        for key, rec in snapshot.items():
            if key not in seen:
                gone.append(dict(rec, key=key))
                del updated[key]
    return new, changed, gone, updated


def run_source(mod, state, since, until, replay):
    """Fetch one source and diff it. Returns a result dict for the report; updates state in place."""
    res = {"name": mod.NAME, "since": since.isoformat(), "until": until.isoformat(), "replayable": mod.REPLAYABLE}
    try:
        got = mod.fetch(state, since, until)
    except Exception as exc:  # the snapshot stays as it was, so nothing is lost to an outage
        res["error"] = "%s: %s" % (type(exc).__name__, exc)
        return res
    items, gaps = got.get("items", []), got.get("gaps", [])
    snaps = state.setdefault("snapshots", {})
    baseline = (mod.NAME not in snaps) and not replay
    complete = mod.COMPLETE and not gaps
    new, changed, gone, updated = diff(items, snaps.get(mod.NAME, {}), complete, baseline)
    snaps[mod.NAME] = updated
    state.setdefault("last_ok", {})[mod.NAME] = until.isoformat()
    res.update(items=items, new=new, changed=changed, gone=gone, gaps=gaps, checked=got.get("checked", []),
               context=got.get("context", []) if baseline or replay else [], baseline=baseline,
               count=len(updated) if mod.COMPLETE else len({str(i["key"]) for i in items}))
    return res


# ---------- report ----------

def item_line(it):
    bits = ["- **%s**" % (it.get("date") or "no date"), it["title"]]
    if it.get("flag"):
        bits.insert(1, "[%s]" % it["flag"])
    line = " ".join(bits)
    extra = "; ".join("%s: %s" % (k, v) for k, v in (it.get("fields") or {}).items() if v not in (None, "", []))
    if extra:
        line += "\n  " + extra
    if it.get("match"):
        line += "\n  matched: %s" % ", ".join(it["match"])
    if it.get("url"):
        line += "\n  %s" % it["url"]
    return line


def unique(items):
    seen, out = set(), []
    for it in items:
        if it["key"] not in seen:
            seen.add(it["key"])
            out.append(it)
    return out


def short(v, n=160):
    s = json.dumps(v, default=str) if not isinstance(v, str) else v
    return s if len(s) <= n else s[:n] + "…"


def deadlines(results, today, snapshots=None):
    """Future deadlines from this run's items and from every snapshot record, each listed once.

    Snapshots matter because windowed sources stop returning an item a month after its date,
    while its deadline (a Local ITEP Committee date, a board meeting) may be months away.
    """
    out, seen = [], set()

    def add(src, key, d, it):
        # An item matched by both a parish and a term arrives twice; list its deadline once.
        if d and d.get("date") and d["date"] >= today.isoformat() and (src, key) not in seen:
            seen.add((src, key))
            out.append((d["date"], src, d.get("what", ""), it))
    for r in results:
        for it in r.get("items", []):
            add(r["name"], str(it["key"]), it.get("deadline"), it)
    for src, snap in (snapshots or {}).items():
        for key, rec in snap.items():
            add(src, key, rec.get("deadline"), rec)
    return sorted(out, key=lambda x: x[0])


def render(state, results, until, replay):
    today = dt.date.today()
    out = ["# Campaign watch: %s" % (state.get("name") or "unnamed"),
           "Run %s. Window end %s.%s" % (dt.datetime.now().strftime("%Y-%m-%d %H:%M"), until,
                                        " Replay: everything in the window is listed as new." if replay else ""),
           "", "Terms: %s" % (", ".join(state.get("terms", [])) or "none"),
           "Parishes: %s" % (", ".join(state.get("parishes", [])) or "none"),
           "AIs: %s" % (", ".join(state.get("ais", [])) or "none"),
           "Bills: %s" % (", ".join(state.get("bills", [])) or "none"),
           "LPSC dockets: %s" % (", ".join(state.get("dockets", [])) or "none"), ""]

    dl = deadlines(results, today, state.get("snapshots"))
    out.append("## Deadlines found: %d" % len(dl))
    for date, src, what, it in dl:
        soon = " **(within %d days)**" % DEADLINE_SOON if date <= (today + dt.timedelta(days=DEADLINE_SOON)).isoformat() else ""
        out.append("- **%s**%s %s — %s (%s) %s" % (date, soon, what, it["title"], src, it.get("url", "")))
    out.append("Check each date against the source document before relying on it.")
    out.append("")

    for r in results:
        out.append("## %s (%s to %s)" % (r["name"], r["since"], r["until"]))
        if "error" in r:
            out += ["Not checked: %s. The last snapshot is kept and the next run compares against it." % r["error"], ""]
            continue
        if replay and not r["replayable"]:
            out.append("Current state only; this source can't show what it held on %s." % r["until"])
        if r["baseline"]:
            out.append("First run for this source: %d items baselined, none marked new." % r["count"])
            if 0 < len(r["items"]) <= BASELINE_LIST:
                out += ["", "### Already present at the first run"] + [item_line(i) for i in unique(r["items"])]
        else:
            out.append("%d items read." % r["count"])
        out += ["", "### New: %d" % len(r["new"])] + [item_line(i) for i in r["new"]]
        if r["changed"]:
            out += ["", "### Changed: %d" % len(r["changed"])]
            for it, fields in r["changed"]:
                out.append(item_line(it))
                out += ["  %s: %s -> %s" % (k, short(a), short(b)) for k, (a, b) in fields.items()]
        if r["gone"]:
            out += ["", "### No longer listed: %d" % len(r["gone"]),
                    "The source doesn't say why: removed, renamed, taken down, or a change in how it lists things."]
            out += ["- %s %s %s" % (g.get("date") or "", g["title"], g.get("url", "")) for g in r["gone"]]
        if r["context"]:
            out += ["", "### Context"] + ["- %s" % c for c in r["context"]]
        if r["checked"]:
            out += ["", "Read: " + "; ".join(r["checked"])]
        for g in r["gaps"]:
            out.append("Gap: %s" % g)
        out.append("")

    out += ["## What this watch can't see",
            "- Anything an agency hasn't published or indexed yet. No new item means no new item in that source and window.",
            "- What a confidential negotiation is about (R.S. 44:22, 44:22.1, 44:22.2): the `negotiations` source shows "
            "only that one exists, its code name and date. Also confidential FastLane records beyond parish and amount, "
            "and bonds an issuer hasn't sent to the State Bond Commission.",
            "- Sources not in this watch (`watch.py sources` lists them), and sources no adapter reads: eClerks "
            "land records (searched by hand). `corps-permits` shows that a Corps notice was published, not its text or comment "
            "deadline, and `lpsc-new` lists new LPSC dockets but follows filings only for those added with --docket. OCM status reports "
            "(`ocm-status`) never list a state-concern CUP that is still under review.", ""]
    return "\n".join(out)


# ---------- commands ----------

def cmd_add(a):
    check_dir(a.dir)
    Path(a.dir).mkdir(parents=True, exist_ok=True)
    if state_path(a.dir).exists():
        state = load(a.dir)
    else:
        default = (dt.date.today() - dt.timedelta(days=DEFAULT_LOOKBACK)).isoformat()
        state = {"version": 1, "name": "", "terms": [], "parishes": [], "ais": [], "bills": [], "dockets": [], "sources": [],
                 "since": default, "last_run": None, "last_ok": {}, "snapshots": {}}
    if a.name:
        state["name"] = a.name
    widened = set()
    # Bills are stored upper-case with no spaces ("HB5", "27RS:HB5") so one bill isn't watched twice.
    bills = [re.sub(r"\s+", "", b).upper() for b in (a.bill or [])]
    # LPSC docket search is broken, so a docket is followed by the portal's numeric docketId, not its U-number.
    bad = [d for d in (a.docket or []) if not d.strip().isdigit()]
    if bad:
        sys.exit("--docket takes the LPSC portal's numeric docketId (DocketDetails?docketId=N), not %s. The portal's "
                 "search is broken; find the id with lpsc_docket.py new (bayou:lpsc-dockets, 'Finding a docketId')."
                 % ", ".join(bad))
    for key, vals in (("terms", a.term), ("parishes", a.parish), ("ais", a.ai), ("bills", bills),
                      ("dockets", a.docket), ("sources", a.source)):
        if vals:
            before = set(state.get(key, []))
            state[key] = sorted(before | {v.strip() for v in vals if v.strip()})
            if set(state[key]) != before:
                widened.add(key)
    unknown = [s for s in state["sources"] if s not in adapters.BY_NAME]
    if unknown:
        sys.exit("Unknown source(s): %s. Known: %s" % (", ".join(unknown), ", ".join(adapters.BY_NAME)))
    if a.since:
        dt.date.fromisoformat(a.since)
        state["since"] = a.since if not state.get("last_run") else min(state["since"], a.since)
    # A new term, parish or AI widens what some sources return; rebaselining just those keeps the
    # next run from listing their old items as new, without hiding real news from the others.
    hit = [n for n in state.get("snapshots", {}) if n in adapters.BY_NAME and widened & set(adapters.BY_NAME[n].INPUTS)]
    if hit:
        state["rebaseline"] = sorted(set(state.get("rebaseline", [])) | set(hit))
        print("Next run rebaselines: %s" % ", ".join(hit))
    save(a.dir, state)
    active = [m.NAME for m in adapters.active(state)]
    print("Watch %r in %s\n  terms %s\n  parishes %s\n  AIs %s\n  bills %s\n  LPSC dockets %s\n  since %s\n  sources that will run: %s"
          % (state["name"], a.dir, state["terms"], state["parishes"], state["ais"], state.get("bills", []),
             state.get("dockets", []), state["since"],
             ", ".join(active) or "none"))


def cmd_run(a):
    check_dir(a.dir)
    state = load(a.dir)
    until = dt.date.fromisoformat(a.until) if a.until else dt.date.today()
    mods = adapters.active(state, only=a.source)
    if not mods:
        sys.exit("No source has its inputs in this watch. Add --term, --parish, --ai, --bill or --docket; `watch.py sources` lists what each needs.")
    for name in state.pop("rebaseline", []):
        state.get("snapshots", {}).pop(name, None)
    results = []
    for m in mods:
        since, end = window(state, m, until, a.replay)
        print("reading %s (%s to %s)..." % (m.NAME, since, end), file=sys.stderr)
        results.append(run_source(m, state, since, end, a.replay))
    report = render(state, results, until, a.replay)
    out = Path(a.dir) / "reports" / ("watch-%s.md" % dt.datetime.now().strftime("%Y-%m-%d-%H%M%S"))
    out.parent.mkdir(exist_ok=True)
    out.write_text(report)
    state["last_run"] = dt.datetime.now().isoformat(timespec="seconds")
    save(a.dir, state)
    print(report)
    print("Saved: %s" % out)


def cmd_show(a):
    state = load(a.dir)
    print("Watch %r\n  terms %s\n  parishes %s\n  AIs %s\n  bills %s\n  LPSC dockets %s\n  since %s, last run %s"
          % (state.get("name"), state["terms"], state["parishes"], state["ais"], state.get("bills", []),
             state.get("dockets", []), state["since"],
             state.get("last_run")))
    for name, snap in sorted(state.get("snapshots", {}).items()):
        print("  %-14s %5d items in snapshot, last read through %s" % (name, len(snap), state.get("last_ok", {}).get(name)))


def cmd_sources(a):
    for m in adapters.ALL:
        print("%-14s needs %-22s %s%s\n  %s" % (m.NAME, " or ".join(m.NEEDS) or "nothing (always runs)", "whole list each run" if m.COMPLETE else "windowed",
                                             "" if m.REPLAYABLE else ", current state only", m.SUMMARY))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("add")
    p.add_argument("--dir", required=True)
    p.add_argument("--name")
    p.add_argument("--term", action="append")
    p.add_argument("--parish", action="append")
    p.add_argument("--ai", action="append")
    p.add_argument("--bill", action="append", help="Louisiana bill to follow: HB5 (current session) or 27RS:HB5")
    p.add_argument("--docket", action="append", help="LPSC docket to follow, by the portal's numeric docketId (32689 is U-37853)")
    p.add_argument("--source", action="append", help="limit the watch to these sources")
    p.add_argument("--since", help="YYYY-MM-DD; default %d days back" % DEFAULT_LOOKBACK)
    p.set_defaults(fn=cmd_add)
    p = sp.add_parser("run")
    p.add_argument("--dir", required=True)
    p.add_argument("--source", action="append", help="run only these sources this time")
    p.add_argument("--until", help="YYYY-MM-DD; default today")
    p.add_argument("--replay", action="store_true", help="list everything in the window as new (for testing a watch on a past window)")
    p.set_defaults(fn=cmd_run)
    p = sp.add_parser("show")
    p.add_argument("--dir", required=True)
    p.set_defaults(fn=cmd_show)
    p = sp.add_parser("sources")
    p.set_defaults(fn=cmd_sources)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
