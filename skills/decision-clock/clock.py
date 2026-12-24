#!/usr/bin/env python3
"""Deadlines that start when a decision issues: LDEQ appeals, Title V petitions, coastal use
permits, Conservation orders, land-use and bond clocks.

Commands (all take --json):
  rules                               the clocks this tool knows, with authority and status
  compute <rule> <trigger-date>       file-by date for one clock from its trigger
  holidays <year>                     Louisiana legal holidays (R.S. 1:55) used for counting
  ldeq --ai N [--since D --until D]   LDEQ final decisions on an AI from EDMS, with the 30-day appeal window
  titlev (--ai N | --permit X | --term T | --upcoming | --all)
                                      EPA's Louisiana Title V review and petition dates

Every date printed is a planning aid. The authorities are quoted in
skills/public-comment/references/louisiana-hooks.md and federal-hooks.md.
"""
import argparse
import datetime as dt
import html
import json
import re
import sys
import urllib.request

D = dt.date
UA = "Mozilla/5.0 (bayou-decision-clock)"
EDMS = "https://edms.deq.louisiana.gov/edmsv2/documentSearch/filter"
EDMS_DOC = "https://edms.deq.louisiana.gov/edmsv2/document/%s"
EPA_LA = "https://www.epa.gov/caa-permitting/operating-permit-timeline-louisiana"

# Counting modes:
#   "la"      La. C.C.P. art. 5059(A): calendar days; a last day on a legal holiday rolls forward.
#   "la-d1"   as "la", plus 5059(D)(1): legal holidays left out of the whole count (executive
#             agencies other than DEQ). Shown only as an alternative; the reading is untested (V31).
#   "federal" calendar days; Louisiana holidays don't apply; weekends are flagged, not applied.
#   None      no period established.
RULES = {
    "ldeq-appeal": dict(
        days=30, count="la", baton_rouge=True,
        what="Appeal of an LDEQ final permit action to the 19th JDC",
        trigger="LDEQ mails notice of the final action to the commenter (R.S. 30:2050.23(D): effective when mailed)",
        authority="R.S. 30:2050.21; 30:2050.23(D); C.C.P. 5059(A), (D)(2)",
        venue="19th Judicial District Court, East Baton Rouge Parish",
        status="text read 2026-11-17",
        note="The permit date is not the trigger. Count from the permit date to be safe; never treat the window as "
             "closed because 30 days have passed since the permit date. Filing does not stay the permit (2050.22(B))."),
    "titlev-petition": dict(
        days=60, count="federal",
        what="Petition EPA to object to a Title V permit",
        trigger="end of EPA's 45-day review (EPA's Louisiana timeline table), not the final permit",
        authority="42 U.S.C. 7661d(b)(2); 40 C.F.R. 70.8(d), 70.12, 70.14; LAC 33:III.533.E",
        venue="EPA Administrator (Operating Permits Group), electronic filing preferred",
        status="text read 2026-11-17",
        note="EPA's listed petition date is what EPA applies (it runs 60-65 days after review end); file by the earlier "
             "of it and review end + 60. Only issues raised with reasonable specificity in comments. Use `titlev`."),
    "titlev-order-review": dict(
        days=60, count="federal",
        what="Court review of EPA's order on a Title V petition",
        trigger="Federal Register notice of the order (not the order's date or its posting)",
        authority="42 U.S.C. 7607(b)(1)",
        venue="U.S. Court of Appeals for the Fifth Circuit (Louisiana source)",
        status="text read 2026-11-17",
        note="Find the FR notice with bayou:federal-register-search. Reconsideration does not extend the time."),
    "cup-reconsider": dict(
        days=10, count="la-d1",
        what="Ask the DCE secretary to reconsider a coastal use permit",
        trigger="posting of the final coastal use permit on DCE's website",
        authority="R.S. 49:214.35(B) (as amended by Acts 2026, No. 762)",
        venue="Secretary, Department of Conservation and Energy",
        status="text read 2026-11-17",
        note="Optional. Four grounds only (contrary to law or evidence, new evidence, issues not considered, public interest)."),
    "cup-review": dict(
        days=30, count="la-d1",
        what="Judicial review of a coastal use permit decision",
        trigger="posting of the final decision on DCE's website (or of the reconsideration decision, if one was sought)",
        authority="R.S. 49:214.35(D)-(E)",
        venue="district court of the parish where the use is situated",
        status="text read 2026-11-17; who may appeal: R.S. 49:214.30(D) (aggrieved or adversely affected persons)",
        note="Nobody is mailed the start of this clock. Watch the posting (bayou:la-coastal-use-permits)."),
    "conservation-order": dict(
        days=60, count="la-d1", baton_rouge=True,
        what="Suit over an Office of Conservation order, rule or regulation",
        trigger="posting of the final decision on DCE's website (adjudication), or posting of the decision on a requested rehearing; otherwise the administrative action",
        authority="R.S. 30:12(A)(2) (as amended by Acts 2026, No. 762)",
        venue="district court of the parish of the secretary's principal office",
        status="text read 2026-12-02; whether Class VI decisions use this section is open (V32)",
        note="Administrative remedies must be exhausted first. Review is confined to the record."),
    "open-meetings": dict(
        days=60, count="la",
        what="Suit to void action taken in violation of the Open Meetings Law",
        trigger="the action complained of",
        authority="R.S. 42:24; 42:25(C); 42:26(C)",
        venue="district court where the body is located",
        status="text read (louisiana-hooks.md)",
        note="Any person may sue; a prevailing plaintiff recovers fees."),
    "boa-appeal": dict(
        days=30, count="la",
        what="Court petition against a parish board of adjustment decision",
        trigger="filing of the board's decision in the board's office",
        authority="R.S. 33:4780.47(A); 33:4727(E)(1) (municipal)",
        venue="district court",
        status="text read (postures/land-use.md)",
        note="Ask the board in writing for the filing date. Filing does not stay the decision (4780.47(B))."),
    "zoning-officer-appeal": dict(
        days=30, count="la",
        what="Appeal of an administrative officer's zoning decision to the board of adjustment",
        trigger="the officer's decision, as the board's rules provide",
        authority="R.S. 33:4780.46(B)(2); 33:4727",
        venue="board of adjustment",
        status="text read (postures/land-use.md)",
        note="Check the board's own rules; they may set a shorter period."),
    "bond-contest": dict(
        days=30, count="la",
        what="Contest the legality of public-trust bonds",
        trigger="publication of the notice of sale (not the resolution, not the TEFRA hearing)",
        authority="R.S. 9:2347(G)",
        venue="district court",
        status="text read 2026-09-24",
        note="After 30 days the bonds are incontestable for any cause. The Bond Validation Act sets no period of its own."),
    "ferc-rehearing": dict(
        days=30, count="federal",
        what="Rehearing request on a FERC Natural Gas Act order (parties only)",
        trigger="issuance of the order",
        authority="15 U.S.C. 717r(a); 18 C.F.R. 385.713(b)",
        venue="FERC",
        status="from public-comment/references/agencies.md",
        note="Only an intervenor can ask. State every ground: a court won't hear one not urged here."),
    "ferc-review": dict(
        days=60, count="federal",
        what="Court review of a FERC Natural Gas Act order",
        trigger="the order on rehearing",
        authority="15 U.S.C. 717r(b)",
        venue="D.C. Circuit, or the circuit where the company is located or has its principal place of business",
        status="from public-comment/references/agencies.md",
        note=""),
    "rezoning": dict(
        days=None, count=None,
        what="Suit over a parish council rezoning or zoning ordinance",
        trigger="the council's vote",
        authority="none found (Coogan v. Parish of Jefferson, 390 So.2d 515 (La. 1980))",
        venue="district court",
        status="no statutory deadline found",
        note="Plan as if 30 days from the vote may be the limit and see a lawyer at once. That is caution, not the law."),
    "plat": dict(
        days=None, count=None,
        what="Challenge to a plat approval",
        trigger="the approval",
        authority="R.S. 33:101.1 sets none",
        venue="district court (review confined to the record)",
        status="no deadline established",
        note="The 60 days in R.S. 33:113 run against the commission, not a challenger."),
    "usace-404": dict(
        days=None, count=None,
        what="Challenge to a Corps Section 10/404 permit",
        trigger="permit issuance",
        authority="not verified",
        venue="federal district court",
        status="open: not researched (V175: cause of action, limitations period and venue for a Corps NEPA decision)",
        note="Ask counsel. Do not quote a period."),
    # Corps permits under NEPA. The public notice sets its own comment period, so nothing is computed for it.
    "usace-pn-comment": dict(
        days=None, count=None, period="15-30",
        what="Comments and hearing requests on a Corps public notice (Section 10, 404, 408)",
        trigger="the date of the public notice",
        authority="33 C.F.R. 325.2(d)(2); 327.4(b)",
        venue="the Corps district named in the notice (project manager and permit number on its first page)",
        status="text read 2026-12-08: the district sets 15 to 30 days and may extend up to 30 more",
        note="Take the closing date from the notice; do not compute it. A hearing request goes in writing within the "
             "same period and states 'with particularity' the reasons (327.4(b)); a refusal comes in writing. Ask "
             "for an extension before the period closes, naming the 325.2(d)(2) factors (mail time, remote "
             "commenters, a site visit)."),
    # kind="due" is a deadline the agency owes, not one a commenter must meet: it says when the record closes in
    # practice, so comments and studies belong well before it.
    "nepa-ea-due": dict(
        days=None, years=1, count="federal", kind="due",
        what="Date the lead agency must complete an environmental assessment",
        trigger="the earliest of: the agency's determination that an EA is required (the Corps typically makes it "
                "at the start of the public notice comment period, 333.15(e)(1)); notice to the applicant that a "
                "right-of-way application is complete; a notice of intent to prepare the EA",
        authority="42 U.S.C. 4336a(g)(1)(B), (g)(2), (g)(3); 33 C.F.R. 333.15(e)",
        venue="",
        status="text read 2026-12-08",
        note="The agency may extend it after consulting the applicant, for only the time needed (4336a(g)(2); "
             "333.15(e)(4)). Only a project sponsor may petition a court over a missed deadline (4336a(g)(3)(A)), so "
             "a missed date is not a defect a commenter can raise. The Corps counts to the permit proffer or "
             "denial (333.15(e)(2))."),
    "nepa-eis-due": dict(
        days=None, years=2, count="federal", kind="due",
        what="Date the lead agency must complete an environmental impact statement",
        trigger="the earliest of: the agency's determination that an EIS is required; notice to the applicant that "
                "a right-of-way application is complete; the notice of intent to prepare the EIS",
        authority="42 U.S.C. 4336a(g)(1)(A), (g)(2), (g)(3); 33 C.F.R. 333.25",
        venue="",
        status="text read 2026-12-08",
        note="The Corps rule counts from the District Engineer's determination (333.25(a)) to the permit proffer or "
             "denial (333.25(b)). An extension needs consultation with the applicant, cause, and notice to the "
             "Division and Headquarters (333.25(d)). Only a project sponsor may petition a court over a missed "
             "deadline (4336a(g)(3)(A))."),
    "class-vi": dict(
        days=None, count=None,
        what="Challenge to a Class VI (carbon storage) permit decision",
        trigger="the decision",
        authority="R.S. 30:12 or R.S. 30:1101 et seq. (V32)",
        venue="",
        status="open (V32)",
        note="If R.S. 30:12 applies, 60 days; not established."),
    # Citizen enforcement. kind="wait" is a waiting period: it gives the EARLIEST day a suit may be filed and
    # is never moved earlier for a weekend or holiday, because filing a day early means dismissal
    # (Hallstrom v. Tillamook County, 493 U.S. 20, 31, 33 (1989)).
    "caa-304-notice": dict(
        days=60, count="federal", kind="wait",
        what="Earliest filing of a Clean Air Act citizen suit after notice",
        trigger="notice given: the postmark date if mailed, the date of receipt if personally served (40 C.F.R. 54.2(d))",
        authority="42 U.S.C. 7604(b)(1)(A); 40 C.F.R. Part 54",
        venue="U.S. District Court for the district where the source is (7604(c)(1))",
        status="text read 2026-11-20",
        note="'Prior to 60 days after' notice: file later than day 60, never on or before it without counsel's count. "
             "Hallstrom: notice is mandatory and a premature suit is dismissed."),
    "cwa-505-notice": dict(
        days=60, count="federal", kind="wait",
        what="Earliest filing of a Clean Water Act citizen suit after notice",
        trigger="notice given: postmark date if mailed, date of receipt if served (40 C.F.R. 135.2(c))",
        authority="33 U.S.C. 1365(b)(1)(A); 40 C.F.R. Part 135, Subpart A",
        venue="U.S. District Court for the district where the source is",
        status="text read 2026-11-20",
        note="Pair with cwa-309g6-120 from the same notice date: the window to file is after this date and before "
             "that one."),
    "state-citizen-notice": dict(
        days=30, count="la", kind="wait",
        what="Earliest filing of a La. R.S. 30:2026 citizen suit after notice",
        trigger="return-receipt date of the certified-mail notice to the secretary and the violator ('given' is undefined)",
        authority="La. R.S. 30:2026(B)(1)",
        venue="district court of the parish where the violation occurs or of the violator's domicile (30:2026(A)(1))",
        status="text read 2026-11-20",
        note="Fees go to the prevailing party (30:2026(A)(3)): a citizen who loses can owe the facility's fees. Any "
             "LDEQ order on the same violation bars the suit ((B)(4)(a))."),
    "caa-304-epa-duty": dict(
        days=60, count="federal", kind="wait",
        what="Earliest filing of a suit to compel EPA to act (e.g., answer a Title V petition)",
        trigger="notice given to the Administrator (postmark date)",
        authority="42 U.S.C. 7604(a)(2), (b)(2); 40 C.F.R. 54.2",
        venue="U.S. District Court (7604(a)(2))",
        status="text read 2026-11-20",
        note="Notice goes to the Administrator only."),
    "cwa-309g6-120": dict(
        days=119, count="federal",
        what="Last day to file a CWA citizen suit that survives a later state administrative penalty action",
        trigger="the date the CWA 60-day notice was given (postmark date)",
        authority="33 U.S.C. 1319(g)(6)(B)(ii); Lockett v. EPA, 319 F.3d 678 (5th Cir. 2003)",
        venue="U.S. District Court",
        status="text read 2026-11-20",
        note="The statute says 'before the 120th day after' notice, so day 119 is the last day. It protects the penalty "
             "claim only if LDEQ commences its action after the notice; whether a CONOPP 'commences' one is open (V56)."),
    "ldeq-settlement-comment": dict(
        days=45, count="la",
        what="Written comment on a proposed LDEQ penalty settlement",
        trigger="'Date To AG' on LDEQ's Settlement Agreements page (notice to the attorney general)",
        authority="La. R.S. 30:2050.7(B)",
        venue="LDEQ (address in the settlement's public notice)",
        status="text read 2026-11-20",
        note="Also send a 2050.7(C) letter asking for notice of every proposed settlement for the AI. A hearing is "
             "discretionary on a request by 25 persons, a governmental body or a 25-member association (D)."),
    "doj-consent-decree": dict(
        days=None, count=None,
        what="Comment on a proposed federal consent decree",
        trigger="Federal Register notice of lodging",
        authority="28 C.F.R. 50.7",
        venue="U.S. Department of Justice, ENRD (address in the notice)",
        status="text read 2026-11-20: 30 days is a minimum, not the period",
        note="Take the deadline from the Federal Register notice (bayou:federal-register-search). Do not compute it."),
    "penalty-limitations": dict(
        days=None, years=5, count="federal",
        what="Last day to sue for civil penalties on a violation",
        trigger="the date of the violation (the claim first accrued)",
        authority="28 U.S.C. 2462",
        venue="",
        status="text read 2026-11-20; tolling during the notice period not researched (V57)",
        note="Count back five years from the planned filing date when choosing ledger rows (violation-ledger summarize). "
             "Not established for R.S. 30:2026 (V57)."),
    # Export credit. Not kind="wait": day 30 is the earliest day the agency may act, so the useful comment
    # deadline is the day before it, and nothing is dismissed for arriving early.
    "eca-category-a-30": dict(
        days=29, count="federal",
        what="Last day to get a comment to US EXIM (or another OECD ECA) before it may act on a Category A project",
        trigger="the date the ESIA became publicly available (EXIM's pending-transactions table), not the posting date",
        authority="EXIM Environmental and Social Due Diligence Procedures (rev. 2025-04-08) para. 9; OECD Common "
                  "Approaches (OECD/LEGAL/0393, rev. 2024) paras. 38-39",
        venue="the ECA's environmental and social concerns contact (EXIM: Project Information and Concerns page)",
        status="text read 2026-11-21",
        note="The ESIA must be public 'in no case for fewer than 30 days prior to any Bank action', so day 30 is the "
             "earliest action date (bayou:financier-map `eca` prints it as not_before). The agency may act any day "
             "after, so this is the last safe day, not a closing date. Rerun `finance.py eca` the day before sending."),
}


# ---------------------------------------------------------------- holidays (R.S. 1:55)

def easter(y):
    a, b, c = y % 19, y // 100, y % 100
    d, e = divmod(b, 4)
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month, day = divmod(h + l - 7 * m + 114, 31)
    return D(y, month, day + 1)


def nth_weekday(y, month, weekday, n):
    first = D(y, month, 1)
    return first + dt.timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))


def last_weekday(y, month, weekday):
    nxt = D(y + (month == 12), month % 12 + 1, 1) - dt.timedelta(days=1)
    return nxt - dt.timedelta(days=(nxt.weekday() - weekday) % 7)


def holidays(y, baton_rouge=False):
    """Legal holidays in R.S. 1:55(A)(1) and (A)(4) for year y, as {date: name}.

    Sundays and Saturdays are handled by is_holiday: every Saturday is at least a half-holiday
    under (A)(2), and C.C.P. 5059(C) treats a half-holiday as a legal holiday. Local options
    (parish-declared Mardi Gras ordinances, Friday before a Saturday holiday, Holiday in Dixie,
    Washington Parish fair days) and governor's proclamations are not included.
    """
    e = easter(y)
    h = {D(y, 1, 1): "New Year's Day", D(y, 1, 8): "Battle of New Orleans",
         nth_weekday(y, 1, 0, 3): "Martin Luther King, Jr. Day", nth_weekday(y, 2, 0, 3): "Washington's Birthday",
         e - dt.timedelta(days=47): "Mardi Gras", e - dt.timedelta(days=2): "Good Friday",
         last_weekday(y, 5, 0): "Memorial Day", D(y, 7, 4): "Independence Day", D(y, 8, 30): "Huey P. Long Day",
         nth_weekday(y, 9, 0, 1): "Labor Day", nth_weekday(y, 10, 0, 2): "Columbus Day",
         D(y, 11, 1): "All Saints' Day", D(y, 11, 11): "Veterans' Day",
         nth_weekday(y, 11, 3, 4): "Thanksgiving", D(y, 12, 25): "Christmas Day"}
    for md, name in (((1, 1), "New Year's Day"), ((7, 4), "Independence Day"), ((12, 25), "Christmas Day")):
        if D(y, *md).weekday() == 6:
            h[D(y, *md) + dt.timedelta(days=1)] = name + " (observed, R.S. 1:55(A)(4))"
    if baton_rouge and y % 4 == 0:
        # Governor's term begins the second Monday of January after the election (2024, 2028, ...).
        # Computed, not read from a proclamation.
        h.setdefault(nth_weekday(y, 1, 0, 2), "Inauguration Day (city of Baton Rouge; computed)")
    return h


def is_holiday(d, baton_rouge=False):
    if d.weekday() == 6:
        return "Sunday"
    if d.weekday() == 5:
        return "Saturday (half-holiday or holiday, R.S. 1:55(A)(2); C.C.P. 5059(C))"
    return holidays(d.year, baton_rouge).get(d)


# ---------------------------------------------------------------- counting

def parse_date(s):
    return dt.datetime.strptime(s, "%Y-%m-%d").date()


def compute(rule_id, trigger, as_of=None):
    r = RULES[rule_id]
    out = {"rule": rule_id, "what": r["what"], "trigger_event": r["trigger"], "trigger_date": trigger.isoformat(),
           "days": r["days"], "authority": r["authority"], "venue": r["venue"], "status": r["status"],
           "note": r["note"], "alternatives": [], "warnings": []}
    if r.get("years"):
        try:
            out["raw_last_day"] = trigger.replace(year=trigger.year + r["years"]).isoformat()
        except ValueError:  # Feb 29 trigger, non-leap target year
            out["raw_last_day"] = trigger.replace(year=trigger.year + r["years"], day=28).isoformat()
        out["days"] = None
        out["years"] = r["years"]
        if r.get("kind") == "due":
            out.update(kind="due", file_by=None, due_by=out["raw_last_day"])
            out["warnings"].append("The agency owes this date; it is not a filing deadline. Comment well before it.")
            if as_of:
                out["days_left"] = (parse_date(out["due_by"]) - as_of).days
            return out
        out["file_by"] = out["raw_last_day"]
        if parse_date(out["file_by"]).weekday() >= 5:
            out["warnings"].append("The last day is a %s. Federal rollover rules were not checked here; file by the "
                                   "Friday before." % parse_date(out["file_by"]).strftime("%A"))
        if as_of:
            out["days_left"] = (parse_date(out["file_by"]) - as_of).days
        return out
    if r["days"] is None:
        out.update(raw_last_day=None, file_by=None)
        if r.get("period"):
            out["warnings"].append("The notice sets the period (%s days); read the closing date off it." % r["period"])
        else:
            out["warnings"].append("No period established: %s." % r["status"])
        return out
    br = r.get("baton_rouge", False)
    if r.get("kind") == "wait":
        return wait(out, r, trigger, br, as_of)
    raw = trigger + dt.timedelta(days=r["days"])
    out["raw_last_day"] = raw.isoformat()
    if r["count"] == "federal":
        file_by = raw
        if raw.weekday() >= 5:
            out["warnings"].append("The last day is a %s. Federal rollover rules were not checked here; file by the "
                                   "Friday before unless counsel says otherwise." % raw.strftime("%A"))
    else:
        file_by = raw
        why = is_holiday(raw, br)
        if why:
            while is_holiday(file_by, br):
                file_by -= dt.timedelta(days=1)
            roll = raw
            while is_holiday(roll, br):
                roll += dt.timedelta(days=1)
            out["warnings"].append("The last day (%s) is a legal holiday: %s." % (raw.isoformat(), why))
            out["alternatives"].append({"date": roll.isoformat(), "basis": "C.C.P. 5059(A): a last day on a legal holiday "
                                        "runs to the next day that is not one. Counsel's fallback, not a plan."})
        if r["count"] == "la-d1":
            d, n = trigger, 0
            while n < r["days"]:
                d += dt.timedelta(days=1)
                if not is_holiday(d, br):
                    n += 1
            out["alternatives"].append({"date": d.isoformat(), "basis": "C.C.P. 5059(D)(1) read to leave Saturdays, "
                                        "Sundays and legal holidays out of the whole count (untested in case law, V31). "
                                        "Counsel's fallback, not a plan."})
    out["file_by"] = file_by.isoformat()
    if as_of:
        left = (file_by - as_of).days
        out["days_left"] = left
    return out


def wait(out, r, trigger, br, as_of):
    """A waiting period: the earliest filing day moves only later, to the next day courts are open."""
    nb = trigger + dt.timedelta(days=r["days"])
    out.update(kind="wait", raw_last_day=None, file_by=None, not_before=nb.isoformat())
    open_day = nb
    closed = (lambda x: x.weekday() >= 5) if r["count"] == "federal" else (lambda x: is_holiday(x, br))
    while closed(open_day):
        open_day += dt.timedelta(days=1)
    out["earliest_open_day"] = open_day.isoformat()
    if open_day != nb:
        why = nb.strftime("%A") if r["count"] == "federal" else is_holiday(nb, br)
        out["warnings"].append("Day %d (%s) falls on %s; the next open day is %s. Never file earlier."
                               % (r["days"], nb.isoformat(), why, open_day.isoformat()))
    out["warnings"].append("This is a waiting period, not a deadline: filing before it means dismissal.")
    if as_of:
        out["days_until"] = (nb - as_of).days
    return out


# ---------------------------------------------------------------- LDEQ decisions from EDMS

DECISION = re.compile(r"basis for decision|response to comment", re.I)
MAILING = re.compile(r"affidavit of mailing", re.I)
RETURNED = re.compile(r"final permit", re.I)
APPEAL = re.compile(r"petition for (judicial )?review|appeal|19th|nineteenth", re.I)


def edms_body(ai, since, until, rows, skip=0):
    return {"filter": {"numberOfRecordsPerPage": rows, "skip": skip, "totalCount": 0, "filters": [], "keywords": [],
                       "keywordValues": [], "descriptionMode": "Exact", "contentSearchMode": "Exact",
                       "descriptionFuzzy": False,
                       "documentDateRange": {"start": since.isoformat() + "T00:00:00Z", "end": until.isoformat() + "T23:59:59Z"},
                       "entryDateRange": {"start": None, "end": None}, "aiInformation": str(ai)},
            "refinerFilter": {"documentDates": [], "functions": [], "medias": [], "documentTypes": [],
                              "documentSubtypes": [], "ais": [], "activities": [], "classifications": [], "pwsids": []},
            "start": skip, "rows": rows, "sort": "documentDate", "asc": True, "highlight": False}


def post_json(url, body, timeout=120):
    req = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json",
                                                                  "Accept": "application/json", "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def edms_docs(ai, since, until, rows=500, cap=5000):
    docs, skip, total = [], 0, None
    while True:
        j = post_json(EDMS, edms_body(ai, since, until, rows, skip))
        total = j.get("total", 0)
        docs += j.get("data", [])
        skip += rows
        if skip >= total or skip >= cap or not j.get("data"):
            break
    return docs, total


def classify(d):
    sub, desc, fn = d.get("documentSubtype") or "", d.get("description") or "", d.get("function") or ""
    if MAILING.search(desc):
        return "mailing"
    if sub == "Returned Mail" and RETURNED.search(desc):
        return "returned"
    if fn == "Permits" and (sub == "Final Permit" or DECISION.search(desc)):
        return "decision"
    if fn == "Legal" and APPEAL.search(desc):
        return "appeal"
    return None


def ldeq_decisions(docs, as_of):
    """Group final-decision documents by document date and attach mailing evidence and appeals.

    A decision is the set of Final Permit / basis-for-decision documents sharing a document date.
    Mailing evidence (affidavit of mailing, returned notices) is attached to the latest decision
    on or before its date, within 45 days. Returned mail is often entered into EDMS months late
    (Formosa: dated 2020-01-15, entered 2020-05-13), so its absence proves nothing.
    """
    tagged = [(classify(d), d) for d in docs]
    by_date = {}
    for kind, d in tagged:
        if kind == "decision":
            by_date.setdefault(d["documentDate"][:10], []).append(d)
    decisions = []
    for day in sorted(by_date):
        group = by_date[day]
        decisions.append({"decision_date": day, "documents": [doc_row(x) for x in group],
                          "activities": sorted({a for x in group for a in (x.get("activityNumbers") or [])}),
                          "mailing_evidence": [], "appeal_documents": []})
    for kind, d in tagged:
        if kind not in ("mailing", "returned", "appeal"):
            continue
        day = d["documentDate"][:10]
        prior = [x for x in decisions if x["decision_date"] <= day]
        if not prior:
            continue
        target = prior[-1]
        gap = (parse_date(day) - parse_date(target["decision_date"])).days
        if kind == "appeal":
            if gap <= 120:
                target["appeal_documents"].append(doc_row(d))
        elif gap <= 45:
            target["mailing_evidence"].append(dict(doc_row(d), kind="affidavit of mailing" if kind == "mailing"
                                                   else "returned notice of final permit action"))
    for x in decisions:
        x.update(window(x, as_of))
    return decisions


def window(x, as_of):
    earliest = compute("ldeq-appeal", parse_date(x["decision_date"]), as_of)
    out = {"earliest": {"from": x["decision_date"], "basis": "the decision date: the earliest the notice could have "
                        "been mailed", "file_by": earliest["file_by"], "raw_last_day": earliest["raw_last_day"],
                        "alternatives": earliest["alternatives"]}}
    affidavits = [m for m in x["mailing_evidence"] if m["kind"] == "affidavit of mailing"]
    ev = affidavits or x["mailing_evidence"]
    likely = None
    if ev:
        first = min(m["document_date"] for m in ev)
        lk = compute("ldeq-appeal", parse_date(first), as_of)
        likely = {"from": first, "basis": ("affidavit of mailing dated %s" % first) if affidavits else
                  ("earliest returned notice dated %s: the mailing was on or before this date, so this end is an "
                   "upper bound, not a safe date" % first),
                  "file_by": lk["file_by"], "raw_last_day": lk["raw_last_day"], "alternatives": lk["alternatives"]}
        out["likely"] = likely
    today = as_of.isoformat()
    if today <= earliest["file_by"]:
        status = "open: file by %s to be safe" % earliest["file_by"]
    elif likely and affidavits and today <= likely["file_by"]:
        status = "probably open: the affidavit of mailing puts the end at %s; file now" % likely["file_by"]
    elif likely and affidavits:
        status = "probably closed: 30 days have run from the affidavit of mailing (%s). Confirm with counsel " \
                 "and with the date on the notice you received" % likely["from"]
    else:
        status = "unknown: 30 days have passed since the decision date, but no affidavit of mailing was found. " \
                 "Do not treat the window as closed; find the date LDEQ mailed your notice"
    out["status"] = status
    return out


def doc_row(d):
    return {"document_date": (d.get("documentDate") or "")[:10], "entered": (d.get("entryDate") or "")[:10],
            "subtype": d.get("documentSubtype"), "description": (d.get("description") or "").strip()[:200],
            "activities": d.get("activityNumbers") or [],
            "url": EDMS_DOC % d["docIDSecured"] if d.get("docIDSecured") else ""}


# ---------------------------------------------------------------- EPA Title V timeline

DATE = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{2,4})\b")


def mdy(s):
    m = DATE.search(s or "")
    if not m:
        return None
    mo, da, yr = map(int, m.groups())
    if yr < 100:
        yr += 2000
    try:
        return D(yr, mo, da)
    except ValueError:
        return None


def cell_text(c):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", c))).strip()


def epa_rows(page):
    """Rows of EPA's Louisiana operating-permit timeline table."""
    updated = re.search(r"Last updated on ([A-Z][a-z]+ \d{1,2}, \d{4})", page)
    rows, odd = [], []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", page, re.S):
        cells = [cell_text(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
        if not cells:
            continue
        if len(cells) != 5:
            odd.append(" | ".join(cells)[:200])
            continue
        company, permit, rev, pet, comments = cells
        ai = re.search(r"\bAI\s*(\d+)", company)
        rv, pt = mdy(rev), mdy(pet)
        rows.append({"company": re.sub(r"\s*\bAI\s*\d+\s*$", "", company).strip(), "ai": ai.group(1) if ai else None,
                     "permit": permit.strip(), "review_end": rv.isoformat() if rv else None,
                     "epa_petition_end": pt.isoformat() if pt else None, "comments": comments,
                     "cell_text": {"review_end": rev, "petition_end": pet}})
    return rows, (updated.group(1) if updated else None), odd


def norm_permit(s):
    return re.sub(r"[^0-9A-Z]", "", (s or "").upper())


def titlev_row(r, as_of):
    out = dict(r)
    warn = []
    if not r["review_end"]:
        warn.append("No review-end date in EPA's table (comments: %s). The petition clock hasn't started or EPA "
                    "suspended review; recheck the table." % (r["comments"] or "none"))
        out.update(raw_petition_end=None, file_by=None, warnings=warn, status="no dates listed")
        return out
    raw = parse_date(r["review_end"]) + dt.timedelta(days=60)
    out["raw_petition_end"] = raw.isoformat()
    epa = parse_date(r["epa_petition_end"]) if r["epa_petition_end"] else None
    if epa is None:
        warn.append("EPA's table lists no petition end date; using review end + 60.")
    elif epa != raw:
        warn.append("EPA lists %s, %+d days from review end + 60 (%s). EPA has applied its listed date (Nucor Convent, "
                    "2024 order), but file by the earlier." % (epa.isoformat(), (epa - raw).days, raw.isoformat()))
    file_by = min(x for x in (epa, raw) if x)
    out["file_by"] = file_by.isoformat()
    out["days_left"] = (file_by - as_of).days
    rv = parse_date(r["review_end"])
    if as_of <= rv:
        out["status"] = "EPA review running until %s; petition window opens after it (if EPA doesn't object)" % rv.isoformat()
    elif as_of <= file_by:
        out["status"] = "petition window open: file by %s (%d days)" % (file_by.isoformat(), (file_by - as_of).days)
    elif epa and as_of <= epa:
        out["status"] = "past review end + 60 but within EPA's listed date %s: file today" % epa.isoformat()
    else:
        out["status"] = "petition window closed on EPA's table"
    if re.search(r"suspend|object", r["comments"] or "", re.I):
        warn.append("Comments mention an objection or suspension; a new 45-day review may follow. Recheck the table.")
    out["warnings"] = warn
    return out


def fetch_text(url, timeout=120):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


# ---------------------------------------------------------------- CLI

def emit(obj, as_json, text):
    if as_json:
        json.dump(obj, sys.stdout, indent=1, default=str)
        print()
    else:
        print(text(obj))


def text_compute(o):
    lines = ["%s (%s)" % (o["what"], o["rule"]),
             "  trigger: %s on %s" % (o["trigger_event"], o["trigger_date"])]
    if o.get("not_before"):
        lines.append("  NOT BEFORE: %s   (%d-day waiting period; earliest open day %s)"
                     % (o["not_before"], o["days"], o["earliest_open_day"]))
        if "days_until" in o:
            lines.append("  days until: %d" % o["days_until"])
    if o.get("due_by"):
        lines.append("  AGENCY DUE BY: %s   (%d year%s)" % (o["due_by"], o["years"], "" if o["years"] == 1 else "s"))
        if "days_left" in o:
            lines.append("  days left: %d" % o["days_left"])
    if o["file_by"] and o.get("years"):
        lines.append("  FILE BY: %s   (%d years)" % (o["file_by"], o["years"]))
        if "days_left" in o:
            lines.append("  days left: %d" % o["days_left"])
    elif o["file_by"]:
        lines.append("  FILE BY: %s   (%d days; raw last day %s)" % (o["file_by"], o["days"], o["raw_last_day"]))
        if "days_left" in o:
            lines.append("  days left: %d" % o["days_left"])
    for a in o["alternatives"]:
        lines.append("  later alternative: %s — %s" % (a["date"], a["basis"]))
    for w in o["warnings"]:
        lines.append("  ! %s" % w)
    lines += ["  authority: %s" % o["authority"], "  where: %s" % o["venue"], "  status: %s" % o["status"]]
    if o["note"]:
        lines.append("  note: %s" % o["note"])
    return "\n".join(lines)


def period_label(r):
    if r.get("years"):
        return ("due %dy" if r.get("kind") == "due" else "%dy") % r["years"]
    if not r["days"]:
        return r.get("period", "—")
    return ">%d" % r["days"] if r.get("kind") == "wait" else str(r["days"])


def cmd_rules(a):
    rows = [dict(id=k, **{x: v for x, v in r.items()}) for k, r in RULES.items()]
    emit({"rules": rows}, a.json, lambda o: "\n".join(
        "%-22s %-6s %s\n%29s trigger: %s\n%29s %s [%s]" % (r["id"], period_label(r), r["what"], "",
                                                          r["trigger"], "", r["authority"], r["status"])
        for r in o["rules"]))


def cmd_compute(a):
    if a.rule not in RULES:
        raise SystemExit("Unknown rule %r. Run `clock.py rules`." % a.rule)
    o = compute(a.rule, parse_date(a.trigger), a.as_of)
    emit(o, a.json, text_compute)


def cmd_holidays(a):
    h = holidays(a.year, a.baton_rouge)
    o = {"year": a.year, "baton_rouge": a.baton_rouge, "holidays": [{"date": d.isoformat(), "name": n} for d, n in sorted(h.items())],
         "also": "Every Sunday, and every Saturday (half-holiday statewide, whole holiday in Orleans, Baton Rouge and "
                 "parishes that declare it; C.C.P. 5059(C) counts a half-holiday as a legal holiday). Not included: "
                 "parish-option days and governor's proclamations."}
    emit(o, a.json, lambda o: "\n".join(["%s  %s" % (x["date"], x["name"]) for x in o["holidays"]] + ["", o["also"]]))


def cmd_ldeq(a):
    until = a.until or a.as_of
    since = a.since or (until - dt.timedelta(days=120))
    docs, total = edms_docs(a.ai, since, until)
    decs = ldeq_decisions(docs, a.as_of)
    o = {"ai": str(a.ai), "searched": {"document_dates": [since.isoformat(), until.isoformat()], "documents": total,
                                       "read": len(docs)},
         "as_of": a.as_of.isoformat(), "decisions": decs,
         "rule": {k: RULES["ldeq-appeal"][k] for k in ("trigger", "authority", "venue", "note")}}
    if total > len(docs):
        o["gap"] = "%d documents in range, %d read; narrow --since/--until" % (total, len(docs))

    def text(o):
        out = ["LDEQ final decisions, AI %s, document dates %s to %s (%d documents read), as of %s" % (
            o["ai"], o["searched"]["document_dates"][0], o["searched"]["document_dates"][1], o["searched"]["read"], o["as_of"])]
        if o.get("gap"):
            out.append("! " + o["gap"])
        if not o["decisions"]:
            out.append("No Final Permit documents in this range. EDMS entry lags the document date by about a week.")
        for x in o["decisions"]:
            out.append("")
            out.append("Decision dated %s  %s" % (x["decision_date"], ", ".join(x["activities"])))
            for d in x["documents"][:8]:
                out.append("  - %s (entered %s) %s" % (d["description"][:100], d["entered"], d["url"]))
            if len(x["documents"]) > 8:
                out.append("  ... %d more" % (len(x["documents"]) - 8))
            for m in x["mailing_evidence"]:
                out.append("  mailing evidence: %s dated %s (entered %s)" % (m["kind"], m["document_date"], m["entered"]))
            out.append("  earliest window: file by %s (30 days from the decision date)" % x["earliest"]["file_by"])
            if x.get("likely"):
                out.append("  likely window: ends %s (%s)" % (x["likely"]["file_by"], x["likely"]["basis"]))
            for d in x["appeal_documents"]:
                out.append("  appeal on file: %s dated %s %s" % (d["description"][:100], d["document_date"], d["url"]))
            out.append("  STATUS: %s" % x["status"])
        out += ["", "Authority: %s. %s" % (o["rule"]["authority"], o["rule"]["note"])]
        return "\n".join(out)
    emit(o, a.json, text)


def cmd_titlev(a):
    page = open(a.html, encoding="utf-8").read() if a.html else fetch_text(EPA_LA)
    rows, updated, odd = epa_rows(page)
    if not rows:
        raise SystemExit("EPA's table had no rows; the page layout may have changed: %s" % EPA_LA)
    sel = rows
    if a.ai:
        sel = [r for r in sel if r["ai"] == str(a.ai)]
    if a.permit:
        sel = [r for r in sel if norm_permit(a.permit) in norm_permit(r["permit"])]
    if a.term:
        rx = re.compile(r"\s+".join(map(re.escape, a.term.split())), re.I)
        sel = [r for r in sel if rx.search(r["company"])]
    out_rows = [titlev_row(r, a.as_of) for r in sel]
    if a.upcoming:
        out_rows = [r for r in out_rows if r.get("file_by") and r["file_by"] >= a.as_of.isoformat()
                    or not r.get("review_end")]
    out_rows.sort(key=lambda r: r.get("file_by") or "9999")
    o = {"source": EPA_LA, "table_updated": updated, "rows_in_table": len(rows), "as_of": a.as_of.isoformat(),
         "matches": out_rows, "unparsed_rows": odd,
         "rule": {k: RULES["titlev-petition"][k] for k in ("trigger", "authority", "note")}}

    def text(o):
        out = ["EPA Louisiana Title V timeline (updated %s, %d rows), as of %s" % (o["table_updated"], o["rows_in_table"], o["as_of"])]
        if not o["matches"]:
            out.append("No matching rows. Absence from the table can mean LDEQ hasn't sent the proposed permit yet.")
        for r in o["matches"]:
            out.append("")
            out.append("%s  AI %s  permit %s" % (r["company"], r["ai"] or "?", r["permit"]))
            out.append("  EPA review ends %s; EPA petition date %s; review end + 60 = %s" % (
                r["review_end"], r["epa_petition_end"], r.get("raw_petition_end")))
            if r.get("file_by"):
                out.append("  FILE BY: %s" % r["file_by"])
            out.append("  status: %s" % r["status"])
            if r["comments"]:
                out.append("  EPA comments: %s" % r["comments"][:300])
            for w in r["warnings"]:
                out.append("  ! %s" % w)
        if o["unparsed_rows"]:
            out.append("\n%d row(s) could not be parsed" % len(o["unparsed_rows"]))
        out += ["", o["rule"]["note"]]
        return "\n".join(out)
    emit(o, a.json, text)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--json", action="store_true")
    p.add_argument("--as-of", type=parse_date, default=dt.date.today(), help="date to compute status from (default today)")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("rules")
    s.set_defaults(fn=cmd_rules)
    s = sub.add_parser("compute")
    s.add_argument("rule")
    s.add_argument("trigger", help="YYYY-MM-DD of the trigger event")
    s.set_defaults(fn=cmd_compute)
    s = sub.add_parser("holidays")
    s.add_argument("year", type=int)
    s.add_argument("--baton-rouge", action="store_true", help="include Inauguration Day (city of Baton Rouge)")
    s.set_defaults(fn=cmd_holidays)
    s = sub.add_parser("ldeq")
    s.add_argument("--ai", required=True)
    s.add_argument("--since", type=parse_date)
    s.add_argument("--until", type=parse_date)
    s.set_defaults(fn=cmd_ldeq)
    s = sub.add_parser("titlev")
    s.add_argument("--ai")
    s.add_argument("--permit")
    s.add_argument("--term")
    s.add_argument("--upcoming", action="store_true", help="only rows whose petition window hasn't closed")
    s.add_argument("--all", action="store_true", help="every row in EPA's table")
    s.add_argument("--html", help="parse a saved copy of EPA's page instead of fetching it")
    s.set_defaults(fn=cmd_titlev)
    # Let --json and --as-of appear after the subcommand too.
    for sp in sub.choices.values():
        sp.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
        sp.add_argument("--as-of", type=parse_date, default=argparse.SUPPRESS)
    a = p.parse_args(argv)
    if a.cmd == "titlev" and not (a.ai or a.permit or a.term or a.upcoming or a.all):
        p.error("titlev needs --ai, --permit, --term, --upcoming or --all")
    a.fn(a)


if __name__ == "__main__":
    main()
