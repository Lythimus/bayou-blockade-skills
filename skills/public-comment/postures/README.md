# Postures

A **posture** is the kind of decision a comment is aimed at. It decides these things:
- who the real reader is;
- whether standing is a gate;
- what each numbered request ends in;
- how findings rank;
- what the decision-maker owes in response;
- which clock ends the fight.

The **agency** (`references/agencies.md`) only decides where and how the comment is filed. The
same agency can act in more than one posture. FAA licenses launch sites (permit) and waives
statutes by regulation (rulemaking).

| File | Decision | Standing | Each request ends in |
|---|---|---|---|
| `permit.md` | issue, modify, or renew a specific permit or license | a hard gate where an aggrieved-person appeal exists | a draftable permit condition |
| `rulemaking.md` | adopt a rule of general applicability | an interest, not a gate | a rule-text, scope, or record edit |
| `financing.md` | a Louisiana conduit issuer, TEFRA hearing or State Bond Commission approving public financing for a private project, or the Board of Commerce and Industry approving an ITEP/QJ/EZ/RTA incentive contract | an interest, not a gate; never an appeal statute | a record disclosure, a Bond Counsel statement, deferral, or transmittal |
| `land-use.md` | a parish or municipal rezoning, plat, variance, or land-use ordinance | an interest at the hearing, not a gate; the test for a later suit differs by instrument | a corrected step, a record item, a stated finding, a plat outcome, deferral, or denial |
| `title-v-petition.md` | ask EPA to object to a Title V operating permit after the comment period | not a gate ("any person"); only issues raised in the comment | an objection tied to a permit term and an applicable requirement, with the comment and response pages cited |
| `section-106.md` | the NHPA Section 106 review of a federal undertaking (Corps permit, FERC licence, federal funding) | not a gate for comment; consulting-party status is the agency's call under 36 C.F.R. 800.3(f)(3), except federally recognized tribes | a Part 800 / Appendix C step or a redone finding (APE, identification, ACHP and Secretary for an NHL, a § 110(k) determination) — never denial under the NHPA |
| `federal-review.md` | how a federal action agency (usually a Corps district) reviews a project under NEPA: individual vs. general permit, the EA's scope of analysis, an EIS record, a hearing, cooperating agencies | not a gate; a federal handle is (from `bayou:federal-nexus screen`): with no tier (a) row the letter isn't written | a NEPA process step tied to a screen row and a Part 333, Part 330 or 327.4 provision — never denial under NEPA |
| `enforcement.md` | (a) a CAA § 304, CWA § 505 or R.S. 30:2026 notice drafted for counsel; (b) a comment on a proposed LDEQ penalty settlement or federal consent decree | (a) a hard gate: Article III, member by member and violation by violation (Fifth Circuit); (b) an interest, not a gate | (a) a group of ledger rows under one standard, for counsel to keep, drop or move; (b) a revised settlement term, a hearing, or a decision not to sign |
| `private-finance.md` | private lenders, EPFIs, export-credit agencies (EXIM, JBIC, K-SURE) and grievance mechanisms (JBIC objection, US NCP) behind a private project; Louisiana conduit bonds stay in `financing.md` | not a gate, except a JBIC objection (two or more host-country residents with actual or likely damage) | lenders: a cited diligence question, never a demand; ECAs: ESIA disclosure, a named condition, deferral or denial of support; grievance: a finding of non-compliance and a remedy |
| `corporate-commitments.md` | a company tied to a project but neither applicant nor lender (MoU or offtake buyer, JV partner, group parent, fund LPs), measured against its own published human-rights and ESG commitments; to the company, an OECD NCP, UN Special Procedures, the UN Global Compact, BHRRC or investors | not a gate; consent of each named alleged victim for UN Special Procedures; the company must be a participant for the Global Compact | company: a response, a due-diligence disclosure, use of leverage, or reconsideration of a non-binding MoU; NCP: good offices; UN: a communication; Global Compact: dialogue facilitation; investors: a stewardship question |

## Adding a posture

Add a file only after a real filing in that posture exists, or, if none does, say at the top that the
file comes from primary sources and mark what isn't established. Don't name a private filing or its
location in the file. Every posture file carries the same sections,
so `SKILL.md` can point at them generically:

1. **Audience.** Who decides, what vocabulary they evaluate in, and how things actually fail
   in this forum. Point to the `permit-analysis` question-bank group that encodes the decision
   standard, where one exists.
2. **Standing / interest.** Say whether it is a gate. Give the section heading, and say what
   must never be cited.
3. **What each numbered request ends in.** Include two or more worked examples.
4. **Leverage tiers.** Tiers 1–3 for this posture, plus any Tier 4 additions to the shared
   list in `references/leverage.md`.
5. **Health-mechanism section.** Say whether it applies, and in what form.
6. **Identifiers.** Say what goes in the RE block and in `\filingid`.
7. **Relief-authority line.** Give the order of relief.
8. **Response owed and terminal clock.** Verify the clock against primary text before writing
   it down.
9. **Posture-specific QA.**

## Candidates not yet built

- **Utility rate case:** an LPSC docket.
