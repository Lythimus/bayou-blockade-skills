# Agency submission mechanics

**The permit's own public notice is authoritative.** It states the submission address, the
deadline, and the contact for that specific action. Always read it and prefer it over anything
here. This file covers what the notice usually leaves out — appeal windows, what the agency
produces in response, and how hearings get granted.

---

## LDEQ (Louisiana Department of Environmental Quality)

**Submission**
- Online through the LDEQ Public Notice webpage (`deq.louisiana.gov/public-notices`)
- Email: `DEQ.PUBLICNOTICES@LA.GOV`
- Mail: the address stated in the public notice for that action

**Always include** the company and/or facility name, the **AI number**, and the **activity
tracking number (PER…)**. LDEQ says so explicitly; a comment that cannot be matched to a
docket is a comment that may not reach it.

Customer Service Center: (225) 219-LDEQ.

**Deadlines** are commonly 4:30 p.m. Central on the stated date. Comments filed before the
deadline enter the administrative record. Late comments may not.

**What LDEQ produces in response**
- A **Basis for Decision**
- A **Public Comments Response Summary**

Both are reasons to number comments and to ask for itemized response — a numbered comment that
goes unanswered in the summary is visible on the face of the record.

**Public hearings.** Which rule applies depends on the application:
- **New permits and major modifications covered by R.S. 30:2018(A)** (major air sources, hazardous
  waste TSD, solid waste disposal, major discharges): the department "may, and if requested shall
  conduct a public hearing on the environmental assessment statement in the parish where the facility
  is located" (2018(C)). A written request filed inside the comment period is enough; no showing is
  required by the statute. How LDEQ applies (C) in practice wasn't found, so add the showing anyway.
- **LPDES:** a hearing "whenever ... on the basis of requests, a significant degree of public
  interest" (LAC 33:IX.3117.A.1). The request states the issues (3115.A). Argue the showing:
  population within the affected area, number of parishes, permit duration, hearing attendance,
  volume of correspondence.
- **Solid waste:** request within 30 days of the draft decision's web publication (LAC 33:VII.513).
- **Part 70:** the notice states the request procedure (LAC 33:III.531.A.3.b.vii). Follow it.
- At a permit hearing, residents within two miles speak first after the applicant's presentation,
  then workers within two miles (R.S. 30:2017(B)).
- **Extensions:** LPDES commenters who show the need "shall be granted" more time (IX.3119,
  3121.A.4). Elsewhere it is a request. File on the noticed date until LDEQ extends in writing.
- **Early notice:** ask in writing under R.S. 30:2022(A) for notice of each application in the
  parish, and subscribe to LDEQ's parish email list of public notices. `bayou:hearing-turnout`
  drafts all of these. Note that LDEQ
distinguishes public *hearings* (comments enter the record, formal rules, hearing officer)
from public *meetings* (discussion format, comments do **not** enter the record). Only a
hearing preserves anything.

**Appeal** — La. R.S. 30:2050.21: an aggrieved person petitions the **19th Judicial District
Court** within **30 days** after notice of the action is given. Request written notice of the
final decision in the letter so that clock starts cleanly. Do not confuse this with
La. R.S. 30:2024, which governs the *applicant's* hearing request.

**The 30 days run from the day LDEQ mails the notice** to the commenter, by ordinary mail, to the
address in the comment (R.S. 30:2050.23(D): "effective when mailed"), not from the permit's date
and not from receipt. Put a mailing address in every comment, keep the envelope, and run
`bayou:decision-clock ldeq --ai <AI>` daily once a decision is pending: it reads the decision
documents and any affidavit of mailing from EDMS. Filing doesn't stay the permit (2050.22(B)).

**Title V permits have a second, federal clock.** After EPA's 45-day review, anyone may petition
EPA to object within 60 days, on issues raised in the comment (42 U.S.C. 7661d(b)(2);
`postures/title-v-petition.md`; `bayou:decision-clock titlev`). LDEQ can issue the permit before
EPA's review ends, so the two clocks start on different days. Comments on a Title V permit should
number every issue so the petition can cite comment and response pages (40 C.F.R. 70.12(a)(2)(v)–(vi)).

**Known record quirks worth checking every time**
- A permit may be absent from LDEQ's own live public-notices tracker even while its comment
  period is open. Check, and if it is missing, say so — it goes to notice adequacy.
- EDMS is the document system; the listing/search API works, but document *download* is
  reCAPTCHA-gated (`bayou:ldeq-edms-download` drives a real browser for bytes).
- Modeling files sometimes exist in EDMS but "cannot be displayed" through the standard
  interface. Ask for native files to be placed in the record.

---

## USACE (U.S. Army Corps of Engineers)

**Submission** — to the district that issued the public notice; for southeast Louisiana, the
**New Orleans District**. The notice states the file number, the comment address, and the
deadline (commonly 15–30 days, shorter than LDEQ's).

Reference the **permit application number** from the notice in the first line.

**Hearings and extensions** (`federal-hooks.md`): a written request inside the comment period,
stating reasons "with particularity", "shall be granted" unless the issues are insubstantial; a
denial comes in writing; "in case of doubt, a public hearing shall be held" (33 C.F.R. 327.4(b)–(c)).
The district may extend the comment period "up to an additional 30 days if warranted"
(325.2(d)(2)). A request extends nothing until the district says so.

**Scope** — Section 404 (dredge/fill) and Section 10 (navigable waters). Section 408 covers
alterations to federally authorized works such as levees, and is a **separate** permission from
404/10; the absence of a 408 review for construction adjacent to a federal levee is its own
comment.

Corps decisions run on a public-interest review balancing test, and NEPA applies — so
alternatives analysis and cumulative-impact arguments have direct statutory purchase here in a
way they do not in a Louisiana minor-source air permit.

**Section 106** runs under 33 C.F.R. 325 Appendix C ("permit area", short SHPO and ACHP clocks)
read beside 36 C.F.R. Part 800. The public notice states the Corps' current knowledge of historic
properties (Appendix C ¶4.a). Consulting-party requests go to the project manager named in the
notice, copied to the SHPO (`section106@crt.la.gov`). Argue it under `postures/section-106.md`,
as its own letter or its own headed section; `la-species-cultural-review` Step 5 drafts the
request.

**Species and fish habitat** (`federal-hooks.md`, "Endangered species and migratory birds" and
"Essential fish habitat"). The Corps permit is the federal action that brings in ESA Section 7 and
EFH consultation; a parish or state-only decision carries neither. Ask for the species list, the
biological assessment, and the Service's concurrence letter or biological opinion with its
incidental take statement; and for the EFH Assessment, NMFS's conservation recommendations and the
Corps' written answer. Compare their dates with the decision. Section 7 has no public comment step
of its own, so make these points in the comment on the Corps notice, and send the fish-habitat
points to NMFS's Habitat Conservation Division during the comment period. Find the species and
habitat with `la-species-cultural-review` Steps 2b–2d and the fishery with `bayou:la-fisheries`.
Eagles have their own statute and permit program (`federal-hooks.md`, BGEPA entry).

---

## LADENR / Office of Coastal Management (LADENR-OCM)

Coastal Use Permits. The notice states the CUP number and deadline. Consistency with the
Louisiana Coastal Resources Program is the operative standard, and the coastal-use guidelines
are the hook. Cross-reference CPRA Coastal Master Plan projects where a proposed activity
conflicts with planned restoration or risk-reduction work.

**Federal consistency** (`federal-hooks.md`, "Coastal Zone Management Act"). When the project also needs a
Corps, FERC or other federal authorization, Louisiana's program treats the CUP as its consistency answer, so
put the consistency grounds in the CUP comment, ask the state to say so in the decision, and copy the federal
agency. A project exempt from a CUP needs a separate determination. Objections must cite specific guidelines
(LAC 43:I.701–719). **Fishing** points use 701.F.17, 701.G and 707.E with numbers from `bayou:la-fisheries`;
essential-fish-habitat duties bind federal agencies only.

**Cumulative, climate and environmental-justice points on a CUP:** read the Commonwealth LNG, CP2 and
Evangeline Pass entries in `louisiana-hooks.md` first. The 2025 ruling that vacated an LNG permit is a
district court's, the permit was reissued, and both appellate decisions favored the agency.

**After the decision** (R.S. 49:214.35, amended 2026): a written request for reconsideration to the
secretary within **10 days** of the final permit's **posting on DCE's website**, and judicial review
in the district court of the parish where the use is situated within **30 days** of the posting (or
of the reconsideration decision). Nobody is mailed the start of the clock: watch the posting
(`bayou:la-coastal-use-permits`, `bayou:campaign-watch`) and compute with `bayou:decision-clock
compute cup-review <posting date>`. Any aggrieved person, or any other person adversely affected by
the decision, may appeal (R.S. 49:214.30(D)), so the comment should say how the use affects the
commenter.

## LADENR / Office of Conservation (orders, Class VI)

Suits over a Conservation order, rule or regulation go to the district court of the parish of the
secretary's principal office, within **60 days** of the action, or for an adjudication within 60
days after the final decision is posted on the department's website (R.S. 30:12(A)(2), amended 2026), after exhausting
administrative remedies; review is on the record. Whether Class VI permit decisions are reviewed
under this section is not established (`louisiana-hooks.md`).

---

## FAA (Federal Aviation Administration)

FAA acts in two postures, and each takes a different route.

**Rulemaking** (`postures/rulemaking.md`), e.g. FAA-2026-8614:
- Submit through the Federal eRulemaking Portal, `regulations.gov`, under the docket number
  (FAA-YYYY-NNNN). The NPRM also lists mail, hand-delivery, and fax addresses.
- Put the docket number, notice number, and RIN in the first lines.
- The portal returns a **comment tracking number**. Keep it as proof of timely filing; the FAA
  campaign recorded it in its research memo.
- Comments are posted publicly, including anything personal in them.
- The NPRM usually closes with numbered questions. Answer them under their own labels.

**Licensing** (`postures/permit.md`): launch/reentry site and vehicle operator licenses under
14 C.F.R. Parts 420/433/450. Public participation mostly runs through the NEPA document for the
license (an EA or EIS comment period), not the license itself. The notice states the address.
Airspace and obstruction matters (Form 7460-1, Notice of Proposed Construction) run through a
separate aeronautical study process. A license is a federal action, so ESA Section 7 and EFH
consultation attach to it; look for the biological assessment or opinion and the EFH Assessment in
or beside the EA or EIS (`federal-hooks.md`).

---

## FERC (Federal Energy Regulatory Commission)

Interstate gas pipelines and compressor stations, and LNG terminals, under the Natural Gas Act
(CP dockets, with a PF pre-filing docket first for LNG). Find the docket, its notices and its
intervenors with `bayou:ferc-elibrary`. The notice states the comment or intervention date; the
eLibrary description does not.

**Submission** — through FERC Online (eFiling, or eComment for a short individual comment),
under the docket number with its sub-docket (`CP22-21-000`). Scoping comments filed in the PF
docket are part of the NEPA record.

**Comment, protest, or intervene.** A comment or protest does not make the filer a party
(18 C.F.R. 385.211(a)(2)). Only a party can seek rehearing and go to court, so a group that may
litigate must **move to intervene** (385.214). The motion states the movant's position and its
interest in enough factual detail (385.214(b)). A motion filed within the draft EIS comment
period is deemed timely (380.10(a)(1)(i)); after the deadline it must show good cause.

**After the order** — rehearing within **30 days** of the order, by a party, stating every ground
specifically (15 U.S.C. 717r(a); 385.713(b)). A court will not consider an objection that was
not urged in the rehearing request, absent reasonable ground (717r(b)). If FERC does not act in 30 days, the request may be deemed denied.
A petition for review is due within **60 days** of the order on rehearing, in the D.C. Circuit or
the circuit where the natural-gas company is located or has its principal place of business
(717r(b)).

**Species and fish habitat.** A certificate is a federal action, so ESA Section 7 and EFH
consultation attach to it (`federal-hooks.md`). NMFS's recommendations and FERC's answer are filed in
the docket; the *Commonwealth LNG* entry there shows the four dates to line up.

**CEII.** Alignment sheets and detailed design are often CEII. An intervenor can get them from the
filer under a protective agreement (388.113(g)(4)); `bayou:ferc-elibrary get` lists the route.

---

## State Mineral and Energy Board (SMEB) / DCE Office of State Resources

CO2 storage, oil and gas, and wind operating agreements on state land and water bottoms
(R.S. 30:209(4)(e)). Before the Board's two-thirds vote, OSTR notifies the parish governing
authority and a hearing officer holds a public hearing **in each affected parish**, under R.S. 30:6.
Under the 2025 Sequestration Agreement Procurement Guidelines (§10) the hearing follows
Conditional Approval, and the operator may answer comments within 10 days of it.
`bayou:la-state-lands` maps the existing CCS agreements (`ccs`), measures an AoR against them
(`overlap`), and reads this month's agenda (`smeb`).

**Submission**: oral or written comment at the parish hearing, and written comment to OSTR
under the docket number in the hearing notice (e.g. `OMR 23-01`). The notice gives the comment deadline. Comments "may have a material bearing on
the final terms" (Guidelines §10.03): ask for specific conditions, not just denial.

---

## LPFA and other Louisiana conduit bond issuers (`postures/financing.md`)

Covers LPFA, parish Industrial Development Boards, LCDA, and ports that issue on behalf of
private borrowers.

**Submission**
- A **written comment to the issuer's President/CEO** (the LPFA notice names the officer and
  gives a phone number), delivered **before** the TEFRA hearing. Ask that it be entered into
  the hearing record.
- Speaking at the hearing is optional. The written letter is what persists. Use
  `bayou:hearing-prep --oral` for a spoken version.
- There is no portal, docket, or tracking number. Keep proof of delivery.

**Put in the RE line** the bond series exactly as noticed and the hearing date. Once the State
Bond Commission publishes its agenda, add the **SBC docket number and item**.

**What the issuer produces:** nothing formal. There is no response summary, and IRC § 147(f)
requires none. Ask for:
- transmittal of the letter to the SBC;
- written notice of the board's action;
- written notice of the notice-of-sale publication date.

**Next venue: the State Bond Commission.**
- La. R.S. 9:2347(H) requires SBC approval for every public-trust bond issue.
- The SBC meets monthly and publishes a preliminary agenda with docket numbers ahead of each
  meeting. Check it with `bayou:la-bond-dockets`. It may carry facts the notice does not, such as
  a "(Volume Cap)" caption. The same skill reads the minutes for the outcome, and it reads the
  agenda footer for how to email comments to the Commission before the meeting.
- The SBC is chaired by the State Treasurer and made up of elected officials, so it answers to
  public pressure in a way the issuer's board does not.
- The interval between the TEFRA hearing and the SBC vote can be days, as with LPFA/HPLS (three
  days). Ask the issuer to transmit comments before the vote.

**Terminal clock:** La. R.S. 9:2347(G). The bonds become incontestable 30 days after
publication of the **notice of sale**, which comes after SBC approval and at least 7 days before
the sale. See `louisiana-hooks.md`.

---

## LED / Board of Commerce and Industry: ITEP, Quality Jobs, Enterprise Zone, RTA (`postures/financing.md`)

The BCI approves incentive contracts. Louisiana Economic Development (LED) staffs it and holds the
filings. Research the application first with `bayou:itep-lookup`. The FastLane public report has
no attachments, so the application's asset list comes only from the board packet (below).
Verified 2026-11-23.

**Submission**
- **A written comment filed with LED before the board meeting date.** LAC 13:I.555(A)(2) (2025
  rules): "The board will receive all public comment given at the board meeting, or any written
  comments filed with LED prior to the board meeting date." The rule names no address. Email the
  comment to the board-packet address below, ask that it go to each board member, copy
  LEDPublicRecords@la.gov, and phone LED (225-342-3000) to confirm which ITEP staff address should
  receive it. Keep proof of delivery. There is no docket or tracking number.
- **Speaking at the meeting.** The transcripts show the chair reading each program block
  (Quality Jobs, RTA, EZ, then ITEP by rule set) and asking "Any comments from the public?" before
  the vote (transcripts of 12/3/2025 and 6/24/2026). They don't show whether a sign-up sheet or
  card is used, so phone LED before the meeting to ask how to sign up for a project ID. Items move
  in batches; Titanium (20250139-ITE) was one of 11 applications approved in a single motion.
- **Board packet:** LEDBoardPacketRequest@la.gov, printed on every agenda. Ask for the application
  and attachments, the Local ITEP Committee recommendation or the company's evidence of 45 days'
  notice (§549(C)(1)(b)), and LDR's letter under §551.
- **Public records:** LEDPublicRecords@la.gov, or Custodian of Records, LED, P.O. Box 94185, Baton
  Rouge, LA 70804-9185 (LED public-records page, checked 2026-11-23). LED's published street
  addresses disagree (617 North Third Street on one page, 100 North Street, 7th Floor on others),
  so use the P.O. box or email.
- **Meetings:** 2026 meetings were held in February, April, June, September, October and
  December (`bci_board.py meetings`). The September 2026 meeting was in the LaSalle Building,
  617 North 3rd Street, LaBelle Room, Baton Rouge, at 9:30 a.m. Take the date, place and project ID
  from the posted agenda. FastLane's board date for a project (`fastlane.py search`) is set before
  the agenda posts.

**Put in the RE line** the project ID, company as filed, project name, parish and board date
("ITEP Project Application 20260133-ITE, Entergy Louisiana, LLC, …, Board meeting of December 2,
2026").

**What the board produces:** no response to comments. Minutes are court-reporter transcripts
posted months later. Ask for written notice of the board's action.

**Next venues:**
- **The Local ITEP Committee** (2025 rules, §549) acts before the board. It has a 45-day window
  from notice, need not meet, and its silence is "deemed accepted". Its recommendations "are not
  dispositive and do not bind the governor or the board" (§549(E)). Its members can still write to
  the board after the window. FastLane's `lic_due` gives the window's end.
- **The Governor.** After the company and board sign, the contract goes to the Governor with any
  committee recommendation attached. It is not effective until the Governor signs (§557(F)–(G)).
- **Renewal is not a real second chance.** Contracts "shall be renewed unless the particular
  circumstances indicate bad faith on the part of the company" (§561(B)).

**Terminal clock:** the board vote, then the Governor's signature. No appeal statute attaches to a
BCI incentive vote, so don't cite one.

---

## Lenders, export-credit agencies and the US NCP (`postures/private-finance.md`)

`--agency lender|exim|jbic|ncp`. The facts come from `bayou:financier-map` (FINANCIERS.md, `finance.py
eca`). Routes and windows were verified 2026-11-21; the posture file has the table.

**Lenders (`lender`).** There is no portal and no record. The user sends the memo
(`skills/financier-map/templates/lender-memo.md`), after counsel review, to a department mailbox or the
address the institution publishes for environmental and social concerns, never to a named officer.
Keep proof of delivery. Nothing is owed in response.

**US EXIM (`exim`).** Comment through the Environmental and Social Project Information and Concerns
page, citing the project's `AP…XX` reference. EXIM keeps a public registry of complaints. The Board
agenda has no public-comment item. The comment must arrive before `not_before` (ESIA date + 30 days).

**JBIC (`jbic`).**
- **Before loan signing:** JBIC's inquiry form, citing the project reference number.
- **After signing:** a formal objection to the Examiner for Environmental Guidelines, from two or more
  host-country residents (or their agent with written authority).
- Check the window in the posture file before filing.

**K-SURE.** Email environment@ksure.or.kr to ask for the ESIA (`--agency other`). It has no
environmental complaint route.

**US NCP (`ncp`).** Email a specific-instance submission to USNCP@state.gov. The NCP sends a written
response within two weeks. Explain the confidentiality trade-off first (posture file). From a 2025
filing: attach the submission and every exhibit as PDFs (the NCP shares them with the
company; links weren't enough); list the company contacts already tried; with a foreign parent, the
US and home-state NCPs agree on a lead and ask the submitter's preference (`bayou:commitment-map`).

---

## Parish and municipal land-use bodies (`postures/land-use.md`)

Covers planning and zoning commissions, boards of adjustment, and parish and city councils. Local
practice varies by parish. No statewide filing system was found, so the notice, the body's rules and
the clerk or planning office are the sources.

**Submission**
- Written comment to the clerk or planning department named in the notice, asking that it be entered in
  the record of the case. Send it **before** the meeting, to **each** body that will act.
- Speak as well if you can. R.S. 42:14(D) requires a comment period before a vote, and the body may set
  reasonable rules, such as time limits or sign-up. `bayou:hearing-prep --oral` prepares remarks.
- No portal or tracking number should be assumed. Keep proof of delivery.
- Ask staff for the **packet date**: the date a comment must arrive to go out with the agenda. It can fall before the staff report posts. For example, St. Charles Parish P&Z staff said by email (2026-11-13), for a 12/3/2026 Commission meeting, that comments received by Friday 11/20 (13 days ahead) go to the Commissioners with their agenda. Later comments are handed out at the meeting, and all go into the record and the case file. If the packet date comes before the staff report, send on the record as it stands and supplement after it posts. Whether a commission's case file goes to the council wasn't established.

**Put in the RE line** the case number, ordinance number, agenda item and hearing date. These often differ
between commission and council.

**What the body produces:** no response to comments was found to be required. Look for the staff report,
the commission's report to the council (R.S. 33:4780.45), the minutes, and for a plat disapproval, the
stated ground (R.S. 33:113). Ask for written notice of the decision.

**Next venue:** usually commission to council, or board of adjustment to district court. Which applies,
and any local appeal step, depends on the local code. See the posture file's clock table.

---

## General, any agency

1. **Confirm the deadline from the notice itself.** Never from memory, never from a secondary
   summary. Never guess.
2. **Request written notice of the final decision** — it starts the appeal clock and confirms
   the agency has your address.
3. **Keep proof of timely submission** — the email, the portal confirmation, the postmark.
4. **File the whole thing before the deadline.** A brilliant comment filed late is not in the
   record, and nothing else in this skill matters if that happens.
