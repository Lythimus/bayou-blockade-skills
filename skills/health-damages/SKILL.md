---
name: health-damages
description: Put EPA's own published numbers on the health and climate costs a permit application's Environmental Assessment Statement leaves at zero — premature deaths, illnesses and their dollar value from a facility's proposed PM2.5, SO2, NOx, NH3 and VOC emissions (EPA sector benefit-per-ton values, 2024 release, with Louisiana state or SOUTH-region values where EPA has them), and global climate damages from CO2, CH4 and N2O (EPA's 2023 social cost of greenhouse gases, labeled as withdrawn by EO 14154). Every figure is a range across EPA's estimates and discount rates, with EPA's January 2026 decision to stop monetizing PM2.5 and ozone quoted beside it. Writes DAMAGES.md, damages.csv and rows for the campaign's IT cost-benefit ledger (references/it-ledger.md). Use for the second IT question (Save Ourselves cost-benefit balance) and EAS-007, after proposed-emissions.csv exists. Stdlib only, offline.
allowed-tools: Bash, Read, Write, AskUserQuestion
metadata:
  freshness-cadence: "annual"
  freshness-watch: "EPA benefit-per-ton and SC-GHG source documents and their legal status"
  freshness-sources: "EPA sector benefit-per-ton values | irregular | 2024 | -; EPA SC-GHG | final | 2023 (withdrawn) | -"
---

# Health damages

Answers one narrow question: **using EPA's own most recent published values, what do this
facility's proposed emissions correspond to in deaths, illnesses and dollars per year?** The
output feeds the second IT inquiry (*Save Ourselves*, 452 So.2d 1152) and EAS-007 in
`skills/permit-analysis/questions/question-bank.csv`: the EAS prices the benefits and leaves these
costs at zero.

It is **not** a site model, a fenceline risk estimate, or a damages claim. For what one household
breathes, use `bayou:household-exposure`; for the community's baseline health, use
`bayou:community-health-baseline`.

## What the numbers are, and what they are not

Read this before quoting anything, and keep the limit next to the number.

1. **EPA has stopped using these values.** EPA-452/R-26-002 (January 2026) §4.1, p. 34: "the EPA
   is no longer monetizing benefits from PM2.5 and ozone but will continue to quantify the
   emissions," on the ground that benefit-per-ton "magnifies uncertainty." The 2024 values remain
   posted on EPA's BenMAP page. An applicant will quote this back. The answer is that the comment
   asks the department to supply a missing analysis, using the agency's last published method; it
   does not claim the figure is what the project will cost.
2. **Sector averages, not site modeling.** A value is what EPA's source-apportionment modeling
   found an average ton from that sector does, emitted in EPA's SOUTH region (South Atlantic, East
   South Central and West South Central, Louisiana included) or, for the three state-modeled
   sectors (industrial boilers, internal combustion engines, power plants), emitted in Louisiana.
   2024 BPT TSD pp. 7–8 and Figure 2.
3. **Effects are summed over the whole continental US**, so the ledger `party` is
   `national-public`, never `residents-near-site`. A ton emitted in St. James harms people
   downwind in other states too; the number is not the fenceline community's share.
4. **Ranges are EPA's own.** PM2.5 low/high are two mortality studies. Ozone low/high are the
   short-term and long-term exposure estimates: alternatives, never added to each other. Three
   discount rates (2%, 3%, 7%) because EPA publishes three. No midpoint.
5. **2019 dollars** (TSD Table 7, currency year). Values are per short ton (EPA's EGU incidence
   sheets say "per short ton"; the TSD says "ton").
6. **The emissions are the application's.** A potential to emit is a permitted ceiling. Say which
   basis was used.
7. **Climate damages are global and the federal estimate is withdrawn.** EO 14154 §6 (Jan. 20,
   2025) disbanded the Interagency Working Group on the Social Cost of Greenhouse Gases and
   withdrew estimates based in whole or in part on its work; OMB M-25-27 implements it. EPA's
   November 2023 report values are shown as **EPA's last published estimates**, at all three of
   its near-term rates (2.5%, 2.0%, 1.5%), in 2020 dollars per metric ton.

## Before running

You need `<permit-analysis dir>/verification/proposed-emissions.csv` (header
`chemical,cas,amount,unit,basis,source_doc,page,ocr_verified`; template in
`skills/permit-analysis/templates/`). Every figure in it has a page cite. Values it recognizes:

| Pollutant | Names accepted | Notes |
|---|---|---|
| PM2.5 | PM2.5, PM 2.5, PM-2.5, fine particulate matter | **PM10, total PM and TSP are never substituted.** If the application gives only PM10, ask for the PM2.5 fraction. |
| SO2, NOx, NH3, VOC | name or CAS | NOx is valued twice, once for nitrate PM2.5 and once for ozone; those are distinct effects. |
| CO2, CH4, N2O | name or CAS | **CO2e is refused**: the SC-GHG values are gas-specific. Use the per-gas rows from the GHG BACT section or EIQ. |

Units: `tpy` (short tons), `lb/yr`, `tonnes/yr`, or `lb/hr` with `--hours`. Rows for the same
pollutant add, but only within one basis; a PTE row and an actual row together are refused.
CO, HAPs and TAPs are listed under "rows not used". EPA publishes no per-ton value for them.

## Step 1: choose the sector with the user

```bash
HD=${CLAUDE_PLUGIN_ROOT}/skills/health-damages
python3 $HD/damages.py sectors --year 2030
```

The table shows, for each sector and pathway, whether Louisiana gets a state (`LA`), regional
(`SOUTH`) or national value, or none. **Show the user the candidate sectors and confirm one with
AskUserQuestion.** The choice changes the result. For PM2.5 at 3%, low estimate, 2030, refineries
are $179,000/ton in the SOUTH region against $94,700 for oil and natural gas, about 1.9×.

- Match the sector to the emitting units, not the company's branding. EAF steel mills use
  `eaf-iis-combined`: EPA computed it because EAF alone has too few direct-PM2.5 tons for a stable
  value (TSD p. 21).
- **No sector fits ammonia or fertilizer plants, LNG liquefaction, hydrogen, or plastics plants
  as such.** If none fits, say so and do not run the dollar estimate. Do not pick the nearest
  sector silently. If the user still wants a figure, use the sector whose combustion and process
  units are most similar, state the choice in the comment, and run a second sector as a
  sensitivity.
- Analysis year: 2025, 2030, 2035 or 2040, whichever is nearest the first full operating year.
  Later years carry larger values (population and income growth).

## Step 2: estimate

```bash
python3 $HD/damages.py estimate \
  --emissions <permit-analysis dir>/verification/proposed-emissions.csv \
  --sector <key> --year 2030 [--ghg-year 2029] [--hours 8760] \
  --ledger <permit-analysis dir>/verification/it-ledger.csv \
  --out <permit-analysis dir>/verification/health-damages
```

- `--ghg-year` is the emission year for SC-GHG (2020–2080; default `--year`).
- `--ledger` appends the rows to the campaign ledger, creating it if absent. Without it, the rows
  are in `ledger-rows.csv` to add later with `it_ledger.py add`.
- Output: `DAMAGES.md` (the readable summary, with the limits at the top), `damages.csv` (every
  pathway, endpoint, rate and the workbook sheet each per-ton value came from), and
  `ledger-rows.csv`.

What goes in the ledger: one valued-health row per pathway and discount rate (`USD/yr`, 2019
dollars), one deaths row per pathway (`deaths/yr`), one climate row per gas and rate (`party`
`global-public`, 2020 dollars), and an **unquantified** cost row for any pathway where EPA has no
value for the sector. That row records that EPA has no value. It is not a zero. Illness counts
stay in DAMAGES.md and damages.csv.

## Step 3: read the output before using it

- If any input row says `ocr_verified` no, resolve it with `bayou:ocr-verify` before quoting.
- Check the "Which EPA value applies" table: each pathway names its scope, and the national value
  is printed beside it for context only. Where the SOUTH value is far below national (refineries
  PM2.5: less than half), use the SOUTH value. An applicant will point to it.
- `Notes` lists fallbacks (incidence at national scope, a corrupt EPA file). Carry them into the
  comment.
- Two EPA workbooks are corrupt as served and gave no values: EGU PM2.5 for 2025 and EGU ozone
  for 2040. For a power plant, use 2030 or 2035.

## How a comment uses it

Narrow and hard to refuse:

> The EAS assigns no value to the health effects of the facility's permitted emissions. Using
> EPA's most recent published benefit-per-ton values for the [sector] sector (2024 release,
> [scope]), the permitted [pollutants] correspond to [low]–[high] premature deaths and [$low]–[$high]
> per year in 2019 dollars at a 3% discount rate, summed over the population affected
> nationwide. EPA stopped applying these values in January 2026; no replacement method has been
> published. The department cannot complete the second IT inquiry on a record that prices the
> benefits and leaves these costs at zero.

Quote the 3% row in the sentence and give all three rates in a footnote or table. Do not add the
climate figure to the health figure: different dollar years, discount rates and parties. Never
write "will cost", "will kill", or a net benefit.

## Maintenance

`references/bpt-values.csv`, `references/scghg-2023.csv` and `references/sources.json` are a frozen
archive. EPA's files may not stay up now that EPA no longer uses them. To rebuild (about 3.5 MB of
workbooks and a 9 MB PDF; ask before downloading):

```bash
uv run -q --no-project --with openpyxl python -I $HD/scripts/build_archive.py --src <empty dir> --download
```

The script keeps national, SOUTH-region and Louisiana-state rows and asserts that repeated rows
agree. It stops on any sector name or sheet it does not recognize. Tests:
`python3 -m unittest discover -s $HD/tests`.

## Sources

- EPA, Sector-based PM2.5 and ozone benefit-per-ton estimates: https://www.epa.gov/benmap/sector-based-pm25-and-ozone-benefit-ton-estimates
- EPA, Estimating the Benefit per Ton of Reducing Directly-Emitted PM2.5, PM2.5 Precursors and Ozone Precursors from 21 Sectors (2024 TSD): https://www.epa.gov/system/files/documents/2024-06/source-apportionment-tsd-2024.pdf
- EPA-452/R-26-002, combustion turbines EIA (Jan. 2026), §4.1: https://www.epa.gov/system/files/documents/2026-01/combustion_turbines_eia_final_2026-01.pdf
- EPA, Report on the Social Cost of Greenhouse Gases (Nov. 2023), Table A.5.1: https://www.epa.gov/system/files/documents/2023-12/epa_scghg_2023_report_final.pdf
- EO 14154, Unleashing American Energy, §6: https://www.govinfo.gov/content/pkg/DCPD-202500121/html/DCPD-202500121.htm
- OMB M-25-27: https://www.whitehouse.gov/wp-content/uploads/2025/02/M-25-27-Guidance-Implementing-Section-6-of-Executive-Order-14154-Entitled-Unleashing-American-Energy.pdf
