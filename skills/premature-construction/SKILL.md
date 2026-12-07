---
name: premature-construction
description: Check whether land was cleared before its permits — a Sentinel-2 (10 m, 2017 on) or Landsat (30 m, 1982 on) vegetation time series over named zones (a delineated wetland, a wooded tract, a parcel), compared against a nearby control forest on the same scenes so leaf-off and storms cancel out, with the window in which any canopy loss began placed among the permit dates (Corps jurisdictional determination, Section 404 permit or its absence, LDEQ construction stormwater NOI and its 48-hour authorization, coastal use permit). Renders dated before/after true-color crops with the zones outlined for a complaint. Use when a site has a stormwater NOI, a wetland determination or a rezoning but no fill permit, to watch forested wetlands during buildout, or to date past clearing; then route through complaint-routing (Corps unauthorized activity, OCM, LDEQ). Shows canopy loss and bare ground, not fill, and does not decide whether a permit was needed.
argument-hint: make --add NAME=FILE ... --control NAME | series --zones FILE --from DATE | check --series CSV --event DATE:LABEL | pair --before ID --after ID
allowed-tools: Bash, Read, AskUserQuestion, Skill
metadata:
  freshness-cadence: "semiannual"
  freshness-watch: "Planetary Computer STAC search and data API (item/statistics with expression, categorical, histogram_bins; item/bbox PNG); sentinel-2-l2a s2:processing_baseline and the -1000 offset; landsat-c2-l2 raster:bands scale/offset and asset keys (red, nir08, swir22, qa_pixel); 33 CFR 323.2(d) and 323.4 text; LDEQ LAR100000 Part I.B.3 48-hour authorization"
  freshness-sources: "LDEQ LAR100000 construction stormwater general permit | 5y | 2024 reissue (old coverage carried to 2025-03-28) | 2029-10; 33 CFR Parts 323, 326, 331 | irregular | eCFR current 2026-12-03 | -"
  freshness-verified: "2026-12-05"
---

# Premature-construction check

A construction stormwater NOI says the owner plans to disturb five acres or more. A preliminary
jurisdictional determination says there are probably wetlands there that need a federal permit before
they are filled. If the trees come down between those two papers and any fill permit, that is the
moment a Corps unauthorized-activity report can still stop work (33 CFR 326.3(c)(1): for a project that
is not complete the district engineer's notice "should be in the form of a cease and desist order").
After the site is graded, the best outcome is an after-the-fact permit and mitigation.

Satellites can see canopy loss and bare ground every few days at 10 m. This skill turns that into a
dated finding: the window in which a change began, the zones it hit, roughly how many acres, and where
the window falls among the permit dates.

## Script

Standard library only; caches every statistics reply under `~/.cache/bayou/premature-construction/`
(a scene never changes, so the cache is permanent and a rerun only reads new scenes).

```bash
C="${CLAUDE_PLUGIN_ROOT}/skills/premature-construction/clearing.py"

# 1. Zones: the land to watch, plus one control forest that nobody plans to touch.
python3 -I "$C" make --add W1=review-area.json#w1_lonlat --add woods=traced.geojson \
    --add lot=parcel.geojson@0 --add control=control.geojson --control control --out zones.geojson
python3 -I "$C" zones zones.geojson
python3 -I "$C" render --zones zones.geojson --item <a clear scene id> --out zones.png   # check placement

# 2. Series: per scene and zone, the clear/vegetation/bare/water mix, NDVI, NBR and fixed NDVI bins.
python3 -I "$C" series --zones zones.geojson --from 2024-01-01 --out series.csv
python3 -I "$C" series --zones zones.geojson --collection landsat --from 2002-01-01 --to 2008-12-31 --out ls.csv

# 3. Check against the permit dates.
python3 -I "$C" check --series series.csv --zones zones.geojson \
    --event 2025-10-08:"Corps PJD" --event 2026-10-07:"CSW NOI dated" --event 2027-02-15:"NOI planned start"

# 4. Evidence: dated before/after crops with the zones outlined (control in white).
python3 -I "$C" pair --zones zones.geojson --before <scene id> --after <scene id> --out pair.png
```

`make` takes GeoJSON (Feature, FeatureCollection with `@n`, or bare geometry) or a JSON key holding a
`[lon, lat]` list (`file.json#key`), which is how hand-traced outlines from a delineation figure are
usually kept. `--add` again for each zone. Exit status: 0 ran, 2 a source failed (series still writes
what it read; rerun to retry only the failures), 3 bad input.

## Workflow

1. **Frame the zones, forest only.** Use the delineated wetland outline from the JD file if one exists
   (trace it from the figure and say so), wooded parcels or parts of them, and the stormwater footprint
   if the NOI or SWPPP has a site map. **Never use a zone that holds cropland:** sugarcane is cut
   October to January and a harvested field reads exactly like a clearing. Trace woods from a leaf-on
   scene or NAIP (`bayou:satellite-imagery` Step 3F) and render the zones on a clear scene before
   running anything. Parcels come from `bayou:parish-assessor-gis` (`footprint`, `--pins`).
2. **Pick a control.** A block of the same forest type nearby, at least as large as the targets, outside
   every footprint, permit and right of way you know of. With a control, each zone is compared with it
   on the same scene, so winter leaf-off, drought, flooding and hurricane defoliation cancel out.
   Without one (`--no-control`, or a zones file with no `control` role), `check` compares each scene with
   the same six weeks of earlier years, which needs at least a year of history before the first date you
   care about and is weaker. Running both is a cheap cross-check.
3. **Gather the dates.** For each, the document and its date:
   - **Corps:** the JD (approved or preliminary) and any permit or verification. Search ORM-Public and
     the MVN notices with `bayou:usace-408-permits`; a FOIA file (as in the dossier pattern) holds the
     JD request and figures. No permit found is a finding to state with its search date, not proof.
   - **LDEQ stormwater:** the CSW-G NOI's date, its EDMS entry date and any coverage letter
     (`bayou:ldeq-edms-search`, or a `bayou:campaign-watch` `edms` source on the AI). See the
     authorization rule under [What a change can mean](#what-a-change-can-mean).
   - **Coastal use permit**, if the site is in the coastal zone (`bayou:la-coastal-use-permits`; in
     St. Charles, `scp-civics:scp-coastal-zone`), including other parties' permits for work on the same
     ground (a parish canal-clearing permit is a legitimate cause of clearing along a canal bank).
   - **Parish** grading, drainage or building permits, if a records request has produced them.
4. **Run `series`, then `check`.** Default `--baseline-to` is the earliest event, so the band is built
   from scenes before any paper existed; move it with `--baseline-to` if the record shows earlier work.
   `--verbose` prints every tested scene. Read the per-zone "smaller than about N ac" line: a clearing
   below it would not trip the flag.
5. **Confirm every flag by eye.** Run `pair` on the last scene before the onset window and the first
   flagged scene, and look. Name the scene IDs and dates in anything written. If the crop shows a
   harvested field, standing water, cloud or a smoke plume, it is not clearing.
6. **Corroborate at higher resolution** when it matters: NAIP (0.3-0.6 m, one leaf-on frame every two or
   three years) through `bayou:satellite-imagery`, the Copernicus 10 m crop for the exact day, or a
   ground photo taken lawfully from a public road (`references/organizer-legal-risk.md`: no drones, no
   trespass).
7. **Route** through [complaint-routing](../../references/complaint-routing.md):
   - **Corps, New Orleans District:** clearing or fill in wetlands with no permit. It needs a map or the
     landowner's or contractor's contact; the `pair` image and the zone GeoJSON are the map. Anonymous
     reports are accepted through the Regulatory Request System.
   - **OCM**, if the site is in the coastal zone: unpermitted work (the [backtest](#backtest-known-outcome)
     case ended in an after-the-fact coastal use permit).
   - **LDEQ:** sediment leaving a site that started before its NOI authorization or without SWPPP
     controls.
   Draft only; the user files. Never name a private individual (see `parish-assessor-gis` privacy
   rule); a company owner of record is a public-interest fact.

## What a change can mean

The skill reports canopy loss. Whether that loss needed a permit is a separate question, and the
honest wording is "possible unauthorized activity; the Corps decides". Primary text, read 2026-12-05:

- **Clearing alone is not always a discharge.** 33 CFR 323.2(d)(1)(iii) counts redeposit of dredged
  material "incidental to any activity, including mechanized landclearing, ditching, channelization, or
  other excavation" as a discharge. 323.2(d)(2)(ii) excludes "the cutting or removing of vegetation above
  the ground (e.g., mowing, rotary cutting, and chainsawing) where the activity neither substantially
  disturbs the root system nor involves mechanized pushing, dragging, or other similar activities that
  redeposit excavated soil material." A satellite cannot tell chainsawing from dozing. Bare soil
  (Sentinel-2 class 5, or NDVI near 0.1-0.2 that stays there) and windrows on NAIP point to the second.
  (323.2(d)(3)(i), which puts the burden on the person doing mechanized landclearing, has a litigation
  history not checked here; don't lean on it.)
- **Farming and forestry exemptions have a recapture clause.** 323.4(a)(1) exempts normal farming and
  silviculture on an established operation; "Activities which bring an area into farming, silviculture,
  or ranching use are not part of an established operation." 323.4(c): a discharge incidental to those
  activities "must have a permit if it is part of an activity whose purpose is to convert an area of the
  waters of the United States into a use to which it was not previously subject", with "the conversion
  of a cypress swamp to some other use" as the rule's own example. Clearing woods for a business park
  is not timber harvest, whatever the contractor calls it.
- **A preliminary JD is not a finding of jurisdiction.** 33 CFR 331.2: preliminary JDs "are advisory in
  nature and may not be appealed"; they are "written indications that there may be waters of the United
  States on a parcel". An owner who accepts a PJD agrees to treat the waters as jurisdictional for that
  permit; it is not the Corps saying they are. After *Sackett v. EPA* (2023) an approved JD can come out
  narrower. Say "the Corps' preliminary determination treats it as potentially federally regulated".
- **The stormwater NOI authorizes discharge 48 hours after a complete NOI and fee reach LDEQ** (LAR100000
  Part I.B.3, 2024 reissue: "48 hours after the receipt of the hand-delivered NOI", or the e-NOI, or "48
  hours after the postmark date"). No coverage letter is needed for that. Part II.A.1 requires the NOI
  "prior to the commencement of construction activities (i.e., the initial disturbance of soils associated
  with clearing, grading, excavation activities ...)". So clearing before the NOI's receipt is a
  stormwater violation; clearing after it is not, by itself. Three qualifications:
  - An incomplete NOI is not authorized until corrected.
  - **Impaired receiving waters.** Part I.A.4.g, under "Limitations on Coverage": any discharger to a water
    body with an impairment or TMDL "must confirm that the impairment and/or TMDL allocated a portion of
    the load for storm water point source discharges if the proposed discharges will contain the
    pollutant(s) for which the water body is impaired", and new dischargers to a 303(d) water must
    determine compliance before the NOI. Sediment from a site draining to a turbidity-impaired water is
    the case to check (`bayou:cwa-watershed-context` for the listing). Whether a given NOI clears that bar
    is LDEQ's call; ask for the eligibility determination in a records request.
  - **Outstanding Natural Resource Waters** keep coverage but need "at a minimum a 100-foot natural,
    vegetated riparian buffer zone between any disturbance and all edges of the receiving water ...
    unless infeasible" (Part IV.D.2.a(2)(g)(ii)). Clearing into that buffer is visible from orbit if the
    zone is drawn along the bank.
  The NOI never authorizes wetland fill.
- **Coastal zone:** fill or clearing that needs a coastal use permit and has none goes to OCM, which can
  require an after-the-fact permit and mitigation.

## Reading the output

- `series.csv` keeps every scene, usable or not, with the reason it was set aside: `covers N% of zone`
  (the swath edge: Sentinel-2 relative orbits split some sites in half; the partial orbit reads as
  no data, not as change), `N% clear` (cloud or shadow over the zone), `no data over zone`, or `source
  failed`. Usable needs 90% coverage and 90% clear by default.
- `ndvi_lt06` is the share of the zone's pixels with NDVI under 0.6, from fixed bins; `excess share`
  times zone acres is the rough cleared area. Means hide a few cleared acres in a large zone; shares
  don't.
- **"Smallest clearing both tests would catch"** is computed per scene from the band in force and the
  zone's own NDVI: a flag needs both the share test and the mean test, and the larger requirement binds.
  It is printed for the last tested scene and as a range. **Leaf-off is the blind season:** with canopy
  NDVI near 0.5, the mean test needs a large fraction of the zone cleared. In one 56-acre forested wetland
  the figure ran from about 7 ac in leaf-on to about 46 ac in midwinter. For December-March, lean on the
  `bare_class` column (Sentinel-2 class 5, bare soil), the outlined crops and NAIP, and say the series
  was weak then.
- **`check` names two dates before a change:** the last scene inside the baseline band (the honest start
  of the onset window) and, if different, a later scene that was already departing but below the flag.
- **Sentinel-2 values depend on the processing baseline.** From baseline 04.00 (January 2022) on, L2A
  reflectance carries a −1000 DN offset; the script reads `s2:processing_baseline` per scene and corrects
  it. Without that, October forest read 0.47 instead of 0.85 on the same scene, and a multi-year series
  would show a false step in 2022.
- Landsat 7 after May 2003 is left out (scan-line gaps). Landsat zones under about 20 pixels (4.5 ac) are
  coarse; `zones` warns.

## Backtest (known outcome)

The 2005 clearing at the northeast corner of I-310 and LA 3127, Luling (St. Charles Parish): OCM
enforcement case E2006006 for unpermitted ditching, spoil on bottomland hardwoods and "a 2.5 acre area
of bottomland hardwoods ... cleared and dozed adjacent to I-310", closed by after-the-fact CUP P20090014
(2/9/2009); OCM's chronology dates the activity to before an August 2005 inspection and its unauthorized-
activity letter to 5/16/2006. Run 2026-12-05 on the parcel (84 ac) with Landsat 5, a 132-ac control forest
west of LA 3127 and a 2002-2004 baseline:

- **Change began after 2005-02-11 (last scene inside the band), was already departing on 2005-06-19 and
  was flagged from 2005-08-22** on three scenes to 2005-10-25. That is before Katrina (2005-08-29), before
  the OCM letter and three and a half years before the after-the-fact permit, and it brackets the August
  2005 inspection.
- **Regrowth erased the signal within a season:** the parcel read near baseline again by January 2006 and
  through most of 2006-2008. A clearing that falls in a cloudy gap and greens over can be missed, which is
  why the series must be rerun every clear week during buildout, not once.
- The 4/16 and 8/22/2005 crops confirm it by eye: the parcel is dark forest in April and brown in August
  while the surrounding cane fields turn green, so it is not the cane cycle.
- Two neighbouring wooded zones with no recorded work stayed quiet through 2008 (no false alarm), and the
  same zones on Sentinel-2, 2024 to November 2026, stayed quiet with and without the control.
- Treat the detected acreage as rough: at 30 m it is a share of 84 acres, not a mapped boundary, and it
  need not match what a regulator later settled on.

## Honesty limits

- **Canopy loss is not fill.** The skill never says fill was placed. It says the trees or ground cover
  changed, when, and roughly how much.
- **Not who.** Utility right-of-way crews, a parish drainage crew under its own permit, a timber buyer and
  the developer all look the same from orbit. Check every permit on the ground first.
- **10 m and 30 m pixels.** A haul road or a single pad under the "smallest clearing" figure is
  invisible here; NAIP or a ground photo is the only way to see it.
- **A quiet series is a finding, not an all-clear.** "No persistent change detected through <last usable
  date>" covers only those zones, at that resolution, through that date. Cloudy months leave gaps; say
  how long the gap before the last usable scene is.
- **Hand-traced zones** inherit the tracing error of the figure they came from; say so and give the
  source figure.
- Imagery is public: credit "Copernicus Sentinel data, processed by ESA; Microsoft Planetary Computer"
  or "USGS Landsat". Do not fly a drone over the site (R.S. 14:337).

## Not built

- No automatic disturbance alerts (NASA OPERA DIST-ALERT, GLAD) are read; they would be a useful second
  opinion at 30 m but need an Earthdata or Global Forest Watch key.
- No campaign-watch adapter yet: rerun `series` and `check` after each clear week during buildout (the
  cache makes reruns cheap).
- Sentinel-1 radar (sees through cloud) is not used.
