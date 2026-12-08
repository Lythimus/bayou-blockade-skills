---
name: ej-map
description: Environmental-justice choropleth maps for a ZIP code, a radius around a point, or a buffer around a site footprint — census tracts (or block groups) shaded by CDC/ATSDR EJI 2024 (overall, social, environmental, health, climate modules or any domain), CDC SVI 2022, EJScreen low-income or demographic index, or CEJST 2.0 thresholds exceeded, with TRI and GHGRP facilities sized by emissions and the proposed site starred; outputs social (1080×1080, 1080×1350) and print (6.5 in, 300 dpi PNG + PDF) maps, a CSV of every shaded value, and a MAP.md source note
allowed-tools: Bash, Read, AskUserQuestion
metadata:
  freshness-cadence: "semiannual"
  freshness-watch: "CDC EJI/SVI ArcGIS services; National Map basemap; TIGERweb ZCTA layer"
  freshness-sources: "CDC/ATSDR EJI | 2y | 2024 | 2027-01; CDC/ATSDR SVI | 2y | 2022 | 2026-12; Census tract boundaries | 10y | 2020 tracts | 2032-01"
---

# EJ Map

Draws the map a comment, post or flyer needs: the area's boundary over census tracts shaded
by an EJ index, with the polluters around it. Every color on the map traces back to a row in
`tracts-<layer>.csv`, and `MAP-<layer>.md` names the source, field and vintage of each layer.

All data comes from public primary sources at run time, with no key:
- **CDC/ATSDR EJI 2024** and **CDC SVI 2022**, from CDC's own ArcGIS services.
- **EJScreen v2.32**, from the community-hosted mirror described in `bayou:ejscreen-report`.
- **CEJST v2.0**, from the ArcGIS Living Atlas archive.
- **Area boundaries**: Census TIGERweb (2020 ZCTAs).
- **Facilities**: TRI from `bayou:tri-release-report`, GHGRP from Envirofacts.
- **Basemap**: USGS The National Map tiles (public domain), shown in gray.

The tract-level numbers themselves come from `bayou:ejscreen-report`'s `eji.py`, `cejst.py`
and `svi.py`. Use those for tables in a comment; use this skill for the picture.

## Running

```bash
M=${CLAUDE_PLUGIN_ROOT}/skills/ej-map
uv run --no-project --with matplotlib,shapely python -I $M/ej_map.py <area> --layer <layer> [overlays] --out <OUT>
```

The only dependencies are matplotlib and shapely wheels, which `uv` puts in a throwaway
environment. `--no-project` stops uv from adopting a `pyproject.toml` above the working
directory; `-I` keeps Python from importing anything from the current directory. If `uv` is
missing, ask the user to install it (`brew install uv`).

Basemap tiles are cached under `~/.cache/bayou/tiles/usgs-topo` as 256 px JPEGs of about
25 KB each; five test maps of St. Charles areas in every size used 115 tiles, 3.1 MB. If the tile server fails, the map is drawn without a
basemap and a warning is printed; the data layers are unaffected.

## Parsing arguments

**Area (one is required):**
- `--zcta 70047`: a ZIP code, as the Census 2020 ZIP Code Tabulation Area. Say "ZIP code area"
  when precision matters: a ZCTA approximates the postal zip, and the two can differ at edges.
- `--at lat,lon [--radius 2]`: a circle, default 2 miles.
- `--parcel site.geojson [--radius 1]`: a buffer around a site footprint, default 1 mile,
  measured from the property line. `--radius 0` maps the footprint alone. Make the footprint
  with `bayou:parish-assessor-gis`:
  `python3 $S/parcels.py footprint --owner "<NAME|ALIAS>" --near <lat> <lon> --out site.geojson`.

**Shading (`--layer`, default `eji`):**

| layer | field | what it is | geography |
|---|---|---|---|
| `eji` | `RPL_EJI` | overall EJI: social + environmental + health | 2020 tracts |
| `ser` | `RPL_SER` | EJI social-environmental ranking (no health module) | 2020 tracts |
| `eji-cbm` | `RPL_EJI_CBM` | EJI with the climate burden module | 2020 tracts |
| `svm` | `RPL_SVM` | EJI social vulnerability module | 2020 tracts |
| `ebm` | `RPL_EBM` | EJI environmental burden module (air, toxic sites, built environment, transportation, water) | 2020 tracts |
| `cbm` | `RPL_CBM` | EJI climate burden module (heat, wildfire, extreme weather) | 2020 tracts |
| `hvm` | `F_HVM` | EJI health vulnerability: count of 5 health flags | 2020 tracts |
| `svi` | `RPL_THEMES` | CDC SVI 2022 overall, U.S. ranks | 2020 tracts |
| `lowincome` | `P_LOWINCPCT` | EJScreen low-income percentile | block groups |
| `demog` | `P_DEMOGIDX_2` | EJScreen demographic index (people of color + low income) percentile | block groups |
| `cejst` | `thresholds_exceeded` (service: `Total_threshold_criteria_exceed`) | CEJST 2.0: disadvantaged, and thresholds exceeded | 2010 tracts |

`--field RPL_EBM_DOM2` (with an EJI layer) shades by any EJI rank field instead, such as one
domain: `RPL_EBM_DOM1` air pollution, `RPL_EBM_DOM2` hazardous and toxic sites,
`RPL_EBM_DOM4` transportation, `RPL_SVM_DOM1` racial and ethnic minority status. The domain
list is in `eji.py`'s `DOMAINS`.

If the user doesn't say which layer, ask once with AskUserQuestion. Suggest `ebm` for a
pollution argument, `eji` for the overall picture, and `cejst` when the comment cites
Justice40-era designations.

**Overlays (optional):**
- `--tri <OUT>/summary.json`: a radius-mode summary from `bayou:tri-release-report`
  (`tri_fetch.py radius --at <lat,lon> --radius <mi> --out <OUT>`). Use a radius that covers
  the whole map, about 1.5× the map's radius or the zip's half-width. Facility-mode summaries
  are refused. A summary made before `tri_fetch.py` saved facility coordinates is refused with
  a message to re-run it.
- `--ghg fetch`: query GHGRP for every facility inside the map frame (newest reporting year,
  `--state LA` by default; repeat `--state` near a state line). Or pass a file written by
  `python3 ${CLAUDE_PLUGIN_ROOT}/skills/epa-ghgrp-search/ghgrp_area.py ... --json > ghg.json`.
- `--proposed lat,lon[,label]`: a star for the site being permitted.
- `--label-top 5`: how many of the largest facilities per set get name labels. Labels that
  would collide are dropped rather than overlapped; a plant reported to both TRI and GHGRP is
  labeled once.

**Output:** `--formats social,print` (default both), `--title "..."` to override the title,
`--out <dir>` (required). The `field` column of `tracts-<layer>.csv` uses the names in the table.

## Examples

```bash
# Destrehan zip, environmental burden, with TRI, GHGRP and a proposed site
TRI=${CLAUDE_PLUGIN_ROOT}/skills/tri-release-report/scripts
uv run --no-project --with matplotlib python -I $TRI/tri_fetch.py radius --at 29.9668,-90.3655 --radius 6 --out tri70047
uv run --no-project --with matplotlib,shapely python -I $M/ej_map.py --zcta 70047 --layer ebm \
  --tri tri70047/summary.json --ghg fetch --proposed 29.955,-90.360,"Proposed terminal" --out map70047

# CEJST thresholds for the same zip
uv run --no-project --with matplotlib,shapely python -I $M/ej_map.py --zcta 70047 --layer cejst --out map70047

# SVI within 2 miles of a point; low income within 1 mile of a site footprint
uv run --no-project --with matplotlib,shapely python -I $M/ej_map.py --at 29.997,-90.411 --radius 2 --layer svi --out mapradius
uv run --no-project --with matplotlib,shapely python -I $M/ej_map.py --parcel site.geojson --layer lowincome --out mapparcel
```

Verified 2026-11-15: for 70047, nine 2020 tracts touch the zip but only four are part of it: 622 (EJI 0.98, EBM
0.82), 623.01 (0.17, 0.44), 623.02 (0.31, 0.64) and 624 (0.94, 0.93). Together they cover 99%
of the zip. The other five, including tract 629, share only a boundary line with it and are
drawn unshaded.

## Outputs

In `<OUT>`:
- `ej-map-<layer>-social-square.png` (1080×1080), `-social-portrait.png` (1080×1350),
  `-print.png` and `-print.pdf` (6.5 in wide, 300 dpi). Sizes come from
  `tri-release-report`'s `PRESETS`, so maps and TRI charts match.
- `tracts-<layer>.csv`: every unit touching the area, with its value, bin, whether it was
  shaded, its share inside the area, the area's share inside it, and population.
- `MAP-<layer>.md`: sources, fields, vintages, the bin and sliver rules, a values table, and
  the facilities drawn.

Open the PNGs and look at them before handing them over: check that labels are readable at
1080 px and that no label sits on the wrong marker.

## Rules (the script enforces these; keep them when editing)

- **Edge slivers are not shaded.** An ArcGIS "intersects" query returns every tract that
  touches the area, including ones that only share a boundary. A unit is left unshaded (and
  marked `shaded=False` in the CSV) when under 5% of it lies inside the area **and** it covers
  under 1% of the area. Maps that count those tracts (EJDAP does) misstate a zip's burden; for
  70047 they add tract 629, EJI 0.92, which shares only a boundary line. Say so if the user
  compares.
- **Bins are 0–0.25 / 0.25–0.50 / 0.50–0.75 / 0.75–1.** The 0.75 cut is a top-quarter
  reporting convention, not a CDC or EPA threshold. Never call a tract "above the CDC
  threshold." EPA's own EJScreen rule of thumb is the 80th percentile; cite that only for the
  EJScreen layers.
- **HVM is not a percentile.** It is a count of five flags (asthma, cancer, coronary heart
  disease, poor mental health, diabetes), each set when the tract's CDC PLACES estimate is in the
  top third of U.S. tracts. The legend shows 0, 1, 2, 3 and 4–5 flags. `RPL_HVM` is that count
  times 0.2, so never describe it as "the Nth percentile."
- **CEJST is a historical record.** The federal government took CEJST offline on January 22,
  2025, and it no longer designates anything. Describe it as "identified as disadvantaged in
  CEJST v2.0 (December 2024)." Its tracts are 2010 boundaries: never join CEJST rows to EJI or
  SVI rows by GEOID, and don't put it in the same table as the 2020-tract indexes. Tracts
  disadvantaged only through a neighbor or v1.0 grandfathering get the lightest shade.
- **Labels avoid other labels, not other markers.** Where two plants sit within a marker's
  width of each other, a label can touch the neighboring marker; check the PNG and lower
  `--label-top` if a label reads as belonging to the wrong plant.
- **Colors** are a single-hue blue ramp checked for color-vision deficiency; TRI markers are
  orange circles and GHGRP markers hollow diamonds, so marker identity never rests on color
  alone. Don't change one without re-running the dataviz palette validator.

## Presenting

1. Name each map file and say what it shows: area, layer, vintage, facility years.
2. Give the numbers behind it from `MAP-<layer>.md`: how many units are shaded, how many are
   in the top quarter, and the highest values. For a zip, give the tracts' shares of it.
3. Disclose sources the way `bayou:ejscreen-report` does: EJScreen layers are from a
   community-hosted mirror, CEJST from a Living Atlas archive, and both are no longer served by
   their agencies.
4. **Using the maps.** `bayou:public-comment` can embed the print PDF in its pandoc render
   with `![caption](<OUT>/ej-map-ebm-print.pdf){width=100%}`, and should cite the sources in
   `MAP-<layer>.md` in the caption. The print map is 6.5 × 7.2 in, so LaTeX floats it to the
   top of the next page when the current one lacks room (verified with the filing style: it
   embeds as vector, with the caption, on page 2 of a one-paragraph letter). `bayou:nextdoor-campaign`, `bayou:kit-dissemination` and
   `bayou:ej-meme` can reference the social PNGs in their image-suggestion lines; the user
   uploads them by hand. This script draws no point overlay; to show places from
   `bayou:story-atlas`, name the nearest ones and their distances (from `STORIES-public.md`) in
   the caption, or load `stories-public.geojson` in another map tool.

### Caption format

> Environmental burden (EJI), ZIP code 70047: 2020 census tracts shaded by national percentile
> rank in the Environmental Burden Module of the CDC/ATSDR Environmental Justice Index 2024
> (onemap.cdc.gov, retrieved 2026-11-15). TRI 2024 on-site releases from EPA's TRI basic data
> file; GHGRP 2023 CO2e from EPA Envirofacts. Basemap: USGS The National Map. Tracts that only
> touch the zip's edge are not shaded.

$ARGUMENTS
