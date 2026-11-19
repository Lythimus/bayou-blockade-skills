"""Parish council and planning/zoning agenda items in watched parishes (parish-council-agendas alerts)."""
import datetime as dt
import hashlib
import json
import re

from . import common as c

NAME = "parish-agendas"
NEEDS = ("parishes",)
INPUTS = ("parishes", "terms")  # config keys whose change alters what fetch returns
COMPLETE = False
REPLAYABLE = True
SUMMARY = ("Parish council and planning/zoning agenda items in watched parishes that hit a land-use, industrial, "
           "property or incentive category or name a term; action, outcome and hearing-date changes are reported")

SCRIPT = "parish-council-agendas/agendas.py"
REGISTRY = c.SKILLS / "parish-council-agendas" / "parishes.json"
AHEAD_DAYS = 45  # agendas post a few days to two weeks ahead; upcoming meetings are the point


def registry_key(parish, reg):
    """Watch parishes are written as LDEQ writes them ("St. Charles"); the registry keys are slugs."""
    key = c.slug(parish)
    if key in reg:
        return key
    for k, v in reg.items():
        if c.slug(v.get("name", "")).startswith(key + "-parish") or c.slug(v.get("name", "")) == key:
            return k
    return None


def item_key(h):
    """Stable within a meeting. Legistar council lines carry a matter file; commission lines and every
    AgendaCenter line carry neither a file nor a stable number, so the normalised title stands in.
    The meeting id stays in the key so a matter's return on a later agenda is reported as new."""
    ident = h.get("matter_file") or "t" + hashlib.sha1(" ".join((h.get("title") or "").lower().split()).encode()).hexdigest()[:12]
    return "%s|%s|%s" % (h.get("parish"), h.get("meeting_id"), ident)


def item(h, terms, pname, today):
    title = " ".join((h.get("title") or "").split())
    matched = c.matches("%s %s" % (h.get("matter_file") or "", title), terms)
    cats = [k for k in (h.get("categories") or {}) if k != "custom"]
    it = {"key": item_key(h), "date": h.get("date") or "",
          "title": "%s, %s%s: %s" % (pname, h.get("body") or "?", " item %s" % h["item_no"] if h.get("item_no") else "",
                                     title[:300] + ("…" if len(title) > 300 else "")),
          "url": h.get("url") or "", "flag": ", ".join(cats) or ("term" if matched else ""),
          "match": ["term %r" % t for t in matched] + ["category %s (%s)" % (k, h["categories"][k]) for k in cats],
          "fields": {"section": h.get("section"), "matter": h.get("matter_file"), "action": h.get("action"),
                     "outcome": h.get("outcome"), "public hearing": h.get("hearing_date"),
                     "attachments": len(h.get("attachments") or []) or None,
                     "text": "OCR; check the PDF before quoting" if h.get("ocr") else None},
          "track": {"title": title, "action": h.get("action") or "", "outcome": h.get("outcome") or "",
                    "hearing": h.get("hearing_date") or ""}}
    heard = c.written_date(h.get("hearing_date"))
    if heard:
        it["deadline"] = {"date": heard, "what": "public hearing, %s %s" % (pname, h.get("body") or "")}
    elif (h.get("date") or "") >= today:
        it["deadline"] = {"date": h["date"], "what": "%s %s meeting with this item on the agenda" % (pname, h.get("body") or "")}
    return it


def fetch(cfg, since, until):
    reg = json.loads(REGISTRY.read_text())["parishes"]
    terms = cfg.get("terms", [])
    opts = (cfg.get("options") or {}).get(NAME) or {}
    today = dt.date.today()
    end = until + dt.timedelta(days=AHEAD_DAYS) if until >= today else until
    extra = []
    for cat in opts.get("categories") or []:
        extra += ["--category", cat]
    for t in terms:
        # agendas.py treats --term as a regex; match the term as plain text, any run of spaces.
        extra += ["--term", r"\s+".join(map(re.escape, t.split()))]
    items, checked, gaps, read = [], [], [], 0
    for parish in cfg.get("parishes", []):
        key = registry_key(parish, reg)
        if key is None:
            gaps.append("%s: no agenda source registered in parish-council-agendas" % parish)
            continue
        entry = reg[key]
        if entry.get("status") != "verified":
            gaps.append("%s: agenda source %s (%s)" % (parish, entry.get("status"), (entry.get("note") or "no note")[:200]))
            continue
        args = ["alerts", key, "--since", since.isoformat(), "--until", end.isoformat(), "--json"] + extra
        try:
            hits, err = c.run_json(SCRIPT, args, guard_codes=(2,), guard_text=r"would download", with_stderr=True)
        except c.GuardStop as e:
            gaps.append("%s: download guard (%s); run `agendas.py alerts %s --since %s --yes` once to fill the cache"
                        % (parish, e, key, since))
            continue
        except Exception as e:  # one parish's outage must not hide the others
            gaps.append("%s: %s" % (parish, e))
            continue
        read += 1
        pname = entry.get("name", parish)
        items += [item(h, terms, pname, today.isoformat()) for h in hits]
        waiting = []
        for line in err.splitlines():
            if not line.startswith("gap: "):
                continue
            g = line[5:]
            # A meeting on the calendar with no agenda yet is the normal state a week out, not a failure.
            (waiting if g.endswith("no agenda posted yet") else gaps).append(g)
        checked.append("%s %s to %s: %d item(s)" % (pname, since, end, len(hits)))
        if waiting:
            checked.append("on the calendar, no agenda posted yet: " + "; ".join(w.split(": ")[0] for w in waiting))
    if cfg.get("parishes") and not read:
        raise RuntimeError("no watched parish could be read: " + "; ".join(gaps))
    return {"items": items, "checked": checked, "gaps": gaps}
