---
name: la-class-vi
description: "Use for Louisiana Class VI CO2 sequestration wells and Class V stratigraphic test wells: application status, permits, wells near a place, evidence of pending well locations, and testing points against an area of review or plume."
argument-hint: "[operator or project name] [parish]"
allowed-tools: Bash, AskUserQuestion
metadata:
  freshness-cadence: "quarterly"
  freshness-watch: "Class VI program status (primacy, litigation, moratoria; EO JML 25-119 suspending new applications, and any later order); DCE injection-control pages; SONRIS Class VI queries; BLM PLSS CadNSDI MapServer layers 1-2 (aor_figure.py overlay); DCE Class V table layout and site-ID list, DCE Class V Permit Status PDF, SONRIS GIS DNRSvc/OC layer 0 (CLASSIFICATION, WELL_CLASS_TYPE_CODE 30/33) and DNRSvc/OCM layers 0, 6, 16, 32 (locate_wells.py)"
---

# Louisiana Class VI / Carbon Sequestration Tracker

Louisiana took UIC Class VI primacy from EPA in **early 2024**, making the state (not EPA
Region 6) the permitting authority for CO2 injection/carbon-sequestration wells. This
skill tracks that program's status — who's applied, what's been issued, what's pending or
paused. The DCE tracking page (Step 1) is CAPTCHA-free, so the skill works with no
`bayou:sonris-session` established. The SONRIS report in Step 2 is used only when a session exists. It's the natural first stop for any CCS project (like the High West/Spoonbill
case) before pulling individual documents via `bayou:sonris-doc-search`.

> **The 2025 executive order stops new applications, not pending ones (read in full, verified
> 2026-12-28).** Executive Order JML 25-119 (Oct. 15, 2025) tells the Department to "suspend review
> of any new Class VI applications to construct that are submitted to it after the effective date of
> this order, unless directed otherwise" (§ 1). It sets no end date. **Don't write that Class VI
> review is paused:** applications already on file go on, and § 2 had the Department re-rank them.
> - § 7: the Department must document local governments' concerns in writing and show how it
>   considered them. Cite it in a resolution or a parish letter.
> - § 10: draft permits, project summaries and final permits go on the Department's website.
> - No later order changing it was on the governor's list on 2026-12-28 (newest: JML 26-121). A letter
>   directing "otherwise" would not show there, so ask the Department.
>
> **Permits issued (checked 2026-08-15, not re-checked since):** two, **Hackberry (Cameron Parish)**
> and **Strategic Biofuels Green Fuels (Caldwell Parish, issued June 2026)**. Re-verify both the count
> and the order with a fresh fetch of the sources below; the governor's order list
> (`gov.louisiana.gov/news?cat=11`) needs a browser, and its search box matches titles only.

## Step 1 — DCE Class VI / Class V tracking page

```bash
curl -s "https://www.dce.louisiana.gov/page/class-vi-permits-and-applications" \
  -H "User-Agent: bayou-la-class-vi/1.0 (public-records research)" 2>/dev/null
```

Confirmed CAPTCHA-free 2026-08-15 (returns real content, no reCAPTCHA). This page's own
"Page Last Updated" stamp is the authoritative freshness signal — read and report it, and
treat the page as stale rather than current if that date is old relative to the request.
It carries two distinct tables worth pulling separately:
- **Class V stratigraphic test wells** associated with potential Class VI projects — the
  early-stage wells (like Lapis's Simoneaux Strat Well, serial `976229`, St. Charles
  Parish) that usually precede an actual Class VI application. Columns: project name,
  operator, parish, well serial number, status (Issued / Pending / Withdrawn / Permit
  Expired).
- **Class VI applications** themselves, with the current confidentiality/redaction
  caveats the page states directly — read those caveats and pass them through rather than
  presenting the table as more complete than the source claims it is.

The HTML content on this page changes; extract with a plain-text read (WebFetch or a
`python3 -c` HTML strip) rather than assuming a fixed table structure survives across
requests.

A **pending** Class V row often shows `--` for its serial. The state has published no location for
it, so a check limited to named operators, or to wells with serials, misses it. Step 6 lists those
rows for an area and looks for where they are. DCE also posts a dated status list as a PDF,
`https://www.dce.louisiana.gov/assets/OPC-ClassVI/Louisiana-Class-V-Permit-Status.pdf`
(last modified 2026-03-18 when checked 2026-12-15). WebFetch cannot read its text: save it and use
`pdftotext -layout`.

## Step 2 — SONRIS's own Class VI applications report

```bash
node ~/.claude/plugins/bayou/skills/sonris-session/sonris_get.js \
  --url "https://sonlite.dnr.state.la.us/ords/r/sonris_pub/ucm_customsearches/class-vi-applications?p10_full_screen=1" \
  --throttle 2500
```

This app (`ucm_customsearches`, not `document_access`) returned real content without a session
cookie on 2026-08-15. It is still on `sonlite.dnr.state.la.us`, though, where SONRIS blocks by IP
address. A cookie-less `curl` there is the kind of request that preceded the 2026-11-23 block, and
it skips the block marker and request cap in `sonris_get.js`. So fetch it only through
`sonris_get.js`. That needs a saved session (`sonris_session.js --check`). Without one, skip this
step, report Step 1 alone, and say the SONRIS report wasn't checked. If `sonris_get.js` exits 5 or
6, stop SONRIS traffic as `bayou:sonris-session` describes.

This is the direct SONRIS-side view (may include fields/detail the DCE page summarizes
away) — cross-reference the two rather than treating either as sufficient alone.

## Step 3 — cross-check EPA UIC and Federal Register

- `bayou:epa-echo-search` — SDWA/UIC compliance history if the project also shows up in
  EPA's own tracking (less likely post-primacy, but worth checking for the transition
  period record).
- `bayou:ldh-drinking-water` — public-supply wells near the site (CVI-008): `near --aor aor.geojson`
  lists wells inside the AoR and wells whose SWAP default 1-mile protection area reaches it;
  `near <lat> <lon>` on each injection well. Set each well against the lowermost USDW the
  application names; LDH has no screen depth, so get it from the system's SWAP assessment or
  DCE water-well records.
- `bayou:federal-register-search` — search `conditions[term]=Class VI Louisiana` or the
  specific operator/project name, agencies `environmental-protection-agency`, to catch any
  federal notices (e.g. residual EPA actions from before primacy transferred, or
  UIC-program-related rulemaking).

## Step 4 — operator/project-specific detail

Once a project of interest is identified from Steps 1-2, resolve its full document set
via `bayou:sonris-operator-lookup` → `bayou:sonris-doc-search` (this does need a session)
for the actual application/order/permit PDFs, not just the tracking-table summary.

Parish action on a project (a moratorium, zoning for injection wells or high-impact uses, a
pore-space or surface lease of parish land, a cooperative endeavor) is on council and P&Z agendas:
`bayou:parish-council-agendas alerts <parish> --term "class vi|carbon (capture|sequestration)|injection well|pore space" --category custom`.
It covers seven parishes, so a project elsewhere needs the parish's own site.
To get a police jury, council or school board on record, use `bayou:model-resolution`. It drafts a
non-binding resolution and tracks the parishes that have passed one. It drafts no moratorium:
Livingston's was enjoined as preempted by the state's injection-control program.

Pore-space control on state land and water bottoms (question CVI-002) is in `bayou:la-state-lands`.
`overlap <aor.geojson>` (or `--point <lat> <lon> --radius M`) gives the AoR or pressure-front
acres in each CCS operating agreement, naming the operator and its SMEB resolution. It also gives
the acres on state-claimed bottoms or state land outside every agreement, under state mineral
leases, and in neither, where `parish-assessor-gis` finds the private owners. A new agreement for
state acreage needs a two-thirds SMEB vote after a public hearing in each affected parish
(R.S. 30:209(4)(e)). `la-state-lands smeb` shows whether one is on this month's agenda.

## Step 5 — AoR, pressure front or plume as GeoJSON, from the application's figure

Applications give the area of review only as a map figure: the final-AoR map in the modeling
section (often repeated as the AoR map in Section 3 or an appendix), plus multi-year plume and
pressure-front figures. Neither DCE nor SONRIS publishes the polygon. `aor_figure.py` traces one
outline from the figure and georeferences it from what the figure prints, so the `aor.geojson`
inputs above (`ldh-drinking-water near --aor`, `la-state-lands overlap`) can come from the
application itself and not from a circle of equal area.

```bash
A=~/.claude/plugins/bayou/skills/la-class-vi/aor_figure.py
pdfimages -png -f <page> -l <page> application.pdf fig          # embedded raster at native resolution
uv run -q --no-project --script $A digitize fig-000.png \
  --anchor <px> <py> <lat> <lon> --scale <px at 0> <px at N> <N> --units mi \
  --color <R,G,B> [--color <R,G,B>] --crop <map frame x0,y0,x1,y1> --debug mask.png \
  --label "final AoR" --out aor.geojson
uv run -q --no-project --script $A overlay fig-000.png aor.geojson --out check.png
uv run -q --no-project --script $A points aor.geojson wells.csv     # or GeoJSON / ArcGIS JSON points
```

- **Anchor:** a point the figure labels with coordinates, usually the injection well (its
  coordinates are also in the application's well tables). Measure the pixel of the symbol's
  centre on the extracted image. A second labelled point (`--anchor` twice) fits scale and
  rotation and reports how far the scale bar disagrees.
- **Scale:** the pixel columns of two scale-bar ticks and the distance between them. Read them
  off the image; a printed ratio scale is no help once the figure is resized onto a page.
- **CRS:** the figure's stated projection, as an EPSG code (`--crs`; default 32615, UTM 15N).
  The script assumes the map is north-up in that projection.
- **Colour:** sample the line's RGB from the image. When the AoR and the critical pressure front
  share an edge, one is drawn over the other and neither colour is continuous: pass both with
  `--color`. `--crop` to the map frame keeps the legend swatches out. If the outline won't close,
  `--debug` shows the gap; raise `--close` or add `--exclude` boxes for labels.
- **Check before use:** `overlay` draws BLM PLSS township and section lines on the figure.
  They should sit on the figure's own grid. If they don't, the anchor or scale is wrong, or the
  figure isn't north-up. Say which check was done when reporting a result.
- **Report as:** inside/outside and distance to the edge, with the figure's page, the
  application's revision date, and these limits: the polygon was traced from a figure (outer edge
  of the drawn line); the AoR is modeled and is re-evaluated at least every 5 years
  (40 CFR 146.84(e)); and the injection zone is at depth, so for a well near the edge, compare its
  total depth with the injection and confining zones before drawing conclusions.

Test: `uv run -q --no-project --with numpy,pillow,pyproj,scipy,scikit-image python -m unittest discover -s skills/la-class-vi/tests`
(synthetic figure; no network).

## Step 6 — Storage wells near a place, including pending wells with no location

Run this step for "is any CCS project near X" and for "is there another reason for this work here",
whoever the operator is. `locate_wells.py` is stdlib Python. It reads the DCE page and the public
SONRIS ArcGIS services at `sonris-gis.dnr.la.gov` (no CAPTCHA, through curl, because the server
refuses Python's default client). It never touches `sonlite`.

```bash
L=~/.claude/plugins/bayou/skills/la-class-vi/locate_wells.py
python3 -I $L area --near <lat> <lon> --radius-mi 8 --out area.json     # or --bbox W S E N; --parish to add one
python3 -I $L locate --name "<distinctive part of well name>" --operator "<operator as the DCE table gives it>" \
  [--points mywells.csv] [--footprint footprint.geojson] [--radius-m 500] --out evidence/
```

**`area`** merges the DCE Class V table with every strat-test (type 30) and Class VI (type 33) well
SONRIS maps in the area. Each row is one of:
- `located`: has a serial, and SONRIS puts it inside the area, with the distance.
- `UNLOCATED (no serial)`: a row in a parish the area touches, with no public location. This means
  unknown, not absent. Run `locate` on each one.
- `serial not in GIS layer`: has a serial, but the GIS layer doesn't have it yet.
- `in SONRIS, not on DCE Class V table`: the table is behind or incomplete.

Parishes come from the wells SONRIS maps in the area. The DCE and SONRIS spellings of parish
names are matched for you. The Class VI applications table is a SONRIS page, so `area` lists only
its site IDs; use Step 2 for those.

**`locate`** collects evidence from state sources first:
1. SONRIS strat-test and Class VI wells by well name and by operator.
2. OCM Fastlands (layer 32) whose `NAME` contains the operator's stem word, and OCM permit lines
   (layer 6) whose `COMPANY` does, as a whole word. Most fastland names are places, but one can be the
   developer. On 2026-12-15 a fastland named "OnStream" (St. Charles, dated 2025-02-26) was the only
   state record naming the operator of a pending, no-serial well near where a tracker placed it. The
   record names a company and places no well. Set `--stem` when the derived word is generic; past 10
   hits the fastlands are listed without the step 3 checks.
3. At each candidate: the fastland it sits in, and the coastal use permits OCM maps within
   `--radius-m`.
4. Distance and inside/outside against your wells (`--points`, CSV `label,lat,lon` or GeoJSON or
   ArcGIS JSON) and footprint polygons (`--footprint`).

**Third-party trackers.** CarbonStorage.io project pages sometimes show a pending well's
coordinates, its permit date and a lease polygon. Its terms of service forbid robots and any
automatic access, so neither the script nor Claude fetches the site, not even through the browser
tools. Ask the user to open the project page in their own browser and read off the latitude,
longitude and permit date, and to save the lease GeoJSON if one is offered. Pass these with
`--point LAT LON --point-source "CarbonStorage.io <project page>, read <date>" [--lease lease.geojson]`.
They stay labelled *third-party, unverified* in every output. Report any conflict with the state:
for example, a tracker permit date for a well DCE still lists as "Pending".

**Then:**
- **Tract and owner:** `python3 -I ~/.claude/plugins/bayou/skills/parish-assessor-gis/parcels.py at <lat> <lon>`,
  for parishes that skill covers. Look the parcel up at the point, not by name.
- **Coastal permits found near the point:** in St. Charles, `scp-civics:scp-coastal-zone permit <P-number>`
  (outside St. Charles, `bayou:sonris-doc-search` with a session).
- **Plat, target depth and schedule:** these are in the application, which isn't posted for a
  row whose Permit Documents column is `--`. Draft a request to `injection-mining@la.gov` for the
  user to send.

**What doesn't work:**
- The DCE location map, PNG or PDF, is a raster. Georeferenced on 2026-12-15, its St. Charles dot
  was a different, issued well. Don't use it to locate a well.
- A parcel owner search for the landowner in the well's name can return nothing, because the land
  may have changed hands.
- No coastal permit near the point doesn't mean no project. Work on a fastland may need no permit.

**Caveat:** a test well near a plugging, a permit or a rezoning is not evidence of why that work is
happening. Report the distance and the sources. Don't state a motive the records don't show.

Test: `python3 -B -m unittest discover -s skills/la-class-vi/tests -p 'test_locate*'` (invented
fixtures; no network).

## Presenting results

1. **Program status headline**: primacy date, whether EO JML 25-119's suspension of **new**
   applications still stands and which side of Oct. 15, 2025 the project's application falls on
   (re-verified, not assumed from this file's notes), count of issued permits.
2. **Table**: Project | Operator | Parish | Well Serial (if any) | Status | Source
   (DCE page / SONRIS report) — merge the two sources, flag any disagreement between them
   rather than silently picking one.
3. If the user's project of interest isn't in either table, say so plainly — it may be too
   early-stage to have a public tracking entry yet, which is itself a data point (contrast
   against `bayou:sonris-doc-search`, which may show application documents filed before a
   project reaches this tracker).
4. For an area (Step 6): list unlocated rows separately, and give the source of each location
   (state or third-party) and every source marked NOT CHECKED.

### Citation format

> Louisiana Class VI/Class V tracking, source: [DCE Class VI Permits and Applications](https://www.dce.louisiana.gov/page/class-vi-permits-and-applications)
> (page last updated <date from page>, retrieved 2026-08-15) and
> [SONRIS Class VI Applications report](https://sonlite.dnr.state.la.us/ords/r/sonris_pub/ucm_customsearches/class-vi-applications?p10_full_screen=1)
> (retrieved 2026-08-15).

$ARGUMENTS
