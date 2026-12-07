---
name: tribal-context
description: Which tribal governments should hear about a project at a Louisiana site, and why each is listed — the four federally and eleven state-recognized tribes from the Governor's Office of Indian Affairs (GOIA) with public contacts, Census tribal areas (reservations, trust land and the ten State Designated Tribal Statistical Areas) containing or near the point or overlapping the parish, HUD TDAT tribes for the parish with THPO contacts, ACS American Indian population for the parish, tracts and tribal areas with margins of error, and Native Land Digital names at the point. Drafts (never sends) a per-tribe notification packet so each tribal government can decide for itself whether and how to speak. Also routes the fish-consumption-rate argument to the forum that can decide it. Use for any permit, rezoning, financing or federal undertaking at a site, before a Section 106 consulting-party request, or when a comment is about to mention a tribe.
allowed-tools: Bash, Read
metadata:
  freshness-cadence: "annual"
  freshness-watch: "GOIA tribe list; TIGERweb tribal layers; HUD TDAT contacts; tribal websites"
  freshness-sources: "GOIA state-recognized tribes | session | 11 state, 4 federal | 2027-08-01; ACS 5-year | annual | 2020-2024 | 2026-12; Census tract boundaries | 10y | 2020 tracts | 2032-01"
---

# Tribal context

This skill finds the tribal governments that should know a decision is pending, and says on what basis each
one is listed. Its output is a list and a set of draft notices. **It never states a tribe's interest,
position, history, territory or use of a place.** A tribal government speaks for itself, and the notice exists
so it can. Never write a comment, post or letter that says what a tribe thinks, uses or would object to, and
never imply Joseph or Bayou Blockade speaks for or with a tribe (`references/community-information.md`).

Script: `skills/tribal-context/tribal_context.py` (stdlib only). Registry: `skills/tribal-context/tribes.json`.
Notice template: `skills/tribal-context/templates/notification.md`.

## Commands

```bash
TC=skills/tribal-context/tribal_context.py
python3 $TC screen --lat 29.929654 --lon -90.414391            # parish, Census areas within 10 mi, GOIA, TDAT, ACS, Native Land
python3 $TC screen --lat 29.39 --lon -90.48 --radius-mi 25     # wider Census-area radius
python3 $TC screen --lat 30.03 --lon -90.67 --parish-fips 22095 --parish-name "St. John the Baptist"   # skip the geocoder lookup
python3 $TC screen --lat 31.12 --lon -92.06 --no-acs --no-tdat --json
python3 $TC registry                                           # summarize tribes.json
python3 $TC registry --check                                   # compare tribes.json with the live GOIA page; exit 1 on differences
```

`screen` exits 2 when any source failed or an error was recorded; the report says which. A failed source is
never a negative: say "not checked" for it, not "none". Tests: `python3 skills/tribal-context/tests/test_tribal_context.py`
(offline).

## What each check is, and what it isn't

| Check | Source | What it establishes | What it does not |
|---|---|---|---|
| Parish and tract | Census geocoder (`geocoding.geo.census.gov`, 2020 vintage) | the parish FIPS and the 2020 tract at the point | — |
| GOIA parish match | `tribes.json`, from GOIA's contact page and regional list | the tribe is *located* in the parish, per GOIA | the reach of the tribe's interest, history or members; GOIA names one to six parishes per tribe |
| Census tribal areas | TIGERweb `tigerWMS_Current` layers 36 (reservations), 38 (off-reservation trust land), 48 (SDTSAs) | a Census area contains the point, lies within the radius (edge distance), or overlaps the parish polygon | an SDTSA is a statistical area drawn for tabulation with the state's liaison, **not a territory, reservation or land claim** |
| HUD TDAT | `section106.py --only tribes --json` (sibling skill) | the federally recognized tribes that told HUD they have a current or ancestral interest in the parish, with contacts | the lead agency's own list, which controls for a non-HUD undertaking; state-recognized tribes (absent by design) |
| ACS | 2020–2024 ACS 5-year, B02010 and B02001 | how many people in the parish, tracts and tribal areas identify as American Indian or Alaska Native | tribal membership or enrollment; anything about a particular tribe |
| Native Land Digital | `native-land.ca` API (key) | the names the project shows at the point, with links | official or legal boundaries; anything to store or file |

Federal tribes are matched by reservation code; ten of the eleven state tribes have an SDTSA. The Louisiana
Band of Choctaw Indians has no Census area (its `no_area_note` says why), so it is found only through the GOIA
parish match (Concordia). Three Census names differ from the tribe's name: Apache Choctaw SDTSA is the
Choctaw-Apache Tribe of Ebarb, Isle de Jean Charles SDTSA is the Jean Charles Choctaw Nation, and Natchitoches
SDTSA is the Natchitoches Tribe of Louisiana. Out-of-state Census areas the queries return (Mississippi Choctaw
near the state line, for example) are split off by the registry crosswalk and printed as "outside the Louisiana
registry".

## The basis rules

Every tribe row carries its `bases`: GOIA parish, Census area contains / within N mi of / overlaps the parish,
TDAT. When presenting:

- Give the basis next to every tribe, in the source's own terms ("GOIA lists the tribe in Terrebonne Parish";
  "the United Houma Nation SDTSA contains the point"; "HUD TDAT lists the tribe for St. Charles Parish").
- Recognition decides which legal hooks apply (800.3(f)(2), 800.16(m), 40 CFR 131.9 and LAC 33:IX.2125.C.2.d
  name federally recognized tribes), not who gets listed or notified. State-recognized tribes get the same
  notice and the same place in the table; say which hooks reach them and which don't.
- **No basis is a statement of the tribe's interest.** Absence from every check isn't a statement that a tribe
  has no interest either; the checks are a starting list.
- A TDAT tribe based outside Louisiana is labelled "not on the GOIA list". It is still federally recognized and
  still told HUD it has an interest in the parish; it gets a notice like any other.
- Never draw or describe a tribe's territory from an SDTSA, a GOIA parish list or a Native Land polygon.
- Contacts: GOIA's page carries no update date and some TDAT contacts were last updated in 2023. Confirm the
  name against the tribe's own website (`website` in the registry) before a notice cites it.

## ACS caveats

- The headline is **AIAN alone or in combination** (B02010), the count most comparable with tribal enrollment
  figures; AIAN alone (B02001_004) is the floor. Give the estimate with its margin of error.
- Rows flagged `unreliable` (estimate 0, or MOE at least the estimate) are reported as "not reliable at this
  geography", never as a number to compare.
- It is self-identified race. Never present it as tribal membership, or as the population of a named tribe.
- Census counts of coastal tribal communities are widely reported as low (multiracial identification, French
  surnames, displacement after storms). Say the count may undercount; don't put a number on the undercount.
- Without `CENSUS_API_KEY` the script reads `data.census.gov/api/access/data/table`, which is undocumented and
  could change (V39). If it fails, ACS shows "source failed"; add a free key from api.census.gov to the
  credentials file.

## Native Land Digital

Optional. Needs `NATIVE_LAND_API_KEY` (env var or `~/.claude/bayou-credentials.md`; see
`bayou-credentials.example.md`). Without it the check is `not_checked`.

Its Data Sovereignty Treaty bars storing or redistributing the data and commercial use, and the project says its
maps are not official or legal boundaries and not for legal purposes (V38). So:

- Show the names and links in the working report only. Don't save the response, polygons or names to a file.
- Never put Native Land results in a filed comment, a letter, the campaign site, a social post or a notice.
- Use it to know which names to look for on tribes' own websites, not as a basis for listing a tribe.

## Mounds, middens and burials

This skill doesn't look for archaeological sites. Mound, midden and burial screening is `unmarked-burial-screen`
(the R.S. 8:671 documentary screen) and `usgs-historic-topo-lidar` (historic maps and lidar), under their rules:
precise site locations stay in local working files and out of anything public. A likely-site location is never
put in a tribal notice either; the notice says a documentary screen was run and offers it on request.

## Fish consumption

Human-health water-quality criteria assume a fish consumption rate; a higher real rate (subsistence fishing)
means the criteria protect less than they claim. Where that argument can win matters more than the argument:

- **The rate is set in the criteria, by rule.** Louisiana's human-health criteria are in LAC 33:IX.1113
  (Table 1), "derived using EPA guidelines, procedures, and equations" (1113.C.6.c). The rule text states no
  general rate. **Don't state a Louisiana fish consumption rate** (V36): the only rate printed is 6.5 g/day in
  one Monte Sano Bayou subsegment footnote, which doesn't generalize. LDEQ's 2020 response to comments on WQ097
  says it uses Louisiana-specific inputs, including the consumption rate, without giving the number. EPA's 2015
  national recommended criteria use 22 g/day (general population).
- **Forum: the triennial review and EPA's approval.** Louisiana must review its standards at least every three
  years (40 CFR 131.20(a)), and EPA approves or disapproves the result under CWA 303(c). Comment there, through
  `la-comment-calendar` and `federal-register-search`, and ask for the rate and its source.
- **Not in a permit comment.** An LPDES permit implements the adopted criteria; asking a permit writer to use a
  different rate is a collateral attack on the rule and will be answered that way. The permit-level question is
  narrow (bank rows `TRB-001`, `TRB-002`; `TRB-006`, `TRB-007` apply to every permit type): which criteria and which consumption assumption the WQBEL carries,
  and whether subsistence fishing on the receiving water is in the record. Pair with `cwa-watershed-context`.
- **Tribal reserved rights.** 40 CFR 131.9 (2024) requires criteria to protect reserved rights to aquatic
  resources, including a consumption rate "representative of right holders", but only for federally recognized
  tribes with rights reserved by treaty, statute or executive order and asserted in writing (131.3(r)–(s)). No
  Louisiana reserved right was found and the rule's current status wasn't checked (V37). 131.9 gives an
  enforceable hook to federally recognized right holders only; it isn't the only route. A state-recognized
  tribe, its members, or any subsistence fisher can still ask in the triennial review and in comments to EPA
  for criteria that protect the people who actually eat the fish. Never assert a right on a tribe's behalf.
- **Who fishes.** Documented subsistence fishing comes from people's own accounts, attributed and used as
  `references/community-information.md` says. Never describe a tribe's fishing or diet; a tribe that wants its
  consumption counted says so itself, in the triennial review or to EPA.

## The notification packet

Draft only, never sent, from `templates/notification.md`. One notice per tribe listed by `screen`, plus a cover
sheet. Build it only when the user asks or a comment, hearing or Section 106 request is being prepared.

1. **Facts first.** Project, applicant, decision-maker, docket or permit number, where the documents are
   (EDMS, the Corps notice, the parish agenda), and the dates: comment deadline and hearing from
   `la-comment-calendar`, post-decision clocks from `decision-clock`. Verify each date; a wrong deadline in a
   notice to a government is worse than none.
2. **Addressee.** Federally recognized tribe: the THPO from TDAT first (an acting THPO may carry `THPO=N`; check
   the title), else the tribal leader. State-recognized tribe: the leader GOIA lists. Confirm the name on the
   tribe's website. Never guess an email address.
3. **The federal hook, stated as status, not advice.** Only when there is a federal undertaking
   (`la-species-cultural-review` Step 5a): for a federally recognized tribe, the agency must make a reasonable and
   good faith effort to identify and invite tribes that might attach religious and cultural significance to
   historic properties in the area of potential effects, and such a tribe that asks in writing "shall be" a
   consulting party (36 CFR 800.3(f)(2)); quote the qualifier, don't drop it. For a state-recognized tribe, it may ask under 800.2(c)(5)
   and the agency decides (800.3(f)(3)). For a state-only decision, say there is no federal undertaking and give
   the state or parish comment route.
4. **Preferences.** If TDAT `CNSLTTN_*` columns say how the tribe wants to be contacted, or that it doesn't need
   to see this type of project, follow them; flag on the cover sheet any tribe whose preferences say not to send.
5. **What the notice never contains:** any characterization of the tribe's interest, history, members, land or
   fishing; Native Land results; site coordinates; a request to sign on, join, endorse or attend; legal advice.
   It says plainly that it is not government-to-government consultation, which is the federal agency's duty.
6. **Offer, don't push.** One line offering the research behind it (the screen, the documents, the burial screen
   finding) on request.
7. **Cover sheet:** Tribe | Recognition | Basis | Addressee and how confirmed | Delivery (email / mail) | Preference
   flags. The user reviews it and sends, or doesn't.

## Presenting the results

1. **Tribe table:** Tribe | Recognition | Basis (each one) | Contact (source, last updated). Louisiana registry
   tribes first, federal before state, then out-of-state TDAT tribes. Under it: "No basis is a statement of the
   tribe's interest."
2. **Census areas:** name, kind, and edge distance or "contains the point"; then the ones overlapping the
   parish. Say once that an SDTSA is a statistical area, not a territory.
3. **ACS:** parish, point tract, top tracts and each found area: estimate ± MOE and percent, with unreliable rows
   marked. State the vintage (2020–2024 ACS 5-year), "self-identified race, not tribal membership", and the
   possible undercount.
4. **Native Land:** working report only, names and links, labelled not authority.
5. **Sources not checked or failed**, by name.
6. **Section 106 route**, if there is a federal undertaking: hand to `la-species-cultural-review` Step 5; the
   consulting-party request there is written in the requester's name, and a tribe writes its own.
7. Retrieval date for every source and the registry's `checked` date (run `registry --check` if it is more than
   a few months old).

### Citation format

> **Louisiana Governor's Office of Indian Affairs**, federally and state recognized tribes: the United Houma Nation
> (state-recognized) is listed for Terrebonne, Lafourche, Jefferson, St. Mary, Plaquemines and St. Bernard parishes.
> Source: [gov.louisiana.gov](https://gov.louisiana.gov/federal-and-state-recognized-tribes) and
> [Indian Affairs regional list](https://gov.louisiana.gov/page/indian-affairs) (checked 2026-11-19).
>
> **U.S. Census Bureau TIGERweb**, State Designated Tribal Statistical Areas: Isle de Jean Charles SDTSA lies
> 0.18 mi from 29.39, -90.48. Source: [tigerWMS_Current, layer 48](https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/tigerWMS_Current/MapServer/48)
> (retrieved 2026-11-19). A statistical area, not a territory or land claim.
>
> **U.S. Census Bureau, American Community Survey 2020–2024 5-year**, Table B02010: 8,243 ± 538 people in
> Terrebonne Parish identify as American Indian and Alaska Native alone or in combination (7.8%). Source:
> [data.census.gov](https://data.census.gov/table/ACSDT5Y2024.B02010?g=050XX00US22109) (retrieved 2026-11-19).
> Self-identified race, not tribal membership.
>
> **HUD Tribal Directory Assessment Tool**: nine federally recognized tribes list St. Charles Parish as an area of
> interest. Source: [HUD TDAT](https://egis.hud.gov/TDAT/) (retrieved 2026-11-19). HUD's directory; the lead
> agency's list controls for a non-HUD undertaking.

## Keeping the registry current

`registry --check` diffs names, leaders and phone numbers against the GOIA page and exits 1 on a difference, 2
if the page can't be read or its layout changed. On a difference, read the page, edit `tribes.json` by hand (contacts and parishes),
update `checked`, and rerun the tests. If GOIA adds a tribe, look up its SDTSA in TIGERweb layer 48 and add the
`aiannh` and `tiger_name`, or `null` with a `no_area_note`.
