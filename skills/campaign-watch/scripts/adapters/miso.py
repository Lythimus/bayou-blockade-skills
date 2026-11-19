"""MISO generator interconnection queue and ERAS fast-track requests in watched parishes (ferc-elibrary miso_queue.py)."""
from . import common as c

NAME = "miso"
NEEDS = ("parishes",)
INPUTS = ("parishes",)  # terms only label ERAS rows, so a new term must not rebaseline this whole-list source
COMPLETE = True
REPLAYABLE = False
SUMMARY = ("MISO interconnection queue requests and ERAS fast-track requests in watched Louisiana parishes, plus "
           "requests filed with no location under a transmission owner serving them; status, phase, MW and "
           "in-service changes are reported")

SCRIPT = "ferc-elibrary/miso_queue.py"
PAGE = "https://www.misoenergy.org/planning/resource-utilization/generator-interconnection/"
QUEUE_TRACK = ("applicationStatus", "studyCycle", "studyPhase", "summerNetMW", "inService", "negInService",
               "withdrawnDate", "doneDate", "postGIAStatus", "poiName", "county")
ERAS_TRACK = ("applicationStatus", "giaStatus", "summerNetMW", "nrisMW", "inService", "withdrawnDate", "poiName",
              "county", "needMW")


def mw(v):
    return "%s MW" % format(v, ",.0f") if v else "MW not given"


def queue_item(r, why, unlocated):
    it = {"key": r["projectNumber"], "date": r.get("queueDate") or "",
          "title": "%s %s %s %s at %s (%s)" % (r["projectNumber"], r.get("applicationStatus") or "?", r.get("fuelType") or "fuel not given",
                                            mw(r.get("summerNetMW")), r.get("poiName") or "POI not published",
                                            r.get("county") or "location not published"),
          "url": PAGE, "flag": "location not published" if unlocated else "",
          "match": [why],
          "fields": {"facility": r.get("facilityType"), "transmission owner": r.get("transmissionOwner"),
                     "cycle": r.get("studyCycle"), "phase": r.get("studyPhase"), "in service": r.get("inService"),
                     "withdrawn": r.get("withdrawnDate")},
          "track": {k: r.get(k) for k in QUEUE_TRACK}}
    return it


def eras_item(r, why, terms):
    summary = " ".join((r.get("summary") or "").split())
    return {"key": r["projectNumber"], "date": r.get("queueDate") or "",
            "title": "%s ERAS %s %s %s at %s (%s) for %s" % (r["projectNumber"], r.get("applicationStatus") or "?",
                                                           r.get("fuelType") or "fuel not given", mw(r.get("summerNetMW")),
                                                           r.get("poiName") or "?", r.get("county") or "?", r.get("customer") or "?"),
            "url": PAGE, "flag": "ERAS fast track",
            "match": [why] + ["term %r in summary" % t for t in c.matches(summary, terms)],
            "fields": {"GIA": r.get("giaStatus"), "need": r.get("needMW"), "need location": r.get("needLocation"),
                       "in service": r.get("inService"), "summary": summary[:300]},
            "track": {k: r.get(k) for k in ERAS_TRACK}}


def fetch(cfg, since, until):
    terms = cfg.get("terms", [])
    items, checked, gaps, read = {}, [], [], 0
    for parish in cfg.get("parishes", []):
        try:
            j = c.run_json(SCRIPT, ["--state", "LA", "--parish", parish, "--json"], timeout=300)
        except Exception as e:
            gaps.append("%s: %s" % (parish, e))
            continue
        read += 1
        why = "parish %s" % parish
        for r in j.get("matches", []):
            items.setdefault(r["projectNumber"], queue_item(r, why, False))
        for r in j.get("location_not_published", []):
            # The same unlocated request is offered for every parish its transmission owner serves; list it once.
            it = items.setdefault(r["projectNumber"], queue_item(r, "transmission owner serves %s" % parish, True))
            if it["flag"] and ("transmission owner serves %s" % parish) not in it["match"]:
                it["match"].append("transmission owner serves %s" % parish)
        for r in j.get("eras_matches", []):
            items.setdefault(r["projectNumber"], eras_item(r, why, terms))
        eras = j.get("eras") or {}
        if "source_error" in eras:
            gaps.append("%s: ERAS workbook not read (%s)" % (parish, eras["source_error"]))
        if j.get("parish_has_no_miso_history"):
            checked.append("%s: no MISO request has ever listed this parish (it may be in SPP)" % parish)
        checked.append("%s: %d queue, %d unlocated, %d ERAS (queue fetched %s)" % (
            parish, len(j.get("matches", [])), len(j.get("location_not_published", [])), len(j.get("eras_matches", [])),
            j.get("queue_as_of")))
    if not read:
        raise RuntimeError("MISO queue not read: " + "; ".join(gaps))
    return {"items": list(items.values()), "checked": checked, "gaps": gaps,
            "context": ["A withdrawn request is not a cancelled project: developers re-file, move to ERAS, or use "
                        "replacement-generator rights at a retiring unit, which neither list shows."]}
