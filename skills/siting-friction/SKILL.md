---
name: siting-friction
description: "Use to ask which candidate site a developer would pick if speed matters, or where the public decision points are at each: ranks sites by the regulatory critical path across federal, state, parish and litigation gates."
argument-hint: <footprint.geojson ...> | rank <gates.csv> | corps <footprint.geojson ...>
allowed-tools: Bash, Read, Write, Skill, WebSearch
metadata:
  freshness-cadence: "annual"
  freshness-watch: "ORM-Public orm-public-api permits/search (bbox ignored; malformed JSON past the last page; properties daNumber, vtype, jdType, displayDate, projectName); the gate catalogue's legal sources (see references/gates.md); the skills it calls: federal-nexus screen, scp-civics scp-coastal-zone site, scp-decisions"
  freshness-verified: "2026-12-22"
---

# Siting friction

Developers of data centers and plants pick sites for speed. This skill estimates which candidate
site clears its approvals first, and why. It is a screening estimate, not a permitting schedule.

```bash
S="${CLAUDE_PLUGIN_ROOT}/skills/siting-friction"
python3 -I "$S/corps_near.py" a.geojson b.geojson [--district MVN] [--radius-m 1500] [--refresh]
python3 -I "$S/rank.py" gates.csv --title "..." [--out RANKING.md]
```

## Why critical path, not points

Approvals run in parallel tracks, and a site is as fast as its slowest chain of dependent gates.
A rezoning that must pass before an air permit is filed adds to it; a Corps permit running
alongside does not. Adding points per gate double-counts parallel work and looks more precise
than duration evidence allows. So `rank.py` finds the longest path through each site's gate
graph, ranks on it, and breaks ties on the opposed-case path and then on the number of
discretionary gates.

Rank each **project type** separately. A grid-fed data center and one with its own gas plant
need different gates (state-concern coastal permit, PSD, often M-2 zoning), and the order can
flip between them.

## Steps

1. **Footprints.** One GeoJSON polygon per candidate site (WGS84), covering the land a project
   would use. For listings, use the listed parcels; for zoned land, the zoning polygon clipped
   to owners. The parish assessor layer (`bayou:parish-assessor-gis`) or the parish GIS gives
   parcels.
2. **Federal facts.** For each footprint:
   - `bayou:federal-nexus screen --footprint` for levees and channels (Section 408 handles).
   - `corps_near.py` for Corps actions near the footprint. For every JD, read its basis form
     (`bayou:usace-408-permits` has the browser recipe, since the Corps site blocks curl). Get the
     review area, the acreage of each feature, and whether it is Section 10, 404 or neither. Then
     place the review-area centre on a parcel before saying the JD covers the site: an action's
     ORM point and its review area can sit on different lots.
   - Flood zone and NWI share (`bayou:fema-flood`, or the parish layers). NWI overstates
     wetland; a JD outranks it.
3. **State facts.**
   - **Coastal zone.** The footprint test (in St. Charles, `scp-civics:scp-coastal-zone site --geojson`). Local or state concern from R.S. 49:214.25; energy facilities are state concern.
   - **Air.** Attainment status for the parish (EPA Green Book, plus any pending designation letter).
   - **Utility.** Which utility serves each site, and whether the LPSC path differs between them.
4. **Parish facts.**
   - **Zoning.** Current zoning against the use, buffers measured from the zoning layer, and use-specific ordinances.
   - **Council record.** In St. Charles, `scp-civics:scp-decisions` for the Council's record on comparable rezonings and each district member's votes.
5. **Community and litigation.**
   - **Live suits and challenge windows** become gates of their own (`bayou:decision-clock` for the dates).
   - **Contest levels.** Everything else sets each gate's `contest` level, on the evidence rules in `references/gates.md`.
6. **Gates CSV.** One row per gate per site per project type (`archetype`). Use `*` for a row that
   applies to every project type, and `site` `*` for a gate that is common to every site. Put
   the source in `evidence`, or "rule of thumb". Columns and meanings are in `rank.py --help`.
   The catalogue and default ranges are in `references/gates.md`.
7. **Rank.**
   - `rank.py gates.csv --out RANKING.md`.
   - Report the ranking per project type, the slowest chain at each site, and the conditional gates (what a design choice would add).
   - Report the common-mode gates. If one of them, often the power supply, is longer than every site's own path, say that it is the real critical path.

## Reading the result

- **Critical path (unopposed)** is the range from low and high durations. **If fought**
  stretches the high end of discretionary gates by contest level (1.25x med, 1.5x high).
  The factors are judgment: change them in `rank.py` if the record supports others.
- **Public hooks** counts gates where the public gets a comment period, hearing or appeal. For
  a campaign these are the decision points. Name them with their forum and deadline
  (`bayou:la-comment-calendar`, `bayou:decision-clock`).
- **Conditional gates** are listed, not counted. A Section 408 handle that exists only if the
  design takes river water is a design choice, not a site penalty.
- A site with no live federal handle can still be slow: zoning plus PSD in sequence often
  outruns a Corps permit.

## Rules

- Durations are rule-of-thumb unless sourced. Say which in every output, and never present the
  months as a schedule.
- Keep litigation that is not public, or that the user keeps internal, out of anything published.
  The CSV's evidence column is for the user's file.
- A JD, a listing or a zoning map says what exists, not what a developer will do. Write "would
  need", not "will need", for gates that depend on design.
