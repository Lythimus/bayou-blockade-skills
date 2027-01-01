---
name: phmsa-npms-search
description: Search PHMSA NPMS pipeline mapping for gas, hazardous liquid, and crude oil pipelines near a facility or by operator — supports geographic queries, incident/accident history (PHMSA bulk incident files, 1968 to date, by state, parish, operator or radius), and enforcement actions
allowed-tools: Bash, WebFetch, AskUserQuestion, mcp__claude-in-chrome__tabs_context_mcp, mcp__claude-in-chrome__tabs_create_mcp, mcp__claude-in-chrome__navigate, mcp__claude-in-chrome__javascript_tool, mcp__claude-in-chrome__tabs_close_mcp
metadata:
  freshness-cadence: "semiannual"
  freshness-watch: "NPMS public viewer services; PHMSA incident flat-file URLs and layouts; enforcement pages"
---

# PHMSA NPMS Pipeline Mapping Search

Search for pipelines near a facility, by operator name, or by state. Pulls from three sources: the **DOT BTS ArcGIS service** for geographic queries (fully open REST API), **PHMSA's bulk incident/accident files** for incident history (read offline by `phmsa_incidents.py`), and **PRIMIS** for enforcement.

## Context: why this matters

The NPMS restricts the full shapefile data (post-9/11 security), but the DOT Bureau of Transportation Statistics publishes EIA-derived pipeline data as queryable ArcGIS MapServer layers — no authentication required. These cover major transmission pipelines (gas, HGL, crude oil). Incident records come from PHMSA's bulk files and enforcement from PRIMIS.

## Access limits (read before fetching anything from PHMSA)

- **www.phmsa.dot.gov answers 403 to every scripted client.** It sits behind Akamai bot management (`server: AkamaiGHost`), which rejects curl, urllib and WebFetch, even for the homepage. The same applies to www.transportation.gov. It is not a TLS-interception problem: the site's certificate chain is DigiCert's, and a real Chrome on the same network loads it. Do not retry with a browser User-Agent or other client spoofing. Fetch these files through the user's own browser instead (Source 2).
- **The data.transportation.gov "PHMSA incident" datasets are only links** (`type: href`) back to the same phmsa.dot.gov zips, so they don't get around the block.
- **The NPMS Public Viewer (pvnpms.phmsa.dot.gov) has a reCAPTCHA on its landing page.** That is intended access control, not a bug. Claude does not solve it. WebFetch can't get past it or drive the viewer's JavaScript menus. Use the viewer only when the user wants current NPMS mapping and solves the CAPTCHA in their own browser. For incidents, the bulk files below hold the same records the viewer's incident layer shows, and more.

---

## Parsing arguments

The user may provide:
- A **facility name or location** (e.g., "Waterford Nuclear", "St. Charles Parish", "Hahnville LA")
- **Coordinates** (lat/lon) and optional **radius** (miles)
- An **operator name** (e.g., "Tennessee Gas Pipeline", "Gulf South")
- A **commodity type**: natural gas, crude oil, hazardous gas liquids (HGL), or all
- A request for **incidents**, **accidents**, or **enforcement actions**

If only a facility name is given, use known coordinates or ask for a general location to build the bounding box.

**Waterford Nuclear (29.9985° N, 90.4791° W)** is the primary site for this project. Default to a 50-mile bounding box (~0.75° lat/lon padding each direction) unless the user specifies otherwise.

---

## Source 1: DOT BTS ArcGIS — Geographic Pipeline Queries

Base URL pattern:
```
https://geo.dot.gov/server/rest/services/BTS/{LAYER}/MapServer/0/query
```

Available layers:

| Layer | Commodity | Fields |
|---|---|---|
| `NaturalGas_Pipelines_US_202001` | Natural gas (interstate, intrastate, gathering) | `Operator`, `TYPEPIPE`, `Status` |
| `HGL_Pipelines_US_202001` | Hazardous gas liquids (NGL, propane, ethylene) | `Opername`, `Pipename` |
| `CrudeOil_Pipelines_US_202001` | Crude oil and petroleum products | `Opername`, `Pipename` |

Data vintage: January 2020 (EIA-compiled). Suitable for identifying major operators and corridors; does not reflect every small-diameter or recently approved pipeline.

### Step 1: Query by geographic bounding box

```bash
# Natural gas pipelines within bounding box (WGS84)
# Replace xmin/ymin/xmax/ymax with your coordinates
XMIN=-91.5; YMIN=29.0; XMAX=-89.5; YMAX=31.0
curl -s "https://geo.dot.gov/server/rest/services/BTS/NaturalGas_Pipelines_US_202001/MapServer/0/query?f=json&where=1%3D1&outFields=Operator%2CTYPEPIPE%2CStatus&geometryType=esriGeometryEnvelope&geometry=%7B%22xmin%22%3A${XMIN}%2C%22ymin%22%3A${YMIN}%2C%22xmax%22%3A${XMAX}%2C%22ymax%22%3A${YMAX}%2C%22spatialReference%22%3A%7B%22wkid%22%3A4326%7D%7D&inSR=4326&spatialRel=esriSpatialRelIntersects&returnGeometry=false&returnDistinctValues=true&resultRecordCount=500" \
  2>/dev/null | python3 -c "
import sys, json
d = json.load(sys.stdin)
seen = set()
for f in d.get('features', []):
    a = f['attributes']
    key = (a.get('Operator','') or a.get('Opername',''), a.get('TYPEPIPE',''), a.get('Status',''))
    seen.add(key)
for row in sorted(seen):
    print(' | '.join(str(x) for x in row))
print(f'--- {len(seen)} unique pipeline entries ---')
"
```

Run this query for each commodity layer (`NaturalGas_Pipelines_US_202001`, `HGL_Pipelines_US_202001`, `CrudeOil_Pipelines_US_202001`). For HGL and crude oil, use `Opername%2CPipename` in `outFields`.

### Step 2: Query by operator name (attribute filter)

```bash
OP="Gulf South"   # partial match
curl -s "https://geo.dot.gov/server/rest/services/BTS/NaturalGas_Pipelines_US_202001/MapServer/0/query?f=json&where=Operator+LIKE+%27%25${OP}%25%27&outFields=Operator%2CTYPEPIPE%2CStatus&returnGeometry=false&returnDistinctValues=true&resultRecordCount=200" \
  2>/dev/null | python3 -c "
import sys, json
d = json.load(sys.stdin)
seen = set()
for f in d.get('features', []):
    a = f['attributes']
    seen.add((a.get('Operator'), a.get('TYPEPIPE'), a.get('Status')))
for r in sorted(seen):
    print(r)
"
```

### Step 3: Get pipeline segment geometry (optional, for proximity analysis)

Add `returnGeometry=true&outSR=4326` to retrieve path coordinates as `[lon, lat]` pairs:

```bash
# Returns polyline paths — each feature has geometry.paths[][point_index][lon, lat]
curl -s "https://geo.dot.gov/server/rest/services/BTS/NaturalGas_Pipelines_US_202001/MapServer/0/query?f=json&where=1%3D1&outFields=Operator%2CTYPEPIPE&geometryType=esriGeometryEnvelope&geometry=...&inSR=4326&spatialRel=esriSpatialRelIntersects&returnGeometry=true&outSR=4326&resultRecordCount=50" \
  2>/dev/null | python3 -c "
import sys, json, math
d = json.load(sys.stdin)
site_lat, site_lon = 29.9985, -90.4791   # Waterford Nuclear

def dist_miles(lat1, lon1, lat2, lon2):
    R = 3958.8
    dlat = math.radians(lat2-lat1); dlon = math.radians(lon2-lon1)
    a = math.sin(dlat/2)**2 + math.cos(math.radians(lat1))*math.cos(math.radians(lat2))*math.sin(dlon/2)**2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1-a))

results = []
for f in d.get('features', []):
    a = f['attributes']
    paths = f.get('geometry', {}).get('paths', [])
    min_dist = float('inf')
    for path in paths:
        for pt in path:
            d2 = dist_miles(site_lat, site_lon, pt[1], pt[0])
            min_dist = min(min_dist, d2)
    results.append((min_dist, a.get('Operator'), a.get('TYPEPIPE')))

for dist, op, typ in sorted(results):
    if dist < 30:
        print(f'{dist:.1f} mi | {op} | {typ}')
"
```

---

## Source 2: PHMSA bulk incident & accident files

PHMSA publishes every operator incident/accident report (Forms 7000-1, 7100.1, 7100.2, 7100.3) as zipped tab-delimited files, rebuilt about monthly, on
`https://www.phmsa.dot.gov/data-and-statistics/pipeline/distribution-transmission-gathering-lng-and-liquid-accident-and-incident-data`.
Each 2010+ row is the latest supplemental for its report: one row per report, with `REPORT_TYPE` showing whether it is final.

### Step 1: see which files are on disk

```bash
python3 -I ~/.claude/plugins/bayou/skills/phmsa-npms-search/phmsa_incidents.py files [--dir <folder>]
```

It looks in `~/Downloads` by default (repeat `--dir` for other folders; Chrome's `name (1).zip` copies are handled, newest wins) and lists each of the 15 zips as `ok` (with row count and the date PHMSA built it) or `missing` (with its size and URL).

### Step 2: get missing files through the user's browser (ask first)

Downloading needs the user's permission. Use AskUserQuestion and name the files, the source (www.phmsa.dot.gov, through their Chrome) and the sizes. A transmission-line question needs the eight `hl` + `gt` zips, about 12.3 MB: `accident_hazardous_liquid_{jan2010_present, jan2002_dec2009, 1986_jan2002, pre1986}` and `incident_gas_transmission_gathering_{jan2010_present, 2002_dec2009, mid1984_2001, 1970_mid1984}`. Gas distribution (`gd`, 4 files), LNG, HL gravity and Type R gathering add about 6 MB.

Once the user approves, open the page in a new Chrome tab (`tabs_context_mcp`, `tabs_create_mcp`, `navigate`) and click the real links so the user can see what is happening:

```js
// javascript_tool, on the PHMSA page; list = the approved stems
for (const w of list) { const a=[...document.querySelectorAll('a[href]')].find(a=>a.href.endsWith('/'+w+'.zip')); if (a) { a.click(); await new Promise(r=>setTimeout(r,1500)); } }
```

Chrome may show a Save dialog for each file (if "Ask where to save" is on) or a "download multiple files" prompt. Tell the user to expect those and to note the folder they pick, then pass that folder as `--dir`. Close the tab afterwards. If Chrome tools aren't connected, give the user the page URL and the file names to download by hand.

### Step 3: query

```bash
S=~/.claude/plugins/bayou/skills/phmsa-npms-search/phmsa_incidents.py
# Everything within 10 miles of a site, transmission + liquid (the default types)
python3 -I $S query --dir <folder> --state LA --near 29.929,-90.409 --radius-mi 10
# Same, also keeping pre-2002 reports that have no coordinates but name the parish
python3 -I $S query --dir <folder> --state LA --near 29.929,-90.409 --radius-mi 10 --county "St. Charles"
# One parish, all types, since 2010, with narratives
python3 -I $S query --dir <folder> --types all --state LA --county "St. Charles" --since 2010 --narrative
# One operator statewide, to CSV (every normalized field plus raw coordinates)
python3 -I $S query --dir <folder> --state LA --operator "NuStar" --csv out.csv
```

Options: `--types hl,gt,gd,lng,gravity,typer|all` (default `hl,gt`), `--state` (also matches `OFFSHORE_STATE_ABBREVIATION`, since many Louisiana reports are in state waters with no onshore state), `--county` (folds `ST.`/`SAINT`/`… PARISH`), `--operator` (substring), `--near LAT,LON --radius-mi N`, `--since/--until YEAR`, `--narrative`, `--csv PATH` or `--json`. The table prints one block per report (date, type, operator, report number, location, distance, pipeline/facility name, commodity, cause, deaths, injuries, property damage, ignition/explosion, release volume) and ends with the source files, their build dates, and any requested files that weren't on disk.

### Reading the results

- **Coordinates by era.** 2010+ reports carry decimal coordinates (`coords=reported`). 2002–09 reports were free text (DMS, decimal minutes, missing west signs, swapped pairs, UTM, packed digits). The script converts what it can read unambiguously (`coords=parsed`) and leaves the rest null, with the original text in `lat_raw`/`lon_raw`. Reports from before 2002 have no coordinates. A radius search reports how many in-scope reports it skipped for lack of coordinates. Add `--county` to keep those on the parish match, which prints as "no coords (parish match)".
- **County spellings** vary inside a single file (`ST. CHARLES`, `ST CHARLES`, `ST. CHARLES PARISH`, `SAINT CHARLES`, plus trailing spaces and the occasional misspelling such as `VERMILLION`). `--county` folds the common forms. If a parish count looks low, run `--state LA --json` and check the `county` values.
- **Release units** print after each volume (`release_unit` in CSV/JSON). Hazardous liquid volumes are barrels, except on 2002–09 forms, where the filer chose barrels or gallons for each report. Gas volumes are thousand cubic feet (MCF). Before 2010, the pipeline/facility name is blank: that form's `PNAME` column is the person who prepared the report. Property damage (`PRPTY`) is in the dollars of the report year, not adjusted for inflation.
- **Cite** a report as PHMSA incident report number, operator, date, and the bulk file's name and build date.

### Initial reports through the National Response Center

Operators must report pipeline incidents and accidents to the National Response Center by telephone (49 CFR 191.5, 195.52). NRC posts each call in its yearly FOIA workbooks, including the PHMSA 48-hour updates. `bayou:csb-nrc-hazmat nrc --state LA --county "<parish>" --type PIPELINE [--company "<operator>"]` returns them with the caller's narrative, and updates are flagged `update of <SEQNOS>`. NRC data is the operator's initial report, so use PHMSA's incident records for final figures.

For a line on the coast or offshore, `bayou:noaa-slick-reports` lists possible oil slicks NOAA analysts saw in satellite images near it, and any NRC report they tied to one.

### Current NPMS mapping (user-solved CAPTCHA)

The BTS layers in Source 1 date from 2020. For current NPMS lines, operator contacts or a county view, the user opens `https://pvnpms.phmsa.dot.gov/PublicViewer/` in their own browser and solves the reCAPTCHA. Claude can then read what the user's tab shows, but never solves the CAPTCHA and never sends WebFetch to the viewer.

---

## Source 3: PHMSA PRIMIS — Enforcement Actions

PRIMIS (primis.phmsa.dot.gov) is the Pipeline Safety Stakeholder Communications system. It tracks enforcement actions, compliance orders, and penalty assessments against pipeline operators.

```
WebFetch url="https://primis.phmsa.dot.gov/enforcement-data/" prompt="Search for enforcement actions against [OPERATOR_NAME]. List all actions found including: case number (CPF number), operator name, violation type, enforcement type (notice of probable violation, compliance order, civil penalty, etc.), penalty amount, and case status. Also note the date of each action."
```

For operator-specific detail:
```
WebFetch url="https://primis.phmsa.dot.gov/enforcement-data/comm/reports/operator/OperatorIL.html?opid=OPERATOR_ID" prompt="Extract the full operator information including: safety record, inspection history, incidents, compliance status, and any enforcement actions listed."
```

---

## Workflow for a facility proximity search

1. **Identify the bounding box** — use the facility coordinates to define ±0.75° (~50 mi) box
2. **Query all three BTS layers** — natural gas, HGL, crude oil — for pipelines in the box
3. **Deduplicate by operator** — note interstate vs. intrastate, commodity, and status
4. **Incident history**: run `phmsa_incidents.py query --near <site> --radius-mi <N> --county <parish>` against the bulk files (Source 2). For the key operators found, also query PRIMIS for enforcement actions
5. **Optional**: request geometry to compute closest approach distance to the facility

**Waterford Nuclear bounding box (50-mile radius)**:
- xmin = -91.5, ymin = 29.0, xmax = -89.5, ymax = 31.0 (WGS84)

---

## How to present results

### Pipeline table

| Operator | Type | Commodity | Status | Pipe Name (if avail.) |
|---|---|---|---|---|
| Tennessee Gas Pipeline | Interstate | Natural Gas | Operating | — |
| Gulf South Pipeline Co | Interstate | Natural Gas | Operating | — |
| Enterprise Products | — | HGL | Operating | Dixie |

- Flag **interstate gas pipelines** — these are subject to FERC jurisdiction and PHMSA federal inspection. Their certificate docket (CP), EIS, orders and intervenors are in FERC eLibrary: `bayou:ferc-elibrary search "<operator or project>"`, then `docket <CP..>`
- Note when a pipeline is within **1 mile** of the facility (high proximity risk)
- Separate by commodity: gas transmission (highest consequence if near facility), HGL, crude

### Incident/accident summary

- Table: Date | Operator | System | Cause | Injuries | Fatalities | Damage ($)
- Flag any incidents within 25 miles of the facility
- Note repeat incidents by the same operator

### Enforcement summary

- Flag operators with active or recent enforcement actions
- Note civil penalty amounts and compliance order status
- Link to PRIMIS case detail

### NPMS data caveat

The BTS geographic data is EIA-sourced as of January 2020. It covers **major transmission pipelines** (typically > 4" diameter on transmission systems) and may omit smaller gathering lines, recently constructed pipelines, and some intrastate lines not reported to EIA. The NPMS full dataset held by PHMSA is restricted to government agencies under post-9/11 security rules. For the most current mapping, the user opens the public viewer and solves its CAPTCHA (see "Access limits").

---

## Key reference URLs

- NPMS Public Viewer: `https://pvnpms.phmsa.dot.gov/PublicViewer/`
- PRIMIS Enforcement: `https://primis.phmsa.dot.gov/enforcement-data/`
- PHMSA Pipeline Safety Data: `https://www.phmsa.dot.gov/data-and-statistics/pipeline` (browser only)
- PHMSA bulk incident files: `https://www.phmsa.dot.gov/data-and-statistics/pipeline/distribution-transmission-gathering-lng-and-liquid-accident-and-incident-data` (browser only)
- BTS NatGas MapServer: `https://geo.dot.gov/server/rest/services/BTS/NaturalGas_Pipelines_US_202001/MapServer`
- BTS HGL MapServer: `https://geo.dot.gov/server/rest/services/BTS/HGL_Pipelines_US_202001/MapServer`
- BTS Crude Oil MapServer: `https://geo.dot.gov/server/rest/services/BTS/CrudeOil_Pipelines_US_202001/MapServer`

$ARGUMENTS
