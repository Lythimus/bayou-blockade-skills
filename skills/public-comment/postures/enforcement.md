# Posture: citizen enforcement

Two filings about a facility's past violations, not about a pending permit:

- **Mode (a), notice for counsel:** a 60-day notice of intent to sue under Clean Air Act § 304 or Clean
  Water Act § 505, or a 30-day notice under La. R.S. 30:2026. This plugin drafts it for a lawyer. It
  never serves a notice.
- **Mode (b), settlement comment:** a comment on a proposed LDEQ penalty settlement (R.S. 30:2050.7) or
  a proposed federal consent decree (28 C.F.R. 50.7). The user files it.

**This file comes from primary sources.** No filing in this posture by the campaign exists to learn
from. The authorities are in `references/federal-hooks.md` ("Citizen enforcement") and
`references/louisiana-hooks.md` (R.S. 30:2026, 30:2050.7). Points not established are marked, and their
Verify-register numbers are given (V56–V58).

The evidence for both modes comes from `bayou:violation-ledger`: one row per violation, each row
screened for prior enforcement. Build the ledger first. If it has no rows inside the five-year window,
stop.

**Pick the mode from what is happening:**
- `violation-ledger settlements --ai <AI> --open` lists an open LDEQ settlement, or the Federal
  Register has a notice that a consent decree was lodged → **(b)**. Check the deadline first. If it has
  passed, say so and offer a 2050.7(C) letter asking for notice of future settlements.
- Otherwise, if the user wants the violations enforced → **(a)**, and the deliverable goes to counsel.

---

## Audience

**(a)** **The reader is the lawyer** who decides whether to serve the notice. After that, the facility's
lawyers and the regulators read it, to look for a defect. A notice fails in three ways:
1. **It doesn't identify a violation specifically enough** (40 C.F.R. 54.3(b), 135.3(a)). Anything not
   identified is outside the suit.
2. **It is filed too early.** The waiting period is mandatory, and a premature suit is dismissed
   (*Hallstrom*, 493 U.S. at 31, 33).
3. **Something bars it:**
   - a diligent government court action, under any of the three statutes;
   - for the CWA, a state administrative penalty action (*Lockett*);
   - for R.S. 30:2026, any LDEQ order on the same violation.

   On top of that, plan to show standing violation by violation. *Exxon II* required it (968 F.3d at
   367), and that opinion was vacated in 2023, so the Fifth Circuit has no settled rule; eight en banc
   judges would still require it (`federal-hooks.md`).

**(b) LDEQ's Office of Enforcement and the Secretary** decide whether to sign the settlement. The
Attorney General may reject it in writing for failure to follow the Act (2050.7(E)). For a consent
decree, the reader is DOJ's Environment and Natural Resources Division, which may withdraw its consent,
and then the court asked to enter the decree. The comment has to show the settlement is inadequate for
the violations in the facility's own record, using numbers.

## Standing

**(a) Standing is a gate. It is Article III injury, member by member and, to be safe, violation by violation.**
- Injury is shown by members' "reasonable concerns" about the pollution affecting their use of an area
  (*Laidlaw*, 528 U.S. at 183–84).
- Traceability: sort rows by *Exxon II*'s rubric. It is vacated and binds no court, but it is the most
  detailed sorting of evidence available:
  - a violation of a zero-emission standard, or one causing flaring, smoke or haze, is the easiest to
    trace;
  - a numeric exceedance with nothing a person could perceive needs more.
- The ledger's `perceptible` and `declarant_roles` columns carry this evidence, and the posture keeps
  member names out of the draft. Counsel collects declarations.
- Under the state statute, the test is "any person having an interest, which is or may be adversely
  affected" (30:2026(A)(1)).

Heading: "Interests of the noticing party and its members". **Never cite R.S. 30:2050.21's
aggrieved-person test.** It governs permit appeals, not citizen suits.

**(b) Interest, not a gate.** 2050.7(B) requires the Secretary to "invite and receive written public
comment". 50.7 extends the same opportunity to persons "not named as parties". Heading: "Commenter".
State where members live and work relative to the facility and the outfall or emission points the
settlement covers.

## What each numbered request ends in

**(a) A group of ledger rows under one standard,** stated the way 54.3(b) and 135.3(a) require:
- the standard;
- the activity;
- the responsible person;
- the location;
- the dates;
- the source document.

The notice's table is that list. `violation-ledger notice --statute cwa` drafts it from every row in the
window. Each claim in the cover memo to counsel ends in a decision for counsel to make: keep it, drop it,
or move it under another statute.

- *Example:* "Outfall 002, total sulfide, daily maximum and monthly average: 12 violations from
  September 2022 to June 2026. ECHO links each to WE-CN-23-00770 (CONOPP, 2025-09-03), and the
  settlement of that order is still open. Six of the 12 postdate the CONOPP. For the CWA penalty claim,
  decide whether the CONOPP (V56) or the settlement commenced a 309(g)(6) penalty action as to those
  six. For CWA injunctive relief, there is no (g)(6) bar."
- *Example:* "Permit 2520-xxxx-V0 condition 14: SO2 over the hourly limit during flaring on 6 days
  (ADVF T-2xxxxx and others). Each day is visible flaring, the easiest kind to trace to a person offsite.
  No court action was found, so the CAA bar screen is clear."

**(b) A change to the settlement, tied to ledger rows.** Each request ends in one of:
- a revised term (penalty, compliance schedule, coverage);
- a stated reason for the amount;
- a hearing under 2050.7(D);
- the Secretary declining to sign;
- the Attorney General's rejection under (E);
- DOJ withdrawing consent under 50.7(b).

Examples:
- "The settlement resolves WE-CN-23-00770 for $24,035.63. The facility's own DMRs show 54 violations
  in the five years before the earliest filing date, including 12 sulfide exceedances at Outfall 002. Ask for the amount
  to be recalculated to recover at least the economic benefit of noncompliance, and for the calculation
  to be released." (Norco, SA-WE-26-0055. Its comment period closed 2026-11-16, so this is a pattern
  example, not a live filing.)
- "11 violations postdate the 2025-09-03 order. The settlement either covers them expressly, with a
  penalty for them, or excludes them expressly, so they stay open to enforcement. It shouldn't release
  them by implication."
- "Sulfide violations continued after the order. Ask for a compliance schedule with stipulated
  penalties for Outfall 002 sulfide, not only a cash payment."

## Leverage tiers

| Tier | What it is |
|---|---|
| 1 | Violations in the facility's own reports (DMRs, Title V deviation reports, ADVFs) that **continue after an order**, or that **no action covers** (`link_status` and `possible_bar` in the ledger). A settlement amount set against the count of in-window violations and the statutory ceiling, labelled a ceiling |
| 2 | Violations a person could perceive (flaring, smoke, haze, odor) with declarant roles. Magnitude (exceedance percent). Recurrence of the same parameter at the same point |
| 3 | Other settlements on LDEQ's page, compared by violation type, not dollars alone. Community context tied to the outfall or emission point |
| 4 (cut) | Counts taken from ECHO with no source document. Health claims not tied to a ledger parameter. Calling a violation "barred" or "unaddressed" when the screen says "possible bar" or "link unknown". Plus the shared list in `references/leverage.md` |

## Health-mechanism section

**(a)** Leave it out of the notice. Health belongs in members' declarations, which counsel drafts.
**(b)** Include it only where the pollutant in a ledger row has a documented route to the people named in
the commenter section, and keep it to one paragraph.

## Identifiers (RE block and `\filingid`)

**(a)** Facility name; AI; NPDES/LPDES and Title V permit numbers; ICIS-Air ID; responsible entity and
its registered agent (Louisiana Secretary of State); every enforcement number the ledger's screen found.
`\filingid`: "Notice of intent: <statute>, <AI>".

**(b)** LDEQ settlement number (SA-…), the enforcement numbers it resolves, AI, Date To AG, the
settlement document link. For a consent decree: case caption, civil action number, DOJ reference number
and the Federal Register citation of the lodging notice. `\filingid`: the SA number or the civil
action number.

## Relief-authority line

**(a)**
- **CAA:** civil penalties and injunction under 42 U.S.C. 7604(a), with penalties assessed under
  7413(e) and paid to the Treasury (the court may direct up to $100,000 to mitigation projects,
  7604(g)(2)). Fees under 7604(d).
- **CWA:** 33 U.S.C. 1365(a), with penalties under 1319(d). Fees under 1365(d).
- **State:** R.S. 30:2026(A)(2)–(3).
- **Ceilings:** state the per-day ceilings with the 40 C.F.R. 19.4 citation, and label them ceilings.

**(b)** "Under La. R.S. 30:2050.7(B), the Secretary must invite and receive written comment before
signing. The commenter asks the Secretary to [revise / decline to sign], and asks for a public hearing
under 2050.7(D)." For DOJ: "Under 28 C.F.R. 50.7(b), the Department may withdraw consent where comments
disclose facts showing the proposed judgment is inappropriate, improper or inadequate."

## Response owed and terminal clock

**(a)**
- **Waiting period, not a deadline:**
  - `bayou:decision-clock compute caa-304-notice <postmark>` or `cwa-505-notice <postmark>`;
  - state route: `state-citizen-notice <return-receipt date>`.

  Each prints NOT BEFORE.
- **CWA:** also `cwa-309g6-120 <postmark>`. Filing on or before day 119 protects the penalty claim if
  LDEQ acts after the notice (*Lockett*).
- **Limitations:** each row's penalty claim expires 5 years after the violation (28 U.S.C. 2462;
  `penalty-limitations`). Pick rows with `violation-ledger summarize --filing-date <date>`, where the
  date is the planned filing date, not the notice date. Tolling during the notice period was not
  researched (V57).
- **No response owed.** The facility and the agencies owe no answer to a notice.

**(b)**
- **Comment by:** Date To AG + 45 days (`ldeq-settlement-comment`).
- **Response owed:** 2050.7's text requires the Secretary to "receive" comment. A written response to
  comments wasn't found in the text read, so don't promise one.
- **AG review:** 90 days of AG silence lets the Secretary sign (2050.7(E)).
- **Consent decree:** take the deadline from the Federal Register notice; 30 days is 50.7's minimum. DOJ
  files the comments with the court.

## Posture-specific QA

- The words "barred", "unaddressed" and "no enforcement" appear nowhere. The draft uses the ledger's
  "possible bar — for counsel" and "link unknown" exactly.
- Every row or request cites a source document a reader can open. ECHO alone counts as a lead, not a
  source, for any row in a notice.
- No member's name appears in the draft or the ledger. Declarants appear as roles.
- The five-year window is counted from the planned filing date, and rows outside it are listed, not
  dropped.
- Every dollar figure computed from the per-day maximum is labelled a statutory ceiling. *Tyson*'s
  per-day reading of averages is labelled out of circuit.
- Every waiting period is written as "not before" and was computed by `decision-clock`.
- **Mode (a), told to the user before anything else** (this belongs in Step 10's report too):
  1. **Fees run both ways under R.S. 30:2026.** A citizen who loses can owe the facility's fees, so
     prefer the federal routes with counsel.
  2. **The CWA 120-day race.** Counsel must be ready to file between day 61 and day 119 before the
     notice goes out.
  3. **Whether to serve is counsel's decision.** The plugin drafts and never sends.
- **Mode (b):** the deadline came from today's `settlements` run and `decision-clock`, and the
  2050.7(C) request-notice letter has been offered.
