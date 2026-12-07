---
metadata:
  freshness-cadence: "evergreen"
---

# IT cost-benefit ledger

One CSV per campaign that collects every number bearing on the second IT question: whether the
project's social and economic benefits outweigh its environmental costs (*Save Ourselves*, 452
So.2d 1152; `skills/public-comment/references/louisiana-hooks.md`). It holds costs that the
applicant's Environmental Assessment Statement leaves at zero, and it holds the applicant's claimed
benefits next to what the company later reported.

The ledger is not a verdict. The tool never nets costs against benefits or prints a "net benefit".
It shows the two sides in comparable groups, each row carrying its source and its limit, so the
reader sees where the EAS is silent (EAS-001, EAS-002, EAS-007, EAS-009 in
`skills/permit-analysis/questions/question-bank.csv`).

## Where it lives

`<permit-analysis dir>/verification/it-ledger.csv`, next to `proposed-emissions.csv`. Any skill
that writes into it uses the helper:

```bash
L=${CLAUDE_PLUGIN_ROOT}/skills/health-damages/it_ledger.py
python3 $L init   <ledger.csv>                 # header only; refuses to overwrite
python3 $L add    <ledger.csv> --rows rows.csv  # append rows with the same header; validated first
python3 $L check  <ledger.csv>                  # validate every row; exit 1 on any error
python3 $L render <ledger.csv> [--out LEDGER.md]
```

Stdlib only. `add` assigns `id` when blank and refuses a row whose `id` already exists.

## Columns

| Column | Required | Values |
|---|---|---|
| `id` | yes (auto) | `L001`, `L002`, … |
| `side` | yes | `cost` or `benefit` |
| `category` | yes | `health`, `environment`, `fisheries`, `tourism-recreation`, `property`, `public-infrastructure`, `emergency-services`, `jobs`, `payroll`, `tax-revenue`, `tax-abatement`, `other` |
| `item` | yes | Short plain description: "PM2.5-related premature deaths, all-cause mortality" |
| `party` | yes | Who bears the cost or receives the benefit: `residents-near-site`, `parish-public`, `state-public`, `regional-public:<name>`, `national-public`, `global-public`, `parish-government`, `school-board`, `sheriff`, `state-treasury`, `applicant`, `customers`, `workers` |
| `low`, `high` | no | Numbers. Equal when the source gives one figure. Both blank means **not quantified**, which is a valid and useful row. |
| `unit` | yes | `USD/yr`, `USD`, `USD-PV`, `deaths/yr`, `cases/yr`, `days/yr`, `jobs`, `construction-jobs`, `lb/yr`, `tpy`, or another plain unit |
| `dollar_year` | when unit is USD | `2019`, `2024`, … |
| `discount_rate` | when the source discounts | `0.02`, `0.03`, `0.07`; blank otherwise |
| `period` | yes | `annual`, `one-time`, `term:<years>`, or `pv:<start>-<end>` |
| `basis` | yes | `permitted-maximum` (PTE or allowable), `applicant-claim`, `reported-actual`, `agency-estimate`, `published-value`, `modeled` |
| `source` | yes | URL, or document name and EDMS ID |
| `pin` | yes | Page, table, sheet or row the figure comes from |
| `method` | yes | One line: how the figure was made ("tpy × EPA BPT, SOCMI sector, SOUTH region, 2030") |
| `limit` | yes | The one limit a reader must not separate from the number |
| `written_by` | yes | Skill name, or `hand` |
| `date` | yes | ISO date the row was written or the source retrieved |

The header row is exactly those names in that order. A skill that has nothing to put in a column
leaves it empty; it never adds a column. `la-fisheries` (landings value, oyster-lease counts) and
`tourism-recreation-economy` (visitor spending, travel jobs, hotel-tax receipts) fit these columns as they stand: `category` `fisheries` or `tourism-recreation`, `party`
`regional-public:<parish>` or `parish-government`, `basis` `reported-actual` or `agency-estimate`.

## Rules the helper enforces

1. **Never sum across groups.** `render` totals only rows that share `side`, `category`, `party`,
   `unit`, `dollar_year`, `discount_rate`, `period` and `basis`. Everything else is listed, not added.
   A parish's leisure and hospitality wages, a three-parish tourist commission's tax receipts and
   statewide oyster landings can match on every other field; `category` and `party` keep them apart.
   2019 dollars do not add to 2024 dollars; a permitted maximum does not add to a reported actual;
   a 3% figure does not add to a 7% one.
2. **Never net.** No row and no rendered line subtracts costs from benefits.
3. **Ranges stay ranges.** `render` prints `low–high`. It never prints a midpoint.
4. **Unquantified costs are shown.** A cost row with blank `low` and `high` is listed under "Costs
   with no number", because "not quantified" is the point EAS-007 makes, not a gap to hide.
5. **Claims sit next to actuals.** When the same item has an `applicant-claim` row and a
   `reported-actual` row (jobs from `bayou:itep-lookup`, for example), `render` prints them side by
   side.

## What goes in

| Row | Writer | Side, category, basis | Notes |
|---|---|---|---|
| PM2.5 and ozone health effects of proposed emissions: deaths and dollars | `bayou:health-damages` | cost, health, `published-value` | `party` is `national-public`, never `residents-near-site`: EPA's values sum effects over the whole continental US, even when the per-ton value is the Louisiana or SOUTH-region one. One USD row per pathway and discount rate, one deaths row per pathway; a pathway EPA has no value for is an unquantified row. Illness counts stay in the skill's DAMAGES.md. |
| Climate damages of CO2, CH4, N2O | `bayou:health-damages` | cost, environment, `published-value` | `party` `global-public`; 2020 dollars; one row per gas and near-term rate (0.025, 0.02, 0.015). EPA's November 2023 values, withdrawn as federal policy by EO 14154 §6 (Jan. 20, 2025): the `limit` says so. Never in the same group as the health rows (different dollar year and rates). |
| ITEP property-tax exemption | hand, from `bayou:itep-lookup` | cost, `tax-abatement`, `agency-estimate` | `party` `parish-government`, `school-board`, `sheriff`. LED's `estimatedBenefits` is LED's fee calculation, not an audited figure; say so in `limit`. 2025-rules projects list no jobs because the rules don't ask. |
| Quality Jobs and Enterprise Zone rebates | hand, from `bayou:itep-lookup` | cost, `tax-abatement`, `agency-estimate` | `party` `state-treasury`. |
| Promised jobs, payroll, investment | hand, from `bayou:itep-lookup` or the EAS | benefit, `jobs`/`payroll`, `applicant-claim` | Split permanent from construction jobs (`unit` `jobs` vs. `construction-jobs`; EAS-009). |
| Reported jobs at renewal | hand, from `bayou:itep-lookup` | benefit, `jobs`, `reported-actual` | "As reported by company". A migrated record's 0 is "not reported", so leave it blank. |
| Fisheries values at risk: oyster leases and acres, statewide landings by species, closures | hand, from `bayou:la-fisheries` | cost, fisheries, `reported-actual` | Statewide landings take `party` `state-public`, never `regional-public:<parish>`: NOAA publishes no parish figure. `item` says "value at risk", because neither a lease count nor a landings total is a loss. An unquantified loss (closure days, gear, lost season) is a blank-value row. |
| Tourism and recreation at risk: parish visitor spending, direct travel jobs, leisure and hospitality jobs and wages | `bayou:tourism-recreation-economy` (`ledger`) | cost, tourism-recreation, `agency-estimate` (Office of Tourism tables) or `reported-actual` (BLS QCEW) | `party` `regional-public:<parish>` without "Parish" (`regional-public:St. Charles`); `item` says "Value at risk". No tax row: the Office's state and local taxes come out of visitor spending and would be added to it on render, so quote them in the text. QCEW counts restaurants serving residents too; the `limit` says so. |
| Hotel-occupancy tax receipts | hand, from a tourist-commission audit (`bayou:la-legislative-auditor`) | cost, tourism-recreation, `reported-actual` | `party` names every parish the commission covers (`regional-public:River Parishes (St. Charles, St. James, St. John the Baptist)`), so it never totals with one parish's rows; it is the commission's receipts, not necessarily the whole tax. Cite the audit number and printed page. |
| Costs with no number: property value, emergency response, drainage, road wear | hand | cost, blank `low`/`high` | Name the cost and cite where the EAS should have addressed it. |
| The applicant's own claimed benefits | hand, from the EAS | benefit, `applicant-claim` | Cite the EAS page. |

## What stays out

- **Household-level cancer risk** from `bayou:household-exposure` and baseline rates from
  `bayou:community-health-baseline`. They are risks and rates, not costs, and adding them would
  invite a dollar conversion nobody has done. Cite them in the comment's text.
- **Any figure without a page cite.** The same rule as `proposed-emissions.csv`.

## How a comment uses it

The ask is narrow and hard to refuse. Write: "The EAS assigns no value to [cost]. Using EPA's own
most recent published values, those emissions correspond to [range] per year [limit]. The
department cannot complete the second IT inquiry on a record that prices the benefits and leaves
the costs at zero." That is a request to supply a missing analysis, not a damages claim. Do not
present any ledger total as what the project "will cost" anyone.
