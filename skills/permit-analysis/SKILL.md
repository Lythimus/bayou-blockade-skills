---
name: permit-analysis
description: Analyze 1-4 OCRed permit application documents (LDEQ, USACE, LADENR/OCM, LDOTD, FAA, etc.) against the Bayou Blockade question bank. Selects applicable question groups by permit type and process, drafts bespoke project-specific questions modeled on prior campaigns, pauses for user review, then produces a provenance-cited findings report for public-comment work.
argument-hint: <permit-doc-path> [more doc paths, up to 4] [--project-info <path>] [--skip-bespoke] [--no-review] [--single-pass]
allowed-tools: Read, Bash, Grep, Glob, Write, Edit, AskUserQuestion, Skill, WebSearch, WebFetch, Agent
metadata:
  freshness-cadence: "annual"
  freshness-watch: "question bank rule citations and the skills it routes follow-ups to; for the data-center rows: SONRIS OC MapServer layers 6 (Water Wells Registration) and 29 (Ground Water Area of Concern), LPSC R-37905 (no adopted rule as of 2026-12-04), R.S. 47:305.73, R.S. 38:3097.2-.3, R.S. 30:961, LAC 33:III.311 and 501.B.5"
---

# bayou:permit-analysis — permit application interrogation

Analyze 1–4 permit application documents against a curated question bank, generate project-specific questions, and produce a findings report with document-level provenance. The report feeds the downstream Bayou Blockade steps: informational website, social campaign, and the public comment itself.

Bundled data (in this skill's directory):
- `questions/question-bank.csv` — the reusable bank. Columns: `id, question, tier, group, process, level, regulators, permit_types`. Tier `generic` applies by permit type/regulator; tier `process` applies only when the project involves that process (`landfill`, `CCS`, `gas-power`, `data-center`, …).
- `questions/exemplars.csv` — real project-specific questions from prior campaigns (River Birch, Waterford 5 & 6). These are **style exemplars** for Step 3, not questions to ask of new projects.
- `questions/sections.csv` — maps each bank `group` to a default `section_title` + `scope` string, used to render the selected groups as numbered Waterford-style sections.
- `templates/section.md`, `templates/00-INDEX.md`, `templates/FINDINGS-FOR-REPORT.md`, `templates/RESEARCH-TODO.md` — scaffolds for the `verification/` artifact set produced by Steps 5–6.
- `templates/FOLLOWUP-PLAN.md` — scaffold for a next-pass plan when Step 6 surfaces work for later; see Step 6 below.
- `templates/proposed-emissions.csv` — header (plus one example row to overwrite) for the structured air-emissions table Step 6 writes when the project has an air permit; consumed by `bayou:tri-release-report`.

## Parsing arguments

Arguments are 1–4 paths to OCRed permit documents (PDF, .txt, or .md), plus optionally `--project-info <path>` pointing to a project background file. If no document paths are given, ask the user which files to analyze and whether a project-info file exists.

Flags:
- `--skip-bespoke` — skip Step 3 (bank questions only)
- `--no-review` — skip the Step 4 review gate and proceed straight to analysis
- `--single-pass` — skip dispatching Haiku `bayou:permit-extractor` subagents in Step 5a; do the `rg` retrieval sweeps inline and verify in the same pass. Useful for small document sets where subagent dispatch overhead isn't worth it.

## Step 1 — Classify the project

Skim the opening pages of each document (`Read` with `limit`, don't read whole files yet) and the project-info file to determine:

1. **Regulator(s) and permit type(s)** for each document — e.g. LDEQ Air (minor/PSD/Part 70), LDEQ Solid Waste, LPDES, USACE 404/Section 10, Coastal Use Permit, 401 WQC.
2. **Process type(s)**: `landfill`, `CCS`, `gas-power`, `portable-source`, `data-center`, or none. If the project involves a process not yet in the bank (LNG, ammonia, …), note it — bespoke questions in Step 3 will have to carry that weight, and it is a candidate for a new process group later. For an LNG terminal, an interstate gas pipeline, or a compressor station on one, the FERC certificate docket holds the EIS, the conditions and the intervenors; pull it with `bayou:ferc-elibrary` and treat it as a source for the research sweep (Step 5c).

   Select `data-center` for a data center or AI campus, and also for a rezoning, site grant or utility filing where the record or the developer's own filings point to one, even when no end user is named. Five of its rows (`DC-001`, `DC-002`, `DC-012` to `DC-014`) are parish-level questions, and every row except the two generator rows (`DC-006`, `DC-007`, `Air`) has blank `permit_types`, so the group still works on a land-use decision that has no state permit yet. For a power plant built to serve the data center, add `gas-power` as well.

   Select `portable-source` whenever the permit authorizes a source with **no fixed location** — portable or temporary equipment, "any location along" a right-of-way or system, or a standing authorization replacing case-by-case variances. This is easy to miss because such permits are usually small on paper (minor source, low tonnage) while being unusually weak: with no coordinates there can be no dispersion modeling, no ambient-standard demonstration, no EJ screening, and no setback, and siting conditions tend to be circular. The `portable-source-siting` group exists to interrogate exactly that.
3. **Applicant identity** (legal entity, parent company) and **facility location** (parish, nearby communities).

State the classification to the user in one short paragraph before continuing.

## Step 2 — Select applicable bank questions

Load `questions/question-bank.csv` and select rows:

- **By permit type/regulator**: rows whose `permit_types`/`regulators` match the documents under review (blank `permit_types` means the row is scoped by its group, not a specific permit).
- **By process**: all `process` rows matching the process types from Step 1.
- **Always include** these cross-cutting groups regardless of permit type:
  - `applicant-history`, `ej-cumulative`, `public-process`, `emergency-safety`, `climate-resilience`, `cultural-sacred-resources`
  - `eas-it-questions` for any LDEQ permit action requiring an Environmental Assessment Statement
  - `usace-public-interest` when any document is a USACE action
  - `private-finance` when the applicant or its parent files with the SEC, an export-credit agency or federal award may be involved, or the campaign names financing as a pressure point. Its rows carry `permit_types` `Project Finance`, so admit them by group, not by permit type. Answer them with `bayou:financier-map`.
  - `tribal` when `bayou:tribal-context` lists any tribe with a GOIA-parish or Census-area basis for the site, for any federal undertaking (TDAT usually lists tribes for the parish), or for a discharge to water with documented subsistence fishing. State-recognized tribes count the same as federal ones for including the group. `TRB-006`/`007` have blank `permit_types` and run on every permit type the group reaches; the rest filter (`TRB-001`/`002` LPDES, `TRB-003`/`004` 404/Section 10, `TRB-005` CWSRF only)
  - `fisheries` when the work dredges, fills, discharges, dock-builds or adds vessel traffic in tidal water, Gulf water or a water with a fish advisory; or `bayou:la-fisheries` finds a lease, seed ground, Prohibited polygon or advisory within the reach of the project. `FSH-003`/`004`/`005` run only when a federal permit, license or funding is involved. Answer them with `bayou:la-fisheries` and, for the federal rows, `bayou:ferc-elibrary` or the Corps file.
  - `lighting-flaring` when the project has or adds a flare (refinery, chemical plant, LNG, gas processing, gas power with a flare, landfill gas), when an existing flaring plant is repermitted or expanded, or when a large lit site sits near homes, a refuge or the coastal cheniers. `LFL-001`/`003` filter on `Air`; `LFL-004` has blank `permit_types` and runs on every permit type the group reaches, a rezoning included. Answer them with `bayou:night-lights` (`flares` for the applicant's and comparable plants, `radiance` with a ring and a dark control), then `bayou:ldeq-eric-emissions`, `bayou:epa-ghgrp-search` and `bayou:epa-webfire-reports` for what was reported.
  - `tourism-economy` when `bayou:tourism-recreation-economy places` finds a park, refuge, WMA, heritage area or Natural and Scenic River within the project's reach, when the site fronts the River Road or another designated byway, when the EAS or a rezoning claims jobs and tax benefits, or when the campaign names tourism or recreation. `TRE-002`/`007` filter on `EAS` and `TRE-004` on `404/Section 10`; the rest have blank `permit_types` and run on every permit type the group reaches, a rezoning included. Answer them with `bayou:tourism-recreation-economy` (`places`, `jobs`, `spending`, and its tourist-commission audit step), `bayou:la-species-cultural-review` for listed historic places, and `bayou:night-lights` for light toward a refuge or town.
  - `decision-makers` when an elected or appointed local body votes on the project (rezoning, conditional use, servitude, PILOT or bond inducement, Local ITEP Committee), or a bill before the Legislature would change its legal footing. Its rows have blank `permit_types` and run on every permit type the group reaches. Answer them with `bayou:la-power-map` Step 4 and `bayou:la-legislature`.
- **Exclude** groups with no plausible relevance (e.g. `wetlands-404` for a project with no earthwork) — but when unsure, keep the group; an "Unanswered" finding is itself useful in a comment.
- **Always-include admits the group, not every row in it.** A row inside an always-included group still filters on its own non-blank `permit_types` — e.g. `ej-cumulative` is always-included, but `EJ-008` (`Air`) and `EJ-009` (`Air / EAS`) only fire on an air permit; `cultural-sacred-resources` is always-included, but its solid-waste buffer question (`CSR-003`) only fires on a Solid Waste permit and its §106 questions (`CSR-005`, `CSR-006`, `CSR-010`) only fire on a USACE 404/Section 10 action. `permit_types` is the eligibility filter; `regulators` on a group-scoped row (blank `permit_types`) just names which agency the question addresses and does not itself gate whether the row fires — a row like `CSR-001` (`regulators` LDEQ/USACE, `permit_types` blank) still runs on every permit type the always-included group reaches, an LDOTD or FAA action included.

Once the group set is settled, look up each selected group's `section_title` and `scope` in `questions/sections.csv` — these become the section headings once the question set is finalized in Step 4. Don't assign section numbers or scaffold files yet; the user's edits at the review gate can still add, drop, or move questions between groups.

## Step 3 — Generate bespoke project-specific questions

This is where the strongest comment material comes from. Read `questions/exemplars.csv` first and match its style: every bespoke question **pins the applicant or agency to a specific, checkable fact**. The exemplar patterns:

- **Cite the exact source**: EDMS document number and page, letter date and author, attachment number, Fact Sheet section ("EDMS 14829297, page 271", "the LDOTD letter dated 10/17/2025 (Bao Long Le, P.E.)").
- **Surface internal contradictions**: numbers that disagree between the application's own documents, or between the application and the applicant's other permits.
- **Contrast public statements with the application text** (spokesman quotes, press coverage vs. what is actually requested).
- **Use the site's regulatory history**: prior denials, old objections, enforcement actions — and ask what has materially changed.
- **Quantify the delta**: current permitted level vs. requested level, study date vs. developments since.

To find this material: `rg -in` over the OCR text for numbers, dates, "EDMS", attachment references, named consultants, tonnage/emission figures; compare figures that should agree across documents. Pull in prior findings with the bayou skills where useful (`bayou:ldeq-edms-search` for the docket, `bayou:epa-echo-search` for compliance history, `bayou:ldeq-eric-emissions` for an existing Louisiana facility's certified actual emissions by year, release point and stack parameters, and current TEMPO permitted rates (renewals and modifications: compare the application's emissions summary and EIQ sheets against what the facility has reported, and against its current permit; never add rates across statistical bases), `bayou:cwa-watershed-context` for receiving-water impairment, TMDLs and watershed loads when `water-lpdes`/`water-401` questions are in play, `bayou:ldh-drinking-water` for drinking-water intakes downstream of an outfall (WTR-013, `downstream`) and public-supply wells in a Class VI area of review (CVI-008, `near --aor`), `bayou:itep-lookup` for subsidies, `bayou:pacer-case-search` for litigation, `bayou:la-species-cultural-review` for NRHP proximity, federally listed species at the site (Step 2b) and surveyed waterbird nesting colonies near a coastal site (Step 2c), and `bayou:unmarked-burial-screen` for a R.S. 8:671 documentary screen when `cultural-sacred-resources` questions are in play).

Write the combined output to `permit-questions-proposed.csv` in the current working directory, same columns as the bank plus a `source` column (`bank` or `bespoke`; bespoke ids use a project prefix, e.g. `PROJ-001`).

## Step 4 — Review gate

Stop. Tell the user how many bank and bespoke questions were selected, list the bespoke ones in the reply, and ask them to prune/edit `permit-questions-proposed.csv`. Confirm with AskUserQuestion (proceed / re-generate bespoke / cancel) before analyzing. Re-read the CSV after confirmation — the user may have edited it.

**Finalize sections and scaffold `verification/`.** From the confirmed CSV, derive the final section list: only groups with at least one surviving question become a section. Assign section numbers `01, 02, …` in a sensible reading order (emissions/technical groups first, cumulative/EJ next, resource-specific groups, then compliance/history, EAS/need, and public-process last — follow the Waterford precedent when in doubt), and number questions `Q1..Qn` sequentially across all sections in that order. This numbering is fixed once assigned and carries through Steps 5–6.

Create the `verification/` directory in the current working directory:
- `verification/00-INDEX.md` from `templates/00-INDEX.md` — one row per section, status `TODO`, model/date blank.
- `verification/NN-<slug>.md` from `templates/section.md` for each section — fill in the header (title, scope from `sections.csv`, status `TODO`) and repeat the per-question block once for each confirmed question in that section (its `## Q<n>. <text>` heading plus the four empty role-owned blocks). `<slug>` is the section title, kebab-cased.

  **Substitute `{{n}}` in the anchor comments with the actual question number** — each block carries one (`<!-- HAIKU:Q7 -->`, `<!-- OPUS-VERIFIED:Q7 -->`, `<!-- OPUS-SKILL:Q7 -->`, `<!-- WEBSEARCH:Q7 -->`). This is load-bearing, not decoration. The subagents hold `Edit` rather than `Write` so a whole-file overwrite cannot destroy another role's blocks, and `Edit` demands a unique `old_string`; without per-question anchors the block markers repeat identically under every question and every subagent edit fails. Scaffolding is mechanical — generate these files with a short script rather than by hand, and confirm anchor uniqueness before dispatching: `rg -o 'Q[0-9]+ -->' <file> | sort | uniq -d` should print nothing.

## Step 5 — Analyze the documents (Haiku claims → Opus verifies → research sweep)

This step is a **verification loop**, not a single pass: a cheap model claims candidate evidence with citations, then the orchestrator (you, running as the advanced model) re-checks every claim before it counts as a finding. Never skip straight to writing a flag without having actually looked at the cited line yourself.

It is also three steps, not two, and the boundary between them matters. An earlier run of this skill bundled citation verification and SKILL/WEBSEARCH follow-up research into one step (5b); verification consumed the available context first, so follow-ups got logged "for later" and 15 of 19 were never attempted — even though closing the ones that *did* get attempted later produced two of the campaign's three strongest findings. **5c exists so the research sweep has its own turn, instead of losing a context race it didn't need to run.**

```
5a  Claim          Haiku subagents, parallel, context isolated
5b  Verify         main thread; needs the section in view
    ↓ CHECKPOINT: every Qn past 🔍; every SKILL/WEBSEARCH follow-up
      logged to RESEARCH-TODO with its query. Safe to compact.
5c  Research sweep run every logged follow-up; write to OPUS-SKILL:Qn
    ↓ CHECKPOINT: every R-item is ✅/🟡/⛔ with a written finding or a
      recorded blocker (exact endpoint + error). "Not yet attempted"
      is NOT a terminal state. Safe to compact.
6   Report         needs the whole corpus in view — do NOT compact mid-step
```

Each checkpoint states a **disk condition**, not a vibe — the reason it's safe to discard the conversation there is that everything needed to resume lives in uniquely-addressable `OPUS-VERIFIED:Qn` / `OPUS-SKILL:Qn` anchors in the section files, plus `RESEARCH-TODO.md`'s status vocabulary (`✅`/`🟡`/`⛔`/`⬜`), which lets a fresh context tell "attempted and blocked" apart from "never tried." A fresh session resuming at 5c needs to read only `RESEARCH-TODO.md` (for the query list) and the specific `Qn` anchors it's about to write to — not the full section files. That property, not the step number, is what makes a boundary compactable; if you restructure this step further, preserve it.

### 5a — Claim (Haiku subagents, parallel)

For each section, dispatch a `bayou:permit-extractor` subagent (Agent tool, the custom agent bundled with this skill's plugin — it always runs on Haiku regardless of your own model) with: the section's file path, its list of questions, the relevant document path(s), and the list of available `bayou:*` skills to propose as follow-ups. Dispatch independent sections in parallel — each subagent's context is isolated and discarded on return, so raw OCR text never enters your context, only the `Claimed references` bullets it writes to the section file.

Under `--single-pass`, skip subagent dispatch: do the `rg -in` retrieval sweeps yourself, inline, and write the `Claimed references` block directly — then continue straight into 5b for that section without a separate pass.

### 5b — Verify (you, main thread)

Before working any section, run `/bayou:ocr-validate <work-dir> --doc <stem> [--doc <stem> ...]`
once for this run's document set (not per section) — one `--doc` per `.txt` this `permit-analysis`
invocation was actually given (its own signature caps at 4). Don't omit `--doc` and let it default
to every `canonical/*.json` in `<work-dir>`: `$WORK` can hold OCR output from a larger campaign
than this particular run's document set, and an unscoped sweep would flag documents nobody asked
about here. `<work-dir>` is the OCR pipeline's `$WORK` dir: default `./.ocr-work` next to where the
OCR run was launched, otherwise a sibling of the `.txt` files' own directory, otherwise ask rather
than guess. Treat the resulting `OCR-FLAGS.md` as a pre-seeded 🔍 TODO list layered on top of each
section's own questions — a flagged arithmetic/plausibility/format issue is worth resolving with
its `verify_cmd` even if no question in the bank happens to ask about that field directly.

For each section file, work question by question:

1. **Re-read every claimed citation yourself.** Open the cited `file:line` with `Read` (a small window around the line) and check the claim against the actual text. `.txt` carries a `=== PAGE <n> ===` marker line at every page boundary (including blank pages) — that's structure, not content; recover a page number by scanning backward to the nearest one, never by treating a marker line itself as a citation.
   - **Never write "blank," "empty," "illegible," or "cannot be determined" into a finding, and
     never assert that the same field disagrees across citations, without a `/bayou:ocr-verify`
     block pasted under Verified citations.** A `.txt` line alone — or a silent visual re-read of
     the source PDF — is not sufficient evidence for either claim; see
     `ocr-verify/references/failure-cases.md` for the two real incidents (a collapsed checkbox
     glyph misread as "illegible," a repeated-digit permit number misread as a genuine
     cross-document discrepancy) that motivate this rule. Run:
     ```
     /bayou:ocr-verify <work-dir> <stem|file.txt> <"snippet"|file.txt:LINE|page:x0,y0,x1,y1> [--tally]
     ```
     and paste its fixed `VALUE/STATUS/CITATION/EVIDENCE/NOTE` output block verbatim. `--tally` is
     required whenever the claim is a cross-citation disagreement, especially when the two readings
     are near-identical strings (a repeated-digit count off by one, a transposed digit). Reserve
     `ESCALATE-TO-USER` (put the rendered crop in front of the user rather than resolving it
     yourself) for citations that are load-bearing for a `🔴` finding, not merely `⚪ PARKED`
     context — most contested cells resolve inside `ocr-verify` itself and don't need it.
2. Write the result under **Verified citations** (respecting the `<!-- ROLES -->` protocol — never touch the `Claimed references` line above it):
   - If the citation and characterization are accurate, mark it `✅` and paste the exact quote.
   - If the line number or characterization is off but you can locate the real citation, mark it `⚠️ CORRECTED`, give the corrected `file:line`, and explain what changed.
   - If you cannot locate or confirm the claim at all, mark it `❌ UNVERIFIED` — never guess a citation into existence.
   - Reserve `🔍 TODO` for a citation you haven't gotten to yet (should be rare — resolve before closing the section).
   - Alongside accuracy, assign relevance: `🔴 REPORT-RELEVANT` (supports a finding worth including in the report) or `⚪ PARKED` (verified but not report-worthy on its own — context, negative results, or too minor).
3. **Do not run SKILL/WEBSEARCH follow-ups here — log them.** For every `SKILL (bayou:xxx): <query>` and `WEBSEARCH: <query>` follow-up Haiku proposed, append an entry to `verification/RESEARCH-TODO.md` with status `⬜ OPEN`: the question anchor (`Qn`), the exact query, and which mechanism (SKILL name, or WEBSEARCH). This is the only action 5b takes on a follow-up — running it is 5c's job. Logging is cheap and can't saturate context the way running every follow-up inline does, which is the whole point of the split.
4. Update `verification/00-INDEX.md`: section status to `DONE`, model `Opus`, today's date — once every question in the section has moved past `🔍 TODO`. (`DONE` here describes citation verification, not the research sweep — 5c can still have open items against a `DONE` section.)

`❌ UNVERIFIED` and `⚪ PARKED` items still matter (an unanswered or contradicted question is itself a finding) but only `✅`/`⚠️` × `🔴` items graduate to the report in Step 6.

### 5c — Research sweep (every logged follow-up gets a terminal state)

When requested, or when a material environmental-data limitation could change a finding,
use [`bayou:environmental-data-audit`](../environmental-data-audit/SKILL.md) on the relevant
inputs and claim. Examples include missing records being treated as zero, incompatible
geographies or averaging periods, and permitted maximums compared with reported releases.
Log the scoped audit as a SKILL follow-up, carry its supported wording and limitations
into the affected finding, and link its saved assessment when present. This is conditional;
routine lookups and well-supported findings do not need an added audit stage.

If the project keeps an `OPEN.md` ([project layout](../../references/project-layout.md)), it links to `RESEARCH-TODO.md` rather than copying it. When 5c ends with items `⛔ BLOCKED`, add one OPEN.md item per blocked group (`closes-with: verification/RESEARCH-TODO.md Q34, Q41`). Blocked items then show up in the project's `next` ranking. `RESEARCH-TODO.md` stays the record of status.

Work through every `⬜ OPEN` item in `RESEARCH-TODO.md`. The exit condition for this step is not "the highest-value items are done" — it's that **every item is `✅ RESOLVED`, `🟡 PARTIAL`, or `⛔ BLOCKED`**, each with either a written finding (spliced into the question's `OPUS-SKILL:Qn` or `WEBSEARCH:Qn` anchor) or a recorded blocker (the exact endpoint and error). `⬜ OPEN`/"not yet attempted" is not a terminal state for an item this step touches — an item can end `⛔ BLOCKED`, but not untouched.

- **For a SKILL item**: run the skill yourself, write the result under **SKILL findings** with `🔴`/`⚪` relevance, and update the item's status in `RESEARCH-TODO.md`. If the skill call fails (API error, rate limit, auth gate), that failure — endpoint, exact error, date — *is* the terminal state (`⛔ BLOCKED`); do not leave it `⬜` and do not guess at what the result would have been.
  - `cultural-sacred-resources` questions default to two follow-ups even if Haiku didn't propose them in 5a: `bayou:la-species-cultural-review` (NRHP proximity via the NPS ArcGIS layer) and `bayou:unmarked-burial-screen` (the R.S. 8:671 documentary screen). Log and run both whenever the section has surviving questions, the same way `OCR-FLAGS.md` items are treated as a pre-seeded TODO layered on top of the section's own questions.
  - `tribal` questions default to `bayou:tribal-context` `screen` at the project footprint, for the tribe list, each tribe's basis and contacts. Never write a finding that states a tribe's interest or use of a place; the finding is what the record shows about notice and consultation. `TRB-001`/`TRB-002` also go to `bayou:cwa-watershed-context` for the receiving water's criteria and advisories.
  - `PIR-006` (listed species, migratory birds, site surveys) defaults the same way to `bayou:la-species-cultural-review` Steps 2b and 2c at the project footprint. Step 2c covers only surveyed coastal colonies, so for an inland site record its null as "outside the colony survey's coverage", not as "no colonies".
  - Questions about accidental-release risk (`SAF-009`, `SAF-010`, `SAF-014`) go to `bayou:epa-rmp-lookup`. For an existing facility or a neighbor, `facility` gives the regulated substances by process, the program level, the hazards its PHA identified and its accident history, which you can compare with the application's safety claims. `near` lists the RMP facilities around the site. Worst-case scenario (OCA) data is not online; never report it as checked.
  - Lab-accreditation questions (`WTR-012`, or any question that turns on data from a commercial lab) go to `bayou:ldeq-lelap-labs`. Take the lab name and address, matrix, exact method, analyte and sample date from the lab report, then run `check`. The current scope alone never settles a past sample date. Pull the EDMS certificate it names, and run the applicability screen before calling a gap a defect.
  - `GAS-005` (new pipelines and compressor stations to serve the facility, and who reviews them) goes to `bayou:phmsa-npms-search` for the existing lines near the site and to `bayou:ferc-elibrary` for any interstate line or LNG component: `search "<applicant or pipeline operator>"`, then `docket`, `eis` and `orders` on the CP docket. An intrastate lateral has no FERC docket; say so rather than reporting FERC review as missing.
  - Questions about an applicant's incident history (`HIST-003`, `HIST-008`) go to `bayou:csb-nrc-hazmat`. `csb-releases` and `csb-investigations` cover the severe events, `nrc-summary` with the facility's parish and company aliases counts reported releases over the period asked, and `csb-detail` shows whether CSB recommendations to the applicant are still open. Report NRC counts as reports made, with updates counted separately, not as confirmed releases. Confirm NRC downloads over one file with the user (exit code 4).
  - `HIST-012` and `HIST-013` go to `bayou:violation-ledger` (`dmr`, `candidates` and `enforcement` for violations no action covers; `settlements --ai <AI> --open` for an open LDEQ settlement and its Date To AG + 45 comment deadline). Report the ledger's labels as given ("possible bar — for counsel", "link unknown"). `PUB-023` is answered by asking the user; if no 2050.7(C) request is on file, offer to draft one.
  - Site-screen questions have point-lookup defaults. Each script reports a failed or out-of-coverage source separately from "none found"; record a failure as `⛔ BLOCKED`, never as a clear result.
    - **Attainment status, NNSR and offsets** (`AIR-002`, `AIR-019`, `AIR-020`): `bayou:household-exposure` `scripts/nonattainment.py --lat --lon`. It checks every NAAQS layer, including the revoked 1-hour and 1997 8-hour ozone standards. A "maintenance" answer under a current standard does not settle what the area owes under a revoked one.
    - **Wetlands and fish habitat** (`wetlands-404`, `coastal-cup` and `water-401` questions, and any dredging, fill or outfall in tidal water): `bayou:la-species-cultural-review` Step 2d (`wetlands_efh.py`). It gives the NWI Cowardin codes with the date of the imagery they were mapped from, and the EFH species and life stages that trigger Magnuson-Stevens consultation. NWI is not a delineation, so compare it with the applicant's delineation (`WET-001`); do not substitute it.
    - **Mitigation credit supply** (`WET-003`, `WET-007`, `WET-008`, and any "will purchase credits" claim): `bayou:ribits`. Run `point` at each fill or dredge location; it needs no browser but gives no credit figures. Then run Find Credits in a browser after the user approves its consent banner, and parse the result with `ledger`. Compare the habitat types the delineation says are lost (`WET-002`) with the classifications that have credits. Date the snapshot, never turn credits into acres, and for a coastal use permit ask which §724.E.1 route the record names.
    - **Fisheries** (`fisheries` questions, `CUP-009`, `INF-002`): `bayou:la-fisheries` `fisheries.py` at the dock, outfall, dredge area and disposal site. It can't say whether shellfish water is open or closed, and "no lease" in a public oyster area isn't "no oystering". Never print a lessee's name. Where the question is trips, landings or licences by parish, the follow-up is an LDWF request through `bayou:la-public-records-request`, logged as `⛔ BLOCKED` until answered.
    - **Flaring and lights** (`lighting-flaring` questions, `INF-017`, `CLM-007`): `bayou:night-lights`. A year with no EOG row is "not in catalog", never zero; resolve each flare site to a facility before naming it (EOG's "refinery" class includes chemical plants); report radiance as bins with the zone's pixel count, against a dark control, by month or year. Credit "Source: VIIRS Nightfire, Colorado School of Mines" on any table or figure.
    - **Data centers** (`data-center` questions):
      - Water (`DC-001` to `DC-004`): for a public system, `bayou:ldh-drinking-water` gives the system's record and population served. The developer's site or incentive application may state the system's excess capacity (MGD), so compare it with the demand. For wells, query the Department of Conservation and Energy's SONRIS map service (`https://sonris-gis.dnr.la.gov/arcgis/rest/services/DNRSvc/OC/MapServer`, layers verified 2026-12-04):
        - Layer 6, Water Wells Registration: point and distance query; fields `USE_DESCRIPTION`, `WELL_STATUS`, `AQUIFER_NAME`, `WELL_DEPTH`, `CASING_DIAMETER`, `PUMP_RATE`. It also carries `OWNERS_NAME`; never print it for domestic wells.
        - Layer 29: the areas of groundwater concern. On 2026-12-04 these were Jonesboro-Hodge, Monroe-West Monroe and Ruston only.
        - `bayou:usgs-water-data` gives aquifer water-level trends.
        - The capital-area parishes' well pumpage is on the SONRIS data portal (Capital Area Water Well Pumpage).
        - No public list of surface-water cooperative endeavor agreements was found. Ask DCE for any agreement for the site through `bayou:la-public-records-request`.
      - Load and cost (`DC-008` to `DC-010`): `bayou:lpsc-dockets`. Find the certification or service-agreement docket and read the order, not only the application. A private plant's route is LPSC R-37905 (docketId 32758). It had no adopted rule as of 2026-12-04 (staff's final proposed rules 11/4/2026), so check the docket for an order first.
      - Incentives (`DC-011`, `DC-012`): `bayou:itep-lookup` for ITEP and Quality Jobs, `bayou:la-bond-dockets` and `scp-civics:scp-incentives` (if installed) for PILOTs. Read R.S. 47:305.73 with `bayou:la-rs-search` before quoting the exemption's terms.
      - Generators (`DC-006`, `DC-007`): read LAC 33:III.311 and 501.B.5 with `bayou:lac33-search`. The federal limits are 40 CFR 60.4211(f) and 63.6640(f), checked on eCFR 2026-12-04. EPA's May 1, 2025 fact sheet and FAQ on backup generators and grid reliability applies the existing exception for dispatch by the local balancing authority (NSPS IIII, and NESHAP ZZZZ at area sources of HAP only; a major HAP source has no exception), with its Duke Energy interpretation as the example. The rule text itself did not change. A data center enrolling generators in a program that pays it is still limited to that exception.
    - **Hazard exposure** (`CLM-001`, `CLM-005`, `CLM-006`, and any applicant citation of FEMA's National Risk Index): `bayou:fema-flood` `nri.py`, at both tract and parish level. When the application says a hazard is the "highest risk", check which measure it used (rating or expected annual loss) and at what level.
    - **Demographics and vulnerability** (`EJ-002`, `EJ-006`): `bayou:ejscreen-report` first, then `svi.py` as a second, tract-level index.
    - **Need for a power plant** (`EAS-010`, `GAS-001`): `bayou:ferc-elibrary` `miso_queue.py --state LA --parish <parish>` and `--poi <substation>`. These list the other generation queued at the same substation and the applicant's own withdrawn requests.
    - **What a chemical plant makes** (any question about products, intermediates or on-site inventory): `bayou:chemical-hazard-profile` `cdr.py --frs <id>`. CBI volumes are not zeros.
  - Questions about siting, land use or receptor distance default to `bayou:parish-assessor-gis` (`footprint`, then `receptors`). That covers `SWS-001` and any claim in the application about the "nearest residence", a setback, or the zoning, in St. Charles, Ascension or St. James. Check the applicant's figure against the edge-to-edge distance from the site's parcels to the nearest occupied home. Report the home as a distance, not a name.
  - Low-frequency noise questions (`INF-015`–`INF-017`, or any claim in a noise analysis about flares, compressors, fans or blowdowns) go to four skills (the second is in the bayou-lab plugin; skip it if that is not installed):
    - `bayou:ldeq-eric-emissions sources <AI> --receptor lat,lon` for the existing low-frequency sources nearby, with stack parameters;
    - `bayou-lab:lf-acoustic-baselines` for archived infrasound and seismic spectra near the site (`stations`, then `psd` or `compare`). Note its date limits: nothing public near Norco after 2022-02;
    - `bayou:wind-history` Step 4 to screen nighttime refraction toward the nearest homes;
    - `bayou:epa-webfire-reports` and `bayou:ldeq-edms-search` for flaring and blowdown frequency.

    An archived baseline describes the regional sound field, not the level at the receptor, so cite it as context, not as a measurement of the project.
  - Questions about local approvals (`INF-006` local land use and a letter of no objection, `SWS-005` a parish solid waste plan) and any rezoning, conditional use or servitude the project needs go to `bayou:parish-council-agendas`: `track <parish> "<applicant or case>"` for the P&Z and council record, `alerts <parish> --term "<applicant>"` for upcoming items. It covers seven parishes; the table in its SKILL.md lists them.
  - Questions about the deciding officials and the Legislature (`DEC-001` to `DEC-003`) go to `bayou:la-power-map` Step 4 (personal financial disclosures checked against `ENTITIES.md`; a match is a lead with a report number, never a finding of a conflict). `DEC-004` is la-power-map Step 2 with a roster from `bayou:la-legislature` or the parish. `DEC-005` and `DEC-006` go to `bayou:la-legislature` (`bills`, `bill`, `vote`, `agendas --meeting`).
- **For a WEBSEARCH item**: dispatch a `bayou:permit-websearch` subagent (Agent tool, runs on Sonnet) with the query and question context — **including the question number**, which it needs to find its `<!-- WEBSEARCH:Qn -->` anchor. It writes the Answer/Findings/Gaps/Suggested-relevance block under **Web research (WEBSEARCH)**. Treat its suggested relevance as a proposal — override it in `FINDINGS-FOR-REPORT.md` if the evidence warrants a different call.

  A websearch subagent that cannot complete its edit is instructed to return the finished block verbatim in its final message rather than force a write. That message is the only channel you have to its work, so **capture the block when the completion notification arrives and splice it in yourself** — don't re-dispatch and don't let it drop.

  Read its **Gaps / caveats** as carefully as its Findings. A caveat that undercuts the legal theory behind a bespoke question is more valuable than a confirmation, and it is your job — not the subagent's — to narrow or drop the finding in `FINDINGS-FOR-REPORT.md` when that happens. Say so explicitly in the file rather than quietly softening the wording, so the comment letter's author knows which arguments are safe to plead.

**Principles for this sweep** — each one traces to a specific failure observed in a prior run, kept here so a future pass applies the rule rather than needing a human to notice the same thing again:

- **Ordering is for sequencing, not stopping.** If you rank the open items (by expected value, by blocking-status, by anything), the ranking may decide what you do *first* — it must never decide what you skip. In the run that motivated this rule, the items ranked 6th and 11th of 14 produced the two strongest findings of the campaign, while items ranked 3rd and 4th produced only incremental confirmation of what was already known. A ranked list whose tail never gets attempted is not a prioritization, it's a silent scope cut — and 5c's exit condition above exists specifically to make that impossible.
- **Fan out proven access patterns; run first-of-kind lookups inline.** Parallel dispatch is safe once a skill/endpoint's behavior on this project is known-good. The first call to a new skill, or a query shape not tried before, should run inline, because several "independent read-only lookups" in past runs turned out to be diagnosis in disguise (an inert filter parameter, a reCAPTCHA gate) — the correct output was a *characterized blocker*, and a fanned-out subagent tends to paper over that by reporting "no results" instead of "this endpoint doesn't work the way we assumed."
- **Verify that a filter filtered.** Before reporting any filtered API result set as authoritative, re-run the same query with the filter removed and compare the totals. Equal totals mean the filter was silently ignored — the result set is the unfiltered one, not what it claims to be. This is not hypothetical: both `bayou:ldeq-edms-search`'s `keywords` parameter and `bayou:epa-echo-search`'s `p_county` parameter were found to be completely inert this way, and both failed silently (full unfiltered results, no error) rather than raising anything that would prompt a second look.
- **Check what an aggregate field actually aggregates before citing it.** A rollup, total, or average may sum across a broader scope than its name implies (`bayou:epa-echo-search`'s `TotalPenalties` is all-program, not per-program — confirmed $4.9M all-program against $1.6M CAA-only for the same parish, both correct at their own scope). Confirm the scope before putting a number in a finding.
- **Aggregating across a heterogeneous area dilutes the signal.** When screening an area the permit doesn't fix to one site (parish-wide, corridor-wide, a right-of-way with no fixed location), a single population-weighted average pulls the result toward the largest low-burden subarea and can hide a severely affected pocket. Report **per-subarea values plus the share of the population above the relevant threshold**, and state the method used. (This is why an EJScreen sweep should default to a per-parish or per-block-group breakdown, not a single flattened average, when the permitted activity spans multiple areas.)

## Step 6 — Report

This step needs the whole corpus in view at once — every section file, `FINDINGS-FOR-REPORT.md`, and `RESEARCH-TODO.md` — because synthesizing the report means cross-checking findings against each other, not just transcribing them one at a time. **Do not compact mid-step.** If context runs out partway through, finish the current file's edits and stop at a section boundary rather than losing the cross-file view partway through a comparison.

Synthesize the downstream artifacts from the completed `verification/` files:

1. **`verification/FINDINGS-FOR-REPORT.md`** (from `templates/FINDINGS-FOR-REPORT.md`) — every `✅` or `⚠️` finding flagged `🔴 REPORT-RELEVANT`, grouped by section, one bullet per finding: question id, one-to-two sentence statement, citation, flags. This is the report's evidentiary backbone.
2. **Downgrade re-check.** Before adding new findings, re-read the *existing* `FINDINGS-FOR-REPORT.md` bullets against everything 5c resolved since they were written. Research doesn't only add support — it can undercut an earlier finding (establish that a legal theory is unavailable, that a number was wrong at a different scope, that a caveat narrows a claim). When it does, narrow or drop the finding and **say so explicitly in the file** (what changed, and why) rather than quietly softening the wording or leaving stale text next to newer contradicting evidence. (Worked example from a prior campaign: research established that a planned "missing EAS" pleading argument was legally unavailable because the record's exemption made the absence of that document lawful — the value of that research was recording the settled negative, not finding a new violation.)
3. **`verification/RESEARCH-TODO.md`** (populated during 5b, closed out during 5c) — finalize it: every item should already carry a terminal status from 5c; write up any that are `⛔ BLOCKED` with enough detail (exact endpoint, error, suggested next step) that a follow-up pass can pick it up without re-deriving context.
4. **Follow-up plan for anything still open.** If `RESEARCH-TODO.md` or the downgrade re-check surfaces work that belongs in a later pass (a blocked item worth a different approach, a new-process bank candidate that needs its own research), sketch it using `templates/FOLLOWUP-PLAN.md` — its per-phase header block (Reads/Writes/Context/Parallel/Checkpoint/Resume cost) is the same structure this skill's own Step 5 split follows, so model, parallelism, and compaction-safety decisions get made explicitly instead of improvised in the moment.
5. **`verification/proposed-emissions.csv`** (from `templates/proposed-emissions.csv`) — only when an air-emissions section is in play. One row per pollutant from the application's facility-wide emissions summary: `chemical,cas,amount,unit,basis,source_doc,page,ocr_verified`. `unit` is as printed (`tpy`, `lb/yr`, `lb/hr`, `g/yr`); `basis` is `PTE`, `allowable`, or `hourly`; `ocr_verified` is `yes` only for a figure that went through the 5b verify pass and, if any reader disagreed on it, `/bayou:ocr-verify`. Include criteria pollutants (NOx, SO2, CO, PM, VOC) too — `bayou:tri-release-report` lists them as not TRI-reportable rather than dropping them. Copy numbers from the verified section files, not from a fresh read of the OCR text; leave the CAS blank rather than guessing it. This file is what lets `bayou:tri-release-report` add the proposed facility to a cumulative-burden chart.
6. **Bank promotion candidates** — bespoke questions from this project that are actually reusable (for the process type or permit type generally). Report these directly in your reply (not a file): suggest the generalized wording and target group/tier. The user decides whether to add them to `question-bank.csv` — this is the feedback loop that grows the bank.

In your reply: summarize the 5–10 strongest findings from `FINDINGS-FOR-REPORT.md` (ordered by strength, not by section), note how many `RESEARCH-TODO` items remain open, note anything the downgrade re-check changed, and point at both file paths.

## Maintaining the bank

When there appears to be relevant questions to add/edit: edit `question-bank.csv` directly, keep ids stable (never renumber existing rows; append with the next number in the prefix), and add new process types as new `process` values with their own id prefix. After a campaign concludes, its bespoke questions belong in `exemplars.csv` with a project column value.