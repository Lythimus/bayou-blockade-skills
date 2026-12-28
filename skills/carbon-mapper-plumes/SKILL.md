---
name: carbon-mapper-plumes
description: "Use for whether aircraft or satellites have recorded a methane or CO2 plume at a plant, landfill, well site or any lat/lon: each published plume's date, rate, uncertainty and distance, and how many clear days the place was looked at with none published. Carbon Mapper data, no key, non-commercial use."
argument-hint: <lat> <lon> [--radius-m 1000] [--start YYYY-MM-DD] [--end YYYY-MM-DD] [--csv FILE] [--json]
allowed-tools: Bash, AskUserQuestion
metadata:
  freshness-cadence: "semiannual"
  freshness-watch: "api.carbonmapper.org/api/v1/catalog plumes/annotated and scenes/annotated: keyless access, field names, hide_emission, count and bbox_count totals, intersects testing the image's true outline; carbonmapper.org/terms version; whether the product guide says which images are searched for which gas, or which passes count as null detects; geodata.epa.gov FRS_INTERESTS layers 3 and 23"
  freshness-sources: "Carbon Mapper Terms of Use | irregular | 2026-01-13 | -; Carbon Mapper Product Guide | irregular | v1.1.7, 2026-10-07 | -"
  freshness-verified: "2026-12-26"
---

# Methane and CO2 plumes near a point

Lists the plumes Carbon Mapper has published near a plant, from aircraft (Global Airborne Observatory,
AVIRIS-NG, AVIRIS-3), the EMIT instrument on the space station and the Tanager satellites. It also
counts the clear days each instrument looked and nothing was published. Needs only Python and `curl`.

It gives no averages, annual totals or comparison with reported emissions. For CO2 rates against a
plant's reports use `bayou-lab:satellite-co2` (bayou-lab plugin, if installed); for the reports
themselves, `bayou:epa-ghgrp-search` and `bayou:epa-campd-search`.

## Run

```bash
C="${CLAUDE_PLUGIN_ROOT}/skills/carbon-mapper-plumes/plumes.py"
python3 -I "$C" 30.00096 -90.40387                          # everything within 1 km
python3 -I "$C" 29.98528 -90.39278 --radius-m 2500          # a large site
python3 -I "$C" 30.00096 -90.40387 --start 2025-01-01 --csv plumes.csv
```

- **Centre the point on the plant's units.** Get coordinates from `bayou:facility-coordinates`, then
  check them on a map. A registry's point can be far off: the one EPA lists for Valero St. Charles is
  1,036 m from the nearest plume, so 1 km finds none and 2.5 km finds 50. If the output says "JUST
  OUTSIDE THE CIRCLE", fix the point or widen the radius before reporting.
- The radius is at most 5,000 m. A wide one takes in more neighbours, and more images that cover only part of it.
- Exit 5 means the source failed or returned an incomplete list. Report that; it is not "no plumes".

## Reading the result

- **"NEVER LOOKED AT"** means no image covers the point. Never report it as "no plumes".
- **"NO CLEAR LOOK"** means images exist, but none is both clear and covers the whole circle.
- **Clear day** means at least one pass that day with cloud at or below 25% whose image covers the
  circle's centre and its four compass points. Aircraft often pass several times a day, so quote days,
  not passes. A plume seen on a cloudy or partial pass is still listed.
- **"None published" is not "nothing emitted".** The plume may have been below the detection limit,
  or held back in quality review. Carbon Mapper's own wording is that a null detect *suggests* the
  source was under the limit in those conditions.
- **Empty satellite days are weak evidence.** Carbon Mapper lists "null detects" for each source it has
  mapped (the portal's "Include Null Detects" box). At 70 Louisiana sources on 2026-12-26 it listed all
  348 clear aircraft passes with no plume, but only 32 of 390 clear EMIT and Tanager passes. Its rule
  isn't documented. So this skill's empty days can exceed the portal's: at Waterford 1 & 2 the
  portal counts 4 empty days, all aircraft. Quote aircraft and satellite days separately.
- **The two gases are counted apart, and the search itself is not documented.** Neither the API nor
  the product guide (v1.1.7) says whether every image was searched for both gases. Say so whenever
  you quote a count of empty days.
- **Keep instruments apart.** Their detection limits differ. The guide gives one only for Tanager and
  methane: 90 to 180 kg/h at 90% probability, in reference conditions.
- **"Rate not published" is not zero.** Carbon Mapper withholds many rates (52 of 113 plumes around
  Norco, 2026-12-26) and doesn't give the reason in the record.
  The portal shows these as "Not yet quantified".
- **A rate is one moment**, in kg of that gas per hour. Never multiply it to a day or a year. Always
  give the uncertainty with it; the guide doesn't say what confidence level it stands for, and it is
  sometimes larger than the rate.
- **The portal's map bubbles count sources, not plumes.** A source is a group of plumes of one gas and
  sector close together, seen on any number of days. Norco showed 16 on the map and Taft 7 on
  2026-12-26; the API lists the same 16 and 7 sources, made of 51 and 38 plumes. To compare with
  this skill's list, open each source and count its plumes.
- **Recent passes are missing.** Tanager images are published about 30 days after the pass, sometimes
  later.

## Do not name the emitter from distance

The plant list shows EPA-registered major air sources and Toxics Release Inventory reporters within
twice the radius. River plants sit side by side, wind moves a plume, and small sites, wells, pipelines
and landfills may be missing from the list. Write "a plume was recorded 500 m from the plant's listed
point, with these other plants nearby". To go further, look at the plume image and the wind
(`bayou:wind-history`).

Image links in Carbon Mapper's records stop working after about an hour, so cite the plume ID, which
is stable. The record at `.../catalog/plume/<plume id>` gives fresh links.

## Terms (carbonmapper.org/terms, version of 2026-01-13)

- **Non-commercial use only**, and in support of cutting greenhouse gases through mitigation,
  awareness or policy. Selling it, including as a paid-membership benefit, is not allowed.
- **Credit every use:** "Data by Carbon Mapper".
- **Share-alike.** A page, chart or file made with the data must carry the same non-commercial and
  credit terms. Tell the user this when the result will be published.
- The licence can be withdrawn, so this skill stores none of the data. Don't commit its output.

$ARGUMENTS
