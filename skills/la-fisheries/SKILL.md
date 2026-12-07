---
name: la-fisheries
description: Fisheries evidence around a Louisiana site — oyster leases (count, acres, distinct lessees), public seed grounds, cultch plants and off-bottom oyster permits nearby; the LDH shellfish harvest area and year-round Prohibited waters; LDEQ/LDH fish-consumption and swimming advisories; NOAA vessel-transit counts for tanker conflicts; and statewide landings value by species (NOAA FOSS). Use to show that a project's effect on fishing is significant, to test a permit's "no fishing here" or "not significant" claim, to answer the fisheries question group in permit-analysis, or to add fisheries rows to the IT cost-benefit ledger. Essential Fish Habitat at a point is la-species-cultural-review Step 2d.
argument-hint: <lat> <lon> [radius miles] | landings <years>
allowed-tools: Bash, Read, AskUserQuestion, Skill
metadata:
  freshness-cadence: "quarterly"
  freshness-watch: "LDWF Oyster_Lease_Web_Map layer numbers and whether its leases are current; LDH OysterLease_MMDDYY service names; LDH season-map experience titles and layer names (redrawn four times a year); LDEQ advisory web map item and its visible layers; which NOAA AIS years return a raw count; FOSS availability"
  freshness-sources: "LDH shellfish season map | 3m | Nov 2026-Feb 2027 | 2027-03; LDH oyster-lease copy | irregular | 2026-03-23 | -; NOAA AIS vessel transit counts | annual | 2025 | 2027; NOAA FOSS Louisiana landings | annual | 2025 | 2027; LAC Title 43 Part I (coastal use guidelines) | irregular | July 2026 | -"
  freshness-verified: "2026-12-02"
---

# Louisiana fisheries context

This skill turns "people fish here" into numbers a record can hold: leases, acres, lessees, distances,
harvest-area status, advisories, vessel counts. Its purpose is **significance**. In *Healthy Gulf* (CP2;
`skills/public-comment/references/louisiana-hooks.md`) the fishing argument lost because LAC 43:I.701.G
reaches only "significant" impacts and FERC's "moderate, but not significant" finding went unanswered
by numbers. Put the numbers in before the decision.

```bash
F=${CLAUDE_PLUGIN_ROOT}/skills/la-fisheries/fisheries.py
python3 -I "$F" --lat 29.775 --lon -93.345 --radius-mi 5
python3 -I "$F" --lat 29.38 --lon -89.97 --radius-mi 3 --json
python3 -I "$F" --lat 29.775 --lon -93.345 --only ais --ais-compare 29.264,-89.948,"Barataria Pass"
python3 -I "$F" --landings 2021-2025
```

Checks: `oysters`, `shellfish`, `advisories`, `ais` (`--only` picks some), plus `--landings`, which needs
no point. Each reports `found`, `none_found`, `out_of_coverage` or `source_failed`. Exit 2 means a source
failed and 4 means out of coverage. Report a failure as "not checked", never as "none". No key is needed.

**Choose the point with care.** A plant's gate is on land. Run the script at the dock, the outfall, the
dredge area and the disposal site, and where a plume or wake would reach. When the output says the point
isn't in a harvest area, the shellfish lines describe other water.

**Privacy.** The state's lease and permit layers hold lessees' names and home addresses. The script never
requests them, and no write-up should: give the count of distinct lessees. If someone wants to contact a
lessee, that is their own step.

## What each check gives, and its limit

| Check | Gives | Limit to state beside it |
|---|---|---|
| Leases | Count, whole-lease acres, distinct lessees, nearest, in LDWF's layer **and** LDH's newer copy | Acres are whole leases that touch the radius. LDWF's layer still showed leases that expired 2026-01-01 when checked 2026-12-02; LDH's copy is dated in its name. Report both and say which you rely on. Neither is the official lease record |
| Seed grounds | Every public seed ground or reservation within the radius, else the nearest | Boundaries, not oyster abundance. Calcasieu and Sabine lakes are public oyster areas, and no private lease lies within 5 miles of either pass (run 2026-12-02), so "no leases" there doesn't mean "no oystering" |
| Cultch plants | State reef-building polygons and waypoints, with year | Many rows have no name, year or acres in the source |
| AOC permits | Off-bottom oyster farms (cages, bags) | Ten statewide |
| Shellfish | LDH harvest-area number; inside or outside the year-round Prohibited polygons; miles to this season's line | **It can't say open or closed.** LDH draws the boundary as a line with labels. Emergency closures (a spill, a storm) are orders on ldh.la.gov, not in the map |
| Advisories | Waterbody, pollutants, fish, meal limits, subsegments, dates | Polygons only show where LDEQ drew them. No polygon isn't "safe to eat" |
| AIS | Vessel transits in the point's grid cell and eight cells around it | All vessel types. Most small fishing boats carry no AIS, so NoData isn't "no boats", and a count is mostly tugs, tows and ships. 2025 returns a count; earlier years return a class |
| Landings | Statewide commercial pounds and dollars by species | Statewide, including inland crawfish and catfish. About half the rows publish no dollars (confidential or unreported). Menhaden and some tuna come from a separate source (`EXCEPTIONS`); give totals by source |

**When the season map isn't found** (exit 2, "no LDH experience title covers today"): ldh.la.gov refuses
scripts. Open its molluscan shellfish program page in a browser, follow the current season's map to its
web map item, and pass `--shellfish-webmap <item id>`. The same page lists closure and reopening orders;
read them there before saying anything about open or closed.

## What isn't public

- **Parish or port landings, trip-ticket counts, commercial and charter licence counts.** No public table
  was found (2026-12-02). Ask LDWF through `bayou:la-public-records-request`: annual trips, pounds and
  value by species for the trip-ticket areas around the site; count of commercial, charter and oyster
  licences by parish of residence, five years. Ask for aggregates and accept suppression of small cells.
- **Census nonemployer counts** (NAICS 1141 by parish, which is where most self-employed fishers appear)
  need a Census API key.
- **Who fishes where.** Only fishers know. Dates, species, gear, trip counts, fuel and lost days in a
  declaration are the strongest evidence here and no dataset replaces them.

## Worked example: Calcasieu Pass (CP2 and Commonwealth LNG), run 2026-12-02

At 29.775, -93.345 with a 5-mile radius: no private lease in either copy; the 58,260-acre Calcasieu Lake
Public Oyster Area (designated 1984) 4.31 miles away, with state cultch from 2009 at 4.87; outside every
Prohibited polygon; the Gulf mercury advisory 0.77 miles away; 4,448 vessel transits in the pass cell in
2025, and up to 9,253 in a cell a quarter mile out. The finding to draw is narrow: traffic in the pass is
already heavy, so the question for the record is how many **added** carrier transits and closure hours
fall on shrimp and oyster seasons, which the applicant's own numbers must answer.

Compare Barataria Bay at 29.38, -89.97 with 3 miles: 154 leases held by 48 distinct lessees, 10,245
whole-lease acres (LDH copy of 2026-03-23; LDWF shows 156 with 27 past expiration), harvest area 12.

## Where the facts go

| Forum | Hook | Notes |
|---|---|---|
| Coastal use permit (OCM, parish LCP) | LAC 43:I.701.F.11 ("existing and traditional uses") and F.17 ("extent of impacts on navigation, fishing"); 701.G items 2, 5, 8, 11, 12, 16 ("important wildlife or fishery breeding or nursery areas"), 18 and 21, each needing a **significant** impact; 707.D (spoil on "known oyster or clam reefs") and 707.E ("hindrance to navigation or fishing"); 724.B.4 for oil and gas work within a quarter mile of a seed ground | Essential-fish-habitat duties don't bind the State. 724 mitigation is for ecological value, not lost income (CP2, slip op. 14–16) |
| Corps 404/10, FERC, MARAD | Magnuson-Stevens EFH section in `skills/public-comment/references/federal-hooks.md`; run `bayou:la-species-cultural-review` Step 2d for the habitat | Only the federal agency must answer NMFS |
| LPDES | The advisory on the receiving water, with `bayou:cwa-watershed-context` for its 303(d) status | |
| State land and leases | `bayou:la-state-lands` for water bottoms | Oyster lessees hurt by oil and gas activity have a claims board (R.S. 56:700.10 et seq.; LAC 43:I.3701 et seq.). That is the lessee's own remedy |

Show three things for each claimed impact: what is there (this skill), how the project reaches it (dredge
footprint, plume, salinity, wake, closure hours, from the application), and why it is significant (share of
leases, acres or lessees affected; season; no substitute ground). A count without the second step is a map.

## Ledger rows

Write to the campaign's IT ledger (`references/it-ledger.md`). Landings are **statewide**, so `party` is
`state-public` and `limit` says the figure isn't attributable to the site. A count or a landings total is a
value at risk, not a loss, and `item` says so:

```csv
id,side,category,item,party,low,high,unit,dollar_year,discount_rate,period,basis,source,pin,method,limit,written_by,date
,cost,fisheries,"Value at risk: oyster leases within 3 mi of the dredge area",regional-public:Plaquemines,154,154,leases,,,annual,reported-actual,<layer URL>,"query radius 3 mi","LDH lease copy dated 2026-03-23","Leases touching the radius, not leases harmed",la-fisheries,2026-12-02
,cost,fisheries,"Value at risk: Louisiana oyster landings, 2025, statewide",state-public,50061097,50061097,USD/yr,2025,,annual,reported-actual,https://apps-st.fisheries.noaa.gov/ods/foss/landings/,"OYSTER, EASTERN","NOAA FOSS, GULFFIN","Statewide value; no part of it is attributed to this site",la-fisheries,2026-12-02
,cost,fisheries,"Lost fishing days from vessel closures in the pass",regional-public:Cameron,,,days/yr,,,annual,applicant-claim,<EAS>,<page>,"not quantified by the applicant","No figure in the EAS",la-fisheries,2026-12-02
```

Run `it_ledger.py check` after adding. Never enter statewide landings as the site's loss, and never divide
them by parish.

## Cross-links

- `bayou:la-species-cultural-review` Step 2d (EFH, wetlands), 2b (listed species).
- `bayou:la-coastal-use-permits` for other permits in the same water (cumulative impacts).
- `bayou:ferc-elibrary` for NMFS's EFH recommendations and the agency's answer in an LNG docket.
- `bayou:cwa-watershed-context` for impairments behind an advisory.
- Question group `fisheries` in `bayou:permit-analysis`.

### Citation format

> Louisiana Department of Health, oyster-lease layer dated 2026-03-23 (retrieved 2026-12-02): 154 leases held
> by 48 distinct lessees touch a 3-mile radius of 29.38, -89.97 (10,245 acres, whole leases).

$ARGUMENTS
