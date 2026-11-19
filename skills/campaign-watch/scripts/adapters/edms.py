"""New LDEQ EDMS documents for each watched AI, by the date LDEQ entered them."""
import datetime as dt
import importlib.util
import re

from . import common as c

NAME = "edms"
NEEDS = ("ais",)
INPUTS = ("ais",)  # config keys whose change alters what fetch returns
COMPLETE = False
REPLAYABLE = True
SUMMARY = "LDEQ EDMS documents entered in the window for each watched AI (entry date, not document date)"

URL = "https://edms.deq.louisiana.gov/edmsv2/documentSearch/filter"
DOC = "https://edms.deq.louisiana.gov/edmsv2/document/%s"
ROWS = 500
# Documents that usually start or change a comment opportunity, or record enforcement.
FLAG_SUBTYPES = {"Application": "application", "Public Notice": "public notice", "Final Permit": "final permit",
                 "Draft Permit": "draft permit", "Compliance Order Enforcement": "enforcement",
                 "NOV/Warning Letter": "enforcement", "Penalty": "enforcement", "Order": "enforcement"}
FLAG_FUNCTIONS = {"Legal": "legal", "Enforcement": "enforcement", "Incidents - Emergency": "incident"}


def body(ai, since, until, rows):
    # Both bounds must be set: with an open end the API ignores the range and returns everything.
    rng = {"start": since.isoformat() + "T00:00:00Z", "end": until.isoformat() + "T23:59:59Z"} if since else \
        {"start": None, "end": None}
    return {"filter": {"numberOfRecordsPerPage": rows, "skip": 0, "totalCount": 0, "filters": [], "keywords": [],
                       "keywordValues": [], "descriptionMode": "Exact", "contentSearchMode": "Exact",
                       "descriptionFuzzy": False, "documentDateRange": {"start": None, "end": None},
                       "entryDateRange": rng, "aiInformation": str(ai)},
            "refinerFilter": {"documentDates": [], "functions": [], "medias": [], "documentTypes": [],
                              "documentSubtypes": [], "ais": [], "activities": [], "classifications": [], "pwsids": []},
            "start": 0, "rows": rows, "sort": "entryDate", "asc": False, "highlight": False}


def flag(d):
    sub = d.get("documentSubtype") or ""
    if sub in FLAG_SUBTYPES:
        return FLAG_SUBTYPES[sub]
    if d.get("function") == "Permits" and sub in ("", "Application"):
        return "permit file"
    return FLAG_FUNCTIONS.get(d.get("function") or "", "")


_clock = None


def clock():
    """decision-clock's clock.py, loaded once, for the R.S. 30:2050.21 count."""
    global _clock
    if _clock is None:
        spec = importlib.util.spec_from_file_location("decision_clock", c.SKILLS / "decision-clock" / "clock.py")
        _clock = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_clock)
    return _clock


MAILING = re.compile(r"affidavit of mailing", re.I)


def appeal_deadline(ai, d, dated):
    """LDEQ appeal deadline for a final-decision document, or None.

    One deadline per AI and document date (a decision can be fifteen permits), from the first
    Final Permit document seen; an affidavit of mailing gets its own, later "likely" deadline.
    """
    if (d.get("documentSubtype") or "") != "Final Permit" or not d.get("documentDate"):
        return None
    day = c.day(d["documentDate"])
    mailing = bool(MAILING.search(d.get("description") or ""))
    k = (ai, day, mailing)
    if k in dated:
        return None
    dated.add(k)
    o = clock().compute("ldeq-appeal", dt.date.fromisoformat(day))
    if mailing:
        what = ("likely LDEQ appeal deadline, AI %s: 30 days from the affidavit of mailing dated %s (R.S. 30:2050.21, "
                ".23(D))" % (ai, day))
    else:
        what = ("earliest LDEQ appeal deadline, AI %s: 30 days from the final decision dated %s; the clock runs from "
                "mailing, so it may end later (decision-clock ldeq --ai %s)" % (ai, day, ai))
    return {"date": o["file_by"], "what": what}


def fetch(cfg, since, until):
    items, checked, gaps = [], [], []
    dated = set()
    for ai in cfg.get("ais", []):
        j = c.post_json(URL, body(ai, since, until, ROWS))
        total = j.get("total", 0)
        if total >= ROWS:
            # A big window may also mean the range was ignored; compare with the unfiltered total.
            everything = c.post_json(URL, body(ai, None, None, 1)).get("total", 0)
            if everything == total:
                raise RuntimeError("EDMS ignored the entry-date range for AI %s (%d = unfiltered total)" % (ai, total))
            gaps.append("AI %s: %d documents entered in the window, only the newest %d read" % (ai, total, ROWS))
        checked.append("AI %s: %d entered %s to %s" % (ai, total, since, until))
        for d in j.get("data", []):
            # Allowlist only: records also carry the preparer's name and staff id.
            it = {
                "key": str(d["id"]),
                "date": c.day(d.get("entryDate")),
                "title": "AI %s: %s / %s — %s" % (ai, d.get("function") or "?", d.get("documentSubtype") or "?",
                                                  (d.get("description") or "").strip()[:160]),
                "url": DOC % d.get("docIDSecured") if d.get("docIDSecured") else "",
                "flag": flag(d),
                "match": ["AI %s" % ai],
                "fields": {"document date": c.day(d.get("documentDate")), "entered": c.day(d.get("entryDate")),
                           "media": ", ".join(d.get("media") or []), "pages": d.get("pages"),
                           "also indexed under AIs": ", ".join(str(x) for x in d.get("aiNumbers") or [] if str(x) != str(ai))},
                "track": {"description": d.get("description"), "subtype": d.get("documentSubtype"),
                          "pages": d.get("pages")},
            }
            dl = appeal_deadline(ai, d, dated)
            if dl:
                it["deadline"] = dl
            items.append(it)
    return {"items": items, "checked": checked, "gaps": gaps}
