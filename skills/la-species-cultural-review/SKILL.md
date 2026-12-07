---
name: la-species-cultural-review
description: Check Louisiana rare/threatened/endangered species tracking lists, draft an LDWF Wildlife Diversity project-review request, list the federally listed species NMFS and FWS map at a point (Section 7 consultation areas, IPaC, critical habitat) and IPaC's bald eagle and migratory-bird presence and breeding seasons, find surveyed colonial waterbird nesting colonies near a coastal site with nest counts and aerial imagery (Gulfwide Avian Colony Monitoring), list the Essential Fish Habitat (species, life stage, fishery council) and National Wetlands Inventory wetlands (Cowardin codes, and the date of the imagery they were mapped from) at and around a point for Magnuson-Stevens EFH consultation and Section 404 or coastal use review, screen the National Register and National Historic Landmarks near a site, list the tribes with a Section 106 interest in the parish, and take the Section 106 route for a federal undertaking (lead agency, draft consulting-party and ACHP requests) — the NEPA/ESA/Section 106 review bundle
allowed-tools: Bash, AskUserQuestion
metadata:
  freshness-cadence: "semiannual"
  freshness-watch: "LDWF tracking list and project-review contacts; IPaC location API (migbirds needs timeout 60; FWS says the API will require identifying headers or a key); NPS NRHP/NHL services; ACHP pages; heron-colony data"
  freshness-sources: "LDWF Rare Species and Natural Communities Tracking List | irregular | 2022 | -"
---

# Louisiana Species & Cultural Resource Review

Bundles the data sources typically needed for an ESA / NEPA / Section 106 review of a Louisiana project or facility: LDWF's statewide rare-species tracking lists, the LDWF Wildlife Diversity Program's formal project-review request process, the federal Services' own maps of listed species at a point (NMFS Section 7 consultation areas and FWS IPaC), surveyed colonial waterbird nesting colonies along the coast (Gulfwide Avian Colony Monitoring), NOAA Essential Fish Habitat and the USFWS National Wetlands Inventory at a point, the National Register of Historic Places (NRHP) via a live NPS spatial layer, and HUD's directory of tribes with a consultation interest in each parish.

**Correction to the original bookmark list**: the Louisiana Division of Historic Preservation's own historic-property database is unreachable (connection fails outright). Use the **NPS National Register of Historic Places ArcGIS layer** instead (Step 3 below) — it's the authoritative national dataset LDHP itself feeds into, live-verified, no key required. Also, LDWF's rare-species data is **not** organized as one PDF per parish as the bookmark description assumed — it's four statewide tracking-list PDFs (animals, plants, natural communities, combined) plus a formal data-request process for parcel-specific results.

## Parsing arguments

The user may provide:
- A **project location** (facility name, address, or lat/lon) — for the federal ESA check (Step 2b), the waterbird colony search (Step 2c) and the NRHP proximity search
- A **species or taxon** of interest — to check against the LDWF tracking lists
- A **parish** — for the tribal consultation list (Step 4)
- A **federal permit, licence or funding** (Corps file number, FERC docket, grant) and a requester — for the Section 106 route (Step 5)
- A request to **draft a Wildlife Diversity Project Review request** — this produces a ready-to-send letter/email, it does not submit anything automatically (LDWF requires a $30/quad fee and processes requests manually)

## Step 1: LDWF rare species and natural communities — statewide tracking lists

```bash
curl -s -L "https://www.wlf.louisiana.gov/assets/Conservation/Protecting_Wildlife_Diversity/Files/rare_animals_plants_natural_communities_tracking_list_2022.pdf" -o /tmp/la-rare-species-2022.pdf 2>/dev/null
pdftotext -layout /tmp/la-rare-species-2022.pdf - 2>/dev/null | rg -i "<search term>"
```

`pdftotext` comes from poppler (`brew install poppler` / `apt install poppler-utils`). If `command -v pdftotext` comes up empty (a non-interactive shell's `PATH` often omits Homebrew), probe `/opt/homebrew/bin`, `/usr/local/bin`, `/usr/bin` as fallbacks rather than hardcoding one prefix.

Individual lists (animals only, plants only, natural communities only) are also available at the same path with `rare_animals_tracking_list_2022.pdf` / `rare_plants_tracking_list_2022.pdf` / `rare_natural_communities_tracking_list_2022.pdf`. These lists are **statewide** — they show a species' state/global rarity rank and federal/state legal status (e.g. `G1`/`S1` = critically imperiled, `LE`/`LT` = federally listed endangered/threatened), not location-specific occurrences. Check the filename year against the live page (`wlf.louisiana.gov/page/rare-species-and-natural-communities-by-parish`) before using — LDWF updates this periodically and the 2022 vintage may be superseded.

**This tells you whether a species is tracked/listed at all — it does not tell you whether it occurs at a specific project site.** For a site-specific answer, LDWF requires the formal request in Step 2; there is no public API or downloadable occurrence database by location.

## Step 2: Draft (not submit) a Wildlife Diversity Project Review request

LDWF's Natural Heritage Program will check a project footprint against their occurrence database for a fee, but only via written request — draft this for the user to send, don't attempt to automate submission:

**Send to:** Carolyn Michon, Assistant Data Manager — `cmichon@wlf.la.gov`, or by mail to LDWF Wildlife Diversity Program, Attn: Carolyn Michon, 200 Dulles Drive, Lafayette, LA 70506.

**Required in the request:**
- Detailed project description
- Map of the exact project location and geographic extent — an Esri shapefile in NAD83 UTM Zone 15 is preferred; a Google Earth KMZ/KML or a USGS 7.5-minute quad map is also accepted
- Latitude/longitude and township/range/section, if known
- A question about known bald eagle nests within one-half mile of the footprint and any access road, line or pipeline (the 50 C.F.R. 22.280(b) distances; IPaC in Step 2b gives eagle presence, not nests)

**Fee:** $30 per USGS quad reviewed. LDWF returns an invoice plus a response letter with findings — turnaround is not published; state that plainly rather than guessing a number.

## Step 2b: Federal ESA location check — NMFS and FWS, always both

Steps 1–2 are state data. This step asks the two federal Services which listed species they map at a specific point. Run it at the coordinates where the effect happens (the outfall, the intake, the fill footprint), not the facility's mailing address; `bayou:cwa-watershed-context` and `bayou:epa-echo-search` return outfall coordinates for NPDES permits.

**The two Services split jurisdiction, so one answer never stands for the other.** A project on the Mississippi River can return nothing from NMFS and an endangered fish from FWS. Never report an NMFS null as "no listed species".

- **NMFS:** marine and tidal species — sea turtles in the water, giant manta ray, whales.
- **FWS:** freshwater and terrestrial species, sea turtles on nesting beaches, manatee, pallid sturgeon.
- **Gulf sturgeon is split by water type and, in estuaries, by which federal agency is acting** (68 FR 13370, 13400, March 19, 2003; 50 CFR 17.95(e) and 226.214):

| Water | Consulting Service |
|---|---|
| Riverine | FWS, always |
| Estuarine | FWS when the action agency is EPA, DOT, the Coast Guard or FEMA. NMFS for the Corps, DOD and every other agency |
| Marine | NMFS, always |
| Project spans both | FWS leads and coordinates with NMFS |

So the same estuarine outfall goes to FWS as an EPA/Clean Water Act discharge matter and to NMFS as a Corps §404 fill. Name the action agency before naming the Service.

### NMFS — Southeast Region Section 7 consultation areas

This is the data behind NMFS's [ESA Section 7 Mapper](https://noaa.maps.arcgis.com/apps/webappviewer/index.html?id=b184635835e34f4d904c6fb741cfb00d). Open ArcGIS service, no key. Layer `8` is a one-row-per-species summary; sweep it over several distances, because the answer usually changes within a few miles of a site and that distance is the finding.

```bash
LAT=29.9395
LON=-90.3105
NMFS="https://services2.arcgis.com/C8EMgrsFcRFL6LrL/arcgis/rest/services/SERO_S7CAs_v2b_for_NOAA_GeoPlatform/FeatureServer"

# Literal list, not a $VAR: zsh does not word-split unquoted variables in a for loop.
for MI in 0 1 3 5 10; do
  curl -s --get "${NMFS}/8/query" \
    --data-urlencode "geometry=${LON},${LAT}" \
    --data-urlencode "geometryType=esriGeometryPoint" \
    --data-urlencode "inSR=4326" \
    --data-urlencode "spatialRel=esriSpatialRelIntersects" \
    --data-urlencode "distance=${MI}" \
    --data-urlencode "units=esriSRUnit_StatuteMile" \
    --data-urlencode "outFields=SPNAME" \
    --data-urlencode "returnGeometry=false" \
    --data-urlencode "f=json" 2>/dev/null | MI=$MI python3 -c "
import json, os, sys
d = json.load(sys.stdin)
if 'error' in d:
    sys.exit('query failed: %s' % d['error'])
names = sorted({f['attributes']['SPNAME'] for f in d.get('features', [])})
print('%2s mi: %s' % (os.environ['MI'], ', '.join(names) or 'no NMFS consultation area'))
"
done
```

When a distance returns species, pull the detail from the per-group layers at that location (`0` whales, `1` conchs, `2` corals, `3` sharks/rays/sawfish, `4` sturgeon and grouper, `5` sea turtles, `9` river critical habitat drawn as polygons). Add the same `distance` and `units` parameters to query around a point that sits outside the polygon. This block reuses `LAT`, `LON` and `NMFS` from the one above:

```bash
for LAYER in 0 1 2 3 4 5 9; do
  curl -s --get "${NMFS}/${LAYER}/query" \
    --data-urlencode "geometry=${LON},${LAT}" \
    --data-urlencode "geometryType=esriGeometryPoint" \
    --data-urlencode "inSR=4326" \
    --data-urlencode "spatialRel=esriSpatialRelIntersects" \
    --data-urlencode "outFields=*" \
    --data-urlencode "returnGeometry=false" \
    --data-urlencode "f=json" 2>/dev/null | LAYER=$LAYER python3 -c "
import json, os, sys
d = json.load(sys.stdin)
if 'error' in d:
    sys.exit('layer %s query failed: %s' % (os.environ['LAYER'], d['error']))
if not d.get('features'):
    print('layer %s: no features' % os.environ['LAYER'])
for f in d.get('features', []):
    a = f['attributes']
    if 'CH_UNIT' in a:
        print('CRITICAL HABITAT | %s | %s | %s' % (a['SPNAME'], a['CH_UNIT'], a.get('CHSTATUS')))
        continue
    print('%s (%s) | %s | %s, %s | %s to %s | %s' % (
        a['SPNAME'], a.get('ESASTATUS'), a.get('LIFESTAGE'), a.get('BEHAVIOR'), a.get('ZONE'),
        a.get('SEASON1BEG'), a.get('SEASON1END'), a.get('FRCIT')))
    if a.get('NOTES'):
        print('    note:', a['NOTES'])
"
done
```

Each row is one species × life stage × behavior, so a species repeats. `SEASON1BEG`/`SEASON1END` are the months the consultation area applies (Gulf sturgeon overwintering is 10/01–04/30); `FRCIT` is the listing rule. Print `NOTES` in full: it is NMFS's own statement of the layer's limits and is quotable.

- **A hit means "NMFS would expect consultation here", not "the species is present".** The notes say the inshore polygons take in saltmarsh and uplands that are not habitat.
- **A null in fresh water means little for Gulf sturgeon.** The notes say the map covers only designated critical-habitat freshwater, is not the full freshwater range, and that FWS handles riverine consultations.
- **A Gulf sturgeon hit does not make NMFS the consulting Service.** The polygons cover estuarine water where the lead depends on the action agency (table above).
- **Region check.** Layer `6` is the Southeast Region service area. Query it with `returnCountOnly=true` when a result is empty: a count of 0 means the point belongs to another NMFS region, not that it is clear.
- **Critical habitat elsewhere.** NMFS's national layers are `maps.fisheries.noaa.gov/server/rest/services/All_NMFS_Critical_Habitat/MapServer/226` (polygons) and `/2` (lines), queried the same way.

### FWS — IPaC location API

IPaC is the system FWS's own official species lists come from. The API takes a polygon, not a point, so build a small box around the coordinates. No key.

```bash
LAT=29.9395
LON=-90.3105
HALF_MI=1   # half-width of the query box
IPAC_HDRS=()   # stays empty unless IPaC refuses anonymous requests; see "Identifying yourself to IPaC" below

LAT=$LAT LON=$LON HALF_MI=$HALF_MI python3 -c "
import json, math, os
lat, lon, half = (float(os.environ[k]) for k in ('LAT', 'LON', 'HALF_MI'))
dy = half / 69.0
dx = half / (69.0 * math.cos(math.radians(lat)))
ring = [(lon - dx, lat - dy), (lon + dx, lat - dy), (lon + dx, lat + dy), (lon - dx, lat + dy), (lon - dx, lat - dy)]
print(json.dumps({
    'projectLocationWKT': 'POLYGON((%s))' % ','.join('%.5f %.5f' % p for p in ring),
    'timeout': 5, 'apiVersion': '1.0.0',
    'includeOtherFwsResources': False, 'includeCrithabGeometry': False}))
" | curl -s -m 90 -X POST "https://ipac.ecosphere.fws.gov/location/api/resources" "${IPAC_HDRS[@]}" \
    -H "Content-Type: application/json" -d @- 2>/dev/null | python3 -c "
import json, sys
r = json.load(sys.stdin)['resources']
for p in sorted(r['populationsBySid'].values(), key=lambda p: p['population']['listingStatusName']):
    s = p['population']
    print('%s | %s | %s | %s | critical habitat in footprint: %s | %s' % (
        s.get('optionalCommonName'), s.get('optionalScientificName'), s['listingStatusName'],
        s['groupName'], p.get('crithabInFootprint'), s.get('speciesProfileUrl')))
print('critical habitat units:', [c.get('criticalHabitatName') or c for c in r.get('crithabs', [])] or 'none')
for o in r.get('fieldOffices', []):
    print('field office: %s, %s' % (o['officeName'], o['formattedPhone']))
"
```

- **IPaC is range-based.** It lists species whose mapped range overlaps the box, so it over-includes (wide-ranging species such as monarch and tricolored bat appear at sites with no particular habitat). It establishes which species the agency had to consider, not that they are at the site.
- **Proposed species count for less.** `Proposed Threatened`/`Proposed Endangered` species get a conference, not a consultation. Keep them in a separate line of the table.
- **This is not an official species list.** That is a dated letter generated from a logged-in IPaC project, and it is the document to look for in the permit file or request from the applicant.
- **Slow.** A response can take tens of seconds, so keep the box small and the curl timeout long. An empty reply is a timeout, not a null result.

#### Identifying yourself to IPaC (only once it is required)

Each IPaC reply carries a `warning` that requests "will soon" need a `From` header with an email address plus an `X-Organization` or `X-Project` header, and the API page says a key will follow (seen 2026-12-04). Until IPaC actually refuses a request, send no identifying headers: leave `IPAC_HDRS` empty.

If a reply stops being the usual JSON (a parse error, an HTTP 4xx, or a message about identification or a key), that is IPaC refusing anonymous requests, not a null result. Then:

1. Read `~/.claude/bayou-profile.md` with `Read`, and only that path. Take the "Data-service contact" email and project label from Core Identity; if there is no such line, fall back to the email in "Name and contact for filings". If the file or the email is missing, stop and say so.
2. **Ask the user before sending anything.** Name the exact email and label that would go to FWS, and send them only on a yes in this session. On a no, report that IPaC refused the request and that Step 2b is incomplete.
3. Use `X-Project`, never `X-Organization`, unless the profile names an organization the user files for. Never write the email into the skill, a script, a log or a report.

```bash
IPAC_FROM='<email from the profile>'      # set at run time only, after the user agrees
IPAC_PROJECT='<project label from the profile>'
IPAC_HDRS=(-H "From: $IPAC_FROM" -H "X-Project: $IPAC_PROJECT")
```

If IPaC moves to an API key, it goes in `~/.claude/bayou-credentials.md` like the plugin's other keys, not in the profile.

#### Eagles and other migratory birds (same API)

Bald eagles are not ESA-listed, so the call above (`includeOtherFwsResources: False`) leaves them out. Turning that flag on adds a `migbirds` list, but only if the request's own `timeout` (seconds IPaC waits on its other FWS services) is long enough: at `timeout: 5` the reply came back with `migbirdsQueried: false` and no birds; at 60 it returned 13 species at the example point (verified 2026-12-04). Even at 60 the bird service misses intermittently (2 of 4 runs that day): rerun up to twice, then report the migratory-bird check as unavailable, never as "no birds". The reply also grows from about 27 KB to about 140 KB.

```bash
[ -n "${IPAC_HDRS+set}" ] || IPAC_HDRS=()   # zsh turns an unset array into one empty argument
LAT=$LAT LON=$LON HALF_MI=$HALF_MI python3 -c "
import json, math, os
lat, lon, half = (float(os.environ[k]) for k in ('LAT', 'LON', 'HALF_MI'))
dy = half / 69.0
dx = half / (69.0 * math.cos(math.radians(lat)))
ring = [(lon - dx, lat - dy), (lon + dx, lat - dy), (lon + dx, lat + dy), (lon - dx, lat + dy), (lon - dx, lat - dy)]
print(json.dumps({
    'projectLocationWKT': 'POLYGON((%s))' % ','.join('%.5f %.5f' % p for p in ring),
    'timeout': 60, 'apiVersion': '1.0.0',
    'includeOtherFwsResources': True, 'includeCrithabGeometry': False}))
" | curl -s -m 240 -X POST "https://ipac.ecosphere.fws.gov/location/api/resources" "${IPAC_HDRS[@]}" \
    -H "Content-Type: application/json" -d @- 2>/dev/null | python3 -c "
import json, sys
r = json.load(sys.stdin)['resources']
if not r.get('migbirdsQueried'):
    sys.exit('migratory birds not queried: rerun (up to twice); this is not a null result')
for m in r['migbirds'] or []:
    s = m['phenologySpecies']
    season = '%s to %s' % (m['optionalBreedsFrom'][5:10], m['optionalBreedsTo'][5:10]) if m.get('optionalBreedsFrom') else 'not breeding here'
    peak = max((w['aggProbability'] for w in s['weeklyData']), default=0)
    print('%s | %s | breeding (MM-DD) %s | peak weekly aggProbability %s' % (s['commonName'], m['level']['name'], season, peak))
"
```

- **Bald Eagle appears as `NON_BCC_VULNERABLE`** (in the population table, "Resolved Taxon"). Keep it out of the ESA table; its hook is the eagle act (`public-comment/references/federal-hooks.md`, BGEPA entry).
- **Breeding dates carry a placeholder year (1972).** Read month and day only. The eagle season can wrap the year (Sept. 1 to July 31 at the example point).
- **Weekly `aggProbability` is presence in the area, not nesting.** The API doesn't document its scale (values seen run 5–10), so report it as IPaC's number, not a percentage. IPaC has no nest locations. Ask LDWF (Step 2) and the FWS field office.
- **Don't print `optionalPopulationDescription` for the eagle.** It describes the Sonoran Desert population, not Louisiana's.
- **Range and survey based, like the species list.** The other rows are Birds of Conservation Concern; they support MBTA-style facts (see Step 2c), not a take claim.

### What Step 2b does and does not establish

- **Section 7 needs a federal action.** A Corps §404/§10 permit or federal funding is one. An LDEQ-issued LPDES permit is a state action; the federal role there is EPA's oversight of the state program, so check the fact sheet for whether either Service was sent the draft rather than asserting a consultation duty.
- **A null rules out a species argument only for that Service at that location.** Effects travel: check the outfall, the intake, and the downstream or down-gradient waters, and say which points were checked.
- **Ask the Service.** NMFS's Southeast Regional Office and the FWS Louisiana Ecological Services Field Office (Lafayette, (337) 291-3100) both answer written questions about whether a permit reached them. A reply that says "not ours, it is the other Service's" is a finding about who should have reviewed it.

## Step 2c: Colonial waterbird nesting colonies (Gulfwide Avian Colony Monitoring)

Steps 1–2b cover listed species. The birds most often hit by coastal projects (brown pelican, terns, skimmers, gulls, herons, egrets, ibises, spoonbills) are mostly not ESA-listed, and nothing above places their colonies. This step does. The data is the Deepwater Horizon NRDA colonial waterbird aerial survey, run by The Water Institute and CPRA (portal: `qrco.de/avianmonitor`), published on the AWS Open Data bucket `s3://twi-aviandata` with no credentials and no rate limits.

Use it for **coastal** projects: LNG terminals, port and launch-site construction, dredging and spoil placement, pipeline crossings of the bays, and Class VI wells in the coastal zone. It does little for the inland Mississippi River industrial corridor (see the limits below).

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/la-species-cultural-review/avian_colonies.py" --lat 29.58 --lon -92.35 --radius-mi 15
python3 "${CLAUDE_PLUGIN_ROOT}/skills/la-species-cultural-review/avian_colonies.py" --lat 29.58 --lon -92.35 --radius-mi 30 --photos 2 --imagery
python3 "${CLAUDE_PLUGIN_ROOT}/skills/la-species-cultural-review/avian_colonies.py" --lat 29.58 --lon -92.35 --json > colonies.json
```

On first run it downloads five small source tables, about 2.5 MB in total, into `~/.cache/bayou/avian-colonies/` and refreshes them after 90 days (`--refresh` forces it). It reports each colony inside the radius plus the `--nearest` N colonies outside it (default 3). For each one it gives the distance, nests by survey year, and peak nests by species with the peak year. `--photos N` adds the best dotted screenshot and source photo URLs for each year. `--imagery` lists the 2024 TIFs without downloading them and also finds 2024 colony folders that are absent from the counted data, locating each from its first frame's world file. That listing takes 20–30 s.

**Nest counts come from the program's curated table, never from summing photo rows.** The 2010–2021 figures are `tblColonyTotals2010-2021MayJune_Combined`, which the ReadMe calls the "final and best estimates". Summing `total_nests` across photos double-counts overlapping frames and ignores the `BestForBPE` selection and the May+June combining. The 2022–2023 summary lists May and June surveys separately, and the script keeps the larger of the two per species, which is a floor rather than the program's own estimate. The program's breeding population estimate is **2 × nests**; quote it as theirs, uncorrected for detection.

### Limits

- **Coverage is the colonies the program flies, not every rookery.** All 190 Louisiana colonies lie between 28.94° and 30.15° N on the coast and barrier islands. Inland heronries and egret rookeries (swamp, chenier ridges, the river parishes) are not surveyed. Never report "no colonies nearby" from a null; report "no surveyed colony within N miles" and name the nearest one.
- **Gaps between survey years.** Counts exist for 2010–2013, 2015, 2018, 2021 and (Louisiana only) 2022–2023. 2024 is imagery that has not been counted. Many colonies were flown only once (e.g. the "Louisiana West" sites, 2010 only). State the last year counted beside every number.
- **A zero is a survey result for that date.** Colonies move between years, so a zero after nesting years is a finding about that year, not proof the site is abandoned.
- **Most of these species are not ESA-listed.** The arguments run through the Migratory Bird Treaty Act, the NEPA affected-environment and cumulative-effects analysis, Louisiana coastal use guidelines, and the LDWF review in Step 2. In Louisiana the MBTA does not reach incidental take (*CITGO*, 5th Cir. 2015), and Interior's M-37085 (2025) agrees (verified 2026-12-04); see `public-comment/references/federal-hooks.md`, "Endangered species and migratory birds", and recheck it before relying on either. Name the colonies found here in the Step 2 LDWF request.
- **Restoration conflict.** These colonies were monitored under Deepwater Horizon restoration, and several (for example Queen Bess Island) were rebuilt with restoration funds. Cross-check `bayou:cpra-master-plan` for restoration projects at or near a colony; "the permit degrades a publicly funded restoration" is often the stronger argument.

### Imagery (only when it goes in the report or gets analyzed)

The tables carry the findings. Fetch imagery only to put a photo in a comment or exhibit, or to analyze the ground (shoreline, vegetation, birds present in 2024). The `--photos` URLs for 2010–2023 point to JPGs of about 5–8 MB each plus dotted screenshots; download one or two with `curl -O`. 2024 has two kinds of file:

- **Frames** (`<date>_Cam<n>Card<n>_<num>.tif`, 30–55 MB): single oblique photos, LZW-compressed RGB, with a `.tfw` world file (EPSG:4326, about 2 cm pixels). The georeference is approximate: it places the frame, but it is not survey-grade.
- **Base Map mosaics** (`<colony>/Base Map/*_Georeferenced.tif`, 0.2–1.1 GB): georeferenced orthomosaics of a whole colony, tiled 128×128 with external `.ovr` overviews. One mosaic can cover two colonies; Bayou Platte Island South's sits in the North folder.

Don't download a mosaic whole. GDAL reads windows and overview levels over HTTP range requests:

```bash
KEY="avian_monitoring/high_resolution_photos/2024/Vermillion Bay/Bayou Platte Island North/Base Map/2024_BayouPlatteIslandNorthSouth_June_15_Cam3_Georeferenced.tif"
U="/vsicurl/https://twi-aviandata.s3.amazonaws.com/$(python3 -c 'import sys,urllib.parse;print(urllib.parse.quote(sys.argv[1]))' "$KEY")"
export GDAL_HTTP_MULTIRANGE=YES GDAL_HTTP_MERGE_CONSECUTIVE_RANGES=YES VSI_CACHE=TRUE

gdalinfo "$U" | rg 'Size is|Upper Left|Lower Right|Overviews'   # extent and overview sizes, ~10 s
# Whole-colony view: ask for an overview size exactly as gdalinfo lists it, ~10 s.
gdal_translate -q -b 1 -b 2 -b 3 -of JPEG -outsize 471 1717 "$U" overview.jpg
# Full-resolution clip of one area: -projwin ulx uly lrx lry in lon/lat, ~6 s.
gdal_translate -q -b 1 -b 2 -b 3 -of JPEG -projwin -91.8945 29.6215 -91.8930 29.6205 "$U" clip.jpg
# For analysis keep a GeoTIFF instead: -of GTiff -co COMPRESS=DEFLATE
```

- **Don't set `GDAL_DISABLE_READDIR_ON_OPEN=EMPTY_DIR`.** It hides the sibling `.ovr`, and GDAL then decimates the full-resolution file, which took more than 3 minutes for a 471-pixel overview of the 1 GB mosaic instead of 11 seconds.
- **Always pass `-b 1 -b 2 -b 3`.** Mosaics carry an alpha band, and a 4-band JPEG is read back as CMYK.
- `gdal_translate` and `gdalinfo` come from Homebrew `gdal`. Frames are small enough to download whole (`curl -O` on the URL-encoded key); `magick <frame>.tif -resize 1600x preview.jpg` makes a viewable copy.
- Before any bulk download (all frames for a colony can exceed 1 GB), give the total size from `--imagery` and confirm with the user.

## Step 2d: Essential Fish Habitat and NWI wetlands

A federal permit or funding for work in tidal or estuarine water (a Corps Section 10/404 permit,
dredging, an outfall, a barge fleet, a pipeline crossing) triggers an EFH consultation with NMFS
under the Magnuson-Stevens Act. Wetlands under or beside the footprint drive Section 404 and the
coastal use permit. This step gives both at a point:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/la-species-cultural-review/wetlands_efh.py" --lat 29.9344 --lon -90.3561
python3 "${CLAUDE_PLUGIN_ROOT}/skills/la-species-cultural-review/wetlands_efh.py" --lat 29.9344 --lon -90.3561 --efh-radius-mi 2 --nwi-radius-mi 1 --json
python3 "${CLAUDE_PLUGIN_ROOT}/skills/la-species-cultural-review/wetlands_efh.py" --lat 29.9344 --lon -90.3561 --only nwi
```

- **EFH** comes from NOAA's EFH Mapper layer (`services2.arcgis.com/C8EMgrsFcRFL6LrL/.../EFH/FeatureServer/0`,
  NOAA-owned). The script lists each fishery management plan or species with its life stage and council, at
  the point and separately within the radius (default 1 mi). A facility point on the bank often falls just
  landward of the near-shore EFH polygons it discharges or dredges into, so read both lists. At the IMTT and
  GNOTS Luling site (river mile 120.5), EFH at the point is red drum, shrimp, reef fish and coastal migratory
  pelagics, all Gulf Council plans.
- **NWI** comes from the USFWS Wetlands MapServer (`fwspublicservices.wim.usgs.gov/wetlandsmapservice`). It
  gives the polygon at the point, then every polygon touching the radius (default 0.5 mi), grouped by
  Cowardin code. It also gives the mapping project, imagery date and scale from the NWI `Data_Source`
  service.

Limits, to repeat in any write-up:

- **NWI is often decades old here.** Lake Cataouatche and Luling are mapped from November 1988 color-infrared
  imagery at 1:65,000. On a coast that has lost this much land since then, a 1988 polygon is a historical
  record, not today's shoreline. State the imagery year beside every NWI finding.
- **NWI is not a jurisdictional determination.** Use it to test the applicant's delineation (permit-analysis
  `WET-001`, `WET-002`), not to replace it. The `ACRES` figure is the whole polygon's area, not the part
  inside the radius or the footprint.
- **EFH extents are approximate.** NOAA's own caveat says the near-shore and upstream limits follow coastline
  and habitat data and "may not reflect" where EFH applies (the source field is cut off mid-sentence). Inland
  river points (Baton Rouge) return nothing, which is the layer's upstream limit, not an NMFS determination.
  When the answer matters, ask the NMFS Habitat Conservation Division (Baton Rouge office) whether it treats
  the site as EFH.
- **Who fishes there is a separate check.** `bayou:la-fisheries` gives oyster leases, seed grounds, harvest areas,
  advisories and vessel counts. The consultation rules are in `skills/public-comment/references/federal-hooks.md`.
- **HAPC is not checked.** The layer holds EFH extents only; Habitat Areas of Particular Concern are separate.
- Exit 4 means a check was out of coverage: the point is outside U.S. waters, or no NWI mapping project covers it (offshore). Report that as "not mapped", never as "no wetlands".
- Exit 2 means EFH or NWI failed and was not checked. A failed imagery-date lookup still prints the wetlands,
  with the date marked failed.

## Step 3: National Register of Historic Places and National Historic Landmarks

Run the script first. It queries both NRHP layers, merges them by NRIS reference number, measures to the
nearest polygon edge, flags National Historic Landmarks (`Is_NHL = 'X'`), searches a wider radius for NHLs
only, and runs Step 4 for the parish at the point:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/la-species-cultural-review/section106.py" --lat 30.03 --lon -90.67
python3 "${CLAUDE_PLUGIN_ROOT}/skills/la-species-cultural-review/section106.py" --lat 30.03 --lon -90.67 --radius-mi 5 --nhl-radius-mi 15 --json
python3 "${CLAUDE_PLUGIN_ROOT}/skills/la-species-cultural-review/section106.py" --lat 30.03 --lon -90.67 --only nrhp
```

- **Query both layers, always.** Some properties exist only as polygons: Evergreen Plantation (NHL, St. John
  the Baptist) and Homeplace Plantation House (NHL, St. Charles) have no point record, so a point-only search
  misses the two NHLs nearest to Wallace and to the Esperanza site. The script marks them "polygon only".
- **NHLs carry a stronger duty.** 54 U.S.C. 306107 (§ 110(f)) and 36 C.F.R. 800.10: minimize harm "to the
  maximum extent possible", bring in the ACHP and notify the Secretary. List every NHL within the wider radius
  even when it is outside the APE the agency drew; setting and visual effects reach further than fill.
  There is no separate NPS NHL service (checked 2026-11-17: `cultural_resources` holds only `nrhp_locations`).
- **Distances are from the point given.** For a site of any size they overstate separation; for a footprint,
  build it with `bayou:parish-assessor-gis` and measure edge to edge with `bayou:geo-distance`.
- The parish comes from the Census geocoder (`geocoding.geo.census.gov`); pass `--parish-fips` to skip it.
- Exit 2 means a source failed and was not checked. Never report it as "no historic properties".

The raw query, for a property-level look or another layer field:

```bash
LAT=29.9976
LON=-90.4113
RADIUS_MI=5

curl -s --get "https://mapservices.nps.gov/arcgis/rest/services/cultural_resources/nrhp_locations/MapServer/0/query" \
  --data-urlencode "geometry=${LON},${LAT}" \
  --data-urlencode "geometryType=esriGeometryPoint" \
  --data-urlencode "inSR=4326" \
  --data-urlencode "spatialRel=esriSpatialRelIntersects" \
  --data-urlencode "distance=${RADIUS_MI}" \
  --data-urlencode "units=esriSRUnit_StatuteMile" \
  --data-urlencode "outFields=RESNAME,Address,City,County,State,NRIS_Refnum,CertDate,STATUS,MultiName,NARA_URL" \
  --data-urlencode "returnGeometry=false" \
  --data-urlencode "f=json" 2>/dev/null | python3 -m json.tool
```

Layer `0` is points (individual listed properties); layer `1` (same base URL, `/1/query`) is polygon boundaries for historic districts — query it the same way if a district-level footprint matters more than point locations. `NRIS_Refnum` is the National Register reference number; `NARA_URL` links to the original nomination documents in the National Archives catalog — pull that for the actual nomination narrative if a specific property's significance matters to the argument. `STATUS` is almost always `Listed`; watch for `Removed` (delisted) if it appears.

This dataset is derived from NRIS point coordinates that NPS itself flags as approximate (`BND_TYPE: "Arbitrary point"`, accuracy `+/- 12 meters` at best, sometimes much worse for older/rural listings) — treat proximity results as indicative, not survey-grade, and note this caveat when a result is borderline (e.g. right at the edge of the search radius).

## Step 4: Tribes with a consultation interest in the parish (HUD TDAT)

HUD's Tribal Directory Assessment Tool lists the federally recognized tribes that have told HUD they have a current or ancestral interest in a county or parish, with a contact for each. The web app at `egis.hud.gov/TDAT/` is backed by an open ArcGIS service; table `3` (`TRIBE_CONTACT_COUNTY_VW`) joins tribe, contact, and parish. No key.

```bash
PARISH="St. James"   # no "Parish" suffix; or filter on GEOID (5-digit FIPS, e.g. 22093)

curl -s --get "https://egis.hud.gov/arcgis/rest/services/tdat/TDAT/MapServer/3/query" \
  --data-urlencode "where=STATE_NAME='Louisiana' AND COUNTY_NAME='${PARISH}'" \
  --data-urlencode "outFields=*" \
  --data-urlencode "f=json" 2>/dev/null | python3 -c "
import json, sys, datetime
from collections import defaultdict
rows = [f['attributes'] for f in json.load(sys.stdin).get('features', [])]
tribes = defaultdict(list)
for r in rows:
    tribes[r['TRIBAL_NAME']].append(r)
day = lambda ms: datetime.date.fromtimestamp(ms / 1000).isoformat() if ms else 'unknown'
for name in sorted(tribes):
    print(name)
    # The THPO is the Section 106 contact; the tribal leader is the fallback.
    # An acting THPO carries THPO='N', so the title is checked too.
    is_thpo = lambda c: c.get('THPO') == 'Y' or 'THPO' in (c.get('TITLE') or '')
    for c in sorted(tribes[name], key=lambda c: not is_thpo(c)):
        prefs = {k: v for k, v in c.items() if k.startswith('CNSLTTN_') and v not in (None, '') and not k.endswith('DTTM')}
        print('  %s %s, %s | %s | %s | THPO=%s | contact updated %s' % (
            c.get('FIRST_NAME') or '', c.get('LAST_NAME') or '', c.get('TITLE') or '',
            c.get('EMAIL') or '', c.get('WORK_PHONE') or '', c.get('THPO') or '?',
            day(c.get('CNTCT_LAST_UPD_DTTM'))))
        if prefs:
            print('    consultation preferences:', prefs)
"
```

Rows are one per *contact*, so a tribe appears once for its THPO and again for its chairman or chief; the same person is sometimes listed twice, and a superseded leader can linger beside the current one. An apostrophe in a parish name is doubled in the `where` clause. `CNSLTTN_*` columns hold the tribe's stated consultation preferences (how to be contacted, project types it does not need to see); they are empty for most Louisiana rows. The `CNTCT_LAST_UPD_DTTM` date matters: several Louisiana contacts were last updated in 2023, so confirm the name against the tribe's own website before a letter cites it.

`section106.py` runs this query by parish FIPS and collapses duplicate contacts.

Limits to state when presenting this:
- It is HUD's directory, built for HUD-assisted projects. For a Corps permit or another federal action, the lead agency keeps its own consultation list, and that list controls. Use TDAT to ask *whether these tribes were consulted*, not to assert who must be.
- It covers federally recognized tribes only. A federally recognized tribe that asks in writing to be a consulting party "shall be one" (36 C.F.R. 800.3(f)(2)). State-recognized tribes with ties to the coastal parishes (for example the United Houma Nation and the Pointe-au-Chien Indian Tribe) are absent from TDAT and are not an "Indian tribe" under 800.16(m). They can ask to be consulting parties under 800.2(c)(5), and the agency decides (800.3(f)(3)).
- Section 106 applies only where there is a federal undertaking (a Corps permit, federal funding). A state-only LDEQ permit does not trigger it.

<!-- tribal-context hand-off: state-recognized tribes, Census SDTSAs and the notification packet are added
here by the `tribal-context` skill when it is built. Add below this line; don't rewrite the limits above. -->

**State-recognized tribes, Census tribal areas and notice:** run `bayou:tribal-context` (`tribal_context.py screen
--lat --lon`). It adds the eleven state-recognized tribes from the Governor's Office of Indian Affairs, the Census
reservations, trust land and State Designated Tribal Statistical Areas at or near the site, ACS population, and each
tribe's basis for being listed, and it drafts (never sends) a per-tribe notification packet. A tribe that wants to be a
consulting party writes its own request; the 5b request is for a requester speaking for itself.

## Step 5: The Section 106 route (federal undertakings only)

Steps 3–4 say which historic properties and tribes are near. This step turns that into participation. The
authorities are in `public-comment/references/federal-hooks.md` ("Section 106"); the argument is the
`section-106` posture in `public-comment`. Section 106 is procedural: it makes the agency take effects into
account and give the ACHP a chance to comment. It can't by itself make the agency deny a permit.

### 5a. Is there an undertaking, and whose?

| Federal hook | Lead agency | Its Section 106 procedure |
|---|---|---|
| Corps § 404 / § 10 individual permit, § 408 permission | Corps district (MVN for south Louisiana) | 33 C.F.R. 325 Appendix C, read beside Part 800 |
| Nationwide or regional general permit | Corps district | Appendix C ¶12–13: a pre-construction notification can be suspended for a historic property |
| LNG terminal, interstate gas pipeline | FERC | Part 800; records in the FERC docket (Presenting results, item 8) |
| Deepwater port | MARAD / USCG | Part 800 (`federal-register-search` follows the docket) |
| Federal grant, loan or guarantee (HUD CDBG-DR, DOE loan, EDA, USDA) | the funding agency | Part 800; HUD's TDAT list is the one that controls for HUD money |
| FAA launch-site licence | FAA | Part 800 |

Not undertakings: an LDEQ permit, a coastal use permit by itself, a parish rezoning, a state (LED) grant. A
Corps jurisdictional determination authorizes no work, and Appendix C defines the undertaking as "the work,
structure or discharge that requires a Department of the Army permit" (¶1.f); don't call a JD an undertaking.
When there is no undertaking yet, say so, name the likely trigger (for example, a Corps public notice for fill
in the wetlands a JD mapped), and offer the pre-application letter in 5b. MVN notices can't be fetched by script
(they return 403); the user checks the MVN public-notice page or `usace-408-permits`.

### 5b. Draft (never send) a consulting-party request

Written in the requester's own name: the person, family, descendant group, tribe, church or organization asking.
Never write it as Joseph or Bayou Blockade speaking for a descendant community (`references/community-information.md`).
Mark it **DRAFT ONLY — NOT SENT**; leave names, addresses and the requester's interest as placeholders unless
the user supplied them.

- **To:** the agency official named in the public notice (for MVN, the project manager and the file number).
  **Copy:** the SHPO (Louisiana Division of Historic Preservation, `section106@crt.la.gov`, SHPO Carrie
  Broussard, P.O. Box 44247, Baton Rouge, LA 70804-4241; page checked 2026-11-17), because the SHPO advises the
  agency on who should consult (800.3(f)(3); ACHP Citizen's Guide p. 16).
- **Ask:** to be a consulting party under 36 C.F.R. 800.2(c)(5) and 800.3(f)(3) (for a Corps permit, cite
  Appendix C ¶4.a, which sends notices to "interested citizens", and ¶5.e, which lists who the Corps may consult).
- **Show demonstrated interest** in the regulation's three terms: legal relation (owns or neighbours an affected
  property), economic relation, or "concern with the undertaking's effects on historic properties" (descent from
  people buried or enslaved there, a congregation's cemetery, a society's documented work). One paragraph, facts only.
- **Name the properties** from Step 3 by NRIS number, with the NHLs first, and any undesignated place the requester
  knows of (a cemetery, a church, a freedom-colony site). Describe sensitive locations without coordinates
  (54 U.S.C. 307103; Appendix C ¶4.c).
- **Ask for documents:** the APE (or Corps permit area) and how it was drawn; the identification effort and survey
  reports (800.4(b)(1), "a reasonable and good faith effort"); SHPO correspondence; the tribes invited.
- **Ask for notice** of every finding, so the requester can object in writing within the 30 days of 800.4(d) or
  800.5(c). Only a consulting party's objection triggers 800.5(c)(2).

Pre-application (no notice yet): send the same letter to the Corps district's regulatory branch and SHPO, citing
Appendix C ¶2.e ("encourage the consideration of historic properties at the earliest practical time") and asking to
be told when an application is received.

### 5c. Ask the ACHP in

When the agency refuses consulting-party status, skips the public, draws the permit area to exclude a known
property, or an NHL is involved: draft a letter to the ACHP (`https://www.achp.gov/contact`; the e106 form is for agencies) naming
the agency, the project, the properties, the concern, and which Appendix A criterion applies (national significance,
foreclosure or anticipatory demolition, substantial controversy, consulting-party dispute, tribal concern). The ACHP
can review a denial of consulting-party status and advise; the agency still decides. Active ACHP cases are mapped at
`https://www.achp.gov/protecting-historic-properties/active-section-106-case-map`.

### 5d. Records

- **SHPO:** the project's Section 106 file (submittal, SHPO response letters). A Public Records Act request via
  `bayou:la-public-records-request`.
- **Division of Archaeology:** site-file check and the survey report by name, as in `unmarked-burial-screen` Step 5.
  Site locations will be withheld; ask for the finding and the report's conclusions.
- **Corps:** the cultural-resources part of the administrative record by FOIA, if not posted.
- **Premature work:** if clearing or fill shows up before the application (`satellite-imagery` time series against
  the application date), ask the agency to make the § 110(k) anticipatory-demolition determination (54 U.S.C. 306113,
  800.9(c)). Present the dates, not a conclusion about intent.

### 5e. National Trust listing

The National Trust's 11 Most Endangered list put the West Bank of St. John the Baptist on the map in 2023, before
Greenfield quit (2024-08-06). The nomination page was not found this session (`savingplaces.org/11-most-endangered`
returns 404); search savingplaces.org for the current call for nominations before suggesting it.

**Dead end:** an ArcGIS Online copy of the same table (`services.arcgis.com/VTyQ9soqVukalItT/.../TDAT_AGOL/FeatureServer/1`) answers queries but was last edited in January 2022. Use the `egis.hud.gov` service.

---

## Presenting the results

1. **Species check**: state plainly whether this was a tracking-list lookup (general listing status) or an actual site-specific LDWF review (Step 2, requires the formal request) — don't imply the tracking list alone confirms presence/absence at a site.
2. **Federal ESA table** (Step 2b): Species | Status | Service (NMFS/FWS) | At the point, or nearest distance | Season / life stage | Critical habitat. State the coordinates queried, list proposed species separately, and never merge the two Services' results into one "none found".
   **Eagles and migratory birds** (Step 2b, IPaC `migbirds`), a separate table, never merged into the ESA table: Species | IPaC level | Breeding season (month and day) | Peak weekly `aggProbability`. Put Bald Eagle first, and say that IPaC shows presence, not nests.
3. **Waterbird colony table** (Step 2c): Colony | Distance (mi) | Last year counted | Nests that year | Peak nests (species, year). State the radius and coordinates, name the nearest surveyed colony when none is inside the radius, and repeat the coverage limit (surveyed coastal colonies only). Embed or link a photo only when it supports a specific point.
4. **EFH and wetlands** (Step 2d): EFH table: FMP or species | Life stage | Council | At the point or within N mi. NWI table: Cowardin code | Wetland type | Polygons | Whole-polygon acres. Under the tables give the imagery year, and say that NWI is not a delineation and that HAPC was not checked.
5. **NRHP table**: Property Name | Type | City | Parish | NRIS Ref # | Listed | Distance (mi, to edge) | NHL | Status | link. NHLs first, then the rest by distance. State both radii.
   **Section 106 route** (Step 5): federal undertaking (or "none yet" and the likely trigger) | lead agency | its procedure | drafts prepared (all DRAFT ONLY). Say plainly that Section 106 is procedural.
6. If drafting the LDWF request letter: present it as ready-to-send text, and flag the $30/quad fee and the need for the user to actually send it (no auto-submission).
7. **Tribal consultation list** (Step 4): Tribe | Section 106 contact | Email / phone | Contact last updated, followed by the three limits listed in that step. For state-recognized tribes and each tribe's basis, present `tribal-context`'s tribe table beside it.
8. For a FERC-jurisdictional project (LNG terminal, interstate gas pipeline), FERC is the lead federal agency for ESA Section 7 and NHPA Section 106. Its EIS, biological assessment, the Services' opinions and the SHPO and tribal correspondence are in the FERC docket (`bayou:ferc-elibrary eis <docket>`; `search "Biological Opinion" --docket <docket>` and `search "Section 106" --docket <docket>` search descriptions). Compare them with what Steps 2b–4 find.
9. State retrieval date for the LDWF PDF, the NMFS and IPaC queries (including the IPaC migratory-bird query), the avian colony tables, the EFH and NWI queries, the NPS query, and the TDAT query.

### Citation format

> **National Register of Historic Places**, NRIS Ref. 73002132, "Destrehan Plantation," Destrehan, St. Charles Parish, LA, listed 03/20/1973, source: [NPS Cultural Resources GIS](https://mapservices.nps.gov/arcgis/rest/services/cultural_resources/nrhp_locations/MapServer) (retrieved 2026-07-21).
>
> **NMFS Section 7 consultation areas**: no NMFS consultation area at 29.9395, -90.3105 or within 3 miles; Gulf sturgeon and green, Kemp's ridley and loggerhead sea turtle areas begin within 5 miles. Source: [NOAA Fisheries Southeast Region ESA Section 7 Mapper](https://noaa.maps.arcgis.com/apps/webappviewer/index.html?id=b184635835e34f4d904c6fb741cfb00d) (retrieved 2026-10-13).
>
> **FWS IPaC**: pallid sturgeon (endangered), Gulf sturgeon and West Indian manatee (threatened) have ranges overlapping a 2-mile box centered on 29.9395, -90.3105; no critical habitat. Source: [USFWS IPaC](https://ipac.ecosphere.fws.gov/) location API (retrieved 2026-10-13). Range-based screen, not an official species list.
>
> **Gulfwide Avian Colony Monitoring**: Bayou Platte Island South, 27.6 mi from 29.58, -92.35, held 1,616 nests in 2013 (gull-billed tern 611, black skimmer 518, Forster's tern 355) and 49 in 2021, the last year counted. Source: The Water Institute and CPRA, colonial waterbird colony totals 2010–2021, [s3://twi-aviandata](https://twi-aviandata.s3.amazonaws.com/index.html) (retrieved 2026-10-16). Surveyed coastal colonies only.
>
> **NOAA Essential Fish Habitat**: red drum, shrimp, reef fish and coastal migratory pelagics (all life stages, Gulf of Mexico Fishery Management Council) are mapped at 29.9344, -90.3561. Source: [NOAA EFH Mapper data](https://www.habitat.noaa.gov/apps/efhmapper/) (retrieved 2026-10-23). Mapped extents are approximate; HAPC not checked.
>
> **USFWS National Wetlands Inventory**: the point lies in polygon R2UBH (riverine, lower perennial, permanently flooded), with four PFO1A forested wetlands within 0.5 mi; mapped from November 1988 color-infrared imagery at 1:65,000 (project "Luling"). Source: [USFWS Wetlands Mapper](https://www.fws.gov/program/national-wetlands-inventory/wetlands-mapper) (retrieved 2026-10-23). Not a jurisdictional determination.
>
> **LDWF Rare Species and Natural Communities Tracking List** (2022), source: [LDWF Wildlife Diversity](https://www.wlf.louisiana.gov/page/rare-species-and-natural-communities-by-parish) (retrieved 2026-07-21).

$ARGUMENTS
