"""LPSC dockets the watch follows by docketId: status, parties and synopsis, and each new filing
(lpsc-dockets lpsc_docket.py). New dockets can't be discovered: the portal's searches are broken."""
import hashlib
import re

from . import common as c

NAME = "lpsc"
NEEDS = ("dockets",)
INPUTS = ("dockets",)
COMPLETE = False
REPLAYABLE = True  # the filing list keeps every filing with its filed date
SUMMARY = ("LPSC dockets followed by docketId: status, parties and synopsis changes, and each filing in the window "
           "(orders and rulings flagged; sealed files counted)")

SCRIPT = "lpsc-dockets/lpsc_docket.py"
ORDER = re.compile(r"\b(order|ruling|directive|notice of (?:hearing|status conference|proposed)|procedural schedule|"
                   r"scheduling)\b", re.I)
COMMENT = re.compile(r"opportunity to comment|public comment", re.I)
# The LPSC Official Bulletin listing is the docket's public notice; interventions follow it.
BULLETIN = re.compile(r"^\s*bulletin\s*#?\s*\d+", re.I)
# What the ALJ or Commission issues, as opposed to a party's motion that names a ruling it wants.
ISSUED = re.compile(r"issued by (?:the )?(?:chief )?(?:alj|administrative law judge|commission)\b", re.I)
MOTION = re.compile(r"\bmotion\b", re.I)
TESTIMONY = re.compile(r"\btestimony\b", re.I)
BRIEF = re.compile(r"\bbrief\b", re.I)


def flag(f):
    text = f.get("description") or ""
    if COMMENT.search(text):
        return "comment opportunity"
    if BULLETIN.search(text):
        return "official bulletin notice"
    if (f.get("type") == "Order" or ISSUED.search(text) or re.match(r"\s*(?:ruling|order)\b", text, re.I)
            or (ORDER.search(text) and not MOTION.search(text))):
        return "order or ruling"
    if MOTION.search(text):
        return ""
    if TESTIMONY.search(text):
        return "testimony"
    if BRIEF.search(text):
        return "brief"
    return ""


def opened(mmddyyyy):
    m = re.match(r"(\d{2})/(\d{2})/(\d{4})", mmddyyyy or "")
    return "%s-%s-%s" % (m.group(3), m.group(1), m.group(2)) if m else ""


def fetch(cfg, since, until):
    items, checked, gaps = [], [], []
    ok = 0
    for did in cfg.get("dockets", []):
        try:
            info = c.run_json(SCRIPT, ["info", did, "--json"], timeout=180)
            docs = c.run_json(SCRIPT, ["docs", did, "--json"], timeout=300)
        except RuntimeError as e:
            gaps.append("docketId %s not read: %s" % (did, e))
            continue
        ok += 1
        num = info.get("docket_number") or "docketId %s" % did
        parties = sorted(p.strip() for p in (info.get("companies_involved") or "").split(" , ") if p.strip())
        day = opened(info.get("date_opened"))
        # The docket item is current state; on a replay it is left out when the docket didn't exist yet.
        if day <= until.isoformat():
            items.append({
                "key": "docket|%s" % did, "date": day,
                "title": "%s (LPSC): %s %s" % (num, info.get("description") or "", info.get("synopsis") or ""),
                "url": info.get("url"),
                "fields": {"status": info.get("status"), "parties": ", ".join(parties)},
                # A new intervenor or a status change (Open to Closed) is news.
                "track": {"status": info.get("status"), "synopsis": info.get("synopsis"), "parties": parties},
            })
        filings = docs.get("filings", [])
        inwin = [f for f in filings if since.isoformat() <= (f.get("date") or "") <= until.isoformat()]
        for f in inwin:
            files = f.get("files", [])
            names = sorted(x["name"] for x in files)
            it = {
                "key": "filing|%s|%s" % (did, f["id"]), "date": f.get("date") or "",
                "title": "%s %s: %s" % (num, f.get("type") or "Filing", f.get("description") or ""),
                "url": info.get("url"),
                "fields": {"files": len(files), "MB": round(sum(x.get("size") or 0 for x in files) / 1e6, 1),
                           "sealed files": sum(1 for x in files if x.get("sealed")) or None},
                "track": {"type": f.get("type"), "files": hashlib.sha1("\n".join(names).encode()).hexdigest()[:12]},
            }
            if flag(f):
                it["flag"] = flag(f)
            items.append(it)
        checked.append("%s: %d filings, %d in the window" % (num, len(filings), len(inwin)))
        gaps += ["%s: %s" % (num, g) for g in docs.get("gaps") or []]
    if cfg.get("dockets") and not ok:
        raise RuntimeError("; ".join(gaps) or "no docket read")
    return {"items": items, "checked": checked, "gaps": gaps}
