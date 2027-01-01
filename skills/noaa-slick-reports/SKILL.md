---
name: noaa-slick-reports
description: "Use for whether NOAA satellite analysts have reported a possible oil slick in the Gulf or a coastal bay, near a lat/lon, in a lease block or between two dates: when, how large, which satellite, how confident, and what source the analyst named. Also to tell whether a National Response Center sheen report came from a satellite. Not for river plants."
argument-hint: search --near <lat> <lon> --radius-km N | search --block "ship shoal 43" | search --start YYYY-MM-DD [--end YYYY-MM-DD] | report <id>
allowed-tools: Bash, Read
metadata:
  freshness-cadence: "quarterly"
  freshness-watch: "www.ospo.noaa.gov/data/ocean/marinepollution/<year>/gulfofamerica.htm (gulfofmexico.htm before 2025): file names, seven-column rows, ERMA link coordinates; labels in the report texts; whether each new year's list appears in January; whether NOAA still sends every report to the NRC"
  freshness-sources: "NOAA Marine Pollution Surveillance Reports, Gulf list | annual | 2026 | 2027-01"
  freshness-verified: "2026-12-31"
---

# NOAA reports of possible oil slicks

Analysts at NOAA's satellite service (NESDIS) look through satellite images for oil and write a short
Marine Pollution Surveillance Report for each possible slick. This skill searches the Gulf reports from
March 2018 on: 1,925 of them on 2026-12-31. It needs only Python.

Good for pipelines, platforms, offshore terminals, spoil and canal projects, wetlands and fisheries
questions on the coast. **Of no use for river plants:** no Louisiana report is north of 29.85° N.

## Run

```bash
N="${CLAUDE_PLUGIN_ROOT}/skills/noaa-slick-reports/slicks.py"
python3 -I "$N" search --near 29.11 -90.20 --radius-km 25      # around Port Fourchon
python3 -I "$N" search --block "ship shoal 43"                 # one lease block; "MC20" also works
python3 -I "$N" search --block "main pass" --start 2026-01-01  # a whole lease area
python3 -I "$N" search --start 2026-12-01 --csv slicks.csv     # everything since a date
python3 -I "$N" report 20260305_0010_SENTINEL1A                # one report in full
python3 -I "$N" health
```

- Filters combine. `--json` and `--refresh` work with each command; `--limit` sets how many reports print.
- A first search reads each candidate report, about 2 KB each, and keeps it. All 1,925 took about 2.5 minutes.
- **Prefer `--near` to `--block`.** 331 reports name no block, among them all 94 of the older 2018 ones.
- Dates and times are the image's, in UTC. An evening image in Louisiana carries the next day's date. Three list rows have a mistyped image date; the script uses the date in the report's id and says so. One report gives no time.
- Exit 3 means nothing found. Exit 5 means the source failed or its layout changed: report that, not "no slicks".
- If the output says reports "could not be read", run it again before giving a count.

## Reading the result

- **"Possible oil" is NOAA's wording, and it stays.** Each report says the slick is unconfirmed. Never write
  "spill" or "NOAA found oil".
- **Never name a polluter from a report.** Analysts often write that a slick "appeared to originate from an oil
  facility" without naming it. Quote the sentence, and say who the operator is only from another record.
- **One slick can be several reports**: one per satellite, per day, or per patch. The output counts days and groups
  reports into spots, within 5 km of the first one there. Quote days and spots. A spot is not a source, and the
  number of reports is not the number of slicks.
- **Taylor Energy.** The platform wrecked by a 2004 hurricane in Mississippi Canyon 20 is named in 327 of the 1,925
  reports. Set those aside before describing any pattern in the area.
- **Seeps.** Oil also leaks naturally from the sea floor. Analysts mostly mention seeps to rule them out ("not near
  any known natural oil seeps"), so read the sentence before quoting the word.
- **No report is not clean water.** Nobody lists which places were looked at on which days. Wind, cloud and small
  size hide slicks.
- **No rates or trends.** The satellites used and the number of reports change from year to year (119 in 2024, 363
  in 2026), so a rise can come from more looking.
- **Two positions.** The report's own position can be the suspected source, and the map point is the middle of the
  slick. They are usually under 2 km apart, 64 km at most. The search tests both and prints both distances.
- **Area.** The output uses the figure in NOAA's list. In 105 reports, nearly all from 2018, the text gives a
  different one, usually about 30% larger. That ratio matches a map-projection error.
- **Confidence** (High, Medium-High, Medium) is the analyst's, that the slick is oil. Treat it as their judgment;
  NOAA's fact sheet gives no accuracy rate for it.

## NOAA reports and the National Response Center

NOAA said in 2018 that all of these reports generate an NRC incident
([presentation](https://www.nrt.org/sites/95/files/2018-05-24.02_NOAA-satellite-oil-detection.pdf)). For 2026, 304
of 346 Gulf reports had an NRC report with the same image time and nearly the same position (checked 2026-12-31).

- **Never count the two as separate evidence.** `bayou:csb-nrc-hazmat` marks the copies `[NOAA satellite report]`.
  In 2026 they were 297 of Louisiana's 617 "unknown sheen" reports.
- **A cited NRC number can be a second source.** 448 reports name one ("associated with NRC Report #1456377"). Open
  it with `nrc-report <number>` in `bayou:csb-nrc-hazmat`. If it isn't marked as a NOAA report, someone else called
  it in, often the operator, and it may name the company, the cause and the amount.
- To find calls near a slick: `nrc --near <lat> <lon> --radius-km 5 --years <year>`. Many NRC reports have no
  coordinates, so also try `--text "<block name and number>"`.

## Where to go next

- **Who operates there:** `bayou:phmsa-npms-search` for pipelines, `bayou:sonris-well-lookup` for wells in state
  waters. Federal offshore blocks are BOEM and BSEE's.
- **Oyster leases, seed grounds, shrimping nearby:** `bayou:la-fisheries`.
- **The image itself:** `bayou:satellite-imagery` for Landsat and Sentinel-2 dates. NOAA withholds the source image
  for some commercial satellites under their licenses.
- **A slick seen today:** call the NRC, 1-800-424-8802. `bayou:incident-log` records it and drafts the follow-up.

## Wording

> "NOAA satellite analysts reported possible oil within [N] km of [place] on [D] days between [date] and [date]
> (Marine Pollution Surveillance Reports). NOAA describes each as unconfirmed."

> "On [date] a NOAA analyst reported a possible slick of [A] km² in [block], with [confidence] confidence, and
> wrote: '[sentence]'. We ask [agency] whether it was investigated and what was found."

If nothing was found, leave it out of a comment.

## Citation

> NOAA NESDIS, Marine Pollution Surveillance Report 20260305_0010_SENTINEL1A (image 2026-03-05 0010 UTC, Ship Shoal
> 43, 17.92 km², High confidence; possible oil, unconfirmed),
> https://www.ospo.noaa.gov/data/ocean/marinepollution/2026/20260305_0010_SENTINEL1A_OIL.txt, retrieved 2026-12-31.

## Limits

- **2011 to February 2018** exist only as eight yearly zip files, 127 MB to 3 GB each and 7.7 GB together, linked
  from NOAA's [archive page](https://www.ospo.noaa.gov/products/ocean/marinepollution/archive.html). This skill
  doesn't read them. Tell the user the size before downloading one.
- Gulf only. NOAA publishes separate lists for the Atlantic, Pacific and other regions.
- Reports are usually issued within a day of the image (1,883 of 1,925). How soon they reach the website is not known.

$ARGUMENTS
