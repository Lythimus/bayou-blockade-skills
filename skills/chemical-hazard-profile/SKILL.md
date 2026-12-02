---
name: chemical-hazard-profile
description: "CAS number or chemical name → GHS hazard statements, signal word, pictograms and IARC cancer group from PubChem, plus EPA cancer calls and IRIS reference values from CompTox when a key is set. Takes a single chemical, a list, or a TRI data file. Also lists what a site reported manufacturing or importing under TSCA Chemical Data Reporting (2024 cycle: production volumes for 2020–2023, uses, workers exposed), by FRS ID, name, CAS number or radius, with confidential (CBI) volumes kept apart from zeros"
allowed-tools: Bash, Read, AskUserQuestion
metadata:
  freshness-cadence: "semiannual"
  freshness-watch: "PubChem PUG-REST GHS section names; CompTox dashboard/API; IARC monograph list; CDR CSV URL"
  freshness-sources: "EPA Chemical Data Reporting | 4y | 2024 | 2029"
---

# Chemical Hazard Profile

Turns a chemical on a permit or a TRI report into a plain statement of what it does to people: the hazard statements a regulator has assigned, whether it is a known or suspected carcinogen, and (with an EPA key) the reference concentrations EPA uses in risk assessment.

Use it on the TRI basic data file from `/bayou:epa-tri-search` (the same state-year files `/bayou:tri-release-report` caches under its `raw/` directory), or when a permit application names pollutants without saying what they do. For Louisiana state-inventory pollutants, take CAS numbers from the `cas` column of `bayou:ldeq-eric-emissions`' `pollutants.csv`. Rows with a `cas_kind` of `element+compounds` or `category-representative` stand for a group, not the single substance the CAS number names.

It reports hazard, not risk. A hazard statement says what a chemical can do at some dose. It says nothing about the dose anyone near a facility receives. Do not write "residents are being exposed to a carcinogen at harmful levels" from this output; write that the facility reports releasing a chemical classified as a carcinogen.

## Parsing arguments

- One or more **CAS numbers** (`71-43-2`) or **names** (`chloroprene`). Prefer the CAS number when the permit gives one: names are ambiguous.
- A **text file**, one chemical per line.
- A **TRI basic data file** (the CSV described in `/bayou:epa-tri-search`). The script reads its `CHEMICAL` and `CAS#` columns and looks up each chemical once.

## Step 1: Run the lookup

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/chemical-hazard-profile/chemical_hazard.py" 71-43-2 chloroprene
python3 "${CLAUDE_PLUGIN_ROOT}/skills/chemical-hazard-profile/chemical_hazard.py" --tri-csv tri_basic.csv
python3 "${CLAUDE_PLUGIN_ROOT}/skills/chemical-hazard-profile/chemical_hazard.py" --all-sources 126-99-8
python3 "${CLAUDE_PLUGIN_ROOT}/skills/chemical-hazard-profile/chemical_hazard.py" --json 71-43-2 > benzene.json
```

No key is needed for the PubChem part. Endpoints, for when the script needs repair:

| Purpose | Request |
|---|---|
| Name or CAS → CID | `https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/name/<term>/cids/JSON` |
| Title and formula | `.../rest/pug/compound/cid/<cid>/property/Title,MolecularFormula/JSON` |
| CAS number (first synonym shaped like one) | `.../rest/pug/compound/cid/<cid>/synonyms/JSON` |
| GHS classification | `https://pubchem.ncbi.nlm.nih.gov/rest/pug_view/data/compound/<cid>/JSON?heading=GHS+Classification` |
| IARC group | `.../rest/pug_view/data/compound/<cid>/JSON?heading=Carcinogen+Classification` |

PubChem asks for no more than five requests per second; the script paces itself, so a 60-chemical TRI list takes about a minute and a half.

## Step 2: EPA CompTox (optional, needs a key)

Read `~/.claude/bayou-credentials.md`. If it has a `CTX_API_KEY` entry, pass it in the environment:

```bash
CTX_API_KEY="<key>" python3 "${CLAUDE_PLUGIN_ROOT}/skills/chemical-hazard-profile/chemical_hazard.py" 126-99-8
```

This adds EPA's cancer call for each exposure route and the IRIS chronic reference dose and reference concentration. The key is free but issued by hand: email `ccte_api@epa.gov`. Without one, say that the EPA section was skipped and give the user the dashboard link (`https://comptox.epa.gov/dashboard/`, search by CAS number) to read the same values in a browser.

Requests go to `https://comptox.epa.gov/ctx-api` with the key in an `x-api-key` header:

| Purpose | Path |
|---|---|
| CAS or name → DTXSID | `/chemical/search/equal/<term>` |
| Cancer calls | `/hazard/cancer-summary/search/by-dtxsid/<dtxsid>` |
| IRIS values | `/hazard/iris/search/by-dtxsid/<dtxsid>` |
| Every toxicity value on file (large) | `/hazard/toxval/search/by-dtxsid/<dtxsid>` |

A 401 or 403 means the key was rejected.

Quirks of the API's output, which the script normalizes:
- IRIS values lose their superscript (`2 x 10 -2 mg/m3`); the script prints `2 x 10^-2`.
- `criticalEffectsSystems` and `tumorSite` are newline-separated lists of organ systems (e.g. "Hematologic"), not specific tumors or endpoints. Quote the IRIS page for the specific effect.
- A cancer call with exposure route `-` means the source did not tie the call to a route; it prints as "route not specified".
- A chemical can carry several calls from one source. Benzene has both an older-scheme IRIS "A (Human carcinogen)" and a "Known/likely human carcinogen" call. Cite the one that matches the assessment you quote.

## Step 3: What the site makes — TSCA Chemical Data Reporting

TRI covers what a facility releases. CDR covers what it manufactures or imports, including
intermediates and products that never appear in TRI, such as Union Carbide's ethylene oxide,
acrolein and ethyleneamines at Taft. The 2024 cycle gives production volume for 2020–2023, the
number of workers reasonably likely to be exposed, maximum concentration, physical form, and
the 2023 industrial and consumer uses.

```bash
C="python3 ${CLAUDE_PLUGIN_ROOT}/skills/chemical-hazard-profile/cdr.py"
$C --frs 110018861793                    # FRS ID from bayou:epa-frs-crosswalk
$C --site "union carbide" --state LA
$C --near 29.98 -90.45 --radius-mi 2     # every reporting site around a home or fenceline
$C --cas 75-21-8 --state LA              # which Louisiana sites make ethylene oxide
$C --frs 110000602465 --uses             # add industrial and consumer/commercial use rows
```

The first run downloads EPA's public CSV release (`2024-cdr-public-csv-data.zip`, 14.4 MB,
April 2026, from [Access CDR Data](https://www.epa.gov/chemical-data-reporting/access-cdr-data))
into `~/.cache/bayou/tsca-cdr/`. The script reads it from the zip without extracting it. If a
future release is over 100 MB the script stops with exit 3 and prints the size and free space:
confirm with the user, then rerun with `--yes`. Exit 2 means the release could not be read.

- **Three states, never two.** Each volume is a number of pounds, "CBI" (the company claimed it
  confidential), or "not reported" (blank). CBI and blank are not zeros and are never added into
  a total. All 35 of Union Carbide St. Charles's 2023 volumes are CBI; say that, and quote the
  national aggregate range EPA does publish beside each chemical.
- **The list is a floor.** About 7,000 rows hide the site's identity entirely and are missing from
  site and radius searches (`--cas` reports how many there are for that chemical). Volumes under the
  reporting threshold are not reported at all: 25,000 lb per site per year in general, and 2,500 lb
  for chemicals subject to certain TSCA actions (40 CFR 711.8). "Not in CDR" does not mean "not on site".
- **"Never at site: Yes"** means the chemical was imported or made under contract and never physically
  present. Blank means the submitter did not answer it; it is not a "No".
- **Use rows join on the TSCA program ID, not the FRS ID.** The FRS IDs in EPA's two use files were
  saved in scientific notation (`1.10065E+11`) and no longer match. The script handles this; any
  other join on those files has to as well.
- **Ranges come from the code columns.** The release's text columns lost "≥" in encoding ("? 90%"),
  so the script labels workers, concentration and byproduct share from the `W`/`M`/`B` codes.
- Then profile each chemical's hazards with Step 1: `$C --frs <id> --json` gives the CAS numbers.

## Reading the output

- **GHS sources disagree, and the script shows one by default.** A PubChem record carries classifications from several bodies. The script lists the EU harmonised classification (Regulation (EC) No 1272/2008) first, because it is a regulator's decision; the ECHA entry beneath it is a tally of what companies notified, with the percentage of notifiers in parentheses. Japan's NITE entries often differ: for chloroprene the EU assigns H350 ("may cause cancer") while one NITE entry assigns H351 ("suspected of causing cancer"). The summary line under each chemical reports the spread of cancer statements across all sources. Run `--all-sources` and name the source before quoting a statement.
- **GHS is not a United States classification.** OSHA's Hazard Communication Standard uses the same statements on safety data sheets, but none of the sources above is a US agency finding. For a US finding, cite IARC alongside EPA's IRIS call (Step 2) or the NTP Report on Carcinogens.
- **IARC groups:** 1 carcinogenic to humans, 2A probably, 2B possibly, 3 not classifiable. "No IARC classification" means IARC has not evaluated the chemical, not that it is safe.
- **TRI categories and mixtures do not resolve.** "Certain glycol ethers", "Lead and lead compounds" and the other `N###` category codes are groups of compounds, and mixed xylenes (CAS 1330-20-7) have no single PubChem compound. The script reports them as not found. Look up a named member compound instead and say which one was used.
- **A name can match the wrong compound.** Check that the CAS number in the output matches the one on the permit.

## Endocrine disruption

Neither source above flags endocrine disruptors. Two lists exist, and both are for reading rather than automated lookup:

- **TEDX List of Potential Endocrine Disruptors**: about 1,400 chemicals with at least one peer-reviewed study showing endocrine effects. TEDX closed in 2019 and the list is frozen. Search it at `https://endocrinedisruption.org/interactive-tools/tedx-list-of-potential-endocrine-disruptors/search-the-tedx-list`. It is not bundled here because its reuse terms have not been checked.
- **EPA Endocrine Disruptor Screening Program** chemical universe: `https://comptox.epa.gov/dashboard/chemical-lists/EDSPUOC`. Being on this list means EPA intends to screen the chemical, not that it found an effect.

Describe a TEDX match as "listed as a potential endocrine disruptor on the basis of published studies", never as a regulatory finding.

## Dead ends

- `api-ccte.epa.gov`, the CompTox API's former host, no longer answers. Use `comptox.epa.gov/ctx-api`.
- The `Pictogram(s)` item in PubChem's GHS section has a blank text value; the pictogram names are in each item's `Markup[].Extra`. A parser that reads only `String` reports no pictograms.

## Presenting the results

For one or two chemicals, give the script's output with the source named. For a TRI list, build a table:

| Chemical | CAS | IARC | Cancer statement (source) | Other serious health statements | Source link |

Sort carcinogens first. "Serious" means the H340s (genetic defects), H350s (cancer), H360s (fertility, unborn child) and H370s (organ damage). Leave flammability and aquatic toxicity out of a health summary unless the user asks. State the retrieval date, and state whether the EPA section ran.

For CDR results (Step 3), list: Chemical | CAS | Activity | 2023 volume (lb, or CBI, or not reported) | National 2023 range | Workers exposed | Never at site. Under the table, give the counts with a volume, CBI and not reported, and say that the list is a floor.

### Citation format

> **PubChem**, Compound Summary for CID 31369 (Chloroprene, CAS 126-99-8), GHS Classification, harmonised classification under Regulation (EC) No 1272/2008: H350 "May cause cancer", source: [PubChem](https://pubchem.ncbi.nlm.nih.gov/compound/31369#section=GHS-Classification) (retrieved 2026-10-11).
>
> **EPA TSCA Chemical Data Reporting, 2024 cycle**, Union Carbide Corp – St. Charles Operations, Hahnville, LA (FRS 110018861793): ethylene oxide (CAS 75-21-8) manufactured on site; 2020–2023 site volumes claimed confidential (CBI); national 2023 production 7.0 to under 8.5 billion lb; 50–<100 workers reasonably likely to be exposed. Source: [2024 CDR public CSV data](https://www.epa.gov/chemical-data-reporting/access-cdr-data) (released April 2026, retrieved 2026-10-23).
>
> **IARC Monographs**, Chloroprene, Group 2B (possibly carcinogenic to humans), as reported in PubChem CID 31369 (retrieved 2026-10-11).

$ARGUMENTS
