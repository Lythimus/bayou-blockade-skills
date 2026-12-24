---
name: epa-tri-search
description: Search EPA's Toxics Release Inventory (TRI) for a facility's year-over-year chemical releases, by medium (air/water/land) and carcinogen status, via the Envirofacts REST API
allowed-tools: Bash, AskUserQuestion
metadata:
  freshness-cadence: "semiannual"
  freshness-watch: "Envirofacts TRI table names and field codes, including tri_source_reduct_qty and tri_source_reduct_method (Section 8)"
  freshness-sources: "EPA TRI dataset | annual | latest RY in Envirofacts | 2027-07"
---

# EPA Toxics Release Inventory (TRI) Search

Query EPA's Envirofacts TRI tables directly (`data.epa.gov/efservice`) for a facility's self-reported chemical releases. No API key required. This is the data behind the TRI Explorer / TRI Toolbox web tools, but reachable as structured JSON.

Distinct from `bayou:epa-echo-search`: ECHO tracks **compliance and enforcement** (inspections, violations, penalties). TRI tracks **self-reported release quantities** under EPCRA §313 — a facility can be fully "in compliance" in ECHO while TRI shows it releasing tons of a listed carcinogen every year, because TRI reporting is not itself a permit limit. Run both for a complete picture; cross-link a TRI facility to its ECHO/FRS record when possible.

## Parsing arguments

The user may provide:
- A **facility name** (e.g., "Shell Norco", "Valero Norco")
- A **city + state** (e.g., "Norco, LA")
- A known **TRI facility ID** (12-char alphanumeric, e.g. `70079SHLLL1205R`)
- A **chemical name** to filter on (e.g., "benzene", "1,3-butadiene")
- A **year range**

If no state is given, ask. A city can host many TRI facilities under similarly generic names (Norco, LA alone has 13) — always disambiguate by full facility name and street address before reporting numbers, not by ID guesswork.

## ⚠️ Do not assume a facility ID from memory or a prior conversation

TRI facility IDs are not derived from the company name in any predictable way, and near-identical-looking IDs can belong to different companies. **Confirmed live:** `70079NRCFR15536` (Norco, LA) is **Enterprise Products' Norco Fractionator** (public contact domain `@eprod.com`), not Shell — despite the "NRCFR" fragment suggesting "Norco". Shell's actual Norco TRI facilities are:

| TRI Facility ID | Name |
|---|---|
| `70079SHLLL1205R` | SHELL NORCO CHEMICAL PLANT |
| `70079SHLLL265RI` | SHELL NORCO CHEMICAL PLANT WEST SITE |

Always run Step 1 to resolve the ID from the facility name before pulling release data — never hardcode an ID from a previous session without re-resolving it.

---

## Step 1: Resolve the facility name to a TRI facility ID

```bash
curl -s "https://data.epa.gov/efservice/tri_facility/state_abbr/LA/city_name/NORCO/JSON" 2>/dev/null | \
  python3 -c "
import json, sys
for f in json.load(sys.stdin):
    print(f['tri_facility_id'], '|', f['facility_name'], '|', f['street_address'], '|', f.get('parent_co_name'))
"
```

`city_name` and `state_abbr` require exact matches (all caps, no punctuation tricks). If the city is unknown, drop `city_name` and filter by `state_abbr` alone, then grep the output for the company name — TRI has no fuzzy/CONTAINING search on `facility_name` that reliably narrows results, so pulling the full state or city list and filtering client-side is the reliable path.

Each record also carries `pref_latitude`/`pref_longitude` (WGS84) and `parent_co_name` — useful for cross-referencing against `bayou:epa-echo-search` or `bayou:facility-coordinates`. `pref_longitude` is stored **unsigned** (Norco reads `90.4`, not `-90.4`); negate it for any US-mainland site before computing distances.

## Bulk path: state-year basic data files

For multi-year or multi-facility pulls (a 10-year history, every facility in a parish, anything within a radius), skip Steps 2–4 and download EPA's TRI basic data file: one CSV per state per year, every facility and chemical, already joined with chemical flags and coordinates.

```bash
curl -s -o 2023_LA.csv "https://data.epa.gov/efservice/downloads/tri/mv_tri_basic_download/2023_LA/csv"
```

- **Use GET.** `HEAD` on this endpoint returns 500 even when the file exists.
- **Probe for the latest year** by fetching downward from last calendar year until one returns 200. A year not yet published returns 404. Don't assume a year exists.
- Size: ~2–3 MB per Louisiana year (2023: 2,994 rows, 406 facilities).
- Column names carry a numeric prefix (`"65. ON-SITE RELEASE TOTAL"`). Key ones: `2. TRIFD`, `4. FACILITY NAME`, `12. LATITUDE` / `13. LONGITUDE` (signed), `15. PARENT CO NAME`, `37. CHEMICAL`, `39. TRI CHEMICAL/COMPOUND ID`, `40. CAS#`, `46. CARCINOGEN` / `47. PBT` / `48. PFAS` (`YES`/`NO`), `50. UNIT OF MEASURE` (`Pounds` or `Grams`; grams = dioxins, never sum with pounds), `51` fugitive air, `52` stack air, `53` water, `54–56` underground injection, `57–64` land, `65. ON-SITE RELEASE TOTAL`, `88. OFF-SITE RELEASE TOTAL`, `107. TOTAL RELEASES`, `122. 8.9 - PRODUCTION RATIO`.
- Columns `54`, `57`, and `61` hold pre-2003 undivided totals and the lettered sub-columns hold the later split, so sum all of `54–56` and all of `57–64` to get underground injection and land. That sum reconciles to col 65 on every row.
- **Range codes differ between the two paths.** The bulk file has no range-code column: a range-coded quantity appears as the range midpoint (A → 5, B → 250, C → 750 lb) with no flag. Step 3 below shows the same quantity as `total_release: null` with `release_range_code` `1`/`2`/`3`. A bulk value of exactly 5, 250, or 750 may therefore be a midpoint; confirm it through Step 3 before quoting it as a measured figure.

Keep Steps 2–5 for per-form detail: transfers, range codes, `doc_ctrl_num` for a specific Form R, and revision history. For charts and cumulative tables built on the bulk files, use `bayou:tri-release-report`.

## Step 2: Pull reporting-form records for the facility

```bash
FID="70079SHLLL1205R"   # replace with resolved ID

# IMPORTANT: /rows/N:M/ must come BEFORE /JSON in the path, or Envirofacts
# silently returns an empty list instead of an error.
curl -s "https://data.epa.gov/efservice/tri_reporting_form/tri_facility_id/${FID}/rows/0:200/JSON" 2>/dev/null
```

Check the total row count first so you know whether 200 rows covers the whole history:

```bash
curl -s "https://data.epa.gov/efservice/tri_reporting_form/tri_facility_id/${FID}/count" 2>/dev/null
# returns XML: <REQUESTRECORDCOUNT>2120</REQUESTRECORDCOUNT>
```

TRI reporting goes back to 1987 for core chemicals (later for chemicals added to the list since). A single facility can have thousands of rows (one row per chemical per year); page through with `rows/0:200`, `rows/200:400`, etc. if the count exceeds what you pulled.

Key fields per row: `doc_ctrl_num` (join key), `reporting_year`, `tri_chem_id` (join key), `cas_chem_name` (chemical name, denormalized for convenience), `production_ratio` (this year's production relative to a baseline — a rough proxy for whether releases tracked or diverged from output), `certif_date_signed`.

To scope by year without pulling everything, filter client-side on `reporting_year` after fetching, or add `reporting_year/YYYY` as another path segment before `rows`:

```bash
curl -s "https://data.epa.gov/efservice/tri_reporting_form/tri_facility_id/${FID}/reporting_year/2022/JSON" 2>/dev/null
```

## Step 3: Get release quantities per chemical, per medium

```bash
DOC="1322221262189"   # doc_ctrl_num from a Step 2 row
curl -s "https://data.epa.gov/efservice/tri_release_qty/doc_ctrl_num/${DOC}/rows/0:20/JSON" 2>/dev/null
```

`environmental_medium` values observed: `AIR FUG` (fugitive air emissions), `AIR STACK` (stack/point-source air emissions), `WATER`, `LAND TREA` (land treatment), `UNINJ IIV` (underground injection). `total_release` is the reported pounds — but note it is `null` when the facility instead reported a **range code** (`release_range_code` `1`/`2`/`3`, Form R's A: 1–10 lb, B: 11–499 lb, C: 500–999 lb) rather than an exact quantity, which TRI permits for smaller non-PBT releases. The bulk path above shows these same quantities as the range midpoint (5 / 250 / 750). When `total_release` is null, report the range code and state plainly that an exact figure wasn't disclosed — don't silently treat it as zero.

## Step 4: Get chemical name and carcinogen flag

```bash
CHEMID="0000071432"   # tri_chem_id from a Step 2 row (zero-padded CAS number)
curl -s "https://data.epa.gov/efservice/tri_chem_info/tri_chem_id/${CHEMID}/rows/0:2/JSON" 2>/dev/null
```

Key fields: `chem_name`, `cas_registry_number`, `carc_ind` (`"1"` = EPA-designated carcinogen for TRI purposes), `pbt_ind` (persistent bioaccumulative toxic), `pfas_ind`.

For what each chemical does to people (GHS hazard statements, IARC group, EPA reference values), pass the chemical list or the basic data file to `/bayou:chemical-hazard-profile`. Chemical lookups beyond that (physical properties, bioassay data) are served by the `pubchem` and `comptox` MCP servers listed under "External skills and MCP servers" in `${CLAUDE_PLUGIN_ROOT}/README.md`.

## Step 5 (optional): Off-site waste transfers

Where the facility's waste physically goes (recycling, treatment, disposal) rather than what it releases directly:

```bash
curl -s "https://data.epa.gov/efservice/tri_transfer_qty/doc_ctrl_num/${DOC}/rows/0:20/JSON" 2>/dev/null
```

`type_of_waste_management` is a short code (e.g. `M24` metals recovery, `P91` other) — decode against EPA's TRI waste management code list if the meaning matters to the argument being made.

### Section 8 (waste management, source reduction, P2): `tri_source_reduct_qty` and `tri_reporting_form`

Section 8 is reachable. The quantities live in two tables, both keyed on `doc_ctrl_num` (no facility column, so get the `doc_ctrl_num` from Step 2 first). Verified live 2026-12-22 on Form R `1325224096723` (2025) and `1324222834780` (2024). Table names guessed from the P2 tool (`tri_source_reduction*`, `tri_srce_reduc*`, `tri_pollution_prevention*`) do not exist.

```bash
curl -s "https://data.epa.gov/efservice/tri_source_reduct_qty/doc_ctrl_num/${DOC}/JSON" 2>/dev/null   # 8.1–8.7 quantities
curl -s "https://data.epa.gov/efservice/tri_reporting_form/doc_ctrl_num/${DOC}/JSON" 2>/dev/null      # 8.8 one-time quantities, 8.9 production ratio
curl -s "https://data.epa.gov/efservice/tri_source_reduct_method/doc_ctrl_num/${DOC}/JSON" 2>/dev/null # 8.10 source reduction activity and methods
```

**`tri_source_reduct_qty`** has one row per Form R. Column names are `<line>_<period>_qty` with a `_na` flag beside each (`"1"` = reporter marked not applicable, so a null quantity there means NA, not zero). Periods: `curr_yr` (the reporting year), `prev_yr` (the prior year, as the reporter restates it on this form), `foll_yr` and `secd_yr` (the next two years' projections).

| Section 8 line | Column prefix |
|---|---|
| 8.1 total released: 8.1a / 8.1b / 8.1c / 8.1d | `rel_81a_`, `rel_81b_` (on-site releases), `rel_81c_`, `rel_81d_` |
| 8.2 energy recovery on site / 8.3 off site | `energy_onsite_`, `energy_offsite_` |
| 8.4 recycled on site / 8.5 off site | `recyc_onsite_`, `recyc_offsite_` |
| 8.6 treated on site / 8.7 treated off site | `treated_onsite_`, `treated_offsite_` |

Production-related waste (8.1–8.7) is not a column in this table; sum the lines (the bulk file has it as `PRODUCTION WSTE (8.1-8.7)`). The `rel_*` aggregate columns (no letter) were null on both forms tested. Check which 8.1 sub-line the reporter used before assuming 8.1b.

**`tri_reporting_form`** carries 8.8 as `one_time_release_qty` (total; null with `one_time_release_qty_na` = `"1"` when NA) and `_air`, `_water`, `_land`, `_offsite` splits, and the 8.9 ratio as `production_ratio` with `prod_ratio_or_activity` (`PRODUCTION` or `ACTIVITY`). 8.8 matters because a reporter who puts a stream in 8.8 is calling it a one-time or remedial event, not routine production waste.

**`tri_source_reduct_method`** is one row per 8.10 activity (`source_reduct_activity`, `source_reduct_method_1..3`, `est_annual_reduct`). `NA` means the reporter claimed no source reduction.

`tri_form_r` also repeats `source_reduction_ind`/`source_reduction_act_N`, and `tri_onsite_wastestream` holds the Section 7A on-site treatment rows (waste stream code, `efficiency_range_code`, `operating_data_ind`).

The bulk file in Step 1 has the same Section 8 figures as numbered columns (`8.1A - ON-SITE CONTAINED` through `8.9 - PRODUCTION RATIO`, plus `8.8 - ONE-TIME RELEASE`; header text is truncated and the column numbers shift between years (the 2025 file puts 8.9 at 127, not 122), so match on the name), which is the faster route for a multi-year series.

Two cautions. The `prev_yr` column is what the reporter states for the prior year and can differ from the prior year's own form (and exists even for a year with no filing), so quote a year's own form for that year and treat `prev_yr` as a cross-check. Projections (`foll_yr`, `secd_yr`) are often copied from the current year; they show how the reporter classified a stream, not a forecast. `production_ratio` of 1 every year is uninformative about output.

---

## Presenting the results

1. **Facility identification**: name, TRI ID, address, parent company, coordinates — always state which exact facility/site (e.g. "West Site" vs. main plant) the numbers below cover.
2. **Year-over-year release table**: Year | Chemical | Medium | Release (lbs) | Carcinogen?
3. **Flag carcinogens** (`carc_ind = "1"`) explicitly in prose, not just the table.
4. Note any years with only range-code (non-exact) reporting.
5. Cross-link: "For compliance/enforcement history on this facility, see `bayou:epa-echo-search`." For a multi-year report with charts (permit renewal), or a cumulative table of every facility within a radius (new facility), see `bayou:tri-release-report`.
6. Cross-link the other Envirofacts skills — they cover different reporting regimes, not overlapping ones: `bayou:epa-frs-crosswalk` (resolve this facility's other program IDs — NPDES, RCRAInfo, GHGRP `E-GGRT` — from one registry ID), `bayou:epa-ghgrp-search` (greenhouse gas emissions; TRI does not cover CO2/CH4/N2O), `bayou:epa-rcra-waste` (hazardous waste generation tonnage; TRI covers listed-chemical *releases*, not waste quantities). Run TRI, GHGRP, and RCRA BR together for a full self-reported picture — each is a complement, not a substitute, for the others. For a Louisiana facility, `bayou:ldeq-eric-emissions` has the state-certified criteria and toxic air pollutant emissions by year. Compare it with TRI air releases (fugitive + stack) only, by CAS and year. A difference is a lead, not proof: the two programs use different thresholds, chemical lists and estimation methods.

### Citation format

> **TRI Facility `70079SHLLL1205R`** (SHELL NORCO CHEMICAL PLANT), reporting year 2022, source: [EPA Envirofacts TRI](https://data.epa.gov/efservice/) (retrieved 2026-07-21): Benzene, AIR FUG, [X] lbs. EPA carcinogen flag: yes.

$ARGUMENTS
