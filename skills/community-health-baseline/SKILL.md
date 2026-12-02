---
name: community-health-baseline
description: Describe the baseline health of the census tracts around a facility before it is permitted — Louisiana Tumor Registry tract cancer incidence (Vol. 9, 2013–2022, frozen archive, 2010 tracts matched to 2020 tracts by the Census relationship file), CDC PLACES 2025 chronic-disease estimates (tract against parish and the Louisiana tract median), and CDC/ATSDR EJI 2024 health-vulnerability flags and AirToxScreen 2019 cancer-risk and diesel PM percentiles. Picks the cancer types to read from the facility's chemicals first (IARC cancer-site list) so results are not cherry-picked. States the non-causation, small-number, not-published-is-not-zero and model-based limits beside every number. Writes BASELINE.md and baseline.csv. Use for EJ-006, EJ-009 and EJ-011, alongside health-damages and household-exposure. Stdlib only.
allowed-tools: Bash, Read, Write, AskUserQuestion
metadata:
  freshness-cadence: "semiannual"
  freshness-watch: "LTR tract volume URLs; CDC PLACES Socrata dataset IDs (cwsq-ngmh, swc5-untb); EJI ArcGIS service; Census relationship file URL"
  freshness-sources: "Louisiana Tumor Registry tract volume | annual | Vol. 9 (2013-2022) | 2027; CDC PLACES | annual | 2025 | 2026-12; CDC/ATSDR EJI | 2y | 2024 | 2027-01; Census tract boundaries | 10y | 2020 tracts | 2032-01"
---

# Community health baseline

Answers: **what is the health of the people who already live in these tracts?** It describes. It
never attributes an illness to a facility; the Tumor Registry itself says its data "alone cannot be
used to ascertain the cause of cancer" (Vol. 9, Discussion, p. 65).

Related: `bayou:health-damages` (EPA per-ton values for the facility's added emissions),
`bayou:household-exposure` (one home), `bayou:ejscreen-report` (social vulnerability indexes).

## Limits (keep them next to the numbers)

BASELINE.md opens with these; carry them into any comment.

1. Baseline, not cause.
2. **Many comparisons:** 30.7% of Louisiana tracts are significantly high for at least one cancer
   type (Vol. 9, p. 65). Choose the cancer types from the chemicals **before** reading rates.
3. **Not published ≠ zero:** LTR publishes a tract only when the 10-year population is >20,000 and
   cases >16. Most small tracts are absent for most cancer types.
4. **2010 vs 2020 tracts:** each 2020 tract lists the 2010 tracts it overlaps by land area; LTR rows
   are shown as published, never split or averaged. Overlaps under 5% are slivers.
5. **PLACES is modeled** from BRFSS and population makeup, so tract differences largely reflect who
   lives there. Tract crude prevalence is compared with parish crude, never age-adjusted. PLACES
   `CANCER` is self-reported prevalence; never set it beside LTR incidence.
6. **EJI health flags come from PLACES**, so they are not independent. AirToxScreen is EPA's 2019
   model, not monitoring. Only U.S. percentiles are available (see Maintenance).
7. Military tracts (LTR Appendix B) may undercount incidence; the report says so.

## Step 1: tracts

Get the 2020 tract GEOIDs for the area, e.g. with `bayou:ejscreen-report`'s `svi.py` or
`cejst.py` area options, `bayou:parish-assessor-gis`, or a known list. In St. Charles Parish,
`scp-civics:scp-communities` maps each named community to its 2020 tracts. Prefer the tracts the
facility sits in and the residential tracts nearest the fenceline. Confirm the list with the user.

## Step 2: cancer types from the chemicals

```bash
CHB=${CLAUDE_PLUGIN_ROOT}/skills/community-health-baseline
python3 $CHB/baseline.py sites --chemicals "benzene; 1,3-butadiene; formaldehyde; ethylene oxide"
```

Use the chemicals the facility will emit (permit application, `proposed-emissions.csv`, TRI or
`bayou:chemical-hazard-profile`). The table maps each chemical to IARC sites with sufficient or
limited evidence in humans and to the LTR table that covers them, with partial-match notes (e.g.
LTR's leukemia table is all types; nasal cavity has no LTR table). Chemicals not in the list are
named: that is not a finding of no cancer risk. Confirm the `--sites` choice with AskUserQuestion,
offering "sufficient evidence only" first. Record the choice before Step 3.

## Step 3: report

```bash
python3 $CHB/baseline.py report --tracts 22089062200,22089062400 --sites leukemia,lung,nhl,myeloma \
  [--measures all] --out <permit-analysis dir>/verification/health-baseline
```

Fetches PLACES and EJI live (small, keyless); LTR, the relationship file and the IARC list are
offline. All cancers combined is always included. Other published LTR cancer types are reported
only as a count (published, significantly higher), never one by one.

## Reading the output

- "higher than Louisiana" is LTR's own test (p < 0.05). Quote the rate ratio and its interval.
- An absent tract in LTR is a data gap to name, and a reason to ask the Office of Public Health:
  LTR says OPH "assumes responsibility for initiating a preliminary evaluation of areas of concern"
  when rates are elevated (Vol. 9, p. 65).
- Where a PLACES percentile is high, say what it is: a modeled estimate of adults in the tract.

## How a comment uses it

> The record contains no description of the existing health of the residents of tracts [X] and [Y].
> CDC estimates [measure] at [value]% of adults in tract [X] (Louisiana tract median [m]%); the tract
> ranks at the [p]th percentile of U.S. tracts for AirToxScreen inhalation cancer risk. The Louisiana
> Tumor Registry does not publish [site] incidence for these tracts because they fall below its
> publication criteria; that is a gap in the record, not evidence of no disease. The department
> should describe this baseline before weighing the facility's added emissions.

No causal language: never "caused", "cancer cluster" or "because of the plant".

## Maintenance

`references/` is a frozen archive: `ltr-vol9-tracts.csv` (4,448 tract rows + 17 statewide rows),
`ltr-vol9-military.csv`, `tract-rel-2020-2010-la.csv`, `iarc-sites.csv`, and `sources.json` with
URLs and SHA-256. Rebuild (about 9.4 MB of PDFs; ask before downloading; needs `pdftotext`):

```bash
python3 -I $CHB/scripts/build_archive.py --src <empty dir> --download
```

It asserts the per-table row counts and stops on a row it cannot parse, so a new LTR volume fails
loudly: update `LTR_EXPECTED` after checking the new file by hand.

EJI: CDC's `EJI_2024_Data_Service` held only 121 Oklahoma tracts on 2026-11-21, so this skill reads
`OverallEnvironmentalJusticeIndex_2024`, which has every tract but only percentile ranks. If the data
service is restored, raw AirToxScreen values (`E_TOTCR`, per million) and named flags (`F_*`) return.

Tests: `python3 -m unittest discover -s $CHB/tests`.

## Sources

- Louisiana Tumor Registry, Cancer Incidence in Louisiana by Census Tract, Vol. 9 (2013–2022), March 2026: https://publichealth.lsuhsc.edu/louisiana-tumor-registry/docs/04_Vol%209_Appendix%20A1-A17.pdf and https://publichealth.lsuhsc.edu/louisiana-tumor-registry/docs/01_Cancer-Incidence-in-LA-by-Census-Tract_Vol-9_2013-2022.pdf
- U.S. Census Bureau, 2020 Census Tract Relationship File, Louisiana: https://www2.census.gov/geo/docs/maps-data/data/rel2020/tract/tab20_tract20_tract10_st22.txt
- IARC, List of classifications by cancer sites with sufficient or limited evidence in humans, Vols. 1–141 (last update 18 May 2026): https://monographs.iarc.who.int/wp-content/uploads/2019/07/Classifications_by_cancer_site.pdf
- CDC PLACES 2025, tract (`cwsq-ngmh`) and county (`swc5-untb`): https://data.cdc.gov/
- CDC/ATSDR EJI 2024 and Technical Documentation: https://www.atsdr.cdc.gov/place-health/media/pdfs/2024/10/EJI_2024_Technical_Documentation.pdf
