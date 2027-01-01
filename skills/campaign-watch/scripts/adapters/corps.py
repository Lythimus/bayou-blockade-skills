"""Corps New Orleans District permits, pending and issued, from the ORM-Public API (usace-408-permits orm_permits.py)."""
import datetime as dt
import re

from . import common as c
from .ocm import SMALL_WORK, place

NAME = "corps-permits"
NEEDS = ("parishes", "terms")
INPUTS = ("parishes", "terms")
COMPLETE = False  # issued permits leave the window; a pending one that vanishes is handled in fetch
REPLAYABLE = False  # the pending list shows today only
SUMMARY = ("Corps New Orleans District standard permits and letters of permission in watched parishes or naming a term: "
           "pending applications, the public notice date when it posts, and the decision")

SCRIPT = "usace-408-permits/orm_permits.py"
# Corps comment periods run weeks, not months; past this a notice's deadline is not worth chasing.
NOTICE_FRESH = 60
GONE = "off the pending list, not in the issued list"
# Marks an applicant that is not a private person, for the small-work filter.
ORGANIZATION = re.compile(r"\b(LLC|L\.L\.C|Inc|Corp\w*|LP|L\.P|Co|Company|Partners\w*|Ventures|Properties|Parish|City|Town|"
                          r"Port|District|Department|Dept|Government|LDWF|CPRA|DOTD|LADOTD|Subdivision|Commercial)\b", re.I)


def pending_or_raise(d):
    # The district always has applications open, so an empty list means the query stopped working.
    if not d["total"]:
        raise RuntimeError("ORM-Public returned no pending New Orleans District permits; the query may have changed")
    return d["permits"]


def item(r, match, page, until):
    issued = r["status"] == "issued"
    it = {"key": r["da"], "date": (r["decided"] if issued else r["notice_date"] or r["received"]),
          "title": "%s %s (%s): %s" % (r["da"], r["type"], r["status"], r["project"]), "url": page, "match": match,
          "fields": {"received": r["received"], "public notice": r["notice_date"], "decided": r["decided"],
                     "action": r["action"],
                     "center point": "%s, %s" % (r["lat"], r["lon"]) if r["lat"] is not None else None},
          "track": {"status": r["status"], "type": r["type"], "project": r["project"], "public notice": r["notice_date"]}}
    if issued:
        it["flag"] = "permit issued"
    elif r["notice_date"]:
        it["flag"] = "public notice"
        if dt.date.fromisoformat(r["notice_date"]) >= until - dt.timedelta(days=NOTICE_FRESH):
            it["fields"]["comment deadline"] = "not in this source; read the notice (bayou:usace-408-permits)"
    return it


def fetch(cfg, since, until):
    terms = cfg.get("terms", [])
    want = {place(p): p for p in cfg.get("parishes", [])}
    d = c.run_json(SCRIPT, ["pending", "--json"], timeout=300)
    pending = pending_or_raise(d)
    gaps, issued = [], None
    try:
        issued = c.run_json(SCRIPT, ["issued", "--since", since.isoformat(), "--until", until.isoformat(), "--json"],
                            timeout=300)["permits"]
    except RuntimeError as e:
        gaps.append("issued permits not read, so a decision may be missing: %s" % e)

    items, small = {}, 0
    # Pending first: a new application can sit on a DA number that already has an issued permit.
    # Issued rows arrive newest first, so the first one kept is the latest decision.
    for r in pending + (issued or []):
        if r["da"] in items:
            continue
        match = ["term %r" % t for t in c.matches("%s %s %s" % (r["da"], r["project"], r["applicant"]), terms)]
        if not match and SMALL_WORK.search(r["project"]) and not ORGANIZATION.search(r["project"]):
            small += any(place(p) in want for p in r["parishes"])
            continue
        match += ["parish %s" % want[place(p)] for p in r["parishes"] if place(p) in want]
        if match:
            items[r["da"]] = item(r, match, d["page"], until)

    if issued is not None:
        open_now = {r["da"] for r in pending}
        for da, rec in (cfg.get("snapshots") or {}).get(NAME, {}).items():
            if rec["track"].get("status") == "pending" and da not in open_now and da not in items:
                items[da] = {"key": da, "date": rec.get("date", ""), "title": rec["title"], "url": rec.get("url", ""),
                             "flag": "no longer pending", "track": dict(rec["track"], status=GONE),
                             "fields": {"note": "withdrawn, denied, or a decision not posted yet; ask the district"}}
    checked = ["%d pending in the district%s" % (len(pending), "" if issued is None else
                                                  ", %d issued %s to %s" % (len(issued), since, until))]
    if small:
        checked.append("%d small residential permit(s) in watched parishes not listed (bulkhead, dock, boat house); "
                       "add a term to follow one" % small)
    return {"items": list(items.values()), "checked": checked, "gaps": gaps,
            "context": ["New Orleans District only; north Louisiana is mostly the Vicksburg District. Nationwide and "
                        "general permit work is not in this source."]}
