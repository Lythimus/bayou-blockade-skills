---
name: la-public-records-request
description: "Use to draft (never send) a Louisiana Public Records Act request (R.S. 44:1) to LDEQ, Conservation, a parish or another custodian, or an EPCRA Tier II, SDS or LEPC records request. St. Charles Parish bodies: scp-civics:scp-prr."
allowed-tools: Bash, Read, Write, WebSearch, WebFetch, AskUserQuestion
metadata:
  freshness-cadence: "annual"
  freshness-watch: "R.S. 44 deadlines and fee terms; custodian request portals and contacts; DPS JustFOIA portal and LSP Right-to-Know contacts; LSP LEPC Points-of-Contact PDF revision; R.S. 30:2368 and 40 CFR 370.61-370.64; LDOE public records form and LDEPublicRecords address"
  freshness-sources: "La. R.S. (acts of each regular session) | session | 2026 RS | 2027-08-01"
---

# Louisiana Public Records Request

Drafts a request letter or email under the Louisiana Public Records Act for records that are not already online: correspondence between an agency and an applicant, inspection field notes, modeling files, draft permits, meeting calendars, contracts.

**It drafts. It never sends, and it never fills in or submits an agency's web form.** The user sends the request under their own name.

This is for Louisiana state and local bodies only. A federal agency (EPA Region 6, the Corps' New Orleans District, PHMSA) is reached through the federal Freedom of Information Act, which has different deadlines, fee categories, and appeal steps; see "External skills and MCP servers" in the bayou README for a FOIA drafting skill.

## Parsing arguments

- **Custodian**: the agency or body holding the records.
- **Subject**: facility, permit or AI number, applicant, project, and a date range.
- **Record types wanted**, if the user knows.
- **Purpose**, only if the user wants a fee reduction (Step 4). The statute does not require a reason, and the draft gives none otherwise.

Ask for whatever is missing. A request with no date range or no named record type invites a "please narrow" reply that restarts the clock.

## Step 1: Check that the records are not already public

A request for something already posted wastes the response period. Check first:

| Records | Look here before requesting |
|---|---|
| LDEQ permits, applications, inspections, enforcement, correspondence | `/bayou:ldeq-edms-search`, `/bayou:ldeq-edms-download` |
| Oil and gas, injection wells, Class VI, coastal use permits | `/bayou:sonris-doc-search`, `/bayou:la-class-vi`, `/bayou:la-coastal-use-permits` |
| Public water systems: LDH sample results, violations, sanitary surveys, well and intake locations | `/bayou:ldh-drinking-water` (request the LDEQ SWAP source water assessment report and DCE water-well registrations; those are not posted) |
| Utility dockets | `/bayou:lpsc-dockets` |
| FERC pipeline and LNG dockets (federal records; the Louisiana Public Records Act does not reach them) | `/bayou:ferc-elibrary`, which lists the CEII and FOIA routes for restricted filings |
| Industrial tax exemptions, Quality Jobs, Enterprise Zone, RTA (FastLane and BCI agendas) | `/bayou:itep-lookup` |

Say in the letter what was already found ("EDMS holds the permit application, document 12345678; this request is for records not in EDMS"). It shows the custodian the request is specific and removes the easiest non-answer.

## Step 2: Pull the current statute text

Do not quote the Act from memory. It was amended in 2022, 2023 and 2024, and the day counts differ by section. Run `/bayou:la-rs-search` (Method A, Title 44) for each section the letter will cite, and quote from what comes back:

| Section | What it covers | Text as retrieved 2026-10-11 (re-verify) |
|---|---|---|
| R.S. 44:1 | Definitions of "public body" and "public records" | not summarized here; pull it |
| R.S. 44:31 | Right to inspect and copy | Any person of the age of majority may inspect, copy, or reproduce a public record; the burden of proving a record is not subject to inspection rests with the custodian |
| R.S. 44:32(A) | Custodian's duty; no questions asked | The custodian "shall make no inquiry" of the requester except age and identification, but may ask about the specificity of the records sought. Access may be denied as substantially disruptive only after reasonable attempts to narrow the request with the requester |
| R.S. 44:32(C)(2)(a) | Copy fees, state agencies | Fees follow the uniform schedule adopted by the commissioner of administration. Copies may be free or reduced for indigent citizens or for persons whose use "will be limited to a public purpose, including but not limited to use in a hearing before any governmental regulatory commission" |
| R.S. 44:32(C)(1)(a) | Copy fees, parishes and other non-state bodies | Reasonable fees under a posted schedule; payment may be required in advance |
| R.S. 44:32(C)(3) | Inspection | No fee to examine or review a record |
| R.S. 44:32(D) | Written denial | If the custodian questions whether a record is public, it must notify the requester in writing within five days (excluding Saturdays, Sundays, and legal public holidays) with its reasons and the legal basis for any exemption |
| R.S. 44:33(B)(1) | Availability | A record not in active use "shall be immediately presented"; if in active use, the custodian certifies that in writing and fixes a day and hour within three days (same exclusions) |
| R.S. 44:35 | Enforcement | After a denial, or five days (same exclusions) without a written determination or a time estimate, the requester may sue for mandamus in the district court of the parish where the custodian's office is located. A prevailing requester is awarded attorney fees; civil penalties up to $100 per day are possible for an arbitrary failure to respond |

Exemptions are scattered (R.S. 44:3, 44:4, 44:4.1 and agency statutes such as the confidentiality provision for trade secrets in LDEQ filings). Do not predict in the letter which exemption the custodian will claim. If the user expects a trade-secret claim, pull the specific provision with `/bayou:la-rs-search` and ask for the redacted version plus the written basis that R.S. 44:32(D) requires.

## Step 3: Identify the custodian and how it takes requests

Confirm every address on the agency's own site on the day of drafting. Agencies reorganize and staff change.

- **LDEQ.** Verified 2026-10-11 from `https://www.deq.louisiana.gov/page/edms`: requests for records not in EDMS go through the online Public Records Request Form at `https://edms.deq.louisiana.gov/edmsv2/create-my-request`. The Public Records team is `publicrecords@la.gov`, (225) 219-5337, option 3, and takes appointments to view records in person, 8:00 to 4:30 on weekdays. Draft the text so the user can paste it into the form, and keep a dated copy.
- **Department of Conservation and Energy** (the former Department of Energy and Natural Resources, renamed 1 October 2025; includes the Office of Conservation and the Office of Coastal Management). Its site was still in transition when this was written and no records-request page was found at `dce.louisiana.gov`. Search for the current custodian and address; do not reuse a DENR or DNR address without confirming it.
- **Parish governments, parish councils, port commissions, levee districts, school boards.** The custodian is the head of the body or a designated records custodian. Find the name on the body's website or by phone. Address the request to the named custodian, with a copy to the parish attorney if the body has ignored earlier requests. Before requesting agendas, minutes or packets, check `bayou:parish-council-agendas` for what is already online. Its parish table lists the gaps that need a request, such as Ascension council minutes and the St. James packets.
- **LED Board of Commerce & Industry packets** (Exhibit A, annual compliance reports, Local ITEP Committee resolutions): email `LEDBoardPacketRequest@la.gov`, naming the project IDs and meeting dates found with `bayou:itep-lookup`.
- **Louisiana DOTD.** Requests go on DOTD's one-page fillable PDF, "Public Records Request Form" (`https://dotd.la.gov/media/31id1dze/public-records-request-form.pdf`; form last modified 2023-03-13, read 2026-11-01). The form itself gives the routes: email `dotdpublicrecords@la.gov`, fax (225) 242-4690, or mail to DOTD Custodian of Records, HQ – EW 3rd Floor, P.O. Box 94245, Baton Rouge, LA 70804-9245. Questions: Customer Information Line, (225) 242-4620. DOTD says it contacts the requester with an estimate if there is a cost, and that for large state-project files the requester must review the records to be duplicated. The form says its Submit Form button only works in Internet Explorer; in Chrome or Edge, download it, fill it in Acrobat or Reader, and attach it to your own email. Draft the letter as usual and tell the user how each field should read. Do not fill the form or send it for them.
  - Top: Date (month, day, year boxes). Name, company/firm (leave blank for an individual), mailing address, city, state, ZIP. Telephone and fax are split into area code and two number boxes; the email address box is one field.
  - **Route/Hwy**: route numbers only, "No street names", so "LA 18 and LA 3127", not "River Road". **Project/Legacy/R/O/W No.**: the state project number if one is known; otherwise "Unknown". **DOTD contact name**: a named staffer if the user has one; otherwise a district or section ("District 02, name unknown") or blank.
  - **Description box** (about 5 lines): the form says to be specific and to include the facility's street address, the document dates and the record types. It is too small for a long numbered list, so put a one-paragraph summary of the records, dates and parties in it and write "numbered list in attached letter". Attach the full letter to the same email. The form says more pages can be attached.
  - Bottom: tick "I certify that I am 18 years of age", sign (Acrobat or Reader signature field, or print, sign and scan), and date again.
  - DOTD's form has no field for the fee-waiver or public-use request, so make that request in the letter.
- **Other state agencies** (LDH, LED, the Public Service Commission, the Division of Administration): search "<agency> public records request" and use the method the agency publishes.

If the custodian cannot be identified, leave a bracketed placeholder in the draft and say so in the hand-back. Do not guess an email address.

### Tier II inventories and LEPC records

Use this for a facility's hazardous-chemical inventory (EPCRA Tier II), the parish emergency response plan, and the LEPC's own records. Federal and state law both make them public, so the request rests on those laws as well as R.S. 44.

**What to ask for.** Each item names the facility (name, street address, and the RMP EPAFacilityID or LDEQ AI number if known) and the reporting years:
- Tier II inventory reports, for example the last five reporting years. Tier II gives amounts as range codes and storage locations.
- Safety data sheets for named chemicals (40 CFR 370.60).
- Follow-up emergency release notices for the facility.
- The LEPC's emergency response plan, or the parts covering the facility and the evacuation routes and shelters near it.
- The LEPC's rules, its membership list, and meeting notices and minutes for a date range.

**Who holds them.** R.S. 30:2368(A) names three repositories: the LEPC, the local fire department, and the State Police (hazardous substance control section, acting for the Emergency Response Commission). R.S. 30:2368(B)(1) requires each to "provide information gathered under this Chapter to any person upon request during reasonable office hours", with copy charges "the same as the charges authorized for copies of public records as provided for in R.S. 44:32". LSP's model LEPC repository agreement has the LEPC designate the LSP Right-to-Know Unit as its repository and "forward to the Right-To-Know Unit all public information requests concerning such records". So send the request to the LEPC **and** to LSP.

- **LSP.** From December 1, 2026, new records requests to the Department of Public Safety go through JustFOIA, at `https://ladpspublicrecords.justfoia.com/publicportal/home/newrequest`. The GovQA portal is closed. Read on lsp.org 2026-12-08. Address the request to the Right-to-Know Unit. Its line is 225-925-4893, option 6, and Tier II questions go to `tier2@hazconnect.dps.la.gov`. The old Tier II Access site now says only that filing has moved to HazConnect, a filing system for facilities; no public search was found (2026-12-08). Draft text to paste into the portal; never fill or submit it.
- **The LEPC.** In most parishes the LEPC contact is the parish emergency management (OHSEP) director. LSP's "LEPC Points-of-Contact" PDF (`https://lsp.org/media/sepdecdm/lepc-points-of-contact-v10282026.pdf`, revised 2026-10-28) lists each parish's contact, address, phones and email. Copy the parish's row on the day of drafting; the file name changes with each revision. The RMP `lepc` field in `epa-rmp-lookup facility` names the LEPC the facility reported.
- **The local fire department** for the facility's address. Use it as a third route if the first two stall.

**Authorities to cite** (all read 2026-12-08):
- R.S. 30:2368(B)(1), above.
- 42 U.S.C. 11044(a): each emergency response plan, safety data sheet, inventory form, toxic chemical release form and follow-up emergency notice "shall be made available to the general public" during normal working hours. 11044(b) requires the LEPC to publish a notice once a year in local newspapers saying where the public may review them.
- 40 CFR 370.61: any person may ask the SERC or LEPC in writing for a facility's Tier II information, and it must respond within 45 days (370.61(b)).
  - If the committee does not hold the information, it must get it from the facility when the request is for a hazardous chemical present above 10,000 lb at any time in the previous calendar year (370.61(a)(2)(ii)).
  - Below that amount, it may get it if the request includes "a general statement of need" (370.61(a)(3)).
  - Run `epa-rmp-lookup facility` first. If the RMP reports more than 10,000 lb of a substance, cite the quantity, process and submission date in the request. The RMP's date is not the previous calendar year, so present it as the reason to expect more than 10,000 lb, not as proof. Otherwise add one sentence of need, for example that you live near the facility and are reviewing emergency preparedness.
- 42 U.S.C. 11001(c): each LEPC's rules must provide for public notice of its activities, public meetings to discuss the emergency plan, public comments and responses to them, and distribution of the plan. Its procedures for public information requests must designate an information coordinator. Ask for the coordinator's name.
- R.S. 44:1(A)(1): "public body" includes any "committee, subcommittee, advisory board, or task force" of any instrumentality of state or parish government. The R.S. 44 steps in Step 4 (written determination, five-day period, R.S. 44:35) apply alongside the federal 45 days.

**What may be withheld:**
- At the facility's request, the location of a specific chemical (40 CFR 370.64(b); 42 U.S.C. 11044(a)).
- A chemical's identity, claimed as a trade secret with EPA, but the generic class must still be given (370.64(a); R.S. 30:2371 adopts 42 U.S.C. 11042).

EPCRA itself allows only these two withholdings. If the reply withholds anything else, ask for the written basis that R.S. 44:32(D) requires.

Give the date both periods end: five days under R.S. 44 and 45 days under 370.61(b).

### Child care centers near a facility

Use this when `epa-rmp-lookup receptors` or a siting comment needs child care centers. No public dataset lists them with addresses: HIFLD's layer is gone, and LDOE publishes no downloadable list (checked 2026-12-08).

- **Custodian.** The Louisiana Department of Education licenses early learning centers through its Division of Licensing (225-342-9905, read on LDOE's licensing page 2026-12-08). Its records requests go to the Custodian of Public Records, by email to `LDEPublicRecords@la.gov` or by mail to 1201 North Third St., Baton Rouge, LA 70802. LDOE asks for its public records request form (`doe.louisiana.gov/docs/default-source/louisiana-believes/public-records-request-form-(f).pdf`). Fill in the form and attach the drafted letter. Read 2026-12-08.
- **What to ask for.** An electronic list (CSV or Excel) of every currently licensed early learning center in the named parishes, with:
  - center name;
  - physical street address;
  - license type (Type I, II or III) and licensed capacity;
  - license status and expiration date.

  Ask for the list as it exists in the licensing database. The definition of public records in R.S. 44:1(A)(2)(a) includes "information contained in databases" (read on legis.la.gov 2026-12-08), so an export of existing fields is a record that already exists, not a new document.
- **Then.** Geocode the addresses with the Census geocoder, or with `parish-assessor-gis` for one parish. Save them as a CSV with columns `name,lat,lon,kind,address,source` (kind `child care`, source "LDOE licensing list, produced YYYY-MM-DD"). Merge it with `epa-rmp-lookup receptors --extra file.csv`, or `estimate --receptors --extra`.
- Family child care providers are certified through the Child Care Assistance Program (CCAP), not licensed as early learning centers (LDOE Family Child Care page, read 2026-12-08), so a licensed-center list leaves them out. Ask for the CCAP-certified family child care providers in the same parishes as a separate item. They operate from homes, so expect questions about addresses.

## Step 4: Draft the request

Write it to a file (`records-request-<custodian>-<YYYY-MM-DD>.md`) headed **DRAFT ONLY — NOT SENT**, with sender name, address, email and phone as placeholders unless the user supplied them.

Contents, in order:

1. **Date, custodian's name and title, delivery method.**
2. **One opening sentence** invoking the Public Records Act, R.S. 44:1 et seq., and asking to inspect or receive copies.
3. **The records**, as a numbered list. Each item names a record type, the facility or permit (AI number, permit number), and a date range. Good items:
   - "All correspondence, including email and attachments, between LDEQ Air Permits Division staff and [applicant] or its consultants concerning permit application [number], from [date] to the date of this request."
   - "Inspection reports, field notes, and photographs from any inspection of AI [number] between [date] and [date] that are not posted in EDMS."
   - "Air dispersion modeling input and output files submitted with or prepared for [application], in their native electronic format."
   
   Avoid "any and all records relating to [company]". It is the request most likely to be called unduly burdensome under R.S. 44:32(A)(2).
4. **Format**: electronic copies by email or download link where the records exist electronically.
5. **Fees**: ask for a written estimate before any charge is incurred, and name a ceiling above which the custodian must ask first. If the user will use the records in a permit hearing or comment, and the custodian is a state agency, ask for the reduction R.S. 44:32(C)(2)(a) allows for public-purpose use and state that purpose in one sentence. Offer inspection in person as the no-fee alternative.
6. **Segregation**: if any part of a record is withheld, ask for the rest, and for the written determination and legal basis required by R.S. 44:32(D).
7. **Response**: ask for the records, or a written determination or time estimate, within the five days (excluding Saturdays, Sundays, and legal public holidays) that R.S. 44:35(A) sets, and give the calendar date that period ends ("by [date]"). Word it as a request. Section 44:35(A) is the point after which a requester may go to court, not a stated duty to produce by that day; the custodian's duties are in 44:32(D) and 44:33(B)(1). For the date, pull the list of legal holidays from R.S. 1:55 with `/bayou:la-rs-search` rather than recalling it.
8. **Contact line and signature block.**

Keep it to one page. Courteous and exact works better than combative: the custodian's staff decide how hard to look.

Do not add: a statement of why the user wants the records (other than the fee sentence), threats of suit in a first request, or legal argument about exemptions nobody has raised.

## Step 5: Hand back

Give the user:

- The draft file path.
- Where and how to send it (form URL, email, or mail), and whether the address was confirmed today or left as a placeholder.
- The date the five-day period runs, and a suggestion to put it on a calendar.
- What to do if nothing arrives: a short follow-up citing the original date, then, if still nothing, the mandamus route in R.S. 44:35, which needs a lawyer. This skill does not draft pleadings.
- For everything after sending (a request log, the R.S. 44 day counts, reading a reply, fee letter or redaction against the Act, reconciling a production against the numbered items, follow-up drafts, the 44:35 route), use `scp-civics:scp-prr --after` from the companion plugin. Its reply table, clock script and enforcement section are R.S. 44 and apply to any Louisiana custodian; its fee schedules and custodian files are St. Charles only, and its default holiday table is St. Charles's, so pass `--holiday` for the custodian's own declared days. Without scp-civics, use the short follow-up above.
- For a St. Charles Parish custodian (parish government, Industrial Development Board, Sheriff, School Board, Assessor, Port, levee districts), draft with `scp-civics:scp-prr` instead; it holds each custodian's portal, address and fee schedule.

## Limits

- This is not legal advice, and the draft is not checked by a lawyer.
- The day counts and fee language in Step 2 are a snapshot. If `/bayou:la-rs-search` returns different text, the statute wins, and this file should be corrected.
- A request can alert an applicant: agencies sometimes tell a permittee who asked for its file. Tell the user this if they have said timing or confidentiality matters.

$ARGUMENTS
