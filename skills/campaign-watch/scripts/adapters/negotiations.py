"""Confidential economic-development negotiation notices (R.S. 44:22 LED, 44:22.1 ports, 44:22.2
parishes and municipalities) on louisianapublicnotice.com, via led-project-signals/negotiation_notices.py."""
from . import common as c

NAME = "negotiations"
# Statewide and few (15 LED determinations from March 2025 to November 2026), and an LED notice
# names no parish or company, so every watch reads them all; terms and parishes only mark matches.
NEEDS = ()
INPUTS = ()
COMPLETE = False
REPLAYABLE = True  # the site's archive holds three years of notices by publication date
SUMMARY = ("Official-journal notices that LED, a port or a parish/municipality made a negotiation's records "
           "confidential (R.S. 44:22, 44:22.1, 44:22.2): code name, determination date, papers; plus minutes and "
           "agendas citing those sections")

SCRIPT = "led-project-signals/negotiation_notices.py"


def fetch(cfg, since, until):
    marks = list(cfg.get("terms", [])) + list(cfg.get("parishes", []))
    args = ["search", "--since", since.isoformat(), "--until", until.isoformat(), "--json"]
    for m in marks:
        args += ["--match", m]
    d = c.run_json(SCRIPT, args, timeout=600)
    items = []
    for g in d.get("determinations", []):
        named = g.get("project") or g.get("counterparty")
        label = named or g.get("summary") or "?"
        lag = g.get("days_to_first_seen")
        late = lag is not None and lag > g.get("notice_days", 10)
        items.append({
            "key": "det|" + g["key"],
            "date": g.get("first_published") or "",
            "title": ("R.S. %s: %s made the records of %s confidential on %s%s" % (
                g["statute"], g.get("body") or "body not parsed", named, g.get("determined") or "?",
                " (renewal)" if g.get("renewal") else "") if named else
                "R.S. %s: %s confidentiality determination of %s%s, no code name: %s" % (
                g["statute"], g.get("body") or "body not parsed", g.get("determined") or "?",
                " (renewal)" if g.get("renewal") else "", label[:140])),
            "url": g.get("url") or d.get("source"),
            "flag": "confidential negotiation",
            "match": ["term or parish %r" % m for m in g.get("match", [])],
            "fields": {"papers": ", ".join(g.get("papers", [])), "copies": len(g.get("notice_ids", [])),
                       "confidential no later than": g.get("confidential_until_at_most"),
                       "first seen on the site": ("%d days after the determination (statute: %d)" % (lag, g["notice_days"])
                                                  if late else None),
                       "general information": g.get("summary") if named else None},
            # Further copies in more papers are not news; a changed reading of the same notice is.
            "track": {"body": g.get("body"), "label": label, "renewal": g.get("renewal")},
        })
    for m in d.get("mentions", []):
        items.append({
            "key": "mention|%s" % m["notice_id"],
            "date": m.get("published") or "",
            "title": "R.S. %s cited in %s: %s" % (m["statute"], m.get("paper"), m.get("excerpt")),
            "url": m.get("url"),
            "flag": "mention in minutes or agenda",
            "match": ["term or parish %r" % x for x in m.get("match", [])],
            "track": {"statute": m["statute"]},
        })
    checked = list(d.get("read", [])) + ["%d determination(s), %d mention(s)" % (
        len(d.get("determinations", [])), len(d.get("mentions", [])))]
    return {"items": items, "checked": checked, "gaps": d.get("gaps", [])}
