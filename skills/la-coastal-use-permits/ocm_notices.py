#!/usr/bin/env python3
"""OCM coastal management public notices, from the DCE notices page.

  ocm_notices.py [--parish "St. Charles"] [--grep REGEX] [--json]

One row per notice: section (Coastal Use Permit, Consistency, Compliance, Public Hearings), number
(P2026nnnn, or C2024nnnn Mod 02), applicant, project, parish, notice date, comment deadline, and links to
the SONRIS permit page, the notice document and the comment form. The page lists only recent notices and
drops each one some days after its comment period ends; it is not an archive.
Parish names are compared without "Parish" and with "Saint" read as "St." (the page writes both).
Exit codes: 0 read (zero rows is a real answer), 2 bad arguments, 5 the page did not load or its layout
changed. Standard library only.
"""
import argparse
import datetime as dt
import html
import json
import re
import sys
import urllib.request

URL = "https://www.dce.louisiana.gov/page/coastal-management-public-notices"
UA = "Mozilla/5.0 (bayou-la-coastal-use-permits)"
SECTION = re.compile(r'<button class="clps-trigger[^"]*">([^<]+)</button>\s*<div class="clps-body">(.*?)</div>\s*</div>', re.S)
NUMBER = re.compile(r"\b([PC]\d{8}(?:\s+Mod\s+\d+)?)\b")
DATE = re.compile(r"(\d{2})/(\d{2})/(\d{4})")


def text(s):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", s or "")).split()).strip(" ,.")


def iso(m):
    return "%s-%s-%s" % (m.group(3), m.group(1), m.group(2)) if m else ""


def place(s):
    s = re.sub(r"\bParish\b", "", s or "", flags=re.I)
    s = re.sub(r"\bSaint\b", "St.", s, flags=re.I)
    s = re.sub(r"\bVermillion\b", "Vermilion", s, flags=re.I)  # the page spells it both ways
    return re.sub(r"[^a-z]", "", s.lower())


def parse_notice(section, p):
    links = re.findall(r'<a\s+href="([^"]+)"[^>]*>(.*?)</a>', p, re.S)
    if not links:
        return None
    m = NUMBER.search(text(links[0][1]))
    if not m:
        return None
    number = " ".join(m.group(1).split())
    # Applicant: the text between the number's link and the next link (the project title).
    after_first = p.split("</a>", 1)[1]
    applicant = text(after_first.split("<a", 1)[0])
    project = text(links[1][1]) if len(links) > 1 and text(links[1][1]).lower() != "submit comments" else ""
    # Links are told apart by URL, not position: the page sometimes puts the comment-form URL on the
    # project title and the notice document on "submit comments" (P20260872, November 2026).
    rest = [html.unescape(h) for h, _ in links[1:]]
    notice_url = next((h for h in rest if "redirectUrl.jsp" in h), "")
    comment = next((h for h in rest if "P550_" in h or h.startswith("mailto:")), "")
    parish = next((text(s) for s in re.findall(r"<strong>([^<]*Parish[^<]*)</strong>", p)), "")
    nd = re.search(r"Notice Date\s*(?:<strong>)?\s*(\d{2}/\d{2}/\d{4})", p)
    tail = p.split("submit comments", 1)[1] if "submit comments" in p else ""
    until = DATE.search(tail)
    return {"section": section, "number": number, "applicant": applicant, "project": project, "parish": parish,
            "notice_date": iso(DATE.search(nd.group(1))) if nd else "", "comments_until": iso(until),
            "permit_url": html.unescape(links[0][0]), "notice_url": notice_url,
            # A mailto link names a staff member; the row keeps only that comments go by email.
            "comment_url": comment if comment.startswith("http") else "", "comment_by_email": comment.startswith("mailto:")}


def read(url=URL):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        page = urllib.request.urlopen(req, timeout=90).read().decode("utf-8", "replace")
    except Exception as e:
        print("OCM notices page did not load: %s" % e, file=sys.stderr)
        sys.exit(5)
    sections = SECTION.findall(page)
    if not sections:
        print("OCM notices page loaded but has no accordion sections; the layout changed (%s)" % url, file=sys.stderr)
        sys.exit(5)
    updated = re.search(r"Last updated\s+([^)<]+)", page)
    rows, unparsed = [], 0
    for name, body in sections:
        for p in re.findall(r"<p>(.*?)</p>", body, re.S):
            if not text(p) or text(p).lower() == "none":
                continue
            r = parse_notice(text(name), p)
            if r:
                rows.append(r)
            else:
                unparsed += 1
    return {"source": url, "last_updated": updated.group(1).strip() if updated else None,
            "fetched": dt.datetime.now().isoformat(timespec="seconds"), "sections": [text(n) for n, _ in sections],
            "unparsed_paragraphs": unparsed, "notices": rows}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--parish", action="append", help="keep notices in this parish (repeatable)")
    ap.add_argument("--grep", help="regex on applicant, project and number")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    d = read()
    rows = d["notices"]
    if a.parish:
        want = {place(p) for p in a.parish}
        rows = [r for r in rows if place(r["parish"]) in want]
    if a.grep:
        rx = re.compile(a.grep, re.I)
        rows = [r for r in rows if rx.search("%s %s %s" % (r["number"], r["applicant"], r["project"]))]
    d["notices"] = rows
    if a.json:
        print(json.dumps(d, indent=1))
        return
    print("OCM public notices open for comment (page updated %s): %d shown" % (d["last_updated"] or "?", len(rows)))
    for r in rows:
        print("%s  %-18s %s | %s | %s | notice %s | comments until %s" % (r["section"][:12], r["number"], r["applicant"],
                                                                          r["project"], r["parish"] or "parish not given",
                                                                          r["notice_date"], r["comments_until"] or "?"))
        for u in (r["notice_url"], r["comment_url"] or ("comments by email (see the notice)" if r["comment_by_email"] else "")):
            if u:
                print("    %s" % u)
    if d["unparsed_paragraphs"]:
        print("%d paragraph(s) on the page could not be parsed; read the page itself." % d["unparsed_paragraphs"], file=sys.stderr)


if __name__ == "__main__":
    main()
