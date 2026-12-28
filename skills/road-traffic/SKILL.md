---
name: road-traffic
description: "Use for how many vehicles and trucks a day pass a home, school, plant gate or any lat/lon, or to check a permit application's truck-traffic claims: AADT, single-unit and combination truck counts, road class, route ID and distance for each nearby road, from FHWA's HPMS 2024 layer."
argument-hint: <lat> <lon> [--radius-m 500] [--classes 1,2,3] [--json]
allowed-tools: Bash, AskUserQuestion
metadata:
  freshness-cadence: "semiannual"
  freshness-watch: "HPMS_National_2024_FullJoin_FHWA service name and field names on services.arcgis.com; a newer national layer; whether geo.dot.gov's Hosted/HPMS_FULL_<ST>_<year> layers answer; an FHWA definition of the AADT_VT codes A and B"
  freshness-sources: "FHWA HPMS national layer | annual | data year 2024 | 2027-11; HPMS Field Manual | irregular | December 2016 | -"
  freshness-verified: "2026-12-26"
---

# Road traffic near a point

Lists the roads around a point, nearest first, with their traffic from the Federal Highway
Administration's Highway Performance Monitoring System (HPMS). States report these figures to FHWA
every year. No key is needed; the script needs only Python and `curl`.

If you have a name or address and no coordinates, get them first with `bayou:facility-coordinates`
or `bayou:geo-distance`. For a plant, use the gate and not the centre of the site: a large site's
centre can be more than 500 m from the road its trucks use.

## Run

```bash
T="${CLAUDE_PLUGIN_ROOT}/skills/road-traffic/traffic.py"
python3 -I "$T" 29.999 -90.412                       # every road within 500 m
python3 -I "$T" 29.885 -93.94 --radius-m 2000 --classes 1,2,3   # major roads within 2 km
python3 -I "$T" 29.999 -90.412 --json                # every field, for further work
```

- The radius is at most 5,000 m. For a wide radius in a city, add `--classes`; the server filters by it.
- Classes: 1 Interstate, 2 other freeway, 3 other principal arterial, 4 minor arterial, 5 major
  collector, 6 minor collector, 7 local.
- Each route gets one row (separate rows if its records differ in facility type). The counts come from
  its nearest segment, and a range is shown when the count changes along the route within the radius.
- Distance is from the point to the road's mapped line, not to the edge of the pavement.
- Exit 5 means the source failed or its paging could not be trusted. Report that; it is not "no roads".

## What the numbers mean

- **AADT is annual average daily traffic**, a yearly average. It is not a count for a given day or
  hour and says nothing about rush hour, turnarounds or night traffic. Always give the data year.
- **The data year isn't always the year of the count.** FHWA lets states count major roads every three
  years and others every six, and adjust older counts to the current year (Field Manual, Item 21).
- **Direction.** On a two-way road the count is both directions together. On a one-way road or ramp it
  is one direction. A divided highway may appear as two one-way roads. Check the `direction` line
  before adding or comparing.
- **"Single-unit" includes buses.** Combination trucks are tractor-trailers. "Cars and other light
  vehicles" is AADT minus both, and appears only when both truck counts exist.
- **"Not counted" means no figure in the source**, never zero. Say "not counted". A printed 0 is a
  reported 0.
- **Ramps are listed apart.** Some carry the adjoining freeway's count: one Dallas ramp shows 161,204.
  Do not quote a ramp without checking it against the freeway beside it.
- **Possible estimates.** Louisiana gives many local streets identical figures (several in Norco show
  55 vehicles, 4 single-unit, 3 combination). The script flags routes that share exact figures. Do not
  call a flagged figure a count; call it "the state's reported figure, which may be an estimate".
- **`AADT_VT`** is a state-supplied code, A or B in Louisiana and Texas. FHWA's 2016 manual leaves it to
  the states, so its meaning is unconfirmed. Most Louisiana local streets near downtown Baton Rouge
  carry B. Do not translate it.

## Coverage in Louisiana and Texas (checked 2026-12-26)

- Louisiana: most roads have AADT and truck figures, local streets included.
- Texas: classes 1 to 5 almost always have AADT, but many have no truck counts. Local streets mostly
  have no count at all.
- Texas records checked had a route ID and no road name. Match the ID or the distance to a map before
  naming the road.

## Checking a truck claim in a permit application

1. Run the script at the gate the application names, then along the haul route.
2. Put the application's figure on the same footing. Counts are vehicles passing, so 100 trucks
   arriving and leaving add 200 passes. Check whether the application's "trips" are one-way.
3. Compare the added passes with the combination-truck count, not only with AADT. An increase that is
   small beside all vehicles can be large beside existing trucks.
4. The figures describe existing traffic in the data year. They do not include a proposed project's
   trucks, and cannot show how many trucks a particular plant generates.
5. If the application gives its own AADT, compare the segment, the year and the direction before calling
   it wrong. If trucks are "not counted", ask the state DOT for its classification counts.

## Reporting

Give the road (name or route ID), distance, AADT, both truck counts, data year and direction, with the
"yearly average" caveat. Cite "FHWA, Highway Performance Monitoring System, 2024 national layer" and the
layer URL the script prints.

## Source notes

- Layer: `https://services.arcgis.com/xOi1kZaI0eWDREZv/arcgis/rest/services/HPMS_National_2024_FullJoin_FHWA/FeatureServer/0`,
  2,000 records a page. The script reads until the server has no more and stops with an error if a
  segment repeats or a page comes back empty.
- Do not filter by AADT on the server over a wide area: a 25 km box around Houston timed out, and so did
  statewide Texas statistics. Filter by class, then by AADT locally.
- `geo.dot.gov` lists `Hosted/HPMS_FULL_<ST>_<year>`, but Louisiana and Texas 2023 to 2025 all answered
  "The connection attempt failed" (code 500) on 2026-12-26. The server itself answered, so the fault is
  behind it, not local.
- FHWA's Field Manual (December 2016) defines the fields. fhwa.dot.gov returned a 500 to `curl` on
  2026-12-26; the Wayback Machine has a copy.

## Tests

`python3 -B -m unittest discover -s skills/road-traffic/tests` runs offline.

$ARGUMENTS
