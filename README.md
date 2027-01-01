# Bayou Blockade — Claude Code Plugin

A Claude Code plugin for **environmental-justice research and permit-application
interrogation** in Louisiana and at the federal level.

It bundles two things:

1. **`/bayou:permit-analysis`** — a multi-step pipeline that reads OCRed permit
   applications, interrogates them against a curated question bank, and produces a
   provenance-cited findings report you can build a public comment on top of.
2. **60+ research skills** — thin, documented wrappers over the public data sources
   that fenceline-community work actually depends on: LDEQ EDMS, EPA ECHO/TRI/CAMPD,
   PACER/CourtListener, OSHA, PHMSA, USACE, FEMA, CPRA, NASA FIRMS, USGS/NOAA water
   data, the Federal Register, FAA/ADS-B flight records, and more.

Each skill exists because the underlying portal is hostile to research — CAPTCHAs,
undocumented ArcGIS endpoints, decommissioned domains with live backing services,
scanned image-only PDFs. The `SKILL.md` files record what actually works, including
the dead ends.

**This is not legal advice, and no output here is filing-ready on its own.**
`permit-analysis` and `public-comment` produce drafts with provenance citations —
every citation still needs to be checked against the source document, and every
draft against your own judgment, before anything is submitted to a regulator.

## Requirements & compatibility

Built and tested against **Claude Code only**. Almost every skill here declares
`Bash` in its tool permissions because it shells out to `curl`/`python` for direct
API calls, and several depend on Claude-Code-specific primitives that a chat
interface doesn't expose: headful Playwright browser automation for CAPTCHA-gated
portals (`ldeq-edms-download`, `sonris-session`), SSH to a separate OCR box or a
local `conda` environment (`document-ocr`), and cron-based recurring jobs
(`exec-travel-monitor`). Claude Code itself requires a Claude subscription (Pro or
higher) or Claude Developer Platform (API) billing.

Claude.ai has its own, separate Agent Skills feature (Pro/Max/Team/Enterprise —
not available on the Free plan) using the same `SKILL.md` format, but its hosted
skill-execution sandbox doesn't give a skill the same shell-plus-network access
Claude Code's Bash tool does. Because of that, none of the skills in this repo are
turnkey-portable to Claude.ai as-is — the exceptions are the two writing-style
skills, `toxic-truth-teller-style` and `ej-comment-style`, which have no tool
requirements and work anywhere Agent Skills are supported. (`ej-comment-style`
cross-references a few other skills in this repo for source-gathering and citation
checking; those pointers go dead off Claude Code, but the style guidance itself
does not depend on them.) If you want data-lookup skills that run natively as MCP
servers instead (Claude.ai, Claude Code, or any MCP client), see the "Overlapping
MCP servers" note under Skills below.

## Install

This repo is itself a plugin marketplace. From inside Claude Code:

```
/plugin marketplace add Lythimus/bayou-blockade-skills
/plugin install bayou@bayou
```

### Alternative: local directory (for development on the plugin itself)

In `~/.claude/settings.json`:

```json
{
  "enabledPlugins": { "bayou@local": true },
  "extraKnownMarketplaces": {
    "local": { "source": { "source": "directory", "path": "/Users/you/.claude/plugins" } }
  }
}
```

Clone this repo to `~/.claude/plugins/bayou` (the directory name must be `bayou`, to
match `name` in [.claude-plugin/plugin.json](.claude-plugin/plugin.json)), then restart
Claude Code.

Some skills need per-machine setup that is **deliberately not in this repo**:

- **API keys and settings** (hosts, paths, account emails) live in `~/.claude/bayou-credentials.md` — deliberately *outside* this
  repo, so a stray `git add -A` cannot commit them — or in the OS keyring (macOS Keychain,
  Windows Credential Manager, Secret Service on a Linux desktop). Copy
  [bayou-credentials.example.md](bayou-credentials.example.md) there and fill it in; its
  "Keyring" section says how to move the values into the keyring. Every script and skill
  looks keys up through [scripts/bayou_creds.py](scripts/bayou_creds.py) (environment, then
  keyring, then the file) and fetches them inside the command that uses them, so no key
  passes through the conversation. Every entry is optional; skills that need a key say so and
  fail with a clear message when it is missing, and most skills need no credentials at all.
- **Personal profile** for `nextdoor-campaign`, `public-comment`, and `hearing-prep` (and, for its
  data-service contact line only, `la-species-cultural-review`) lives at
  `~/.claude/bayou-profile.md` — same reasoning as credentials, but for personal narrative
  material (health, exposure, ancestral ties, parish reach) instead of API keys. Copy
  [skills/nextdoor-campaign/profile.example.md](skills/nextdoor-campaign/profile.example.md)
  there and fill it in. `public-comment` uses it to establish standing or interest. For a
  permit it is a **standing gate**: family presence inside the permit's covered parishes is
  what makes the commenter an "aggrieved person" under La. R.S. 30:2050.21, and therefore what
  preserves the right to appeal. For a rulemaking, a bond hearing or a local land-use decision,
  it supplies an interest statement instead, and the LDEQ appeal statute is never cited.
- **Brand** for `campaign-site` and `meeting-clips` lives at `~/.claude/bayou-brand.md`: the
  palette (keyed by the site's CSS token names), font families and the colours clips use. It holds
  no secrets, so scripts may parse it, but it names who runs the campaign. Copy
  [bayou-brand.example.md](bayou-brand.example.md) there. Without it, both use the campaign-site
  template's palette, and `campaign-site`'s build warns when `site.css` and the brand file disagree.
- **YouTube upload credentials** for `meeting-clips` live in `~/.claude/bayou-youtube/`
  (`client_secrets.json` for the user's own OAuth client, and the `request.token` cache). Both are
  secrets; see `skills/meeting-clips/references/youtube.md`. Nothing else needs them.
- **Watchlist** for `exec-travel-monitor` lives at
  `~/.claude/bayou-exec-travel-watchlist.json` — same reasoning again, since a real
  watchlist is per-investigation data (real companies, tail numbers, research notes).
  Copy [skills/exec-travel-monitor/watchlist.example.json](skills/exec-travel-monitor/watchlist.example.json)
  there and fill it in.
- **Node dependencies** — `skills/ldeq-permit-status/`, `skills/ldeq-edms-download/` and
  `skills/epa-webfire-reports/` each need `npm install` (Playwright).
- **Bulk datasets** — `skills/aircraft-registry-lookup/` downloads the FAA releasable
  registry into its own `cache/` on first use.
- **OCR** — `/bayou:document-ocr` runs Surya locally (`surya_ocr` on `PATH`, or a `conda` env) for
  geometry, plus one of two independent VLM readers for cross-checked reading order:
  `OCR_BACKEND=remote` (default) runs the readers on a separate GPU box over SSH — set
  `OCR_SSH_HOST`/`OCR_REMOTE_ROOT` (stored like the API keys above) and provision it per
  `skills/document-ocr/references/remote-setup.md`; `OCR_BACKEND=local` runs
  [MinerU](https://github.com/opendatalab/MinerU) in its own `conda` env on the same machine as
  Surya instead; `OCR_BACKEND=azure` runs no model locally, using each PDF's own text layer where it
  is good and Azure for the rest. That backend and the optional `--azure` escalation need an Azure Document Intelligence key (see
  `bayou-credentials.example.md`) and bill per page.

## The permit-analysis pipeline

`/bayou:permit-analysis <doc.txt> [up to 4 docs] [--project-info <path>]`

1. **Classify** the project: permit-type codes, process (`landfill`, `CCS`, `gas-power`,
   `data-center`, …), applicant, location, and the posture of the decision.
2. **Select** questions with `bank.py select`. It applies each group's include rule in
   `questions/sections.csv`, filters rows by permit type, and leaves the conditional groups
   (tribal, fisheries, pipeline route, …) to the orchestrator. Every bank row names the defect it
   tests for (`questions/defect-types.csv`), the authority, the cure and the skills that answer it,
   so each question carries a tier hint before any analysis runs.
3. **Draft bespoke questions** for this specific project, modeled on the real
   questions from prior campaigns in `questions/exemplars.csv` (River Birch,
   Waterford 5 & 6), each with a defect type and a checked authority.
4. **Review gate**: you approve the question set before any analysis runs. Then
   `bank.py scaffold` writes `verification/` and seeds the research to-do list.
5. **Extract**: Haiku `bayou:permit-extractor` subagents sweep the documents, aiming at
   each question's defect test, and return claimed citations explicitly marked *unverified*.
   `bayou:permit-websearch` subagents chase down external follow-ups.
6. **Verify**: the orchestrator checks every claimed citation against the source text,
   says whether each defect is established, and assigns accuracy and relevance flags. Extraction
   and judgment are separated on purpose: the retrieval agents are forbidden from drawing
   conclusions.

Output is a numbered section set under `verification/` with document-level provenance
(`<file>.txt:<line>`), a findings report led by the core of the case and the Tier 1
candidates, and a research to-do list. For an air permit it also writes `verification/proposed-emissions.csv`, which `/bayou:tri-release-report`
layers onto the existing TRI releases within a radius to chart cumulative burden, and
`/bayou:comparable-facilities` sets against the reported emissions of industry peers.

Feed it machine-readable text. Raw agency PDFs are usually scanned images — run
`/bayou:document-ocr <in-dir> <out-dir>` first.

## Skills

**Overlapping MCP servers.** A few of these skills cover ground that a general-purpose MCP
server already serves: [`envirofacts-mcp`][envirofacts-mcp] (marked ¹ below) wraps the same EPA
Envirofacts tables, and [`nepa-mcp`][nepa-mcp] (marked ²) is a broader NEPA-screening toolkit
across federal GIS layers. Neither does the Louisiana portal navigation, the
OCR-to-verified-citation pipeline, or the comment drafting. When to use them, and how to
install them, is under [External skills and MCP servers](#external-skills-and-mcp-servers).

[envirofacts-mcp]: https://github.com/zachegner/envirofacts-mcp
[nepa-mcp]: https://github.com/pnnl/nepa-mcp

**Louisiana agencies**
| Skill | What it does |
|---|---|
| `ldeq-ai-lookup` | Company name → LDEQ EDMS Agency Interest (AI) number |
| `ldeq-edms-search` | Search EDMS documents by AI number, with filtering |
| `ldeq-edms-download` | Actually download EDMS files — drives a headful browser so you can solve the CAPTCHA |
| `ldeq-permit-status` | Current permit type, activity number, issued/effective/expiration dates |
| `la-comment-calendar` | Open LDEQ draft-permit comment periods and Louisiana Register rulemaking notices |
| `lac33-search` | Louisiana Administrative Code Titles 33 (LDEQ) and 43 (Natural Resources, including the coastal use permit rules in LAC 43:I Chapter 7) by citation, subsection path or keyword |
| `la-rs-search` | Louisiana Revised Statutes by R.S. number or keyword |
| `lpsc-dockets` | Louisiana Public Service Commission dockets and orders: newly opened dockets, docket fields, every filing with its files, downloads and text search by docketId (`--json` for campaign-watch) |
| `ratepayer-impact` | What a large-load contract (a data center's electric service agreement, new plants and lines for one customer) could cost residential customers: residential customers, usage and bills from EIA-861; the revenue requirement of the new assets year by year; a residential customer's monthly share under shown assumptions or a range; the undepreciated balance and lifetime revenue requirement left when the contract ends, net of any exit fee; and the contract terms (length, extensions, minimum bill, exit fee, collateral, ramp, redactions) pulled from the filing with page numbers. Every number labelled measured, inferred, reported or unknown |
| `grid-reliability` | How often a neighborhood loses power and what a new plant or data center changes: EIA-861 utility SAIDI/SAIFI with and without major event days against the state median, EAGLE-I parish outages every 15 minutes since 2014 as yearly customer-hours, hours per customer and worst events, the substations and lines nearest both the neighborhood and the site, and the filings to read for MISO upgrades, cost allocation and firm or interruptible service. Labels every finding measured, inferred, reported or unknown, predicts nothing street by street, and drafts an LPSC records request for circuit-level reliability. `grid.py` works on downloaded files |
| `la-legislative-auditor` | Louisiana Legislative Auditor reports by entity, parish or words in the report name: title, date, type, entity, period and link, including the audits local bodies file. No browser or key |
| `itep-lookup` | LED incentives (ITEP, Quality Jobs, Enterprise Zone, Restoration Tax Abatement) from the FastLane public report and Board of Commerce & Industry agendas and transcripts; promised against reported jobs, payroll and investment; compliance and board votes |
| `fiscal-tradeoff` | What a property tax exemption (ITEP, a PILOT lease, an abatement) costs each local taxing body, by year and over the term, split by millage (school board, sheriff, parish, levee), from the company's own annual tax estimate or the investment at the constitution's 15% assessment ratio; the amount in local costs from each body's own budget (teacher salaries, deputies); forgone taxes per promised and reported job; and a check of LED's estimated-benefit arithmetic |
| `led-project-signals` | LED's public footprint: Certified Sites by parish with availability and their due-diligence file lists (wetland delineation, Phase I cultural survey, SHPO/LDWF letters, deed report), documents on LEDC/BCI/FastSites/reports pages, news releases, LED contracts on LaTrac; official-journal notices of R.S. 44:22 (LED), 44:22.1 (port) and 44:22.2 (parish) confidentiality determinations, with code names and dates, and the rules behind them |
| `campaign-watch` | Early-warning watch on companies, parishes and AIs: new EDMS documents by entry date, newly registered LDEQ AIs, FastLane ITEP applications and QJ/EZ advances with Local ITEP Committee due dates, SBC docket items, parish council/P&Z agenda items with hearing dates, OCM coastal use permit notices with comment deadlines, decided and local-concern CUPs from OCM status reports, EPA Title V review and petition dates, an LDEQ appeal deadline on each final permit, MISO queue and ERAS requests by parish, new LPSC utility dockets, filings and new intervenors on followed ones, Corps New Orleans District permits pending and issued with their public notice dates, R.S. 44:22/22.1/22.2 confidential-negotiation notices statewide, LPFA TEFRA notices and LPFA/port/IDB agendas, and the LED sources; reports only what is new or changed, lists deadlines, replays past windows |
| `decision-clock` | Deadlines after a decision: the 30-day LDEQ appeal to the 19th JDC with EDMS evidence of when LDEQ mailed the notice (earliest and likely windows; never "closed" on the permit date), Title V petition dates from EPA's Louisiana timeline (EPA's date and review end + 60, file by the earlier), coastal use permit, Conservation, Open Meetings, board of adjustment, bond and FERC clocks; citizen-enforcement clocks (CAA/CWA 60-day and R.S. 30:2026 30-day notice periods printed as NOT BEFORE and only ever moved later, the CWA 309(g)(6) day-119 filing limit, the 45-day LDEQ settlement comment period, the five-year penalty limit); Corps NEPA clocks (public notice comment and hearing-request period read from the notice; the 1-year EA and 2-year EIS deadlines the agency owes, printed as AGENCY DUE BY); Louisiana holiday counting (C.C.P. 5059, R.S. 1:55) with later fallbacks shown separately |
| `violation-ledger` | Per-violation ledger for a CAA § 304, CWA § 505 or R.S. 30:2026 citizen-suit notice, or for a comment on a proposed LDEQ settlement or DOJ consent decree. Pulls the facility's DMR violations from ECHO (one missed sample is one row; an exceedance and a late report on one filing are two), ICIS-Air leads and EDMS deviation, emission-event and incident documents; records standard, dates, source and the Fifth Circuit traceability facts; screens each row against ECHO's per-violation enforcement link, LDEQ's monthly enforcement-action lists and settlements, and federal cases, flagging a "possible bar — for counsel" under each statute's different rule; lists open LDEQ settlements with their Date To AG + 45 comment deadline; summarizes the five-year window and the statutory per-day ceiling; drafts (never sends) the notice |
| `la-bond-dockets` | State Bond Commission agenda dockets (docket, item, issuer, par, Volume Cap) and minutes outcomes; LPFA TEFRA notices and board agendas; Port of South Louisiana, Port NOLA, Port of Greater Baton Rouge, and Ascension Parish IDB agendas |
| `financier-map` | The money behind a project: lenders, agents and arrangers in credit agreements and consent amendments on SEC EDGAR (`finance.py edgar`, `parties`), federal grants, loans and contracts on USAspending kept on exact legal name or UEI, and export-credit agency lists (US EXIM Category A/B with the ESIA date and the earliest day EXIM may act, JBIC, K-SURE). Writes a dated, sourced FINANCIERS.md and ENTITIES.md rows. EMMA, mortgage and UCC rows are hand-run (EMMA's terms bar automated access). Drafts, never sends, a diligence memo to lenders' credit and legal staff, which counsel reads first. Feeds the `private-finance` posture of `public-comment`. |
| `commitment-map` | Companies tied to a project without lending to it: MoU and offtake buyers, JV and equity partners, fund LPs. Follows one research path: corporate connection → published obligation (sustainability report, human-rights policy, UNGP/OECD/Global Compact) → where the record contradicts it → which body hears it (the company's own channels, US or home-state OECD NCP, UN Special Procedures, the Global Compact integrity process). Checks whether a deal is still live. Writes COMMITMENTS.md and ENTITIES.md rows. Notes on each body and the risks; a guide, not a filing manual. Letters go through the `corporate-commitments` posture of `public-comment`. |
| `la-court-opinions` | Louisiana Supreme Court and Court of Appeal opinions (First Circuit index for LDEQ permit appeals, CourtListener for the rest): search, decision date/disposition/rehearing actions from the PDF, pin-page lookup, citation verification with writ history and stated coverage gaps; DAL hearing docket (DEQ/DCE/DENR) and Ethics decisions |
| `parish-assessor-gis` | Parish parcel at a point or address, owner of record with source vintage, zoning districts, merged project footprint (GeoJSON), nearest homes and residentially zoned parcels measured from the fenceline, every home within a radius as one row per address (for `canvass-lists`), owners adjoining a footprint or PLSS sections, every tract a pipeline or line route crosses (station order, feet crossed, corridor acres, across parish lines), and title checks: how much of a rezoning the applicant's parcels cover with a neighbour-by-neighbour control on tax-map slop, and the co-owned lots of an old plantation (St. Charles, Ascension, St. James, Vermilion) |
| `eclerks-land-index` | Parish Clerk of Court land and civil index (eClerks LA statewide portal) by party, parish, date and document type: options, sales, servitudes, utility rights of way, resubdivisions, heir sales and successions. Runs in the user's signed-in browser tab; acts need a paid parish subscription |
| `ldeq-eric-emissions` | LDEQ ERIC state emissions inventory by AI: annual certified criteria pollutants and LAC 33:III Ch. 51 toxic air pollutants 1991–present, release-point actual emissions with stack parameters, current TEMPO permitted rates, parish totals, Louisiana same-NAICS peer rankings |
| `ferc-elibrary` | FERC eLibrary dockets (CP pipeline and LNG certificates, PF pre-filing, RP/ER rates, P- hydro): filings, EIS/EA volumes, Commission and delegated orders, notices opening comment or intervention periods, intervention movants with oppositions and late grants, public PDF download with CEII/privileged request routes; MISO interconnection queue and ERAS fast-track requests by parish, substation, fuel or status; DOE LNG export dockets (orders, pending non-FTA portions, service list by organization, filing record with protest/intervention deadlines) |
| `ldeq-lelap-labs` | LDEQ LELAP lab accreditation (LAC 33:I Subpart 3): current scopes by lab, matrix, method and analyte; which labs hold a method; whether a lab was accredited for an analysis on a past sample date, from its EDMS certificates, amendments and suspension notices |
| `parish-council-agendas` | Parish council and planning/zoning commission agendas and minutes, with keyword alerts for rezonings, special and conditional uses, variances, industrial uses, road/servitude and property actions, and inducement/PILOT/CEA/ITEP items; case tracking from P&Z to council ordinance with hearing dates (St. Charles Legistar, Ascension CivicClerk; East Baton Rouge, Plaquemines, St. Bernard CivicPlus; St. James and Assumption scanned PDFs via OCR) |
| `la-state-lands` | State Land Office water-bottom claims (state claimed, dual claimed, judgment against the state, title-file index), state-owned land, WMAs and refuges; OSTR (formerly OMR) mineral leases, operating agreements, State Agency Leases and lease-sale history; every SMEB CO2 storage operating agreement (CS number → operator, resolution, stated vs mapped acres, parishes); Class VI AoR overlap with state pore space (CVI-002); current SMEB agenda figures and sequestration items (public SONRIS GIS, no login) |
| `ldh-drinking-water` | Louisiana public drinking water near an injection well or outfall: public-supply wells near a point or inside a Class VI AoR with the LDEQ SWAP default protection radius (CVI-008); surface intakes downstream of a discharge by USGS NLDI flow trace, with flow km, the SWAP 5-mile critical area, the Mississippi corridor rule and the Bayou Lafourche diversion intakes, and population served including buyers; per-system LDH status (unresolved violations and deficiencies, next sanitary survey), federal SDWIS violations (both Envirofacts tables) and lead/copper 90th percentiles; LDH chemical/coliform/lead-copper results, state violations (boil advisories) and sanitary surveys captured from a visible browser after a user-solved reCAPTCHA, year by year to stay under LDH's 5,000-result cut-off (`dww_capture.js`) |
| `cpra-master-plan` | CPRA 2023 Coastal Master Plan projects, land-change and flood-risk data |
| `federal-nexus` | Statewide directory of federal works and federally funded projects, built from published directories (`federal_projects.py`): federal levee systems (USACE NLD), CPRA projects with a federal sponsor (CIMS: CWPPRA, HSDRRS, WRDA, CIAP, GOMESA…) and federal navigation channels (USACE National Channel Framework) near a point, with distance to edge or alignment, polygon acreage and the nearest row as a stated negative; FEMA HMA subapplications and USAspending infrastructure grants by parish; per-source cadence and per-row `fetched_at`, with `stale`; `screen.py` sorts a site's federal connections into tiers (a federal decision the project needs, federal works nearby, money with no federal decision) from a point or footprint plus the permits the record names, and writes FEDERAL-NEXUS.md for public-comment's `federal-review` posture |
| `la-species-cultural-review` | LDWF rare/T&E species lists, project-review request, NMFS/FWS listed species at a point, coastal waterbird nesting colonies (nest counts, aerial imagery), Essential Fish Habitat and NWI wetlands at a point, NRHP and National Historic Landmark screen (`section106.py`: points and district polygons merged, edge distances, NHLs to 10 mi), tribes with a consultation interest in the parish, and the Section 106 route: lead agency, draft consulting-party request (36 CFR 800.2(c)(5)) in the requester's name, ACHP request, SHPO and Division of Archaeology records — the ESA/Section 106 bundle ² |
| `la-fisheries` | Fisheries evidence around a site: oyster leases (count, acres, distinct lessees, never names), public seed grounds, cultch plants, off-bottom permits, the LDH shellfish harvest area and Prohibited waters, fish and swimming advisories, NOAA vessel-transit counts, statewide landings by species. Built to show significance (LAC 43:I.701.G). Can't say whether shellfish water is open or closed |
| `tourism-recreation-economy` | Tourism and recreation evidence for the benefit-cost side of a record, keyless. Parks, refuges, WMAs and state lands near a point (USGS PAD-US 4.1, edge-to-edge miles), the National Heritage Area it is in or near, and Louisiana Natural and Scenic Rivers nearby, with the R.S. 56:1849 permit they carry. Parish private leisure and hospitality jobs and wages (BLS QCEW), parish visitor spending and travel jobs read from the Office of Tourism's PDF the user saves (Cloudflare blocks scripts), NPS visits, hotel-occupancy tax receipts from tourist-commission audits, national byway designations. Writes IT-ledger rows as values at risk (TRE-001 to TRE-007) |
| `ribits` | Compensatory-mitigation supply from USACE RIBITS. Lists the banks and ILF programs whose service areas cover one or more points (EPA NEPAssist copy, no banner, no credit figures). Parses a browser-run Find Credits page into one row per bank and classification, with totals by habitat, a service-area coverage flag and a cross-check against the copy. Sponsor contacts are dropped. Credits are functional units, not acres. Covers the LAC 43:I.724.E.1 routes for coastal use permits (WET-003, WET-007, WET-008) |
| `tribal-context` | Which tribal governments should hear about a project and why each is listed: the 4 federally and 11 state-recognized tribes from the Governor's Office of Indian Affairs with contacts, Census reservations, trust land and State Designated Tribal Statistical Areas at, near or overlapping the parish, HUD TDAT tribes with THPO contacts, ACS American Indian population (parish, tracts, tribal areas, with MOE), and Native Land Digital names (working notes only). Drafts (never sends) a per-tribe notification packet so each government speaks for itself; routes the fish-consumption-rate argument to the triennial review and EPA. Native Land needs a free key. Its ACS reader works keyless or with `CENSUS_API_KEY` (geography strings are translated for api.census.gov) |
| `slfpaw-geotechnical` | SLFPA-W soil borings, piezometers, cross-sections via the USACE National Levee Database ² |
| `sonris-session` | Establish/check the SONRIS CAPTCHA session cookie other sonris-* skills need (headful solve, ~7-day validity) |
| `sonris-operator-lookup` | Company name → SONRIS operator code (wells, injection, coastal, mineral-lease filings — not just O&G) |
| `sonris-well-lookup` | Find a well by serial/name/field or by parish/section-township-range/lat-lon |
| `sonris-doc-search` | Search and bulk-download SONRIS documents (permits, orders, applications) by operator/well/parish/doctype |
| `la-class-vi` | Louisiana Class VI/CCS program tracker — application status, issued permits, no CAPTCHA session needed |
| `la-public-records-request` | Draft (never send) a Louisiana Public Records Act request to LDEQ, a parish, or another custodian, with deadlines and fee language quoted from the current statute |
| `la-power-map` | Who lobbies for and gives money on behalf of an applicant — Louisiana Ethics lobbyist registrations and campaign contributions; a timing mode (`timing.py`) that compares gifts around an event with the giver's own history, every incident and legislative sessions, and counts recipients' other receipts; OpenCorporates first pass on ownership, GLEIF and SEC Exhibit 21 parent/subsidiary resolution, then the manual path for Secretary of State filings; writes a sourced per-case `ENTITIES.md` ownership map; official conflict screen: the deciding officials' personal financial disclosures checked against those entities, reported as leads with report numbers |
| `shell-llc-unmask` | Who stands behind a project that arrives under a code name or a new LLC: people, addresses, phones and domains shared across entities (commercial registered agents ignored), a grade for the link to a named owner (confirmed, strong, reported, suggestive, none) with what the campaign may say at that grade, a dated timeline of what the LLC did before the announcement, and records requests for parish nondisclosure agreements |
| `front-group-trace` | Who funds and runs a "citizens" or "jobs" group, an ad run or a wave of identical letters: IRS filings from ProPublica's Nonprofit Explorer (status, ruling date, revenue by year and sudden jumps), domain registration dates from RDAP, long identical passages across letters and op-eds, and a verdict per group (documented, indicated, unclear) that never calls a group a front |
| `la-legislature` | Louisiana Legislature from legis.la.gov: keyword search of the current session's bills, any bill's status and history, committee votes with each member's vote, upcoming and past hearing agendas with their testimony instructions, member contacts, and districts at a point (coordinates only); rosters join to la-power-map contributions |
| `decision-maker-whip` | A private whip count before a council, board, LPSC or committee vote: each member's related votes (imported from `la-legislature` vote pages or typed from minutes), public statements, last margin and next election, and affected voters in the district, with the campaign's own read of each member and its reasons, the votes still needed and who to work on first. The read stays inside the campaign |
| `web-history` | What a company or project website said, and when — every distinct Wayback Machine version of a page or site section, text extraction, diffs between versions, and a phrase or number (jobs, emissions, owner name) tracked across years. Read-only |
| `la-coastal-use-permits` | Coastal use permits by parish/applicant from OCM status reports (`ocm_status.py`: index, download, OCR of scanned years, row search; decided and local-concern CUPs only), current OCM notices (`ocm_notices.py --json`), and St. Charles LCP legals; CUP number → site via SONRIS |

**Federal environmental & enforcement**
| Skill | What it does |
|---|---|
| `epa-echo-search` | Facility compliance/enforcement history (CAA, CWA, RCRA, SDWA) ¹. Also lists a parish's facilities with recorded noncompliance and no recorded inspection in N years, checked against LDEQ's own inspection reports |
| `cwa-watershed-context` | Receiving-water context for an NPDES/LPDES permit — HUC12/HUC8, 303(d) causes, TMDLs and wasteload allocations (ATTAINS, needs API key), watershed dischargers ranked by calculated load and exceedances, the applicant's limits and multi-year loads; also the NHD flow class (perennial, intermittent, ephemeral) of a stream or canal |
| `epa-tri-search` | Toxics Release Inventory — year-over-year releases by medium and carcinogen status ¹ |
| `chemical-hazard-profile` | CAS number, name, or TRI chemical list → GHS hazard statements and IARC cancer group (PubChem), plus EPA cancer calls and IRIS values (CompTox, optional key); TSCA CDR chemicals a site makes or imports, with CBI kept apart from zero |
| `tri-release-report` | TRI release reports and campaign charts — one facility's multi-year history (permit renewal), or every facility within a radius plus a proposed facility's permitted emissions; social (1080×1080, 1080×1350) and print PNG/PDF charts. Needs `uv` |
| `comparable-facilities` | Peer benchmark for a repermit — finds active facilities with the same SIC/NAICS codes (state, then EPA region, then national), sizes them by GHGRP CO2e plus stated capacity, and compares NEI/GHGRP emissions and the proposed permit limits; REPORT.md, CSV, and social/print charts. Needs `uv` |
| `household-exposure` | One Louisiana home's exposure to industrial air toxics — EPA RSEI modeled concentrations over each person's years at the address (screening cancer risk, hazard index by organ), plus what a proposed facility could add from an AERMOD run on the applicant's own modeling files; private and address-withheld public REPORT.md, CSV, charts and manifest. Needs `uv`; the proposed-facility tier needs `gfortran`. Large downloads (1–22 GB per year, streamed) are confirmed first. Also: CAA nonattainment/maintenance status at a point for every NAAQS, revoked standards included |
| `health-damages` | Deaths, illnesses and dollars per year from a permit's proposed PM2.5, SO2, NOx, NH3 and VOC emissions, using EPA's sector benefit-per-ton values (2024 release, Louisiana or SOUTH-region values where EPA has them, all three discount rates, EPA's January 2026 retreat from monetizing quoted beside them), plus climate damages per gas from EPA's 2023 social cost of greenhouse gases (labeled withdrawn by EO 14154). Writes rows for the campaign's IT cost-benefit ledger (`references/it-ledger.md`, shared with the fisheries and tourism skills). Stdlib, offline |
| `community-health-baseline` | Baseline health of the tracts around a facility: Louisiana Tumor Registry tract cancer incidence (Vol. 9, 2013–2022, 2010 tracts matched to 2020 tracts), CDC PLACES chronic-disease estimates against the parish and the Louisiana tract median, and EJI 2024 health-vulnerability and AirToxScreen percentiles. Cancer types are chosen from the facility's chemicals first (IARC cancer-site list); limits on causation, small numbers and unpublished tracts are stated beside the numbers. Stdlib |
| `epa-frs-crosswalk` | Resolve a facility to its FRS registry ID and every program ID it holds (TRI, NPDES, RCRAInfo, AIRS/AFS, GHGRP, LA-TEMPO) |
| `epa-webfire-reports` | NESHAP/NSPS compliance reports filed through CEDRI and published in WebFIRE — periodic/excess-emissions reports (flare root-cause analyses, LDAR, PRD releases), performance tests, NOCS; refinery fenceline benzene (40 CFR 63.658) by sampler and two-week period from EPA's Fenceline Monitoring Dashboard, with detection limits, flags and the facility's reported Δc, in the reference-data schema shared with AQS |
| `epa-ghgrp-search` | Greenhouse Gas Reporting Program — facility CO2e emissions by subpart and gas; every facility within a radius with its total |
| `epa-rcra-waste` | RCRA Biennial Report — self-reported hazardous waste generation tonnage by cycle and waste type ¹ |
| `epa-campd-search` | Clean Air Markets emissions, unit compliance, allowances (needs API key) |
| `ejscreen-report` | EJScreen indicators, via the ArcGIS layer still backing EPA's own portal; CDC/ATSDR SVI 2022 and EJI 2024 (social, environmental, health and climate modules) by tract, with optional rank intervals from ACS margins of error; archived CEJST v2.0 disadvantaged status and named thresholds; ZIP code queries with each tract's share of the zip |
| `ej-map` | EJ choropleth maps for a ZIP code, radius or site buffer — tracts shaded by EJI, SVI, CEJST or EJScreen low income, with TRI and GHGRP facilities sized by emissions and the proposed site marked; social and print PNG/PDF plus a CSV of every shaded value. Needs `uv` |
| `federal-register-search` | Notices, proposed rules, open comment deadlines; regulations.gov dockets, documents and comments (MARAD deepwater ports, USCG waterway suitability assessments) |
| `csb-nrc-hazmat` | USCG National Response Center spill and release reports from the yearly FOIA workbooks (1990 to date; by parish, company aliases, material or radius; per-report detail and summaries), CSB investigations with every recommendation and its status, and CSB Accidental Release Events under 40 CFR 1604 (2020 on) with incident-report PDFs. Marks the sheen reports that came from NOAA satellite images. `nrc-storm` compares releases around a hurricane, flood or freeze with matched storm-free windows. Confirms before multi-file NRC downloads. Needs `uv` |
| `epa-rmp-lookup` | EPA Risk Management Plans (CAA 112(r)) from the Data Liberation Project's FOIA'd copy: regulated substances and quantities by process, program levels, prevention program, emergency response, executive summary, and an all-time deduplicated accident history; facilities by name or radius; FRS crosswalk. `estimate` computes a screening worst-case distance by EPA's 2009 OCA guidance (toxic gases, toxic liquid pools, vapor cloud explosions) from the reported process quantities, and `receptors` lists schools, colleges (NCES), nursing homes and hospitals (CMS) within it or any radius, merging a user-supplied list such as LDOE's licensed child care centers. The facility's own worst-case (OCA) data is reading-room only and stated as such. Needs `uv` |
| `osha-inspections` | OSHA inspections, violations, citations |
| `doj-sec-search` | DOJ ENRD press releases + SEC EDGAR full-text (investor-disclosed liabilities) |
| `pacer-case-search` | Free CourtListener/RECAP first, paid PACER only on confirmation |
| `nrc-adams-search` | Nuclear Regulatory Commission ADAMS documents |
| `usace-408-permits` | Section 408 permissions and Corps regulatory permits (ORM-Public; a script for pending and issued permits; MVN public notices via a browser tab) ² |
| `phmsa-npms-search` | Pipelines near a facility, plus incident and enforcement history |
| `fema-flood` | openFEMA NFIP claims, policies, disaster declarations; NFHL flood zone; National Risk Index by tract and parish |

**Geospatial, environmental & forensic**
| Skill | What it does |
|---|---|
| `facility-coordinates` | Facility name → lat/lon via EPA ECHO |
| `geo-distance` | Straight-line distance between addresses, place names, or coordinates |
| `satellite-imagery` | Free imagery for a place and date, auto-selecting the best source |
| `premature-construction` | Was land cleared before its permits? A Sentinel-2 (10 m) or Landsat (30 m, back to 1982) vegetation series over named zones such as a delineated wetland or a wooded tract, compared with a control forest on the same scenes so leaf-off and storms cancel out; dates the window in which canopy loss began and places it among the Corps JD, stormwater NOI (48-hour authorization) and permit dates; renders outlined before/after crops for a Corps, OCM or LDEQ report. Shows canopy loss, not fill (WET-009, WET-010). Marsh mode (Sentinel-2) reads fill-like surfaces, new open water and water turned to land against a marsh control; all three flags are unvalidated (land failed its test case). A Sentinel-1 radar series (forest zones) adds dates through cloud; its flag is unvalidated (it missed 2 of 6 test clearings) |
| `night-lights` | Flaring and night lights from public satellite products, keyless. Annual flared-gas volume per flare site, 2012-2024, from EOG's VIIRS Nightfire releases (refinery, LNG, gas-processing and upstream), followed by distance across years, with "not in catalog" kept apart from zero. NASA Black Marble radiance (via GIBS) over a plant, a ring beyond its fenceline or a refuge, against a dark control, as monthly or yearly medians around start-up. Checks "rare flaring" and start-up claims against comparable plants, sets satellite volumes beside ERIC, GHGRP and WebFIRE (LFL-001 to LFL-005) |
| `noaa-slick-reports` | Possible oil slicks that NOAA analysts reported from satellite images of the Gulf, March 2018 on, keyless: by point and radius, lease block or dates, with image time, satellite, area, confidence, the analyst's words on the source and any NRC report cited. Repeat sightings are grouped by place. Coast and offshore only |
| `firms-active-fire` | NASA FIRMS active-fire detections with fire radiative power and overpass timestamps ² |
| `carbon-mapper-plumes` | Methane and CO2 plumes published by Carbon Mapper near a point, keyless: date, rate and uncertainty (or "rate not published"), instrument, distance and neighbouring plants, plus clear days looked with none published, by gas and instrument. "Never looked at" is kept apart from "none". Non-commercial, credit required |
| `wind-history` | Forensic wind direction/speed — did the plume reach this receptor? Optional vertical profile (KSIL radiosonde, Open-Meteo levels) for a sound-refraction screen |
| `public-air-monitors` | Public PM sensors near a receptor for an incident window (PurpleAir with EPA correction, OpenAQ, AirNow), under Louisiana CAMRA guardrails; EPA AQS reference records as published (FRM/FEM hourly PM2.5, speciated PM2.5, PAMS VOCs, HAPs) from the keyless AirData files or the keyed Data Mart, in a reference-data schema shared with refinery fenceline benzene |
| `incident-log` | Resident incident and evidence log: what was seen, smelled or heard, where and when, the observer's sharing scope, photo SHA-256 hashes with GPS-stripped share copies, and the station wind, FIRMS detections, AirNow and PurpleAir readings for the hour; routes each entry to LDEQ (SPOC phone for odor and anonymous reports, online form), NRC, the Corps, OCM, Conservation and Energy, EPA or the parish (`references/complaint-routing.md`) and writes DRAFT complaints with form-field maps; later finds LDEQ's own record in EDMS by T-number statewide and NRC reports in the parish; chain-of-custody sheet; exports filtered by audience. Never files |
| `usgs-water-data` | Nearby gauges, discharge/gage-height/water-quality, NOAA flood forecast, tidal-datum offsets (MLLW/MLW/NAVD88) from NOAA tide stations ² |
| `dot-geo-search` | USDOT ArcGIS layers — pipelines, airports, railroads |
| `road-traffic` | Road traffic near a point from FHWA's HPMS 2024 layer, keyless: yearly-average daily vehicles (AADT), single-unit and combination trucks, road class, route ID and distance for each road within 500 m (up to 5 km). Missing counts read "not counted", ramps are listed apart, and figures shared by several routes are flagged as possible estimates. For traffic past a home, school or plant gate, and for checking a permit application's truck claims |
| `dot-datahub-search` | USDOT Socrata catalog + SODA queries |

Archived infrasound and seismic spectra (`lf-acoustic-baselines`) and low-frequency bearing inference (`lf-source-locate`) moved to the companion **bayou-lab** plugin, which holds skills that compute new estimates from raw sensor and satellite data rather than retrieve published records.

**Aviation / accountability**
| Skill | What it does |
|---|---|
| `aircraft-registry-lookup` | Owner name → tail number, ICAO24 hex, type (FAA registry + foreign fallbacks) |
| `adsb-flight-search` | Historical flights for an aircraft or airport window (OpenSky, ADSB Exchange fallback) |
| `exec-travel-monitor` | Watchlist of company aircraft → arrivals at capitals, flagged EXPLAINED vs. unexplained |

**Utilities**
| Skill | What it does |
|---|---|
| `permit-analysis` | The pipeline above |
| `project` | One home for every fact and every unknown in a campaign folder. `init` scaffolds PROJECT.md (with a `tracks:` list, one per decision being fought), a project CLAUDE.md, a claim ledger, CHRONOLOGY.md, SOURCES.csv and OPEN.md, never overwriting a file. It seeds OPEN.md per track (land use, LDEQ air or water, coastal use permit, Corps, Class VI, bond financing, LPSC, federal NEPA, ITEP, corporate, pipeline) with what that kind of fight needs to find out and the skill that answers each item, so the register works as the project's roadmap. `next` ranks open items by track clock and by how many items each one unblocks. `audit` is a read-only drift check, safe on old projects. A SessionStart hook prints one status line in a project folder and nothing elsewhere |
| [`environmental-data-audit`](skills/environmental-data-audit/SKILL.md) | Assess whether existing environmental data support a claim; cited limitations, defensible wording, targeted next steps, and proportional evidence retention. Runs on request or when a material limitation could change a finding; not a mandatory lookup or pipeline stage |
| `public-comment` | Findings report or research memo + profile → a filed-ready public comment. Covers ten postures: a permit or license, a rulemaking, a public financing approval such as a TEFRA bond hearing, private finance (a diligence memo to a project's lenders, a comment to an export-credit agency such as EXIM or JBIC, a JBIC objection or a US NCP submission), a local land-use decision (rezoning, plat, variance or ordinance, in any parish), a Title V petition asking EPA to object, Section 106 consultation on a federal undertaking (APE and Corps permit area, NHLs, anticipatory demolition, ACHP), federal environmental review (a NEPA process letter to a Corps district or other federal agency: individual permit, whole-project scope, hearing, cooperating agencies, built from a `federal-nexus` screen), corporate commitments (a letter to a project's buyers, partners or investors measured against their own published commitments, from `commitment-map`), and citizen enforcement (a comment on a proposed LDEQ settlement or DOJ consent decree, or a citizen-suit notice drafted for counsel from a violation-ledger ledger). After the decision, `--matrix` builds the issue-preservation matrix (40 C.F.R. 70.12 columns plus the state appeal) and `--handoff` drafts a packet for counsel (clocks, timeline, record index, declarants by role only; `references/legal-help.md` lists clinics). Includes standing/interest, numbered requests, a candor section, and an optional styled PDF. *Renamed from `permit-comment` in 1.9.0: use `/bayou:public-comment`.* |
| `comment-uptake` | Did a comment change the permit? Compares an LDEQ draft and final permit, ties each change to the response to comments and the comment number behind it, and checks that promised changes were delivered. The script proposes; every row is checked on the page images, and a match is never proof of cause. Coastal use permits have a by-hand guide instead (`references/coastal-use-permits.md`) |
| `hearing-prep` | In-person engagements. Three modes: questions grouped by the staffer likely to field them, a 2–3 minute oral version of a filed comment, and a debrief of a meeting transcript against the written record |
| `document-ocr` | Multi-backend OCR (Surya geometry + olmOCR/Chandra/MinerU readers, optional Azure) for a folder or single scanned PDF, with per-line confidence and cross-reader agreement |
| `ocr-verify` | Resolve one OCR-contested value with evidence — every backend's opinion, a cross-package tally, a rendered crop when needed |
| `ocr-validate` | Cheap mechanical pre-pass over an OCRed permit package — flags unit/subtotal/plausibility/date issues, each pointing at a runnable `ocr-verify` command |
| `toxic-truth-teller-style` | Writing style for fenceline-community campaign material (invoke by name) |
| `ej-comment-style` | Writing style for the filed administrative comment itself — register, structure, and the argumentative moves from four successful Louisiana permit comments, with verbatim samples (invoke by name) |
| `kit-dissemination` | Draft (never auto-send) Kit.com email broadcasts — case updates, calls for community testimony |
| `message-frame` | The words an environmental-justice campaign uses with each audience, before anything is drafted: a message box, a frame per audience (value, who is responsible, concrete harm, ask, messenger), word swaps and sourced rebuttals to the applicant's lines. Carries the published research on what makes people care (health over national security, "our children and our town" over "the planet", plain words over jargon, alarm paired with one dated action, accountability, the order of race and class, local messengers, data center polling), every item a lead until read at its source. Unpublished survey findings stay in a private file outside the repo and are never cited. `frame_check.py` suggests swaps in a draft, lints the swap tables and reads out a two-version test |
| `nextdoor-campaign` | Research + profile → dated Nextdoor post series, one audience archetype per post, paced to a comment/hearing deadline; can be cross-posted to Facebook groups. `--translate es,vi` drafts translated series under `references/translation.md`, and `press-kit`'s `kit_lint.py --nextdoor` checks each post against the campaign's date, time, place and ask |
| `press-kit` | One event in every format from a `campaign-site` campaign.json `action` block and the fact base: flyer and door hanger laid out in the user's Canva account from their own templates and photos with **no generative AI assets** (or a plain PDF proof via headless Chrome: letter, 4.25 × 11 in with a knob-hole guide, half-letter), church-bulletin notice, 15/30/60-second radio spots and a community-calendar listing, one event post for a Facebook group or Nextdoor, press release and media advisory, each with a "Facts used" list. `kit_lint.py` checks that weekdays match dates, the date, time, place and ask are present, and numbers are sourced. It also flags over-budget copy, plain-language and acronym problems, threat, obstruction, trespass and drone wording, anything mistakable for an official notice, donation asks, the fact base's "Don't say" phrases, and translations whose numbers, months or address differ from the English. Drafts only; translations stay DRAFT until a fluent reader signs off |
| `hearing-turnout` | Day-one letters when a permit notice drops: a public-hearing request, a comment-period extension request and a request to be put on LDEQ's notice lists (the per-parish email lists plus a written R.S. 30:2022(A) request). Each letter cites only the rule for that permit type: R.S. 30:2018(C) ("if requested shall" for covered LDEQ applications), the LPDES, solid-waste and Part 70/PSD hearing rules in LAC 33, or 33 C.F.R. 327.4 and 325.2(d)(2) for the Corps. Where no rule makes a hearing mandatory, it asks rather than claims a right, and every extension request warns that the noticed deadline stands until the agency extends it in writing. `turnout.py languages` reads ACS C16001 for the parish and its tracts to flag languages for a translated notice and an interpreter. The turnout plan uses R.S. 30:2017(B)'s speaking preference for people within two miles. Drafts only, never sent |
| `model-resolution` | A non-binding resolution for a parish council, police jury, municipal council or school board, with whereas clauses tied to the campaign's sourced facts and resolved clauses from a menu of what a local body can do: state a position, ask the agency to deny, delay or hold a parish hearing (R.S. 30:1104(C) for CO2 storage), oppose expropriation, back a bill, form a task force. Also drafts the letter asking a member to sponsor it and the transmittal cover. Gives the Open Meetings Law route: the 24-hour agenda rule, a unanimous vote to add a late item, and comment before every vote (before each item at school boards, R.S. 42:15). Drafts no ban or moratorium: Livingston's was enjoined as preempted (M.D. La. 2022), and Allen rescinded its ordinance after a federal suit. `resolutions.py` tracks who has taken one up, from a seed of Louisiana CCS resolutions, and flags rows that rest only on press. Drafts only, never sent |
| `story-atlas` | Place-keyed index of what people have said about the land and water near a site: oral histories (NOAA Voices, LOC American Folklife Center, Southern Foodways, LDL), Louisiana Folklife essays, old newspapers and residents' testimony and comment letters from earlier LDEQ hearings in EDMS. Each passage has a located place, a short quote, citation, rights, narrator status and sharing scope; `stories.py` checks the rules and writes a campaign index, a public index (published stories named, unpublished ones only with the teller's permission, burial places by parish only), public map points with distances to the site, and a private invite list. The project's effect is stated about the place, never in a narrator's mouth |
| `canvass-lists` | Walk and mailing lists of the homes near a site: one row per door (parish address points matched to building footprints), each with its edge-to-edge distance to the site boundary and to each named part (for example the M-1 and M-2 districts of a rezoning), the applicant's own buildings left out. Walk sheets are cut into street turfs ranked by nearest door, with a result column and a do-not-contact file every later run honours. Also a "Current Resident" mailing CSV, an optional one for owners who mail elsewhere, and a count summary with no addresses for public use. Private by rule: no names on walk sheets, and it refuses to write inside a git work tree. Works from any parish registered in `parish-assessor-gis` (St. Charles, St. James and Ascension today) and, anywhere else, from an address file (CSV or GeoJSON points). `route` lists the landowners on a proposed pipeline, CO2 or transmission route, flags likely heir property, matches hand-exported Clerk index rows for recorded servitudes, and drafts a know-your-rights letter on the Louisiana expropriation statutes and *Bayou Bridge*; a line from the national 1:1,000,000 pipeline layers gives counts only |
| `unlikely-allies` | Local organizations near a site that a campaign hasn't asked yet, from the IRS exempt organizations file for the site's ZIP codes plus the campaign's own list: congregations, hunting and fishing clubs, farm groups, homeowners' associations, chambers and service clubs, veterans, volunteer fire, parents and heritage groups, each with a suggested ask and the message-frame audience, as a tracking sheet with no street addresses |
| `campaign-site` | Static campaign website (raw HTML + stdlib Python build, rsync to shared hosting) built around one action per campaign: notice-style hero, hearing date with calendar file and directions, editable sample comment with mailto/copy, a docket of every campaign's status, and an About page. Pages are layered (one spine and three reasons visible, evidence in collapsed blocks) with a `tighten` workflow and build warnings for over-long pages. Dry-run deploy, explicit confirmation to upload |
| `meeting-clips` | Two or three short captioned clips from a public meeting recording (council, P&Z, zoning board, IDB, a state agency hearing), chosen by bearing on the campaign goal, each rendered as a 9:16 YouTube Short and a 4:5 Nextdoor/Facebook video with word-focus captions (pycaps, or a libass fallback), speaker labels, evidence panels, an end card and a sidecar `.srt`. Residents' spoken names and addresses are muted and never captioned, and residents are labelled by town only. `locate_segment.py` finds a cut-out segment in the full recording by audio cross-correlation; `make_clip.py` extracts and merges Whisper words, shows the audio envelope at a cut, checks the spec, renders, makes contact sheets and loudness probes, and drafts the YouTube description with show-time links. Uploads through the YouTube Data API as private or unlisted only, after the user's yes. Colours and fonts come from `~/.claude/bayou-brand.md`; venue camera crops from a `venues.json` (St. Charles's in `scp-civics:scp-meeting-record`) |
| `ej-meme` | Research → a few sourced, plain-language memes (one "bum deal" each), template picked by rhetorical move, with pre-render lint, a review pause, and phone-width legibility QA; also re-renders old meme CSVs |
| `freshness-audit` | Maintainer check, invoked only as `/bayou:freshness-audit`. Reports which skills and shared references are due for re-verification, from each file's freshness metadata (see [Freshness](#freshness)), the expected next edition of each data source it depends on, and its oldest inline-dated claims, then walks through the re-check |

## External skills and MCP servers

Some work this plugin does not do is already done well by third-party tools. They are not
bundled and not installed by this plugin. This section says when each is worth reaching for
and gives an install command Claude Code can run.

**Rules for an agent reading this:**

1. Check whether the tool is already present before suggesting it: `claude mcp list` for MCP
   servers, the session's skill list for skills.
2. These are third-party and unaudited by this project. Ask the user before installing
   anything, and say what will be installed and from where.
3. If the user agrees and a shell is available, run `install`. Otherwise print the command for
   the user to run.
4. If `user_action` is set, stop and give the user that instruction first. It covers things an
   agent cannot or should not do alone: obtaining an API key, cloning and starting a server.
5. Install one named skill at a time (`--skill <name>`), never a whole repository. The
   journalism repository below holds about 60 skills, including one that tells the agent to
   invoke it before every response.
6. After installing, tell the user to restart Claude Code; new skills and servers load at
   startup.

| Tool | Use it when |
|---|---|
| `web-archiving` skill | Saving many cited web pages to the Wayback Machine and Archive.today before filing or publishing. `public-comment` handles the single-page case itself |
| `internet-archive` MCP | An agency page or dataset was removed and an earlier capture is needed (read-only: finds and fetches snapshots, does not save new ones). Optional: `web-history` lists, extracts and diffs archived versions without it |
| `foia-requests` skill | Drafting a *federal* FOIA request (EPA, the Corps, PHMSA), tracking it, or appealing a denial. Its template is written for a reporter: replace the outlet and "representative of the news media" language unless the requester is one, and keep the public-interest fee waiver. Louisiana requests use `la-public-records-request` |
| `pubchem` MCP | Chemical properties and identifiers beyond the hazard statements `chemical-hazard-profile` returns |
| `comptox` MCP | Exploring EPA toxicity values, exposure and bioactivity data in depth. `chemical-hazard-profile` covers the cancer call and IRIS values |
| `envirofacts-mcp` | A standing server for the EPA lookups marked ¹, in a client where this plugin's Bash-based skills cannot run |
| `nepa-mcp` | NEPA screening across federal GIS layers; overlaps the skills marked ² |

```json
[
  {
    "id": "web-archiving",
    "kind": "skill",
    "source": "https://github.com/jamditis/claude-skills-journalism",
    "license": "MIT",
    "install": "npx -y skills@latest add jamditis/claude-skills-journalism --skill web-archiving --agent claude-code -g -y",
    "user_action": null
  },
  {
    "id": "foia-requests",
    "kind": "skill",
    "source": "https://github.com/jamditis/claude-skills-journalism",
    "license": "MIT",
    "install": "npx -y skills@latest add jamditis/claude-skills-journalism --skill foia-requests --agent claude-code -g -y",
    "user_action": null
  },
  {
    "id": "internet-archive",
    "kind": "mcp",
    "source": "https://github.com/cyanheads/internet-archive-mcp-server",
    "license": "Apache-2.0",
    "install": "claude mcp add -s user internet-archive -e MCP_TRANSPORT_TYPE=stdio -- npx -y @cyanheads/internet-archive-mcp-server@latest",
    "user_action": null
  },
  {
    "id": "pubchem",
    "kind": "mcp",
    "source": "https://github.com/cyanheads/pubchem-mcp-server",
    "license": "Apache-2.0",
    "install": "claude mcp add -s user pubchem -e MCP_TRANSPORT_TYPE=stdio -- npx -y @cyanheads/pubchem-mcp-server@latest",
    "user_action": null
  },
  {
    "id": "comptox",
    "kind": "mcp",
    "source": "https://github.com/ToxMCP/comptox-mcp",
    "license": "Apache-2.0",
    "install": "claude mcp add -s user --transport http comptox http://localhost:8000/mcp",
    "user_action": "Get a free API key by emailing ccte_api@epa.gov. Then: git clone https://github.com/ToxMCP/comptox-mcp.git && cd comptox-mcp && pip install -e . && cp .env.example .env, set CTX_API_KEY in .env, and start the server with: uvicorn epacomp_tox.transport.websocket:app --host 127.0.0.1 --port 8000. The server must be running whenever the tool is used."
  },
  {
    "id": "envirofacts-mcp",
    "kind": "mcp",
    "source": "https://github.com/zachegner/envirofacts-mcp",
    "license": "MIT",
    "install": "claude mcp add -s user epa-envirofacts -- uv --directory <ABSOLUTE_PATH_TO_CLONE> run python server.py",
    "user_action": "Not published as a package. Install uv, then: git clone https://github.com/zachegner/envirofacts-mcp && cd envirofacts-mcp && uv sync. Substitute the clone's absolute path in the install command."
  },
  {
    "id": "nepa-mcp",
    "kind": "mcp",
    "source": "https://github.com/pnnl/nepa-mcp",
    "license": "BSD-3-Clause",
    "install": "pipx install nepa-mcp && nepa-mcp doctor && nepa-mcp configure claude",
    "user_action": "Needs pipx and Python 3.12 or newer. `configure claude` writes the server entries into the current directory's project configuration, so run it from the project where the tools are wanted."
  }
]
```

Commands were checked against each project's README and the `skills` and `claude mcp` command
help on 2026-10-11; none was installed or run as part of writing this section. Not listed, by
decision: a LittleSis MCP server (unmaintained since 2025, and unverified), and FracFocus and
EJScreen wrappers with one or two users each.

## Layout

```
.claude-plugin/plugin.json   plugin manifest
agents/                      permit-extractor, permit-websearch (subagents)
hooks/                       SessionStart status line, silent outside a project folder (bayou:project)
skills/<name>/SKILL.md       one skill per directory; bundled data alongside
references/                  shared guidance several skills link to
surfaces.csv, scripts/claude-ai/  where each skill can run, and the claude.ai packager
CLAUDE.md                    rules for sessions that edit this plugin (freshness upkeep)
```

Shared references:
- `community-information.md`: private community material, personal accounts and claims to speak for
  a community.
- `complaint-routing.md`: which agency takes which incident.
- `lay-comment.md`: SAFE (Say who you are, Ask, Facts, Experience), what a first-time
  commenter puts in a short comment or says at the microphone, with sentence starters and what
  changes for an LDEQ permit, a parish land-use case or a financing hearing.
- `legal-help.md`: legal clinics and environmental law organizations.
- `project-layout.md`: what a campaign's project folder holds and where each skill writes. It
  defines the project root (the folder with `PROJECT.md`), OPEN.md (the append-only register of
  unknowns), the claim ledger, CHRONOLOGY.md, SOURCES.csv and the shared ENTITIES/FINANCIERS/COMMITMENTS
  files. Read it before writing into a project.
- `organizer-legal-risk.md`: the Louisiana statutes that catch organizers near plants and construction
  sites (critical infrastructure, drones, obstruction, recording), read on the dates shown, and the
  plugin's operating rules. Read it before drafting anything that sends people somewhere.
- `outreach-channels.md`: which channels a campaign uses, in what order and at what unit cost
  (doors, email, text, Every Door Direct Mail, signs, the local paper, Meta and Nextdoor ads), what
  each platform allows for issue ads and audiences, how to recruit people from the public comment
  record one at a time, and when a petition or sign-on letter helps (platform, signer privacy,
  delivery). Read it before spending money on outreach or launching a petition.
- `translation.md`: how outreach pieces are translated, why each translation stays a draft until a
  fluent reader signs off, what stays in English, and the "Parish" pitfall.

## Conventions

- A skill's `SKILL.md` is the contract. Document the endpoint, the auth requirement,
  the argument parsing, and the failure modes — including sources you tried that are
  dead, and why you concluded they were dead rather than blocked locally.
- Before writing a new skill, check whether one already exists. Search
  [claudemarketplaces.com](https://claudemarketplaces.com) (skills, plugins, and MCP
  servers; `https://claudemarketplaces.com/search?q=<term>` is server-rendered, so `curl`
  works, but matching is fuzzy and rare terms return unrelated listings) and run
  `npx skills find <term>`.
- Keep retrieval separate from judgment. Extractor agents cite; the orchestrator rules.
- Never commit credentials, browser profiles, or bulk downloaded datasets.
- Every `SKILL.md` and shared reference declares how it goes stale. See [Freshness](#freshness).
- Every skill has a row in `surfaces.csv` saying where it can run. See [Packaging for claude.ai
  (chat and Duet)](#packaging-for-claudeai-chat-and-duet).
- A skill that writes into a user's project resolves paths against the project root and follows
  [`references/project-layout.md`](references/project-layout.md). Open questions go to the
  project's `OPEN.md` through `bayou:project add`, and facts go to its claim ledger. Never write a
  second list, and never write a script that regenerates or resets either file.

### Packaging for claude.ai (chat and Duet)

One codebase serves Claude Code and claude.ai. `surfaces.csv` records, per skill, its tier (0 text
and local files, 1 public web data, 2 needs a key, 3 browser or login, 4 only on the user's
computer), whether it ships, and the shorter description the package uses.
`scripts/claude-ai/package.py` builds an uploadable zip from a **commit**, so private files beside the
plugin can't get in. The same zip serves chat and Duet. This is in testing: no skill has been compared
between Claude Code and claude.ai yet, and the package says so.

```bash
python3 scripts/claude-ai/classify.py --update   # after adding a skill or changing what its code calls
python3 scripts/claude-ai/classify.py --lint     # every skill has a row, and the rows match the code
python3 scripts/claude-ai/package.py --out /tmp/bayou-claude-ai.zip   # the core set; --set all for everything
```

Both take `--root` to work on another plugin. Where a skill's *steps* differ on claude.ai, put only the
differences in a `claude-ai.md` beside its `SKILL.md` and set its action to `ship+overlay`.

### Freshness

Skills go stale in two ways: the way in drifts (endpoints move, portals change their HTML, keys and
rate limits change), and the data is reissued on its own cycle (a six-year master plan, an annual
inventory, a legislative session, decennial census tracts). Each `skills/*/SKILL.md` and
`references/*.md` records both as flat string keys under `metadata:` in its frontmatter:

```yaml
metadata:
  freshness-cadence: "semiannual"
  freshness-watch: "Envirofacts GHGRP table names; whether EPA still runs GHGRP"
  freshness-sources: "EPA GHGRP | annual | RY2023 | 2027-01; Census tract boundaries | 10y | 2020 tracts | 2032-01"
  freshness-review-by: "2027-03-01"
  freshness-verified: "2026-11-21"
```

| Key | Required | Meaning |
|---|---|---|
| `freshness-cadence` | yes | How often to re-check access. `quarterly` for scraped or undocumented portals and fragile APIs (EDMS, SONRIS, Legistar/CivicClerk, CivicPlus, eClerks, campaign-watch adapters). `semiannual` for documented public APIs and bulk downloads (ECHO, Envirofacts, ATTAINS, Federal Register, CourtListener). `annual` for skills whose sources rarely move: statute and rule guidance, drafting and orchestration skills that cite outside rules or platforms, and stable services such as Nominatim. **`evergreen`** for a skill whose correctness depends on no external endpoint, statute, dataset or portal: writing styles, pure computation over local files, internal procedures. Anything that fetches a URL or relies on what a law says is not evergreen, however stable the source. |
| `freshness-watch` | unless evergreen | The specific things that break or go out of date, so a re-check knows where to look. |
| `freshness-sources` | when the skill depends on an editioned source | `name \| cycle \| edition in use \| next expected`, entries separated by `;`. Cycle is `Ny`, `Nm`, or `annual`, `session`, `irregular`, `final` (and similar words). Next is `YYYY`, `YYYY-MM` or `YYYY-MM-DD` (the first day it could mean), or `-` when no new edition is expected, as for a withdrawn or archived dataset. These dates are estimates from the publisher's usual schedule. |
| `freshness-review-by` | no | A one-off date to look again that isn't an edition, such as a ruling or a rule's effective date. |
| `freshness-verified` | no | The date someone last re-checked the skill against its live sources. Never set it from an edit date or without a check. |

The skill's due date is the earliest of three:

- the basis date plus the cadence;
- `freshness-review-by`;
- each source's next expected edition.

The basis date is `freshness-verified` when it is set. Otherwise it is the last commit that changed
more than the freshness metadata, or the modification time when the file has uncommitted content
changes. The report labels which basis it used.

Inline dated claims stay the convention for individual facts ("verified 2026-10-08: `p_id` is
ignored"). The frontmatter is the skill-level rollup, and the audit reports both.

```bash
python3 -I skills/freshness-audit/freshness.py                  # what is due, most overdue first
python3 -I skills/freshness-audit/freshness.py --due-within 60
python3 -I skills/freshness-audit/freshness.py --lint            # also enforced by the test below
python3 -B -m unittest discover -s skills/freshness-audit/tests  # fails if any file lacks a valid block
```

`/bayou:freshness-audit` walks through re-checking whatever is due.
