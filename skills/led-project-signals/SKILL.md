---
name: led-project-signals
description: Louisiana Economic Development's public footprint, read for early signs of an industrial project before it is announced or permitted. Lists LED Certified Sites by parish with their availability, sale terms and the due-diligence files posted on each (wetland delineation, Phase I cultural resources survey, SHPO and LDWF letters, deed and title reports, utility letters, flood and soils maps) without downloading them; the documents LED links on its LEDC board, Board of Commerce & Industry, FastSites, Certified Sites, rules and reports pages (agendas, approved-application lists, FastSites notice-of-intent registers); LED news releases by date; and LED's cooperative agreements and contracts on the state's LaTrac contracts portal. Searches the official-journal notices published when LED (R.S. 44:22), a port (44:22.1) or a parish or municipality (44:22.2) makes a negotiation's records confidential, which give a not-yet-announced project's code name and date, and explains those rules. Use to find a site's environmental exhibits early, to see when a Certified Site goes off the market, or as the LED source for campaign-watch.
argument-hint: "sites [--parish P] | site <id> | docs | news [--since D] | contracts | negotiation notices [--since D]"
allowed-tools: Bash, Read, WebFetch, WebSearch, AskUserQuestion
metadata:
  freshness-cadence: "quarterly"
  freshness-watch: "louisianasiteselection.com property API; LED/LEDC news pages; LaTrac contract search; louisianapublicnotice.com search API (/ and /search/archived-notices); R.S. 44:22, 44:22.1, 44:22.2 (44:22.2 ends 2028-01-01)"
---

# LED project signals

LED and its partners publish more than they announce. A Certified Site carries the environmental and title work an applicant will later file as exhibits, often years before a tenant is named. Board packets and approved-application lists post before press releases. This skill reads those public pages so a campaign can see a project forming.

```bash
L="${CLAUDE_PLUGIN_ROOT}/skills/led-project-signals/led.py"
python3 "$L" sites [--parish "St. John the Baptist"] [--details]   # Certified Sites in Louisiana
python3 "$L" site 5036                                             # one site: terms, comment, file list
python3 "$L" docs                                                  # documents linked on LED board and program pages
python3 "$L" news --since 2026-10-01 [--match "Venture Global"]    # news releases by sitemap date
python3 "$L" contracts                                             # LED contracts on LaTrac
python3 "${CLAUDE_PLUGIN_ROOT}/skills/led-project-signals/negotiation_notices.py" search --since 2026-09-01
                                                                   # R.S. 44:22/22.1/22.2 confidentiality notices
```

Standard library only, Python 3.9+. Every command takes `--json`. `bayou:campaign-watch` calls these commands as its `led-sites`, `led-docs`, `led-news`, `led-contracts` and `negotiations` sources and reports what changed between runs.

## Boundary

Only unauthenticated pages and the JSON those pages call themselves. No sign-ins, no guessed credentials, no walking record IDs inside a portal that sits behind a sign-in. The site-selection portal's own management page (`/led/Property?id=`) redirects to a sign-in, so it is never used; the public detail page (`/led/Property/Detail/<id>`) links each file through `/api/Upload/FileOpen`, and that is the link this skill cites. If anything turns up that looks exposed by accident and holds personal data, report it to the user and don't harvest it.

Listings are copied through an allowlist of fields. Files are **listed, never downloaded**: a Certified Site holds about 30 exhibits of 1–6 MB each (the Freeland Site's 29 files total about 94 MB). Before fetching any, tell the user the count and total size and ask.

## Sources and what each shows

### Certified Sites (`sites`, `site`)

LED's Certified Sites program certifies that a site's due diligence is done: title, boundary survey, environmental Phase I, wetland delineation with a Corps jurisdictional determination, cultural resources review with a SHPO letter, LDWF threatened-and-endangered letter, flood zone, soils, and utility capacity letters. The listings live on the site-selection portal LED links from its Certified Sites page, louisianasiteselection.com.

- `sites` posts the portal's own search (`POST /api/Property/Search` with `{"proptype": "l", "certified": true}`) and keeps Louisiana rows. On 2026-11-17 it returned 146 sites, 130 of them in Louisiana (the rest in Arkansas and Mississippi). Parish names are as LED writes them (`St. John the Baptist`, `LaSalle`). A parish with no Certified Site returns nothing, which is normal: St. James had none on that date.
- `site <id>` reads `GET /api/Property/GetPropertyListing?Id=<id>`: availability, sale or lease terms, comment, utility providers, and each approved file's title, size and posting date.

What to look for:
- **A site marked unavailable, or gone from the list.** Usually under contract or sold. Pull its file list before it comes down, and look for the buyer in the parish conveyance records (`bayou:eclerks-land-index`) and for a new LDEQ Agency Interest nearby (`campaign-watch` source `ldeq-ai`).
- **New exhibits on a site** (a fresh wetland delineation, an updated Phase I) mean someone is refreshing the due diligence, often for a specific prospect.
- **The exhibits themselves.** The wetland delineation and jurisdictional determination feed `wetlands-404` questions in `bayou:permit-analysis`; the Phase I cultural survey and SHPO letter feed `bayou:unmarked-burial-screen` and `bayou:la-species-cultural-review`; the deed report names the owner chain. Exhibit dates matter: one Geismar listing warns its exhibits "were completed in 2014". A ten-year-old delineation or cultural survey is a point to raise.

The listing's `modified` date changes in bulk edits (most Ascension sites show 2026-10-16 or 2026-10-28), so it doesn't mean the listing changed in substance.

### LED documents (`docs`)

Links to PDFs, spreadsheets and Word files on seven LED pages: LEDC board, BCI board, FastSites, Certified Sites, reports, ITEP rules and the Site Investment and Infrastructure Improvement Fund rules. The upload month comes from the file's URL (`/uploads/2026/10/`). Worth reading when new:
- **LEDC board agendas and condensed minutes.** LEDC awards FastSites and other site grants, and its screening committee reviews them first.
- **BCI agendas and "ITE Board Approved New Apps" lists.** Read them in detail with `bayou:itep-lookup bci_board.py`.
- **FastSites notice-of-intent registers** (for example "LED-Fast-Sites-NOI-Register-Packet-11.9.2026.pdf"). They list sites whose owners intend to apply for site-readiness money, before any award.
- **The semi-annual Mega Fund and Rapid Response Fund reports**, which name the projects that got discretionary closing money.

LED's WordPress REST API returns 404, and this skill doesn't use the upload host's media listing, which would include files LED never linked.

### News (`news`)

Release URLs and last-modified dates from LED's two news sitemaps. Releases come after a deal and rarely say anything about permits, but the date fixes when LED went public, and the slug often names the parish. `--match` keeps releases whose URL contains a company or parish.

### Contracts on LaTrac (`contracts`)

The state's contracts transparency portal (checkbook.la.gov/contracts) lists LED's professional, personal, consulting and social services contracts, including cooperative agreements, with contractor, term and amount. On 2026-11-17 it held 8 rows under "LA Economic Development" and 49 under "La Dept of Economic Development", nearly all cooperative agreements with regional development organizations and foundations. No industrial company's cooperative endeavor agreement appeared, and the portal shows no documents. A CEA with a manufacturer is more often signed by a parish or port. Find those in `bayou:parish-council-agendas` (`--category financing-incentive`) and `bayou:la-bond-dockets`, or ask for the agreement with `bayou:la-public-records-request`.

## Confidential negotiations: R.S. 44:22, 44:22.1, 44:22.2

Three sections let a public body keep an active economic-development negotiation's records confidential, and each makes it publish a notice when it does. Texts read at legis.la.gov, verified 2026-12-06:

| Section | Body and who determines | Notice | Notes |
|---|---|---|---|
| R.S. 44:22 | LED; the secretary | Official journal of the state, within 10 days | Read 2026-11-17 |
| R.S. 44:22.1 | A port commission or port, harbor and terminal district; its chief executive | Its own official journal, within 10 days | Only for projects that relate to or facilitate the transport of goods in commerce (Acts 2018, No. 175) |
| R.S. 44:22.2 | A parish or municipality; the parish president or mayor | Its website and official journal, within 5 days | Only for projects committing to 15 manufacturing or distribution jobs (25 for digital media, headquarters, R&D or call centers) or $5 million in capital improvements; the chief executive can't sign an agreement without a governing-authority vote. **The section ends on January 1, 2028** (Acts 2024, No. 618) |

The same conditions apply under all three:
- **The company must ask in writing**, give its reasons, and say the deal depends on confidentiality. **The official must determine in writing**, with reasons, that disclosure would hurt the negotiation.
- **Each determination gets a notice** with general information about the negotiation and the date of the determination. These notices are the earliest public trace of a confidential project, usually under a code name.
- **Confidentiality lasts 12 months**, renewable once on a new determination and notice, and **never more than 24 months** from the first determination.
- **It ends early when the negotiation is concluded.** That includes when a proposal goes to a public body for consideration at a public meeting, so an inducement resolution, a BCI agenda item or a parish council vote ends it.
- **It never covers an application for a license or permit, or records of negotiations about hazardous waste or a waste site** (subsection D).
- Records of the body's own expenses on the negotiation stay public, though the company's identity may be redacted until the deal concludes.

Confirm the text with `bayou:la-rs-search` before quoting it.

### Searching the notices (`negotiation_notices.py`)

```bash
N="${CLAUDE_PLUGIN_ROOT}/skills/led-project-signals/negotiation_notices.py"
python3 "$N" search [--since YYYY-MM-DD] [--until YYYY-MM-DD] [--match "<code name, company, parish or port>" ...] [--json]
```

It reads louisianapublicnotice.com, the Louisiana Press Association's statewide database of newspaper legal notices, through the site's own JSON search: the last 30 days, and an archive back to 2023-12-07. The default window is 90 days. The site's search matches whole words with no stemming, so the script runs `confidential`, `negotiation` and `negotiations` and classifies every result itself. On 2026-12-06 those three found all 129 archived notices that cite 44:22.x alongside a negotiation; no one of them found all.

- **Determinations** are short notices saying an official determined that a negotiation's records are confidential. Copies across papers and days are merged into one record: statute, body, determination date, code name or counterparty, renewal or not, the papers, the first and last day it ran, and the latest date the confidentiality can last (12 months from the determination). A determination that first appears on the site more than 10 days (5 under 44:22.2) after it was made is marked with the gap in days. That is when it reached this database, not proof that the official-journal notice was late.
- **Mentions** are minutes, agendas, resolutions and other notices that cite these sections: an executive session on "Project Jerry", a police jury approving "confidential negotiations ... with" a named company, a port lease resolution under a code name. Only about 300 characters around the citation are kept, because minutes name private commenters.

What the archive held on 2026-12-06 (2023-12-07 to 2026-12-06): 26 determinations and 6 mentions. LED: 15 determinations, the first dated 2025-03-27 (Project Shogun) and ten from September 2026 on. Ports: Port of South Louisiana (six, five of them first seen 12 to 47 days after the determination), Port of New Orleans (four, two of them naming the counterparty), Caddo-Bossier (one). No notice before March 2025 cites R.S. 44:22 for LED, although the archive reaches back to December 2023; the reason isn't known.

Limits: only papers on the site are covered, and LED's notices run in the Advocate's editions. Image-only notices have no text and can't be matched. Around the 30-day line a day or two may be in neither the current nor the archive search; the script reports that day as a gap. The database also holds notices about private people (sex-offender registrations, divorce and succession warnings); the script drops everything that doesn't cite these sections before anything is printed, and caches nothing. `campaign-watch` reads this script as its `negotiations` source.

## What this skill can't see

- **What a confidential negotiation is about, or who the company is.** The notices give a code name and a date; the file stays closed until the deal concludes or the 12 or 24 months run out. Then draft a records request.
- **Sites marketed outside LED's portal.** Port, utility and private industrial-park listings, such as Entergy's site program, GNO Inc., BRAC and SWLA Alliance, are not covered.
- **The FastLane incentive filings themselves.** Those are in `bayou:itep-lookup`, which `campaign-watch` reads as its `itep` source.
- **Pages LED posted and later pulled.** Use `bayou:web-history` on the page URL.
- **What a parish government itself applied for, built or promised for a site** (its FastSites and EDA applications, cooperative endeavor agreements, roads and utilities toward a site, its economic development board). For St. Charles Parish this is `scp-civics:scp-economic-development` in the companion plugin; elsewhere, the parish's own agendas through `bayou:parish-council-agendas` and records requests.

## Records requests

For a negotiation's file, a site's full certification packet, or an LEDC grant agreement, draft a request with `bayou:la-public-records-request` addressed to LED, citing R.S. 44:22's time limits and subsection D where they apply. For a port or parish negotiation, address the port or parish and cite 44:22.1 or 44:22.2. LED's own page is opportunitylouisiana.gov/public-information/public-records-request.

$ARGUMENTS
