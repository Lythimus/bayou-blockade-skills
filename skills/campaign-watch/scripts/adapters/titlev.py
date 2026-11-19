"""EPA's Louisiana Title V review timeline for watched AIs and terms (decision-clock clock.py titlev)."""
from . import common as c

NAME = "titlev"
NEEDS = ("ais", "terms")
INPUTS = ("ais", "terms")  # config keys whose change alters what fetch returns
# EPA drops old rows from the table (2022 on, as of 2026-11); a row leaving is not news.
COMPLETE = False
REPLAYABLE = False
SUMMARY = ("EPA's Louisiana Title V timeline rows for watched AIs or naming a term: EPA review end, petition date, "
           "comments; the petition file-by date as a deadline; a changed date or comment means a restarted review")

SCRIPT = "decision-clock/clock.py"


def fetch(cfg, since, until):
    ais = {str(a) for a in cfg.get("ais", [])}
    terms = cfg.get("terms", [])
    d = c.run_json(SCRIPT, ["titlev", "--all", "--json"], timeout=180)
    items = []
    for r in d.get("matches", []):
        matched = (["AI %s" % r["ai"]] if r.get("ai") in ais else []) + ["term %r" % t for t in c.matches(r["company"], terms)]
        if not matched:
            continue
        it = {"key": c.slug(r["permit"]) or c.slug(r["company"]),
              "date": r.get("review_end") or "",
              "title": "Title V %s: %s (AI %s)" % (r["permit"], r["company"], r.get("ai") or "?"),
              "url": d.get("source"),
              "flag": "title v",
              "match": matched,
              "fields": {"EPA review ends": r.get("review_end"), "EPA petition date": r.get("epa_petition_end"),
                         "review end + 60": r.get("raw_petition_end"), "status": r.get("status"),
                         "EPA comments": r.get("comments"), "warnings": " ".join(r.get("warnings") or [])},
              # A new review_end or petition date, or new comments, is how a restarted 45-day review shows up.
              "track": {"review_end": r.get("review_end"), "epa_petition_end": r.get("epa_petition_end"),
                        "comments": r.get("comments")}}
        if r.get("file_by"):
            it["deadline"] = {"date": r["file_by"],
                              "what": "Title V petition to EPA, permit %s (earlier of EPA's %s and review end + 60)"
                                      % (r["permit"], r.get("epa_petition_end") or "unlisted date")}
        items.append(it)
    checked = ["EPA Louisiana timeline: %d rows (page updated %s)" % (d.get("rows_in_table", 0), d.get("table_updated") or "?")]
    gaps = ["%d table row(s) could not be parsed" % len(d["unparsed_rows"])] if d.get("unparsed_rows") else []
    return {"items": items, "checked": checked, "gaps": gaps}
