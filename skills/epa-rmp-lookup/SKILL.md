---
name: epa-rmp-lookup
description: "Use for a facility's EPA Risk Management Program (CAA 112(r)) record: chemicals held, accident history, prevention and emergency programs, RMP facilities near a home or school, and a screening worst-case distance with schools, hospitals and nursing homes inside it."
argument-hint: search "<name>" [--state LA] | near <lat> <lon> --radius-km N | facility <EPAFacilityID> | accidents <EPAFacilityID> | estimate <EPAFacilityID> [--receptors] [--radius-mi N] [--extra list.csv] | receptors (<lat> <lon> | --facility ID) --radius-km N [--extra list.csv] | summary <id> | crosswalk <EPAFacilityID> | oca | health
allowed-tools: Bash, Read, WebFetch, WebSearch
metadata:
  freshness-cadence: "semiannual"
  freshness-watch: "Data Liberation Project RMP release on GitHub; Envirofacts crosswalk tables; NCES school layers on ArcGIS Online (service names end _Current); CMS Provider Data dataset ids 4pq5-n9py and xubh-q36u and their 403 on descriptive User-Agents; Census batch geocoder; 40 CFR 68 appendix A endpoints and 68.25; EPA OCA guidance Exhibits B-1, B-2, C-1 and Reference Tables 1-12 and RMP*Comp URLs; 40 CFR 1400.2 OCA definition"
  freshness-sources: "FOIA'd RMP database | irregular | see health command | -; EPA OCA guidance | irregular | March 2009 | -"
---

# EPA RMP lookup

A facility that holds more than a threshold quantity of a listed toxic or flammable substance in one process must file a Risk Management Plan with EPA (40 CFR Part 68) and update it at least every 5 years. In Louisiana, LDEQ runs the delegated program under LAC 33:III Chapter 59.

EPA no longer publishes RMP data online: its RMP Public Data Tool is offline pending the 2026 rulemaking. This skill reads the **Data Liberation Project's FOIA'd copy of the full EPA RMP database**, which DLP publishes as static JSON at [data-liberation-project.github.io/epa-rmp-viewer](https://data-liberation-project.github.io/epa-rmp-viewer/). No key, login, or bulk download is needed.

- **Coverage.** All 21,814 facilities that have ever filed, in 56 states and territories, and every submission from 1999 on. Louisiana has 540 facilities, 310 of them not deregistered.
- **Vintage.** DLP refreshes the data when EPA answers its FOIA requests: 2023-07, 2023-11, 2024-01, 2024-04, 2024-07, 2025-01, 2025-04 and 2026-01. The newest validation date in the Louisiana file is 2025-12-30. A facility that first registered, or a submission validated, after EPA's last release is **missing**. `health` prints the current vintage; cite it.
- **License.** CC BY-SA 4.0. Credit "EPA RMP database via the Data Liberation Project (FOIA)".

## Script

```bash
S="${CLAUDE_PLUGIN_ROOT}/skills/epa-rmp-lookup"
R() { uv run -q --no-project python -I "$S/rmp.py" "$@"; }

R health                                         # sources up, data vintage
R search "Norco"                                 # name, previous names, address, city
R search "Shell" --state LA,TX --include-dereg   # deregistered facilities too
R near 29.9955 -90.4099 --radius-km 5            # facilities around a home or school
R facility 100000026009                          # the full profile from the latest submission
R facility 100000026009 --submission 1000038236  # a past submission
R accidents 100000026009 --csv shell_rmp_acc.csv # every accident, all submissions
R summary 100000026009                           # executive summary text
R crosswalk 100000026009                         # FRS registry and every program ID
R oca                                            # how to reach worst-case scenario data
R estimate 100000026009                          # screening worst-case distances, by EPA's method
R estimate 100000026009 --receptors              # ...and the receptors inside the largest distance
R estimate 100000094211 --receptors --radius-mi 5 # receptors within a radius you choose instead
R estimate --chemical chlorine --quantity-lb 2000 --chemical propane --quantity-lb 90000 \
  --label "proposed terminal" --lat 29.99 --lon -90.41 --receptors   # quantities from an application
R receptors --facility 100000026009 --radius-km 5   # schools, colleges, nursing homes, hospitals
R receptors 29.9955 -90.4099 --radius-km 3       # around any point (a proposed site)
R receptors --facility 100000094211 --radius-km 8 --extra ldoe_centers.csv  # merge a list you obtained
```

- `--json` goes before or after the subcommand, and `--refresh` bypasses the cache.
- The cache lives under `~/.cache/bayou/epa-rmp-lookup/`. State files, facility indexes and code lookups are kept 7 days. Submissions are kept indefinitely, because a validated submission never changes.
- Exit codes: 3 means the ID was not found; 5 means a source is unavailable.

## Workflow

1. **Find the facility.**
   - `search` matches every word against the current name, previous names, address and city.
   - RMP names are the operator's own and change with owners: Shell's Norco refinery is "Equilon Enterprises LLC dba Shell-NORCO LA REFINER", formerly four Motiva names. Search a distinctive word.
   - One industrial complex often files several RMPs: Shell Norco has a refinery plus East and West chemical plant sites. List all of them with `near` on the complex's coordinates.
   - For a proposed facility there is no RMP yet. Use `near` to list the existing RMP facilities around the site or the receptors.
2. **`facility <EPAFacilityID>`.** Read it in this order:
   - **Header.**
     - Submission type and reason, and the 5-year update due date. An overdue update is itself a compliance lead.
     - Deregistration date and reason.
     - OSHA PSM, EPCRA 302 and Title V status, and the last safety inspection with the inspecting agency.
     - Location method and what the point describes, e.g. "Plant Entrance (Personnel)". The RMP coordinate is often a gate or office.
     - `FRS_Lat/Long`, a second point.
   - **Regulated substances.** Each chemical shows the largest quantity held in any single process and how many processes hold it.
     - RMP quantities are per-process maxima, and processes can share inventory, so **never sum them** into a facility total.
     - "Flammable Mixture" rows list their components. The quantity is the whole mixture.
   - **Processes.**
     - **Program level 3** means the process is subject to OSHA PSM or is in a listed NAICS code, with a full prevention program. Level 1 means no public receptor lies within the worst-case distance and no accident with off-site consequences in 5 years.
     - **PHA** is the process hazard analysis. `its changes due` is the expected date for resolving the PHA's recommendations, so it can be in the future.
     - **Hazards** are those the PHA identified. Hurricanes, floods and tornadoes marked `No` in coastal Louisiana are worth quoting.
   - **Emergency response.**
     - Whether the facility responds to releases itself or relies on public responders, the coordinating agency and its phone, and plan review and training dates.
     - Exercise, drill, tabletop and LEPC-coordination answers. `No` with no date is common in older submissions.
   - **Submission history.** Names and operators over time; it shows ownership changes.
   - **Accident history.** See [Accidents](#accidents).
3. **`accidents`** prints full detail for each accident:
   - release type and source, duration, weather;
   - deaths and injuries by category, and off-site hospitalizations, evacuations and sheltering in place;
   - property and environmental damage;
   - initiating event, contributing factors, changes made, and whether off-site responders were notified.

   `--csv` writes one row per accident and chemical.
4. **`summary`** prints the executive summary. It is the facility's own narrative: its description of worst-case scenarios, prevention and accident history is advocacy, not data. Quote it only to contrast it with the structured fields or with NRC and CSB records.
5. **`crosswalk`** links the facility to everything else. See [Crosswalk](#crosswalk-to-frs-and-other-programs).

## Accidents

- **Each submission covers only the 5 years before it.** The latest submission alone hides older accidents: Shell Norco's 2023 RMP lists none, but its 2015 RMP lists a 2010-01-22 fire and its 1999 and 2004 RMPs list six more back to 1993. The script reads **every** submission and keeps each event once. Accidents on the same day count as one event, keeping the newest submission's version; two accidents in one submission on the same day stay separate. This is the Data Liberation Project's deduplication rule. Each row shows the submission it came from.
- **`NoAccidents` is unreliable.** Shell's four latest submissions set `NoAccidents=No` and list no accidents. Count rows; the script flags the mismatch.
- **Rows can be incomplete.** Shell's 2002-10-08 accident (50 people evacuated off-site) lists no chemical in the RMP itself. The script prints "(no chemical listed in the RMP)".
- **Narrow criteria.** An accident goes in the RMP only if it involved a covered process and caused one of the following:
  - on-site deaths, injuries or significant property damage;
  - known off-site deaths, injuries, evacuations, sheltering in place, or property or environmental damage.

  Most NRC reportable-quantity releases and flaring events never qualify. **More NRC reports than RMP accidents is expected, not proof of under-reporting.** A specific NRC or CSB event that clearly meets the criteria (an evacuation, an injury) and is missing from the next RMP is a lead worth raising in a comment or a records request. It is not a finding until the facility's or EPA's file confirms it.
- **"None reported" is not "none occurred."** Say "the facility's RMPs list no accidents" and give the years covered.

## What this data does not contain

- **The facility's own off-site consequence analysis (OCA):** its worst-case and alternative release scenarios, distances to endpoints, and the population and public receptors inside them. These are kept off the internet by law (CAA 112(r)(7)(H), 40 CFR Part 1400), and they are **not in the FOIA'd data**. Never write that the facility's worst case "was checked" or "is X miles" from this skill. `estimate` gives a different thing, our own screening estimate (see [Screening estimate](#screening-estimate)); call it that.

  `oca` prints the routes, verified against EPA's pages on 2026-10-16:
  - **Federal Reading Rooms.** 10 facilities a month anywhere, plus every facility affecting the LEPC jurisdiction where you live or work. Take notes only; bring photo ID and proof of address.
  - **The Vulnerable Zone Indicator System.** The e-mail form at epa.gov/rmp/forms/vulnerable-zone-indicator-system, or the RMP Reporting Center at 703-227-7650 / RMPRC@epacdx.net. It says whether an address may be inside a facility's vulnerable zone. The old `cdxapps.epa.gov/vzis/` link now just redirects to CDX.
  - **The parish LEPC.**
- **Facility emergency contacts.** The FOIA'd data has no contact names, titles or 24-hour phones. It has only the coordinating response agency, its phone, and the LEPC. Do not imply a contact was looked up.
- **Anything after the vintage.** For a current RMP, ask a reading room for the non-OCA RMP, FOIA EPA through PAL, or request it from LDEQ (`la-public-records-request`).
- **The 2024 rule's information-availability duty** (40 CFR 68.210(d)–(h): hazard information on request for residents within 6 miles). Its compliance date is May 10, 2028, and EPA's Common Sense Approach proposal (91 FR 8970, Feb. 24, 2026, docket EPA-HQ-OLEM-2025-0313) may change it. Do not cite it as a current right; check ecfr.gov first.

## Screening estimate

`estimate <EPAFacilityID>` applies EPA's *Risk Management Program Guidance for Offsite Consequence Analysis* (EPA 550-B-99-009, March 2009) to each process and chemical in the latest submission:

- **Toxic gases** (22 substances, Exhibit B-1): the whole reported quantity is released as gas over 10 minutes (40 CFR 68.25(c)(1)), at worst-case weather (F stability, 1.5 m/s). Endpoints come from 40 CFR 68 appendix A. Chlorine, sulfur dioxide and ammonia use their own Reference Tables 9–12; for ammonia the larger of the pressurized (Table 9) and refrigerated (Table 10) answers is reported. Dense gases use Tables 5 and 7, and neutrally buoyant gases use Tables 1 and 3. Diborane, hydrocyanic acid and hydrogen fluoride are lighter than air but may behave as dense gases (Exhibit B-1 notes d and i), so both answers are computed and the larger is reported. Hydrogen fluoride is treated as anhydrous: the RMP category also covers 50%+ acid, which is a liquid.
- **Toxic liquids** (50 substances, Exhibit B-2): the whole quantity spills into an undiked pool 1 cm deep (40 CFR 68.25(d); guidance Section 3.2.2). The evaporation rate is QR = QS × 1.4 × LF × DF (Equations 3-3 and 3-4), and the pool lasts t = QS/QR minutes (Equation 3-5). A pool gone in 10 minutes or less uses the 10-minute tables (1/3, 5/7); a longer one uses the 60-minute tables (2/4, 6/8). Because QS cancels, the duration and so the table depend only on the chemical and the temperature case, never on the quantity. The RMP does not record storage temperature, so two cases are printed:
  - **at 25 °C** (Liquid Factor Ambient), the headline figure, used for the largest distance and the receptor radius;
  - **if kept hot** (Liquid Factor Boiling, for liquids above 50 °C or near boiling), the upper end. Hydrazine and the toluene diisocyanates switch to the dense-gas tables in this case (Exhibit B-2 note d).

  Ask the facility or the application which case applies; process liquids are often hot. Titanium tetrachloride and sulfur trioxide react with moist air, which the generic tables do not model.
- **Flammables** (63 substances, Exhibit C-1): the vapor cloud explosion distance to 1 psi from Equation C-2, D(mi) = 0.0081 × (0.1 × W(lb) × Hc / 4,680)^1/3. A "Flammable Mixture" gives a range, because the RMP lists its components but not their fractions.
- **Not estimated:**
  - water solutions and oleum (aqueous ammonia, hydrochloric, hydrofluoric and nitric acid, formaldehyde solution; Exhibit B-3), because their factors depend on the concentration, which the RMP does not carry;
  - nitrogen tetroxide, which the 1999 exhibits don't list;
  - CBI identities.

  Run those through EPA/NOAA's [RMP*Comp](https://cdxapps.epa.gov/olem-rmp-comp/), which uses the same method.
- **Entered quantities.** `--chemical NAME --quantity-lb N`, repeated, screens quantities you supply, with `--lat/--lon` for receptors. Names match the RMP list: an exact name or a unique part of one, or the ChemicalID. "ammonia" alone is ambiguous between anhydrous and the 20% solution. Use it for:
  - a proposed facility, with the inventory stated in its permit application, citing the page;
  - an existing facility's largest single vessel, if the application or a Tier II gives it. That is the quantity 68.25(b) models, so it answers the "process total overstates" objection.
- **Skipped rows.** A row with no quantity, or with a CBI claim, is listed as not estimated rather than screened. `estimate` warns when a facility has deregistered, because its last submission may list chemicals it no longer holds.
- **Receptor radius.** `--receptors` uses the largest rural distance. At a large complex that is often the 25-mile cap, driven by a storage or logistics process total (St. Charles Operations' 20 million lb of ethylene oxide in "Site Logistics"), and it sweeps in a whole metro area. Run the realistic case as well: `--radius-mi N`, or manual mode with a single vessel's quantity (one 20,000 lb ethylene oxide vessel screens to 4.8 mi rural).
- **Urban and rural** are both printed. Use urban only where the area around the plant is full of buildings or obstructions. A distance of 25 is the tables' cap, which means "25 or more".

**How to describe it.** Write "a screening estimate by EPA's 2009 guidance method, computed from the quantity [the facility] reported for [process]". Never write "the facility's worst-case zone". It is likely to **overstate** the facility's own figure:
- The rule uses the largest single vessel or pipe (68.25(b)), and RMP quantities are whole-process maxima.
- The facility may claim passive mitigation or use a different model.

Use it to ask questions: "a release of the H2S in process S-3 could reach 25 miles by EPA's own screening method; what is the worst-case distance in the facility's RMP, and which schools does it cover?" Confirm the real figure through a reading room or VZIS (`oca`).

**Why it may be published.** 40 CFR 1400.2(i) defines OCA information as sections 2 through 5 of an RMP and any EPA database built from them. This estimate is computed from section 1 registration quantities and EPA's public guidance, and uses nothing from sections 2–5.

The tables were extracted from EPA's PDF on 2026-12-08 and stored in `data/oca.json` with page cites. `data/build/` holds the parser and builder that regenerate it (usage in `build_data.py`). The tests check them against the guidance's own worked examples (Examples 4, 5, 13, 14, 15 and 16). All twelve worst-case reference tables are stored. The Exhibit B-2 endpoints were checked against the current appendix A on eCFR (2026-12-08); all 50 match. eCFR prints titanium tetrachloride's CAS number as 7750-45-0, but its endpoint, 0.020 mg/L, agrees.

## Sensitive receptors

`receptors` lists, by point-to-point distance from a point or an RMP facility's point:

| Kind | Source | Vintage (2026-12-08) |
|---|---|---|
| Public schools | NCES EDGE `Public_School_Locations_Current` (ArcGIS radius query) | 2024-25 |
| Private schools | NCES `Private_School_Locations_Current` (incomplete: NCES's private-school survey is voluntary) | 2023-24 |
| Colleges and trade schools | NCES `Postsecondary_School_Locations_Current` | 2025-26 |
| Nursing homes | CMS Care Compare provider info (`4pq5-n9py`), with coordinates and certified beds | monthly |
| Hospitals | CMS Hospital General Information (`xubh-q36u`). It has no coordinates, so the Census batch geocoder places them, and the geocodes are cached 90 days | quarterly |

- **Gaps.** Unplaced listings are printed by parish; check the ones in your parish by hand.
- **Not covered:** child care centers, jails, parks and churches.
  - HIFLD's child care and nursing home layers no longer answer (checked 2026-12-08), so the skill does not use HIFLD. A NASA-hosted mirror of the old HIFLD education layers did not respond and holds 2021 data.
  - No statewide Louisiana child care list with addresses is published for download (LDOE pages checked 2026-12-08). LDOE's Division of Licensing licenses early learning centers. Request its list of licensed centers (name, physical address, license type, capacity) with `la-public-records-request`, section "Child care centers near a facility". Geocode the addresses, then pass the CSV with `--extra`.
  - In St. Charles Parish, `scp-civics:scp-communities` uses the same NCES and CMS sources inside its community profiles.
- **`--extra FILE`** merges any receptor list you have: a CSV with columns `name`, `lat`, `lon`, and optionally `kind`, `address`, `source`. `kind` defaults to "listed", and `source` to the file name. Rows without coordinates are listed as unplaced.
- **Distances.** They run from an RMP point that is often a gate. For fenceline-to-building distances use `parish-assessor-gis` and `geo-distance`.

## Tier II inventories and the LEPC

The RMP covers only listed substances above threshold, in covered processes. A facility's EPCRA Tier II inventory lists every hazardous chemical on site above 10,000 lb (for extremely hazardous substances, 500 lb or the threshold planning quantity, whichever is lower; 40 CFR 370.10). It gives amounts as range codes, with storage locations unless the facility asked to keep a chemical's location confidential (40 CFR 370.64(b)). Louisiana's Right-to-Know Law makes the LEPC, the local fire department and the State Police Right-to-Know Unit its repositories. Each must give the information to any person on request, with copy fees as in R.S. 44:32 (R.S. 30:2368(B)(1)). Draft the request with `la-public-records-request`, section "Tier II inventories and LEPC records". Put this facility's RMP quantities and the `lepc` field in the draft.

## Coordinates

- **Sign errors.** Some RMP longitudes drop the minus sign (e.g. 92.508333 for a Louisiana gas plant). The script restores it and marks the row. Guam and the Northern Marianas legitimately have positive longitudes.
- **Accuracy.** `near` uses the latest submission's self-reported point, so distances are point-to-point and approximate. For fenceline-to-home distances use `parish-assessor-gis` and `geo-distance`. Use `FRS_Lat/Long` in `facility` as a cross-check.

## Crosswalk to FRS and other programs

FRS (Envirofacts `FRS_PROGRAM_FACILITY`) carries **no RMP program records**: neither an EPAFacilityID lookup nor an `RMP` acronym query returns anything. The bridge is `OtherEPAFacilityID`, the other EPA ID the facility entered in its RMP:
- usually its RCRA handler ID (Shell Norco: LAD008186579);
- sometimes its TRI facility ID (Hexion Norco: 70079RSLTN16122).

`crosswalk` looks that ID up in FRS and lists every program ID at each matching registry. One ID can match more than one registry: Shell's RCRA ID also matches a SEMS site record. Pick the registry whose programs and address fit; the one with the most programs is listed first.

Shell's registry 110013831201 carries LA-TEMPO 1406 and 26336, which are LDEQ AIs. Those feed `ldeq-eric-emissions`, `ldeq-permit-status` and `ldeq-edms-search`. It also carries TRIS 70079SHLLL1205R, which feeds `epa-tri-search`. When the RMP has no other ID, resolve the facility by name and address with `epa-frs-crosswalk`.

## Using it with other skills

- **`csb-nrc-hazmat`.** `hazmat.py nrc --county <parish> --company "<alias|alias>"` lists NRC release reports, and `csb-releases` lists 40 CFR 1604 events (death, inpatient hospitalization or ≥ $1M damage, 2020 on) for the same facility. Line up their dates against `accidents`. The strongest lead is a 1604 event involving a regulated substance from a covered process that is missing from the next RMP. A death, an inpatient hospitalization or $1M+ damage from such a release would ordinarily meet RMP's accident-history criteria, so ask why it is absent.
- **`osha-inspections`.** PSM citations for the same processes; RMP program level 3 means OSHA PSM applies.
- **`chemical-hazard-profile`.** GHS and IARC profiles of the listed substances.
- **`ejscreen-report`.** The RMP proximity indicator (`PRMP`) is a score; `near` names the facilities behind it.
- **`household-exposure`.** Context for a home: which RMP facilities and substances lie within a few km. RMP covers accidental releases, not routine emissions, so keep it separate from RSEI or AERMOD numbers.
- **`la-public-records-request`.** The Tier II inventory, the LEPC's emergency response plan and its meeting records (see [Tier II](#tier-ii-inventories-and-the-lepc)).
- **`permit-analysis`.** Questions SAF-009, SAF-010 and SAF-014 (risk assessment, worst-case modeling, RMP applicability). For an existing facility, compare the permit application's hazard claims against its RMP. For a new one, the RMP comes later, so ask whether one will be required and when.

## Citation format

> EPA Risk Management Plan, Equilon Enterprises LLC dba Shell-NORCO LA REFINER (EPAFacilityID 100000026009), submission 1000108470, validated 2023-12-13: Logistics process (Program 3), flammable mixture 30,000,000 lb. EPA RMP database via the Data Liberation Project (FOIA, data through 2025-12-30), CC BY-SA 4.0; https://data-liberation-project.github.io/epa-rmp-viewer/#/submission:1000108470. Retrieved 2026-10-16.

> Accident of 2002-10-08 (50 persons evacuated off-site), reported in RMP submission 29570 (validated 2004-02-18), EPAFacilityID 100000026009. [same source line]

> Screening estimate (not the facility's worst-case scenario): released as a gas over 10 minutes, the 520,000 lb of hydrogen sulfide reported for process S-3 in RMP submission 1000108470 would reach the toxic endpoint (0.042 mg/L, 40 CFR 68 app. A) beyond the guidance tables' 25-mile limit, by EPA, *Risk Management Program Guidance for Offsite Consequence Analysis* (EPA 550-B-99-009, March 2009), Reference Tables 5 and 7. Computed 2026-12-08.

> Screening estimate (not the facility's worst-case scenario): spilled into an undiked pool 1 cm deep, the 1,080,000 lb of ethylenediamine reported for the Site Logistics process in RMP submission 1000091506 would reach the toxic endpoint (0.49 mg/L, 40 CFR 68 app. A) at about 3.7 miles in rural terrain if stored at 25 °C, and about 18 miles if stored hot, by EPA, *Risk Management Program Guidance for Offsite Consequence Analysis* (EPA 550-B-99-009, March 2009), Equations 3-3 to 3-5 and Reference Table 6. Computed 2026-12-08.

Every command prints its source, the attribution, and the retrieval date. `search` and `near` also print the data vintage. Carry all of them into the citation.
