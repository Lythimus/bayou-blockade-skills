# Reference monitor data: shared output schema

Two emitters write rows in this one shape:

- `skills/public-air-monitors/aqs.py`: EPA AQS data, from the keyless AirData pre-generated
  files or the keyed AQS Data Mart API.
- `skills/epa-webfire-reports/fenceline.js`: refinery fenceline benzene (40 CFR 63.658,
  sampled by EPA Method 325A/B), read from EPA's Benzene Fenceline Monitoring Dashboard.

Downstream consumers, such as bayou-lab's ESAT source apportionment (row 7) and sensortoolkit
collocation audit (row 8), read only this header. Both emitters print it with
`--print-header`, and the tests check that the two headers are identical and match the table
below. A new column goes into this file, both emitters and the tests in the same change.

Values are carried **as published**. Nothing is converted or recomputed: no unit conversion,
no gap filling, no recalculated Δc, no AQI. Read the cautions at the end before comparing any
two sources.

## Columns (CSV, UTF-8, this order)

| # | Column | Meaning | AQS (AirData / Data Mart) | Fenceline dashboard |
|---|---|---|---|---|
| 1 | `source` | Where the row came from | `aqs-airdata` or `aqs-datamart` | `epa-fenceline-dashboard` |
| 2 | `network` | The program behind the measurement | `AQS` | `refinery-fenceline-63.658`: the dashboard's program, stamped on every row it holds, including terminals such as IMTT St. Rose; not a finding about each facility's regulatory basis |
| 3 | `site_id` | Stable site key | `SS-CCC-NNNN` (state, county, site) | facility FRS ID |
| 4 | `poc` | Parameter occurrence code: separates instruments at one site and parameter | POC | empty |
| 5 | `monitor_id` | The sampler or monitor within the site | `SS-CCC-NNNN-PPPPP-POC` | sampler name as reported (e.g. `SN-19`) |
| 6 | `site_name` | Name as published | Local Site Name (daily files and Data Mart only) | standardized facility name |
| 7 | `latitude` | Decimal degrees | site | the sampler's own coordinates |
| 8 | `longitude` | Decimal degrees | site | the sampler's own coordinates |
| 9 | `datum` | Horizontal datum | as published (NAD83, WGS84) | empty (not published) |
| 10 | `parameter_code` | AQS parameter code | e.g. `45201` | `45201` (AQS code for benzene, for joining) |
| 11 | `parameter` | Name as published | e.g. `Benzene` | `Benzene` |
| 12 | `method_code` | AQS method code | as published | empty |
| 13 | `method_type` | Regulatory tier | `FRM`, `FEM` or `Non-FRM` (hourly files and Data Mart only; empty in daily files) | `Method 325A/B` |
| 14 | `method_name` | Method as published | as published | empty |
| 15 | `sample_start_local` | Start, local standard time, ISO 8601 | hourly: `YYYY-MM-DDTHH:MM`; daily: `YYYY-MM-DD` | `YYYY-MM-DD` |
| 16 | `sample_start_utc` | Start in UTC, ISO 8601 with `Z` | hourly and Data Mart: from Date/Time GMT; daily: empty | empty |
| 17 | `sample_end_local` | End, local, ISO 8601 | empty unless published | `YYYY-MM-DD` (period end date) |
| 18 | `duration` | Sample duration as published | `1 HOUR`, `3 HOURS`, `24 HOUR`, ... | `NN DAY` computed from the period dates |
| 19 | `statistic` | What `value` is | `sample` (hourly, Data Mart) or `daily_mean` (daily files) | `sample` |
| 20 | `value` | Numeric value; empty if none was published or it is not numeric | Sample Measurement or Arithmetic Mean | BenzeneAmt with any leading `<` removed |
| 21 | `value_text` | The value exactly as published | same | e.g. `< 0.119` |
| 22 | `unit` | Unit exactly as published | e.g. `Parts per billion Carbon` | `ug/m3` |
| 23 | `mdl` | Method detection limit | MDL / detection_limit (empty in daily files) | BdlAmt (the reported detection limit) |
| 24 | `uncertainty` | As published | Uncertainty | empty |
| 25 | `qualifier` | Qualifier codes or flags as published | AQS qualifier codes | `BDL` when BdlFlag is Yes or the value starts with `<` |
| 26 | `validity` | Flags that bear on whether to use the row, `;`-separated | daily: `obs_pct=NN` | `outlier`, `skipped`, `corrected` when set |
| 27 | `event_type` | Exceptional-event status | daily files: `None`, `Included`, `Excluded` | empty |
| 28 | `sample_type` | Kind of sample | empty | `Regular Monitor`, `Extra Monitor`, ... as published |
| 29 | `observation_count` | Observations behind `value` | daily files: Observation Count | `1` |
| 30 | `report_id` | Filing or record key | empty | WebFIRE Report ID of the most recent report carrying the row |
| 31 | `frs_id` | EPA FRS registry ID, for `epa-frs-crosswalk` | empty | FRS Site ID |
| 32 | `date_of_last_change` | When the record last changed | Date of Last Change | report submission time |
| 33 | `retrieved` | Retrieval date (UTC, `YYYY-MM-DD`) | run date | run date |
| 34 | `extra` | JSON object of source-specific fields | daily: `pollutant_standard`, `first_max`, `first_max_hour`, `aqi`, `obs_pct`; Data Mart: `sample_frequency` | `period_delta_c`, `annual_delta_c` (the facility's reported Δc for the period and the rolling annual average, µg/m³), `corrected_value`, `ssmp`, `cedri_id`, `report_ids`, `comments` |

## Cautions before joining sources

- **Units differ.** AQS reports VOCs, benzene included, in **ppb Carbon** (ppbC). Fenceline
  benzene is in **µg/m³**. At 25 °C and 1 atm, 1 ppb of benzene is about 3.19 µg/m³ and has six
  carbons, so 1 ppbC is about 0.53 µg/m³. A consumer that converts must label the converted
  column and state the temperature and pressure basis. The emitters never convert.
- **Time bases differ.** AQS local times are local *standard* time all year, with no daylight
  saving. Fenceline rows are two-week periods, dated by day only. Daily AQS rows have no UTC time.
- **Durations differ.** A two-week passive tube, a 24-hour canister, a 3-hour PAMS canister
  and a 1-hour continuous reading are not interchangeable. Filter on `duration` before
  averaging.
- **Tier.** For a collocation audit against reference monitors, keep only `method_type` `FRM`
  or `FEM`. AQS also carries `Non-FRM` continuous data, such as GC/PID benzene.
- **Δc is the facility's own number.** `period_delta_c` and `annual_delta_c` are reported in
  the facility's filing, after any site-specific monitoring plan (SSMP) correction and its
  handling of detection limits, co-located samplers and missing tubes. Taking max − min over the
  dashboard's sampler rows reproduced the reported Δc for only 151 of 220 Shell Norco periods
  (checked 2026-12-08), so do not recompute it from the rows and present the result as the
  facility's Δc.
- **Revisions.** AQS records are revised after the fact (`date_of_last_change`). A refinery can
  resubmit a quarter, sometimes under a new facility name. The fenceline emitter keeps one row per
  CEDRI facility ID, sampler and period, from the latest report, and lists every report ID that carried it in `extra.report_ids`.
