#!/usr/bin/env python3
"""Confidential economic-development negotiation notices (R.S. 44:22, 44:22.1, 44:22.2) on
louisianapublicnotice.com, the Louisiana Press Association's statewide database of newspaper
legal notices.

  negotiation_notices.py search [--since D] [--until D] [--match TEXT ...] [--json]

When LED's secretary (44:22), a port's chief executive (44:22.1) or a parish president or mayor
(44:22.2) makes a negotiation's records confidential, a notice with the determination date and
some general information must run in the body's official journal. Those notices are often the
first public trace of a project, under a code name ("Project Comet").

The site answers a JSON POST: `/` holds the last 30 days, `/search/archived-notices` the three
years before. Its keyword search matches whole words with no stemming, so three keywords
(confidential, negotiation, negotiations) are run on each endpoint the window touches, and every
notice is classified here. The database also carries notices about private people (sex-offender
registrations, divorce and succession warnings); anything that doesn't cite 44:22 is dropped in
memory, nothing raw is cached, and output is copied through an allowlist.

Two kinds of hit:
  determination  a short notice saying an official determined that a negotiation's records are
                 confidential. Grouped across papers and days: one per body, determination date
                 and project.
  mention        minutes, agendas or resolutions that cite 44:22.x (a later or indirect trace);
                 only a short excerpt around the citation is kept.

Exit 1 when the site can't be read. Standard library only, Python 3.9+.
"""
import argparse
import datetime as dt
import html
import json
import re
import sys
import urllib.request

SITE = "https://louisianapublicnotice.com"
ENDPOINTS = {"current": SITE + "/", "archive": SITE + "/search/archived-notices"}
UA = "Mozilla/5.0 (bayou-led-project-signals)"
# Whole-word, unstemmed search: "negotiation" misses "negotiations". Measured 2026-12-06 over the
# archive: confidential 127, negotiation 115, negotiations 20 of 129 notices citing 44:22.x
# alongside "negotiat"; the three together find all 129.
KEYWORDS = ("confidential", "negotiation", "negotiations")
PAGE = 500
MAX_PAGES = 20
CITE = re.compile(r"44\s*:\s*22(?:\.([12]))?(?![\d.]*\d)")
STATUTE = {None: "44:22", "1": "44:22.1", "2": "44:22.2"}
NOTICE_DAYS = {"44:22": 10, "44:22.1": 10, "44:22.2": 5}
WHO = {"44:22": "LED secretary", "44:22.1": "port chief executive", "44:22.2": "parish president or mayor"}
# A determination notice is a paragraph; minutes and resolutions that cite the statute run longer.
SHORT = 2000
PROCEEDINGS = re.compile(r"^\W*(minutes|official proceedings|proceedings|regular meeting|special meeting|"
                         r"resolution|agenda|ordinance)\b|agenda items|executive session|called to order", re.I)
MONTHS = ("January|February|March|April|May|June|July|August|September|October|November|December")
LONG_DATE = re.compile(r"\b(%s)\s+(\d{1,2}),?\s+(\d{4})" % MONTHS)
PROJECT = re.compile(r"\bProject\s+(?!area\b|is\b|impacting\b|involving\b)([A-Z][\w'-]*(?:\s+[A-Z][\w'-]*)?)")
COUNTERPARTY = re.compile(r"\bnegotiations? between the \w+ and ([A-Z][^;()]{2,80}?),?\s+(?:regarding|for|concerning|to)\b")
BODY_PAREN = re.compile(r"\bof (?:the )?([A-Z][^,()]{3,90}?)\s*\((?:the )?[A-Z][a-z]+\)")
LOCAL = re.compile(r"\b((?:Parish|City|Town|Village) of [A-Z][\w.' -]{2,40}?|[A-Z][\w.' -]{2,30}? Parish)"
                   r"(?=[,\s(]|$)")
RENEWAL = re.compile(r"continue to remain confidential|remain(?:ed|s)? ongoing|new determination|renew|extend", re.I)


def norm(text):
    return re.sub(r"\s+", " ", html.unescape(text or "")).strip()


def long_date(text):
    m = LONG_DATE.search(text or "")
    if not m:
        return ""
    try:
        return dt.datetime.strptime("%s %s %s" % m.groups(), "%B %d %Y").date().isoformat()
    except ValueError:
        return ""


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")


def add_months(d, n):
    y, m = divmod(d.month - 1 + n, 12)
    y += d.year
    m += 1
    last = [31, 29 if y % 4 == 0 and (y % 100 or y % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]
    return dt.date(y, m, min(d.day, last))


# ---------- the site ----------

def post(url, body):
    req = urllib.request.Request(url, json.dumps(body).encode(), {
        "Accept": "application/hal+json", "Content-Type": "application/json", "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=120) as r:
        d = json.loads(r.read())
    return (d.get("_embedded") or {}).get("notices") or []


def edge(endpoint, order):
    """Newest or oldest publication date an endpoint holds; also the liveness check."""
    rows = post(ENDPOINTS[endpoint], {"limit": 1, "sort-by": order})
    if not rows:
        raise RuntimeError("%s endpoint returned no notices at all; the site or its search changed" % endpoint)
    return rows[0].get("date") or ""


def sweep(endpoint, since, until, gaps):
    """Every notice the three keywords find on one endpoint in the window, by id."""
    out = {}
    for kw in KEYWORDS:
        for page in range(MAX_PAGES):
            rows = post(ENDPOINTS[endpoint], {"keywords": kw, "limit": PAGE, "offset": page * PAGE,
                                              "sort-by": "Newest", "date-range--start-date": since,
                                              "date-range--end-date": until})
            for r in rows:
                out[r.get("id")] = r
            # totalCount is unreliable (0 on some queries that return rows), so page until a short page.
            if len(rows) < PAGE:
                break
        else:
            gaps.append("%s search for %r stopped at %d notices; narrow the window" % (endpoint, kw, MAX_PAGES * PAGE))
    return out


def fetch(since, until):
    """Raw rows (held in memory only) plus the endpoints read and any coverage gaps."""
    gaps, read = [], []
    arc_new, cur_old = edge("archive", "Newest"), edge("current", "Oldest")
    rows = {}
    if until >= cur_old:
        rows.update(sweep("current", max(since, cur_old), until, gaps))
        read.append("current notices %s to %s" % (max(since, cur_old), until))
    if since <= arc_new:
        rows.update(sweep("archive", since, min(until, arc_new), gaps))
        read.append("archived notices %s to %s" % (since, min(until, arc_new)))
    hole_from = (dt.date.fromisoformat(arc_new) + dt.timedelta(days=1)).isoformat()
    hole_to = (dt.date.fromisoformat(cur_old) - dt.timedelta(days=1)).isoformat()
    if hole_from <= hole_to and since <= hole_to and until >= hole_from:
        gaps.append("notices published %s to %s are in neither the current nor the archive search "
                    "(the site's 30-day boundary); rerun in a few days" % (hole_from, hole_to))
    return list(rows.values()), read, gaps


# ---------- classification ----------

def body_of(text, statute):
    if statute == "44:22" or re.search(r"Secretary of (?:the )?Louisiana Economic Development|"
                                         r"Louisiana Economic Development", text[:400]):
        if re.search(r"Economic Development", text[:400]):
            return "Louisiana Economic Development"
    m = BODY_PAREN.search(text[:600])
    if m:
        return m.group(1).strip()
    if statute == "44:22.2":
        m = LOCAL.search(text[:600])
        if m:
            return m.group(1).strip()
    m = re.search(r"\b(Port of [A-Z][\w ]{2,30}?)\b(?=[,.(]| \()", text[:600])
    return m.group(1).strip() if m else ""


def summary_of(text):
    """The general information the statute requires: from 'that' after the determination up to the citation."""
    m = re.search(r"\bdetermin\w*\b.*?\bthat\b\s*(.*?)(?:,?\s*(?:in accordance with|pursuant to|under)\s+La\.?\s*R\.?\s*S\.?|$)",
                  text, re.I)
    s = (m.group(1) if m else text)
    # Drop the newspaper's billing tail ("The cost of this notice is $24.57", "LObservateur: Jan. 8, 2025").
    s = re.split(r"\s(?:The cost of this notice|\S+:\s+(?:%s|[A-Z][a-z]{2}\.)\s)" % MONTHS, s)[0].strip(" ,.")
    return s[:300] + ("..." if len(s) > 300 else "")


def classify(row, terms=()):
    """One notice -> ('determination' | 'mention', record), or None when it doesn't cite 44:22.x."""
    text = norm(row.get("notice"))
    cite = CITE.search(text)
    if not cite or not re.search(r"negotiat|confidential", text, re.I):
        return None
    statute = STATUTE[cite.group(1)]
    base = {"notice_id": row.get("id"), "published": row.get("date") or "", "paper": row.get("paper") or "",
            "url": "%s/notices/%s" % (SITE, row.get("id")), "statute": statute,
            "match": [t for t in terms if re.search(r"\s+".join(map(re.escape, t.split())), text, re.I)]}
    is_determination = (len(text) <= SHORT and re.search(r"\bdetermined\b", text, re.I)
                        and re.search(r"confidential", text, re.I) and not PROCEEDINGS.search(text))
    if not is_determination:
        a, b = max(0, cite.start() - 150), min(len(text), cite.end() + 150)
        return "mention", dict(base, excerpt=("..." if a else "") + text[a:b] + ("..." if b < len(text) else ""))
    proj = PROJECT.search(text)
    cp = COUNTERPARTY.search(text)
    return "determination", dict(
        base, body=body_of(text, statute), determined=long_date(text),
        project=("Project " + proj.group(1)) if proj else "", counterparty=cp.group(1).strip() if cp else "",
        renewal=bool(RENEWAL.search(text)), summary=summary_of(text))


def group(dets):
    """Copies of one determination (several papers, several days) become one record."""
    out = {}
    for d in dets:
        label = d["project"] or d["counterparty"]
        key = "|".join([d["statute"], slug(d["body"]) or "body-not-parsed", d["determined"] or "undated",
                        slug(label) or slug(d["summary"])[:40].strip("-")])
        g = out.setdefault(key, {"key": key, "statute": d["statute"], "body": d["body"], "determined": d["determined"],
                                 "project": d["project"], "counterparty": d["counterparty"], "renewal": d["renewal"],
                                 "summary": d["summary"], "papers": set(), "notice_ids": set(), "published": [],
                                 "match": set(), "url": d["url"]})
        g["papers"].add(d["paper"])
        g["notice_ids"].add(d["notice_id"])
        g["published"].append(d["published"])
        g["match"].update(d["match"])
        g["renewal"] = g["renewal"] or d["renewal"]
        if d["published"] <= min(g["published"]):
            g["url"] = d["url"]
    recs = []
    for g in out.values():
        pubs = sorted(p for p in g.pop("published") if p)
        g.update(first_published=pubs[0] if pubs else "", last_published=pubs[-1] if pubs else "",
                 papers=sorted(g["papers"]), notice_ids=sorted(g["notice_ids"]), match=sorted(g["match"]),
                 notice_days=NOTICE_DAYS[g["statute"]], official=WHO[g["statute"]])
        lag = None
        if g["determined"] and g["first_published"]:
            lag = (dt.date.fromisoformat(g["first_published"]) - dt.date.fromisoformat(g["determined"])).days
        g["days_to_first_seen"] = lag
        # 12 months from this determination (subsection B); a renewal can add 12 more, never past
        # 24 months from the first determination, and any of them ends when the deal goes to a public meeting.
        g["confidential_until_at_most"] = (add_months(dt.date.fromisoformat(g["determined"]), 12).isoformat()
                                           if g["determined"] else "")
        recs.append(g)
    return sorted(recs, key=lambda g: (g["first_published"], g["key"]), reverse=True)


def search(since, until, terms=()):
    rows, read, gaps = fetch(since, until)
    dets, mentions = [], []
    for r in rows:
        if not (since <= (r.get("date") or "") <= until):
            continue
        c = classify(r, terms)
        if c:
            (dets if c[0] == "determination" else mentions).append(c[1])
    undated = sum(1 for d in dets if not d["determined"])
    if undated:
        gaps.append("%d determination notice(s) without a readable determination date" % undated)
    return {"source": SITE, "since": since, "until": until, "read": read, "gaps": gaps,
            "determinations": group(dets),
            "mentions": sorted(mentions, key=lambda m: m["published"], reverse=True)}


# ---------- CLI ----------

def show(d):
    print("# Confidential negotiation notices, %s to %s (%s)" % (d["since"], d["until"], d["source"]))
    print("Read: " + "; ".join(d["read"]))
    for g in d["gaps"]:
        print("Gap: " + g)
    print("\n## Determinations: %d" % len(d["determinations"]))
    for g in d["determinations"]:
        label = g["project"] or g["counterparty"] or g["summary"]
        lag = g["days_to_first_seen"]
        late = (" — first appeared %d days after the determination (statute: %d)" % (lag, g["notice_days"])
                if lag is not None and lag > g["notice_days"] else "")
        print("- %s  R.S. %s  %s determined %s%s: %s%s" % (
            g["first_published"], g["statute"], g["body"] or "(body not parsed)", g["determined"] or "?",
            " (renewal)" if g["renewal"] else "", label, late))
        print("    %s; %d copies in %s; confidential no later than %s%s" % (
            g["url"], len(g["notice_ids"]), ", ".join(g["papers"]), g["confidential_until_at_most"] or "?",
            "; matches " + ", ".join(g["match"]) if g["match"] else ""))
    print("\n## Mentions in minutes, agendas and resolutions: %d" % len(d["mentions"]))
    for m in d["mentions"]:
        print("- %s  R.S. %s  %s: %s\n    %s%s" % (m["published"], m["statute"], m["paper"], m["excerpt"], m["url"],
                                                "; matches " + ", ".join(m["match"]) if m["match"] else ""))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("search", help="determinations and mentions published in a window")
    p.add_argument("--since", help="YYYY-MM-DD publication date; default 90 days back (archive reaches back three years)")
    p.add_argument("--until", help="YYYY-MM-DD; default today")
    p.add_argument("--match", action="append", default=[], help="term to mark (company, code name, parish, port)")
    p.add_argument("--json", action="store_true")
    a = ap.parse_args()
    until = a.until or dt.date.today().isoformat()
    since = a.since or (dt.date.fromisoformat(until) - dt.timedelta(days=90)).isoformat()
    for v in (since, until):
        dt.date.fromisoformat(v)
    try:
        d = search(since, until, a.match)
    except Exception as e:  # noqa: BLE001 - any failure to read the site is one error for the caller
        sys.exit("louisianapublicnotice.com not read: %s" % e)
    if a.json:
        json.dump(d, sys.stdout, indent=1)
        print()
    else:
        show(d)


if __name__ == "__main__":
    main()
