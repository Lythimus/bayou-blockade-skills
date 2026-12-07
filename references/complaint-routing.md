---
metadata:
  freshness-cadence: "semiannual"
  freshness-watch: "agency hotlines, filing URLs and agency structure (DENR/DCE reorganization)"
  freshness-sources: "La. R.S. (acts of each regular session) | session | 2026 RS | 2027-08-01"
---

# Complaint routing for Louisiana incidents

Read this before drafting a complaint about something a resident saw, smelled, heard or photographed,
and whenever `bayou:incident-log route` or `draft` runs. It says which body has jurisdiction over each
kind of incident, how to file there, whether a filing can be anonymous, what the filer gets back, and
where the agency's own record turns up later. `skills/incident-log/routing.json` carries the same table
for the script, and a test checks that the two agree. Edit both together.

Rules:
- **Danger first.** If anyone is hurt, a release is ongoing, or people may need to shelter or leave,
  call **911** before anything else. Logging, photos and drafts come afterwards.
- **Filing is the user's act.** Claude drafts the complaint text and maps it onto each agency's form
  fields. It never submits a form, sends an email or places a call.
- **Use only what each agency's own page says.** Every row gives the page and the date it was read.
  Recheck a page before quoting a phone number or a form rule, and update the date when you do.
- **Low-cost sensor numbers carry the CAMRA limits.** A complaint can mention a PurpleAir reading as
  what the resident saw. It must not call that reading a violation. See
  `skills/public-air-monitors/references/louisiana-camra-guidelines.md`.
- **Photos taken at home give away the address.** Attach copies with the GPS removed
  (`incident-log photos --share-copy`) unless the filer chooses otherwise.

## What was observed, and who to tell

| Observed | File with first | Also, or instead | Notes |
|---|---|---|---|
| Emergency: fire, explosion, injury, a release people can see or smell spreading | **911** | NRC 1-800-424-8802 | The LSP hazmat hotline (225-925-6595) is where *dischargers* must report (LAC 33:I.3915, .3917). Residents call 911. |
| Odor | LDEQ, **by phone while the odor is present** | LDEQ online form; parish (nuisance) | LDEQ's odor standard counts only with its own sample (see "LDEQ" below). |
| Smoke, flaring, soot, dust, visible emissions | LDEQ | EPA tip (escalation) | Pair with `firms-active-fire` and `wind-history`. |
| Noise, vibration, low-frequency hum | Parish | LDEQ only if emissions come with it | LAC 33:III has no noise rule (searched 2026-11-19). See the parish row. |
| Spill, sheen, chemical or oil release to water or land | NRC | LDEQ | NRC forwards to state and federal responders. |
| Fish kill, discoloured water, foam | LDEQ | NRC if there is a sheen | |
| Clearing, filling, ditching, dredging in wetlands or water | Corps of Engineers | OCM if in the coastal zone; parish | The Corps needs a map, or the landowner's or contractor's contact. |
| Work in the coastal zone (canals, dredging, structures, spoil) | OCM | Corps | Route here only if the site is inside the coastal zone; no boundary layer is wired into this plugin. |
| Oil or gas well, pipeline, E&P waste, injection well | DCE (Conservation and Energy) | NRC for a release | |
| Radiological | LDEQ radiation hotline 225-765-0160 | | Both LDEQ complaint pages say to stop and call this line. |
| A suspected violation that is not an emergency, after the state has been told | EPA tip | | No public record follows; see the EPA row. |

## The bodies

### LDEQ: citizen complaint (online form) and SPOC (phone)

- **Pages:** <https://www.deq.louisiana.gov/about-ldeq/file-a-complaint-report-an-incident>;
  form <https://internet.deq.louisiana.gov/portal/ONLINESERVICES/FORMS/FILE-A-CITIZEN-COMPLAINT>;
  SPOC <https://www.deq.louisiana.gov/emergency-radiation/single-point-of-contact>. Read 2026-11-19.
- **Online form.** Its banner says "Do Not Use This Form For Anonymous Complaints". Required fields:
  first and last name, phone, email, physical location or address, city, state, date of discharge,
  time noticed began, parish. Optional: mailing address, a yes/no "I request a follow-up on inspector
  findings", alleged violator, time noticed ended, media affected (air, soil, surface water,
  groundwater and combinations), nearest water body, directions to the site. "Description of
  complaint" is required. Up to **five attachments, 3 MB each**.
- **Anonymous complaints go by phone:** SPOC **225-219-3640**, Monday–Friday 8:00 AM–4:30 PM. The SPOC
  page also lists 225-342-1234, and says that after hours callers should leave a voicemail.
- **Also:** email SPOC@la.gov. LDEQ's complaint policy refers agriculture, drinking-water and indoor-air
  complaints to other agencies, and criminal concerns go on a separate Criminal Investigation Division
  form (read 2026-11-03).
- **A named complaint can become public with the filer's details.** LDEQ posts the incident file to
  EDMS, which anyone can search. One online complaint's file, checked 2026-11-03, reproduced the form
  with the complainant's name, phone, mailing address and email, unredacted. Tell the filer this before
  their details go into a draft, and let them choose; the way around it is an anonymous call to SPOC.
- **Numbers.** The online form returns a confirmation number (`OC####`). The incident gets its own
  tracking number (`T-######`), which is the one that labels the file in EDMS, so ask for it.
- **Timing, one filing (file checked 2026-11-03):** filed online on a Saturday night, an email from the regional
  office on the Monday, and the file in EDMS about eight weeks later. A single experience, not LDEQ's
  stated timeline.
- **Phone versus form for odor.** LAC 33:III.2901.D bars an odorous discharge that causes "a perceived
  odor intensity of six or greater on the specified eight point butanol scale when determined by the
  department's test method (Method 41)". Method 41 (2901.G) is a bag sample of the air, judged by an
  eight-member LDEQ odor panel. An odor reported after it has cleared can't be sampled. Call while it
  is present and ask whether an inspector can take a sample. Exempt: single-family dwellings,
  restaurants, odorants added for safety, normal agricultural, timber and seafood processing, and TRS
  points under 2301.D.3 (2901.E). LAC 33:III.111 also defines "public nuisance" as a condition of the
  ambient air beyond the property line "offensive to the senses", and permits and variances may not
  authorize a nuisance (§303.C, §537 general conditions).
- **Smoke and flares** (LAC 33:III, read 2026-11-03): §1101, smoke not darker than 20% average opacity,
  except one six-minute period in any 60 minutes; §1105, flare smoke not over 20% opacity for a combined
  6 hours in any 10 consecutive days (no rule was found limiting how long a flare may burn); §1106,
  opacity is read by Reference Method 9. Like Method 41, these are regulators' tests. A resident can't
  establish them by eye, so a draft records what was seen and never says a standard was broken.
- **What happens next.** The Surveillance Division says it "reviews non-emergency incidents and
  complaints that come through the agency's Single Point of Contact (SPOC) system", assigns each to
  regional staff, and investigates on site or off site. "Once finalized, a report is stored in LDEQ's
  Electronic Document Management System (EDMS)"
  (<https://www.deq.louisiana.gov/about-ldeq/surveillance>, read 2026-11-19).
- **Finding the record.** EDMS files complaint and release incidents under one tracking-number series,
  written `T-230586`, `T 230586`, `T230586`, or "Spill or Complaint #: T192267". They sit under the
  functions `Incidents - Non-Emergency`, `Incidents - Emergency` and `Single Point of Contact (SPOC)`.
  EDMS's keyword filter has no effect, so the number can't be typed into a search. List documents
  instead and read their descriptions for it: statewide by function and date with no AI (45
  non-emergency documents for 2026-09-01..03), or by the source facility's AI and the incident date.
  `incident-log followup --incident T-NNNNNN` does the statewide listing and matches every spelling.
  Every finished complaint file seen so far was indexed under the source facility's AIs, not the
  complainant's location (V42). Downloading a document means passing a reCAPTCHA, which the person
  does themselves.

### National Response Center (NRC)

- **Page:** <https://nrc.uscg.mil/>, read 2026-11-19: "Anyone witnessing an oil spill, chemical
  release or maritime security incident should call the NRC hotline at **1-800-424-8802**." The NRC
  "is not a response agency"; it takes initial reports and forwards them to federal and state
  agencies.
- **Record later.** Every call goes into the yearly FOIA workbook, published as reports come in.
  `bayou:csb-nrc-hazmat nrc --near LAT LON --radius-km N --years YYYY` finds it. The workbook holds the
  initial report as given, without validation.

### U.S. Army Corps of Engineers, New Orleans District (MVN)

- **Page:** <https://www.mvn.usace.army.mil/Missions/Regulatory/Enforcement/>, read 2026-11-19 in a
  browser (the site returns 403 to scripts, V27). It covers clearing vegetation or placing fill in
  waters of the U.S. including wetlands, and digging, dredging or building structures in navigable
  waters, without a permit or against its terms.
- **How:** the Regulatory Request System, <https://rrs.usace.army.mil/rrs/>: "you do not need to create
  a log-in and may remain anonymous". Or the Report of Violations Form
  (`/Portals/56/docs/regulatory/ViolationsReportForm_2010.pdf`), mailed to U.S. Army Corps of
  Engineers, New Orleans District, CEMVN-RGJ, Rm 271, 7400 Leake Avenue, New Orleans, LA 70118-3651.
- **What it needs:** "You must be able to provide either a map locating the site or contact
  information for the landowner or contractor doing the work for us to open an investigation."
  Include maps and photographs.
- **Which district.** MVN's Regulatory Division covers southern Louisiana. Its Jurisdiction and
  Enforcement Branch handles enforcement for the whole district. Northern Louisiana parishes are
  outside MVN; check MVN's Permits page for its parish list, and use the Vicksburg District (MVK)
  violations page for the rest (V43).
- **Record later.** No public enforcement index was found. A FOIA request to the district, or
  ORM-Public for any after-the-fact permit (`bayou:usace-408-permits`).
- **The map it asks for.** For clearing seen from orbit, `bayou:premature-construction` gives dated
  before/after crops with the area outlined and the window in which the change began. A change in
  canopy is not proof of fill: 33 CFR 323.2(d)(2)(ii) excludes cutting above ground that does not
  disturb roots or redeposit soil, so report it as possible unauthorized activity.

### Office of Coastal Management (OCM), Department of Conservation and Energy

- **Form:** "Office of Coastal Management Violation Report Form",
  <https://www.dce.louisiana.gov/assets/OCM/Interagency/ENF_COMPLIANCE/ComplaintForm2024.pdf>, live
  2026-11-19. Send by email to **OCMInfo@la.gov**, or by mail to P.O. Box 44487, Baton Rouge, LA
  70804-4487. Phone (225) 342-7591. The form's header still names the Department of Energy & Natural
  Resources; DCE says DENR became DCE on Oct. 1, 2025.
- **Fields:** a yes/no "Do you wish to remain anonymous", a yes/no follow-up request, responsible
  party, location (section, township, range, and latitude and longitude in degrees, minutes and
  seconds), parish, date and time of the activity, coastal use permit number if known, description,
  and directions.
- **Field enforcement.** DCE's Office of Enforcement now includes "coastal field services", phone
  225-342-5540 (<https://www.dce.louisiana.gov/page/OENF>, read 2026-11-19).
- **Record later.** `bayou:la-coastal-use-permits` (an after-the-fact CUP appears in the status
  reports once issued, not marked as after-the-fact; enforcement cases never appear) and a public-records
  request to DCE.

### DCE, oil and gas, pipelines, injection wells

- **Page:** <https://www.dce.louisiana.gov/page/report-an-emergency>, read 2026-11-19. For an oil
  spill, call NRC at 800-424-8802. Environmental emergencies involving oil and gas, injection wells, E&P
  waste or pipelines go to the State Police. The pipeline incident number is **225-342-5540**
  (Monday–Friday 8–4:30), with **225-342-5515** and **225-342-5505** answering 24 hours a day.

### EPA: report an environmental violation

- **Page:** <https://echo.epa.gov/report-environmental-violations>, read 2026-11-19. Online tip form:
  location, city, state, ZIP, responsible party type, whether it is still occurring, date, whether it
  is an emergency (if yes, it says to call 911 and then the NRC), intention, and method (release,
  dump, spill, spray, fill, falsified records, and so on). There is a Spanish version.
- **Use** it as escalation, or as a second channel when the state doesn't respond. A tip creates no
  public record; following it up means a FOIA request to EPA.

### Parish

- Noise, nuisance, drainage, unpermitted local construction, and work against a parish permit or
  zoning condition. Find the parish's code-enforcement, permits or council-district contact on its own
  site; no parish channel was checked for this file. For St. Charles Parish, the companion plugin holds
  the parish side: `scp-civics:scp-facilities` has the parish call table (the 24/7 Emergency Operations
  Center, which takes odor reports at any hour, the recorded public line, Waterford 3, company community
  lines) and the parish roster of registered sites, `scp-civics:scp-ordinances` finds the code sections
  (noise, nuisance, zoning) to cite, and `scp-civics:scp-government` lists the offices.
- **Record later:** a public-records request under R.S. 44 (`bayou:la-public-records-request`).

## Follow-up: where each record appears

| Body | What the filer gets | Where the agency's record turns up | Tool |
|---|---|---|---|
| LDEQ | Online form: an `OC####` confirmation, not the T-number (V41); ask for the T-number by phone or reply | EDMS, under the incident's T-number, once the report is final | `incident-log followup --incident T-NNNNNN`; `ldeq-edms-search` |
| NRC | Report number on the call | Yearly FOIA workbook | `csb-nrc-hazmat nrc`, `nrc-report` |
| Corps MVN | RRS confirmation | FOIA; ORM-Public if an after-the-fact permit follows | `usace-408-permits` |
| OCM | Follow-up if requested on the form | Status reports (after-the-fact CUPs once issued); records request | `la-coastal-use-permits` |
| EPA | Submission confirmation | None public; FOIA | — |
| Parish | Varies | Records request | `la-public-records-request` |

## Open

- V41: one online filing (file checked 2026-11-03) returned an `OC####` confirmation, and the T-number came later.
  Whether that always holds rests on one filing.
- V42: which AI a finished complaint investigation is indexed under (the facility, the complainant's
  location, or none). The two complaint records seen at AI 1406 were indexed there, a January 2026
  citizen complaint about Shell Norco (T-227223, EDMS 15127553) is indexed under the facility's AIs 4384 and
  26336, and a 2026 online complaint's file (checked 2026-11-03) was indexed under the source's AIs. Four cases, all
  under the facility; not yet a rule.
- V43: the exact MVN/MVK parish split for regulatory enforcement.
- Legal risk while documenting (trespass, drones over facilities): see `references/organizer-legal-risk.md`
  once it exists (roadmap S5). Until then: photograph from public places or with the property owner's
  permission, and don't fly over a plant.
