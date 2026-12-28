---
name: ejscreen-report
description: "Use for EJ indicators at a point, radius, ZIP or parish: EJScreen (mirror or EJAM buffer report), CDC SVI 2022, EJI 2024 and CEJST disadvantaged status, with demographics cross-checked against ECHO, and how far a tract's SVI or EJI rank could move within survey margins of error."
allowed-tools: Bash, AskUserQuestion
metadata:
  freshness-cadence: "quarterly"
  freshness-watch: "third-party ArcGIS mirrors of archived EJScreen and CEJST can disappear; EJI and SVI service URLs; ACS table endpoint on data.census.gov (undocumented) used by --intervals"
  freshness-sources: "EJScreen | final | v2.32 (archived) | -; CEJST | final | v2.0 (Dec 2024, archived) | -; CDC/ATSDR EJI | 2y | 2024 | 2027-01; CDC/ATSDR SVI | 2y | 2022 | 2026-12"
---

# EJScreen Environmental Justice Report

EPA's official EJScreen tool (`ejscreen.epa.gov`) and its 2025 replacement (`screeningtool.geoplatform.gov`) are both **dead** — confirmed via DNS resolution failure (`curl` exit 6, "Could not resolve host") against both domains, while control domains (google.com, census.gov, api.census.gov) resolve fine from the same environment. This is a real decommission, not a local network restriction.

This skill instead queries the ArcGIS FeatureServer that actually backs EPA's own **Public Environmental Data Portal (PEDP)** EJScreen-replacement web app — found by reading that app's client-side `config.js`, which points at a community-hosted ArcGIS Online layer serving the real EJScreen v2.32 block-group dataset:

```
https://services2.arcgis.com/w4yiQqB14ZaAGzJq/arcgis/rest/services/EJScreen_US_Percentiles_Block_Group_gdb_V_2.32_(Parent)_view/FeatureServer/0/query
```

Verified live, no API key required. This is genuine EPA EJScreen v2.32 data (2023 vintage ACS/pollution inputs), not a reconstruction — but it is a third-party mirror of a dataset EPA itself no longer serves at an official URL, so **always disclose the source explicitly** as noted below; do not present it as if pulled from `ejscreen.epa.gov`.

## Parsing arguments

The user may provide:
- A **facility name/address** or **lat/lon** to center the report on
- A **radius** (default to 1 mile, matching EPA's original "Standard Report" methodology, if not specified)
- A request for a **specific indicator** only (e.g. "just PM2.5 and diesel PM near Shell Norco") vs. a full report

If only a facility name is given, resolve coordinates first (reuse `bayou:facility-coordinates` or the geocoding approach in `bayou:geo-distance`).

## Step 1: Point query — which block group(s) contain the location

```bash
LAT=29.9976
LON=-90.4113

curl -s --get "https://services2.arcgis.com/w4yiQqB14ZaAGzJq/arcgis/rest/services/EJScreen_US_Percentiles_Block_Group_gdb_V_2.32_(Parent)_view/FeatureServer/0/query" \
  --data-urlencode "geometry=${LON},${LAT}" \
  --data-urlencode "geometryType=esriGeometryPoint" \
  --data-urlencode "inSR=4326" \
  --data-urlencode "spatialRel=esriSpatialRelIntersects" \
  --data-urlencode "outFields=ID,STATE_NAME,CNTY_NAME,ACSTOTPOP,PEOPCOLORPCT,LOWINCPCT,LESSHSPCT,LINGISOPCT,UNEMPPCT,PM25,OZONE,DSLPM,PTRAF,PNPL,PRMP,PTSDF,UST,PWDIS,NO2,DEMOGIDX_2,P_PM25,P_OZONE,P_DSLPM,P_PTRAF,P_PNPL,P_PRMP,P_PTSDF,P_UST,P_PWDIS,P_NO2,P_DEMOGIDX_2" \
  --data-urlencode "returnGeometry=false" \
  --data-urlencode "f=json" 2>/dev/null | python3 -m json.tool
```

`ID` is the 12-digit Census block group FIPS. This gives the single block group the point falls inside — fine for "what does EJScreen say at this exact address" but not EPA's radius-based Standard Report methodology. (Note: the field is `LINGISOPCT`, not `LINGISPCT` — verified live 2026-07-21; a bad field name anywhere in `outFields` makes the whole query fail with a generic "Invalid query parameters" 400, not a per-field error, so double-check spelling against the field reference below if a query fails.)

## Step 2: Radius report via EJAM (preferred)

EPA's EJAM (Environmental Justice Analysis Multisite) tool is EJScreen's successor for buffer reports. EDGI runs a public instance as an API. It needs no key and does the radius aggregation server-side: it population-weights by **Census block** within the circle, which is EPA's own buffer method. Step 2b approximates that method with whole block groups.

```bash
LAT=29.99435
LON=-90.40726
MILES=1

curl -s -X POST -H 'Content-Type: application/json' \
  -d "{\"sites\":[{\"lat\":${LAT},\"lon\":${LON}}],\"buffer\":${MILES},\"scale\":\"blockgroup\",\"geometries\":false}" \
  "https://ejamapi-84652557241.us-central1.run.app/data" 2>/dev/null | python3 -c "
import sys, json
r = json.load(sys.stdin)
if not r:
    sys.exit('EJAM returned no result (empty response)')
r = r[0]
for k in ('radius.miles','pop','bgcount_near_site','blockcount_near_site',
          'pctmin','pctlowinc','Demog.Index','pctile.Demog.Index','state.pctile.Demog.Index',
          'pm','pctile.pm','state.pctile.pm','dpm','pctile.dpm','state.pctile.dpm',
          'o3','pctile.o3','proximity.rmp','pctile.proximity.rmp','proximity.tsdf','pctile.proximity.tsdf',
          'rsei','pctile.rsei','pctile.EJ.DISPARITY.dpm.eo','pctile.EJ.DISPARITY.rsei.eo',
          'count.NPL','count.TSDF','EJAM Report'):
    print(f'{k}: {r.get(k)}')
"
```

Verified live 2026-10-08 at Shell Norco (ECHO's center point, 1 mi): population 1,288.2, 85 blocks in 5 block groups, people of color 10%, low-income 37%, diesel PM at the 78th national and 85th state percentile, RMP proximity at the 99th.

What the response holds (683 keys per site):
- **Raw values** use EJAM's short names. `pctmin` and `pctlowinc` are fractions from 0 to 1. Other examples are `pm`, `dpm`, `o3`, `no2`, `rsei` and `proximity.rmp`/`.tsdf`/`.npl`/`.npdes`. `pop` is a block-weighted estimate, so it is not a whole number.
- **Percentiles** come in two forms: `pctile.<x>` is national and `state.pctile.<x>` is state, each 0–100. Use them the way you use `P_` fields from the ArcGIS mirror.
- **EJ indexes** are `pctile.EJ.DISPARITY.<x>.eo` and `.supp`, plus the `state.` variants. They are percentiles of the combined environmental-times-demographic index.
- **Ratios** are `ratio.to.avg.<x>` and `ratio.to.state.avg.<x>`, as multiples of the national or state average.
- **RSEI** is the `rsei` field, a modeled toxic-air score from TRI. The ArcGIS mirror has no equivalent. For actual reported releases, use `bayou:epa-tri-search`.
- `EJAM Report` is an HTML link to a PDF site report from `api.ejanalysis.com`. Attach the PDF to a filed comment.

Data vintage: EJAM uses the same EJScreen v2.32 environmental inputs as the ArcGIS mirror. Verified 2026-10-08 at 29.9976, −90.4113, inside block group 220890625002. At a 0.1-mile EJAM buffer, which lies within that one block group, `pctile.dpm` was 80, matching the mirror's `P_DSLPM` of 80. The mirror's `PM25` (8.3404) and `OZONE` (59.89) for that block group equal EJAM's 1-mile `pm` and `o3` there. Demographics differ, because EJAM weights by block and Step 2b by whole block group.

Gotchas (verified 2026-10-08):
- `buffer` is in miles and must be greater than 0. `0.01` returned `{}`, while `0.1` and up worked. For a single block group at a point, use Step 1.
- One request can take several seconds. Several `sites` in one POST come back as one row per site, in order, numbered by `ejam_uniq_id` from 1 (verified with two sites). Use that rather than looping. The snippet above prints only `r[0]`.
- This is an EDGI-hosted instance of EPA's EJAM code, not an EPA URL. Disclose it as such (see Presenting).

If EJAM is down or returns an error, fall back to Step 2b.

## Step 2b (fallback): Radius query against the ArcGIS mirror

The service accepts `distance`/`units` buffer parameters on the same point geometry:

```bash
curl -s --get "https://services2.arcgis.com/w4yiQqB14ZaAGzJq/arcgis/rest/services/EJScreen_US_Percentiles_Block_Group_gdb_V_2.32_(Parent)_view/FeatureServer/0/query" \
  --data-urlencode "geometry=${LON},${LAT}" \
  --data-urlencode "geometryType=esriGeometryPoint" \
  --data-urlencode "inSR=4326" \
  --data-urlencode "spatialRel=esriSpatialRelIntersects" \
  --data-urlencode "distance=1" \
  --data-urlencode "units=esriSRUnit_StatuteMile" \
  --data-urlencode "outFields=ID,STATE_NAME,CNTY_NAME,ACSTOTPOP,PEOPCOLORPCT,LOWINCPCT,PM25,DSLPM,PTSDF,PNPL,DEMOGIDX_2,P_PM25,P_DSLPM,P_PTSDF,P_PNPL,P_DEMOGIDX_2" \
  --data-urlencode "returnGeometry=false" \
  --data-urlencode "f=json" 2>/dev/null
```

This returns **every block group whose boundary intersects the buffer** — usually several. EPA's actual Standard Report does a population-weighted average across the block groups that fall inside (or are clipped by) the radius, using each block group's population as the weight. Approximate that here:

```bash
python3 -c "
import json

# Paste the 'features' list from the buffer query response
records = [
    # {'attributes': {'ID': '...', 'ACSTOTPOP': 1234, 'PM25': 9.1, 'P_PM25': 62, ...}},
]

fields = ['PEOPCOLORPCT','LOWINCPCT','PM25','DSLPM','PTSDF','PNPL','DEMOGIDX_2',
          'P_PM25','P_DSLPM','P_PTSDF','P_PNPL','P_DEMOGIDX_2']

total_pop = sum(r['attributes'].get('ACSTOTPOP') or 0 for r in records)
print(f'{len(records)} block groups intersecting buffer, total pop {total_pop}')
for f in fields:
    weighted = sum((r['attributes'].get(f) or 0) * (r['attributes'].get('ACSTOTPOP') or 0) for r in records)
    avg = weighted / total_pop if total_pop else None
    print(f'{f}: {avg:.1f}' if avg is not None else f'{f}: n/a')
"
```

When this fallback is used, state plainly that it is an **approximation** of EPA's exact buffer methodology (EPA's tools weight by the blocks inside the circle; this pulls whole intersecting block groups and population-weights them) — close enough for a fenceline-community argument, not exact enough to cite as an official EJScreen Standard Report figure.

Even when Step 2 ran, use this query to list the **per-block-group values**, not just the weighted average. A whole-block-group buffer can mix a small, heavily burdened fenceline pocket with larger low-burden neighborhoods, and the average hides the pocket (see the worked example in Step 3). To size the pocket itself,
`bayou:parish-assessor-gis receptors --footprint` counts occupied homes by distance band from
the property line (St. Charles, Ascension, St. James). Use it next to the block-group figures,
not instead of them.

## Step 3: Official-record corroboration via EPA ECHO

EJScreen's mirror is genuine EPA data, but it isn't hosted by EPA, and an agency or applicant can use that to dismiss it. For the **demographic** half of the report there is still an official, EPA-hosted source. ECHO's Detailed Facility Report (DFR) carries an ACS demographic profile for a 1-mile radius around each regulated facility. Use EJScreen to find areas of concern, then cite ECHO as the official record for the demographic facts.

Use this step whenever the report centers on a regulated facility. Get its FRS RegistryID from `bayou:epa-echo-search` or `bayou:epa-frs-crosswalk`.

```bash
REGISTRY_ID=110071940897   # Shell Norco refinery

curl -s "https://echodata.epa.gov/echo/dfr_rest_services.get_dfr?output=JSON&p_id=${REGISTRY_ID}" 2>/dev/null | python3 -c "
import sys, json
r = json.load(sys.stdin).get('Results', {})
if r.get('Error'):
    sys.exit(f'ECHO error: {r[\"Error\"]}')
# Newest vintage first; ECHO keeps the prior year alongside it.
for block in ('ACS2024Demographics', 'ACS2023Demographics'):
    d = r.get(block)
    if d:
        print(block)
        for k in ('Radius','CenterLatitude','CenterLongitude','ACSPopulation','PercentPeopleOfColor',
                  'PercentBelowLowIncomeLevel','PercentBelowPovertyLevel','AfricanAmerican','HispanicOrigin',
                  'Minors','Seniors','Less9thGrade','Grades9to12','IncomeLess15k'):
            print(f'  {k}: {d.get(k)}')
        break
else:
    print('No ACS demographics block in DFR')
"
```

What ECHO gives you, and what it doesn't (verified live 2026-10-07):
- **The radius is fixed at 1 mile.** `p_radius`, `p_dist`, and `radius` are silently ignored. For 3- or 5-mile radii, EJScreen is the only source.
- **It is anchored to the facility.** It centers on ECHO's own facility coordinate (`CenterLatitude`/`CenterLongitude`, usually the entrance point), not on an arbitrary lat/lon. For a proposed site that has no RegistryID yet, EJScreen is the only source.
- **It has raw counts and percents only.** It has no national percentiles, no EJ indexes, and no pollution or proximity indicators. The ≥80th-percentile screening threshold and every environmental indicator still come from EJScreen.
- The demographic fields in ECHO's facility *search* (`FacPercentMinority`, `PercentPeopleOfColor`, `PercentBelowLowincome3mile`, `AcsPopulationDensity`) are still listed in the metadata but come back null. Use the DFR.

Field correspondence (EJScreen raw `*PCT` fields are **fractions 0–1**; ECHO's are formatted strings like `"16%"`):

| ECHO DFR | EJScreen |
|---|---|
| `ACSPopulation` | `ACSTOTPOP` (summed across block groups) |
| `PercentPeopleOfColor` | `PEOPCOLORPCT` |
| `PercentBelowLowIncomeLevel` | `LOWINCPCT` |

**Expect the two sources to disagree, and report both side by side without reconciling them.** They use different ACS vintages (EJScreen v2.32 uses the 2018–2022 ACS 5-year; ECHO labels its block by a later release year). They also use different geometry: ECHO clips an exact circle, EJAM (Step 2) weights the blocks inside the circle, and Step 2b takes whole intersecting block groups. And they can use different center points.

Worked example: Shell Norco, at ECHO's center point 29.99435, −90.40726, checked 2026-10-07.

| | ECHO DFR (1-mi circle) | EJAM Step 2 (85 blocks, 2026-10-08) | EJScreen Step 2b (6 whole block groups) |
|---|---|---|---|
| Population | 1,391 | 1,288 | 7,294 |
| People of color | 16% | 10% | 28% (weighted) |
| Low-income | 39% | 37% | 26% (weighted) |

EJAM's block weighting lands close to ECHO's circle. Step 2b's whole block groups reach well past the radius. One of those block groups, 220890627001, is 67% people of color and at the 83rd national demographic percentile. ECHO's circle captures little of it, and Step 2b's weighted average dilutes it to 39th. Neither number is wrong. Each answers a different question, which is why the per-block-group listing from Step 2 matters.

## Step 4: CDC/ATSDR Social Vulnerability Index (tract)

EJScreen is served from a third-party mirror. CDC's SVI is a second index that CDC itself still
hosts, built from ACS 2018–2022: 16 variables in four themes (socioeconomic status, household
characteristics, racial and ethnic minority status, housing type and transportation). Use it to
corroborate the EJScreen picture, or to stand in for it when the mirror is down:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/ejscreen-report/svi.py" --lat 30.00 --lon -90.79
python3 "${CLAUDE_PLUGIN_ROOT}/skills/ejscreen-report/svi.py" --lat 30.00 --lon -90.79 --radius-mi 1 --json
```

It queries `services3.arcgis.com/ZvidGQkLaDJxRSJ2/.../CDC_ATSDR_Social_Vulnerability_Index_2022_USA/FeatureServer`
(layer 2 tracts, layer 1 counties; no key). It prints the overall and theme percentile ranks, the
count of flags (variables at or above the 90th percentile), and the estimated percentages behind
them, for the tract at the point and for its parish. `--radius-mi` also lists every tract touching
the radius, most vulnerable first. Exit 2 means the service failed; exit 4 means no tract at the
point.

- **Ranks are national.** CDC also publishes state-ranked SVI files, and those give different
  numbers. This service is the U.S.-ranked edition; say so. Tract ranks are among U.S. tracts and
  parish ranks among U.S. counties.
- **-999 is "not computed", not a rank.** The script prints it as n/a.
- **SVI is tract-level; EJScreen is block-group-level.** A fenceline block group can be far above
  its tract's average (St. James tract 405: overall 0.80 and minority-status theme 0.94, while
  the parish as a whole is 0.27). Give both, each labeled with its geography.
- Don't confuse it with the social vulnerability rating inside FEMA's National Risk Index
  (`bayou:fema-flood` `nri.py`), which comes from a different index.

### Rank intervals (`--intervals`, SVI and EJI)

SVI and EJI ranks rest on ACS survey estimates, and a tract's margins can be wide. Before a
comment leans on a tract's SVI or EJI rank, or on one tract ranking above another, run:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/ejscreen-report/svi.py" --lat 29.994 --lon -90.407 --intervals
python3 "${CLAUDE_PLUGIN_ROOT}/skills/ejscreen-report/eji.py" --lat 29.994 --lon -90.407 --intervals
python3 "${CLAUDE_PLUGIN_ROOT}/skills/ejscreen-report/eji.py" --geoid-prefix 22089 --intervals --csv
```

Each takes about 10 seconds for a few tracts and stops at 250 tracts. `--csv` and `--geojson` (EJI)
add `_LO`, `_HI` and `_GE75` columns; `--json` puts everything under `intervals`.

- **What it does.** `rank_intervals.py` redraws each surveyed indicator 5,000 times within its
  published margin, ranks every draw against the national distribution, and gives the 5th to 95th
  percentile. "At or above 0.75 in 36% of draws" is the share of those simulations, not a
  probability that the tract is vulnerable.
- **These are our calculation, not CDC's.** Give the published rank first and say who computed
  the interval.
- **Where margins come from.** SVI publishes one for all 16 indicators. EJI publishes none: 12 of
  its 14 social indicators are the same ACS figures as SVI's, and the other two (below 200% of
  poverty, renters) come from ACS tables S1701 and DP04. An indicator with no matching margin is
  held at its estimate and named in the output, and that interval is then too narrow.
- **EJI's environmental, health and climate modules are held fixed.** They have errors of their
  own that are not counted (modeled air data, PLACES estimates, and one ACS housing-age
  indicator). So the overall EJI interval shows only the effect of the social survey margins.
- **Checked against simulated truth (2026-12-26).** Over all 83,342 ranked U.S. tracts, with a
  made-up survey whose true ranks were known, the 90% interval held the true overall SVI rank
  about 95% of the time, and theme ranks 88-93%. EJI's intervals use the same method but were not
  tested that way. Indicators are redrawn independently; errors that move together would widen
  the intervals.
- **EJScreen gets no interval.** Its service carries no margins, and block-group samples are
  smaller than tract ones, so expect its demographic percentiles to be less certain, not more.
- **"no interval: published rank not reproduced"** means CDC's own estimates did not rebuild its
  rank for that tract. Report the published rank alone.

How to use the result: if the interval stays above the cut being argued, say so. If it crosses the
cut, rest the point on something steadier (the overall EJI, the environmental module, the parish
rank, or several tracts together), and do not write that the tract "is" in the top quarter on that
index. If two tracts' intervals overlap a lot, do not call one more vulnerable than the other.

Verified 2026-12-26 at Norco (tract 624, population 1,179 ±295): SVI overall 0.49 [0.24 to 0.75];
EJI Social Vulnerability Module 0.78 [0.50 to 0.91], so its place in the top quarter is not
secure; overall EJI 0.94 [0.86 to 0.96], which is.

## Area options for Steps 5–6 (`arcgis_area.py`)

`eji.py` and `cejst.py` take the same area flags: `--lat --lon [--radius-mi]` (the tract at a
point, or every tract touching a radius), `--zcta 70047` (a ZIP code, as the Census 2020 ZIP
Code Tabulation Area from TIGERweb), `--bbox w,s,e,n`, or `--geoid-prefix 22089` (a whole parish
or state). Output is text, or `--csv`, `--json`, `--geojson` (tract polygons).

**Run zip queries under `uv` with shapely**, so each tract's share of the zip is computed:

```bash
uv run --no-project --with shapely python -I "${CLAUDE_PLUGIN_ROOT}/skills/ejscreen-report/eji.py" --zcta 70047
```

An ArcGIS "intersects" query returns every tract touching the zip, including ones that share
only a boundary line. For 70047, nine tracts touch it and four are part of it. The scripts mark
a tract as an edge sliver, and leave it out of the text report, when under 5% of the tract is
inside the zip **and** it covers under 1% of the zip. Under plain `python3` (no shapely) the
shares are not computed and every touching tract is listed: say so if you report from that.
Shares are planar in Web Mercator; at one zip's scale the error is well under a percent.

Exit status for both scripts: 0 checked, 2 the source failed (say "not checked", never
"none"), 4 nothing found (a bad zip, or outside coverage).

## Step 5: CDC/ATSDR Environmental Justice Index 2024 (tract)

EJI is CDC/ATSDR's cumulative-impacts index. It combines social vulnerability, environmental
burden and health vulnerability for each 2020 census tract, with a climate burden module
alongside. CDC hosts it (`onemap.cdc.gov`, no key). The ACS inputs are 2018–2022; other inputs
and every indicator are listed in the
[EJI 2024 Technical Documentation](https://www.atsdr.cdc.gov/place-health/media/pdfs/2024/10/EJI_2024_Technical_Documentation.pdf).

```bash
E="${CLAUDE_PLUGIN_ROOT}/skills/ejscreen-report/eji.py"
python3 "$E" --lat 29.967 --lon -90.365 [--radius-mi 1]
uv run --no-project --with shapely python -I "$E" --zcta 70047 [--csv]
python3 "$E" --geoid-prefix 22089 --csv          # every tract in St. Charles Parish
```

What it reports, per tract:

| Module | Field | What it measures |
|---|---|---|
| Overall EJI | `RPL_EJI` | social + environmental + health modules combined |
| Social-Environmental Ranking | `RPL_SER` | social + environmental only |
| EJI + Climate Burden | `RPL_EJI_CBM` | the overall EJI with the climate module added |
| Social Vulnerability Module | `RPL_SVM` | domains: minority status, socioeconomic status, household characteristics, housing type |
| Environmental Burden Module | `RPL_EBM` | domains: air pollution, potentially hazardous and toxic sites, built environment, transportation infrastructure, water pollution |
| Health Vulnerability Module | `F_HVM` | count of 5 health flags (see below) |
| Climate Burden Module | `RPL_CBM` | domains: extreme heat, wildfire, extreme weather events |

The text report lists every domain at or above 0.75 by name.

- **Ranks are national percentile ranks among U.S. tracts, 0 to 1.** "0.82" means the tract
  ranks higher than about 82% of U.S. tracts.
- **HVM is not a percentile.** It counts five flags (asthma, cancer, coronary heart disease,
  poor mental health, diabetes), each set when the tract's CDC PLACES estimate is in the top
  third of U.S. tracts. `RPL_HVM` is that count times 0.2. Report it as "4 of 5 health flags
  (asthma, ...)", never as "the 80th percentile."
- **0.75 is a convention, not a CDC threshold.** The script marks ranks at or above 0.75 as
  HIGH (the top quarter, the cut EJDAP also uses). CDC sets no EJI screening threshold; write
  "in the top quarter of U.S. tracts", not "above the CDC threshold."
- **-999 is "not computed".** It prints as n/a.
- **Domain fields follow the service, not the document's order.** `RPL_CBM_DOM2` holds
  wildfire (burn probability, smoke days) even though the Technical Documentation lists the
  climate domains in another order. `eji.py`'s `DOMAINS` names each field by its contents.

Verified 2026-11-15 for 70047: tract 622 (30% of the zip) is EJI 0.98, EBM 0.82, SVM 0.89,
4 of 5 health flags; tract 624 (23%) is EJI 0.94, EBM 0.93; tracts 623.01 (31%) and 623.02
(15%) are EJI 0.17 and 0.31. A population-blind "zip average" would hide that half the zip's
area is in the top 6% nationally, so report tract by tract.

## Step 6: CEJST v2.0 (2010 tract; historical record)

The Climate and Economic Justice Screening Tool identified disadvantaged communities for the
Justice40 initiative. **The federal government took it offline on January 22, 2025, and it no
longer designates anything.** It is still evidence: a filed comment can say a tract "was
identified as disadvantaged in CEJST v2.0 (December 2024)" and name the burdens behind that.

The script queries the ArcGIS Living Atlas archive of the v2.0 data (credited to CEQ and the
Public Environmental Data Partners copy at screening-tools.com; 74,134 tracts; no key, no
download):

```bash
C="${CLAUDE_PLUGIN_ROOT}/skills/ejscreen-report/cejst.py"
python3 "$C" --lat 29.967 --lon -90.365
uv run --no-project --with shapely python -I "$C" --zcta 70047 [--csv | --json]
```

Per tract: whether it was identified as disadvantaged (and whether through neighbors, tribal
overlap, or v1.0 grandfathering), the number of thresholds exceeded and categories, low-income
status, and **which thresholds** by name. Threshold names come from the service's field aliases,
read at run time.

- **A threshold counts only with the socioeconomic test.** CEJST counts a burden only where it
  is at or above the 90th percentile **and** the tract is low income (or, for workforce
  criteria, has low high-school attainment). A tract at the 95th percentile for diesel PM that
  is not low income exceeds zero thresholds. Don't present a raw burden percentile as a CEJST
  threshold.
- **2010 tracts.** CEJST uses 2010 census tracts; EJI and SVI use 2020 tracts. GEOIDs and
  boundaries can differ. Never join CEJST rows to EJI or SVI rows by GEOID, and give CEJST its
  own table.
- **The archive's item description misdates the removal** ("January 2024"). The correct date
  is January 22, 2025; cite that.

Verified 2026-11-15 for 70047: 2010 tract 22089062200 exceeds 7 thresholds in 4 categories
(building loss rate, population loss rate, share of properties at risk of flood in 30 years,
diesel particulate matter, DOT transit barriers, proximity to RMP sites, diabetes); tract 22089062400 exceeds 6; tracts
623.01 and 623.02 exceed 0.

## Maps

`bayou:ej-map` draws any of these indexes (and EJScreen low income or the demographic index)
as a tract map for a zip, radius or site buffer, with TRI and GHGRP facilities on top.

## Field reference

Raw indicators (facility/area's actual values):
- **Demographic**: `PEOPCOLORPCT` (people of color %), `LOWINCPCT` (low-income %), `LESSHSPCT` (less than HS education %), `LINGISOPCT` (linguistic isolation %), `UNEMPPCT`, `UNDER5PCT`, `OVER64PCT`, `DEMOGIDX_2` (average of people-of-color% + low-income%, EPA's core demographic index)
- **Environmental**: `PM25` (µg/m³), `OZONE` (ppb), `DSLPM` (diesel PM, µg/m³), `PTRAF` (traffic proximity/volume score), `PNPL` (Superfund/NPL proximity score), `PRMP` (RMP facility proximity score; `bayou:epa-rmp-lookup near` names the facilities behind it), `PTSDF` (hazardous waste TSDF proximity score), `UST` (underground storage tank count/density), `PWDIS` (wastewater discharge indicator), `NO2` (ppb)

National percentile fields — prefix `P_` on any of the above (e.g. `P_PM25`) — are the number that actually matters for an environmental-justice argument: "this block group is at the Nth percentile nationally," 0–100. `P_DEMOGIDX_2` above 80 is EPA's own rule-of-thumb screening threshold for an EJ area of potential concern.

`ACSTOTPOP` is total population (ACS 5-year estimate) — required for the buffer weighting above; also useful standalone to state how many people live in the affected area.

Other prefixes present on the service, not requested by default above: `D2_`/`D5_` (raw distance-2/distance-5 weighted EJ index scores, not percentiles — do not present these as 0–100 rankings), `P_D2_`/`P_D5_` (the actual national percentiles for those combined EJ indexes), `B_` (1–10 percentile bin), `T_` (pre-formatted "N %ile" text). Prefer the plain `P_` fields for single-indicator percentiles and `P_DEMOGIDX_2`/`P_D2_...` for combined-index percentiles.

---

## Presenting the results

1. **Source disclosure, first line, unavoidable**: "Data from EPA's EJScreen v2.32 dataset (2023 ACS/pollution vintage), served via a community-hosted ArcGIS mirror of EPA's Public Environmental Data Portal — EPA's own `ejscreen.epa.gov` and `screeningtool.geoplatform.gov` are no longer live as of this writing. Retrieved [date]." If Step 2 (EJAM) supplied the radius figures, add: "Radius figures from EPA's EJAM tool (same EJScreen v2.32 indicators), run on a public instance hosted by the Environmental Data & Governance Initiative, not an EPA URL. Retrieved [date]."
2. **Location**: point coordinates, block group ID(s), county/state, and (for a radius report) the radius used and number of block groups included.
3. **Table**: Indicator | Raw Value | National Percentile — demographic indicators first, then environmental/proximity indicators. If Step 3 ran, add an **"ECHO official (ACS, 1 mi)"** column, filled for the demographic rows only.
4. **Flag any percentile ≥ 80** explicitly in prose — that's EPA's own screening threshold for elevated EJ concern.
5. State population covered (EJAM `pop`, or the `ACSTOTPOP` sum under Step 2b).
6. If a radius report came from Step 2b, disclose its whole-block-group approximation caveat. EJAM figures need no such caveat.
7. **Splitting citations for a filed comment.** Cite demographic facts (population, people of color, low-income) to ECHO first, because ECHO is the EPA-hosted record. Cite percentile rankings, the ≥80th-percentile threshold, and environmental indicators to EJScreen, since ECHO has no equivalent. Both sources are cited openly. Never word an ECHO figure as though it confirms an EJScreen percentile.
8. Cross-link: `bayou:epa-echo-search` for compliance history of specific facilities identified nearby, as well as the DFR demographics in Step 3. Use `bayou:epa-tri-search` for their actual reported releases (the `PNPL`/`PTSDF`/`PTRAF` proximity scores are generic distance-based scores, not facility-specific release data).

   In St. Charles Parish, `scp-civics:scp-communities` (companion plugin) profiles the named communities rather than a point: exact 2020 census counts, ACS estimates with margins of error, council district, and where industrial rezonings and capital spending have landed by district and tract.

9. If Step 4 ran, give the SVI tract's overall and theme ranks in their own table, labeled "CDC/ATSDR SVI 2022, national ranks, census tract [FIPS]". Never merge them into the EJScreen block-group table.

10. If Step 5 ran, give EJI in its own table labeled "CDC/ATSDR EJI 2024, national percentile
    ranks, 2020 census tracts", one row per tract with its share of the zip or radius. Show HVM
    as a flag count with the flags named. Describe ranks at or above 0.75 as "top quarter of U.S.
    tracts", never as exceeding a CDC threshold, and cite the Technical Documentation.

11. If Step 6 ran, give CEJST in a separate table labeled "CEJST v2.0 (December 2024), 2010
    census tracts", with the disadvantaged flag, thresholds exceeded and their names. State in
    the same sentence that CEJST was taken offline January 22, 2025 and is cited as the record
    of what v2.0 found, from the Living Atlas archive.

12. For a zip, name the tracts treated as part of it and their shares, and say that edge-sliver
    tracts were excluded and why. If shapely was unavailable, say every touching tract was
    listed.

13. If a comment relies on an SVI or EJI rank, run `--intervals` and give the interval beside the
    rank, labeled as computed from ACS margins of error and not published by CDC.

14. If the user needs a page or dataset EPA has taken down (the old EJScreen site, a removed technical document), the `internet-archive` MCP server listed under "External skills and MCP servers" in `${CLAUDE_PLUGIN_ROOT}/README.md` finds earlier captures. Check whether it is installed before suggesting it.

### Citation format

> **EJScreen v2.32 (2023 vintage) via ArcGIS mirror of EPA Public Environmental Data Portal**, block group [ID], [County], LA, source: [services2.arcgis.com FeatureServer](https://services2.arcgis.com/w4yiQqB14ZaAGzJq/arcgis/rest/services/EJScreen_US_Percentiles_Block_Group_gdb_V_2.32_(Parent)_view/FeatureServer/0) (retrieved 2026-07-21) — not EPA's official `ejscreen.epa.gov` (offline). PM2.5: [X] µg/m³ ([Y]th percentile nationally). Demographic Index: [Z]th percentile.

> **EPA EJAM site report**, [N]-mile radius around [lat], [lon], EJScreen v2.32 indicators, run on EDGI's public EJAM instance (ejamapi-84652557241.us-central1.run.app; PDF report via api.ejanalysis.com), retrieved [date]. Not an EPA-hosted URL. Population [N]; diesel PM [X]th percentile nationally ([Y]th in state).

> **CDC/ATSDR Social Vulnerability Index 2022** (U.S. ranks), census tract 22093040500, St. James Parish, LA: overall 0.80; racial and ethnic minority status theme 0.94; 4 flags. Source: [CDC/ATSDR SVI 2022 FeatureServer](https://services3.arcgis.com/ZvidGQkLaDJxRSJ2/arcgis/rest/services/CDC_ATSDR_Social_Vulnerability_Index_2022_USA/FeatureServer) (retrieved 2026-10-23).

> **Interval computed for this comment** from the ACS 2018–2022 margins of error CDC publishes with SVI (5,000 simulations; not a CDC figure): the tract's overall rank of [X] falls between [low] and [high].

> **CDC/ATSDR Environmental Justice Index 2024** (national percentile ranks), census tract 22089062200, St. Charles Parish, LA (30% of ZIP code area 70047): overall EJI 0.98; Environmental Burden Module 0.82; Social Vulnerability Module 0.89; 4 of 5 health vulnerability flags (asthma, coronary heart disease, poor mental health, diabetes). Source: [CDC/ATSDR EJI 2024 Data Service](https://onemap.cdc.gov/onemapservices/rest/services/EJI/EJI_2024_Data_Service/MapServer/0) (retrieved 2026-11-15); methods: [EJI 2024 Technical Documentation](https://www.atsdr.cdc.gov/place-health/media/pdfs/2024/10/EJI_2024_Technical_Documentation.pdf).

> **Climate and Economic Justice Screening Tool v2.0** (December 2024; 2010 census tracts), tract 22089062200, St. Charles Parish, LA: identified as disadvantaged; 7 burden thresholds exceeded in 4 categories, including diesel particulate matter, proximity to Risk Management Plan sites, and share of properties at risk of flood in 30 years. CEJST was taken offline by the federal government on January 22, 2025; cited from the [ArcGIS Living Atlas archive of the v2.0 data](https://services.arcgis.com/jIL9msH9OI208GCb/arcgis/rest/services/CEJST_v2/FeatureServer/0) (credited to CEQ and Public Environmental Data Partners; retrieved 2026-11-15).

> **EPA ECHO Detailed Facility Report**, [Facility Name] (FRS [RegistryID]), ACS demographic profile, 1-mile radius, [ACS block label, e.g. ACS2024], source: [echo.epa.gov](https://echo.epa.gov/detailed-facility-report?fid=[RegistryID]) (retrieved [date]). Population [N]; people of color [X]%; below low-income level [Y]%.

$ARGUMENTS
