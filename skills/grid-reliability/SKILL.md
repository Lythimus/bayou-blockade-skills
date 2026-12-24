---
name: grid-reliability
description: "Use when a data center, plant or large load is proposed, a utility claims it improves reliability, or residents ask why their power goes out: utility and county outage records, nearby substations, MISO queue and service terms."
argument-hint: "eaglei <csv...> --fips <F> [--total N] | eia861 <file> --state LA | nearest --home LAT,LON --site LAT,LON --substations <geojson> [--lines <geojson>]"
allowed-tools: Bash, Read, Write, Glob, Grep, AskUserQuestion, Skill, WebSearch, WebFetch
metadata:
  freshness-cadence: "semiannual"
  freshness-watch: "EIA-861 zip path (zip/f861YYYY.zip, older years under archive/), Reliability_YYYY.xlsx sheet Reliability_States and its three-row header; EAGLE-I figshare article 24237376 file list, columns (fips_code, county, state, customers_out, run_start_time) and blank readings, MCC.csv; HIFLD Electric_Power_Transmission_Lines FeatureServer (SUB_1, SUB_2, VOLTAGE; data last edited 2023-09) and the absence of an open substations layer; OpenStreetMap Overpass for substations (unreached 2026-12-14); LPSC General Order of April 30, 1998 (Docket U-22389) and any successor; MISO MTEP appendix format; Entergy outage-map feed (not built)"
  freshness-sources: "EIA-861 annual electric power industry report | annual | 2025 data | 2027-10; EAGLE-I recorded outages (ORNL, figshare 24237376) | annual | 2014-2025 | 2027-03; HIFLD Electric Power Transmission Lines | irregular | 2023-09 edit | -"
---

# bayou:grid-reliability: does the power stay on here, and what changes with the project

Utilities say a new plant or data center will make the grid more reliable. Residents know how
long they sat in the dark after Ida. This skill puts the neighborhood's own outage record next to
the utility's, finds the equipment the project would share with the neighborhood, and reads the
filings for who gets served first and who pays for the upgrades.

**It labels everything.** Each finding is one of:

- **Measured:** counted in a public dataset (EIA-861, EAGLE-I).
- **Inferred:** follows from public maps, such as "the nearest substation to both is X". A
  nearest substation is not proof it serves a home.
- **Reported:** stated in a filing by the utility or MISO, with its docket and page.
- **Unknown:** needs utility data that isn't public, such as circuit maps and feeder loading. It
  goes on `OPEN.md` with the request that would answer it.

**It never predicts** that a project will cause outages on a given street. That takes a power-flow
study only the utility and MISO can run, and an overclaim hands the utility an easy rebuttal.

Bundled:
- `grid.py`: `eaglei`, `eia861`, `nearest` (stdlib; `.xlsx` needs openpyxl, or save as CSV)
- `templates/brief.md`: the output, sorted into measured, inferred, reported and unknown
- `templates/lpsc-reliability-request.md`: draft records request for the utility's reliability filings
- `tests/test_grid.py`: offline tests with synthetic fixtures (`python3 -B -m unittest discover -s tests`)

**Access, verified 2026-12-14.** Steps 2–4 were run against the live sources on that date:
- EIA-861: the 2025 zip and its Reliability file.
- EAGLE-I 2021: the figshare file, streamed and filtered to three parishes, with MCC.csv.
- HIFLD: transmission lines around St. Charles.
- The LPSC order was read.

Not reached: OpenStreetMap Overpass (the session's proxy dropped the connection), MISO, and
Entergy's outage map.

## Step 1: Where, and who serves it

Get from the user, or from the project's ledger:
- the neighborhood: an address or a point (`bayou:geo-distance`), and its parish;
- the project site: a point (`bayou:facility-coordinates`, `bayou:parish-assessor-gis`);
- the utility: Entergy Louisiana, Cleco, SWEPCO, a cooperative or a municipal system. The
  parish's FIPS code is `22` plus the parish code (St. Charles is 22089).

## Step 2: The utility against its peers (measured)

EIA's annual form EIA-861 reports each utility's reliability. The newest year's zip is at
`https://www.eia.gov/electricity/data/eia861/zip/f861YYYY.zip` (older years under `archive/zip/`;
2025 data came out in October 2026). Take `Reliability_YYYY.xlsx` from it. Its first sheet,
`Reliability_States`, has a three-row header, and `.` means not reported.

```bash
G=${CLAUDE_PLUGIN_ROOT}/skills/grid-reliability/grid.py
curl -sLO https://www.eia.gov/electricity/data/eia861/zip/f8612025.zip && unzip -o f8612025.zip Reliability_2025.xlsx
python3 -I $G eia861 Reliability_2025.xlsx --state LA
python3 -I $G eia861 Reliability_2025.xlsx --utility "Entergy Louisiana"
```

Some utilities, Cleco among them in 2025, report no IEEE indices. Say "not reported", never zero.

- **SAIDI** is minutes without power per customer per year. **SAIFI** is interruptions per
  customer per year.
- "With MED" includes major event days, such as hurricanes. "Without MED" is everyday
  reliability. A utility can look fine without MED and terrible with it. Report both.
- The table prints the state median and the median of every utility in the file. Use the
  without-MED gap for "everyday", and the with-MED gap for "when it matters".

## Step 3: The parish's own outage history (measured)

DOE's EAGLE-I program, run by ORNL, records customers out in every county every 15 minutes,
scraped from utilities' public outage maps. ORNL's own releases need a Globus login. The same
files, 2014 through 2025, are on figshare as direct downloads (article 24237376, from the
*Scientific Data* paper describing the dataset). List them with
`curl -s https://api.figshare.com/v2/articles/24237376`. Each year is about 1 GB, so stream it and
keep only the parishes needed:

```bash
URL=<download_url for eaglei_outages_2021.csv from the listing>
(echo fips_code,county,state,customers_out,run_start_time
 curl -sL "$URL" | grep -E '^(22089|22051),') > eaglei_2021_la.csv
curl -sL -o MCC.csv <download_url for MCC.csv>
python3 -I $G eaglei eaglei_2021_la.csv --fips 22089 22051 --mcc MCC.csv
```

- `--mcc` reads EAGLE-I's modeled customers per county, which gives hours per customer. `--total
  FIPS=N` overrides it.
- A blank `customers_out` is a missing reading, not zero. The script skips it, so a storm's outage
  isn't split into pieces by collection gaps. In St. Charles in 2021 there were 204 blank
  readings, and Ida reads as one 513-hour event with 75% of customers out at the peak.
- An event is a run of readings at or above 1% of customers (or `--min-out`). Gaps up to 30
  minutes don't split an event.
- The report gives customer-hours by year, hours per customer, event counts, and the worst events
  with start time, duration and peak share out.
- **Caveat to carry into any claim:** EAGLE-I covers about 92% of customers nationally. A
  missing interval can mean no outage or no data. Give the event's start and duration, not
  "the longest ever".

**Neighborhood level.** EAGLE-I is parish-level. Finer data has two possible sources:
- **The utility's outage map, saved over time.** Entergy's map shows current outages by ZIP code
  and parish. A scheduled snapshot would build a ZIP-level record from the first run on. Not built:
  the map's data feed hasn't been checked, and the record only covers the time after collection
  starts. Log it on `OPEN.md`.
- **Circuit reliability from the utility** (Step 6).

## Step 4: Shared equipment (inferred)

HIFLD still publishes transmission lines openly; its open server lists no substations layer.
Each line names the substations at its ends (`SUB_1`, `SUB_2`), so the script locates substations
from line ends when no substation file is given. Fetch the lines for a box around the parish
(west, south, east, north):

```bash
L=https://services1.arcgis.com/Hp6G80Pky0om7QvQ/arcgis/rest/services/Electric_Power_Transmission_Lines/FeatureServer/0/query
curl -s -o lines.geojson "$L?where=1%3D1&geometry=-90.6,29.8,-90.2,30.1&geometryType=esriGeometryEnvelope&inSR=4326&spatialRel=esriSpatialRelIntersects&outFields=OWNER,VOLTAGE,SUB_1,SUB_2&outSR=4326&f=geojson"
python3 -I $G nearest --home 29.95,-90.38 --site 29.97,-90.41 --lines lines.geojson --buffer-km 2
```

HIFLD's lines were last edited in September 2023, so newer lines won't appear. For distribution
substations, which HIFLD doesn't carry, an OpenStreetMap export of `power=substation` can be given
as `--substations`. Overpass wasn't reachable when this was written.

It lists the nearest substations to each place, flags when both share the nearest one, and lists
lines within the buffer of each. Substations located from line ends are approximate: a line ends
at the fence, not the center, and taps and unnamed ends are skipped. Write the result as **inferred**: "the nearest substation to both
is X". Never write "the data center will be served from the neighborhood's substation". Only the
utility's interconnection documents (Step 5) can show that.

## Step 5: What the filings say (reported)

| Question | Where | Skill |
|---|---|---|
| Is the project's load or generation in MISO's queue, at which substation, with what upgrades? | MISO interconnection queue and its transmission expansion plan (MTEP) project lists | `bayou:ferc-elibrary` (MISO queue), `bayou:campaign-watch` (MISO source) |
| Who pays for new lines and substations: the project, or all ratepayers? | The utility's certification or contract docket at the LPSC; MTEP cost allocation | `bayou:lpsc-dockets` |
| Is the project's service firm or interruptible? Who is served first in an emergency? | The electric service agreement and tariff in the LPSC docket | `bayou:lpsc-dockets` |
| How much new load does the utility forecast, and does it say reserves are tight? | The utility's integrated resource plan; MISO's capacity auction results for Zone 9 (Louisiana) | `bayou:lpsc-dockets` |
| Will backup generators run on the site, how many hours a year, and under what permit? | The LDEQ air permit application | `bayou:ldeq-permit-status`, `bayou:permit-analysis` |
| Has the utility shed load here before? | LPSC investigations after Winter Storm Uri (2021) and hurricane restoration dockets | `bayou:lpsc-dockets` |

Quote each with its docket number, filing date and page. A filing that's confidential or redacted
is itself a finding: record what was withheld and on whose motion.

## Step 6: Ask for what isn't public (unknown)

Entergy is a private company, so the Public Records Act doesn't reach it. The LPSC is a public body,
and holds what utilities file under its reliability rule. The LPSC's General Order of April 30, 1998,
Docket U-22389 (read 2026-12-14), requires each utility to:
- keep a record of every sustained interruption, with substation and circuit identifiers;
- compute SAIDI and SAIFI for its whole territory, each region and **each distribution circuit**;
- analyze the **worst 5% of circuits in each region** and what it did about them;
- file an annual report by **February 15**;
- keep the raw data for three years after that filing.

Those indices leave out interruptions beyond the utility's control, so they describe everyday
service, not storms. Check for a successor order.

Draft the request from `templates/lpsc-reliability-request.md` through
`bayou:la-public-records-request`, never sent by this skill. It asks for:
- the annual reports;
- the circuit rankings for circuits serving the parish;
- storm restoration reports.

In an open LPSC docket, an intervenor can also ask the utility directly through discovery. That's
a job for counsel (`${CLAUDE_PLUGIN_ROOT}/references/legal-help.md`).

## Step 7: Put it together

Copy `templates/brief.md` to `<project root>/grid/RELIABILITY.md`, following
`${CLAUDE_PLUGIN_ROOT}/references/project-layout.md`:
- fill each section from Steps 2–6;
- add each measured or reported number to the claim ledger with its source;
- add each unknown to `OPEN.md` with `bayou:project add`.

For the demographic overlay, `bayou:ej-map` shades the tracts around the site. Put the parish's
outage hours beside them. Don't merge tract demographics with parish outages into one number.

For outreach, `bayou:message-frame` turns the brief into a frame, for example: "St. Charles
customers averaged N hours without power in 2021. Entergy wants a new substation for a data
center, and you'd help pay for it." Every number in that sentence must be in the ledger, and
"you'd help pay" needs the cost allocation from Step 5.

## Boundaries

- Rates and bills: `bayou:lpsc-dockets` and `bayou:ratepayer-impact`.
- Generator air emissions: `bayou:ldeq-permit-status`, `bayou:permit-analysis`.
- Flood and storm exposure of the site itself: `bayou:fema-flood`.
