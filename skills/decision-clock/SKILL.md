---
name: decision-clock
description: "Use when a final permit, order or vote has issued or is expected, or when asked how long there is to appeal: LDEQ appeal, Title V petition, coastal, Conservation, citizen-suit notice, settlement comment, export-credit and Corps NEPA deadlines."
allowed-tools: Bash, Read
metadata:
  freshness-cadence: "annual"
  freshness-watch: "EPA Louisiana Title V timeline table; EDMS mailing-evidence document types; appeal and petition periods in statute and rule; 42 U.S.C. 4336a(g) and 33 C.F.R. 333.15(e), 333.25, 325.2(d)(2), 327.4(b) for the NEPA rules"
  freshness-sources: "La. legal holidays (R.S. 1:55) | session | 2026 RS | 2027-08-01"
---

# Decision clock

Comment periods get tracked; the clocks after the decision get missed. This skill computes them from
primary sources and from the agencies' own records, and refuses to call a window closed when the record
doesn't support it.

Script: `skills/decision-clock/clock.py` (stdlib only). Every command takes `--json` and `--as-of
YYYY-MM-DD` (the date status is computed from; default today, set it for backtests).

The authorities and their traps are quoted in `skills/public-comment/references/louisiana-hooks.md` and
`federal-hooks.md`. Read those entries before putting a deadline in front of anyone.

## Commands

```bash
CLOCK=skills/decision-clock/clock.py
python3 $CLOCK rules                                   # every clock: days, trigger, authority, status
python3 $CLOCK compute ldeq-appeal 2026-11-20          # file-by date from a trigger date
python3 $CLOCK holidays 2027 --baton-rouge             # R.S. 1:55 holidays used for counting
python3 $CLOCK ldeq --ai 157847                        # LDEQ final decisions in the last 120 days + appeal windows
python3 $CLOCK ldeq --ai 198351 --since 2020-01-01 --until 2020-03-01 --as-of 2020-02-10   # backtest
python3 $CLOCK titlev --ai 26003                       # EPA review end and petition date for one facility
python3 $CLOCK titlev --permit 2520-00027-V27
python3 $CLOCK titlev --term "St Charles"
python3 $CLOCK titlev --upcoming                       # every Louisiana Title V window not yet closed
```

## The rules

| id | days | trigger | authority |
|---|---|---|---|
| `ldeq-appeal` | 30 | LDEQ **mails** notice of final action to the commenter | R.S. 30:2050.21, .23(D) |
| `titlev-petition` | 60 | end of EPA's 45-day review | 42 U.S.C. 7661d(b)(2); 40 C.F.R. 70.8(d) |
| `titlev-order-review` | 60 | **Federal Register notice** of EPA's order | 42 U.S.C. 7607(b)(1) |
| `cup-reconsider` | 10 | final CUP **posted** on DCE's website | R.S. 49:214.35(B) |
| `cup-review` | 30 | decision (or reconsideration) posted | R.S. 49:214.35(D)–(E); who may appeal, 214.30(D) |
| `conservation-order` | 60 | posting of the final decision on DCE's website | R.S. 30:12(A)(2) |
| `open-meetings` | 60 | the action | R.S. 42:24 |
| `boa-appeal` | 30 | decision filed in the board's office | R.S. 33:4780.47(A) |
| `zoning-officer-appeal` | 30 | officer's decision, per board rules | R.S. 33:4780.46(B)(2) |
| `bond-contest` | 30 | publication of the notice of sale | R.S. 9:2347(G) |
| `ferc-rehearing` / `ferc-review` | 30 / 60 | order / order on rehearing | 15 U.S.C. 717r |
| `rezoning`, `plat` | — | no statutory deadline found | see `postures/land-use.md` |
| `usace-404`, `class-vi` | — | not researched (V175) / open (V32) | — |
| `usace-pn-comment` | 15–30, set by the notice | the public notice date: take the closing date from the notice, don't compute | 33 C.F.R. 325.2(d)(2); hearing requests 327.4(b) |
| `nepa-ea-due` / `nepa-eis-due` | **agency due** 1 / 2 years | the earliest of the EA/EIS determination, a complete right-of-way application, or the notice of intent | 42 U.S.C. 4336a(g); 33 C.F.R. 333.15(e), 333.25 |
| `caa-304-notice` / `cwa-505-notice` | **not before** 60 | notice given (postmark date if mailed) | 42 U.S.C. 7604(b)(1)(A); 33 U.S.C. 1365(b)(1)(A); 40 C.F.R. 54.2(d), 135.2(c) |
| `state-citizen-notice` | **not before** 30 | return-receipt date of the certified notice | R.S. 30:2026(B)(1) |
| `caa-304-epa-duty` | **not before** 60 | notice to the Administrator | 42 U.S.C. 7604(a)(2), (b)(2) |
| `cwa-309g6-120` | 119 | the CWA notice date: file "before the 120th day" | 33 U.S.C. 1319(g)(6)(B)(ii) |
| `ldeq-settlement-comment` | 45 | "Date To AG" on LDEQ's settlements page | R.S. 30:2050.7(B) |
| `doj-consent-decree` | — | Federal Register notice of lodging: take its date, don't compute | 28 C.F.R. 50.7 |
| `penalty-limitations` | 5 years | the violation | 28 U.S.C. 2462 |
| `eca-category-a-30` | 29 | the **ESIA availability date** on EXIM's pending table (not the posting date); the agency may act from day 30 | EXIM Procedures (rev. 2025-04-08) ¶9; OECD Common Approaches ¶38–39 |

**Waiting periods are not deadlines.** The four "not before" rules give the earliest day a citizen suit
may be filed. The tool prints `NOT BEFORE`, never `FILE BY`, and moves the date only *later*, to the next
day that isn't a weekend (federal) or Louisiana legal holiday (state). Filing a day early means dismissal
(*Hallstrom*, 493 U.S. at 31, 33). For a CWA notice, run both `cwa-505-notice` and `cwa-309g6-120` from
the same notice date: the suit goes in after the first and on or before the second. The ledger and the
notice draft come from `bayou:violation-ledger`.

**Agency deadlines are not filing deadlines.** `nepa-ea-due` and `nepa-eis-due` print `AGENCY DUE BY`,
never `FILE BY`, and don't move for weekends. They say when the Corps is expected to close the record, so
comments, studies and hearing requests go in well before. The agency may extend them after consulting the
applicant, and only a project sponsor may petition a court over a missed one (4336a(g)(2), (g)(3)(A)), so
a missed date is not a commenter's defect. The Corps usually decides an EA is needed when the public
notice goes out (333.15(e)(1)), so the notice date is the working trigger for an EA. The `federal-review`
posture in `bayou:public-comment` uses these clocks.

## How dates are counted

- **The file-by date is always the plain calendar count**, moved *earlier* to the last day that isn't a
  legal holiday when the count ends on one. That is the date to plan around.
- **Later alternatives** are printed separately and labelled as counsel's fallback: the C.C.P. 5059(A)
  rollover of a holiday last day, and for DCE clocks (coastal use permits, Conservation) the 5059(D)(1)
  reading that leaves Saturdays, Sundays and holidays out of the whole count (untested, V31). 5059(D)(2)
  excludes DEQ, so LDEQ appeals get no (D)(1) alternative.
- Every Saturday counts as a legal holiday: R.S. 1:55(A)(2) makes Saturday afternoon a half-holiday
  statewide, and 5059(C) treats a half-holiday as a legal holiday. Parish-option days (local Mardi Gras
  ordinances, the Friday before a Saturday holiday) and governor's proclamations are **not** included;
  Inauguration Day is included only for clocks whose court sits in Baton Rouge, and is computed.
- Federal clocks are calendar days. A weekend last day is flagged, not moved; federal rollover rules were
  not checked here.

## LDEQ: when did the 30 days start?

`ldeq --ai` reads EDMS by **document date** and groups final-decision documents (subtype Final Permit,
or a basis-for-decision / response-to-comment document) by date. For each decision it prints:

- **earliest window** — 30 days from the decision date. The notice can't have been mailed before the
  decision, so filing inside this window is always timely. File here when you can.
- **likely window** — 30 days from an **affidavit of mailing** if EDMS has one (Nucor Convent: permit
  2023-09-20, affidavit 2023-09-28). Without one, the earliest **returned notice of final permit action**
  gives an *upper bound* only: the mailing was on or before it.
- **status** — `open`, `probably open` (past the earliest window, inside the affidavit's), `probably
  closed` (only on an affidavit), or `unknown`. It never says closed on the permit date alone.
- **appeal on file** — a Legal-function petition for review dated within 120 days.

Backtests (2026-11-17): Formosa (AI 198351) permits 2020-01-06, earliest returned notice 2020-01-15,
likely window ends **2020-02-14**, the day the 19th JDC petition was filed. Nucor Convent (AI 157847):
earliest 2023-10-20, likely 2023-10-27.

**Run it daily, not weekly, once a decision is pending.** EDMS entry lags the document date by about a
week (Nucor: dated 9/20, entered 9/27), and returned mail can be entered months late (Formosa: dated
2020-01-15, entered 2020-05-13). Its absence proves nothing. The notice the commenter receives is better
evidence than anything in EDMS: keep the envelope.

## Title V: two dates, file by the earlier

`titlev` parses EPA's [Louisiana operating permit timeline](https://www.epa.gov/caa-permitting/operating-permit-timeline-louisiana)
(one table: company with "AI NNNN", authorization number, 45-day review end, 60-day petition end,
comments). For each row it prints review end + 60 and EPA's listed date. EPA's listed dates run 60–65
days after review end; EPA has treated its own listed date as the deadline (Nucor Convent, filed day 63,
found timely in the 2024-09-27 order), but **file by the earlier**. Filing is electronic and proved by
time stamp (70.12(b)), so a weekend date is usable.

Read the comments column: an objection, a suspension or a revised proposed permit restarts the 45-day
review (70.8(a)(1)(ii)). Rows appear before review ends, so `--upcoming` is also the earliest warning
that a petition window is coming. A facility absent from the table may not have reached EPA yet.

The petition carries only issues raised with reasonable specificity in comments, and since 91 FR 61026
(effective 2026-10-26) not claims that NSR/PSD terms were set wrong; those go to the 30-day state appeal.
Draft it with `bayou:public-comment --posture title-v-petition`, and build the issue-preservation matrix
with `--matrix`.

After EPA rules, the 60 days for the Fifth Circuit run from **Federal Register notice** of the order
(`compute titlev-order-review <FR date>`); find it with `bayou:federal-register-search`.

## Standing watch

`bayou:campaign-watch` has a `titlev` source (EPA rows for the watched AIs and terms, deadline = file-by
date) and its `edms` source puts an "earliest" appeal deadline on every new Final Permit document. Use
those to be told; use this skill to compute and explain.

## Rules for output

- Give the file-by date, the trigger and the authority together. Never a bare date.
- Say "not established" where the rules table says so. Don't fill the gap with a guess.
- These are planning dates for organizers, not legal advice. Anyone planning to file should talk to a
  lawyer before the earliest date, not the last one (`references/legal-help.md`).

## Open (Verify register)

- V31: the 5059(D)(1) reading for DCE clocks.
- V32: whether Class VI decisions are reviewed under R.S. 30:12.
- V175: the route to court against a Corps permit or NEPA decision (cause of action, limitations period,
  venue). Federal rollover rules were not researched.
