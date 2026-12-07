---
name: lac33-search
description: Look up Louisiana Administrative Code text by citation or keyword. Title 33 (LDEQ environmental regulations, e.g. LAC 33:I.317) and Title 43 (Natural Resources, including the coastal use permit rules in LAC 43:I Chapter 7, e.g. 43:I.723.C.6, plus Conservation, mineral resources, state lands and CPRA). Resolves subsection paths and keeps Parts that share section numbers apart.
allowed-tools: Bash, WebFetch, AskUserQuestion
metadata:
  freshness-cadence: "semiannual"
  freshness-watch: "doa.la.gov Office of the State Register LAC page: DOCX media URLs (hashed, change on re-upload), the table's Title/Part labels and edition column; paragraph styles in the compilations (Part, Section, A, 1, a0, i0, AuthorityNote)"
  freshness-sources: "LAC Title 43 Parts I, III, V, VI, VII compilation | irregular | July 2026 | 2027-01; LAC Title 33 Part I compilation | irregular | August 2026 | 2027-02"
---

# Louisiana Administrative Code search (Titles 33 and 43)

Fetches current rule text from the Office of the State Register's official DOCX compilations. Title 33 holds the LDEQ environmental regulations: penalties, permits, inspections, financial assurance, hearings and emission limits. Title 43 holds the Natural Resources rules, including the coastal use permit guidelines and procedures in Part I, Chapter 7.

**Distinct from the statutes.** The LAC holds the implementing regulations. R.S. 30 (environmental quality) and R.S. 49:214.21 et seq. (coastal management) are the enabling statutes; use `bayou:la-rs-search` for them.

## Script

Standard library only. It caches the State Register page for a day, and each compilation by URL, under `~/.cache/bayou/lac/`. Every command takes `--json`.

```bash
L="${CLAUDE_PLUGIN_ROOT}/skills/lac33-search/lac.py"

python3 -I "$L" volumes 43                        # compilations, the Parts each holds, edition label, URL
python3 -I "$L" section 43:I.723.C.6              # one subsection with its Authority and Historical notes
python3 -I "$L" section 43:I.723.H.1.a.i          # deeper paths work, including (a) levels
python3 -I "$L" section 43:I.701                  # a whole section
python3 -I "$L" search 43:I "beneficial use"      # keyword hits across a Part, each with its full path
python3 -I "$L" search 43:I.723 "public hearing"  # search inside one section
python3 -I "$L" section 33:I.317                  # Title 33 works the same way
```

How it reads the compilations (checked 2026-12-05 against 43v01-06, July 2026, and 33v01, August 2026):
- **Part scoping.** One Title 43 file bundles several Parts, and section numbers repeat across them: 43v01-06 has a §723 in Part I (coastal use permits) and another in Part V (state wind leases). The script keys each section by the most recent `Part` heading, so always give the Part.
- **Paths come from the labels.** Paragraph styles set the depth: `A` is A., `1` is 1., `a0` is a., `i0` is i. The label is read from the text. A compound first item such as "a.i." opens both levels. "(a)" and "(i)" nest below i. Unlabelled continuation paragraphs keep the path above them.
- The table of contents and Word index fields (`XE`, `PAGEREF`) are dropped.
- A section ends at the next heading-styled paragraph (Part, Title, Chapter, Subchapter, Subpart, or another §). Every section in both checked files was indexed and ends at its Authority or Historical Note: 240 in 43v01-06 (one heading, §107, is mis-styled `Header`) and 243 in 33v01. The extracted LAC 43:I.723 equals an independently extracted copy of the same edition, letters and digits compared, start to end.
- In 33v01 the penalty-table cells use the `Header` style, so they stay in the text.

Cite the edition label from `volumes` ("July 2026"), not the file's Last-Modified date.

---

## Title 33 volume map

Each Title 33 Part is its own compilation (33v01 is Part I, 33v03 Part III, and so on); `volumes 33` lists them with editions.

| Part | Subject | Typical citations |
|---|---|---|
| **I** | Office of the Secretary — procedural rules, adjudications, penalties, enforcement | LAC 33:I.101, LAC 33:I.317, LAC 33:I.4001 |
| **III** | Air Quality — Title V, NSR, emission standards, excess emissions | LAC 33:III.501, LAC 33:III.919 |
| **V** | Hazardous Waste and Hazardous Materials — RCRA, LDR, financial assurance | LAC 33:V.3701, LAC 33:V.4903 |
| **VI** | Inactive and Abandoned Hazardous Waste Site Remediation (RECAP) | LAC 33:VI.101 |
| **VII** | Solid Waste | LAC 33:VII.501 |
| **IX** | Water Quality — LPDES, stormwater, discharge limits | LAC 33:IX.2301 |
| **XI** | Underground Storage Tanks | LAC 33:XI.101 |
| **XV** | Radiation Protection | LAC 33:XV.101 |


## Title 43 volume map

The State Register splits Title 43 into eight compilations. Resolve the current URLs with `volumes 43`; editions as of 2026-12-05:

| File | Parts | Subject | Edition |
|---|---|---|---|
| 43v01-06 | I, III, V, VI, VII | Office of the Secretary (coastal management, Ch. 7), Management and Finance, Mineral Resources, Water Resources, Coastal Protection | July 2026 |
| 43v09-13 | IX, XI, XIII | Conservation: Natural Gas Policy Act, Pipeline Division, Pipeline Safety | December 2025 |
| 43v15 | XV | Conservation: Surface Mining | September 2011 |
| 43v17 | XVII | Conservation: Injection and Mining (Class VI is here) | March 2025 |
| 43v19 | XIX | Conservation: General Operations | November 2025 |
| 43v27 | XXVII | State Lands | March 2020 |
| 43v29 | XXIX | Oil Spill Prevention and Response | August 2020 |
| 43v31 | XXXI | Coastal Protection and Restoration Authority | November 2019 |

### LAC 43:I Chapter 7, coastal management

| Section | Subject |
|---|---|
| §700 | Definitions (BUDM, "beneficial use of dredged material") |
| §701 | Guidelines applicable to all uses: F (factors the permitting body weighs), G (impacts to avoid "to the maximum extent practicable"), H (the systematic-consideration exception) |
| §703–719 | Use-specific guidelines: levees, linear facilities (705), dredged spoil (707), shoreline modification, surface alterations (711), hydrologic and sediment transport (713), wastes, drainage, oil and gas (719) |
| §723 | Coastal use permit rules: A general, B exemptions, C application, notice, hearings (C.6), additional information (C.7), decisions; D modification; E general permits; F state or local concern; G permit-required determinations; H beneficial use of dredged material |
| §724 | Mitigation (E.1 lists the compensatory mitigation options; see `bayou:ribits`) |
| §725 | Local coastal programs |
| §727–728 | Public hearings and public notice |
| §729 | Special areas |

---

## Picking the Part

Parse the arguments to determine which Part:
- If a specific section is given (e.g., `LAC 33:III.501`), the Roman numeral tells you the Part → **III → Air**
- If only a keyword is given, infer the Part from subject matter:
  - "penalty", "adjudication", "hearing", "enforcement", "financial assurance" → **Part I** (general procedure)
  - "permit", "Title V", "excess emissions", "NOx", "SO2", "flare", "emission limit" → **Part III** (Air)
  - "hazardous waste", "RCRA", "manifest", "Land Disposal Restrictions" → **Part V** (HazWaste)
  - "LPDES", "discharge", "effluent", "TMDL", "water quality" → **Part IX** (Water)
  - "storage tank", "UST", "petroleum release" → **Part XI** (UST)
  - "solid waste", "landfill" → **Part VII** (Solid Waste)
- If uncertain, ask the user which Part or start with Part I (most procedural citations).
- Title 43: coastal use permits, BUDM, mitigation and local coastal programs → **43:I** (Chapter 7). Class VI and injection wells → **43:XVII**. Pipelines → **43:XI** or **XIII**. State water bottoms and leases → **43:V** (mineral leases) or **43:XXVII** (State Lands).


---

## Presenting the results

Present regulatory text verbatim. Structure:

1. **Citation**: `LAC 33:I.317.A` (full citation including part, section, subsection)
2. **Source**: the compilation's URL and edition label from `volumes`
3. **Text**: verbatim regulatory language, preserving subsection lettering
4. **Cross-references**: note any R.S. or other LAC sections cited in the text

### Citation format

> **LAC 33:I.317.A** (August 2026 edition, [doa.la.gov](https://www.doa.la.gov/doa/osr/louisiana-administrative-code/)): [verbatim text]

### Common cross-reference pattern

LAC 33:I frequently cross-references `R.S. 30:2024` (adjudicatory hearings) and `R.S. 30:2025` (penalties). LAC 43:I Chapter 7 cites R.S. 49:214.21-41 (the State and Local Coastal Resources Management Act). When you see these in regulatory text, follow up with `bayou:la-rs-search` to fetch the corresponding statutory language. For scheduled adjudicatory hearings in DEQ matters, run `bayou:la-court-opinions dal-docket --agency DEQ`. DAL does not publish its decisions in those matters, so request them with `bayou:la-public-records-request`.


---

## Common LAC 33:I sections (procedural/enforcement)

| Section | Subject |
|---|---|
| §§101-109 | Public Notification of Contamination |
| §§301-357 | Adjudications (hearing procedures, discovery, evidence) |
| §317 | Requests for Adjudicatory Hearings |
| §§401-499 | Small Business Compliance Assistance |
| §§501-599 | Environmental Compliance Inspections |
| §§701-799 | Emergency Order Procedures |
| §§4001-4099 | Civil Penalty Policy |

## Common LAC 33:III sections (Air)

| Section | Subject |
|---|---|
| §501 | Permit procedures (NSR/PSD) |
| §519 | Title V operating permit requirements |
| §901-919 | Excess emissions and malfunctions |
| §2160 | Financial assurance for closure |
| §5120 | Reasonably Available Control Technology (RACT) |


## Download sizes

33v03 (Air) is about 5 MB and 33v05 (Hazardous Waste) about 2.4 MB; each takes 15–30 seconds the first time. 43v01-06 is 0.4 MB. Only the compilation that holds the requested Part is downloaded.

$ARGUMENTS
