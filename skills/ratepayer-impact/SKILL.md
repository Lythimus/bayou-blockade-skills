---
name: ratepayer-impact
description: "Use when a utility seeks to certify generation or transmission for a large customer, signs a large-load contract, or residents ask what a data center or plant does to their light bill: who pays, in dollars per household."
argument-hint: "eia861 <Sales_Ult_Cust file> --state LA | terms <filing.txt...> | revreq --capital $ --life N --rate R | stranded ... | bill ..."
allowed-tools: Bash, Read, Write, Glob, Grep, AskUserQuestion, Skill, WebSearch, WebFetch
metadata:
  freshness-cadence: "semiannual"
  freshness-watch: "EIA-861 zip path (zip/f861YYYY.zip) and Sales_Ult_Cust_YYYY.xlsx layout (class row over unit row, Part A-D rows); LPSC large-load directive adopted 2025-12-17 (\"Lightning\": 15-year minimum term, customer pays at least half the capacity cost; read only in an advocacy summary, minutes unreached); Docket U-37425 (Entergy Louisiana, Laidley LLC ESA) as the worked example; any LPSC rulemaking on large-load tariffs"
  freshness-sources: "EIA-861 annual electric power industry report | annual | 2025 data | 2027-10"
---

# bayou:ratepayer-impact: who pays for the power

A data center's power plant, substation and transmission line are built by the utility and paid
for through rates. The questions that decide a household's bill are in the contract and the
certification docket: how long the large customer has to pay, what it pays if it leaves, and who
carries the plant after that. This skill finds those terms, turns them into dollars per household,
and keeps every assumption in view so the utility can't wave the number away.

**It labels everything.** Each number is one of:

- **Measured:** counted in a public dataset (EIA-861).
- **Reported:** stated in a filing, testimony or order, with docket, date and page. Testimony by
  the utility, by staff and by intervenors are all *reported*, and say whose it is.
- **Inferred:** arithmetic this skill did on measured and reported inputs. The inputs are printed
  with the result. Never call an inferred number "the cost".
- **Unknown:** redacted, confidential, or never filed. It goes on `OPEN.md` with the request that
  would answer it.

**It never says** "your bill will go up $X." It says "if the plant stays in rates after the
15-year contract, residential customers would carry about $X a month for 15 years, on these
assumptions." The difference is the whole case.

Bundled:
- `ratepayer.py`: `eia861`, `terms`, `revreq`, `bill`, `stranded` (stdlib; `.xlsx` needs openpyxl)
- `templates/brief.md`: the output, sorted into measured, reported, inferred and unknown
- `templates/lpsc-data-request.md`: draft questions for discovery or a records request
- `tests/test_ratepayer.py`: offline tests with synthetic fixtures (`python3 -B -m unittest discover -s tests`)

**Access, checked 2026-12-14.** The worked example below was read from public copies of filings and
news (Kunkel testimony, Docket U-37425, as posted by IEEFA; Louisiana Illuminator, 2025-08-20; UCS,
2025-08-18 and 2026-02-11). Later on 2026-12-14 the LPSC portal was reachable and `terms` was run on
the live testimony (below). www.eia.gov became reachable the same day, and `eia861` was run on the
live 2025 file (Step 3).

## Step 1: Find the docket and the customer

Get from the user, the project's ledger or `bayou:campaign-watch`:
- the utility (Entergy Louisiana, Cleco, SWEPCO, a cooperative), and the LPSC docket numbers: the
  certification of new generation or transmission, and any electric service agreement (ESA) or
  contract docket for the large customer;
- the customer's name *as the utility filed it*. Large customers often appear under a project LLC
  (Meta's Richland Parish data center is "Laidley LLC" in Docket U-37425). Who stands behind that
  name is `bayou:shell-llc-unmask`'s job; here, record the name as filed.

`bayou:lpsc-dockets` lists the docket's filings and downloads the public versions. Get the
application, the utility's direct testimony, staff's testimony, intervenors' testimony, any
stipulation, and the order.

## Step 2: Read the contract terms (reported)

Extract text (`pdftotext -layout`, or `bayou:document-ocr` for scans), then:

```bash
R=${CLAUDE_PLUGIN_ROOT}/skills/ratepayer-impact/ratepayer.py
python3 -I $R terms docket/*.txt --show 2
```

It lists where each term appears: contract term and extensions, minimum bill, exit or termination
payment, collateral or credit support, contribution in aid of construction (CIAC: the customer
pays up front), stranded cost, allocation to other customers, billing demand or take-or-pay, ramp,
riders and fuel, firm or interruptible service, and redactions. A hit is a place to read. Write
each term into the brief as a quoted sentence with its docket, filing and page.

What to look for, and why it matters:

| Term | The household question it answers |
|---|---|
| Initial term and extensions | How long is the customer bound to pay? A plant is depreciated over 30 years or more. |
| Minimum bill | Does the customer pay for the plant even if it uses less power? For how long? |
| Exit or termination payment | If the customer leaves early, does it pay off what's left, or do we? |
| Collateral, parent guaranty | If the project LLC goes broke, who is on the hook? An LLC's promise is worth its assets. |
| CIAC | What the customer pays up front, and what goes into rate base for everyone |
| Transmission cost allocation | Lines and substations often go to all customers, even when the customer pays for the plant |
| Fuel and riders | Fuel is passed through; who pays for fuel price spikes on the new plant? |
| Firm or interruptible | Is the customer cut first in an emergency, or are we? (`bayou:grid-reliability`) |
| Redactions | What the public can't see is itself a finding: record what, and on whose motion |

**Worked example (reported, read 2026-12-14).** Docket U-37425, Entergy Louisiana, for Laidley LLC:
- three combined-cycle units, 2,262 MW, "originally projected to cost $3.2 billion";
- the ESA is "a 15-year agreement with up to three 5-year extensions", and its minimum monthly
  charges were designed to recover the new plants' revenue requirement over that term;
- the Rider 1 minimum-bill terms and the customer's load are redacted;
- the plants have a 30-year depreciable life;
- the Mt. Olive to Sarepta 500 kV line and Sterlington upgrades cost "nearly $550 million";
- Entergy's own witness put "approximately 48% of the total 30-year revenue requirement" on other
  customers if the customer leaves at the end of the term.

All of these are from Catherine Kunkel's public direct testimony for the Alliance for Affordable
Energy and the Union of Concerned Scientists, filed 2025-04-11, pp. 5-7, 14 and 24. The LPSC
approved the plan 4-1 on 2025-08-20 (Louisiana Illuminator, 2025-08-20). Quote the order itself
before a comment relies on the outcome.

**Live run (2026-12-14).** The same testimony, downloaded from the LPSC portal with
`bayou:lpsc-dockets` (`lpsc_docket.py` takes the portal's internal docketId, 32146 for U-37425, not
the docket number) and run through `pdftotext -layout` and `terms`. Hits: contract term 15 (pp. 3, 7,
9), minimum bill 2 (pp. 7, 9), exit or termination 10 (pp. 13, 14, as "terminates the ESA"), CIAC 11,
stranded cost 15, riders 8, redaction markers 72. Not found: collateral, cost allocation, billing
demand, ramp, firm or interruptible. That "not found" is weak here: 239 lines of this PDF came out in
a broken font encoding (names such as "ELL's" print as "(//¶V"), so `terms` warns when it sees that.
OCR those pages with `bayou:document-ocr` and run `terms` again before saying a term is absent.

**Policy context (lead).** UCS reports that on 2025-12-17 the LPSC adopted a "Lightning" directive:
a fast track for large-load generation, a 15-year minimum supply agreement, and the customer
covering at least half the capacity cost (UCS, 2026-02-11). Read the LPSC minutes or the directive
before citing any of it. If it holds, ratepayers can be assigned up to half the capital cost from
the start, before any exit.

## Step 3: The households (measured)

EIA-861's sales file gives each utility's residential customers, sales and revenue. It's in the same
zip as the reliability file that `bayou:grid-reliability` uses:

```bash
curl -sLO https://www.eia.gov/electricity/data/eia861/zip/f8612025.zip && unzip -o f8612025.zip 'Sales_Ult_Cust_2025.xlsx'
python3 -I $R eia861 Sales_Ult_Cust_2025.xlsx --state LA
python3 -I $R eia861 Sales_Ult_Cust_2025.xlsx --utility "Entergy Louisiana"
```

- A utility can have several rows (Part A bundled service, others for energy-only or delivery-only).
  Use Part A for a vertically integrated Louisiana utility, and say so.
- The average bill includes fuel and riders, and leaves out taxes and fees.
- The residential share of MWh is a **proxy** for how costs are allocated. The real allocation
  comes from the utility's cost-of-service study, usually on demand at system peak, which tends to
  put more on residential customers than their share of energy. Use the study's number when the
  filing has it, and say which you used.
- EIA adds an imputed row per state (utility number 99999, "Adjustment YYYY") for utilities that didn't
  report. `eia861` labels it as not a utility. With `--state`, it adds a total row: check it against
  EIA's own state figure in `Average_Bill_YYYY.xlsx`, in the same zip.

**Live run (2025 file, posted 2026-10-07, read 2026-12-14).** Entergy Louisiana, Part A: 961,871
residential customers, 1,233 kWh a month, an average bill of $146.76, 11.90¢/kWh, and residential
customers buying 22.9% of its MWh. Louisiana as a whole: 2,156,711 customers and $153.32 a month,
which matches EIA's own Average_Bill_2025.xlsx exactly.

## Step 4: The arithmetic (inferred)

Use the filing's own numbers wherever they exist. Where the return or life is redacted, take the
utility's last approved rate of return from its most recent rate order (reported) and say so.

```bash
# Lifetime revenue requirement of the plants, and the share in years 16-30
python3 -I $R revreq --capital 3.2B --life 30 --rate 9% --years 16-30
# What's left if the customer leaves after its 15-year term
python3 -I $R stranded --capital 3.2B --life 30 --rate 9% --contract-years 15 --res-share 40% --customers 1000000
# Any annual amount (a transmission line's revenue requirement, a rider) per household, over a range
python3 -I $R bill --annual 60M --res-share-range 30%,45% --customers 1000000 --kwh 1200 --years 15
```

(These lines show the syntax. The 9% return, 40% share and customer count above are placeholders,
not Entergy Louisiana's figures. Fill them from the order, the cost study and Step 3.)

- `revreq` builds the year-by-year revenue requirement: return on the undepreciated balance plus
  straight-line depreciation plus fixed O&M. It prints year 1, the levelized annual amount and the
  total for any span. Real utility ratemaking adds taxes, deferred taxes and fuel. Say this is a
  simplified model and compare it to any revenue requirement the utility filed.
- `stranded` prints the undepreciated balance when the contract ends, the remaining years' revenue
  requirement and its share of the lifetime total, less any exit fee, and per household if given a
  share and a customer count. With $3.2 billion, a 30-year life and a 9% return, half the capital
  is undepreciated at year 15 and about 36% of the lifetime revenue requirement falls in years
  16-30. That is in the range of the utility witness's 48%, which includes costs this model leaves
  out. Put the utility's own figure first and this one beside it.
- `bill` turns any annual amount into dollars per residential customer per month and per year,
  over a range of residential shares.

**Never add a fuel or market-price forecast of your own.** If the filing forecasts fuel, quote it
as reported.

## Step 5: Ask for what's hidden (unknown)

For each redacted or missing term, add a line to `OPEN.md` with `bayou:project add`, and draft from
`templates/lpsc-data-request.md`:
- **In an open docket,** an intervenor can ask the utility through discovery, and can ask the
  Commission to release redacted terms. That's counsel's work
  (`${CLAUDE_PLUGIN_ROOT}/references/legal-help.md`).
- **Outside a docket,** the LPSC is a public body. A Public Records Act request
  (`bayou:la-public-records-request`, never sent by this skill) reaches what was filed publicly
  and the Commission's own records. Confidential filings under LPSC rules are usually withheld.
  Ask anyway, so the denial and its legal basis are on record.

## Step 6: Put it together

Copy `templates/brief.md` to `<project root>/grid/RATEPAYER.md`, following
`${CLAUDE_PLUGIN_ROOT}/references/project-layout.md`. Add each reported and measured number to the
claim ledger with its source. Add each inferred number with its inputs.

For outreach, `bayou:message-frame` turns one line of the brief into a frame. A line that survives
scrutiny reads like: "Entergy's own witness said about half of what these plants cost over 30
years could fall on the rest of us if Meta's company leaves after its 15-year contract." Every
number in it must be in the ledger, and the frame's ask comes from the campaign, not from here.
The name "Meta" there needs `bayou:shell-llc-unmask` to have confirmed the link at the `confirmed`
level.

For a comment or testimony to the LPSC, `bayou:public-comment` keeps its own register: the record,
not a villain.

## Boundaries

- Outages and who is served first: `bayou:grid-reliability`.
- Tax breaks on the plant or data center: `bayou:itep-lookup`, `bayou:fiscal-tradeoff`.
- Wholesale transmission planning and MISO cost allocation: `bayou:ferc-elibrary`.
- Whether the utility should build at all (resource planning) is a legal and technical case for
  counsel and experts. This skill gives residents the dollars, not the expert testimony.
