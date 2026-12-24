---
name: permit-analysis
description: "Use to analyze 1-4 OCRed permit application documents (LDEQ, USACE, OCM, LDOTD, FAA) against the Bayou Blockade question bank, producing a cited findings report for a public comment."
argument-hint: <permit-doc-path> [more doc paths, up to 4] [--project-info <path>] [--skip-bespoke] [--no-review] [--single-pass]
allowed-tools: Read, Bash, Grep, Glob, Write, Edit, AskUserQuestion, Skill, WebSearch, WebFetch, Agent
metadata:
  freshness-cadence: "annual"
  freshness-watch: "question bank rule citations; the skills routing.md sends follow-ups to; the public-comment posture tier tables the defect-type tier hints mirror; for the data-center rows: SONRIS OC MapServer layers 6 (Water Wells Registration) and 29 (Ground Water Area of Concern), LPSC R-37905 (no adopted rule as of 2026-12-04), R.S. 47:305.73, R.S. 38:3097.2-.3, R.S. 30:961, LAC 33:III.311 and 501.B.5"
---

# bayou:permit-analysis — permit application interrogation

Analyze 1–4 permit application documents against a curated question bank, generate project-specific questions, and produce a findings report with document-level provenance. The report feeds the downstream Bayou Blockade steps: informational website, social campaign, and the public comment itself.

**The bank is organized by defect, not only by topic.** A comment moves a decision when it shows a defect the decision-maker has to answer, ranked by `bayou:public-comment`'s posture tiers (a missing required element, a limit that exists only in narrative, a contradiction that changes applicability, monitoring that can't verify its limit, an unresolved staff objection). So every bank row says which defect it tests for, under which authority, and what cure the comment should end in. Topic groups still organize the verification files; the defect type and its tier hint decide what leads the report.

Bundled data (in this skill's directory):
- `questions/question-bank.csv` — the reusable bank. Columns: `id, question, tier, group, process, level, regulators, permit_types, defect_type, authority, cure, followups`.
  - `permit_types`: `;`-separated codes from `permit-types.csv`. Blank means the row is scoped by its group.
  - `tier`: `generic` or `process`. A `process` row applies only when the project involves that process (`landfill`, `CCS`, `gas-power`, `data-center`, …).
  - `defect_type`: a code from `defect-types.csv`.
  - `authority`: the rule whose failure is the defect. It is copied from the row's own text or the public-comment hooks files, never added from memory. `per-finding` means the finding must name it.
  - `cure`: blank means the defect type's default cure.
  - `followups`: `;`-separated skill calls; see `routing.md`.
- `questions/defect-types.csv` — the defect vocabulary: what each finding must show (`test`), whether it needs an authority, the default cure, and a tier hint per posture (permit, land-use, financing, private-finance, section-106, federal-review, title-v-petition). The hints mirror the tier tables in `../public-comment/postures/`; the posture file governs.
- `questions/permit-types.csv` — permit-type codes, with `implies` (`Air-PSD` brings `Air`, and every LDEQ permit code brings the meta-code `LDEQ`, which tags rows whose statutes or records only an LDEQ action has).
- `questions/sections.csv` — per group: section title, scope, reading `order`, `include_when` (`always`, `match`, `permit:<codes>`, `process:<name>` or `condition`), `include_note`, and `default_followups`.
- `questions/exemplars.csv` — real project-specific questions from prior campaigns (River Birch, Waterford 5 & 6). These are **style exemplars** for Step 3, not questions to ask of new projects.
- `bank.py` — `select` (Step 2), `conditions`, `scaffold` (Step 4) and `lint`. Standard library only.
- `routing.md` — what to know before running each follow-up skill (Step 5c).
- `templates/section.md`, `templates/00-INDEX.md`, `templates/FINDINGS-FOR-REPORT.md`, `templates/RESEARCH-TODO.md` — scaffolds for the `verification/` artifact set produced by Steps 4–6.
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

1. **Permit types**, as codes from `questions/permit-types.csv`, for each document. Examples: `Air` plus `Air-PSD` or `Air-Part70`, `Solid-Waste`, `LPDES`, `404-Sec10`, `CUP`, `401-WQC`, `EAS`, `TEFRA`, `Land-Use`. Add `EAS` only when R.S. 30:2018(A) covers the action: a new permit or major modification at major-source levels, for hazardous waste, for solid waste disposal or for a major discharge. A minor air source is exempt (2018(E)(2)).
2. **Process types**: `landfill`, `CCS`, `gas-power`, `portable-source`, `class-vi-uic`, `data-center`, or none. `python3 -I bank.py conditions` prints when to select each process, including the two that are easy to miss: `portable-source` for any source with no fixed location, and `data-center` for a land-use decision where the developer's filings point to one. For a process not yet in the bank (LNG, ammonia, …), note it. Bespoke questions in Step 3 will have to carry that weight, and it is a candidate for a new process group later. For an LNG terminal, an interstate gas pipeline, or a compressor station on one, the FERC certificate docket holds the EIS, the conditions and the intervenors; pull it with `bayou:ferc-elibrary` and treat it as a source for the research sweep (Step 5c).
3. **Applicant identity** (legal entity, parent company) and **facility location** (parish, nearby communities).
4. **Posture**: the kind of decision the comment will go to (`permit`, `land-use`, `financing`, `private-finance`, `section-106`, `federal-review`, `title-v-petition`). It sets the tier hints. Under `title-v-petition`, the hints follow what EPA objects to: missing applicable requirements, limits only in narrative and monitoring that can't show compliance are Tier 1; alternatives, BACT and benefits carry no tier (NSR terms go to the state appeal); health and cumulative findings are Tier 3 setting. A statement of basis that is silent on a term, or a term changed after the comment period, is Tier 1 in the posture but hinted 2 by type: raise it when the finding is confirmed. Under `federal-review`, Tier 1 is reserved for findings that change the level or scope of Corps review (NWP limits, 333.18(c) scope factors, whole-project benefits), so a missing consultation is Tier 2 there. When unsure, use `permit`.

State the classification to the user in one short paragraph before continuing.

## Step 2 — Select applicable bank questions

Run the selector from the run directory:

```
python3 -I "${CLAUDE_PLUGIN_ROOT}/skills/permit-analysis/bank.py" select \
  --types Air,EAS --process portable-source --posture permit \
  [--include-group tribal,fisheries] [--exclude-group wetlands-404] [--add FIN-001] \
  -o permit-questions-proposed.csv
```

It applies the rules in `sections.csv` and writes every eligible row with its `defect_type`, `tier_hint` and `selected_by`:

- **A group is the unit of admission.** `always` groups (applicant history, EJ and cumulative impacts, public process, emergency safety, climate resilience, cultural and sacred resources, permit conditions) are always admitted. `permit:` and `process:` groups are admitted by the classification. A `match` group is admitted when any of its rows names one of the action's permit types.
- **Admitting a group admits the group, not every row in it.** A row with non-blank `permit_types` still filters on them. Examples: `EJ-008` fires only on `Air`, `CSR-003` only on `Solid-Waste`, and `CSR-001` (blank) on every action the group reaches, an LDOTD or FAA action included. `regulators` names the agency a question addresses and never gates.
- **Conditional groups are your call.** The script never admits a `condition` group (tribal, fisheries, lighting and flaring, tourism, pipeline route, decision-makers, private finance), because each depends on another skill's output or on the campaign. It prints each one's `include_note`. Check the condition, running the named screen if needed, and re-run with `--include-group`.
- **For a minor air source with no EAS**, the `eas-it-questions` group isn't admitted by type. Include it anyway: LDEQ still owes the *Save Ourselves* IT determinations (R.S. 30:2018(H)), so ask for its findings, never for the missing EAS.
- `--add` takes rows outside the rules when the project needs them. An example is landfill financial-assurance rows for a project with closure obligations. Say why at the review gate.
- `--exclude-group` drops a group with no plausible relevance (`wetlands-404` for a project with no earthwork). When unsure, keep it: an "Unanswered" finding is itself useful in a comment.

Report the script's summary to the user: the groups admitted and why, the conditional groups and what you decided, and the counts by tier hint. Section numbers are assigned at the review gate, not now.

## Step 3 — Generate bespoke project-specific questions

This is where the strongest comment material comes from. Read `questions/exemplars.csv` first and match its style: every bespoke question **pins the applicant or agency to a specific, checkable fact**. Each exemplar pattern maps onto a defect type, and the strongest map onto the Tier 1 ones:

- **Cite the exact source**: EDMS document number and page, letter date and author, attachment number, Fact Sheet section ("EDMS 14829297, page 271", "the LDOTD letter dated 10/17/2025 (Bao Long Le, P.E.)"). Every type needs this.
- **Surface internal contradictions** (`contradiction`, `applicability`): numbers that disagree between the application's own documents, or between the application and the applicant's other permits. The finding is strongest when the governing number sits near a threshold.
- **Find the limit that exists only in narrative** (`narrative-only-limit`): a throughput, hours or event count the emission math uses that no condition fixes.
- **Find the objection that was never resolved** (`staff-objection`): a modeling coordinator's email, an RFI, a letter of inconsistency, and what happened next.
- **Contrast public statements with the application text** (`contradiction`, `disclosure-gap`): spokesman quotes and press coverage against what is actually requested.
- **Use the site's regulatory history** (`prior-practice`, `disclosure-gap`): prior denials, old objections, enforcement actions, and what has materially changed.
- **Quantify the delta** (`applicability`, `analysis-gap`): current permitted level against requested level, study date against developments since.

To find this material: `rg -in` over the OCR text for numbers, dates, "EDMS", attachment references, named consultants, tonnage/emission figures; compare figures that should agree across documents. Pull in prior findings with the bayou skills where useful (`bayou:ldeq-edms-search` for the docket, `bayou:epa-echo-search` for compliance history, `bayou:ldeq-eric-emissions` for an existing Louisiana facility's certified actual emissions by year, release point and stack parameters, and current TEMPO permitted rates (renewals and modifications: compare the application's emissions summary and EIQ sheets against what the facility has reported, and against its current permit; never add rates across statistical bases), `bayou:cwa-watershed-context` for receiving-water impairment, TMDLs and watershed loads when `water-lpdes`/`water-401` questions are in play, `bayou:ldh-drinking-water` for drinking-water intakes downstream of an outfall (WTR-013, `downstream`) and public-supply wells in a Class VI area of review (CVI-008, `near --aor`), `bayou:itep-lookup` for subsidies, `bayou:pacer-case-search` for litigation, `bayou:la-species-cultural-review` for NRHP proximity, federally listed species at the site (Step 2b) and surveyed waterbird nesting colonies near a coastal site (Step 2c), and `bayou:unmarked-burial-screen` for a R.S. 8:671 documentary screen when `cultural-sacred-resources` questions are in play).

Give every bespoke row the bank's columns:
- **`defect_type`**: the finding the question could establish.
- **`authority`**: required for `missing-element`, `unmet-predicate`, `missing-consultation` and `conflict-of-interest`. Check it live with `bayou:la-rs-search`, `bayou:lac33-search`, eCFR or the hooks files before writing it in; never from memory. A question with no checkable authority takes a weaker type (`analysis-gap`, `record-demand`). That is the honest Tier 2 ceiling, and it keeps the tier hints meaningful.
- **`cure`**: the condition or record demand the comment would end in.
- **`followups`**: the skills that answer it.

A question that fits no defect type is research for the campaign, not a comment question. Keep it in the project notes instead.

Append the bespoke rows to `permit-questions-proposed.csv`: same columns, `source` `bespoke`, `tier_hint` from `defect-types.csv` for the posture, `selected_by` `bespoke`. Bespoke ids use a project prefix, e.g. `PROJ-001`.

## Step 4 — Review gate

Stop. Tell the user how many bank and bespoke questions were selected and the counts by tier hint. List the bespoke ones in the reply, with each one's defect type. Ask them to prune or edit `permit-questions-proposed.csv`. Prune candidates are `context` rows the campaign doesn't need and tier-3 rows in groups the campaign won't argue. Never prune a row only because its tier is low: tier 2 is where issues get preserved for appeal. Confirm with AskUserQuestion (proceed / re-generate bespoke / cancel) before analyzing. Re-read the CSV after confirmation, because the user may have edited it.

**Scaffold `verification/`** from the confirmed CSV:

```
python3 -I "${CLAUDE_PLUGIN_ROOT}/skills/permit-analysis/bank.py" scaffold permit-questions-proposed.csv \
  --out verification --project "<project name>" --posture permit
```

It does four things:
- **Sections:** only groups with at least one surviving question become sections, numbered `01, 02, …` in `sections.csv` reading order. Technical groups come first, then cumulative and EJ, resource-specific groups, compliance history, need and EAS, and public process last.
- **Questions:** numbered `Q1..Qn` across all sections. This numbering is fixed and carries through Steps 5–6.
- **Files:** writes `00-INDEX.md` and one `NN-<slug>.md` per section. Each question gets a `## Qn. [ID] text` heading, its `> Test` line (defect type, tier hint, test, authority, cure) and its four role-owned blocks with unique per-question anchors (`<!-- HAIKU:Q7 -->`, `<!-- OPUS-VERIFIED:Q7 -->`, `<!-- OPUS-SKILL:Q7 -->`, `<!-- WEBSEARCH:Q7 -->`). The anchors are load-bearing: the subagents hold `Edit`, not `Write`, so a whole-file overwrite cannot destroy another role's blocks, and `Edit` needs a unique `old_string`. The script fails if any anchor repeats.
- **Follow-ups:** seeds `verification/RESEARCH-TODO.md` with the bank's follow-ups (row `followups` plus group `default_followups`), one `⬜ OPEN` item per distinct skill call listing every question it serves.

It refuses to write into a `verification/` that already holds `.md` files. `--force` is only for a fresh run. It warns about any row without a defect type; give it one, or accept that the verifier has no test to establish for it.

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

For each section, dispatch a `bayou:permit-extractor` subagent (Agent tool, the custom agent bundled with this skill's plugin — it always runs on Haiku regardless of your own model) with: the section's file path, its list of questions, the relevant document path(s), the list of available `bayou:*` skills to propose as follow-ups, and the follow-ups already seeded for its questions (so it proposes only new ones). Each question in the file carries its `> Test` line; the extractor aims its searches at what that test needs (see the agent's instructions). Dispatch independent sections in parallel — each subagent's context is isolated and discarded on return, so raw OCR text never enters your context, only the `Claimed references` bullets it writes to the section file.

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
2. Write the result under **Verified citations** (respecting the `<!-- ROLES -->` protocol — never touch the `Claimed references` line above it). Start the block with one line against the question's `> Test`: `Defect: established`, `Defect: partly`, or `Defect: not established`, with a clause saying why. "Established" means the verified citations show every element of the test. For a `missing-element` or `narrative-only-limit` defect that includes the absence searches, with the terms and files searched. A defect that is not established can still be a finding: a question the record leaves unanswered goes in the comment as an open question.
   - If the citation and characterization are accurate, mark it `✅` and paste the exact quote.
   - If the line number or characterization is off but you can locate the real citation, mark it `⚠️ CORRECTED`, give the corrected `file:line`, and explain what changed.
   - If you cannot locate or confirm the claim at all, mark it `❌ UNVERIFIED` — never guess a citation into existence.
   - Reserve `🔍 TODO` for a citation you haven't gotten to yet (should be rare — resolve before closing the section).
   - Alongside accuracy, assign relevance: `🔴 REPORT-RELEVANT` (supports a finding worth including in the report) or `⚪ PARKED` (verified but not report-worthy on its own — context, negative results, or too minor).
3. **Do not run SKILL/WEBSEARCH follow-ups here — log them.** The scaffold already seeded the bank's follow-ups. For every `SKILL (bayou:xxx): <query>` and `WEBSEARCH: <query>` follow-up Haiku proposed that a seeded item doesn't already cover, append an entry under "Proposed during extraction" in `verification/RESEARCH-TODO.md` with status `⬜ OPEN`: the question anchor (`Qn`), the exact query, and which mechanism (SKILL name, or WEBSEARCH). Where Haiku's query sharpens a seeded call (an AI number, a date range), add it to the seeded item instead. This is the only action 5b takes on a follow-up — running it is 5c's job. Logging is cheap and can't saturate context the way running every follow-up inline does, which is the whole point of the split.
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
  - Before the first call to a skill in this run, read its entry in [`routing.md`](routing.md): which step to run, what the output can and cannot show, and how to word a null or a failure. The seeded items name the skill; `routing.md` names the step, the caveats and the privacy rules (lessee names, domestic-well owners, burial coordinates).
  - A call that serves several questions runs once; write its result under each listed question's `OPUS-SKILL:Qn` anchor, worded for that question's test.
  - `PUB-023` is answered by asking the user; if no R.S. 30:2050.7(C) request is on file, offer to draft one.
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

1. **`verification/FINDINGS-FOR-REPORT.md`** (from `templates/FINDINGS-FOR-REPORT.md`) — every `✅` or `⚠️` finding flagged `🔴 REPORT-RELEVANT`, grouped by section. This is the report's evidentiary backbone. Each bullet carries:
   - the question number and id;
   - its defect type and tier hint;
   - `record` (in the agency's noticed record) or `outside` (ECHO, EJScreen, a court docket, with source and retrieval date);
   - a one-to-two sentence statement, the citation and the flags;
   - an indented line with the authority and the cure.

   🔴 still means "belongs in the report", at any tier: Tier 3 health, EJ and alternatives findings are drafted from this file too. The narrowing happens in two sections at the top:
   - **Tier 1 candidates:** findings whose defect is established and whose tier hint is 1, each with its cure.
   - **Core of the case:** the two to four verified facts that together carry the central objection, and any independent second thread. Write it last, after the downgrade re-check, from the whole file. It is the step that turns a list into an argument.
2. **Downgrade re-check.** Before adding new findings, re-read the *existing* `FINDINGS-FOR-REPORT.md` bullets against everything 5c resolved since they were written. Research doesn't only add support — it can undercut an earlier finding (establish that a legal theory is unavailable, that a number was wrong at a different scope, that a caveat narrows a claim). When it does, narrow or drop the finding and **say so explicitly in the file** (what changed, and why) rather than quietly softening the wording or leaving stale text next to newer contradicting evidence. (Worked example from a prior campaign: research established that a planned "missing EAS" pleading argument was legally unavailable because the record's exemption made the absence of that document lawful — the value of that research was recording the settled negative, not finding a new violation.)
3. **`verification/RESEARCH-TODO.md`** (populated during 5b, closed out during 5c) — finalize it: every item should already carry a terminal status from 5c; write up any that are `⛔ BLOCKED` with enough detail (exact endpoint, error, suggested next step) that a follow-up pass can pick it up without re-deriving context.
4. **Follow-up plan for anything still open.** If `RESEARCH-TODO.md` or the downgrade re-check surfaces work that belongs in a later pass (a blocked item worth a different approach, a new-process bank candidate that needs its own research), sketch it using `templates/FOLLOWUP-PLAN.md` — its per-phase header block (Reads/Writes/Context/Parallel/Checkpoint/Resume cost) is the same structure this skill's own Step 5 split follows, so model, parallelism, and compaction-safety decisions get made explicitly instead of improvised in the moment.
5. **`verification/proposed-emissions.csv`** (from `templates/proposed-emissions.csv`) — only when an air-emissions section is in play. One row per pollutant from the application's facility-wide emissions summary: `chemical,cas,amount,unit,basis,source_doc,page,ocr_verified`. `unit` is as printed (`tpy`, `lb/yr`, `lb/hr`, `g/yr`); `basis` is `PTE`, `allowable`, or `hourly`; `ocr_verified` is `yes` only for a figure that went through the 5b verify pass and, if any reader disagreed on it, `/bayou:ocr-verify`. Include criteria pollutants (NOx, SO2, CO, PM, VOC) too — `bayou:tri-release-report` lists them as not TRI-reportable rather than dropping them. Copy numbers from the verified section files, not from a fresh read of the OCR text; leave the CAS blank rather than guessing it. This file is what lets `bayou:tri-release-report` add the proposed facility to a cumulative-burden chart.
6. **Bank promotion candidates** — bespoke questions from this project that are actually reusable (for the process type or permit type generally), especially ones that established a Tier 1 defect. Report these directly in your reply (not a file). For each, give the generalized wording, target group, `permit_types` codes, `defect_type`, the authority (checked live) and the follow-ups. The user decides whether to add them to `question-bank.csv`; this is the feedback loop that grows the bank.

In your reply: give the core of the case, then the 5–10 strongest findings from `FINDINGS-FOR-REPORT.md` (Tier 1 candidates first, ordered by strength, not by section), note how many `RESEARCH-TODO` items remain open, note anything the downgrade re-check changed, and point at both file paths.

## Maintaining the bank

When there appears to be relevant questions to add/edit: edit `question-bank.csv` directly, keep ids stable (never renumber existing rows; append with the next number in the prefix), and add new process types as new `process` values with their own id prefix. After a campaign concludes, its bespoke questions belong in `exemplars.csv` with a project column value.

Every row needs:
- a `defect_type` from `defect-types.csv`;
- `permit_types` codes from `permit-types.csv`, or blank for a group-scoped row;
- an `authority` where its type requires one, copied from a primary source you checked, never from memory;
- `followups` naming real skills.

Phrase a new row as a defect test, not a topic. "Does the permit make the throughput the emission math assumes an enforceable cap?" can establish a defect. "Are emissions realistic?" cannot. A row that cites a case or an agency order must match what `../public-comment/references/` says about it. Tag a row with the narrowest permit type it really needs: a tag narrower than the question silently drops it from projects it applies to.

Run `python3 -I bank.py lint` and `python3 -B -m unittest discover -s skills/permit-analysis/tests` after any change to the bank, `sections.csv` or the vocabularies. Adding a defect type means adding its tier hints and checking them against the posture files' tier tables.