#!/usr/bin/env python3
"""Louisiana Legislature bills, committee agendas and votes, members and districts (legis.la.gov).

    legis.py bills TERM [TERM ...] [--types HB,SB,...] [--yes] [--refresh] [--json]
    legis.py bill HB5 [--session 26RS] [--json]
    legis.py vote MOI [--json | --roster-md]
    legis.py agendas [--terms ...] [--bills HB5 SB12 ...] [--meeting ID] [--json]
    legis.py members [--chamber S|H] [--json | --roster-md]
    legis.py member S19|H57 [--json]
    legis.py districts --lat LAT --lon LON [--json]

Standard library only. Exit 3 is the plugin's size guard (the first `bills` sweep of a day).
"""
import argparse
import datetime
import hashlib
import html
import http.cookiejar
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

UA = {"User-Agent": "Mozilla/5.0 (BayouResearch)"}
BASE = "https://legis.la.gov/legis/"
LIST = BASE + "BillSearchListQ.aspx?r=%s1%%2A"
PAGER_NEXT = "ctl00$ctl00$PageBody$PageContent$DataPager1$ctl02$ctl00"
TYPES = ("HB", "SB", "HR", "SR", "HCR", "SCR")
CACHE = os.path.expanduser(os.path.join("~", ".cache", "bayou", "la-legislature"))
CENSUS = "https://geocoding.geo.census.gov/geocoder/geographies/coordinates"
# About 1.4 MB per 100-instrument page (most of it ASP.NET ViewState); 2026 RS held 2,614 instruments.
MB_PER_PAGE = 1.4


def note(msg):
    print(msg, file=sys.stderr)


def opener():
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def fetch(op, url, data=None, timeout=120):
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    headers = dict(UA, Referer=url)
    for attempt in range(3):
        try:
            with op.open(urllib.request.Request(url, body, headers), timeout=timeout) as r:
                return r.read().decode("utf-8", "replace")
        except OSError:
            if attempt == 2:
                raise
            time.sleep(3 * (attempt + 1))


def text(fragment):
    s = re.sub(r"<(style|script)[^>]*>.*?</\1>", " ", fragment or "", flags=re.S | re.I)
    s = re.sub(r"<br\s*/?>", " ", s)
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", s)).split())


def hidden(page):
    out = {}
    for tag in re.findall(r'<input[^>]*type="hidden"[^>]*>', page):
        n = re.search(r'name="([^"]*)"', tag)
        v = re.search(r'value="([^"]*)"', tag)
        if n:
            out[n.group(1)] = html.unescape(v.group(1)) if v else ""
    return out


def span(page, ident):
    m = re.search(r'id="[^"]*%s"[^>]*>(.*?)</(?:span|a)>' % re.escape(ident), page, re.S)
    return text(m.group(1)) if m else ""


# ---------------------------------------------------------------- bills (current-session list)

def parse_list(page):
    """Rows of one BillSearchListQ page."""
    rows = []
    for m in re.finditer(r'ListViewSearchResults_ctrl(\d+)_HyperLink1" href="BillInfo\.aspx\?i=(\d+)"[^>]*>([^<]+)</a>', page):
        n, inst_id, inst = m.groups()
        pre = "ListViewSearchResults_ctrl%s_" % n
        considered = re.search(pre + r'LabelConsidered">(.*?)</span>', page, re.S)
        agenda = re.search(r'href="(agenda\.aspx\?m=\d+)"', considered.group(1)) if considered else None
        rows.append({
            "instrument": inst.strip(), "id": inst_id,
            "author": span(page, pre + "LinkAuthor"),
            "status": span(page, pre + "LabelStatus"),
            "considered": text(considered.group(1)) if considered else "",
            "agenda": BASE + agenda.group(1) if agenda else "",
            "subject_title": span(page, pre + "LabelKWordAndSTitle"),
            "url": BASE + "BillInfo.aspx?i=" + inst_id,
        })
    return rows


def session_label(page):
    m = re.search(r"([0-9]{4} [A-Za-z ]+Session)\s*(?:<[^>]+>\s*)*There are", page)
    if m:
        return m.group(1).strip()
    m = re.search(r'LabelSession"[^>]*>([^<]+)', page)
    return m.group(1).strip() if m else ""


def sweep_type(kind):
    op = opener()
    url = LIST % kind
    page = fetch(op, url)
    total = re.search(r"There are (\d+) Instruments", page)
    total = int(total.group(1)) if total else 0
    rows, label = parse_list(page), session_label(page)
    while len(rows) < total:
        nxt = hidden(page)
        nxt["__EVENTTARGET"], nxt["__EVENTARGUMENT"] = PAGER_NEXT, ""
        page = fetch(op, url, nxt)
        more = [r for r in parse_list(page) if r["id"] not in {x["id"] for x in rows}]
        if not more:
            break
        rows += more
    return label, total, rows


def all_instruments(types, yes, refresh):
    """(session label, rows, gaps). One cache file per day; the list always shows the current session."""
    today = datetime.date.today().isoformat()
    path = os.path.join(CACHE, "list-%s.json" % today)
    cached = {}
    if os.path.exists(path) and not refresh:
        with open(path) as fh:
            cached = json.load(fh)
    todo = [t for t in types if t not in cached.get("types", {})]
    if todo and not yes:
        pages = {"HB": 13, "SB": 6, "HR": 5, "SR": 3, "HCR": 2, "SCR": 1}
        mb = sum(pages.get(t, 3) for t in todo) * MB_PER_PAGE
        note("The first sweep today reads every %s instrument in the current session: about %.0f MB of HTML "
             "(the site's ViewState) over 1-2 minutes. Parsed rows are cached for the day in %s. "
             "Rerun with --yes to go ahead." % (", ".join(todo), mb, CACHE))
        sys.exit(3)
    gaps = []
    for t in todo:
        try:
            label, total, rows = sweep_type(t)
        except OSError as e:
            gaps.append("%s list not read: %s" % (t, e))
            continue
        if len(rows) < total:
            gaps.append("%s: %d of %d instruments read" % (t, len(rows), total))
        cached.setdefault("types", {})[t] = rows
        cached["session"] = label or cached.get("session", "")
    if todo:
        os.makedirs(CACHE, exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w") as fh:
            json.dump(cached, fh)
        os.replace(tmp, path)
    rows = [r for t in types for r in cached.get("types", {}).get(t, [])]
    return cached.get("session", ""), rows, gaps


def term_re(term):
    return re.compile(r"\b" + r"\s+".join(map(re.escape, term.split())), re.I)


def cmd_bills(a):
    types = [t.strip().upper() for t in a.types.split(",") if t.strip()]
    bad = [t for t in types if t not in TYPES]
    if bad:
        sys.exit("unknown instrument type %s; known: %s" % (", ".join(bad), ", ".join(TYPES)))
    label, rows, gaps = all_instruments(types, a.yes, a.refresh)
    pats = [(t, term_re(t)) for t in a.terms]
    hits = []
    for r in rows:
        matched = [t for t, p in pats if p.search(r["subject_title"])]
        if matched:
            hits.append(dict(r, match=matched))
    out = {"session": label, "searched": len(rows), "types": types, "terms": a.terms, "hits": hits, "gaps": gaps,
           "note": "Matches the subject and short title only, never the bill text. Current session only."}
    if a.json:
        print(json.dumps(out, indent=1))
        return
    note("%s: %d instruments searched (%s); %d match. Subject and title only, not bill text." %
         (label or "current session", len(rows), ",".join(types), len(hits)))
    for g in gaps:
        note("GAP: " + g)
    for h in hits:
        print("%-7s %-18s %s\n        %s\n        %s%s  [%s]" % (
            h["instrument"], h["author"][:18], h["status"], h["subject_title"], h["url"],
            ("  " + h["considered"]) if h["considered"] else "", "; ".join(h["match"])))


# ---------------------------------------------------------------- one bill

def bill_number(s):
    m = re.fullmatch(r"\s*([A-Za-z]+)\s*0*(\d+)\s*", s or "")
    if not m:
        sys.exit("give an instrument like HB5 or SCR12")
    return m.group(1).upper() + m.group(2)


def parse_bill(page):
    history = []
    hist = page[page.find("ListViewHistory"):]
    for row in re.findall(r"<tr[^>]*valign=\"top\"[^>]*>(.*?)</tr>", hist, re.S):
        cells = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
        if len(cells) < 4 or not re.match(r"\s*\d\d/\d\d\s*$", text(cells[0])):
            continue
        journal = re.search(r'href="([^"]+\.PDF[^"]*)"', cells[2], re.I)
        history.append({"date": text(cells[0]), "chamber": text(cells[1]), "journal_page": text(cells[2]),
                        "journal": urllib.parse.urljoin("https://legis.la.gov/", journal.group(1).replace(" ", "%20")) if journal else "",
                        "action": text(cells[3])})
    docs = []
    for href, label in re.findall(r'href="((?:ViewDocument|CommitteeVote)\.aspx\?[^"]+)"[^>]*>(.*?)</a>', page, re.S):
        d = {"label": text(label), "url": BASE + html.unescape(href)}
        if d not in docs and d["label"]:
            docs.append(d)
    return {
        "instrument": span(page, "LabelBillID"), "session": span(page, "LabelSession"),
        "author": span(page, "LinkAuthor") or span(page, "LabelAuthor"),
        "title": span(page, "LabelShortTitle"),
        "status": re.sub(r"^Current Status:\s*", "", span(page, "LabelCurrentStatus")),
        "history": history, "documents": docs,
    }


def cmd_bill(a):
    inst = bill_number(a.instrument)
    url = BASE + "BillInfo.aspx?s=%s&b=%s" % (a.session, inst)
    page = fetch(opener(), url)
    b = parse_bill(page)
    if not b["title"] and not b["history"]:
        sys.exit("no bill %s in session %s (%s)" % (inst, a.session, url))
    b["url"], b["session_code"] = url, a.session
    b["votes"] = [d for d in b["documents"] if "CommitteeVote" in d["url"] or d["label"].startswith(("House Vote", "Senate Vote"))]
    if a.json:
        print(json.dumps(b, indent=1))
        return
    print("%s (%s) by %s\n%s\nStatus: %s\n%s\n" % (inst, a.session, b["author"], b["title"], b["status"], url))
    print("History (newest first):")
    for h in b["history"]:
        print("  %s %s %s%s" % (h["date"], h["chamber"], h["action"], ("  [journal p. %s]" % h["journal_page"]) if h["journal_page"] else ""))
    print("\nDocuments:")
    for d in b["documents"]:
        print("  %s  %s" % (d["label"], d["url"]))


# ---------------------------------------------------------------- committee vote

VOTE_WORDS = ("Yea", "Nay", "Absent", "Abstain", "Not Voting", "Excused")


def parse_vote(page):
    body = text(page)
    start = body.find("Caucuses and Delegations")
    body = body[start + len("Caucuses and Delegations"):] if start >= 0 else body
    body = body.split("If you experience")[0].replace("-->", "").strip()
    head = re.match(r"(.*?Session) (.*?) ([A-Z][a-z]+ \d{1,2}, \d{4}) ", body)
    motions = []
    word = "|".join(VOTE_WORDS)
    for m in re.finditer(r"Motion made by: (.*?) Motion( \(Final\))?: (.*?)(?: Objection by: (.*?))? Motion date: (\S+ \S+ [AP]M) Vote: (\d+-\d+) (.*?)(?= [A-Z]{2,4}\d+ by | Final action:|$)", body):
        mover, final, motion, objector, when, tally, rest = m.groups()
        votes = [{"member": n.strip(), "vote": v} for n, v in re.findall(r"(.+?) (%s)(?: |$)" % word, rest)]
        prior = body[:m.start()]
        inst = re.findall(r"([A-Z]{2,4}\d+) by ", prior)
        motions.append({"instrument": inst[-1] if inst else "", "motion": motion, "final": bool(final), "mover": mover,
                        "objection_by": objector or "", "when": when, "tally": tally, "votes": votes})
    final = re.search(r"Final action: (.*)$", body)
    return {"session": head.group(1) if head else "", "committee": head.group(2) if head else "",
            "date": head.group(3) if head else "", "motions": motions, "final_action": final.group(1).strip() if final else ""}


SUFFIX_RE = re.compile(r"^(Jr|Sr|II|III|IV)\.?$", re.I)


def first_last(name):
    """'Geymann, Brett F.' -> 'Brett F. Geymann'; a suffix goes last for the roster matcher.

    The rosters write the suffix after the first name ('Cathey, Stewart Jr.') or as its own
    comma part ('Wheat, Jr., William "Bill"').
    """
    if "," not in name:
        return name.strip()
    parts = [p.strip() for p in name.split(",") if p.strip()]
    suffix = [p for p in parts[1:] if SUFFIX_RE.match(p)]
    parts = [p for p in parts if p not in suffix]
    words = " ".join(parts[1:]).split()
    suffix += [w for w in words if SUFFIX_RE.match(w)]
    words = [w for w in words if not SUFFIX_RE.match(w)]
    last = parts[0].split()
    suffix += [w for w in last[1:] if SUFFIX_RE.match(w)]
    last = [w for w in last if w == last[0] or not SUFFIX_RE.match(w)]
    return " ".join(words + last + suffix)


def roster_md(title, sections):
    """The scp-civics officials.md table shape, so `ethics_search.py officials --roster` reads it."""
    lines = ["# %s" % title, "", "Generated by la-legislature legis.py on %s." % datetime.date.today().isoformat(), ""]
    for section, people in sections:
        lines += ["## %s" % section, "", "| Name | Detail |", "|---|---|"]
        lines += ["| %s | %s |" % (first_last(n), d) for n, d in people] + [""]
    return "\n".join(lines)


def cmd_vote(a):
    url = BASE + "CommitteeVote.aspx?moi=%s" % a.moi
    v = parse_vote(fetch(opener(), url))
    v["url"] = url
    if not v["motions"]:
        sys.exit("no motions parsed from %s; the page layout may have changed" % url)
    if a.roster_md:
        members = []
        for m in v["motions"]:
            for x in m["votes"]:
                if x["member"] not in [n for n, _ in members]:
                    members.append((x["member"], "voted %s" % v["date"]))
        print(roster_md("%s, members voting %s" % (v["committee"], v["date"]), [(v["committee"], members)]))
        return
    if a.json:
        print(json.dumps(v, indent=1))
        return
    print("%s\n%s, %s\n%s\n" % (v["session"], v["committee"], v["date"], url))
    for m in v["motions"]:
        print("%s: %s%s by %s%s, %s  (%s)" % (m["instrument"], m["motion"], " [final]" if m["final"] else "", m["mover"],
                                            ("; objection by " + m["objection_by"]) if m["objection_by"] else "", m["tally"], m["when"]))
        for word in VOTE_WORDS:
            names = [x["member"] for x in m["votes"] if x["vote"] == word]
            if names:
                print("   %s (%d): %s" % (word, len(names), "; ".join(names)))
    if v["final_action"]:
        print("\nFinal action: " + v["final_action"])


# ---------------------------------------------------------------- agendas

def upcoming(op):
    page = fetch(op, BASE + "ByCmte.aspx")
    out, chamber = [], ""
    table = page[page.find("TableUpcomingMeetings"):]
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", table, re.S):
        th = re.search(r"<th[^>]*>(.*?)</th>", row, re.S)
        if th:
            chamber = text(th.group(1)).split(" - ")[0]
            continue
        cells = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
        link = re.search(r'href="(Agenda\.aspx\?m=\d+)"', row, re.I)
        if link and len(cells) >= 3:
            out.append({"chamber": chamber, "committee": text(cells[0]), "when": text(cells[1]),
                        "where": text(cells[2]), "state": text(cells[3]) if len(cells) > 3 else "",
                        "agenda": BASE + link.group(1)})
    return out


def parse_agenda(page):
    head = text(page[page.find("<body"):page.find("BLUE")])
    head = head.replace("-->", "").strip()
    items = []
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", page[page.find("TableAgendaItems"):], re.S):
        inst = re.search(r'href="BillInfo\.aspx\?i=(\d+)"[^>]*>\s*(?:<b>)?([A-Z]+\d+)', row)
        if inst:
            cells = [text(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
            cells = [c for c in cells if c]
            items.append({"instrument": inst.group(2), "url": BASE + "BillInfo.aspx?i=" + inst.group(1),
                          "author": cells[1] if len(cells) > 1 else "", "caption": cells[-1] if cells else ""})
    comment = re.search(r'id="LabelPublicComment"[^>]*>(.*?)</span>', page, re.S)
    docs = [BASE + html.unescape(h) if not h.startswith("http") else html.unescape(h)
            for h in re.findall(r'href="([^"]+\.(?:pdf|PDF)[^"]*)"', page[page.find("TableAgendaDocs"):])]
    return {"heading": head, "items": items, "testimony": text(comment.group(1)) if comment else "", "documents": docs[:20]}


def cmd_agendas(a):
    op = opener()
    if a.meeting:
        ident = re.search(r"(\d+)\s*$", a.meeting)
        if not ident:
            sys.exit("--meeting takes an agenda id or an Agenda.aspx?m= URL")
        meetings = [{"chamber": "", "committee": "", "when": "", "where": "", "state": "",
                     "agenda": BASE + "Agenda.aspx?m=" + ident.group(1)}]
    else:
        meetings = upcoming(op)
    want = {bill_number(b) for b in a.bills}
    pats = [(t, term_re(t)) for t in a.terms]
    out, gaps = [], []
    for m in meetings:
        try:
            ag = parse_agenda(fetch(op, m["agenda"]))
        except OSError as e:
            gaps.append("agenda not read: %s (%s)" % (m["agenda"], e))
            continue
        hits = []
        for it in ag["items"]:
            why = (["bill"] if it["instrument"] in want else []) + [t for t, p in pats if p.search(it["caption"])]
            if why or not (want or pats):
                hits.append(dict(it, match=why))
        out.append(dict(m, heading=ag["heading"], items=hits, n_items=len(ag["items"]), testimony=ag["testimony"],
                        documents=ag["documents"]))
    res = {"meetings": out, "gaps": gaps, "read": datetime.datetime.now().isoformat(timespec="minutes")}
    if a.json:
        print(json.dumps(res, indent=1))
        return
    if not meetings:
        note("No upcoming meetings listed on ByCmte.aspx.")
    for m in out:
        if (want or pats) and not m["items"]:
            continue
        if m["committee"]:
            print("%s | %s | %s | %s | %s\n  %s" % (m["chamber"], m["committee"], m["when"], m["where"], m["state"], m["agenda"]))
        else:
            print("%s\n  %s" % (m["heading"], m["agenda"]))
        for it in m["items"]:
            print("  %-7s %s  %s%s" % (it["instrument"], it["author"], it["caption"], ("  [%s]" % "; ".join(it["match"])) if it["match"] else ""))
        if m["testimony"]:
            print("  Testimony: " + m["testimony"])
        elif not m["n_items"]:
            print("  (no instruments on the agenda yet)")
    for g in gaps:
        note("GAP: " + g)


# ---------------------------------------------------------------- members and districts

def roster(op, chamber):
    page = fetch(op, BASE + "Bios.aspx?cid=" + chamber)
    pat = (r"href='(https://senate\.la\.gov/smembers\?ID=(\d+))'[^>]*>([^<]+)</a>" if chamber == "S"
           else r"href='(https://house\.louisiana\.gov/H_Reps/members(?:\.aspx)?\?ID=(\d+))'[^>]*>([^<]+)</a>")
    out = []
    for url, ident, name in re.findall(pat, page, re.I):
        out.append({"chamber": chamber, "district": int(ident), "name": html.unescape(name).strip(), "url": url})
    if not out:
        raise RuntimeError("no members parsed from Bios.aspx?cid=%s" % chamber)
    return out


def cmd_members(a):
    op = opener()
    chambers = [a.chamber] if a.chamber else ["S", "H"]
    rows = [r for c in chambers for r in roster(op, c)]
    if a.roster_md:
        label = {"S": "Louisiana Senate", "H": "Louisiana House of Representatives"}
        print(roster_md("Louisiana Legislature members", [(label[c], [(r["name"], "District %d" % r["district"])
                                                                      for r in rows if r["chamber"] == c]) for c in chambers]))
        return
    if a.json:
        print(json.dumps(rows, indent=1))
        return
    for r in rows:
        print("%s%-3d %-34s %s" % (r["chamber"], r["district"], r["name"], r["url"]))


def member_detail(op, chamber, district):
    url = ("https://senate.la.gov/smembers?ID=%d" if chamber == "S" else "https://house.louisiana.gov/H_Reps/members?ID=%d") % district
    page = fetch(op, url)
    body = text(page)
    emails = [e for e in re.findall(r"[A-Za-z0-9._-]+@legis\.la\.gov", body)
              if e.lower() not in ("websen@legis.la.gov", "avhelp@legis.la.gov", "weblegis@legis.la.gov")]
    shown = re.search(r"\bDistrict\s+(\d+)\b", body)
    page_district = int(shown.group(1)) if shown else None
    phones = sorted(set(re.findall(r"\(\d{3}\) \d{3}-\d{4}(?!\s*\(FAX\))", body)))
    parishes = re.search(r"(?:\(Representing\)|Representing Parishes:)\s*(.*?)\s+(?:Corresponding|COMMITTEE|District Map)", body)
    comm = re.search(r"(?:Committees|COMMITTEE ASSIGNMENTS)\s+(.*?)\s+(?:Acadiana|Louisiana [A-Z]|websen@|DISTRICT|$)", body)
    office = re.search(r"District Information\s+(.*?)\s+\(\d{3}\)", body, re.I)
    return {"chamber": chamber, "district": district, "url": url, "email": emails[0] if emails else "",
            "page_district_matches": page_district == district if page_district is not None else None,
            "phones": phones, "district_office": office.group(1) if office else "",
            "parishes": parishes.group(1) if parishes else "", "committees": comm.group(1) if comm else ""}


def cmd_member(a):
    m = re.fullmatch(r"([SHsh])(\d+)", a.seat)
    if not m:
        sys.exit("give a seat like S19 or H57")
    d = member_detail(opener(), m.group(1).upper(), int(m.group(2)))
    if a.json:
        print(json.dumps(d, indent=1))
        return
    for k, v in d.items():
        print("%s: %s" % (k, v))
    if d["page_district_matches"] is False:
        note("WARNING: the page names a different district than the URL; read the page before citing it.")


def census_districts(lat, lon):
    q = urllib.parse.urlencode({"x": lon, "y": lat, "benchmark": "Public_AR_Current", "vintage": "Current_Current",
                                "layers": "all", "format": "json"})
    with urllib.request.urlopen(urllib.request.Request(CENSUS + "?" + q, headers=UA), timeout=60) as r:
        geos = json.load(r)["result"]["geographies"]
    out = {}
    for layer, recs in geos.items():
        if not recs:
            continue
        if "Legislative Districts - Upper" in layer:
            out["senate"] = {"district": int(recs[0]["SLDU"]), "layer": layer}
        elif "Legislative Districts - Lower" in layer:
            out["house"] = {"district": int(recs[0]["SLDL"]), "layer": layer}
        elif "Congressional Districts" in layer:
            out["congress"] = {"district": recs[0].get("BASENAME") or recs[0].get("CD"), "layer": layer}
    return out


def cmd_districts(a):
    d = census_districts(a.lat, a.lon)
    if "senate" not in d or "house" not in d:
        sys.exit("the Census geocoder returned no state legislative district for %s, %s (outside Louisiana or water?)" % (a.lat, a.lon))
    op = opener()
    for key, ch in (("senate", "S"), ("house", "H")):
        names = [r for r in roster(op, ch) if r["district"] == d[key]["district"]]
        d[key]["member"] = names[0]["name"] if names else "(vacant or not on the roster)"
        d[key]["detail"] = member_detail(op, ch, d[key]["district"])
    if a.json:
        print(json.dumps(d, indent=1))
        return
    for key in ("senate", "house"):
        x = d[key]
        print("%s District %d: %s  %s  %s  (%s)" % (key.title(), x["district"], x["member"], x["detail"]["email"],
                                                 ", ".join(x["detail"]["phones"]), x["layer"]))
    if "congress" in d:
        print("U.S. House: %s (%s)" % (d["congress"]["district"], d["congress"]["layer"]))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("bills", help="keyword search of the current session's subjects and short titles")
    b.add_argument("terms", nargs="+")
    b.add_argument("--types", default=",".join(TYPES))
    b.add_argument("--yes", action="store_true", help="allow the first sweep of the day (see the size guard)")
    b.add_argument("--refresh", action="store_true", help="ignore today's cache")
    b.add_argument("--json", action="store_true")
    one = sub.add_parser("bill", help="one instrument's status, history and documents, any session")
    one.add_argument("instrument")
    one.add_argument("--session", default="26RS", help="session code as legis.la.gov writes it: 26RS, 25RS, 241ES ...")
    one.add_argument("--json", action="store_true")
    v = sub.add_parser("vote", help="a committee vote page (CommitteeVote.aspx?moi=)")
    v.add_argument("moi")
    g = v.add_mutually_exclusive_group()
    g.add_argument("--json", action="store_true")
    g.add_argument("--roster-md", action="store_true", help="members who voted, as an officials.md roster")
    ag = sub.add_parser("agendas", help="upcoming committee meetings and their agendas")
    ag.add_argument("--terms", nargs="*", default=[])
    ag.add_argument("--bills", nargs="*", default=[])
    ag.add_argument("--meeting", help="read one agenda (id or Agenda.aspx?m= URL), past or upcoming, instead of the upcoming list")
    ag.add_argument("--json", action="store_true")
    m = sub.add_parser("members", help="Senate and House rosters with districts")
    m.add_argument("--chamber", choices=["S", "H"])
    g = m.add_mutually_exclusive_group()
    g.add_argument("--json", action="store_true")
    g.add_argument("--roster-md", action="store_true", help="officials.md roster for ethics_search.py officials --roster")
    one = sub.add_parser("member", help="one member's office, phone, email, parishes and committees")
    one.add_argument("seat")
    one.add_argument("--json", action="store_true")
    d = sub.add_parser("districts", help="state legislative and congressional districts at a point")
    d.add_argument("--lat", type=float, required=True)
    d.add_argument("--lon", type=float, required=True)
    d.add_argument("--json", action="store_true")
    a = ap.parse_args()
    {"bills": cmd_bills, "bill": cmd_bill, "vote": cmd_vote, "agendas": cmd_agendas, "members": cmd_members,
     "member": cmd_member, "districts": cmd_districts}[a.cmd](a)


if __name__ == "__main__":
    main()
