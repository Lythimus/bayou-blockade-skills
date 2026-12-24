---
name: la-power-map
description: "Use to map who lobbies and gives money for a Louisiana permit applicant (Ethics lobbyists and contributions), its ownership (OpenCorporates, GLEIF, SEC Exhibit 21), and the deciding officials' financial-disclosure conflicts."
allowed-tools: Bash, Read, WebSearch, AskUserQuestion
metadata:
  freshness-cadence: "quarterly"
  freshness-watch: "Ethics Administration lobbyist and campaign-finance search; e-filed report PDFs; PFD search; legis.la.gov session pages; OpenCorporates; GLEIF API"
  freshness-sources: "Board of Ethics personal financial disclosures | annual | CY2025 filings | 2027-05-15"
---

# Louisiana Power Map

Answers three questions about a company seeking a permit, a tax exemption, or a rule change in Louisiana:

1. **Who lobbies for it?** Louisiana Ethics Administration lobbyist registrations (scripted).
2. **Who has it given money to?** Louisiana Ethics Administration e-filed campaign contributions (scripted).
3. **Who owns and runs it?** OpenCorporates' mirror of the Louisiana business registry first (scripted), then parents and subsidiaries from GLEIF and SEC Exhibit 21 (scripted), then the Secretary of State filings themselves (manual: the search is reCAPTCHA-gated). The chain goes into the case folder's `ENTITIES.md`.
4. **Does a deciding official have a disclosed interest in it?** Louisiana Board of Ethics personal financial disclosures (PFDs) for the council or board that will vote, checked against the entities from Step 3 (scripted retrieval, then reading).

For the legislature (bills, committee votes, hearing agendas, testimony rules, a legislator's district), use `bayou:la-legislature`. Its committee rosters feed the Step 2 `officials --roster` check. For St. Charles parish bodies and procedure, use the `scp-civics` skills.

For the tax exemption itself (the ITEP, Quality Jobs or Enterprise Zone contract, the board vote, local recommendations), use `bayou:itep-lookup`.

This skill retrieves records. It does not conclude that a contribution bought a vote or that a lobbyist caused a decision. Report what was filed, by whom, and when, and let the user draw the line between a contribution and an official act.

## Parsing arguments

- **Company name** (required). Ask for the exact legal name on the permit application and any known parent, subsidiary, or former name. Run each as its own search: the applicant on an LDEQ permit is often an LLC whose name differs from the parent that hires the lobbyists (the registered client for Denka's LaPlace plant is "Denka Performance Elastomer (DPE)"). If the user has no former names to offer, run the Step 3 first pass before Steps 1 and 2: its `Previous Names` and `Branch` fields supply them (Luling Exchange LLC is now IMTT Luling LLC), and each one is another search term for lobbyists and contributions. The land itself is often held by a further entity. `bayou:parish-assessor-gis` (`at` on the site, or `owner` near it) gives the owner of record of the site parcels; search that name too. A tax agent printed "C/O" is not the owner.
- **Date range** (optional) for contributions, as `MM/DD/YYYY`.
- **Officials of interest** (optional): legislators, parish council members, or statewide officials whose filings should be picked out of the contribution results. For St. Charles, Step 2 can check against a roster if the separate `scp-civics` plugin is installed. Without it, take names from the user.

## Step 1: Registered lobbyists

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/la-power-map/ethics_search.py" lobbyists "Denka"
python3 "${CLAUDE_PLUGIN_ROOT}/skills/la-power-map/ethics_search.py" lobbyists "Denka" --past
```

Returns CSV: `company, paid, branch, lobbyist, dates_represented`. The match is a substring of the company name as the lobbyist typed it on the registration. `--past` adds representations that have ended. `branch` says where the lobbyist is registered to work: Legislative, Executive (state agencies, which includes LDEQ and the Department of Conservation and Energy), or Local.

**Always run with `--past` before saying a company has no lobbyists.** Without it, only current registrations come back. A local developer that lobbied for one session and then let the registration end shows nothing. One had four lobbyists over about nine months, all invisible without `--past`.

Then list every client of each lobbyist found:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/la-power-map/ethics_search.py" lobbyists --lobbyist Walts --past
```

`--lobbyist` takes a last name and filters the same company-representation search by lobbyist. Given alone, it returns the lobbyist's whole client list. The `LobbyistDetail.aspx` page is rendered by script and comes back empty to curl. The results grid's Next button posts back into a reset search, so when a list runs past 100 rows the script runs one search per first letter of the company name and merges them. That is about 28 requests, roughly a minute, and the portal sometimes times out partway; rerun if it does.
- The match is on last name, so drop rows for other lobbyists who share it (a Picard search also returns Jeffery J. Picard).
- Filter the CSV for the applicant's industry, the utility, the likely end user, and economic-development bodies.

A lobbyist shared with the utility, a likely end user, a trade association or another applicant in the same parish is often the more useful finding. One developer's lobbying firm also represented the local utility, and had represented a likely end user until two months before the developer hired it. Large firms carry a hundred or more clients, so report the count with any overlap. Shared representation is not evidence of coordination.

What the registration does not show: how much the company pays the lobbyist, or which bill or permit was discussed. Lobbyist expenditure reports (`SearchByFinancialDisclosure.aspx`) list spending *on officials* such as meals and events, not fees received.

## Step 2: Campaign contributions

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/la-power-map/ethics_search.py" contributions "Entergy" --from 01/01/2026 > contributions.csv
```

Returns the portal's own CSV export: filer (the candidate or committee that *received* the money), report number, contributor name and address, contribution type, date, and amount. The total number of matching records and the number inside the date range are printed to stderr.

Read the results before reporting them:

- **The match is a substring, and it is loose.** A search for "Denka" returns MLADENKA and GUDENKAUF and no Denka contributions at all. A search for "Entergy" returns "ATMOS ENTERGY CORPORATION" (a filer's misspelling of Atmos Energy) and an unrelated "TCHEFUNCTE ENTERGY LLC". Filter the CSV to rows whose `ContributorName` is the company, its PAC, or a named officer, and say how many rows were dropped.
- **Most corporate money moves through a PAC.** Search the PAC by its own name ("ENPAC" for Entergy). The Ethics Administration's PAC list is at `https://ethics.la.gov/CampaignFinanceSearch/PACLists.aspx`. Contributor names are typed by each recipient's treasurer, so one PAC appears under several spellings; group them by address.
- **Executives give in their own names.** Search officers found in Step 3 individually, and match on address or employer before attributing a gift to the company. A common surname alone is not a match.
- **Zero rows is not zero giving.** Only electronically filed reports are searchable. Older and some local filings exist only as scanned PDFs (`SearchScanned.aspx`).
- `ContributionType` values other than `CONTRIB` (for example `OTHER`, a utility refund to a campaign) are not political gifts. Drop them or label them.

**Optional: check recipients against St. Charles officials.** This needs the `scp-civics` plugin's roster. Nothing else in this skill does.

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/la-power-map/ethics_search.py" officials --contributions contributions.csv --section "Parish Council|Planning"
```

It prints the roster's date, then CSV rows: `match, official, section, filer, report, contributor, date, amount`. Without `--contributions` it lists the roster. Exit 3 means no roster was found: say the check wasn't run, and go on with names from the user. Treat a match as a lead:

- `last name only` may be a relative, a nickname (Mike for Michael) or a stranger. Confirm it and `first and last` from the filer's own report, since the same name can belong to someone else.
- The roster lists current officials of one parish, as of its date. No match says nothing about former officials, other parishes or legislators.
- Many listed board members are appointees and may never file. A gift to an official isn't evidence of any official act.

To see every contribution a specific official received, use the browser form at `https://www.ethics.la.gov/CampaignFinanceSearch/SearchEfilingContributors.aspx` and pick the filer.

### Timing: was the giving unusual around an event?

Use this when someone notices that gifts landed near a release, inspection, permit action or vote and asks whether that is coincidence. `timing.py` works from Step 2 exports:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/la-power-map/timing.py" \
  --contributions contributions.csv \
  --giver '^(THE )?DOW( CHEM.*|, ?INC\.?.*| INC.*| INTER.*| ?PAC| COMPANY| USA| CORP.*)?$' \
  --window "report to +2=11/19/2024:11/21/2024" \
  --window "inspection to report+2=9/23/2024:11/21/2024" \
  --incidents case/data/edms_index.json \
  --receipts case/data/recipient-reports
```

- **`--giver`** is a regex on the contributor name. Read both lists the script prints first: the names counted, and the names left out that share their first word. A company also gives through finance subsidiaries and PACs whose names do not resemble its brand name's usual spelling, and one missed entity can reverse a "first gift" or "last gift since" statement. Rerun until both lists are right, and take those statements only from the final run.
- **`--window LABEL=START:END`** (repeatable). Take the dates from the record (inspection report, incident report, agenda), not from the post that raised the question. Pick the windows before looking at totals where you can, and say so either way.
- **Output per window:** the gifts; the share of all same-length windows in `--baseline` (default: the last ten full years) holding at least as much; the same calendar dates in each year; and legislative sessions overlapping it or the same dates a year either side.
- **`--incidents`** takes an EDMS index JSON or a file of dates and applies each window's length to every incident, so the one that was noticed is not the only one tested. It says nothing when the windows cover most days (a 60-day window after each of a plant's incidents covers nearly all of them). EDMS document dates are not report dates.
- **`--receipts DIR`** saves each recipient's report and counts their other Schedule A-1 receipts within three days. Many receipts on one day points to a fundraiser or a batch-entry date, so the date may not be when the gift was sent. A supplemental or monthly report may show only part of the week. Open the PDF before naming another donor.

**Comparators.** Run the same windows on other givers' exports (the same industry, the same parish) with their own `--giver`. If they rose too, the explanation is the calendar.

**Reporting it.** Lead with the other explanations the run found (session, fundraiser, yearly cycle), then the shares. A share is not a p-value, a gift's received date is what the recipient reported, and no result shows intent. A corporation makes too few gifts a year for this to show more than "unusual against its own history". Scanned filings are not in the exports.

## Step 3: Ownership and officers

### First pass: OpenCorporates mirror (scripted)

OpenCorporates republishes the Louisiana Secretary of State registry and serves it without a CAPTCHA or a login. Search by name, then read the detail page of each entity that is the applicant:

```bash
curl -sS -L --get --data-urlencode "q=Luling Exchange" https://opencorporates.com/companies/us_la \
  | grep -oE "Found [0-9,]+ companies|/companies/us_la/[^\"]+\" title=\"[^\"]*\""

curl -sS -L https://opencorporates.com/companies/us_la/45557942Q | python3 -c '
import html, re, sys
page = sys.stdin.read()
text = lambda s: " ".join(html.unescape(re.sub(r"<[^>]+>", " ", s)).split())
for dt, dd in re.findall(r"<dt[^>]*>(.*?)</dt>\s*<dd[^>]*>(.*?)</dd>", page, re.S):
    print(text(dt) + ": " + text(dd))'
```

The search prints the hit count and one line per entity with its company number and name. `Found 0 companies` and nothing else means no match. The search matches former names as well as current ones, which is how "Luling Exchange" finds IMTT LULING LLC, and it is loose: "Entergy" returns 82 entities, among them ADT Security Services. Only the first 30 are shown, so when the count is higher, search a longer piece of the legal name instead of paging.

What the detail page gives without a login:

- **Company Number**: the number to search by in the manual step below. Check that it is the charter number shown on the Secretary of State page before citing it as one.
- **Status** and **Company Type**. "(Non-Louisiana)" in the type marks a foreign entity.
- **Branch**: for a foreign entity, the home-state entity it is registered as a branch of, for example `Branch of LULING EXCHANGE LLC (Delaware (US))`. This names the entity and the state to look in for owners.
- **Registered Address**, **Agent Name**, and **Agent Address**.
- **Previous Names**. Feed each one back into Steps 1 and 2.
- **Directors / Officers**: the count only.

What it withholds (`Please log in to see this data`): officer and manager names, the incorporation date, and the date the record was last refreshed from the state. Because the refresh date is hidden, there is no way to tell how stale the mirror is. Treat status and agent as leads, and confirm them against the Secretary of State before they go into a comment letter.

Keep to one search page and one detail page per entity. The site's `robots.txt` disallows paged results (`?page=`) and the `/officers` and `/search` paths.

### Second pass: parents and subsidiaries (scripted)

Two free sources name corporate parents without a login. Run both on the applicant, on the home-state entity from the first pass's `Branch` field, and on the parcel owner:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/la-power-map/entity_search.py" gleif "IMTT"
python3 "${CLAUDE_PLUGIN_ROOT}/skills/la-power-map/entity_search.py" gleif-children 7QEON6Y1RL5XR3R1W237 --region US-LA
python3 "${CLAUDE_PLUGIN_ROOT}/skills/la-power-map/entity_search.py" ex21 "IMTT" --from 2015
```

- **`gleif <name>`** searches the Global LEI Index and returns `lei, legal_name, status, legal_jurisdiction, hq_region, direct_parent, ultimate_parent, exception_reason`. A parent is printed as `NAME (LEI)`. When an entity declined to name a parent, `exception_reason` says why, and the reason is itself a finding: `NATURAL_PERSONS` (owned by individuals), `NON_CONSOLIDATING` (the owner does not consolidate it in its accounts, typical of private-equity and joint-venture ownership), `NON_PUBLIC` (the owner exists but the entity will not disclose it), `NO_KNOWN_PERSON`. Example: IMTT-GEISMAR reports direct parent ITT HOLDINGS LLC and withholds its ultimate parent as `NON_PUBLIC`.
- **`gleif-children <LEI> [--region US-LA]`** lists the entities that report a given parent. Use it from the other end: start at a known foreign or national parent (Hyundai Steel, POSCO, Lotte, Air Products) and look for its Louisiana operating entities. `--region` matches either the legal or the headquarters address.
- **`ex21 <name> [--from YYYY] [--to YYYY]`** searches SEC EDGAR full text and keeps only hits inside Exhibit 21, the subsidiary list a public company attaches to its 10-K. Each row is a parent that listed the name: filer, CIK, form, filing date, and the exhibit URL. Open the exhibit to read the exact subsidiary name and its state of organization. The run of years shows when the parent held it: Macquarie Infrastructure's Exhibit 21 lists IMTT-Geismar, IMTT-Gretna and the other IMTT entities in each 10-K through the one filed in February 2020; the run ends with the sale of IMTT to Riverstone in December 2020.

Limits, stated in any write-up that relies on these:

- **GLEIF covers only entities that obtained an LEI**, which is required mainly for financial-market activity. IMTT-Geismar has one; the Luling entity was not found. Zero hits proves nothing about ownership.
- **Exhibit 21 exists only for SEC-registered parents.** A private-equity owner (Riverstone), a family-held company, or a foreign parent that files no 20-F appears in neither source. Fall back to the parent's or the buyer's press releases with WebSearch, and cite them as press, not as a registry.
- **Exhibit 21 may omit insignificant subsidiaries** (SEC rules allow it), so a missing name in one year is not proof of a sale.
- **GLEIF fulltext also matches other names and addresses.** A search for one Louisiana LLC returned an unrelated Oklahoma company; the script flags any hit whose legal name does not contain the search term. Discard those unless the record ties back to the applicant.
- **The EDGAR match is on the quoted phrase.** A short name like "IMTT" also matches unrelated filers; read the filer column before attributing.

### Secretary of State (manual)

The Secretary of State's business search at `https://coraweb.sos.la.gov/commercialsearch/commercialsearch.aspx` sits behind Google reCAPTCHA. Do not try to script it. It is the only source here for officer and manager names, and the record that confirms what the first pass returned. Give the user this path and ask them to paste back or screenshot the detail page:

1. Open the URL, search by entity name or by the company number from the first pass, and solve the CAPTCHA.
2. Open the entity's detail page and record: charter number, entity type, status (Active / Not in good standing), domicile or home state, registered agent, and every officer or manager with an address.
3. For a foreign (out-of-state) LLC the Louisiana filing names only managers and an agent. The owners are on file, if anywhere, in the home state (often Delaware, which does not publish them). The first pass's `Branch` field names that home-state entity.

**With the claude-in-chrome browser tools**, the search can be run directly. The reCAPTCHA is the invisible kind: it showed no challenge across about 15 searches on 2026-11-01. If a challenge appears, hand it to the user; do not solve it. What works:

- Set fields with `find` + `form_input`, then click Search. Wait 2–3 seconds after loading the form before acting. A click sent too early posts an empty form ("You must enter a Name to search for").
- A search with one match goes straight to `CommercialSearchDetails.aspx?CharterID=...`; read it with `get_page_text`. With several matches, click that row's Details button. Browser Back from a detail page fails because of the postback, so reload the search form for each lookup. Cite the CharterID URL, but it may not reopen outside the session.
- **Officer Name or Agent Name** (third radio button; First and Last name fields) is the most useful search. It lists every entity on which a person is an officer, manager, member or agent, with active entities in bold. Use it on the applicant's managers to find sibling LLCs and new project companies. Then run it on the managers of any **other company on the same permit, NOI or traffic study**: a co-developer whose filing gives a different address is a separate owner, not an affiliate.
- The **Amendments on File** list gives each amendment's type and date (for example "Appointing, Change, or Resign of Officer 9/9/2026") but not its content. That needs the filing image (Buy Certificates / Print Detailed Record), which may cost a fee. Report the date only, and do not guess who changed.
- Officer pages name people at their filed addresses. List them in `ENTITIES.md` only as filed, per the `manager/officer` rule below.

**Land records** (options, leases, servitudes, mortgages naming a counterparty) are recorded with the parish Clerk of Court. Use `bayou:eclerks-land-index`: it calls the eClerks LA statewide index's JSON endpoint from the user's signed-in browser tab, filtered by parish and document type. Search the applicant, every co-developer, and every party that turns up (option holders, intervenors). An intervenor on an amendment or an assignee of an option is often the hidden counterparty. Rights of way to the utility, servitudes to pipeline companies, and option terminations on the lots being rezoned are the rows to flag. The index is not the act: report index rows as index rows.

Other routes to the parent, all scriptable or already in this plugin:

- `/bayou:epa-tri-search`: each TRI facility record carries `parent_co_name`.
- `ex21` above covers the Exhibit 21 lookup. For a parent's enforcement history and disclosed liabilities, or what it tells investors about a project, use `/bayou:doj-sec-search`.

## Step 4: Official conflict screen

Pull the latest personal financial disclosure of each official who will vote, and check what they disclosed against the case's entities. The output is a list of leads with report numbers, never a statement that anyone has a conflict.

### Retrieve

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/la-power-map/ethics_search.py" pfd --office "St. Charles" --match council --last Skiba --reports --latest --download <case>/conflict-screen/pfd/
```

- `--office` is sent to the Ethics site, which matches it as a substring of the office text **each filer typed**. One council seat appears as "St. Charles Parish Council / District 6", "Councilman / District 2 / St. Charles" and "Council Member, at Large". `--office "St. Charles Parish Council"` missed six of nine sitting members in testing. Search the server by the jurisdiction and narrow locally with `--match`, whose words must each start a word of the report's office ("council" matches Councilman; "Parish" and "Member" are ignored).
- Run one `--last` per official. Without it the jurisdiction search returns every filer in the parish (school board, sheriff, justices of the peace), and the results page holds 100 filers; the script warns past that.
- Search by the name on the filing. Married names are often in parentheses ("LaSandra Darensbourg Gordon (Wilson)"): search the part that matches the roster.
- A filer whose reports all fail `--match` gets a stderr line listing the offices on file. Rerun with `--all-offices` to see them. The Details page is keyed by name alone, so a namesake's reports can sit on the same page; check the office before using a report.
- `--latest` keeps the latest annual report. An election-year candidate report ("10/14/2023 Election") is a different form; use it only when no annual one exists.
- Without `--download`, `--reports` prints the report list (`report_id`, tier, filed date, URL) without fetching PDFs. Each PDF is 1–6 MB.

**Text.** E-filed reports (generator "Aspose"; seen on 2025 forms) carry a text layer: `pdftotext -layout`. Paper filings are page scans; the script names each saved PDF with no fonts as needing OCR. Typed scans go through `bayou:document-ocr`. **Handwritten forms defeat OCR** (tesseract returned noise on one): render the pages (`pdftoppm -r 150 -png`) and read the employment (A), immovable property (E), income (F–I), transactions (K) and liabilities (L) schedules from the images.

To isolate what each filer typed from the form's boilerplate, compare the e-filed texts against each other: a line present in most reports is template; the rest is the filer's answer.

### What a disclosure can and cannot show

Statutes read with `bayou:la-rs-search`:

- **Tier 2** (R.S. 42:1124.2(A); among others, legislators and any officeholder representing a voting district of 5,000 or more people, which covers most parish council seats): employment of filer and spouse; businesses in which either holds over 10%; immovable property by **state and parish only**, with a description and value band ((C)(6)); income from the state or a political subdivision ((C)(5)); purchases, sales and options over $5,000 ((C)(8)); creditors over $10,000, **excluding licensed lenders** ((C)(9)).
- **Tier 2.1** (R.S. 42:1124.2.1; appointed members of many boards and commissions): no immovable-property, transactions or liabilities schedule. A planning commission or industrial development board member may file Tier 2.1 or nothing.
- **Tier 3** (R.S. 42:1124.3): less again.

So a PFD **cannot place an official's land near a site**: it says "office building on 1 acre in a business park, St. Charles", not which park. Never fill that gap by running officials' names against parcel owners in `bayou:parish-assessor-gis` or the land index. Matching works from what the filer disclosed:

1. Every business, employer, income source, transaction counterparty and creditor named in the report, against every entity, officer and counterparty in `ENTITIES.md` (applicant, landowners, option holders, assignees, notaries' law offices, pipeline and utility servitude holders, the likely end user). Case-insensitive, accents folded. Run it both ways: grep the reports for the case's names, then grep the case folder (act notes, agendas, legal notices) for the businesses the filers disclosed. A name hit is checked in context: "Riverlands" in one case was a surveyor on the plats, not the insurance agency a member's spouse worked for.
2. A surname alone is not a match. The applicant's managers share surnames with officials and board members in a small parish; a relationship comes from a record (an act, an officer filing, the PFD itself), never from the name.
3. Parish-level land, an unnamed business park, a construction-company employer: list as context, with what record would settle it, and do not pursue it unless the user asks.
4. Check which Filer/Spouse/Both box is marked on the PDF page before attributing an item. The e-filed text keeps a bare "X" without its position.
5. Note the coverage year. A report filed in spring covers the prior calendar year; an interest acquired after the application was filed may not appear until the following May.
6. A tier mismatch (indexed Tier 2, filed on Form 417 Tier 2.1): read the form's cover first. "Name of Board/Commission" may be another seat the official holds (a regional planning commission appointment), which takes Tier 2.1, and the index files it under the main office. Then the question is whether the main office's Tier 2 for that year exists; ask the Board of Ethics. Either way it is a question, not a violation.
7. For each employer and business disclosed, look for parish contracts with it and its subsidiaries (Exhibit 21 of the parent's 10-K), and for each one read how the member voted: yes, no, or abstained with the reason on the record (R.S. 42:1120). The parish records are the parish plugin's job: for St. Charles use `scp-civics:scp-decisions` (council matters, ordinance roll calls, minutes); elsewhere `bayou:parish-council-agendas`. A vote on an employer's contract is a lead only if the employment existed at the time of the vote; check the report covering that year.

### Recusal rules

- R.S. 42:1112: a public servant may not participate in a transaction in which they, listed family members, or entities they hold an interest in have a substantial economic interest (definitions in R.S. 42:1102).
- **Elected officials** (R.S. 42:1120): recuse from the vote, but may take part in discussion and debate after making the disclosure part of the agency's record before participating.
- **Appointed board and commission members** (R.S. 42:1120.4): recuse from the vote and may **not** take part in discussion or debate.

### Writing it up

Follow `references/organizer-legal-risk.md` rule 5. Accusing someone of a crime is defamatory per se (*Kennedy v. Sheriff of East Baton Rouge*, 935 So. 2d 669, 675 (La. 2006)), and some Code of Ethics violations carry criminal penalties, so:

- A match is a "disclosed interest that may bear on the vote", stated with the report number, page, schedule and the filer's own words. Do not write "conflict", "violation" or "must recuse" about a named person.
- Leave out home addresses, spouses' details not tied to the match, and family members' names. They are on the report; they do not belong in the write-up.
- The request to the body is procedural: ask the clerk whether any member intends to disclose an interest under R.S. 42:1120 or recuse, or ask the Board of Ethics for an advisory opinion. Draft it for the user to send.
- Save the screen to `<case>/conflict-screen/leads.md`: the names compared, the reports read (id, year covered, tier, filed date), the result, context items, and the limits above. If the project keeps an `OPEN.md`, add each match there as a `lead` item that points to the screen (`bayou:project add --kind lead`); do not copy the details into it.

## Dead ends

- **`ResultsByCompRep.aspx?SearchParams=RepName.{Name},` as a direct link.** The lobbyist form redirects to this URL, which looks bookmarkable. Requested without the session that made the search, it returns every registration on file (600+ pages) instead of the filtered set, with no error. `ethics_search.py` posts the form and exits with a message if it sees the unfiltered list.
- **Date boxes on the contribution form.** They are Telerik widgets whose state is assembled in the browser; posting the date text alone is ignored. The script applies the date range to the exported CSV instead.
- **Campaign-finance search page size.** The search page embeds every filer name and weighs about 2.5 MB with a 1.4 MB ViewState that must be posted back. A search takes 20 to 60 seconds. This is slow, not blocked.
- **OpenCorporates API without a token.** `https://api.opencorporates.com/v0.4/companies/search` returns 401 `Invalid Api Token` for an anonymous request (confirmed 2026-10-12). The website pages in Step 3 need no token.
- **Officer names from OpenCorporates.** The detail page shows how many officers are on file and puts the names behind a login. The Secretary of State page is the route to them.
- **`doj-sec-search` for subsidiary lookup.** It is the enforcement and disclosure skill and does not filter hits to Exhibit 21. Use `entity_search.py ex21` for subsidiary lookup.
- **EDGAR `forms=10-K,10-K/A`.** Including `10-K/A` in the form list collapses the result set (184 hits for "IMTT" become 6, confirmed 2026-10-22). The script leaves amendments out.
- **`PFDisclosure/Details.aspx?person=` as a direct link.** Fetched outside the session that ran the search it returns the page with no report rows. The filer link is a postback to `SearchResultsByOffice.aspx`; posting it to `SearchByOffice.aspx` instead redirects to the error page. The script posts it correctly.
- **Federal giving is not here.** Contributions to congressional candidates are filed with the FEC (`https://www.fec.gov/data/`), and federal lobbying with the Senate (`https://lda.senate.gov/`). Neither is wrapped by this skill.

## Presenting the results

1. **Lobbyists**: Company as registered | Lobbyist | Branch | Dates. Note which searches included past representations.
2. **Contributions**: Recipient | Contributor as written | Date | Amount | Report number, with a total per recipient. State the search terms, the date range, and how many returned rows were excluded as non-matches. For a timing run, add the `--giver` regex, the windows and when they were chosen, the baseline years, and the other explanations found.
3. **Ownership**: the OpenCorporates fields, labeled as a mirror of the state registry, and separately what the user retrieved from the Secretary of State, or a statement that the state record was not retrieved. Say which fields were confirmed against the state record and which rest on the mirror alone.
4. **Conflict screen** (Step 4): Official | Report id | Year covered | Tier | Result, then context items with page and schedule. Name the entities compared.
5. Retrieval date for each source.
6. **`ENTITIES.md`** in the case folder (for example `<case>/ENTITIES.md`), described below. The case folder is the project root, the folder that holds `PROJECT.md` ([project layout](../../references/project-layout.md)).

### ENTITIES.md: the case's ownership map

One file per case folder, one row per relationship, every row sourced. Create it if it does not exist. When it exists, read it first and append new rows; never rewrite or delete rows the user wrote, and if a new record contradicts an existing row, add the new row and tell the user about the conflict.

```markdown
# Entities: <case name>

| From | Relation | To | Source | Confirmed? | Retrieved |
|---|---|---|---|---|---|
| IMTT-GEISMAR | subsidiary-of | ITT HOLDINGS LLC | GLEIF LEI 549300O1SKAQ3V811J37 | registry | 2026-10-22 |
| IMTT-GEISMAR | ultimate-parent | (withheld: NON_PUBLIC) | GLEIF reporting exception | registry | 2026-10-22 |
| IMTT LULING LLC | former-name | LULING EXCHANGE LLC | OpenCorporates 45557942Q | mirror only | 2026-10-12 |
| IMTT LULING LLC | registered-agent | C T CORPORATION SYSTEM | OpenCorporates 45557942Q | mirror only | 2026-10-12 |
| IMTT LULING LLC | manager/officer | (pending SOS lookup) | Secretary of State | pending | |
```

- **Relation** is one of: `applicant-for` (To is the permit number), `owns-parcel` (To is the parcel ID), `branch-of`, `subsidiary-of`, `ultimate-parent`, `registered-agent`, `manager/officer`, `former-name`, `lobbyist-for`, `contributed-to`; and, from `bayou:financier-map` (From is the institution, To the borrower): `lender-to`, `agent-for`, `arranger-for`, `trustee-for`, `underwriter-for`, `surety-for`, `eca-support`, `federal-award-to`; and, from `bayou:commitment-map` (From is the company, To the project, sponsor or fund): `mou-with`, `offtaker-of`, `jv-partner-of`, `equity-investor-in`, `lp-in`. A financing or deal row is true as of its document's date; put that date in Source.
- **Confirmed?** is `state record` (seen on the issuing agency's own record: the Secretary of State page, an LDEQ permit file, the parish assessor layer), `registry` (GLEIF or an SEC filing), `mirror only` (OpenCorporates), `press only` (news or a company press release), or `pending`.
- **`owns-parcel` rows** come from `bayou:parish-assessor-gis` and follow its privacy rule: list corporate owners only. Where an individual co-owns a parcel with a company, record the company and write `(individual co-owner, not named)`. Never put a resident's or individual owner's name in this file.
- **`manager/officer` rows** name officers of the company as filed with the state. They are public business records, but list them only when the Secretary of State page was retrieved, and mark them `state record`.
- Lobbyist and contribution rows summarize Steps 1 and 2; the full tables stay in the report.

Optionally close the file with a Mermaid diagram generated from the table, one edge per row, so the chain renders on GitHub and in most Markdown viewers:

````markdown
```mermaid
graph LR
  A["IMTT-GEISMAR"] -- subsidiary-of --> B["ITT HOLDINGS LLC"]
  C["IMTT LULING LLC"] -- former-name --> D["LULING EXCHANGE LLC"]
```
````

### Citation format

> **Louisiana Board of Ethics, Lobbyist Registration**, Denka Performance Elastomer (DPE), lobbyist Donelson T. Caffery III, Legislative and Executive, registered 03/21/2024 to present, source: [Lobbyist Data Search](https://ethics.la.gov/LobbyistData/SearchByCompRep.aspx) (retrieved 2026-10-11).
>
> **Louisiana Board of Ethics, Campaign Finance Report** LA-133486 (Form 202), New Orleans Hospitality Coalition PAC, contribution of $104.00 from Entergy Corporation dated 03/13/2026, source: [Campaign Finance Search](https://www.ethics.la.gov/CampaignFinanceSearch/SearchEfilingContributors.aspx) (retrieved 2026-10-11).
>
> **Louisiana Board of Ethics, Personal Financial Disclosure** PFD26000892 (2025 annual, Tier 2, e-filed 3/8/2026), Schedule E, p. 6: "Office building on 1 acre in a business park", St. Charles Parish, Category IV, source: [PFD PDF](https://ethics.la.gov/PFDisclosure/PFD26000892/EthicsDisclosureDownload.pdf) (retrieved 2026-11-21).
>
> **OpenCorporates, mirror of the Louisiana Secretary of State business registry**, IMTT Luling LLC (formerly Luling Exchange LLC), company number 45557942Q, Limited Liability Company (Non-Louisiana), Active In Good Standing, branch of Luling Exchange LLC (Delaware), registered agent C T Corporation System, source: [OpenCorporates](https://opencorporates.com/companies/us_la/45557942Q) (retrieved 2026-10-12; not confirmed against the Secretary of State record).
>
> **GLEIF, Global LEI Index**, IMTT-GEISMAR, LEI 549300O1SKAQ3V811J37, direct parent ITT HOLDINGS LLC (LEI 549300TH2PHOLK31LB42), ultimate parent not disclosed (reporting exception: NON_PUBLIC), source: [GLEIF](https://search.gleif.org/#/record/549300O1SKAQ3V811J37) (retrieved 2026-10-22).
>
> **SEC EDGAR, Macquarie Infrastructure Corp, Form 10-K for 2019, Exhibit 21.1 (List of Subsidiaries)**, filed 2020-02-25, CIK 1289790, lists IMTT-Geismar (Delaware) among its subsidiaries, source: [EDGAR](https://www.sec.gov/Archives/edgar/data/1289790/000162828020002149/mic-20191231x10kxex211.htm) (retrieved 2026-10-22).

$ARGUMENTS
