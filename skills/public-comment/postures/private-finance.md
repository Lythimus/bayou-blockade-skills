# Posture: private finance

The money behind a private project that comes from outside Louisiana's public bond process. It has
three routes:
- **Lenders:** banks and funds in a project's credit facility, and Equator Principles financial
  institutions (EPFIs) screening it. They are private, and they owe nobody a response.
- **Export-credit agencies (ECAs):** US EXIM, JBIC, K-SURE and other OECD ECAs screening a Category A
  or B project. They are public bodies deciding on public support.
- **Grievance mechanisms:** a JBIC objection, a US National Contact Point (NCP) specific instance, or
  EXIM's concerns page.

**Boundary with `financing.md`.** A Louisiana conduit issuer, a TEFRA hearing, a State Bond
Commission approval, or a PILOT or cooperative endeavor agreement belongs to `financing.md`. There,
requests end in Bond Counsel statements. A project with both private activity bonds and bank debt
gets two letters, and the user chooses which comes first. Ask; don't infer.

**Boundary with `corporate-commitments.md`.** Some companies are tied to a project without lending
to it: buyers under an MoU or offtake, JV partners, group parents, and the LPs of a fund that owns it.
Their letters, including an NCP specific instance against one of them, go in `corporate-commitments.md`
(facts from `bayou:commitment-map`). That posture reuses this file's US NCP interest, clock and
confidentiality rows.

**Primary sources, no filing yet.** No campaign has filed in this posture. Everything here comes from
the sources read on 2026-11-21 and listed in `skills/financier-map/SKILL.md` ("ECA and grievance
routes") and in `references/federal-hooks.md` ("Private finance and export credit"). Points marked
*not established* weren't read.

Build the facts with `bayou:financier-map` first. Its FINANCIERS.md gives each institution, role,
document date and source. Nothing goes into a letter unless it has a FINANCIERS.md row.

---

## Audience

| Route | Reader | What they evaluate in | How things actually fail |
|---|---|---|---|
| Lenders | credit risk, legal, E&S risk and ratings staff | conditions precedent, covenants, events of default, collateral value, schedule to commercial operation, the sponsor's disclosure, reputational risk | Nothing fails on the record. A lender quietly drops out of a syndicate, prices the risk, or adds a condition before the next drawdown, consent or refinancing. A letter works by putting record facts in front of diligence staff, framed as questions they would have to answer anyway. |
| ECAs | the ECA's E&S staff, and its board for large transactions | the ESIA, the agency's own E&S procedures, OECD Common Approaches ¶38–39, host-country law | The ECA defers its decision, adds E&S conditions, or declines support. ¶39 names "possible denial of support" as one outcome of considering comments. |
| JBIC objection | JBIC's Examiner for Environmental Guidelines | whether **JBIC itself** complied with its Guidelines for Confirmation of Environmental and Social Considerations (not whether the proponent broke the law) | The Examiner reports to JBIC's Executive Committee within 3 months of starting (extendable by 2), and may recommend measures to cure non-compliance. The Operational Department answers in writing within 1 month (procedure rev. May 2022, §§ 5–6). |
| US NCP | the State Department's NCP office | the OECD Guidelines for Multinational Enterprises, chapter by chapter | The NCP declines at initial assessment because of parallel proceedings, or the company refuses mediation. Even a good outcome is a statement or an agreement, not an order. |

**Translate every environmental finding into credit or E&S risk, or cut it.** It is the same rule as
`financing.md`:
- An unresolved permit challenge is schedule risk, and a covenant question if the facility requires
  permits to be final.
- Land loss or flood exposure at the site is collateral risk.
- A gap between the sponsor's SEC risk factors and the permit record is disclosure risk. Present it
  as a question; don't assert a securities violation.

Say that the reader isn't being asked to decide the permit dispute.

**Equator Principles.** The US is a Designated Country, so EP4 Principle 3 asks only for "compliance
with relevant host country laws, regulations and permits", and IFC standards are optional guidance.
An EP argument therefore works only through host law: an unresolved permit defect is an EP compliance
gap. Write "Equator Principles signatory (checked <date>)", never "bound".

## Interest (a gate only for a JBIC objection)

- **Lenders and ECAs:** not a gate. The section heading is **"Who we are."** Give residence or the
  organization's area, the relation to the site, and **no financial interest in the transaction**.
- **JBIC objection:** a hard gate. It must come from **two or more residents of the host country** who
  have suffered, or are likely to suffer, actual damage. For a Louisiana project, Louisiana residents
  qualify. They file under their real names. They may ask that their names be withheld from the
  project proponent, and an agent may file for them with written authority. Get each resident's
  consent in writing before naming them.
- **US NCP:** "a community affected by a company's activities, … an NGO, or an individual" with "a
  specified interest". State that interest in one paragraph.

**Never cite** La. R.S. 30:2050.21, "aggrieved person", "permit condition", "Response Summary", or
Bond Counsel (outside a bond letter).

## What each numbered request ends in

### Lenders: a question, never a demand

Every item ends in a **diligence question** that cites the record. Allowed forms:
- **A covenant or condition-precedent question.** "Do the conditions precedent to the next drawdown
  require [permit] to be final and non-appealable, and has the pending [appeal] (Docket …) been
  weighed against that condition?" Cite the facility's CP section only if you have read it in the
  filed exhibit.
- **A disclosure question.** "Has the sponsor's ESIA, or the independent engineer's report, addressed
  [the CPRA 50-year land-loss projection for the site]?"
- **A timeline question.** "Has the lender considered the [date] permit decision against the
  [scheduled commercial operation date] in the sponsor's [10-K, page]?"

**Non-participation is a conclusion the reader may reach. It is never a request.** Never ask a lender
to decline, withdraw, exit, or breach a signed or pending facility, and never threaten a boycott,
divestment or a publicity campaign in the letter. Asking a third party to break or refuse a contract
is the fact pattern behind a tortious-interference claim. Under *9 to 5 Fashions v. Spurney*, 538 So. 2d
228, 234 (La. 1989), one element of interference is intentionally causing a breach or making performance
more burdensome. Cited questions don't supply that element. A request to withdraw might.
`references/organizer-legal-risk.md` (Case law) has what that case and Kennedy settle and what they
leave open.

After financial close the facility is signed. What remains open:
- the next **consent or amendment**, which is the document `finance.py parties` reads;
- a **refinancing**;
- a **drawdown** under conditions precedent.

Time the letter to one of these, and say which.

### ECAs: disclosure, conditions, deferral or denial

An ECA is a public body deciding on public support, so a comment to it may ask for a decision. Each
request ends in one of these:
- **ESIA disclosure.** The full ESIA, with its annexes, public for at least 30 days before any
  decision (EXIM Procedures ¶9; Common Approaches ¶38).
- **A named condition on support.** "Support conditioned on [the Corps permit being final], and on
  [the community health assessment the ESIA omits]."
- **Deferral** until a named gap is closed.
- **Denial of support.** ¶39 names it. Tie the request to specific ESIA gaps, not to opposition to the
  project.

### Grievance mechanisms

- **JBIC objection:** a finding that JBIC did not comply with specific Guidelines provisions in this
  project, and the remedy sought. The request must describe the damage, the causal link, the remedy sought, and the attempts
  at dialogue with the proponent and with JBIC's operational department.
- **US NCP:** acceptance for good offices, with each breached Guidelines chapter named. The NCP
  publishes a Final Statement however the process ends, after the parties review it; nothing said in
  mediation goes into it without both parties' agreement.

## Leverage tiers

The shared principle and Tier 4 list are in `references/leverage.md`.

### Tier 1: a credit committee or an ECA cannot ignore it

| Finding type | Why it lands |
|---|---|
| **A pending legal challenge to a permit the project needs** (a Corps § 404 permit, an LDEQ air permit, a land-use approval) | Schedule risk, and possibly a CP or covenant problem. Cite the docket. Never predict the outcome. |
| **A Category A ESIA that isn't public, or was public for fewer than 30 days before the ECA acts** | A procedural failure under the ECA's own rules. Use `finance.py eca`: `not_before` is the ESIA date plus 30 days. |
| **The site's physical risk is absent from the sponsor's disclosure** (flood zone, subsidence, CPRA land loss, storm surge) | Collateral risk, framed as a question about the ESIA or the independent engineer's report. Use `bayou:fema-flood` and `bayou:cpra-master-plan`. |
| **A contradiction between the sponsor's SEC filing and the permit record** (start date, capacity, emissions, a disclosed legal proceeding) | Disclosure risk. Quote both documents with page numbers and ask which is correct. |

### Tier 2: builds the record

- **The full financing stack.** Private facilities (FINANCIERS.md), public bonds (`bayou:la-bond-dockets`)
  and incentives (`bayou:itep-lookup`). A lender may not know about the PILOT or the ITEP exemption.
- **The sponsor's or parent's enforcement history** (`bayou:epa-echo-search`, `bayou:doj-sec-search`).
  Give dates and case numbers, and say what was resolved.
- **An EP host-law gap,** only for an EPFI and only through a cited permit defect.
- **Comparable projects** that were delayed, cancelled or impaired, with primary sources.

### Tier 3: moves discretion

- **The record of community opposition** (comment counts, hearing turnout, a parish vote), framed as
  reputational risk, with counts taken from the record.
- **Timing:** the next consent, a refinancing, or the ECA's `not_before` date.

### Tier 4 for this posture (cut, in addition to the shared list)

- Any request that a lender decline, exit or breach a facility; any boycott, divestment or publicity
  threat.
- A bank officer's name, anywhere.
- "Bound by the Equator Principles"; an EP argument that bypasses host law.
- An exposure figure the documents don't state. A facility's total is not a lender's share.
- "Lender to the project" based on a press photo, a ribbon-cutting or a tombstone ad with no document
  behind it.
- Climate or moral arguments not tied to the financed asset (they may go in an ECA comment only
  through the ESIA's own climate or health sections).
- Claims that art. 971 protects the letter (see QA).

## Health-mechanism section

- **Lenders:** none. Health facts enter only as a contested permit or a reputational event.
- **ECAs and the JBIC objection:** a short section, tied to what the ESIA's community health and safety
  assessment omits or gets wrong. Cite the ESIA page.
- **US NCP:** only under the Guidelines' environment chapter, if the submission names it.

## Identifiers

- **Lender memo:** borrower legal name; the facility or instrument name exactly as in the document;
  the document title and "dated as of" date; the EDGAR accession and exhibit (or other source).
  Address it to a department or a published E&S mailbox, never to a named officer.
- **ECA comment:** the ECA reference (EXIM `AP…XX`, JBIC `2026-…`, K-SURE `PJ…`); the project name and
  location exactly as listed; the posting date, the ESIA date, and `not_before`.
- **JBIC objection:** the JBIC reference number; the loan signing date if published.
- **NCP submission:** each enterprise's legal name and home country; each Guidelines chapter and
  paragraph cited.
- `\filingid`: the reference number, or for a lender memo the borrower plus the document date.

## Relief-authority line

- **Lenders:** none. There's no relief list, only the questions, a timeline, and the candor section.
  Use `skills/financier-map/templates/lender-memo.md`, not `templates/comment.md`.
- **ECAs:** "Under [the ECA's procedures ¶] and OECD Common Approaches ¶38–39, we ask that [ECA]: (1)
  disclosure; (2) conditions; (3) deferral; (4) denial."
- **JBIC:** "Under JBIC's Guidelines and its objection procedure (rev. May 2022)…"
- **NCP:** "Under the OECD Guidelines for Multinational Enterprises, chapters [ ]…"

## Response owed and terminal clock

| Route | Response owed | Clock |
|---|---|---|
| Lenders | None | **Financial close** (the sponsor's press release, or an 8-K Item 1.01 or 2.03). After close: the next consent, amendment, refinancing or drawdown. A roster is true only on its document's date. |
| US EXIM | None formal. EXIM keeps a public registry of complaints. | **`not_before`** = ESIA availability date + 30 days (Procedures rev. 2025-04-08 ¶9). It is the earliest date EXIM may act, not a comment deadline: EXIM can act any day after it, so the comment must arrive before. Count from the ESIA date, not the posting date. |
| Other OECD ECAs | Comments "considered" (¶39) | Category A information public ≥ 30 calendar days before final commitment (¶38). Find each ECA's own list. |
| K-SURE | None stated | None stated. ESIA on request (environment@ksure.or.kr). |
| JBIC objection | The Examiner's report goes to the parties; the Operational Department responds within 1 month | Opens at **loan signing** and closes at the end of disbursement. For a listing under "documents not available at the time of decision-making", the window is 1 year after JBIC discloses its review results. Before signing, use JBIC's inquiry form. |
| US NCP | A written response to the submitter within 2 weeks of receipt; an Initial Assessment after the company responds; a public Final Statement at the end | None stated for filing. *Not established:* how long an Initial Assessment takes. |

**The NCP trade-off.** The NCP weighs pending court cases in admissibility, and its mediation needs a
**confidentiality agreement**, so what is said in mediation can't be used in the campaign. The user
makes that choice. Tell them before drafting.

**`--matrix` doesn't apply:** no one owes a response to comments. **`--handoff`** applies only to a
JBIC objection or an NCP submission that counsel will carry.

## Posture-specific QA

- **Counsel review before anything goes to a private institution.** The draft says "DRAFT — counsel
  review required" at the top until the user removes it. Kennedy and Spurney were read (V59), but neither
  addresses a letter to a lender, and no conditional privilege for one is established.
- **No accusation of a crime in the writer's own words.** Words accusing someone of a crime are
  defamatory per se, which presumes falsity and fault (*Kennedy*, 935 So. 2d at 675). Quote and cite the
  agency's or court's finding instead. Search the draft for "illegal", "unlawful", "fraud", "violated",
  "criminal" and "lied".
- **Every factual sentence cites a public record.** Every characterization is labelled as opinion, or
  framed as a question.
- **C.C.P. art. 971 coverage is not established for a private letter to a bank.** The article covers
  statements in or about legislative, executive or judicial proceedings and in public forums
  (`references/organizer-legal-risk.md`). Tie each fact to a pending proceeding's record, the closest
  fit, and never tell the user the letter is protected.
- **No request asks a private lender to decline, exit or breach.** Search the draft for "withdraw",
  "exit", "decline", "refuse", "divest", "boycott" and "urge you not to".
- **No bank officer's name.** Rosters are dated, and the memo says so.
- **"Signatory", never "bound".** Each EP flag carries the date it was checked.
- **ECA dates:** `not_before` is computed from the ESIA date, the retrieval date is stated, and `eca`
  is rerun the day before sending.
- **A JBIC objection names two or more consenting host-country residents,** with written consent on
  file.
- **The NCP confidentiality trade-off** was explained to the user before drafting.
- **No 2050.21, "aggrieved", "permit condition" or Response Summary language;** no Bond Counsel
  outside a bond letter.
