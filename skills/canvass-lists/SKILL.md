---
name: canvass-lists
description: "Walk and mailing lists of the homes near a site, and the landowners on a proposed pipeline route. Each home has its edge-to-edge distance to the site boundary and to each named part of it (for example the M-1 and M-2 districts of a rezoning). Gives one row per door from parish address points matched to building footprints. Ranks walk sheets by nearest door in street turfs (odd side up, even side back). Writes a \"Current Resident\" mailing CSV, an optional mailing CSV for owners who live elsewhere, a do-not-contact file that every later run honours, and a count summary with no addresses that can be shared. Lists are private by rule. The script refuses to write inside a git work tree, never puts names on walk sheets, and leaves out the applicant's own buildings. Use for any site, permit, rezoning or facility, when a hearing, vote or comment deadline is set and the people living next to the site should hear about it at the door or by mail. It works from the parish layers registered in parish-assessor-gis (St. Charles, St. James, Ascension today, more as parishes are added). Anywhere else, it works from an address file: a parish 911 address-point export, a county GIS download, or the organizers' own list. Also lists the landowners along a proposed pipeline, CO2 or transmission route (`route`): every tract the centreline crosses, in station order, with feet crossed, acres in the corridor, owner of record and mailing address, flags for land likely held in indivision by heirs, an optional match against Clerk index rows for servitudes already recorded, and a draft know-your-rights letter citing the Louisiana expropriation statutes and the Bayou Bridge ruling. Use it when a route is filed or shown and the people who own the land should hear about their rights before they sign or are sued."
argument-hint: build --footprint <site.geojson> [--addresses <file>] [--part-field zone] [--radius-mi 1] [--walk-mi 0.5] [--exclude-owner "<APPLICANT>"] --out <private dir> | dnc --from <walk.csv> --file <do-not-contact.txt> | route --route <centreline.geojson> --width-ft 50 [--servitudes <index rows>] --company "<NAME>" --out <private dir>
allowed-tools: Bash, Read, Write, AskUserQuestion, Skill
metadata:
  freshness-cadence: "quarterly"
  freshness-watch: "the parish-assessor-gis registry's structures and address layers as used by `homes`: St. Charles Address Points layer (GIS_Data/0: fulladdr, unittype, unitid1, municipali, zip, pi_code, status values) and Structures layer (fulladdres, pi_code); St. James AssInfo building PIN and parcel Physical_Addr; Ascension address-point FULLADDR, CITY, ZIP; the registry's industrial_codes and commercial_codes for each zoning layer; the canvassing and mailbox rules as quoted in references/organizer-legal-risk.md; for `route` and templates/landowner-letter.md: La. R.S. 19:2, 19:2.1, 19:2.2, 19:4, 19:8, 19:9, 19:14, 45:251, 45:252, 45:254 and 30:1107 as quoted (read 2026-12-06), C.C. arts. 804-805, and Bayou Bridge Pipeline v. 38.00 Acres (La. App. 3 Cir. 2020; La. 2021) and any later case on pre-judgment entry; the BTS/EIA pipeline layers' stated scale (not for use beyond 1:1,000,000)"
  freshness-sources: "La. R.S. and Civil Code (acts of each regular session) | session | 2026 RS | 2027-08-01"
---

# Walk and mailing lists

This skill lists the homes near a site, nearest first, so organizers can knock on doors and mail
before a decision date. The distance on each row is measured from the home's building to the site
boundary, using the same edge-to-edge geometry as `parish-assessor-gis receptors`. Every list it
writes is a list of people's homes, so the privacy rules below come first.

## Script

Standard library only. `lists.py build` runs `parish-assessor-gis/parcels.py homes` and turns the
result into files. `parcels.py homes` can also be run on its own (add `--json`) to look at one radius.

```bash
S="${CLAUDE_PLUGIN_ROOT}/skills"
python3 "$S/parish-assessor-gis/parcels.py" receptors --footprint site.geojson --radius-mi 1   # counts only, to size it
python3 "$S/canvass-lists/lists.py" build --footprint site.geojson --part-field zone \
    --radius-mi 1 --walk-mi 0.5 --exclude-owner "APPLICANT LLC|APPLICANT HOLDINGS" \
    --label "Council hearing 12/21" --out ~/private/campaign/outreach/lists-2026-12
python3 "$S/canvass-lists/lists.py" build --footprint site.geojson --addresses points.csv --out DIR   # any place, from an address file
python3 "$S/canvass-lists/lists.py" build --homes saved-homes.json --out DIR     # rebuild from a saved run
python3 "$S/canvass-lists/lists.py" dnc --from DIR/walk-2026-12-06.csv --file DIR/do-not-contact.txt
```

Files written to `--out`:

| File | Holds | Shareable |
|---|---|---|
| `README-PRIVATE.txt` | the handling rules below | — |
| `homes-<date>.json` | the full `parcels.py homes` result, for rebuilding without the network | no |
| `walk-<date>.csv` | turf, stop, address, unit, city, ZIP, feet to the site and to each part, band, kind, owner-occupied, blank date and result | no |
| `walk-sheets-<date>.md` | one printable table per turf, with the door rules on top | no |
| `mail-resident-<date>.csv` | `Current Resident` at every address in the mailing radius | no (send only to the mail vendor) |
| `set-aside-<date>.csv` | doors left off as workplaces or non-addresses, with distance, zoning district and reason, to spot-check | no |
| `mail-owners-<date>.csv` | with `--owner-mail`: owners who mail elsewhere, one row per mailing address, addressed "Property Owner" unless `--owner-names` | no |
| `summary-<date>.md` | counts by band, by part, by ZIP and by kind; sources and method; no addresses | yes |

## Where the homes come from

- **A registered parish** (`parish-assessor-gis/parishes.json`, detected from the footprint, or
  `--parish`). `homes` uses whatever the parish entry has. Address points matched to building
  footprints are best. Next come residential buildings addressed from the parcel's situs address,
  then residential address points alone. To make a new parish work, add its layers as in
  parish-assessor-gis "Adding a parish". The keys `homes` reads are listed there.
- **An address file**, anywhere: `--addresses` takes a CSV with `lat`, `lon` and `address` columns
  (and optionally `unit`, `city`, `state`, `zip`, `pin`), or a GeoJSON of Points with those
  properties. Every row is taken as a home, so filter the file to residential addresses before you
  use it. Distances are measured from the point. Sources:
  - the parish communications district's or assessor's address points or parcel roll, by records
    request (`la-public-records-request`, or `scp-civics:scp-prr` in St. Charles);
  - a parish or county GIS open-data download;
  - a list the organizers keep themselves.
- Lists for a place outside Louisiana work the same way from an address file. Pass `--state` for
  rows without one.

## Workflow

1. **The site boundary.** Use a lon/lat GeoJSON of the land that would change: a rezoning's
   districts, the permit area, or a facility footprint from `parcels.py footprint`. Give each
   district a property such as `zone` and pass `--part-field zone`. Each row then also carries its
   distance to each part, which matters when one part (an M-2 district, a flare area) is the
   concern. A zoning setback is measured between districts, not from a house to a district, so
   don't label a column with a setback distance; quote the ordinance's own rule beside the numbers.
2. **Size it first.** `parcels.py receptors` gives counts by band without addresses. Pick the walk
   radius from the number of doors and the days left before the date. Pick the mailing radius from
   the budget. Keep the date a parameter; a projected hearing can slip.
3. **Leave out the applicant.** Pass every name it files under to `--exclude-owner`. If the
   footprint came from `parcels.py footprint`, its owners are excluded automatically. Family members
   or principals of the applicant who live nearby are the user's call. Ask the user rather than
   deciding.
4. **Build into a private folder.** The script stops if `--out` is inside a git work tree. Use the
   campaign's private dossier, never the campaign-site source or a synced shared folder.
5. **Read the kinds before printing.** `house` is an address point inside a likely dwelling, or on
   that dwelling's own lot. `unit in a large building` is an apartment or trailer unit. `no building
   mapped` is an address point with no footprint near it: a trailer, a new home, or a lot with no
   home. `house (address from the building or parcel layer)` is a likely dwelling with no address
   point. The summary also lists what the source rules left out (business suites, public owners'
   parcels, sheds, duplicates, workplaces). `set-aside` lists the workplaces, so a home left off by
   mistake can be found:
   - a company-, public- or unknown-owned door in an industrial district (a person-owned one stays);
   - a business-owned door in a commercial district;
   - a utility-owned door;
   - an address point with no building and no parcel.

   Spot-check the first turfs, and the nearest set-aside rows, against aerial imagery if they look odd.
6. **Walk.** Print `walk-sheets`, work the turfs in order, and write a result code in the CSV:
   `T` talked, `NH` not home (piece left at the door), `DNC` asked not to return, `NS` no-soliciting
   sign, `POSTED` posted land or purple paint. After each day, run `lists.py dnc` so those doors
   drop out of every later list and mailing.
7. **Mail.** `mail-resident` addresses every home "Current Resident". It needs no names and holds up
   when the roll is stale. The city column is the parish's community name. Have the vendor run its
   address standardization (CASS) before printing. `mail-owners` reaches landlords and other owners
   who mail elsewhere. Owners are stakeholders in a rezoning next door, but their mailing address
   can be a private person's home elsewhere, so use it only with `--owner-mail`, and only for that
   mailing. Mailing every door on whole USPS carrier routes (Every Door Direct Mail) is a different
   product and isn't covered here. It needs no address list, so no resident data leaves the
   campaign. The summary's ZIP counts are a starting point for comparing it, and
   `${CLAUDE_PLUGIN_ROOT}/references/outreach-channels.md` gives its price and limits and says when
   each is the better buy.
8. **Use the summary in public.** Write "about 60 homes within a quarter mile of the site boundary
   (parish GIS, our count)". Never write an address, a street-level list or a resident's name in
   any campaign output.

## Landowners on a route

A pipeline, CO2 line or transmission line is a different list from the homes near a plant. The people
to reach own the land the line would cross, many of them live elsewhere, and some tracts belong to
dozens of heirs. They decide whether to sign a servitude, and the law gives them rights most of them
have never been told. `lists.py route` lists them and drafts the letter; `parcels.py route` in
`parish-assessor-gis` does the geometry.

```bash
S="${CLAUDE_PLUGIN_ROOT}/skills"
python3 "$S/parish-assessor-gis/parcels.py" route --route line.geojson --width-ft 50 --out corridor.geojson  # look first
python3 "$S/canvass-lists/lists.py" route --route line.geojson --width-ft 50 \
    --exclude-owner "PIPELINE LLC" --servitudes index-rows.md --company "PIPELINE LLC|PARENT CO" \
    --label "Example CO2 lateral" --out ~/private/campaign/route-2026-12
python3 "$S/canvass-lists/lists.py" build --footprint corridor.geojson --radius-mi 0.5 --out DIR   # homes along it
```

Files written to `--out`: `README-PRIVATE.txt`; `route-<date>.json` (the full result); `parcels-<date>.csv`
(one row per tract, in station order); `landowners-<date>.csv` (one row per owner and mailing address,
with `mail_by_default`); `letter-draft-<date>.md`; and `summary-<date>.md`, the only shareable file.

1. **The route as a line, from the applicant's own exhibits.** Trace the centreline from the
   surveyor's plat (every expropriating company must send one, R.S. 19:2.2(C)(5)), FERC alignment
   sheets, Corps or coastal use permit drawings, or a Conservation CPCN application. Register the drawing to
   the parcel layer and save a lon/lat LineString. Use the servitude width the exhibits give for
   `--width-ft`, and the width including temporary workspace for a second run.
2. **Not from the national pipeline layers.** The BTS/EIA layers that `phmsa-npms-search` reads say
   they are "not intended to be viewed beyond 1:1,000,000 scale"; Bayou Bridge's 157 miles is drawn
   with 23 vertices. `--coarse` accepts such a line only with a corridor of 2,000 ft or more, and then
   writes counts and no owner list or letter. Treat it as a search area for finding the exhibits.
3. **Read the coverage block.** A route crosses parishes. The run splits it by Census county
   lines, reads every parish registered in `parish-assessor-gis`, and reports each other stretch as a
   gap with its length. Ascension's owners date from 2016 and Vermilion's from the 2025 roll; their
   rows say STALE, and the owner must be confirmed (assessor or Clerk) before a letter goes out.
   Polygons with no parcel number are not unowned: check `la-state-lands` for water bottoms.
4. **Leave out the company.** `--exclude-owner` takes every name the line's owner files under.
   Public bodies and utilities stay in the parcel list but are not mailed by default.
5. **Co-owned tracts first.** Rows flagged ET ALS or heirs/succession are tracts likely held in
   indivision. A servitude over the whole needs every co-owner (C.C. art. 805), and in *Bayou Bridge*
   each co-owner, however small the share and wherever they lived, could assert their rights. Use
   `eclerks-land-index` ("Reading heir sales") to find the heirs behind the roll name. Their names stay
   in the private files.
6. **Servitudes already recorded.** eClerks refuses automation, so export the index rows by hand
   (`eclerks-land-index`, document types `SERVITUDE` and `RIGHT OF WAY`, the company's names) and pass
   them with `--servitudes` and `--company`. A match is a lead to read. No match is "none in the rows
   supplied", never "has not signed": acts are recorded late, and index names vary.
7. **Edit the letter.** `letter-draft` is the template in `templates/landowner-letter.md`. Fill every
   bracket, keep the one "who may expropriate" line that fits the project, and check whether a CPCN or
   a common-carrier filing exists before saying so. An interstate natural gas line with a FERC
   certificate condemns under 15 U.S.C. 717f(h), in federal or state court, and federal courts in
   Louisiana have granted such companies possession before compensation by preliminary injunction
   (*Columbia Gulf Transmission v. 14.226 Acres*, E.D. La. 2023). For those lines keep the template's FERC
   paragraph, and have a lawyer confirm which Louisiana sections still apply before the letter goes out. The statutes in it were read on 2026-12-06; reread
   any you quote after the next session's acts take effect on August 1.
8. **Homes along the line.** `parcels.py route --out corridor.geojson` writes the corridor as a
   footprint. Pass it to `build` for the homes near the route, or to `parcels.py receptors` for counts.

**Rules for the letter and the list**, on top of the privacy rules above:
- Draft only. The organizers send it, by their own mail. Claude doesn't mail, email or call landowners.
- It informs. It never tells anyone to refuse or to sign. It never suggests going onto, staking out,
  photographing from, or blocking a right of way or a construction site. Pipelines are critical
  infrastructure under R.S. 14:61 (rule 1 in `references/organizer-legal-risk.md`).
- It is not legal advice, and says so. It points to the organizations in `references/legal-help.md`,
  described as their own pages describe them.
- In public, write "the route crosses about 40 privately held tracts, 9 of them likely heir property
  (parish GIS, our count)". Never name a private landowner, an heir or a co-owner. The company and any
  public body can be named.
- A landowner who asks not to be contacted goes into `do-not-contact.txt` (owner line or `parish:parcel`).

**Limits.** The parcel layer is not a survey, and tax-map lines are off by tens of feet, so a tract
listed as near the corridor may be on it, and the reverse. `crossing_ft` is measured along the
centreline you drew, so it is only as good as the trace. The assessment roll is not title: co-owners
of heir land are mostly absent from it. Corridor acres are sampled across the width at each point and
can double count at sharp bends.

## Privacy rules

- **Household and organizer use only.** Walk sheets, CSVs and the JSON stay in the private folder.
  They don't go into git, the campaign site, `kit-dissemination`, `nextdoor-campaign`, `ej-meme`,
  public comments, cloud artifacts or shared drives.
- **No names on walk sheets.** Canvassers don't need them, and the owner of record often isn't the
  occupant. Don't add names, views or descriptions of residents to a sheet. A resident who wants to
  help signs a separate sheet with their own contact details and consent, and decides how they want
  to be contacted.
- **Vendors are a disclosure.** Uploading `mail-resident` to a print or mail service sends home
  addresses to that company. Send only the file the job needs, never `homes-*.json` or `walk-*.csv`.
- **Do-not-contact is permanent for the campaign.** The script reads `do-not-contact.txt` from the
  output folder (or `--suppress`) on every build. Never delete entries to grow a list.
- **Delete when done.** Remove the folder when the campaign ends. Keep only the summary.
- These sit alongside `references/community-information.md` (what residents tell you) and the
  `parish-assessor-gis` privacy rule (owner names in research notes only).

## At the door

Read `references/organizer-legal-risk.md` before a canvass. The rules that apply:

- Walk the front path to the door, knock, and leave if no one answers or when asked. That is the
  implied license a visitor has (*Florida v. Jardines*). Entry without authorization is trespass
  under R.S. 14:63, and purple paint marks posted land (14:63(J)). Courts have not settled what else
  withdraws the license, or whether a "no soliciting" sign reaches a noncommercial canvasser, so the
  plugin's own rule is narrower: skip any home with a "no soliciting" or "no trespassing" sign,
  purple paint, or a closed or locked gate, and mark it (rules 1 and 8 in the reference).
- Pieces go on the door or under the mat, **never in or on a mailbox** (18 U.S.C. 1725).
- Parish and town canvassing, handbill and solicitation ordinances (hours, registration) were not
  read. For St. Charles, check `scp-civics:scp-ordinances`. Elsewhere, ask the parish clerk.

## Honesty limits

- **A footprint layer is not occupancy.** St. Charles has no building-use code. A "likely dwelling"
  is a footprint under 6,000 sq ft not owned by an excluded public body, so some sheds and small
  shops get in. Address points with business unit types (STE, STOR, UTIL, PS) are dropped.
  Apartments are kept only when their units are addressed.
- **The workplace screen reads owner names and zoning, not use.** A family's rental home owned by an
  LLC in a commercial district is set aside, and a shop owned by a person in a residential district
  stays in. Where the parish has no zoning layer with `industrial_codes` registered, nothing is set
  aside by zoning. The summary notes that.
- **Address points lag.** New homes and trailers can be missing, and retired points are dropped.
  The canvasser at the door is the check.
- **Owner-occupied** means the owner's mailing text contains the home's house number and first
  street word. A family that owns several neighbouring lots and mails to one of them reads as
  "mails elsewhere" on the others.
- **Distances** carry tax-map and footprint error of tens of feet. Say "about".
- **`--exclude-owner` needs owner data.** With `--addresses` there is none, so remove the applicant's
  addresses from the file yourself. The output notes say so.
- **Unit types** come from the parish's address layer: `res_unit_types` and `nonres_unit_types` in
  its registry entry. The defaults are St. Charles's codes (APT, UNIT, TRLR, LOT, REAR, FRNT kept;
  STE, STOR, UTIL, PS dropped).
- **Coverage depends on the source** (checked 2026-12-06). These are the registered parishes:
  - **St. Charles:** address points and building footprints.
  - **St. James:** assessor buildings with residential class codes, addressed from the parcel's
    physical address. Many buildings have no address there, and the city is run into the street
    text. The summary counts the buildings that are left out.
  - **Ascension:** address points with a residential use type. About a quarter of them are blank,
    so its list is a floor.
  - **Vermilion:** no structures layer, so use an address file.

  With an address file, the file decides what counts as a home.
