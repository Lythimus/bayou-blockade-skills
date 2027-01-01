---
name: premature-construction
description: "Use when a site may have been cleared or marsh filled before its permits (a stormwater NOI, wetland determination or pending CUP but no fill permit): satellite time series against a control, dated among the permit dates."
argument-hint: make --add NAME=FILE ... --control NAME [--marsh NAME --corridor NAME=WIDTH_M] | series --zones FILE --from DATE [--collection landsat|sentinel-1-rtc] | check --series CSV --event DATE:LABEL | alerts --zones FILE --from DATE --event DATE:LABEL | pair --before ID --after ID
allowed-tools: Bash, Read, AskUserQuestion, Skill
metadata:
  freshness-cadence: "semiannual"
  freshness-watch: "Planetary Computer STAC search and data API (item/statistics with expression, categorical, histogram_bins; item/bbox PNG); sentinel-2-l2a s2:processing_baseline and the -1000 offset; landsat-c2-l2 raster:bands scale/offset and asset keys (red, nir08, swir22, qa_pixel); marsh mode: sentinel-2-l2a B03, B11, B12 and SCL class 2, ';'-joined multi-expression item/statistics calls with where() and abs() and their 384-character expression limit; sentinel-1-rtc STAC fields (sat:orbit_state, sat:relative_orbit) and vv/vh item/statistics (linear power, valid_pixels); NASA GIBS WMTS layer OPERA_L3_DIST-ALERT-HLS_Color_Index (set 31.25m, level 11, palette PNG, class colors); 33 CFR 323.2(d) and 323.4 text; LDEQ LAR100000 Part I.B.3 48-hour authorization"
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

# 1b. Marsh: --marsh marks a zone (target or control) as marsh; --corridor buffers a centreline into a strip of at
#     least 60 m. The control must be marsh too.
python3 -I "$C" make --add tract=tract.geojson --add road=centreline.geojson --add ctl=marsh-control.geojson \
    --control ctl --marsh tract --marsh road --marsh ctl --corridor road=60 --out marsh-zones.geojson

# 2. Series: per scene and zone, the clear/vegetation/bare/water mix, NDVI, NBR and fixed NDVI bins.
python3 -I "$C" series --zones zones.geojson --from 2024-01-01 --out series.csv
python3 -I "$C" series --zones zones.geojson --collection landsat --from 2002-01-01 --to 2008-12-31 --out ls.csv

# 2b. Radar, forest zones only: sees through cloud, about one pass every 12 days. `check` reads it the same way.
python3 -I "$C" series --zones zones.geojson --collection sentinel-1-rtc --from 2024-01-01 --out radar.csv

# 3. Check against the permit dates.
python3 -I "$C" check --series series.csv --zones zones.geojson \
    --event 2025-10-08:"Corps PJD" --event 2026-10-07:"CSW NOI dated" --event 2027-02-15:"NOI planned start"

# 3b. Second opinion, 2023 on: NASA's disturbance alerts over the same zones. UNVALIDATED: check every reading by eye.
python3 -I "$C" alerts --zones zones.geojson --from 2024-01-01 --event 2025-10-08:"Corps PJD"

# 4. Evidence: dated before/after crops with the zones outlined (control in white).
python3 -I "$C" pair --zones zones.geojson --before <scene id> --after <scene id> --out pair.png
```

`make` takes GeoJSON (Feature, FeatureCollection with `@n`, or bare geometry) or a JSON key holding a
`[lon, lat]` list (`file.json#key`), which is how hand-traced outlines from a delineation figure are
usually kept. `--add` again for each zone. Exit status: 0 ran, 2 a source failed (series still writes
what it read; rerun to retry only the failures), 3 bad input.

## Workflow

1. **Frame the zones.** Marsh and marsh corridors follow [Marsh mode](#marsh-mode); the rest of this
   step is for forest. Use the delineated wetland outline from the JD file if one exists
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

## Marsh mode

Coastal marsh has no canopy to lose. Filling it leaves a dry, bright mineral surface (shell, limestone,
sand); dredging it leaves new open water; placing sediment in open water or a pond turns water into land.
Marsh mode reads those three signals from Sentinel-2 L2A and compares each marsh zone with a control marsh
on the same scenes. It is exploratory, and all three flags are unvalidated (see
[Validation status](#validation-status)).

**What `series` reads for a marsh zone** (one SCL histogram call and one multi-expression call per scene):

- `water_share`: share of pixels with MNDWI = (B03 − B11)/(B03 + B11) above 0.
- `fill_share`: share of pixels with NDTI = (B11 − B12)/(B11 + B12) below 0.10, red (B04) above 0.10 and
  SWIR1 (B11) above 0.20. Dead marsh grass keeps NDTI high (quiet Vermilion marsh: median about 0.21 in
  winter, 0.26-0.28 in the growing season), while shell and limestone pads read 0.04-0.08. The 0.10 cut is
  the general threshold of Dai et al. (2018), not a value fitted here. A bare-soil index was tried first
  and failed: dormant tan marsh reads as bare soil every December to March, and bright pads score low on it.
  The red floor drops burn char; the SWIR1 floor drops turbid water and wet mud.
- `water` and `bare_class`: the SCL water (6) and not-vegetated (5) shares.
- `nbr_mean` and `ndvi_mean`, as guarded ratios (below).

**Usable scenes** need 90 % coverage and 90 % clear, as in forest mode, but for marsh zones SCL class 2
("dark area") counts as clear. On clear days 15-23 % of marsh pixels fall in it. Without it, some marsh
controls never had a usable scene. The Sen2Cor algorithm description says the classifier was not designed
for coastal and water areas, and Zekoll et al. (2021) found its dark class mixed with very dark water.
Cloud shadow (3) and unclassified (7) still count as not clear.

**Flags.** Each scene's zone-minus-control difference is compared with the baseline band of that
difference. A metric departs when it moves more than 3 × max(band spread, floor):

- **FILL-LIKE CHANGE**: `fill_share` and `bare_class` both rise, on at least 3 scenes spanning at least 15
  days. Winter marsh burns (routine on managed Chenier Plain tracts, December to March) are dark and green
  up within weeks; with the red floor in place, three dated burns raised no fill signal at all.
- **NEW OPEN WATER**: `water_share` and the SCL water share both rise, on at least 2 scenes over 10 days.
- **NEW LAND (water loss)**: `water_share` and the SCL water share both fall, on at least 3 scenes spanning
  at least 15 days. This catches sediment placed in open water (beach nourishment, marsh creation) and fill
  pushed into ponds and canals, which stays wet and dark in SWIR and so never reads as fill.
- **The zone itself must move.** For new open water and new land, the zone's own `water_share` must also
  rise (or fall) past its own baseline median by more than the water-share threshold. A control that is
  flooded or drained on its own schedule moves the zone-minus-control difference while the zone stands still.
  In tuning, a west Vermilion control marsh went from about 0 to 0.6-0.9 water share after the 2020
  hurricanes and through the next winter, while the zones beside it stayed dry; without this test that read
  as five land events. Managed Chenier Plain marsh is flooded and drained on purpose, so choose a control
  outside any impoundment if you can.
- **burn-like departure**: NBR drops without the fill test passing. Printed with its dates and never
  flagged. With the frozen NBR floor it needs a drop of about 0.28 against the control, and in tuning it did
  not fire on three FIRMS-dated burns, so it is a pointer at most. Take burn dates from
  `bayou:firms-active-fire`.

**Zones.**

- **Type.** `make --marsh NAME` marks a zone as marsh, target or control. A marsh zone is compared only
  with a marsh control, and a forest zone only with a forest control. `check` uses one control per type: a
  `--control` name serves its own type, and the other type takes its first control in the zones file. The
  header line says which: `Controls: forest X, marsh Y.`
- **Control.** A marsh of the same type (fresh, brackish or saline, same plant cover), at a similar
  distance from open water, at least as large, and with no permit or right of way over it. Tide flips
  brackish marsh between SCL water and vegetation from one day to the next. The same-scene control removes
  most of that, so `--no-control` is refused for marsh zones (exit 3).
- **Corridors.** A marsh polygon narrower than 60 m (as an equivalent rectangle) is refused. Draw a road,
  canal or access route as a centreline, and use `--corridor NAME=WIDTH_M` to buffer it to a strip of at
  least 60 m. Thin polygons count pixels they only touch. On 2 km test strips the statistics service
  counted 1,309 10 m pixels for a 60 m strip (1,200 by area) and 1,501 with the strip turned 45°. For a
  60 m corridor, up to about 20 % of the 10 m pixels and 33 % of the 20 m SCL pixels can lie outside it.
  `zones` prints each corridor's outside-share bound. A 30 m road inside a 60 m strip fills half the strip
  at most, so its signal is diluted.
- **Sentinel-2 only.** The expressions use Sentinel-2 bands, and `--collection landsat` is refused for
  marsh zones.
- **`check` options.** `--k` applies. `--persist` and `--min-days` do not: the marsh persistence rules are
  frozen. A series read under one zone type and checked against a zones file that gives another is
  refused (exit 3): rerun `series` with that zones file. A zones file whose features carry some other
  `properties.type` (anything but `forest` or `marsh`) also exits 3; rename that property.

**Guarded ratios.** From processing baseline 04.00 on, the −1000 offset can take a dark-water pixel's
band sum to zero or below. Plain NDVI then fails the statistics call or returns a mean near 1e304. NDVI and
NBR are therefore computed as `where(abs(a−b) < a+b, (a−b)/(a+b), sign(a−b))` on the offset-corrected
bands. This is exact wherever both reflectances are positive and stays within [−1, 1] everywhere. Forest
mode uses the same expressions. The service caps the joined expression parameter at 384 characters, and
the marsh set uses 351.

**Not who.** Legitimate work looks the same from orbit:
- the Corps' own maintenance dredging and dredged-material placement (Freshwater Bayou and its Gulf-shore
  placement);
- CWPPRA and CPRA restoration and shoreline protection (ME-0004 and its kind);
- oil and gas canal, location, pit and pipeline work;
- parish and levee-district drainage work;
- marsh-management structures under their own coastal use permits.

Before reading anything into a flag, check the coastal permit layers in SONRIS GIS and ORM-Public around
every zone and its control (`bayou:la-coastal-use-permits`, `bayou:usace-408-permits`).

## Radar series

Cloud leaves the longest gaps in the Sentinel-2 series. Sentinel-1 radar reads the ground through cloud and at night,
so `--collection sentinel-1-rtc` adds dates inside those gaps. It does not add detail: speckle makes a single 10 m
pixel meaningless, and only zone averages are used. Its tier is under [Validation status](#validation-status).

- **What it reads.** Mean VV and VH backscatter per zone and pass, from Planetary Computer's terrain-corrected Sentinel-1
  product. The averages are taken in linear power and then converted to dB. `check` follows VH/VV, zone minus control:
  when a canopy goes, VH (scattered inside the canopy) falls against VV (scattered by soil, slash and water). VH alone is
  a poor test, because slash and rough soil hold it up for months.
- **One orbit.** Backscatter depends on the viewing angle, so the series keeps one direction and relative orbit: the one
  with the most passes, or `--orbit ascending:165`. If you run `series` in pieces, pass `--orbit` each time; `check`
  refuses a mixed file. Southeast and southwest Louisiana are covered almost only by ascending passes.
- **UNVALIDATED: a lead, never a finding.** In its test it raised no false alarm on 12 quiet cells but missed two of six
  real clearings and was over four months late on a third. A radar flag inside a cloud gap says where to look on the next
  clear scene. A quiet radar series says nothing: never cite it as evidence that a site was untouched.
- **"By", never "after".** `check` gives the date by which the ratio had fallen. The clearing may be months older, so radar
  can place a change before a permit but cannot show it came after one. Take the start of the window from Sentinel-2.
- **Control required,** and like for like: same forest type, same drainage. Rain, wind and wet leaves change backscatter,
  and only a control on the same pass removes that.
- **Zones under 10 acres are skipped**, because speckle does not average out.
- **Flooding is the likeliest false alarm.** Water under standing trees raises VV and lowers VH/VV, as a clearing does. If
  a flooded forest zone flags, check the river stage (`bayou:usgs-water-data`) before anything else.
- **Marsh is refused** (exit 3). C-band backscatter in herbaceous marsh follows water depth, so a tide can look like
  fill, and no water-level control is built.
- **Dates are UTC.** The ascending pass is near 00:00 UTC, the evening of the day before in Louisiana. Allow a day either
  side of a permit date.
- **Confirm by eye with `pair`** on the clear Sentinel-2 scenes around the flag; `pair` and `render` do not draw radar.

## DIST-ALERT second opinion

`alerts` reads NASA's OPERA DIST-ALERT vegetation status (30 m, 2023 on, from Landsat and Sentinel-2) over the same zones,
with no key. It is made by a different method from `check`, so agreement between the two is worth reporting to the user.

- **UNVALIDATED: check every reading by eye.** It failed its first test (see [Validation status](#validation-status)). Before
  using an alert, run `pair` on clear Sentinel-2 scenes from before and after its date and look. Never cite an alert alone,
  and tell the user that it was machine-read and whether the crops bear it out.
- **Two readings.** "Confirmed heavy loss" is loss of half the vegetation or more, on at least 10% of the zone. "Confirmed
  loss, mostly under half the vegetation" is loss of any size, on at least half the zone. The first day either is met is
  printed. Unconfirmed detections are ignored, because single ones are often cloud errors.
- **"By", never "after".** Confirmation takes several passes, so the loss is older than the alert. An alert can place a
  change before a permit but cannot show it came after one. Take the start of the window from Sentinel-2.
- **No alert means nothing.** It is not evidence that a site was untouched.
- **It gives no cause.** Storms, fire, a shifted cane harvest and ordinary change in open fields also set it off. Keep
  cropland out of the zones, include a control, and read the caution line if the control is alerted too.
- **Not tested in marsh.** Marsh zones are read, with a warning.
- Days over 30 days old are cached. Four years over one zone took a few minutes the first time.
- By hand: the same layer is in NASA Worldview (<https://worldview.earthdata.nasa.gov>).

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

**Marsh zones** get their own block: `== NAME (marsh, N ac): P paired scenes, T tested against a baseline`.

- **`UNVALIDATED (fill flag): not a finding`** and the same lines for the water and land flags are printed
  under every marsh heading, whether or not anything was flagged. The JSON lists them under `unvalidated`.
  **Output of an UNVALIDATED flag type is never reported as a finding.** A FILL-LIKE CHANGE, NEW OPEN
  WATER or NEW LAND line under that banner is a lead. Look at it with `pair`, then NAIP and the permit record, and
  write it up only as what those show.
- **"Smallest fill", "Smallest new open water" and "Smallest new land (water loss)"** work like the forest
  line. At the frozen floors a fill flag needs about a quarter of the zone (3 × 0.081 for the SCL bare share)
  to read as newly bare, and a water or land flag about an eighth (3 × 0.041). Draw marsh zones tight around the work you expect, not around
  the whole tract.
- **FILL-LIKE CHANGE / NEW OPEN WATER / NEW LAND (water loss)** lines give the onset window, the scene
  count and the last flagged scene, roughly how many acres read as fill, water or lost water beyond the
  baseline, and where the window falls among the events. The JSON key for land is `land`.
- **burn-like departure** lines give dates only. They are never flagged.
- "No persistent fill, open-water or land change detected through DATE" carries the same limits as a quiet
  forest series.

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
- **A fill-like surface is not proof of fill.** In marsh it means a dry, bright, low-NDTI surface appeared
  and stayed. Known gaps:
  - Wet hydraulic fill (fresh slurry, dredged sediment) is dark in SWIR and high in NDTI, so it reads as
    fill only once it dries. Placement into open water, such as beach nourishment or marsh creation, turns
    water into wet sand: the fill flag does not see it, and only the land flag can. In tuning, one Gulf-shore
    placement area read 98 % water and never raised the fill share.
  - New land is water that stopped reading as water. Accretion, a falling lake or a long dry spell the
    control does not share can produce it too, and wet sand under shallow water may still read as water.
    At the M1 validation site, new sand dropped the zone's water share past its threshold while Sentinel-2's
    scene classifier still called it water, so the land flag, which needs both, missed it. A visible lobe
    with no land event is not evidence that nothing was placed: run `pair` and read the `--verbose` water
    column.
  - A paved road fails the red floor, so asphalt is not counted. Fresh shell, limestone and sand are.
  - Salt pannes and natural bare flats are mineral surfaces too (Enwright et al. 2023). A control of the
    same marsh type removes most of that, but a growing panne is a natural change.
  - The open-water cut is MNDWI 0, but the best threshold varies from scene to scene (Reis et al. 2021).
    Each zone is compared with its own baseline and a control, so a biased cut largely cancels. Still,
    `water_share` alone is not a measured area of open water.
  - Fill that is graded flat and revegetated within a few weeks, or that falls in a long cloudy gap, can
    be missed.
- **Not who.** Utility right-of-way crews, a parish drainage crew under its own permit, a timber buyer and
  the developer all look the same from orbit. Check every permit on the ground first. Marsh has its own
  list under [Marsh mode](#marsh-mode).
- **10 m and 30 m pixels.** A haul road or a single pad under the "smallest clearing" figure is
  invisible here; NAIP or a ground photo is the only way to see it.
  `bayou-lab:satellite-sharpen` (bayou-lab plugin, if installed) draws a 2.5 m version of a scene beside the
  real 10 m pixels. It is model output that can invent detail, and it found no more known lines than plain
  enlargement did, so use it only to pick where to look in NAIP, never as evidence.
- **A quiet series is a finding, not an all-clear.** "No persistent change detected through <last usable
  date>" covers only those zones, at that resolution, through that date. Cloudy months leave gaps; say
  how long the gap before the last usable scene is.
- **Hand-traced zones** inherit the tracing error of the figure they came from; say so and give the
  source figure.
- Imagery is public: credit "Copernicus Sentinel data, processed by ESA; Microsoft Planetary Computer"
  or "USGS Landsat". Do not fly a drone over the site (R.S. 14:337).

## Validation status

**Forest mode.** Tier: exploratory, backtested once. The evidence is the [backtest](#backtest-known-outcome)
with a known outcome (2026-12-05) and the quiet-zone checks beside it. No pass rule was declared before
that run.

- 2026-12-20, post hoc bug fix: NDVI and NBR now use the guarded ratio ([Marsh mode](#marsh-mode)).
  Results change only on pixels whose band sum is zero or below. Cached replies are refetched because the
  expressions changed. Regression check after the fix (2026-12-21): a refetched Sentinel-2 series over the
  backtest site, 2024 to 2026, gave the same `check` result as the previous release. NDVI or NBR values moved
  on 17 of the usable zone-scenes, and no flag changed.

**Marsh mode.** Tier: failed for land; fill and water untested, because their only positive case was INCOMPLETE.
All three flags stay UNVALIDATED. Run 2026-12-21; the results are under **Last result** below.

- **Frozen 2026-12-21**, from tuning scenes only: Vermilion Parish quiet marsh, three FIRMS-dated burns,
  three shell and limestone yards, and two LA 82 road strips, 2019 to 2026. Validation zones were read only
  up to their baseline dates.
  - Fill: NDTI < 0.10, B04 > 0.10 and B11 > 0.20. Water: MNDWI > 0.
  - Floors: water share 0.0414, SCL water 0.0222, fill share 0.02, SCL bare 0.0808, NBR 0.0937. These are
    the 75th percentile of the band spread on quiet and baseline pairs; for fill share see below.
  - Persistence: fill 3 scenes over 15 days (the longest burn-driven fill departure, none, plus 15 days);
    water 2 scenes over 10 days; land 3 scenes over 15 days, as fill. k = 3.
- **Post hoc**, made after seeing tuning data and before any validation case:
  - the fill rule (the bare-soil index was replaced by the NDTI rule above, approved 2026-12-20);
  - the SCL class 2 gate;
  - the guarded ratios (bug fix; `nbr_mean` is a marsh metric);
  - the fill share floor, kept at 0.02 because the 75th-percentile rule gave 0 (quiet marsh reads exactly
    0, so its spread is 0);
  - the land flag (2026-12-21), added because the M1 baseline showed beach placement reading as wet sand
    in water, which the fill flag cannot see. Same floors, fill's persistence, no new tuning;
  - the zone-side water test for land and water (2026-12-21). The first land check on the tuning zones gave
    5 false events, all from a control flooding (see [Marsh mode](#marsh-mode)); with the test, the tuning zones gave 0
    fill, 0 water and 0 land events.
- **Pass rules** (written 2026-12-21, before any validation run):
  - **M1, land:** Freshwater Bayou beach nourishment (Corps, Vermilion Parish), with dredging from
    2026-09-07 to 2026-10-22. It passes if a land event in the placement zone has an onset window that
    overlaps that period. (Written with the land flag, post hoc to the M1 baseline, before any M1 scene
    after its baseline was read.)
  - **M1, fill:** the same site and period, run and reported, but no longer a positive case for fill (post
    hoc, 2026-12-21). Expected to fail: the 2023-24 placement read as wet sand in open water.
  - **M2, fill:** the Calcasieu Pass LNG terminal pad (FERC CP15-550, Cameron Parish), on brackish marsh.
    It passes if a fill event in the pad zone has `onset_after` ≥ 2019-01-01 and `first_seen` ≤
    2019-05-18, which is 60 days after full site preparation began on 2019-03-19.
  - **M2, water:** the dredged berth recess at the same terminal. The operator's monthly status reports
    to FERC date the dredging from November 2019 ("Started") to May 2020 ("Completed"), so the period is
    2019-11-01 to 2020-05-31. It passes if a water event in the recess zone has an onset window that
    overlaps that period. (Dates found and this rule completed on 2026-12-21, before any validation run.)
  - **M3, both:** two managed Chenier Plain marsh areas in Vermilion Parish with FIRMS-dated winter burns,
    each with its own control. It passes if there is no fill, water or land event from 2019-01-01 to
    2026-12-17;
    burn-like reports are allowed. Each zone needs at least 8 tested scenes in each of at least two
    December-March seasons, and at least one FIRMS-dated burn inside an M3 zone in a tested season.
    Otherwise M3 is INCOMPLETE, not passed. The baseline runs to 2020-08-26, the day before Hurricane Laura,
    which is what `check` picks from the first `--event`. It closes before both hurricanes and before any FIRMS
    detection within 500 m of an M3 zone or control. (Clarification written 2026-12-21, before any M3 scene was
    read.)
  - **Promotion:** a flag type passes only if all its positive cases and M3 pass. A type with no
    qualifying positive case stays UNVALIDATED. Positive cases: fill M2; water M2; land M1.
- **Last result** (2026-12-21, frozen numbers, Sentinel-2 through 2026-12-15). No flag type passed.
  - **M1, land: FAIL.** 186 paired scenes were tested, including 5 in the dredging period, and there was no land
    event. Post hoc reading, not a rescore: from 2026-10-13 the zone's water share fell past its threshold
    (as low as −0.50 against a threshold of 0.12), and the zone's own water share dropped as well. The SCL water class
    hardly moved (−0.05 at most, against a threshold of 0.12–0.17), and land needs both. The Sentinel-2 scene
    classifier kept calling the new sand water. Crops from 2026-12-10 and 2026-12-15 show a new lobe with a sharp edge
    filling most of the zone, and an unchanged control. NASA's OPERA disturbance alert (30 m) confirms general
    disturbance on about 50 pixels of the zone in 2026-10 and on none in the control. A land rule that needs only
    the water-share test would have to be tested on a new case, with its pass rule written first.
  - **M1, fill: FAIL**, as expected: no fill event.
  - **M2, fill and water: INCOMPLETE.** The control was usable on 40 of 321 scenes and on none from 2019-03-21 to
    2020-12-29. Its clear share on near-cloudless scenes fell from about 0.91 in 2018 to 0.74–0.83, just below the
    0.9 gate, and its vegetation share fell to near zero by 2021, so the control itself changed. That left no paired
    scene in 2019-03-21..2019-05-18 for fill (the pad's own fill share went from 0 to 0.81 over those weeks,
    unpaired and not scored), and no paired scene in the dredging period for water. Retesting needs a new control,
    with its pass rule written before its data are read.
  - **M3: INCOMPLETE.** Neither zone had a fill, water or land event. `m3a-rainey` qualifies: 2023 and 2026 had 8 or
    more tested scenes, and the burns of 2023-03-05 and 2026-03-03 fall in them. `m3b-inholding` has only one
    such season (2026; 2023 had 7). Neither zone had a burn-like run, although OPERA confirms vegetation loss
    from the 2026-03 burn on about 24 ac of `m3a-rainey`.

**Radar (Sentinel-1, forest zones).** Tier: failed. The flag is UNVALIDATED; the result is below.

- **Frozen 2026-12-24**, from tuning cells only: nine 40-acre pine cells and a control in Vernon Parish (orbit
  ascending:63, 2018-2023), three of them clearings dated by the Sentinel-2 check and six quiet.
  - Metric: VH/VV in dB, zone minus control. Fall of more than 3 × max(band spread, 0.2 dB), on at least 3 passes
    spanning at least 24 days.
  - VH alone was tried first and dropped: at the same settings it flagged those clearings 38 to 170 days after Sentinel-2
    did and raised one false alarm. The ratio took 2 to 26 days and raised none.
- **Pass rule** (written 2026-12-24, before any radar over the test cells was read). Test cells are 40 acres, picked and
  dated from Sentinel-2 only. Baseline through 2019-12-31, series 2018-2023.
  - **R1, clearings:** Washington and Tangipahoa Parish pine (orbit ascending:165). A cell qualifies if its first
    Sentinel-2 event has an onset window of at most 120 days and covers at least half the cell. Every qualifying cell
    must be flagged, with `first_seen` after the Sentinel-2 `onset_after` date and no later than 60 days after the
    Sentinel-2 `first_seen` date. At least 3 qualifying cells are needed, or R1 is INCOMPLETE.
  - **R2, quiet pine:** six undisturbed cells in the same area. No radar event.
  - **R3, flooded forest:** six undisturbed cells of Atchafalaya Basin bottomland forest, which floods most years. No radar
    event.
  - **Promotion:** R1, R2 and R3 must all pass.
- **Result** (2026-12-24, frozen numbers): **not promoted.**
  - **R1: FAIL.** All six candidate cells qualified. Three were flagged in time (3, 11 and 41 days after Sentinel-2's
    `first_seen`), one was 137 days late, and two neighbouring cells that Sentinel-2 dates to July-August 2023 were never
    flagged through December 2023.
  - **R2: PASS.** No event on six cells, 153 passes each.
  - **R3: PASS.** No event on six cells, 173 passes each (orbit ascending:63). River stage was not checked, so how many of
    those passes saw standing water is unknown.
  - Post hoc, output only: `check` first printed a "began after" date for radar, as it does for Sentinel-2. For the late
    cell that date was four months after the clearing. Radar now prints only a "by" date. The flag rule did not change.
  - A new rule needs new test cells: these are used.

**OPERA DIST-ALERT as a second check (forest zones).** Tier: failed. `alerts` is UNVALIDATED; the result is below.

- **Pass rule** (written 2026-12-28, before any alert tile over the test cells was read). A 40-acre cell is alerted on the
  first day when confirmed loss of 50% or more covers at least 10% of its pixels. Every clearing that Sentinel-2 dates to
  2023 or later (onset window up to 120 days, at least half the cell) must be alerted after its `onset_after` date and
  within 60 days of its `first_seen` date, and none of 12 quiet cells may be alerted.
- **Result** (2026-12-28, daily layer 2023-01-01 to 2026-12-20): **FAIL.**
  - **Clearings: FAIL.** Three of five pine cells were alerted in time, 8, 15 and 34 days after Sentinel-2's `first_seen`.
    Two neighbouring cells cleared in July-August 2023 never were. The radar test missed the same two.
  - **Quiet cells: PASS.** No alert on six pine and six Atchafalaya cells.
  - Outside the rule, 3 of 95 more quiet cells were alerted. On Sentinel-2 crops two are real partial clearings and one is
    open field with no visible forest cut.
- **Why it missed** (post hoc): the layer did mark both missed cells as confirmed loss, on 95% and 87% of their pixels, but
  almost all of it in the "under 50%" class, which the rule ignored.
- **What `alerts` uses now** (2026-12-28, chosen after seeing these results, so not a test): the frozen reading, plus confirmed
  loss of any size over at least half the zone. On the same used cells, through 2026-11-20, it reports all five clearings, 7
  to 32 days after Sentinel-2, and alerts on 7 of 107 quiet cells. Of those seven, two are real partial clearings, one is
  open field, and four were not looked at.
- To validate it, freeze this rule and run it on new cells: these are used.

## Not built

- No campaign-watch adapter yet: rerun `series` and `check` after each clear week during buildout (the
  cache makes reruns cheap).
- Radar in marsh: it needs a water-level control (gauge or tide at each pass) that does not exist yet. See
  [Radar series](#radar-series).
