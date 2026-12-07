"""OCM semi-monthly coastal use permit status reports (la-coastal-use-permits ocm_status.py)."""
import datetime as dt
import re

from . import common as c
from .ocm import place

NAME = "ocm-status"
NEEDS = ("parishes", "terms")
INPUTS = ("parishes", "terms")
COMPLETE = False  # each report covers a half-month; older reports fall out of the window
REPLAYABLE = True  # issued reports stay on the index, so a past window can be re-read
SUMMARY = ("OCM status reports: CUPs issued, not required or withdrawn, and local-concern applications, in watched "
           "parishes or naming a term (scanned 2026 reports are OCRed); pending state-concern applications are not listed")

SCRIPT = "la-coastal-use-permits/ocm_status.py"
# Local-concern rows are mostly homeowners, and the report gives no project text to filter on. A
# parish-only match on a "SURNAME, GIVEN" applicant is counted, not listed; a term match lists it.
BUSINESS = re.compile(r"\b(LLC|L\.L\.C|INC|CORP\w*|CO|COMPANY|LP|L\.P|LTD|GROUP|PARISH|DISTRICT|AUTHORITY|BOARD|"
                      r"COMMISSION|DEPARTMENT|GOVERNMENT|CITY|TOWN|VILLAGE|PORT|STATE|CPRA|DOTD|ENERGY|PIPELINE|"
                      r"PARTNERS|HOLDINGS|TRUST|ESTATE|FARMS?|MARINE|SERVICES)\b", re.I)
PERSON = re.compile(r"^[A-Z][A-Z' .-]+,\s*[A-Z]")


def private_person(applicant):
    return bool(PERSON.match(applicant or "")) and not BUSINESS.search(applicant or "")


def issued(row):
    """The date a row became public: the report's own date, else the day after its period closed."""
    if row.get("report_date"):
        return row["report_date"]
    end = row.get("period_end")
    return (dt.date.fromisoformat(end) + dt.timedelta(days=1)).isoformat() if end else ""


def fetch(cfg, since, until):
    terms, parishes = cfg.get("terms", []), cfg.get("parishes", [])
    # Reports are issued after their period closes, so read periods from half a month before `since`.
    lo = (since - dt.timedelta(days=20)).isoformat()
    d = c.run_json(SCRIPT, ["search", "--from", lo, "--to", until.isoformat(), "--json"], timeout=1800)
    want = {place(p): p for p in parishes}
    best, small = {}, set()
    for r in d.get("rows", []):
        day = issued(r)
        if not (since.isoformat() <= day <= until.isoformat()):
            continue
        text = "%s %s" % (r["cup"], r.get("applicant"))
        matched = ["term %r" % t for t in c.matches(text, terms)]
        in_parish = next((want[k] for k in want if k and k in place(r.get("parish"))), None)
        if not matched and not in_parish:
            continue
        if not matched and private_person(r.get("applicant")):
            small.add(r["cup"])
            continue
        if in_parish:
            matched.append("parish %s" % in_parish)
        prev = best.get(r["cup"])
        if prev is None or day >= issued(prev[0]):
            best[r["cup"]] = (r, matched)
    items = []
    for cup, (r, matched) in sorted(best.items(), key=lambda kv: issued(kv[1][0]), reverse=True):
        status = r.get("status") or r.get("section")
        items.append({
            "key": cup, "date": r.get("date") or r.get("period_end") or "",
            "title": "CUP %s: %s (%s), %s" % (cup, r.get("applicant") or "applicant not read", r.get("parish") or "?", status),
            "url": r.get("url") or d.get("source"), "flag": r.get("section"), "match": matched,
            "fields": {"Corps": r.get("corps"), "report": "%s, period %s to %s" % (r.get("report"), r.get("period_start"),
                                                                                  r.get("period_end")),
                       "text": "OCR" if r.get("method") == "ocr" else None, "withdrawn": r.get("date") or None},
            "track": {"status": status, "corps": r.get("corps"), "applicant": r.get("applicant")}})
    cov = d.get("coverage", {})
    checked = ["%d report(s), periods %s to %s" % (cov.get("reports", 0), cov.get("first_period_start"), cov.get("last_period_end"))]
    if small:
        checked.append("%d local-concern or decided row(s) for private individuals in watched parishes not listed; "
                       "add a term to follow one" % len(small))
    gaps = list(d.get("gaps", []))
    gaps += ["no report for %s" % p for p in cov.get("missing_periods", [])]
    gaps += ["OCR passes disagree: %s" % x for x in (d.get("ocr_check") or {}).get("disagreements", [])]
    return {"items": items, "checked": checked, "gaps": gaps, "context": [d.get("scope", "")]}
