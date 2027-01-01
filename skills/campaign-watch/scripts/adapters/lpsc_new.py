"""New LPSC dockets, found by stepping through the portal's docketIds (lpsc-dockets lpsc_docket.py new)."""
import re

from . import common as c

NAME = "lpsc-new"
NEEDS = ()  # utility cases are statewide and rarely name a parish, so every watch lists them
INPUTS = ("terms",)
COMPLETE = False
REPLAYABLE = True  # by opening date, for dockets opened since the script's first docketId
SUMMARY = ("LPSC dockets opened in the window: electric, gas, water and rulemaking cases; motor-carrier and telecom "
           "dockets are counted, not listed, unless a term names one")

SCRIPT = "lpsc-dockets/lpsc_docket.py"
# Most new dockets are carrier certificates and telephone contracts. A bare "interconnection
# agreement" is not enough to drop one, because generators sign those too.
ROUTINE = re.compile(r"common carrier|registration & insurance permit|telecommunications|commercial mobile radio|"
                     r"sections? 251\b|section 301\(M\)", re.I)


def routine(d):
    return d["docket_number"].startswith("T-") or bool(ROUTINE.search("%s %s" % (d["description"], d["synopsis"])))


def fetch(cfg, since, until):
    # The script's first run on a machine reads several hundred pages.
    r = c.run_json(SCRIPT, ["new", "--since", since.isoformat(), "--until", until.isoformat(), "--json"], timeout=900)
    items, skipped = [], 0
    followed = set(cfg.get("dockets", []))
    for d in r["dockets"]:
        text = " ".join((d["description"], d["synopsis"], d["companies_involved"]))
        match = ["term %r" % t for t in c.matches(text, cfg.get("terms", []))]
        if routine(d) and not match:
            skipped += 1
            continue
        match += ["parish %s" % p for p in c.matches(text, cfg.get("parishes", []))]
        did = d["docket_id"]
        items.append({
            "key": did, "date": d["date"], "flag": "new docket", "match": match, "url": d["url"],
            "title": "%s (LPSC): %s %s" % (d["docket_number"], d["description"], d["synopsis"]),
            "fields": {"published in the bulletin": d["published"], "parties so far": d["companies_involved"],
                       "follow": "already followed" if did in followed else "watch.py add --docket %s" % did},
            "track": {"docket_number": d["docket_number"], "description": d["description"]}})
    checked = ["%d dockets opened in the window, docketIds %s to %s read" % (len(r["dockets"]), r["first_id"], r["last_id"])]
    if skipped:
        checked.append("%d motor-carrier and telecom docket(s) not listed; add a term to catch one" % skipped)
    return {"items": items, "checked": checked, "gaps": r["gaps"]}
