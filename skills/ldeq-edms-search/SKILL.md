---
name: ldeq-edms-search
description: Search LDEQ EDMS documents by AI number with intelligent filtering, including the citizen complaints filed under a facility or its parish
allowed-tools: Bash, AskUserQuestion
metadata:
  freshness-cadence: "quarterly"
  freshness-watch: "EDMS search API fields (keywords filter is a no-op); entry-date filter behavior; parish catch-all AI numbering (83545-83608); TCEQ complaints dataset tdzs-qqjn"
---

# LDEQ EDMS Document Search

Search the LDEQ Electronic Document Management System for documents associated with a facility's AI (Agency Interest) number. Interpret the user's natural language request to apply appropriate filters.

## Parsing arguments

The arguments should contain an **AI number** (numeric, e.g. `26336`). Everything else is a natural language description of what they're looking for.

If no AI number is provided, ask the user for one. Suggest they use `/bayou:ldeq-ai-lookup` to find the AI number by company name.

Examples:
- `26336` — all documents for AI 26336
- `26336 Title V air permits from the last 2 years` — filtered search
- `26336 enforcement actions` — filtered search
- `26336 flare incidents` — filtered search with description keyword

**Finding the written report for a known release.** A discharger must send LDEQ's Single Point of Contact a written report within 7 calendar days of a reportable unauthorized discharge (LAC 33:I.3925). It usually carries the cause, the quantity estimate and the LSP case number. When you have a release date from `bayou:csb-nrc-hazmat` (an NRC report or a CSB 1604 event), search the AI with functions `Single Point of Contact (SPOC)`, `Incidents - Emergency` and `Incidents - Non-Emergency` over the following 2–3 weeks. The NRC report's state agency report number (`YY-NNNNN`) is the LSP case number to look for in the description.

**Sweeping every facility near a point for an incident window.** Use this when the question is "did anything nearby report a release or upset around this date?" and no single facility is known yet. Typical triggers are a fenceline noise or infrasound recording, an odor complaint, or a flare seen at night.

1. List the AIs within the radius, from `ldeq-eric-emissions radius`/`sources` or `ldeq-ai-lookup`.
2. Run the same three functions for each AI, from the event date to +21 days.

Points about the results:
- The document date is when the report was written or received, not when the incident happened. Read each report's incident tracking number (`T-NNNNNN`), LSP case number and incident date before tying it to the event. A document late in the window can concern a later incident.
- **Finding a citizen complaint by its incident number.** Complaints and release reports share one tracking-number series (`T-230586`, `T 230586`, `T230586`, "Spill or Complaint #: T192267"). A statewide search works: leave `aiInformation` empty and restrict to the three incident functions above. `bayou:incident-log followup --incident T-NNNNNN` does this and pages through the results with `filter.skip`/`start` (confirmed 2026-11-19). To find every complaint about one facility without a T-number, see **Finding the complaints about a facility** below.
- For a noise or infrasound event, set the incident dates against archived spectra with `bayou-lab:lf-acoustic-baselines` (bayou-lab plugin, if installed).
- Reports are often indexed under several AIs (a site and its tenants, e.g. `[4384, 26336]`), so the sweep lists each document id once.

```bash
python3 - <<'PY'
import datetime, json, urllib.request
AIS = [1406, 26336, 26003]                 # AIs within the radius (ERIC `radius`/`sources`, or ldeq-ai-lookup)
EVENT = datetime.date(2025, 12, 21)        # date of the recording, complaint or release
DAYS = 21                                  # LAC 33:I.3925 written reports are due in 7 days; many arrive later
FUNCS = ["Single Point of Contact (SPOC)", "Incidents - Emergency", "Incidents - Non-Emergency"]
URL = "https://edms.deq.louisiana.gov/edmsv2/documentSearch/filter"
end = EVENT + datetime.timedelta(days=DAYS)
seen = set()
for ai in AIS:
    body = {"filter": {"numberOfRecordsPerPage": 100, "skip": 0, "totalCount": 0, "filters": [], "keywords": [],
                       "keywordValues": [], "descriptionMode": "Exact", "contentSearchMode": "Exact",
                       "descriptionFuzzy": False,
                       "documentDateRange": {"start": EVENT.isoformat() + "T00:00:00Z", "end": end.isoformat() + "T23:59:59Z"},
                       "entryDateRange": {"start": None, "end": None}, "aiInformation": str(ai)},
            "refinerFilter": {"documentDates": [], "functions": FUNCS, "medias": [], "documentTypes": [],
                              "documentSubtypes": [], "ais": [], "activities": [], "classifications": [], "pwsids": []},
            "start": 0, "rows": 100, "sort": "documentDate", "asc": True, "highlight": False}
    req = urllib.request.Request(URL, json.dumps(body).encode(), {"content-type": "application/json",
                                 "accept": "application/json", "user-agent": "Mozilla/5.0 (bayou-ldeq-edms-search)"})
    j = json.load(urllib.request.urlopen(req, timeout=120))
    print("AI %s: %d documents %s..%s" % (ai, j["total"], EVENT, end))
    for d in j["data"]:
        # A report is often indexed under several AIs (a site and its tenant); list it once.
        if d["id"] in seen:
            print("   (also) %s id %s, listed above" % (d["documentDate"][:10], d["id"]))
            continue
        seen.add(d["id"])
        print("   %s  %-26s %-14s %3sp  %-50.50s AIs %s  https://edms.deq.louisiana.gov/edmsv2/document/%s" % (
            d["documentDate"][:10], d["function"], ",".join(d["media"] or []), d["pages"], d["description"],
            d["aiNumbers"], d.get("docIDSecured")))
PY
```

Verified 2026-10-17 for 2025-12-21 + 21 days at AIs 1406, 26336 and 26003 (Norco):
- 12 distinct documents, including the preliminary release report for T-227093, dated 2025-12-21.
- 26003's only hit (T-227113) is indexed under 26336 as well.

**Finding the complaints about a facility.** Use this when the question is "who has complained about this plant, and when?" LDEQ files a citizen complaint as an incident with a T-number, the same series as release reports, and indexes it under an AI:

- **The facility's own AI** when the complaint concerns that facility. Either the caller named it or the investigator traced the source there. Only the report says which, so filing under the AI is not a finding that the facility caused it.
- **A parish catch-all AI** when LDEQ tied the complaint to no facility. There is one per parish, numbered 83544 plus the parish's place in alphabetical order: 83545 Acadia Parish, 83554 Calcasieu, 83561 East Baton Rouge, 83568 Iberville, 83570 Jefferson, 83580 Orleans, 83589 St. Charles, 83591 St. James, 83599 Terrebonne, 83608 Winn Parish (ends checked by name 2026-12-17). Other AIs also carry a parish's name (parish government sites), so go by the number, not the name.
- Some citizen emails are filed under AI 206086, which is not an ERIC facility and could not be named from the search API (2026-12-17).

Search the facility's AI and its parish catch-all over the period with the three incident functions. Then pick the complaints out of the `description` field client-side, because the server ignores description keywords (Step 1 below). Descriptions take forms such as `T 217574; Odor; <facility>; <name>`, `Incident T-218479; 3/30/2024; Odor`, `FIF; T 220679; Dust Complaint` (FIF is LDEQ's Field Interview Form with the complainant) and `T-225982; OC8022; <facility>; Flaring Complaint`. Some odor incidents under a facility's AI are its own reports, so read the document before counting it as a complaint. The time, the complainant's location and what the investigator found are only in the PDF (`bayou:ldeq-edms-download`, one CAPTCHA per 20 documents).

**Privacy.** Descriptions often carry the complainant's name and sometimes a phone number. The PDFs add the home address. Cite complaints by T-number. Keep names, addresses and phone numbers out of anything published, including counts broken down finely enough to identify someone.

```bash
python3 - <<'PY'
import json, re, urllib.request
AIS = [4885, 83589]        # the facility's AI, then its parish catch-all (83544 + the parish's alphabetical place, 1-64)
START, END = "2024-01-01", "2025-12-31"
FUNCS = ["Single Point of Contact (SPOC)", "Incidents - Emergency", "Incidents - Non-Emergency"]
# The server ignores description keywords, so complaints are picked out here.
WORDS = re.compile(r"complain|citizen|odou?r|smell|dust|particulate|smoke|flaring|\bFIF\b", re.I)
URL = "https://edms.deq.louisiana.gov/edmsv2/documentSearch/filter"
seen = set()
for ai in AIS:
    rows, skip = [], 0
    while True:
        body = {"filter": {"numberOfRecordsPerPage": 500, "skip": skip, "totalCount": 0, "filters": [], "keywords": [],
                           "keywordValues": [], "descriptionMode": "Exact", "contentSearchMode": "Exact", "descriptionFuzzy": False,
                           "documentDateRange": {"start": START + "T00:00:00Z", "end": END + "T23:59:59Z"},
                           "entryDateRange": {"start": None, "end": None}, "aiInformation": str(ai)},
                "refinerFilter": {"documentDates": [], "functions": FUNCS, "medias": [], "documentTypes": [],
                                  "documentSubtypes": [], "ais": [], "activities": [], "classifications": [], "pwsids": []},
                "start": skip, "rows": 500, "sort": "documentDate", "asc": True, "highlight": False}
        req = urllib.request.Request(URL, json.dumps(body).encode(), {"content-type": "application/json",
                                     "accept": "application/json", "user-agent": "Mozilla/5.0 (bayou-ldeq-edms-search)"})
        j = json.load(urllib.request.urlopen(req, timeout=180))
        rows += j["data"]; skip += len(j["data"])
        if not j["data"] or skip >= j["total"]:
            break
    hits = [d for d in rows if WORDS.search(d["description"] or "") and d["id"] not in seen]
    print("AI %s: %d incident documents, %d look like complaints" % (ai, len(rows), len(hits)))
    for d in hits:
        seen.add(d["id"])
        print("   %s  %-5s %3sp  %-70.70s AIs %s  id %s" % (d["documentDate"][:10], ",".join(m[:5] for m in d["media"] or []),
              d["pages"], d["description"], d["aiNumbers"], d["id"]))
PY
```

Verified 2026-12-17 for 2024-2025 on IMTT St. Rose (AI 4885) and the St. Charles catch-all (83589):
- AI 4885 holds 79 incident documents. 13 read as complaints, mostly odor, including two Field Interview Forms that cover several T-numbers.
- 83589 holds 70 incident documents. 1 reads as a complaint (an odor complaint tied to no facility).
- Statewide over the same two years, 5,674 Air Quality incident documents name about 350 complaint incidents. About 240 are under a facility's AI, 70 under a parish catch-all and 40 under AI 206086.

**Texas facilities.** TCEQ publishes every complaint it has received, 245,980 rows as of 2026-12-17, as the Socrata dataset `tdzs-qqjn` on data.texas.gov (`https://data.texas.gov/resource/tdzs-qqjn.json`). Rows are keyed by regulated-entity number (`rn`, `reg_ent_name`). A complaint tied to no facility is filed as `GENERIC INCIDENT ZIP CODE <zip>`; 18,934 rows are generic. Each row gives the received date (no time of day), media, county, a one-line allegation and the investigation number, but not the complainant's location. Query one facility with `$where=rn='RN...'`.

## How to search

Use Bash with curl to POST to `https://edms.deq.louisiana.gov/edmsv2/documentSearch/filter`.

### Step 1: Map the user's request to API filters

Analyze what the user is asking for and map it to these filter dimensions. You can combine multiple filters. Use ONLY the exact string values listed below — the API requires exact matches.

**Media** (`refinerFilter.medias`) — the environmental domain:
- `Accident Prevention`
- `Air Quality` — use for anything about air permits, emissions, flares, Title V, stacks
- `Asbestos`
- `Biosolids`
- `Ground Water`
- `Hazardous Waste`
- `Inactive & Abandoned Sites`
- `LELAP` — laboratory accreditation files, filed under the *lab's* AI (certificates, scopes, suspensions); `bayou:ldeq-lelap-labs` searches and classifies these
- `Lead`
- `Multi-Media`
- `Non-Applicable`
- `Radiation`
- `Solid Waste`
- `Surface Water`
- `Underground Storage Tanks`

**Function** (`refinerFilter.functions`) — the LDEQ organizational function:
- `Air Emissions Inventory`
- `Air Modeling`
- `Air Monitoring and Analysis`
- `Air Planning`
- `Air Stack and Tank Testing`
- `Chemical Accident Prevention`
- `Enforcement` — use for violations, warning letters, compliance orders, penalties
- `Financial`
- `Incidents - Emergency` — use for emergency spills, releases, events
- `Incidents - Non-Emergency` — use for routine incident reports, excess emissions
- `Inspections` — use for site inspections, compliance evaluations
- `Lab Accreditation (LELAP)` — lab certificates, scope amendments, PT results, assessments (see `bayou:ldeq-lelap-labs`)
- `Legal` — use for legal actions, consent decrees, adjudicatory hearings (for the DAL hearing schedule and appellate opinions, see `bayou:la-court-opinions`)
- `Office of the Secretary (OSEC)`
- `Permit Support Services`
- `Permits` — use for permit applications, renewals, modifications, final permits
- `Radiological Services`
- `Remediation Services`
- `Single Point of Contact (SPOC)` — use for notifications, startup/shutdown, SPOC reports
- `Unassigned`
- `Water Quality Standards and Assessment`

**Document Type** (`refinerFilter.documentTypes`):
- `Analytical Data`
- `Compliance`
- `Correspondence-Internal`
- `Correspondence-Received`
- `Correspondence-Sent`
- `Financial`
- `Forms`
- `Legal`
- `Permits`
- `Plans`
- `Reports`

**Document Subtype** (`refinerFilter.documentSubtypes`) — common values:
- `ADVF` — Alleged Deviation First (excess emissions notifications)
- `Annual`
- `Application`
- `Assessment/Investigation`
- `Below Reportable Quantity Event`
- `Certificate/License/Registration`
- `Compliance Order Enforcement`
- `Confidentiality Request`
- `Corrective Action`
- `DMR` — Discharge Monitoring Reports
- `Emission Event`
- `Emissions Inventory`
- `Final Permit`
- `Inspection Report`
- `Invoice`
- `NOV/Warning Letter`
- `Penalty`
- `Public Notice`
- `Quarterly`
- `Semi-Annual`
- `Warning Letters`

**Date Range** (`filter.documentDateRange`): Use ISO 8601 format. Calculate relative dates from today's date. Example: "past 2 years" from 2026-04-13 = `{"start":"2024-04-13T00:00:00Z","end":null}`.

**Description Keywords — no working filter exists.** `filter.keywords` **has no effect on the live API**, in either `descriptionMode` — verified 2026-08-12: on AI 41475, `keywords: []` returns `total: 1536`, and `keywords: ["variance"]` with `descriptionMode: "Contains"` *and* with `"Exact"` both also return `total: 1536`, identical to the unfiltered baseline. `filter.keywordValues` is not a free-text substitute either — it expects typed `IndexKeywordValues` objects, not strings, and passing a string array (`keywordValues: ["variance"]`) returns **HTTP 400** (`"could not be converted to ASC.Lib.EDMS.Models.IndexKeywordValues"`). **There is no known working server-side free-text description filter on this endpoint.**

**Working recipe instead:** narrow server-side with the `refinerFilter.*` facet arrays below (`medias`, `functions`, `documentTypes`, `documentSubtypes` — all confirmed effective, e.g. `refinerFilter.medias: ["Air Quality"]` on AI 41475 returns `total: 361`, correctly narrowed from 1536), pull with `rows: 500`, then match the free-text term against each record's `description` field client-side in Python. This is what resolved the AI 41475 campaign's variance-history and technical-review-worksheet lookups — 361 records is a comfortable size to filter client-side, and it is more reliable than trusting a keyword filter that turns out to be inert.

**Sanity check for any filter, not just keywords:** after applying a filter, compare its `total` against the same request with that filter removed. **Equal totals mean the filter was ignored** — silently returning the unfiltered set rather than erroring — so do not report results from that query as if they were filtered until you've confirmed the totals actually differ.

### Step 2: Build and execute the curl command

```bash
curl -s 'https://edms.deq.louisiana.gov/edmsv2/documentSearch/filter' \
  -H 'accept: application/json, text/plain, */*' \
  -H 'content-type: application/json' \
  -H 'user-agent: Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36' \
  --data-raw '<JSON_BODY>'
```

The JSON body template (fill in the appropriate values, leave unused arrays empty):

```json
{
  "filter": {
    "numberOfRecordsPerPage": 25,
    "skip": 0,
    "totalCount": 0,
    "filters": [],
    "keywords": [],
    "keywordValues": [],
    "descriptionMode": "Exact",
    "contentSearchMode": "Exact",
    "descriptionFuzzy": false,
    "documentDateRange": {"start": null, "end": null},
    "entryDateRange": {"start": null, "end": null},
    "aiInformation": "AI_NUMBER"
  },
  "refinerFilter": {
    "documentDates": [],
    "functions": [],
    "medias": [],
    "documentTypes": [],
    "documentSubtypes": [],
    "ais": [],
    "activities": [],
    "classifications": [],
    "pwsids": []
  },
  "start": 0,
  "rows": 100,
  "sort": "documentDate",
  "asc": false,
  "highlight": false
}
```

Pipe the output through `python3 -m json.tool` for readability if needed, or use python3 to parse and format the results.

> **Response shape (confirmed 2026-06):** the top-level JSON keys are **`total`** (integer total matching count) and **`data`** (the array of document records) — *not* `documents`/`results`. The third key is **`refinerOptions`**, whose sub-arrays (`medias`, `functions`, `documentTypes`, `documentSubtypes`, …) are lists of **`{"key": "<label>", "value": <count>}`** objects. Reading `refinerOptions` from a `rows:1` request is the cheapest way to profile an AI's holdings by media/function *without* paging all documents — the per-key `value` counts tell you, e.g., that an AI has `Inactive & Abandoned Sites = 0` or `Remediation Services = 1` before you pull any rows. Beware mislabeled records: a single `function` hit may be a misfiled document (e.g., an air report tagged "Remediation Services"), so pull and read the actual `data` rows before drawing a conclusion from one count.

> **AI lookup gotcha:** to resolve a facility name → AI number first, use `bayou:ldeq-ai-lookup` with its exact payload (`filter.keyword` *singular*, the value wrapped in escaped quotes for an exact phrase, `fuzzyMatch:false`). A `keywords` *array* or an unquoted keyword tends to return the entire ~213k-record table instead of a filtered match.

### Step 3: If too many results, suggest narrowing

If the search returns more than 100 results and the user didn't specify filters, tell them the total count and suggest filter options based on the `refinerOptions` in the response. The response includes `refinerOptions` with counts for each filter value — use these to suggest the most relevant narrowing options.

## How to present results

Parse the JSON response. Key fields per document:
- `documentDate` — the document date
- `description` — document description
- `documentType` — e.g., Permits, Reports, Compliance
- `documentSubtype` — e.g., Final Permit, Warning Letters
- `media` — array, e.g., ["Air Quality"]
- `function` — e.g., Enforcement, Permits
- `pages` — page count
- `id` — document ID (use to construct view link)
- `activityNumbers` — array of activity tracking numbers
- `preparedByName` — who prepared the document
- `entryDate` — when it was entered into EDMS

### Presentation format:

1. **Summary line**: "Found N documents for AI XXXXX" (with filters described, e.g., "Found 12 Air Quality permits for AI 26336 since 2024")
2. **Results table** with columns: Date | Type / Subtype | Description | Pages
3. For each document, construct the EDMS viewer link using the `docIDSecured` field: `https://edms.deq.louisiana.gov/edmsv2/document/DOC_ID_SECURED`
4. If results exceed 25, show the first 25 and note the total. Ask if the user wants to see more or refine further.

> **Downloading the actual PDF is gated (reCAPTCHA).** The listing/search API is fully scriptable, but fetching a document's bytes is **not**: the `/edmsv2/document/<docIDSecured>/{content,download}` routes all return the Angular SPA HTML shell (~21 KB), because the real download goes through a reCAPTCHA-protected `CreateDownloadRequest` flow that curl cannot satisfy (confirmed live: a visible "I'm not a robot" v2 checkbox on the download popup). So this skill can identify and cite documents (date, type, description, viewer link, `docIDSecured`) but **cannot extract permit/report text** (e.g., to confirm a numeric throughput/hour cap inside a Title V permit). To actually retrieve files, use `/bayou:ldeq-edms-download` — it drives a real browser through search/select/download and lets the user solve the CAPTCHA in a visible window — passing it the AI number and each document's plain numeric `id` (not `docIDSecured`).

### Mapping natural language to filters — examples:

| User says | Filters to apply |
|---|---|
| "Title V air permits" | medias: ["Air Quality"], functions: ["Permits"]; pull rows, then client-side filter `description` contains "Title V" |
| "enforcement actions in the last year" | functions: ["Enforcement"], documentDateRange.start: 1 year ago |
| "flare incidents" | medias: ["Air Quality"], functions: ["Incidents - Emergency", "Incidents - Non-Emergency"]; pull rows, then client-side filter `description` contains "flare" |
| "warning letters" | documentSubtypes: ["Warning Letters"] |
| "inspection reports since 2023" | functions: ["Inspections"], documentDateRange.start: "2023-01-01T00:00:00Z" |
| "excess emissions" | documentSubtypes: ["ADVF", "Emission Event"] |
| "all permits" | documentTypes: ["Permits"] |
| "water discharge monitoring" | medias: ["Surface Water"], documentSubtypes: ["DMR"] |
| "flaring variances" | medias: ["Air Quality"], rows: 500; pull rows, then client-side filter `description` contains "variance" (this is the pattern that resolved the AI 41475 campaign's variance-history lookup) |
| "maintenance / repair history", "was this equipment fixed before", "repeat leaks" | medias: ["Air Quality"], documentTypes: ["Reports"], documentSubtypes: ["Semi-Annual", "Annual"], plus functions: ["Inspections"] as a second query; client-side filter `description` for "Semi-Annual Monitoring", "Deviation", "Compliance Certification" (see note below) |

**Maintenance and repair history.** Operators do not file maintenance logs with LDEQ, but their own reports carry a repair trail. Each Title V **semiannual monitoring (deviation) report** and **Annual Compliance Certification** row gives the deviation, its cause, and the "corrective action taken". Examples: an LDAR leak found and repaired, a controller repaired, a heat exchanger or condenser cleaned. Reading consecutive periods shows repeat failures of the same equipment, and **inspection reports** list the LDAR and repair records the inspector reviewed. To build the trail:
- Pull every period, not just the one around the event.
- Query **every AI at the site**, since co-located facilities often share equipment and cross-file.
- OCR the scans with `/bayou:document-ocr`.
- Grep the corrective-action text for the equipment tag and its plain-language name.

For federal NESHAP periodic reports (flare root-cause analyses, LDAR and PRD reports), see `/bayou:epa-webfire-reports`.

When the user's request is ambiguous, prefer casting a wider net (fewer filters) and letting them refine, rather than being too restrictive and missing relevant documents.

$ARGUMENTS
