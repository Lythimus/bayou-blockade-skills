"""Newly registered LDEQ Agency Interests in watched parishes, and AIs named for a watched term."""
import re

from . import common as c

NAME = "ldeq-ai"
NEEDS = ("parishes", "terms")
INPUTS = ("parishes", "terms")  # config keys whose change alters what fetch returns
COMPLETE = True
REPLAYABLE = False
SUMMARY = "Every LDEQ Agency Interest in each watched parish, plus AIs whose name matches a term statewide; a new AI is often a new facility's first trace"

URL = "https://edms.deq.louisiana.gov/edmsv2/aiSearch/filter"
EDMS_AI = "https://edms.deq.louisiana.gov/edmsv2/"
MAX_ROWS = 20000
# The list includes licensed individuals and private homes; they are dropped before storage.
PRIVATE_TYPES = re.compile(r"personnel", re.I)
PRIVATE_NAMES = re.compile(r"^\s*residence\b", re.I)


def query(keyword, parishes, fuzzy, rows):
    body = {"filter": {"keywordSearchType": "Name", "fuzzyMatch": fuzzy, "keyword": keyword},
            "refinerFilter": {"regions": [], "regionIds": [], "parishes": parishes, "cities": [], "typeNames": [],
                              "typeCodes": []},
            "start": 0, "rows": rows, "sort": "name", "asc": True, "highlight": False}
    return c.post_json(URL, body, timeout=240)


def private(d):
    return bool(PRIVATE_TYPES.search(d.get("typeName") or "") or PRIVATE_NAMES.search(d.get("name") or ""))


def item(d, why):
    return {"key": str(d["id"]), "date": "",
            "title": "AI %s %s (%s, %s)" % (d["id"], re.sub(r"<[^>]+>", "", d.get("name") or ""),
                                            d.get("typeName") or "type not given", d.get("parish") or "parish not given"),
            "url": EDMS_AI, "flag": "", "match": [why],
            "fields": {"city": d.get("city"), "physical address": d.get("physicalAddress")},
            "track": {"name": re.sub(r"<[^>]+>", "", d.get("name") or ""), "type": d.get("typeName"),
                      "parish": d.get("parish")}}


def fetch(cfg, since, until):
    items, checked, gaps, context = [], [], [], []
    for parish in cfg.get("parishes", []):
        j = query("", [parish], False, MAX_ROWS)
        rows = j.get("data", [])
        if not rows:
            # The parish refiner is case-sensitive and silent: "PLAQUEMINES" returns 0.
            raise RuntimeError("no AIs returned for parish %r; check its spelling and capitals (e.g. 'St. Charles')" % parish)
        if j.get("total", 0) > len(rows):
            gaps.append("%s: %d AIs, only %d read" % (parish, j["total"], len(rows)))
        kept = [d for d in rows if not private(d)]
        checked.append("%s: %d AIs (%d individuals or residences left out)" % (parish, len(rows), len(rows) - len(kept)))
        items += [item(d, "parish %s" % parish) for d in kept]
        newest = sorted(kept, key=lambda d: int(d["id"]), reverse=True)[:10]
        context.append("%s, ten highest AI numbers (no registration date is published): %s" % (
            parish, "; ".join("%s %s" % (d["id"], re.sub(r"<[^>]+>", "", d["name"])[:60]) for d in newest)))
    for term in cfg.get("terms", []):
        j = query('"%s"' % term, [], False, 500)
        rows = [d for d in j.get("data", []) if not private(d)]
        checked.append("name %r statewide: %d AIs" % (term, len(rows)))
        items += [item(d, "name %r" % term) for d in rows]
    return {"items": items, "checked": checked, "gaps": gaps, "context": context}
