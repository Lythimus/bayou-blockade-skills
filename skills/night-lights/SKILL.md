---
name: night-lights
description: Flaring and night lights at a plant, from public satellite products, with no key. Annual flared-gas volume per flare site, 2012-2024, from the Earth Observation Group's VIIRS Nightfire releases (upstream, refinery, LNG and gas-processing sheets), followed across years by distance because site IDs change, with "not in catalog" kept apart from zero. NASA Black Marble night radiance (VNP46A2 gap-filled, through NASA GIBS) over named zones, such as the plant, a ring beyond its fenceline, a refuge or a neighbourhood, set against a dark control, as monthly or yearly medians around a start-up or permit date. Use to check an applicant's "rare, emergency-only flaring" claim against what its own or comparable plants did, to set satellite flaring beside ERIC, GHGRP and WebFIRE flare reports, to date when a plant's lights came on, or to measure light spilling toward homes, refuges and coastal bird landfall. Estimates only, with stated detection limits. It does not give nightly detections, which are licensed, or the daytime SWIR flare method, which is in bayou-lab.
argument-hint: flares --near LAT,LON | radiance --near LAT,LON --ring 2,5 --control-near LAT,LON --from DATE --out CSV | summary --series CSV --event DATE:LABEL
allowed-tools: Bash, Read, AskUserQuestion, Skill
metadata:
  freshness-cadence: "semiannual"
  freshness-watch: "EOG global_gas_flare.html legacy annual xlsx links (global_flare_data/*.xlsx, headers and sheet names, a 2025 legacy file or none); MYC25Q4 Zenodo release (upstream only) and whether LNG/refinery data becomes public; VNF Data Use License terms and tiers (payneinstitute.mines.edu/viirs-nightfire-licensing/); GIBS WMS GetMap for VIIRS_{SNPP,NOAA20,NOAA21}_GapFilled_BRDF_Corrected_DayNightBand_Radiance, its date ranges, and colormap v1.3 VIIRS_DayNightBand_At_Sensor_Radiance.xml (180 bins, 38.2 top); LAADS VNP46A2/A3/A4 v2 CMR IDs (C3365931269-LAADS, C3860061042-LAADS, C3860065683-LAADS) and whether OPeNDAP still needs Earthdata login"
  freshness-sources: "EOG VIIRS Nightfire legacy annual flare volumes (series may have ended) | annual | 2024 file written 2025-07-30 | 2026-08; EOG MYC25Q4 upstream flaring (Zenodo 10.5281/zenodo.23091822) | annual | MYC25Q4 v1.0 | 2027-03; VNF Academic Data Use License | irregular | 2026-01-26 | -; GIBS VIIRS DNB colormap | irregular | v1.3 | -"
  freshness-verified: "2026-12-05"
---

# Night lights and flaring

A flare is waste gas burned in the open. Applicants describe it as rare and for emergencies. Self-reported
inventories (LDEQ ERIC, EPA GHGRP, the flare-event tables in WebFIRE reports) count what the operator measured or
estimated. A satellite gives an independent annual figure for every flare bright enough to see, and a night
radiance series shows when a plant's lights came on and how far they spill.

Two uses:

1. **Accountability.** Does the applicant's flaring claim match what its existing plant, or comparable plants,
   did in their first years? Do satellite volumes agree with what was reported?
2. **Ecology and neighbours.** How much brighter did the marsh, refuge or neighbourhood around a comparable plant
   get after start-up, compared with a dark control? This matters where migrating birds make landfall on the
   coastal cheniers. Dark-sky tourism is not a realistic argument in south Louisiana.

## Script

Standard library only. It caches everything under `~/.cache/bayou/night-lights/`.

```bash
N="${CLAUDE_PLUGIN_ROOT}/skills/night-lights/nightlights.py"

# Flaring: every EOG flare site within 5 km, year by year, 2012-2024.
python3 -I "$N" files                                   # the nine EOG files (12 MB in all), sizes, cached or not
python3 -I "$N" flares --near 29.7712,-93.3346 --radius-km 5 --out flares.csv

# Night lights: the plant, a 2-5 km ring around it, and a dark control, every 15 days.
python3 -I "$N" layers                                  # GIBS date ranges and gaps per satellite (6 MB, cached a day)
python3 -I "$N" radiance --near 29.7712,-93.3346 --radius-km 1 --ring 2,5 --control-near 29.95,-93.45 \
    --from 2016-01-01 --to 2024-12-31 --step-days 15 --out radiance.csv
python3 -I "$N" summary --series radiance.csv --by year --control control \
    --event 2019-02-01:"site work" --event 2022-01-19:"first LNG"

# Or named zones: premature-construction's zones.geojson works as is (properties.name, role target|control).
python3 -I "$N" radiance --zones zones.geojson --from 2012-02-01 --out radiance.csv
```

`flares` reads the nine legacy annual workbooks. It normalizes their headers, which change almost every year,
and their type codes. It then groups rows within `--match-km` (default 1 km, about one and a half VIIRS M-band
pixels) into one site. For each site and year it prints BCM, MMscf (1 BCM = 35,314.7 MMscf), detection frequency
(the share of clear-sky overpasses with a detection), clear-sky observations, the number of rows summed and the
calibration slope.

`radiance` asks the GIBS WMS for one small PNG per sampled date. Each pixel is 15 arc-seconds, Black Marble's own
grid, so a 1 km circle is about 17 pixels. It decodes the PNG's grey levels back to radiance bins through the
published colormap and writes one row per date and zone:

- pixel counts: valid, no data, unmapped and saturated;
- the median bin;
- the mean of the bin midpoints.

`summary` takes the median of those per-date means by month or year. It drops dates with fewer than half the
zone's pixels valid, prints the zone-to-control ratio, and compares the periods before and after each `--event`.

Exit status: 0 ran, 2 a source failed, 3 bad input.

## Sources and access (verified 2026-12-05)

| Source | What it gives | Access |
|---|---|---|
| EOG legacy annual flare volumes, `eogdata.mines.edu/global_flare_data/*.xlsx`, linked from `products/vnf/global_gas_flare.html` | Per site and year: BCM, detection frequency, clear observations, temperature, type. Upstream oil and gas, refinery and oil-processing, LNG and gas-processing, and (2020 only) midstream | No login, 1-4 MB each. **No license is stated** on the page or in the files. The working assumption is that attribution is required. |
| EOG MYC25Q4 (Zenodo `10.5281/zenodo.23091822`), 2012-2025 | Upstream sites only, with new calibration; 27.8 MB site file | CC BY-NC 4.0. **Excludes LNG and refineries**, so it is useless for Louisiana's industrial corridor. A separate series: never append it to the legacy numbers. |
| NASA Black Marble VNP46A2 via GIBS WMS, layers `VIIRS_{SNPP,NOAA20,NOAA21}_GapFilled_BRDF_Corrected_DayNightBand_Radiance` | Daily gap-filled, BRDF-corrected DNB radiance at 15 arc-seconds. SNPP from 2012-01-19, NOAA-20 from 2018, NOAA-21 from 2023, with gaps (run `layers`) | No key. Colormap `colormaps/v1.3/VIIRS_DayNightBand_At_Sensor_Radiance.xml`: 180 grey bins from 0 to 38.2 nW/cm²/sr, plus a top bin for everything brighter |

**Dead ends and why:**

- **VNF nightly detections** (`eogdata.mines.edu`): since 2025-01-10 they are released only under a Data Use
  License, and since 2026-06-01 programmatic access is for paid subscribers only. The free one-year license
  (agreement dated 2026-01-26) is for students and university researchers. A community group falls under the
  paid non-profit tier (eog@mines.edu). Its terms also bar:
  - redistributing the data in machine-readable form;
  - publishing a year's flared volumes before EOG does;
  - public nightly profiles finer than weekly.

  If a partner holds a license, nightly data is the only way to date individual flaring events. Keep it inside
  that partner's work, with the license's notice.
- **AppEEARS** has no Black Marble product, only VIIRS land surface temperature.
- **LAADS OPeNDAP and HDF5 downloads** of VNP46A2/A3/A4 v2 give true radiance with quality flags. The CMR IDs are
  C3365931269-LAADS (A2 daily), C3860061042-LAADS (A3 monthly) and C3860065683-LAADS (A4 yearly); NOAA-20 is
  C3370789118-LAADS, C3860058910-LAADS and C3816918646-LAADS. They are not used here because:
  - every request redirects to an Earthdata login;
  - the files are HDF5, which needs h5py;
  - one 10°×10° tile is 17-80 MB per month or year.

  Building on them would need four things. The user creates an Earthdata token and stores it as
  `EARTHDATA_TOKEN`; never script the password. Install h5py. Warn about size before downloading (14 years of
  yearly tiles is about 1.1 GB per tile). Louisiana spans tiles h08/h09 × v05/v06, split at 90° W and 30° N.
  That work belongs in bayou-lab.

## Reading the flaring table

- **"Not in catalog" is not zero.** No row within the match distance that year can mean any of these:
  - the flare was below the detection limit;
  - it was too cloudy;
  - the flare was missed;
  - EOG changed its catalog.

  Example: the Norco refinery flare (29.998, −90.400) appears only in 2020-2023. No row lies within 4 km of it in
  2012-2019 or in 2024. The table cannot tell you whether the refinery flared in those years. ERIC, GHGRP and
  WebFIRE can.
- **"Listed, no clear-sky observation"** is a 2012-2016 row with zero clear observations. Its BCM of 0 is not a
  measurement.
- **Calibration break.** 2012-2016 uses slope 0.0298 and 2017-2024 uses 0.029353. A step at 2016/2017 can come from
  the method rather than the plant.
- **Type codes are EOG's, not the facility's.** EOG's "refinery" class covers petrochemical plants: in St. Charles
  Parish the Union Carbide (Dow) St. Charles plant and Bayer's Luling site are typed "refinery". Resolve each site
  to a facility before naming it, with `facility-coordinates`, `epa-frs-crosswalk` or an ECHO radius search. Say
  "resolved by proximity" until a permit or the operator's own report puts the flare there.
- **Detection frequency matters as much as BCM.** 0.9 means the flare was seen on nine clear nights in ten, so it
  burns steadily. 0.1 means occasional events. Both can integrate to the same annual volume.
- **Volume to emissions.** EOG reports gas volume. ERIC reports tons per pollutant and GHGRP reports CO₂. Methane
  burned completely gives about 1.86 kg CO₂ per m³ at 15 °C and 1 atm, which is about 1.86 Mt CO₂ per BCM.
  Refinery fuel gas carries hydrogen and heavier hydrocarbons, so the true figure can sit well above or below
  that. Use the conversion only as an order-of-magnitude check, and state the assumption. The closest
  like-for-like comparisons:
  - flare-stack CO₂ under GHGRP Subpart Y (refineries) or Subpart W (LNG, gas processing), from
    `epa-ghgrp-search`;
  - the flare release points in `ldeq-eric-emissions`;
  - the flare-event tables required by 40 CFR 63.670(o), from `epa-webfire-reports`;
  - unauthorized-release reports, from `incident-log` and EDMS.
- **Credit every table or figure**: "Source: VIIRS Nightfire, Colorado School of Mines." Cite Elvidge et al. 2016,
  *Energies* 9(1):14. Publish figures and summary tables, not EOG's rows as a downloadable file.

## Reading the radiance series

- **Bins, not values.** GIBS publishes an image, not the data. Each pixel decodes to a bin 0.1-0.5 nW/cm²/sr wide.
  On 2026-12-05 every pixel of a test crop matched a colormap entry exactly, even though 69 grey levels in that
  range are absent from the map. So GIBS resamples by nearest neighbour and the bins are real. A run that reports
  unmapped pixels means GIBS changed its rendering: stop and re-check.
- **Saturation at 38.2.** A plant's own pixels hit the top bin. Calcasieu Pass did from 2022. A saturated
  zone's mean is a floor, marked `+`. Measure spill-over in a `--ring` beyond the fenceline, where pixels do not
  saturate.
- **Gap-filled means stale under cloud.** VNP46A2 fills cloudy nights with the last clear retrieval, and the PNG
  carries no quality flag. Never report a daily change; read months or years.
- **Use a control.** A dark area of the same land cover at a similar distance from the coast, outside every
  plant's ring. A rise in the zone with none in the control is the site. A rise in both is regional: moonlight
  residue, sensor drift or growth. Exclude water from zones and controls where you can; open water reads near
  zero and dilutes a mean.
- **One satellite per series.** SNPP and NOAA-20 disagree by up to a factor of two on small zones. Over the same
  St. Charles zones, 2024-2026, one woods zone read 5.65 on SNPP and 10.98 on NOAA-20 in 2025. Run each layer
  separately. The SNPP layer has gaps (2022-07-27 to 2022-08-10, others in 2024 and 2026) and on 2026-12-05 ended
  2026-11-02.
- **Not a light-pollution class.** Falchi et al. 2016's world atlas classes are modelled artificial zenith sky
  brightness, a ratio to the natural sky. They are not the upward radiance a satellite pixel measures. The
  0.25/1/4/15/50 nW/cm²/sr cut-offs some tools attach to that paper do not convert one into the other. Report
  radiance and its change against a control. Don't label a pixel with an atlas class.
- **Not bird deaths.** Radiance over a refuge or chenier shows light reaching it, not harm. Pair it with:
  - refuge and Important Bird Area boundaries, from `la-species-cultural-review`;
  - the spring and fall trans-Gulf migration windows;
  - published literature on artificial light and migrant attraction.

  Make the claim no stronger than that.

## Backtest: Calcasieu Pass LNG, Cameron Parish (known outcome)

The dates, from Venture Global's and trade-press reports (S&P Global, Argus, Oil & Gas Journal, World Oil):

- site work under way by February 2019 (Oil & Gas Journal; the year is inferred from its August 2019 article);
- FID in August 2019;
- first LNG in January 2022;
- first cargo on 1 March 2022;
- commercial operation in April 2025, after the longest commissioning period of any US LNG plant.

ECHO lists "Kiewit Louisiana Co. - Calcasieu Pass Terminal" and "Venture Global Calcasieu Pass Phase 2" records
within 1.5 miles of the flare point.

- **Flaring.** One `lng` site at 29.7712, −93.3346. It is not in the catalog in any year from 2012 to 2021, then
  reads:

  | Year | BCM | MMscf | Detection frequency |
  |---|---|---|---|
  | 2022 | 0.0167 | 590 | 0.39 |
  | 2023 | 0.0038 | 135 | 0.22 |
  | 2024 | 0.0025 | 87 | 0.19 |

  Flaring appears in the year of first LNG and continues through all three commissioning years before commercial
  operation. An applicant that promises "flaring only during start-up" should say how long start-up lasts.
- **Lights.** SNPP medians every 15 days, with the 1 km site, the 2-5 km ring and a marsh control at 29.95, −93.45:

  | Period | Site | Ring | Control |
  |---|---|---|---|
  | 2016-2018 | 4.3-4.6 | 1.6-2.1 | 0.26-0.30 |
  | 2019 | 19.2 | 1.7 | 0.26 |
  | 2020 | 35.5 | 2.1 | 0.18 |
  | 2022-2024 | 38.2+ (saturated) | 2.0-2.6 | 0.35-0.41 |

  The plant's lights came on with site work in 2019, three years before first LNG and before any flaring. The ring
  includes Cameron's own lights and moved little. Light stayed within about 2 km at this resolution.

## Boundary with bayou-lab

Derived flaring estimates with their own uncertainty belong in bayou-lab row 3, "Flaring: VIIRS Nightfire and
daytime SWIR vs reported flaring". That covers:

- the daytime Sentinel-2/Landsat SWIR flare method;
- detection-limit modelling;
- nightly detections under a license;
- the Earthdata/HDF5 Black Marble route.

This skill retrieves published products and sets them beside what was reported. Point to bayou-lab, if
installed, for anything finer.

## Honesty limits

- EOG volumes come from a calibration against controlled flare tests, with stated uncertainty. They are an
  estimate.
- A Louisiana plant with no hotspot is not proven not to flare. Small, enclosed or short events fall below VIIRS's
  limit at night, and so do events on cloudy nights.
- The legacy annual series stops at 2024, and EOG did not say whether it will continue. For 2025 and later,
  self-reports are the record, unless a partner holds a VNF license.
- Radiance at 15 arc-seconds (about 460 m) blurs a plant into its neighbours. Name the zone and its pixel count.
- Coordinates in these files are EOG's. Measure distances to homes with `geo-distance` or
  `parish-assessor-gis`, not by eye.

## Question bank

`lighting-flaring` rows `LFL-001` to `LFL-005` in `skills/permit-analysis/questions/question-bank.csv`.
