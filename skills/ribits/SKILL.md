---
name: ribits
description: Compensatory-mitigation supply at a site from USACE RIBITS — which mitigation banks and in-lieu fee (ILF) programs have a service area covering one or more points (from EPA's NEPAssist copy, no banner), and what credits each has by habitat (from a RIBITS Find Credits page run in a browser and parsed into one row per bank and credit classification, with totals by habitat). Use when a permit says impacts will be offset by "purchasing credits", when no mitigation ratio is stated, to test whether in-kind credits (brackish or saline marsh, cypress-tupelo and so on) exist for the habitat a project destroys, or to answer the wetlands-404 mitigation questions (WET-003, WET-007, WET-008) in permit-analysis.
argument-hint: <lat,lon> [<lat,lon> ...] | ledger <page-text file>
allowed-tools: Bash, Read, Write, AskUserQuestion, Skill
metadata:
  freshness-cadence: "quarterly"
  freshness-watch: "EPA NEPAssist RIBITS MapServer layer ids (6 bank service areas; 2-4 bank points by status; 9-11 ILF service areas by status) and their field names; the ejscreen.epa.gov fallback host (did not respond 2026-12-04); RIBITS Find Credits (f?p=107:201) form options, the consent banner (page 997) and the result-page text the parser reads (the 'Type Name Service Area' table heading, the 'Contact Information' heading, timestamp and Latitude/Longitude lines); whether RIBITS Webservices (f?p=107:353) gains a public credit-ledger feed"
  freshness-sources: "LAC Title 43 Part I (§724 compensatory mitigation) | irregular | July 2026 | -"
  freshness-verified: "2026-12-03"
---

# RIBITS mitigation credits

A permit that says impacts are "negligible" because the applicant will buy mitigation credits makes a
checkable claim: do credits of the right kind exist where the rules let them be used? RIBITS, the
Corps' Regulatory In-lieu fee and Bank Information Tracking System, holds the answer. This skill
gets it in two steps. The first needs no browser and the second does.

```bash
R=${CLAUDE_PLUGIN_ROOT}/skills/ribits/ribits.py
python3 -I "$R" point 29.5455,-92.3104 29.593264,-92.447114     # who serves these points
python3 -I "$R" ledger --page-text _work/ribits/find-credits-2026-12-03.txt   # what they have
python3 -I "$R" ledger --page-text FILE --json
```

Exit codes: 0 ok; 2 a source failed, which is "not checked", never "none"; 3 the ledger text had rows
the parser couldn't read (they are printed, so read them by hand) or no results table at all.

## Step 1: who serves the site (`point`)

Pick the points where wetlands are actually filled or dredged: each wharf, the channel ends, the
disposal sites, and the road. Don't use a plant's gate. A linear project needs several points.
`point` queries EPA's NEPAssist copy of RIBITS (layers verified 2026-12-04). It returns:

- the approved banks whose service-area polygons contain each point, with each polygon's name (for
  example "Primary (Coastal Prairie - LDENR)");
- sold-out, withdrawn and pending banks, listed apart from the approved ones;
- any bank ID that has a service area here but no bank record in the copy, so its status is
  unknown;
- ILF programs, and the HUC-8 from USGS WBD;
- with several points, whether the sets differ between them.

**It gives no credit figures.** In this copy, a bank with nothing left to sell looks the same as one
with hundreds of credits. Never write "N banks are available" from `point` alone. EPA refreshes the
copy nightly from RIBITS's GeoJSON feed, so it can lag; `ledger` cross-checks it against the live page.

## Step 2: run Find Credits in a browser

RIBITS itself sits behind a "Government System Access" consent banner (page 997). The banner checks
for a real mouse click, so curl and scripts land on it every time. The Webservices page
(`f?p=107:353`) lists GeoJSON and Esri feeds for banks, ILF programs, umbrella instruments and WQT
projects. Their URLs sit behind the banner and haven't been tested, and EPA's nightly copy of them
carries no credit fields. No ledger feed is known to work without the banner.

1. **Ask the user before clicking "Accept and Go to RIBITS".** Accepting a site's terms is the
   user's decision, and one approval covers one lookup. The user can also click it themselves.
2. Open `https://ribits.ops.usace.army.mil/ords/f?p=107:201` (Find Credits). Set Impact to Single
   Point and enter the latitude and longitude. Set **Include Results with Zero Available Credits** to
   Yes: zero rows show which habitats a bank was approved for. Choose **Summary Table**. Select all
   three Service Area Ranks. Set **Include Single Client Banks** to Yes for at least one point before
   saying none exist. Leave the ILF wetland, stream and species filters on "Any".
3. When the results finish loading, read the page with `get_page_text` and save the text to the
   project's `_work/ribits/find-credits-<date>-<point>.txt`. Page scripts that return page content
   get blocked, but `get_page_text` works. Don't download the XLSX or CSV without asking: they're
   downloads, and the CSV carries sponsor contacts.
4. The saved text includes the sponsor contact table (names, emails, phones). Keep that file in the
   private project folder. `ledger` ends the table at the footnote, the "Contact Information" heading or
   the contact table's header, whichever comes first. It removes emails and phone numbers from any
   row it prints raw. Still, no write-up should quote that file.

## Step 3: parse it (`ledger`)

`ledger` reads the latitude and longitude from the page and asks the EPA copy for the bank and ILF
names covering that point. The rows are space-joined with no delimiters, so these names are what
splits them reliably. If the copy is down, `--no-mirror` parses bank rows by pattern; ILF rows then
come out unparsed. It prints:

- the snapshot timestamp, the search criteria, and a warning if single-client banks or zero-credit
  ledgers were left out;
- **one row per bank, credit type and classification.** RIBITS repeats a bank's whole ledger under
  every service-area polygon that contains the point, so Bull Island printed 24 rows for 6 ledger
  lines. Different figures for the same ledger line are flagged and never merged;
- a **coverage flag** on each bank row, comparing the covering polygons' names with the
  classification:
  - `generic`: a plain "Primary Service Area" covers the point;
  - `matched`: a polygon names the same habitat with the same LDENR/DCE marking;
  - `habitat-only`: the polygon names the same habitat with the other marking;
  - `no-match`: no covering polygon names that habitat.

  RIBITS still lists those credits. Whether a bank can sell a habitat outside a polygon named for it
  depends on its instrument, which isn't verified here. Report the flag; never filter on it;
- totals of bank wetland credits by habitat, with "- DCE"/LDENR-labelled classifications kept
  separate and each total split by coverage flag;
- ILF program advance credits, and a cross-check of the page's banks against the EPA copy.

The parser was run against the live page for the starbase-la footprint on 2026-12-03. It reproduced
the hand count: 78 rows deduped to 42, 14 banks, 2 ILF programs.

## Reading the numbers

- **Credits are not acres.** They are functional units under the assessment method in the last
  column (in Louisiana, LRAM, or "Interim and Long-Term (pending)" for older banks). Never divide
  credits into impact acres or compute a shortfall in acres. The question is whether a ratio and a
  functional assessment exist at all (WET-003).
- **Compare kinds, not totals.** Match the habitat the delineation says is lost against the
  classifications with credits. Hundreds of coastal prairie or bottomland hardwood credits don't
  offset brackish or saline marsh. A habitat with no ledger row and one with a zero row both mean
  no in-kind supply on that date. The zero row also shows a bank was approved for that habitat.
- **"- DCE" / LDENR labels.** These rows can still show jurisdiction "Federal". The label says only
  that the classification carries the state agency's name. Don't call them "state credits" without
  reading the bank's instrument.
- **Date every figure.** Totals exclude reservations and pending transactions, and banks sell
  continuously. Present the result as "as of <timestamp>, RIBITS listed…". It is never proof that
  no credits can be had: a new bank, a release of credits or an ILF project can change it.
- **ILF advance credits** have a credit type (Wetland) but no habitat. A program can sell them
  before its projects exist. Say what the page shows and no more.

## Louisiana: which route the applicant chose

A coastal use permit's compensatory mitigation can take any of four routes under LAC 43:I.724.E.1
(July 2026 edition):

- (a) an individual mitigation measure (§724.H);
- (b) credits from an approved mitigation bank (§724.F);
- (c) a payment into the Louisiana Wetlands Conservation and Restoration Fund's Coastal
  Mitigation Account (§724.I);
- (d) another option the secretary approves.

The account payment is priced per acre by formula (§724.I.3–5), so listed bank credits don't limit
it. It is chosen "when it is determined that more suitable options are not available" (§724.I.2).
Under §724.J.2, the selected mitigation must be, "in order of priority, … sufficient, properly
located, and accomplished by the most desirable available/practicable option".

So a RIBITS finding that in-kind bank credits are scarce doesn't end the inquiry. It sharpens it:
which route does the record name, and why is it the most desirable practicable one (WET-008)?
Whether RIBITS's "Louisiana DNR In-Lieu Fee Program" is the federal face of the Coastal Mitigation
Account isn't established here; ask OCM rather than assume it.

## Where results go

In a project folder, save the page text and the `ledger` output under `_work/ribits/`, cite them in
`SOURCES.csv`, and state the finding in `FACTS.md` as a dated snapshot. In permit-analysis, the
results answer WET-007, and they feed WET-003 and WET-008. Pair them with the delineation's habitat
breakdown (WET-002) and the NWI and EFH check in `bayou:la-species-cultural-review` Step 2d.
