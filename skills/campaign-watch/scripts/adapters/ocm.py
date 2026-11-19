"""OCM coastal use permit and consistency notices on the DCE public-notices page (la-coastal-use-permits ocm_notices.py)."""
import re

from . import common as c

NAME = "ocm-notices"
NEEDS = ("parishes", "terms")
INPUTS = ("parishes", "terms")  # config keys whose change alters what fetch returns
COMPLETE = False  # the page drops a notice soon after its comment period ends; that is not news
REPLAYABLE = False
SUMMARY = ("OCM coastal use permit and consistency public notices in watched parishes or naming a term, with the "
           "comment deadline; small residential work (bulkheads, piers, docks, camps) is counted, not listed, unless a term names it")

SCRIPT = "la-coastal-use-permits/ocm_notices.py"
# A parish-only match on a homeowner's bulkhead is noise for a campaign and names a private person.
SMALL_WORK = re.compile(r"\b(bulkheads?|boat ?(?:slip|house|lift)s?|piers?|docks?|decks?|camps?|residen\w*|house|home|"
                        r"boathouse|walkway|gazebo)\b", re.I)


def place(s):
    """Same reading as ocm_notices.py: drop "Parish", "Saint" is "St.", Vermilion spelled either way."""
    s = re.sub(r"\bParish\b", "", s or "", flags=re.I)
    s = re.sub(r"\bSaint\b", "St.", s, flags=re.I)
    s = re.sub(r"\bVermillion\b", "Vermilion", s, flags=re.I)
    return re.sub(r"[^a-z]", "", s.lower())


def fetch(cfg, since, until):
    terms, parishes = cfg.get("terms", []), cfg.get("parishes", [])
    d = c.run_json(SCRIPT, ["--json"], timeout=180)
    want = {place(p): p for p in parishes}
    items, small = [], 0
    for r in d.get("notices", []):
        text = "%s %s %s" % (r.get("number"), r.get("applicant"), r.get("project"))
        matched = ["term %r" % t for t in c.matches(text, terms)]
        in_parish = place(r.get("parish")) in want
        if not matched and not in_parish:
            continue
        if not matched and SMALL_WORK.search(r.get("project") or ""):
            small += 1
            continue
        if in_parish:
            matched.append("parish %s" % want[place(r.get("parish"))])
        it = {"key": "%s|%s" % (r["number"], r.get("notice_date")), "date": r.get("notice_date") or "",
              "title": "%s %s: %s, %s (%s)" % (r.get("section"), r["number"], r.get("applicant") or "?", r.get("project") or "?",
                                               r.get("parish") or "parish not given"),
              "url": r.get("notice_url") or r.get("permit_url") or d.get("source"),
              "flag": "public notice", "match": matched,
              "fields": {"comments until": r.get("comments_until"), "permit record": r.get("permit_url"),
                         "comment form": r.get("comment_url") or ("by email, see the notice" if r.get("comment_by_email") else None)},
              "track": {"applicant": r.get("applicant"), "project": r.get("project"), "parish": r.get("parish"),
                        "comments_until": r.get("comments_until")}}
        if r.get("comments_until"):
            it["deadline"] = {"date": r["comments_until"], "what": "OCM comment deadline, %s" % r["number"]}
        items.append(it)
    checked = ["%d notices on the page (updated %s)" % (len(d.get("notices", [])), d.get("last_updated") or "?")]
    if small:
        checked.append("%d small residential notice(s) in watched parishes not listed (bulkhead, pier, dock, camp); "
                       "add a term to follow one" % small)
    gaps = ["%d paragraph(s) on the page could not be parsed" % d["unparsed_paragraphs"]] if d.get("unparsed_paragraphs") else []
    return {"items": items, "checked": checked, "gaps": gaps}
