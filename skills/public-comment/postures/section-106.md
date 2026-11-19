# Posture: Section 106 consultation

Comments, objections and consulting-party letters in the National Historic Preservation Act § 106 review of a
federal undertaking: 54 U.S.C. 306108; 36 C.F.R. Part 800; for Corps permits, 33 C.F.R. Part 325 Appendix C.
Authorities and traps: `references/federal-hooks.md`, "Section 106".

This file comes from primary sources (statute, Part 800, Appendix C, the ACHP Citizen's Guide) and the public
record of the Greenfield grain terminal in Wallace. No filing in this posture by the campaign exists yet. Not
established: the Corps' interim guidance reconciling Appendix C with Part 800, the route to court and its
limitations period. They are marked where they matter.

Run `bayou:la-species-cultural-review` Steps 3–5 first (`section106.py` for properties, NHLs and tribes). If 5a finds
no federal undertaking, stop: this posture doesn't apply, and the fight runs in another posture (a parish rezoning
is `land-use`; an LDEQ permit is `permit`).

A Section 106 filing is usually one of three documents, often in this order:
1. **The consulting-party request** (la-species-cultural-review 5b). Short, in the requester's name.
2. **Comments or a written objection** on the agency's APE, identification or effect finding. This is the letter
   this skill drafts.
3. **A request to the ACHP** (5c) when the agency won't engage.

A Corps permit gets a Section 106 letter *and* a `permit`-posture comment on the same public notice. Keep them
separate or make the Section 106 part its own headed section; the reader and the standard differ.

---

## Audience

**The agency official who signs the effect finding** (for MVN, the regulatory project manager and the district
engineer), **the SHPO**, who concurs or objects, and **the ACHP**, which decides whether to enter. The language they
evaluate in is Part 800's: undertaking, APE, identification, eligibility (36 C.F.R. 60.4 criteria), effect, adverse
effect (integrity of location, design, setting, materials, workmanship, feeling, association), avoid / minimize /
mitigate, MOA.

**Section 106 is procedural.** The agency must take effects into account and give the ACHP a reasonable chance to
comment, then it may approve. Requests end in a process step, never in "deny the permit under the NHPA". Put denial
under the agency's own standard (Corps public interest review, 33 C.F.R. 320.4; CSR-010) in the `permit` comment.

How it fails in practice:
- The Corps draws a **permit area** (Appendix C ¶1.g: waters plus uplands passing three tests) and identifies only
  inside it (¶5.f). Properties next door are "considered" but not surveyed. The Part 800 APE covers indirect effects.
- The public notice says "little likelihood" of historic properties (¶3.b) and general comments don't move it: "comments
  or information of a general nature will not be considered as sufficient evidence to warrant an investigation" (¶5.c).
  Specific information does.
- Corps clocks are short: SHPO silence for 15 days on a no-effect finding lets the Corps proceed (¶7.b).
- Non-consulting parties can't trigger 800.5(c)(2): only a consulting party's written objection forces the agency to
  consult or go to the ACHP.

What happened in Louisiana: at Greenfield (Wallace, Corps MVN) the Corps reportedly found adverse effects on historic
properties next to Whitney and Evergreen, an NHL (news reports; the Corps letter was not read). Descendant and
preservation groups opposed the project alongside the National Trust, which listed the West Bank among its 11 Most
Endangered in 2023. The applicant quit on 2024-08-06, citing the Corps' three-year review. That shows a Section 106
record outlasting a project, not Section 106 deciding it alone.

Question-bank group: `cultural-sacred-resources` (CSR-005, CSR-006, CSR-010, CSR-012 to CSR-017).

## Standing / interest

**Not a gate for comment; a gate for consulting-party status.**
- Any member of the public may give views (800.2(d)(2)) and must be offered a chance to comment on resolving adverse
  effects (800.6(a)(4)).
- **Consulting-party status** is what carries weight: documents, notice of findings, the 30-day objection. Federally
  recognized tribes get it by asking in writing (800.3(f)(2)). Everyone else — state-recognized tribes, descendant
  communities, congregations, neighbours, preservation groups — asks under 800.2(c)(5) and shows a "demonstrated
  interest": a legal or economic relation to the undertaking or the affected properties, or "concern with the
  undertaking's effects on historic properties". The agency decides with the SHPO (800.3(f)(3)); the ACHP can review
  a refusal but can't overturn it.

Section heading: **"Interest of the commenters"**. State the relation in those three terms, with facts.

Never cite: R.S. 30:2050.21's "aggrieved person" test, Article III injury, or the Corps' "interested citizens" mailing
list as if it conferred status. Never assert a community's or tribe's position on its behalf
(`references/community-information.md`): a descendant group's interest is stated by the group.

## What each numbered request ends in

**A Part 800 or Appendix C step the agency must take, or a finding it must redo**, tied to the regulation.

Illustrative only: the projects, acreages, distances, views and dates below are invented. Take every fact in a
real letter from the record and from `section106.py`.

- "The public notice limits review to the 12-acre fill footprint. Appendix C ¶1.g puts the uplands of the terminal in
  the permit area (it would not exist but for the dock, is integrally related to it and is directly associated with
  it), and 36 C.F.R. 800.16(d) defines the APE by where the undertaking may 'directly or indirectly cause alterations in
  the character or use of historic properties'. [An NHL, by name and NRIS number] is [distance] away and [describe the view or setting from the record]. Request: redraw the APE to include the setting of [the NHL] and [the nearby district] and identify
  properties in it." — actionable.
- "[The property] is a National Historic Landmark. Request: notify the Secretary and invite the ACHP into consultation
  (36 C.F.R. 800.10(b)–(c)), and condition any permit to minimize harm 'to the maximum extent possible' (54 U.S.C.
  306107; Appendix C ¶2.a)." — actionable.
- "Imagery shows the tract cleared between March and May, before the application was filed in June. Request: before any
  permit, determine under 54 U.S.C. 306113 and 36 C.F.R. 800.9(c) whether the applicant significantly adversely affected
  a historic property with intent to avoid Section 106." — actionable; dates, not a conclusion about intent.
- "The project will destroy our history and must be stopped." — not actionable here. Put the values in CSR-010 under the
  public interest review.

## Leverage tiers

The posture-neutral principle and the shared Tier 4 list are in `references/leverage.md`.

### Tier 1: forces a step or brings in the ACHP

| Finding type | Why it lands |
|---|---|
| **An NHL within reach of the effects** | 306107 and 800.10 make the ACHP and the Secretary part of resolving adverse effects. `section106.py` lists NHLs to 10 mi; several are polygon-only. |
| **Permit area or APE drawn to exclude a known property or its setting** | The first fight in any Corps case (Appendix C ¶1.g, ¶5.f against 800.16(d)). Name the property, the effect and the boundary. |
| **No reasonable and good-faith identification** | 800.4(b)(1). A survey that skipped the uplands, a cemetery on an old topo sheet, a descendant community's account the survey didn't mention. Specific information under ¶5.a. |
| **Work before the application** | § 110(k) anticipatory demolition (306113, 800.9(c)) and Appendix A's "foreclosure or anticipatory demolition situations". |
| **Consulting-party request ignored or refused** | 800.3(f)(3) requires the agency to consider written requests; a refusal is an Appendix A "dispute among or about consulting parties". |
| **A finding made without the public documentation** | 800.4(d)(1) and 800.5(c) require notice and public documentation "prior to approving the undertaking". |

### Tier 2: builds the record

- A written objection to every finding within 30 days, with reasons (800.5(c)(2)), even when it won't win.
- A request for the documents (APE, survey, SHPO letters, tribes invited), so their absence is on the record.
- Eligibility arguments for undesignated places, in National Register criteria terms (36 C.F.R. 60.4), and the
  Keeper-determination route when the agency and SHPO disagree (Appendix C ¶6).

### Tier 3: moves discretion

- Who the place matters to, in their own words and with their consent.
- The National Trust or a state preservation group joining (letters, an endangered listing).

### Tier 4 additions for this posture

- **Asking for permit denial under the NHPA.** It's procedural.
- **Coordinates of burials or archaeological sites** in a public filing (54 U.S.C. 307103; Appendix C ¶4.c). Describe;
  send locations to the agency and SHPO separately if at all.
- **A pending NHL designation for the West Bank.** NPS dropped it from consideration in 2025.
- **Formosa as a Section 106 precedent.** The Corps' 2020 suspension gave no Section 106 reason.
- **Section 106 arguments on a state-only permit or a rezoning.** No undertaking.

## Health-mechanism section

**Does not apply.** Effects here are on historic properties. Noise, vibration, dust and visual intrusion come in only as
effects on a property's setting and integrity (800.5(a)(2)(iv)–(v); Appendix C ¶15).

## Identifiers (RE block and `\filingid`)

The agency's file number (Corps: `MVN-YYYY-NNNNN-XX`; FERC docket; grant number), the public notice date, the applicant,
the project name, and "Section 106, National Historic Preservation Act". `\filingid`: the file number.

## Relief-authority line

"Pursuant to Section 106 of the National Historic Preservation Act, 54 U.S.C. § 306108, and 36 C.F.R. Part 800
[and 33 C.F.R. Part 325, Appendix C], Commenters request that [agency] …"

Relief in this order:
1. Admit the named requesters as consulting parties.
2. Redraw the APE / permit area and complete identification in it.
3. Bring in the ACHP and notify the Secretary for any NHL.
4. Make the § 110(k) determination where work preceded the application.
5. Provide the documentation and notice of every finding before approval.
6. Resolve adverse effects by avoidance first, then minimization, in an MOA with the consulting parties as signatories
   or concurring parties.

## Response owed and terminal clock

- **The agency owes consideration, not answers.** It "shall consider" written consulting-party requests (800.3(f)(3))
  and must document findings (800.11). Under Appendix C the views of commenting parties go to the ACHP with the
  adverse-effect package (¶9.a(4)).
- **The working clocks are the 30-day objection windows** (800.4(d)(1), 800.5(c)) and, for Corps permits, the public
  notice comment period, the SHPO's 15 days on no effect, the ACHP's 30 days on no adverse effect and 60 days after an
  adverse-effect package (Appendix C ¶7, ¶9.b). A Corps public notice's comment deadline is the first hard date; take
  it from the notice. `decision-clock` has no Section 106 rule yet.
- **Terminal event:** the permit or funding decision. Section 106 must finish "prior to" it (306108). After it, the
  routes are the ACHP's foreclosure finding (800.9(b)) and a suit by counsel. Fees are available to a party that
  "substantially prevails" (307105); the route to court and the limitations period are **not verified** here. Hand
  them to counsel as open questions (`references/legal-help.md`).

## Posture-specific QA

- A federal undertaking and its lead agency are named; if none, the letter wasn't written.
- No request asks for denial under the NHPA; denial requests sit in the `permit` comment under 320.4.
- Every property is named by NRIS number or described as undesignated; NHLs are listed first and flagged.
- No coordinates or precise locations of burials or archaeological sites appear.
- The letter is in the requester's own name; nothing states a tribe's or descendant group's position for them.
- Corps cases cite Appendix C and Part 800 side by side and ask which the district applied.
- Every regulation quoted matches `federal-hooks.md`, which was read on or after 2026-11-17.
