---
name: parish-assessor-gis
description: Parcel facts from Louisiana parish GIS — the parcel polygon at a point or address, owner of record (with the source's authority and vintage), every zoning district the parcel touches, a merged project footprint as GeoJSON, the nearest occupied homes and residentially zoned parcels measured edge to edge from the fenceline, every home within a radius as one row per address (the input to canvass-lists), the owners of every parcel adjoining a footprint or a set of PLSS sections, and every parcel a pipeline or line route crosses, in station order, with feet crossed and acres in the corridor, across parish lines (the input to canvass-lists route). Registry of public ArcGIS REST layers for St. Charles, Ascension, St. James and Vermilion (Vermilion from a 2025 consultant copy; others stubbed). Use to frame a site for unmarked-burial-screen, to confirm a home's parcel and fenceline distance for household-exposure, to measure parcel-boundary distances instead of point-to-point, to find who owns the land next to a plant, to check whether a coastal use permit's adjoining landowners were notified, to list the landowners on a proposed pipeline, CO2 or transmission route, or to check whether a rezoning or permit applicant owns all the land it applied for (zone coverage by its parcels, a neighbour-by-neighbour control on tax-map slop, and the co-owned heir lots of an old plantation).
argument-hint: at <lat> <lon> | address "<street, city, LA>" | footprint --owner "<NAME|ALIAS>" --near <lat> <lon> | receptors --footprint <file> | adjoining --footprint <file> | plss <T> <R> <sections> | overlap --zones <file> --pins <A,B> | lots --subdivision "<NAME>" --parish <key> | homes --footprint <file> [--part-field zone] | route --route <line.geojson> --width-ft 50
allowed-tools: Bash, Read, WebFetch, WebSearch, AskUserQuestion
metadata:
  freshness-cadence: "quarterly"
  freshness-watch: "parish ArcGIS REST layer URLs and owner fields (St. Charles subdivision field for lots); fields `homes` reads: St. Charles Address Points unittype, unitid1, status, municipali, zip, pi_code and Structures fulladdres, pi_code, Ascension FULLADDR/CITY/ZIP, St. James building PIN, and the zoning codes it treats as industrial or commercial (St. Charles M1-M3, B1-B2, C1-C3; Ascension HI, MI, LI, CC, C5; Gramercy M, C-1, C-2; read 2026-12-06); assessor portals (Ascension owner data dated 2016); Vermilion consultant copy on ArcGIS Online (tax year 2025) and whether the parish publishes its own layer; BLM CadNSDI PLSS MapServer; TIGERweb State_County layer 1 (route splits by county, generalized with maxAllowableOffset); La. C.C. arts. 802, 804, 805 as quoted (read 2026-12-06)"
  freshness-sources: "La. Civil Code (acts of each regular session) | session | 2026 RS | 2027-08-01"
---

# Parish assessor and zoning GIS

Most Louisiana parishes publish their assessor parcels and their zoning as ArcGIS REST layers behind the parish map viewer. This skill keeps a registry of those layers in `parishes.json` and queries them directly. That replaces point-to-point guesses ("the plant is about a mile from the church") with measurements from the actual property line, and puts the owner of record next to the source it came from.

## Script

Standard library only. It caches HTTP responses for a day under `~/.cache/bayou/parish-assessor-gis/` and accepts `--json` (before or after the subcommand).

```bash
S="${CLAUDE_PLUGIN_ROOT}/skills/parish-assessor-gis"

python3 "$S/parcels.py" health                                   # which layers are up, record counts, currency
python3 "$S/parcels.py" at 29.985128 -90.452429                  # parcel, owner, zoning at a point
python3 "$S/parcels.py" address "15045 River Rd, Hahnville, LA 70057"
python3 "$S/parcels.py" parcel 2026400 --parish ascension        # by parcel number; prints the assessor link
python3 "$S/parcels.py" owner "BASF" --near 30.20 -90.98 --radius-mi 2
python3 "$S/parcels.py" footprint --owner "UNION CARBIDE|DOW " --near 29.985 -90.452 --out site.geojson
python3 "$S/parcels.py" footprint --pins 3429500,3429600 --parish ascension --out site.geojson
python3 "$S/parcels.py" receptors --footprint site.geojson --radius-mi 1
python3 "$S/parcels.py" receptors --point 30.03 -90.85 --radius-mi 0.5   # point origin when no footprint exists
python3 "$S/parcels.py" adjoining --footprint site.geojson --within-ft 50   # owners of the parcels touching the site
python3 "$S/parcels.py" plss 17S 1E 14,23 --out secs.geojson               # PLSS sections as a footprint (BLM CadNSDI)
python3 "$S/parcels.py" adjoining --footprint secs.geojson                 # owners in and around those sections
python3 "$S/parcels.py" overlap --zones rezoning.geojson --pins 150800006011,100800006022   # does the applicant own it all?
python3 "$S/parcels.py" lots --subdivision "ESPERANZA PLTN" --parish st-charles             # every lot of an old plantation
python3 "$S/parcels.py" homes --footprint site.geojson --part-field zone --radius-mi 0.5     # one row per home (private)
python3 "$S/parcels.py" route --route line.geojson --width-ft 50 --out corridor.geojson      # tracts a route crosses (private)
```

The parish is detected from the point through the Census TIGERweb counties layer. Pass `--parish st-charles|ascension|st-james|vermilion|…` to override. Parishes still marked `unprobed` stop with exit code 4 and a pointer to [Adding a parish](#adding-a-parish).

## Workflow

1. **`at` the facility's location** (or `address`). This gives the parcel under the point, its owner, and the zoning. Read the owner's source line before you rely on the name (see [Source authority and vintage](#source-authority-and-vintage)).
2. **`footprint`** builds the site. Use `--owner` with every name the company files under, `|`-separated (subsidiaries, predecessors, "UNION CARBIDE|DOW "). Parcels within `--gap-ft` (default 150 ft, enough to bridge a road or ditch) form one site, and the group containing or nearest `--near` is kept. Check the printed parcel list against the permit's site description. If the permit names parcels, use `--pins` instead.

   A parcel number can cover several polygons. When the kept group includes any of them, the footprint takes them all and lists the ones that sit apart under `detached_parts`. For example, Dow's 160100000930 includes a 57.7 ac tract 857 ft from the plant, and including it changes the Taft count of homes within 1 mi from 207 to 431. Decide whether such a tract is part of the facility. If it is not, rerun with `--polygons-only`, and say which choice you made when you report distances. The GeoJSON is a MultiPolygon of the member parcels; internal lot lines stay, which does not affect distances.
3. **`receptors --footprint`** returns two separate lists, both measured edge to edge from the footprint:
   - **(a) occupied residential structures, whatever their zoning:** St. Charles building footprints, St. James assessor buildings with a residential class code, and Ascension residential address points.
   - **(b) residentially zoned parcels,** together with the distance to the nearest residential zoning district.

   Each comes with distance bands and the five nearest distances. Structures the footprint owner itself owns move to "other". So do small buildings that are workplaces, where the layer names an owner: company-, public- or unknown-owned buildings in an industrial district, business-owned buildings in a commercial district, and utility-owned buildings. They are counted under "set aside as workplaces". A person-owned building in an industrial district stays a likely dwelling, because river-corridor homes often stand on industrial land. Ascension's address points name no owner, so they are not screened. The footprint's own owners are excluded only when the GeoJSON lists them (`footprint` writes them as `owners`). For a hand-drawn rezoning boundary, pass the file `footprint` made, or expect the applicant's own buildings in the nearest distances.
4. Feed the outputs on:
   - the GeoJSON goes to `unmarked-burial-screen` (Step 1 site framing) and `geo-distance`;
   - the distances go to `household-exposure` and comment drafting;
   - the owner and parcel numbers go to `la-public-records-request` (for the conveyance record) and to `la-bond-dockets` (to match the borrower name).
   - Going the other way: when `parish-council-agendas` turns up a rezoning or land-use case, look up the lots it names here to get the parcel, the owner of record and the current zoning (St. Charles, Ascension and St. James; Vermilion has parcels and owners but no zoning layer; the other agenda parishes have no layer here yet).
5. **`adjoining`** lists the owner of every parcel within `--within-ft` (default 50 ft, to absorb tax-map error) of a footprint, nearest first, with the legal description. The footprint's own parcel numbers are left out. Use it for adjoining-landowner notice checks on a coastal use permit or a rezoning. When the permit describes the site by section, township and range instead of parcels, write the sections with `plss` and pass that file as the footprint; parcels inside the sections come back at 0 ft. Each row gives `parcel_acres` (the parcel as drawn, which can run far outside the footprint) and `acres_in_footprint` (the part inside, sampled on a grid); cite the second for "how much of the site". Polygons with no parcel number or owner are counted separately; they are not unowned (see [Honesty limits](#honesty-limits)).

6. **`route`** lists every parcel a route centreline crosses, or passes within `--within-ft` (default half the width plus 50 ft), in station order along the line. Each row gives `crossing_ft` (centreline length inside the parcel), `acres_in_corridor` (a `--width-ft` corridor centred on the line), `dist_ft` (0 when crossed), the owner of record with its source and vintage, the owner kind (person or family, company, public body, utility) and the co-ownership flags `lots` uses. The route is split by TIGERweb county lines; each registered parish is read and every other stretch is reported as a gap with its length. `--parcels-file` takes your own parcels instead. `--out` writes the corridor as a footprint for `homes`, `receptors` or `canvass-lists build`.
   - The centreline is densified (every 10 ft, or a twentieth of the width) and each parcel is measured against those points. Vertex-to-edge distance alone would miss a narrow lot under one long straight segment.
   - Use a line traced from the applicant's plats or alignment sheets. A line from the national BTS/EIA pipeline layers ("not intended to be viewed beyond 1:1,000,000 scale") is accepted only with `--coarse` and a corridor of 2,000 ft or more, and is labelled a search area.
   - Owner names and, with `--mail`, mailing addresses are private output. `bayou:canvass-lists route` turns the result into the landowner list, the letter draft and a shareable count summary.

## Co-ownership and title check

Use this when an applicant swears it owns land it asked to rezone, plat or permit, and something hints it may not own all of it: a sale by heirs, an "et als" owner beside the site, a lot list that doesn't match the map. The answer is always a **lead to check at the Clerk of Court, not a finding**. A parcel layer is not title, and a traced zone map is not a survey.

### The law, and what it does not reach

Read 2026-12-06 at legis.la.gov:
- **La. C.C. art. 805** ([LawPrint d=111001](https://legis.la.gov/legis/LawPrint.aspx?d=111001)): "A co-owner may freely lease, alienate, or encumber his share of the thing held in indivision. The consent of all the co-owners is required for the lease, alienation, or encumbrance of the entire thing held in indivision."
- **Art. 804** ([d=111000](https://legis.la.gov/legis/LawPrint.aspx?d=111000)): substantial alterations or improvements to the thing held in indivision need the consent of all the co-owners.
- **Art. 802** ([d=110998](https://legis.la.gov/legis/LawPrint.aspx?d=110998)): as against third persons, a co-owner may use and enjoy the thing as if sole owner.

None of these governs a rezoning application. What governs it is the parish's own form. St. Charles asks for a "notarized endorsement of all property owners" and a corporate resolution, and has the applicant swear "I/we swear to be the sole owner(s) of the property in this request". Quote the form the applicant signed. Art. 805 matters when the applicant later sells, leases or grants a servitude over the whole of co-owned land, and art. 804 when construction reaches it. The LawSearch form does not answer scripted posts for the Civil Code; find the `d=` id with a web search (`site:legis.la.gov "art. 805"`) and fetch `LawPrint.aspx?d=<id>`.

### Workflow

1. **The application.** Note who signed, in what capacity, and the date. List every lot or tract it names, and check the parish form for the sole-owner oath, the endorsement of all owners and the corporate resolution. A lot the applicant did not yet own on the signing date is its own point: check the deed date in `eclerks-land-index`.
2. **The zones as GeoJSON in lon/lat.** Use the ordinance's own exhibit if it is digital. Otherwise trace or register the applicant's map, and reproject to EPSG:4326. `overlap` refuses projected coordinates.
3. **`overlap --zones Z --pins <the applicant's parcels>`.** It prints the zone acreage, how much the applicant's parcels cover, what is left, and how much of the remainder lies in no parcel (roads, gaps in the layer). Then it lists every neighbour along the applicant's outer boundary with its acres inside the zones, the share of its own parcel that lies inside, the length of boundary it shares with the applicant, acres per 1,000 ft of that edge, and the mean depth in feet. Rows flagged "lot mostly inside the zones" or "in the zones but shares no edge" come first: a whole lot inside is the clearest case, and it can sit across a road from the applicant with no shared edge at all.
4. **Read the control before calling anything slop or a lead.** A strip along the boundary and a whole lot inside are different signals; this step is about strips. A uniform tax-map offset of 25 ft along a shared edge gives 0.57 ac per 1,000 ft; 50 ft gives 1.15. Compare each neighbour with the others on the same boundary. Slop spreads a similar thin depth along all of them. A lead is one neighbour standing well above the rest, as one continuous strip. In a 2026 St. Charles rezoning test case, one neighbouring tract had 18.4 ac in the zones along 13,926 ft (1.32 ac per 1,000 ft, about 58 ft deep). The next highest neighbour, a highway right-of-way, had 0.52; everyone else had 0.29 or less. So the strip was not uniform slop, though a first reading had called it registration error. That still did not make it a title gap. The roll's polygon for the applicant's adjoining tract was about 25 ac short of its deed acreage, so a tax-map error on that one line stayed the likelier reading until the deeds were read.
5. **If the applicant's map is vector, test against its own lines.** Pull the paths out of the PDF (PyMuPDF `get_drawings`), register them to the parcel layer, and check whether the map's own tract outline enters the neighbour. A traced zone can be blamed on the tracer; the applicant's own line cannot.
6. **`lots --subdivision "<NAME>" --parish <key>`** (St. Charles has the field) lists every lot of the old plantation or tract with owner, last transfer and flags. "ET ALS" and heirs or succession owners mark land that may be held in indivision. "2nd owner line" is weaker: often a spouse or a care-of agent. Old transfer dates on a heir strip next to a recent buyer are the pattern to follow up.
7. **Each map label's source instrument.** A tract labelled with an acreage ("393.36 ac") comes from a deed. When the roll's polygon is well short of the deed's acreage, a tax-map error is likelier than a missing heir. The deed's calls and any partition plat settle it.
8. **The Clerk's index** (`eclerks-land-index`, "Reading heir sales"): every sale by heirs into the applicant, "Succ. of" grantors, judgments of possession, partitions. List the acts to read with their instrument numbers. A judgment of possession or an opened succession shows the estate went through court; heirs who never appear as grantors are the holdouts to look for.

### Wording and privacy

- Write "the parish map draws about N ac of a tract the assessor lists under other owners inside the rezoning; the deed calls will show whose it is". Never write that the applicant swore falsely or committed fraud. That is an accusation of a crime, defamatory per se (see `references/organizer-legal-risk.md`, Kennedy).
- Heirs are private individuals. Keep their names in research notes and index tables only. In a memo, comment or hearing statement write "the heirs of the original purchasers (assessor roll)" and cite instrument numbers. The corporate applicant and its signer, who put their names in the record, can be named.
- The roll trails the conveyance record. An "et als" owner on the roll may already have sold, and a sale shown on the roll may predate a later heir buyout. Date every owner statement by its source.

## Zoning is not occupancy

On the river corridor, homes often stand on land zoned or planned industrial; the older communities predate the zoning. List (b) alone understates exposure. Take the St. James test case, the NuStar parcel at 30.03, −90.85:
- **68 assessor-coded homes** lie within 0.25 mi of the parcel line.
- The nearest residential land-use area is **0.49 mi** away, and the nearest parcel inside one is 0.59 mi away.

Always report list (a), and say what it is built from:
- **St. Charles** publishes no building-use code, so "likely dwelling" means a non-demolished footprint under 6,000 sq ft. Two kinds of owner are excluded: exempt public owners (parish, school board, port, fire, drainage, highways, hospital, cemeteries) and the footprint owner itself. Exempt housing authorities, churches and individuals stay in. The count still catches some sheds and small shops.
- **Ascension** address points leave about a quarter of `USETYPE` blank, so its count is a floor.

## Source authority and vintage

Every row carries `source_url`, `authority` and a vintage line. Report them with the fact.

| Parish | Owner source | Authority | Currency |
|---|---|---|---|
| St. Charles | `maps.scpgis.com` Planning/0 | parish | edited daily (`last_edited_date` = today on 2026-10-16) |
| Ascension | Westwood `Ascension_Parish_Tax_Parcels` | consultant-copy | **2016** (`LAST_REVIS` max 2016-02) |
| St. James | `gisviewer.stjamesla.com` AssInfo/3 | parish | 322 transfers recorded in the last 12 months |
| Vermilion | ArcGIS Online `Parish_Parcels__All_` (consultant account) | consultant-copy | **tax year 2025**; Regrid refresh 2025-04-29, latest sale 2025-04-04 (checked 2026-12-05) |

**Ascension:**
- The parcel geometry (`LiveParcelsView`) and zoning are current parish layers. The owner is not.
- The parish's own owner layer at `geo.apgov.us` was down when this was built. The script tries it first and falls back with a note.
- Treat any Ascension owner name as "owner as of 2016". Before citing it, confirm the project parcel on Beacon using the printed `assessor:` link. Beacon blocks scripts, so open it with `anthropic-skills:chrome-browser`, or request the assessment roll through `la-public-records-request`. Check only the parcels you will cite; Beacon is not for bulk lookups.

**Vermilion** (added 2026-12-05):
- The only scriptable parcel layer is an engineering consultant's ArcGIS Online copy: Regrid's parcel schema joined to the Vermilion assessor's fields. It holds Lafayette too, and the registry's `base_where` fences every query to Vermilion. Owners are as of the 2025 tax roll, so every owner row prints a STALE line. Sales after April 2025 are missing.
- The Assessor's own search is actDataScout, linked from vermilionassessor.org. It returns 403 to scripts. Confirm each owner you will cite there with `anthropic-skills:chrome-browser`, or at the Clerk of Court.
- One assessment can be enormous. Exxon's R7171800 is a 108,826.9-acre legal description drawn as 180 polygons, and the Starbase CUP coordinates fall inside it. `at` there returns the whole holding. Don't use it as a site footprint. Frame the site from the permit's plats, or from its sections with `plss`.
- About 11,000 marsh polygons have no parcel number or owner. In T17S R1E Sections 14 and 23, twelve of them touch the sections and cover about 108 of the 918 acres inside (Exxon's assessment covers about 791). Treat them as unresolved, not unowned: check `bayou:la-state-lands`, then actDataScout or the Clerk.
- No zoning or structures layer exists, so `receptors` returns empty lists with a note. The parcel `use_code` (for example `RI`, `MH`, `AV`) is printed by `at`. Its meanings are the assessor's and were not verified here, so don't count homes from it without saying so.
- `plss_centroid` is the section that contains the parcel's centre, not every section it touches. Use `plss` plus `adjoining` to find parcels in a section.

**Zoning:**
- **St. Charles:** the parcel layer's own `zoning` attribute is often blank or stale. The script reads the zoning polygon layer and reports every district intersecting the parcel, with the share of the parcel each district covers.
- **St. James publishes no parish zoning.** The registry carries two layers:
  - Gramercy's municipal zoning;
  - an `unofficial` land-use map. It was posted by an ArcGIS Online user and has no stated provenance, so do not cite it as zoning. Cite the parish land-use plan itself, or ask Planning.

Run `health` at the start of a session that depends on these layers. Layers move without notice, and the Ascension Web Adaptor reports an outage as an HTML page with HTTP 200, which the script treats as down.

## Privacy rule

`at`, `address` and `parcel` print the owner and mailing address of whatever parcel they hit. On a home, that is a resident's name; treat it as household-only output, just like `--private`.

`adjoining` prints owner names, because a notice check needs them; mailing addresses appear only with `--mail`. Keep individual owners' names in research notes. In a comment or hearing request, write "four privately held tracts in Section 23 adjoin the site". Name an individual only if they have already put their own name in the record, for example by filing a comment or a request for notice.

`route` prints the owner of every tract on the line, and their mailing address with `--mail`. Most are private people, many of them heirs. Keep the output in a private folder (`canvass-lists route` refuses git work trees) and write "the route crosses about 40 privately held tracts" in anything public.

`homes` prints the address of every home within the radius, one row per door, nearest first. That
output is for organizers and households only. `bayou:canvass-lists` builds the walk and mailing lists
from it and carries the handling rules. Owner names appear only with `--owner-names`, and owners'
mailing addresses only with `--owner-mail`. Some doors are set aside as workplaces rather than homes:
- a door in an industrial district whose owner is a company, a public body or unknown (a person-owned
  door there stays, because fenceline homes in industrial zoning are the ones to reach);
- a business-owned door in a commercial district;
- a utility-, railroad- or pipeline-owned door;
- an address point with neither a building nor a parcel under it (highway and right-of-way addresses).

They are listed under `set_aside`, with the reason and the district, for review.

By default `receptors` returns counts, distance bands and distances only, with no names or addresses. `--private` adds the address and owner of the nearest homes, **for the household's own use** (for example, `household-exposure` confirming that its own home is the 135 ft one). Never put resident names or home addresses into campaign outputs (`nextdoor-campaign`, `ej-meme`, `kit-dissemination`, public comments): write "a home 135 ft from the fenceline", not the family's name. Corporate owners of industrial parcels are public-interest facts and can be named.

## Honesty limits

- **Assessor data is not title.** The owner of record is whoever the assessor bills, sometimes care of a tax agent such as "RYAN, LLC - C/O". The conveyance record (book, page, instrument) is at the Clerk of Court. St. James prints book/page; cite the instrument from the Clerk's index, not from GIS.
- **A parcel layer is not a survey.** Tax-map lines can be off by tens of feet, and distances under about 50 ft are within that error. Say "about".
- **An absent structure is not proof that nobody lives there.** Footprint layers lag new construction and miss trailers. Address-point use codes are incomplete. A community with no residential zoning can still be full of homes.
- **Acreage** is computed from the GIS polygon and will not match the assessor's deeded acreage.
- **`overlap` measures the layer against your zones, not title.** Its areas come from horizontal scanlines (`--step-ft`, default 3 ft, exact along each line), and its shared edge is the applicant's outer boundary within `--edge-ft` (default 30 ft) of each neighbour. A strip a few tens of feet deep is within the error of either the tax map or a traced zone. Only the comparison across neighbours, and then the deeds, turn it into anything.
- **No parcel is not no owner.** In Vermilion, polygons with no parcel number or owner are listed by `adjoining` as "ownerless polygons". They are gaps in the copy, not unowned land. Lakes, bays and navigable bayous are usually unparcelled state water bottoms, and WMAs may be state land. Check them with `bayou:la-state-lands at <lat> <lon>`. For a Class VI AoR, `la-state-lands overlap` splits the acreage into state-claimed, CCS-agreement and other land, and the other land is what this skill resolves to owners.
- **The Ascension parcel numbers** in the 2016 owner copy that are missing from the current layer (because of splits or renumbering) keep their 2016 shape. The footprint output says so when it happens.

## Adding a parish

Registry stubs exist for St. John, Iberville, East Baton Rouge, West Baton Rouge, Calcasieu, Plaquemines and Cameron. To fill one:

1. **Find the viewer's layers.**
   - **ArcGIS Online:** `https://www.arcgis.com/sharing/rest/search?q=<parish> parcels&f=json`, plus the same with "zoning". Prefer items owned by the parish's own org. Note who owns each layer; it decides the `authority` value.
   - **Geocortex or Web AppBuilder viewer:** the `app=<id>` in the viewer URL is an item. Read `https://www.arcgis.com/sharing/rest/content/items/<id>/data?f=json` to get the web map id, then read that map's `/data` for `operationalLayers[].url`. This is how the St. Charles layers were found.
   - **Custom viewer:** fetch the page's JavaScript bundles and search them for `rest/services`. This is how the St. James layers were found, in `scripts/global.js`.
2. **Probe each layer.** `<layer>?f=json` gives the fields and `maxRecordCount`. `query?where=1=1&returnCountOnly=true` gives the record count. A point query with `outFields=*` on a known plant parcel shows the field contents.
3. **Test currency, not just the edit date.** Republishing resets `dataLastEditDate`. Count transfers dated in the last 12 months, or compare owners on a sample of parcels against a second source.
4. **Add the entry** to `parishes.json`: field map, residential rules, authority, `max_records`, `vintage_check`. If the layer holds more than one parish, set `base_where` (Vermilion: `county = 'vermilion'`); every query is fenced by it. Set `stale` when the owner data is a dated snapshot, and `structures_gap` / `zoning_gap` when a layer is missing, so empty results print why. Set `status: "verified"`, then run `health <key>` and `at` on a known parcel. For `homes` (one row per door, used by `canvass-lists`), also set:
   - on a structures layer: `address_field`, `pin_field`, `city_field`, `zip_field`, whichever it has;
   - on an address-point layer separate from the structures: `doors: true`, `full_field`, `base_where`
     (drop retired points), `unit_type_field` with `res_unit_types` and `nonres_unit_types` (the layer's
     own codes for homes and for businesses or meters), `unit_field`, `city_field`, `zip_field`, `pin_field`,
     and `city_aliases` for abbreviated community codes;
   - on a zoning layer: `industrial_codes` and `commercial_codes`, the layer's own district codes, read
     from its distinct values. Without them `homes` doesn't set workplaces aside, and says so in a note.
     Leave out codes with more than one meaning (Ascension's `C` is used for both commercial and
     Conservation).
5. If no public layer exists, use the assessor's own site: open a known parcel with `anthropic-skills:chrome-browser` to check what it shows. Fall back to a public-records request for the parcel shapefile and assessment roll (`la-public-records-request`).
