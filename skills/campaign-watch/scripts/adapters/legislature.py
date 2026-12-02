"""Louisiana Legislature: status changes on watched bills, and upcoming committee agendas that
name a watched bill or term."""
import datetime as dt
import re

from . import common as c

NAME = "legislature"
NEEDS = ("bills", "terms")
INPUTS = ("bills", "terms")
COMPLETE = False
# Bill pages show only the current status and ByCmte lists only upcoming meetings, so a past
# window can't be rebuilt.
REPLAYABLE = False
SUMMARY = ("Legislature: each watched bill's status and latest action (changes reported), and upcoming "
           "committee agendas naming a watched bill or term, with the agenda's testimony instructions")

SCRIPT = "la-legislature/legis.py"


def session_year(code):
    m = re.match(r"(\d{2})", code or "")
    return 2000 + int(m.group(1)) if m else dt.date.today().year


def history_date(mmdd, year):
    """History rows print '05/19'; the year comes from the session code."""
    try:
        return dt.date(year, *map(int, mmdd.split("/")[:2])).isoformat()
    except (ValueError, TypeError):
        return ""


def meeting_date(when, today=None):
    """ByCmte prints 'Thu 12/10 3:00 p.m.' with no year: take the nearest date on or after
    today minus a week, since the list holds only upcoming meetings."""
    today = today or dt.date.today()
    m = re.search(r"(\d{1,2})/(\d{1,2})", when or "")
    if not m:
        return ""
    for year in (today.year, today.year + 1):
        try:
            d = dt.date(year, int(m.group(1)), int(m.group(2)))
        except ValueError:
            continue
        if d >= today - dt.timedelta(days=7):
            return d.isoformat()
    return ""


def parse_bill_entry(entry):
    """'HB5' (legis.py's default session) or '27RS:HB5'."""
    if ":" in entry:
        session, inst = entry.split(":", 1)
        return session.strip().upper(), inst.strip().upper().replace(" ", "")
    return "", entry.strip().upper().replace(" ", "")


def fetch(cfg, since, until):
    items, checked, gaps = [], [], []
    bills = [parse_bill_entry(b) for b in cfg.get("bills", [])]
    for session, inst in bills:
        args = ["bill", inst, "--json"] + (["--session", session] if session else [])
        try:
            b = c.run_json(SCRIPT, args, timeout=180)
        except RuntimeError as e:
            gaps.append("%s %s not read: %s" % (session or "default session", inst, e))
            continue
        code = b.get("session_code") or session
        last = (b.get("history") or [{}])[0]
        when = history_date(last.get("date", ""), session_year(code))
        items.append({
            "key": "bill|%s|%s" % (code, inst),
            "date": when,
            "title": "%s (%s) by %s: %s" % (inst, code, b.get("author") or "?", b.get("status") or "no status"),
            "url": b.get("url") or "",
            "fields": {"latest action": " ".join(x for x in (last.get("date"), last.get("chamber"), last.get("action")) if x),
                       "title": b.get("title"), "votes on file": len(b.get("votes") or [])},
            "track": {"status": b.get("status"), "latest": last.get("action"), "latest_date": last.get("date"),
                      "documents": len(b.get("documents") or [])},
        })
    checked.append("%d watched bill page(s)" % len(bills))

    terms = cfg.get("terms", [])
    if terms or bills:
        args = ["agendas", "--json"] + (["--terms"] + terms if terms else []) + (["--bills"] + [i for _, i in bills] if bills else [])
        try:
            j = c.run_json(SCRIPT, args, timeout=600)
        except RuntimeError as e:
            gaps.append("committee agendas not read: %s" % e)
            j = {"meetings": []}
        gaps += j.get("gaps", [])
        for m in j.get("meetings", []):
            if not m.get("items"):
                continue
            day = meeting_date(m.get("when"))
            names = ", ".join("%s%s" % (it["instrument"], " [%s]" % "; ".join(it["match"]) if it.get("match") else "")
                              for it in m["items"])
            it = {
                "key": "agenda|%s" % m["agenda"].rsplit("=", 1)[-1],
                "date": day,
                "title": "%s %s, %s (%s): %s" % (m.get("chamber", "").replace(" Committee Meetings", ""),
                                               m.get("committee", ""), m.get("when", ""), m.get("where", ""), names),
                "url": m["agenda"],
                "match": sorted({t for x in m["items"] for t in x.get("match", []) if t != "bill"}),
                "fields": {"meeting state": m.get("state"), "testimony": m.get("testimony")},
                "track": {"items": [x["instrument"] for x in m["items"]], "state": m.get("state"), "when": m.get("when")},
            }
            if day:
                it["deadline"] = {"date": day, "what": "committee hearing; written testimony usually due hours before "
                                                      "(see the agenda's instructions)"}
            items.append(it)
        checked.append("%d upcoming committee agenda(s) on ByCmte.aspx" % len(j.get("meetings", [])))
    return {"items": items, "checked": checked, "gaps": gaps}
