---
name: fiscal-tradeoff
description: "Use when a project seeks or holds ITEP, a PILOT or another property-tax abatement and the campaign wants the local cost: forgone taxes per taxing body and per job, in teacher salaries or deputies, to rebut 'it grows the tax base'."
argument-hint: "exempt (--millage m.csv | --fastlane-rate R) (--taxes X | --market X) [--rate 0.8] [--years 10] | equivalents --amount X --costs c.csv | per-job --forgone X --jobs N [--reported N] | check --taxes X --stated Y"
allowed-tools: Bash, Read, Write, Edit, Glob, Grep, AskUserQuestion, Skill, WebSearch, WebFetch
metadata:
  freshness-cadence: "annual"
  freshness-watch: "La. Const. art. VII, §18(B) assessment percentages (read 2026-12-14: land 10%, other property 15%); ITEP rule set (80% for 5 years plus 5-year renewal under the 2025 rules; mega-project 93-100%) as carried in itep-lookup; each parish's adopted millages (set every year)"
---

# bayou:fiscal-tradeoff: what the exemption costs the school board

"It'll grow the tax base" is the applicant's strongest line with people who don't care about
emissions. The answer is the exemption itself: under the ITEP rules the company keeps 80% of its
property tax on the project for up to ten years, and the school board, the sheriff and the parish
each give up their share. Said in dollars per body, next to what those dollars pay for locally,
it's a message for fiscal conservatives, small business owners and anyone who has paid their own
property tax in full (`bayou:message-frame`, audience "Fiscal Conservative, Small Business Owner").

Every figure this skill makes is an estimate built from inputs it shows. It is labelled inferred,
and it goes to `FACTS.md` with its inputs.

Bundled:
- `fiscal.py`: `exempt`, `equivalents`, `per-job`, `check` (stdlib, no network)
- `templates/fiscal.md`: the output, `FISCAL.md`
- `tests/test_fiscal.py`: offline tests with synthetic fixtures (`python3 -B -m unittest discover -s tests`)

## Step 1: The exemption

From `bayou:itep-lookup` (`fastlane.py project <ID>`), take for the project:

- `annual_ad_valorem_estimate` (the company's own estimate of a year's property tax before the
  exemption) and `millage_rate`;
- `est_investment`, split into buildings and machinery;
- `est_benefit` (LED's estimated benefit), the rule set, the exemption rate and the term;
- `est_new_jobs`, and at renewal `current_jobs` and `jobs_reduction_reason`.

A 2025-rules application has no jobs section, and an older contract may have none either: say so
rather than "0 jobs". A PILOT lease through
an industrial development board is in the board's resolutions and the bond documents
(`bayou:la-bond-dockets`; for St. Charles, `scp-civics:scp-incentives` where installed): its
payment schedule replaces part of the tax, so subtract it.

Check LED's figure before quoting it:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/fiscal-tradeoff/fiscal.py" check --taxes 15M --rate 80% --years 10 --stated 120M
```

**Live run (FastLane, read 2026-12-14).** Application 20240196-ITE, Valero Refining-New Orleans,
LLC, St. Charles Parish, 2024 Emergency Rules, "FCC Optimization Project": `est_investment`
$144,908,744, `millage_rate` 0.1024, `annual_ad_valorem_estimate` $2,225,798, `est_benefit`
$17,806,386, contract 2026-12-31 to 2031-12-31, no jobs in the application. `check --taxes 2225798
--stated 17806386` matches within $2, and `exempt --fastlane-rate 0.1024 --market 144908744` gives
the same $2,225,798 a year. So LED's estimate here is the whole investment x 15% x the total
millage x 80% x 10 years: no depreciation, no split between buildings and machinery, and the millage
held flat. Say that when you quote it. The real figure is lower if the property depreciates, and the
contract dates cover five years, so the second five depend on a renewal (inferred from the dates).

## Step 2: Who gets the millage

Write `millage.csv`: `body,mills,source`, one row for each millage levied where the project sits
(parish-wide school, sheriff, parish general and road, levee, library, fire, and any district
millage). Sources: the assessor's millage sheet for the tax year, the parish's or school board's
budget (for St. Charles, `scp-civics:scp-budget`), the Louisiana Tax Commission's annual report, or
the body's audited financial statements (`bayou:la-legislative-auditor`). Use the latest adopted
year and say which.

## Step 3: What each body gives up

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/fiscal-tradeoff/fiscal.py" exempt --millage millage.csv \
  --taxes 15M --rate 80% --years 10 --start-year 2027
```

`--fastlane-rate 0.1024` takes FastLane's `millage_rate` (a fraction: 0.1024 is 102.4 mills) in
place of `--millage` when you only need the total. It can't split by body, so use the CSV for the
school board's or sheriff's share. Use `--taxes` with the company's own annual estimate where the
filing has one. Otherwise
`--market` with the investment, at 15% (La. Const. art. VII, §18(B): "Other property 15%", which
covers industrial buildings and machinery; land is 10% and land is not exempted under ITEP), or
`--assessed` with the assessor's figure. `--decline 5%` lets the value fall with depreciation; say
that the figure is held flat when you don't use it, since a flat value overstates later years.

The output says what it doesn't count: the costs the project brings to the same bodies, and any
payment in lieu of taxes.

## Step 4: In terms people can picture

`costs.csv`: `label,cost,source`, each a local cost from the body's own record: a teacher's salary
and benefits from the school board's adopted salary schedule and budget, a patrol deputy from the
sheriff's budget, a year of a school bus route, a mile of road overlay from the parish's bid
tabulation. Never a statewide average when a local figure exists, and never a figure without a
source.

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/fiscal-tradeoff/fiscal.py" equivalents --amount 6M --costs costs.csv
```

Say "as much as 80 teachers' salaries", not "80 teachers fired": the money isn't earmarked and
the body would decide how to spend it.

## Step 5: Per job

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/fiscal-tradeoff/fiscal.py" per-job --forgone 12M --jobs 300 --reported 140
```

Promised jobs come from the application, reported jobs from the renewal (`itep-lookup`'s
`renewals` and `noncompliance`). Both are the company's own figures; say so.

## Step 6: Write it up

Fill `templates/fiscal.md` as `FISCAL.md` in the project root. Each forgone-tax figure goes to
`FACTS.md` as inferred, with its inputs and their sources. Hand the per-body figures and the
equivalents to `bayou:message-frame` for the fiscal conservative frame and the "tax base"
rebuttal, and to `bayou:public-comment` for a comment to the Local ITEP Committee or the Board of
Commerce and Industry. The Local ITEP Committee's 45-day window and its meeting (open under the
Open Meetings Law) are on `itep-lookup`; put the date on `OPEN.md` with `bayou:project add`.

## Guardrails

- Every number shows its inputs. Never round up, and never add the bodies' shares in a way that
  counts the same dollar twice.
- Say "would have collected" and "as much as", never "stole from" or "took from our kids".
- State taxes forgone and costs to the state (sales tax rebates, Quality Jobs) are separate; this
  skill covers local property tax only.
- A school board's state funding formula counts local revenue; whether an exemption changes the
  state's share is a question for the district's business office, not a claim to make.
