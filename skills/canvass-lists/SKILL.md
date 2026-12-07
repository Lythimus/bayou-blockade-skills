---
name: canvass-lists
description: "Walk and mailing lists of the homes near a site, each with its edge-to-edge distance to the site boundary and to each named part of it (for example the M-1 and M-2 districts of a rezoning). Gives one row per door from parish address points matched to building footprints. Ranks walk sheets by nearest door in street turfs (odd side up, even side back). Writes a \"Current Resident\" mailing CSV, an optional mailing CSV for owners who live elsewhere, a do-not-contact file that every later run honours, and a count summary with no addresses that can be shared. Lists are private by rule. The script refuses to write inside a git work tree, never puts names on walk sheets, and leaves out the applicant's own buildings. Use for any site, permit, rezoning or facility, when a hearing, vote or comment deadline is set and the people living next to the site should hear about it at the door or by mail. It works from the parish layers registered in parish-assessor-gis (St. Charles, St. James, Ascension today, more as parishes are added). Anywhere else, it works from an address file: a parish 911 address-point export, a county GIS download, or the organizers' own list."
argument-hint: build --footprint <site.geojson> [--addresses <file>] [--part-field zone] [--radius-mi 1] [--walk-mi 0.5] [--exclude-owner "<APPLICANT>"] --out <private dir> | dnc --from <walk.csv> --file <do-not-contact.txt>
allowed-tools: Bash, Read, Write, AskUserQuestion, Skill
metadata:
  freshness-cadence: "quarterly"
  freshness-watch: "the parish-assessor-gis registry's structures and address layers as used by `homes`: St. Charles Address Points layer (GIS_Data/0: fulladdr, unittype, unitid1, municipali, zip, pi_code, status values) and Structures layer (fulladdres, pi_code); St. James AssInfo building PIN and parcel Physical_Addr; Ascension address-point FULLADDR, CITY, ZIP; the registry's industrial_codes and commercial_codes for each zoning layer; the canvassing and mailbox rules as quoted in references/organizer-legal-risk.md"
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
