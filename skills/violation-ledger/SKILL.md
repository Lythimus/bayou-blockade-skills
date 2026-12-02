---
name: violation-ledger
description: Build a per-violation ledger for a Louisiana facility that counsel can turn into a Clean Air Act § 304, Clean Water Act § 505 or La. R.S. 30:2026 citizen-suit notice, or that a commenter can use against a proposed LDEQ penalty settlement or DOJ consent decree. Pulls the facility's own discharge-monitoring violations from ECHO (numeric exceedances, failures to sample, late or missing reports, collapsed so one missed sample is one row), ICIS-Air violation leads, and the LDEQ EDMS deviation, emission-event and incident documents to turn into rows; records for each row the standard, the dates, the source document and the Fifth Circuit traceability facts (zero vs numeric vs reportable-quantity standard, flaring, smoke, haze, odor); screens each row against prior enforcement (ECHO's per-violation enforcement link, LDEQ's monthly enforcement-action lists, LDEQ settlements, federal cases) and flags a possible bar for counsel under each statute's different rule; lists open LDEQ settlements with their 45-day comment deadline (R.S. 30:2050.7); summarizes the five-year window (28 U.S.C. 2462) and the statutory per-day ceiling; and drafts (never sends) a 60-day or 30-day notice. Use when a facility's own reports show repeated violations and the question is whether a citizen enforcement route exists, or when LDEQ or DOJ proposes a settlement for a facility the campaign is fighting.
argument-hint: <dmr|air|candidates|add|enforcement|settlements|summarize|notice> [--ledger <csv>] [--npdes <id>] [--ai <id>] [--air-id <id>] [--filing-date YYYY-MM-DD] [--statute caa|cwa|state]
allowed-tools: Bash, Read, Write, Glob, Grep, AskUserQuestion, Skill
metadata:
  freshness-cadence: "semiannual"
  freshness-watch: "EDMS and ECHO inputs; citizen-suit notice and settlement-comment periods in statute and rule"
  freshness-sources: "La. R.S. (acts of each regular session) | session | 2026 RS | 2027-08-01"
---

# bayou:violation-ledger: per-violation ledger for citizen enforcement

A citizen-suit notice has to name each violation specifically enough for the facility to identify it
(40 C.F.R. 54.3(b), 135.3(a)). In the Fifth Circuit, the plaintiffs also have to show standing violation by
violation (*Env't Tex. v. ExxonMobil*, 968 F.3d 357, 367, 370–71 (5th Cir. 2020)). This skill builds the
table that both requirements need, one row per violation, from the facility's own reports.

**It researches and drafts. It never sends a notice, never files anything, and never tells the user a
violation is or is not barred.** Bars are flagged "possible bar — for counsel". A notice is a legal act
with a fee risk under state law (below). The draft goes to counsel, not to the facility.

Read first: `${CLAUDE_PLUGIN_ROOT}/skills/public-comment/references/federal-hooks.md`, section "Citizen
enforcement", and `louisiana-hooks.md`, R.S. 30:2026 and 30:2050.7. The posture that uses this ledger is
`${CLAUDE_PLUGIN_ROOT}/skills/public-comment/postures/enforcement.md`.

Bundled:
- `ledger.py`: the commands below (stdlib only)
- `templates/notice-60day.md`: notice skeleton filled by `notice`
- `tests/test_ledger.py`: offline tests with fixtures cut from real ECHO, LDEQ and ICIS files
  (`python3 -m unittest discover -s tests`)

## The ledger (one CSV, one row per violation)

Columns, in order. **Required** columns are the ones 54.3(b) and 135.3(a) name; `add` refuses a row
without them.

| Column | Required | What goes in it |
|---|---|---|
| `row_id` | yes | `V0001`… assigned by the script |
| `statute` | yes | `caa`, `cwa` or `state`. A row can be re-filed under another statute by copying it |
| `standard_cited` | yes | The permit number and condition, NPDES limit, or rule. For DMR rows: permit, outfall, parameter, statistical base and limit (`LA0003522 Outfall 002 BOD5 DAILY MX <= 2496 lb/d`) |
| `standard_type` | yes | `zero` (no release allowed, e.g. a prohibited bypass), `numeric` (a number in the permit), `reportable-quantity`, `monitoring` (failed to sample), `reporting` (late or missing report). *Exxon II* treats these differently for traceability |
| `parameter` | | Pollutant or parameter |
| `point` | | Emission point, EIQ number or outfall |
| `statistical_base` | | `DAILY MX`, `MO AVG`, `1-hr`, … |
| `limit`, `value`, `units` | | As reported. Blank for monitoring and reporting rows |
| `date_start`, `date_end` | yes | ISO dates. For DMR rows, the monitoring period (first to last day of the month or other period). For an event, its start and end |
| `activity` | yes | What happened, in one sentence, from the source |
| `responsible_entity` | yes | The permittee or operator as named in the permit |
| `location` | yes | AI number, facility name and address |
| `source_doc` | yes | Where a reader can check the row: EDMS document id and URL, or ECHO violation id(s) as `ECHO:<id>;<id>`. **ECHO is a federal copy, not the record.** For a notice, pair each DMR row with the EDMS DMR document (function Enforcement, titled like `LA0003522 - 002 - A`) |
| `days_min` | | Days of violation on the narrowest reading: 1 per row |
| `days_ceiling` | | Days on the widest reading: for an average limit, the days in the averaging period. Labelled in every output "per-day reading adopted outside the Fifth Circuit (*Tyson*, 11th Cir.); not established here". 1 for maxima, minima, instantaneous and totals |
| `perceptible` | | `flaring`, `smoke`, `haze`, `odor`, `irritation` or `none`, from the source document or a declarant. *Exxon II*'s rubric turns on this for numeric violations without one |
| `declarant_roles` | | Roles only (`resident 0.4 mi NE`, `angler`), **never names**. The names stay with counsel |
| `possible_bar` | | Filled by `enforcement` |
| `link_status` | | Filled by `enforcement`: `linked`, `unlinked`, or `link unknown (cache <date>)` |
| `notes` | | Anything else, including ECHO's violation code and severity |

Keep the ledger in the campaign's private folder. It holds no names, but the `declarant_roles` column
plus a location can identify a neighbor. Treat it like `bayou:incident-log`'s private scope.

## Commands

```bash
L=${CLAUDE_PLUGIN_ROOT}/skills/violation-ledger/ledger.py
python3 $L dmr --npdes LA0003522 --start 2021-11-01 --end 2026-10-31 --ledger ledger.csv \
    --entity "Equilon Enterprises LLC" --location "AI 1406, Norco Refinery, Norco, St. Charles Parish"
python3 $L air --air-id LA0000002208900002            # ICIS-Air leads, from the cached bulk file
python3 $L candidates --ai 1406 --start 2021-11-01 --end 2026-10-31
python3 $L add --ledger ledger.csv --statute caa --standard-cited "..." --standard-type numeric ...
python3 $L enforcement --ledger ledger.csv --ai 1406 --npdes LA0003522 [--air-id ...] [--months 24]
python3 $L settlements [--ai 194203] [--open] [--year 2026]
python3 $L summarize --ledger ledger.csv --filing-date 2027-02-01
python3 $L notice --ledger ledger.csv --statute cwa --out notice-draft.md
```

Every command takes `--json`. Exit 2 means a source failed. Say which, and never report "no violations"
or "no enforcement" from a failed source.

### `dmr`: discharge-monitoring violations (CWA)
Downloads ECHO's effluent chart CSV for the permit and window (live, not the bulk cache). Each ECHO
violation becomes a row, with three rules:
- **E90 (numeric exceedance): one row per limit.** A daily-maximum and a monthly-average exceedance in
  the same month are two violations of two standards.
- **Failure to sample (NODI E) and missing reports (D90/D80 with no value): one row per outfall, monitoring
  location, parameter and period.** ECHO records one violation per limit, so one missed sample shows up as
  two rows (RNC codes K and N) when the parameter has a daily maximum and a monthly average. The row keeps
  every ECHO id.
- **Late report (D90 with a value and `days_late` > 0): its own `reporting` row,** even when the same
  value is also an E90. They are different violations.

Rows already in the ledger (same ECHO id) are skipped, so re-running a later window adds only new rows.

### `air`: ICIS-Air violation leads (CAA)
Reads `ICIS-AIR_VIOLATION_HISTORY` from `~/.cache/bayou/echo/ICIS-AIR_downloads.zip`. These are
**leads, not rows**: High Priority and Federally Reportable Violation determinations, with a pollutant
and a program but no permit condition and only a "day zero" date. Each lead says which deviation report
to look for. The command prints the cache's date. If the cache is older than the window, ask the user
before refreshing: the zip is about 70 MB (`bayou:epa-echo-search`, bulk downloads).

### `candidates`: EDMS documents to turn into rows (CAA and state)
Lists the AI's EDMS documents of subtype `ADVF` (alleged deviation, first notice), `Emission Event`,
`Semi-Annual` (Title V deviation reports) and the incident and SPOC functions, with any T-number. The
user or Claude reads each report and records each deviation with `add`, citing the document. For a
release that neighbors saw, `bayou:incident-log` holds the neighbor's own record.

### `add`: record one row
Validates the required columns, the statute and standard type, and ISO dates (end not before start).

### `enforcement`: screen each row for prior enforcement
Gathers, for the AI and permit IDs:
1. **ECHO's per-violation link** (`NPDES_VIOLATION_ENFORCEMENTS`): the enforcement action EPA's system
   ties to each DMR violation id, typed with `NPDES_FORMAL_ENFORCEMENT_ACTIONS` or the informal table.
2. **LDEQ's monthly enforcement-action lists** (XLSX, one per month, `--months` back; default 24): every
   compliance order, CONOPP, NOV, penalty assessment and expedited penalty for the AI.
3. **LDEQ's settlements pages** for the AI.
4. **Federal cases** in `case_downloads.zip` naming the facility. Hand any civil action number to
   `bayou:pacer-case-search`.

ECHO writes LDEQ's numbers without hyphens and with a `LA-` prefix (`LA-WECN2300770` is
`WE-CN-23-00770`). The script matches on a normalized form.

Each row gets a `possible_bar` per statute, because the three bars differ:

| Statute | What can bar a citizen suit | Source |
|---|---|---|
| CAA § 304 | Only a **court** action by EPA or the state, diligently prosecuted. Administrative orders don't | 7604(b)(1)(B) |
| CWA § 505 | A court action, **or** a state administrative penalty action under a comparable law (Louisiana's is: *Lockett*), or a final order with the penalty paid. Penalties only; injunctive relief is not barred by (g)(6). Exception: a citizen who gave notice before the state acted and files before day 120 | 1365(b)(1)(B), 1319(g)(6) |
| R.S. 30:2026 | **Any order** under the Environmental Quality Act covering the same violation, including a compliance order or CONOPP; or an LDEQ court action | 30:2026(B)(2), (B)(4) |

The output is always "possible bar — for counsel", with the action's type copied verbatim from the
source. ECHO calls a CONOPP a "State CWA Non Penalty AO". Whether a CONOPP has "commenced" a penalty
action for 309(g)(6) is unsettled (Verify register V56); the tool shows the words and doesn't decide.

**No link is not "unaddressed".** LDEQ can act without entering the link in ICIS. A row newer than the
bulk cache, or whose id isn't in it, gets `link unknown (cache <date>)` and falls back to a date and
program screen, labelled weaker. Informal actions (warning letters, phone calls, "Under Review") bar
nothing and are listed as history only.

### `settlements`: open LDEQ settlements and their comment deadline
Reads LDEQ's settlement-agreements pages. For each settlement, the comment deadline is the **Date To
AG + 45 days** (R.S. 30:2050.7(B), as `louisiana-hooks.md` reads it). `--open` keeps rows with no
Finalized date. The output gives the settlement number, the enforcement numbers it resolves, cash, BEPs
and the link. Then use `bayou:decision-clock compute --rule ldeq-settlement-comment` to put the date on
the calendar, and `bayou:public-comment` (enforcement posture, mode b) to write the comment.

### `summarize`: the window and the ceiling
`--filing-date` is the planned filing date, which is at least the notice date plus 60 days (30 for
state). It reports:
- rows inside the **five-year window** counted back from that date (28 U.S.C. 2462). Rows outside it are
  listed separately, never dropped;
- **CAA:** rows grouped by `standard_cited`, flagging any standard with fewer than two violations in the
  window (the Fifth Circuit's reading of "repeated");
- **CWA:** for each parameter and outfall, the most recent violation and how many periods in the last 12
  months had one. *Gwaltney* asks whether violations are ongoing. The tool reports recency and
  recurrence and states no threshold as law;
- the **statutory ceiling**: `days_min` and `days_ceiling` times $124,426 (CAA) or $68,445 (CWA) per day
  (40 C.F.R. 19.4, penalties assessed on or after 2025-01-08), or $10,000 (R.S. 30:2026(A)(2)). It is
  labelled a ceiling, never an expected penalty.

### `notice`: draft a notice for counsel
Fills `templates/notice-60day.md` with every in-window row for the chosen statute, the recipients that
statute's rule names (54.2, 135.2(a)(1), or R.S. 30:2026(B)(1)), the waiting period, and "continuing"
language. The draft says DRAFT on every page, leaves notifier and counsel blank, and is never sent.
State notices carry the fee warning at the top.

## What the user must hear before any notice

1. **R.S. 30:2026 fees run both ways.** A citizen who loses a state suit can be ordered to pay the
   facility's fees. The federal routes, with counsel, are safer.
2. **The CWA 120-day race.** Once a CWA notice goes out, LDEQ can open a penalty action that bars the
   citizen's penalty claim unless the suit is filed before day 120 (*Lockett*). Counsel must be ready to
   file between day 61 and day 119 **before** the notice is sent.
3. **The notice period is a waiting period.** Day 60 (or 30) is the earliest filing day. Filing a day early
   means dismissal (*Hallstrom*). `bayou:decision-clock` labels these "NOT BEFORE" and never moves them
   earlier for a holiday.
4. **Each member's standing is per violation** (Fifth Circuit). The `perceptible` and `declarant_roles`
   columns are where that evidence goes.
5. **If an LDEQ order already covers most rows,** say so plainly: the state route is closed for those rows,
   and a federal CWA penalty claim may be too. A CAA claim and CWA injunctive relief are not barred by an
   administrative order.

## Verification

- **Consistency check (not a test of the law):** Norco (LA0003522) E90 counts by year 2022/2023/2024 =
  7/8/8. That matches ECHO's 23 in `bayou:cwa-watershed-context`.
- **Settlements backtest:** `settlements --ai 194203` must list SA-AE-25-0093 (Venture Global Calcasieu
  Pass / TransCameron, Date To AG 2026-02-06, comment-by 2026-03-23).
- Open questions are in ROADMAP.md's Verify register: V55 (does *Exxon II* survive), V56 (is a CONOPP
  "commenced" for 309(g)(6)), V57 (limitations under R.S. 30:2026; tolling of 2462), V58 (Fifth Circuit
  day counting for averages).
