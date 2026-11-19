"""LED sources, read through led-project-signals/led.py --json."""
import hashlib
import json
import time
from types import SimpleNamespace

from . import common as c

SCRIPT = "led-project-signals/led.py"


def _sites(cfg, since, until):
    args = ["sites", "--details", "--json"]
    for p in cfg.get("parishes", []):
        args += ["--parish", p]
    rows = c.run_json(SCRIPT, args)
    items = []
    for r in rows:
        files = sorted("%s (%s KB, %s)" % (f["name"], f["size_kb"], f["posted"]) for f in r.get("files", []))
        flag = "" if r.get("available") else "site unavailable"
        items.append({
            "key": str(r["id"]), "date": r.get("modified") or "",
            "title": "%s, %s Parish, %s acres%s" % (r.get("name"), r.get("parish"), r.get("acres"),
                                                   "" if r.get("available") else " — marked unavailable"),
            "url": r["url"], "flag": flag, "match": ["parish %s" % r.get("parish")],
            "fields": {"files": len(files), "for sale": r.get("for_sale"), "for lease": r.get("for_lease"),
                       "price": r.get("sale_price"), "comment": (r.get("comment") or "").strip()[:200]},
            # The listing's modified date changes in bulk edits, so it is shown, not tracked.
            "track": {"available": r.get("available"), "certified": r.get("certified"), "name": r.get("name"),
                      "acres_available": r.get("acres_available"), "for_sale": r.get("for_sale"),
                      "for_lease": r.get("for_lease"), "comment": (r.get("comment") or "").strip(),
                      "files": hashlib.sha1(json.dumps(files).encode()).hexdigest()[:12], "file_count": len(files)},
        })
    scope = ", ".join(cfg.get("parishes", [])) or "all of Louisiana"
    return {"items": items, "checked": ["%d Certified Sites in %s, each listing read" % (len(items), scope)], "gaps": []}


def _docs(cfg, since, until):
    j = c.run_json(SCRIPT, ["docs", "--json"])
    items = [{"key": d["url"], "date": (d["uploaded"] + "-01") if d.get("uploaded") else "",
              "title": "%s: %s" % (d["page"], d["file"]), "url": d["url"], "flag": "",
              "match": c.matches(d["file"].replace("-", " ").replace("_", " "), cfg.get("terms", [])),
              "track": {"page": d["page"]}} for d in j["docs"]]
    if not items:
        raise RuntimeError("no document links found on any LED page; the page layout may have changed")
    pages = sorted({d["page"] for d in j["docs"]})
    return {"items": items, "checked": ["%d document links on %s" % (len(items), ", ".join(pages))], "gaps": j["gaps"]}


def _news(cfg, since, until):
    rows = c.run_json(SCRIPT, ["news", "--since", since.isoformat(), "--until", until.isoformat(), "--json"])
    keys = {c.slug(x): x for x in cfg.get("terms", []) + cfg.get("parishes", []) if c.slug(x)}
    items = []
    for r in rows:
        hit = [label for k, label in keys.items() if k in r["url"].lower()]
        if hit:
            items.append({"key": r["url"], "date": r["lastmod"], "title": r["title"], "url": r["url"], "flag": "",
                          "match": hit, "track": {"title": r["title"]}})
    return {"items": items, "checked": ["%d LED news releases updated in the window, %d naming a term or parish"
                                        % (len(rows), len(items))], "gaps": []}


def _contracts(cfg, since, until):
    rows = c.run_json(SCRIPT, ["contracts", "--json"])
    items = []
    for r in rows:
        def iso(s):
            try:
                return time.strftime("%Y-%m-%d", time.strptime(s, "%m/%d/%Y"))
            except ValueError:
                return ""
        items.append({"key": "%s|%s|%s" % (r["contractor"], r["begin"], r["amount"]), "date": iso(r["begin"]),
                      "title": "%s — %s %s, %s to %s (%s)" % (r["contractor"], r["type"], r["amount"], r["begin"], r["end"], r["agency"]),
                      "url": "https://checkbook.la.gov/contracts/contractSearch.cfm", "flag": "",
                      "match": c.matches(r["contractor"], cfg.get("terms", [])),
                      "track": {"end": r["end"], "type": r["type"]}})
    return {"items": items, "checked": ["%d LED contracts on LaTrac" % len(items)], "gaps": []}


SOURCES = [
    SimpleNamespace(NAME="led-sites", NEEDS=(), INPUTS=("parishes",), COMPLETE=True, REPLAYABLE=False, fetch=_sites,
                    SUMMARY="LED Certified Sites in watched parishes (all Louisiana if none): availability, comment and due-diligence file list"),
    SimpleNamespace(NAME="led-docs", NEEDS=(), INPUTS=(), COMPLETE=True, REPLAYABLE=False, fetch=_docs,
                    SUMMARY="Documents linked on LED's LEDC, BCI, FastSites, Certified Sites, reports and rules pages"),
    SimpleNamespace(NAME="led-news", NEEDS=("terms", "parishes"), INPUTS=("terms", "parishes"), COMPLETE=False, REPLAYABLE=True, fetch=_news,
                    SUMMARY="LED news releases updated in the window whose URL names a term or watched parish"),
    SimpleNamespace(NAME="led-contracts", NEEDS=(), INPUTS=(), COMPLETE=True, REPLAYABLE=False, fetch=_contracts,
                    SUMMARY="LED cooperative agreements and other contracts on LaTrac (checkbook.la.gov)"),
]
