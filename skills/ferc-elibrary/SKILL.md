---
name: ferc-elibrary
description: "Use for FERC dockets (interstate gas pipelines, LNG terminals, NEPA pre-filing, rate cases): filings, EIS/EA, orders, comment and intervention periods. Also MISO interconnection queue requests and DOE LNG export dockets."
argument-hint: docket <CP22-21[-001]> [--all] | eis|orders|notices|movants <docket> | search "<project or company>" | files|get <accession> | doe <21-131-LNG>
allowed-tools: Bash, Read, WebFetch, WebSearch
metadata:
  freshness-cadence: "quarterly"
  freshness-watch: "eLibrary search API and file download URLs; MISO queue file; DOE fergas-api getDocketOrderList/getDocketWithContacts (anonymous); energy.gov/hgeo year applications pages and docket index table layout; e-Docket Room year links; 10 CFR Part 590"
  freshness-review-by: "2027-06-01"
  freshness-verified: "2026-12-08"
---

# FERC eLibrary

[eLibrary](https://elibrary.ferc.gov/eLibrary/search) is FERC's record of every filing and issuance, organized by docket. The web page is an Angular app over a JSON API (`https://elibrary.ferc.gov/eLibraryWebAPI/api/`). The API answers anonymous requests, with no login, no CAPTCHA and no browser session. Each document has:

- an **accession number**: `YYYYMMDD-NNNN`. In observed data (not documented by FERC), 3000s serials are FERC issuances, 5000s are e-filings and 0000s are paper filings;
- one or more **Class / Type** labels;
- an **availability** code: `P` public, `C` CEII, `N` non-public (privileged);
- the dockets it was filed under, its filer and agent affiliations, and its transmittal files.

## Script

```bash
S="${CLAUDE_PLUGIN_ROOT}/skills/ferc-elibrary"
F() { uv run -q --no-project python -I "$S/ferc.py" "$@"; }

F health                                   # API up; CP22-21 totalHits == unique rows paged (~20 s)
F search "Commonwealth LNG"                # find the docket: description search, dockets tallied
F search "Monkey Island" --fulltext        # also searches document text (broad; relevance-ordered)
F docket CP22-21                           # newest 50 filings, availability counts, co-listed dockets
F docket CP22-21 --all --json              # the whole docket (1,114 filings, ~6 pages of 200)
F docket CP22-21-001                       # one sub-docket (-000 is the original application)
F docket CP22-21 --class Intervention --type "Motion/Notice of Intervention"
F docket CP22-21 --since 2025-01-01 --until 2025-06-30 --date-type issued
F docket CP22-21 --text "Monkey Island"    # filings on the docket mentioning a place
F eis CP22-21                              # DEIS / FEIS / supplemental / EA, with volume sizes
F orders CP22-21                           # Commission orders first, then staff delegated letters
F notices CP22-21                          # what each notice opens (scoping, DEIS comments, interventions)
F movants CP22-21                          # intervention motions grouped by filer, oppositions, late grants
F classes environmental                    # valid --class/--type strings
F files 20230728-3008                      # transmittal files, sizes, per-file availability
F get 20261016-5151 --out ./ferc           # public files -> ./ferc/20261016-5151/
F get 20230728-3008 --file 1 --out ./ferc  # one volume of a large set
```

- `--json` and `--refresh` go before or after the subcommand.
- Searches, file lists and the class vocabulary are cached for one day under `~/.cache/bayou/ferc-elibrary/`.
- Exit codes:
  - 2: bad arguments, or `get` above 25 MB or 10 files without `--yes`. The file list and total size are printed.
  - 3: the docket has no filings, the accession is unknown, or the Class/Type is not in eLibrary's vocabulary. Near matches are printed.
  - 5: eLibrary is unavailable, or a Cloudflare or F5 page came back instead of JSON.

## Workflow

1. **Find the docket.** Run `search "<project or company>"`. The output tallies the dockets among the hits. Pipeline operators in `phmsa-npms-search` results use their legal names, which also work here. Federal Register notices of FERC actions cite the docket too (`federal-register-search`).
2. **Find the pre-filing docket.** Pre-filing review in a `PF` docket is mandatory for LNG terminals and their related pipelines, and optional for other gas projects (18 CFR 157.21(a), (b)). It comes before the `CP` application. `docket <CP>` lists **co-listed dockets**. For CP22-21 (CP2 LNG), PF21-1 appears because scoping comments and early motions were filed under both. Scoping comments filed in the PF docket are part of the NEPA record.
3. **Timeline.** `docket <CP> --all --json` returns the whole record. The milestones are:
   - the application;
   - the notice of application, which sets the intervention deadline;
   - the NOI and scoping;
   - the DEIS, then the FEIS (or EA);
   - the certificate order;
   - rehearing requests and rehearing orders;
   - construction clearances (delegated letters).
4. **Environmental documents.** `eis` lists each EIS volume and its size. Volume I is usually the analysis; the appendices hold alignment sheets, wetland and habitat surveys and air modeling. `notices` shows which notices opened a comment period. **The deadline is printed in the notice, not in eLibrary's description.** Run `get` on the notice and read it. Supplemental EISs (DSEIS/FSEIS) reopen comment, as they did on CP22-21 in 2025.
5. **Who is in the case.** Run `movants`. See [Movants versus parties](#movants-versus-parties) before calling anyone a party.
6. **Read the documents.** `get` fetches only public files. Large EIS sets need `--yes` or `--file N`; announce the size first. Check for a text layer with `pdftotext -l 2 file.pdf - | head`. Send only scanned PDFs to `document-ocr`.

## Docket prefixes

| Prefix | What it is |
|---|---|
| `CP` | Natural Gas Act certificates: interstate pipelines and compressor stations (§7), and LNG import/export terminals (§3). Sub-dockets `-001`, `-002` are amendments, variances or later phases. |
| `PF` | NEPA pre-filing review, before the CP application. No certificate issues here, but scoping happens here. |
| `RP` | Interstate gas pipeline rates and tariffs. |
| `ER` / `EL` | Electric rates, interconnections and complaints (Federal Power Act). |
| `P-` | Hydropower licenses (for example `P-1494`). |

LNG **export** also needs a Department of Energy authorization, in a DOE docket such as `21-131-LNG` that is not in eLibrary. See [DOE LNG export authorizations](#doe-lng-export-authorizations). Intrastate pipelines are outside FERC's certificate jurisdiction and have no eLibrary docket. Louisiana utility rate cases are at the LPSC (`lpsc-dockets`), not FERC.

## Movants versus parties

`movants` shows who *moved* to intervene. It takes eLibrary's `Intervention` class and adds motions filed under other classes (joint "comments and motion to intervene", for example). Filer names are grouped after folding case, punctuation and plurals, so "Fisherman/Fishermen Involved in Sustaining Our Heritage" becomes one filer; the variants are shown. Party status is a separate legal question:

- **18 CFR 385.214(c)(1).** A timely motion with no answer in opposition within 15 days makes the movant a party at day 15.
- **385.214(c)(2).** If an answer in opposition is filed within 15 days of a timely motion, or the motion is late, the movant becomes a party only when the motion is expressly granted. An answer filed after day 15 does not undo party status already gained. `movants` lists the **answers** to interventions and the **Commission notices granting late interventions** for this reason. Compare each answer's date with the motion's date.
- **385.214(a)(2).** State agencies and the other listed entities become parties by a timely *notice* of intervention.
- **18 CFR 380.10(a)(1)(i).** A motion to intervene filed within the DEIS comment period is deemed timely. A "Motion/Notice of Intervention" filed a year after the notice-of-application deadline may still be timely.
- The "late motion" label reflects only eLibrary's type and the filer's own wording.

Party status matters downstream. Under Natural Gas Act §19, only a party can seek rehearing, and only a party aggrieved by the order on rehearing can petition for review. Petitions go to the D.C. Circuit, or to the circuit where the natural-gas company is located or has its principal place of business. For a Louisiana project, check the D.C. Circuit and the 5th Circuit (`pacer-case-search`).

**Service list.** FERC Online's [eService list](https://ferconline.ferc.gov/eServiceList.aspx) is the official list of intervenors and their contacts. Its F5 firewall rejects scripted requests ("Request Rejected"). If the user needs it, open it in a browser (Claude in Chrome): enter the docket (`CP22-21-000`), then read the table. It includes personal emails and phone numbers; summarize organizations, and do not republish individuals' contact details.

## Restricted documents

`get` never downloads `C` or `N` files. It lists them with the route to request them:

- **CEII (`C`, 18 CFR 388.113).**
  - A movant or intervenor can request the complete document from the filer with an executed protective agreement. It is due within five business days if no one objects (§388.113(g)(4)).
  - A landowner crossed by or near the project can get alignment sheets from FERC staff with proof of property interest (§388.113(g)(3)).
  - Anyone else files a request with FERC's CEII Coordinator, with a non-disclosure agreement (§388.113(g)(5)).
- **Privileged (`N`, filed under 18 CFR 388.112).** Parties can usually get it under the proceeding's protective agreement. Anyone else files a FOIA request with FERC's Director, Office of External Affairs (18 CFR 388.108).
- One accession can mix public and CEII files: a public cover letter with CEII attachments. `files` shows availability for each file.
- On CP22-21, 198 of 1,114 documents are CEII and 75 are non-public. Most of the CEII documents (176) are construction compliance reports: implementation-plan volumes.

## Limits and traps

- **Silent zeros.** eLibrary returns `success:true` with 0 hits for a misspelled Class/Type or an unknown date type. The script checks every Class/Type against `GetClassTypes` and exits 3 with near matches. It allows only the `filed`, `issued` and `posted` date types. When a valid filter matches nothing, it reports the docket's total, so "0 EIS on a docket with 1,114 filings" is distinguishable from a wrong docket number.
- **Class filters miss things.** Joint motions, answers and late-intervention grants are classed under Pleading/Motion, Comment or Notice. `movants` adds a description search for that reason; for other questions, use `docket --text`.
- **Descriptions are summaries.** eLibrary's one-line description is staff-written. Deadlines, conditions and the Commission's reasoning are in the PDF.
- **Ordering.** Docket listings are newest first. `search` and `docket --text` rank by relevance and show the top N.
- **Omnibus filings.** Service-list updates and rulemaking comments are filed under dozens of dockets. They inflate co-listed docket counts; read the description.

## MISO interconnection queue

A generator that connects to the MISO grid (all of Louisiana's Entergy and Cleco territory) needs a
queue position. MISO publishes the whole queue as JSON (`https://www.misoenergy.org/api/giqueue/getprojects`,
about 2.3 MB, no key), and the Expedited Resource Addition Study (ERAS) fast-track requests as a
separate workbook (about 45 KB xlsx) linked from its
[Generator Interconnection](https://www.misoenergy.org/planning/resource-utilization/generator-interconnection/)
page. `miso_queue.py` caches both for a day and filters both the same way:

```bash
M="python3 ${CLAUDE_PLUGIN_ROOT}/skills/ferc-elibrary/miso_queue.py"
$M --poi waterford                         # every request at the Waterford substations
$M --state LA --parish "St. Charles"       # by parish, plus unlocated requests (below)
$M --state LA --fuel gas --status active
$M --project J3871 --json
$M --project E0029                          # an ERAS request (E-number)
```

Each request shows its project number, status, fuel and facility type, summer MW, parish, point of
interconnection (POI), transmission owner, study cycle and phase, and its queue, in-service,
withdrawn and done dates. ERAS requests print in their own block with the interconnection customer,
GIA status, requested NRIS MW, the MW range of the need, and MISO's non-confidential summary of
that need. `--owner` matches the customer as well as the transmission owner there. Exit 2 means
the queue could not be read and no cached copy exists. An unreadable ERAS workbook prints "ERAS NOT
CHECKED" and leaves the exit status alone; read that as unknown, not as no ERAS request.

- **New requests have no location.** MISO leaves the state and county blank for recent cycles
  (DPP-2026: 211 of 320 blank-location requests in October 2026). With `--state` or `--parish`, the
  script also lists blank-location requests whose transmission owner serves that area, marked
  "location not published". In October 2026 that meant eight Entergy Louisiana requests: six of 720
  to 1,540 MW, and two 0 MW R-numbered records (4,500 MW active in all). Treat them as candidates, not matches.
- **The POI is the strongest key for one plant.** Parish names are spelled inconsistently ("St.
  Charles", "St. Charles Parish"; the script normalizes both), and a plant can connect at a
  substation in the next parish. `--poi waterford` finds the requests in St. John the Baptist that
  connect at Waterford 230 kV.
- **Withdrawn is not cancelled.** A plant can leave the queue by three routes, and only two show
  up in the script's output. Waterford shows all three:
  - **A new number in the queue.** Check the new cycle's unlocated requests.
  - **ERAS.** Waterford 5 is ERAS request E0029, with a GIA executed and filed. MISO's summary
    says the need "is being driven by a hyperscale data center."
  - **The replacement-generator process.** A utility reuses a retiring unit's interconnection
    rights at the same point of interconnection. Neither list shows this. Waterford 6's tie-lines
    run across the river to the Little Gypsy substation to use the rights of Little Gypsy 2 and 3
    (ELL application, LPSC U-37853, 2026-02-11, pp. 10–11).

  J3871 (735 MW, Waterford 500 kV) and J3796 (735 MW, Nelson 230 kV) were withdrawn the same day,
  2025-09-24. Westlake, the Nelson plant, is now ERAS request E0045. Read the utility's
  certification application (`bayou:lpsc-dockets`) for the interconnection route before calling a
  project dead or new.
- The generator interconnection agreement for a request that reaches GIA is filed at FERC as an ER
  docket. Search for it here with `search "<project number or plant name>"`.

## DOE LNG export authorizations

An LNG export terminal needs two federal authorizations. FERC sites and certifies the terminal
under NGA §3 (the `CP` docket above). DOE separately authorizes exporting the gas, in its own
docket (`21-131-LNG`, read "FE Docket No." on older papers). DOE's office has been renamed twice,
and the records show all three names: the Office of Fossil Energy (FE) on 2016 papers, the Office
of Fossil Energy and Carbon Management (FECM) on orders through October 2025, and the
Hydrocarbons and Geothermal Energy Office (HGEO) on orders from March 2026.
Old `energy.gov/fecm/...` links redirect to `/hgeo/`.

Each application has up to two portions, which are decided separately:

- **FTA.** Exports to countries with a free trade agreement requiring national treatment for gas
  are "deemed to be consistent with the public interest" and are "granted without modification or
  delay" (NGA §3(c), 15 U.S.C. 717b(c)). DOE's Federal Register notice covers only the non-FTA
  portion, so the FTA portion has no protest window.
- **Non-FTA.** DOE must authorize the export unless, after opportunity for hearing, it finds the
  export inconsistent with the public interest (NGA §3(a)). This portion gets a Federal Register
  notice, which opens the protest, intervention and comment window. That window is where the
  public comes in.

### Script

```bash
D() { python3 -I "${CLAUDE_PLUGIN_ROOT}/skills/ferc-elibrary/doe_lng.py" "$@"; }

D search "Commonwealth LNG"          # dockets whose order holders match (f/k/a names too)
D docket 21-131-LNG                  # orders, pending portions, service list by org, every filing
D filings 21-131-LNG --kind protest  # also intervention, comment, answer, notice, order, rehearing,
                                     #   off-the-record, nepa, extension, ownership, study, report
D parties 21-131-LNG                 # service list: organizations and roles, no personal details
D pending --since 2024               # long-term LNG dockets with an undecided portion
D year 2026 [--all-gas]              # applications filed that year, with docket index links
D get 21-131-LNG --item 13 --out ./doe          # one filing's PDFs (guard: 25 MB / 10 files)
D filings 21-131-LNG --url <docket index page>  # when the year page has no link for the docket
```

- It reads two records:
  - DOE's e-Docket database: an anonymous JSON API at `hgeo.energy.gov/fergas-api/ws/dockets/`,
    behind [the portal](https://hgeo.energy.gov/fergas-fe/#/docketOrderList).
  - The docket's **Docket Index** page on energy.gov, reached from the per-year applications page.
- The e-Docket database supplies the orders and the service list. The docket index page supplies
  the filings.
- `--json` and `--refresh` work as in `ferc.py`. Everything is cached for a day under
  `~/.cache/bayou/doe-lng/`.
- Exit codes:
  - 2: bad arguments, or a download over the guard without `--yes`.
  - 3: no such docket, no docket index page found, or the filter matched nothing.
  - 5: DOE unreachable.

### Workflow

1. **Find the docket.** You can find it in four ways:
   - `search "<company>"`. It matches the names on the docket's orders, so a project company
     renamed since its application (Waller Point LNG became Commonwealth LNG) is found under
     both names.
   - `year <YYYY>`, to list that year's applications.
   - The Federal Register notice, whose `docket_ids` carries the DOE docket number.
   - The FERC EIS, which cites the DOE docket.

   One project can have several dockets: the original application, an expansion, a re-export
   docket and an older vacated authorization. Commonwealth has 12-152-LNG (vacated), 13-153-LNG
   and 19-134-LNG.
2. **Read the status.** `docket` prints each order with its date, status and DOE's action labels
   (Conditional Authorization, Final Order, Deny Rehearing, Amend To Authorization, Order Vacating
   Auth, and others), plus a link to the order PDF.
   - A `PENDING` line is an undecided portion. The database does not say whether it is the FTA or
     the non-FTA portion. Read the notice or the docket index.
   - CP2 (21-131-LNG) shows the usual non-FTA sequence:
     - FTA order 4812 (2022-04-22);
     - conditional non-FTA order 5264 (2025-03-19);
     - a NEPA categorical exclusion determination (2025-10-20, docket index item 47);
     - final order 5264-A (2025-10-21);
     - Sierra Club and NRDC's rehearing request (2025-11-20);
     - DOE's notice that it would consider the request further (2025-12-19);
     - rehearing denied in 5264-B (2026-03-26).
3. **Find the window.** In `filings`, a notice row whose deadline reads `OPEN` is a live window,
   quoted from DOE's own line ("no later than 4:30 p.m., Eastern time, ..."). Read the notice PDF
   for its terms. Recent non-FTA notices give 60 days. The rule's floor is 30 (10 CFR 590.205(a)).
   - Change-in-control notices and export-commencement extension requests also open windows:
     Gulf LNG 12-101-LNG (April 2026) and Texas LNG 15-62-LNG (October 2026).
   - `federal-register-search` finds these notices across all dockets. See its DOE recipe.
4. **Who is in the case.** `parties` lists the official service list by role: applicant (and its
   counsel), intervenor, interested party. It prints organizations only.
   - Contact addresses for service are on the portal's
     [service list page](https://hgeo.energy.gov/fergas-fe/#/serviceList). Open it in a browser
     when serving a filing. Don't republish individuals' details.
5. **Read the documents.** `get` downloads one filing's PDFs.
   - Intervenors' protests carry their exhibits. Sierra Club's CP2 protest has 24 files.
   - The applicant's answer responds to the protests and interventions.
   - Off-the-record communications (590.108) show who contacted DOE's decision-makers outside the
     record while the case was contested. DOE places them in the docket.

### Procedure (10 CFR Part 590, eCFR current to 2026-12-04; verified 2026-12-08)

- **Party or not.**
  - Commenting or protesting does not make you a party (590.304(b)), and only parties can seek
    rehearing (590.501(a)).
  - To become one, file a **motion to intervene** by the notice deadline (590.303(d)). It must
    state the facts behind your interest (590.303(b)) and your position, with its factual and
    legal basis (590.303(c)). It names at most two people for the service list (590.303(d)).
  - A state commission intervenes as of right by notice (590.303(a)).
  - Answers to a motion are due within 15 days (590.303(e)).
  - An unopposed motion is deemed granted, but only for the interests it asserted (590.303(g)).
  - An opposed or late motion makes the movant a party only when DOE expressly grants it
    (590.303(f)).
- **Ask for procedures in the window, or lose them.** You can request:
  - further written comments;
  - discovery;
  - a conference, an oral presentation or a trial-type hearing.

  Failing to ask within the notice period waives them (590.205(b), 590.310). DOE may then decide
  on the written record (590.316).
- **Form.** Every document must be signed and verified under oath or affirmation, and must carry
  a certificate of service with the date of service (590.103(b)).
  - In the initial notice period, when the parties are not yet known, serving the applicant and
    DOE is enough (590.107(b)). After that, serve everyone on the official service list
    (590.107(a)).
  - Recent notices (for example 91 FR 48848, 26-78-LNG) ask for email to `fergas@hq.doe.gov`, with
    the docket number in the title line. Filings must be in English, and attachments must have no
    active hyperlinks and no passwords.
- **Deadline.** The time in the notice governs: 4:30 p.m. Eastern. Documents received after
  4:30 p.m. count as filed the next business day (590.105(a)).
  - The notice also gets a regulations.gov docket (`DOE-HQ-2026-1189` for 26-78-LNG). Its
    `commentEndDate` (2026-10-03T03:59Z, that is 11:59 p.m. ET) runs **past** the legal deadline.
  - A regulations.gov comment is not served on anyone. Use regulations.gov only for plain
    comments. File protests and motions by email, and serve them.
- **Rehearing and review.**
  - A party aggrieved by an order may apply for rehearing within 30 days of issuance, stating
    each ground specifically (590.501). DOE's Order 5264-B cites NGA §19(a) for the same 30 days.
  - Applying for rehearing is not a stay (590.502).
  - If DOE has not acted within 30 days, the request is deemed denied, and the denial is final
    agency action (590.504). DOE can still rule later, as it did on CP2.
  - CP2's petitioners filed a petition for review in the D.C. Circuit (*Sierra Club v. DOE*,
    No. 26-1036, filed 2026-02-17) before DOE ruled on rehearing.
  - The court options and filing window for review of a DOE export order have not been checked
    here. Confirm both with counsel.

### Limits and traps

- **Docket year format.** The API wants a two-digit year string: `"2021"` silently returns
  nothing. The script normalizes `2021-131-LNG`, `FE Dkt. No. 21-131-LNG` and `16-015-LNG`.
- **Repeated rows.** The API returns one row per order: CP2 came back five times, and the full
  set is 7,077 rows for 5,780 dockets. The script merges them.
- **`expire` is not one thing.** The database's expire date means different things on different
  orders. On CP2, FTA order 4812 shows 2031-04-21 and the non-FTA orders show 2050-12-31, the
  end of the term the application asked for. Read the order for the export commencement deadline
  and the term.
- **Broken links.** The e-Docket Room's year links are broken for 2025 (a `-0` slug) and 2023
  (`cms.doe.gov`, which does not answer the public; checked 2026-12-08). The script tries the
  normalized `www.energy.gov/hgeo` URL first and rewrites `cms.doe.gov` file links. Pre-2014
  order links in the database (`fossil.energy.gov/programs/...`) return 503. Use the docket
  index's copy instead.
- **Keyword labels.** The kinds (`protest`, `nepa`, ...) come from DOE's one-line description.
  "Motion to Intervene and Protest" is both. Read the filing before relying on the label.
- **Missing index links.** When a year page has no docket index link for a docket, `filings`
  exits 3 and names the page it checked. Find the page on energy.gov and pass it with `--url`.
  The 2013, 2016 and 2021 layouts were checked on 2026-12-08.
- **FERC's parallel rulemaking.** FERC has proposed procedures to authorize some activities at LNG
  plants without case-specific NGA §3 or §7 orders (RM26-2-001, FR Doc. 2026-21443, 2026-10-20). Comments
  were due 2026-12-21 (checked 2026-12-08). That rulemaking is FERC's, not DOE's.

## Related skills

- `phmsa-npms-search`: pipeline location and operator. An interstate gas line there has a CP certificate here.
- `federal-register-search`: FERC NOIs, notices of availability and certificate orders also appear in the Federal Register, with the comment date.
- `la-comment-calendar`: put FERC scoping and DEIS comment deadlines (from `notices` plus the notice PDF) on the calendar.
- `public-comment`: draft scoping, DEIS or intervention comments. A motion to intervene must state the movant's interest and position (385.214(b)).
- `la-coastal-use-permits`, `usace-408-permits`: the state coastal-use and Corps permits that the same pipeline or terminal needs.
- `document-ocr`: scanned PDFs only.
- `pacer-case-search`: petitions for review of FERC orders (D.C. Circuit, 5th Circuit) and of DOE export orders (CP2: D.C. Cir. No. 26-1036).
- `public-comment`, `la-comment-calendar`: a DOE protest or motion to intervene, and its deadline, from `doe_lng.py filings`.
- `lpsc-dockets`: Louisiana utility dockets, for state-jurisdictional matters, including the certification of a new plant whose MISO queue position is listed above.
